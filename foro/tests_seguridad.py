"""
Pruebas de seguridad: un usuario intenta acceder, cambiar o borrar cosas de otro (IDOR), subir
archivos maliciosos, saltarse la protección CSRF, redirigir a webs externas o darse permisos.
Si alguna falla, GitHub no publica el cambio (ver .github/workflows/desplegar.yml).
"""
import io
import json

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.urls import reverse
from PIL import Image

from foro.models import Hilo, Respuesta
from usuarios.models import Mensaje, SuscripcionPush, Universidad, UsuarioForo

AJAX = {'HTTP_X_REQUESTED_WITH': 'XMLHttpRequest'}


def png():
    b = io.BytesIO()
    Image.new('RGB', (10, 10), 'red').save(b, 'PNG')
    return b.getvalue()


class BaseSeguridad(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.uni = Universidad.objects.create(nombre='UASD')
        cls.victima = UsuarioForo.objects.create_user('victima', password='Clave-Segura-123', universidad=cls.uni)
        cls.atacante = UsuarioForo.objects.create_user('atacante', password='Clave-Segura-123', universidad=cls.uni)
        cls.otro = UsuarioForo.objects.create_user('otro', password='Clave-Segura-123')

    def setUp(self):
        cache.clear()
        self.client.force_login(self.atacante)


class AccesoAjenoTest(BaseSeguridad):
    """El atacante intenta tocar contenido de la víctima."""

    def setUp(self):
        super().setUp()
        self.hilo = Hilo.objects.create(titulo='t', contenido='hilo de la victima', autor=self.victima)
        self.comentario = Respuesta.objects.create(hilo=self.hilo, autor=self.victima, contenido='comentario')

    def test_no_puede_editar_ni_borrar_hilo_ajeno(self):
        url_editar = reverse('editar_hilo', args=[self.hilo.public_id])
        self.assertEqual(self.client.get(url_editar).status_code, 404)
        self.client.post(url_editar, {'contenido': 'hackeado'})
        self.client.post(reverse('eliminar_hilo', args=[self.hilo.public_id]))
        self.hilo.refresh_from_db()
        self.assertEqual(self.hilo.contenido, 'hilo de la victima')

    def test_no_puede_borrar_comentario_ajeno(self):
        self.client.post(reverse('eliminar_respuesta', args=[self.comentario.public_id]), **AJAX)
        self.assertTrue(Respuesta.objects.filter(pk=self.comentario.pk).exists())

    def test_editar_perfil_de_otro_solo_edita_el_propio(self):
        # La URL ya no lleva usuario; la antigua con el nombre de otro solo redirige (un POST ahí no guarda nada).
        r = self.client.post('/editar-perfil/victima/', {'username': 'victima_hackeada', 'descripcion': 'x'})
        self.assertRedirects(r, reverse('editar_perfil'), status_code=301, fetch_redirect_response=False)
        self.victima.refresh_from_db()
        self.atacante.refresh_from_db()
        self.assertEqual((self.victima.username, self.atacante.username), ('victima', 'atacante'))
        self.assertEqual(reverse('editar_perfil'), '/editar-perfil/')

    def test_no_se_puede_dar_permisos_de_admin(self):
        self.client.post(reverse('editar_perfil'),
                         {'username': 'atacante', 'descripcion': '', 'is_staff': 'on', 'is_superuser': 'on', 'rol': 'admin'})
        self.atacante.refresh_from_db()
        self.assertFalse(self.atacante.is_staff or self.atacante.is_superuser)
        self.assertEqual(self.atacante.rol, 'estudiante')

    def test_no_lee_ni_reporta_mensajes_ajenos(self):
        privado = Mensaje.objects.create(remitente=self.victima, destinatario=self.otro, contenido='muy privado')
        self.assertNotContains(self.client.get(reverse('chat_usuario', args=['otro'])), 'muy privado')
        self.assertNotContains(self.client.get(reverse('chat_usuario', args=['victima'])), 'muy privado')
        self.assertEqual(self.client.post(reverse('reportar_mensaje', args=[privado.id]), **AJAX).status_code, 404)

    def test_no_escribe_a_quien_no_lo_sigue_de_vuelta(self):
        r = self.client.post(reverse('chat_usuario', args=['victima']), {'contenido': 'spam'}, **AJAX)
        self.assertEqual(r.status_code, 403)
        self.assertFalse(Mensaje.objects.filter(contenido='spam').exists())

    def test_no_responde_citando_mensajes_de_otra_conversacion(self):
        for a, b in ((self.atacante, self.victima), (self.victima, self.atacante)):
            a.seguidos.add(b)
        ajeno = Mensaje.objects.create(remitente=self.otro, destinatario=self.victima, contenido='de otra charla')
        self.client.post(reverse('chat_usuario', args=['victima']),
                         {'contenido': 'hola', 'mensaje_respondido_id': ajeno.id}, **AJAX)
        self.assertIsNone(Mensaje.objects.get(contenido='hola').mensaje_respondido)

    def test_no_borra_suscripciones_push_ajenas(self):
        SuscripcionPush.objects.create(usuario=self.victima, endpoint='https://push.example/v', p256dh='k', auth='a')
        self.client.post('/push/desuscribir/', json.dumps({'endpoint': 'https://push.example/v'}),
                         content_type='application/json')
        self.assertTrue(SuscripcionPush.objects.filter(usuario=self.victima).exists())

    def test_hilo_oculto_no_se_ve_por_ninguna_via(self):
        Hilo.objects.filter(pk=self.hilo.pk).update(activo=False)
        self.assertEqual(self.client.get(reverse('detalle_hilo', args=[self.hilo.public_id])).status_code, 404)
        self.assertEqual(self.client.get(reverse('obtener_tarjeta_hilo', args=[self.hilo.id])).status_code, 404)
        self.assertEqual(self.client.get(reverse('detalle_respuesta', args=[self.comentario.public_id])).status_code, 404)


class ArchivosMaliciososTest(BaseSeguridad):
    def subir(self, nombre, contenido, tipo):
        return self.client.post(reverse('actualizar_avatar'),
                                {'avatar': SimpleUploadedFile(nombre, contenido, content_type=tipo)})

    def test_rechaza_lo_que_no_es_imagen(self):
        for nombre, contenido, tipo in (
            ('x.svg', b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>', 'image/svg+xml'),
            ('x.html', b'<script>alert(1)</script>', 'text/html'),
            ('x.png', b'<?php system($_GET["c"]); ?>', 'image/png'),  # disfrazado de PNG
            ('x.png', b'MZ\x90\x00' + b'\x00' * 100, 'image/png'),    # ejecutable disfrazado
        ):
            self.assertEqual(self.subir(nombre, contenido, tipo).status_code, 400, nombre)
        self.atacante.refresh_from_db()
        self.assertFalse(self.atacante.avatar)

    def test_imagen_con_codigo_pegado_se_reescribe_limpia(self):
        # Polyglot: PNG válido + script al final. Se re-codifica, así que el script desaparece.
        self.assertEqual(self.subir('p.png', png() + b'<script>alert(1)</script>', 'image/png').status_code, 200)
        self.atacante.refresh_from_db()
        with self.atacante.avatar.open('rb') as f:
            self.assertNotIn(b'<script>', f.read())
        self.assertFalse(self.atacante.avatar.name.endswith(('.png.html', '.svg', '.html')))


class CsrfYRedireccionesTest(BaseSeguridad):
    def test_acciones_sin_token_csrf_se_rechazan(self):
        hilo = Hilo.objects.create(titulo='t', contenido='c', autor=self.victima)
        sin_csrf = Client(enforce_csrf_checks=True)
        sin_csrf.force_login(self.atacante)
        for url in (reverse('boton_like', args=[hilo.id]), reverse('seguir_usuario', args=['victima']),
                    reverse('logout'), reverse('bloquear_usuario', args=['victima'])):
            self.assertEqual(sin_csrf.post(url).status_code, 403, url)
        self.assertFalse(hilo.likes.exists())

    def test_logout_no_funciona_por_get(self):
        self.assertEqual(self.client.get(reverse('logout')).status_code, 405)

    def test_login_no_redirige_a_webs_externas(self):
        self.client.logout()
        for destino in ('https://malicioso.com', '//malicioso.com', '/\\malicioso.com'):
            r = self.client.post(reverse('login') + '?next=' + destino,
                                 {'username': 'atacante', 'password': 'Clave-Segura-123'})
            self.assertNotIn('malicioso', r.get('Location', ''), destino)

    def test_referer_externo_no_se_usa_para_redirigir(self):
        hilo = Hilo.objects.create(titulo='t', contenido='c', autor=self.victima)
        r = self.client.post(reverse('boton_like', args=[hilo.id]), HTTP_REFERER='https://malicioso.com/x')
        self.assertNotIn('malicioso', r.get('Location', ''))


class ContrasenasYCuentasTest(BaseSeguridad):
    def test_registro_rechaza_contrasenas_debiles(self):
        self.client.logout()
        for debil in ('12345678', 'password', 'univoz'):
            self.client.post(reverse('registro'), {
                'username': 'nuevo', 'universidad': self.uni.id, 'password1': debil, 'password2': debil,
                'mayor_edad': 'on', 'consentimiento': 'on'})
        self.assertFalse(UsuarioForo.objects.filter(username='nuevo').exists())

    def test_contrasenas_guardadas_con_hash(self):
        self.assertNotIn('Clave-Segura-123', self.victima.password)
        self.assertTrue(self.victima.password.startswith(('pbkdf2_', 'argon2', 'bcrypt', 'md5')))

    def test_cuenta_suspendida_no_puede_entrar(self):
        UsuarioForo.objects.filter(pk=self.victima.pk).update(is_active=False)
        c = Client()
        c.post(reverse('login'), {'username': 'victima', 'password': 'Clave-Segura-123'})
        self.assertNotIn('_auth_user_id', c.session)
        self.assertTemplateUsed(c.get(reverse('inicio')), 'foro/bienvenida.html')  # portada pública, no el tablón

    def test_recuperacion_no_revela_si_el_usuario_existe(self):
        self.client.logout()
        r1 = self.client.post(reverse('recuperar_con_codigo'), {'username': 'victima', 'codigo': 'AAAA-BBBB-CCCC-DDDD'})
        r2 = self.client.post(reverse('recuperar_con_codigo'), {'username': 'no_existe', 'codigo': 'AAAA-BBBB-CCCC-DDDD'})
        self.assertEqual(r1.status_code, r2.status_code)
        self.assertContains(r1, 'El usuario o el código no son correctos.')
        self.assertContains(r2, 'El usuario o el código no son correctos.')

    def test_html_en_nombres_y_textos_se_escapa(self):
        Hilo.objects.create(titulo='t', contenido='<img src=x onerror=alert(1)>', autor=self.victima)
        html = self.client.get(reverse('inicio')).content.decode()
        self.assertNotIn('<img src=x onerror=alert(1)>', html)
        self.assertIn('&lt;img src=x onerror=alert(1)&gt;', html)


class CabecerasYLimitesTest(BaseSeguridad):
    def test_politica_de_contenido_y_permisos(self):
        r = self.client.get(reverse('inicio'))
        csp = r['Content-Security-Policy']
        # frame-ancestors 'self': solo UniVoz se mete a sí misma en un marco (llamadas), ninguna otra web
        for regla in ("default-src 'self'", "frame-ancestors 'self'", "form-action 'self'", "object-src 'none'"):
            self.assertIn(regla, csp)
        self.assertIn('camera=()', r['Permissions-Policy'])
        self.assertEqual(r['X-Frame-Options'], 'SAMEORIGIN')

    def test_las_notas_de_voz_del_almacen_privado_se_pueden_oir(self):
        # Sin media-src, el audio solo podía venir del propio sitio: las notas de voz (en R2) no sonaban
        from django.test import override_settings
        from config.seguridad import _politica
        with override_settings(R2_PRIVADO_BUCKET='privado', AWS_S3_ENDPOINT_URL='https://abc.r2.cloudflarestorage.com',
                               AWS_S3_CUSTOM_DOMAIN='fotos.univoz.com.do', ADSENSE_ACTIVO=True):
            csp = dict(d.strip().split(' ', 1) for d in _politica().split(';'))
        self.assertIn('https://abc.r2.cloudflarestorage.com', csp['media-src'])
        self.assertIn("'self'", csp['media-src'])
        self.assertNotIn('https: ', csp['media-src'] + ' ')               # la apertura de AdSense no llega al audio

    def test_tope_de_intentos_de_login_por_conexion(self):
        self.client.logout()
        from unittest import mock
        with mock.patch('usuarios.views.is_ratelimited', return_value=True):
            r = self.client.post(reverse('login'), {'username': 'victima', 'password': 'Clave-Segura-123'})
        self.assertIn('locked=1', r['Location'])
        self.assertNotIn('_auth_user_id', self.client.session)


class FotosDelChatPrivadasTest(TestCase):
    def test_enlaces_firmados_que_caducan_y_nunca_publicos(self):
        from django.test import override_settings
        from usuarios.almacen import VIDA_ENLACE, _almacen_privado
        with override_settings(
            R2_PRIVADO_BUCKET='univoz-privado', AWS_ACCESS_KEY_ID='clave', AWS_SECRET_ACCESS_KEY='secreto',
            AWS_S3_ENDPOINT_URL='https://cuenta.r2.cloudflarestorage.com', AWS_S3_REGION_NAME='auto',
            AWS_S3_SIGNATURE_VERSION='s3v4', AWS_S3_CUSTOM_DOMAIN='pub-publico.r2.dev',
        ):
            cache.clear()
            almacen = _almacen_privado()
            enlace = almacen.url('chat_imagenes/foto.jpg')
        self.assertTrue(enlace.startswith('https://cuenta.r2.cloudflarestorage.com/univoz-privado/chat_imagenes/foto.jpg'))
        self.assertIn('X-Amz-Signature=', enlace)
        self.assertIn(f'X-Amz-Expires={VIDA_ENLACE}', enlace)
        self.assertNotIn('r2.dev', enlace)

    def test_los_mensajes_usan_el_almacen_privado(self):
        from usuarios.almacen import almacen_privado
        for campo in ('imagen', 'imagen2', 'imagen3', 'imagen4'):
            self.assertIs(Mensaje._meta.get_field(campo).storage, almacen_privado)


class AlertasDeModeracionTest(BaseSeguridad):
    def setUp(self):
        super().setUp()
        self.jefe = UsuarioForo.objects.create_user('jefe', password='x', email='jefe@univoz.test', rol='staff')
        self.hilo = Hilo.objects.create(titulo='t', contenido='foto turbia', autor=self.victima)

    def reportar(self, motivo, hilo=None):
        hilo = hilo or self.hilo
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse('reportar_hilo', args=[hilo.public_id]), {'motivo': motivo}, **AJAX)

    def correos(self):
        from unittest import mock
        enviados = []
        return mock.patch('foro.alertas.threading.Thread',
                          side_effect=lambda target, args, daemon: mock.Mock(start=lambda: enviados.append(args))), enviados

    def test_reporte_grave_avisa_al_equipo_al_instante(self):
        parche, enviados = self.correos()
        with parche:
            self.reportar('sexual')
        self.assertEqual(len(enviados), 1)
        destinatarios, asunto, cuerpo = enviados[0]
        self.assertEqual(destinatarios, ['soporte.univoz@gmail.com'])
        self.assertIn('Contenido sexual', asunto)
        self.assertIn('foto turbia', cuerpo)
        self.assertIn(reverse('moderacion'), cuerpo)
        from foro.alertas import equipo_de_moderacion
        self.assertEqual(equipo_de_moderacion(), [self.jefe])

    def test_reporte_leve_no_avisa_al_instante(self):
        parche, enviados = self.correos()
        with parche:
            self.reportar('spam')
        self.assertEqual(enviados, [])

    def test_varios_reportes_del_mismo_contenido_avisan_una_vez(self):
        parche, enviados = self.correos()
        with parche:
            self.reportar('acoso')
            self.client.force_login(self.otro)
            self.reportar('violencia')
        self.assertEqual(len(enviados), 1)

    def test_resumen_diario(self):
        from io import StringIO
        from django.core import mail
        from django.core.management import call_command
        self.reportar('spam')
        call_command('resumen_reportes', stdout=StringIO())
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('1 reportes pendientes', mail.outbox[0].subject)
        self.assertEqual(mail.outbox[0].to, ['soporte.univoz@gmail.com'])
        mail.outbox.clear()
        from foro.models import Reporte
        Reporte.objects.update(estado=Reporte.RESUELTO)
        call_command('resumen_reportes', stdout=StringIO())
        self.assertEqual(mail.outbox, [])  # sin pendientes no molesta


class DominioPrincipalTest(TestCase):
    HOSTS = ['univoz.com.do', 'www.univoz.com.do', 'univoz.herokuapp.com']

    def pedir(self, host, ruta='/login/?next=/x/', metodo='get'):
        from django.test import override_settings
        with override_settings(DOMINIO_PRINCIPAL='univoz.com.do', ALLOWED_HOSTS=self.HOSTS):
            return getattr(Client(), metodo)(ruta, HTTP_HOST=host, secure=True)

    def test_www_y_heroku_van_al_dominio_principal(self):
        for host in ('www.univoz.com.do', 'univoz.herokuapp.com'):
            respuesta = self.pedir(host)
            self.assertEqual(respuesta.status_code, 301)
            self.assertEqual(respuesta['Location'], 'https://univoz.com.do/login/?next=/x/')

    def test_el_dominio_principal_no_redirige(self):
        self.assertEqual(self.pedir('univoz.com.do').status_code, 200)

    def test_post_conserva_el_metodo_y_salud_no_redirige(self):
        self.assertEqual(self.pedir('univoz.herokuapp.com', metodo='post').status_code, 308)
        self.assertNotIn(self.pedir('univoz.herokuapp.com', ruta='/salud/').status_code, (301, 308))

    def test_sin_configurar_no_hace_nada(self):
        self.assertEqual(self.client.get('/login/').status_code, 200)


class AdminSecretoTest(TestCase):
    def test_el_panel_vive_en_ADMIN_URL_y_robots_no_lo_delata(self):
        from django.conf import settings
        self.assertEqual(reverse('admin:index'), f'/{settings.ADMIN_URL}')
        robots = self.client.get('/robots.txt').content.decode()
        self.assertNotIn('admin', robots)


class RolesTest(TestCase):
    def test_estudiante_por_defecto_y_admin_con_createsuperuser(self):
        nuevo = UsuarioForo.objects.create_user('nuevo', password='x')
        self.assertEqual(nuevo.rol, 'estudiante')
        self.assertFalse(nuevo.is_staff or nuevo.is_superuser)
        jefe = UsuarioForo.objects.create_superuser('jefe', password='x')
        self.assertEqual(jefe.rol, 'admin')
        self.assertTrue(jefe.is_staff and jefe.is_superuser)

    def test_el_rol_manda_sobre_is_staff(self):
        u = UsuarioForo.objects.create_user('u', password='x', is_staff=True, is_superuser=True)
        self.assertFalse(u.is_staff or u.is_superuser)  # sin rol admin no hay acceso al panel
        u.rol = 'staff'
        u.save(update_fields=['rol'])
        u.refresh_from_db()
        self.assertFalse(u.is_staff or u.is_superuser)
        self.assertTrue(u.puede_moderar)
        u.rol = 'admin'
        u.save(update_fields=['rol'])
        u.refresh_from_db()
        self.assertTrue(u.is_staff and u.is_superuser)


class PanelAdminSoloParaAdminTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = UsuarioForo.objects.create_superuser('jefe', password='x')
        cls.staff = UsuarioForo.objects.create_user('mod', password='x', rol='staff')
        cls.estudiante = UsuarioForo.objects.create_user('est', password='x')

    def test_404_para_todos_menos_el_admin(self):
        indice, login = reverse('admin:index'), reverse('admin:login')
        for ruta in (indice, login, reverse('admin:foro_reporte_changelist')):
            self.assertEqual(self.client.get(ruta).status_code, 404, ruta)
            self.assertEqual(self.client.post(ruta, {'username': 'jefe', 'password': 'x'}).status_code, 404, ruta)
        for usuario in (self.estudiante, self.staff):
            self.client.force_login(usuario)
            self.assertEqual(self.client.get(indice).status_code, 404)
            self.assertNotContains(self.client.get(reverse('inicio')), 'Panel de administración')
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(indice).status_code, 200)
        self.assertContains(self.client.get(reverse('inicio')), 'Panel de administración')

    def test_admin_suspendido_tampoco_entra(self):
        UsuarioForo.objects.filter(pk=self.admin.pk).update(is_active=False)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse('admin:index')).status_code, 404)

    def test_el_admin_asigna_roles_pero_no_el_suyo(self):
        self.client.force_login(self.admin)
        lista = reverse('admin:usuarios_usuarioforo_changelist')
        self.client.post(lista, {'action': 'hacer_staff', '_selected_action': [self.estudiante.pk, self.admin.pk]})
        self.estudiante.refresh_from_db()
        self.admin.refresh_from_db()
        self.assertEqual(self.estudiante.rol, 'staff')
        self.assertEqual(self.admin.rol, 'admin')
        self.client.post(lista, {'action': 'hacer_estudiante', '_selected_action': [self.estudiante.pk]})
        self.estudiante.refresh_from_db()
        self.assertEqual(self.estudiante.rol, 'estudiante')
        pagina = self.client.get(reverse('admin:usuarios_usuarioforo_change', args=[self.admin.pk])).content.decode()
        self.assertNotIn('name="rol"', pagina)
        pagina = self.client.get(reverse('admin:usuarios_usuarioforo_change', args=[self.staff.pk])).content.decode()
        self.assertIn('name="rol"', pagina)
        self.assertIn('value="staff"', pagina)
        self.assertNotIn('value="admin"', pagina)  # admin solo hay uno: no se puede nombrar otro

    def test_no_se_puede_nombrar_otro_admin(self):
        self.client.force_login(self.admin)
        url = reverse('admin:usuarios_usuarioforo_change', args=[self.estudiante.pk])
        self.client.post(url, {'username': 'est', 'rol': 'admin', 'is_active': 'on',
                               'date_joined_0': '2026-01-01', 'date_joined_1': '00:00:00'})
        self.estudiante.refresh_from_db()
        self.assertEqual(self.estudiante.rol, 'estudiante')
        self.assertFalse(self.estudiante.is_staff or self.estudiante.is_superuser)


class PanelModeracionTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = UsuarioForo.objects.create_superuser('jefe', password='x')
        cls.mod = UsuarioForo.objects.create_user('mod', password='x', rol='staff')
        cls.malo = UsuarioForo.objects.create_user('malo', password='x')
        cls.ana = UsuarioForo.objects.create_user('ana', password='x')
        cls.bea = UsuarioForo.objects.create_user('bea', password='x')

    def setUp(self):
        from foro.models import Reporte
        cache.clear()
        self.hilo = Hilo.objects.create(titulo='t', contenido='hilo feo', autor=self.malo)
        Hilo.objects.create(titulo='t', contenido='otro hilo', autor=self.malo)
        for quien in (self.ana, self.bea):
            Reporte.objects.create(tipo='hilo', motivo='acoso', reportante=quien, reportado=self.malo,
                                   hilo=self.hilo, contenido_copia='hilo feo')
        Reporte.objects.create(tipo='usuario', motivo='spam', reportante=self.ana, reportado=self.mod)
        self.url = reverse('moderacion')

    def accion(self, accion, reporte=None):
        from foro.models import Reporte
        reporte = reporte or Reporte.objects.filter(hilo=self.hilo).first()
        return self.client.post(reverse('moderar_reporte', args=[reporte.pk]), {'accion': accion})

    def test_solo_staff_y_admin(self):
        self.client.force_login(self.ana)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.assertEqual(self.accion('ocultar').status_code, 404)
        self.hilo.refresh_from_db()
        self.assertTrue(self.hilo.activo)
        self.assertNotContains(self.client.get(reverse('inicio')), self.url)
        for usuario in (self.mod, self.admin):
            self.client.force_login(usuario)
            self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_agrupa_los_reportes_del_mismo_contenido(self):
        self.client.force_login(self.mod)
        respuesta = self.client.get(self.url)
        self.assertEqual(len(respuesta.context['casos']), 2)
        caso = next(c for c in respuesta.context['casos'] if c['reporte'].hilo_id == self.hilo.pk)
        self.assertEqual(caso['total'], 2)
        self.assertEqual(respuesta.context['total_pendientes'], 2)
        self.assertTrue(caso['grave'])
        self.assertContains(respuesta, 'hilo feo')
        self.assertContains(self.client.get(reverse('inicio')), self.url)

    def test_ocultar_registra_quien_lo_hizo(self):
        from foro.models import Reporte
        self.client.force_login(self.mod)
        self.assertRedirects(self.accion('ocultar'), self.url)
        self.hilo.refresh_from_db()
        self.assertFalse(self.hilo.activo)
        for r in Reporte.objects.filter(hilo=self.hilo):
            self.assertEqual((r.estado, r.accion, r.revisado_por), ('resuelto', 'ocultar', self.mod))
        self.assertContains(self.client.get(self.url + '?ver=historial'), '@mod')

    def test_descartar_devuelve_el_contenido_ocultado_por_reportes(self):
        from foro.models import Reporte
        Hilo.objects.filter(pk=self.hilo.pk).update(activo=False)
        self.client.force_login(self.mod)
        self.accion('descartar')
        self.hilo.refresh_from_db()
        self.assertTrue(self.hilo.activo)
        self.assertFalse(Reporte.objects.filter(hilo=self.hilo, estado='pendiente').exists())

    def test_suspender_solo_estudiantes(self):
        from foro.models import Reporte
        self.client.force_login(self.mod)
        self.accion('suspender')
        self.malo.refresh_from_db()
        self.assertFalse(self.malo.is_active)
        self.assertFalse(Hilo.objects.filter(autor=self.malo, activo=True).exists())
        contra_staff = Reporte.objects.get(reportado=self.mod)
        self.accion('suspender', contra_staff)
        self.mod.refresh_from_db()
        self.assertTrue(self.mod.is_active)
        contra_staff.refresh_from_db()
        self.assertEqual(contra_staff.estado, 'pendiente')

    def test_en_vivo_solo_para_el_equipo(self):
        estado = reverse('estado_tiempo_real')
        self.client.force_login(self.ana)
        self.assertNotIn('moderacion', self.client.get(estado).json())  # un estudiante ni se entera
        self.client.force_login(self.mod)
        antes = self.client.get(estado).json()
        self.assertEqual(antes['moderacion_pendientes'], 2)
        # Un estudiante reporta otro hilo: el contador del equipo cambia sin recargar nada.
        self.client.force_login(self.bea)
        otro = Hilo.objects.exclude(pk=self.hilo.pk).get()
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse('reportar_hilo', args=[otro.public_id]), {'motivo': 'spam'}, **AJAX)
        self.client.force_login(self.mod)
        despues = self.client.get(estado).json()
        self.assertNotEqual(despues['moderacion'], antes['moderacion'])
        self.assertEqual(despues['moderacion_pendientes'], 3)
        # Y cuando alguien del equipo cierra un caso, también.
        with self.captureOnCommitCallbacks(execute=True):
            self.accion('resolver')
        final = self.client.get(estado).json()
        self.assertNotEqual(final['moderacion'], despues['moderacion'])
        self.assertEqual(final['moderacion_pendientes'], 2)

    def test_lista_parcial_para_refrescar(self):
        self.client.force_login(self.mod)
        parcial = self.client.get(self.url + '?parcial=1').content.decode()
        self.assertTrue(parcial.strip().startswith('<div id="moderacion-contenido"'))
        self.assertIn('hilo feo', parcial)
        self.assertNotIn('<html', parcial)
        self.client.force_login(self.ana)
        self.assertEqual(self.client.get(self.url + '?parcial=1').status_code, 404)

    def test_el_contador_coincide_con_las_tarjetas_si_el_contenido_ya_se_borro(self):
        from foro.models import Reporte
        for i in range(2):
            h = Hilo.objects.create(titulo='t', contenido=f'borrado {i}', autor=self.malo)
            Reporte.objects.create(tipo='hilo', motivo='spam', reportante=self.ana, reportado=self.malo, hilo=h, contenido_copia=h.contenido)
            h.delete()  # el autor lo borró: el reporte queda con la copia
        self.client.force_login(self.mod)
        respuesta = self.client.get(self.url)
        self.assertEqual(len(respuesta.context['casos']), 4)
        self.assertEqual(respuesta.context['total_pendientes'], 4)

    def test_descartar_no_devuelve_contenido_de_una_cuenta_suspendida(self):
        UsuarioForo.objects.filter(pk=self.malo.pk).update(is_active=False)
        Hilo.objects.filter(pk=self.hilo.pk).update(activo=False)
        self.client.force_login(self.mod)
        self.accion('descartar')
        self.hilo.refresh_from_db()
        self.assertFalse(self.hilo.activo)

    def test_caso_ya_revisado_no_se_repite(self):
        self.client.force_login(self.mod)
        self.accion('resolver')
        self.client.force_login(self.admin)
        self.accion('ocultar')
        self.hilo.refresh_from_db()
        self.assertTrue(self.hilo.activo)
