"""Filtros de presentación del diseño "tablón del campus"."""
from django import template
from django.utils import timezone
from django.utils.formats import date_format

register = template.Library()

COLORES_UNI = 8
COLORES_NOTA = 4


@register.filter
def uni_color(universidad):
    """Clase del sticker de una universidad (siempre el mismo color para la misma universidad)."""
    pk = getattr(universidad, 'pk', universidad)
    try:
        return f'uv-uni-{int(pk) % COLORES_UNI}'
    except (TypeError, ValueError):
        return 'uv-uni-0'


@register.simple_tag
def corona(clase='h-4 w-4'):
    """
    Corona dorada de la universidad que ganó la Guerra de Campus la semana pasada: brilla y le
    salen destellos (animación en static/css/input.css, .uv-corona; quieta con «reducir movimiento»).
    """
    return format_html(
        '<svg class="uv-corona {}" viewBox="0 0 24 24" fill="#ffd23f" stroke="#0f1b3d" stroke-width="1.8" '
        'stroke-linecap="round" stroke-linejoin="round" role="img" aria-label="Campeona de la semana pasada">'
        '<title>Campeona de la Guerra de Campus de la semana pasada</title><path d="{}"/>'
        '<path class="uv-destello" d="M2.5 -1.5l.7 1.8 1.8.7-1.8.7-.7 1.8-.7-1.8-1.8-.7 1.8-.7z" fill="#fff" stroke-width=".7"/>'
        '<path class="uv-destello" d="M22 0l.6 1.5 1.5.6-1.5.6-.6 1.5-.6-1.5-1.5-.6 1.5-.6z" fill="#fff" stroke-width=".7"/>'
        '</svg>', clase, mark_safe(ICONOS['corona']))


@register.filter
def es_campeona(universidad):
    """¿Esta universidad ganó la Guerra de Campus la semana pasada? (foro/guerra.py, en caché)"""
    if not universidad:
        return False
    from foro.guerra import campeona_id
    return getattr(universidad, 'pk', universidad) == campeona_id()


@register.filter
def miles(numero):
    """1240 -> «1,240»."""
    try:
        return f'{int(numero):,}'
    except (TypeError, ValueError):
        return numero


@register.filter
def buscar_uni(universidad):
    """Sigla + nombre completo sin tildes, para el buscador de universidades del tablón."""
    from usuarios.universidades import texto_de_busqueda
    return texto_de_busqueda(universidad)


COLORES_PERSONA = ('text-azul', 'text-coral', 'text-menta-oscuro', 'text-lila')


@register.filter
def color_persona(usuario_id):
    """Color del nombre de cada persona en un grupo de chat (siempre el mismo para la misma persona)."""
    try:
        return COLORES_PERSONA[int(usuario_id) % len(COLORES_PERSONA)]
    except (TypeError, ValueError):
        return COLORES_PERSONA[0]


@register.filter
def nota_color(pk):
    """Color de nota adhesiva para las sugerencias."""
    try:
        return f'uv-nota-{int(pk) % COLORES_NOTA}'
    except (TypeError, ValueError):
        return 'uv-nota-0'


@register.filter
def hace(fecha):
    """Tiempo relativo corto: 'ahora', '12 min', '3 h', '5 d' o la fecha ('8 oct')."""
    if not fecha:
        return ''
    segundos = (timezone.now() - fecha).total_seconds()
    if segundos < 60:
        return 'ahora'
    if segundos < 3600:
        return f'{int(segundos // 60)} min'
    if segundos < 86400:
        return f'{int(segundos // 3600)} h'
    if segundos < 7 * 86400:
        return f'{int(segundos // 86400)} d'
    formato = 'j M' if fecha.year == timezone.now().year else 'j M Y'
    return date_format(timezone.localtime(fecha), formato).lower()


@register.filter
def inicial(nombre):
    return (str(nombre or '?')[:1]).upper()


@register.filter
def in_likes(usuario, objeto):
    """True si al usuario le gusta el objeto (para vistas que no lo anotan)."""
    if not getattr(usuario, 'is_authenticated', False):
        return False
    precargados = getattr(objeto, '_prefetched_objects_cache', {})
    if 'likes' in precargados:  # prefetch_related('likes'): sin consulta extra
        return any(u.pk == usuario.pk for u in precargados['likes'])
    return objeto.likes.filter(pk=usuario.pk).exists()


ROTACIONES = ('rotate-[-1.2deg]', 'rotate-[1deg]', 'rotate-[0.6deg]', 'rotate-[-0.6deg]')


@register.filter
def rotacion(pk):
    """Inclinación ligera y estable de cada nota (efecto "pegada a mano")."""
    try:
        return ROTACIONES[int(pk) % len(ROTACIONES)]
    except (TypeError, ValueError):
        return ''


@register.filter
def universidad_de(usuario):
    """Universidad del usuario desde la caché (evita una consulta en cada página)."""
    uid = getattr(usuario, 'universidad_id', None)
    if not uid:
        return None
    from usuarios.models import Universidad
    return next((u for u in Universidad.cacheadas() if u.pk == uid), None)


# --------------------------------------------------------------------------
# Iconos SVG propios (trazo 2.2 redondeado, 24x24). Uso: {% icono 'mensaje' 'h-5 w-5' %}
# --------------------------------------------------------------------------
from django.utils.html import format_html, mark_safe  # noqa: E402

ICONOS = {
    'mensaje': 'M8 10h8M8 14h5m-9 6l2.6-2.6A2 2 0 018 17h10a2 2 0 002-2V6a2 2 0 00-2-2H6a2 2 0 00-2 2v14z',
    'idea': 'M9.66 17h4.68M12 3v1m6.36 1.64l-.7.7M21 12h-1M4 12H3m3.34-5.66l-.7-.7m2.83 9.9a5 5 0 117.07 0l-.55.55A3.37 3.37 0 0014 18.47V19a2 2 0 11-4 0v-.53c0-.9-.36-1.75-.99-2.39l-.55-.55z',
    'mundo': 'M12 21a9 9 0 100-18 9 9 0 000 18zM3.6 9h16.8M3.6 15h16.8M12 3a14 14 0 010 18M12 3a14 14 0 000 18',
    'lapiz': 'M15.23 5.23l3.54 3.54m-2.04-5.04a2.5 2.5 0 113.54 3.54L6.5 21.04H3v-3.57L16.73 3.73z',
    'luna': 'M20.35 15.35A9 9 0 018.65 3.65 9 9 0 1020.35 15.35z',
    'buscar': 'M21 21l-5.2-5.2M17 10.5a6.5 6.5 0 11-13 0 6.5 6.5 0 0113 0z',
    'chincheta': 'M12 17v5M9 10.76a2 2 0 01-1.11 1.79l-1.78.9A2 2 0 005 15.24V16a1 1 0 001 1h12a1 1 0 001-1v-.76a2 2 0 00-1.11-1.79l-1.78-.9A2 2 0 0115 10.76V7a1 1 0 011-1 2 2 0 000-4H8a2 2 0 000 4 1 1 0 011 1z',
    'reloj': 'M12 7v5l3 2m6-2a9 9 0 11-18 0 9 9 0 0118 0z',
    'control': 'M6 11h4M8 9v4m7-1h.01M18 10h.01M17.32 5H6.68a4 4 0 00-3.98 3.59l-.87 8.4A2.5 2.5 0 004.32 20c.88 0 1.68-.46 2.13-1.2L8 16h8l1.55 2.8A2.5 2.5 0 0019.68 20a2.5 2.5 0 002.49-3.01l-.87-8.4A4 4 0 0017.32 5z',
    'sonido': 'M11 5L6 9H3v6h3l5 4V5zm5.5 3.5a5 5 0 010 7M19 6a8.5 8.5 0 010 12',
    'mudo': 'M11 5L6 9H3v6h3l5 4V5zm6 4l4 6m0-6l-4 6',
    'descargar': 'M12 4v11m0 0l-4.5-4.5M12 15l4.5-4.5M5 20h14',
    'repetir': 'M4 4v6h6M20 20v-6h-6M5.6 15a7 7 0 0011.8 2.4L20 14M4 10l2.6-3.4A7 7 0 0118.4 9',
    'llama': 'M12 3c1 3.5 5 5.5 5 10a5 5 0 01-10 0c0-2 1-3.5 2-4.5.3 1.6 1.2 2.6 2.2 2.8C10.8 9 11 6 12 3z',
    'imagen': 'M4 16l4.59-4.59a2 2 0 012.82 0L16 16m-2-2l1.59-1.59a2 2 0 012.82 0L20 14m-6-6h.01M6 20h12a2 2 0 002-2V6a2 2 0 00-2-2H6a2 2 0 00-2 2v12a2 2 0 002 2z',
    'amigos': 'M17 20h5v-2a3 3 0 00-5.36-1.86M17 20H7m10 0v-2c0-.66-.13-1.28-.36-1.86M7 20H2v-2a3 3 0 015.36-1.86M7 20v-2c0-.66.13-1.28.36-1.86m0 0a5 5 0 019.28 0M15 7a3 3 0 11-6 0 3 3 0 016 0zm6 3a2 2 0 11-4 0 2 2 0 014 0zM7 10a2 2 0 11-4 0 2 2 0 014 0z',
    'check': 'M5 13l4 4L19 7',
    'nota': 'M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.59a1 1 0 01.7.29l5.42 5.42a1 1 0 01.29.7V19a2 2 0 01-2 2z',
    'buzon': 'M20 13V6a2 2 0 00-2-2H6a2 2 0 00-2 2v7m16 0v5a2 2 0 01-2 2H6a2 2 0 01-2-2v-5m16 0h-2.59a1 1 0 00-.7.29l-2.42 2.42a1 1 0 01-.7.29h-3.18a1 1 0 01-.7-.29l-2.42-2.42A1 1 0 006.59 13H4',
    'corazon': 'M12 20.5s-7.4-4.4-9.1-8.9C1.6 8.2 3.8 4.8 7.2 4.8c2 0 3.6 1.1 4.8 2.7 1.2-1.6 2.8-2.7 4.8-2.7 3.4 0 5.6 3.4 4.3 6.8-1.7 4.5-9.1 8.9-9.1 8.9z',
    'usuario_mas': 'M18 9v3m0 0v3m0-3h3m-3 0h-3m-2-5a4 4 0 11-8 0 4 4 0 018 0zM3 20a6 6 0 0112 0v1H3v-1z',
    'usuario': 'M16 7a4 4 0 11-8 0 4 4 0 018 0zM12 14a7 7 0 00-7 7h14a7 7 0 00-7-7z',
    'responder': 'M3 10h10a8 8 0 018 8v2M3 10l6 6m-6-6l6-6',
    'brujula': 'M12 21a9 9 0 100-18 9 9 0 000 18zm3.5-12.5l-2 5.5-5.5 2 2-5.5 5.5-2z',
    'alerta': 'M12 9v4m0 4h.01M10.29 3.86L1.82 18a2 2 0 001.71 3h16.94a2 2 0 001.71-3L13.71 3.86a2 2 0 00-3.42 0z',
    'escudo': 'M12 3l7 3v5c0 5-3.5 8.5-7 10-3.5-1.5-7-5-7-10V6l7-3zm0 6v4m0 3h.01',
    'escudo_check': 'M9 12l2 2 4-4m5.62-4.02A11.96 11.96 0 0112 2.94a11.96 11.96 0 01-8.62 3.04A12 12 0 003 9c0 5.59 3.82 10.29 9 11.62 5.18-1.33 9-6.03 9-11.62 0-1.04-.13-2.05-.38-3.02z',
    'candado': 'M12 15v2m-6 4h12a2 2 0 002-2v-6a2 2 0 00-2-2H6a2 2 0 00-2 2v6a2 2 0 002 2zm10-10V7a4 4 0 00-8 0v4h8z',
    'correo': 'M3 8l7.89 5.26a2 2 0 002.22 0L21 8M5 19h14a2 2 0 002-2V7a2 2 0 00-2-2H5a2 2 0 00-2 2v10a2 2 0 002 2z',
    'llave': 'M15 7a2 2 0 012 2m4 0a6 6 0 01-7.74 5.74L11 17H9v2H7v2H4a1 1 0 01-1-1v-2.59a1 1 0 01.29-.7l5.97-5.97A6 6 0 1121 9z',
    'edificio': 'M12 21v-8.25M15.75 21v-8.25M8.25 21v-8.25M3 9l9-6 9 6m-1.5 12V10.33A48.4 48.4 0 0012 9.75c-2.55 0-5.06.2-7.5.58V21M3 21h18M12 6.75h.01',
    'flecha': 'M13 7l5 5m0 0l-5 5m5-5H6',
    'ajustes': 'M10.33 4.32c.43-1.76 2.92-1.76 3.35 0a1.72 1.72 0 002.57 1.07c1.54-.94 3.31.83 2.37 2.37a1.72 1.72 0 001.07 2.57c1.76.43 1.76 2.92 0 3.35a1.72 1.72 0 00-1.07 2.57c.94 1.54-.83 3.31-2.37 2.37a1.72 1.72 0 00-2.57 1.07c-.43 1.76-2.92 1.76-3.35 0a1.72 1.72 0 00-2.57-1.07c-1.54.94-3.31-.83-2.37-2.37a1.72 1.72 0 00-1.07-2.57c-1.76-.43-1.76-2.92 0-3.35a1.72 1.72 0 001.07-2.57c-.94-1.54.83-3.31 2.37-2.37 1 .61 2.3.07 2.57-1.07zM15 12a3 3 0 11-6 0 3 3 0 016 0z',
    # Las dos máscaras del teatro (feliz y triste), como el emoji 🎭: publicaciones anónimas
    'mascaras': 'M10 11h.01M14 6h.01M18 6h.01M6.5 13.1h.01M22 5c0 9-4 12-6 12s-6-3-6-12c0-2 2-3 6-3s6 1 6 3M17.4 9.9c-.8.8-2 .8-2.8 0M10.1 7.1C9 7.2 7.7 7.7 6 8.6c-3.5 2-4.7 3.9-3.7 5.6 4.5 7.8 9.5 8.4 11.2 7.4.9-.5 1.9-2.1 1.9-4.7M9.1 16.5c.3-1.1 1.4-1.7 2.4-1.4',
    'trofeo': 'M6 9H4.5a2.5 2.5 0 010-5H6M18 9h1.5a2.5 2.5 0 000-5H18M4 22h16M10 14.66V17c0 .55-.47.98-.97 1.21C7.85 18.75 7 20.24 7 22M14 14.66V17c0 .55.47.98.97 1.21C16.15 18.75 17 20.24 17 22M18 2H6v7a6 6 0 0012 0V2z',
    'corona': 'M11.56 3.27a.5.5 0 01.88 0l2.95 5.6a1 1 0 001.52.3l4.27-3.67a.5.5 0 01.8.52l-2.83 10.25a1 1 0 01-.96.73H5.81a1 1 0 01-.96-.73L2.02 6.02a.5.5 0 01.8-.52l4.27 3.67a1 1 0 001.52-.3zM5 21h14',
    'silencio': 'M11 5L6 9H2v6h4l5 4V5zM23 9l-6 6M17 9l6 6',
    'enviar': 'M22 2L11 13M22 2l-7 20-4-9-9-4 20-7z',
    'enlace': 'M13.83 10.17a4 4 0 00-5.66 0l-4 4a4 4 0 105.66 5.66l1.1-1.1m-.76-4.9a4 4 0 005.66 0l4-4a4 4 0 00-5.66-5.66l-1.1 1.1',
    'flecha_atras': 'M10 19l-7-7m0 0l7-7m-7 7h18',
    'casa': 'M3 10.5L12 4l9 6.5V20a1 1 0 01-1 1h-5v-6h-6v6H4a1 1 0 01-1-1v-9.5z',
    'bandera': 'M3 21v-4m0 0V5a2 2 0 012-2h6.5l1 1H21l-3 6 3 6h-8.5l-1-1H5a2 2 0 00-2 2zm9-13.5V9',
    'papelera': 'M19 7l-.87 12.14A2 2 0 0116.14 21H7.86a2 2 0 01-1.99-1.86L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16',
    'bloquear': 'M18.36 5.64A9 9 0 015.64 18.36M18.36 5.64A9 9 0 005.64 18.36M18.36 5.64L5.64 18.36',
    'puntos': 'M5 12h.01M12 12h.01M19 12h.01',
    'telefono': 'M3 5a2 2 0 012-2h3.28a1 1 0 01.948.684l1.498 4.493a1 1 0 01-.502 1.21l-2.257 1.13a11.042 11.042 0 005.516 5.516l1.13-2.257a1 1 0 011.21-.502l4.493 1.498a1 1 0 01.684.949V19a2 2 0 01-2 2h-1C9.716 21 3 14.284 3 6V5z',
    'microfono': 'M19 11a7 7 0 01-7 7m0 0a7 7 0 01-7-7m7 7v4m0 0H8m4 0h4m-4-8a3 3 0 01-3-3V5a3 3 0 116 0v6a3 3 0 01-3 3z',
    'altavoz': 'M15.536 8.464a5 5 0 010 7.072m2.828-9.9a9 9 0 010 12.728M5.586 15H4a1 1 0 01-1-1v-4a1 1 0 011-1h1.586l4.707-4.707C10.923 3.663 12 4.109 12 5v14c0 .891-1.077 1.337-1.707.707L5.586 15z',
    'microfono_off': 'M19 11a7 7 0 01-7 7m0 0a7 7 0 01-7-7m7 7v4m0 0H8m4 0h4m-4-8a3 3 0 01-3-3V5a3 3 0 116 0v6a3 3 0 01-3 3zM4 4l16 16',
    'paleta': 'M7 21a4 4 0 01-4-4V5a2 2 0 012-2h4a2 2 0 012 2v12a4 4 0 01-4 4zm0 0h12a2 2 0 002-2v-4a2 2 0 00-2-2h-2.343M11 7.343l1.657-1.657a2 2 0 012.828 0l2.829 2.829a2 2 0 010 2.828l-8.486 8.485M7 17h.01',
    'sol': 'M12 3v1m0 16v1m9-9h-1M4 12H3m15.36 6.36l-.71-.71M6.34 6.34l-.71-.71m12.73 0l-.71.71M6.34 17.66l-.71.71M16 12a4 4 0 11-8 0 4 4 0 018 0z',
    'campana': 'M15 17h5l-1.4-1.4A2 2 0 0118 14.2V11a6 6 0 00-4-5.7V5a2 2 0 10-4 0v.3A6 6 0 006 11v3.2c0 .5-.2 1-.6 1.4L4 17h5m6 0v1a3 3 0 11-6 0v-1m6 0H9',
    # Flechas hacia fuera / hacia dentro: agrandar o achicar la ventanita de la llamada
    'agrandar': 'M4 8V4m0 0h4M4 4l5 5m11-1V4m0 0h-4m4 0l-5 5M4 16v4m0 0h4m-4 0l5-5m11 5l-5-5m5 5v-4m0 4h-4',
    'achicar': 'M9 9V4.5M9 9H4.5M9 9L3.75 3.75M9 15v4.5M9 15H4.5M9 15l-5.25 5.25M15 9h4.5M15 9V4.5M15 9l5.25-5.25M15 15h4.5M15 15v4.5m0-4.5l5.25 5.25',
    'pantalla': 'M9.75 17L9 20l-1 1h8l-1-1-.75-3M3 13h18M5 17h14a2 2 0 002-2V5a2 2 0 00-2-2H5a2 2 0 00-2 2v10a2 2 0 002 2z',
}

@register.simple_tag
def icono(nombre, clase='h-5 w-5', relleno=False):
    trazo = ICONOS.get(nombre)
    if not trazo:
        return ''
    lleno = bool(relleno)  # {% icono 'corazon' 'h-4 w-4' True %} -> relleno
    return format_html(
        '<svg class="{}" viewBox="0 0 24 24" fill="{}" stroke="currentColor" stroke-width="2.2" '
        'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="{}"/></svg>',
        clase, 'currentColor' if lleno else 'none', mark_safe(trazo),
    )


@register.simple_tag
def motivos_reporte():
    from foro.models import Reporte
    return Reporte.MOTIVOS


@register.filter(is_safe=True, needs_autoescape=True)
def enlazar(texto, autoescape=True):
    """Convierte las direcciones web del texto en enlaces (se abren en otra pestaña). Escapa todo lo demás."""
    from django.utils.html import urlize
    html = urlize(texto or '', nofollow=False, autoescape=autoescape)
    return mark_safe(html.replace('<a href=', '<a target="_blank" rel="noopener noreferrer nofollow" class="break-all font-bold underline underline-offset-2" href='))


@register.filter(is_safe=True)
def con_menciones(texto):
    """Escapa el texto y convierte cada @usuario que existe en enlace a su carnet (foro/menciones.py)."""
    from foro.menciones import enlazar_menciones
    return enlazar_menciones(texto)


@register.simple_tag(takes_context=True)
def datos_encuesta(context, hilo):
    """Todo lo que la plantilla de la encuesta necesita (votos, porcentajes, mi voto, tiempo)."""
    from django.core.exceptions import ObjectDoesNotExist
    from django.db.models import Count
    try:
        encuesta = hilo.encuesta
    except ObjectDoesNotExist:
        return None
    usuario = context['request'].user
    mi_voto = getattr(hilo, 'mi_voto_encuesta', None)
    if not hasattr(hilo, 'mi_voto_encuesta') and usuario.is_authenticated:
        mi_voto = encuesta.votos.filter(usuario=usuario).values_list('opcion_id', flat=True).first()
    opciones = list(encuesta.opciones.all())
    if opciones and not hasattr(opciones[0], 'n_votos'):  # recién creada: sin conteos precargados
        opciones = list(encuesta.opciones.annotate(n_votos=Count('votos')))
    total = sum(o.n_votos for o in opciones)
    abierta = encuesta.abierta
    segundos = (encuesta.cierra - timezone.now()).total_seconds()
    if not abierta:
        tiempo = 'Encuesta cerrada'
    elif segundos >= 23.5 * 3600:  # redondeado: una de 3 días recién creada dice "Quedan 3 días"
        dias = max(1, round(segundos / 86400))
        tiempo = f'Queda{"n" if dias > 1 else ""} {dias} día{"s" if dias > 1 else ""}'
    elif segundos >= 3600:
        horas = round(segundos / 3600)
        tiempo = f'Queda{"n" if horas > 1 else ""} {horas} hora{"s" if horas > 1 else ""}'
    else:
        tiempo = f'Quedan {max(1, round(segundos / 60))} min'
    ganadora = max((o.n_votos for o in opciones), default=0)
    return {
        'opciones': [{
            'id': o.id, 'texto': o.texto, 'votos': o.n_votos,
            'pct': round(o.n_votos * 100 / total) if total else 0,
            'mia': o.id == mi_voto, 'gana': not abierta and total and o.n_votos == ganadora,
        } for o in opciones],
        'total': total,
        'abierta': abierta,
        'mi_voto': mi_voto,
        # Los resultados se ven después de votar, al cerrar, o si eres quien la creó.
        'mostrar_resultados': bool(mi_voto) or not abierta or hilo.autor_id == usuario.pk,
        'tiempo': tiempo,
    }


@register.simple_tag
def reportes_pendientes():
    """Para el aviso del menú del staff."""
    from foro.panel_moderacion import total_casos_pendientes
    return total_casos_pendientes()


# ---------- Llamadas (usuarios/llamadas.py): el registro del chat depende de quién lo mire ----------

@register.filter
def texto_llamada(llamada, usuario_id):
    return llamada.texto_para(usuario_id) if llamada else ''


@register.filter
def llamada_perdida(llamada, usuario_id):
    return bool(llamada and llamada.perdida_para(usuario_id))


@register.simple_tag
def estatico(ruta):
    """Como {% static %}, pero en desarrollo añade ?v=<fecha del archivo>: el navegador no se queda con una copia
    vieja tras cambiar el CSS o el JS. En producción no hace falta (el nombre ya lleva la huella del contenido)."""
    from django.conf import settings
    from django.templatetags.static import static
    url = static(ruta)
    if settings.DEBUG:
        import os
        from django.contrib.staticfiles import finders
        archivo = finders.find(ruta)
        if archivo:
            url += f'?v={int(os.path.getmtime(archivo))}'
    return url
