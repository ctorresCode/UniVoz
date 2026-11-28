import json

from django.core.cache import cache

from django.test import Client, TestCase, override_settings
from django.urls import reverse

from foro.models import Hilo, Notificacion
from usuarios.models import Universidad, UsuarioForo


class BaseMejorasTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.uasd = Universidad.objects.create(nombre='UASD')
        cls.intec = Universidad.objects.create(nombre='INTEC')
        cls.ana = UsuarioForo.objects.create_user('ana', password='x', universidad=cls.uasd)
        cls.bob = UsuarioForo.objects.create_user('bob', password='x', universidad=cls.intec)

    def setUp(self):
        cache.clear()  # bloqueos y cuotas cacheados de otros tests
        self.client.force_login(self.ana)


class FiltroNotificacionesTest(BaseMejorasTest):
    def test_cada_tipo_cae_en_su_filtro(self):
        grupos = {tipo: Notificacion(tipo=tipo).grupo for tipo, _ in Notificacion.TIPO_CHOICES}
        self.assertEqual(grupos, {
            'like_hilo': 'megusta', 'like_respuesta': 'megusta', 'like_sug': 'megusta',
            'comentario': 'respuestas', 'coment_sug': 'respuestas', 'mencion': 'respuestas',
            'seguidor': 'seguidores',
            'reto': 'otros',  # retos a un juego: solo en “Todas”
        })

    def test_los_botones_del_panel_usan_los_grupos(self):
        html = self.client.get(reverse('inicio')).content.decode()
        for grupo in ('megusta', 'respuestas', 'seguidores'):
            self.assertIn(f'data-filtro="{grupo}"', html)

    def test_cada_notificacion_lleva_su_grupo(self):
        hilo = Hilo.objects.create(titulo='t', contenido='c', autor=self.ana)
        notif = Notificacion.objects.create(destinatario=self.ana, tipo='like_respuesta', hilo=hilo)
        notif.actores.add(self.bob)
        html = self.client.get(reverse('notificaciones'), HTTP_HX_REQUEST='true').content.decode()
        self.assertIn('data-grupo="megusta"', html)


class TablonEnVivoPorUniversidadTest(BaseMejorasTest):
    def test_la_tarjeta_respeta_el_filtro_de_universidad(self):
        hilo = Hilo.objects.create(titulo='t', contenido='c', autor=self.bob, universidad=self.intec)
        url = reverse('obtener_tarjeta_hilo', args=[hilo.id])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.client.get(url, {'uni': self.intec.id}).status_code, 200)
        self.assertEqual(self.client.get(url, {'uni': self.uasd.id}).status_code, 404)


class PerfilPaginadoTest(BaseMejorasTest):
    def setUp(self):
        super().setUp()
        self.hilos = [Hilo.objects.create(titulo='t', contenido=f'hilo numero {i}', autor=self.bob) for i in range(20)]

    def test_primera_tanda_y_contador_real(self):
        respuesta = self.client.get(reverse('perfil_usuario', args=['bob']))
        self.assertEqual(len(respuesta.context['page_obj']), 15)
        self.assertTrue(respuesta.context['has_next'])
        self.assertEqual(respuesta.context['perfil_usuario'].num_hilos, 20)
        self.assertContains(respuesta, f'?antes={self.hilos[5].id}')

    def test_cargar_mas_trae_el_resto(self):
        url = reverse('perfil_usuario', args=['bob'])
        respuesta = self.client.get(url, {'antes': self.hilos[5].id}, HTTP_HX_REQUEST='true')
        self.assertEqual([h.id for h in respuesta.context['page_obj']], [h.id for h in reversed(self.hilos[:5])])
        self.assertFalse(respuesta.context['has_next'])
        self.assertNotContains(respuesta, '<html')

    def test_galeria_paginada_y_respeta_bloqueos(self):
        url = reverse('imagenes_subidas_usuario', args=['bob'])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.ana.bloqueados.add(self.bob)
        cache.clear()
        self.assertEqual(self.client.get(url).status_code, 404)


class PaginaCsrfTest(BaseMejorasTest):
    def test_error_de_seguridad_en_espanol_y_con_el_diseno(self):
        cliente = Client(enforce_csrf_checks=True)
        respuesta = cliente.post(reverse('login'), {'username': 'ana', 'password': 'x'})
        self.assertEqual(respuesta.status_code, 403)
        self.assertContains(respuesta, 'Esta página caducó', status_code=403)
        self.assertContains(respuesta, 'uv-nota', status_code=403)


class TemaOscuroTest(BaseMejorasTest):
    def test_el_tema_se_aplica_antes_de_pintar_y_hay_selector(self):
        html = self.client.get(reverse('inicio')).content.decode()
        self.assertLess(html.index("univoz:tema"), html.index('css/output'))  # sin destello blanco
        for opcion in ('claro', 'oscuro', 'sistema'):
            self.assertIn(f'data-tema-opcion="{opcion}"', html)

    def test_las_paginas_sin_sesion_tambien_tienen_tema(self):
        self.client.logout()
        html = self.client.get(reverse('login')).content.decode()
        self.assertIn('univoz:tema', html)
        self.assertIn('Cambiar entre tema claro y oscuro', html)


class AppInstalableTest(BaseMejorasTest):
    def test_manifest_valido_para_instalar(self):
        import json as _json
        r = self.client.get('/manifest.webmanifest')
        self.assertEqual(r['Content-Type'], 'application/manifest+json')
        datos = _json.loads(r.content)
        self.assertEqual((datos['display'], datos['scope']), ('standalone', '/'))
        tamanos = {(i['sizes'], i.get('purpose')) for i in datos['icons']}
        self.assertIn(('512x512', 'maskable'), tamanos)
        self.assertIn(('192x192', 'any'), tamanos)

    def test_service_worker_en_la_raiz(self):
        r = self.client.get('/sw.js')
        self.assertEqual(r['Service-Worker-Allowed'], '/')
        contenido = r.content.decode()
        self.assertNotIn('__VERSION__', contenido)
        self.assertIn('/offline/', contenido)
        self.assertIn('/static/css/output', contenido)

    def test_pagina_sin_conexion_sin_sesion(self):
        self.client.logout()
        self.assertContains(self.client.get('/offline/'), 'Estás sin conexión')

    def test_las_paginas_enlazan_la_app(self):
        html = self.client.get(reverse('inicio')).content.decode()
        self.assertIn('href="/manifest.webmanifest"', html)
        self.assertIn('js/pwa.js', html)
        self.assertIn('data-pwa-instalar', html)


@override_settings(VAPID_PUBLIC_KEY='publica', VAPID_PRIVATE_KEY='privada')
class NotificacionesPushTest(BaseMejorasTest):
    def suscribir(self, usuario, endpoint='https://push.example/abc'):
        self.client.force_login(usuario)
        return self.client.post('/push/suscribir/', data=json.dumps(
            {'endpoint': endpoint, 'keys': {'p256dh': 'clave', 'auth': 'aut'}}), content_type='application/json')

    def test_suscribir_y_desuscribir(self):
        from usuarios.models import SuscripcionPush
        self.assertEqual(self.suscribir(self.ana).status_code, 200)
        self.assertEqual(SuscripcionPush.objects.get().usuario, self.ana)
        self.client.post('/push/desuscribir/', data=json.dumps({'endpoint': 'https://push.example/abc'}),
                         content_type='application/json')
        self.assertFalse(SuscripcionPush.objects.exists())

    def test_suscripcion_invalida(self):
        self.client.force_login(self.ana)
        r = self.client.post('/push/suscribir/', data='{"endpoint": "http://malo"}', content_type='application/json')
        self.assertEqual(r.status_code, 400)

    def test_un_like_avisa_al_autor_una_vez(self):
        from unittest import mock
        self.suscribir(self.ana)
        hilo = Hilo.objects.create(titulo='t', contenido='c', autor=self.ana)
        with mock.patch('foro.push._enviar') as enviar, mock.patch('foro.push.threading.Thread') as hilo_mock:
            hilo_mock.side_effect = lambda target, args, daemon: mock.Mock(start=lambda: target(*args))
            with self.captureOnCommitCallbacks(execute=True):
                hilo.likes.add(self.bob)
            with self.captureOnCommitCallbacks(execute=True):
                hilo.likes.add(UsuarioForo.objects.create_user('carla', password='x'))  # antispam: no repite
        self.assertEqual(enviar.call_count, 1)
        suscripciones, datos = enviar.call_args[0][:2]  # el tercero es la caducidad (ttl)
        self.assertEqual(suscripciones[0]['endpoint'], 'https://push.example/abc')
        self.assertEqual((datos['titulo'], datos['cuerpo']), ('Nuevo me gusta', 'A bob le ha gustado tu hilo'))
        self.assertEqual(datos['url'], reverse('detalle_hilo', args=[hilo.public_id]))

    def test_mensaje_de_chat_avisa(self):
        from unittest import mock
        self.ana.seguidos.add(self.bob)
        self.bob.seguidos.add(self.ana)
        self.suscribir(self.ana)
        self.client.force_login(self.bob)
        with mock.patch('foro.push._enviar') as enviar, mock.patch('foro.push.threading.Thread') as hilo_mock:
            hilo_mock.side_effect = lambda target, args, daemon: mock.Mock(start=lambda: target(*args))
            with self.captureOnCommitCallbacks(execute=True):
                self.client.post(reverse('chat_usuario', args=['ana']), {'contenido': 'hola ana'},
                                 HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        datos = enviar.call_args[0][1]
        self.assertEqual((datos['titulo'], datos['cuerpo']), ('bob', 'hola ana'))  # como WhatsApp: solo el nombre
        self.assertEqual(datos['icono'], '')  # bob no tiene foto: sw.js pone el logo
        # sw.js los va sumando en la misma notificación del chat (como WhatsApp)
        self.assertEqual((datos['acumular'], datos['remitente'], datos['etiqueta']), (True, 'bob', f'chat:{self.bob.pk}'))
        self.assertNotIn('grupo', datos)

    def test_sin_claves_no_hace_nada(self):
        from unittest import mock
        with self.settings(VAPID_PUBLIC_KEY='', VAPID_PRIVATE_KEY=''), mock.patch('foro.push._enviar') as enviar:
            self.suscribir(self.ana)
            hilo = Hilo.objects.create(titulo='t', contenido='c', autor=self.ana)
            with self.captureOnCommitCallbacks(execute=True):
                hilo.likes.add(self.bob)
        enviar.assert_not_called()


class EnlaceDeNotificacionesTest(BaseMejorasTest):
    def test_comentario_lleva_al_comentario_para_responder(self):
        from foro.models import Respuesta
        hilo = Hilo.objects.create(titulo='t', contenido='mi hilo', autor=self.ana)
        r = Respuesta.objects.create(hilo=hilo, autor=self.bob, contenido='Klk')
        notif = Notificacion.objects.get(destinatario=self.ana, tipo='comentario')
        destino = reverse('detalle_respuesta', args=[r.public_id])
        self.assertEqual(notif.url(), destino)
        html = self.client.get(reverse('notificaciones'), HTTP_HX_REQUEST='true').content.decode()
        self.assertIn(f'href="{destino}"', html)

    def test_respuesta_a_tu_comentario_lleva_a_esa_respuesta(self):
        from foro.models import Respuesta
        hilo = Hilo.objects.create(titulo='t', contenido='c', autor=self.bob)
        mio = Respuesta.objects.create(hilo=hilo, autor=self.ana, contenido='mi comentario')
        suya = Respuesta.objects.create(hilo=hilo, autor=self.bob, respuesta_padre=mio, contenido='te respondo')
        notif = Notificacion.objects.get(destinatario=self.ana, tipo='comentario')
        self.assertEqual(notif.url(), reverse('detalle_respuesta', args=[suya.public_id]))

    def test_seguidor_y_like_de_hilo(self):
        self.bob.seguidos.add(self.ana)
        self.assertEqual(Notificacion.objects.get(tipo='seguidor').url(), reverse('perfil_usuario', args=['bob']))
        hilo = Hilo.objects.create(titulo='t', contenido='c', autor=self.ana)
        hilo.likes.add(self.bob)
        self.assertEqual(Notificacion.objects.get(tipo='like_hilo').url(), reverse('detalle_hilo', args=[hilo.public_id]))


@override_settings(VAPID_PUBLIC_KEY='publica', VAPID_PRIVATE_KEY='privada')
class PrioridadPushTest(BaseMejorasTest):
    def test_los_avisos_salen_con_prioridad_alta(self):
        from unittest import mock
        from foro.push import _enviar
        with mock.patch('pywebpush.webpush') as webpush:
            _enviar([{'endpoint': 'https://push.example/x', 'p256dh': 'k', 'auth': 'a'}], {'titulo': 't'})
        self.assertEqual(webpush.call_args.kwargs['headers'], {'Urgency': 'high'})

    def test_el_hilo_del_aviso_devuelve_su_conexion_a_la_bd(self):
        """Sin esto, cada aviso a un celular dado de baja dejaba una conexión del pool prestada para siempre."""
        from unittest import mock
        from foro import push
        with mock.patch.object(push, '_enviar', side_effect=RuntimeError('falló')), \
             mock.patch('django.db.connection.close') as cerrar:
            with self.assertRaises(RuntimeError):
                push._enviar_en_hilo([], {'titulo': 't'})  # aunque falle, la devuelve
        cerrar.assert_called_once()

    def test_avisar_usa_el_hilo_que_devuelve_la_conexion(self):
        from unittest import mock
        from foro import push
        from usuarios.models import SuscripcionPush
        SuscripcionPush.objects.create(usuario=self.ana, endpoint='https://push.example/a', p256dh='k', auth='a')
        with mock.patch('foro.push.threading.Thread') as hilo, self.captureOnCommitCallbacks(execute=True):
            push.avisar(self.ana, 'Hola', 'algo')
        self.assertIs(hilo.call_args.kwargs['target'], push._enviar_en_hilo)


class CompartirYBuscadoresTest(TestCase):
    def test_vista_previa_al_compartir(self):
        respuesta = self.client.get('/login/')
        self.assertContains(respuesta, '<meta property="og:title" content="UniVoz | Lo que se habla en el campus" />', html=False)
        self.assertContains(respuesta, 'property="og:image" content="http://testserver/static/img/compartir')
        self.assertContains(respuesta, 'name="twitter:card" content="summary_large_image"')
        self.assertContains(respuesta, '<meta name="description"')

    def test_robots_y_favicon(self):
        robots = self.client.get('/robots.txt')
        self.assertEqual(robots['Content-Type'], 'text/plain')
        self.assertIn('Disallow: /mensajes/', robots.content.decode())
        favicon = self.client.get('/favicon.ico')
        self.assertEqual(favicon.status_code, 301)
        self.assertIn('favicon-32', favicon['Location'])



class PortadaPublicaTest(TestCase):
    def test_sin_sesion_la_raiz_muestra_la_portada(self):
        respuesta = self.client.get('/')
        self.assertEqual(respuesta.status_code, 200)
        self.assertTemplateUsed(respuesta, 'foro/bienvenida.html')
        self.assertContains(respuesta, '<title>UniVoz | La red social de los universitarios dominicanos</title>', html=False)
        self.assertContains(respuesta, '"@type": "WebSite"')
        self.assertContains(respuesta, 'rel="canonical" href="https://testserver/"')
        self.assertContains(respuesta, 'href="/registro/"')

    def test_con_sesion_la_raiz_es_el_tablon(self):
        usuario = UsuarioForo.objects.create_user('ana', password='x')
        self.client.force_login(usuario)
        self.assertTemplateUsed(self.client.get('/'), 'foro/inicio.html')

    def test_publicar_sin_sesion_sigue_pidiendo_login(self):
        self.assertEqual(self.client.post('/', {'contenido': 'hola'}).status_code, 302)

    def test_sitemap_y_robots(self):
        sitemap = self.client.get('/sitemap.xml')
        self.assertEqual(sitemap['Content-Type'], 'application/xml')
        self.assertIn('<loc>https://testserver/</loc>', sitemap.content.decode())
        self.assertIn('Sitemap: https://testserver/sitemap.xml', self.client.get('/robots.txt').content.decode())


class FotoEnNotificacionesTest(BaseMejorasTest):
    """Como en WhatsApp: la notificación lleva la foto de quien escribe, da like o llama (foro/push.py foto_de)."""

    def test_con_foto_va_su_foto_y_sin_foto_nada(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from foro.push import foto_de
        self.assertEqual(foto_de(self.bob), '')
        self.assertEqual(foto_de(None), '')
        self.bob.avatar = SimpleUploadedFile('bob.jpg', b'x', content_type='image/jpeg')
        self.bob.avatar.name = 'avatars/bob.jpg'
        self.assertTrue(foto_de(self.bob).endswith('avatars/bob.jpg'))

    def test_cada_tipo_de_aviso_tiene_titulo(self):
        from foro.models import Notificacion
        from foro.push import titulo_de
        for tipo, _ in Notificacion.TIPO_CHOICES:
            self.assertNotEqual(titulo_de(Notificacion(tipo=tipo)), 'UniVoz', tipo)
