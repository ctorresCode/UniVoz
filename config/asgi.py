"""
Punto de entrada del servidor asíncrono (ASGI): páginas normales (http) y websockets.

En producción: gunicorn con el worker de uvicorn (ver Procfile y gunicorn.conf.py).
Las vistas de Django siguen siendo las mismas; los websockets se definen en foro/consumidores.py.
"""
import os
import threading
import warnings

from django.core.asgi import get_asgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

# WhiteNoise entrega los CSS/JS con un iterador normal; con ASGI funciona igual, solo avisa en el log.
warnings.filterwarnings('ignore', message='StreamingHttpResponse must consume synchronous iterators')

# Django primero: los consumidores importan modelos.
aplicacion_django = get_asgi_application()

from channels.auth import AuthMiddlewareStack  # noqa: E402
from channels.routing import ProtocolTypeRouter, URLRouter  # noqa: E402
from channels.security.websocket import AllowedHostsOriginValidator  # noqa: E402
from django.urls import path  # noqa: E402

from foro.consumidores import PrivadoConsumer, SaludConsumer, VivoConsumer  # noqa: E402

rutas_websocket = [
    path('ws/vivo/', VivoConsumer.as_asgi()),
    path('ws/privado/', PrivadoConsumer.as_asgi()),
    path('ws/salud/', SaludConsumer.as_asgi()),
]

application = ProtocolTypeRouter({
    'http': aplicacion_django,
    # Solo desde páginas de UniVoz (ALLOWED_HOSTS) y con la sesión del usuario (request.user).
    'websocket': AllowedHostsOriginValidator(AuthMiddlewareStack(URLRouter(rutas_websocket))),
})

# El filtro de imágenes se carga en segundo plano al arrancar (igual que en wsgi.py).
from foro.filtro_imagenes import precargar  # noqa: E402

threading.Thread(target=precargar, name='precargar-filtro', daemon=True).start()
