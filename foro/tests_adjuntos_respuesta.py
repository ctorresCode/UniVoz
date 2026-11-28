"""Foto o sticker en las respuestas de los hilos (foro/adjuntos_respuesta.py)."""
import io
import os
import shutil

from django.conf import settings
from django.core.cache import cache
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from PIL import Image

from foro.models import Hilo, Notificacion, Reporte, Respuesta
from foro.tests_filtro import simular
from usuarios.models import Sticker, UsuarioForo


def tearDownModule():
    shutil.rmtree(settings.MEDIA_ROOT, ignore_errors=True)


def foto(lado=(2400, 1600)):
    buffer = io.BytesIO()
    Image.new('RGB', lado, (30, 140, 90)).save(buffer, 'JPEG')
    return SimpleUploadedFile('foto.jpg', buffer.getvalue(), content_type='image/jpeg')


def webp():
    buffer = io.BytesIO()
    Image.new('RGBA', (512, 512), (255, 0, 0, 255)).save(buffer, 'WEBP')
    return ContentFile(buffer.getvalue(), name='s.webp')


class AdjuntosRespuestaTest(TestCase):
    def setUp(self):
        cache.clear()
        self.ana = UsuarioForo.objects.create_user('ana', password='Buena!123x')
        self.bob = UsuarioForo.objects.create_user('bob', password='Buena!123x')
        self.hilo = Hilo.objects.create(titulo='t', contenido='¿Qué profe recomiendan?', autor=self.ana)
        self.url = reverse('detalle_hilo', args=[self.hilo.public_id])
        self.client.force_login(self.bob)

    def responder(self, datos, porno=0.0, url=None):
        with simular(porno=porno), self.captureOnCommitCallbacks(execute=True):
            return self.client.post(url or self.url, datos)

    def test_foto_sola_sin_texto(self):
        self.responder({'contenido': '', 'imagen': foto()})
        r = Respuesta.objects.get()
        self.assertEqual(r.contenido, '')
        self.assertTrue(r.imagen)
        with Image.open(r.imagen.path) as img:
            self.assertEqual(max(img.size), 1600)  # se achica
        self.assertEqual(r.resumen, 'Foto')
        html = self.client.get(self.url).content.decode()
        self.assertIn(r.imagen.url, html)

    def test_foto_con_texto(self):
        self.responder({'contenido': 'Mira el horario', 'imagen': foto()})
        r = Respuesta.objects.get()
        self.assertEqual((r.contenido, bool(r.imagen)), ('Mira el horario', True))

    def test_foto_sexual_se_rechaza(self):
        self.responder({'contenido': 'x', 'imagen': foto()}, porno=0.97)
        self.assertFalse(Respuesta.objects.exists())

    def test_foto_dudosa_se_publica_y_va_al_staff(self):
        self.responder({'contenido': '', 'imagen': foto()}, porno=0.7)
        r = Respuesta.objects.get()
        rep = Reporte.objects.get()
        self.assertEqual((rep.tipo, rep.respuesta, rep.reportado, rep.reportante), (Reporte.TIPO_COMENTARIO, r, self.bob, None))
        from foro.panel_moderacion import _imagenes
        self.assertEqual(_imagenes(rep), [r.imagen.url])

    def test_sin_texto_ni_adjunto_no_se_publica(self):
        self.responder({'contenido': '   '})
        self.assertFalse(Respuesta.objects.exists())

    def test_sticker_de_univoz(self):
        self.responder({'contenido': '', 'sticker_univoz': 'diache'})
        r = Respuesta.objects.get()
        self.assertEqual((r.sticker_univoz, r.resumen), ('diache', 'Sticker'))
        self.assertIn('stickers/diache.webp', self.client.get(self.url).content.decode())
        notif = Notificacion.objects.get(destinatario=self.ana)  # avisa igual a la dueña del hilo
        self.assertEqual(notif.respuesta, r)

    def test_sticker_inventado_no(self):
        self.responder({'contenido': '', 'sticker_univoz': '../../secreto'})
        self.assertFalse(Respuesta.objects.exists())

    def test_sticker_con_foto_gana_el_sticker(self):
        self.responder({'contenido': 'jaja', 'sticker_univoz': 'jajaja', 'imagen': foto()})
        r = Respuesta.objects.get()
        self.assertEqual((r.contenido, r.sticker_univoz, bool(r.imagen)), ('jaja', 'jajaja', False))

    def test_mi_sticker_se_copia_en_publico(self):
        s = Sticker.objects.create(propietario=self.bob, imagen=webp())
        self.responder({'contenido': '', 'sticker_id': str(s.pk)})
        r = Respuesta.objects.get()
        self.assertTrue(r.sticker_imagen)
        self.assertNotEqual(r.sticker_imagen.name, s.imagen.name)  # una copia, no el del chat
        self.assertTrue(r.sticker_imagen.name.startswith('stickers_respuestas/'))
        # quitarlo de “Mis stickers” no rompe la respuesta
        s.delete()
        self.assertTrue(os.path.exists(r.sticker_imagen.path))

    def test_no_se_puede_usar_el_sticker_de_otro(self):
        s = Sticker.objects.create(propietario=self.ana, imagen=webp())
        self.responder({'contenido': '', 'sticker_id': str(s.pk)})
        self.assertFalse(Respuesta.objects.exists())

    def test_mi_sticker_sexual_no_se_publica(self):
        s = Sticker.objects.create(propietario=self.bob, imagen=webp())
        self.responder({'contenido': '', 'sticker_id': str(s.pk)}, porno=0.95)
        self.assertFalse(Respuesta.objects.exists())

    def test_responder_a_un_comentario_con_foto(self):
        padre = Respuesta.objects.create(hilo=self.hilo, autor=self.ana, contenido='Yo tuve a Pérez')
        self.responder({'contenido': '', 'imagen': foto()}, url=reverse('detalle_respuesta', args=[padre.public_id]))
        hija = Respuesta.objects.get(respuesta_padre=padre)
        self.assertTrue(hija.imagen)
        self.assertIn(hija.imagen.url, self.client.get(reverse('detalle_respuesta', args=[padre.public_id])).content.decode())

    def test_borrar_la_respuesta_borra_la_foto(self):
        self.responder({'contenido': '', 'imagen': foto()})
        r = Respuesta.objects.get()
        ruta = r.imagen.path
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse('eliminar_respuesta', args=[r.public_id]))
        self.assertFalse(os.path.exists(ruta))

    def test_reportar_respuesta_sin_texto_guarda_lo_que_es(self):
        self.responder({'contenido': '', 'sticker_univoz': 'klk'})
        r = Respuesta.objects.get()
        self.client.force_login(self.ana)
        self.client.post(reverse('reportar_respuesta', args=[r.public_id]), {'motivo': 'spam'})
        self.assertEqual(Reporte.objects.get().contenido_copia, 'Sticker')

    def test_la_caja_tiene_foto_y_stickers(self):
        Sticker.objects.create(propietario=self.bob, imagen=webp())
        html = self.client.get(self.url).content.decode()
        self.assertIn('enctype="multipart/form-data"', html)
        self.assertIn('data-sticker-univoz="klk"', html)
        self.assertIn('data-sticker-id=', html)

    def test_sin_cuenta_se_ve_la_foto(self):
        self.responder({'contenido': '', 'imagen': foto()})
        self.client.logout()
        html = self.client.get(self.url).content.decode()
        self.assertIn(Respuesta.objects.get().imagen.url, html)


class EditarRespuestaTest(TestCase):
    """Su autor la edita los primeros 15 minutos (texto y foto); queda la marca “editado”."""

    def setUp(self):
        cache.clear()
        self.ana = UsuarioForo.objects.create_user('ana', password='Buena!123x')
        self.bob = UsuarioForo.objects.create_user('bob', password='Buena!123x')
        self.hilo = Hilo.objects.create(titulo='t', contenido='hilo', autor=self.ana)
        self.r = Respuesta.objects.create(hilo=self.hilo, autor=self.bob, contenido='el profe Pérez es buenísimo')
        self.url = reverse('editar_respuesta', args=[self.r.public_id])
        self.client.force_login(self.bob)

    def editar(self, datos, porno=0.0):
        with simular(porno=porno), self.captureOnCommitCallbacks(execute=True):
            return self.client.post(self.url, datos, HTTP_X_REQUESTED_WITH='XMLHttpRequest')

    def test_editar_el_texto(self):
        self.assertEqual(self.editar({'contenido': 'el profe Pérez es muy bueno'}).status_code, 200)
        self.r.refresh_from_db()
        self.assertEqual((self.r.contenido, self.r.editado), ('el profe Pérez es muy bueno', True))
        html = self.client.get(reverse('detalle_hilo', args=[self.hilo.public_id])).content.decode()
        self.assertIn('(editado)', html)

    def test_despues_de_15_minutos_no(self):
        from datetime import timedelta
        from django.utils import timezone
        Respuesta.objects.filter(pk=self.r.pk).update(fecha_creacion=timezone.now() - timedelta(minutes=16))
        r = self.editar({'contenido': 'un insulto'})
        self.assertEqual(r.status_code, 400)
        self.r.refresh_from_db()
        self.assertEqual(self.r.contenido, 'el profe Pérez es buenísimo')
        html = self.client.get(reverse('detalle_hilo', args=[self.hilo.public_id])).content.decode()
        self.assertNotIn('data-editar-respuesta', html)  # ni sale el botón

    def test_otra_persona_no_puede_ni_la_duena_del_hilo(self):
        self.client.force_login(self.ana)
        self.assertEqual(self.editar({'contenido': 'cambiado'}).status_code, 404)
        self.r.refresh_from_db()
        self.assertFalse(self.r.editado)

    def test_no_se_puede_dejar_vacia(self):
        self.assertEqual(self.editar({'contenido': '  '}).status_code, 400)

    def test_poner_quitar_y_cambiar_la_foto(self):
        self.editar({'contenido': '', 'imagen': foto()})
        self.r.refresh_from_db()
        primera = self.r.imagen.path
        self.editar({'contenido': '', 'imagen': foto()})
        self.r.refresh_from_db()
        self.assertFalse(os.path.exists(primera))  # la vieja se borra
        segunda = self.r.imagen.path
        self.assertEqual(self.editar({'contenido': '', 'quitar_foto': '1'}).status_code, 400)  # quedaría vacía
        self.editar({'contenido': 'mejor sin foto', 'quitar_foto': '1'})
        self.r.refresh_from_db()
        self.assertFalse(self.r.imagen)
        self.assertFalse(os.path.exists(segunda))

    def test_foto_sexual_al_editar_se_rechaza(self):
        self.assertEqual(self.editar({'contenido': 'x', 'imagen': foto()}, porno=0.97).status_code, 400)
        self.r.refresh_from_db()
        self.assertFalse(self.r.imagen)

    def test_foto_dudosa_al_editar_va_al_staff(self):
        self.editar({'contenido': 'x', 'imagen': foto()}, porno=0.7)
        self.assertEqual(Reporte.objects.get().respuesta, self.r)

    def test_sticker_sin_texto_se_puede_editar_y_queda_el_sticker(self):
        s = Respuesta.objects.create(hilo=self.hilo, autor=self.bob, contenido='', sticker_univoz='klk')
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post(reverse('editar_respuesta', args=[s.public_id]), {'contenido': 'jaja', 'imagen': foto()})
        self.assertEqual(r.status_code, 200)
        s.refresh_from_db()
        self.assertEqual((s.contenido, s.sticker_univoz, bool(s.imagen)), ('jaja', 'klk', False))
