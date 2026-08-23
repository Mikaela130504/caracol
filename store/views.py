import json, re, unicodedata
from datetime import date, timedelta
from decimal import Decimal
from io import BytesIO
from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib.auth.views import LoginView
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum, F, DecimalField, ExpressionWrapper, Q
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_POST
from openpyxl import Workbook
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from .forms import ProductForm, StockAdjustmentForm
from .models import AuditLog, Branch, Category, Product, Supplier, Sale, SaleItem, Purchase, PurchaseItem, InventoryMovement, CashRegister, CashExpense, CreditAccount, CreditPayment, Customer
from .services import create_sale, create_purchase, void_sale, void_purchase, record_credit_payment, void_credit_payment
from .quantity_format import quantity_display, transaction_quantity_display

def is_admin(user): return user.is_superuser or user.groups.filter(name='Administrador').exists()
class StoreLoginView(LoginView): template_name='store/login.html'; redirect_authenticated_user=True

def automatic_code(name):
    clean=unicodedata.normalize('NFKD',name).encode('ascii','ignore').decode().upper(); words=re.findall(r'[A-Z0-9]+',clean)
    prefix=(''.join(w[0] for w in words[:3]) if len(words)>1 else (words[0][:3] if words else 'PRO')).ljust(3,'X')
    used=Product.objects.filter(internal_code__startswith=f'{prefix}-').values_list('internal_code',flat=True)
    numbers=[int(x.rsplit('-',1)[1]) for x in used if x.rsplit('-',1)[-1].isdigit()]
    return f'{prefix}-{max(numbers,default=0)+1:03d}'

@login_required
def dashboard(request):
    today=timezone.localdate(); admin=is_admin(request.user)
    sales=Sale.objects.filter(date__date=today,voided=False); purchases=Purchase.objects.filter(date__date=today,voided=False)
    if not admin: sales=sales.filter(user=request.user); purchases=purchases.filter(user=request.user)
    profit=SaleItem.objects.filter(sale__in=sales).aggregate(v=Sum(ExpressionWrapper((F('unit_price')-F('unit_cost'))*F('quantity'),output_field=DecimalField())))['v'] or 0 if admin else 0
    days=['lunes','martes','miércoles','jueves','viernes','sábado','domingo']; weekly=[]
    for i in range(6,-1,-1):
        d=today-timedelta(days=i); daily=Sale.objects.filter(date__date=d,voided=False)
        weekly.append({'label':days[d.weekday()],'total':float(daily.aggregate(v=Sum('total'))['v'] or 0),'cantidad':daily.count()})
    alerts=Product.objects.filter(active=True,stock__lt=F('minimum_stock')).order_by('stock','name')
    return render(request,'store/dashboard.html',{'admin_view':admin,'sales_amount':sales.aggregate(v=Sum('total'))['v'] or 0,'sales_count':sales.count(),'profit_today':profit,'purchases_amount':purchases.aggregate(v=Sum('total'))['v'] or 0,'purchases_count':purchases.count(),'products_count':Product.objects.filter(active=True).count(),'low_count':alerts.filter(stock__gt=0).count(),'out_count':alerts.filter(stock__lte=0).count(),'alerts':alerts,'weekly':json.dumps(weekly)})

@login_required
def products(request):
    qs=Product.objects.select_related('supplier').filter(active=True); q=request.GET.get('q','').strip()
    if q: qs=qs.filter(Q(name__icontains=q)|Q(internal_code__icontains=q)|Q(barcode__icontains=q))
    if request.GET.get('status')=='out': qs=qs.filter(stock__lte=0)
    elif request.GET.get('status')=='low': qs=qs.filter(stock__gt=0,stock__lt=F('minimum_stock'))
    return render(request,'store/products.html',{'products':qs,'q':q,'admin_view':is_admin(request.user)})

@login_required
@transaction.atomic
def product_edit(request,pk=None):
    obj=get_object_or_404(Product,pk=pk,active=True) if pk else None; before=obj.stock if obj else Decimal('0'); form=ProductForm(request.POST or None,instance=obj,user=request.user)
    if request.method=='POST' and form.is_valid():
        product=form.save(commit=False)
        if not obj:
            product.internal_code=automatic_code(product.name); product.category=Category.objects.get_or_create(name='General')[0]
        product.save(); after=product.stock
        if not obj: InventoryMovement.objects.create(product=product,branch=Branch.objects.filter(active=True).first(),type='ADJUSTMENT',quantity=after,stock_before=0,stock_after=after,reference=f'PRODUCTO-{product.pk}',notes='Ingreso inicial de inventario',user=request.user)
        AuditLog.objects.create(user=request.user,action='PRODUCT',path=f'/productos/{product.pk}',detail=f'Producto guardado: {product.name}; código {product.internal_code}')
        messages.success(request,f'Producto guardado correctamente. Código: {product.internal_code}'); return redirect('products')
    return render(request,'store/form.html',{'form':form,'title':'Editar producto' if obj else 'Agregar producto','automatic_code':not obj})

@login_required
@transaction.atomic
def stock_adjust(request,pk):
    product=get_object_or_404(Product,pk=pk,active=True); form=StockAdjustmentForm(request.POST or None,product=product)
    if request.method=='POST' and form.is_valid():
        product=Product.objects.select_for_update().get(pk=product.pk); before=product.stock; after=form.cleaned_data['counted_stock']; difference=after-before; reason=form.cleaned_data['reason'].strip()
        product.stock=after; product.save(update_fields=['stock','updated_at'])
        InventoryMovement.objects.create(product=product,branch=Branch.objects.filter(active=True).first(),type='ADJUSTMENT',quantity=difference,stock_before=before,stock_after=after,reference=f'AJUSTE-{product.pk}',notes=reason,user=request.user)
        AuditLog.objects.create(user=request.user,action='STOCK_ADJUST',path=f'/productos/{product.pk}/ajustar',detail=f'{product.name}: {before} -> {after}. {reason}')
        messages.success(request,'Inventario ajustado con trazabilidad.'); return redirect('products')
    return render(request,'store/stock_adjust.html',{'form':form,'product':product})

@require_POST
@login_required
@user_passes_test(is_admin)
def product_delete(request,pk):
    p=get_object_or_404(Product,pk=pk,active=True); before=p.stock; p.active=False; p.save(update_fields=['active'])
    InventoryMovement.objects.create(product=p,branch=Branch.objects.filter(active=True).first(),type='ADJUSTMENT',quantity=0,stock_before=before,stock_after=before,reference=f'PRODUCTO-{p.pk}',notes='Producto desactivado',user=request.user)
    messages.success(request,'Producto desactivado; su historial se conserva.'); return redirect('products')

@login_required
@ensure_csrf_cookie
def pos(request):
    rows=Product.objects.filter(active=True,stock__gt=0).values('id','name','internal_code','barcode','sale_price','stock','unit'); labels=dict(Product.UNIT_CHOICES); products=[{**x,'sale_price':float(x['sale_price']),'stock':float(x['stock']),'stock_display':quantity_display(x['stock'],x['unit']),'unit_label':labels.get(x['unit'],x['unit'])} for x in rows]
    sold_ids=list(SaleItem.objects.filter(sale__voided=False,product__active=True,product__stock__gt=0).values('product_id').annotate(quantity=Sum('quantity')).order_by('-quantity').values_list('product_id',flat=True)[:8])
    frequent=list(Product.objects.filter(pk__in=sold_ids)); frequent.sort(key=lambda p:sold_ids.index(p.pk))
    if len(frequent)<8: frequent.extend(Product.objects.filter(active=True,stock__gt=0).exclude(pk__in=sold_ids).order_by('name')[:8-len(frequent)])
    today_sales=Sale.objects.filter(date__date=timezone.localdate(),voided=False).select_related('user')
    if not is_admin(request.user): today_sales=today_sales.filter(user=request.user)
    return render(request,'store/pos.html',{'products_json':json.dumps(products),'frequent_products':frequent,'today_sales':today_sales,'admin_view':is_admin(request.user)})

@require_POST
@login_required
def sale_create(request):
    try:
        data=json.loads(request.body); due_date=date.fromisoformat(data['due_date']) if data.get('due_date') else None
        sale=create_sale(request.user,data['lines'],data.get('customer',''),data.get('paid',0),bool(data.get('credit')),data.get('customer_phone',''),data.get('customer_identification',''),due_date,data.get('credit_notes',''),data.get('initial_payment_method','cash'))
        return JsonResponse({'ok':True,'id':sale.id,'total':sale.total,'change':sale.change,'credit':sale.payment_type=='credit'})
    except (ValueError,TypeError,KeyError,ValidationError,Product.DoesNotExist) as e: return JsonResponse({'ok':False,'error':'; '.join(e.messages) if hasattr(e,'messages') else str(e)},status=400)

@login_required
def portfolio(request):
    q=request.GET.get('q','').strip(); status=request.GET.get('status','open')
    accounts=CreditAccount.objects.select_related('sale','customer','sale__user').prefetch_related('payments__received_by')
    if q: accounts=accounts.filter(Q(customer__name__icontains=q)|Q(customer__identification__icontains=q)|Q(customer__phone__icontains=q)|Q(sale__id__icontains=q))
    accounts=list(accounts[:500])
    if status=='open': accounts=[x for x in accounts if x.status in ('pending','overdue')]
    elif status in ('pending','overdue','paid','cancelled'): accounts=[x for x in accounts if x.status==status]
    all_active=CreditAccount.objects.filter(sale__voided=False)
    summary={'original':all_active.aggregate(v=Sum('original_amount'))['v'] or 0,'balance':all_active.aggregate(v=Sum('balance'))['v'] or 0,'accounts':all_active.filter(balance__gt=0).count(),'overdue':sum(1 for x in all_active.select_related('sale') if x.status=='overdue')}
    return render(request,'store/portfolio.html',{'accounts':accounts,'summary':summary,'q':q,'status':status,'admin_view':is_admin(request.user)})

@require_POST
@login_required
def credit_payment_create(request,pk):
    try:
        account=get_object_or_404(CreditAccount,pk=pk); payment=record_credit_payment(request.user,account,request.POST.get('amount',''),request.POST.get('method','cash'),request.POST.get('reference',''),request.POST.get('notes',''))
        messages.success(request,f'Abono de ${payment.amount} registrado. Saldo pendiente: ${payment.account.balance}.')
    except ValidationError as e: messages.error(request,'; '.join(e.messages))
    return redirect('portfolio')

@require_POST
@login_required
@user_passes_test(is_admin)
def credit_payment_void(request,pk):
    try: void_credit_payment(request.user,get_object_or_404(CreditPayment,pk=pk),request.POST.get('reason','')); messages.success(request,'Abono anulado y saldo restaurado correctamente.')
    except ValidationError as e: messages.error(request,'; '.join(e.messages))
    return redirect('portfolio')

@login_required
@ensure_csrf_cookie
def purchases(request):
    q=request.GET.get('q','').strip(); purchases_qs=Purchase.objects.select_related('supplier','user').prefetch_related('items__product')
    if not is_admin(request.user): purchases_qs=purchases_qs.filter(user=request.user)
    if q:
        search=Q(supplier__name__icontains=q)|Q(user__username__icontains=q)|Q(items__product__name__icontains=q)
        if re.fullmatch(r'\d{4}-\d{2}-\d{2}',q): search|=Q(date__date=q)
        purchases_qs=purchases_qs.filter(search).distinct()
    return render(request,'store/purchases.html',{'purchases':purchases_qs[:100],'products':Product.objects.filter(active=True),'admin_view':is_admin(request.user),'q':q})

@require_POST
@login_required
def purchase_create(request):
    try:
        data=json.loads(request.body); supplier_name=str(data.get('supplier','')).strip()
        if not supplier_name: raise ValidationError('Escriba el nombre del proveedor.')
        supplier=Supplier.objects.filter(name__iexact=supplier_name).first()
        if not supplier: supplier=Supplier.objects.create(name=supplier_name)
        p=create_purchase(request.user,supplier,data['lines'],data.get('notes',''),bool(data.get('paid_from_cash',False))); return JsonResponse({'ok':True,'id':p.id,'total':p.total})
    except (ValueError,KeyError,ValidationError,Product.DoesNotExist) as e: return JsonResponse({'ok':False,'error':'; '.join(e.messages) if hasattr(e,'messages') else str(e)},status=400)

@require_POST
@login_required
@user_passes_test(is_admin)
def sale_void(request,pk):
    try: void_sale(request.user,get_object_or_404(Sale,pk=pk),request.POST.get('reason','')); messages.success(request,f'Venta #{pk} anulada correctamente.')
    except ValidationError as e: messages.error(request,'; '.join(e.messages))
    return redirect('pos')

@require_POST
@login_required
@user_passes_test(is_admin)
def purchase_void(request,pk):
    try: void_purchase(request.user,get_object_or_404(Purchase,pk=pk),request.POST.get('reason','')); messages.success(request,f'Compra #{pk} anulada correctamente.')
    except ValidationError as e: messages.error(request,'; '.join(e.messages))
    return redirect('purchases')

@login_required
@user_passes_test(is_admin)
def supplier_comparison(request):
    product_id=request.GET.get('product'); rows=PurchaseItem.objects.none(); selected=None
    if product_id:
        selected=get_object_or_404(Product,pk=product_id); rows=list(PurchaseItem.objects.filter(product=selected,purchase__voided=False).select_related('purchase__supplier','product').order_by('normalized_unit_cost','unit_cost','-purchase__date'))
        for row in rows: row.display_quantity=row.entered_quantity or row.quantity; row.base_cost=row.normalized_unit_cost or row.unit_cost
    return render(request,'store/supplier_comparison.html',{'rows':rows,'products':Product.objects.filter(active=True).order_by('name'),'selected':selected})
@login_required
@user_passes_test(is_admin)
def movements(request):
    rows=list(InventoryMovement.objects.select_related('product','user')[:500])
    for movement in rows:
        entered=None; unit=None
        try:
            reference_id=int(movement.reference.rsplit('-',1)[-1])
            item=SaleItem.objects.filter(sale_id=reference_id,product=movement.product).first() if movement.type=='SALE' else (PurchaseItem.objects.filter(purchase_id=reference_id,product=movement.product).first() if movement.type=='PURCHASE' else None)
            if item: entered=item.entered_quantity or item.quantity; unit=item.transaction_unit
        except (ValueError,AttributeError): pass
        movement.display_difference=transaction_quantity_display(entered or abs(movement.quantity),unit or movement.product.unit)
        if movement.type=='SALE': movement.explanation=f'Venta: salieron {entered or abs(movement.quantity)} {unit or movement.product.unit}(s) del inventario.'
        elif movement.type=='PURCHASE': movement.explanation=f'Compra: ingresaron {entered or movement.quantity} {unit or movement.product.unit}(s) al inventario.'
        elif movement.notes: movement.explanation=movement.notes
        else: movement.explanation='Ajuste manual del inventario.'
    return render(request,'store/movements.html',{'movements':rows,'audits':AuditLog.objects.select_related('user')[:300]})
@login_required
@user_passes_test(is_admin)
def reports(request):
    today=timezone.localdate(); period=request.GET.get('period','daily'); start_raw=request.GET.get('start'); end_raw=request.GET.get('end')
    try: start=date.fromisoformat(start_raw) if start_raw else (today if period=='daily' else (today-timedelta(days=6) if period=='weekly' else today.replace(day=1)))
    except ValueError: start=today; messages.error(request,'La fecha inicial no es válida.')
    try: end=date.fromisoformat(end_raw) if end_raw else None
    except ValueError: end=None; messages.error(request,'La fecha final no es válida.')
    if end and end<start: start,end=end,start; messages.warning(request,'Se ordenaron las fechas porque estaban invertidas.')
    sales=Sale.objects.filter(voided=False,date__date__gte=start).select_related('user'); purchases=Purchase.objects.filter(voided=False,date__date__gte=start).select_related('supplier','user')
    if end: sales=sales.filter(date__date__lte=end); purchases=purchases.filter(date__date__lte=end)
    profit_qs=SaleItem.objects.filter(sale__in=sales).select_related('product','sale'); profit=profit_qs.aggregate(v=Sum(ExpressionWrapper((F('unit_price')-F('unit_cost'))*F('quantity'),output_field=DecimalField())))['v'] or 0
    cost_of_goods=profit_qs.aggregate(v=Sum(ExpressionWrapper(F('unit_cost')*F('quantity'),output_field=DecimalField())))['v'] or 0
    profit_lines=list(profit_qs[:200])
    for line in profit_lines: line.line_profit=(line.unit_price-line.unit_cost)*line.quantity; line.display_quantity=line.entered_quantity or line.quantity
    movements_qs=InventoryMovement.objects.filter(created_at__date__gte=start).select_related('product','user')
    if end: movements_qs=movements_qs.filter(created_at__date__lte=end)
    return render(request,'store/reports.html',{'sales':sales[:200],'purchases':purchases[:200],'sales_total':sales.aggregate(v=Sum('total'))['v'] or 0,'purchases_total':purchases.aggregate(v=Sum('total'))['v'] or 0,'profit':profit,'cost_of_goods':cost_of_goods,'profit_lines':profit_lines,'products_count':Product.objects.filter(active=True).count(),'out_count':Product.objects.filter(active=True,stock__lte=0).count(),'low_count':Product.objects.filter(active=True,stock__gt=0,stock__lt=F('minimum_stock')).count(),'movements':movements_qs[:100],'period':period,'start':start,'end':end})
@login_required
@user_passes_test(is_admin)
def export_inventory(request):
    wb=Workbook(); ws=wb.active; ws.title='Inventario'; ws.append(['Código','Nombre del producto','Unidad base','Precio de compra','Precio de venta','Cantidad exacta','Cantidad legible','Stock mínimo','Estado del stock','Proveedor'])
    for p in Product.objects.filter(active=True).select_related('supplier'):
        state='Agotado' if p.stock<=0 else ('Stock bajo' if p.stock<p.minimum_stock else 'Stock suficiente')
        ws.append([p.internal_code,p.name,p.get_unit_display(),float(p.purchase_price),float(p.sale_price),float(p.stock),quantity_display(p.stock,p.unit),float(p.minimum_stock),state,p.supplier.name if p.supplier else 'Sin proveedor'])
    ws.freeze_panes='A2'; ws.auto_filter.ref=ws.dimensions
    for column in ws.columns: ws.column_dimensions[column[0].column_letter].width=min(max(len(str(c.value or '')) for c in column)+2,35)
    out=BytesIO(); wb.save(out); response=HttpResponse(out.getvalue(),content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'); response['Content-Disposition']='attachment; filename=inventario.xlsx'; return response
@login_required
@user_passes_test(is_admin)
def report_pdf(request):
    try: start=date.fromisoformat(request.GET.get('start')) if request.GET.get('start') else None
    except ValueError: start=None
    try: end=date.fromisoformat(request.GET.get('end')) if request.GET.get('end') else None
    except ValueError: end=None
    rows=Sale.objects.filter(voided=False).order_by('-date')
    if start: rows=rows.filter(date__date__gte=start)
    if end: rows=rows.filter(date__date__lte=end)
    out=BytesIO(); pdf=canvas.Canvas(out,pagesize=A4); y=800; pdf.setFont('Helvetica-Bold',16); pdf.drawString(40,y,'El Caracol - Reporte de ventas'); y-=30
    for s in rows[:200]:
        if y<50: pdf.showPage(); y=800
        pdf.setFont('Helvetica',9); pdf.drawString(40,y,f'#{s.id}  {s.date:%d/%m/%Y %H:%M}  {s.user.username}  ${s.total}'); y-=15
    pdf.save(); response=HttpResponse(out.getvalue(),content_type='application/pdf'); response['Content-Disposition']='attachment; filename=ventas.pdf'; return response

def cash_totals(register):
    sales=Sale.objects.filter(date__date=register.date,voided=False); purchases=Purchase.objects.filter(date__date=register.date,voided=False)
    cash_sales=sales.filter(payment_type='cash'); received=cash_sales.aggregate(v=Sum('paid'))['v'] or Decimal('0'); change=cash_sales.aggregate(v=Sum('change'))['v'] or Decimal('0')
    credit_initial=CreditAccount.objects.filter(sale__in=sales,initial_payment_method='cash').aggregate(v=Sum('initial_payment'))['v'] or Decimal('0')
    credit_collections=CreditPayment.objects.filter(paid_at__date=register.date,method='cash',voided=False,account__sale__voided=False).aggregate(v=Sum('amount'))['v'] or Decimal('0')
    purchase_total=purchases.filter(paid_from_cash=True).aggregate(v=Sum('total'))['v'] or Decimal('0'); expenses=register.expenses.aggregate(v=Sum('amount'))['v'] or Decimal('0')
    received+=credit_initial; expected=register.opening_cash+received-change+credit_collections-purchase_total-expenses
    difference=(register.counted_cash-expected) if register.counted_cash is not None else None
    return {'sales_total':sales.aggregate(v=Sum('total'))['v'] or 0,'received':received,'change':change,'credit_collections':credit_collections,'purchases_total':purchase_total,'expenses_total':expenses,'expected':expected,'difference':difference}

@login_required
def cash_opening(request):
    today=timezone.localdate(); register=CashRegister.objects.filter(date=today).first()
    if request.method=='POST' and not register:
        try:
            amount=Decimal(request.POST.get('opening_cash',''))
            if amount<0: raise ValidationError('El dinero inicial no puede ser negativo.')
            CashRegister.objects.create(date=today,opening_cash=amount,opened_by=request.user); AuditLog.objects.create(user=request.user,action='CASH_OPEN',path='/apertura-caja/',detail=f'Dinero inicial ${amount}')
            messages.success(request,'Caja abierta. Ya puede comenzar las operaciones del día.')
            return redirect('dashboard')
        except Exception as e: messages.error(request,f'No se pudo abrir la caja: {e}')
    return render(request,'store/cash_opening.html',{'today':today,'register':register})

@login_required
@user_passes_test(is_admin)
def cash_register(request):
    today=timezone.localdate(); register=CashRegister.objects.filter(date=today).first()
    if request.method=='POST':
        action=request.POST.get('action')
        try:
            if action=='open' and not register: register=CashRegister.objects.create(date=today,opening_cash=Decimal(request.POST.get('opening_cash','0')),opened_by=request.user); AuditLog.objects.create(user=request.user,action='CASH_OPEN',path='/caja/',detail=f'Dinero inicial ${register.opening_cash}')
            elif action=='reopen' and register and register.is_closed:
                reason=request.POST.get('reason','').strip()
                if not reason: raise ValidationError('Escriba el motivo de reapertura.')
                register.counted_cash=None; register.closed_by=None; register.closed_at=None; register.notes=(register.notes+' | Reabierta: '+reason).strip(); register.save(); AuditLog.objects.create(user=request.user,action='CASH_REOPEN',path='/caja/',detail=reason)
            elif action=='expense' and register and not register.is_closed:
                expense=CashExpense.objects.create(register=register,concept=request.POST.get('concept','').strip(),amount=Decimal(request.POST.get('amount','0')),user=request.user); AuditLog.objects.create(user=request.user,action='CASH_EXPENSE',path='/caja/',detail=f'{expense.concept}: ${expense.amount}')
            elif action=='close' and register and not register.is_closed:
                register.counted_cash=Decimal(request.POST.get('counted_cash','0')); register.closed_by=request.user; register.closed_at=timezone.now(); register.notes=request.POST.get('notes','').strip(); register.save(); AuditLog.objects.create(user=request.user,action='CASH_CLOSE',path='/caja/',detail=f'Contado ${register.counted_cash}; esperado ${cash_totals(register)["expected"]}')
            else: raise ValidationError('La operación de caja no es válida.')
            messages.success(request,'Operación de caja guardada correctamente.'); return redirect('cash_register')
        except Exception as e: messages.error(request,f'No se pudo guardar: {e}')
    totals=cash_totals(register) if register else None
    month_start=today.replace(day=1); monthly=[]
    for item in CashRegister.objects.filter(date__gte=month_start): monthly.append((item,cash_totals(item)))
    return render(request,'store/cash_register.html',{'register':register,'totals':totals,'monthly':monthly,'today':today})
def logout_view(request): logout(request); return redirect('login')
