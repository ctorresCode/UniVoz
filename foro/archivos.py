"""
Borrado de archivos (fotos) que dejan de usarse.

Django no borra del almacenamiento (R2) el archivo de un ImageField cuando se borra la fila o
se reemplaza la foto: quedaba accesible para siempre por su enlace. Aquí, al borrar un hilo,
comentario, mensaje o usuario, o al cambiar/quitar una foto, se borra el archivo viejo.

  * Se borra solo cuando la transacción se confirma (on_commit): si el guardado falla, la foto
    sigue ahí y nada apunta a un archivo inexistente.
  * Los nombres son uuid únicos (foro/utils.py:limpiar_imagen), así que un archivo nunca lo
    comparte otra fila.
  * Si están CLOUDFLARE_ZONE_ID y CLOUDFLARE_API_TOKEN, también se purga la copia en caché de
    Cloudflare (las fotos se sirven con caché de un año).
"""
import json
import logging
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from django.conf import settings
from django.db import transaction
from django.db.models.signals import post_delete, post_save, pre_save

from foro.models import Hilo, PruebaReporte, Respuesta
from usuarios.models import Grupo, Mensaje, Sticker, UsuarioForo

logger = logging.getLogger(__name__)

CAMPOS_ARCHIVO = {
    Hilo: ('imagen', 'imagen2', 'imagen3', 'imagen4'),
    Respuesta: ('imagen', 'sticker_imagen'),
    Mensaje: ('imagen', 'imagen2', 'imagen3', 'imagen4', 'audio'),
    PruebaReporte: ('imagen', 'audio'),
    UsuarioForo: ('avatar', 'banner', 'fondo_foto'),
    Sticker: ('imagen',),
    Grupo: ('foto',),  # al salir el último integrante el grupo se borra: su foto también
}


def _nombre(valor):
    """Nombre del archivo de un FieldFile o str ('' si no hay)."""
    return (getattr(valor, 'name', valor) or '') if valor else ''


def _purgar_cache_cloudflare(urls):
    zona = getattr(settings, 'CLOUDFLARE_ZONE_ID', '')
    token = getattr(settings, 'CLOUDFLARE_API_TOKEN', '')
    if not (zona and token and urls):
        return
    for i in range(0, len(urls), 30):  # la API admite 30 URLs por petición
        peticion = urllib.request.Request(
            f'https://api.cloudflare.com/client/v4/zones/{zona}/purge_cache',
            data=json.dumps({'files': urls[i:i + 30]}).encode(),
            headers={'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'},
            method='POST',
        )
        try:
            urllib.request.urlopen(peticion, timeout=5).close()
        except Exception:
            logger.warning('No se pudo purgar la caché de Cloudflare de %s archivo(s)', len(urls[i:i + 30]))


def borrar_archivos(storage, nombres):
    """Borra los archivos (en paralelo) y purga su caché. Nunca lanza excepciones."""
    nombres = [n for n in dict.fromkeys(nombres) if n]
    if not nombres:
        return
    urls = []

    def borrar(nombre):
        try:
            url = storage.url(nombre)
            storage.delete(nombre)
            return url
        except Exception:
            logger.exception('No se pudo borrar el archivo %s', nombre)
            return None

    if len(nombres) > 1:
        with ThreadPoolExecutor(max_workers=min(8, len(nombres))) as ejecutor:
            urls = list(ejecutor.map(borrar, nombres))
    else:
        urls = [borrar(nombres[0])]
    _purgar_cache_cloudflare([u for u in urls if u and u.startswith('http')])


def _borrar_al_confirmar(instancia, nombres):
    nombres = [n for n in nombres if n]
    if not nombres:
        return
    storage = instancia._meta.get_field(CAMPOS_ARCHIVO[type(instancia)][0]).storage
    transaction.on_commit(lambda: borrar_archivos(storage, nombres))


def _recordar_reemplazados(sender, instance, update_fields=None, **kwargs):
    """Antes de guardar: anota las fotos que se van a reemplazar o quitar."""
    campos = CAMPOS_ARCHIVO[sender]
    if update_fields is not None:
        campos = tuple(c for c in campos if c in update_fields)
    if not campos or instance._state.adding or not instance.pk:
        return  # p. ej. guardar last_login o likes_count: no consulta nada
    anteriores = sender.objects.filter(pk=instance.pk).values(*campos).first()
    if not anteriores:
        return
    instance._archivos_reemplazados = [
        viejo for campo, viejo in anteriores.items()
        if viejo and viejo != _nombre(getattr(instance, campo))
    ]


def _borrar_reemplazados(sender, instance, **kwargs):
    reemplazados = instance.__dict__.pop('_archivos_reemplazados', None)
    if reemplazados:
        _borrar_al_confirmar(instance, reemplazados)


def _borrar_al_eliminar(sender, instance, **kwargs):
    _borrar_al_confirmar(instance, [_nombre(getattr(instance, c)) for c in CAMPOS_ARCHIVO[sender]])


for _modelo in CAMPOS_ARCHIVO:
    pre_save.connect(_recordar_reemplazados, sender=_modelo, dispatch_uid=f'archivos_pre_{_modelo.__name__}')
    post_save.connect(_borrar_reemplazados, sender=_modelo, dispatch_uid=f'archivos_post_{_modelo.__name__}')
    post_delete.connect(_borrar_al_eliminar, sender=_modelo, dispatch_uid=f'archivos_del_{_modelo.__name__}')
