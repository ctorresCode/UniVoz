"""Bloquear / Denunciar desde la lista de chats (denuncia con texto largo y hasta 6 fotos de prueba)."""
import io
import shutil
from unittest import mock

from django.conf import settings
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from PIL import Image

from foro.models import PruebaReporte, Reporte
from usuarios.models import Mensaje, UsuarioForo


def tearDownModule():
    shutil.rmtree(settings.MEDIA_ROOT, ignore_errors=True)


def foto(nombre='captura.png'):
    buffer = io.BytesIO()
    Image.new('RGB', (30, 30), 'blue').save(buffer, 'PNG')
    return SimpleUploadedFile(nombre, buffer.getvalue(), content_type='image/png')


class DenunciaDesdeElChatTest(TestCase):
    def setUp(self):
        cache.clear()
        self.ana = UsuarioForo.objects.create_user('ana', password='x')
        self.acosador = UsuarioForo.objects.create_user('acosador', password='x')
        for a, b in ((self.ana, self.acosador), (self.acosador, self.ana)):
            a.seguidos.add(b)
        Mensaje.objects.create(remitente=self.acosador, destinatario=self.ana, contenido='te voy a buscar')
        Mensaje.objects.create(remitente=self.ana, destinatario=self.acosador, contenido='déjame en paz')
        self.url = reverse('denunciar_usuario', args=['acosador'])
        self.client.force_login(self.ana)

    def denunciar(self, fotos=0, **extra):
        datos = {'motivo': 'acoso', 'detalle': 'Me escribe todos los días. ' * 40, **extra}
        datos['prueba'] = [foto(f'c{i}.png') for i in range(fotos)]
        return self.client.post(self.url, datos)

    def test_denuncia_con_texto_largo_fotos_y_la_conversacion(self):
        r = self.denunciar(fotos=6)
        self.assertEqual(r.json()['mensaje'], 'Gracias por tu denuncia. El equipo la revisará pronto.')
        rep = Reporte.objects.get()
        self.assertEqual((rep.tipo, rep.motivo, rep.reportado, rep.reportante), ('usuario', 'acoso', self.acosador, self.ana))
        self.assertGreater(len(rep.detalle), 500)                       # texto largo (antes el máximo era 500)
        self.assertEqual(rep.pruebas.count(), 6)
        self.assertIn('acosador: te voy a buscar', rep.contenido_copia)  # los últimos mensajes, como prueba
        self.assertIn('ana: déjame en paz', rep.contenido_copia)

    def test_maximo_6_fotos_y_que_sean_imagenes(self):
        self.assertEqual(self.denunciar(fotos=7).status_code, 400)
        falsa = SimpleUploadedFile('virus.png', b'esto no es una imagen', content_type='image/png')
        self.assertEqual(self.client.post(self.url, {'motivo': 'acoso', 'detalle': 'x', 'prueba': [falsa]}).status_code, 400)
        self.assertFalse(Reporte.objects.exists())

    def test_las_pruebas_no_pasan_por_el_filtro_sexual(self):
        from foro import filtro_imagenes
        with mock.patch.object(filtro_imagenes, 'revisar_imagen', return_value=(filtro_imagenes.BLOQUEAR, {'porno': .99, 'hentai': 0})):
            self.assertEqual(self.denunciar(fotos=1).status_code, 200)  # una captura explícita es justo la prueba
        self.assertEqual(PruebaReporte.objects.count(), 1)

    def test_denunciar_otra_vez_suma_a_la_misma_y_vuelve_a_pendiente(self):
        self.denunciar(fotos=2)
        Reporte.objects.update(estado=Reporte.DESCARTADO, accion='descartar')
        self.client.post(self.url, {'motivo': 'violencia', 'detalle': 'Ahora me amenaza', 'prueba': [foto()]})
        rep = Reporte.objects.get()
        self.assertEqual((rep.estado, rep.motivo, rep.accion), (Reporte.PENDIENTE, 'violencia', ''))
        self.assertTrue(rep.detalle.startswith('Ahora me amenaza'))
        self.assertEqual(rep.pruebas.count(), 3)

    def test_bloquear_tambien(self):
        r = self.denunciar(bloquear='1')
        self.assertTrue(r.json()['bloqueado'])
        self.assertTrue(self.ana.bloqueados.filter(pk=self.acosador.pk).exists())

    def test_el_panel_muestra_las_pruebas_y_al_borrar_se_van_los_archivos(self):
        self.denunciar(fotos=2)
        admin = UsuarioForo.objects.create_user('jefa', password='x', rol=UsuarioForo.ROL_ADMIN)
        self.client.force_login(admin)
        html = self.client.get(reverse('moderacion')).content.decode()
        self.assertIn('Pruebas que adjuntó quien denuncia (2)', html)
        self.assertIn('pruebas_reportes/', html)
        prueba = PruebaReporte.objects.first()
        almacen, nombre = prueba.imagen.storage, prueba.imagen.name
        self.assertTrue(almacen.exists(nombre))
        Reporte.objects.all().delete()
        self.assertFalse(almacen.exists(nombre))

    def test_el_chat_ya_no_tiene_reportar_y_la_lista_si_tiene_opciones(self):
        html = self.client.get(reverse('chat_usuario', args=['acosador'])).content.decode()
        self.assertNotIn('data-reportar=', html)
        self.assertNotIn('data-msj-accion="reportar"', html)
        self.assertIn(f'data-chat-denunciar="{self.url}"', html)
        self.assertIn('data-chat-opciones', html)
        self.assertIn('id="dialogo-denuncia"', html)
