"""
Eliminar una cuenta y todos sus datos (lo pide la persona desde el menú → Configuración).

Se borran su perfil, sus hilos, comentarios, ideas y respuestas (con sus fotos: foro/archivos.py
borra los archivos al eliminar las filas), sus mensajes, stickers, votos, likes, notificaciones y
suscripciones push. Solo se conservan los reportes que recibió, con la copia del contenido y su
nombre de usuario anotado, para poder atender un abuso aunque borre la cuenta.
"""
from django.db import transaction
from django.db.models import Count, F, Value
from django.db.models.functions import Concat, Greatest


def borrar_contenido(usuario):
    """
    Lo que publicó y sus likes, justo antes de borrar la cuenta. Se llama SIEMPRE que se borra un
    usuario (señal pre_delete en foro/signals.py): desde “Eliminar mi cuenta”, el panel de
    administración o la consola. Si no, sus hilos quedarían con autor vacío (on_delete=SET_NULL) y
    romperían el tablón de todos al intentar enlazar a un perfil que no existe.
    """
    from foro.models import Hilo, Respuesta, RespuestaSugerencia, Sugerencia
    # Hilo.likes_count es un contador guardado: al desaparecer sus likes hay que descontarlos.
    Hilo.objects.filter(likes=usuario).update(likes_count=Greatest(F('likes_count') - 1, 0))
    Hilo.objects.filter(autor=usuario).delete()
    Respuesta.objects.filter(autor=usuario).delete()
    Sugerencia.objects.filter(usuario=usuario).delete()
    RespuestaSugerencia.objects.filter(autor=usuario).delete()


def eliminar_cuenta(usuario):
    from foro.models import Notificacion, Reporte

    with transaction.atomic():
        Reporte.objects.filter(reportado=usuario).update(
            contenido_copia=Concat(Value(f'[Cuenta eliminada: @{usuario.username}] '), 'contenido_copia')
        )
        # Avisos que solo existían por algo que hizo esta persona ("X te siguió", "X comentó"...).
        avisos = list(Notificacion.objects.filter(actores=usuario).values_list('pk', flat=True))
        usuario.delete()  # borrar_contenido (señal) y en cascada: mensajes, stickers, votos, likes, push...
        Notificacion.objects.filter(pk__in=avisos).annotate(n=Count('actores')).filter(n=0).delete()
