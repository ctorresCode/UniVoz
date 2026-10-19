"""Rendimiento de páginas (oct-2026): comentarios por tandas y JavaScript común en archivos cacheables."""
import re

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from foro.models import Hilo, Respuesta
from foro.views import COMENTARIOS_POR_TANDA as N
from usuarios.models import UsuarioForo


class ComentariosPorTandasTest(TestCase):
    def setUp(self):
        cache.clear()
        self.ana = UsuarioForo.objects.create_user('ana', password='x')
        self.client.force_login(self.ana)
        self.hilo = Hilo.objects.create(titulo='t', contenido='viral', autor=self.ana)
        self.ids = [Respuesta.objects.create(hilo=self.hilo, autor=self.ana, contenido=f'c{i:03d}').id for i in range(75)]
        self.url = reverse('detalle_hilo', args=[self.hilo.public_id])

    def ids_en(self, r):
        return [int(x) for x in re.findall(r'id="respuesta-(\d+)"', r.content.decode())]

    def test_carga_los_mas_recientes_y_el_total(self):
        r = self.client.get(self.url)
        self.assertEqual(self.ids_en(r), self.ids[-N:])                  # los 30 últimos, en orden de conversación
        self.assertContains(r, f'Ver {75 - N} comentarios anteriores')
        self.assertContains(r, '<span id="contador-respuestas-total">75</span>')

    def test_ver_anteriores_hasta_el_principio(self):
        vistos = self.ids_en(self.client.get(self.url))
        cursor = vistos[0]
        while True:
            r = self.client.get(self.url, {'antes': cursor}, HTTP_HX_REQUEST='true')
            tanda = self.ids_en(r)
            self.assertNotIn('<html', r.content.decode())               # solo la tanda, no la página entera
            vistos = tanda + vistos
            if 'respuestas-anteriores' not in r.content.decode():
                break
            cursor = tanda[0]
        self.assertEqual(vistos, self.ids)                              # todos, sin repetir ni saltarse ninguno
        self.assertContains(self.client.get(self.url, {'antes': self.ids[N]}, HTTP_HX_REQUEST='true'), 'Ver 0', count=0)

    def test_tu_comentario_nuevo_se_ve_al_volver(self):
        r = self.client.post(self.url, {'contenido': 'MI COMENTARIO NUEVO'}, follow=True)
        self.assertContains(r, 'MI COMENTARIO NUEVO')
        self.assertContains(r, '<span id="contador-respuestas-total">76</span>')

    def test_pocos_comentarios_sin_boton(self):
        Respuesta.objects.filter(id__in=self.ids[:-5]).delete()
        r = self.client.get(self.url)
        self.assertEqual(len(self.ids_en(r)), 5)
        self.assertNotContains(r, 'respuestas-anteriores')

    def test_respuestas_de_un_comentario_tambien_por_tandas(self):
        padre = Respuesta.objects.get(id=self.ids[0])
        hijas = [Respuesta.objects.create(hilo=self.hilo, autor=self.ana, respuesta_padre=padre, contenido=f'h{i}').id for i in range(40)]
        url = reverse('detalle_respuesta', args=[padre.public_id])
        r = self.client.get(url)
        self.assertEqual(self.ids_en(r)[-N:], hijas[-N:])
        self.assertContains(r, f'Ver {40 - N} comentarios anteriores')
        resto = self.client.get(url, {'antes': hijas[-N]}, HTTP_HX_REQUEST='true')
        self.assertEqual(self.ids_en(resto), hijas[:40 - N])


class JavascriptComunTest(TestCase):
    def test_va_en_archivos_cacheables(self):
        ana = UsuarioForo.objects.create_user('ana', password='x')
        self.client.force_login(ana)
        html = self.client.get(reverse('inicio')).content.decode()
        for archivo in ('js/vivo.js', 'js/comun.js', 'js/estado.js'):
            self.assertRegex(html, rf'<script src="/static/{archivo}', archivo)
        self.assertNotIn('window.getVivo = function', html)             # ya no va escrito en la página
        self.assertIn('notificacionesUrl', html)                        # la configuración sí (lleva datos de Django)
        self.client.logout()
        anonimo = self.client.get(reverse('login')).content.decode()
        self.assertIn('js/comun.js', anonimo)                           # mostrarToast, etc. también sin sesión
        self.assertNotIn('js/estado.js', anonimo)
