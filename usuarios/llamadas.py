"""
Llamadas de voz entre amigos (quienes se siguen mutuamente), sin números de teléfono: se llaman por
su usuario de UniVoz.

Cómo funciona:
  * El audio va de navegador a navegador con WebRTC (cifrado de punta a punta) y NUNCA pasa por este
    servidor. Para atravesar las redes de las operadoras (CGNAT) se usa el TURN de Cloudflare, y en
    producción la llamada va SIEMPRE por él (iceTransportPolicy “relay”): así nadie ve la IP del otro.
  * El “timbre” y la negociación (oferta, respuesta y candidatos ICE) viajan por el websocket privado
    (foro/consumidores.py). Aquí solo se guarda quién llamó, cuándo y cómo terminó (Llamada), y al
    terminar queda el registro en el chat (“Llamada de 3:24”, “Llamada perdida”).
  * Si la otra persona no tiene UniVoz abierto le llega un push; al abrirlo, /estado/ trae la llamada
    que está sonando (clave “llamada”) y la puede contestar.

Estados: sonando → en_curso → completada, o sonando → perdida / rechazada / cancelada; “ocupado” si
ya estaba en otra. Una llamada que nadie contesta en SEGUNDOS_TIMBRE, o en la que los navegadores dejan
de dar latidos (pestaña cerrada, sin batería...), se da por terminada sola.
"""
import json
import logging
import secrets
import urllib.request
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.db import transaction
from django.db.models import Q
from django.http import Http404, JsonResponse
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from django_ratelimit.core import is_ratelimited

from foro.notificaciones import grupo_usuario
from foro.push import avisar, foto_de
from usuarios.bloqueos import hay_bloqueo
from usuarios.models import Llamada, Mensaje, UsuarioForo

logger = logging.getLogger(__name__)

SEGUNDOS_TIMBRE = 40          # sin contestar en este tiempo: llamada perdida
# En curso pero sin latidos de los navegadores: se cortó. Con margen para un reinicio del servidor
# (despliegue o el reinicio diario de Heroku): el audio no pasa por aquí y sigue, solo faltan los latidos.
SEGUNDOS_SIN_LATIDO = 120
TTL_CREDENCIALES = 12 * 3600  # credenciales del TURN (se piden nuevas en cada llamada): más que la llamada más larga que esperamos
URL_CLOUDFLARE = 'https://rtc.live.cloudflare.com/v1/turn/keys/{}/credentials/generate-ice-servers'
STUN_PUBLICO = [{'urls': ['stun:stun.cloudflare.com:3478']}]
SEGUNDOS_ENTRE_REPIQUES = 8   # mientras suena, el aviso del teléfono se repite (suena y vibra otra vez)
MAX_REPIQUES = 5
VIBRACION_LLAMADA = [600, 300, 600, 300, 600, 300, 600]


def clave_entrante(usuario_id):
    """La llamada que le está sonando (la lee /estado/: así se ve también sin websocket o al abrir un push)."""
    return f'llamada-entrante:{usuario_id}'


# ---------------------------------------------------------------- servidores ICE (Cloudflare TURN)

def servidores_ice():
    """(iceServers, política) para el navegador. Con el TURN de Cloudflare configurado, todo va por él
    (“relay”: nadie ve la IP del otro). Sin él (desarrollo, o si Cloudflare no responde), STUN y “all”."""
    clave, token = settings.CLOUDFLARE_TURN_KEY_ID, settings.CLOUDFLARE_TURN_API_TOKEN
    if not (clave and token):
        return STUN_PUBLICO, 'all'
    try:
        peticion = urllib.request.Request(
            URL_CLOUDFLARE.format(clave), data=json.dumps({'ttl': TTL_CREDENCIALES}).encode(), method='POST',
            # Con el User-Agent de Python (“Python-urllib”) Cloudflare responde 403 (error 1010): hay que identificarse
            headers={'Authorization': f'Bearer {token}', 'Content-Type': 'application/json', 'User-Agent': 'UniVoz/1.0 (+https://univoz.com.do)'})
        with urllib.request.urlopen(peticion, timeout=6) as respuesta:
            servidores = json.loads(respuesta.read())['iceServers']
        # El puerto 53 lo bloquean los navegadores: quitarlo evita esperar a que caduque
        for s in servidores:
            urls = [s['urls']] if isinstance(s.get('urls'), str) else s.get('urls', [])
            s['urls'] = [u for u in urls if ':53?' not in u and not u.endswith(':53')]
        return [s for s in servidores if s['urls']], 'relay'
    except Exception:
        logger.exception('No se pudieron pedir las credenciales del TURN de Cloudflare')
        return STUN_PUBLICO, 'all'


# ---------------------------------------------------------------- avisos por el websocket privado

def avisar_a(usuario_id, datos):
    """Envía {'t': 'llamada', ...} por el websocket privado de esa persona (todas sus pestañas)."""
    def enviar():
        try:
            from asgiref.sync import async_to_sync
            from channels.layers import get_channel_layer
            async_to_sync(get_channel_layer().group_send)(grupo_usuario(usuario_id), {'type': 'privado.llamada', 'datos': datos})
        except Exception:
            logger.warning('No se pudo avisar de la llamada por el websocket', exc_info=True)
    transaction.on_commit(enviar)


def datos_persona(usuario):
    return {'usuario': usuario.username, 'avatar': usuario.avatar.url if usuario.avatar else '',
            'inicial': usuario.username[:1].upper(), 'chat': reverse('chat_usuario', args=[usuario.username])}


# ---------------------------------------------------------------- reglas

def se_siguen(a, b):
    return a.seguidos.filter(pk=b.pk).exists() and b.seguidos.filter(pk=a.pk).exists()


def limpiar_viejas(usuario):
    """Las que se quedaron “colgadas” (nadie contestó, o los navegadores dejaron de dar latidos) se terminan."""
    ahora = timezone.now()
    for llamada in Llamada.objects.filter(Q(llamador=usuario) | Q(receptor=usuario), estado__in=Llamada.ACTIVAS):
        if llamada.estado == Llamada.SONANDO and ahora - llamada.creada > timedelta(seconds=SEGUNDOS_TIMBRE + 5):
            finalizar(llamada, Llamada.PERDIDA, ahora=llamada.creada + timedelta(seconds=SEGUNDOS_TIMBRE))
        elif llamada.estado == Llamada.EN_CURSO:
            ultimo = llamada.ultimo_latido or llamada.contestada or llamada.creada
            if ahora - ultimo > timedelta(seconds=SEGUNDOS_SIN_LATIDO):
                finalizar(llamada, Llamada.COMPLETADA, ahora=ultimo)


def ocupado(usuario):
    limpiar_viejas(usuario)
    return Llamada.objects.filter(Q(llamador=usuario) | Q(receptor=usuario), estado__in=Llamada.ACTIVAS).exists()


def finalizar(llamada, estado, ahora=None):
    """Cierra la llamada, deja el registro en el chat y avisa a los dos."""
    with transaction.atomic():
        fila = Llamada.objects.select_for_update().get(pk=llamada.pk)
        if fila.estado not in Llamada.ACTIVAS and fila.estado != Llamada.OCUPADO:
            return fila  # ya terminada (por el otro, o por las dos pestañas a la vez)
        fila.estado = estado
        fila.terminada = ahora or timezone.now()
        fila.save(update_fields=['estado', 'terminada'])
        perdida = fila.perdida_para(fila.receptor_id)
        if not Mensaje.objects.filter(llamada=fila).exists():
            Mensaje.objects.create(remitente_id=fila.llamador_id, destinatario_id=fila.receptor_id, llamada=fila,
                                   leido=not perdida)  # la perdida cuenta como “sin leer” para quien no contestó
    cache.delete(clave_entrante(fila.receptor_id))
    for uid in (fila.llamador_id, fila.receptor_id):
        avisar_a(uid, {'evento': 'terminada', 'id': fila.pk, 'estado': fila.estado})
    if perdida:
        avisar(fila.receptor, f'Llamada perdida de {fila.llamador.username}', 'Toca para devolverle la llamada',
               reverse('chat_usuario', args=[fila.llamador.username]), clave_antispam=f'llamada-perdida:{fila.pk}',
               etiqueta=etiqueta_push(fila.pk), extra={'icono': foto_de(fila.llamador)})  # misma etiqueta: reemplaza al “te está llamando”
    elif fila.estado == Llamada.RECHAZADA:
        cerrar_aviso(fila, 'Rechazada')  # la rechazó: el aviso que sonaba se quita de sus otros dispositivos
    return fila


def etiqueta_push(llamada_id):
    return f'llamada:{llamada_id}'


def clave_token(llamada_id):
    """Código de un solo uso para “Rechazar” desde la notificación (el service worker no tiene token CSRF)."""
    return f'llamada-token:{llamada_id}'


def avisar_que_suena(llamada, repique=0):
    """Aviso del teléfono de quien recibe: con Contestar y Rechazar, que no se quita solo y vibra como una
    llamada. Cada repique lo vuelve a mostrar (suena otra vez) con la misma etiqueta."""
    llamador = llamada.llamador
    chat = reverse('chat_usuario', args=[llamador.username])
    token = cache.get(clave_token(llamada.pk))
    avisar(llamada.receptor, f'{llamador.username} te está llamando', 'Llamada de voz de UniVoz',
           f'{chat}?llamada={llamada.pk}', clave_antispam=f'llamada:{llamada.pk}:{repique}', etiqueta=etiqueta_push(llamada.pk),
           ttl=SEGUNDOS_TIMBRE,  # si llega tarde, ya no sirve
           extra={'insistente': True, 'vibrar': VIBRACION_LLAMADA, 'icono': foto_de(llamador),
                  'acciones': [{'action': 'contestar', 'title': 'Contestar'}, {'action': 'rechazar', 'title': 'Rechazar'}],
                  'llamada': {'id': llamada.pk, 'contestar': f'{chat}?llamada={llamada.pk}&contestar=1',
                              'rechazar': reverse('llamada_rechazar_push', args=[llamada.pk]) + f'?t={token}' if token else ''}})


def cerrar_aviso(llamada, como='Contestada'):
    """Ya se contestó o se rechazó: el aviso que sonaba se quita de sus dispositivos. El navegador obliga a
    mostrar algo por cada push, así que sw.js lo reemplaza en silencio y lo quita; lleva texto por si algún
    teléfono tarda en quitarlo (antes salía un “UniVoz” vacío)."""
    avisar(llamada.receptor, f'Llamada de {llamada.llamador.username}', como, '/', clave_antispam=f'llamada-cerrar:{llamada.pk}',
           etiqueta=etiqueta_push(llamada.pk), extra={'cerrar': True}, ttl=60)


def de_la_llamada(request, pk):
    """La llamada si quien pide es una de las dos personas; si no, “no existe”."""
    llamada = Llamada.objects.select_related('llamador', 'receptor').filter(pk=pk).first()
    if llamada is None or request.user.pk not in (llamada.llamador_id, llamada.receptor_id):
        raise Http404
    return llamada


# ---------------------------------------------------------------- vistas

@login_required
@require_POST
def iniciar(request):
    if is_ratelimited(request, group='llamadas', key='user', rate='30/h', method='POST', increment=True):
        return JsonResponse({'error': 'Estás llamando muy seguido. Espera un rato.'}, status=429)
    yo = request.user
    otro = UsuarioForo.objects.filter(username=request.POST.get('usuario', ''), is_active=True).first()
    if otro is None or otro.pk == yo.pk:
        raise Http404
    if not se_siguen(yo, otro) or hay_bloqueo(yo, otro):
        return JsonResponse({'error': 'Solo puedes llamar a quien te sigue de vuelta.'}, status=403)
    if not otro.recibir_llamadas:
        return JsonResponse({'error': f'{otro.username} no recibe llamadas.'}, status=403)
    if ocupado(yo):
        return JsonResponse({'error': 'Ya estás en una llamada.'}, status=409)
    if ocupado(otro):
        llamada = Llamada.objects.create(llamador=yo, receptor=otro, estado=Llamada.OCUPADO)
        finalizar(llamada, Llamada.OCUPADO)
        return JsonResponse({'ocupado': True, 'mensaje': f'{otro.username} está en otra llamada.'})

    # Las credenciales ANTES de hacer sonar al otro: pedirlas a Cloudflare tarda un poco, y si el otro
    # contestara mientras tanto, el aviso “contestó” llegaría antes de que el que llama sepa el id.
    servidores, politica = servidores_ice()
    llamada = Llamada.objects.create(llamador=yo, receptor=otro)
    entrante = {'evento': 'entrante', 'id': llamada.pk, 'de': datos_persona(yo), 'timbre': SEGUNDOS_TIMBRE}
    cache.set(clave_entrante(otro.pk), entrante, SEGUNDOS_TIMBRE + 5)
    cache.set(clave_token(llamada.pk), secrets.token_urlsafe(18), SEGUNDOS_TIMBRE + 30)
    avisar_a(otro.pk, entrante)
    avisar_que_suena(llamada)
    return JsonResponse({'id': llamada.pk, 'ice': servidores, 'politica': politica, 'timbre': SEGUNDOS_TIMBRE,
                         'otro': datos_persona(otro)})


@login_required
@require_POST
def contestar(request, pk):
    llamada = de_la_llamada(request, pk)
    if request.user.pk != llamada.receptor_id:
        raise Http404
    limpiar_viejas(request.user)
    llamada.refresh_from_db()
    if llamada.estado != Llamada.SONANDO:
        return JsonResponse({'error': 'La llamada ya terminó.'}, status=410)
    ahora = timezone.now()
    Llamada.objects.filter(pk=llamada.pk, estado=Llamada.SONANDO).update(estado=Llamada.EN_CURSO, contestada=ahora, ultimo_latido=ahora)
    cache.delete(clave_entrante(llamada.receptor_id))
    cache.delete(clave_token(llamada.pk))
    cerrar_aviso(llamada)
    # Al que llama: “contestó, manda la oferta”. A las otras pestañas de quien contesta: “ya la contestaste”.
    avisar_a(llamada.llamador_id, {'evento': 'contestada', 'id': llamada.pk})
    avisar_a(llamada.receptor_id, {'evento': 'contestada', 'id': llamada.pk})
    servidores, politica = servidores_ice()
    return JsonResponse({'id': llamada.pk, 'ice': servidores, 'politica': politica, 'otro': datos_persona(llamada.llamador)})


@login_required
@require_POST
def rechazar(request, pk):
    llamada = de_la_llamada(request, pk)
    if request.user.pk != llamada.receptor_id:
        raise Http404
    if llamada.estado == Llamada.SONANDO:
        finalizar(llamada, Llamada.RECHAZADA)
    return JsonResponse({'ok': True})


@login_required
@require_POST
def colgar(request, pk):
    """Cuelga cualquiera de los dos. Sin contestar: el que llama la cancela (o “nadie contestó” si se
    acabó el timbre) y el que recibe la rechaza. En curso: completada."""
    llamada = de_la_llamada(request, pk)
    if llamada.estado == Llamada.EN_CURSO:
        finalizar(llamada, Llamada.COMPLETADA)
    elif llamada.estado == Llamada.SONANDO:
        if request.user.pk == llamada.receptor_id:
            finalizar(llamada, Llamada.RECHAZADA)
        else:
            finalizar(llamada, Llamada.PERDIDA if request.POST.get('motivo') == 'sin_respuesta' else Llamada.CANCELADA)
    return JsonResponse({'ok': True})


@login_required
@require_POST
def repicar(request, pk):
    """Mientras suena, el navegador del que llama lo pide cada pocos segundos: el teléfono del otro
    vuelve a sonar y vibrar, como una llamada y no como un mensaje."""
    llamada = de_la_llamada(request, pk)
    if request.user.pk != llamada.llamador_id:
        raise Http404
    if llamada.estado != Llamada.SONANDO or timezone.now() - llamada.creada > timedelta(seconds=SEGUNDOS_TIMBRE):
        return JsonResponse({'ok': False})
    if not cache.add(f'llamada-repique-espera:{pk}', 1, SEGUNDOS_ENTRE_REPIQUES - 1):
        return JsonResponse({'ok': False})  # demasiado seguido
    try:
        repique = cache.incr(f'llamada-repiques:{pk}')
    except ValueError:
        cache.set(f'llamada-repiques:{pk}', 1, SEGUNDOS_TIMBRE + 30)
        repique = 1
    if repique > MAX_REPIQUES:
        return JsonResponse({'ok': False})
    avisar_que_suena(llamada, repique)
    return JsonResponse({'ok': True})


@csrf_exempt  # lo llama el service worker (botón “Rechazar” de la notificación), que no tiene token CSRF...
@login_required
@require_POST
def rechazar_desde_push(request, pk):
    """...por eso exige además el código de un solo uso que viajó en esa notificación, y ser quien recibe."""
    llamada = de_la_llamada(request, pk)
    token = cache.get(clave_token(pk))
    if request.user.pk != llamada.receptor_id or not token or not secrets.compare_digest(token, request.GET.get('t', '')):
        return JsonResponse({'error': 'No permitido.'}, status=403)
    cache.delete(clave_token(pk))
    if llamada.estado == Llamada.SONANDO:
        finalizar(llamada, Llamada.RECHAZADA)
    return JsonResponse({'ok': True})


@login_required
@require_POST
def preferencia(request):
    """Configuración → “Recibir llamadas”."""
    from django.contrib import messages
    from django.shortcuts import redirect
    request.user.recibir_llamadas = request.POST.get('recibir') == '1'
    request.user.save(update_fields=['recibir_llamadas'])
    messages.success(request, 'Tus amigos pueden llamarte.' if request.user.recibir_llamadas else 'Ya nadie puede llamarte.')
    return redirect('seguridad')


def anotar_latido(usuario_id, llamada_id):
    """El navegador sigue en la llamada (lo manda el websocket cada pocos segundos)."""
    Llamada.objects.filter(pk=llamada_id, estado=Llamada.EN_CURSO).filter(
        Q(llamador_id=usuario_id) | Q(receptor_id=usuario_id)).update(ultimo_latido=timezone.now())


def otro_de_la_llamada(usuario_id, llamada_id):
    """Id de la otra persona si `usuario_id` está en esa llamada activa; si no, None (no se reenvía nada)."""
    fila = Llamada.objects.filter(pk=llamada_id, estado__in=Llamada.ACTIVAS).values('llamador_id', 'receptor_id').first()
    if not fila or usuario_id not in fila.values():
        return None
    return fila['receptor_id'] if usuario_id == fila['llamador_id'] else fila['llamador_id']
