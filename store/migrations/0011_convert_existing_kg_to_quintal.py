from decimal import Decimal
import re, unicodedata
from django.db import migrations


KG_PER_QUINTAL=Decimal('45.359237')

def automatic_code(Product,name,exclude_id):
    clean=unicodedata.normalize('NFKD',name).encode('ascii','ignore').decode().upper(); words=re.findall(r'[A-Z0-9]+',clean)
    prefix=(''.join(w[0] for w in words[:3]) if len(words)>1 else (words[0][:3] if words else 'PRO')).ljust(3,'X')
    used=Product.objects.filter(internal_code__startswith=f'{prefix}-').exclude(pk=exclude_id).values_list('internal_code',flat=True)
    numbers=[int(x.rsplit('-',1)[1]) for x in used if x.rsplit('-',1)[-1].isdigit()]
    return f'{prefix}-{max(numbers,default=0)+1:03d}'

def convert(apps,schema_editor):
    Product=apps.get_model('store','Product'); Movement=apps.get_model('store','InventoryMovement')
    for product in Product.objects.filter(unit='kg'):
        product.stock=(product.stock/KG_PER_QUINTAL).quantize(Decimal('.000001'))
        product.minimum_stock=(product.minimum_stock/KG_PER_QUINTAL).quantize(Decimal('.000001'))
        product.purchase_price=(product.purchase_price*KG_PER_QUINTAL).quantize(Decimal('.0001'))
        product.sale_price=(product.sale_price*KG_PER_QUINTAL).quantize(Decimal('.0001'))
        product.unit='quintal'; product.internal_code=automatic_code(Product,product.name,product.pk)
        product.save(update_fields=['stock','minimum_stock','purchase_price','sale_price','unit','internal_code'])
        for movement in Movement.objects.filter(product_id=product.pk):
            movement.quantity=(movement.quantity/KG_PER_QUINTAL).quantize(Decimal('.000001'))
            movement.stock_before=(movement.stock_before/KG_PER_QUINTAL).quantize(Decimal('.000001'))
            movement.stock_after=(movement.stock_after/KG_PER_QUINTAL).quantize(Decimal('.000001'))
            movement.save(update_fields=['quantity','stock_before','stock_after'])

class Migration(migrations.Migration):
    dependencies=[('store','0010_product_units_quintal')]
    operations=[migrations.RunPython(convert,migrations.RunPython.noop)]
