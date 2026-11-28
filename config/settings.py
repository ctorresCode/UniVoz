import importlib.util
import mimetypes
import sys
from datetime import timedelta
from pathlib import Path
from decouple import config, Csv
import dj_database_url

BASE_DIR = Path(__file__).resolve().parent.parent

# Las fotos se guardan en R2 con el tipo que adivina mimetypes por la extensión. En Heroku (Linux)
# .webp no está en la lista del sistema y se subían como application/octet-stream: el navegador las
# descargaba en vez de mostrarlas al abrirlas aparte. (Las ya subidas: manage.py corregir_tipos_fotos.)
mimetypes.add_type('image/webp', '.webp')
mimetypes.add_type('image/avif', '.avif')

# `manage.py test` nunca debe tocar la base de datos, la caché ni el storage reales.
TESTING = len(sys.argv) > 1 and sys.argv[1] == 'test'

SECRET_KEY = config('SECRET_KEY')

DEBUG = config('DEBUG', default=False, cast=bool)

BEHIND_CLOUDFLARE = config('BEHIND_CLOUDFLARE', default=False, cast=bool)
PROXY_COUNT = config('PROXY_COUNT', default=0 if DEBUG else 1, cast=int)

if not DEBUG and not TESTING:  # los tests usan http sin TLS
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_SSL_REDIRECT = True
    CSRF_COOKIE_HTTPONLY = True
    SECURE_REFERRER_POLICY = 'same-origin'

CORREO_CONTACTO = config('CORREO_CONTACTO', default='soporte.univoz@gmail.com')
# Dirección pública del sitio (enlaces en los correos de moderación). Por defecto, el primer ALLOWED_HOSTS.
SITIO_URL = config('SITIO_URL', default='')
# Si se define (univoz.com.do), www y la dirección de Heroku redirigen a él.
DOMINIO_PRINCIPAL = config('DOMINIO_PRINCIPAL', default='')

# Google AdSense. El número de editor es público (sale en cualquier web con anuncios). Los anuncios solo
# se cargan en producción: en local y en los tests no (para no generar clics propios, que Google castiga).
ADSENSE_CLIENT = config('ADSENSE_CLIENT', default='ca-pub-5060329698818431')
ADSENSE_ACTIVO = config('ADSENSE_ACTIVO', default=not (DEBUG or TESTING), cast=bool) and bool(ADSENSE_CLIENT)
# Dirección del panel de administración. En producción es secreta (variable ADMIN_URL en
# Heroku) para que los bots que prueban /admin/ ni lo encuentren; /admin/ da 404.
ADMIN_URL = config('ADMIN_URL', default='admin').strip('/') + '/'
# Correos que reciben los avisos de moderación (reportes graves y resumen diario), separados por comas.
CORREOS_MODERACION = config('CORREOS_MODERACION', default=CORREO_CONTACTO, cast=Csv())
# Discord del equipo (foro/discord.py): webhook del canal #moderación. Vacío = no se avisa por Discord.
DISCORD_WEBHOOK_MODERACION = config('DISCORD_WEBHOOK_MODERACION', default='')
# Notificaciones push (Web Push). Sin ellas la app funciona igual, solo que sin avisos. Ver foro/push.py.
VAPID_PUBLIC_KEY = config('VAPID_PUBLIC_KEY', default='')
# Llamadas de voz (usuarios/llamadas.py): TURN de Cloudflare. Sin estas dos, las llamadas usan solo STUN.
CLOUDFLARE_TURN_KEY_ID = config('CLOUDFLARE_TURN_KEY_ID', default='')
CLOUDFLARE_TURN_API_TOKEN = config('CLOUDFLARE_TURN_API_TOKEN', default='')
VAPID_PRIVATE_KEY = config('VAPID_PRIVATE_KEY', default='')
ALLOWED_HOSTS = config('ALLOWED_HOSTS', cast=Csv())
# Orígenes https desde los que se aceptan formularios (p. ej. https://univoz.duckdns.org).
CSRF_TRUSTED_ORIGINS = config('CSRF_TRUSTED_ORIGINS', default='', cast=Csv())

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'config.apps.StaticFilesSinFuentesConfig',  # django.contrib.staticfiles sin los fuentes de Tailwind
    'usuarios',
    'foro',
    'juegos',
    'storages',
    'axes',  
]

if DEBUG and importlib.util.find_spec('sslserver'):  # requirements-dev.txt
    INSTALLED_APPS += ['sslserver']  

MIDDLEWARE = [
    'config.seguridad.DominioPrincipalMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'config.seguridad.PoliticaDeContenidoMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    # Comprime el HTML (~10x menos bytes). Los tokens CSRF van enmascarados por petición (anti-BREACH).
    'django.middleware.gzip.GZipMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'usuarios.sesiones.RenovarSesionMiddleware',  # la sesión no se vence mientras se use UniVoz
    'config.seguridad.SoloAdminMiddleware',
    'foro.actividad.ActividadMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',  # SAMEORIGIN (ver X_FRAME_OPTIONS)
    'axes.middleware.AxesMiddleware',  
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'foro.context_processors.notificaciones_sin_leer',
                'foro.context_processors.globales',
                'foro.context_processors.avisos_globales',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'

if TESTING:
    DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}
else:
    DATABASES = {
        'default': dj_database_url.config(
            default=config('DATABASE_URL'),
            conn_max_age=600,
            conn_health_checks=True,
        )
    }
    if 'postgresql' in DATABASES['default']['ENGINE']:
        # Pool de conexiones (psycopg 3). Con el servidor asíncrono (ASGI) cada petición corre en un
        # hilo nuevo: las conexiones persistentes (CONN_MAX_AGE) se quedarían abiertas hasta agotar
        # el límite de Heroku Postgres (20). El pool las reutiliza y nunca pasa de BD_POOL_MAX.
        DATABASES['default']['CONN_MAX_AGE'] = 0
        # Con el pool, Django usa esto para comprobar que la conexión guardada siga viva antes de prestarla
        # (ConnectionPool.check_connection, ~1 ms dentro de Heroku). Si Postgres la cortó (mantenimiento o corte
        # de red: “SSL error: unexpected eof”, 24-oct-2026), se descarta y se abre otra en vez de fallar la petición.
        DATABASES['default']['CONN_HEALTH_CHECKS'] = True
        DATABASES['default'].setdefault('OPTIONS', {})['pool'] = {
            'min_size': 2,
            'max_size': config('BD_POOL_MAX', default=10, cast=int),  # deja sitio a release, Scheduler y consolas
            'timeout': 10,                                            # espera máxima por una conexión libre
            'max_idle': 300,
        }
    # Sin cursores del lado del servidor en .iterator(): así funciona también detrás de un
    # pooler de conexiones en modo transacción (PgBouncer).
    DATABASES['default']['DISABLE_SERVER_SIDE_CURSORS'] = True
    # Heroku Postgres exige SSL (su DATABASE_URL no lo indica).
    if 'postgresql' in DATABASES['default']['ENGINE'] and DATABASES['default'].get('HOST') not in ('', 'localhost', '127.0.0.1', 'db'):
        DATABASES['default'].setdefault('OPTIONS', {}).setdefault('sslmode', 'require')

    # Protección: en desarrollo (DEBUG) no se permite una base de datos remota, para no tocar
    # por accidente los datos reales (pruebas, migraciones...). Para hacerlo a propósito:
    # PERMITIR_BD_REMOTA_EN_DEBUG=True en el .env.
    _host_bd = DATABASES['default'].get('HOST') or ''
    if (DEBUG and _host_bd not in ('', 'localhost', '127.0.0.1', '::1')
            and not config('PERMITIR_BD_REMOTA_EN_DEBUG', default=False, cast=bool)):
        from django.core.exceptions import ImproperlyConfigured
        raise ImproperlyConfigured(
            f'DEBUG=True con una base de datos remota ({_host_bd}). Usa una base local '
            '(DATABASE_URL=sqlite:///db.sqlite3) o define PERMITIR_BD_REMOTA_EN_DEBUG=True si es a propósito.'
        )

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]

LANGUAGE_CODE = 'es'
TIME_ZONE = 'America/Santo_Domingo'
USE_I18N = True
USE_TZ = True

AUTH_USER_MODEL = 'usuarios.UsuarioForo'

LOGIN_REDIRECT_URL = 'inicio'
LOGOUT_REDIRECT_URL = 'login'
LOGIN_URL = 'login'

STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
STATICFILES_DIRS = [
    BASE_DIR / 'static',
    BASE_DIR / 'usuarios' / 'static',
]

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

USE_CLOUD_STORAGE = config('USE_CLOUD_STORAGE', default=not DEBUG, cast=bool) and not TESTING
r2_key = config('R2_ACCESS_KEY_ID', default='')

if USE_CLOUD_STORAGE and r2_key:
    AWS_ACCESS_KEY_ID = r2_key
    AWS_SECRET_ACCESS_KEY = config('R2_SECRET_ACCESS_KEY', default='')
    AWS_STORAGE_BUCKET_NAME = config('R2_BUCKET_NAME', default='')
    AWS_S3_REGION_NAME = config('AWS_S3_REGION_NAME', default='auto')
    AWS_S3_ENDPOINT_URL = f"https://{config('R2_ACCOUNT_ID', default='')}.r2.cloudflarestorage.com"
    AWS_S3_CUSTOM_DOMAIN = config('R2_CUSTOM_DOMAIN', default=None)
    # Bucket PRIVADO para las fotos del chat (enlaces firmados que caducan). Ver usuarios/almacen.py.
    R2_PRIVADO_BUCKET = config('R2_PRIVADO_BUCKET', default='')

    AWS_DEFAULT_ACL = None
    AWS_S3_SIGNATURE_VERSION = 's3v4'
    AWS_QUERYSTRING_AUTH = True
    # Los archivos se guardan con nombre uuid y nunca cambian: el navegador y Cloudflare pueden
    # guardarlos un año sin volver a pedirlos.
    AWS_S3_OBJECT_PARAMETERS = {'CacheControl': 'public, max-age=31536000, immutable'}

    STORAGES = {
        "default": {"BACKEND": "storages.backends.s3.S3Storage"},
    }

    # Opcional: al borrar una foto se purga también su copia en la caché de Cloudflare (dominio
    # propio de R2). Token con permiso "Zone > Cache Purge". Ver foro/archivos.py.
    CLOUDFLARE_ZONE_ID = config('CLOUDFLARE_ZONE_ID', default='')
    CLOUDFLARE_API_TOKEN = config('CLOUDFLARE_API_TOKEN', default='')
else:
    STORAGES = {
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    }

# En producción: CSS/JS/fuentes precomprimidos (Brotli + gzip) y con hash en el nombre, así se
# sirven con caché de un año y cada deploy invalida solo lo que cambió.
STORAGES["staticfiles"] = {
    "BACKEND": "whitenoise.storage.StaticFilesStorage" if (DEBUG or TESTING)
    else "whitenoise.storage.CompressedManifestStaticFilesStorage"
}

if DEBUG or TESTING:
    EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'
else:
    EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
    EMAIL_HOST = config('EMAIL_HOST', default='')
    EMAIL_PORT = config('EMAIL_PORT', default=587, cast=int)
    EMAIL_USE_TLS = config('EMAIL_USE_TLS', default=True, cast=bool)
    EMAIL_HOST_USER = config('EMAIL_HOST_USER', default='')
    EMAIL_HOST_PASSWORD = config('EMAIL_HOST_PASSWORD', default='')
    EMAIL_TIMEOUT = 15  # si el servidor de correo no responde, no se queda colgada la petición

# Remitente. Con Resend (smtp.resend.com) el usuario SMTP es literalmente “resend”, así que el remitente
# va aparte: DEFAULT_FROM_EMAIL="UniVoz <no-reply@univoz.com.do>" (dominio verificado en Resend).
# Sin esa variable se usa la cuenta SMTP, como cuando se enviaba con Gmail.
DEFAULT_FROM_EMAIL = config(
    'DEFAULT_FROM_EMAIL', default=f"UniVoz <{config('EMAIL_HOST_USER', default='soporte.univoz@gmail.com')}>"
)
SERVER_EMAIL = DEFAULT_FROM_EMAIL

if DEBUG or TESTING:
    CACHES = {
        'default': {
            'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
            'LOCATION': 'univoz-local-cache',
        }
    }
else:
    redis_url_env = config('REDIS_URL', default='')
    redis_url = redis_url_env.strip('"').strip("'")

    if redis_url and not redis_url.startswith('redis://127.0.0.1'):
        redis_options = {
            'CLIENT_CLASS': 'django_redis.client.DefaultClient',
            'IGNORE_EXCEPTIONS': True,
        }
        # Tope de conexiones (el plan Mini de Heroku admite pocas): con el servidor asíncrono puede
        # haber muchas peticiones a la vez; con el pool “bloqueante” esperan turno en vez de fallar.
        redis_options['CONNECTION_POOL_CLASS'] = 'redis.BlockingConnectionPool'
        from redis.backoff import ExponentialBackoff
        from redis.retry import Retry
        redis_options['CONNECTION_POOL_KWARGS'] = {
            'max_connections': config('REDIS_MAX_CONEXIONES', default=10, cast=int), 'timeout': 5,
            'health_check_interval': 30,  # Heroku cierra las conexiones inactivas a los 300 s
            'socket_keepalive': True,
            # Si una conexión murió (Redis la cerró), reconecta y reintenta en vez de fallar.
            'retry': Retry(ExponentialBackoff(cap=1, base=0.1), 2),
        }
        if redis_url.startswith('rediss://'):
            redis_options['CONNECTION_POOL_KWARGS']['ssl_cert_reqs'] = None

        CACHES = {
            'default': {
                'BACKEND': 'django_redis.cache.RedisCache',
                'LOCATION': redis_url,
                'OPTIONS': redis_options
            }
        }
    else:
        CACHES = {
            'default': {
                'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
                'LOCATION': 'univoz-local-cache',
            }
        }

# Websockets (Django Channels): Redis reparte cada evento entre los procesos del servidor.
# Sin Redis (desarrollo y tests), en la memoria del proceso.
_redis_canales = '' if (DEBUG or TESTING) else config('REDIS_URL', default='').strip('"').strip("'")
if _redis_canales:
    _host_canales = {
        'address': _redis_canales,
        # Channels espera mensajes en tandas de 5 s (brpop_timeout); redis-py corta las lecturas a los 5 s
        # por defecto: chocaban y cada websocket sin actividad se caía con TimeoutError. Margen de sobra.
        'socket_timeout': 20,
        'socket_keepalive': True,
        'health_check_interval': 30,  # Heroku cierra las conexiones inactivas a los 300 s
    }
    # Si una conexión murió (Redis la cerró), reconecta y reintenta: sin esto, redis-py no reintenta
    # nunca y ese evento en vivo se perdía (la página lo recogía en su siguiente consulta).
    from redis.asyncio.retry import Retry as _RetryAsync
    from redis.backoff import ExponentialBackoff as _Espera
    _host_canales['retry'] = _RetryAsync(_Espera(cap=1, base=0.1), 2)
    if _redis_canales.startswith('rediss://'):
        _host_canales['ssl_cert_reqs'] = None
    CHANNEL_LAYERS = {'default': {
        'BACKEND': 'channels_redis.core.RedisChannelLayer',
        'CONFIG': {'hosts': [_host_canales]},
    }}
else:
    CHANNEL_LAYERS = {'default': {'BACKEND': 'channels.layers.InMemoryChannelLayer'}}

RATELIMIT_FAIL_OPEN = True

# La sesión se lee de la caché (Redis) en vez de hacer una consulta a la BD en cada petición.
# Si Redis falla, Django vuelve a leerla de la BD, así que nadie pierde la sesión.
SESSION_ENGINE = 'django.contrib.sessions.backends.cached_db'
# 90 días desde la última vez que se usó UniVoz (se renueva una vez al día: usuarios/sesiones.py).
SESSION_COOKIE_AGE = 90 * 24 * 3600

AUTHENTICATION_BACKENDS = [
    'axes.backends.AxesStandaloneBackend',
    'django.contrib.auth.backends.ModelBackend',
]
AXES_FAILURE_LIMIT = 8                                   
AXES_COOLOFF_TIME = timedelta(minutes=15)                
AXES_LOCKOUT_PARAMETERS = [['username', 'ip_address']]   
AXES_CLIENT_IP_CALLABLE = 'config.utils.get_client_ip'
AXES_USERNAME_CALLABLE = 'config.utils.axes_username'  # sin mayúsculas, como el login   
AXES_RESET_ON_SUCCESS = True                             
AXES_LOCKOUT_URL = '/login/?locked=1'

# Moderación: un hilo se oculta automáticamente cuando lo reportan este número de cuentas
# con al menos REPORTES_ANTIGUEDAD_MINIMA de antigüedad (evita que cuentas recién creadas lo abusen).
REPORTES_PARA_OCULTAR = config('REPORTES_PARA_OCULTAR', default=8, cast=int)
REPORTES_ANTIGUEDAD_MINIMA = timedelta(days=config('REPORTES_ANTIGUEDAD_DIAS', default=3, cast=int))

# Registros: todo lo de nivel WARNING o superior (incluidos los errores 500 con su traceback) sale
# por la consola, que en Heroku aparece en los logs (heroku logs). Sin esto, con DEBUG=False Django
# solo envía los errores por correo a ADMINS, que está vacío, y se pierden.
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'simple': {'format': '{levelname} {name}: {message}', 'style': '{'},
    },
    'handlers': {
        'consola': {'class': 'logging.StreamHandler', 'formatter': 'simple'},
    },
    'root': {'handlers': ['consola'], 'level': 'WARNING'},
    'loggers': {
        'django': {'handlers': ['consola'], 'level': config('DJANGO_LOG_LEVEL', default='INFO' if DEBUG else 'WARNING'), 'propagate': False},
        # Los 404 y peticiones sospechosas son ruido normal en internet
        'django.request': {'handlers': ['consola'], 'level': 'ERROR', 'propagate': False},
        'django.security.DisallowedHost': {'handlers': [], 'propagate': False},
        # Cada notificación push enviada y su respuesta (201 = el servicio la aceptó): se ve en Better Stack
        'foro.push': {'handlers': ['consola'], 'level': 'INFO', 'propagate': False},
    },
}

# Sentry (opcional, plan gratis): avisa por correo de cada error nuevo y guarda el historial.
# Basta con definir SENTRY_DSN en las config vars de Heroku. No se envían datos personales (IP, cookies, cuerpo).
SENTRY_DSN = config('SENTRY_DSN', default='')
if SENTRY_DSN and not (DEBUG or TESTING):
    import sentry_sdk
    sentry_sdk.init(
        dsn=SENTRY_DSN,
        send_default_pii=False,
        traces_sample_rate=0,
        environment=config('SENTRY_ENVIRONMENT', default='produccion'),
    )

if TESTING:
    PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']
    MEDIA_ROOT = BASE_DIR / '.test_media'

# Solo la propia UniVoz puede mostrarla en un marco (navegar durante una llamada sin cortarla).
X_FRAME_OPTIONS = 'SAMEORIGIN'
