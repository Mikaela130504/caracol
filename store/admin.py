from django.contrib import admin
from .models import *
for model in [Branch,Category,Supplier,Customer,Product,Purchase,PurchaseItem,Sale,SaleItem,CreditAccount,CreditPayment,InventoryMovement,Setting,AuditLog,CashRegister,CashExpense]: admin.site.register(model)
