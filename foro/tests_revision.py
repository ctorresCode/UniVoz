"""Arreglos de la revisión de bugs de noviembre de 2026."""
import io
import os
import shutil

from django.conf import settings
from django.core.cache import cache
from django.core.files.base import ContentFile
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from PIL import Image

from foro.models import Notificacion
from juegos.models import Partida
from usuarios.models import Grupo, UsuarioForo


def tearDownModule():
    shutil.rmtree(settings.MEDIA_ROOT, ignore_errors=True)


class NotificacionesDeRetosTest(TestCase):
    """La página de notificaciones no hace una consulta más por cada reto de 0 mata 0."""

    def setUp(self):
        cache.clear()
        self.ana = UsuarioForo.objects.create_user('ana', password='Buena!123x')
        self.bob = UsuarioForo.objects.create_user('bob', password='Buena!123x')
        self.client.force_login(self.ana)

    def retos(self, n):
        for _ in range(n):
            p = Partida.objects.create(retador=self.bob, retado=self.ana, jugador_x=self.bob, jugador_o=self.ana)
            notif = Notificacion.objects.create(destinatario=self.ana, tipo=Notificacion.TIPO_RETO, partida=p)
            notif.actores.add(self.bob)

    def consultas(self):
        with CaptureQueriesContext(connection) as q:
            self.assertEqual(self.client.get(reverse('notificaciones')).status_code, 200)
        return len(q.captured_queries)

    def test_las_consultas_no_crecen_con_los_retos(self):
        self.retos(2)
        self.consultas()  # la primera visita llena la caché (universidades, contadores): no se cuenta
        Notificacion.objects.update(leido=False)
        con_dos = self.consultas()
        Notificacion.objects.update(leido=False)
        self.retos(6)
        Notificacion.objects.update(leido=False)
        self.assertEqual(self.consultas(), con_dos)


class FotoDeGrupoTest(TestCase):
    """Cuando el último integrante sale y el grupo se borra, su foto también."""

    def test_al_borrar_el_grupo_se_borra_su_foto(self):
        buffer = io.BytesIO()
        Image.new('RGB', (64, 64), 'blue').save(buffer, 'JPEG')
        grupo = Grupo.objects.create(nombre='Cálculo II', foto=ContentFile(buffer.getvalue(), name='g.jpg'))
        ruta = grupo.foto.path
        self.assertTrue(os.path.exists(ruta))
        with self.captureOnCommitCallbacks(execute=True):
            grupo.delete()
        self.assertFalse(os.path.exists(ruta))
