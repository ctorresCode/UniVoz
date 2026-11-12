"""
Sesión que no se vence mientras la persona use UniVoz (como en Instagram).

Django, por defecto, vence la sesión SESSION_COOKIE_AGE después de iniciarla, aunque la persona entre
a diario: a todos les tocaba volver a iniciar sesión cada 2 semanas (en el iPhone se notaba más, porque
iOS cierra la app instalada y al abrirla de nuevo ya estaba vencida).

Aquí, una vez al día como mucho, se marca la sesión como usada: Django la vuelve a guardar y manda la
cookie con 90 días más. Solo se sale quien pase 90 días sin entrar (o cierre sesión, o borre los datos
del navegador). Una escritura al día por persona, no una por página.
"""
from django.utils import timezone

CLAVE = 'renovada'


class RenovarSesionMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        usuario = getattr(request, 'user', None)
        if usuario is not None and usuario.is_authenticated:
            hoy = timezone.localdate().isoformat()
            if request.session.get(CLAVE) != hoy:
                request.session[CLAVE] = hoy  # sesión modificada → se guarda con otros SESSION_COOKIE_AGE
        return self.get_response(request)
