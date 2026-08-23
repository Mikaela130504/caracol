from decimal import Decimal
from django.contrib.auth.models import User
from django.core.validators import MinValueValidator
from django.db import models

class Branch(models.Model):
    name=models.CharField(max_length=120,default='Matriz'); address=models.CharField(max_length=250,blank=True); active=models.BooleanField(default=True)
    def __str__(self): return self.name

class Category(models.Model):
    name=models.CharField(max_length=100,unique=True); active=models.BooleanField(default=True)
    def __str__(self): return self.name

class Supplier(models.Model):
    name=models.CharField(max_length=160); phone=models.CharField(max_length=30,blank=True); address=models.CharField(max_length=250,blank=True); notes=models.TextField(blank=True); active=models.BooleanField(default=True)
    def __str__(self): return self.name

class Customer(models.Model):
    name=models.CharField(max_length=160); identification=models.CharField(max_length=30,blank=True); phone=models.CharField(max_length=30,blank=True); address=models.CharField(max_length=250,blank=True); notes=models.TextField(blank=True); active=models.BooleanField(default=True); created_at=models.DateTimeField(auto_now_add=True)
    class Meta: ordering=['name']; indexes=[models.Index(fields=['name']),models.Index(fields=['identification'])]
    def __str__(self): return self.name

class Product(models.Model):
    UNIT_CHOICES=[('unidad','X unidad'),('libra','Libra'),('quintal','Quintal')]
    internal_code=models.CharField(max_length=40,unique=True); barcode=models.CharField(max_length=80,blank=True,null=True,unique=True); name=models.CharField(max_length=160); category=models.ForeignKey(Category,on_delete=models.PROTECT); description=models.TextField(blank=True); brand=models.CharField(max_length=100,blank=True); unit=models.CharField(max_length=20,choices=UNIT_CHOICES,default='unidad'); stock=models.DecimalField(max_digits=15,decimal_places=6,default=0,validators=[MinValueValidator(0)]); minimum_stock=models.DecimalField(max_digits=15,decimal_places=6,default=5,validators=[MinValueValidator(0)]); purchase_price=models.DecimalField(max_digits=12,decimal_places=4,validators=[MinValueValidator(0)]); sale_price=models.DecimalField(max_digits=12,decimal_places=4,validators=[MinValueValidator(0)]); supplier=models.ForeignKey(Supplier,on_delete=models.PROTECT,null=True,blank=True); active=models.BooleanField(default=True); created_at=models.DateTimeField(auto_now_add=True); updated_at=models.DateTimeField(auto_now=True)
    class Meta: ordering=['name']; indexes=[models.Index(fields=['name']),models.Index(fields=['barcode'])]
    @property
    def unit_profit(self): return self.sale_price-self.purchase_price
    @property
    def stock_status(self): return 'out' if self.stock<=0 else ('low' if self.stock<self.minimum_stock else 'ok')
    def __str__(self): return self.name

class Purchase(models.Model):
    date=models.DateTimeField(auto_now_add=True); supplier=models.ForeignKey(Supplier,on_delete=models.PROTECT); user=models.ForeignKey(User,on_delete=models.PROTECT); branch=models.ForeignKey(Branch,on_delete=models.PROTECT); notes=models.TextField(blank=True); total=models.DecimalField(max_digits=14,decimal_places=2,default=0); paid_from_cash=models.BooleanField(default=False); voided=models.BooleanField(default=False); voided_at=models.DateTimeField(null=True,blank=True); voided_by=models.ForeignKey(User,on_delete=models.PROTECT,null=True,blank=True,related_name='purchases_voided'); void_reason=models.CharField(max_length=250,blank=True)

class PurchaseItem(models.Model):
    purchase=models.ForeignKey(Purchase,on_delete=models.CASCADE,related_name='items'); product=models.ForeignKey(Product,on_delete=models.PROTECT); quantity=models.DecimalField(max_digits=15,decimal_places=6,validators=[MinValueValidator(Decimal('0.000001'))]); entered_quantity=models.DecimalField(max_digits=15,decimal_places=6,null=True,blank=True); transaction_unit=models.CharField(max_length=20,default='unidad'); base_unit=models.CharField(max_length=20,default='unidad'); unit_cost=models.DecimalField(max_digits=12,decimal_places=4,validators=[MinValueValidator(0)]); normalized_unit_cost=models.DecimalField(max_digits=12,decimal_places=6,null=True,blank=True); promotion=models.CharField(max_length=250,blank=True); subtotal=models.DecimalField(max_digits=14,decimal_places=2)

class Sale(models.Model):
    PAYMENT_TYPES=[('cash','Contado'),('credit','Crédito')]
    date=models.DateTimeField(auto_now_add=True); user=models.ForeignKey(User,on_delete=models.PROTECT); branch=models.ForeignKey(Branch,on_delete=models.PROTECT); customer=models.CharField(max_length=160,blank=True); payment_type=models.CharField(max_length=10,choices=PAYMENT_TYPES,default='cash'); subtotal=models.DecimalField(max_digits=14,decimal_places=2); tax=models.DecimalField(max_digits=14,decimal_places=2,default=0); total=models.DecimalField(max_digits=14,decimal_places=2); paid=models.DecimalField(max_digits=14,decimal_places=2); change=models.DecimalField(max_digits=14,decimal_places=2,default=0); voided=models.BooleanField(default=False); voided_at=models.DateTimeField(null=True,blank=True); voided_by=models.ForeignKey(User,on_delete=models.PROTECT,null=True,blank=True,related_name='sales_voided'); void_reason=models.CharField(max_length=250,blank=True)

class SaleItem(models.Model):
    sale=models.ForeignKey(Sale,on_delete=models.CASCADE,related_name='items'); product=models.ForeignKey(Product,on_delete=models.PROTECT); quantity=models.DecimalField(max_digits=15,decimal_places=6); entered_quantity=models.DecimalField(max_digits=15,decimal_places=6,null=True,blank=True); transaction_unit=models.CharField(max_length=20,default='unidad'); base_unit=models.CharField(max_length=20,default='unidad'); unit_price=models.DecimalField(max_digits=12,decimal_places=4); unit_cost=models.DecimalField(max_digits=12,decimal_places=4); subtotal=models.DecimalField(max_digits=14,decimal_places=2)

class CreditAccount(models.Model):
    INITIAL_METHODS=[('cash','Efectivo'),('transfer','Transferencia'),('other','Otro')]
    sale=models.OneToOneField(Sale,on_delete=models.PROTECT,related_name='credit_account'); customer=models.ForeignKey(Customer,on_delete=models.PROTECT,related_name='credit_accounts'); original_amount=models.DecimalField(max_digits=14,decimal_places=2,validators=[MinValueValidator(Decimal('0.01'))]); initial_payment=models.DecimalField(max_digits=14,decimal_places=2,default=0,validators=[MinValueValidator(0)]); initial_payment_method=models.CharField(max_length=12,choices=INITIAL_METHODS,default='cash'); balance=models.DecimalField(max_digits=14,decimal_places=2,validators=[MinValueValidator(0)]); due_date=models.DateField(null=True,blank=True); notes=models.TextField(blank=True); created_at=models.DateTimeField(auto_now_add=True)
    class Meta: ordering=['-created_at']
    @property
    def status(self):
        from django.utils import timezone
        if self.sale.voided: return 'cancelled'
        if self.balance<=0: return 'paid'
        if self.due_date and self.due_date<timezone.localdate(): return 'overdue'
        return 'pending'
    @property
    def status_label(self): return {'cancelled':'Anulada','paid':'Pagada','overdue':'Vencida','pending':'Pendiente'}[self.status]

class CreditPayment(models.Model):
    METHODS=[('cash','Efectivo'),('transfer','Transferencia'),('other','Otro')]
    account=models.ForeignKey(CreditAccount,on_delete=models.PROTECT,related_name='payments'); amount=models.DecimalField(max_digits=14,decimal_places=2,validators=[MinValueValidator(Decimal('0.01'))]); method=models.CharField(max_length=12,choices=METHODS,default='cash'); reference=models.CharField(max_length=100,blank=True); notes=models.CharField(max_length=250,blank=True); received_by=models.ForeignKey(User,on_delete=models.PROTECT,related_name='credit_payments_received'); paid_at=models.DateTimeField(auto_now_add=True); voided=models.BooleanField(default=False); voided_at=models.DateTimeField(null=True,blank=True); voided_by=models.ForeignKey(User,on_delete=models.PROTECT,null=True,blank=True,related_name='credit_payments_voided'); void_reason=models.CharField(max_length=250,blank=True)
    class Meta: ordering=['-paid_at']

class InventoryMovement(models.Model):
    TYPES=[('PURCHASE','Compra'),('SALE','Venta'),('ADJUSTMENT','Ajuste'),('DAMAGE','Dañado'),('LOSS','Pérdida'),('RETURN','Devolución')]
    product=models.ForeignKey(Product,on_delete=models.PROTECT); branch=models.ForeignKey(Branch,on_delete=models.PROTECT); type=models.CharField(max_length=20,choices=TYPES); quantity=models.DecimalField(max_digits=15,decimal_places=6); stock_before=models.DecimalField(max_digits=15,decimal_places=6); stock_after=models.DecimalField(max_digits=15,decimal_places=6); reference=models.CharField(max_length=80,blank=True); notes=models.TextField(blank=True); user=models.ForeignKey(User,on_delete=models.PROTECT); created_at=models.DateTimeField(auto_now_add=True)
    class Meta: ordering=['-created_at']

class Setting(models.Model):
    business_name=models.CharField(max_length=160,default='Mi Tienda'); logo=models.ImageField(upload_to='logos/',blank=True); address=models.CharField(max_length=250,blank=True); phone=models.CharField(max_length=30,blank=True); currency=models.CharField(max_length=8,default='USD'); tax_percent=models.DecimalField(max_digits=5,decimal_places=2,default=0); default_minimum_stock=models.DecimalField(max_digits=12,decimal_places=3,default=5); inactivity_minutes=models.PositiveIntegerField(default=30); primary_color=models.CharField(max_length=7,default='#2563eb')

class AuditLog(models.Model):
    user=models.ForeignKey(User,on_delete=models.SET_NULL,null=True); action=models.CharField(max_length=20); path=models.CharField(max_length=300); detail=models.TextField(blank=True); ip=models.GenericIPAddressField(null=True); created_at=models.DateTimeField(auto_now_add=True)
    class Meta: ordering=['-created_at']

class CashRegister(models.Model):
    date=models.DateField(unique=True)
    opening_cash=models.DecimalField(max_digits=14,decimal_places=2,validators=[MinValueValidator(0)])
    counted_cash=models.DecimalField(max_digits=14,decimal_places=2,null=True,blank=True,validators=[MinValueValidator(0)])
    opened_by=models.ForeignKey(User,on_delete=models.PROTECT,related_name='cash_registers_opened')
    closed_by=models.ForeignKey(User,on_delete=models.PROTECT,related_name='cash_registers_closed',null=True,blank=True)
    opened_at=models.DateTimeField(auto_now_add=True)
    closed_at=models.DateTimeField(null=True,blank=True)
    notes=models.TextField(blank=True)
    class Meta: ordering=['-date']
    @property
    def is_closed(self): return self.closed_at is not None

class CashExpense(models.Model):
    register=models.ForeignKey(CashRegister,on_delete=models.PROTECT,related_name='expenses')
    concept=models.CharField(max_length=180)
    amount=models.DecimalField(max_digits=14,decimal_places=2,validators=[MinValueValidator(Decimal('0.01'))])
    user=models.ForeignKey(User,on_delete=models.PROTECT)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta: ordering=['-created_at']
