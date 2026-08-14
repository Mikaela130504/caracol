from django.contrib.auth import logout
from django.shortcuts import redirect
from django.utils import timezone
from .models import AuditLog, CashRegister, Setting

class CashOpeningMiddleware:
    EXEMPT_PREFIXES=('/login/','/salir/','/apertura-caja/','/static/','/media/')
    def __init__(self,get_response): self.get_response=get_response
    def __call__(self,request):
        if request.user.is_authenticated and not request.path.startswith(self.EXEMPT_PREFIXES):
            register=CashRegister.objects.filter(date=timezone.localdate()).first()
            if not register: return redirect('cash_opening')
        return self.get_response(request)

class AuditMiddleware:
    def __init__(self,get_response): self.get_response=get_response
    def __call__(self,request):
        if request.user.is_authenticated:
            now=timezone.now().timestamp(); last=request.session.get('_last_activity',now)
            try: minutes=(Setting.objects.first() or Setting()).inactivity_minutes
            except Exception: minutes=30
            if now-last > minutes*60: logout(request)
            else: request.session['_last_activity']=now
        response=self.get_response(request)
        if request.user.is_authenticated and request.method in ('POST','PUT','PATCH','DELETE'):
            try: AuditLog.objects.create(user=request.user,action=request.method,path=request.path,detail='Solicitud web registrada',ip=request.META.get('REMOTE_ADDR'))
            except Exception: pass
        return response
