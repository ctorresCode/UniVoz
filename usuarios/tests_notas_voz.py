"""Notas de voz en el chat (usuarios/audios.py, static/js/notas_voz.js)."""
import shutil
from unittest import mock

from django.conf import settings
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from foro.models import PruebaReporte, Reporte
from usuarios.models import Grupo, Integrante, Mensaje, UsuarioForo


def tearDownModule():
    shutil.rmtree(settings.MEDIA_ROOT, ignore_errors=True)


def mp4(nombre='nota.m4a', tamano=4000):
    """Lo justo para que parezca un MP4 (así empiezan: 4 bytes y “ftyp”)."""
    return SimpleUploadedFile(nombre, b'\x00\x00\x00\x18ftypM4A ' + b'\x00' * tamano, content_type='audio/mp4')


def webm():
    return SimpleUploadedFile('nota.webm', b'\x1a\x45\xdf\xa3' + b'\x00' * 3000, content_type='audio/webm')


class NotasDeVozTest(TestCase):
    def setUp(self):
        cache.clear()
        self.ana = UsuarioForo.objects.create_user('ana', password='x')
        self.bob = UsuarioForo.objects.create_user('bob', password='x')
        for a, b in ((self.ana, self.bob), (self.bob, self.ana)):
            a.seguidos.add(b)
        self.client.force_login(self.ana)
        self.url = reverse('chat_usuario', args=['bob'])

    def enviar(self, archivo=None, duracion='12.4', onda='123456789' * 6, **extra):
        datos = {'audio': archivo or mp4(), 'audio_duracion': duracion, 'audio_onda': onda, **extra}
        return self.client.post(self.url, datos, HTTP_X_REQUESTED_WITH='XMLHttpRequest')

    def test_se_envia_y_se_guarda_en_el_almacen_privado(self):
        with mock.patch('usuarios.views.avisar') as push:
            r = self.enviar()
        self.assertEqual(r.status_code, 200, r.content)
        m = Mensaje.objects.get()
        self.assertEqual((m.remitente, m.destinatario, m.audio_duracion), (self.ana, self.bob, 12))
        self.assertTrue(m.audio.name.startswith('chat_audios/') and m.audio.name.endswith('.m4a'))
        self.assertNotIn('nota', m.audio.name)                         # nombre nuevo (uuid), no el del teléfono
        self.assertEqual(m.audio.storage, Mensaje._meta.get_field('imagen').storage)  # el privado, como las fotos
        self.assertEqual(len(m.audio_onda), 48)
        self.assertEqual(m.resumen, 'Nota de voz (0:12)')
        self.assertEqual(push.call_args.args[2], '🎤 Nota de voz (0:12)')  # la notificación push

    def test_webm_tambien_vale(self):
        self.assertEqual(self.enviar(webm()).status_code, 200)
        self.assertTrue(Mensaje.objects.get().audio.name.endswith('.webm'))

    def test_se_ve_en_el_chat_de_los_dos(self):
        self.enviar(duracion='75')
        for quien in (self.ana, self.bob):
            self.client.force_login(quien)
            otro = 'bob' if quien == self.ana else 'ana'
            html = self.client.get(reverse('chat_usuario', args=[otro])).content.decode()
            self.assertIn('data-nota-voz', html)
            self.assertIn('1:15', html)
            self.assertEqual(html.count('uv-nv-barra'), 48)

    def test_lo_que_no_es_audio_se_rechaza(self):
        falso = SimpleUploadedFile('nota.m4a', b'MZ\x90\x00 esto es un programa', content_type='audio/mp4')
        r = self.enviar(falso)
        self.assertEqual((r.status_code, r.json()['error']), (400, 'Ese archivo no es una nota de voz.'))
        self.assertFalse(Mensaje.objects.exists())

    def test_limites_de_duracion_y_tamano(self):
        self.assertEqual(self.enviar(duracion='0.4').json()['error'], 'La nota de voz es demasiado corta.')
        self.assertEqual(self.enviar(duracion='200').json()['error'], 'Las notas de voz pueden durar como máximo 3 minutos.')
        self.assertEqual(self.enviar(duracion='nada').status_code, 400)
        self.assertEqual(self.enviar(mp4(tamano=3 * 1024 * 1024)).json()['error'], 'La nota de voz es demasiado grande.')
        self.assertEqual(self.enviar(duracion='180.6').status_code, 200)  # justo los 3 minutos sí
        self.assertEqual(Mensaje.objects.get().audio_duracion, 180)

    def test_la_onda_se_limpia(self):
        self.enviar(onda='<script>99999999999999999999999999999999999999999999999999999999999')
        self.assertEqual(Mensaje.objects.get().audio_onda, '9' * 48)
        Mensaje.objects.all().delete()
        self.enviar(onda='')
        self.assertEqual(Mensaje.objects.get().audio_onda, '3' * 48)     # sin onda: una plana

    def test_responder_a_una_nota(self):
        self.enviar()
        nota = Mensaje.objects.get()
        self.client.force_login(self.bob)
        self.client.post(reverse('chat_usuario', args=['ana']), {'contenido': 'jajaja', 'mensaje_respondido_id': nota.id},
                         HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        respuesta = Mensaje.objects.get(contenido='jajaja')
        self.assertEqual(respuesta.mensaje_respondido, nota)
        self.assertIn('Nota de voz (0:12)', self.client.get(reverse('chat_usuario', args=['ana'])).content.decode())

    def test_quien_no_es_su_amigo_no_puede_mandar(self):
        extrano = UsuarioForo.objects.create_user('extrano', password='x')
        self.client.force_login(extrano)
        self.client.post(self.url, {'audio': mp4(), 'audio_duracion': '5'}, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertFalse(Mensaje.objects.exists())

    def test_eliminar_para_todos_borra_el_audio(self):
        self.enviar()
        m = Mensaje.objects.get()
        almacen, nombre = m.audio.storage, m.audio.name
        self.assertTrue(almacen.exists(nombre))
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse('eliminar_mensaje', args=[m.id]))
        m.refresh_from_db()
        self.assertTrue(m.eliminado)
        self.assertFalse(m.audio)
        self.assertFalse(almacen.exists(nombre))                      # también del almacén

    def test_en_un_grupo(self):
        carla = UsuarioForo.objects.create_user('carla', password='x')
        grupo = Grupo.objects.create(nombre='Cálculo', creador=self.ana)
        for u in (self.ana, self.bob, carla):
            Integrante.objects.create(grupo=grupo, usuario=u)
        r = self.client.post(reverse('chat_grupo', args=[grupo.pk]), {'audio': mp4(), 'audio_duracion': '3', 'audio_onda': '5' * 48},
                             HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(Mensaje.objects.get().grupo, grupo)

    def test_al_denunciar_se_guarda_copia_de_sus_notas_de_voz(self):
        # bob le manda 2 notas a ana; ana lo denuncia: moderación las puede escuchar aunque bob las borre
        self.client.force_login(self.bob)
        url_bob = reverse('chat_usuario', args=['ana'])
        for _ in range(2):
            self.client.post(url_bob, {'audio': mp4(), 'audio_duracion': '4', 'audio_onda': '5' * 48}, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.client.force_login(self.ana)
        self.enviar()                                                     # la de ana no se copia
        r = self.client.post(reverse('denunciar_usuario', args=['bob']), {'motivo': 'acoso', 'detalle': 'Me insulta en audios'})
        self.assertEqual(r.status_code, 200, r.content)
        reporte = Reporte.objects.get()
        copias = PruebaReporte.objects.filter(reporte=reporte).exclude(audio='')
        self.assertEqual(copias.count(), 2)
        self.assertIn('bob: Nota de voz (0:04)', reporte.contenido_copia)
        # bob borra sus notas: las copias siguen
        self.client.force_login(self.bob)
        for m in Mensaje.objects.filter(remitente=self.bob):
            with self.captureOnCommitCallbacks(execute=True):
                self.client.post(reverse('eliminar_mensaje', args=[m.id]))
        for copia in copias:
            self.assertTrue(copia.audio.storage.exists(copia.audio.name))
        # denunciar otra vez no duplica las copias
        self.client.force_login(self.ana)
        self.client.post(reverse('denunciar_usuario', args=['bob']), {'motivo': 'acoso', 'detalle': 'Sigue'})
        self.assertEqual(PruebaReporte.objects.exclude(audio='').count(), 2)
        # moderación las escucha en su panel
        jefa = UsuarioForo.objects.create_user('jefa', password='x', rol=UsuarioForo.ROL_ADMIN)
        self.client.force_login(jefa)
        html = self.client.get(reverse('moderacion')).content.decode()
        self.assertIn('Sus notas de voz en esa conversación (2)', html)
        self.assertEqual(html.count('<audio controls'), 2)
