from django.contrib import admin
from .models import *
for model in [Branch,Category,Supplier,Product,Purchase,PurchaseItem,Sale,SaleItem,InventoryMovement,Setting,AuditLog,CashRegister,CashExpense]: admin.site.register(model)
