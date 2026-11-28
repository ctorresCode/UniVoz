"""Páginas públicas de información (lo que lee Google y la revisión de AdSense) y anuncios solo con contenido."""
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from foro.models import Hilo
from usuarios.models import Universidad, UsuarioForo

SCRIPT = 'pagead2.googlesyndication.com/pagead/js/adsbygoogle.js'
META = '<meta name="google-adsense-account"'
PAGINAS = {
    'acerca': 'Acerca de UniVoz',
    'universidades': 'Universidades en UniVoz',
    'normas': 'Normas de la comunidad',
    'preguntas_frecuentes': 'Preguntas frecuentes',
    'contacto': 'Contacto',
}


class PaginasDeInformacionTest(TestCase):
    def setUp(self):
        cache.clear()
        self.uni = Universidad.objects.create(nombre='UNAPEC')
        self.ana = UsuarioForo.objects.create_user('anaxyz', password='x', universidad=self.uni)
        Hilo.objects.create(autor=self.ana, titulo='t', contenido='SECRETO-DE-ANA', universidad=self.uni)

    def test_se_leen_sin_cuenta_y_con_su_titulo(self):
        for nombre, titulo in PAGINAS.items():
            r = self.client.get(reverse(nombre))
            self.assertEqual(r.status_code, 200, nombre)
            self.assertContains(r, f'<title>{titulo} | UniVoz</title>', html=False)
            self.assertContains(r, 'Únete gratis')                     # invitan a crear cuenta
            for otra in PAGINAS:                                       # y enlazan entre ellas
                self.assertContains(r, f'href="{reverse(otra)}"')
            self.assertNotContains(r, 'noindex')                       # estas sí son para Google

    def test_no_exponen_a_nadie(self):
        for nombre in PAGINAS:
            html = self.client.get(reverse(nombre)).content.decode()
            self.assertNotIn('anaxyz', html, nombre)
            self.assertNotIn('SECRETO-DE-ANA', html, nombre)

    def test_universidades_con_cifras_reales(self):
        html = self.client.get(reverse('universidades')).content.decode()
        self.assertIn('UNAPEC', html)
        Universidad.objects.create(nombre='VACIA-SIN-ESTUDIANTES')
        cache.clear()
        self.assertNotContains(self.client.get(reverse('universidades')), 'VACIA-SIN-ESTUDIANTES')  # sin estudiantes no sale

    def test_estan_en_el_sitemap_y_en_el_pie_de_la_portada(self):
        sitemap = self.client.get('/sitemap.xml').content.decode()
        portada = self.client.get('/').content.decode()
        for nombre in PAGINAS:
            self.assertIn(reverse(nombre), sitemap)
            self.assertIn(f'href="{reverse(nombre)}"', portada)
        self.assertNotIn('/login/', sitemap)                           # entrar no aporta nada a Google

    def test_con_sesion_vuelven_a_univoz(self):
        self.client.force_login(self.ana)
        r = self.client.get(reverse('acerca'))
        self.assertContains(r, 'Volver a UniVoz')
        self.assertNotContains(r, 'Únete gratis')


@override_settings(ADSENSE_ACTIVO=True)
class AnunciosSoloConContenidoTest(TestCase):
    def setUp(self):
        cache.clear()
        self.ana = UsuarioForo.objects.create_user('ana', password='x')

    def test_con_contenido_hay_anuncios(self):
        for url in ['/', reverse('acerca'), reverse('normas'), reverse('preguntas_frecuentes'), reverse('universidades'),
                    reverse('contacto'), reverse('terminos'), reverse('privacidad')]:
            self.assertContains(self.client.get(url), SCRIPT, msg_prefix=url)

    def test_sin_contenido_no_hay_anuncios_pero_si_la_verificacion(self):
        sin_sesion = [reverse('login'), reverse('registro'), reverse('recuperar_password')]
        for url in sin_sesion:
            r = self.client.get(url)
            self.assertNotContains(r, SCRIPT, msg_prefix=url)
            self.assertContains(r, META, msg_prefix=url)               # la cuenta de AdSense sigue verificada
        self.client.force_login(self.ana)
        for nombre in ['seguridad', 'editar_perfil', 'notificaciones', 'eliminar_cuenta', 'bandeja_mensajes']:
            self.assertNotContains(self.client.get(reverse(nombre)), SCRIPT, msg_prefix=nombre)
        self.assertContains(self.client.get(reverse('inicio')), SCRIPT)   # el tablón sí tiene contenido


class ContenidoPropioTest(TestCase):
    """Fichas de universidades y guías (foro/contenido.py): contenido original y público para Google."""

    def setUp(self):
        cache.clear()

    @override_settings(ADSENSE_ACTIVO=True)
    def test_cada_ficha_y_cada_guia_se_lee_sin_cuenta(self):
        from foro.contenido import GUIAS, UNIVERSIDADES
        for u in UNIVERSIDADES:
            r = self.client.get(reverse('universidad', args=[u['slug']]))
            from django.utils.html import escape
            self.assertContains(r, f"<title>{escape(u['sigla'])}: {u['nombre']} | UniVoz</title>", html=False)
            self.assertContains(r, u['web'])
            self.assertContains(r, SCRIPT)
            self.assertNotContains(r, 'noindex')
        for g in GUIAS:
            r = self.client.get(reverse('guia', args=[g['slug']]))
            self.assertContains(r, f"<title>{g['titulo']} | UniVoz</title>", html=False)
            self.assertContains(r, '"@type":"Article"', html=False)
            self.assertGreater(len(r.content.decode()), 9000)  # una guía de verdad, no una página vacía

    def test_lo_que_no_existe_da_404(self):
        for ruta in ('/universidades/no-existe/', '/guias/no-existe/', '/guias/_guia/'):
            self.assertEqual(self.client.get(ruta).status_code, 404, ruta)

    def test_estan_en_el_sitemap_y_enlazadas(self):
        from foro.contenido import GUIAS, UNIVERSIDADES
        sitemap = self.client.get('/sitemap.xml').content.decode()
        lista = self.client.get(reverse('universidades')).content.decode()
        guias = self.client.get(reverse('guias')).content.decode()
        for u in UNIVERSIDADES:
            self.assertIn(f"/universidades/{u['slug']}/", sitemap)
            self.assertIn(f"href=\"/universidades/{u['slug']}/\"", lista)
        for g in GUIAS:
            self.assertIn(f"/guias/{g['slug']}/", sitemap)
            self.assertIn(f"href=\"/guias/{g['slug']}/\"", guias)
        self.assertIn('href="/guias/"', self.client.get('/').content.decode())

    def test_la_ficha_usa_las_cifras_de_univoz_cuando_ya_se_ven_bien(self):
        from foro.portada import MINIMO_CIFRA
        uni = Universidad.objects.create(nombre='INTEC')
        for i in range(MINIMO_CIFRA):
            UsuarioForo.objects.create_user(f'est{i}', password='x', universidad=uni)
        cache.clear()
        self.assertContains(self.client.get(reverse('universidad', args=['intec'])), f'{MINIMO_CIFRA} estudiantes')
