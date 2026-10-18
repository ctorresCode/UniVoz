from datetime import timedelta
from unittest import mock

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from foro.models import ActividadDiaria, ContadorDiario, Hilo, Respuesta, Sugerencia
from usuarios.models import Mensaje, Universidad, UsuarioForo

NAVEGADOR = {'HTTP_USER_AGENT': 'Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/130 Mobile Safari/537.36'}


class PanelEstadisticasTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.intec = Universidad.objects.create(nombre='INTEC')
        cls.uasd = Universidad.objects.create(nombre='UASD')
        cls.admin = UsuarioForo.objects.create_superuser('jefe', password='x')
        cls.mod = UsuarioForo.objects.create_user('mod', password='x', rol='staff')
        cls.ana = UsuarioForo.objects.create_user('ana', password='x', universidad=cls.intec)
        cls.bob = UsuarioForo.objects.create_user('bob', password='x', universidad=cls.uasd)

    def setUp(self):
        cache.clear()
        self.url = reverse('estadisticas')

    def test_solo_el_admin_lo_ve(self):
        self.assertEqual(self.client.get(self.url).status_code, 404)  # sin sesión: no existe
        for persona in (self.ana, self.mod):
            self.client.force_login(persona)
            self.assertEqual(self.client.get(self.url).status_code, 404)
            self.assertNotContains(self.client.get(reverse('inicio')), self.url)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.assertContains(self.client.get(reverse('inicio')), self.url)  # enlace en su menú

    def test_cifras(self):
        Hilo.objects.create(titulo='t', contenido='hola campus', autor=self.ana)
        Respuesta.objects.create(hilo=Hilo.objects.get(), autor=self.bob, contenido='r')
        Mensaje.objects.create(remitente=self.ana, destinatario=self.bob, contenido='klk')
        Sugerencia.objects.create(usuario=self.bob, contenido='idea')
        self.client.force_login(self.admin)
        c = self.client.get(self.url, {'dias': 7}).context
        self.assertEqual(c['dias'], 7)
        self.assertEqual(c['total'], 4)
        self.assertEqual(c['nuevos_hoy'], 4)
        self.assertEqual(c['participantes_periodo'], 2)  # ana y bob participaron
        self.assertEqual(c['dau'], 2)  # ana y bob participaron hoy (la visita del admin se anota al terminar la página)
        unis = {u['nombre']: u for u in c['universidades']}
        self.assertEqual((unis['INTEC']['usuarios'], unis['INTEC']['hilos']), (1, 1))
        self.assertEqual(unis['UASD']['usuarios'], 1)
        self.assertEqual(dict((n, p) for n, p, _ in c['contenido'])['Mensajes privados'], 1)
        self.assertEqual(c['top_usuarios'][0]['total'], 2)
        self.assertEqual(c['activacion'], 50)  # 2 de 4 nuevos participaron en su primera semana
        self.assertIsNotNone(c['pico'])

    def test_barras_con_numeros_que_css_entiende(self):
        import re
        UsuarioForo.objects.create_user('caro', password='x', universidad=self.intec)
        self.client.force_login(self.admin)
        html = self.client.get(self.url).content.decode()
        self.assertRegex(html, r'height:max\(100\.0%')  # no «100,0%» (formato español), que CSS ignora
        self.assertRegex(html, r'width:\d+\.\d%')
        self.assertFalse(re.search(r'(height:max\(|width:)\d+,\d', html))

    def test_periodo_invalido_usa_30_dias(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(self.url, {'dias': 'x'}).context['dias'], 30)
        self.assertEqual(self.client.get(self.url, {'dias': 500}).context['dias'], 30)

    def test_retencion_cuenta_a_quien_vuelve(self):
        hace_2_semanas = timezone.now() - timedelta(days=14)
        UsuarioForo.objects.filter(pk=self.ana.pk).update(date_joined=hace_2_semanas)
        ActividadDiaria.objects.create(usuario=self.ana, fecha=timezone.localdate() - timedelta(days=7))
        self.client.force_login(self.admin)
        cohortes = self.client.get(self.url).context['cohortes']
        con_ana = [c for c in cohortes if c['tamano']]
        self.assertTrue(any(100 in [v for v in c['celdas'] if v is not None] for c in con_ana))


class RegistroDeActividadTest(TestCase):
    def setUp(self):
        cache.clear()

    def test_una_entrada_por_persona_y_dia(self):
        ana = UsuarioForo.objects.create_user('ana', password='x')
        self.client.force_login(ana)
        for _ in range(3):
            self.client.get(reverse('inicio'), **NAVEGADOR)
        self.assertEqual(ActividadDiaria.objects.filter(usuario=ana, fecha=timezone.localdate()).count(), 1)

    def test_visitantes_sin_cuenta_y_su_origen(self):
        self.client.get('/', HTTP_REFERER='https://l.instagram.com/?u=x', **NAVEGADOR)
        self.client.get('/', HTTP_REFERER='https://l.instagram.com/?u=x', **NAVEGADOR)  # misma persona: cuenta 1
        hoy = timezone.localdate()
        self.assertEqual(ContadorDiario.objects.get(fecha=hoy, clave='visitantes').valor, 1)
        self.assertEqual(ContadorDiario.objects.get(fecha=hoy, clave='origen:Instagram').valor, 1)
        self.assertEqual(self.client.cookies['uv_origen'].value, 'Instagram')

    def test_utm_source_y_sin_referencia(self):
        from foro.actividad import DIRECTO
        otro = self.client_class()
        otro.get('/?utm_source=tiktok', **NAVEGADOR)
        tercero = self.client_class()
        tercero.get('/', **NAVEGADOR)
        hoy = timezone.localdate()
        self.assertEqual(ContadorDiario.objects.get(fecha=hoy, clave='origen:TikTok').valor, 1)
        self.assertEqual(ContadorDiario.objects.get(fecha=hoy, clave=f'origen:{DIRECTO}').valor, 1)

    def test_robots_y_vistas_previas_no_cuentan(self):
        for agente in ('WhatsApp/2.23', 'Googlebot/2.1', 'facebookexternalhit/1.1', ''):
            self.client_class().get('/', HTTP_USER_AGENT=agente)
        self.assertFalse(ContadorDiario.objects.exists())

    def test_el_registro_guarda_el_origen(self):
        from usuarios.models import Universidad
        uni = Universidad.objects.create(nombre='PUCMM')
        self.client.get('/', HTTP_REFERER='https://www.google.com/', **NAVEGADOR)
        self.client.post(reverse('registro'), {
            'username': 'nueva', 'universidad': uni.pk, 'password1': 'Clave-Segura-123', 'password2': 'Clave-Segura-123',
            'mayor_edad': 'on', 'consentimiento': 'on',
        }, **NAVEGADOR)
        self.assertEqual(UsuarioForo.objects.get(username='nueva').origen, 'Google')

    def test_fotos_bloqueadas_se_cuentan(self):
        import io
        from django.core.files.uploadedfile import SimpleUploadedFile
        from PIL import Image
        from foro import filtro_imagenes
        from foro.utils import procesar_imagenes
        b = io.BytesIO(); Image.new('RGB', (50, 50)).save(b, 'JPEG')
        with mock.patch.object(filtro_imagenes, 'analizar', return_value={'dibujo': 0, 'hentai': 0, 'normal': 0, 'porno': 0.99, 'sexy': 0}):
            procesar_imagenes([SimpleUploadedFile('x.jpg', b.getvalue())])
        self.assertEqual(ContadorDiario.objects.get(clave='fotos_bloqueadas').valor, 1)
