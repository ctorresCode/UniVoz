"""
WSGI config for config project.

It exposes the WSGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/5.2/howto/deployment/wsgi/
"""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

application = get_wsgi_application()

# El filtro de imágenes se carga en segundo plano al arrancar: el servidor responde desde el
# primer segundo y la primera foto que alguien suba no tiene que esperar a cargar el modelo.
import threading  # noqa: E402

from foro.filtro_imagenes import precargar  # noqa: E402

threading.Thread(target=precargar, name='precargar-filtro', daemon=True).start()
