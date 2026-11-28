"""Fondo del chat (usuarios/fondos.py): fondos de UniVoz o foto propia, por chat o en todos."""
import io
import re
import shutil

from django.conf import settings
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from PIL import Image

from usuarios.models import FondoChat, Grupo, Integrante, UsuarioForo


def tearDownModule():
    shutil.rmtree(settings.MEDIA_ROOT, ignore_errors=True)


def foto(nombre='fondo.png', color='blue'):
    buffer = io.BytesIO()
    Image.new('RGB', (60, 40), color).save(buffer, 'PNG')
    return SimpleUploadedFile(nombre, buffer.getvalue(), content_type='image/png')


class FondoChatTest(TestCase):
    def setUp(self):
        cache.clear()
        crear = lambda n: UsuarioForo.objects.create_user(n, password='x')
        self.ana, self.bob, self.caro = crear('ana'), crear('bob'), crear('caro')
        for a, b in ((self.ana, self.bob), (self.ana, self.caro), (self.bob, self.caro)):
            a.seguidos.add(b)
            b.seguidos.add(a)
        self.client.force_login(self.ana)

    def guardar(self, preset, alcance='chat', chat='bob', **extra):
        datos = {'preset': preset, 'alcance': alcance, **extra}
        if chat:
            datos['chat'] = chat
        return self.client.post(reverse('guardar_fondo'), datos)

    def fondo_en(self, url):
        """Clases y estilo de #chat-container en esa página."""
        html = self.client.get(url).content.decode()
        m = re.search(r'id="chat-container" class="([^"]*)"\s+data-fondo-clase="[^"]*" style="([^"]*)"', html)
        return m.group(1), m.group(2)

    def chat(self, usuario):
        return reverse('chat_usuario', args=[usuario])

    def test_por_defecto_el_de_univoz(self):
        clase, estilo = self.fondo_en(self.chat('bob'))
        self.assertTrue(clase.startswith('uv-fondo '))
        self.assertNotIn('--uv-fondo-img', estilo)

    def test_solo_este_chat_y_solo_lo_ve_quien_lo_elige(self):
        r = self.guardar('cuaderno')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['fondo']['clase'], 'uv-fondo-chat-cuaderno uv-chat-fondo-propio')
        self.assertIn('uv-fondo-chat-cuaderno', self.fondo_en(self.chat('bob'))[0])
        self.assertNotIn('uv-fondo-chat', self.fondo_en(self.chat('caro'))[0])   # otro chat: el de siempre
        self.client.force_login(self.bob)
        self.assertNotIn('uv-fondo-chat', self.fondo_en(self.chat('ana'))[0])    # bob no ve el fondo de ana

    def test_todos_mis_chats_y_el_del_chat_manda(self):
        self.guardar('cielo', alcance='todos', chat=None)
        self.assertIn('uv-fondo-chat-cielo', self.fondo_en(self.chat('caro'))[0])
        self.guardar('noche', chat='bob')
        self.assertIn('uv-fondo-chat-noche', self.fondo_en(self.chat('bob'))[0])  # el del chat manda
        self.assertIn('uv-fondo-chat-cielo', self.fondo_en(self.chat('caro'))[0])
        self.guardar('sol', alcance='todos')                                       # “todos” de verdad: quita el de bob
        self.assertIn('uv-fondo-chat-sol', self.fondo_en(self.chat('bob'))[0])
        self.assertEqual(FondoChat.objects.count(), 1)

    def test_foto_propia_con_velo_y_se_borra_al_cambiar(self):
        r = self.client.post(reverse('guardar_fondo'), {'preset': 'foto', 'alcance': 'chat', 'chat': 'bob', 'velo': 40, 'imagen': foto()})
        self.assertEqual(r.status_code, 200, r.content)
        fila = FondoChat.objects.get()
        nombre = fila.imagen.name
        clase, estilo = self.fondo_en(self.chat('bob'))
        self.assertIn('uv-fondo-chat-foto', clase)
        self.assertIn('--uv-fondo-img', estilo)
        self.assertIn('--uv-velo: 40%', estilo)
        # solo cambia el velo: misma foto, sin volver a subirla
        self.assertEqual(self.guardar('foto', velo=70).status_code, 200)
        fila.refresh_from_db()
        self.assertEqual((fila.imagen.name, fila.velo), (nombre, 70))
        self.assertEqual(self.guardar('foto', velo=500).json()['fondo']['velo'], 80)  # como mucho 80 %
        # a un fondo de UniVoz: la foto se borra del bucket
        self.guardar('lila')
        self.assertFalse(fila.imagen.storage.exists(nombre))

    def test_atenuar_en_cero_se_respeta_al_cambiar_de_chat(self):
        r = self.client.post(reverse('guardar_fondo'), {'preset': 'foto', 'alcance': 'todos', 'velo': 0, 'imagen': foto()})
        self.assertEqual(r.json()['fondo']['velo'], 0)
        for otro in ('bob', 'caro'):
            self.assertIn('--uv-velo: 0%', self.fondo_en(self.chat(otro))[1])  # no el 25 % de siempre

    def test_foto_de_un_chat_pasa_a_todos(self):
        self.client.post(reverse('guardar_fondo'), {'preset': 'foto', 'alcance': 'chat', 'chat': 'bob', 'imagen': foto()})
        del_chat = FondoChat.objects.get()
        nombre = del_chat.imagen.name
        self.assertEqual(self.guardar('foto', alcance='todos').status_code, 200)    # sin volver a subirla
        general = FondoChat.objects.get()
        self.assertIsNone(general.amigo_id)
        self.assertNotEqual(general.imagen.name, nombre)                           # copia propia
        self.assertRegex(general.imagen.name, r'^fondos_chat/[0-9a-f]{32}\.(png|jpe?g|webp)$')  # nombre único: en el bucket uno repetido se sobrescribe
        self.assertTrue(general.imagen.storage.exists(general.imagen.name))
        self.assertFalse(general.imagen.storage.exists(nombre))                    # la del chat se fue con su fila
        self.assertIn('uv-fondo-chat-foto', self.fondo_en(self.chat('caro'))[0])

    def test_volver_al_de_univoz(self):
        self.guardar('menta', alcance='todos', chat=None)
        self.guardar('', chat='bob')                                # este chat, el de siempre (aunque haya general)
        self.assertNotIn('uv-fondo-chat', self.fondo_en(self.chat('bob'))[0])
        self.assertIn('uv-fondo-chat-menta', self.fondo_en(self.chat('caro'))[0])
        self.guardar('', alcance='todos')
        self.assertFalse(FondoChat.objects.exists())
        self.assertNotIn('uv-fondo-chat', self.fondo_en(self.chat('caro'))[0])

    def test_grupo(self):
        grupo = Grupo.objects.create(nombre='Cálculo', creador=self.ana)
        for u in (self.ana, self.bob):
            Integrante.objects.create(grupo=grupo, usuario=u, admin=u == self.ana)
        r = self.client.post(reverse('guardar_fondo'), {'preset': 'foto', 'alcance': 'chat', 'grupo': grupo.pk, 'imagen': foto()})
        self.assertEqual(r.status_code, 200)
        self.assertIn('uv-fondo-chat-foto', self.fondo_en(reverse('chat_grupo', args=[grupo.pk]))[0])
        nombre = FondoChat.objects.get().imagen.name
        self.client.force_login(self.caro)                                           # no es del grupo
        self.assertEqual(self.client.post(reverse('guardar_fondo'), {'preset': 'sol', 'alcance': 'chat', 'grupo': grupo.pk}).status_code, 404)
        grupo.delete()                                                               # el grupo se borra: su fondo y su foto también
        self.assertFalse(FondoChat.objects.exists())
        from usuarios.almacen import almacen_chat
        self.assertFalse(almacen_chat().exists(nombre))

    def test_validaciones(self):
        self.assertEqual(self.guardar('arcoiris').status_code, 400)                  # no existe
        self.assertEqual(self.guardar('sol', alcance='').status_code, 400)
        self.assertEqual(self.guardar('sol', chat=None).status_code, 400)            # “este chat” sin chat
        self.assertEqual(self.guardar('foto').status_code, 400)                      # foto sin foto
        r = self.client.post(reverse('guardar_fondo'), {'preset': 'foto', 'alcance': 'chat', 'chat': 'bob',
                                                        'imagen': SimpleUploadedFile('x.png', b'no es una imagen', content_type='image/png')})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.guardar('sol', chat='nadie').status_code, 404)
        self.client.logout()
        self.assertEqual(self.guardar('sol').status_code, 302)                       # sin sesión: al login
        self.assertFalse(FondoChat.objects.exists())
