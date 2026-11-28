"""
Filtro automático de imágenes sexuales, en nuestro propio servidor (ninguna foto sale de UniVoz).

Modelo: NSFW MobileNetV2 224×224 de GantMan/nsfw_model (el mismo de nsfwjs, licencia MIT, ver
foro/modelos/LICENCIA-nsfw_model.txt), convertido a ONNX sin cambiar los pesos. Clasifica cada foto
en dibujo / hentai / normal / porno / sexy. Tarda ~12 ms por foto en Heroku y ocupa ~66 MB de memoria.

  * porno o hentai ≥ UMBRAL_BLOQUEO  -> la subida se rechaza (en todas partes, también el chat).
  * entre UMBRAL_REVISION y el bloqueo -> en contenido público (tablón, foto de perfil, portada)
    se publica, pero se crea un reporte automático para que el staff lo revise. En el chat no:
    sería mostrarle al equipo fotos privadas que nadie ha reportado.
  * "sexy" (bikini, gimnasio...) no cuenta: es contenido permitido.

Los umbrales salen de probar con 570 fotos normales: con 0.90 solo se bloquea por error ~1 de cada 500.
Si el modelo no se puede cargar, NO se bloquea nada (se registra el error): mejor eso que tumbar las subidas.
"""
import logging
import threading
from pathlib import Path

from PIL import Image

logger = logging.getLogger(__name__)

RUTA_MODELO = Path(__file__).resolve().parent / 'modelos' / 'nsfw_mobilenet_v2.onnx'
CLASES = ('dibujo', 'hentai', 'normal', 'porno', 'sexy')
LADO = 224

UMBRAL_BLOQUEO = 0.90
UMBRAL_REVISION = 0.60

BLOQUEAR = 'bloquear'
REVISAR = 'revisar'
PERMITIR = 'permitir'

MENSAJE_BLOQUEO = 'Esta imagen no está permitida en UniVoz porque parece contenido sexual. Prueba con otra foto.'

_sesion = None
_cargando = threading.Lock()
_fallo = False


def _cargar():
    """La sesión de ONNX se crea una sola vez y se comparte entre hilos (run() es seguro en paralelo)."""
    global _sesion, _fallo
    if _sesion is not None or _fallo:
        return _sesion
    with _cargando:
        if _sesion is None and not _fallo:
            try:
                import onnxruntime as ort
                opciones = ort.SessionOptions()
                # Un hilo por análisis: varias subidas a la vez se reparten la CPU sin frenar el resto.
                opciones.intra_op_num_threads = 1
                opciones.inter_op_num_threads = 1
                # Sin reservas de memoria por hilo: en Heroku ocupa ~66 MB en vez de ~86, igual de rápido.
                opciones.enable_cpu_mem_arena = False
                opciones.enable_mem_pattern = False
                _sesion = ort.InferenceSession(str(RUTA_MODELO), opciones, providers=['CPUExecutionProvider'])
            except Exception:
                _fallo = True
                logger.exception('No se pudo cargar el filtro de imágenes: las subidas no se filtran')
    return _sesion


def precargar():
    """Se llama en segundo plano al arrancar el servidor, así la primera subida no espera."""
    _cargar()


def analizar(img):
    """Probabilidades {clase: p} de una imagen PIL ya abierta, o None si el filtro no está disponible."""
    sesion = _cargar()
    if sesion is None:
        return None
    try:
        import numpy as np
        if img.mode in ('RGBA', 'LA', 'P', 'PA'):
            img = img.convert('RGBA')
            fondo = Image.new('RGBA', img.size, (255, 255, 255, 255))
            fondo.alpha_composite(img)
            img = fondo
        x = np.asarray(img.convert('RGB').resize((LADO, LADO), Image.Resampling.BILINEAR), dtype=np.float32)
        salida = sesion.run(None, {sesion.get_inputs()[0].name: x[None] / 255.0})[0][0]
        return {clase: float(p) for clase, p in zip(CLASES, salida)}
    except Exception:
        logger.exception('Falló el análisis de una imagen')
        return None


def decidir(probabilidades):
    if not probabilidades:
        return PERMITIR
    explicito = max(probabilidades['porno'], probabilidades['hentai'])
    if explicito >= UMBRAL_BLOQUEO:
        return BLOQUEAR
    if explicito >= UMBRAL_REVISION:
        return REVISAR
    return PERMITIR


def revisar_imagen(img):
    """(decisión, probabilidades) para una imagen PIL."""
    probabilidades = analizar(img)
    decision = decidir(probabilidades)
    if decision != PERMITIR:
        logger.warning('Filtro de imágenes: %s (porno %.2f, hentai %.2f)', decision,
                       probabilidades['porno'], probabilidades['hentai'])
    return decision, probabilidades


def pedir_revision(archivos, reportado, **objeto):
    """
    Si alguna de las fotos públicas recién guardadas quedó en la zona dudosa, crea un reporte
    automático (sin persona que reporta) para que el staff la revise en Moderación.
    `archivos` son los que devolvió procesar_imagenes(); `objeto` es hilo=..., respuesta=... o nada (perfil).
    """
    dudosas = [a for a in archivos if getattr(a, 'filtro', None) == REVISAR]
    if not dudosas:
        return
    from django.db import transaction

    from foro.models import Reporte
    from foro.notificaciones import avisar_cambio_en_moderacion

    peor = max(max(a.probabilidades['porno'], a.probabilidades['hentai']) for a in dudosas)
    hilo, respuesta = objeto.get('hilo'), objeto.get('respuesta')
    Reporte.objects.create(
        tipo=Reporte.TIPO_COMENTARIO if respuesta else Reporte.TIPO_HILO if hilo else Reporte.TIPO_USUARIO,
        motivo='sexual', reportante=None, reportado=reportado, hilo=hilo, respuesta=respuesta,
        contenido_copia=(respuesta.resumen if respuesta else hilo.contenido if hilo else objeto.get('descripcion', '')),
        detalle=f'Revisión automática: el filtro cree que una foto podría ser sexual ({peor:.0%}).',
    )
    transaction.on_commit(avisar_cambio_en_moderacion)
