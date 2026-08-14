from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies=[('store','0009_preserve_historical_cash')]
    operations=[migrations.AlterField(model_name='product',name='unit',field=models.CharField(choices=[('unidad','X unidad'),('libra','Libra'),('quintal','Quintal')],default='unidad',max_length=20))]
