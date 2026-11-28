"""Invitaciones: enlace propio, conexión al registrarse, cuándo “cuenta”, insignias y puntos (usuarios/invitaciones.py)."""
from datetime import timedelta
from unittest import mock

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from foro import guerra
from foro.models import ActividadDiaria
from usuarios import invitaciones
from usuarios.models import Universidad, UsuarioForo

CLAVE = 'Xk9!mPq2zL'


class InvitacionesTest(TestCase):
    def setUp(self):
        cache.clear()
        self.uni = Universidad.objects.create(nombre='UNAPEC')
        self.carlos = UsuarioForo.objects.create_user('carlos', password=CLAVE, universidad=self.uni,
                                                      date_joined=timezone.now() - timedelta(days=30))

    def registrar(self, nombre='nuevo'):
        return self.client.post(reverse('registro'), {
            'username': nombre, 'universidad': self.uni.id, 'password1': CLAVE, 'password2': CLAVE,
            'mayor_edad': 'on', 'consentimiento': 'on'})

    def invitado(self, nombre='nuevo', dias=0):
        u = UsuarioForo.objects.create_user(nombre, password=CLAVE, universidad=self.uni, invitado_por=self.carlos)
        for d in range(dias):
            ActividadDiaria.objects.create(usuario=u, fecha=timezone.localdate() - timedelta(days=d))
        return u

    # ---------- el enlace ----------
    def test_el_enlace_muestra_quien_invita_y_lo_recuerda(self):
        r = self.client.get(reverse('invitacion', args=['Carlos']))  # sin importar mayúsculas
        self.assertContains(r, 'te invita a UniVoz')
        self.assertContains(r, '<meta name="robots" content="noindex" />', html=False)
        self.assertContains(r, 'carlos te invita a UniVoz')  # vista previa de WhatsApp
        self.assertEqual(r.cookies[invitaciones.COOKIE].value, 'carlos')

    def test_enlace_de_alguien_que_no_existe_lleva_al_registro(self):
        r = self.client.get(reverse('invitacion', args=['nadie']))
        self.assertRedirects(r, reverse('registro'), fetch_redirect_response=False)
        self.assertNotIn(invitaciones.COOKIE, r.cookies)

    def test_con_sesion_lleva_a_su_carnet(self):
        self.client.force_login(UsuarioForo.objects.create_user('ana', password=CLAVE))
        r = self.client.get(reverse('invitacion', args=['carlos']))
        self.assertRedirects(r, reverse('perfil_usuario', args=['carlos']), fetch_redirect_response=False)

    # ---------- al registrarse ----------
    def test_registrarse_con_invitacion_los_conecta(self):
        self.client.get(reverse('invitacion', args=['carlos']))
        self.assertContains(self.client.get(reverse('registro')), 'Te invitó <strong>carlos</strong>', html=False)
        r = self.registrar()
        nuevo = UsuarioForo.objects.get(username='nuevo')
        self.assertEqual(nuevo.invitado_por, self.carlos)
        self.assertEqual(nuevo.origen, 'Invitación')
        self.assertTrue(nuevo.seguidos.filter(pk=self.carlos.pk).exists())   # se siguen los dos:
        self.assertTrue(self.carlos.seguidos.filter(pk=nuevo.pk).exists())   # ya pueden chatear
        self.assertIsNone(nuevo.invitacion_contada)                          # aún no cuenta
        self.assertEqual(r.cookies[invitaciones.COOKIE].value, '')           # la invitación ya se usó

    def test_sin_invitacion_no_cambia_nada(self):
        self.registrar()
        nuevo = UsuarioForo.objects.get(username='nuevo')
        self.assertIsNone(nuevo.invitado_por)
        self.assertFalse(nuevo.seguidos.exists())

    def test_invitacion_de_una_cuenta_suspendida_no_vale(self):
        self.client.get(reverse('invitacion', args=['carlos']))
        UsuarioForo.objects.filter(pk=self.carlos.pk).update(is_active=False)
        self.registrar()
        self.assertIsNone(UsuarioForo.objects.get(username='nuevo').invitado_por)

    # ---------- cuándo cuenta ----------
    def test_cuenta_al_tercer_dia_distinto_y_avisa_una_vez(self):
        nuevo = self.invitado(dias=2)
        with mock.patch('foro.push.avisar') as avisar:
            self.assertFalse(invitaciones.revisar(nuevo.pk))       # 2 días: todavía no
            ActividadDiaria.objects.create(usuario=nuevo, fecha=timezone.localdate() - timedelta(days=5))
            self.assertTrue(invitaciones.revisar(nuevo.pk))        # 3 días: cuenta
            self.assertFalse(invitaciones.revisar(nuevo.pk))       # y solo una vez
        self.assertEqual(avisar.call_count, 1)
        destinatario, titulo, cuerpo = avisar.call_args.args[:3]
        self.assertEqual((destinatario, titulo), (self.carlos, 'Tu invitación cuenta'))
        self.assertIn('nuevo ya es parte de UniVoz', cuerpo)
        self.assertEqual(invitaciones.contados(self.carlos), 1)

    def test_al_entrar_un_dia_nuevo_se_revisa_sola(self):
        nuevo = self.invitado(dias=0)
        for d in (1, 2):
            ActividadDiaria.objects.create(usuario=nuevo, fecha=timezone.localdate() - timedelta(days=d))
        self.client.force_login(nuevo)
        with mock.patch('foro.push.avisar'):
            self.client.get(reverse('invitar'))  # hoy es el 3.er día distinto (foro/actividad.py lo anota)
        nuevo.refresh_from_db()
        self.assertIsNotNone(nuevo.invitacion_contada)

    def test_la_tercera_avisa_la_insignia(self):
        for i in range(2):
            u = self.invitado(f'amigo{i}', dias=3)
            with mock.patch('foro.push.avisar'):
                invitaciones.revisar(u.pk)
        tercero = self.invitado('amigo2', dias=3)
        with mock.patch('foro.push.avisar') as avisar:
            invitaciones.revisar(tercero.pk)
        self.assertIn('“Conector”', avisar.call_args.args[2])

    def test_cuentas_suspendidas_dejan_de_contar(self):
        u = self.invitado(dias=3)
        with mock.patch('foro.push.avisar'):
            invitaciones.revisar(u.pk)
        UsuarioForo.objects.filter(pk=u.pk).update(is_active=False)
        self.assertEqual(invitaciones.contados(self.carlos), 0)

    # ---------- insignias, página y ranking ----------
    def test_niveles_de_insignia(self):
        self.assertIsNone(invitaciones.insignia(2))
        self.assertEqual(invitaciones.insignia(3)['nombre'], 'Conector')
        self.assertEqual(invitaciones.insignia(12)['nombre'], 'Embajador')
        self.assertEqual(invitaciones.insignia(40)['nombre'], 'Leyenda del campus')
        self.assertEqual(invitaciones.siguiente_nivel(4)['faltan'], 6)
        self.assertIsNone(invitaciones.siguiente_nivel(25))

    def test_la_insignia_sale_en_el_carnet(self):
        for i in range(3):
            self.invitado(f'amigo{i}').__class__.objects.filter(username=f'amigo{i}').update(invitacion_contada=timezone.now())
        self.client.force_login(self.carlos)
        self.assertContains(self.client.get(reverse('perfil_usuario', args=['carlos'])), 'Conector')

    def test_pagina_invitar(self):
        contado = self.invitado('ana', dias=0)
        UsuarioForo.objects.filter(pk=contado.pk).update(invitacion_contada=timezone.now())
        self.invitado('bea')
        self.client.force_login(self.carlos)
        r = self.client.get(reverse('invitar'))
        self.assertContains(r, '/i/carlos/')
        self.assertContains(r, 'wa.me/?text=')
        self.assertContains(r, 'Aún no cuenta')          # bea
        self.assertEqual(r.context['total'], 1)            # solo ana cuenta
        self.assertEqual(r.context['ranking'], [(self.carlos, 1)])
        self.assertEqual(r.context['siguiente']['faltan'], 2)

    def test_la_pagina_pide_sesion(self):
        self.assertEqual(self.client.get(reverse('invitar')).status_code, 302)

    # ---------- Guerra de Campus ----------
    def test_cada_amigo_que_cuenta_suma_puntos_a_su_universidad(self):
        u = self.invitado(dias=3)
        with mock.patch('foro.push.avisar'):
            invitaciones.revisar(u.pk)
        self.invitado('pendiente', dias=1)  # aún no cuenta: no suma
        cache.clear()
        self.assertEqual({x.nombre: p for x, p in guerra.ranking(guerra.inicio_semana())},
                         {'UNAPEC': guerra.PUNTOS_INVITACION})
