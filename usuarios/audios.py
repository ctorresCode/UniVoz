"""
Notas de voz del chat (static/js/notas_voz.js las graba; usuarios/views.py enviar_mensaje las guarda).

El teléfono graba en MP4/AAC si puede (iPhone y Chrome actual: se oye en todos los navegadores) y si
no en WebM/Opus. Aquí no se convierte nada: se comprueba que el archivo sea de verdad uno de esos
formatos (por sus primeros bytes, no por lo que diga el navegador), que no pase del tamaño ni de la
duración máximos, y se le pone un nombre nuevo (uuid) para el almacén privado.
"""
import uuid

from django.core.files.base import ContentFile

MAX_SEGUNDOS = 180               # 3 minutos por nota
MIN_SEGUNDOS = 1                 # menos de 1 s: fue un toque sin querer (el teléfono ni la envía)
MAX_BYTES = 3 * 1024 * 1024      # a 32 kbit/s, 3 min son ~0,7 MB: esto deja margen de sobra
BARRAS_ONDA = 48

# (cómo empieza el archivo, extensión, tipo)
FORMATOS = (
    (lambda b: b[4:8] == b'ftyp', 'm4a', 'audio/mp4'),
    (lambda b: b[:4] == b'\x1a\x45\xdf\xa3', 'webm', 'audio/webm'),
    (lambda b: b[:4] == b'OggS', 'ogg', 'audio/ogg'),
)


def validar_nota_voz(archivo, duracion, onda):
    """
    (archivo_listo, segundos, onda) si la nota es válida; si no, (None, None, 'mensaje de error').
    `duracion` y `onda` vienen del teléfono (la onda se dibuja con ellos sin bajar el audio).
    """
    if archivo.size > MAX_BYTES:
        return None, None, 'La nota de voz es demasiado grande.'
    try:
        segundos = round(float(duracion))
    except (TypeError, ValueError):
        return None, None, 'No se pudo leer la duración de la nota de voz.'
    if segundos < MIN_SEGUNDOS:
        return None, None, 'La nota de voz es demasiado corta.'
    if segundos > MAX_SEGUNDOS + 1:  # +1: el reloj del teléfono puede pasarse unas décimas
        return None, None, 'Las notas de voz pueden durar como máximo 3 minutos.'
    datos = archivo.read()
    for es, extension, tipo in FORMATOS:
        if es(datos[:16]):
            break
    else:
        return None, None, 'Ese archivo no es una nota de voz.'
    limpio = ContentFile(datos, name=f'{uuid.uuid4().hex}.{extension}')
    limpio.content_type = tipo  # django-storages lo usa como Content-Type al subirlo
    onda = ''.join(c for c in (onda or '') if c in '123456789')[:BARRAS_ONDA] or '3' * BARRAS_ONDA
    return limpio, min(segundos, MAX_SEGUNDOS), onda


def copias_para_denuncia(mensajes, ya_copiados=(), cuantas=5):
    """
    Copias (ContentFile) de las últimas notas de voz de `mensajes` (las de la persona denunciada),
    para la denuncia: así moderación las puede escuchar aunque después las borre. [(mensaje_id, copia)]
    """
    copias = []
    for mensaje in mensajes.exclude(audio='').exclude(audio__isnull=True).filter(eliminado=False).order_by('-id')[:cuantas]:
        if mensaje.pk in ya_copiados:
            continue
        try:
            with mensaje.audio.open('rb') as f:
                datos = f.read()
        except Exception:
            continue  # el archivo ya no está: se denuncia igual, con el resto
        extension = mensaje.audio.name.rsplit('.', 1)[-1]
        copia = ContentFile(datos, name=f'{uuid.uuid4().hex}.{extension}')
        copia.content_type = {'m4a': 'audio/mp4', 'webm': 'audio/webm', 'ogg': 'audio/ogg'}.get(extension, 'application/octet-stream')
        copias.append((mensaje.pk, copia))
    return copias
