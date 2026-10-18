"""
Configuración de gunicorn para producción. Gunicorn la carga automáticamente desde el
directorio de trabajo; los parámetros que se pasen en el comando de arranque tienen prioridad.

Por defecto corre el servidor asíncrono (ASGI, worker de uvicorn): páginas normales y websockets.
Vuelta atrás sin desplegar (config vars de Heroku):
    GUNICORN_APP=config.wsgi  GUNICORN_WORKER_CLASS=gthread
"""
import os

bind = f"0.0.0.0:{os.environ.get('PORT', '8000')}"

workers = int(os.environ.get('WEB_CONCURRENCY', 2))
worker_class = os.environ.get('GUNICORN_WORKER_CLASS', 'uvicorn_worker.UvicornWorker')
# Solo para gthread (servidor clásico): procesos x hilos = peticiones atendidas a la vez. Con ASGI,
# cada petición de Django corre en su propio hilo y el pool de la BD limita las conexiones.
threads = int(os.environ.get('GUNICORN_THREADS', 4))

timeout = 60            # subidas de imágenes en conexiones lentas
keepalive = 5           # reutiliza conexiones del proxy
# Al reiniciar (deploy o reinicio diario) Heroku espera 30 s y luego mata el proceso (error R12).
# Terminamos antes: las peticiones en curso tienen 20 s para acabar (los websockets se reconectan).
graceful_timeout = 20
# Recicla procesos para evitar que crezca la memoria (en Heroku está desactivado: GUNICORN_MAX_REQUESTS=0).
max_requests = int(os.environ.get('GUNICORN_MAX_REQUESTS', 1000))
max_requests_jitter = 100 if max_requests else 0
