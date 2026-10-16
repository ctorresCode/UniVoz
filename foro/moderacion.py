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


def leer_motivo(request):
    """(motivo, detalle) del formulario de reporte; motivo desconocido o ausente -> 'otro'."""
    motivo = request.POST.get('motivo')
    if motivo not in MOTIVOS_VALIDOS:
        motivo = 'otro'
    detalle, _ = limpiar_texto(request.POST.get('detalle'), 500, requerido=False)
    return motivo, (detalle or '')[:500]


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
        type(instancia).objects.filter(pk=instancia.pk).update(activo=False)
        transaction.on_commit(_avisar_panel)
        logger.warning('%s %s ocultado automáticamente tras %s reportes', type(instancia).__name__, instancia.pk, total)
        return True
    return False
