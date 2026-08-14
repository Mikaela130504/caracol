from decimal import Decimal, ROUND_HALF_UP


def quantity_display(value, unit):
    value=Decimal(str(value or 0))
    sign='-' if value<0 else ''
    value=abs(value)
    if unit=='unidad':
        number=int(value.to_integral_value(rounding=ROUND_HALF_UP))
        return f'{sign}{number} unidad' if number==1 else f'{sign}{number} unidades'
    whole=int(value)
    fraction=value-Decimal(whole)
    if unit=='quintal':
        pounds=(fraction*100).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)
        if pounds==100: whole+=1; pounds=Decimal('0')
        pound_text=format(pounds,'f').rstrip('0').rstrip('.').replace('.',',')
        if whole==0 and pounds: return f'{sign}{pound_text} lb'
        return f'{sign}{whole} quintal' + ('es' if whole!=1 else '') + (f' {pound_text} lb' if pounds else '')
    if unit=='libra':
        ounces=(fraction*16).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)
        if ounces==16: whole+=1; ounces=Decimal('0')
        ounce_text=format(ounces,'f').rstrip('0').rstrip('.').replace('.',',')
        return f'{sign}{whole} lb' + (f' {ounce_text} oz' if ounces else '')
    return f'{sign}{format(value,"f")} {unit}'

def transaction_quantity_display(value,unit):
    value=Decimal(str(value or 0)); absolute=abs(value); text=format(absolute,'f').rstrip('0').rstrip('.').replace('.',',')
    if unit=='quintal' and absolute<1: return transaction_quantity_display(absolute*100,'libra')
    labels={'unidad':('unidad','unidades'),'libra':('libra','libras'),'quintal':('quintal','quintales')}
    singular,plural=labels.get(unit,(unit,unit)); label=singular if absolute==1 else plural
    return f'{text} {label}'
