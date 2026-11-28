"""Detalles del ensayo general como estudiante nuevo (oct-2026)."""
import mimetypes
from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from foro.models import Hilo
from usuarios.models import UsuarioForo


class PrimerosPasosTest(TestCase):
    def setUp(self):
        cache.clear()
        self.nuevo = UsuarioForo.objects.create_user('nuevo', password='x')
        self.otros = [UsuarioForo.objects.create_user(f'o{i}', password='x') for i in range(3)]
        self.client.force_login(self.nuevo)

    def pasos(self):
        return self.client.get(reverse('inicio')).context['primeros_pasos']

    def test_se_marcan_solos_y_se_va_al_terminar(self):
        p = self.pasos()
        self.assertEqual((p['hechos'], p['total']), (0, 4))
        self.assertEqual([x['clave'] for x in p['pasos']], ['foto', 'correo', 'seguir', 'publicar'])
        self.assertContains(self.client.get(reverse('inicio')), '¡Qué bueno tenerte en UniVoz, nuevo!')
        self.nuevo.seguidos.add(*self.otros[:2])
        self.assertEqual(self.pasos()['pasos'][2]['detalle'], '2 de 3')
        self.nuevo.seguidos.add(self.otros[2])
        Hilo.objects.create(titulo='t', contenido='hola', autor=self.nuevo)
        self.assertEqual(self.pasos()['hechos'], 2)  # faltan la foto y el correo
        UsuarioForo.objects.filter(pk=self.nuevo.pk).update(avatar='avatars/x.webp')
        self.assertEqual(self.pasos()['hechos'], 3)
        UsuarioForo.objects.filter(pk=self.nuevo.pk).update(email='nuevo@ejemplo.com')
        self.assertIsNone(self.pasos())               # todo hecho: ya no sale

    def test_completada_no_vuelve_aunque_borres_el_hilo(self):
        UsuarioForo.objects.filter(pk=self.nuevo.pk).update(avatar='avatars/x.webp', email='nuevo@ejemplo.com')
        self.nuevo.seguidos.add(*self.otros)
        self.assertEqual(self.pasos()['hechos'], 3)            # solo falta publicar
        self.client.post(reverse('inicio'), {'contenido': 'Mi primer hilo'}, HTTP_HX_REQUEST='true')
        hilo = Hilo.objects.get(autor=self.nuevo)
        self.client.post(reverse('eliminar_hilo', args=[hilo.public_id]))  # lo publica y lo borra enseguida
        self.assertFalse(Hilo.objects.filter(autor=self.nuevo).exists())
        self.assertIsNone(self.pasos())                         # no vuelve a salir
        self.nuevo.seguidos.clear()                             # ni aunque deje de seguir a todos
        self.assertIsNone(self.pasos())

    def test_el_paso_del_correo_reemplaza_el_aviso_rojo(self):
        html = self.client.get(reverse('inicio')).content.decode()
        self.assertIn('Añade tu correo', html)
        self.assertIn(reverse('editar_perfil') + '#id_email', html)
        self.assertNotIn('Protege tu cuenta', html)    # no se repite el aviso arriba
        UsuarioForo.objects.filter(pk=self.nuevo.pk).update(email_pendiente='nuevo@ejemplo.com')
        self.assertEqual(self.pasos()['pasos'][1]['detalle'], 'Falta confirmarlo')
        # si cierra la tarjeta sin poner correo ni código, el aviso vuelve
        self.client.post(reverse('cerrar_primeros_pasos'), HTTP_HX_REQUEST='true')
        self.assertContains(self.client.get(reverse('inicio')), 'Protege tu cuenta')

    def test_la_x_la_cierra_para_siempre(self):
        r = self.client.post(reverse('cerrar_primeros_pasos'), HTTP_HX_REQUEST='true')
        self.assertEqual(r.content, b'')
        self.assertIsNone(self.pasos())

    def test_cuentas_viejas_no_la_ven(self):
        UsuarioForo.objects.filter(pk=self.nuevo.pk).update(date_joined=timezone.now() - timedelta(days=60))
        self.assertIsNone(self.pasos())

    def test_carnet_vacio_invita_a_publicar(self):
        self.assertContains(self.client.get(reverse('perfil_usuario', args=['nuevo'])), 'Publicar mi primer hilo')
        self.assertNotContains(self.client.get(reverse('perfil_usuario', args=['o0'])), 'Publicar mi primer hilo')


class ChatSinAmistadTest(TestCase):
    def setUp(self):
        self.yo = UsuarioForo.objects.create_user('yo', password='x')
        self.ana = UsuarioForo.objects.create_user('ana', password='x')
        self.client.force_login(self.yo)
        self.url = reverse('chat_usuario', args=['ana'])

    def test_explica_lo_que_falta(self):
        r = self.client.get(self.url)
        self.assertContains(r, 'tú y ana tienen que seguirse mutuamente')
        self.assertNotContains(r, 'Saluda a ana')  # no invita a escribir si no se puede
        self.yo.seguidos.add(self.ana)
        self.assertContains(self.client.get(self.url), 'Ya sigues a ana. Podrán chatear cuando te siga de vuelta.')
        self.yo.seguidos.remove(self.ana)
        self.ana.seguidos.add(self.yo)
        self.assertContains(self.client.get(self.url), 'ana te sigue. Síguelo de vuelta para chatear.')

    def test_seguir_tambien_desde_el_chat_vuelve_al_chat(self):
        self.ana.seguidos.add(self.yo)
        r = self.client.post(reverse('seguir_usuario', args=['ana']), {'volver': 'chat'})
        self.assertRedirects(r, self.url)
        self.assertContains(self.client.get(self.url), 'Saluda a ana')  # ya pueden escribirse


class TiposDeFotoTest(TestCase):
    def test_webp_se_sube_como_imagen(self):
        # Sin esto, en Heroku (Linux) se subían como application/octet-stream
        self.assertEqual(mimetypes.guess_type('avatars/foto.webp')[0], 'image/webp')

    def test_codigo_de_recuperacion_en_una_linea(self):
        from django.template.loader import get_template
        fuente = get_template('usuarios/codigo_recuperacion.html').template.source
        self.assertIn('whitespace-nowrap', fuente)
        self.assertNotIn('break-all', fuente)


class NombreSinMayusculasTest(TestCase):
    """“Cubedube” y “cubedube” no pueden ser dos cuentas (feedback de seguridad, oct-2026)."""

    def setUp(self):
        cache.clear()
        self.original = UsuarioForo.objects.create_user('Cubedube', password='x')
        self.yo = UsuarioForo.objects.create_user('otro', password='x')
        self.client.force_login(self.yo)

    def editar(self, nombre):
        return self.client.post(reverse('editar_perfil'), {'username': nombre, 'descripcion': '', 'email': ''})

    def test_editar_no_deja_copiar_otro_nombre_con_otras_mayusculas(self):
        for nombre in ('cubedube', 'CUBEDUBE', 'CubeDube'):
            self.assertContains(self.editar(nombre), 'Ese nombre de usuario ya está en uso.')
        self.yo.refresh_from_db()
        self.assertEqual(self.yo.username, 'otro')

    def test_cambiar_tus_propias_mayusculas_si(self):
        self.editar('OTRO')
        self.yo.refresh_from_db()
        self.assertEqual(self.yo.username, 'OTRO')

    def test_la_base_de_datos_tampoco_lo_permite(self):
        from django.db import IntegrityError, transaction
        with self.assertRaises(IntegrityError), transaction.atomic():
            UsuarioForo.objects.create_user('cubeDUBE', password='x')

    def test_la_migracion_renombra_los_repetidos_que_ya_existian(self):
        import importlib
        from django.apps import apps
        from django.db import connection
        migracion = importlib.import_module('usuarios.migrations.0025_username_unico_sin_mayusculas')
        with connection.cursor() as c:  # quitar la regla un momento (la prueba se deshace al terminar)
            c.execute('DROP INDEX username_unico_sin_mayusculas')
        UsuarioForo.objects.create_user('cubedube', password='x')   # como el que había en producción
        UsuarioForo.objects.create_user('CUBEDUBE', password='x')
        UsuarioForo.objects.create_user('cubedube2', password='x')  # ese nombre ya está: le toca el 3
        migracion.renombrar_repetidos(apps, None)
        nombres = set(UsuarioForo.objects.values_list('username', flat=True))
        self.assertEqual(nombres, {'Cubedube', 'otro', 'cubedube3', 'CUBEDUBE4', 'cubedube2'})
