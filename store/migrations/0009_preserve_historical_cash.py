from django.db import migrations


def preserve_closed_cash_history(apps,schema_editor):
    Sale=apps.get_model('store','Sale')
    Sale.objects.filter(void_reason__startswith='Anulada durante auditoría:').update(voided=False,void_reason='')


class Migration(migrations.Migration):
    dependencies=[('store','0008_consistency_audit_and_precision')]
    operations=[migrations.RunPython(preserve_closed_cash_history,migrations.RunPython.noop)]
