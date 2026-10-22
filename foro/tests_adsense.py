"""Google AdSense: solo en producción, nunca en el chat, con ads.txt y la política de seguridad ajustada."""
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from usuarios.models import UsuarioForo

SCRIPT = 'pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=ca-pub-5060329698818431'


class AdSenseTest(TestCase):
    def setUp(self):
        cache.clear()
        self.ana = UsuarioForo.objects.create_user('ana', password='x')
        self.bob = UsuarioForo.objects.create_user('bob', password='x')

    def test_en_local_y_en_tests_no_se_carga(self):
        self.assertNotContains(self.client.get('/'), 'googlesyndication')
        self.assertNotIn('googlesyndication', self.client.get('/').headers['Content-Security-Policy'])

    @override_settings(ADSENSE_ACTIVO=True)
    def test_en_produccion_en_la_portada_y_el_tablon_pero_no_en_el_chat(self):
        portada = self.client.get('/')                       # sin sesión: la portada (la que revisa Google)
        self.assertContains(portada, SCRIPT)
        self.assertContains(portada, '<meta name="google-adsense-account" content="ca-pub-5060329698818431">')
        self.assertIn('https://pagead2.googlesyndication.com', portada.headers['Content-Security-Policy'])
        self.client.force_login(self.ana)
        self.assertContains(self.client.get(reverse('inicio')), SCRIPT)
        self.assertNotContains(self.client.get(reverse('bandeja_mensajes')), 'googlesyndication')
        self.assertNotContains(self.client.get(reverse('chat_usuario', args=['bob'])), 'googlesyndication')

    def test_ads_txt(self):
        r = self.client.get('/ads.txt')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.content.decode(), 'google.com, pub-5060329698818431, DIRECT, f08c47fec0942fa0\n')

    def test_la_privacidad_explica_los_anuncios(self):
        self.assertContains(self.client.get(reverse('privacidad')), 'UniVoz usa Google AdSense para mostrar anuncios')
