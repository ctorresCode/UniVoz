"""Estilo del carnet: colores y dibujitos del carnet y de la página de perfil (usuarios/estilo_carnet.py)."""
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from usuarios import estilo_carnet
from usuarios.models import UsuarioForo


class EstiloCarnetTest(TestCase):
    def setUp(self):
        cache.clear()
        self.ana = UsuarioForo.objects.create_user('ana', password='Buena!123x')
        self.bob = UsuarioForo.objects.create_user('bob', password='Buena!123x')

    def test_sin_elegir_queda_como_siempre(self):
        c = estilo_carnet.clases(self.ana)
        self.assertEqual((c['arriba'], c['patron'], c['cuerpo'], c['pagina']), ('', 'uv-pat uv-pat-puntos', 'uv-cuerpo-blanco', ''))
        self.assertEqual(c['numeros'], estilo_carnet.NUMEROS_NORMALES)

    def test_guardar_y_verlo_en_el_carnet(self):
        self.client.force_login(self.ana)
        r = self.client.post(reverse('estilo_carnet'), {'arriba': 'coral', 'patron': 'ondas', 'cuerpo': 'crema',
                                                         'fondo': 'menta', 'fondo_patron': 'rayas', 'juego': '1'})
        self.assertRedirects(r, reverse('perfil_usuario', args=['ana']))
        self.ana.refresh_from_db()
        self.assertEqual((self.ana.carnet_arriba, self.ana.carnet_patron, self.ana.carnet_cuerpo, self.ana.carnet_fondo,
                          self.ana.carnet_fondo_patron, self.ana.carnet_numeros_juego), ('coral', 'ondas', 'crema', 'menta', 'rayas', True))
        self.client.force_login(self.bob)  # lo ve cualquiera que entre a su carnet
        html = self.client.get(reverse('perfil_usuario', args=['ana'])).content.decode()
        for clase in ('uv-arriba-coral', 'uv-pat-ondas uv-pat-claro', 'uv-cuerpo-crema', 'uv-num-coral', 'uv-pag-menta uv-pagpat-rayas', 'uv-marca-clara'):
            self.assertIn(clase, html)

    def test_valores_inventados_se_ignoran(self):
        self.client.force_login(self.ana)
        self.client.post(reverse('estilo_carnet'), {'arriba': '<script>', 'patron': 'x', 'cuerpo': 'negro', 'fondo': 'url(http://malo)'})
        self.ana.refresh_from_db()
        self.assertEqual((self.ana.carnet_arriba, self.ana.carnet_patron, self.ana.carnet_cuerpo, self.ana.carnet_fondo), ('uni', 'puntos', 'blanco', 'papel'))

    def test_a_juego_con_la_universidad(self):
        from usuarios.models import Universidad
        self.ana.universidad = Universidad.objects.create(nombre='UNAPEC')
        self.ana.carnet_numeros_juego = True
        self.ana.save()
        from foro.templatetags.univoz import uni_color
        self.assertEqual(estilo_carnet.clases(self.ana)['numeros'], [uni_color(self.ana.universidad)] * 3)

    def test_solo_con_sesion_y_por_post(self):
        self.assertEqual(self.client.post(reverse('estilo_carnet'), {'arriba': 'azul'}).status_code, 302)
        self.ana.refresh_from_db()
        self.assertEqual(self.ana.carnet_arriba, 'uni')
        self.client.force_login(self.ana)
        self.assertEqual(self.client.get(reverse('estilo_carnet')).status_code, 405)

    def test_editar_carnet_trae_la_seccion(self):
        self.client.force_login(self.ana)
        r = self.client.get(reverse('editar_perfil'))
        self.assertContains(r, 'Estilo del carnet')
        self.assertContains(r, 'name="fondo_patron"')
        self.assertContains(r, 'estilo-carnet.js')


class FondoConFotoTest(TestCase):
    """Foto de fondo de la página de perfil: pasa por el filtro de imágenes igual que la portada."""

    def setUp(self):
        cache.clear()
        self.ana = UsuarioForo.objects.create_user('ana', password='Buena!123x')
        self.bob = UsuarioForo.objects.create_user('bob', password='Buena!123x')
        self.client.force_login(self.ana)

    @classmethod
    def tearDownClass(cls):
        import shutil
        from django.conf import settings
        super().tearDownClass()
        shutil.rmtree(settings.MEDIA_ROOT, ignore_errors=True)

    def subir(self, porno=0.0, lado=(2600, 1400), formato='JPEG'):
        from foro.tests_filtro import foto, simular
        import io
        from PIL import Image
        from django.core.files.uploadedfile import SimpleUploadedFile
        buffer = io.BytesIO()
        Image.new('RGB', lado, (40, 120, 200)).save(buffer, formato)
        archivo = SimpleUploadedFile(f'f.{formato.lower()}', buffer.getvalue())
        with simular(porno=porno), self.captureOnCommitCallbacks(execute=True):
            return self.client.post(reverse('fondo_foto'), {'foto': archivo}, HTTP_X_REQUESTED_WITH='fetch')

    def test_foto_normal_queda_puesta_y_la_ven_todos(self):
        r = self.subir()
        self.assertEqual(r.status_code, 200)
        self.ana.refresh_from_db()
        self.assertTrue(self.ana.fondo_foto)
        self.assertTrue(self.ana.carnet_usa_foto)
        self.assertEqual(r.json()['url'], self.ana.fondo_foto.url)
        from PIL import Image
        with Image.open(self.ana.fondo_foto.path) as img:  # se achica: lado mayor 1920
            self.assertEqual(max(img.size), 1920)
        self.client.force_login(self.bob)
        html = self.client.get(reverse('perfil_usuario', args=['ana'])).content.decode()
        self.assertIn('uv-pag-foto uv-efecto-suave', html)
        self.assertIn(self.ana.fondo_foto.url, html)

    def test_foto_sexual_se_rechaza(self):
        r = self.subir(porno=0.97)
        self.assertEqual(r.status_code, 400)
        self.assertIn('no está permitida', r.json()['error'])
        self.ana.refresh_from_db()
        self.assertFalse(self.ana.fondo_foto)
        self.assertFalse(self.ana.carnet_usa_foto)

    def test_foto_dudosa_se_pone_pero_el_staff_la_revisa(self):
        from foro.models import Reporte
        r = self.subir(porno=0.7)
        self.assertEqual(r.status_code, 200)
        rep = Reporte.objects.get()
        self.assertEqual((rep.reportado, rep.reportante, rep.motivo), (self.ana, None, 'sexual'))
        from foro.panel_moderacion import _imagenes  # el staff ve la foto en el caso
        self.ana.refresh_from_db()
        self.assertIn(self.ana.fondo_foto.url, _imagenes(rep))

    def test_cambiar_y_quitar_borra_la_foto_vieja(self):
        import os
        self.subir(); self.ana.refresh_from_db(); vieja = self.ana.fondo_foto.path
        self.subir(); self.ana.refresh_from_db()
        self.assertFalse(os.path.exists(vieja))
        actual = self.ana.fondo_foto.path
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post(reverse('fondo_foto'), {'quitar': '1'}, HTTP_X_REQUESTED_WITH='fetch')
        self.assertEqual(r.status_code, 200)
        self.ana.refresh_from_db()
        self.assertFalse(self.ana.fondo_foto)
        self.assertFalse(self.ana.carnet_usa_foto)
        self.assertFalse(os.path.exists(actual))
        self.assertNotIn('uv-fondo-foto', self.client.get(reverse('perfil_usuario', args=['ana'])).content.decode())

    def test_no_se_puede_elegir_foto_sin_tener_foto(self):
        self.client.post(reverse('estilo_carnet'), {'fondo_tipo': 'foto', 'fondo': 'papel', 'efecto': 'borroso'})
        self.ana.refresh_from_db()
        self.assertEqual((self.ana.carnet_usa_foto, self.ana.carnet_fondo_efecto), (False, 'borroso'))
        self.assertEqual(estilo_carnet.clases(self.ana)['pagina'], '')

    def test_volver_al_color_guarda_la_foto_y_el_efecto(self):
        self.subir()
        self.client.post(reverse('estilo_carnet'), {'fondo_tipo': 'color', 'fondo': 'menta', 'fondo_patron': 'rayas', 'efecto': 'nada'})
        self.ana.refresh_from_db()
        self.assertTrue(self.ana.fondo_foto)  # sigue guardada para volver a ella
        self.assertEqual(estilo_carnet.clases(self.ana)['pagina'], 'uv-pag uv-pag-menta uv-pagpat-rayas')
        self.client.post(reverse('estilo_carnet'), {'fondo_tipo': 'foto', 'fondo': 'menta', 'fondo_patron': 'rayas', 'efecto': 'borroso'})
        self.ana.refresh_from_db()
        self.assertEqual(estilo_carnet.clases(self.ana)['pagina'], 'uv-pag-foto uv-efecto-borroso')

    def test_efecto_inventado_se_ignora(self):
        self.client.post(reverse('estilo_carnet'), {'efecto': 'url(x)'})
        self.ana.refresh_from_db()
        self.assertEqual(self.ana.carnet_fondo_efecto, 'suave')

    def test_hace_falta_iniciar_sesion_y_post(self):
        self.client.logout()
        self.assertEqual(self.client.post(reverse('fondo_foto'), {'quitar': '1'}).status_code, 302)
        self.client.force_login(self.ana)
        self.assertEqual(self.client.get(reverse('fondo_foto')).status_code, 405)

    def test_editar_carnet_muestra_la_opcion(self):
        html = self.client.get(reverse('editar_perfil')).content.decode()
        self.assertIn('data-fondo-modo="foto"', html)
        self.assertIn('Revisamos cada foto', html)

    def test_quitar_la_foto_vuelve_al_color_de_antes(self):
        self.client.post(reverse('estilo_carnet'), {'fondo': 'sol', 'fondo_patron': 'ondas'})
        self.subir()
        self.ana.refresh_from_db()
        self.assertEqual(estilo_carnet.clases(self.ana)['pagina'], 'uv-pag-foto uv-efecto-suave')
        self.client.post(reverse('fondo_foto'), {'quitar': '1'}, HTTP_X_REQUESTED_WITH='fetch')
        self.ana.refresh_from_db()
        self.assertEqual(estilo_carnet.clases(self.ana)['pagina'], 'uv-pag uv-pag-sol uv-pagpat-ondas')
