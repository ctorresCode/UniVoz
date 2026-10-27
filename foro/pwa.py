"""
UniVoz como app instalable (PWA): manifest, service worker, página sin conexión y suscripción a
notificaciones push. El service worker se sirve desde la raíz (/sw.js) para que controle todo el sitio.
"""
import json
from pathlib import Path

from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render
from django.templatetags.static import static
from django.views.decorators.cache import cache_control
from django.views.decorators.http import require_GET, require_POST

from usuarios.models import SuscripcionPush

SW = Path(__file__).resolve().parent.parent / 'static' / 'js' / 'sw.js'
# Lo mínimo para que la página "sin conexión" se vea con el diseño de UniVoz.
PRECARGA = ['css/output.css', 'css/fuentes.css', 'fonts/plus-jakarta-sans-latin.woff2', 'img/logo-marca.svg', 'img/icono-192.png']


@require_GET
# 5 min: al cambiar el icono o el nombre, quien instala la app recibe enseguida la versión nueva (con 1 h,
# reinstalar justo después de publicar seguía poniendo el icono viejo). Pesa muy poco: no afecta la velocidad.
@cache_control(public=True, max_age=300)
def manifest(request):
    datos = {
        'id': '/',
        'name': 'UniVoz',
        'short_name': 'UniVoz',
        'description': 'El tablón de las universidades dominicanas.',
        'lang': 'es',
        'start_url': '/?app=1',
        'scope': '/',
        'display': 'standalone',
        'orientation': 'portrait',
        'background_color': '#f7f3ea',
        'theme_color': '#f7f3ea',
        'categories': ['social', 'education'],
        'icons': [
            {'src': static('img/icono-192.png'), 'sizes': '192x192', 'type': 'image/png', 'purpose': 'any'},
            {'src': static('img/icono-512.png'), 'sizes': '512x512', 'type': 'image/png', 'purpose': 'any'},
            {'src': static('img/icono-maskable-512.png'), 'sizes': '512x512', 'type': 'image/png', 'purpose': 'maskable'},
        ],
        'shortcuts': [
            {'name': 'Publicar', 'url': '/#publicar', 'icons': [{'src': static('img/icono-192.png'), 'sizes': '192x192'}]},
            {'name': 'Mensajes', 'url': '/mensajes/', 'icons': [{'src': static('img/icono-192.png'), 'sizes': '192x192'}]},
        ],
    }
    return HttpResponse(json.dumps(datos, ensure_ascii=False), content_type='application/manifest+json')


@require_GET
def service_worker(request):
    # Versión ligada al CSS compilado: cada despliegue con cambios de diseño renueva la caché.
    precarga = [static(r) for r in PRECARGA]
    contenido = (
        SW.read_text(encoding='utf-8')
        .replace('__VERSION__', static('css/output.css').split('/')[-1])
        .replace('__PRECACHE__', json.dumps(precarga))
    )
    respuesta = HttpResponse(contenido, content_type='application/javascript')
    respuesta['Cache-Control'] = 'no-cache'
    respuesta['Service-Worker-Allowed'] = '/'
    return respuesta


@require_GET
@cache_control(public=True, max_age=86400)
def sin_conexion(request):
    return render(request, 'offline.html')


@login_required
@require_POST
def suscribir_push(request):
    try:
        datos = json.loads(request.body)
        endpoint = datos['endpoint']
        claves = datos['keys']
        assert endpoint.startswith('https://') and len(endpoint) <= 1000
    except Exception:
        return JsonResponse({'error': 'Suscripción no válida.'}, status=400)
    SuscripcionPush.objects.update_or_create(
        endpoint=endpoint,
        defaults={'usuario': request.user, 'p256dh': claves['p256dh'][:200], 'auth': claves['auth'][:100]},
    )
    return JsonResponse({'ok': True})


@login_required
@require_POST
def desuscribir_push(request):
    try:
        endpoint = json.loads(request.body)['endpoint']
    except Exception:
        return JsonResponse({'error': 'Petición no válida.'}, status=400)
    SuscripcionPush.objects.filter(endpoint=endpoint, usuario=request.user).delete()
    return JsonResponse({'ok': True})

