from decimal import Decimal
from django.conf import settings
from django.db import migrations, models
import django.core.validators
import django.db.models.deletion


def snapshot_units_and_void_corrected_fractional_sales(apps,schema_editor):
    SaleItem=apps.get_model('store','SaleItem'); PurchaseItem=apps.get_model('store','PurchaseItem'); Movement=apps.get_model('store','InventoryMovement')
    for item in SaleItem.objects.select_related('product','sale'):
        item.base_unit='unidad' if item.transaction_unit=='unidad' else item.product.unit
        item.save(update_fields=['base_unit'])
    for item in PurchaseItem.objects.select_related('product'):
        item.base_unit='unidad' if item.transaction_unit=='unidad' else item.product.unit; item.save(update_fields=['base_unit'])


class Migration(migrations.Migration):
    dependencies=[('store','0007_remove_product_profit_amount')]
    operations=[
        migrations.AddField(model_name='purchase',name='void_reason',field=models.CharField(blank=True,max_length=250)),
        migrations.AddField(model_name='purchase',name='voided',field=models.BooleanField(default=False)),
        migrations.AddField(model_name='purchase',name='voided_at',field=models.DateTimeField(blank=True,null=True)),
        migrations.AddField(model_name='purchase',name='voided_by',field=models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.PROTECT,related_name='purchases_voided',to=settings.AUTH_USER_MODEL)),
        migrations.AddField(model_name='purchaseitem',name='base_unit',field=models.CharField(default='unidad',max_length=20)),
        migrations.AddField(model_name='sale',name='void_reason',field=models.CharField(blank=True,max_length=250)),
        migrations.AddField(model_name='sale',name='voided_at',field=models.DateTimeField(blank=True,null=True)),
        migrations.AddField(model_name='sale',name='voided_by',field=models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.PROTECT,related_name='sales_voided',to=settings.AUTH_USER_MODEL)),
        migrations.AddField(model_name='saleitem',name='base_unit',field=models.CharField(default='unidad',max_length=20)),
        migrations.AlterField(model_name='product',name='stock',field=models.DecimalField(decimal_places=6,default=0,max_digits=15,validators=[django.core.validators.MinValueValidator(0)])),
        migrations.AlterField(model_name='product',name='minimum_stock',field=models.DecimalField(decimal_places=6,default=5,max_digits=15,validators=[django.core.validators.MinValueValidator(0)])),
        migrations.AlterField(model_name='product',name='purchase_price',field=models.DecimalField(decimal_places=4,max_digits=12,validators=[django.core.validators.MinValueValidator(0)])),
        migrations.AlterField(model_name='product',name='sale_price',field=models.DecimalField(decimal_places=4,max_digits=12,validators=[django.core.validators.MinValueValidator(0)])),
        migrations.AlterField(model_name='purchaseitem',name='quantity',field=models.DecimalField(decimal_places=6,max_digits=15,validators=[django.core.validators.MinValueValidator(Decimal('0.000001'))])),
        migrations.AlterField(model_name='purchaseitem',name='entered_quantity',field=models.DecimalField(blank=True,decimal_places=6,max_digits=15,null=True)),
        migrations.AlterField(model_name='purchaseitem',name='unit_cost',field=models.DecimalField(decimal_places=4,max_digits=12,validators=[django.core.validators.MinValueValidator(0)])),
        migrations.AlterField(model_name='purchaseitem',name='normalized_unit_cost',field=models.DecimalField(blank=True,decimal_places=6,max_digits=12,null=True)),
        migrations.AlterField(model_name='saleitem',name='quantity',field=models.DecimalField(decimal_places=6,max_digits=15)),
        migrations.AlterField(model_name='saleitem',name='entered_quantity',field=models.DecimalField(blank=True,decimal_places=6,max_digits=15,null=True)),
        migrations.AlterField(model_name='saleitem',name='unit_price',field=models.DecimalField(decimal_places=4,max_digits=12)),
        migrations.AlterField(model_name='saleitem',name='unit_cost',field=models.DecimalField(decimal_places=4,max_digits=12)),
        migrations.AlterField(model_name='inventorymovement',name='quantity',field=models.DecimalField(decimal_places=6,max_digits=15)),
        migrations.AlterField(model_name='inventorymovement',name='stock_before',field=models.DecimalField(decimal_places=6,max_digits=15)),
        migrations.AlterField(model_name='inventorymovement',name='stock_after',field=models.DecimalField(decimal_places=6,max_digits=15)),
        migrations.RunPython(snapshot_units_and_void_corrected_fractional_sales,migrations.RunPython.noop),
    ]
