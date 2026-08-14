from collections import defaultdict
from decimal import Decimal
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from .models import AuditLog, Branch, InventoryMovement, Product, Purchase, PurchaseItem, Sale, SaleItem

QTY_PRECISION=Decimal('.000001')

def valid_decimal(value,label):
    try: number=Decimal(str(value))
    except Exception: raise ValidationError(f'{label} no es válido.')
    if not number.is_finite(): raise ValidationError(f'{label} no es válido.')
    return number

def active_branch():
    branch=Branch.objects.filter(active=True).first()
    if not branch: raise ValidationError('No existe una sucursal activa.')
    return branch

def allowed_units(product):
    return {'unidad'} if product.unit=='unidad' else ({'libra','quintal'} if product.unit in {'libra','quintal'} else {product.unit})

def normalize_quantity(product,entered_qty,unit):
    if unit not in allowed_units(product): raise ValidationError(f'{product.name} se controla por {product.get_unit_display()} y no puede registrarse por {unit}.')
    if product.unit=='unidad' and entered_qty!=entered_qty.to_integral_value(): raise ValidationError(f'{product.name} se maneja por unidades completas. No se permiten fracciones.')
    if product.unit=='libra' and unit=='quintal': return (entered_qty*Decimal('100')).quantize(QTY_PRECISION)
    if product.unit=='quintal' and unit=='libra': return (entered_qty/Decimal('100')).quantize(QTY_PRECISION)
    return entered_qty.quantize(QTY_PRECISION)

@transaction.atomic
def create_sale(user,lines,customer='',paid=0):
    if not isinstance(lines,list) or not lines: raise ValidationError('Agregue al menos un producto a la venta.')
    ids=[]
    try: ids=sorted({int(line['product_id']) for line in lines})
    except Exception: raise ValidationError('La lista de productos no es válida.')
    products={p.pk:p for p in Product.objects.select_for_update().filter(pk__in=ids,active=True)}
    if len(products)!=len(ids): raise ValidationError('Uno de los productos no existe o está desactivado.')
    branch=active_branch(); subtotal=Decimal('0'); prepared=[]; requested=defaultdict(lambda:Decimal('0'))
    for line in lines:
        product=products[int(line['product_id'])]; entered=valid_decimal(line.get('quantity'),'La cantidad'); unit=line.get('unit',product.unit)
        if entered<=0: raise ValidationError('Las cantidades deben ser mayores que cero.')
        qty=normalize_quantity(product,entered,unit); requested[product.pk]+=qty
        if requested[product.pk]>product.stock: raise ValidationError(f'Stock insuficiente para {product.name}. Disponible: {product.stock} {product.get_unit_display().lower()}.')
        amount=(product.sale_price*qty).quantize(Decimal('.01')); subtotal+=amount; prepared.append((product,qty,entered,unit,amount))
    paid=valid_decimal(paid,'El dinero recibido')
    if paid<subtotal: raise ValidationError('El valor recibido es menor que el total.')
    sale=Sale.objects.create(user=user,branch=branch,customer=str(customer).strip()[:160],subtotal=subtotal,tax=0,total=subtotal,paid=paid,change=paid-subtotal)
    for product,qty,entered,unit,amount in prepared:
        before=product.stock; product.stock-=qty; product.save(update_fields=['stock','updated_at'])
        SaleItem.objects.create(sale=sale,product=product,quantity=qty,entered_quantity=entered,transaction_unit=unit,base_unit=product.unit,unit_price=product.sale_price,unit_cost=product.purchase_price,subtotal=amount)
        InventoryMovement.objects.create(product=product,branch=branch,type='SALE',quantity=-qty,stock_before=before,stock_after=product.stock,reference=f'VENTA-{sale.pk}',notes=f'Venta de {entered} {unit}',user=user)
    AuditLog.objects.create(user=user,action='SALE',path=f'/ventas/{sale.pk}',detail=f'Venta #{sale.pk}; total ${sale.total}; {len(prepared)} línea(s)')
    return sale

@transaction.atomic
def create_purchase(user,supplier,lines,notes='',paid_from_cash=False):
    if not isinstance(lines,list) or not lines: raise ValidationError('Agregue al menos un producto a la compra.')
    ids=[]
    try: ids=sorted({int(line['product_id']) for line in lines})
    except Exception: raise ValidationError('La lista de productos no es válida.')
    products={p.pk:p for p in Product.objects.select_for_update().filter(pk__in=ids,active=True)}
    if len(products)!=len(ids): raise ValidationError('Uno de los productos no existe o está desactivado.')
    prepared=[]
    for line in lines:
        product=products[int(line['product_id'])]; entered=valid_decimal(line.get('quantity'),'La cantidad'); cost=valid_decimal(line.get('unit_cost'),'El costo'); unit=line.get('unit',product.unit)
        if entered<=0 or cost<0: raise ValidationError('La cantidad debe ser mayor que cero y el costo no puede ser negativo.')
        qty=normalize_quantity(product,entered,unit); factor=qty/entered
        prepared.append((product,qty,entered,unit,cost,(entered*cost).quantize(Decimal('.01')),(cost/factor).quantize(Decimal('.000001')),str(line.get('promotion',''))[:250]))
    branch=active_branch(); purchase=Purchase.objects.create(user=user,supplier=supplier,branch=branch,notes=str(notes).strip(),total=0,paid_from_cash=bool(paid_from_cash)); total=Decimal('0')
    for product,qty,entered,unit,cost,amount,normalized,promotion in prepared:
        total+=amount; before=product.stock; new_stock=before+qty
        average=((before*product.purchase_price)+(qty*normalized))/new_stock
        product.stock=new_stock; product.purchase_price=average.quantize(Decimal('.0001')); product.save(update_fields=['stock','purchase_price','updated_at'])
        PurchaseItem.objects.create(purchase=purchase,product=product,quantity=qty,entered_quantity=entered,transaction_unit=unit,base_unit=product.unit,unit_cost=cost,normalized_unit_cost=normalized,promotion=promotion,subtotal=amount)
        InventoryMovement.objects.create(product=product,branch=branch,type='PURCHASE',quantity=qty,stock_before=before,stock_after=product.stock,reference=f'COMPRA-{purchase.pk}',notes=f'Compra de {entered} {unit}',user=user)
    purchase.total=total; purchase.save(update_fields=['total'])
    AuditLog.objects.create(user=user,action='PURCHASE',path=f'/compras/{purchase.pk}',detail=f'Compra #{purchase.pk}; total ${purchase.total}; caja={purchase.paid_from_cash}')
    return purchase

@transaction.atomic
def void_sale(user,sale,reason):
    reason=str(reason).strip()
    if not reason: raise ValidationError('Escriba el motivo de la anulación.')
    sale=Sale.objects.select_for_update().prefetch_related('items__product').get(pk=sale.pk)
    if sale.voided: raise ValidationError('La venta ya está anulada.')
    branch=sale.branch
    for item in sale.items.all():
        product=Product.objects.select_for_update().get(pk=item.product_id); before=product.stock; product.stock+=item.quantity; product.save(update_fields=['stock','updated_at'])
        InventoryMovement.objects.create(product=product,branch=branch,type='RETURN',quantity=item.quantity,stock_before=before,stock_after=product.stock,reference=f'ANULA-VENTA-{sale.pk}',notes=reason,user=user)
    sale.voided=True; sale.voided_at=timezone.now(); sale.voided_by=user; sale.void_reason=reason[:250]; sale.save(update_fields=['voided','voided_at','voided_by','void_reason'])
    AuditLog.objects.create(user=user,action='VOID_SALE',path=f'/ventas/{sale.pk}/anular',detail=reason)
    return sale

@transaction.atomic
def void_purchase(user,purchase,reason):
    reason=str(reason).strip()
    if not reason: raise ValidationError('Escriba el motivo de la anulación.')
    purchase=Purchase.objects.select_for_update().prefetch_related('items__product').get(pk=purchase.pk)
    if purchase.voided: raise ValidationError('La compra ya está anulada.')
    totals=defaultdict(lambda:Decimal('0'))
    for item in purchase.items.all(): totals[item.product_id]+=item.quantity
    locked={p.pk:p for p in Product.objects.select_for_update().filter(pk__in=totals)}
    for product_id,qty in totals.items():
        if locked[product_id].stock<qty: raise ValidationError(f'No se puede anular: ya no existe suficiente stock de {locked[product_id].name}.')
    for item in purchase.items.all():
        product=locked[item.product_id]; before=product.stock; new_stock=before-item.quantity
        current_value=before*product.purchase_price; removed_value=item.quantity*(item.normalized_unit_cost or item.unit_cost)
        product.stock=new_stock
        if new_stock>0: product.purchase_price=max(Decimal('0'),(current_value-removed_value)/new_stock).quantize(Decimal('.0001'))
        product.save(update_fields=['stock','purchase_price','updated_at'])
        InventoryMovement.objects.create(product=product,branch=purchase.branch,type='ADJUSTMENT',quantity=-item.quantity,stock_before=before,stock_after=new_stock,reference=f'ANULA-COMPRA-{purchase.pk}',notes=reason,user=user)
    purchase.voided=True; purchase.voided_at=timezone.now(); purchase.voided_by=user; purchase.void_reason=reason[:250]; purchase.save(update_fields=['voided','voided_at','voided_by','void_reason'])
    AuditLog.objects.create(user=user,action='VOID_PURCHASE',path=f'/compras/{purchase.pk}/anular',detail=reason)
    return purchase
