"""
Configuración de gunicorn para producción. Gunicorn la carga automáticamente desde el
directorio de trabajo; los parámetros que se pasen en el comando de arranque tienen prioridad.
"""
import os

bind = f"0.0.0.0:{os.environ.get('PORT', '8000')}"

# Procesos x hilos = peticiones atendidas a la vez. Con hilos, mientras una petición espera a la
# BD, a Redis o a R2, otra puede avanzar. Ajustable con variables de entorno según el plan.
workers = int(os.environ.get('WEB_CONCURRENCY', 2))
threads = int(os.environ.get('GUNICORN_THREADS', 4))
worker_class = 'gthread'

timeout = 60            # subidas de imágenes en conexiones lentas
keepalive = 5           # reutiliza conexiones del proxy
# Al reiniciar (deploy o reinicio diario) Heroku espera 30 s y luego mata el proceso (error R12).
# Terminamos antes: las peticiones en curso tienen 20 s para acabar.
graceful_timeout = 20
# Recicla procesos para evitar que crezca la memoria. En Heroku (un solo proceso con hilos, ver
# Procfile) se desactiva: el tiempo real y los límites anti-spam viven en la memoria del proceso.
max_requests = int(os.environ.get('GUNICORN_MAX_REQUESTS', 1000))
max_requests_jitter = 100 if max_requests else 0
