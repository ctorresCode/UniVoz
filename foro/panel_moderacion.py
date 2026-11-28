"""
Panel de moderación para el staff (y el admin), dentro de UniVoz: /moderacion/.

Los reportes pendientes se agrupan por contenido (varios reportes del mismo hilo son un solo
caso). Acciones: descartar (y devolver el contenido si se ocultó solo por reportes), marcar
resuelto, ocultar el hilo o comentario, y suspender la cuenta reportada (solo estudiantes).
Cada acción queda registrada con quién la hizo (Reporte.revisado_por / accion / revisado_en).
Para cualquiera sin rol staff o admin, todo esto da 404.
"""
import logging
from collections import Counter

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.templatetags.static import static
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from foro.vivo import actualizar_visibilidad
from foro.alertas import MOTIVOS_GRAVES
from foro.models import Hilo, Reporte, Respuesta
from foro.notificaciones import CLAVE_CAMBIOS_MODERACION, avisar_cambio_en_moderacion
from usuarios.models import UsuarioForo

logger = logging.getLogger(__name__)

MAX_PENDIENTES = 500
MAX_HISTORIAL = 60


def _solo_staff(request):
    if not getattr(request.user, 'puede_moderar', False):
        raise Http404


CAMPO_POR_TIPO = {
    Reporte.TIPO_HILO: 'hilo_id', Reporte.TIPO_COMENTARIO: 'respuesta_id',
    Reporte.TIPO_MENSAJE: 'mensaje_id', Reporte.TIPO_USUARIO: 'reportado_id',
}


def _clave(reporte):
    """Qué se reportó: los reportes con la misma clave son un mismo caso."""
    campo = CAMPO_POR_TIPO[reporte.tipo]
    return reporte.tipo, campo[:-3], getattr(reporte, campo)


def _clave_de_caso(reporte):
    """Como _clave, pero si el contenido ya se borró cada reporte es su propio caso."""
    clave = _clave(reporte)
    return clave if clave[2] is not None else ('suelto', 'pk', reporte.pk)


def _reportes_del_caso(reporte):
    tipo, campo, valor = _clave(reporte)
    if valor is None:  # el contenido ya no existe: el caso es solo este reporte
        return Reporte.objects.filter(pk=reporte.pk, estado=Reporte.PENDIENTE)
    return Reporte.objects.filter(estado=Reporte.PENDIENTE, tipo=tipo, **{campo: valor})


def _imagenes(reporte):
    try:
        if reporte.hilo:
            return [img.url for img in reporte.hilo.imagenes_lista]
        if reporte.respuesta:
            r = reporte.respuesta
            return [u for u in (r.imagen.url if r.imagen else '', r.sticker_url) if u]
        if reporte.mensaje:
            urls = [img.url for img in reporte.mensaje.imagenes_lista]
            if reporte.mensaje.sticker_id:
                urls.append(reporte.mensaje.sticker.imagen.url)
            elif reporte.mensaje.sticker_univoz:
                urls.append(static(f'stickers/{reporte.mensaje.sticker_univoz}.webp'))
            return urls
        if reporte.tipo == Reporte.TIPO_USUARIO and reporte.reportado:
            return [f.url for f in (reporte.reportado.avatar, reporte.reportado.banner, reporte.reportado.fondo_foto) if f]
    except Exception:  # un archivo que ya no está no debe romper el panel
        logger.exception('No se pudieron leer las imágenes del reporte %s', reporte.pk)
    return []


def _pruebas(reportes):
    """Fotos de prueba que adjuntaron quienes denunciaron (bucket privado: enlaces firmados)."""
    try:
        return [p.imagen.url for r in reportes for p in r.pruebas.all() if p.imagen]
    except Exception:
        logger.exception('No se pudieron leer las pruebas del caso')
        return []


def _audios(reportes):
    """Copias de las notas de voz de la persona denunciada (se guardan al denunciar)."""
    try:
        return [p.audio.url for r in reportes for p in r.pruebas.all() if p.audio]
    except Exception:
        logger.exception('No se pudieron leer las notas de voz del caso')
        return []


def _enlace(reporte):
    if reporte.hilo and reporte.hilo.activo:
        return reverse('detalle_hilo', args=[reporte.hilo.public_id])
    if reporte.respuesta and reporte.respuesta.activo and reporte.respuesta.hilo.activo:
        return reverse('detalle_respuesta', args=[reporte.respuesta.public_id])
    if reporte.tipo == Reporte.TIPO_USUARIO and reporte.reportado:
        return reverse('perfil_usuario', args=[reporte.reportado.username])
    return ''


def _oculto(reporte):
    objeto = reporte.hilo or reporte.respuesta
    return objeto is not None and not objeto.activo


def total_casos_pendientes():
    """Cuántos casos (no reportes) faltan por revisar: varios reportes de lo mismo cuentan uno."""
    # Misma agrupación que casos_pendientes(), para que el número coincida con las tarjetas.
    campos = ('pk', 'tipo', *CAMPO_POR_TIPO.values())
    claves = set()
    for fila in Reporte.objects.filter(estado=Reporte.PENDIENTE).values(*campos)[:MAX_PENDIENTES]:
        valor = fila[CAMPO_POR_TIPO[fila['tipo']]]
        claves.add((fila['tipo'], valor) if valor is not None else ('suelto', fila['pk']))
    return len(claves)


def casos_pendientes():
    reportes = (
        Reporte.objects.filter(estado=Reporte.PENDIENTE)
        .select_related('reportado', 'reportante', 'hilo', 'respuesta', 'respuesta__hilo', 'mensaje', 'mensaje__sticker')
        .prefetch_related('pruebas')
        .order_by('-fecha')[:MAX_PENDIENTES]
    )
    casos = {}
    for r in reportes:
        casos.setdefault(_clave_de_caso(r), []).append(r)

    recibidos = Counter(
        Reporte.objects.filter(reportado_id__in={r[0].reportado_id for r in casos.values()} - {None})
        .values_list('reportado_id', flat=True)
    )
    resultado = []
    for grupo in casos.values():
        ultimo = grupo[0]
        motivos = Counter(r.get_motivo_display() for r in grupo)
        reportado = ultimo.reportado
        resultado.append({
            'reporte': ultimo,
            'reportes': grupo,
            'total': len(grupo),
            'motivos': motivos.most_common(),
            'grave': any(r.motivo in MOTIVOS_GRAVES for r in grupo),
            'automatico': any(r.reportante_id is None for r in grupo),
            'detalles': list(dict.fromkeys(r.detalle for r in grupo if r.detalle))[:5],
            'imagenes': _imagenes(ultimo),
            'pruebas': _pruebas(grupo),
            'audios': _audios(grupo),
            'enlace': _enlace(ultimo),
            'oculto': _oculto(ultimo),
            'se_puede_ocultar': bool(ultimo.hilo or ultimo.respuesta) and not _oculto(ultimo),
            'se_puede_suspender': bool(reportado and reportado.is_active and reportado.rol == UsuarioForo.ROL_ESTUDIANTE),
            'reportes_recibidos': recibidos.get(ultimo.reportado_id, 0),
        })
    # Primero lo grave; dentro, lo más reciente.
    resultado.sort(key=lambda c: (not c['grave'], -c['reporte'].fecha.timestamp()))
    return resultado


def historial():
    """Últimas acciones del equipo: una fila por caso cerrado (no por cada reporte)."""
    vistos, filas = set(), []
    revisados = (
        Reporte.objects.exclude(revisado_por=None).exclude(accion='')
        .select_related('revisado_por', 'reportado').order_by('-revisado_en')[:MAX_HISTORIAL * 4]
    )
    for r in revisados:
        clave = (r.revisado_por_id, r.accion, r.revisado_en.replace(microsecond=0), r.reportado_id, r.tipo)
        if clave in vistos:
            continue
        vistos.add(clave)
        filas.append(r)
        if len(filas) >= MAX_HISTORIAL:
            break
    return filas


@login_required
@never_cache
def moderacion(request):
    _solo_staff(request)
    pestana = 'historial' if request.GET.get('ver') == 'historial' else 'pendientes'
    contexto = {
        'pestana': pestana, 'total_pendientes': total_casos_pendientes(),
        'version': cache.get(CLAVE_CAMBIOS_MODERACION, 0),
    }
    if pestana == 'historial':
        contexto['historial'] = historial()
    else:
        contexto['casos'] = casos_pendientes()
    # ?parcial=1: solo la lista, para refrescarla en vivo sin recargar la página.
    plantilla = 'foro/partials/moderacion_contenido.html' if request.GET.get('parcial') else 'foro/moderacion.html'
    return render(request, plantilla, contexto)


def _cerrar(reportes, estado, accion, moderador):
    return reportes.update(estado=estado, accion=accion, revisado_por=moderador, revisado_en=timezone.now())


@login_required
@require_POST
def moderar_reporte(request, pk):
    _solo_staff(request)
    reporte = get_object_or_404(Reporte.objects.select_related('reportado', 'hilo', 'respuesta'), pk=pk)
    accion = request.POST.get('accion')
    yo = request.user
    if reporte.estado != Reporte.PENDIENTE:
        messages.info(request, 'Alguien del equipo ya revisó este caso.')
        return redirect('moderacion')

    with transaction.atomic():
        caso = _reportes_del_caso(reporte)
        if accion == 'descartar':
            # No incumple las reglas: si se ocultó solo por acumular reportes, vuelve a verse
            # (salvo que su autor esté suspendido: entonces sigue oculto).
            if reporte.hilo_id:
                actualizar_visibilidad(Hilo.objects.filter(pk=reporte.hilo_id, autor__is_active=True), True)
            if reporte.respuesta_id:
                actualizar_visibilidad(Respuesta.objects.filter(pk=reporte.respuesta_id, autor__is_active=True), True)
            _cerrar(caso, Reporte.DESCARTADO, 'descartar', yo)
            texto = 'Caso descartado. Si el contenido estaba oculto, ya se ve de nuevo.'
        elif accion == 'resolver':
            _cerrar(caso, Reporte.RESUELTO, 'resolver', yo)
            texto = 'Caso marcado como resuelto.'
        elif accion == 'ocultar' and (reporte.hilo_id or reporte.respuesta_id):
            if reporte.hilo_id:
                actualizar_visibilidad(Hilo.objects.filter(pk=reporte.hilo_id), False)
            else:
                actualizar_visibilidad(Respuesta.objects.filter(pk=reporte.respuesta_id), False)
            _cerrar(caso, Reporte.RESUELTO, 'ocultar', yo)
            texto = 'Contenido ocultado. Ya nadie lo ve.'
        elif accion == 'suspender':
            usuario = reporte.reportado
            if not usuario or usuario.rol != UsuarioForo.ROL_ESTUDIANTE:
                messages.error(request, 'Solo se pueden suspender cuentas de estudiantes.')
                return redirect('moderacion')
            from usuarios.suspension import suspender
            suspender(UsuarioForo.objects.filter(pk=usuario.pk))
            _cerrar(caso, Reporte.RESUELTO, 'suspender', yo)
            _cerrar(Reporte.objects.filter(estado=Reporte.PENDIENTE, reportado=usuario), Reporte.RESUELTO, 'suspender', yo)
            texto = f'@{usuario.username} quedó suspendido: no puede iniciar sesión y su contenido se ocultó.'
        else:
            raise Http404
        transaction.on_commit(avisar_cambio_en_moderacion)  # el resto del equipo lo ve al momento
    logger.info('Moderación: %s hizo “%s” en el reporte %s', yo.username, accion, reporte.pk)
    messages.success(request, texto)
    return redirect('moderacion')
