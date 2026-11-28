"""
Fondo del chat (idea del buzón): cada quien elige el fondo de SUS chats; el otro no lo ve.

- Un fondo de UniVoz (PRESETS, colores del tema: se adaptan solos al modo oscuro) o una foto propia
  (bucket privado, como las fotos del chat) con un “velo” de papel encima para que se lean los mensajes.
- “Solo este chat” (FondoChat con amigo o grupo) o “Todos mis chats” (FondoChat sin ninguno de los dos).
  El de un chat manda sobre el general; elegir “Todos mis chats” borra los de cada chat.

El chat lo pinta con `fondo_para()` (clases y estilo de #chat-container) y static/js/fondo_chat.js lo
cambia en vivo con lo que devuelve `guardar_fondo`.
"""
import logging
import os
import uuid

from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_POST
from django_ratelimit.core import is_ratelimited

from foro.utils import a_int, procesar_imagenes
from usuarios.grupos import integrante_de
from usuarios.models import FondoChat, UsuarioForo

logger = logging.getLogger(__name__)

# Clave → nombre. Cada uno es la clase .uv-fondo-chat-<clave> de static/css/input.css.
PRESETS = {
    'cuaderno': 'Cuaderno',
    'cuadricula': 'Cuadrícula',
    'sol': 'Sol',
    'menta': 'Menta',
    'cielo': 'Cielo',
    'lila': 'Lila',
    'atardecer': 'Atardecer',
    'noche': 'Noche',
}
FOTO = 'foto'
VELO_INICIAL = 25
MAX_LADO_FONDO = 1600


def _clave_cache(usuario_id):
    return f'tiene-fondos:{usuario_id}'


def olvidar_tiene_fondos(usuario_id):
    cache.delete(_clave_cache(usuario_id))


def _tiene_fondos(usuario):
    """Casi nadie cambia el fondo: así su chat no hace una consulta de más."""
    clave = _clave_cache(usuario.pk)
    tiene = cache.get(clave)
    if tiene is None:
        tiene = FondoChat.objects.filter(usuario=usuario).exists()
        cache.set(clave, tiene, 60 * 60 * 24)
    return tiene


def describir(fila, alcance='todos'):
    """Lo que necesitan la plantilla y el JS para pintar un fondo."""
    preset = fila.preset if fila else ''
    if preset == FOTO and not fila.imagen:
        preset = ''
    if preset not in PRESETS and preset != FOTO:
        preset = ''
    imagen = ''
    if preset == FOTO:
        try:
            imagen = fila.imagen.url
        except Exception:
            logger.warning('No se pudo firmar la foto del fondo %s', fila.pk)
            preset = ''
    velo = fila.velo if fila else VELO_INICIAL
    if not preset:
        clase = 'uv-fondo'
    else:
        clase = f'uv-fondo-chat-{preset} uv-chat-fondo-propio'
    return {'preset': preset, 'clase': clase, 'imagen': imagen, 'velo': velo, 'alcance': alcance}


def _filas(usuario, amigo=None, grupo=None):
    """(la de este chat, la general) del usuario; cualquiera puede faltar."""
    q = Q(amigo__isnull=True, grupo__isnull=True)
    if amigo is not None:
        q |= Q(amigo=amigo)
    elif grupo is not None:
        q |= Q(grupo=grupo)
    filas = list(FondoChat.objects.filter(usuario=usuario).filter(q))
    del_chat = next((f for f in filas if f.amigo_id or f.grupo_id), None)
    general = next((f for f in filas if not f.amigo_id and not f.grupo_id), None)
    return del_chat, general


def fondo_para(usuario, amigo=None, grupo=None):
    if not _tiene_fondos(usuario):
        return describir(None)
    del_chat, general = _filas(usuario, amigo, grupo)
    if del_chat:
        return describir(del_chat, 'chat')
    return describir(general, 'todos')


def _copia(fila):
    """Bytes de la foto de otra fila y un nombre nuevo (uuid): en el bucket un nombre repetido se sobrescribe."""
    with fila.imagen.open('rb') as archivo:
        datos = archivo.read()
    extension = os.path.splitext(fila.imagen.name)[1].lower() or '.jpg'
    return f'{uuid.uuid4().hex}{extension}', datos


@login_required
@require_POST
def guardar_fondo(request):
    """POST preset, velo, alcance (chat | todos), chat (username) o grupo (id) e imagen (opcional)."""
    if is_ratelimited(request, group='fondo_chat', key='user', rate='40/h', method='POST', increment=True):
        return JsonResponse({'error': 'Vas muy rápido. Espera un momento.'}, status=429)
    usuario = request.user
    amigo = grupo = None
    if request.POST.get('grupo'):
        grupo = integrante_de(usuario, a_int(request.POST.get('grupo'))).grupo
    elif request.POST.get('chat'):
        amigo = get_object_or_404(UsuarioForo, username=request.POST.get('chat'))
    alcance = request.POST.get('alcance')
    if alcance not in ('chat', 'todos'):
        return JsonResponse({'error': 'Elige dónde usar el fondo.'}, status=400)
    if alcance == 'chat' and amigo is None and grupo is None:
        return JsonResponse({'error': 'Abre un chat para cambiar solo su fondo.'}, status=400)
    preset = request.POST.get('preset', '')
    if preset not in PRESETS and preset not in ('', FOTO):
        return JsonResponse({'error': 'Ese fondo no existe.'}, status=400)
    velo = max(0, min(FondoChat.MAX_VELO, a_int(request.POST.get('velo'), VELO_INICIAL)))

    del_chat, general = _filas(usuario, amigo, grupo)
    destino = general if alcance == 'todos' else del_chat

    # La foto: la que sube ahora o, si solo cambió el velo o dónde se usa, la que ya tenía
    foto_nueva = copia_foto = None
    if preset == FOTO:
        archivo = request.FILES.get('imagen')
        if archivo:
            fotos, error = procesar_imagenes([archivo], max_mb=8, max_lado=MAX_LADO_FONDO)
            if error:
                return JsonResponse({'error': error}, status=400)
            foto_nueva = fotos[0]
        elif not (destino and destino.preset == FOTO and destino.imagen):
            origen = next((f for f in (del_chat, general) if f and f.preset == FOTO and f.imagen), None)
            if origen is None:
                return JsonResponse({'error': 'Elige una foto para el fondo.'}, status=400)
            try:
                copia_foto = _copia(origen)  # otra fila: copia propia (cada fila borra su archivo al irse)
            except Exception:
                logger.exception('No se pudo copiar la foto del fondo %s', origen.pk)
                return JsonResponse({'error': 'No se pudo usar esa foto. Súbela de nuevo.'}, status=400)

    with transaction.atomic():
        if alcance == 'todos':
            # “Todos mis chats” de verdad: fuera los fondos de cada chat (sus fotos se borran en la señal)
            FondoChat.objects.filter(usuario=usuario).filter(Q(amigo__isnull=False) | Q(grupo__isnull=False)).delete()
            if not preset:
                FondoChat.objects.filter(usuario=usuario).delete()
                olvidar_tiene_fondos(usuario.pk)
                return JsonResponse({'ok': True, 'mensaje': 'Volviste al fondo de UniVoz en todos tus chats.', 'fondo': describir(None)})
        elif not preset and general is None:
            # El de siempre en este chat, y no hay uno general que tapar: no hace falta guardar nada
            if del_chat:
                del_chat.delete()
            olvidar_tiene_fondos(usuario.pk)
            return JsonResponse({'ok': True, 'mensaje': 'Este chat vuelve al fondo de UniVoz.', 'fondo': describir(None, 'chat')})

        if destino is None:
            destino = FondoChat(usuario=usuario, amigo=amigo if alcance == 'chat' else None, grupo=grupo if alcance == 'chat' else None)
        anterior = destino.imagen.name if destino.imagen else None
        destino.preset = preset
        destino.velo = velo
        if foto_nueva is not None:
            destino.imagen = foto_nueva
        elif copia_foto is not None:
            destino.imagen.save(copia_foto[0], ContentFile(copia_foto[1]), save=False)
        elif preset != FOTO:
            destino.imagen = None
        destino.save()
    if anterior and anterior != (destino.imagen.name if destino.imagen else None):
        try:
            destino.imagen.storage.delete(anterior)
        except Exception:
            logger.warning('No se pudo borrar la foto anterior del fondo %s', destino.pk)
    olvidar_tiene_fondos(usuario.pk)
    mensaje = 'Fondo guardado en todos tus chats.' if alcance == 'todos' else 'Fondo guardado en este chat.'
    return JsonResponse({'ok': True, 'mensaje': mensaje, 'fondo': describir(destino, alcance)})
