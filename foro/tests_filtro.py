import io
import shutil
from unittest import mock

from django.conf import settings
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from PIL import Image

from foro import filtro_imagenes
from foro.models import Hilo, Reporte
from usuarios.models import Mensaje, Sticker, UsuarioForo


def tearDownModule():
    shutil.rmtree(settings.MEDIA_ROOT, ignore_errors=True)


def foto(color='green', formato='JPEG'):
    buffer = io.BytesIO()
    Image.new('RGB', (300, 200), color).save(buffer, formato)
    return SimpleUploadedFile(f'foto.{formato.lower()}', buffer.getvalue())


def probabilidades(porno=0.0, hentai=0.0):
    resto = max(0.0, 1 - porno - hentai)
    return {'dibujo': 0.0, 'hentai': hentai, 'normal': resto, 'porno': porno, 'sexy': 0.0}


def simular(porno=0.0, hentai=0.0):
    """Hace que el filtro "vea" una foto con esas probabilidades (sin usar fotos reales explícitas)."""
    return mock.patch.object(filtro_imagenes, 'analizar', return_value=probabilidades(porno, hentai))


class ModeloRealTest(TestCase):
    def test_carga_y_deja_pasar_fotos_normales(self):
        for color in ('green', 'white', (200, 160, 130)):
            img = Image.new('RGB', (640, 480), color)
            decision, p = filtro_imagenes.revisar_imagen(img)
            self.assertIsNotNone(p, 'el modelo debe cargarse')
            self.assertAlmostEqual(sum(p.values()), 1, places=3)
            self.assertEqual(decision, filtro_imagenes.PERMITIR)

    def test_png_con_transparencia(self):
        img = Image.new('RGBA', (300, 300), (0, 0, 0, 0))
        self.assertIsNotNone(filtro_imagenes.analizar(img))

    def test_decidir(self):
        self.assertEqual(filtro_imagenes.decidir(probabilidades(porno=0.95)), filtro_imagenes.BLOQUEAR)
        self.assertEqual(filtro_imagenes.decidir(probabilidades(hentai=0.91)), filtro_imagenes.BLOQUEAR)
        self.assertEqual(filtro_imagenes.decidir(probabilidades(porno=0.7)), filtro_imagenes.REVISAR)
        self.assertEqual(filtro_imagenes.decidir(probabilidades(porno=0.3)), filtro_imagenes.PERMITIR)
        self.assertEqual(filtro_imagenes.decidir(None), filtro_imagenes.PERMITIR)  # sin modelo no se bloquea
        sexy = {'dibujo': 0, 'hentai': 0.01, 'normal': 0.02, 'porno': 0.02, 'sexy': 0.95}
        self.assertEqual(filtro_imagenes.decidir(sexy), filtro_imagenes.PERMITIR)


class FiltroEnSubidasTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.ana = UsuarioForo.objects.create_user('ana', password='x')
        cls.bob = UsuarioForo.objects.create_user('bob', password='x')
        cls.ana.seguidos.add(cls.bob)
        cls.bob.seguidos.add(cls.ana)

    def setUp(self):
        cache.clear()
        self.client.force_login(self.ana)

    def test_hilo_con_foto_explicita_no_se_publica(self):
        with simular(porno=0.97):
            r = self.client.post(reverse('inicio'), {'contenido': 'hola', 'imagen': [foto()]}, HTTP_HX_REQUEST='true')
        self.assertEqual(r.status_code, 400)
        self.assertIn('parece contenido sexual', r['HX-Trigger'])
        self.assertFalse(Hilo.objects.exists())

    def test_hilo_dudoso_se_publica_y_va_a_moderacion(self):
        with simular(porno=0.72), self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse('inicio'), {'contenido': 'playa', 'imagen': [foto()]}, HTTP_HX_REQUEST='true')
        hilo = Hilo.objects.get()
        self.assertTrue(hilo.activo)
        reporte = Reporte.objects.get()
        self.assertEqual((reporte.tipo, reporte.motivo, reporte.reportante, reporte.reportado, reporte.hilo),
                         ('hilo', 'sexual', None, self.ana, hilo))
        self.assertIn('72%', reporte.detalle)
        mod = UsuarioForo.objects.create_user('mod', password='x', rol='staff')
        self.client.force_login(mod)
        self.assertContains(self.client.get(reverse('moderacion')), 'Filtro automático')

    def test_hilo_normal_no_genera_nada(self):
        self.client.post(reverse('inicio'), {'contenido': 'normal', 'imagen': [foto()]}, HTTP_HX_REQUEST='true')
        self.assertTrue(Hilo.objects.get().imagen)
        self.assertFalse(Reporte.objects.exists())

    def test_editar_hilo_con_foto_explicita(self):
        hilo = Hilo.objects.create(titulo='t', contenido='c', autor=self.ana)
        with simular(hentai=0.93):
            r = self.client.post(reverse('editar_hilo', args=[hilo.public_id]), {'contenido': 'c', 'imagen': foto()})
        self.assertContains(r, 'parece contenido sexual')
        hilo.refresh_from_db()
        self.assertFalse(hilo.imagen)

    def test_foto_de_perfil(self):
        with simular(porno=0.99):
            r = self.client.post(reverse('actualizar_avatar'), {'avatar': foto()})
        self.assertEqual(r.status_code, 400)
        self.ana.refresh_from_db()
        self.assertFalse(self.ana.avatar)
        with simular(porno=0.65), self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.client.post(reverse('actualizar_avatar'), {'avatar': foto()}).status_code, 200)
        reporte = Reporte.objects.get()
        self.assertEqual((reporte.tipo, reporte.reportado, reporte.reportante), ('usuario', self.ana, None))

    def test_editar_perfil_rechazado_no_muestra_la_foto_rota(self):
        with simular(porno=0.99):
            r = self.client.post(reverse('editar_perfil', args=['ana']),
                                 {'username': 'ana', 'descripcion': '', 'avatar': foto()})
        self.assertContains(r, 'parece contenido sexual')
        self.assertFalse(r.context['form'].instance.avatar)  # se enseña la que tenía (ninguna)
        self.ana.refresh_from_db()
        self.assertFalse(self.ana.avatar)

    def test_chat_bloquea_lo_explicito_pero_no_manda_fotos_privadas_a_revision(self):
        chat = reverse('chat_usuario', args=['bob'])
        with self.settings(VAPID_PRIVATE_KEY=''):
            with simular(porno=0.96):
                self.client.post(chat, {'imagen': [foto()], 'contenido': 'mira'})
            self.assertFalse(Mensaje.objects.exists())
            with simular(porno=0.75):
                self.client.post(chat, {'imagen': [foto()], 'contenido': 'mira'})
        self.assertTrue(Mensaje.objects.get().imagen)
        self.assertFalse(Reporte.objects.exists())

    def test_stickers(self):
        with simular(porno=0.95):
            r = self.client.post(reverse('crear_sticker'), {'imagen': foto(formato='PNG')})
        self.assertEqual(r.status_code, 400)
        self.assertFalse(Sticker.objects.exists())
        self.assertEqual(self.client.post(reverse('crear_sticker'), {'imagen': foto(formato='PNG')}).status_code, 201)
        self.assertTrue(Sticker.objects.exists())

    def test_si_el_modelo_falla_las_subidas_siguen_funcionando(self):
        with mock.patch.object(filtro_imagenes, 'analizar', return_value=None):
            self.client.post(reverse('inicio'), {'contenido': 'sin filtro', 'imagen': [foto()]}, HTTP_HX_REQUEST='true')
        self.assertTrue(Hilo.objects.get().imagen)
