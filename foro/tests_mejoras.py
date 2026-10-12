from django.core.cache import cache
from django.test import Client, TestCase
from django.urls import reverse

from foro.models import Hilo, Notificacion
from usuarios.models import Universidad, UsuarioForo


class BaseMejorasTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.uasd = Universidad.objects.create(nombre='UASD')
        cls.intec = Universidad.objects.create(nombre='INTEC')
        cls.ana = UsuarioForo.objects.create_user('ana', password='x', universidad=cls.uasd)
        cls.bob = UsuarioForo.objects.create_user('bob', password='x', universidad=cls.intec)

    def setUp(self):
        cache.clear()  # bloqueos y cuotas cacheados de otros tests
        self.client.force_login(self.ana)


class FiltroNotificacionesTest(BaseMejorasTest):
    def test_cada_tipo_cae_en_su_filtro(self):
        grupos = {tipo: Notificacion(tipo=tipo).grupo for tipo, _ in Notificacion.TIPO_CHOICES}
        self.assertEqual(grupos, {
            'like_hilo': 'megusta', 'like_respuesta': 'megusta', 'like_sug': 'megusta',
            'comentario': 'respuestas', 'coment_sug': 'respuestas',
            'seguidor': 'seguidores',
        })

    def test_los_botones_del_panel_usan_los_grupos(self):
        html = self.client.get(reverse('inicio')).content.decode()
        for grupo in ('megusta', 'respuestas', 'seguidores'):
            self.assertIn(f'data-filtro="{grupo}"', html)

    def test_cada_notificacion_lleva_su_grupo(self):
        hilo = Hilo.objects.create(titulo='t', contenido='c', autor=self.ana)
        notif = Notificacion.objects.create(destinatario=self.ana, tipo='like_respuesta', hilo=hilo)
        notif.actores.add(self.bob)
        html = self.client.get(reverse('notificaciones'), HTTP_HX_REQUEST='true').content.decode()
        self.assertIn('data-grupo="megusta"', html)


class TablonEnVivoPorUniversidadTest(BaseMejorasTest):
    def test_la_tarjeta_respeta_el_filtro_de_universidad(self):
        hilo = Hilo.objects.create(titulo='t', contenido='c', autor=self.bob, universidad=self.intec)
        url = reverse('obtener_tarjeta_hilo', args=[hilo.id])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.client.get(url, {'uni': self.intec.id}).status_code, 200)
        self.assertEqual(self.client.get(url, {'uni': self.uasd.id}).status_code, 404)


class PerfilPaginadoTest(BaseMejorasTest):
    def setUp(self):
        super().setUp()
        self.hilos = [Hilo.objects.create(titulo='t', contenido=f'hilo numero {i}', autor=self.bob) for i in range(20)]

    def test_primera_tanda_y_contador_real(self):
        respuesta = self.client.get(reverse('perfil_usuario', args=['bob']))
        self.assertEqual(len(respuesta.context['page_obj']), 15)
        self.assertTrue(respuesta.context['has_next'])
        self.assertEqual(respuesta.context['perfil_usuario'].num_hilos, 20)
        self.assertContains(respuesta, f'?antes={self.hilos[5].id}')

    def test_cargar_mas_trae_el_resto(self):
        url = reverse('perfil_usuario', args=['bob'])
        respuesta = self.client.get(url, {'antes': self.hilos[5].id}, HTTP_HX_REQUEST='true')
        self.assertEqual([h.id for h in respuesta.context['page_obj']], [h.id for h in reversed(self.hilos[:5])])
        self.assertFalse(respuesta.context['has_next'])
        self.assertNotContains(respuesta, '<html')

    def test_galeria_paginada_y_respeta_bloqueos(self):
        url = reverse('imagenes_subidas_usuario', args=['bob'])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.ana.bloqueados.add(self.bob)
        cache.clear()
        self.assertEqual(self.client.get(url).status_code, 404)


class PaginaCsrfTest(BaseMejorasTest):
    def test_error_de_seguridad_en_espanol_y_con_el_diseno(self):
        cliente = Client(enforce_csrf_checks=True)
        respuesta = cliente.post(reverse('login'), {'username': 'ana', 'password': 'x'})
        self.assertEqual(respuesta.status_code, 403)
        self.assertContains(respuesta, 'Esta página caducó', status_code=403)
        self.assertContains(respuesta, 'uv-nota', status_code=403)


class TemaOscuroTest(BaseMejorasTest):
    def test_el_tema_se_aplica_antes_de_pintar_y_hay_selector(self):
        html = self.client.get(reverse('inicio')).content.decode()
        self.assertLess(html.index("univoz:tema"), html.index('css/output'))  # sin destello blanco
        for opcion in ('claro', 'oscuro', 'sistema'):
            self.assertIn(f'data-tema-opcion="{opcion}"', html)

    def test_las_paginas_sin_sesion_tambien_tienen_tema(self):
        self.client.logout()
        html = self.client.get(reverse('login')).content.decode()
        self.assertIn('univoz:tema', html)
        self.assertIn('Cambiar entre tema claro y oscuro', html)
