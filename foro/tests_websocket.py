from asgiref.sync import async_to_sync
from asgiref.testing import ApplicationCommunicator  # (channels.testing exige daphne, que no usamos)
import unittest

from django.conf import settings
from django.test import SimpleTestCase, TestCase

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
