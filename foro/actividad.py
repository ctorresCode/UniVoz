"""
Datos para el panel de estadísticas (solo el admin los ve, ver foro/estadisticas.py).

  * ActividadDiaria: qué personas entraron cada día. Se escribe como mucho una vez por persona y
    día (la caché evita tocar la base de datos en cada petición).
  * Visitantes sin cuenta: cuántas personas distintas ven la portada, el login o el registro cada
    día y de dónde llegan (Instagram, TikTok, Google...). Se usa una cookie propia con un número al
    azar, solo para no contar dos veces a la misma persona en el día; nunca sale de UniVoz.
  * ContadorDiario guarda solo totales por día: ningún dato personal.
"""
import logging
import secrets
from urllib.parse import urlparse

from django.conf import settings
from django.core.cache import cache
from django.db import IntegrityError
from django.db.models import F
from django.utils import timezone

logger = logging.getLogger(__name__)

COOKIE_VISITANTE = 'uv_v'
COOKIE_ORIGEN = 'uv_origen'
PAGINAS_PUBLICAS = ('/', '/login/', '/registro/')
IGNORAR = ('/static/', '/media/', '/vivo/', '/estado/', '/salud/', '/sw.js', '/manifest', '/favicon', '/robots', '/sitemap')
# Robots y vistas previas de enlaces (WhatsApp, Facebook...) no son personas.
ROBOTS = ('bot', 'crawl', 'spider', 'slurp', 'preview', 'facebookexternalhit', 'whatsapp', 'telegram',
          'discord', 'curl', 'python', 'wget', 'headless', 'uptimerobot', 'lighthouse')

ORIGENES = {
    'instagram': 'Instagram', 'tiktok': 'TikTok', 'facebook': 'Facebook', 'fb.': 'Facebook',
    'google': 'Google', 'bing': 'Bing', 'whatsapp': 'WhatsApp', 'wa.me': 'WhatsApp',
    't.co': 'X (Twitter)', 'twitter': 'X (Twitter)', 'x.com': 'X (Twitter)', 'youtube': 'YouTube',
    'linkedin': 'LinkedIn', 'telegram': 'Telegram',
}
DIRECTO = 'Directo'  # sin referencia: enlace pegado (casi siempre WhatsApp), escrito a mano o la app instalada


def sumar(clave, cantidad=1, fecha=None):
    """Suma al contador del día (seguro con varias peticiones a la vez)."""
    from foro.models import ContadorDiario
    fecha = fecha or timezone.localdate()
    try:
        if not ContadorDiario.objects.filter(fecha=fecha, clave=clave).update(valor=F('valor') + cantidad):
            ContadorDiario.objects.create(fecha=fecha, clave=clave, valor=cantidad)
    except IntegrityError:  # otro proceso lo creó a la vez
        ContadorDiario.objects.filter(fecha=fecha, clave=clave).update(valor=F('valor') + cantidad)
    except Exception:
        logger.exception('No se pudo sumar el contador %s', clave)


def clasificar_origen(request):
    """utm_source si viene en el enlace; si no, el sitio desde el que llegó."""
    utm = (request.GET.get('utm_source') or '').lower().strip()
    referencia = (request.META.get('HTTP_REFERER') or '').lower()
    for texto in (utm, urlparse(referencia).netloc if referencia else ''):
        if not texto:
            continue
        for clave, nombre in ORIGENES.items():
            if clave in texto:
                return nombre
        if utm:
            return utm[:20].capitalize()
        if any(texto.endswith(d) for d in (settings.DOMINIO_PRINCIPAL or 'univoz.com.do', 'herokuapp.com', 'vercel.app', '127.0.0.1', 'localhost')):
            return None  # navegación dentro de UniVoz
        return 'Otro sitio'
    return DIRECTO


def es_robot(request):
    agente = (request.META.get('HTTP_USER_AGENT') or '').lower()
    return not agente or any(r in agente for r in ROBOTS)


class ActividadMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        respuesta = self.get_response(request)
        try:
            if request.method == 'GET' and respuesta.status_code == 200 and not request.path.startswith(IGNORAR):
                self.anotar(request, respuesta)
        except Exception:
            logger.exception('No se pudo anotar la actividad')
        return respuesta

    def anotar(self, request, respuesta):
        hoy = timezone.localdate()
        usuario = getattr(request, 'user', None)
        if usuario is not None and usuario.is_authenticated:
            if cache.add(f'actividad:{usuario.pk}:{hoy}', 1, 26 * 3600):
                from foro.models import ActividadDiaria
                _, nuevo = ActividadDiaria.objects.get_or_create(usuario_id=usuario.pk, fecha=hoy)
                if nuevo and usuario.invitado_por_id and not usuario.invitacion_contada:
                    from usuarios.invitaciones import revisar
                    revisar(usuario.pk)  # un día más: ¿ya cuenta para quien le invitó?
            return
        if request.path not in PAGINAS_PUBLICAS or es_robot(request):
            return
        visitante = request.COOKIES.get(COOKIE_VISITANTE)
        if not visitante or len(visitante) > 40:
            visitante = secrets.token_hex(12)
            respuesta.set_cookie(COOKIE_VISITANTE, visitante, max_age=365 * 24 * 3600, httponly=True,
                                 samesite='Lax', secure=request.is_secure())
        origen = clasificar_origen(request)
        if origen and not request.COOKIES.get(COOKIE_ORIGEN):
            # Se recuerda 30 días: si se registra más tarde, sabremos de dónde vino.
            respuesta.set_cookie(COOKIE_ORIGEN, origen, max_age=30 * 24 * 3600, httponly=True,
                                 samesite='Lax', secure=request.is_secure())
        if cache.add(f'visitante:{visitante}:{hoy}', 1, 26 * 3600):
            sumar('visitantes')
            sumar(f'origen:{origen or request.COOKIES.get(COOKIE_ORIGEN) or DIRECTO}')
