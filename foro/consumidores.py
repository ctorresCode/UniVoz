"""
Websockets de UniVoz (Django Channels). Ver config/asgi.py.

  * /ws/vivo/   tiempo real público (hilos, comentarios, likes, ideas, encuestas): ver foro/vivo.py.
  * /ws/salud/  ping → pong, para comprobar que los websockets funcionan (también tras el router de Heroku).

Los contadores privados (mensajes, notificaciones) siguen llegando por /estado/.
"""
import json

from channels.generic.websocket import AsyncWebsocketConsumer

from foro.vivo import GRUPO_WEBSOCKET


class VivoConsumer(AsyncWebsocketConsumer):
    """Envía cada evento público en cuanto ocurre. Solo ids públicos, igual que /vivo/: cualquiera puede escuchar."""

    async def connect(self):
        await self.channel_layer.group_add(GRUPO_WEBSOCKET, self.channel_name)
        await self.accept()

    async def disconnect(self, codigo):
        await self.channel_layer.group_discard(GRUPO_WEBSOCKET, self.channel_name)

    async def receive(self, text_data=None, bytes_data=None):
        pass  # solo escucha

    async def vivo_evento(self, mensaje):
        await self.send(text_data=json.dumps(mensaje['evento'], separators=(',', ':')))


class SaludConsumer(AsyncWebsocketConsumer):
    """Responde «pong» a «ping». La respuesta da la vuelta por el canal (Redis en producción)."""

    async def connect(self):
        await self.accept()

    async def receive(self, text_data=None, bytes_data=None):
        if text_data == 'ping':
            await self.channel_layer.send(self.channel_name, {'type': 'salud.pong'})

    async def salud_pong(self, evento):
        await self.send(text_data='pong')
