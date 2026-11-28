"""
Tiempo real propio.

Cuando se crea un hilo, un comentario, un like... se anota un evento con SOLO los ids públicos
(nunca contenido ni datos privados), con el formato {eventType, table, new, old, seq}
(ver window.getVivo en usuarios/templates/base.html). Llega a las páginas de dos formas:

  * Al instante por websocket (/ws/vivo/, foro/consumidores.py): cada evento se difunde al grupo
    “vivo” de Django Channels (Redis en producción).
  * Como respaldo, consultando /vivo/?desde=<n>: si el websocket no conecta (red que lo bloquea,
    reinicio del servidor...) y, cada poco, para ponerse al día por si se perdió algo.

  * Los eventos se guardan en Redis (los últimos MAX_EVENTOS); sin Redis (desarrollo/tests),
    en memoria del proceso.
  * Se anotan al confirmar la transacción: cuando la página pide la tarjeta, la fila ya existe.
  * /vivo/ no toca la sesión ni la base de datos, y cada proceso reutiliza la lista leída de
    Redis durante 1 s: miles de pestañas abiertas cuestan muy poco.
"""
import json
import logging
import threading
import time
from collections import deque

from django.conf import settings
from django.db import transaction
from django.db.models.signals import m2m_changed, post_delete, post_save
from django.http import JsonResponse
from django.views.decorators.http import require_GET

from foro.models import Hilo, Respuesta, RespuestaSugerencia, Sugerencia
from foro.utils import a_int

logger = logging.getLogger(__name__)
GRUPO_WEBSOCKET = 'vivo'

MAX_EVENTOS = 500
CLAVE_LISTA = 'univoz:vivo:eventos'
CLAVE_SEQ = 'univoz:vivo:seq'

# tabla -> columnas públicas que se envían en cada evento
COLUMNAS = {
    'foro_hilo': ('id', 'autor_id', 'activo'),
    'foro_respuesta': ('id', 'hilo_id', 'autor_id', 'respuesta_padre_id', 'activo'),
    'foro_sugerencia': ('id', 'usuario_id'),
    'foro_respuestasugerencia': ('id', 'sugerencia_id', 'respuesta_padre_id', 'autor_id'),
    'foro_encuesta': ('hilo_id',),  # alguien votó: solo se sabe qué encuesta cambió, nunca quién ni qué
}


# ---------- Almacén de eventos ----------

def _redis():
    if 'django_redis' not in settings.CACHES['default']['BACKEND']:
        return None
    try:
        from django_redis import get_redis_connection
        return get_redis_connection('default')
    except Exception:
        return None


_memoria = deque(maxlen=MAX_EVENTOS)
_memoria_seq = [0]
_candado = threading.Lock()


def publicar(evento):
    """Añade un evento (dict sin 'seq'). Nunca lanza excepciones: el tiempo real es accesorio."""
    try:
        r = _redis()
        if r is None:
            with _candado:
                _memoria_seq[0] += 1
                completo = {**evento, 'seq': _memoria_seq[0]}
                _memoria.appendleft(completo)
        else:
            completo = {**evento, 'seq': r.incr(CLAVE_SEQ)}
            tuberia = r.pipeline()
            tuberia.lpush(CLAVE_LISTA, json.dumps(completo, separators=(',', ':')))
            tuberia.ltrim(CLAVE_LISTA, 0, MAX_EVENTOS - 1)
            tuberia.execute()
    except Exception:
        return
    difundir(completo)


def difundir(evento):
    """Empuja el evento a todas las páginas conectadas por websocket (si falla, llegará por /vivo/)."""
    try:
        from asgiref.sync import async_to_sync
        from channels.layers import get_channel_layer
        capa = get_channel_layer()
        if capa is not None:
            async_to_sync(capa.group_send)(GRUPO_WEBSOCKET, {'type': 'vivo.evento', 'evento': evento})
    except Exception:
        logger.warning('No se pudo difundir un evento por websocket', exc_info=True)


_cache_local = {'hasta': 0.0, 'eventos': [], 'ultimo': 0}


def eventos_recientes():
    """(eventos de más nuevo a más viejo, último seq). Cacheado 1 s por proceso."""
    ahora = time.monotonic()
    if ahora < _cache_local['hasta']:
        return _cache_local['eventos'], _cache_local['ultimo']
    r = _redis()
    if r is None:
        with _candado:
            eventos, ultimo = list(_memoria), _memoria_seq[0]
    else:
        try:
            eventos = [json.loads(e) for e in r.lrange(CLAVE_LISTA, 0, MAX_EVENTOS - 1)]
            ultimo = int(r.get(CLAVE_SEQ) or 0)
        except Exception:
            eventos, ultimo = [], 0
    _cache_local.update(hasta=ahora + 1.0, eventos=eventos, ultimo=ultimo)
    return eventos, ultimo


def _al_confirmar(evento):
    transaction.on_commit(lambda: publicar(evento))


def avisar_cambio_encuesta(hilo_id):
    """Las páginas que muestran esa encuesta la vuelven a pedir (cada una con el voto de su usuario)."""
    _al_confirmar({'eventType': 'UPDATE', 'table': 'foro_encuesta', 'new': {'hilo_id': hilo_id}, 'old': {}})


def _fila(instancia, tabla):
    return _sin_autor_si_anonimo({c: getattr(instancia, c) for c in COLUMNAS[tabla]}, getattr(instancia, 'anonimo', False))


def _sin_autor_si_anonimo(fila, anonimo):
    """Los eventos son públicos: el de un hilo anónimo no dice quién lo publicó."""
    if anonimo and 'autor_id' in fila:
        fila['autor_id'] = None
    return fila


def actualizar_visibilidad(queryset, activo):
    """
    queryset.update(activo=...) de hilos o comentarios (moderación, suspensiones...) avisando en vivo:
    update() no dispara señales, y sin esto lo ocultado seguía viéndose hasta recargar.
    """
    tabla = queryset.model._meta.db_table
    ids = list(queryset.values_list('pk', flat=True)[:MAX_EVENTOS])
    total = queryset.update(activo=activo)
    campos = COLUMNAS[tabla] + (('anonimo',) if tabla == 'foro_hilo' else ())
    for fila in queryset.model.objects.filter(pk__in=ids).values(*campos):
        anonimo = fila.pop('anonimo', False)
        _al_confirmar({'eventType': 'UPDATE', 'table': tabla, 'new': _sin_autor_si_anonimo(fila, anonimo), 'old': {}})
    return total


# ---------- Señales ----------

def _al_crear(tabla, filtro=None):
    def receptor(sender, instance, created, **kwargs):
        if created and (filtro is None or filtro(instance)):
            _al_confirmar({'eventType': 'INSERT', 'table': tabla, 'new': _fila(instance, tabla), 'old': {}})
    return receptor


def _al_editar(tabla, campos):
    """Editado (o vuelto a mostrar / ocultado con save()): las páginas abiertas lo vuelven a pedir."""
    def receptor(sender, instance, created, update_fields=None, **kwargs):
        if created or (update_fields is not None and not set(update_fields) & campos):
            return  # p. ej. solo cambió el contador de likes o la última actividad
        _al_confirmar({'eventType': 'UPDATE', 'table': tabla, 'new': _fila(instance, tabla), 'old': {}})
    return receptor


def _al_borrar(tabla):
    def receptor(sender, instance, **kwargs):
        _al_confirmar({'eventType': 'DELETE', 'table': tabla, 'new': {}, 'old': _fila(instance, tabla)})
    return receptor


def _al_cambiar_m2m(tabla, campo_objeto, campo_usuario='usuarioforo_id'):
    """Likes/dislikes: un evento por usuario añadido o quitado."""
    def receptor(sender, instance, action, pk_set, reverse, **kwargs):
        if reverse or not pk_set or action not in ('post_add', 'post_remove'):
            return
        tipo = 'INSERT' if action == 'post_add' else 'DELETE'
        for usuario_id in pk_set:
            fila = {campo_objeto: instance.pk, campo_usuario: usuario_id}
            _al_confirmar({
                'eventType': tipo, 'table': tabla,
                'new': fila if tipo == 'INSERT' else {}, 'old': fila if tipo == 'DELETE' else {},
            })
    return receptor


_RECEPTORES = []  # referencias fuertes (las señales guardan referencias débiles)


def _conectar(senal, receptor, sender, uid):
    _RECEPTORES.append(receptor)
    senal.connect(receptor, sender=sender, dispatch_uid=f'vivo_{uid}')


_conectar(post_save, _al_crear('foro_hilo', lambda h: h.activo), Hilo, 'hilo_ins')
_conectar(post_save, _al_editar('foro_hilo', {'contenido', 'activo', 'imagen', 'imagen2', 'imagen3', 'imagen4'}), Hilo, 'hilo_upd')
_conectar(post_delete, _al_borrar('foro_hilo'), Hilo, 'hilo_del')
_conectar(post_save, _al_crear('foro_respuesta', lambda r: r.activo), Respuesta, 'resp_ins')
_conectar(post_save, _al_editar('foro_respuesta', {'contenido', 'activo'}), Respuesta, 'resp_upd')
_conectar(post_delete, _al_borrar('foro_respuesta'), Respuesta, 'resp_del')
_conectar(post_delete, _al_borrar('foro_sugerencia'), Sugerencia, 'sug_del')
_conectar(post_save, _al_crear('foro_sugerencia'), Sugerencia, 'sug_ins')
_conectar(post_save, _al_editar('foro_sugerencia', {'contenido'}), Sugerencia, 'sug_upd')
_conectar(post_save, _al_crear('foro_respuestasugerencia'), RespuestaSugerencia, 'respsug_ins')
_conectar(m2m_changed, _al_cambiar_m2m('foro_hilo_likes', 'hilo_id'), Hilo.likes.through, 'hilo_likes')
_conectar(m2m_changed, _al_cambiar_m2m('foro_respuesta_likes', 'respuesta_id'), Respuesta.likes.through, 'resp_likes')
_conectar(m2m_changed, _al_cambiar_m2m('foro_sugerencia_likes', 'sugerencia_id'), Sugerencia.likes.through, 'sug_likes')
_conectar(m2m_changed, _al_cambiar_m2m('foro_sugerencia_dislikes', 'sugerencia_id'), Sugerencia.dislikes.through, 'sug_dislikes')
_conectar(m2m_changed, _al_cambiar_m2m('foro_respuestasugerencia_likes', 'respuestasugerencia_id'),
          RespuestaSugerencia.likes.through, 'respsug_likes')


# ---------- Vista ----------

@require_GET
def vivo(request):
    """
    GET /vivo/            -> {"ultimo": n}            (para empezar a escuchar desde ahora)
    GET /vivo/?desde=n    -> {"ultimo": m, "eventos": [...]}  eventos con seq > n, del más viejo al más nuevo
    Si se perdieron eventos (la pestaña estuvo dormida y se borraron), "reiniciar": true.
    """
    eventos, ultimo = eventos_recientes()
    desde = a_int(request.GET.get('desde'))
    datos = {'ultimo': ultimo}
    if desde is not None and desde >= 0:
        nuevos = [e for e in eventos if e['seq'] > desde]
        nuevos.reverse()
        datos['eventos'] = nuevos
        mas_viejo = eventos[-1]['seq'] if eventos else ultimo + 1
        datos['reiniciar'] = desde < ultimo and mas_viejo > desde + 1 and len(eventos) >= MAX_EVENTOS
    respuesta = JsonResponse(datos)
    respuesta['Cache-Control'] = 'no-store'
    return respuesta
