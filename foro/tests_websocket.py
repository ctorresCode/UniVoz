from asgiref.sync import async_to_sync
from asgiref.testing import ApplicationCommunicator  # (channels.testing exige daphne, que no usamos)
import unittest

from django.conf import settings
from django.test import SimpleTestCase, TestCase, TransactionTestCase

from config.asgi import application


class WebsocketSaludTest(SimpleTestCase):
    def conversar(self, origen):
        async def conversacion():
            alcance = {'type': 'websocket', 'path': '/ws/salud/', 'query_string': b'', 'subprotocols': [],
                       'headers': [(b'origin', origen), (b'host', b'localhost')]}
            ws = ApplicationCommunicator(application, alcance)
            await ws.send_input({'type': 'websocket.connect'})
            conectado = (await ws.receive_output(3))['type'] == 'websocket.accept'
            respuesta = None
            if conectado:
                await ws.send_input({'type': 'websocket.receive', 'text': 'ping'})
                respuesta = (await ws.receive_output(3)).get('text')  # vuelta completa por el canal
                await ws.send_input({'type': 'websocket.disconnect', 'code': 1000})
            await ws.wait(1)
            return conectado, respuesta
        return async_to_sync(conversacion)()

    def test_ping_pong(self):
        self.assertEqual(self.conversar(b'http://localhost'), (True, 'pong'))

    @unittest.skipIf('*' in settings.ALLOWED_HOSTS, 'ALLOWED_HOSTS abierto (.env local); en CI y producción está cerrado')
    def test_rechaza_otros_sitios(self):
        conectado, _ = self.conversar(b'https://sitio-malo.com')
        self.assertFalse(conectado)


class PaginasPorAsgiTest(TestCase):
    """Las páginas normales también funcionan servidas por la aplicación ASGI."""

    def test_portada_por_asgi(self):
        from django.test import AsyncClient

        async def pedir():
            return await AsyncClient().get('/login/')
        respuesta = async_to_sync(pedir)()
        self.assertEqual(respuesta.status_code, 200)


class WebsocketVivoTest(SimpleTestCase):
    def test_los_eventos_llegan_al_instante(self):
        import json
        from asgiref.sync import sync_to_async
        from foro import vivo

        async def conversacion():
            alcance = {'type': 'websocket', 'path': '/ws/vivo/', 'query_string': b'', 'subprotocols': [],
                       'headers': [(b'origin', b'http://localhost'), (b'host', b'localhost')]}
            ws = ApplicationCommunicator(application, alcance)
            await ws.send_input({'type': 'websocket.connect'})
            self.assertEqual((await ws.receive_output(3))['type'], 'websocket.accept')
            # Lo publica el código normal (un hilo nuevo, un like...), desde un hilo síncrono como en una vista
            await sync_to_async(vivo.publicar)({'eventType': 'INSERT', 'table': 'foro_hilo', 'new': {'id': 7, 'autor_id': 1, 'activo': True}, 'old': {}})
            recibido = json.loads((await ws.receive_output(3))['text'])
            await ws.send_input({'type': 'websocket.disconnect', 'code': 1000})
            await ws.wait(1)
            return recibido
        evento = async_to_sync(conversacion)()
        self.assertEqual((evento['table'], evento['new']['id']), ('foro_hilo', 7))
        self.assertIn('seq', evento)  # con número de orden, para no repetir ni perder eventos al reconectar


class PoliticaWebsocketTest(TestCase):
    def test_csp_permite_el_websocket_del_dominio(self):
        from django.test import override_settings
        with override_settings(DOMINIO_PRINCIPAL='univoz.com.do', ALLOWED_HOSTS=['univoz.com.do']):
            csp = self.client_class().get('/login/', HTTP_HOST='univoz.com.do')['Content-Security-Policy']
        self.assertIn("connect-src 'self' wss://univoz.com.do", csp)


class WebsocketPrivadoTest(TransactionTestCase):
    """El consumidor lee la sesión en otro hilo: hace falta que los datos estén confirmados (TransactionTestCase)."""

    def sesion(self, usuario):
        from django.contrib.auth import BACKEND_SESSION_KEY, HASH_SESSION_KEY, SESSION_KEY
        from django.contrib.sessions.backends.db import SessionStore
        s = SessionStore()
        s[SESSION_KEY], s[BACKEND_SESSION_KEY], s[HASH_SESSION_KEY] = str(usuario.pk), 'django.contrib.auth.backends.ModelBackend', usuario.get_session_auth_hash()
        s.create()
        return s.session_key

    async def abrir(self, clave_sesion=None):
        cabeceras = [(b'origin', b'http://localhost'), (b'host', b'localhost')]
        if clave_sesion:
            cabeceras.append((b'cookie', f'sessionid={clave_sesion}'.encode()))
        ws = ApplicationCommunicator(application, {'type': 'websocket', 'path': '/ws/privado/', 'query_string': b'',
                                                   'subprotocols': [], 'headers': cabeceras})
        await ws.send_input({'type': 'websocket.connect'})
        return ws, (await ws.receive_output(3))['type'] == 'websocket.accept'

    async def recibe(self, ws):
        if await ws.receive_nothing(timeout=1):  # (receive_output cerraría la conexión al no recibir nada)
            return None
        return (await ws.receive_output(1))['text']

    def test_cada_quien_recibe_solo_sus_avisos(self):
        from asgiref.sync import sync_to_async
        from usuarios.models import Mensaje, UsuarioForo
        from foro.notificaciones import avisar_cambio_en_moderacion
        ana = UsuarioForo.objects.create_user('ana', password='x')
        bob = UsuarioForo.objects.create_user('bob', password='x')
        mod = UsuarioForo.objects.create_user('mod', password='x', rol='staff')
        claves = {u.username: self.sesion(u) for u in (ana, bob, mod)}

        async def conversacion():
            _, sin_sesion = await self.abrir()
            ws_ana, _ = await self.abrir(claves['ana'])
            ws_bob, _ = await self.abrir(claves['bob'])
            ws_mod, _ = await self.abrir(claves['mod'])
            # ana le escribe a bob: avisa a los dos (ana puede tener el chat abierto en otro dispositivo), no a mod
            await sync_to_async(Mensaje.objects.create)(remitente=ana, destinatario=bob, contenido='hola')
            mensaje = (await self.recibe(ws_ana), await self.recibe(ws_bob), await self.recibe(ws_mod))
            # llega un reporte: solo el equipo de moderación
            await sync_to_async(avisar_cambio_en_moderacion)()
            reporte = (await self.recibe(ws_ana), await self.recibe(ws_bob), await self.recibe(ws_mod))
            for ws in (ws_ana, ws_bob, ws_mod):
                await ws.send_input({'type': 'websocket.disconnect', 'code': 1000})
            return sin_sesion, mensaje, reporte

        sin_sesion, mensaje, reporte = async_to_sync(conversacion)()
        self.assertFalse(sin_sesion)  # sin iniciar sesión no hay canal privado
        self.assertEqual(mensaje, ('estado', 'estado', None))
        self.assertEqual(reporte, (None, None, 'estado'))
