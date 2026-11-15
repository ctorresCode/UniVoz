"""Reverso del carnet: QR a su enlace de invitación (usuarios/carnet_qr.py, static/js/carnet.js)."""
from django.test import TestCase
from django.urls import reverse

from usuarios.carnet_qr import qr_del_carnet
from usuarios.models import UsuarioForo


class CarnetQRTest(TestCase):
    def setUp(self):
        self.ana = UsuarioForo.objects.create_user('ana', password='Buena!123x')
        self.bob = UsuarioForo.objects.create_user('bob', password='Buena!123x')

    def test_el_qr_lleva_al_enlace_de_invitacion(self):
        from django.test import RequestFactory
        datos = qr_del_carnet(RequestFactory().get('/'), self.ana)
        self.assertEqual(datos['url'], 'http://testserver' + reverse('invitacion', args=['ana']))
        n = len(datos['filas'])
        self.assertTrue(all(len(f) == n and set(f) <= {'0', '1'} for f in datos['filas']))
        self.assertIn('<svg', datos['svg'])

    def test_el_carnet_trae_el_reverso_con_su_qr(self):
        self.client.force_login(self.ana)
        r = self.client.get(reverse('perfil_usuario', args=['bob']))
        self.assertContains(r, 'uv-carnet-reverso')
        self.assertContains(r, 'data-voltear-carnet')
        self.assertContains(r, '/i/bob/')            # el QR del carnet de bob lleva a la invitación de bob
        self.assertContains(r, 'Escanéalo con la cámara para seguir a bob')
        propio = self.client.get(reverse('perfil_usuario', args=['ana']))
        self.assertContains(propio, 'Tu carnet para que te encuentren')

    def test_quien_ya_tiene_cuenta_va_al_carnet(self):
        self.client.force_login(self.bob)
        self.assertRedirects(self.client.get(reverse('invitacion', args=['ana'])), reverse('perfil_usuario', args=['ana']))
