from django.core.cache import cache
from django.db.models.signals import m2m_changed, post_delete, post_save, pre_delete
from django.dispatch import receiver

from foro.models import AvisoGlobal, Hilo, Notificacion, Respuesta
from foro.notificaciones import avisar_en_vivo, grupo_usuario, notificar, retirar_notificacion
from foro.push import avisar_notificacion
from usuarios.bloqueos import hay_bloqueo
from usuarios.models import Mensaje, UsuarioForo


def _usuarios(pk_set):
    return UsuarioForo.objects.filter(pk__in=pk_set)


@receiver(m2m_changed, sender=Hilo.likes.through)
def gestionar_like_hilo(sender, instance, action, pk_set, reverse, **kwargs):
    if reverse or not pk_set or instance.autor is None:
        return

    if action == 'post_add':
        for actor in _usuarios(pk_set):
            notificar(instance.autor, Notificacion.TIPO_LIKE_HILO, actor, hilo=instance)
    elif action == 'post_remove':
        retirar_notificacion(instance.autor, Notificacion.TIPO_LIKE_HILO, pk_set, hilo=instance)


@receiver(m2m_changed, sender=Respuesta.likes.through)
def gestionar_like_respuesta(sender, instance, action, pk_set, reverse, **kwargs):
    if reverse or not pk_set or instance.autor is None:
        return

    objetos = {'hilo': instance.hilo, 'respuesta': instance}
    if action == 'post_add':
        for actor in _usuarios(pk_set):
            notificar(instance.autor, Notificacion.TIPO_LIKE_RESPUESTA, actor, **objetos)
    elif action == 'post_remove':
        retirar_notificacion(instance.autor, Notificacion.TIPO_LIKE_RESPUESTA, pk_set, **objetos)


@receiver(post_save, sender=Respuesta)
def notificar_comentario(sender, instance, created, **kwargs):
    if not created or instance.autor is None:
        return

    if instance.respuesta_padre_id:
        destinatario = instance.respuesta_padre.autor
    else:
        destinatario = instance.hilo.autor

    # Cada comentario es su propia notificación (enlaza a esa respuesta concreta).
    if destinatario is None or destinatario == instance.autor or hay_bloqueo(destinatario, instance.autor):
        return
    notif = Notificacion.objects.create(
        destinatario=destinatario,
        tipo=Notificacion.TIPO_COMENTARIO,
        hilo=instance.hilo,
        respuesta=instance,
    )
    notif.actores.add(instance.autor)
    avisar_notificacion(notif, instance.autor)


@receiver(m2m_changed, sender=UsuarioForo.seguidos.through)
def notificar_nuevo_seguidor(sender, instance, action, pk_set, reverse, **kwargs):
    if reverse or not pk_set:
        return

    if action == 'post_add':
        for destinatario in _usuarios(pk_set):
            notificar(destinatario, Notificacion.TIPO_SEGUIDOR, instance, hilo=None)
    elif action == 'post_remove':
        for destinatario in _usuarios(pk_set):
            retirar_notificacion(destinatario, Notificacion.TIPO_SEGUIDOR, [instance.pk], hilo=None)


@receiver([post_save, post_delete], sender=AvisoGlobal)
def invalidar_cache_avisos(sender, **kwargs):
    from foro.context_processors import CLAVE_AVISOS_ACTIVOS
    cache.delete(CLAVE_AVISOS_ACTIVOS)


# ---------- Avisos instantáneos (websocket privado): la página pregunta /estado/ al momento ----------

@receiver(post_save, sender=Mensaje, dispatch_uid='aviso_vivo_mensaje')
def avisar_mensaje_nuevo(sender, instance, created, **kwargs):
    if created:  # a quien lo recibe y a quien lo envía (puede tener el chat abierto en otro dispositivo)
        avisar_en_vivo(grupo_usuario(instance.destinatario_id), grupo_usuario(instance.remitente_id))


@receiver(post_save, sender=Notificacion, dispatch_uid='aviso_vivo_notificacion')
def avisar_notificacion_nueva(sender, instance, **kwargs):
    if not instance.leido:
        avisar_en_vivo(grupo_usuario(instance.destinatario_id))


@receiver(pre_delete, sender=UsuarioForo, dispatch_uid='borrar_contenido_de_la_cuenta')
def borrar_contenido_de_la_cuenta(sender, instance, **kwargs):
    """Al borrar una cuenta (por la vía que sea), su contenido se va con ella (usuarios/borrado.py)."""
    from usuarios.borrado import borrar_contenido
    borrar_contenido(instance)
