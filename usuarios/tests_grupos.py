"""Grupos de chat entre amigos (usuarios/grupos.py)."""
from unittest import mock

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from foro.models import Reporte
from foro.notificaciones import contadores_usuario
from usuarios.bloqueos import bloquear
from usuarios.grupos import validar_nuevos
from usuarios.models import Grupo, Integrante, Mensaje, UsuarioForo


class GruposTest(TestCase):
    def setUp(self):
        cache.clear()
        crear = lambda n: UsuarioForo.objects.create_user(n, password='x')
        self.ana, self.bob, self.caro, self.dani, self.eva = (crear(n) for n in ('ana', 'bob', 'caro', 'dani', 'eva'))
        for a, b in ((self.ana, self.bob), (self.ana, self.caro), (self.ana, self.dani), (self.bob, self.caro)):
            a.seguidos.add(b)
            b.seguidos.add(a)
        self.eva.seguidos.add(self.ana)  # eva sigue a ana, pero ana no a eva: no son amigos
        self.client.force_login(self.ana)

    def crear(self, *nombres, nombre='Cálculo II'):
        return self.client.post(reverse('crear_grupo'), {'nombre': nombre, 'integrante': list(nombres)})

    def grupo(self):
        return Grupo.objects.get()

    def escribir(self, quien, texto):
        self.client.force_login(quien)
        return self.client.post(reverse('chat_grupo', args=[self.grupo().pk]), {'contenido': texto}, HTTP_X_REQUESTED_WITH='XMLHttpRequest')

    def ver(self, quien):
        self.client.force_login(quien)
        return self.client.get(reverse('chat_grupo', args=[self.grupo().pk]))

    def accion(self, quien, accion, **datos):
        self.client.force_login(quien)
        return self.client.post(reverse('accion_grupo', args=[self.grupo().pk, accion]), datos)

    def test_crear_solo_con_amigos_y_minimo_dos(self):
        self.assertEqual(self.crear('bob').status_code, 400)                 # hace falta 2 amigos
        self.assertEqual(self.crear('eva', 'zzz').status_code, 400)          # eva no es amiga
        r = self.crear('bob', 'caro', 'eva')                                # eva se ignora
        self.assertEqual(r.json()['url'], reverse('chat_grupo', args=[self.grupo().pk]))
        integrantes = {i.usuario.username: i.admin for i in Integrante.objects.select_related('usuario')}
        self.assertEqual(integrantes, {'ana': True, 'bob': False, 'caro': False})
        self.assertContains(self.ver(self.bob), 'ana creó el grupo «Cálculo II»')
        self.assertEqual(self.ver(self.eva).status_code, 404)               # quien no es integrante: no existe

    def test_todos_leen_y_escriben_con_nombre_y_contador(self):
        self.crear('bob', 'caro')
        self.assertEqual(self.escribir(self.bob, '¿Alguien tiene los apuntes?').status_code, 200)
        self.escribir(self.caro, 'Yo sí')
        self.assertEqual(contadores_usuario(self.ana)['mensajes'], 2)        # ana no ha leído los 2
        html = self.ver(self.ana).content.decode()
        self.assertIn('¿Alguien tiene los apuntes?', html)
        self.assertIn('>bob</span>', html)                                  # nombre de quien habla
        self.assertEqual(contadores_usuario(self.ana)['mensajes'], 0)        # al abrir, leído
        # la lista de chats incluye el grupo
        self.assertContains(self.client.get(reverse('bandeja_mensajes')), reverse('chat_grupo', args=[self.grupo().pk]))

    def test_quien_entra_no_ve_lo_anterior(self):
        self.crear('bob', 'caro')
        self.escribir(self.bob, 'secreto de antes')
        self.client.force_login(self.ana)
        self.assertEqual(self.accion(self.ana, 'anadir', integrante=['dani']).status_code, 200)
        self.escribir(self.bob, 'hola dani')
        html = self.ver(self.dani).content.decode()
        self.assertNotIn('secreto de antes', html)
        self.assertIn('hola dani', html)
        self.assertIn('ana añadió a dani', html)

    def test_solo_los_administradores_gestionan(self):
        self.crear('bob', 'caro')
        self.assertEqual(self.accion(self.bob, 'quitar', usuario='caro').status_code, 403)
        self.assertEqual(self.accion(self.bob, 'anadir', integrante=['dani']).status_code, 403)
        self.assertEqual(self.accion(self.ana, 'admin', usuario='bob').status_code, 200)
        self.assertEqual(self.accion(self.bob, 'quitar', usuario='caro').status_code, 200)  # ahora sí
        self.assertEqual(self.ver(self.caro).status_code, 404)                              # quitada: ya no lo lee
        self.assertEqual(self.accion(self.ana, 'renombrar', nombre='Física').status_code, 200)
        self.assertEqual(self.grupo().nombre, 'Física')

    def test_salir_y_el_admin_pasa_al_mas_antiguo(self):
        self.crear('bob', 'caro')
        r = self.accion(self.ana, 'salir')
        self.assertEqual(r.json()['destino'], reverse('bandeja_mensajes'))
        self.assertEqual(self.ver(self.ana).status_code, 404)
        self.assertTrue(Integrante.objects.get(usuario=self.bob).admin)  # bob era el más antiguo
        self.accion(self.bob, 'salir')
        self.accion(self.caro, 'salir')                                  # el último en salir: el grupo desaparece
        self.assertFalse(Grupo.objects.exists())
        self.assertFalse(Mensaje.objects.filter(grupo__isnull=False).exists())

    def test_bloqueos(self):
        self.crear('bob', 'caro')
        bloquear(self.caro, self.bob)
        self.escribir(self.bob, 'mensaje de bob')
        html = self.ver(self.caro).content.decode()
        self.assertNotIn('mensaje de bob', html)
        self.assertIn('Mensaje de una persona que bloqueaste', html)
        self.assertIn('mensaje de bob', self.ver(self.ana).content.decode())  # los demás sí lo ven
        bloquear(self.ana, self.dani)
        personas, error = validar_nuevos(self.ana, ['dani'], self.grupo())
        self.assertIsNone(personas)                                      # no se añade a quien bloqueaste

    def test_maximo_50(self):
        self.crear('bob', 'caro')
        amigos = []
        for i in range(48):
            u = UsuarioForo.objects.create_user(f'u{i}', password='x')
            u.seguidos.add(self.ana)
            self.ana.seguidos.add(u)
            amigos.append(u.username)
        personas, error = validar_nuevos(self.ana, amigos, self.grupo())
        self.assertIn('como mucho 50', error)                             # 3 + 48 = 51
        self.assertIsNone(validar_nuevos(self.ana, amigos[:47], self.grupo())[1])  # 3 + 47 = 50

    def test_silenciar_quita_los_avisos_push(self):
        self.crear('bob', 'caro')
        self.accion(self.caro, 'silenciar')
        with mock.patch('usuarios.grupos.avisar') as avisar:
            self.escribir(self.bob, 'hola')
        self.assertEqual([c.args[0].username for c in avisar.call_args_list], ['ana'])  # ni bob (quien escribe) ni caro

    def test_avisos_del_grupo_se_acumulan_con_el_nombre(self):
        self.crear('bob', 'caro')
        with mock.patch('usuarios.grupos.avisar') as avisar:
            self.escribir(self.bob, 'hola')
        llamada = avisar.call_args_list[0]
        self.assertEqual(llamada.args[1], self.grupo().nombre)  # título: el grupo; «bob: hola» lo arma sw.js
        self.assertEqual(llamada.kwargs['extra'], {'acumular': True, 'remitente': 'bob', 'grupo': self.grupo().nombre, 'icono': ''})

    def test_editar_borrar_y_nuevos_en_vivo(self):
        self.crear('bob', 'caro')
        self.escribir(self.bob, 'primer intento')
        m = Mensaje.objects.get(contenido='primer intento')
        self.assertEqual(self.client.post(reverse('editar_mensaje', args=[m.pk]), {'contenido': 'corregido'}).status_code, 200)
        aviso = Mensaje.objects.filter(es_aviso=True).first()
        self.assertEqual(self.client.post(reverse('eliminar_mensaje', args=[aviso.pk])).status_code, 404)  # un aviso no se borra
        self.client.force_login(self.ana)
        d = self.client.get(reverse('grupo_nuevos', args=[self.grupo().pk]), {'despues': 0, 'leer': 1}).json()
        self.assertIn('corregido', d['mensajes'])
        self.assertIn('3 integrantes', d['presencia']['texto'])

    def test_denunciar_desde_el_grupo_adjunta_sus_mensajes(self):
        self.crear('bob', 'caro')
        self.escribir(self.bob, 'algo feo en el grupo')
        self.client.force_login(self.caro)
        url = reverse('denunciar_usuario', args=['bob']) + f'?grupo={self.grupo().pk}'
        self.assertEqual(self.client.post(url, {'motivo': 'acoso', 'detalle': 'Me molesta en el grupo'}).status_code, 200)
        r = Reporte.objects.get()
        self.assertIn('[Grupo «Cálculo II»]', r.contenido_copia)
        self.assertIn('bob: algo feo en el grupo', r.contenido_copia)
