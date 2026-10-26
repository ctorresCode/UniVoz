"""
Avisos de moderación: correo a CORREOS_MODERACION (soporte.univoz@gmail.com), notificación
push al equipo (usuarios con rol staff o admin activos) y, si está configurado, el canal #moderación
del Discord del equipo (foro/discord.py: ahí solo el motivo y el enlace, nunca datos de nadie).

  * Reporte GRAVE (acoso, contenido sexual, exponer a alguien, violencia): correo + notificación
    push al instante. Si el mismo contenido recibe varios reportes seguidos, se avisa una vez cada
    10 minutos para no inundar al equipo.
  * El resto se revisa con el resumen diario (comando `resumen_reportes`, lo lanza Heroku Scheduler).

Se envía en segundo plano y después de guardar el reporte: nunca retrasa ni rompe la petición.
"""
import logging
import threading

from django.conf import settings
from django.core.cache import cache
from django.core.mail import send_mail
from django.db import transaction
from django.urls import reverse
from django.utils.text import Truncator

logger = logging.getLogger(__name__)

MOTIVOS_GRAVES = {'acoso', 'sexual', 'privado', 'violencia'}
ESPERA_MISMO_CONTENIDO = 600


def equipo_de_moderacion():
    from usuarios.models import UsuarioForo
    return list(UsuarioForo.objects.filter(rol__in=[UsuarioForo.ROL_STAFF, UsuarioForo.ROL_ADMIN], is_active=True))


def correos_de_moderacion():
    """A dónde van los correos de moderación (CORREOS_MODERACION; por defecto el de soporte)."""
    return [c.strip() for c in getattr(settings, 'CORREOS_MODERACION', []) if c.strip()]


def url_del_sitio(ruta):
    base = getattr(settings, 'SITIO_URL', '') or f"https://{settings.ALLOWED_HOSTS[0]}"
    return base.rstrip('/') + ruta


def _clave_contenido(reporte):
    objeto = reporte.hilo_id or reporte.respuesta_id or reporte.mensaje_id or reporte.reportado_id
    return f'alerta-reporte:{reporte.tipo}:{objeto}'


def _enviar_correos(destinatarios, asunto, cuerpo):
    try:
        send_mail(asunto, cuerpo, settings.DEFAULT_FROM_EMAIL, destinatarios, fail_silently=False)
    except Exception:
        logger.exception('No se pudo enviar el aviso de moderación por correo')


def avisar_reporte_grave(reporte):
    """Llamar justo después de crear un reporte. Solo actúa si el motivo es grave."""
    if reporte.motivo not in MOTIVOS_GRAVES:
        return
    if not cache.add(_clave_contenido(reporte), 1, ESPERA_MISMO_CONTENIDO):
        return

    def lanzar():
        from foro.push import avisar
        equipo = equipo_de_moderacion()  # reciben el push
        enlace = url_del_sitio(reverse('moderacion') + f'#caso-{reporte.pk}')
        motivo = reporte.get_motivo_display()
        reportado = reporte.reportado.username if reporte.reportado else '(desconocido)'
        texto = Truncator(reporte.contenido_copia or '').chars(300) or '(sin texto)'
        cuerpo = (
            f'Nuevo reporte GRAVE en UniVoz\n\n'
            f'Motivo: {motivo}\n'
            f'Tipo: {reporte.get_tipo_display()}\n'
            f'Usuario reportado: {reportado}\n'
            f'Contenido: {texto}\n'
            f'Detalle del que reporta: {reporte.detalle or "-"}\n\n'
            f'Revisarlo ahora: {enlace}\n'
        )
        correos = correos_de_moderacion()
        if correos:
            threading.Thread(
                target=_enviar_correos, args=(correos, f'⚠️ Reporte grave: {motivo} ({reportado})', cuerpo),
                daemon=True,
            ).start()
        from foro import discord
        discord.avisar('moderacion', f'🚨 **Reporte grave pendiente** · {motivo} ({reporte.get_tipo_display().lower()})\n'
                                     f'Atiéndelo en el panel de moderación: {enlace}')
        for persona in equipo:
            avisar(persona, '⚠️ Reporte grave', f'{motivo} · {reportado}',
                   reverse('moderacion') + f'#caso-{reporte.pk}',
                   clave_antispam=f'reporte-grave:{reporte.pk}')

    transaction.on_commit(lanzar)
