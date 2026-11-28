from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from foro.models import Notificacion
from usuarios.bloqueos import bloquear
from usuarios.models import UsuarioForo


class ListasDeSeguidoresTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        crear = lambda n: UsuarioForo.objects.create_user(n, password='x')
        cls.yo = crear('yo')
        cls.ana, cls.bob, cls.caro, cls.malo, cls.fuera = crear('ana'), crear('bob'), crear('caro'), crear('malo'), crear('fuera')
        for p in (cls.ana, cls.bob, cls.caro, cls.malo, cls.fuera):  # en este orden: caro es más reciente que ana
            p.seguidos.add(cls.yo)
        cls.yo.seguidos.add(cls.bob)

    def setUp(self):
        cache.clear()
        self.client.force_login(self.yo)

    def nombres(self, respuesta):
        return [p.username for p in respuesta.context['personas']]

    def test_mis_seguidores_mas_recientes_primero(self):
        bloquear(self.yo, self.malo)  # bloqueo: no aparece
        UsuarioForo.objects.filter(pk=self.fuera.pk).update(is_active=False)  # suspendida: tampoco
        r = self.client.get(reverse('seguidores', args=['yo']))
        self.assertEqual(self.nombres(r), ['caro', 'bob', 'ana'])
        self.assertEqual(r.context['num_seguidores'], 3)  # malo dejó de seguir al bloquear; fuera está suspendida
        self.assertContains(r, 'Te sigue')
        self.assertContains(r, 'Seguir también')   # ana y caro me siguen y yo a ellas no
        self.assertContains(r, 'Siguiendo')        # a bob ya lo sigo

    def test_a_quien_sigue(self):
        r = self.client.get(reverse('siguiendo', args=['ana']))
        self.assertEqual(self.nombres(r), ['yo'])
        self.assertNotContains(r, 'hx-post="/perfil/yo/seguir/"')  # sin botón para seguirme a mí mismo

    def test_nuevo_en_quienes_vienen_de_la_notificacion(self):
        notif = Notificacion.objects.get(destinatario=self.yo, tipo=Notificacion.TIPO_SEGUIDOR)
        self.assertEqual(set(notif.actores.values_list('username', flat=True)), {'ana', 'bob', 'caro', 'malo', 'fuera'})
        personas = {p.username: p for p in self.client.get(reverse('seguidores', args=['yo'])).context['personas']}
        self.assertTrue(personas['caro'].es_nuevo)
        # en la lista de otra persona no se marca nada como “nuevo”
        self.assertFalse(any(p.es_nuevo for p in self.client.get(reverse('seguidores', args=['bob'])).context['personas']))

    def test_seguir_desde_la_lista_sin_recargar(self):
        r = self.client.post(reverse('seguir_usuario', args=['ana']), HTTP_HX_REQUEST='true')
        self.assertTrue(self.yo.seguidos.filter(pk=self.ana.pk).exists())
        self.assertContains(r, 'Siguiendo')
        self.assertNotContains(r, '<html')  # solo el botón
        r = self.client.post(reverse('seguir_usuario', args=['ana']), HTTP_HX_REQUEST='true')
        self.assertFalse(self.yo.seguidos.filter(pk=self.ana.pk).exists())
        self.assertContains(r, 'Seguir también')
        # sin htmx (el botón del carnet) sigue redirigiendo como siempre
        self.assertRedirects(self.client.post(reverse('seguir_usuario', args=['ana'])), reverse('perfil_usuario', args=['ana']))

    def test_ver_mas(self):
        from usuarios.views import PERSONAS_POR_PAGINA
        extra = [UsuarioForo.objects.create_user(f'u{i:02d}', password='x') for i in range(PERSONAS_POR_PAGINA)]
        for u in extra:
            u.seguidos.add(self.yo)
        r = self.client.get(reverse('seguidores', args=['yo']))
        self.assertEqual(len(r.context['personas']), PERSONAS_POR_PAGINA)
        self.assertTrue(r.context['hay_mas'])
        resto = self.client.get(reverse('seguidores', args=['yo']), {'antes': r.context['cursor']}, HTTP_HX_REQUEST='true')
        vistos = self.nombres(r) + self.nombres(resto)
        self.assertEqual(len(vistos), len(set(vistos)))
        self.assertEqual(len(vistos), PERSONAS_POR_PAGINA + 5)

    def test_quien_me_bloqueo_no_existe(self):
        bloquear(self.ana, self.yo)
        self.assertEqual(self.client.get(reverse('seguidores', args=['ana'])).status_code, 404)
        self.assertEqual(self.client.get(reverse('siguiendo', args=['ana'])).status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.get(reverse('seguidores', args=['yo'])).status_code, 302)

    def test_el_carnet_enlaza_las_listas(self):
        r = self.client.get(reverse('perfil_usuario', args=['yo']))
        self.assertContains(r, reverse('seguidores', args=['yo']))
        self.assertContains(r, reverse('siguiendo', args=['yo']))

    def test_notificacion_agrupada_lleva_a_tus_seguidores(self):
        notif = Notificacion.objects.get(destinatario=self.yo, tipo=Notificacion.TIPO_SEGUIDOR)
        self.assertEqual(notif.url(), reverse('seguidores', args=['yo']))
        sola = Notificacion.objects.get(destinatario=self.bob, tipo=Notificacion.TIPO_SEGUIDOR)  # solo “yo” lo sigue
        self.assertEqual(sola.url(), reverse('perfil_usuario', args=['yo']))
        self.assertContains(self.client.get(reverse('notificaciones')), reverse('seguidores', args=['yo']))
