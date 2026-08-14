from .models import Setting
def settings_context(request):
    try: config=Setting.objects.first()
    except Exception: config=None
    admin_view=request.user.is_authenticated and (request.user.is_superuser or request.user.groups.filter(name='Administrador').exists())
    return {'shop_settings':config,'admin_view':admin_view}
