import io
import logging
import os
import re
import shutil

from django.conf import settings
from django.core import mail
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from PIL import Image

from config.utils import get_client_ip
from usuarios.models import Mensaje, Universidad, UsuarioForo


def tearDownModule():
    shutil.rmtree(settings.MEDIA_ROOT, ignore_errors=True)


def imagen_png():
    buffer = io.BytesIO()
    Image.new('RGB', (20, 20), 'blue').save(buffer, 'PNG')
    return SimpleUploadedFile('a.png', buffer.getvalue(), content_type='image/png')


class BaseUsuariosTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.uni = Universidad.objects.create(nombre='UASD')
        cls.ana = UsuarioForo.objects.create_user('ana', password='Xk9!mPq2zL', universidad=cls.uni)
        cls.bob = UsuarioForo.objects.create_user('bob', password='Xk9!mPq2zL', universidad=cls.uni)

    def setUp(self):
        cache.clear()


class EmailTest(BaseUsuariosTest):
    def test_varios_usuarios_sin_email(self):
        """Antes: IntegrityError al crear el segundo usuario sin email ('' duplicado en campo unique)."""
        UsuarioForo.objects.create_user('c1', password='x')
        UsuarioForo.objects.create_user('c2', password='x')
        self.assertEqual(UsuarioForo.objects.filter(email__isnull=True).count(), 4)

    def test_email_se_normaliza(self):
        u = UsuarioForo.objects.create_user('c3', email='  Mi@Correo.COM ', password='x')
        self.assertEqual(u.email, 'mi@correo.com')


class RegistroLoginTest(BaseUsuariosTest):
    def test_registro(self):
        datos = {'username': 'nuevo', 'universidad': self.uni.id, 'password1': 'Xk9!mPq2zL',
                 'password2': 'Xk9!mPq2zL', 'mayor_edad': 'on', 'consentimiento': 'on'}
        self.assertEqual(self.client.post(reverse('registro'), datos).status_code, 302)
        nuevo = UsuarioForo.objects.get(username='nuevo')
        self.assertIsNone(nuevo.email)
        self.assertTrue(nuevo.acepto_terminos_version)

    def test_registro_sin_consentimiento(self):
        datos = {'username': 'nuevo', 'universidad': self.uni.id, 'password1': 'Xk9!mPq2zL', 'password2': 'Xk9!mPq2zL'}
        self.client.post(reverse('registro'), datos)
        self.assertFalse(UsuarioForo.objects.filter(username='nuevo').exists())

    def test_login_por_formulario(self):
        respuesta = self.client.post(reverse('login'), {'username': 'ana', 'password': 'Xk9!mPq2zL'})
        self.assertEqual(respuesta.status_code, 302)

    def test_logout_solo_por_post(self):
        self.client.force_login(self.ana)
        self.assertEqual(self.client.get(reverse('logout')).status_code, 405)
        self.assertEqual(self.client.get(reverse('inicio')).status_code, 200)  # sigue dentro
        self.client.post(reverse('logout'))
        self.assertEqual(self.client.get(reverse('inicio')).status_code, 302)


class IpClienteTest(TestCase):
    def peticion(self, **meta):
        return RequestFactory().get('/', **meta)

    @override_settings(PROXY_COUNT=1, BEHIND_CLOUDFLARE=False)
    def test_ignora_ips_falsas_en_x_forwarded_for(self):
        req = self.peticion(REMOTE_ADDR='10.0.0.1', HTTP_X_FORWARDED_FOR='6.6.6.6, 203.0.113.7')
        self.assertEqual(get_client_ip(req), '203.0.113.7')

    @override_settings(PROXY_COUNT=0, BEHIND_CLOUDFLARE=False)
    def test_sin_proxy_usa_remote_addr(self):
        req = self.peticion(REMOTE_ADDR='203.0.113.7', HTTP_X_FORWARDED_FOR='6.6.6.6')
        self.assertEqual(get_client_ip(req), '203.0.113.7')

    @override_settings(PROXY_COUNT=1, BEHIND_CLOUDFLARE=True)
    def test_cloudflare(self):
        req = self.peticion(REMOTE_ADDR='10.0.0.1', HTTP_CF_CONNECTING_IP='198.51.100.9', HTTP_X_FORWARDED_FOR='6.6.6.6')
        self.assertEqual(get_client_ip(req), '198.51.100.9')

    @override_settings(PROXY_COUNT=1, BEHIND_CLOUDFLARE=False)
    def test_bloqueo_de_login_no_se_evita_con_cabecera_falsa(self):
        real = {'REMOTE_ADDR': '10.0.0.1'}
        for _ in range(8):
            self.client.post(reverse('login'), {'username': 'x', 'password': 'mala'},
                             HTTP_X_FORWARDED_FOR='203.0.113.7', **real)
        UsuarioForo.objects.create_user('x', password='Buena!123x')
        respuesta = self.client.post(reverse('login'), {'username': 'x', 'password': 'Buena!123x'},
                                     HTTP_X_FORWARDED_FOR='1.2.3.4, 203.0.113.7', **real)
        self.assertNotEqual(respuesta.get('Location'), reverse('inicio'))


class PerfilTest(BaseUsuariosTest):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.ana)

    def editar(self, **datos):
        base = {'username': 'ana', 'descripcion': ''}
        base.update(datos)
        return self.client.post(reverse('editar_perfil', args=['ana']), base)

    def test_perfil_y_seguir(self):
        self.assertEqual(self.client.get(reverse('perfil_usuario', args=['bob'])).status_code, 200)
        self.assertEqual(self.client.get(reverse('perfil_usuario', args=['nadie'])).status_code, 404)
        self.client.post(reverse('seguir_usuario', args=['bob']))
        self.assertTrue(self.ana.seguidos.filter(pk=self.bob.pk).exists())
        self.client.post(reverse('seguir_usuario', args=['ana']))
        self.assertFalse(self.ana.seguidos.filter(pk=self.ana.pk).exists())

    def test_descripcion_limitada(self):
        self.editar(descripcion='d' * 501)
        self.ana.refresh_from_db()
        self.assertFalse(self.ana.descripcion)

    def test_cambiar_email_requiere_codigo(self):
        respuesta = self.editar(email='ana@x.com')
        self.assertRedirects(respuesta, reverse('confirmar_email'))
        self.ana.refresh_from_db()
        self.assertIsNone(self.ana.email)
        self.assertEqual(self.ana.email_pendiente, 'ana@x.com')

        codigo = re.search(r'(\d{6})', mail.outbox[-1].body).group(1)
        self.client.post(reverse('confirmar_email'), {'codigo': '000000' if codigo != '000000' else '111111'})
        self.ana.refresh_from_db()
        self.assertIsNone(self.ana.email)

        self.client.post(reverse('confirmar_email'), {'codigo': codigo})
        self.ana.refresh_from_db()
        self.assertEqual(self.ana.email, 'ana@x.com')
        self.assertIsNone(self.ana.email_pendiente)

    def test_email_en_uso(self):
        UsuarioForo.objects.filter(pk=self.bob.pk).update(email='bob@x.com')
        self.assertEqual(self.editar(email='BOB@x.com').status_code, 200)
        self.assertEqual(len(mail.outbox), 0)

    def test_quitar_email_no_necesita_codigo(self):
        UsuarioForo.objects.filter(pk=self.ana.pk).update(email='ana@x.com')
        self.editar(email='')
        self.ana.refresh_from_db()
        self.assertIsNone(self.ana.email)

    def test_avatar(self):
        self.assertEqual(self.client.post(reverse('actualizar_avatar')).status_code, 400)
        self.assertEqual(self.client.post(reverse('actualizar_avatar'), {'avatar': imagen_png()}).status_code, 200)

    def test_avatar_de_3mb_se_acepta(self):
        # Si el navegador no pudo reducirla, una foto de móvil de ~3 MB debe seguir entrando.
        buffer = io.BytesIO()
        Image.frombytes('RGB', (1000, 1000), os.urandom(3_000_000)).save(buffer, 'PNG')
        self.assertGreater(len(buffer.getvalue()), 2 * 1024 * 1024)
        foto = SimpleUploadedFile('grande.png', buffer.getvalue(), content_type='image/png')
        self.assertEqual(self.client.post(reverse('actualizar_avatar'), {'avatar': foto}).status_code, 200)
        self.ana.refresh_from_db()
        self.assertTrue(self.ana.avatar)

    def test_formulario_de_perfil_reduce_fotos_en_el_navegador(self):
        html = self.client.get(reverse('editar_perfil', args=['ana'])).content.decode()
        self.assertIn('name="avatar" id="id_avatar" accept="image/*" data-comprimir="512"', html)
        self.assertIn('name="banner" id="id_banner" accept="image/*" data-comprimir="1600"', html)


class ChatTest(BaseUsuariosTest):
    def setUp(self):
        super().setUp()
        self.eve = UsuarioForo.objects.create_user('eve', password='x')
        self.ana.seguidos.add(self.bob)
        self.bob.seguidos.add(self.ana)
        self.client.force_login(self.ana)

    def test_mensajes_entre_amigos(self):
        url = reverse('chat_usuario', args=['bob'])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.post(url, {'contenido': 'hola'})
        self.client.post(url, {'imagen': [imagen_png()]})
        self.assertEqual(Mensaje.objects.count(), 2)
        self.assertEqual(self.client.post(url, {'contenido': ''}).status_code, 400)

    def test_buscador_de_chats(self):
        respuesta = self.client.get(reverse('bandeja_mensajes'))
        self.assertContains(respuesta, 'id="buscar-chats"')
        self.assertContains(respuesta, 'data-chat-nombre="bob"')
        self.client.force_login(self.eve)  # sin amigos no hay nada que buscar
        self.assertNotContains(self.client.get(reverse('bandeja_mensajes')), 'id="buscar-chats"')

    def test_no_amigos_no_pueden_escribir(self):
        self.client.force_login(self.eve)
        respuesta = self.client.post(reverse('chat_usuario', args=['bob']), {'contenido': 'spam'})
        self.assertEqual(respuesta.status_code, 403)


class ResetPasswordTest(BaseUsuariosTest):
    def test_flujo_completo(self):
        UsuarioForo.objects.filter(pk=self.ana.pk).update(email='ana@x.com')
        url = reverse('recuperar_password')
        self.client.post(url, {'accion': 'enviar_codigo', 'email': 'ANA@x.com'})
        codigo = re.search(r'(\d{6})', mail.outbox[-1].body).group(1)

        self.client.post(url, {'accion': 'verificar_codigo', 'codigo': codigo})
        respuesta = self.client.post(reverse('nueva_password'), {'password1': 'Nuev0!Segura9', 'password2': 'Nuev0!Segura9'})
        self.assertRedirects(respuesta, reverse('inicio'))
        self.ana.refresh_from_db()
        self.assertTrue(self.ana.check_password('Nuev0!Segura9'))

    def test_email_desconocido_no_revela_nada(self):
        respuesta = self.client.post(reverse('recuperar_password'), {'accion': 'enviar_codigo', 'email': 'nadie@x.com'})
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(len(mail.outbox), 0)


class RecuperacionDeCuentaTest(BaseUsuariosTest):
    DATOS_REGISTRO = {'username': 'nuevo', 'password1': 'Xk9!mPq2zL', 'password2': 'Xk9!mPq2zL',
                      'mayor_edad': 'on', 'consentimiento': 'on'}

    def registrar(self):
        datos = dict(self.DATOS_REGISTRO, universidad=self.uni.id)
        return self.client.post(reverse('registro'), datos)

    def codigo_mostrado(self, respuesta):
        m = re.search(r'([A-Z2-9]{4}-[A-Z2-9]{4}-[A-Z2-9]{4}-[A-Z2-9]{4})', respuesta.content.decode())
        assert m, (respuesta.status_code, respuesta.get('Location'), respuesta.content[:200])
        return m.group(1)

    def test_registro_entra_y_muestra_el_codigo_una_vez(self):
        self.assertRedirects(self.registrar(), reverse('codigo_recuperacion'), fetch_redirect_response=False)
        nuevo = UsuarioForo.objects.get(username='nuevo')
        self.assertTrue(nuevo.tiene_codigo_recuperacion)
        pagina = self.client.get(reverse('codigo_recuperacion'))
        codigo = self.codigo_mostrado(pagina)
        self.assertTrue(nuevo.verificar_codigo_recuperacion(codigo))
        # Solo se muestra una vez: recargar ya no lo enseña
        self.assertRedirects(self.client.get(reverse('codigo_recuperacion')), reverse('seguridad'))

    def test_recuperar_cuenta_con_codigo_y_recibir_uno_nuevo(self):
        self.registrar()
        codigo = self.codigo_mostrado(self.client.get(reverse('codigo_recuperacion')))
        self.client.post(reverse('logout'))

        url = reverse('recuperar_con_codigo')
        malo = self.client.post(url, {'username': 'nuevo', 'codigo': 'AAAA-BBBB-CCCC-DDDD'})
        self.assertContains(malo, 'no son correctos')

        # Guiones y mayúsculas no importan
        bien = self.client.post(url, {'username': 'NUEVO', 'codigo': codigo.lower().replace('-', ' ')})
        self.assertRedirects(bien, reverse('nueva_password'), fetch_redirect_response=False)
        respuesta = self.client.post(reverse('nueva_password'), {'password1': 'Otra!Clave2026', 'password2': 'Otra!Clave2026'})
        self.assertRedirects(respuesta, reverse('codigo_recuperacion'), fetch_redirect_response=False)

        nuevo = UsuarioForo.objects.get(username='nuevo')
        self.assertTrue(nuevo.check_password('Otra!Clave2026'))
        codigo_nuevo = self.codigo_mostrado(self.client.get(reverse('codigo_recuperacion')))
        self.assertNotEqual(codigo, codigo_nuevo)
        self.assertFalse(nuevo.verificar_codigo_recuperacion(codigo))  # el viejo ya no sirve
        self.assertTrue(nuevo.verificar_codigo_recuperacion(codigo_nuevo))

    def test_no_revela_si_el_usuario_existe(self):
        r1 = self.client.post(reverse('recuperar_con_codigo'), {'username': 'nadie', 'codigo': 'AAAA-BBBB-CCCC-DDDD'})
        r2 = self.client.post(reverse('recuperar_con_codigo'), {'username': 'ana', 'codigo': 'AAAA-BBBB-CCCC-DDDD'})
        self.assertContains(r1, 'no son correctos')
        self.assertContains(r2, 'no son correctos')

    def test_limite_de_intentos_por_usuario(self):
        self.ana.generar_codigo_recuperacion()
        for _ in range(6):
            r = self.client.post(reverse('recuperar_con_codigo'), {'username': 'ana', 'codigo': 'AAAA-BBBB-CCCC-DDDD'})
        self.assertContains(r, 'Demasiados intentos')

    def test_generar_codigo_desde_seguridad(self):
        self.client.force_login(self.ana)
        self.assertFalse(self.ana.tiene_codigo_recuperacion)
        self.assertRedirects(self.client.post(reverse('codigo_recuperacion')), reverse('codigo_recuperacion'), fetch_redirect_response=False)
        codigo = self.codigo_mostrado(self.client.get(reverse('codigo_recuperacion')))
        self.ana.refresh_from_db()
        self.assertTrue(self.ana.verificar_codigo_recuperacion(codigo))

    def test_aviso_en_el_tablon_si_no_puede_recuperar_la_cuenta(self):
        self.client.force_login(self.ana)
        self.assertContains(self.client.get(reverse('inicio')), 'Protege tu cuenta')
        self.ana.generar_codigo_recuperacion()
        self.assertNotContains(self.client.get(reverse('inicio')), 'Protege tu cuenta')


class CambiarPasswordTest(BaseUsuariosTest):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.ana)

    def test_contrasena_actual_incorrecta(self):
        r = self.client.post(reverse('seguridad'), {'old_password': 'mala', 'new_password1': 'Nueva!Clave2026', 'new_password2': 'Nueva!Clave2026'})
        self.assertEqual(r.status_code, 200)
        self.ana.refresh_from_db()
        self.assertTrue(self.ana.check_password('Xk9!mPq2zL'))

    def test_cambia_y_sigue_con_la_sesion_iniciada(self):
        r = self.client.post(reverse('seguridad'), {'old_password': 'Xk9!mPq2zL', 'new_password1': 'Nueva!Clave2026', 'new_password2': 'Nueva!Clave2026'})
        self.assertRedirects(r, reverse('seguridad'))
        self.ana.refresh_from_db()
        self.assertTrue(self.ana.check_password('Nueva!Clave2026'))
        self.assertEqual(self.client.get(reverse('inicio')).status_code, 200)


class TextosLegalesTest(TestCase):
    def test_contacto_y_promesas_correctas(self):
        for nombre in ('terminos', 'privacidad'):
            html = self.client.get(reverse(nombre)).content.decode()
            self.assertIn(settings.CORREO_CONTACTO, html)
            self.assertNotIn('[cube9486', html)
            self.assertNotIn('bloquear el contacto', html)
            self.assertNotIn('convierten a JPG', html)


class CargarDemoTest(TestCase):
    def test_se_niega_fuera_de_desarrollo(self):
        from django.core.management import call_command
        from django.core.management.base import CommandError
        with self.assertRaises(CommandError):
            call_command('cargar_demo')


class RegistrosTest(TestCase):
    def test_errores_500_salen_por_consola(self):
        # En Heroku lo que sale por consola aparece en los logs (heroku logs).
        logger = logging.getLogger('django.request')
        self.assertEqual(logger.level, logging.ERROR)
        self.assertTrue(any(isinstance(h, logging.StreamHandler) for h in logger.handlers))
        self.assertFalse(logger.propagate)
