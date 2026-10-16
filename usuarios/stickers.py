"""
Stickers del chat.

  * Paquete de UniVoz: imágenes fijas en static/stickers/<clave>.webp, disponibles para todos.
  * "Mis stickers": cada persona crea los suyos desde sus fotos (modelo usuarios.Sticker). Se
    guardan en el almacén privado del chat, como las fotos de los mensajes.
"""
import uuid
from io import BytesIO

from django.core.files.base import ContentFile
from PIL import Image, ImageOps

from foro import filtro_imagenes
from foro.utils import validar_imagen

PAQUETE_UNIVOZ = [
    ('klk', '¡Klk!'),
    ('tamo-activo', "Tamo' activo"),
    ('nitido', '¡Nítido!'),
    ('jajaja', 'Jajaja'),
    ('diache', '¡Diache!'),
    ('ta-to', "Ta' to'"),
    ('gracias', 'Gracias'),
    ('en-camino', 'Voy en camino'),
    ('y-la-tarea', '¿Y la tarea?'),
    ('examen', 'Examen mañana'),
    ('cafe', 'Modo café'),
    ('aprobe', '¡Aprobé!'),
]
CLAVES_UNIVOZ = {clave for clave, _ in PAQUETE_UNIVOZ}
NOMBRES_UNIVOZ = dict(PAQUETE_UNIVOZ)

MAX_STICKERS = 120       # stickers guardados por persona
LADO_STICKER = 512       # px: los stickers se guardan como WebP cuadrado de 512×512
MAX_MB_STICKER = 2


def procesar_sticker(archivo):
    """
    Valida la imagen y la convierte en un sticker: WebP de 512×512 con transparencia, la imagen
    centrada y sin recortar. Devuelve (ContentFile, None) o (None, mensaje_de_error).
    """
    error = validar_imagen(archivo, max_mb=MAX_MB_STICKER)
    if error:
        return None, error
    try:
        archivo.seek(0)
        img = ImageOps.exif_transpose(Image.open(archivo)).convert('RGBA')
        img.thumbnail((LADO_STICKER, LADO_STICKER), Image.Resampling.LANCZOS)
        if filtro_imagenes.revisar_imagen(img)[0] == filtro_imagenes.BLOQUEAR:
            return None, filtro_imagenes.MENSAJE_BLOQUEO
        lienzo = Image.new('RGBA', (LADO_STICKER, LADO_STICKER), (0, 0, 0, 0))
        lienzo.paste(img, ((LADO_STICKER - img.width) // 2, (LADO_STICKER - img.height) // 2), img)
        buffer = BytesIO()
        lienzo.save(buffer, format='WEBP', quality=85, method=4)
    except Exception:
        return None, 'No se pudo procesar la imagen. Prueba con otra.'
    return ContentFile(buffer.getvalue(), name=f'{uuid.uuid4().hex}.webp'), None
