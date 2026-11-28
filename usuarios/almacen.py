"""
Almacén privado para las fotos del chat.

Las fotos públicas (avatares, portadas, hilos) se sirven desde el bucket público de R2. Las del
chat van a un bucket PRIVADO (R2_PRIVADO_BUCKET, sin acceso público): solo se pueden ver con un
enlace firmado que caduca, y ese enlace solo lo genera la página del chat, que ya comprueba que
quien la abre es una de las dos personas de la conversación.

Los enlaces se reutilizan durante un rato (caché) para que el navegador no vuelva a descargar
la misma foto cada vez que se refresca la conversación.
"""
from django.conf import settings
from django.core.cache import cache
from django.core.files.storage import storages
from django.utils.functional import LazyObject

VIDA_ENLACE = 2 * 3600          # el enlace firmado sirve 2 horas...
REUSO_ENLACE = VIDA_ENLACE - 600  # ...y se reutiliza hasta 10 min antes de caducar


def _almacen_privado():
    from storages.backends.s3 import S3Storage

    class AlmacenPrivado(S3Storage):
        bucket_name = settings.R2_PRIVADO_BUCKET
        custom_domain = None        # nunca el dominio público
        querystring_auth = True      # enlaces firmados
        querystring_expire = VIDA_ENLACE
        default_acl = None
        object_parameters = {'CacheControl': 'private, max-age=7200'}

        def url(self, name, *args, **kwargs):
            clave = f'url-privada:{name}'
            enlace = cache.get(clave)
            if enlace is None:
                enlace = super().url(name, *args, **kwargs)
                cache.set(clave, enlace, REUSO_ENLACE)
            return enlace

    return AlmacenPrivado()


class _Diferido(LazyObject):
    def _setup(self):
        if getattr(settings, 'R2_PRIVADO_BUCKET', '') and settings.USE_CLOUD_STORAGE:
            self._wrapped = _almacen_privado()
        else:
            self._wrapped = storages['default']  # desarrollo y tests: disco local


def almacen_chat():
    return almacen_privado


almacen_privado = _Diferido()
