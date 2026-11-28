"""Llamadas de voz entre amigos (usuarios/llamadas.py)."""
import io
import json
from datetime import timedelta
from unittest import mock

from asgiref.sync import async_to_sync
from asgiref.testing import ApplicationCommunicator
from django.core.cache import cache
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from foro.notificaciones import contadores_usuario
from usuarios import llamadas
from usuarios.bloqueos import bloquear
from usuarios.models import Llamada, Mensaje, UsuarioForo


def amigos(a, b):
    a.seguidos.add(b)
    b.seguidos.add(a)


class LlamadasTest(TestCase):
    def setUp(self):
        cache.clear()
        crear = lambda n: UsuarioForo.objects.create_user(n, password='x')
        self.ana, self.bob, self.caro, self.eva = crear('ana'), crear('bob'), crear('caro'), crear('eva')
        amigos(self.ana, self.bob)
        amigos(self.ana, self.caro)
        amigos(self.bob, self.caro)
        self.eva.seguidos.add(self.ana)  # eva sigue a ana, pero ana no a eva

    def tearDown(self):
        cache.clear()  # los bloqueos y límites quedan en caché por id: que no contagien al test siguiente

    def como(self, usuario):
        self.client.force_login(usuario)
        return self.client

    def llamar(self, de, a):
        return self.como(de).post(reverse('llamada_iniciar'), {'usuario': a.username})

    def accion(self, quien, nombre, llamada_id, **datos):
        return self.como(quien).post(reverse(f'llamada_{nombre}', args=[llamada_id]), datos)

    def registro(self, quien, otro):
        """Lo que dice el chat de `quien` con `otro` sobre la última llamada."""
        html = self.como(quien).get(reverse('chat_usuario', args=[otro.username])).content.decode()
        return html

    # ------------------------------------------------------------ reglas
    def test_solo_entre_amigos_sin_bloqueos_y_si_acepta_llamadas(self):
        self.assertEqual(self.llamar(self.ana, self.eva).status_code, 403)          # no se siguen mutuamente
        self.assertEqual(self.llamar(self.ana, self.ana).status_code, 404)
        self.assertEqual(self.como(self.ana).post(reverse('llamada_iniciar'), {'usuario': 'nadie'}).status_code, 404)
        bloquear(self.bob, self.ana)
        self.assertEqual(self.llamar(self.ana, self.bob).status_code, 403)          # bloqueo (y deja de seguirse)
        self.caro.recibir_llamadas = False
        self.caro.save()
        r = self.llamar(self.ana, self.caro)
        self.assertEqual(r.status_code, 403)
        self.assertIn('no recibe llamadas', r.json()['error'])
        self.client.logout()
        self.assertEqual(self.client.post(reverse('llamada_iniciar'), {'usuario': 'bob'}).status_code, 302)
        self.assertFalse(Llamada.objects.exists())

    def test_llamada_completa(self):
        r = self.llamar(self.ana, self.bob)
        self.assertEqual(r.status_code, 200)
        datos = r.json()
        self.assertEqual(datos['politica'], 'all')                                  # sin Cloudflare (tests): solo STUN
        self.assertEqual(datos['otro']['usuario'], 'bob')
        # A bob le está sonando: también lo ve /estado/ (sin websocket o al abrir el push)
        self.assertEqual(contadores_usuario(self.bob)['llamada']['de']['usuario'], 'ana')
        self.assertNotIn('llamada', contadores_usuario(self.ana))
        # solo bob puede contestar
        self.assertEqual(self.accion(self.ana, 'contestar', datos['id']).status_code, 404)
        self.assertEqual(self.accion(self.caro, 'contestar', datos['id']).status_code, 404)
        r = self.accion(self.bob, 'contestar', datos['id'])
        self.assertEqual(r.status_code, 200)
        self.assertNotIn('llamada', contadores_usuario(self.bob))                    # ya no suena
        self.assertEqual(self.accion(self.bob, 'contestar', datos['id']).status_code, 410)
        # hablan 2 min 5 s y bob cuelga
        Llamada.objects.filter(pk=datos['id']).update(contestada=timezone.now() - timedelta(seconds=125))
        self.accion(self.bob, 'colgar', datos['id'])
        llamada = Llamada.objects.get()
        self.assertEqual(llamada.estado, Llamada.COMPLETADA)
        self.assertEqual(llamada.duracion, 125)
        self.assertIn('Llamada de voz (2:05)', self.registro(self.ana, self.bob))
        self.assertIn('Llamada de voz (2:05)', self.registro(self.bob, self.ana))
        self.assertEqual(Mensaje.objects.get().leido, True)                          # una completada no cuenta como “sin leer”

    def test_rechazada_cancelada_y_perdida(self):
        casos = [
            ('rechazar', self.bob, {}, Llamada.RECHAZADA, 'Llamada rechazada', 'Rechazaste la llamada'),
            ('colgar', self.ana, {}, Llamada.CANCELADA, 'Llamada cancelada', 'Llamada perdida'),
            ('colgar', self.ana, {'motivo': 'sin_respuesta'}, Llamada.PERDIDA, 'No contestó', 'Llamada perdida'),
        ]
        for accion, quien, datos, estado, para_ana, para_bob in casos:
            with self.subTest(estado):
                Llamada.objects.all().delete()
                Mensaje.objects.all().delete()
                llamada_id = self.llamar(self.ana, self.bob).json()['id']
                with mock.patch('usuarios.llamadas.avisar') as push:
                    self.accion(quien, accion, llamada_id, **datos)
                self.assertEqual(Llamada.objects.get().estado, estado)
                perdida = estado != Llamada.RECHAZADA
                if perdida:                                                          # “Llamada perdida” por push...
                    self.assertTrue(push.call_args.args[1].startswith('Llamada perdida'))
                else:                                                                # ...o, si la rechazó, se cierra el aviso
                    self.assertEqual(push.call_args.kwargs['extra'], {'cerrar': True})
                self.assertEqual(Mensaje.objects.get().leido, not perdida)           # la perdida cuenta como sin leer...
                self.assertIn(para_ana, self.registro(self.ana, self.bob))
                self.assertIn(para_bob, self.registro(self.bob, self.ana))
                self.assertTrue(Mensaje.objects.get().leido)                         # ...hasta que bob abre el chat

    def test_ocupado(self):
        self.llamar(self.ana, self.bob)                                              # a bob le está sonando
        r = self.llamar(self.caro, self.bob)
        self.assertTrue(r.json()['ocupado'])
        self.assertIn('No contestó: estaba en otra llamada', self.registro(self.caro, self.bob))
        self.assertEqual(self.llamar(self.ana, self.caro).status_code, 409)         # ana ya está llamando

    def test_las_colgadas_se_terminan_solas(self):
        llamada_id = self.llamar(self.ana, self.bob).json()['id']
        Llamada.objects.filter(pk=llamada_id).update(creada=timezone.now() - timedelta(minutes=2))
        self.assertFalse(llamadas.ocupado(self.bob))                                 # nadie contestó: perdida
        self.assertEqual(Llamada.objects.get(pk=llamada_id).estado, Llamada.PERDIDA)
        # en curso, pero los navegadores dejaron de dar latidos
        llamada_id = self.llamar(self.ana, self.bob).json()['id']
        self.accion(self.bob, 'contestar', llamada_id)
        hace = timezone.now() - timedelta(minutes=5)
        Llamada.objects.filter(pk=llamada_id).update(contestada=hace - timedelta(minutes=3), ultimo_latido=hace)
        self.assertFalse(llamadas.ocupado(self.ana))
        llamada = Llamada.objects.get(pk=llamada_id)
        self.assertEqual((llamada.estado, llamada.duracion), (Llamada.COMPLETADA, 180))

    def test_preferencia_y_boton(self):
        self.assertContains(self.como(self.ana).get(reverse('chat_usuario', args=['bob'])), 'data-llamar="bob"')
        self.assertNotContains(self.como(self.ana).get(reverse('chat_usuario', args=['eva'])), 'data-llamar="eva"')
        self.como(self.bob).post(reverse('preferencia_llamadas'), {})                 # desmarcado
        self.bob.refresh_from_db()
        self.assertFalse(self.bob.recibir_llamadas)
        self.assertContains(self.como(self.bob).get(reverse('seguridad')), 'Recibir llamadas')

    def test_el_micro_esta_permitido_solo_en_univoz(self):
        politica = self.como(self.ana).get(reverse('chat_usuario', args=['bob']))['Permissions-Policy']
        self.assertIn('microphone=(self)', politica)
        self.assertIn('camera=()', politica)


class ServidoresIceTest(TestCase):
    @override_settings(CLOUDFLARE_TURN_KEY_ID='clave', CLOUDFLARE_TURN_API_TOKEN='token')
    def test_cloudflare_relay_y_sin_puerto_53(self):
        respuesta = {'iceServers': [{'urls': ['stun:stun.cloudflare.com:3478', 'stun:stun.cloudflare.com:53']},
                                    {'urls': ['turn:turn.cloudflare.com:3478?transport=udp', 'turn:turn.cloudflare.com:53?transport=udp',
                                              'turns:turn.cloudflare.com:443?transport=tcp'], 'username': 'u', 'credential': 'c'}]}
        with mock.patch('urllib.request.urlopen', return_value=io.BytesIO(json.dumps(respuesta).encode())) as abrir:
            servidores, politica = llamadas.servidores_ice()
        peticion = abrir.call_args[0][0]
        self.assertEqual(peticion.get_header('Authorization'), 'Bearer token')
        self.assertTrue(peticion.get_header('User-agent').startswith('UniVoz/'))     # con el de Python, Cloudflare da 403
        self.assertIn('/turn/keys/clave/credentials/generate-ice-servers', peticion.full_url)
        self.assertEqual(politica, 'relay')                                          # nadie ve la IP del otro
        todas = [u for s in servidores for u in s['urls']]
        self.assertNotIn('turn:turn.cloudflare.com:53?transport=udp', todas)
        self.assertNotIn('stun:stun.cloudflare.com:53', todas)
        self.assertIn('turns:turn.cloudflare.com:443?transport=tcp', todas)

    @override_settings(CLOUDFLARE_TURN_KEY_ID='clave', CLOUDFLARE_TURN_API_TOKEN='token')
    def test_si_cloudflare_falla_la_llamada_sigue(self):
        with mock.patch('urllib.request.urlopen', side_effect=OSError('sin red')):
            servidores, politica = llamadas.servidores_ice()
        self.assertEqual((servidores, politica), (llamadas.STUN_PUBLICO, 'all'))


class SenalizacionTest(TransactionTestCase):
    """La negociación de WebRTC por el websocket privado: solo entre las dos personas de la llamada."""

    def sesion(self, usuario):
        from django.contrib.auth import BACKEND_SESSION_KEY, HASH_SESSION_KEY, SESSION_KEY
        from django.contrib.sessions.backends.db import SessionStore
        s = SessionStore()
        s[SESSION_KEY], s[BACKEND_SESSION_KEY], s[HASH_SESSION_KEY] = str(usuario.pk), 'django.contrib.auth.backends.ModelBackend', usuario.get_session_auth_hash()
        s.create()
        return s.session_key

    async def abrir(self, clave):
        from config.asgi import application
        ws = ApplicationCommunicator(application, {'type': 'websocket', 'path': '/ws/privado/', 'query_string': b'', 'subprotocols': [],
                                                   'headers': [(b'origin', b'http://localhost'), (b'host', b'localhost'),
                                                               (b'cookie', f'sessionid={clave}'.encode())]})
        await ws.send_input({'type': 'websocket.connect'})
        assert (await ws.receive_output(3))['type'] == 'websocket.accept'
        return ws

    async def mensajes(self, ws):
        """Los mensajes {"t": "llamada"} que le llegan (los de presencia se ignoran)."""
        recibidos = []
        while not await ws.receive_nothing(timeout=0.6):
            texto = (await ws.receive_output(1))['text']
            if texto.startswith('{') and json.loads(texto).get('t') == 'llamada':
                recibidos.append(json.loads(texto))
        return recibidos

    def test_la_senal_solo_llega_al_otro_de_la_llamada(self):
        cache.clear()
        ana, bob, eva = (UsuarioForo.objects.create_user(n, password='x') for n in ('ana', 'bob', 'eva'))
        amigos(ana, bob)
        amigos(eva, bob)
        llamada = Llamada.objects.create(llamador=ana, receptor=bob, estado=Llamada.EN_CURSO, contestada=timezone.now())
        claves = {u.username: self.sesion(u) for u in (ana, bob, eva)}
        oferta = {'tipo': 'oferta', 'sdp': {'type': 'offer', 'sdp': 'v=0'}}

        async def conversacion():
            ws = {n: await self.abrir(claves[n]) for n in ('ana', 'bob', 'eva')}
            for w in ws.values():
                await self.mensajes(w)
            # ana → bob
            await ws['ana'].send_input({'type': 'websocket.receive', 'text': json.dumps({'t': 'llamada', 'id': llamada.pk, 'senal': oferta})})
            a_bob = await self.mensajes(ws['bob'])
            # eva no está en la llamada: no puede meterle señales a nadie
            await ws['eva'].send_input({'type': 'websocket.receive', 'text': json.dumps({'t': 'llamada', 'id': llamada.pk, 'senal': oferta})})
            de_eva = await self.mensajes(ws['ana']) + await self.mensajes(ws['bob'])
            # latido: “sigo en la llamada”
            await ws['bob'].send_input({'type': 'websocket.receive', 'text': json.dumps({'t': 'llamada', 'id': llamada.pk, 'latido': 1})})
            await self.mensajes(ws['bob'])
            for w in ws.values():
                await w.send_input({'type': 'websocket.disconnect', 'code': 1000})
            return a_bob, de_eva

        a_bob, de_eva = async_to_sync(conversacion)()
        self.assertEqual(a_bob, [{'t': 'llamada', 'evento': 'senal', 'id': llamada.pk, 'senal': oferta}])
        self.assertEqual(de_eva, [])
        llamada.refresh_from_db()
        self.assertIsNotNone(llamada.ultimo_latido)


class AvisoDelTelefonoTest(TestCase):
    """La notificación de llamada: botones, que no se quita sola, repique, perdida y rechazar sin abrir UniVoz."""

    def setUp(self):
        cache.clear()
        self.ana = UsuarioForo.objects.create_user('ana', password='x')
        self.bob = UsuarioForo.objects.create_user('bob', password='x')
        amigos(self.ana, self.bob)

    def tearDown(self):
        cache.clear()

    def llamar(self):
        self.client.force_login(self.ana)
        with mock.patch('usuarios.llamadas.avisar') as push:
            llamada_id = self.client.post(reverse('llamada_iniciar'), {'usuario': 'bob'}).json()['id']
        return llamada_id, push

    def test_el_aviso_suena_como_llamada(self):
        llamada_id, push = self.llamar()
        args, kw = push.call_args
        self.assertEqual(args[0], self.bob)
        self.assertEqual(args[1], 'ana te está llamando')
        self.assertEqual(kw['etiqueta'], f'llamada:{llamada_id}')
        self.assertEqual(kw['ttl'], llamadas.SEGUNDOS_TIMBRE)                    # si llega tarde, ya no sirve
        extra = kw['extra']
        self.assertTrue(extra['insistente'])                                       # no se quita sola
        self.assertEqual([a['action'] for a in extra['acciones']], ['contestar', 'rechazar'])
        self.assertTrue(extra['vibrar'])
        self.assertIn('contestar=1', extra['llamada']['contestar'])
        self.assertIn('?t=', extra['llamada']['rechazar'])

    def test_repique_solo_del_que_llama_y_con_medida(self):
        llamada_id, _ = self.llamar()
        url = reverse('llamada_repicar', args=[llamada_id])
        self.client.force_login(self.bob)
        self.assertEqual(self.client.post(url).status_code, 404)                  # solo quien llama
        self.client.force_login(self.ana)
        with mock.patch('usuarios.llamadas.avisar') as push:
            self.assertTrue(self.client.post(url).json()['ok'])
            self.assertFalse(self.client.post(url).json()['ok'])                  # demasiado seguido
            for _ in range(10):
                cache.delete(f'llamada-repique-espera:{llamada_id}')
                self.client.post(url)
        self.assertEqual(push.call_count, llamadas.MAX_REPIQUES)                  # y con un máximo
        self.assertEqual(push.call_args.kwargs['etiqueta'], f'llamada:{llamada_id}')  # el mismo aviso, otra vez
        # contestada: ya no repica
        self.client.force_login(self.bob)
        self.client.post(reverse('llamada_contestar', args=[llamada_id]))
        self.client.force_login(self.ana)
        cache.delete(f'llamada-repique-espera:{llamada_id}')
        self.assertFalse(self.client.post(url).json()['ok'])

    def test_rechazar_desde_la_notificacion(self):
        from django.test import Client
        llamada_id, push = self.llamar()
        url_aviso = push.call_args.kwargs['extra']['llamada']['rechazar']
        sw = Client(enforce_csrf_checks=True)                                      # el service worker no tiene token CSRF
        sw.force_login(self.bob)
        self.assertEqual(sw.post(reverse('llamada_rechazar_push', args=[llamada_id]) + '?t=inventado').status_code, 403)
        intruso = Client(enforce_csrf_checks=True)
        intruso.force_login(self.ana)                                              # el código solo sirve a quien recibe
        self.assertEqual(intruso.post(url_aviso).status_code, 403)
        with mock.patch('usuarios.llamadas.avisar') as cierre:
            self.assertEqual(sw.post(url_aviso).status_code, 200)
        self.assertEqual(Llamada.objects.get().estado, Llamada.RECHAZADA)
        self.assertEqual(cierre.call_args.kwargs['extra'], {'cerrar': True})       # se quita de sus otros dispositivos
        self.assertEqual(cierre.call_args.args[1:3], ('Llamada de ana', 'Rechazada'))  # nunca un “UniVoz” vacío
        self.assertEqual(sw.post(url_aviso).status_code, 403)                     # un solo uso

    def test_contestar_cierra_el_aviso_y_la_perdida_lo_reemplaza(self):
        llamada_id, _ = self.llamar()
        self.client.force_login(self.bob)
        with mock.patch('usuarios.llamadas.avisar') as push:
            self.client.post(reverse('llamada_contestar', args=[llamada_id]))
        self.assertEqual(push.call_args.kwargs['extra'], {'cerrar': True})
        self.assertEqual(push.call_args.kwargs['etiqueta'], f'llamada:{llamada_id}')
        self.assertEqual(push.call_args.args[1:3], ('Llamada de ana', 'Contestada'))
        # otra llamada que nadie contesta: la “perdida” usa la misma etiqueta (reemplaza a la que sonaba)
        Llamada.objects.filter(pk=llamada_id).update(estado=Llamada.COMPLETADA)
        llamada_id, _ = self.llamar()
        with mock.patch('usuarios.llamadas.avisar') as push:
            self.client.post(reverse('llamada_colgar', args=[llamada_id]), {'motivo': 'sin_respuesta'})
        self.assertEqual(push.call_args.args[1], 'Llamada perdida de ana')
        self.assertEqual(push.call_args.kwargs['etiqueta'], f'llamada:{llamada_id}')


class PushTest(TestCase):
    def test_avisar_lleva_etiqueta_extra_y_caducidad(self):
        from foro import push
        ana = UsuarioForo.objects.create_user('ana', password='x')
        ana.suscripciones_push.create(endpoint='https://push.example/1', p256dh='k', auth='a')
        with mock.patch('foro.push.activo', return_value=True), mock.patch('foro.push.threading.Thread') as hilo:
            with self.captureOnCommitCallbacks(execute=True):
                push.avisar(ana, 'Hola', 'cuerpo', '/x', clave_antispam='c:1', etiqueta='llamada:9', extra={'insistente': True}, ttl=40)
        _, (suscripciones, datos, ttl) = hilo.call_args.kwargs['target'], hilo.call_args.kwargs['args']
        self.assertEqual((datos['etiqueta'], datos['insistente'], ttl), ('llamada:9', True, 40))

    def test_mensajes_seguidos_del_chat_llegan_todos_pero_sin_sonar_otra_vez(self):
        # 3 notas de voz en un minuto: antes solo avisaba la primera; ahora llegan las 3 y las otras 2
        # reemplazan el aviso en silencio. Los demás avisos (likes...) siguen siendo uno por minuto.
        from django.core.cache import cache
        from foro import push
        cache.clear()
        ana = UsuarioForo.objects.create_user('ana', password='x')
        ana.suscripciones_push.create(endpoint='https://push.example/1', p256dh='k', auth='a')
        enviados = []
        with mock.patch('foro.push.activo', return_value=True), mock.patch('foro.push.threading.Thread') as hilo:
            hilo.side_effect = lambda target, args, daemon: enviados.append(args[1]) or mock.Mock()
            with self.captureOnCommitCallbacks(execute=True):
                for n in (1, 2, 3):
                    push.avisar(ana, 'Mensaje de bob', f'🎤 Nota de voz (0:0{n})', '/m/', clave_antispam='chat:7', repetir_en_silencio=True)
                for _ in range(3):
                    push.avisar(ana, 'A bob le gustó', 'tu hilo', '/h/', clave_antispam='like:1')
        chat = [d for d in enviados if d['etiqueta'] == 'chat:7']
        self.assertEqual([d['cuerpo'] for d in chat], ['🎤 Nota de voz (0:01)', '🎤 Nota de voz (0:02)', '🎤 Nota de voz (0:03)'])
        self.assertEqual([d.get('silencioso', False) for d in chat], [False, True, True])  # solo suena la primera
        self.assertEqual(len([d for d in enviados if d['etiqueta'] == 'like:1']), 1)

    def test_cada_envio_queda_en_los_registros_sin_datos_personales(self):
        from foro import push
        respuesta = mock.Mock(status_code=201)
        with mock.patch('pywebpush.webpush', return_value=respuesta), self.assertLogs('foro.push', level='INFO') as registro:
            push._enviar([{'endpoint': 'https://fcm.googleapis.com/fcm/send/secreto123', 'p256dh': 'k', 'auth': 'a'}],
                         {'etiqueta': 'chat:7', 'silencioso': True})
        self.assertIn('Push “chat:7” → fcm.googleapis.com: 201 (en silencio)', registro.output[0])
        self.assertNotIn('secreto123', registro.output[0])               # el registro no guarda el dispositivo
