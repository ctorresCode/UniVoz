"""
Content-Security-Policy: le dice al navegador de dónde puede cargar cosas UniVoz.
Bloquea scripts, estilos, iframes y envíos de formularios hacia webs ajenas aunque alguien
consiguiera colar HTML. Las plantillas usan scripts y estilos en línea, por eso 'unsafe-inline';
lo importante es que no se puede cargar ni enviar nada a otro dominio.
"""
from django.conf import settings
from django.http import Http404, HttpResponsePermanentRedirect


class DominioPrincipalMiddleware:
    """
    Lleva todas las visitas al dominio principal (DOMINIO_PRINCIPAL, p. ej. univoz.com.do):
    www.univoz.com.do y la dirección vieja de Heroku redirigen ahí conservando la ruta.
    /salud/ no se redirige para que la vigilancia externa pueda usar cualquier dirección.
    """
    def __init__(self, get_response):
        self.get_response = get_response
        self.dominio = getattr(settings, 'DOMINIO_PRINCIPAL', '')

    def __call__(self, request):
        if self.dominio and request.path != '/salud/':
            host = request.get_host().split(':')[0].lower()
            if host != self.dominio:
                destino = f'https://{self.dominio}{request.get_full_path()}'
                respuesta = HttpResponsePermanentRedirect(destino)
                if request.method not in ('GET', 'HEAD'):
                    respuesta.status_code = 308  # conserva el método y los datos del formulario
                return respuesta
        return self.get_response(request)


def _politica():
    imagenes = ["'self'", 'data:', 'blob:']
    dominio_media = getattr(settings, 'AWS_S3_CUSTOM_DOMAIN', None)
    if dominio_media:
        imagenes.append(f'https://{dominio_media}')
    if getattr(settings, 'R2_PRIVADO_BUCKET', '') and getattr(settings, 'AWS_S3_ENDPOINT_URL', ''):
        imagenes.append(settings.AWS_S3_ENDPOINT_URL)  # fotos del chat (enlaces firmados)
    # Notas de voz del chat y sus copias en las denuncias: del mismo almacén privado que las fotos
    audio = ["'self'", 'blob:'] + [o for o in imagenes if o.startswith('https://')]
    # Websockets (/ws/...): 'self' ya los cubre en Chrome y Firefox, pero algunas versiones de Safari
    # exigen nombrar wss:// explícitamente.
    conexiones = ["'self'"]
    dominio = getattr(settings, 'DOMINIO_PRINCIPAL', '')
    if dominio:
        conexiones.append(f'wss://{dominio}')
    scripts, marcos = ["'self'", "'unsafe-inline'"], ["'self'"]
    if getattr(settings, 'ADSENSE_ACTIVO', False):
        # Google AdSense: su script, sus marcos de anuncio, sus mediciones y las imágenes de los anunciantes
        google = ['https://pagead2.googlesyndication.com', 'https://*.googlesyndication.com',
                  'https://*.doubleclick.net', 'https://*.google.com', 'https://*.adtrafficquality.google',
                  'https://www.googletagservices.com', 'https://partner.googleadservices.com']
        scripts += google
        marcos += google
        conexiones += google
        imagenes.append('https:')
    directivas = {
        'default-src': ["'self'"],
        'script-src': scripts,
        'frame-src': marcos,
        'style-src': ["'self'", "'unsafe-inline'"],
        'img-src': imagenes,
        'media-src': audio,
        'font-src': ["'self'"],
        'connect-src': conexiones,
        'worker-src': ["'self'"],
        'manifest-src': ["'self'"],
        'object-src': ["'none'"],
        'base-uri': ["'self'"],
        'form-action': ["'self'"],
        # Solo UniVoz puede meterse a sí misma en un marco (navegar durante una llamada sin cortarla,
        # static/js/llamadas.js «modo marco»); cualquier otra web sigue sin poder (clickjacking).
        'frame-ancestors': ["'self'"],
    }
    return '; '.join(f"{k} {' '.join(v)}" for k, v in directivas.items())


class PoliticaDeContenidoMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response
        self.politica = _politica()

    def __call__(self, request):
        respuesta = self.get_response(request)
        if 'Content-Security-Policy' not in respuesta:
            respuesta['Content-Security-Policy'] = self.politica
        respuesta.setdefault('Permissions-Policy', 'camera=(), microphone=(self), geolocation=(), payment=()')
        return respuesta


class SoloAdminMiddleware:
    """
    El panel de administración (settings.ADMIN_URL) solo existe para quien tiene el rol admin
    y ya inició sesión en UniVoz: para todos los demás (visitantes, estudiantes y staff) da 404,
    igual que una página que no existe, incluido su formulario de inicio de sesión.
    """
    def __init__(self, get_response):
        self.get_response = get_response
        self.prefijo = f'/{settings.ADMIN_URL}'

    def __call__(self, request):
        if request.path.startswith(self.prefijo) and not getattr(request.user, 'es_admin', False):
            raise Http404
        return self.get_response(request)
