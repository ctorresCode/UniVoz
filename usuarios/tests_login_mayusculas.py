"""Iniciar sesión sin importar mayúsculas en el usuario (usuarios/forms.py LoginForm, config/utils.py axes_username)."""
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from usuarios.models import UsuarioForo

CLAVE = 'Buena!123x'


@override_settings(PROXY_COUNT=0, BEHIND_CLOUDFLARE=False)
class LoginSinMayusculasTest(TestCase):
    def setUp(self):
        cache.clear()
        self.ruddy = UsuarioForo.objects.create_user('RuddyDLCP', password=CLAVE)

    def entrar(self, usuario, clave=CLAVE):
        return self.client.post(reverse('login'), {'username': usuario, 'password': clave}, REMOTE_ADDR='10.0.0.9')

    def test_entra_escriba_como_escriba_el_usuario(self):
        for escrito in ('ruddydlcp', 'RUDDYDLCP', 'Ruddydlcp', 'RuddyDLCP', '  ruddydlcp  '):
            self.client.logout()
            r = self.entrar(escrito)
            self.assertEqual(r.status_code, 302, escrito)
            self.assertEqual(int(self.client.session['_auth_user_id']), self.ruddy.pk, escrito)

    def test_la_contrasena_si_distingue_mayusculas(self):
        r = self.entrar('ruddydlcp', CLAVE.upper())
        self.assertEqual(r.status_code, 200)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_usuario_que_no_existe_sigue_fallando(self):
        r = self.entrar('nadie')
        self.assertEqual(r.status_code, 200)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_el_bloqueo_cuenta_las_mayusculas_como_el_mismo_usuario(self):
        # 8 intentos fallidos repartidos entre “ruddydlcp”, “RUDDYDLCP”...: bloquean igual
        for i in range(8):
            self.entrar(['ruddydlcp', 'RUDDYDLCP', 'RuddyDLCP', 'rUdDyDlCp'][i % 4], 'mala')
        r = self.entrar('RuddyDLCP')  # con la contraseña buena, pero ya está bloqueado
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertIn('locked', r.get('Location', ''))
