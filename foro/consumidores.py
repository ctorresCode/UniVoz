"""
Websockets de UniVoz (Django Channels). Ver config/asgi.py.

  * /ws/vivo/   tiempo real público (hilos, comentarios, likes, ideas, encuestas): ver foro/vivo.py.
  * /ws/salud/  ping → pong, para comprobar que los websockets funcionan (también tras el router de Heroku).

  * /ws/privado/ solo para quien inició sesión: avisa “cambió algo tuyo” (mensaje, notificación,
    reporte si eres staff) y la página consulta /estado/. Por aquí no viaja ningún dato. Además:
      - la página envía {"t": "latido"} cada 30 s → “en línea” (usuarios/presencia.py);
      - {"t": "escribiendo", "a": "<usuario>"} → al otro le llega {"t": "escribiendo", "de": "<tú>"},
        solo si se siguen mutuamente (los únicos que pueden chatear) y sin bloqueos.
      - Juegos (juegos/servicio.py): {"t": "juego", "id": N, "v": versión} “cambió la partida N”; la
        pantalla pide su estado (por aquí no viaja el tablero).
      - Llamadas de voz (usuarios/llamadas.py): {"t": "llamada", "id": N, "senal": {...}} (oferta,
        respuesta y candidatos ICE de WebRTC) se reenvía a la OTRA persona de esa llamada, y solo si
        quien lo manda está en ella; {"t": "llamada", "id": N, "latido": 1} dice “sigo en la llamada”.
        El audio no pasa por aquí: va de navegador a navegador.
"""
import json
import logging
import time

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer

from foro.notificaciones import GRUPO_MODERACION, grupo_usuario
from foro.vivo import GRUPO_WEBSOCKET
from usuarios import llamadas, presencia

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
        self.usuario_id, self.usuario_nombre = usuario.pk, usuario.username
        self.mostrar_en_linea = getattr(usuario, 'mostrar_en_linea', True)
        self.permisos = {}         # usuario -> (id o None, válido hasta): ¿puedo decirle “escribiendo”?
        self.ultimo_escribiendo = {}
        await self.accept()
        await self.latido()

    async def disconnect(self, codigo):
        if getattr(self, 'usuario_id', None):
            await self.latido(avisar=False)  # “Activo hace...” cuenta desde que cerró
        await salir_de_grupos(self, getattr(self, 'grupos', ()))

    async def latido(self, avisar=True):
        try:
            anterior = await presencia.aultima(self.usuario_id)
            await presencia.amarcar(self.usuario_id)
            # Volvió a estar en línea: sus amigos lo ven al momento (sin esperar a su próxima consulta).
            if avisar and self.mostrar_en_linea and not presencia.texto(anterior)[0]:
                for amigo_id in await self.amigos():
                    await self.channel_layer.group_send(grupo_usuario(amigo_id), {'type': 'privado.presencia', 'de': self.usuario_nombre})
        except Exception:
            logger.warning('No se pudo anotar la presencia', exc_info=True)

    @database_sync_to_async
    def amigos(self):
        return presencia.ids_amigos(self.usuario_id)

    async def receive(self, text_data=None, bytes_data=None):
        try:
            datos = json.loads(text_data or '')
        except ValueError:
            return
        if not isinstance(datos, dict):
            return
        if datos.get('t') == 'latido':
            await self.latido()
        elif datos.get('t') == 'escribiendo' and isinstance(datos.get('a'), str):
            await self.escribiendo(datos['a'][:150])
        elif datos.get('t') == 'escribiendo' and isinstance(datos.get('g'), int):
            await self.escribiendo_en_grupo(datos['g'])
        elif datos.get('t') == 'llamada' and isinstance(datos.get('id'), int) and len(text_data) <= 30000:
            await self.llamada(datos)

    async def llamada(self, datos):
        llamada_id = datos['id']
        if datos.get('latido'):
            await database_sync_to_async(llamadas.anotar_latido)(self.usuario_id, llamada_id)
            return
        senal = datos.get('senal')
        if not isinstance(senal, dict):
            return
        otro = await database_sync_to_async(llamadas.otro_de_la_llamada)(self.usuario_id, llamada_id)
        if otro:
            await self.channel_layer.group_send(grupo_usuario(otro), {
                'type': 'privado.llamada', 'datos': {'evento': 'senal', 'id': llamada_id, 'senal': senal}})

    async def escribiendo_en_grupo(self, grupo_id):
        """“Ana está escribiendo...” a los demás integrantes (solo si de verdad es del grupo)."""
        ahora = time.monotonic()
        clave = f'g{grupo_id}'
        if ahora - self.ultimo_escribiendo.get(clave, 0) < 2:
            return
        self.ultimo_escribiendo[clave] = ahora
        otros, hasta = self.permisos.get(clave, (None, 0))
        if ahora > hasta:
            otros = await self.otros_del_grupo(grupo_id)
            self.permisos[clave] = (otros, ahora + 60)
        for uid in otros or ():
            await self.channel_layer.group_send(grupo_usuario(uid), {'type': 'privado.escribiendo', 'de': self.usuario_nombre, 'grupo': grupo_id})

    @database_sync_to_async
    def otros_del_grupo(self, grupo_id):
        from usuarios.models import Integrante
        if not Integrante.objects.filter(grupo_id=grupo_id, usuario_id=self.usuario_id).exists():
            return []
        return list(Integrante.objects.filter(grupo_id=grupo_id).exclude(usuario_id=self.usuario_id).values_list('usuario_id', flat=True))

    async def escribiendo(self, nombre):
        ahora = time.monotonic()
        if ahora - self.ultimo_escribiendo.get(nombre, 0) < 2:  # como mucho cada 2 s por chat
            return
        self.ultimo_escribiendo[nombre] = ahora
        destino, hasta = self.permisos.get(nombre, (None, 0))
        if ahora > hasta:
            destino = await self.puede_escribirle(nombre)
            self.permisos[nombre] = (destino, ahora + 60)
        if destino:
            await self.channel_layer.group_send(grupo_usuario(destino), {'type': 'privado.escribiendo', 'de': self.usuario_nombre})

    @database_sync_to_async
    def puede_escribirle(self, nombre):
        """Id del otro si pueden chatear (se siguen mutuamente y sin bloqueos); si no, None."""
        from usuarios.bloqueos import hay_bloqueo
        from usuarios.models import UsuarioForo
        otro = UsuarioForo.objects.filter(username=nombre, is_active=True).only('pk').first()
        if otro is None or otro.pk == self.usuario_id:
            return None
        Seguimiento = UsuarioForo.seguidos.through
        se_siguen = Seguimiento.objects.filter(from_usuarioforo_id=self.usuario_id, to_usuarioforo_id=otro.pk).exists() \
            and Seguimiento.objects.filter(from_usuarioforo_id=otro.pk, to_usuarioforo_id=self.usuario_id).exists()
        yo = UsuarioForo.objects.get(pk=self.usuario_id)
        return otro.pk if se_siguen and not hay_bloqueo(yo, otro) else None

    async def privado_aviso(self, mensaje):
        await self.send(text_data='estado')

    async def privado_presencia(self, mensaje):
        if self.mostrar_en_linea:  # quien oculta el suyo tampoco ve el de los demás
            await self.send(text_data=json.dumps({'t': 'presencia', 'de': mensaje['de'], 'en_linea': True}))

    async def privado_llamada(self, mensaje):
        await self.send(text_data=json.dumps({'t': 'llamada', **mensaje['datos']}))

    async def privado_juego(self, mensaje):
        await self.send(text_data=json.dumps(mensaje['datos']))  # {'t': 'juego', 'id', 'v'} (juegos/servicio.py)

    async def privado_escribiendo(self, mensaje):
        datos = {'t': 'escribiendo', 'de': mensaje['de']}
        if mensaje.get('grupo'):
            datos['grupo'] = mensaje['grupo']
        await self.send(text_data=json.dumps(datos))


class SaludConsumer(AsyncWebsocketConsumer):
    """Responde “pong” a “ping”. La respuesta da la vuelta por el canal (Redis en producción)."""

    async def connect(self):
        await self.accept()

    async def receive(self, text_data=None, bytes_data=None):
        if text_data == 'ping':
            await self.channel_layer.send(self.channel_name, {'type': 'salud.pong'})

    async def salud_pong(self, evento):
        await self.send(text_data='pong')
