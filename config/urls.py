from django.conf import settings
from django.contrib import admin
from django.conf.urls.static import static
from django.http import Http404
from django.urls import include, path, re_path
from django.views.static import serve


def prueba_error(request):
    # TEMPORAL: comprueba que los errores llegan a los logs de Vercel y a Sentry. Borrar tras probar.
    if request.GET.get('clave') != 'Gp-1HsWsFS64W6O7':
        raise Http404
    raise RuntimeError('Prueba de Sentry: error lanzado a propósito desde /prueba-error/')


urlpatterns = [
    path('admin/', admin.site.urls),
    path('prueba-error/', prueba_error),
    path('', include('foro.urls')),
    path('', include('usuarios.urls')),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
elif not settings.USE_CLOUD_STORAGE:
    urlpatterns += [
        re_path(r'^media/(?P<path>.*)$', serve, {'document_root': settings.MEDIA_ROOT}),
    ]