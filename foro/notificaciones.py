"""
Creación y retirada de notificaciones agrupadas.

Una notificación agrupa a todos los actores de la misma acción sobre el mismo objeto
("ana, bob y 3 más apoyaron tu sugerencia"). Buscamos con filter().first() en vez de
get_or_create() porque sin una restricción UNIQUE en la BD dos peticiones simultáneas
pueden crear duplicados, y get() reventaría luego con MultipleObjectsReturned.
"""
import logging

from django.core.cache import cache
from django.db import transaction
from django.db.models import Count, IntegerField, OuterRef, Subquery, Value
from django.db.models.functions import Coalesce

from foro.models import Notificacion
from foro.push import avisar_notificacion
from usuarios.bloqueos import hay_bloqueo
from usuarios.models import Mensaje, UsuarioForo

logger = logging.getLogger(__name__)

# ---------- Aviso instantáneo por websocket (/ws/privado/, ver foro/consumidores.py) ----------
# Por el websocket privado NO viaja ningún dato: solo «cambió algo tuyo». La página consulta entonces
# /estado/ (contadores_usuario), que aplica los permisos de siempre. Si el aviso no llega, la página
# igual se entera en su siguiente consulta periódica.
GRUPO_MODERACION = 'moderacion'


def grupo_usuario(usuario_id):
    return f'usuario-{usuario_id}'


def avisar_en_vivo(*grupos):
    """Avisa a esos grupos cuando se confirme la transacción (antes, /estado/ aún no vería el cambio)."""
    grupos = {g for g in grupos if g}
    if not grupos:
        return

    def enviar():
        try:
            from asgiref.sync import async_to_sync
            from channels.layers import get_channel_layer
            capa = get_channel_layer()
            for grupo in grupos:
                async_to_sync(capa.group_send)(grupo, {'type': 'privado.aviso'})
        except Exception:
            logger.warning('No se pudo avisar por el websocket privado', exc_info=True)
    transaction.on_commit(enviar)


def _contar(queryset, campo):
    subconsulta = (
        queryset.filter(**{campo: OuterRef('pk')})
        .order_by().values(campo).annotate(total=Count('*')).values('total')
    )
    return Coalesce(Subquery(subconsulta, output_field=IntegerField()), Value(0))


def _ultimo_id(queryset, campo):
    return Coalesce(
        Subquery(queryset.filter(**{campo: OuterRef('pk')}).order_by('-id').values('id')[:1]),
        Value(0),
    )


def contadores_usuario(usuario):
    """
    Notificaciones y mensajes sin leer + id del último mensaje, en UNA sola consulta
    (cada consulta es un viaje de red a la base de datos).
    """
    fila = (
        UsuarioForo.objects.filter(pk=usuario.pk)
        .annotate(
            _n_notificaciones=_contar(Notificacion.objects.filter(leido=False), 'destinatario'),
            _n_mensajes=_contar(Mensaje.objects.filter(leido=False), 'destinatario'),
            _ultimo_recibido=_ultimo_id(Mensaje.objects.all(), 'destinatario'),
            _ultimo_enviado=_ultimo_id(Mensaje.objects.all(), 'remitente'),
        )
        .values('_n_notificaciones', '_n_mensajes', '_ultimo_recibido', '_ultimo_enviado')
        .first()
    ) or {}
    from usuarios.grupos import contadores as contadores_grupos
    ultimo_grupo, sin_leer_grupos = contadores_grupos(usuario)
    return {
        'notificaciones': fila.get('_n_notificaciones', 0),
        'mensajes': fila.get('_n_mensajes', 0) + sin_leer_grupos,
        'ultimo_mensaje_id': max(fila.get('_ultimo_recibido', 0), fila.get('_ultimo_enviado', 0), ultimo_grupo),
        # Sube cuando se edita o elimina un mensaje de sus chats: el chat abierto se refresca.
        'cambios_chat': cache.get(clave_cambios_chat(usuario.pk), 0),
        # Sube cuando el otro lee tus mensajes: solo se actualizan los checks (sin recargar el chat).
        'leidos_chat': cache.get(clave_leidos_chat(usuario.pk), 0),
    } | contadores_moderacion(usuario) | _llamada_entrante(usuario)


def _llamada_entrante(usuario):
    """La llamada que le está sonando (usuarios/llamadas.py): sin websocket, o al abrir el push, se ve igual."""
    from usuarios.llamadas import clave_entrante
    llamada = cache.get(clave_entrante(usuario.pk))
    return {'llamada': llamada} if llamada else {}


CLAVE_CAMBIOS_MODERACION = 'moderacion-cambios'


def avisar_cambio_en_moderacion():
    """Llegó un reporte o el equipo cerró un caso: el panel de moderación abierto se refresca."""
    if not cache.add(CLAVE_CAMBIOS_MODERACION, 1, 30 * 24 * 3600):
        try:
            cache.incr(CLAVE_CAMBIOS_MODERACION)
        except ValueError:
            cache.set(CLAVE_CAMBIOS_MODERACION, 1, 30 * 24 * 3600)
    avisar_en_vivo(GRUPO_MODERACION)


def contadores_moderacion(usuario):
    """Solo para staff y admin (los estudiantes ni se enteran de que existen los reportes)."""
    if not getattr(usuario, 'puede_moderar', False):
        return {}
    from foro.panel_moderacion import total_casos_pendientes
    return {
        'moderacion': cache.get(CLAVE_CAMBIOS_MODERACION, 0),
        'moderacion_pendientes': total_casos_pendientes(),
    }


def clave_cambios_chat(usuario_id):
    return f'chat-cambios:{usuario_id}'


def clave_leidos_chat(usuario_id):
    return f'chat-leidos:{usuario_id}'


def avisar_lectura_en_chat(remitente):
    """Leyeron los mensajes de `remitente`: a su chat abierto se le pone el doble check al momento."""
    clave = clave_leidos_chat(remitente.pk)
    if not cache.add(clave, 1, 7 * 24 * 3600):
        try:
            cache.incr(clave)
        except ValueError:
            cache.set(clave, 1, 7 * 24 * 3600)
    avisar_en_vivo(grupo_usuario(remitente.pk))


def avisar_cambio_en_chat(*usuarios):
    for u in usuarios:
        clave = clave_cambios_chat(u.pk)
        if not cache.add(clave, 1, 7 * 24 * 3600):
            try:
                cache.incr(clave)
            except ValueError:
                cache.set(clave, 1, 7 * 24 * 3600)
    avisar_en_vivo(*(grupo_usuario(u.pk) for u in usuarios))


def notificar(destinatario, tipo, actor, actualizar=None, **objetos):
    """
    Añade `actor` a la notificación (destinatario, tipo, **objetos), creándola si no existe,
    y la marca como no leída. `actualizar` permite cambiar campos extra (p. ej. la última respuesta).
    """
    if destinatario is None or actor is None or destinatario.pk == actor.pk:
        return None
    if hay_bloqueo(destinatario, actor):
        return None

    notif = (
        Notificacion.objects.filter(destinatario=destinatario, tipo=tipo, **objetos)
        .order_by('-ultima_actividad')
        .first()
    )
    if notif is None:
        notif = Notificacion.objects.create(destinatario=destinatario, tipo=tipo, **(actualizar or {}), **objetos)
    else:
        for campo, valor in (actualizar or {}).items():
            setattr(notif, campo, valor)
        notif.leido = False
        notif.save()  # también refresca ultima_actividad (auto_now)

    notif.actores.add(actor)
    avisar_notificacion(notif, actor)
    return notif


def retirar_notificacion(destinatario, tipo, actor_ids, **objetos):
    """Quita a los actores; borra la notificación si se queda vacía."""
    if destinatario is None or not actor_ids:
        return
    for notif in Notificacion.objects.filter(destinatario=destinatario, tipo=tipo, **objetos):
        notif.actores.remove(*actor_ids)
        if not notif.actores.exists():
            notif.delete()


def retirar_actor_de_notificaciones(destinatario, actor):
    """Quita a `actor` de todas las notificaciones de `destinatario` (al bloquearse)."""
    for notif in Notificacion.objects.filter(destinatario=destinatario, actores=actor):
        notif.actores.remove(actor)
        if not notif.actores.exists():
            notif.delete()
