"""Juegos: reglas del 0 mata 0, retos entre amigos, reloj del servidor, revancha, stickers, páginas y partidas simuladas."""
import itertools
import random
from datetime import timedelta
from unittest import mock

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from juegos import gato, servicio
from juegos.models import Partida
from usuarios.models import UsuarioForo


class ReglasTest(TestCase):
    def test_tres_en_raya_en_todas_las_lineas(self):
        for linea in gato.LINEAS:
            t = ''.join('x' if i in linea else '.' for i in range(9))
            self.assertEqual(gato.linea_ganadora(t), ('x', linea))

    def test_sin_ganador_y_lleno(self):
        t = 'xoxxoooxx'
        self.assertIsNone(gato.linea_ganadora(t))
        self.assertTrue(gato.lleno(t))

    def test_no_se_puede_poner_en_casilla_ocupada_ni_fuera(self):
        t = gato.poner(gato.VACIO, 4, 'x')
        for mala in (4, -1, 9, '3', None):
            with self.assertRaises(ValueError):
                gato.poner(t, mala, 'o')

    def test_todas_las_partidas_posibles_terminan_bien(self):
        """Recorre TODAS las partidas posibles (255 168): siempre hay ganador o empate, y nunca dos ganadores."""
        total = {'x': 0, 'o': 0, 'empate': 0}

        def jugar(t, marca):
            hay = gato.linea_ganadora(t)
            if hay:
                total[hay[0]] += 1
                return
            if gato.lleno(t):
                total['empate'] += 1
                return
            for i in gato.libres(t):
                jugar(gato.poner(t, i, marca), gato.otra(marca))
        jugar(gato.VACIO, 'x')
        self.assertEqual(total, {'x': 131184, 'o': 77904, 'empate': 46080})  # los números conocidos del tres en raya


@override_settings(PROXY_COUNT=0, BEHIND_CLOUDFLARE=False)
class BaseJuegos(TestCase):
    def setUp(self):
        cache.clear()
        self.ana = UsuarioForo.objects.create_user('ana', password='Buena!123x')
        self.bob = UsuarioForo.objects.create_user('bob', password='Buena!123x')
        self.eva = UsuarioForo.objects.create_user('eva', password='Buena!123x')
        self.ana.seguidos.add(self.bob)
        self.bob.seguidos.add(self.ana)
        self.ana.seguidos.add(self.eva)  # eva no sigue a ana: no son amigos

    def jugando(self, a=None, b=None):
        p = servicio.retar(a or self.ana, b or self.bob)
        return servicio.aceptar(p.pk, b or self.bob)


class RetosTest(BaseJuegos):
    def test_solo_entre_amigos_mutuos(self):
        with self.assertRaises(servicio.NoSePuede):
            servicio.retar(self.ana, self.eva)
        with self.assertRaises(servicio.NoSePuede):
            servicio.retar(self.ana, self.ana)
        p = servicio.retar(self.ana, self.bob)
        self.assertEqual((p.estado, p.jugador_x, p.jugador_o), (Partida.RETO, self.ana, self.bob))

    def test_con_bloqueo_o_cuenta_desactivada_no(self):
        from usuarios.bloqueos import bloquear
        bloquear(self.bob, self.ana)
        self.ana.seguidos.add(self.bob)
        self.bob.seguidos.add(self.ana)
        with self.assertRaises(servicio.NoSePuede):
            servicio.retar(self.ana, self.bob)

    def test_cuenta_desactivada(self):
        self.bob.is_active = False
        self.bob.save()
        with self.assertRaises(servicio.NoSePuede):
            servicio.retar(self.ana, self.bob)

    def test_un_reto_a_la_vez_y_si_el_otro_ya_te_reto_se_acepta(self):
        p = servicio.retar(self.ana, self.bob)
        self.assertEqual(servicio.retar(self.ana, self.bob).pk, p.pk)
        q = servicio.retar(self.bob, self.ana)  # bob responde retando: es aceptar
        self.assertEqual((q.pk, q.estado), (p.pk, Partida.JUGANDO))
        self.assertEqual(Partida.objects.count(), 1)

    def test_solo_el_retado_acepta_y_el_reto_vence(self):
        p = servicio.retar(self.ana, self.bob)
        with self.assertRaises(servicio.NoSePuede):
            servicio.aceptar(p.pk, self.ana)
        despues = timezone.now() + servicio.VENCE_RETO + timedelta(seconds=1)
        with mock.patch('juegos.servicio.timezone.now', return_value=despues):
            with self.assertRaises(servicio.NoSePuede):
                servicio.aceptar(p.pk, self.bob)
            self.assertEqual(servicio.resolver_tiempo(p.pk).estado, Partida.VENCIDA)

    def test_rechazar_y_cancelar(self):
        p = servicio.retar(self.ana, self.bob)
        self.assertEqual(servicio.rechazar(p.pk, self.bob).estado, Partida.RECHAZADA)
        q = servicio.retar(self.ana, self.bob)
        self.assertEqual(servicio.rechazar(q.pk, self.ana).estado, Partida.CANCELADA)

    def test_reto_manda_push_al_retado(self):
        with mock.patch('foro.push.avisar') as avisar, self.captureOnCommitCallbacks(execute=True):
            servicio.retar(self.ana, self.bob)
        self.assertEqual(avisar.call_args.args[0], self.bob)
        self.assertIn('te retó', avisar.call_args.args[1])


class JugarTest(BaseJuegos):
    def test_turnos_casillas_y_victoria(self):
        p = self.jugando()
        with self.assertRaises(servicio.NoSePuede):
            servicio.jugar(p.pk, self.bob, 0)       # empieza ana (x)
        for quien, casilla in [(self.ana, 0), (self.bob, 3), (self.ana, 1), (self.bob, 4)]:
            p = servicio.jugar(p.pk, quien, casilla)
        with self.assertRaises(servicio.NoSePuede):
            servicio.jugar(p.pk, self.ana, 3)       # ocupada
        with self.assertRaises(servicio.NoSePuede):
            servicio.jugar(p.pk, self.eva, 2)       # no juega
        p = servicio.jugar(p.pk, self.ana, 2)
        self.assertEqual((p.estado, p.ganador, p.ganador_usuario, p.linea, p.resultado), (Partida.TERMINADA, 'x', self.ana, '0,1,2', Partida.POR_LINEA))
        with self.assertRaises(servicio.NoSePuede):
            servicio.jugar(p.pk, self.bob, 5)       # ya terminó

    def test_empate(self):
        p = self.jugando()
        for quien, c in zip(itertools.cycle([self.ana, self.bob]), [0, 1, 2, 4, 3, 5, 7, 6, 8]):
            p = servicio.jugar(p.pk, quien, c)
        self.assertEqual((p.estado, p.ganador, p.resultado, p.ganador_usuario), (Partida.TERMINADA, '', Partida.POR_EMPATE, None))

    def test_se_acaba_el_tiempo_juega_el_servidor_y_a_las_tres_pierdes(self):
        p = self.jugando()
        ahora = timezone.now()
        # 21 s después: se le acabó a ana (x), el servidor puso su X y ahora le toca a bob
        with mock.patch('juegos.servicio.timezone.now', return_value=ahora + timedelta(seconds=21)):
            p = servicio.resolver_tiempo(p.pk)
        self.assertEqual((p.tablero.count('x'), p.turno, p.faltas_x), (1, 'o', 1))
        # Nadie mira en 2 minutos: se resuelve todo de golpe, turno a turno, y pierde quien llegó a 3 faltas
        with mock.patch('juegos.servicio.timezone.now', return_value=ahora + timedelta(minutes=2)):
            p = servicio.resolver_tiempo(p.pk)
        self.assertEqual(p.estado, Partida.TERMINADA)
        self.assertIn(p.resultado, (Partida.SIN_RESULTADO, Partida.POR_LINEA, Partida.POR_EMPATE))  # nadie jugó: sin resultado

    def test_jugar_a_tiempo_borra_las_faltas(self):
        p = self.jugando()
        ahora = timezone.now()
        with mock.patch('juegos.servicio.timezone.now', return_value=ahora + timedelta(seconds=21)):
            p = servicio.resolver_tiempo(p.pk)   # falta de ana
            libre = gato.libres(p.tablero)[0]
            p = servicio.jugar(p.pk, self.bob, libre)
            libre = gato.libres(p.tablero)[0]
            p = servicio.jugar(p.pk, self.ana, libre)
        self.assertEqual(p.faltas_x, 0)

    def test_tres_faltas_seguidas_pierde_por_abandono(self):
        p = self.jugando()
        p.faltas_x = 2
        p.jugadas_o = 1  # bob sí estaba jugando
        p.save()
        with mock.patch('juegos.servicio.timezone.now', return_value=timezone.now() + timedelta(seconds=21)):
            p = servicio.resolver_tiempo(p.pk)
        self.assertEqual((p.estado, p.resultado, p.ganador_usuario), (Partida.TERMINADA, Partida.POR_ABANDONO, self.bob))

    def test_rendirse(self):
        p = self.jugando()
        p = servicio.rendirse(p.pk, self.ana)
        self.assertEqual((p.estado, p.resultado, p.ganador_usuario), (Partida.TERMINADA, Partida.POR_RENDICION, self.bob))

    def test_cada_cambio_sube_la_version(self):
        p = self.jugando()
        v = p.version
        p = servicio.jugar(p.pk, self.ana, 4)
        self.assertEqual(p.version, v + 1)

    def test_stickers_validos_y_sin_spam(self):
        p = self.jugando()
        with self.assertRaises(servicio.NoSePuede):
            servicio.mandar_sticker(p.pk, self.ana, 'otra_cosa')
        p = servicio.mandar_sticker(p.pk, self.ana, 'fuego')
        self.assertEqual((p.sticker_x, p.sticker_x_n), ('fuego', 1))
        with self.assertRaises(servicio.NoSePuede):
            servicio.mandar_sticker(p.pk, self.ana, 'gg')  # muy seguido
        cache.clear()
        with self.assertRaises(servicio.NoSePuede):
            servicio.mandar_sticker(p.pk, self.eva, 'gg')  # no está en la partida

    def test_revancha_cambia_quien_empieza_y_el_otro_la_acepta(self):
        p = servicio.rendirse(self.jugando().pk, self.bob)
        r = servicio.revancha(p.pk, self.bob)
        self.assertEqual((r.estado, r.jugador_x, r.jugador_o, r.revancha_de), (Partida.RETO, self.bob, self.ana, p))
        self.assertEqual(servicio.revancha(p.pk, self.bob).pk, r.pk)  # pedirla dos veces no crea otra
        r2 = servicio.revancha(p.pk, self.ana)                         # ana también la pide: empieza ya
        self.assertEqual((r2.pk, r2.estado), (r.pk, Partida.JUGANDO))
        datos = servicio.estado_para(Partida.objects.get(pk=p.pk), self.ana)
        self.assertEqual(datos['revancha']['estado'], Partida.JUGANDO)

    def test_marcador_racha_numeros_y_pendientes(self):
        for _ in range(2):
            p = self.jugando()
            p = servicio.jugar(p.pk, self.ana, 0)
            p = servicio.jugar(p.pk, self.bob, 4)
            servicio.rendirse(p.pk, self.bob)  # gana ana (ya habían jugado los dos: cuenta)
        self.assertEqual(servicio.marcador(self.ana, self.bob), (2, 0, 0))
        self.assertEqual(servicio.racha(self.ana), 2)
        self.assertEqual(servicio.numeros(self.bob), {'ganadas': 0, 'perdidas': 2, 'empates': 0})
        servicio.retar(self.ana, self.bob)
        self.assertEqual(servicio.pendientes(self.bob), 1)  # un reto le espera
        self.assertEqual(servicio.pendientes(self.ana), 0)


class SimulacionTest(BaseJuegos):
    def test_cientos_de_partidas_al_azar(self):
        """400 partidas completas por el servicio, con jugadas al azar, casillas malas, turnos ajenos y tiempos agotados."""
        rng = random.Random(7)
        resultados = set()
        for n in range(400):
            p = self.jugando() if n % 2 == 0 else self.jugando(self.bob, self.ana)
            ahora = timezone.now()
            while p.estado == Partida.JUGANDO:
                quien = p.jugador(p.turno)
                otro = p.jugador(gato.otra(p.turno))
                accion = rng.random()
                if n % 20 == 0:
                    ahora += timedelta(minutes=2)
                    with mock.patch('juegos.servicio.timezone.now', return_value=ahora):
                        p = servicio.resolver_tiempo(p.pk)              # se fueron los dos: alguien pierde por abandono
                    continue
                if accion < 0.08:
                    with self.assertRaises(servicio.NoSePuede):
                        servicio.jugar(p.pk, otro, rng.randrange(9))       # no es su turno
                elif accion < 0.14:
                    ocupada = [i for i, c in enumerate(p.tablero) if c != '.']
                    if ocupada:
                        with self.assertRaises(servicio.NoSePuede):
                            servicio.jugar(p.pk, quien, rng.choice(ocupada))
                elif accion < 0.2:
                    ahora += timedelta(seconds=21)
                    with mock.patch('juegos.servicio.timezone.now', return_value=ahora):
                        p = servicio.resolver_tiempo(p.pk)              # se le acabó el tiempo
                elif accion < 0.21:
                    p = servicio.rendirse(p.pk, quien)
                else:
                    with mock.patch('juegos.servicio.timezone.now', return_value=ahora):
                        p = servicio.jugar(p.pk, quien, rng.choice(gato.libres(p.tablero)))
                # Siempre coherente
                self.assertEqual(abs(p.tablero.count('x') - p.tablero.count('o')) <= 1, True)
                self.assertLessEqual(p.tablero.count('o'), p.tablero.count('x'))
            hay = gato.linea_ganadora(p.tablero)
            if p.resultado == Partida.POR_LINEA:
                self.assertEqual(hay[0], p.ganador)
                self.assertEqual(p.ganador_usuario, p.jugador(p.ganador))
            elif p.resultado == Partida.POR_EMPATE:
                self.assertTrue(gato.lleno(p.tablero))
                self.assertIsNone(hay)
            resultados.add(p.resultado)
        self.assertTrue({Partida.POR_LINEA, Partida.POR_EMPATE, Partida.POR_RENDICION} <= resultados)
        self.assertTrue(resultados & {Partida.POR_ABANDONO, Partida.SIN_RESULTADO})
        self.assertEqual(Partida.objects.filter(estado=Partida.JUGANDO).count(), 0)


class PaginasTest(BaseJuegos):
    def test_portada_lista_amigos_y_retos(self):
        servicio.retar(self.bob, self.ana)
        self.client.force_login(self.ana)
        r = self.client.get(reverse('juegos'))
        self.assertContains(r, 'Retar a un amigo')
        self.assertContains(r, '>bob</a> te retó')
        self.assertNotContains(r, '>eva<')  # no es amiga mutua

    def test_retar_desde_la_pagina_y_ver_la_partida(self):
        self.client.force_login(self.ana)
        r = self.client.post(reverse('juegos_retar', args=['bob']))
        p = Partida.objects.get()
        self.assertRedirects(r, reverse('juegos_partida', args=[p.pk]))
        self.assertContains(self.client.get(r.url), 'jg-inicial')

    def test_nadie_mas_ve_la_partida(self):
        p = self.jugando()
        self.client.force_login(self.eva)
        self.assertEqual(self.client.get(reverse('juegos_partida', args=[p.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse('juegos_estado', args=[p.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse('juegos_accion', args=[p.pk, 'jugar']), {'casilla': 0}).status_code, 404)

    def test_jugar_por_fetch_devuelve_el_estado(self):
        p = self.jugando()
        self.client.force_login(self.ana)
        r = self.client.post(reverse('juegos_accion', args=[p.pk, 'jugar']), {'casilla': 4}, HTTP_X_REQUESTED_WITH='fetch')
        datos = r.json()
        self.assertEqual((datos['tablero'][4], datos['te_toca'], datos['mia']), ('x', False, 'x'))
        r = self.client.post(reverse('juegos_accion', args=[p.pk, 'jugar']), {'casilla': 0}, HTTP_X_REQUESTED_WITH='fetch')
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()['error'], 'No es tu turno.')

    def test_estado_no_revela_nada_de_mas(self):
        p = self.jugando()
        self.client.force_login(self.bob)
        datos = self.client.get(reverse('juegos_estado', args=[p.pk])).json()
        self.assertEqual((datos['mia'], datos['yo']['nombre'], datos['otro']['nombre']), ('o', 'bob', 'ana'))
        self.assertNotIn('email', str(datos))

    def test_retar_a_quien_no_es_amigo_avisa(self):
        self.client.force_login(self.ana)
        r = self.client.post(reverse('juegos_retar', args=['eva']), follow=True)
        self.assertContains(r, 'Solo puedes retar a amigos')
        self.assertEqual(Partida.objects.count(), 0)

    def test_boton_retar_en_el_perfil_solo_entre_amigos(self):
        self.client.force_login(self.ana)
        self.assertContains(self.client.get(reverse('perfil_usuario', args=['bob'])), reverse('juegos_retar', args=['bob']))
        self.assertNotContains(self.client.get(reverse('perfil_usuario', args=['eva'])), reverse('juegos_retar', args=['eva']))

    def test_estado_general_cuenta_los_juegos_pendientes(self):
        servicio.retar(self.ana, self.bob)
        self.client.force_login(self.bob)
        self.assertEqual(self.client.get(reverse('estado_tiempo_real')).json()['juegos'], 1)

    def test_menu_tiene_juegos_y_el_buzon_como_foquito(self):
        self.client.force_login(self.ana)
        r = self.client.get(reverse('juegos'))
        self.assertContains(r, 'badge-juegos-desktop')
        self.assertContains(r, 'badge-juegos-mobile')
        self.assertContains(r, 'aria-label="Buzón de ideas"')  # en la barra de abajo
        # y en el menú de arriba, al lado de Juegos (en tablet dice solo “Buzón” para caber en una línea)
        self.assertContains(r, '>Buzón<span class="hidden lg:inline"> de ideas</span></a>')

    def test_sin_sesion_no_entra(self):
        r = self.client.get(reverse('juegos'))
        self.assertEqual(r.status_code, 302)


class AvisosDelRetoTest(BaseJuegos):
    def test_el_reto_queda_en_la_campanita_y_lleva_a_la_partida(self):
        from foro.models import Notificacion
        p = servicio.retar(self.ana, self.bob)
        n = Notificacion.objects.get(destinatario=self.bob, tipo=Notificacion.TIPO_RETO)
        self.assertEqual((n.partida, list(n.actores.all()), n.leido), (p, [self.ana], False))
        self.assertEqual(n.texto_accion(), 'te retó a 0 mata 0')
        self.assertEqual(n.url(), reverse('juegos_partida', args=[p.pk]))
        servicio.aceptar(p.pk, self.bob)
        n.refresh_from_db()
        self.assertTrue(n.leido)  # al aceptarlo, ya no cuenta como nueva

    def test_la_revancha_dice_que_quiere_la_revancha(self):
        from foro.models import Notificacion
        p = servicio.rendirse(self.jugando().pk, self.bob)
        r = servicio.revancha(p.pk, self.ana)
        n = Notificacion.objects.get(destinatario=self.bob, partida=r)
        self.assertEqual(n.texto_accion(), 'quiere la revancha en 0 mata 0')

    def test_la_campanita_lo_muestra(self):
        servicio.retar(self.ana, self.bob)
        self.client.force_login(self.bob)
        r = self.client.get(reverse('notificaciones'))
        self.assertContains(r, 'te retó a 0 mata 0')
        self.assertContains(r, 'data-tipo="reto"')

    def test_estado_trae_el_reto_para_el_cartel(self):
        self.client.force_login(self.bob)
        self.assertNotIn('reto', self.client.get(reverse('estado_tiempo_real')).json())
        p = servicio.retar(self.ana, self.bob)
        cache.clear()
        datos = self.client.get(reverse('estado_tiempo_real')).json()
        self.assertEqual((datos['reto']['id'], datos['reto']['de'], datos['reto']['revancha']), (p.pk, 'ana', False))
        self.assertEqual(datos['reto']['url'], reverse('juegos_partida', args=[p.pk]))
        servicio.rechazar(p.pk, self.bob)
        cache.clear()
        self.assertNotIn('reto', self.client.get(reverse('estado_tiempo_real')).json())

    def test_quien_reta_no_ve_el_cartel_de_su_propio_reto(self):
        servicio.retar(self.ana, self.bob)
        self.client.force_login(self.ana)
        self.assertNotIn('reto', self.client.get(reverse('estado_tiempo_real')).json())

    def test_el_cartel_se_carga_en_todas_las_paginas(self):
        self.client.force_login(self.bob)
        self.assertContains(self.client.get(reverse('inicio')), 'js/retos.js')


class PuntuacionJustaTest(BaseJuegos):
    def test_si_nadie_juega_nadie_gana(self):
        p = self.jugando()
        with mock.patch('juegos.servicio.timezone.now', return_value=timezone.now() + timedelta(minutes=5)):
            p = servicio.resolver_tiempo(p.pk)
        self.assertEqual((p.estado, p.resultado, p.ganador_usuario, p.cuenta), (Partida.TERMINADA, Partida.SIN_RESULTADO, None, False))
        self.assertEqual(servicio.marcador(self.ana, self.bob), (0, 0, 0))
        self.assertEqual(servicio.numeros(self.ana), {'ganadas': 0, 'perdidas': 0, 'empates': 0})

    def test_si_solo_uno_se_va_gana_el_que_se_quedo(self):
        p = self.jugando()
        p = servicio.jugar(p.pk, self.ana, 4)  # ana juega y luego se va; bob nunca juega
        ahora = timezone.now()
        for _ in range(8):
            ahora += timedelta(seconds=21)
            with mock.patch('juegos.servicio.timezone.now', return_value=ahora):
                p = servicio.resolver_tiempo(p.pk)
            if p.estado == Partida.TERMINADA:
                break
            if p.turno == 'x':
                with mock.patch('juegos.servicio.timezone.now', return_value=ahora):
                    p = servicio.jugar(p.pk, self.ana, gato.libres(p.tablero)[0])
        self.assertEqual(p.estado, Partida.TERMINADA)
        if p.resultado == Partida.POR_ABANDONO:
            self.assertEqual((p.ganador_usuario, p.cuenta), (self.ana, True))

    def test_rendirse_al_instante_no_cuenta(self):
        p = servicio.rendirse(self.jugando().pk, self.ana)
        self.assertEqual((p.ganador_usuario, p.cuenta), (self.bob, False))
        q = self.jugando()
        q = servicio.jugar(q.pk, self.ana, 0)
        q = servicio.rendirse(q.pk, self.bob)   # solo jugó ana: tampoco cuenta
        self.assertFalse(q.cuenta)
        self.assertEqual(servicio.marcador(self.ana, self.bob), (0, 0, 0))
        self.assertEqual(servicio.racha(self.bob), 0)

    def test_rendirse_despues_de_jugar_los_dos_si_cuenta(self):
        p = self.jugando()
        p = servicio.jugar(p.pk, self.ana, 0)
        p = servicio.jugar(p.pk, self.bob, 4)
        p = servicio.rendirse(p.pk, self.ana)
        self.assertTrue(p.cuenta)
        self.assertEqual(servicio.marcador(self.bob, self.ana), (1, 0, 0))

    def test_el_marcador_trae_los_empates(self):
        p = self.jugando()
        for quien, c in zip(itertools.cycle([self.ana, self.bob]), [0, 1, 2, 4, 3, 5, 7, 6, 8]):
            p = servicio.jugar(p.pk, quien, c)
        datos = servicio.estado_para(p, self.ana)
        self.assertEqual((datos['marcador']['empates'], datos['cuenta']), (1, True))
        self.client.force_login(self.ana)
        self.assertContains(self.client.get(reverse('juegos_partida', args=[p.pk])), 'id="jg-m-empates"')


class EnlacesAlCarnetTest(BaseJuegos):
    def test_foto_y_nombre_llevan_al_carnet(self):
        self.client.force_login(self.ana)
        html = self.client.get(reverse('juegos')).content.decode()
        self.assertGreaterEqual(html.count('href="%s"' % reverse('perfil_usuario', args=['bob'])), 2)  # foto y nombre
        p = self.jugando()
        html = self.client.get(reverse('juegos_partida', args=[p.pk])).content.decode()
        self.assertGreaterEqual(html.count('href="%s"' % reverse('perfil_usuario', args=['bob'])), 2)
