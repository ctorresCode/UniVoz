"""Reportes de contenido y usuarios (hilos, comentarios, mensajes privados y perfiles)."""
import logging

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from foro.alertas import avisar_reporte_grave
from foro.models import Reporte
from foro.utils import limpiar_texto

logger = logging.getLogger(__name__)

MOTIVOS_VALIDOS = {clave for clave, _ in Reporte.MOTIVOS}


def leer_motivo(request, max_detalle=500):
    """(motivo, detalle) del formulario de reporte; motivo desconocido o ausente -> 'otro'."""
    motivo = request.POST.get('motivo')
    if motivo not in MOTIVOS_VALIDOS:
        motivo = 'otro'
    detalle, _ = limpiar_texto(request.POST.get('detalle'), max_detalle, requerido=False)
    return motivo, (detalle or '')[:max_detalle]


def crear_reporte(request, tipo, reportado, contenido='', **objeto):
    """Crea el reporte (una vez por persona y objeto). Devuelve True si es nuevo."""
    motivo, detalle = leer_motivo(request)
    try:
        with transaction.atomic():
            reporte = Reporte.objects.create(
                tipo=tipo, motivo=motivo, detalle=detalle, reportante=request.user,
                reportado=reportado, contenido_copia=contenido or '', **objeto,
            )
    except IntegrityError:
        return False  # ya lo había reportado
    avisar_reporte_grave(reporte)  # correo + push al equipo si es acoso, sexual, exponer o violencia
    transaction.on_commit(_avisar_panel)  # el panel de moderación abierto lo muestra al momento
    return True


MAX_PRUEBAS = 6
MAX_DETALLE_DENUNCIA = 3000
MENSAJES_DE_PRUEBA = 15


def copia_de_conversacion(usuario, otro):
    """Los últimos mensajes entre los dos, como texto (se guarda con la denuncia, como hace WhatsApp)."""
    from django.db.models import Q

    from usuarios.models import Mensaje
    mensajes = list(Mensaje.objects.filter(
        Q(remitente=usuario, destinatario=otro) | Q(remitente=otro, destinatario=usuario)
    ).select_related('remitente').order_by('-id')[:MENSAJES_DE_PRUEBA])[::-1]
    lineas = [f'[{timezone.localtime(m.fecha_envio):%d/%m %H:%M}] {m.remitente.username}: {m.resumen or "(foto)"}' for m in mensajes]
    return '\n'.join(lineas)


def crear_denuncia(request, reportado, pruebas, copia=None, sus_mensajes=None):
    """
    Denuncia de una persona desde el chat: motivo, texto largo, fotos de prueba (ya validadas) y los
    últimos mensajes de la conversación. Si ya la habías denunciado, se suma a esa denuncia (con su
    texto nuevo y sus fotos) y vuelve a quedar pendiente. `sus_mensajes`: los que te mandó en esa
    conversación; de sus últimas notas de voz se guarda una copia para que moderación las escuche.
    """
    from foro.models import PruebaReporte
    from usuarios.audios import copias_para_denuncia
    motivo, detalle = leer_motivo(request, MAX_DETALLE_DENUNCIA)
    if copia is None:
        copia = copia_de_conversacion(request.user, reportado)
    with transaction.atomic():
        reporte = Reporte.objects.select_for_update().filter(
            tipo=Reporte.TIPO_USUARIO, reportante=request.user, reportado=reportado).first()
        if reporte is None:
            reporte = Reporte.objects.create(
                tipo=Reporte.TIPO_USUARIO, motivo=motivo, detalle=detalle, reportante=request.user,
                reportado=reportado, contenido_copia=copia,
            )
        else:
            if detalle and detalle not in reporte.detalle:
                reporte.detalle = (detalle + ('\n\n— Antes: ' + reporte.detalle if reporte.detalle else ''))[:MAX_DETALLE_DENUNCIA]
            reporte.motivo, reporte.contenido_copia = motivo, copia
            reporte.estado, reporte.accion, reporte.revisado_en, reporte.revisado_por = Reporte.PENDIENTE, '', None, None
            reporte.fecha = timezone.now()
            reporte.save()
        for archivo in pruebas:
            PruebaReporte.objects.create(reporte=reporte, imagen=archivo)
        if sus_mensajes is not None:
            ya = set(reporte.pruebas.exclude(mensaje_origen=None).values_list('mensaje_origen', flat=True))
            for mensaje_id, audio in copias_para_denuncia(sus_mensajes, ya_copiados=ya):
                PruebaReporte.objects.create(reporte=reporte, audio=audio, mensaje_origen=mensaje_id)
    avisar_reporte_grave(reporte)
    transaction.on_commit(_avisar_panel)
    return reporte


def _avisar_panel():
    from foro.notificaciones import avisar_cambio_en_moderacion
    avisar_cambio_en_moderacion()


def reportes_validos(**objeto):
    """
    Reportes de cuentas con cierta antigüedad: así no basta con crear cuentas nuevas para
    tumbar contenido ajeno.
    """
    fecha_limite = timezone.now() - settings.REPORTES_ANTIGUEDAD_MINIMA
    return Reporte.objects.filter(
        reportante__date_joined__lte=fecha_limite, reportante__is_active=True, **objeto
    ).count()


def ocultar_si_llega_al_umbral(instancia, **objeto):
    """Oculta (activo=False) un hilo o comentario al alcanzar REPORTES_PARA_OCULTAR reportes válidos."""
    total = reportes_validos(**objeto)
    if total >= settings.REPORTES_PARA_OCULTAR:
        from foro.vivo import actualizar_visibilidad
        actualizar_visibilidad(type(instancia).objects.filter(pk=instancia.pk), False)
        transaction.on_commit(_avisar_panel)
        logger.warning('%s %s ocultado automáticamente tras %s reportes', type(instancia).__name__, instancia.pk, total)
        return True
    return False
