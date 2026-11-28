import json
import time
from datetime import timedelta

from asgiref.sync import async_to_sync, sync_to_async
from asgiref.testing import ApplicationCommunicator  # (channels.testing exige daphne, que no usamos)
from django.core.cache import cache
from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from usuarios import presencia
from usuarios.bloqueos import bloquear
from usuarios.models import Mensaje, UsuarioForo


def amigos(a, b):
    a.seguidos.add(b)
    b.seguidos.add(a)


class ChatNuevosTest(TestCase):
    """/mensajes/<usuario>/nuevos/: solo lo nuevo, en vez de la conversación entera."""

    @classmethod
    def setUpTestData(cls):
        cls.ana = UsuarioForo.objects.create_user('ana', password='x')
        cls.bob = UsuarioForo.objects.create_user('bob', password='x')
        amigos(cls.ana, cls.bob)

    def setUp(self):
        cache.clear()
        self.client.force_login(self.ana)
        self.url = reverse('chat_nuevos', args=['bob'])

    def test_solo_trae_lo_nuevo(self):
        viejo = Mensaje.objects.create(remitente=self.bob, destinatario=self.ana, contenido='viejo')
        nuevo = Mensaje.objects.create(remitente=self.bob, destinatario=self.ana, contenido='nuevo')
        d = self.client.get(self.url, {'despues': viejo.id}).json()
        self.assertIn(f'id="msg-{nuevo.id}"', d['mensajes'])
        self.assertNotIn(f'id="msg-{viejo.id}"', d['mensajes'])
        self.assertNotIn('uv-fecha-chat', d['mensajes'])  # mismo día que el anterior: sin separador repetido
        self.assertEqual(d['ultimo_id'], nuevo.id)
        self.assertEqual(self.client.get(self.url, {'despues': nuevo.id}).json()['mensajes'], '')

    def test_separador_si_empieza_un_dia_nuevo(self):
        ayer = Mensaje.objects.create(remitente=self.bob, destinatario=self.ana, contenido='ayer')
        Mensaje.objects.filter(pk=ayer.pk).update(fecha_envio=timezone.now() - timedelta(days=1))
        Mensaje.objects.create(remitente=self.bob, destinatario=self.ana, contenido='hoy')
        self.assertIn('uv-fecha-chat', self.client.get(self.url, {'despues': ayer.id}).json()['mensajes'])

    def test_leer_y_doble_check(self):
        mio = Mensaje.objects.create(remitente=self.ana, destinatario=self.bob, contenido='hola')
        suyo = Mensaje.objects.create(remitente=self.bob, destinatario=self.ana, contenido='qué tal')
        self.assertEqual(self.client.get(self.url, {'despues': suyo.id}).json()['leidos_hasta'], 0)
        # sin leer=1 (pestaña oculta) no se marca como leído
        self.client.get(self.url, {'despues': suyo.id})
        self.assertFalse(Mensaje.objects.get(pk=suyo.pk).leido)
        self.client.get(self.url, {'despues': suyo.id, 'leer': '1'})
        self.assertTrue(Mensaje.objects.get(pk=suyo.pk).leido)
        # bob abre el chat: a ana le llega hasta dónde leyó
        Mensaje.objects.filter(pk=mio.pk).update(leido=True)
        self.assertEqual(self.client.get(self.url, {'despues': suyo.id}).json()['leidos_hasta'], mio.id)

    def test_protecciones(self):
        self.assertEqual(self.client.get(reverse('chat_nuevos', args=['nadie'])).status_code, 404)
        bloquear(self.bob, self.ana)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)

    def test_pagina_del_chat_igual_que_antes(self):
        for i in range(3):
            Mensaje.objects.create(remitente=self.bob, destinatario=self.ana, contenido=f'm{i}')
        r = self.client.get(reverse('chat_usuario', args=['bob']))
        self.assertEqual(r.content.decode().count('class="uv-fecha-chat'), 1)  # un solo separador para el día
        self.assertContains(r, 'm2')


class PresenciaTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.ana = UsuarioForo.objects.create_user('ana', password='x')
        cls.bob = UsuarioForo.objects.create_user('bob', password='x')
        amigos(cls.ana, cls.bob)

    def setUp(self):
        cache.clear()
        self.client.force_login(self.ana)

    def ver(self):
        return self.client.get(reverse('chat_nuevos', args=['bob']), {'solo': 'presencia'}).json()['presencia']

    def test_en_linea_y_activo_hace(self):
        self.assertEqual(self.ver(), {'en_linea': False, 'texto': ''})  # nunca se conectó
        presencia.marcar(self.bob.pk)
        self.assertEqual(self.ver(), {'en_linea': True, 'texto': 'En línea'})
        cache.set(f'presencia:{self.bob.pk}', int(time.time()) - 600, 60)
        self.assertEqual(self.ver(), {'en_linea': False, 'texto': 'Activo hace 10 min'})
        self.assertContains(self.client.get(reverse('chat_usuario', args=['bob'])), 'Activo hace 10 min')

    def test_quien_lo_apaga_no_se_ve_ni_ve(self):
        presencia.marcar(self.bob.pk)
        presencia.marcar(self.ana.pk)
        self.client.force_login(self.bob)
        self.client.post(reverse('preferencia_en_linea'))  # sin “mostrar”: lo apaga
        self.assertFalse(UsuarioForo.objects.get(pk=self.bob.pk).mostrar_en_linea)
        self.assertEqual(self.client.get(reverse('chat_nuevos', args=['ana']), {'solo': 'presencia'}).json()['presencia']['texto'], '')
        self.client.force_login(self.ana)
        self.assertEqual(self.ver()['texto'], '')
        self.client.force_login(self.bob)
        self.client.post(reverse('preferencia_en_linea'), {'mostrar': '1'})
        self.assertTrue(UsuarioForo.objects.get(pk=self.bob.pk).mostrar_en_linea)

    def test_puntito_en_la_lista_de_chats(self):
        self.assertContains(self.client.get(reverse('bandeja_mensajes')), 'class="uv-en-linea hidden" data-en-linea="bob"')
        presencia.marcar(self.bob.pk)
        self.assertContains(self.client.get(reverse('bandeja_mensajes')), 'class="uv-en-linea" data-en-linea="bob"')

    def test_estado_de_todos_los_amigos(self):
        eva = UsuarioForo.objects.create_user('eva', password='x')  # no es amiga: no aparece
        presencia.marcar(self.bob.pk)
        presencia.marcar(eva.pk)
        datos = self.client.get(reverse('presencia_amigos')).json()['amigos']
        self.assertEqual(datos, {'bob': {'en_linea': True, 'texto': 'En línea'}})
        cache.set(f'presencia:{self.bob.pk}', int(time.time()) - 50, 60)  # más de 45 s sin avisar
        self.assertEqual(self.client.get(reverse('presencia_amigos')).json()['amigos']['bob']['texto'], 'Activo hace 1 min')


class WebsocketChatTest(TransactionTestCase):
    """“En línea” y “escribiendo...” por el websocket privado."""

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

    async def recibe(self, ws):
        if await ws.receive_nothing(timeout=1):
            return None
        return (await ws.receive_output(1))['text']

    def test_escribiendo_solo_entre_amigos_y_presencia_al_conectar(self):
        cache.clear()
        ana = UsuarioForo.objects.create_user('ana', password='x')
        bob = UsuarioForo.objects.create_user('bob', password='x')
        eva = UsuarioForo.objects.create_user('eva', password='x')  # no es amiga de ana
        amigos(ana, bob)
        claves = {u.username: self.sesion(u) for u in (ana, bob, eva)}

        async def conversacion():
            ws_ana, ws_bob, ws_eva = [await self.abrir(claves[n]) for n in ('ana', 'bob', 'eva')]
            # Avisos de “se conectó” (llegan justo después de aceptar la conexión, en cualquier orden):
            # se recogen todos antes de probar “escribiendo...”.
            avisos = {'ana': [], 'bob': [], 'eva': []}
            for nombre, ws in (('ana', ws_ana), ('bob', ws_bob), ('eva', ws_eva)):
                while (m := await self.recibe(ws)) is not None:
                    avisos[nombre].append(json.loads(m))
            aviso_bob = json.dumps(next((a for a in avisos['ana'] if a.get('de') == 'bob'), {}))
            en_linea = await sync_to_async(lambda: presencia.texto(cache.get(f'presencia:{ana.pk}'))[0])()
            await ws_ana.send_input({'type': 'websocket.receive', 'text': json.dumps({'t': 'escribiendo', 'a': 'bob'})})
            a_bob = await self.recibe(ws_bob)
            await ws_ana.send_input({'type': 'websocket.receive', 'text': json.dumps({'t': 'escribiendo', 'a': 'eva'})})
            a_eva = await self.recibe(ws_eva)
            await ws_ana.send_input({'type': 'websocket.receive', 'text': 'basura que no es json'})
            await ws_ana.send_input({'type': 'websocket.receive', 'text': json.dumps({'t': 'latido'})})
            sigue_vivo = await self.recibe(ws_ana)  # no revienta: simplemente no responde nada
            for ws in (ws_ana, ws_bob, ws_eva):
                await ws.send_input({'type': 'websocket.disconnect', 'code': 1000})
            return en_linea, a_bob, a_eva, sigue_vivo, aviso_bob

        en_linea, a_bob, a_eva, sigue_vivo, aviso_bob = async_to_sync(conversacion)()
        self.assertEqual(json.loads(aviso_bob)['de'], 'bob')
        self.assertTrue(en_linea)  # conectarse ya cuenta como “en línea”
        self.assertEqual(json.loads(a_bob), {'t': 'escribiendo', 'de': 'ana'})
        self.assertIsNone(a_eva)  # a quien no es su amiga no le llega nada
        self.assertIsNone(sigue_vivo)

    def test_al_conectarse_sus_amigos_lo_ven_al_momento(self):
        cache.clear()
        ana = UsuarioForo.objects.create_user('ana', password='x')
        bob = UsuarioForo.objects.create_user('bob', password='x')
        eva = UsuarioForo.objects.create_user('eva', password='x')
        amigos(ana, bob)
        claves = {u.username: self.sesion(u) for u in (ana, bob, eva)}

        async def conversacion():
            ws_bob, ws_eva = await self.abrir(claves['bob']), await self.abrir(claves['eva'])
            ws_ana = await self.abrir(claves['ana'])          # ana se conecta
            a_bob, a_eva = await self.recibe(ws_bob), await self.recibe(ws_eva)
            ws_ana2 = await self.abrir(claves['ana'])         # otra pestaña de ana: ya estaba en línea
            otra_vez = await self.recibe(ws_bob)
            for ws in (ws_ana, ws_ana2, ws_bob, ws_eva):
                await ws.send_input({'type': 'websocket.disconnect', 'code': 1000})
            return a_bob, a_eva, otra_vez

        a_bob, a_eva, otra_vez = async_to_sync(conversacion)()
        self.assertEqual(json.loads(a_bob), {'t': 'presencia', 'de': 'ana', 'en_linea': True})
        self.assertIsNone(a_eva)      # no es su amiga
        self.assertIsNone(otra_vez)   # no se repite por cada pestaña
