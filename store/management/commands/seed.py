from django.core.management.base import BaseCommand
from django.contrib.auth.models import User, Group
from store.models import Branch, Category, Supplier, Product, Setting
class Command(BaseCommand):
    help='Crea configuración, usuarios y datos iniciales sin duplicar'
    def handle(self,*args,**kwargs):
        admin_group,_=Group.objects.get_or_create(name='Administrador'); employee_group,_=Group.objects.get_or_create(name='Empleada')
        User.objects.filter(username__in=['admin','empleado']).update(is_active=False)
        admin,created=User.objects.get_or_create(username='Miguel Parrales',defaults={'first_name':'Miguel Parrales','is_staff':True,'is_superuser':True})
        if created: admin.set_password('130504')
        admin.first_name='Miguel Parrales'; admin.is_staff=True; admin.is_superuser=True; admin.is_active=True; admin.save(); admin.groups.add(admin_group)
        emp,created=User.objects.get_or_create(username='Rosa',defaults={'first_name':'Rosa'})
        if created: emp.set_password('1234')
        emp.first_name='Rosa'; emp.is_staff=False; emp.is_superuser=False; emp.is_active=True; emp.save(); emp.groups.add(employee_group)
        Branch.objects.get_or_create(name='Matriz')
        cfg=Setting.objects.first()
        if not cfg or cfg.business_name in ('Mi Tienda','Tienda de Abarrotes Miguel Parrales'):
            sample_codes=['ARR-001','AZU-001','ACE-001','ATU-001','LEC-001']
            Product.objects.filter(internal_code__in=sample_codes,supplier__name='Proveedor general').update(active=False)
        if not cfg: cfg=Setting.objects.create(business_name='El Caracol')
        else: cfg.business_name='El Caracol'; cfg.tax_percent=0; cfg.save(update_fields=['business_name','tax_percent'])
        Category.objects.get_or_create(name='General')
        self.stdout.write(self.style.SUCCESS('Datos iniciales listos'))
