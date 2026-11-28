"""Explorar: mini carnets con el estilo de cada quien, filtro por universidad y seguir desde el carnet."""
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from usuarios.models import Universidad, UsuarioForo


class ExplorarTest(TestCase):
    def setUp(self):
        cache.clear()
        self.unapec = Universidad.objects.create(nombre='UNAPEC')
        self.intec = Universidad.objects.create(nombre='INTEC')
        self.yo = UsuarioForo.objects.create_user('yo', password='Buena!123x', universidad=self.unapec)
        self.ana = UsuarioForo.objects.create_user('ana', password='Buena!123x', universidad=self.unapec,
                                                   carnet_arriba='coral', carnet_patron='ondas')
        self.andres = UsuarioForo.objects.create_user('andres', password='Buena!123x', universidad=self.intec)
        self.client.force_login(self.yo)

    def test_buscar_muestra_mini_carnets_con_su_estilo(self):
        html = self.client.get(reverse('explorar'), {'q_usuarios': 'an'}).content.decode()
        self.assertIn('uv-arriba-coral', html)          # la franja que eligió ana
        self.assertIn('uv-pat-ondas', html)
        self.assertIn('+ Seguir', html)
        self.assertIn('andres', html)
        self.assertNotIn('Carnet de yo"', html)          # no sale uno mismo

    def test_filtro_por_universidad_sin_escribir(self):
        html = self.client.get(reverse('explorar'), {'uni': self.intec.pk}).content.decode()
        self.assertIn('Estudiantes de INTEC', html)
        self.assertIn('andres', html)
        self.assertNotIn('@ana', html)

    def test_buscar_dentro_de_una_universidad(self):
        html = self.client.get(reverse('explorar'), {'q_usuarios': 'an', 'uni': self.unapec.pk}).content.decode()
        self.assertIn('@ana', html)
        self.assertNotIn('@andres', html)

    def test_te_sigue_y_amigos(self):
        self.ana.seguidos.add(self.yo)
        html = self.client.get(reverse('explorar'), {'q_usuarios': 'ana'}).content.decode()
        self.assertIn('Te sigue', html)
        self.assertIn('Seguir también', html)
        r = self.client.post(reverse('seguir_usuario', args=['ana']), {'vista': 'explorar'}, HTTP_HX_REQUEST='true')
        self.assertContains(r, 'Amigos')
        self.assertContains(r, 'Siguiendo')
        self.assertTrue(self.yo.seguidos.filter(pk=self.ana.pk).exists())

    def test_bloqueados_no_salen(self):
        self.yo.bloqueados.add(self.ana)
        html = self.client.get(reverse('explorar'), {'q_usuarios': 'ana'}).content.decode()
        self.assertNotIn('@ana', html)

    def test_buscador_del_lateral_sigue_compacto(self):
        r = self.client.get(reverse('explorar'), {'q_usuarios': 'an'}, HTTP_HX_REQUEST='true', HTTP_HX_TARGET='resultados-sidebar')
        html = r.content.decode()
        self.assertNotIn('<article', html)
        self.assertIn('andres', html)
