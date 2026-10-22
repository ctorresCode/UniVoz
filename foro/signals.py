from django.core.cache import cache
from django.db.models.signals import m2m_changed, post_delete, post_save, pre_delete, pre_save
from django.dispatch import receiver

from foro.models import AvisoGlobal, Hilo, Notificacion, PruebaReporte, Respuesta, RespuestaSugerencia, Sugerencia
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


@receiver(post_delete, sender=PruebaReporte, dispatch_uid='borrar_archivo_de_prueba')
def borrar_archivo_de_prueba(sender, instance, **kwargs):
    """La foto de prueba de una denuncia se borra del bucket privado junto con su fila."""
    if instance.imagen:
        try:
            instance.imagen.delete(save=False)
        except Exception:  # un archivo que ya no está no debe impedir borrar
            pass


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


# ---------- Menciones @usuario (foro/menciones.py) ----------
# Al crear se avisa a todos los mencionados; al editar, solo a los nuevos (se compara con el texto anterior).

def _guardar_texto_anterior(sender, instance, update_fields=None, **kwargs):
    if instance.pk and (update_fields is None or 'contenido' in update_fields):
        instance._contenido_anterior = sender.objects.filter(pk=instance.pk).values_list('contenido', flat=True).first() or ''


def _texto_cambiado(instance, created, update_fields):
    """'' si es nuevo; el texto de antes si se editó el contenido; None si no cambió el contenido."""
    if created:
        return ''
    if update_fields is not None and 'contenido' not in update_fields:
        return None
    return getattr(instance, '_contenido_anterior', None)


pre_save.connect(_guardar_texto_anterior, sender=Hilo, dispatch_uid='mencion_hilo_antes')
pre_save.connect(_guardar_texto_anterior, sender=Sugerencia, dispatch_uid='mencion_sugerencia_antes')


@receiver(post_save, sender=Hilo, dispatch_uid='mencion_hilo')
def mencionar_en_hilo(sender, instance, created, update_fields=None, **kwargs):
    if instance.anonimo:
        return  # nunca «Anónimo te mencionó» (además, en anónimo no se dejan escribir menciones)
    anterior = _texto_cambiado(instance, created, update_fields)
    if anterior is not None and instance.activo and '@' in (instance.contenido or ''):
        from foro.menciones import notificar_menciones
        notificar_menciones(instance.autor, instance.contenido, anterior, hilo=instance)


@receiver(post_save, sender=Sugerencia, dispatch_uid='mencion_sugerencia')
def mencionar_en_sugerencia(sender, instance, created, update_fields=None, **kwargs):
    anterior = _texto_cambiado(instance, created, update_fields)
    if anterior is not None and '@' in (instance.contenido or ''):
        from foro.menciones import notificar_menciones
        notificar_menciones(instance.usuario, instance.contenido, anterior, sugerencia=instance)


@receiver(post_save, sender=Respuesta, dispatch_uid='mencion_respuesta')
def mencionar_en_respuesta(sender, instance, created, **kwargs):
    if created and '@' in (instance.contenido or ''):
        from foro.menciones import notificar_menciones
        # quien ya recibe «comentó en tu hilo / respondió a tu comentario» no recibe además la mención
        ya_avisado = instance.respuesta_padre.autor_id if instance.respuesta_padre_id else instance.hilo.autor_id
        notificar_menciones(instance.autor, instance.contenido, excluir=[ya_avisado],
                            hilo=instance.hilo, respuesta=instance)


@receiver(post_save, sender=RespuestaSugerencia, dispatch_uid='mencion_respuesta_sugerencia')
def mencionar_en_respuesta_sugerencia(sender, instance, created, **kwargs):
    if created and '@' in (instance.contenido or ''):
        from foro.menciones import notificar_menciones
        ya_avisado = instance.respuesta_padre.autor_id if instance.respuesta_padre_id else instance.sugerencia.usuario_id
        notificar_menciones(instance.autor, instance.contenido, excluir=[ya_avisado],
                            sugerencia=instance.sugerencia, respuesta_sugerencia=instance)
