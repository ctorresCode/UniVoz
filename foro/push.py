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

logger = logging.getLogger(__name__)

ESPERA_ENTRE_AVISOS = 60


def activo():
    return bool(getattr(settings, 'VAPID_PUBLIC_KEY', '') and getattr(settings, 'VAPID_PRIVATE_KEY', ''))


def _enviar(suscripciones, datos, ttl=24 * 3600):
    from pywebpush import WebPushException, webpush
    from usuarios.models import SuscripcionPush

    caducadas = []
    for s in suscripciones:
        try:
            r = webpush(
                subscription_info={'endpoint': s['endpoint'], 'keys': {'p256dh': s['p256dh'], 'auth': s['auth']}},
                data=json.dumps(datos),
                vapid_private_key=settings.VAPID_PRIVATE_KEY,
                vapid_claims={'sub': f'mailto:{settings.CORREO_CONTACTO}'},
                ttl=ttl,
                timeout=10,
                # Prioridad alta: Android entrega el aviso al momento aunque el teléfono esté en reposo
                # y la app cerrada (con "normal" lo retiene hasta que se despierta, para ahorrar batería).
                headers={'Urgency': 'high'},
            )
            # Sin datos personales: el tipo de aviso, el servicio (Google/Apple/Mozilla) y la respuesta
            logger.info('Push “%s” → %s: %s%s', datos.get('etiqueta', ''), s['endpoint'].split('/')[2],
                        getattr(r, 'status_code', '?'), ' (en silencio)' if datos.get('silencioso') else '')
        except WebPushException as e:
            codigo = getattr(e.response, 'status_code', None)
            if codigo in (404, 410):
                logger.info('Push: dispositivo dado de baja por el servicio (%s), se borra', codigo)
                caducadas.append(s['endpoint'])
            else:
                logger.warning('Push rechazado (%s): %s', codigo, str(e)[:200])
        except Exception:
            logger.exception('No se pudo enviar un push')
    if caducadas:
        SuscripcionPush.objects.filter(endpoint__in=caducadas).delete()


def _enviar_en_hilo(suscripciones, datos, ttl=24 * 3600):
    """_enviar desde un hilo propio. Al borrar las suscripciones caducadas ese hilo toma una conexión del
    pool de la BD, y Django solo las devuelve al final de cada petición, no al terminar un hilo suelto:
    sin el close() se quedaba prestada para siempre. Con 10 así, UniVoz se quedaba sin conexiones
    (“couldn't get a connection after 10.00 sec”) hasta reiniciarse."""
    from django.db import connection
    try:
        _enviar(suscripciones, datos, ttl)
    finally:
        connection.close()  # con el pool: la devuelve


def avisar(usuario, titulo, cuerpo, url='/', clave_antispam=None, etiqueta=None, extra=None, ttl=24 * 3600,
           repetir_en_silencio=False):
    """Envía un push a todos los dispositivos de `usuario` (en segundo plano, al confirmar).

    `clave_antispam`: como mucho un aviso por minuto con esa clave; los demás no se mandan...
    `repetir_en_silencio`: ...salvo en los chats: ahí cada mensaje manda su aviso, pero los que llegan dentro
    del minuto reemplazan al anterior SIN sonar ni vibrar (antes no llegaban: de 3 notas de voz seguidas
    solo te enterabas de la primera).
    `etiqueta`: un aviso nuevo con la misma etiqueta reemplaza al anterior (p. ej. “Llamada perdida”
    sustituye a “te está llamando”). `extra` va tal cual al service worker (botones, vibración...).
    `ttl`: si el teléfono no lo recibe en ese tiempo, el servicio push lo descarta."""
    if not activo() or usuario is None or not usuario.is_active:  # una cuenta suspendida no recibe avisos
        return
    silencioso = False
    if clave_antispam and not cache.add(f'push:{usuario.pk}:{clave_antispam}', 1, ESPERA_ENTRE_AVISOS):
        if not repetir_en_silencio:
            return
        silencioso = True
    datos = {'titulo': titulo[:80], 'cuerpo': (cuerpo or '')[:140], 'url': url, 'etiqueta': etiqueta or clave_antispam or url, **(extra or {})}
    if silencioso:
        datos['silencioso'] = True

    def lanzar():
        suscripciones = list(usuario.suscripciones_push.values('endpoint', 'p256dh', 'auth'))
        if suscripciones:
            threading.Thread(target=_enviar_en_hilo, args=(suscripciones, datos, ttl), daemon=True).start()

    transaction.on_commit(lanzar)


def foto_de(usuario):
    """La foto de perfil de quien escribe, da like o llama: sale en la notificación como en WhatsApp (en Android;
    iPhone pone siempre el icono de la app). Sin foto, el logo de UniVoz (static/js/sw.js)."""
    try:
        return usuario.avatar.url if usuario is not None and usuario.avatar else ''
    except Exception:
        return ''


def titulo_de(notif):
    """Título de cada aviso: qué pasó, de un vistazo (el texto de abajo dice quién y dónde)."""
    from foro.models import Notificacion as N
    return {
        N.TIPO_LIKE_HILO: 'Nuevo me gusta',
        N.TIPO_LIKE_RESPUESTA: 'Nuevo me gusta',
        N.TIPO_COMENTARIO: 'Nuevo comentario',
        N.TIPO_SEGUIDOR: 'Nuevo seguidor',
        N.TIPO_RETO: 'Te retaron',
        N.TIPO_LIKE_SUGERENCIA: 'Apoyaron tu idea',
        N.TIPO_COMENTARIO_SUGERENCIA: 'Respondieron a tu idea',
        N.TIPO_MENCION: 'Te mencionaron',
    }.get(notif.tipo, 'UniVoz')


def url_de_notificacion(notif, actor):
    return notif.url(actor)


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
        titulo_de(notif),
        texto,
        url_de_notificacion(notif, actor),
        clave_antispam=f'{notif.tipo}:{objeto}',
        extra={'icono': foto_de(actor)},
    )
