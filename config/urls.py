from django.conf import settings
from django.contrib import admin
from django.db import connection
from django.http import HttpResponse, HttpResponsePermanentRedirect
from django.templatetags.static import static as url_estatica
from django.conf.urls.static import static
from django.urls import include, path, re_path
from django.views.static import serve

from foro import pwa


def salud(request):
    """Para vigilancia externa (UptimeRobot): web + base de datos."""
    with connection.cursor() as cursor:
        cursor.execute('SELECT 1')
    return HttpResponse('ok', content_type='text/plain')


ROBOTS = """User-agent: *
Disallow: /mensajes/
Disallow: /cuenta/
Disallow: /moderacion/
Disallow: /estadisticas/
Disallow: /push/
Disallow: /estado/
Disallow: /juegos/
Disallow: /vivo/
Disallow: /portada/

Sitemap: https://{host}/sitemap.xml
"""
PAGINAS_PUBLICAS = ['/', '/acerca/', '/universidades/', '/guias/', '/normas/', '/preguntas-frecuentes/', '/contacto/',
                    '/registro/', '/terminos/', '/privacidad/']


def paginas_del_sitemap():
    """Las fijas y las de contenido propio (fichas de universidades y guías, foro/contenido.py)."""
    from foro.contenido import GUIAS, UNIVERSIDADES
    return (PAGINAS_PUBLICAS + [f"/universidades/{u['slug']}/" for u in UNIVERSIDADES]
            + [f"/guias/{g['slug']}/" for g in GUIAS])


def robots(request):
    return HttpResponse(ROBOTS.format(host=request.get_host()), content_type='text/plain')


def ads_txt(request):
    """Google AdSense: confirma que los anuncios de univoz.com.do son de esta cuenta."""
    cliente = getattr(settings, 'ADSENSE_CLIENT', '')
    if not cliente:
        return HttpResponse('', content_type='text/plain', status=404)
    editor = cliente.replace('ca-', '', 1)
    return HttpResponse(f'google.com, {editor}, DIRECT, f08c47fec0942fa0\n', content_type='text/plain')


def sitemap(request):
    """Las páginas públicas, para que Google las encuentre (la portada primero)."""
    urls = ''.join(
        f'<url><loc>https://{request.get_host()}{ruta}</loc><priority>{"1.0" if ruta == "/" else "0.6"}</priority></url>'
        for ruta in paginas_del_sitemap()
    )
    xml = f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>'
    return HttpResponse(xml, content_type='application/xml')


def favicon(request):
    """Algunos navegadores y buscadores piden /favicon.ico aunque la página declare su icono."""
    return HttpResponsePermanentRedirect(url_estatica('img/favicon-32.png'))


urlpatterns = [
    path('salud/', salud),
    path('robots.txt', robots),
    path('ads.txt', ads_txt),
    path('sitemap.xml', sitemap),
    path('favicon.ico', favicon),
    path('manifest.webmanifest', pwa.manifest, name='manifest'),
    path('sw.js', pwa.service_worker, name='service_worker'),
    path('offline/', pwa.sin_conexion, name='sin_conexion'),
    path('push/suscribir/', pwa.suscribir_push, name='suscribir_push'),
    path('push/desuscribir/', pwa.desuscribir_push, name='desuscribir_push'),
    path(settings.ADMIN_URL, admin.site.urls),
    path('juegos/', include('juegos.urls')),
    path('', include('foro.urls')),
    path('', include('usuarios.urls')),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
elif not settings.USE_CLOUD_STORAGE:
    urlpatterns += [
        re_path(r'^media/(?P<path>.*)$', serve, {'document_root': settings.MEDIA_ROOT}),
    ]