"""🎭 Publicar como “Anónimo de <universidad>”: nadie (salvo moderación) puede saber quién fue."""
import io
import shutil
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from foro import vivo
from foro.models import Hilo, Notificacion, Reporte, Respuesta
from usuarios.models import Mensaje, Universidad, UsuarioForo


def tearDownModule():
    shutil.rmtree(settings.MEDIA_ROOT, ignore_errors=True)


def foto():
    b = io.BytesIO()
    Image.new('RGB', (20, 20), 'green').save(b, 'PNG')
    return SimpleUploadedFile('f.png', b.getvalue(), content_type='image/png')


class AnonimoTest(TestCase):
    def setUp(self):
        cache.clear()
        self.uni = Universidad.objects.create(nombre='UNAPEC')
        hace_dias = timezone.now() - timedelta(days=5)
        self.secreta = UsuarioForo.objects.create_user('secretaxyz', password='x', universidad=self.uni, date_joined=hace_dias)
        self.otro = UsuarioForo.objects.create_user('curioso', password='x', date_joined=hace_dias)
        for a, b in ((self.otro, self.secreta), (self.secreta, self.otro)):
            a.seguidos.add(b)
        self.client.force_login(self.secreta)

    def publicar(self, texto='Me gusta alguien de mi clase de cálculo', **extra):
        return self.client.post(reverse('inicio'), {'contenido': texto, 'anonimo': '1', **extra}, HTTP_HX_REQUEST='true')

    def test_nadie_mas_puede_saber_quien_fue(self):
        vivo._cache_local['hasta'] = 0
        _, antes = vivo.eventos_recientes()
        with self.captureOnCommitCallbacks(execute=True):
            r = self.publicar(imagen=[foto()])
        self.assertEqual(r.status_code, 200)
        hilo = Hilo.objects.get()
        self.assertTrue(hilo.anonimo)
        self.assertNotIn('secretaxyz', hilo.titulo)
        # El aviso en vivo (público) no lleva el autor
        vivo._cache_local['hasta'] = 0
        eventos, _ = vivo.eventos_recientes()
        nuevo = next(e for e in eventos if e['seq'] > antes and e['table'] == 'foro_hilo')
        self.assertIsNone(nuevo['new']['autor_id'])
        # Respuesta + hilo enviado por chat, para revisar esas páginas también
        respuesta = Respuesta.objects.create(hilo=hilo, autor=self.otro, contenido='¿quién será?')
        Mensaje.objects.create(remitente=self.otro, destinatario=self.secreta, hilo_compartido=hilo, comparte_hilo=True)

        self.client.force_login(self.otro)
        paginas = {
            'tablón': reverse('inicio'),
            'hilo': reverse('detalle_hilo', args=[hilo.public_id]),
            'tarjeta': reverse('obtener_tarjeta_hilo', args=[hilo.id]),
            'comentario': reverse('detalle_respuesta', args=[respuesta.public_id]),
            'chat': reverse('chat_usuario', args=['secretaxyz']),
        }
        for nombre, url in paginas.items():
            html = self.client.get(url).content.decode()
            fuera_del_chat = html.replace('/mensajes/secretaxyz/', '').replace('>secretaxyz<', '')  # el chat ES con ella
            if nombre == 'chat':
                self.assertIn('Anónimo', html)
                self.assertNotIn('chat_imagenes', html)
            else:
                self.assertNotIn('secretaxyz', fuera_del_chat, nombre)
                self.assertIn('Anónimo', html, nombre)
        hilo_html = self.client.get(paginas['hilo']).content.decode()
        self.assertIn('Anónimo de UNAPEC', hilo_html)
        # Su carnet: ni el hilo, ni en el contador, ni la foto en la galería
        carnet = self.client.get(reverse('perfil_usuario', args=['secretaxyz']))
        self.assertNotContains(carnet, 'Me gusta alguien')
        self.assertEqual(carnet.context['perfil_usuario'].num_hilos, 0)
        self.assertEqual(list(self.client.get(reverse('imagenes_subidas_usuario', args=['secretaxyz'])).context['imagenes_subidas']), [])
        # “Personas que quizás conozcas”: darle like no te sugiere a la autora
        from usuarios.sugeridos import calcular
        hilo.likes.add(self.otro)
        self.otro.seguidos.remove(self.secreta)
        self.assertNotEqual(dict(calcular(self.otro)).get(self.secreta.pk), 'Les gustan cosas parecidas')

    def test_la_autora_si_sabe_que_es_suyo(self):
        self.publicar()
        hilo = Hilo.objects.get()
        self.assertContains(self.client.get(reverse('inicio')), 'Solo tú ves que es tuyo')
        self.assertContains(self.client.get(reverse('detalle_hilo', args=[hilo.public_id])), 'los comentarios que escribas aquí sí llevan tu nombre')
        self.assertContains(self.client.get(reverse('perfil_usuario', args=['secretaxyz'])), 'Me gusta alguien')

    def error(self, r):
        """El aviso rojo que ve en el tablón (cabecera HX-Trigger de htmx)."""
        self.assertEqual(r.status_code, 400)
        return r.headers.get('HX-Trigger', '')

    def test_reglas_para_que_no_se_use_para_hacer_dano(self):
        r = self.publicar('Oigan @curioso es un ...')
        self.assertIn('no pueden mencionar a nadie', self.error(r))
        nueva = UsuarioForo.objects.create_user('recien', password='x')
        self.client.force_login(nueva)
        self.assertIn('cuando tu cuenta tenga al menos un d', self.error(self.publicar()))
        self.client.force_login(self.secreta)
        from unittest import mock
        with mock.patch('foro.views.cuota_agotada', return_value=False):  # sin el límite general de 5 hilos/minuto
            for i in range(5):
                self.assertEqual(self.publicar(f'confesión {i}', idem_token=str(i)).status_code, 200)
            r = self.publicar('una más', idem_token='x')
        self.assertIn('Ya publicaste 5 veces como an', self.error(r))
        cache.clear()  # (el límite general del test no cuenta para lo siguiente)
        with mock.patch('foro.anonimo.is_ratelimited', return_value=True):
            self.assertIn('Ya publicaste 5 veces como an', self.error(self.publicar('otra', idem_token='y')))
        self.assertEqual(self.client.post(reverse('inicio'), {'contenido': 'con mi nombre sí'}, HTTP_HX_REQUEST='true').status_code, 200)
        self.assertFalse(Notificacion.objects.filter(tipo=Notificacion.TIPO_MENCION).exists())

    def test_editar_no_permite_meter_menciones(self):
        self.publicar()
        hilo = Hilo.objects.get()
        r = self.client.post(reverse('editar_hilo', args=[hilo.public_id]), {'contenido': 'ahora sí: @curioso'})
        self.assertContains(r, 'no pueden mencionar a nadie')
        hilo.refresh_from_db()
        self.assertNotIn('@curioso', hilo.contenido)

    def test_moderacion_si_ve_quien_fue(self):
        self.publicar()
        hilo = Hilo.objects.get()
        Reporte.objects.create(tipo=Reporte.TIPO_HILO, motivo='acoso', reportante=self.otro, reportado=self.secreta, hilo=hilo)
        jefa = UsuarioForo.objects.create_user('jefa', password='x', rol=UsuarioForo.ROL_ADMIN)
        self.client.force_login(jefa)
        html = self.client.get(reverse('moderacion')).content.decode()
        self.assertIn('Publicado como anónimo', html)
        self.assertIn('@secretaxyz', html)
