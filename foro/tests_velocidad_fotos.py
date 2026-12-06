"""Fotos rápidas: las capturas PNG sin transparencia se guardan en JPG y la foto del hilo se pide enseguida."""
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from PIL import Image

from foro.models import Hilo
from usuarios.models import UsuarioForo
from foro.utils import limpiar_imagen


def png(modo='RGB', color=(30, 90, 200), tamano=(40, 30)):
    b = BytesIO()
    Image.new(modo, tamano, color).save(b, format='PNG')
    return SimpleUploadedFile('captura.png', b.getvalue(), content_type='image/png')


class PngAJpgTest(TestCase):
    def test_png_sin_transparencia_se_guarda_en_jpg(self):
        limpio = limpiar_imagen(png())
        self.assertTrue(limpio.name.endswith('.jpg'))
        self.assertEqual(Image.open(BytesIO(limpio.read())).format, 'JPEG')

    def test_png_con_canal_alfa_pero_todo_opaco_tambien(self):
        self.assertTrue(limpiar_imagen(png('RGBA', (30, 90, 200, 255))).name.endswith('.jpg'))

    def test_png_con_transparencia_sigue_en_png(self):
        b = BytesIO()
        img = Image.new('RGBA', (40, 30), (30, 90, 200, 255))
        img.putpixel((0, 0), (0, 0, 0, 0))
        img.save(b, format='PNG')
        limpio = limpiar_imagen(SimpleUploadedFile('sticker.png', b.getvalue(), content_type='image/png'))
        self.assertTrue(limpio.name.endswith('.png'))


class FotoDelHiloTest(TestCase):
    def setUp(self):
        self.yo = UsuarioForo.objects.create_user(username='lector', password='x')
        self.client.force_login(self.yo)
        self.hilo = Hilo.objects.create(autor=self.yo, contenido='con foto', imagen='hilos/imagenes/a.jpg')

    def test_en_el_hilo_la_foto_se_pide_enseguida_y_tiene_recuadro_mientras_carga(self):
        r = self.client.get(reverse('detalle_hilo', args=[self.hilo.public_id]))
        self.assertContains(r, 'fetchpriority="high"')
        self.assertContains(r, 'uv-foto-cargando')
        self.assertNotContains(r, '{#')  # ningún comentario de plantilla se cuela en la página
        self.assertNotContains(r, 'Mosaico de 1 a 4')

    def test_en_el_tablon_las_fotos_siguen_esperando_su_turno(self):
        r = self.client.get(reverse('inicio'))
        self.assertNotContains(r, 'fetchpriority="high"')
        self.assertNotContains(r, 'Mosaico de 1 a 4')
