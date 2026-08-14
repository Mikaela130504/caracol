from django import forms
from .models import Product, Supplier

class StyledForm(forms.ModelForm):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        for f in self.fields.values(): f.widget.attrs.update({'class':'form-control form-control-lg'})

class ProductForm(StyledForm):
    supplier_name=forms.CharField(label='Proveedor',max_length=160,required=False,widget=forms.TextInput(attrs={'placeholder':'Escriba un proveedor nuevo o existente'}))
    def __init__(self,*args,user=None,**kwargs):
        super().__init__(*args,**kwargs)
        admin=bool(user and (user.is_superuser or user.groups.filter(name='Administrador').exists()))
        self.fields['unit'].choices=Product.UNIT_CHOICES
        if self.instance.pk:
            self.fields['supplier_name'].initial=self.instance.supplier.name if self.instance.supplier else ''
            self.fields.pop('stock',None)
            has_transactions=self.instance.saleitem_set.exists() or self.instance.purchaseitem_set.exists()
            if not admin or has_transactions: self.fields['unit'].disabled=True; self.fields['unit'].help_text='La unidad base está protegida. Miguel solo puede corregirla antes de la primera compra o venta.'
    def clean(self):
        data=super().clean(); unit=data.get('unit'); stock=data.get('stock'); minimum=data.get('minimum_stock')
        if unit=='unidad':
            if stock is not None and stock != stock.to_integral_value(): self.add_error('stock','Los productos por unidad deben tener una cantidad entera.')
            if minimum is not None and minimum != minimum.to_integral_value(): self.add_error('minimum_stock','El stock mínimo por unidad debe ser entero.')
        return data
    def save(self,commit=True):
        product=super().save(commit=False); name=self.cleaned_data.get('supplier_name','').strip()
        product.supplier=Supplier.objects.filter(name__iexact=name).first() if name else None
        if name and not product.supplier: product.supplier=Supplier.objects.create(name=name)
        if commit: product.save()
        return product
    class Meta:
        model=Product
        fields=['name','supplier_name','unit','stock','minimum_stock','purchase_price','sale_price']
        labels={'name':'Nombre del producto','unit':'Unidad del producto','stock':'Stock disponible','minimum_stock':'Mostrar alerta cuando el stock sea menor que','purchase_price':'Precio de compra','sale_price':'Precio de venta'}

class StockAdjustmentForm(forms.Form):
    counted_stock=forms.DecimalField(label='Cantidad física real contada',min_value=0,max_digits=15,decimal_places=6,widget=forms.NumberInput(attrs={'class':'form-control form-control-lg','step':'0.000001'}))
    reason=forms.CharField(label='Motivo obligatorio',max_length=250,widget=forms.Textarea(attrs={'class':'form-control','rows':3,'placeholder':'Ejemplo: conteo físico, producto dañado, pérdida o corrección autorizada'}))
    def __init__(self,*args,product=None,**kwargs): self.product=product; super().__init__(*args,**kwargs)
    def clean_counted_stock(self):
        value=self.cleaned_data['counted_stock']
        if self.product and self.product.unit=='unidad' and value!=value.to_integral_value(): raise forms.ValidationError('Los productos por unidad deben tener cantidades enteras.')
        return value
