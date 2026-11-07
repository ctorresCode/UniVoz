"""
Páginas públicas de información (Acerca de, Normas, Preguntas frecuentes, Contacto, Universidades).

Las lee cualquiera sin cuenta y están en el sitemap: es lo que ve Google (y la revisión de AdSense) de
UniVoz, que por lo demás pide iniciar sesión. Texto propio y datos reales de la comunidad, sin exponer a
nadie: ningún nombre de usuario ni publicación.
"""
from django.conf import settings
from django.core.cache import cache
from django.db.models import Count, Q
from django.http import Http404
from django.views.generic import TemplateView

from foro import contenido

CLAVE_UNIVERSIDADES = 'info:universidades'
# (sección, nombre de la ruta, texto del menú)
SECCIONES = [
    ('acerca', 'acerca', 'Acerca de'),
    ('universidades', 'universidades', 'Universidades'),
    ('guias', 'guias', 'Guías'),
    ('normas', 'normas', 'Normas de la comunidad'),
    ('preguntas', 'preguntas_frecuentes', 'Preguntas frecuentes'),
    ('contacto', 'contacto', 'Contacto'),
]


def universidades_con_cifras():
    """[{universidad, estudiantes, hilos, posicion}] de las universidades que ya tienen estudiantes."""
    datos = cache.get(CLAVE_UNIVERSIDADES)
    if datos is None:
        from foro.guerra import ranking_de_la_semana
        from usuarios.models import Universidad
        posiciones = {uni.pk: n for n, (uni, _) in enumerate(ranking_de_la_semana(), 1)}
        filas = (Universidad.objects
                 .annotate(estudiantes=Count('usuarioforo', filter=Q(usuarioforo__is_active=True), distinct=True),
                           hilos=Count('hilo', filter=Q(hilo__activo=True), distinct=True))
                 .filter(estudiantes__gt=0).order_by('-estudiantes', 'nombre'))
        datos = [{'nombre': u.nombre, 'estudiantes': u.estudiantes, 'hilos': u.hilos, 'posicion': posiciones.get(u.pk)}
                 for u in filas]
        # Las cifras solo se enseñan cuando ya se ven bien (como en la portada, foro/portada.py MINIMO_CIFRA)
        from foro.portada import MINIMO_CIFRA
        con_cifras = bool(datos) and max(d['estudiantes'] for d in datos) >= MINIMO_CIFRA
        datos = {'filas': datos, 'con_cifras': con_cifras}
        cache.set(CLAVE_UNIVERSIDADES, datos, 600)
    return datos


class PaginaInfo(TemplateView):
    """Base de las páginas de información: el menú entre ellas y el correo de contacto."""
    seccion = ''

    def get_context_data(self, **kwargs):
        from foro.portada import cifras
        return {
            **super().get_context_data(**kwargs),
            'seccion': self.seccion,
            'secciones_info': SECCIONES,
            'correo_contacto': getattr(settings, 'CORREO_CONTACTO', '') or 'soporte.univoz@gmail.com',
            'cifras': cifras(),
        }


class AcercaView(PaginaInfo):
    template_name = 'foro/info/acerca.html'
    seccion = 'acerca'


class NormasView(PaginaInfo):
    template_name = 'foro/info/normas.html'
    seccion = 'normas'

    def get_context_data(self, **kwargs):
        return {**super().get_context_data(**kwargs), 'reportes_para_ocultar': settings.REPORTES_PARA_OCULTAR}


class PreguntasView(PaginaInfo):
    template_name = 'foro/info/preguntas.html'
    seccion = 'preguntas'


class ContactoView(PaginaInfo):
    template_name = 'foro/info/contacto.html'
    seccion = 'contacto'


class UniversidadesView(PaginaInfo):
    template_name = 'foro/info/universidades.html'
    seccion = 'universidades'

    def get_context_data(self, **kwargs):
        datos = universidades_con_cifras()
        return {**super().get_context_data(**kwargs), 'universidades': datos['filas'], 'con_cifras': datos['con_cifras'],
                'fichas': contenido.UNIVERSIDADES}


class UniversidadView(PaginaInfo):
    """Ficha de una universidad (foro/contenido.py) con su actividad en UniVoz."""
    template_name = 'foro/info/universidad.html'
    seccion = 'universidades'

    def get_context_data(self, **kwargs):
        uni = contenido.POR_SLUG.get(self.kwargs['slug'])
        if uni is None:
            raise Http404
        datos = universidades_con_cifras()
        fila = next((f for f in datos['filas'] if f['nombre'] == uni['sigla']), None)
        return {**super().get_context_data(**kwargs), 'uni': uni, 'fila': fila, 'con_cifras': datos['con_cifras'],
                'otras': [u for u in contenido.UNIVERSIDADES if u['slug'] != uni['slug']][:6], 'guias': contenido.GUIAS,
                'og_titulo': f"{uni['sigla']}: {uni['nombre']} · UniVoz", 'og_descripcion': uni['resumen']}


class GuiasView(PaginaInfo):
    template_name = 'foro/info/guias.html'
    seccion = 'guias'

    def get_context_data(self, **kwargs):
        return {**super().get_context_data(**kwargs), 'guias': contenido.GUIAS,
                'og_titulo': 'Guías para universitarios dominicanos · UniVoz',
                'og_descripcion': 'Pasantías, becas, CV y exámenes: guías prácticas para estudiantes universitarios en República Dominicana.'}


class GuiaView(PaginaInfo):
    seccion = 'guias'

    def get_template_names(self):
        return [f"foro/info/guias/{self.kwargs['slug']}.html"]

    def get_context_data(self, **kwargs):
        guia = contenido.GUIA_POR_SLUG.get(self.kwargs['slug'])
        if guia is None:
            raise Http404
        return {**super().get_context_data(**kwargs), 'guia': guia,
                'otras': [g for g in contenido.GUIAS if g['slug'] != guia['slug']],
                'og_titulo': f"{guia['titulo']} · UniVoz", 'og_descripcion': guia['resumen']}
