from django.conf import settings
from django.contrib import admin
from django.db import connection
from django.http import HttpResponse
from django.conf.urls.static import static
from django.urls import include, path, re_path
from django.views.static import serve

from foro import pwa


def salud(request):
    """Para vigilancia externa (UptimeRobot) y el healthcheck de Docker: web + base de datos."""
    with connection.cursor() as cursor:
        cursor.execute('SELECT 1')
    return HttpResponse('ok', content_type='text/plain')


urlpatterns = [
    path('salud/', salud),
    path('manifest.webmanifest', pwa.manifest, name='manifest'),
    path('sw.js', pwa.service_worker, name='service_worker'),
    path('offline/', pwa.sin_conexion, name='sin_conexion'),
    path('push/suscribir/', pwa.suscribir_push, name='suscribir_push'),
    path('push/desuscribir/', pwa.desuscribir_push, name='desuscribir_push'),
    path('admin/', admin.site.urls),
    path('', include('foro.urls')),
    path('', include('usuarios.urls')),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
elif not settings.USE_CLOUD_STORAGE:
    urlpatterns += [
        re_path(r'^media/(?P<path>.*)$', serve, {'document_root': settings.MEDIA_ROOT}),
    ]