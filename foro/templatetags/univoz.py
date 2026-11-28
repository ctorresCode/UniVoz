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
    salen destellos (animación en static/css/input.css, .uv-corona; quieta con “reducir movimiento”).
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
    """1240 -> “1,240”."""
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
# Iconos: Tabler Icons outline (MIT, ver CREDITOS.md), trazo 2 redondeado, 24x24. La corona es propia. Uso: {% icono 'mensaje' 'h-5 w-5' %}
# --------------------------------------------------------------------------
from django.utils.html import format_html, mark_safe  # noqa: E402

ICONOS = {
    'mensaje': 'M3 20l1.3 -3.9c-2.324 -3.437 -1.426 -7.872 2.1 -10.374c3.526 -2.501 8.59 -2.296 11.845 .48c3.255 2.777 3.695 7.266 1.029 10.501c-2.666 3.235 -7.615 4.215 -11.574 2.293l-4.7 1',
    'idea': 'M3 12h1m8 -9v1m8 8h1m-15.4 -6.4l.7 .7m12.1 -.7l-.7 .7 M9 16a5 5 0 1 1 6 0a3.5 3.5 0 0 0 -1 3a2 2 0 0 1 -4 0a3.5 3.5 0 0 0 -1 -3 M9.7 17l4.6 0',
    'mundo': 'M3 12a9 9 0 1 0 18 0a9 9 0 0 0 -18 0 M3.6 9h16.8 M3.6 15h16.8 M11.5 3a17 17 0 0 0 0 18 M12.5 3a17 17 0 0 1 0 18',
    'lapiz': 'M4 20h4l10.5 -10.5a2.828 2.828 0 1 0 -4 -4l-10.5 10.5v4 M13.5 6.5l4 4',
    'luna': 'M12 3c.132 0 .263 0 .393 0a7.5 7.5 0 0 0 7.92 12.446a9 9 0 1 1 -8.313 -12.454z',
    'buscar': 'M10 10m-7 0a7 7 0 1 0 14 0a7 7 0 1 0 -14 0 M21 21l-6 -6',
    'chincheta': 'M15 4.5l-4 4l-4 1.5l-1.5 1.5l7 7l1.5 -1.5l1.5 -4l4 -4 M9 15l-4.5 4.5 M14.5 4l5.5 5.5',
    'reloj': 'M3 12a9 9 0 1 0 18 0a9 9 0 0 0 -18 0 M12 7v5l3 3',
    'control': 'M12 5h3.5a5 5 0 0 1 0 10h-5.5l-4.015 4.227a2.3 2.3 0 0 1 -3.923 -2.035l1.634 -8.173a5 5 0 0 1 4.904 -4.019h3.4z M14 15l4.07 4.284a2.3 2.3 0 0 0 3.925 -2.023l-1.6 -8.232 M8 9v2 M7 10h2 M14 10h2',
    'sonido': 'M15 8a5 5 0 0 1 0 8 M17.7 5a9 9 0 0 1 0 14 M6 15h-2a1 1 0 0 1 -1 -1v-4a1 1 0 0 1 1 -1h2l3.5 -4.5a.8 .8 0 0 1 1.5 .5v14a.8 .8 0 0 1 -1.5 .5l-3.5 -4.5',
    'mudo': 'M15 8a5 5 0 0 1 1.912 4.934m-1.377 2.602a5 5 0 0 1 -.535 .464 M17.7 5a9 9 0 0 1 2.362 11.086m-1.676 2.299a9 9 0 0 1 -.686 .615 M9.069 5.054l.431 -.554a.8 .8 0 0 1 1.5 .5v2m0 4v8a.8 .8 0 0 1 -1.5 .5l-3.5 -4.5h-2a1 1 0 0 1 -1 -1v-4a1 1 0 0 1 1 -1h2l1.294 -1.664 M3 3l18 18',
    'descargar': 'M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2 -2v-2 M7 11l5 5l5 -5 M12 4l0 12',
    'repetir': 'M4.05 11a8 8 0 1 1 .5 4m-.5 5v-5h5',
    'llama': 'M12 12c2 -2.96 0 -7 -1 -8c0 3.038 -1.773 4.741 -3 6c-1.226 1.26 -2 3.24 -2 5a6 6 0 1 0 12 0c0 -1.532 -1.056 -3.94 -2 -5c-1.786 3 -2.791 3 -4 2z',
    'imagen': 'M15 8h.01 M3 6a3 3 0 0 1 3 -3h12a3 3 0 0 1 3 3v12a3 3 0 0 1 -3 3h-12a3 3 0 0 1 -3 -3v-12z M3 16l5 -5c.928 -.893 2.072 -.893 3 0l5 5 M14 14l1 -1c.928 -.893 2.072 -.893 3 0l3 3',
    'amigos': 'M9 7m-4 0a4 4 0 1 0 8 0a4 4 0 1 0 -8 0 M3 21v-2a4 4 0 0 1 4 -4h4a4 4 0 0 1 4 4v2 M16 3.13a4 4 0 0 1 0 7.75 M21 21v-2a4 4 0 0 0 -3 -3.85',
    'check': 'M5 12l5 5l10 -10',
    'nota': 'M6 4h11a2 2 0 0 1 2 2v12a2 2 0 0 1 -2 2h-11a1 1 0 0 1 -1 -1v-14a1 1 0 0 1 1 -1m3 0v18 M13 8l2 0 M13 12l2 0',
    'buzon': 'M10 21v-6.5a3.5 3.5 0 0 0 -7 0v6.5h18v-6a4 4 0 0 0 -4 -4h-10.5 M12 11v-8h4l2 2l-2 2h-4 M6 15h1',
    'corazon': 'M19.5 12.572l-7.5 7.428l-7.5 -7.428a5 5 0 1 1 7.5 -6.566a5 5 0 1 1 7.5 6.572',
    'usuario_mas': 'M8 7a4 4 0 1 0 8 0a4 4 0 0 0 -8 0 M16 19h6 M19 16v6 M6 21v-2a4 4 0 0 1 4 -4h4',
    'usuario': 'M8 7a4 4 0 1 0 8 0a4 4 0 0 0 -8 0 M6 21v-2a4 4 0 0 1 4 -4h4a4 4 0 0 1 4 4v2',
    'responder': 'M9 14l-4 -4l4 -4 M5 10h11a4 4 0 1 1 0 8h-1',
    'brujula': 'M8 16l2 -6l6 -2l-2 6l-6 2 M12 12m-9 0a9 9 0 1 0 18 0a9 9 0 1 0 -18 0 M12 3l0 2 M12 19l0 2 M3 12l2 0 M19 12l2 0',
    'alerta': 'M12 9v4 M10.363 3.591l-8.106 13.534a1.914 1.914 0 0 0 1.636 2.871h16.214a1.914 1.914 0 0 0 1.636 -2.87l-8.106 -13.536a1.914 1.914 0 0 0 -3.274 0z M12 16h.01',
    'escudo': 'M12 3a12 12 0 0 0 8.5 3a12 12 0 0 1 -8.5 15a12 12 0 0 1 -8.5 -15a12 12 0 0 0 8.5 -3',
    'escudo_check': 'M11.46 20.846a12 12 0 0 1 -7.96 -14.846a12 12 0 0 0 8.5 -3a12 12 0 0 0 8.5 3a12 12 0 0 1 -.09 7.06 M15 19l2 2l4 -4',
    'candado': 'M5 13a2 2 0 0 1 2 -2h10a2 2 0 0 1 2 2v6a2 2 0 0 1 -2 2h-10a2 2 0 0 1 -2 -2v-6z M11 16a1 1 0 1 0 2 0a1 1 0 0 0 -2 0 M8 11v-4a4 4 0 1 1 8 0v4',
    'correo': 'M3 7a2 2 0 0 1 2 -2h14a2 2 0 0 1 2 2v10a2 2 0 0 1 -2 2h-14a2 2 0 0 1 -2 -2v-10z M3 7l9 6l9 -6',
    'llave': 'M16.555 3.843l3.602 3.602a2.877 2.877 0 0 1 0 4.069l-2.643 2.643a2.877 2.877 0 0 1 -4.069 0l-.301 -.301l-6.558 6.558a2 2 0 0 1 -1.239 .578l-.175 .008h-1.172a1 1 0 0 1 -.993 -.883l-.007 -.117v-1.172a2 2 0 0 1 .467 -1.284l.119 -.13l.414 -.414h2v-2h2v-2l2.144 -2.144l-.301 -.301a2.877 2.877 0 0 1 0 -4.069l2.643 -2.643a2.877 2.877 0 0 1 4.069 0z M15 9h.01',
    'edificio': 'M3 21l18 0 M9 8l1 0 M9 12l1 0 M9 16l1 0 M14 8l1 0 M14 12l1 0 M14 16l1 0 M5 21v-16a2 2 0 0 1 2 -2h10a2 2 0 0 1 2 2v16',
    'flecha': 'M5 12l14 0 M13 18l6 -6 M13 6l6 6',
    'ajustes': 'M10.325 4.317c.426 -1.756 2.924 -1.756 3.35 0a1.724 1.724 0 0 0 2.573 1.066c1.543 -.94 3.31 .826 2.37 2.37a1.724 1.724 0 0 0 1.065 2.572c1.756 .426 1.756 2.924 0 3.35a1.724 1.724 0 0 0 -1.066 2.573c.94 1.543 -.826 3.31 -2.37 2.37a1.724 1.724 0 0 0 -2.572 1.065c-.426 1.756 -2.924 1.756 -3.35 0a1.724 1.724 0 0 0 -2.573 -1.066c-1.543 .94 -3.31 -.826 -2.37 -2.37a1.724 1.724 0 0 0 -1.065 -2.572c-1.756 -.426 -1.756 -2.924 0 -3.35a1.724 1.724 0 0 0 1.066 -2.573c-.94 -1.543 .826 -3.31 2.37 -2.37c1 .608 2.296 .07 2.572 -1.065z M9 12a3 3 0 1 0 6 0a3 3 0 0 0 -6 0',
    # Las dos máscaras del teatro (feliz y triste), como el emoji 🎭: publicaciones anónimas
    'mascaras': 'M13.192 9h6.616a2 2 0 0 1 1.992 2.183l-.567 6.182a4 4 0 0 1 -3.983 3.635h-1.5a4 4 0 0 1 -3.983 -3.635l-.567 -6.182a2 2 0 0 1 1.992 -2.183z M15 13h.01 M18 13h.01 M15 16.5c1 .667 2 .667 3 0 M8.632 15.982a4.037 4.037 0 0 1 -.382 .018h-1.5a4 4 0 0 1 -3.983 -3.635l-.567 -6.182a2 2 0 0 1 1.992 -2.183h6.616a2 2 0 0 1 2 2 M6 8h.01 M9 8h.01 M6 12c.764 -.51 1.528 -.63 2.291 -.36',
    'trofeo': 'M8 21l8 0 M12 17l0 4 M7 4l10 0 M17 4v8a5 5 0 0 1 -10 0v-8 M5 9m-2 0a2 2 0 1 0 4 0a2 2 0 1 0 -4 0 M19 9m-2 0a2 2 0 1 0 4 0a2 2 0 1 0 -4 0',
    'corona': 'M11.56 3.27a.5.5 0 01.88 0l2.95 5.6a1 1 0 001.52.3l4.27-3.67a.5.5 0 01.8.52l-2.83 10.25a1 1 0 01-.96.73H5.81a1 1 0 01-.96-.73L2.02 6.02a.5.5 0 01.8-.52l4.27 3.67a1 1 0 001.52-.3zM5 21h14',
    'silencio': 'M9.346 5.353c.21 -.129 .428 -.246 .654 -.353a2 2 0 1 1 4 0a7 7 0 0 1 4 6v3m-1 3h-13a4 4 0 0 0 2 -3v-3a6.996 6.996 0 0 1 1.273 -3.707 M9 17v1a3 3 0 0 0 6 0v-1 M3 3l18 18',
    'enviar': 'M10 14l11 -11 M21 3l-6.5 18a.55 .55 0 0 1 -1 0l-3.5 -7l-7 -3.5a.55 .55 0 0 1 0 -1l18 -6.5',
    'enlace': 'M9 15l6 -6 M11 6l.463 -.536a5 5 0 0 1 7.071 7.072l-.534 .464 M13 18l-.397 .534a5.068 5.068 0 0 1 -7.127 0a4.972 4.972 0 0 1 0 -7.071l.524 -.463',
    'flecha_atras': 'M5 12l14 0 M5 12l6 6 M5 12l6 -6',
    'casa': 'M5 12l-2 0l9 -9l9 9l-2 0 M5 12v7a2 2 0 0 0 2 2h10a2 2 0 0 0 2 -2v-7 M9 21v-6a2 2 0 0 1 2 -2h2a2 2 0 0 1 2 2v6',
    'bandera': 'M5 5a5 5 0 0 1 7 0a5 5 0 0 0 7 0v9a5 5 0 0 1 -7 0a5 5 0 0 0 -7 0v-9z M5 21v-7',
    'papelera': 'M4 7l16 0 M10 11l0 6 M14 11l0 6 M5 7l1 12a2 2 0 0 0 2 2h8a2 2 0 0 0 2 -2l1 -12 M9 7v-3a1 1 0 0 1 1 -1h4a1 1 0 0 1 1 1v3',
    'bloquear': 'M12 12m-9 0a9 9 0 1 0 18 0a9 9 0 1 0 -18 0 M5.7 5.7l12.6 12.6',
    'puntos': 'M5 12m-1 0a1 1 0 1 0 2 0a1 1 0 1 0 -2 0 M12 12m-1 0a1 1 0 1 0 2 0a1 1 0 1 0 -2 0 M19 12m-1 0a1 1 0 1 0 2 0a1 1 0 1 0 -2 0',
    'telefono': 'M5 4h4l2 5l-2.5 1.5a11 11 0 0 0 5 5l1.5 -2.5l5 2v4a2 2 0 0 1 -2 2a16 16 0 0 1 -15 -15a2 2 0 0 1 2 -2',
    'microfono': 'M9 2m0 3a3 3 0 0 1 3 -3h0a3 3 0 0 1 3 3v5a3 3 0 0 1 -3 3h0a3 3 0 0 1 -3 -3z M5 10a7 7 0 0 0 14 0 M8 21l8 0 M12 17l0 4',
    'altavoz': 'M15 8a5 5 0 0 1 0 8 M17.7 5a9 9 0 0 1 0 14 M6 15h-2a1 1 0 0 1 -1 -1v-4a1 1 0 0 1 1 -1h2l3.5 -4.5a.8 .8 0 0 1 1.5 .5v14a.8 .8 0 0 1 -1.5 .5l-3.5 -4.5',
    'microfono_off': 'M3 3l18 18 M9 5a3 3 0 0 1 6 0v5a3 3 0 0 1 -.13 .874m-2 2a3 3 0 0 1 -3.87 -2.872v-1 M5 10a7 7 0 0 0 10.846 5.85m2 -2a6.967 6.967 0 0 0 1.152 -3.85 M8 21l8 0 M12 17l0 4',
    'paleta': 'M12 21a9 9 0 0 1 0 -18c4.97 0 9 3.582 9 8c0 1.06 -.474 2.078 -1.318 2.828c-.844 .75 -1.989 1.172 -3.182 1.172h-2.5a2 2 0 0 0 -1 3.75a1.3 1.3 0 0 1 -1 2.25 M8.5 10.5m-1 0a1 1 0 1 0 2 0a1 1 0 1 0 -2 0 M12.5 7.5m-1 0a1 1 0 1 0 2 0a1 1 0 1 0 -2 0 M16.5 10.5m-1 0a1 1 0 1 0 2 0a1 1 0 1 0 -2 0',
    'sol': 'M12 12m-4 0a4 4 0 1 0 8 0a4 4 0 1 0 -8 0 M3 12h1m8 -9v1m8 8h1m-9 8v1m-6.4 -15.4l.7 .7m12.1 -.7l-.7 .7m0 11.4l.7 .7m-12.1 -.7l-.7 .7',
    'campana': 'M10 5a2 2 0 1 1 4 0a7 7 0 0 1 4 6v3a4 4 0 0 0 2 3h-16a4 4 0 0 0 2 -3v-3a7 7 0 0 1 4 -6 M9 17v1a3 3 0 0 0 6 0v-1',
    # Flechas hacia fuera / hacia dentro: agrandar o achicar la ventanita de la llamada
    'agrandar': 'M16 4l4 0l0 4 M14 10l6 -6 M8 20l-4 0l0 -4 M4 20l6 -6 M16 20l4 0l0 -4 M14 14l6 6 M8 4l-4 0l0 4 M4 4l6 6',
    'achicar': 'M5 9l4 0l0 -4 M3 3l6 6 M5 15l4 0l0 4 M3 21l6 -6 M19 9l-4 0l0 -4 M15 9l6 -6 M19 15l-4 0l0 4 M15 15l6 6',
    'pantalla': 'M3 5a1 1 0 0 1 1 -1h16a1 1 0 0 1 1 1v10a1 1 0 0 1 -1 1h-16a1 1 0 0 1 -1 -1v-10z M7 20h10 M9 16v4 M15 16v4',
}

@register.simple_tag
def icono(nombre, clase='h-5 w-5', relleno=False):
    trazo = ICONOS.get(nombre)
    if not trazo:
        return ''
    lleno = bool(relleno)  # {% icono 'corazon' 'h-4 w-4' True %} -> relleno
    return format_html(
        '<svg class="{}" viewBox="0 0 24 24" fill="{}" stroke="currentColor" stroke-width="2" '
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


@register.filter
def estilo_carnet(usuario):
    """Clases del estilo del carnet de `usuario` (usuarios/estilo_carnet.py), p. ej. para los mini carnets de Explorar."""
    from usuarios import estilo_carnet as ec
    return ec.clases(usuario)
