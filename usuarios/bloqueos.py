"""
Bloqueos entre usuarios.

Si A bloquea a B, el efecto es mutuo: ninguno ve los hilos ni comentarios del otro, no pueden
seguirse ni escribirse y no se generan notificaciones entre ellos. Solo A puede deshacerlo.

Los ids "bloqueados en cualquier sentido" de cada usuario se cachean (casi siempre es una lista
vacía), así filtrar el feed no añade consultas a la base de datos.
"""
from django.core.cache import cache
from django.db import transaction
from django.db.models import Q

CACHE_SEGUNDOS = 3600


def _clave(usuario_id):
    return f'bloqueos:{usuario_id}'


def ids_bloqueo(usuario):
    """Ids de los usuarios con los que `usuario` tiene un bloqueo (lo bloqueó o lo bloquearon)."""
    if usuario is None or not getattr(usuario, 'is_authenticated', False):
        return frozenset()
    if hasattr(usuario, '_ids_bloqueo'):
        return usuario._ids_bloqueo

    ids = cache.get(_clave(usuario.pk))
    if ids is None:
        from usuarios.models import UsuarioForo
        filas = UsuarioForo.bloqueados.through.objects.filter(
            Q(from_usuarioforo_id=usuario.pk) | Q(to_usuarioforo_id=usuario.pk)
        ).values_list('from_usuarioforo_id', 'to_usuarioforo_id')
        ids = sorted({b if a == usuario.pk else a for a, b in filas})
        cache.set(_clave(usuario.pk), ids, CACHE_SEGUNDOS)

    usuario._ids_bloqueo = frozenset(ids)
    return usuario._ids_bloqueo


def hay_bloqueo(usuario, otro):
    if usuario is None or otro is None:
        return False
    otro_id = otro if isinstance(otro, int) else otro.pk
    return otro_id in ids_bloqueo(usuario)


def _invalidar(*usuarios):
    cache.delete_many([_clave(u.pk) for u in usuarios])
    for u in usuarios:
        try:
            del u._ids_bloqueo  # request.user es un SimpleLazyObject: delattr llega al usuario real
        except AttributeError:
            pass


def bloquear(usuario, otro):
    from foro.notificaciones import retirar_actor_de_notificaciones
    from usuarios.models import Mensaje
    with transaction.atomic():
        usuario.bloqueados.add(otro)
        usuario.seguidos.remove(otro)
        otro.seguidos.remove(usuario)
        retirar_actor_de_notificaciones(usuario, otro)
        retirar_actor_de_notificaciones(otro, usuario)
        # Que sus mensajes pendientes no sigan sumando en el contador de no leídos
        Mensaje.objects.filter(remitente=otro, destinatario=usuario, leido=False).update(leido=True)
    _invalidar(usuario, otro)


def desbloquear(usuario, otro):
    usuario.bloqueados.remove(otro)
    _invalidar(usuario, otro)
