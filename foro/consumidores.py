"""
Websockets de UniVoz (Django Channels). Ver config/asgi.py.

Etapa 1: solo /ws/salud/, para comprobar que los websockets llegan al servidor (también a través
del router de Heroku) y que Redis reparte los mensajes. El tiempo real sigue funcionando con
/vivo/ y /estado/ (foro/vivo.py) hasta pasar cada parte a websockets.
"""
from channels.generic.websocket import AsyncWebsocketConsumer


class SaludConsumer(AsyncWebsocketConsumer):
    """Responde «pong» a «ping». La respuesta da la vuelta por el canal (Redis en producción)."""

    async def connect(self):
        await self.accept()

    async def receive(self, text_data=None, bytes_data=None):
        if text_data == 'ping':
            await self.channel_layer.send(self.channel_name, {'type': 'salud.pong'})

    async def salud_pong(self, evento):
        await self.send(text_data='pong')
