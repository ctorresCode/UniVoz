"""
Notificaciones push (Web Push): llegan al celular o al PC aunque UniVoz esté cerrada.

  * El navegador se suscribe (static/js/pwa.js) y guardamos su endpoint en SuscripcionPush.
  * Para avisar se cifra un mensaje corto y se envía al servicio push del navegador (Google,
    Apple, Mozilla) firmado con nuestras claves VAPID (VAPID_PUBLIC_KEY / VAPID_PRIVATE_KEY).
  * Se envía en segundo plano y después de confirmar la transacción: nunca retrasa ni rompe la
    petición del usuario. Las suscripciones caducadas (404/410) se borran solas.
  * Antispam: como mucho un aviso del mismo tipo y objeto por minuto (p. ej. una ráfaga de likes).
"""
import json
import logging
import threading

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.urls import reverse

logger = logging.getLogger(__name__)

ESPERA_ENTRE_AVISOS = 60


def activo():
    return bool(getattr(settings, 'VAPID_PUBLIC_KEY', '') and getattr(settings, 'VAPID_PRIVATE_KEY', ''))


def _enviar(suscripciones, datos):
    from pywebpush import WebPushException, webpush
    from usuarios.models import SuscripcionPush

    caducadas = []
    for s in suscripciones:
        try:
            webpush(
                subscription_info={'endpoint': s['endpoint'], 'keys': {'p256dh': s['p256dh'], 'auth': s['auth']}},
                data=json.dumps(datos),
                vapid_private_key=settings.VAPID_PRIVATE_KEY,
                vapid_claims={'sub': f'mailto:{settings.CORREO_CONTACTO}'},
                ttl=24 * 3600,
                timeout=10,
            )
        except WebPushException as e:
            codigo = getattr(e.response, 'status_code', None)
            if codigo in (404, 410):
                caducadas.append(s['endpoint'])
            else:
                logger.warning('Push rechazado (%s): %s', codigo, str(e)[:200])
        except Exception:
            logger.exception('No se pudo enviar un push')
    if caducadas:
        SuscripcionPush.objects.filter(endpoint__in=caducadas).delete()


def avisar(usuario, titulo, cuerpo, url='/', clave_antispam=None):
    """Envía un push a todos los dispositivos de `usuario` (en segundo plano, al confirmar)."""
    if not activo() or usuario is None:
        return
    if clave_antispam and not cache.add(f'push:{usuario.pk}:{clave_antispam}', 1, ESPERA_ENTRE_AVISOS):
        return
    datos = {'titulo': titulo[:80], 'cuerpo': (cuerpo or '')[:140], 'url': url, 'etiqueta': clave_antispam or url}

    def lanzar():
        suscripciones = list(usuario.suscripciones_push.values('endpoint', 'p256dh', 'auth'))
        if suscripciones:
            threading.Thread(target=_enviar, args=(suscripciones, datos), daemon=True).start()

    transaction.on_commit(lanzar)


def url_de_notificacion(notif, actor):
    if notif.sugerencia_id:
        return reverse('detalle_sugerencia', kwargs={'public_id': notif.sugerencia.public_id})
    if notif.hilo_id:
        return reverse('detalle_hilo', kwargs={'public_id': notif.hilo.public_id})
    if actor is not None:
        return reverse('perfil_usuario', kwargs={'username': actor.username})
    return '/'


def avisar_notificacion(notif, actor):
    """Push para una notificación del panel (likes, respuestas, seguidores...)."""
    if not activo() or notif is None or actor is None:
        return
    objeto = notif.respuesta_id or notif.hilo_id or notif.sugerencia_id or actor.pk
    accion = notif.texto_accion()
    # "A ana le ha gustado tu hilo" / "ana, bob y 2 más comentaron en tu hilo"
    sujeto = notif.texto_nombres() or actor.username
    texto = f"{'A ' if accion.startswith(('le ', 'les ')) else ''}{sujeto} {accion}"
    avisar(
        notif.destinatario,
        'UniVoz',
        texto,
        url_de_notificacion(notif, actor),
        clave_antispam=f'{notif.tipo}:{objeto}',
    )
