from django import template
from store.quantity_format import quantity_display

register=template.Library()

@register.filter
def stock_quantity(product): return quantity_display(product.stock,product.unit)

@register.filter
def quantity_with_unit(value,unit): return quantity_display(value,unit)
