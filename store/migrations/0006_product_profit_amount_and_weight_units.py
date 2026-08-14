from decimal import Decimal
from django.db import migrations, models
import django.core.validators


def initialize_profit(apps, schema_editor):
    Product=apps.get_model('store','Product')
    for product in Product.objects.all():
        product.profit_amount=max(product.sale_price-product.purchase_price,Decimal('0'))
        product.sale_price=product.purchase_price+product.profit_amount
        product.save(update_fields=['profit_amount','sale_price'])


class Migration(migrations.Migration):
    dependencies=[('store','0005_purchaseitem_entered_quantity_and_more')]
    operations=[
        migrations.AddField(model_name='product',name='profit_amount',field=models.DecimalField(decimal_places=2,default=0,max_digits=12,validators=[django.core.validators.MinValueValidator(0)])),
        migrations.AlterField(model_name='product',name='unit',field=models.CharField(choices=[('unidad','X unidad'),('libra','Libra'),('kg','Kilogramo')],default='unidad',max_length=20)),
        migrations.RunPython(initialize_profit,migrations.RunPython.noop),
    ]
