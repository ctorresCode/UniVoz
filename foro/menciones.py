"""
Menciones con @usuario en hilos, comentarios, ideas y respuestas a ideas.

  * Al publicar (o editar) se avisa a cada persona mencionada con una notificación “te mencionó”
    (y push). Al editar, solo a las mencionadas por primera vez. Como mucho MAX_MENCIONES por texto.
  * No se avisa a quien escribe, a quien tiene un bloqueo con el autor (notificar lo descarta) ni a
    quien ya recibe otro aviso por ese mismo comentario (p. ej. el dueño del hilo: “comentó en tu hilo”).
  * Al mostrar el texto, cada @usuario que existe se convierte en enlace a su carnet (filtro
    con_menciones en foro/templatetags/univoz.py). Qué nombres existen se guarda un rato en la caché.
"""
import re

from django.core.cache import cache
from django.db.models import Q
from django.urls import reverse
from django.utils.html import conditional_escape, format_html
from django.utils.safestring import mark_safe

MAX_MENCIONES = 10
CACHE_SEGUNDOS = 5 * 60
# @ al principio o tras un espacio/signo (no en correos como ana@mail.com); los nombres de usuario de
# Django admiten letras, números y . + - _
PATRON = re.compile(r'(?<![\w@.+-])@([\w.+-]{1,150})')


def _limpio(nombre):
    return nombre.rstrip('.+-')  # “¡Gracias @ana!” o “@ana.” no incluyen el signo final


def extraer(texto):
    """Nombres mencionados (en minúsculas, sin repetir, en orden), como mucho MAX_MENCIONES."""
    vistos = []
    for m in PATRON.finditer(texto or ''):
        nombre = _limpio(m.group(1)).lower()
        if nombre and nombre not in vistos:
            vistos.append(nombre)
            if len(vistos) == MAX_MENCIONES:
                break
    return vistos


def nombres_reales(nombres):
    """{'nombre en minúsculas': 'Nombre real'} de los que existen (y están activos), con caché."""
    if not nombres:
        return {}
    claves = {n: f'mencion:{n}' for n in nombres}
    guardados = cache.get_many(list(claves.values()))
    resultado = {n: guardados[c] for n, c in claves.items() if c in guardados and guardados[c]}
    faltan = [n for n, c in claves.items() if c not in guardados]
    if faltan:
        from usuarios.models import UsuarioForo
        consulta = Q()
        for n in faltan:
            consulta |= Q(username__iexact=n)
        encontrados = {u.lower(): u for u in UsuarioForo.objects.filter(consulta, is_active=True).values_list('username', flat=True)}
        cache.set_many({claves[n]: encontrados.get(n, '') for n in faltan}, CACHE_SEGUNDOS)
        resultado.update(encontrados)
    return resultado


def enlazar_menciones(texto):
    """Texto escapado con cada @usuario existente convertido en enlace a su carnet."""
    texto = texto or ''
    reales = nombres_reales(extraer(texto) if '@' in texto else [])
    if not reales:
        return conditional_escape(texto)
    partes, ultimo = [], 0
    for m in PATRON.finditer(texto):
        nombre = _limpio(m.group(1))
        real = reales.get(nombre.lower())
        if not real:
            continue
        partes.append(conditional_escape(texto[ultimo:m.start()]))
        partes.append(format_html('<a href="{}" class="font-extrabold text-azul hover:underline" data-mencion>@{}</a>',
                                  reverse('perfil_usuario', kwargs={'username': real}), nombre))
        ultimo = m.start() + 1 + len(nombre)
    partes.append(conditional_escape(texto[ultimo:]))
    return mark_safe(''.join(partes))


def notificar_menciones(autor, texto, anterior='', excluir=(), **objetos):
    """
    Avisa a quienes `texto` menciona (y `anterior` no, si es una edición). `objetos` es a qué apunta
    la notificación: hilo=, respuesta=, sugerencia=, respuesta_sugerencia=. `excluir`: ids que ya
    reciben otro aviso por lo mismo.
    """
    from foro.models import Notificacion
    from foro.notificaciones import notificar
    from usuarios.models import UsuarioForo
    if autor is None:
        return []
    nuevos = [n for n in extraer(texto) if n not in set(extraer(anterior))]
    reales = nombres_reales(nuevos)
    if not reales:
        return []
    avisados = []
    for persona in UsuarioForo.objects.filter(username__in=reales.values(), is_active=True).exclude(pk=autor.pk).exclude(pk__in=excluir):
        if notificar(persona, Notificacion.TIPO_MENCION, autor, **objetos):
            avisados.append(persona.username)
    return avisados
