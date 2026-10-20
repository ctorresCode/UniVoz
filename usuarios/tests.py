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
from usuarios.models import Mensaje, Sticker, Universidad, UsuarioForo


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
        self.assertTemplateUsed(self.client.get(reverse('inicio')), 'foro/bienvenida.html')  # ya fuera: portada pública
        self.assertEqual(self.client.get(reverse('explorar')).status_code, 302)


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
        html, tipo = mail.outbox[-1].alternatives[0]  # además del texto plano, la versión con el diseño de UniVoz
        self.assertEqual(tipo, 'text/html')
        self.assertIn(codigo, html)
        self.assertIn('Confirma tu correo', html)
        self.assertIn('img/icono-192.png', html)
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


class ChatMejorasTest(BaseUsuariosTest):
    def setUp(self):
        super().setUp()
        self.eve = UsuarioForo.objects.create_user('eve', password='x')
        for a, b in ((self.ana, self.bob), (self.bob, self.ana), (self.ana, self.eve), (self.eve, self.ana)):
            a.seguidos.add(b)
        self.client.force_login(self.ana)

    def test_al_abrir_un_chat_se_pinta_ya_abajo(self):
        html = self.client.get(reverse('chat_usuario', args=['bob'])).content.decode()
        self.assertIn('<link rel="expect" href="#uv-pagina-lista" blocking="render">', html)
        # baja al último mensaje antes de la marca hasta la que el navegador espera para pintar
        self.assertLess(html.index('c.scrollTop = c.scrollHeight'), html.index('id="uv-pagina-lista"'))
        self.assertNotIn('scroll-smooth', html.split('id="chat-container"')[1][:120])
        self.assertNotIn('{#', html)  # ningún comentario de plantilla sin cerrar a la vista
        self.assertIn('id="uv-pagina-lista"', self.client.get(reverse('bandeja_mensajes')).content.decode())

    def test_enlaces_se_pueden_tocar_y_el_html_no(self):
        Mensaje.objects.create(remitente=self.bob, destinatario=self.ana, contenido='mira https://univoz.com.do <b>x</b>')
        html = self.client.get(reverse('chat_usuario', args=['bob'])).content.decode()
        self.assertIn('href="https://univoz.com.do"', html)
        self.assertIn('target="_blank" rel="noopener noreferrer nofollow"', html)
        self.assertIn('&lt;b&gt;x&lt;/b&gt;', html)

    def test_el_chat_mas_reciente_sale_primero(self):
        Mensaje.objects.create(remitente=self.bob, destinatario=self.ana, contenido='viejo')
        Mensaje.objects.create(remitente=self.eve, destinatario=self.ana, contenido='nuevo')
        html = self.client.get(reverse('bandeja_mensajes')).content.decode()
        self.assertLess(html.index('data-chat-nombre="eve"'), html.index('data-chat-nombre="bob"'))

    def test_leer_avisa_a_quien_envio(self):
        Mensaje.objects.create(remitente=self.bob, destinatario=self.ana, contenido='hola')
        self.client.force_login(self.bob)
        antes = self.client.get(reverse('estado_tiempo_real')).json()
        self.client.force_login(self.ana)
        self.client.get(reverse('chat_usuario', args=['bob']))
        self.client.force_login(self.bob)
        despues = self.client.get(reverse('estado_tiempo_real')).json()
        # Leer solo enciende el doble check (leidos_chat): no obliga a recargar el chat entero (cambios_chat).
        self.assertGreater(despues['leidos_chat'], antes['leidos_chat'])
        self.assertEqual(despues['cambios_chat'], antes['cambios_chat'])

    def test_mensajes_anteriores(self):
        ids = [Mensaje.objects.create(remitente=self.bob, destinatario=self.ana, contenido=f'm{i}').id for i in range(60)]
        url = reverse('chat_usuario', args=['bob'])
        r = self.client.get(url)
        self.assertEqual(len(list(r.context['mensajes'])), 50)
        self.assertTrue(r.context['hay_anteriores'])
        self.assertEqual(r.context['primer_id'], ids[10])
        anteriores = self.client.get(url, {'antes': ids[10]})
        self.assertEqual([m.id for m in anteriores.context['mensajes']], ids[:10])
        self.assertFalse(anteriores.context['hay_anteriores'])
        desde = self.client.get(url, {'desde': ids[0]})
        self.assertEqual(len(list(desde.context['mensajes'])), 60)
        self.assertFalse(desde.context['hay_anteriores'])

    def test_sin_seguirse_no_aparece_la_caja_de_escribir(self):
        UsuarioForo.objects.create_user('zoe', password='x')
        self.ana.seguidos.add(UsuarioForo.objects.get(username='zoe'))
        html = self.client.get(reverse('chat_usuario', args=['zoe'])).content.decode()
        self.assertIn('Ya sigues a zoe. Podrán chatear cuando te siga de vuelta.', html)
        self.assertRegex(html, r'<form id="chat-form"[^>]*hidden')
        self.assertNotIn('Podrán chatear cuando', self.client.get(reverse('chat_usuario', args=['bob'])).content.decode())


class EditarYEliminarMensajesTest(BaseUsuariosTest):
    def setUp(self):
        super().setUp()
        self.ana.seguidos.add(self.bob)
        self.bob.seguidos.add(self.ana)
        self.client.force_login(self.ana)
        self.chat = reverse('chat_usuario', args=['bob'])
        self.msj = Mensaje.objects.create(remitente=self.ana, destinatario=self.bob, contenido='hola bob')

    def test_editar_mensaje_propio(self):
        r = self.client.post(reverse('editar_mensaje', args=[self.msj.pk]), {'contenido': 'hola Bob 👋'})
        self.assertEqual(r.status_code, 200)
        self.msj.refresh_from_db()
        self.assertEqual((self.msj.contenido, self.msj.editado), ('hola Bob 👋', True))
        self.assertContains(self.client.get(self.chat), 'editado')

    def test_no_se_edita_ni_elimina_lo_ajeno(self):
        self.client.force_login(self.bob)
        self.assertEqual(self.client.post(reverse('editar_mensaje', args=[self.msj.pk]), {'contenido': 'x'}).status_code, 404)
        self.assertEqual(self.client.post(reverse('eliminar_mensaje', args=[self.msj.pk])).status_code, 404)
        self.msj.refresh_from_db()
        self.assertEqual(self.msj.contenido, 'hola bob')
        self.assertFalse(self.msj.eliminado)

    def test_solo_se_edita_durante_15_minutos_y_no_vacio(self):
        self.assertEqual(self.client.post(reverse('editar_mensaje', args=[self.msj.pk]), {'contenido': '  '}).status_code, 400)
        from datetime import timedelta
        from django.utils import timezone
        Mensaje.objects.filter(pk=self.msj.pk).update(fecha_envio=timezone.now() - timedelta(minutes=16))
        r = self.client.post(reverse('editar_mensaje', args=[self.msj.pk]), {'contenido': 'tarde'})
        self.assertEqual(r.status_code, 400)
        self.assertNotContains(self.client.get(self.chat), 'data-editar=')

    def test_editar_y_eliminar_solo_por_post(self):
        self.assertEqual(self.client.get(reverse('eliminar_mensaje', args=[self.msj.pk])).status_code, 405)

    def test_eliminar_para_todos_borra_las_fotos(self):
        self.client.post(self.chat, {'imagen': [imagen_png()], 'contenido': 'mira'})
        con_foto = Mensaje.objects.exclude(imagen='').exclude(imagen=None).get()
        nombre = con_foto.imagen.name
        almacen = con_foto.imagen.storage
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post(reverse('eliminar_mensaje', args=[con_foto.pk]))
        self.assertEqual(r.status_code, 200)
        con_foto.refresh_from_db()
        self.assertTrue(con_foto.eliminado)
        self.assertFalse(con_foto.contenido or con_foto.imagen)
        self.assertFalse(almacen.exists(nombre))
        self.assertContains(self.client.get(self.chat), 'Eliminaste este mensaje')
        self.client.force_login(self.bob)
        self.assertContains(self.client.get(reverse('chat_usuario', args=['ana'])), 'Se eliminó este mensaje')

    def test_un_mensaje_eliminado_no_se_puede_editar_ni_citar(self):
        self.client.post(reverse('eliminar_mensaje', args=[self.msj.pk]))
        self.assertEqual(self.client.post(reverse('editar_mensaje', args=[self.msj.pk]), {'contenido': 'x'}).status_code, 400)
        self.client.post(self.chat, {'contenido': 'otro', 'mensaje_respondido_id': self.msj.pk})
        self.assertIsNone(Mensaje.objects.get(contenido='otro').mensaje_respondido)

    def test_el_otro_chat_se_entera_del_cambio(self):
        self.client.force_login(self.bob)
        antes = self.client.get(reverse('estado_tiempo_real')).json()['cambios_chat']
        self.client.force_login(self.ana)
        self.client.post(reverse('editar_mensaje', args=[self.msj.pk]), {'contenido': 'cambiado'})
        self.client.force_login(self.bob)
        self.assertGreater(self.client.get(reverse('estado_tiempo_real')).json()['cambios_chat'], antes)

    def test_opciones_en_la_pagina(self):
        html = self.client.get(self.chat).content.decode()
        self.assertIn('id="barra-mensaje"', html)
        self.assertIn(f'data-eliminar="/mensaje/{self.msj.pk}/eliminar/"', html)
        self.assertIn(f'data-editar="/mensaje/{self.msj.pk}/editar/"', html)


class StickersTest(BaseUsuariosTest):
    def setUp(self):
        super().setUp()
        self.eve = UsuarioForo.objects.create_user('eve', password='x')
        self.ana.seguidos.add(self.bob)
        self.bob.seguidos.add(self.ana)
        self.client.force_login(self.ana)
        self.chat = reverse('chat_usuario', args=['bob'])

    def crear(self, usuario=None):
        if usuario:
            self.client.force_login(usuario)
        buffer = io.BytesIO()
        Image.new('RGBA', (300, 200), (255, 0, 0, 128)).save(buffer, 'PNG')
        archivo = SimpleUploadedFile('s.png', buffer.getvalue(), content_type='image/png')
        return self.client.post(reverse('crear_sticker'), {'imagen': archivo})

    def test_enviar_sticker_de_univoz(self):
        with self.settings(VAPID_PRIVATE_KEY=''):
            respuesta = self.client.post(self.chat, {'sticker_univoz': 'klk'})
        self.assertEqual(respuesta.status_code, 200)
        mensaje = Mensaje.objects.get()
        self.assertTrue(mensaje.es_sticker)
        self.assertEqual((mensaje.resumen, mensaje.nombre_sticker), ('Sticker', '¡Klk!'))
        self.assertEqual(self.client.post(self.chat, {'sticker_univoz': '../../etc'}).status_code, 400)
        self.assertContains(self.client.get(self.chat), 'stickers/klk')

    def test_crear_sticker_lo_deja_cuadrado_y_transparente(self):
        respuesta = self.crear()
        self.assertEqual(respuesta.status_code, 201)
        sticker = Sticker.objects.get(pk=respuesta.json()['id'])
        with sticker.imagen.open('rb') as f:
            img = Image.open(f)
            self.assertEqual((img.format, img.size, img.mode), ('WEBP', (512, 512), 'RGBA'))
            self.assertEqual(img.getpixel((0, 0))[3], 0)  # relleno transparente
        self.assertContains(self.client.get(self.chat), f'data-sticker-id="{sticker.pk}"')

    def test_solo_se_envian_stickers_propios(self):
        sticker_bob = Sticker.objects.get(pk=self.crear(self.bob).json()['id'])
        self.client.force_login(self.ana)
        self.assertEqual(self.client.post(self.chat, {'sticker_id': sticker_bob.pk}).status_code, 400)
        mio = self.crear().json()['id']
        self.assertEqual(self.client.post(self.chat, {'sticker_id': mio}).status_code, 200)
        self.assertEqual(Mensaje.objects.get().sticker_id, mio)

    def test_sin_amistad_no_hay_stickers(self):
        self.client.force_login(self.eve)
        respuesta = self.client.post(self.chat, {'sticker_univoz': 'klk'})
        self.assertEqual(respuesta.status_code, 403)
        self.assertFalse(Mensaje.objects.exists())

    def test_quitar_sticker(self):
        sin_usar = self.crear().json()['id']
        usado = self.crear().json()['id']
        self.client.post(self.chat, {'sticker_id': usado})
        for pk in (sin_usar, usado):
            self.assertEqual(self.client.post(reverse('quitar_sticker', args=[pk])).status_code, 200)
        self.assertFalse(Sticker.objects.filter(pk=sin_usar).exists())
        self.assertTrue(Sticker.objects.get(pk=usado).oculto)  # el mensaje enviado lo sigue mostrando
        self.assertNotContains(self.client.get(self.chat), f'data-sticker-id="{usado}"')
        self.client.force_login(self.bob)
        self.assertEqual(self.client.post(reverse('quitar_sticker', args=[usado])).status_code, 404)

    def test_guardar_sticker_recibido(self):
        mio = self.crear().json()['id']
        self.client.post(self.chat, {'sticker_id': mio})
        mensaje = Mensaje.objects.get()
        self.client.force_login(self.eve)  # ajena a la conversación
        self.assertEqual(self.client.post(reverse('guardar_sticker', args=[mensaje.pk])).status_code, 404)
        self.client.force_login(self.bob)
        respuesta = self.client.post(reverse('guardar_sticker', args=[mensaje.pk]))
        self.assertEqual(respuesta.status_code, 201)
        copia = Sticker.objects.get(propietario=self.bob)
        self.assertNotEqual(copia.imagen.name, Sticker.objects.get(pk=mio).imagen.name)  # archivo propio

    def test_reportar_sticker(self):
        self.client.force_login(self.bob)
        self.client.post(reverse('chat_usuario', args=['ana']), {'sticker_univoz': 'jajaja'})
        self.client.force_login(self.ana)
        self.client.post(reverse('reportar_mensaje', args=[Mensaje.objects.get().pk]), {'motivo': 'spam'})
        from foro.models import Reporte
        self.assertIn('[sticker]', Reporte.objects.get().contenido_copia)

    def test_limite_de_stickers(self):
        from unittest import mock
        from usuarios import views
        with mock.patch.object(views, 'MAX_STICKERS', 1):
            self.assertEqual(self.crear().status_code, 201)
            self.assertEqual(self.crear().status_code, 400)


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
        UsuarioForo.objects.filter(pk=self.ana.pk).update(ocultar_primeros_pasos=True)  # sin la tarjeta de cuenta nueva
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


class EliminarCuentaTest(BaseUsuariosTest):
    def setUp(self):
        super().setUp()
        from foro.models import Hilo, Notificacion, Reporte, Respuesta, RespuestaSugerencia, Sugerencia
        self.url = reverse('eliminar_cuenta')
        self.eve = UsuarioForo.objects.create_user('eve', password='Xk9!mPq2zL')
        self.ana.seguidos.add(self.bob)
        self.bob.seguidos.add(self.ana)
        # Contenido de ana (la que se va) y de bob (que debe quedarse intacto).
        self.hilo_ana = Hilo.objects.create(titulo='t', contenido='de ana', autor=self.ana, imagen=imagen_png())
        self.hilo_bob = Hilo.objects.create(titulo='t', contenido='de bob', autor=self.bob)
        self.hilo_bob.likes.add(self.ana, self.eve)
        Hilo.objects.filter(pk=self.hilo_bob.pk).update(likes_count=2)
        Respuesta.objects.create(hilo=self.hilo_bob, autor=self.ana, contenido='comentario de ana')
        self.resp_bob = Respuesta.objects.create(hilo=self.hilo_bob, autor=self.bob, contenido='comentario de bob')
        idea = Sugerencia.objects.create(usuario=self.bob, contenido='idea de bob')
        Sugerencia.objects.create(usuario=self.ana, contenido='idea de ana')
        RespuestaSugerencia.objects.create(sugerencia=idea, autor=self.ana, contenido='opinión de ana')
        Mensaje.objects.create(remitente=self.ana, destinatario=self.bob, contenido='hola')
        Mensaje.objects.create(remitente=self.bob, destinatario=self.ana, contenido='klk')
        # "ana te siguió" (solo ella) desaparece; "ana y eve dieron like" se queda con eve.
        Notificacion.objects.create(destinatario=self.bob, tipo='seguidor').actores.add(self.ana)
        Notificacion.objects.create(destinatario=self.bob, tipo='like', hilo=self.hilo_bob).actores.add(self.ana, self.eve)
        Reporte.objects.create(tipo='hilo', reportante=self.bob, reportado=self.ana, hilo=self.hilo_ana, contenido_copia='de ana')
        Reporte.objects.create(tipo='comentario', reportante=self.ana, reportado=self.bob, respuesta=self.resp_bob)

    def eliminar(self, **datos):
        self.client.force_login(self.ana)
        return self.client.post(self.url, {'password': 'Xk9!mPq2zL', 'confirmar': 'on', **datos})

    def test_borra_la_cuenta_y_todo_su_contenido(self):
        from foro.models import Hilo, Notificacion, Reporte, Respuesta, RespuestaSugerencia, Sugerencia
        foto = self.hilo_ana.imagen.name
        self.assertTrue(self.hilo_ana.imagen.storage.exists(foto))
        with self.captureOnCommitCallbacks(execute=True):
            respuesta = self.eliminar()
        self.assertRedirects(respuesta, reverse('inicio'))
        self.assertFalse(UsuarioForo.objects.filter(username='ana').exists())
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertEqual(list(Hilo.objects.values_list('contenido', flat=True)), ['de bob'])
        self.assertEqual(list(Respuesta.objects.values_list('contenido', flat=True)), ['comentario de bob'])
        self.assertEqual(list(Sugerencia.objects.values_list('contenido', flat=True)), ['idea de bob'])
        self.assertFalse(RespuestaSugerencia.objects.exists())
        self.assertFalse(Mensaje.objects.exists())
        self.assertFalse(self.hilo_ana.imagen.storage.exists(foto))
        # Los likes de ana se descuentan del contador guardado.
        self.hilo_bob.refresh_from_db()
        self.assertEqual(self.hilo_bob.likes_count, 1)
        self.assertFalse(Notificacion.objects.filter(tipo='seguidor').exists())
        self.assertEqual(list(Notificacion.objects.get(tipo='like').actores.values_list('username', flat=True)), ['eve'])
        # Se conserva solo el reporte contra ella, anotado; el que ella hizo se va.
        reporte = Reporte.objects.get()
        self.assertIsNone(reporte.reportado)
        self.assertTrue(reporte.contenido_copia.startswith('[Cuenta eliminada: @ana] de ana'))
        self.assertTrue(UsuarioForo.objects.filter(username='bob').exists())

    def test_contrasena_incorrecta_no_borra(self):
        respuesta = self.eliminar(password='otra')
        self.assertContains(respuesta, 'La contraseña no es correcta.')
        self.assertTrue(UsuarioForo.objects.filter(username='ana').exists())

    def test_sin_confirmar_no_borra(self):
        respuesta = self.eliminar(confirmar='')
        self.assertContains(respuesta, 'Marca la casilla')
        self.assertTrue(UsuarioForo.objects.filter(username='ana').exists())

    def test_superusuario_no_se_borra_desde_aqui(self):
        UsuarioForo.objects.filter(pk=self.ana.pk).update(is_superuser=True)
        respuesta = self.eliminar()
        self.assertContains(respuesta, 'cuentas de administración')
        self.assertTrue(UsuarioForo.objects.filter(username='ana').exists())

    def test_pagina_y_enlace_desde_seguridad(self):
        self.assertRedirects(self.client.get(self.url), f"{reverse('login')}?next={self.url}", fetch_redirect_response=False)
        self.client.force_login(self.ana)
        self.assertContains(self.client.get(self.url), 'Eliminar mi cuenta para siempre')
        self.assertContains(self.client.get(reverse('seguridad')), f'href="{self.url}"')
        self.assertContains(self.client.get(reverse('privacidad')), 'eliminar tu cuenta tú mismo')
