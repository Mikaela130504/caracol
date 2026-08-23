from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
import json
from decimal import Decimal
from django.test import TestCase, Client
from django.urls import reverse
from .models import Branch, Category, Supplier, Product, InventoryMovement, CashRegister, CreditAccount, CreditPayment
from .services import create_sale, create_purchase, void_sale, void_purchase, record_credit_payment, void_credit_payment
from .views import cash_totals
from .quantity_format import quantity_display

class QuantityDisplayTests(TestCase):
    def test_quintals_are_split_into_quintals_and_pounds(self): self.assertEqual(quantity_display(Decimal('1.25'),'quintal'),'1 quintal 25 lb')
    def test_units_never_show_decimals(self): self.assertEqual(quantity_display(Decimal('40.000'),'unidad'),'40 unidades')
    def test_pounds_are_split_into_pounds_and_ounces(self): self.assertEqual(quantity_display(Decimal('5.500'),'libra'),'5 lb 8 oz')

class TransactionTests(TestCase):
    def setUp(self):
        self.user=User.objects.create_user('cashier',password='safe-pass'); self.branch=Branch.objects.create(name='Matriz'); self.cat=Category.objects.create(name='General'); self.supplier=Supplier.objects.create(name='Proveedor'); self.product=Product.objects.create(internal_code='P1',name='Producto',category=self.cat,supplier=self.supplier,stock=10,minimum_stock=2,purchase_price=1,sale_price=2)
    def test_purchase_increases_stock_and_records_movement(self):
        create_purchase(self.user,self.supplier,[{'product_id':self.product.id,'quantity':5,'unit_cost':1.2}]); self.product.refresh_from_db(); self.assertEqual(self.product.stock,15); self.assertEqual(InventoryMovement.objects.filter(type='PURCHASE').count(),1)
    def test_sale_decreases_stock_and_records_profit_cost(self):
        sale=create_sale(self.user,[{'product_id':self.product.id,'quantity':2}],paid=5); self.product.refresh_from_db(); self.assertEqual(self.product.stock,8); self.assertEqual(sale.total,4); self.assertEqual(InventoryMovement.objects.filter(type='SALE').count(),1)
    def test_sale_rejects_insufficient_stock(self):
        with self.assertRaises(ValidationError): create_sale(self.user,[{'product_id':self.product.id,'quantity':99}],paid=200)
    def test_unit_product_rejects_fractional_sale_and_purchase(self):
        with self.assertRaises(ValidationError): create_sale(self.user,[{'product_id':self.product.id,'quantity':Decimal('0.4'),'unit':'unidad'}],paid=2)
        with self.assertRaises(ValidationError): create_purchase(self.user,self.supplier,[{'product_id':self.product.id,'quantity':Decimal('0.4'),'unit':'unidad','unit_cost':1}])
    def test_unit_product_rejects_weight_units(self):
        with self.assertRaises(ValidationError): create_sale(self.user,[{'product_id':self.product.id,'quantity':1,'unit':'libra'}],paid=2)
    def test_quintal_purchase_converts_to_pounds(self):
        self.product.stock=0; self.product.purchase_price=0; self.product.unit='libra'; self.product.save()
        purchase=create_purchase(self.user,self.supplier,[{'product_id':self.product.id,'quantity':1,'unit':'quintal','unit_cost':80}]); self.product.refresh_from_db(); item=purchase.items.get()
        self.assertEqual(self.product.stock,Decimal('100')); self.assertEqual(item.entered_quantity,1); self.assertEqual(item.quantity,Decimal('100')); self.assertEqual(item.subtotal,Decimal('80'))
    def test_pound_sale_converts_to_quintals(self):
        self.product.stock=10; self.product.unit='quintal'; self.product.sale_price=100; self.product.save()
        sale=create_sale(self.user,[{'product_id':self.product.id,'quantity':Decimal('20'),'unit':'libra'}],paid=20); self.product.refresh_from_db(); item=sale.items.get()
        self.assertEqual(self.product.stock,Decimal('9.8')); self.assertEqual(sale.total,Decimal('20')); self.assertEqual(item.quantity,Decimal('0.2'))
    def test_duplicate_sale_lines_cannot_exceed_combined_stock(self):
        with self.assertRaises(ValidationError): create_sale(self.user,[{'product_id':self.product.id,'quantity':6},{'product_id':self.product.id,'quantity':6}],paid=24)
        self.product.refresh_from_db(); self.assertEqual(self.product.stock,10)
    def test_empty_documents_are_rejected(self):
        with self.assertRaises(ValidationError): create_sale(self.user,[],paid=0)
        with self.assertRaises(ValidationError): create_purchase(self.user,self.supplier,[])
    def test_zero_purchase_quantity_is_validation_error(self):
        with self.assertRaises(ValidationError): create_purchase(self.user,self.supplier,[{'product_id':self.product.id,'quantity':0,'unit_cost':1}])
    def test_purchase_uses_weighted_average_cost(self):
        create_purchase(self.user,self.supplier,[{'product_id':self.product.id,'quantity':10,'unit':'unidad','unit_cost':3}]); self.product.refresh_from_db(); self.assertEqual(self.product.purchase_price,Decimal('2.00'))
    def test_purchase_keeps_manually_entered_sale_price(self):
        create_purchase(self.user,self.supplier,[{'product_id':self.product.id,'quantity':10,'unit':'unidad','unit_cost':3}]); self.product.refresh_from_db()
        self.assertEqual(self.product.purchase_price,Decimal('2.00')); self.assertEqual(self.product.sale_price,Decimal('2.00'))
    def test_void_sale_restores_stock_and_keeps_history(self):
        sale=create_sale(self.user,[{'product_id':self.product.id,'quantity':2}],paid=4); void_sale(self.user,sale,'Error de digitación'); self.product.refresh_from_db(); sale.refresh_from_db()
        self.assertEqual(self.product.stock,10); self.assertTrue(sale.voided); self.assertEqual(InventoryMovement.objects.filter(reference=f'ANULA-VENTA-{sale.id}').count(),1)
    def test_void_purchase_removes_stock(self):
        purchase=create_purchase(self.user,self.supplier,[{'product_id':self.product.id,'quantity':2,'unit_cost':1}]); void_purchase(self.user,purchase,'Factura duplicada'); self.product.refresh_from_db(); purchase.refresh_from_db()
        self.assertEqual(self.product.stock,10); self.assertTrue(purchase.voided)

class PermissionTests(TestCase):
    def setUp(self):
        self.admin=User.objects.create_superuser('Miguel Parrales',password='130504')
        self.employee=User.objects.create_user('Rosa',password='1234')
        CashRegister.objects.create(date=__import__('django.utils.timezone',fromlist=['localdate']).localdate(),opening_cash=0,opened_by=self.admin)
    def test_employee_cannot_open_movements_or_reports(self):
        self.client.force_login(self.employee)
        self.assertEqual(self.client.get(reverse('movements')).status_code,302)
        self.assertEqual(self.client.get(reverse('reports')).status_code,302)
        self.assertEqual(self.client.get(reverse('supplier_comparison')).status_code,302)
        self.assertEqual(self.client.get(reverse('cash_register')).status_code,302)
    def test_admin_can_open_restricted_pages(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse('movements')).status_code,200)
        self.assertEqual(self.client.get(reverse('reports')).status_code,200)
        self.assertEqual(self.client.get(reverse('cash_register')).status_code,200)
    def test_logout_returns_to_login(self):
        self.client.force_login(self.admin); response=self.client.get(reverse('logout'))
        self.assertRedirects(response,reverse('login')); self.assertNotIn('_auth_user_id',self.client.session)

class CashOpeningRequirementTests(TestCase):
    def setUp(self): self.user=User.objects.create_user('Rosa',password='1234'); self.client.force_login(self.user)
    def test_operations_redirect_to_opening_until_cash_is_open(self):
        self.assertRedirects(self.client.get(reverse('pos')),reverse('cash_opening'))
        self.assertRedirects(self.client.get(reverse('products')),reverse('cash_opening'))
    def test_opening_cash_unlocks_system(self):
        response=self.client.post(reverse('cash_opening'),{'opening_cash':'25.50'})
        self.assertRedirects(response,reverse('dashboard')); self.assertEqual(CashRegister.objects.get().opening_cash,Decimal('25.50'))
        self.assertEqual(self.client.get(reverse('pos')).status_code,200)
    def test_closed_cash_does_not_block_operations_temporarily(self):
        register=CashRegister.objects.create(date=__import__('django.utils.timezone',fromlist=['localdate']).localdate(),opening_cash=10,opened_by=self.user,closed_by=self.user,closed_at=__import__('django.utils.timezone',fromlist=['now']).now())
        self.assertTrue(register.is_closed); self.assertEqual(self.client.get(reverse('pos')).status_code,200)

class InventoryWorkflowTests(TestCase):
    def setUp(self):
        self.rosa=User.objects.create_user('Rosa inventario',password='1234'); Branch.objects.create(name='Matriz'); CashRegister.objects.create(date=__import__('django.utils.timezone',fromlist=['localdate']).localdate(),opening_cash=0,opened_by=self.rosa); self.client.force_login(self.rosa)
    def test_rosa_creates_product_with_automatic_code_and_new_supplier(self):
        response=self.client.post(reverse('product_new'),{'name':'Arroz premium','supplier_name':'Proveedor nuevo','unit':'quintal','stock':'2','minimum_stock':'0.5','purchase_price':'40','sale_price':'50'})
        self.assertRedirects(response,reverse('products')); product=Product.objects.get(name='Arroz premium')
        self.assertRegex(product.internal_code,r'^APX-\d{3}$'); self.assertEqual(product.supplier.name,'Proveedor nuevo'); self.assertEqual(product.unit,'quintal')

class CreditPortfolioTests(TestCase):
    def setUp(self):
        self.user=User.objects.create_user('Rosa',password='1234'); self.branch=Branch.objects.create(name='Matriz'); self.category=Category.objects.create(name='General'); self.product=Product.objects.create(internal_code='ARR-001',name='Arroz',category=self.category,stock=5,unit='quintal',minimum_stock=1,purchase_price=80,sale_price=100); self.register=CashRegister.objects.create(date=__import__('django.utils.timezone',fromlist=['localdate']).localdate(),opening_cash=20,opened_by=self.user)
    def credit_sale(self,paid='10',method='cash'):
        return create_sale(self.user,[{'product_id':self.product.id,'quantity':'0.5','unit':'quintal'}],customer='Productor Uno',paid=paid,credit=True,customer_phone='0999999999',initial_payment_method=method)
    def test_credit_sale_creates_account_and_reduces_inventory(self):
        sale=self.credit_sale(); account=CreditAccount.objects.get(sale=sale); self.product.refresh_from_db()
        self.assertEqual(sale.payment_type,'credit'); self.assertEqual(sale.total,Decimal('50')); self.assertEqual(account.balance,Decimal('40')); self.assertEqual(self.product.stock,Decimal('4.5'))
    def test_partial_payments_reduce_balance_and_reject_overpayment(self):
        account=self.credit_sale().credit_account; payment=record_credit_payment(self.user,account,'15','cash','REC-1'); account.refresh_from_db()
        self.assertEqual(payment.amount,Decimal('15')); self.assertEqual(account.balance,Decimal('25'))
        with self.assertRaises(ValidationError): record_credit_payment(self.user,account,'30')
    def test_void_payment_restores_balance(self):
        account=self.credit_sale().credit_account; payment=record_credit_payment(self.user,account,'15'); void_credit_payment(self.user,payment,'Registro duplicado'); account.refresh_from_db(); payment.refresh_from_db()
        self.assertEqual(account.balance,Decimal('40')); self.assertTrue(payment.voided)
    def test_cash_register_counts_only_cash_credit_collections(self):
        cash_account=self.credit_sale(paid='10',method='cash').credit_account; transfer_account=create_sale(self.user,[{'product_id':self.product.id,'quantity':'0.5','unit':'quintal'}],customer='Productor Dos',paid='10',credit=True,initial_payment_method='transfer').credit_account
        record_credit_payment(self.user,cash_account,'5','cash'); record_credit_payment(self.user,transfer_account,'5','transfer')
        totals=cash_totals(self.register)
        self.assertEqual(totals['received'],Decimal('10')); self.assertEqual(totals['credit_collections'],Decimal('5')); self.assertEqual(totals['expected'],Decimal('35'))
    def test_portfolio_page_is_available_to_employee(self):
        self.credit_sale(); self.client.force_login(self.user); response=self.client.get(reverse('portfolio'))
        self.assertEqual(response.status_code,200); self.assertContains(response,'Productor Uno'); self.assertContains(response,'$40,00')

class ApiCsrfTests(TestCase):
    def setUp(self):
        self.user=User.objects.create_user('Rosa',password='1234'); Branch.objects.create(name='Matriz'); category=Category.objects.create(name='General'); self.supplier=Supplier.objects.create(name='Proveedor real'); self.product=Product.objects.create(internal_code='PRO-001',name='Producto real',category=category,supplier=self.supplier,stock=10,minimum_stock=2,purchase_price=1,sale_price=2); CashRegister.objects.create(date=__import__('django.utils.timezone',fromlist=['localdate']).localdate(),opening_cash=0,opened_by=self.user); self.client=Client(enforce_csrf_checks=True); self.client.login(username='Rosa',password='1234')
    def token(self,url):
        self.assertEqual(self.client.get(url).status_code,200)
        return self.client.cookies['csrftoken'].value
    def test_sale_endpoint_accepts_ajax_csrf_token(self):
        token=self.token(reverse('pos')); response=self.client.post(reverse('sale_create'),data=json.dumps({'lines':[{'product_id':self.product.id,'quantity':1}],'paid':2}),content_type='application/json',HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code,200); self.assertTrue(response.json()['ok'])
    def test_purchase_endpoint_accepts_ajax_csrf_token(self):
        token=self.token(reverse('purchases')); response=self.client.post(reverse('purchase_create'),data=json.dumps({'supplier':'Proveedor real','lines':[{'product_id':self.product.id,'quantity':2,'unit_cost':1,'promotion':''}]}),content_type='application/json',HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code,200); self.assertTrue(response.json()['ok'])

class ExportAndCashTests(TestCase):
    def setUp(self): self.admin=User.objects.create_superuser('Miguel Parrales',password='130504'); self.client.force_login(self.admin); CashRegister.objects.create(date=__import__('django.utils.timezone',fromlist=['localdate']).localdate(),opening_cash=0,opened_by=self.admin)
    def test_inventory_export_is_valid_xlsx_download(self):
        response=self.client.get(reverse('export_inventory'))
        self.assertEqual(response.status_code,200); self.assertEqual(response['Content-Type'],'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'); self.assertIn('.xlsx',response['Content-Disposition']); self.assertEqual(response.content[:2],b'PK')
    def test_cash_register_open_expense_and_close(self):
        register=CashRegister.objects.get(); register.opening_cash=100; register.save(update_fields=['opening_cash']); self.assertEqual(register.opening_cash,100)
        self.client.post(reverse('cash_register'),{'action':'expense','concept':'Transporte','amount':'5.00'}); self.assertEqual(register.expenses.count(),1)
        self.client.post(reverse('cash_register'),{'action':'close','counted_cash':'95.00','notes':'Cuadra'}); register.refresh_from_db(); self.assertTrue(register.is_closed); self.assertEqual(register.counted_cash,95)
    def test_only_purchases_paid_from_cash_reduce_expected_cash(self):
        branch=Branch.objects.create(name='Matriz'); category=Category.objects.create(name='General'); supplier=Supplier.objects.create(name='Proveedor'); product=Product.objects.create(internal_code='P-1',name='Producto',category=category,stock=0,purchase_price=1,sale_price=2)
        register=CashRegister.objects.get(); register.opening_cash=100; register.save(update_fields=['opening_cash'])
        create_purchase(self.admin,supplier,[{'product_id':product.id,'quantity':10,'unit_cost':1}],paid_from_cash=False)
        create_purchase(self.admin,supplier,[{'product_id':product.id,'quantity':5,'unit_cost':1}],paid_from_cash=True)
        totals=cash_totals(register); self.assertEqual(totals['purchases_total'],5); self.assertEqual(totals['expected'],95)
