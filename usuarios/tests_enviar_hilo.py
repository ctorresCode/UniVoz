"""Enviar un hilo por el chat (botón “Enviar” con avión de papel)."""
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from foro.models import Hilo
from usuarios.bloqueos import bloquear
from usuarios.models import Mensaje, UsuarioForo


class EnviarHiloTest(TestCase):
    def setUp(self):
        cache.clear()
        crear = lambda n: UsuarioForo.objects.create_user(n, password='x')
        self.ana, self.bob, self.caro, self.autor = crear('ana'), crear('bob'), crear('caro'), crear('autor')
        for a, b in ((self.ana, self.bob), (self.ana, self.caro)):  # ana chatea con bob y con caro
            a.seguidos.add(b)
            b.seguidos.add(a)
        self.hilo = Hilo.objects.create(titulo='t', contenido='¿Quién tiene los apuntes de cálculo?', autor=self.autor)
        self.url = reverse('enviar_hilo', args=[self.hilo.public_id])
        self.client.force_login(self.ana)

    def enviar(self, *nombres, mensaje=''):
        return self.client.post(self.url, {'destinatario': list(nombres), 'mensaje': mensaje})

    def test_llega_como_mensaje_con_la_tarjeta(self):
        r = self.enviar('bob', mensaje='mira esto')
        self.assertEqual(r.json()['mensaje'], 'Enviado a bob.')
        m = Mensaje.objects.get()
        self.assertEqual((m.remitente, m.destinatario, m.hilo_compartido, m.comparte_hilo, m.contenido),
                         (self.ana, self.bob, self.hilo, True, 'mira esto'))
        self.client.force_login(self.bob)
        html = self.client.get(reverse('chat_usuario', args=['ana'])).content.decode()
        self.assertIn(reverse('detalle_hilo', args=[self.hilo.public_id]), html)
        self.assertIn('¿Quién tiene los apuntes de cálculo?', html)
        self.assertIn('mira esto', html)

    def test_a_varios_a_la_vez_y_sin_mensaje(self):
        r = self.enviar('bob', 'caro')
        self.assertEqual(r.json()['mensaje'], 'Enviado a 2 personas.')
        self.assertEqual(Mensaje.objects.filter(hilo_compartido=self.hilo, contenido=None).count(), 2)
        self.assertEqual(Mensaje.objects.first().resumen, 'Publicación compartida')

    def test_solo_a_quienes_se_siguen_contigo(self):
        self.assertEqual(self.enviar('autor').status_code, 403)  # no se siguen mutuamente
        self.assertEqual(self.enviar().status_code, 400)
        self.assertEqual(self.enviar(*[f'u{i}' for i in range(11)]).status_code, 400)  # máximo 10
        self.assertFalse(Mensaje.objects.exists())

    def test_hilo_que_no_puedes_ver_no_se_envia(self):
        bloquear(self.ana, self.autor)
        self.assertEqual(self.enviar('bob').status_code, 404)

    def test_si_lo_borran_o_hay_bloqueo_dice_no_disponible(self):
        self.enviar('bob')
        self.client.force_login(self.bob)
        chat = lambda: self.client.get(reverse('chat_usuario', args=['ana'])).content.decode()
        bloquear(self.bob, self.autor)                      # bob no ve al autor
        self.assertIn('Esta publicación ya no está disponible.', chat())
        self.assertNotIn('apuntes de cálculo', chat())
        self.hilo.delete()                                  # y si se borra
        m = Mensaje.objects.get()
        self.assertIsNone(m.hilo_compartido)
        self.assertIn('Esta publicación ya no está disponible.', chat())

    def test_lista_de_chats_para_elegir(self):
        html = self.client.get(reverse('amigos_para_enviar')).content.decode()
        self.assertIn('value="bob"', html)
        self.assertIn('value="caro"', html)
        self.assertNotIn('value="autor"', html)

    def test_el_avioncito_cuenta_personas_distintas(self):
        contador = lambda: Hilo.objects.con_conteos(self.ana).get(pk=self.hilo.pk).conteo_envios
        self.assertEqual(contador(), 0)
        self.assertEqual(self.enviar('bob', 'caro').json()['envios'], 1)   # ana a dos panas: cuenta 1
        self.enviar('bob')                                                  # y otra vez: sigue 1
        self.assertEqual(contador(), 1)
        self.client.force_login(self.bob)
        self.assertEqual(self.enviar('ana').json()['envios'], 2)           # bob también: 2
        html = self.client.get(reverse('inicio')).content.decode()
        self.assertIn(f'<span data-envios="{self.hilo.id}">2</span>', html)
        # “Compartir” abre la misma ventana (con copiar enlace y otras apps)
        self.assertEqual(html.count(f'data-enviar-hilo="{self.url}"'), 2)

    def test_el_boton_esta_en_el_tablon_y_en_el_hilo(self):
        self.assertContains(self.client.get(reverse('inicio')), f'data-enviar-hilo="{self.url}"')
        self.assertContains(self.client.get(reverse('detalle_hilo', args=[self.hilo.public_id])), f'data-enviar-hilo="{self.url}"')
        self.assertContains(self.client.get(reverse('inicio')), 'id="dialogo-enviar"')
