"""
Foto o sticker en las respuestas de los hilos del Tablón (no en el Buzón de ideas).

  * Foto: una por respuesta, con o sin texto. Pasa por el filtro de imágenes como las del Tablón:
    si es sexual se rechaza; si es dudosa se publica y el staff recibe un reporte.
  * Sticker: uno del paquete de UniVoz (campo sticker_univoz) o uno de “Mis stickers” (sticker_id).
    Los de “Mis stickers” viven en el almacén PRIVADO del chat, y las respuestas se pueden leer sin
    cuenta: por eso se guarda una COPIA pública (Respuesta.sticker_imagen), que también pasa por el filtro.
    Un sticker puede ir con texto; no con foto (si llegan los dos, gana el sticker).
"""
import logging
import uuid
from io import BytesIO

from django.core.files.base import ContentFile
from PIL import Image

from foro import filtro_imagenes
from foro.utils import MAX_COMENTARIO, MAX_LADO, limpiar_texto, procesar_imagenes

logger = logging.getLogger(__name__)

MAX_MB_FOTO = 4


def contexto_stickers(usuario):
    """Lo que necesita el panel de stickers de la caja de respuesta."""
    from usuarios.stickers import PAQUETE_UNIVOZ
    mios = list(usuario.stickers.filter(oculto=False)[:120]) if usuario.is_authenticated else []
    return {'paquete_univoz': PAQUETE_UNIVOZ, 'mis_stickers': mios}


def _copia_publica(sticker):
    """Copia (y revisa) un sticker de “Mis stickers” para poder mostrarlo en público. (ContentFile, error)."""
    try:
        with sticker.imagen.open('rb') as f:
            datos = f.read()
        img = Image.open(BytesIO(datos))
        img.load()
    except Exception:
        logger.exception('No se pudo leer el sticker %s', sticker.pk)
        return None, 'No se pudo usar ese sticker. Prueba con otro.'
    decision, probabilidades = filtro_imagenes.revisar_imagen(img)
    if decision == filtro_imagenes.BLOQUEAR:
        return None, filtro_imagenes.MENSAJE_BLOQUEO
    copia = ContentFile(datos, name=f'{uuid.uuid4().hex}.webp')
    copia.filtro, copia.probabilidades = decision, probabilidades
    return copia, None


def editar(request, respuesta):
    """
    Aplica la edición de su autor: texto, quitar la foto (quitar_foto=1) o cambiarla (imagen). El sticker no se
    cambia. Devuelve (archivos para pedir_revision, error); no guarda.
    """
    foto = request.FILES.get('imagen')
    quitar = request.POST.get('quitar_foto') == '1'
    queda_adjunto = respuesta.tiene_sticker or bool(foto) or (bool(respuesta.imagen) and not quitar)
    contenido, error = limpiar_texto(request.POST.get('contenido'), MAX_COMENTARIO, requerido=not queda_adjunto,
                                     nombre='El comentario')
    if error:
        return [], error
    archivos = []
    if foto and not respuesta.tiene_sticker:
        limpios, error = procesar_imagenes([foto], max_mb=MAX_MB_FOTO, max_lado=MAX_LADO)
        if error:
            return [], error
        respuesta.imagen = limpios[0]
        archivos.append(limpios[0])
    elif quitar:
        respuesta.imagen = None
    respuesta.contenido = contenido
    return archivos, None


def leer(request):
    """
    Lee el formulario de respuesta. Devuelve (campos para Respuesta, archivos para pedir_revision, error).
    Hace falta texto, foto o sticker.
    """
    from usuarios.stickers import CLAVES_UNIVOZ

    clave = (request.POST.get('sticker_univoz') or '').strip()
    sticker_id = (request.POST.get('sticker_id') or '').strip()
    foto = request.FILES.get('imagen')
    hay_adjunto = bool(clave or sticker_id or foto)

    contenido, error = limpiar_texto(request.POST.get('contenido'), MAX_COMENTARIO, requerido=not hay_adjunto,
                                     nombre='El comentario')
    if error:
        return None, [], error
    campos, archivos = {'contenido': contenido}, []

    if clave:
        if clave not in CLAVES_UNIVOZ:
            return None, [], 'Ese sticker no existe.'
        campos['sticker_univoz'] = clave
    elif sticker_id:
        sticker = request.user.stickers.filter(pk=sticker_id if sticker_id.isdigit() else 0, oculto=False).first()
        if sticker is None:
            return None, [], 'Ese sticker ya no está en tus stickers.'
        copia, error = _copia_publica(sticker)
        if error:
            return None, [], error
        campos['sticker_imagen'] = copia
        archivos.append(copia)
    elif foto:
        limpios, error = procesar_imagenes([foto], max_mb=MAX_MB_FOTO, max_lado=MAX_LADO)
        if error:
            return None, [], error
        campos['imagen'] = limpios[0]
        archivos.append(limpios[0])
    return campos, archivos, None
