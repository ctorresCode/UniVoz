"""Contenido sin autor: nunca debe romper el tablón (antes, borrar una cuenta desde el panel lo dejaba huérfano)."""
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from foro.models import Hilo, Respuesta, Sugerencia
from usuarios.models import UsuarioForo


class ContenidoHuerfanoTest(TestCase):
    def setUp(self):
        cache.clear()
        self.ana = UsuarioForo.objects.create_user('ana', password='x')
        self.bob = UsuarioForo.objects.create_user('bob', password='x')
        self.client.force_login(self.ana)

    def test_borrar_la_cuenta_desde_el_panel_borra_su_contenido(self):
        hilo_bob = Hilo.objects.create(titulo='t', contenido='de bob', autor=self.bob)
        hilo_ana = Hilo.objects.create(titulo='t', contenido='de ana', autor=self.ana)
        Respuesta.objects.create(hilo=hilo_ana, autor=self.bob, contenido='comentario de bob')
        Sugerencia.objects.create(usuario=self.bob, contenido='idea de bob')
        hilo_ana.likes.add(self.bob)
        Hilo.objects.filter(pk=hilo_ana.pk).update(likes_count=1)
        self.bob.delete()  # como el botón «Eliminar» del panel de administración
        self.assertFalse(Hilo.objects.filter(pk=hilo_bob.pk).exists())
        self.assertFalse(Respuesta.objects.filter(autor=None).exists())
        self.assertFalse(Sugerencia.objects.filter(usuario=None).exists())
        self.assertEqual(Hilo.objects.get(pk=hilo_ana.pk).likes_count, 0)  # su like se descontó
        self.assertEqual(self.client.get(reverse('inicio')).status_code, 200)

    def test_un_hilo_sin_autor_no_rompe_nada(self):
        huerfano = Hilo.objects.create(titulo='t', contenido='HUERFANO', autor=self.bob)
        comentario = Respuesta.objects.create(hilo=Hilo.objects.create(titulo='t', contenido='x', autor=self.ana), autor=self.bob, contenido='COMENT-HUERFANO')
        Hilo.objects.filter(pk=huerfano.pk).update(autor=None)       # como los que quedaron de antes
        Respuesta.objects.filter(pk=comentario.pk).update(autor=None)
        r = self.client.get(reverse('inicio'))
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, 'HUERFANO')
        self.assertEqual(self.client.get(reverse('detalle_hilo', args=[huerfano.public_id])).status_code, 404)
        self.assertEqual(self.client.get(reverse('detalle_respuesta', args=[comentario.public_id])).status_code, 404)
        self.assertNotContains(self.client.get(reverse('detalle_hilo', args=[comentario.hilo.public_id])), 'COMENT-HUERFANO')
        self.assertEqual(self.client.get(reverse('obtener_tarjeta_hilo', args=[huerfano.id])).status_code, 404)
