"""Buscador de universidades del tablón (usuarios/universidades.py + static/js/carrusel.js)."""
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from usuarios.models import Universidad, UsuarioForo
from usuarios.universidades import buscar


class BuscarUniversidadTest(TestCase):
    def setUp(self):
        cache.clear()
        for nombre in ('UASD', 'INTEC', 'UNIBE', 'ISFODOSU', 'O&M'):
            Universidad.objects.create(nombre=nombre)
        self.client.force_login(UsuarioForo.objects.create_user('ana', password='x'))

    def u(self, texto):
        uni = buscar(texto, Universidad.objects.order_by('nombre'))
        return uni.nombre if uni else None

    def test_por_sigla_o_nombre_sin_tildes(self):
        self.assertEqual(self.u('intec'), 'INTEC')
        self.assertEqual(self.u('  Int '), 'INTEC')
        self.assertEqual(self.u('autonoma'), 'UASD')            # «Autónoma de Santo Domingo»
        self.assertEqual(self.u('TECNOLÓGICO'), 'INTEC')
        self.assertEqual(self.u('salome urena'), 'ISFODOSU')
        self.assertEqual(self.u('o&m'), 'O&M')
        self.assertEqual(self.u('u'), 'UASD')                   # la sigla que empieza así, no «ISFODOSU»
        self.assertIsNone(self.u('harvard'))
        self.assertIsNone(self.u(''))

    def test_enter_sin_javascript_lleva_al_tablon_de_esa_universidad(self):
        intec = Universidad.objects.get(nombre='INTEC')
        r = self.client.get(reverse('inicio'), {'universidad': 'tecnologico'})
        self.assertRedirects(r, f'/?uni={intec.id}', fetch_redirect_response=False)
        r = self.client.get(reverse('inicio'), {'universidad': 'intec', 'q': 'cálculo'})
        self.assertRedirects(r, f'/?uni={intec.id}&q=c%C3%A1lculo', fetch_redirect_response=False)
        r = self.client.get(reverse('inicio'), {'universidad': 'harvard'}, follow=True)
        self.assertContains(r, 'No encontramos esa universidad')

    def test_el_tablon_tiene_el_buscador_y_las_pastillas_con_su_nombre(self):
        html = self.client.get(reverse('inicio')).content.decode()
        self.assertIn('data-buscar-uni', html)
        self.assertIn('data-buscar="uasd universidad autonoma de santo domingo"', html)
