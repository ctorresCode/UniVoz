"""
Websockets de UniVoz (Django Channels). Ver config/asgi.py.

  * /ws/vivo/   tiempo real público (hilos, comentarios, likes, ideas, encuestas): ver foro/vivo.py.
  * /ws/salud/  ping → pong, para comprobar que los websockets funcionan (también tras el router de Heroku).

  * /ws/privado/ solo para quien inició sesión: avisa «cambió algo tuyo» (mensaje, notificación,
    reporte si eres staff) y la página consulta /estado/. Por aquí no viaja ningún dato.
"""
import json
import logging

from channels.generic.websocket import AsyncWebsocketConsumer

from foro.notificaciones import GRUPO_MODERACION, grupo_usuario
from foro.vivo import GRUPO_WEBSOCKET

logger = logging.getLogger(__name__)


async def salir_de_grupos(consumidor, grupos):
    """Al cerrar la pestaña. Si Redis no responde en ese momento no pasa nada: el grupo olvida
    los canales muertos solo (group_expiry), así que no hace falta reventar con un error."""
    for grupo in grupos:
        try:
            await consumidor.channel_layer.group_discard(grupo, consumidor.channel_name)
        except Exception:
            logger.warning('No se pudo salir del grupo %s al desconectar', grupo, exc_info=True)


class VivoConsumer(AsyncWebsocketConsumer):
    """Envía cada evento público en cuanto ocurre. Solo ids públicos, igual que /vivo/: cualquiera puede escuchar."""

    async def connect(self):
        await self.channel_layer.group_add(GRUPO_WEBSOCKET, self.channel_name)
        await self.accept()

    async def disconnect(self, codigo):
        await salir_de_grupos(self, [GRUPO_WEBSOCKET])

    async def receive(self, text_data=None, bytes_data=None):
        pass  # solo escucha

    async def vivo_evento(self, mensaje):
        await self.send(text_data=json.dumps(mensaje['evento'], separators=(',', ':')))


class PrivadoConsumer(AsyncWebsocketConsumer):
    """Canal propio de cada persona (con su sesión). El staff y el admin escuchan también la moderación."""

    async def connect(self):
        usuario = self.scope.get('user')
        if usuario is None or not usuario.is_authenticated:
            await self.close()
            return
        self.grupos = [grupo_usuario(usuario.pk)]
        if usuario.puede_moderar:
            self.grupos.append(GRUPO_MODERACION)
        for grupo in self.grupos:
            await self.channel_layer.group_add(grupo, self.channel_name)
        await self.accept()

    async def disconnect(self, codigo):
        await salir_de_grupos(self, getattr(self, 'grupos', ()))

    async def receive(self, text_data=None, bytes_data=None):
        pass  # solo escucha

    async def privado_aviso(self, mensaje):
        await self.send(text_data='estado')


class SaludConsumer(AsyncWebsocketConsumer):
    """Responde «pong» a «ping». La respuesta da la vuelta por el canal (Redis en producción)."""

    async def connect(self):
        await self.accept()

    async def receive(self, text_data=None, bytes_data=None):
        if text_data == 'ping':
            await self.channel_layer.send(self.channel_name, {'type': 'salud.pong'})

    async def salud_pong(self, evento):
        await self.send(text_data='pong')
