"""La sesión dura 90 días desde el último uso y se renueva como mucho una vez al día (usuarios/sesiones.py)."""
from datetime import date
from unittest import mock

from django.conf import settings
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from usuarios.models import UsuarioForo

CLAVE = 'Buena!123x'
NOVENTA_DIAS = 90 * 24 * 3600


@override_settings(PROXY_COUNT=0, BEHIND_CLOUDFLARE=False)
class RenovarSesionTest(TestCase):
    def setUp(self):
        cache.clear()
        UsuarioForo.objects.create_user('ana', password=CLAVE)
        r = self.client.post(reverse('login'), {'username': 'ana', 'password': CLAVE}, REMOTE_ADDR='10.0.0.9')
        self.assertEqual(r.status_code, 302)

    def visitar(self):
        return self.client.get(reverse('inicio'))

    def test_dura_90_dias(self):
        self.assertEqual(settings.SESSION_COOKIE_AGE, NOVENTA_DIAS)
        r = self.visitar()
        self.assertEqual(r.cookies[settings.SESSION_COOKIE_NAME]['max-age'], NOVENTA_DIAS)

    def test_se_renueva_una_sola_vez_al_dia(self):
        hoy, manana = date(2026, 11, 12), date(2026, 11, 13)
        with mock.patch('usuarios.sesiones.timezone.localdate', return_value=hoy):
            self.visitar()
            otra = self.visitar()  # mismo día: no se vuelve a guardar ni a mandar la cookie
        self.assertNotIn(settings.SESSION_COOKIE_NAME, otra.cookies)
        with mock.patch('usuarios.sesiones.timezone.localdate', return_value=manana):
            r = self.visitar()  # otro día: 90 días más desde hoy
        self.assertEqual(r.cookies[settings.SESSION_COOKIE_NAME]['max-age'], NOVENTA_DIAS)
        self.assertEqual(self.client.session['renovada'], manana.isoformat())
        self.assertIn('_auth_user_id', self.client.session)

    def test_sin_iniciar_sesion_no_crea_sesion(self):
        self.client.logout()
        r = self.visitar()
        self.assertNotIn(settings.SESSION_COOKIE_NAME, r.cookies)
