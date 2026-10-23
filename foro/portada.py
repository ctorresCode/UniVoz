"""
Portada pública (foro/views.py bienvenida): lo que ve quien no tiene sesión, y lo que lee Google.

- Cifras reales (hilos, comentarios, mensajes, estudiantes), cada una solo si ya pasa de MINIMO_CIFRA.
- El marcador de la Guerra de Campus, que la portada vuelve a pedir cada minuto (/portada/guerra/).
"""
from django.contrib.auth.models import AnonymousUser
from django.core.cache import cache
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET

from foro.models import Hilo, Respuesta

MINIMO_CIFRA = 30
CLAVE_CIFRAS = 'portada:cifras'


def cifras():
    """[(número, texto)] de lo que ya se ve bien contado; lo que aún es poco no se enseña."""
    datos = cache.get(CLAVE_CIFRAS)
    if datos is None:
        from usuarios.models import Mensaje, UsuarioForo
        datos = [
            (Hilo.objects.filter(activo=True).count(), 'hilos'),
            (Respuesta.objects.filter(activo=True).count(), 'comentarios'),
            (Mensaje.objects.filter(eliminado=False, es_aviso=False).count(), 'mensajes por el chat'),
            (UsuarioForo.objects.filter(is_active=True).count(), 'estudiantes'),
        ]
        cache.set(CLAVE_CIFRAS, datos, 600)
    return [(n, texto) for n, texto in datos if n >= MINIMO_CIFRA][:3]


def guerra_publica():
    from foro.guerra import resumen
    return resumen(AnonymousUser())


@require_GET
def guerra_portada(request):
    """El podio de la portada, que se vuelve a pedir cada minuto (sin sesión)."""
    if request.headers.get('Sec-Fetch-Mode') == 'navigate':
        return redirect('inicio')
    return render(request, 'foro/partials/guerra_portada.html', {'guerra': guerra_publica()})
