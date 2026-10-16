"""
Eliminar una cuenta y todos sus datos (lo pide la persona desde Cuenta → Seguridad).

Se borran su perfil, sus hilos, comentarios, ideas y respuestas (con sus fotos: foro/archivos.py
borra los archivos al eliminar las filas), sus mensajes, stickers, votos, likes, notificaciones y
suscripciones push. Solo se conservan los reportes que recibió, con la copia del contenido y su
nombre de usuario anotado, para poder atender un abuso aunque borre la cuenta.
"""
from django.db import transaction
from django.db.models import Count, F, Value
from django.db.models.functions import Concat, Greatest


def eliminar_cuenta(usuario):
    from foro.models import Hilo, Notificacion, Reporte, Respuesta, RespuestaSugerencia, Sugerencia

    with transaction.atomic():
        # Hilo.likes_count es un contador guardado: al desaparecer sus likes hay que descontarlos.
        Hilo.objects.filter(likes=usuario).update(likes_count=Greatest(F('likes_count') - 1, 0))
        Reporte.objects.filter(reportado=usuario).update(
            contenido_copia=Concat(Value(f'[Cuenta eliminada: @{usuario.username}] '), 'contenido_copia')
        )
        # Su contenido (no se queda "huérfano" con autor vacío).
        Hilo.objects.filter(autor=usuario).delete()
        Respuesta.objects.filter(autor=usuario).delete()
        Sugerencia.objects.filter(usuario=usuario).delete()
        RespuestaSugerencia.objects.filter(autor=usuario).delete()
        # Avisos que solo existían por algo que hizo esta persona ("X te siguió", "X comentó"...).
        avisos = list(Notificacion.objects.filter(actores=usuario).values_list('pk', flat=True))
        usuario.delete()  # en cascada: mensajes, stickers, votos, likes, notificaciones propias, push…
        Notificacion.objects.filter(pk__in=avisos).annotate(n=Count('actores')).filter(n=0).delete()
