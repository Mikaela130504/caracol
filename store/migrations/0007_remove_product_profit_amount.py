from django.db import migrations


def restore_manual_prices(apps,schema_editor):
    Product=apps.get_model('store','Product'); SaleItem=apps.get_model('store','SaleItem')
    for product in Product.objects.filter(profit_amount=0):
        last_item=SaleItem.objects.filter(product=product).order_by('-sale__date').first()
        if last_item:
            product.sale_price=last_item.unit_price
            product.save(update_fields=['sale_price'])

class Migration(migrations.Migration):
    dependencies=[('store','0006_product_profit_amount_and_weight_units')]
    operations=[migrations.RunPython(restore_manual_prices,migrations.RunPython.noop),migrations.RemoveField(model_name='product',name='profit_amount')]
