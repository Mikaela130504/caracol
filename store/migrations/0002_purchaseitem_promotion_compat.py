from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [('store', '0001_initial')]

    operations = [
        migrations.RunSQL(
            sql="ALTER TABLE store_purchaseitem ADD COLUMN IF NOT EXISTS promotion varchar(250) NOT NULL DEFAULT '';",
            reverse_sql="ALTER TABLE store_purchaseitem DROP COLUMN IF EXISTS promotion;",
        ),
    ]
