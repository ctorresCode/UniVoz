"""
Un mensaje del chat se guarda una sola vez aunque llegue repetido (doble toque, o la red que reintenta):
cada envío trae una marca única `envio_id` (usuarios/views.enviar_mensaje · mensajes.html).
"""
import io
from unittest import mock

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from usuarios.models import Grupo, Mensaje, UsuarioForo


def amigos(a, b):
    a.seguidos.add(b)
    b.seguidos.add(a)


def foto():
    datos = io.BytesIO()
    Image.new('RGB', (40, 30), (200, 80, 40)).save(datos, 'JPEG')
    return SimpleUploadedFile('foto.jpg', datos.getvalue(), content_type='image/jpeg')


@override_settings(STORAGES={
    'default': {'BACKEND': 'django.core.files.storage.InMemoryStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
})
class EnvioUnicoTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.ana = UsuarioForo.objects.create_user('ana', password='x')
        cls.bob = UsuarioForo.objects.create_user('bob', password='x')
        amigos(cls.ana, cls.bob)

    def setUp(self):
        cache.clear()
        self.client.force_login(self.ana)
        self.url = reverse('chat_usuario', args=['bob'])

    def enviar(self, **datos):
        return self.client.post(self.url, datos, HTTP_X_REQUESTED_WITH='XMLHttpRequest')

    def test_misma_marca_dos_veces_se_guarda_una(self):
        r1 = self.enviar(contenido='hola', envio_id='marca-0001-abcd')
        r2 = self.enviar(contenido='hola', envio_id='marca-0001-abcd')
        self.assertEqual(Mensaje.objects.filter(remitente=self.ana).count(), 1)
        mensaje = Mensaje.objects.get(remitente=self.ana)
        self.assertEqual(r1.json(), {'status': 'success', 'id': mensaje.id})
        self.assertEqual(r2.json()['status'], 'success')
        self.assertEqual(r2.json()['id'], mensaje.id)
        self.assertTrue(r2.json()['repetido'])

    def test_foto_repetida_se_guarda_una_vez(self):
        self.enviar(imagen=foto(), envio_id='marca-foto-0001')
        self.enviar(imagen=foto(), envio_id='marca-foto-0001')
        self.assertEqual(Mensaje.objects.filter(remitente=self.ana).count(), 1)
        self.assertTrue(Mensaje.objects.get(remitente=self.ana).imagen)

    def test_marcas_distintas_son_mensajes_distintos(self):
        self.enviar(contenido='uno', envio_id='marca-0001-abcd')
        self.enviar(contenido='uno', envio_id='marca-0002-abcd')
        self.assertEqual(Mensaje.objects.filter(remitente=self.ana).count(), 2)

    def test_si_falla_se_puede_reintentar_con_la_misma_marca(self):
        with mock.patch('usuarios.views.asignar_imagenes_en_paralelo', side_effect=RuntimeError('R2 caído')):
            r = self.enviar(contenido='con foto', imagen=foto(), envio_id='marca-reintento')
        self.assertEqual(r.status_code, 500)
        self.assertFalse(Mensaje.objects.exists())
        r = self.enviar(contenido='con foto', imagen=foto(), envio_id='marca-reintento')
        self.assertEqual(r.json()['status'], 'success')
        self.assertEqual(Mensaje.objects.filter(remitente=self.ana).count(), 1)

    def test_error_de_validacion_libera_la_marca(self):
        r = self.enviar(contenido='', envio_id='marca-vacia-01')
        self.assertEqual(r.status_code, 400)
        self.enviar(contenido='ahora sí', envio_id='marca-vacia-01')
        self.assertEqual(Mensaje.objects.get(remitente=self.ana).contenido, 'ahora sí')

    def test_sin_marca_funciona_como_antes(self):
        self.enviar(contenido='hola')
        self.enviar(contenido='hola')
        self.assertEqual(Mensaje.objects.filter(remitente=self.ana).count(), 2)

    def test_marca_rara_se_ignora(self):
        self.enviar(contenido='hola', envio_id='<script>')
        self.enviar(contenido='hola', envio_id='<script>')
        self.assertEqual(Mensaje.objects.filter(remitente=self.ana).count(), 2)

    def test_la_marca_es_de_cada_persona(self):
        self.enviar(contenido='de ana', envio_id='marca-compartida')
        self.client.force_login(self.bob)
        self.client.post(reverse('chat_usuario', args=['ana']), {'contenido': 'de bob', 'envio_id': 'marca-compartida'},
                         HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(Mensaje.objects.count(), 2)

    def test_en_grupo_tambien(self):
        grupo = Grupo.objects.create(nombre='Cálculo', creador=self.ana)
        grupo.integrantes.create(usuario=self.ana)
        grupo.integrantes.create(usuario=self.bob)
        url = reverse('chat_grupo', args=[grupo.pk])
        for _ in range(2):
            self.client.post(url, {'contenido': 'hola grupo', 'envio_id': 'marca-grupo-01'}, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(Mensaje.objects.filter(grupo=grupo, es_aviso=False).count(), 1)


class PaginaChatTest(TestCase):
    def test_la_pagina_trae_el_envio_con_marca_y_progreso(self):
        ana = UsuarioForo.objects.create_user('ana', password='x')
        bob = UsuarioForo.objects.create_user('bob', password='x')
        amigos(ana, bob)
        self.client.force_login(ana)
        html = self.client.get(reverse('chat_usuario', args=['bob'])).content.decode()
        self.assertIn("formData.append('envio_id', idEnvio())", html)
        self.assertIn('xhr.upload.onprogress', html)
        self.assertIn('Reintentar', html)
        self.assertNotIn('chatInput.disabled = true', html)  # apagar la caja cerraba el teclado del celular


class StickerVistoTest(TestCase):
    def test_tu_sticker_leido_lleva_el_visto_amarillo_como_los_mensajes(self):
        ana = UsuarioForo.objects.create_user('ana', password='x')
        bob = UsuarioForo.objects.create_user('bob', password='x')
        amigos(ana, bob)
        leido = Mensaje.objects.create(remitente=ana, destinatario=bob, sticker_univoz='klk', leido=True)
        self.client.force_login(ana)
        html = self.client.get(reverse('chat_usuario', args=['bob'])).content.decode()
        bloque = html[html.index(f'id="msg-{leido.id}"'):]
        self.assertIn('data-si="text-sol"', bloque[:4000])
        self.assertIn('bg-azul', bloque[:4000])
