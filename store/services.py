from collections import defaultdict
from decimal import Decimal
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from .models import AuditLog, Branch, CreditAccount, CreditPayment, Customer, InventoryMovement, Product, Purchase, PurchaseItem, Sale, SaleItem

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
def create_sale(user,lines,customer='',paid=0,credit=False,customer_phone='',customer_identification='',due_date=None,credit_notes='',initial_payment_method='cash'):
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
    paid=valid_decimal(paid,'El dinero recibido'); customer_name=str(customer).strip()
    if paid<0: raise ValidationError('El abono no puede ser negativo.')
    if credit:
        if not customer_name: raise ValidationError('Escriba el nombre del cliente para una venta a crédito.')
        if paid>subtotal: raise ValidationError('El abono inicial no puede superar el total de la venta.')
        if initial_payment_method not in dict(CreditAccount.INITIAL_METHODS): raise ValidationError('La forma del abono inicial no es válida.')
        change=Decimal('0')
    else:
        if paid<subtotal: raise ValidationError('El valor recibido es menor que el total.')
        change=paid-subtotal
    sale=Sale.objects.create(user=user,branch=branch,customer=customer_name[:160],payment_type='credit' if credit else 'cash',subtotal=subtotal,tax=0,total=subtotal,paid=paid,change=change)
    if credit:
        phone=str(customer_phone).strip()[:30]; identification=str(customer_identification).strip()[:30]
        customer_obj=Customer.objects.filter(name__iexact=customer_name,phone=phone).first()
        if not customer_obj: customer_obj=Customer.objects.create(name=customer_name[:160],phone=phone,identification=identification)
        elif identification and not customer_obj.identification: customer_obj.identification=identification; customer_obj.save(update_fields=['identification'])
        CreditAccount.objects.create(sale=sale,customer=customer_obj,original_amount=subtotal,initial_payment=paid,initial_payment_method=initial_payment_method,balance=subtotal-paid,due_date=due_date,notes=str(credit_notes).strip())
    for product,qty,entered,unit,amount in prepared:
        before=product.stock; product.stock-=qty; product.save(update_fields=['stock','updated_at'])
        SaleItem.objects.create(sale=sale,product=product,quantity=qty,entered_quantity=entered,transaction_unit=unit,base_unit=product.unit,unit_price=product.sale_price,unit_cost=product.purchase_price,subtotal=amount)
        InventoryMovement.objects.create(product=product,branch=branch,type='SALE',quantity=-qty,stock_before=before,stock_after=product.stock,reference=f'VENTA-{sale.pk}',notes=f'Venta de {entered} {unit}',user=user)
    AuditLog.objects.create(user=user,action='SALE',path=f'/ventas/{sale.pk}',detail=f'Venta #{sale.pk}; total ${sale.total}; modalidad {sale.get_payment_type_display()}; {len(prepared)} línea(s)')
    return sale

@transaction.atomic
def record_credit_payment(user,account,amount,method='cash',reference='',notes=''):
    account=CreditAccount.objects.select_for_update().select_related('sale','customer').get(pk=account.pk)
    amount=valid_decimal(amount,'El valor del abono')
    if account.sale.voided: raise ValidationError('No se puede abonar a una venta anulada.')
    if amount<=0: raise ValidationError('El abono debe ser mayor que cero.')
    if amount>account.balance: raise ValidationError(f'El abono no puede superar el saldo de ${account.balance}.')
    if method not in dict(CreditPayment.METHODS): raise ValidationError('La forma de pago no es válida.')
    payment=CreditPayment.objects.create(account=account,amount=amount,method=method,reference=str(reference).strip()[:100],notes=str(notes).strip()[:250],received_by=user)
    account.balance-=amount; account.save(update_fields=['balance'])
    AuditLog.objects.create(user=user,action='CREDIT_PAY',path=f'/cartera/{account.pk}/abonar',detail=f'Abono #{payment.pk} de ${amount} a {account.customer.name}; saldo ${account.balance}')
    return payment

@transaction.atomic
def void_credit_payment(user,payment,reason):
    reason=str(reason).strip()
    if not reason: raise ValidationError('Escriba el motivo de la anulación del abono.')
    payment=CreditPayment.objects.select_for_update().select_related('account').get(pk=payment.pk)
    if payment.voided: raise ValidationError('El abono ya está anulado.')
    account=CreditAccount.objects.select_for_update().get(pk=payment.account_id)
    if account.sale.voided: raise ValidationError('La venta está anulada.')
    account.balance+=payment.amount; account.save(update_fields=['balance'])
    payment.voided=True; payment.voided_at=timezone.now(); payment.voided_by=user; payment.void_reason=reason[:250]; payment.save(update_fields=['voided','voided_at','voided_by','void_reason'])
    AuditLog.objects.create(user=user,action='VOID_CREDIT_PAY',path=f'/cartera/abonos/{payment.pk}/anular',detail=f'{reason}; saldo restaurado ${account.balance}')
    return payment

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
    if hasattr(sale,'credit_account') and sale.credit_account.payments.filter(voided=False).exists(): raise ValidationError('Anule primero los abonos registrados en Cartera antes de anular esta venta.')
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
