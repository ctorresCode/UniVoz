"""Estilo del carnet: colores y dibujitos del carnet y de la página de perfil (usuarios/estilo_carnet.py)."""
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from usuarios import estilo_carnet
from usuarios.models import UsuarioForo


class EstiloCarnetTest(TestCase):
    def setUp(self):
        cache.clear()
        self.ana = UsuarioForo.objects.create_user('ana', password='Buena!123x')
        self.bob = UsuarioForo.objects.create_user('bob', password='Buena!123x')

    def test_sin_elegir_queda_como_siempre(self):
        c = estilo_carnet.clases(self.ana)
        self.assertEqual((c['arriba'], c['patron'], c['cuerpo'], c['pagina']), ('', 'uv-pat uv-pat-puntos', 'uv-cuerpo-blanco', ''))
        self.assertEqual(c['numeros'], estilo_carnet.NUMEROS_NORMALES)

    def test_guardar_y_verlo_en_el_carnet(self):
        self.client.force_login(self.ana)
        r = self.client.post(reverse('estilo_carnet'), {'arriba': 'coral', 'patron': 'ondas', 'cuerpo': 'crema',
                                                         'fondo': 'menta', 'fondo_patron': 'rayas', 'juego': '1'})
        self.assertRedirects(r, reverse('perfil_usuario', args=['ana']))
        self.ana.refresh_from_db()
        self.assertEqual((self.ana.carnet_arriba, self.ana.carnet_patron, self.ana.carnet_cuerpo, self.ana.carnet_fondo,
                          self.ana.carnet_fondo_patron, self.ana.carnet_numeros_juego), ('coral', 'ondas', 'crema', 'menta', 'rayas', True))
        self.client.force_login(self.bob)  # lo ve cualquiera que entre a su carnet
        html = self.client.get(reverse('perfil_usuario', args=['ana'])).content.decode()
        for clase in ('uv-arriba-coral', 'uv-pat-ondas uv-pat-claro', 'uv-cuerpo-crema', 'uv-num-coral', 'uv-pag-menta uv-pagpat-rayas', 'uv-marca-clara'):
            self.assertIn(clase, html)

    def test_valores_inventados_se_ignoran(self):
        self.client.force_login(self.ana)
        self.client.post(reverse('estilo_carnet'), {'arriba': '<script>', 'patron': 'x', 'cuerpo': 'negro', 'fondo': 'url(http://malo)'})
        self.ana.refresh_from_db()
        self.assertEqual((self.ana.carnet_arriba, self.ana.carnet_patron, self.ana.carnet_cuerpo, self.ana.carnet_fondo), ('uni', 'puntos', 'blanco', 'papel'))

    def test_a_juego_con_la_universidad(self):
        from usuarios.models import Universidad
        self.ana.universidad = Universidad.objects.create(nombre='UNAPEC')
        self.ana.carnet_numeros_juego = True
        self.ana.save()
        from foro.templatetags.univoz import uni_color
        self.assertEqual(estilo_carnet.clases(self.ana)['numeros'], [uni_color(self.ana.universidad)] * 3)

    def test_solo_con_sesion_y_por_post(self):
        self.assertEqual(self.client.post(reverse('estilo_carnet'), {'arriba': 'azul'}).status_code, 302)
        self.ana.refresh_from_db()
        self.assertEqual(self.ana.carnet_arriba, 'uni')
        self.client.force_login(self.ana)
        self.assertEqual(self.client.get(reverse('estilo_carnet')).status_code, 405)

    def test_editar_carnet_trae_la_seccion(self):
        self.client.force_login(self.ana)
        r = self.client.get(reverse('editar_perfil'))
        self.assertContains(r, 'Estilo del carnet')
        self.assertContains(r, 'name="fondo_patron"')
        self.assertContains(r, 'estilo-carnet.js')
