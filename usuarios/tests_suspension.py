"""Suspender y reactivar cuentas (usuarios/suspension.py)."""
import json
from unittest import mock

from django.contrib.admin.sites import AdminSite
from django.contrib.messages.storage.fallback import FallbackStorage
from django.core.cache import cache
from django.test import RequestFactory, TestCase
from django.urls import reverse

from foro.models import Hilo, Respuesta
from usuarios.admin import UsuarioForoAdmin
from usuarios.models import SuscripcionPush, UsuarioForo
from usuarios.suspension import reactivar, suspender


class SuspensionTest(TestCase):
    def setUp(self):
        cache.clear()
        self.malo = UsuarioForo.objects.create_user('malo', password='x')
        self.ana = UsuarioForo.objects.create_user('ana', password='x')
        self.yo = UsuarioForo.objects.create_user('jefe', password='x', rol=UsuarioForo.ROL_ADMIN)
        self.visible = Hilo.objects.create(titulo='t', contenido='normal', autor=self.malo)
        # ya estaba oculto por un reporte antes de suspender: debe seguir oculto al reactivar
        self.reportado = Hilo.objects.create(titulo='t', contenido='feo', autor=self.malo, activo=False)
        self.comentario = Respuesta.objects.create(hilo=self.visible, autor=self.malo, contenido='c')

    def cuenta(self, u):
        return UsuarioForo.objects.filter(pk=u.pk)

    def test_suspender_oculta_solo_lo_visible_y_reactivar_lo_devuelve(self):
        self.assertEqual(suspender(self.cuenta(self.malo)), 1)
        self.malo.refresh_from_db()
        self.assertFalse(self.malo.is_active)
        self.assertFalse(Hilo.objects.filter(autor=self.malo, activo=True).exists())
        self.assertFalse(Respuesta.objects.get(pk=self.comentario.pk).activo)
        self.assertFalse(Hilo.objects.get(pk=self.reportado.pk).oculto_por_suspension)  # no lo ocultó la suspensión

        self.assertEqual(reactivar(self.cuenta(self.malo)), 1)
        self.malo.refresh_from_db()
        self.assertTrue(self.malo.is_active)
        self.assertTrue(Hilo.objects.get(pk=self.visible.pk).activo)            # vuelve
        self.assertTrue(Respuesta.objects.get(pk=self.comentario.pk).activo)    # vuelve
        self.assertFalse(Hilo.objects.get(pk=self.reportado.pk).activo)          # lo del reporte sigue oculto
        self.assertFalse(Hilo.objects.filter(oculto_por_suspension=True).exists())

    def test_nunca_se_suspende_a_un_admin(self):
        self.assertEqual(suspender(self.cuenta(self.yo)), 0)
        self.yo.refresh_from_db()
        self.assertTrue(self.yo.is_active)

    def test_suspender_dos_veces_no_pierde_la_marca(self):
        suspender(self.cuenta(self.malo))
        suspender(self.cuenta(self.malo))  # ya suspendida: no hace nada
        reactivar(self.cuenta(self.malo))
        self.assertTrue(Hilo.objects.get(pk=self.visible.pk).activo)

    def test_cuenta_suspendida_no_recibe_notificaciones(self):
        from foro.push import avisar
        SuscripcionPush.objects.create(usuario=self.malo, endpoint='https://push.example/x', p256dh='p', auth='a')
        suspender(self.cuenta(self.malo))
        self.malo.refresh_from_db()
        with self.settings(VAPID_PUBLIC_KEY='a', VAPID_PRIVATE_KEY='b'), mock.patch('foro.push.transaction.on_commit') as al_confirmar:
            avisar(self.malo, 'Hola', 'mensaje')
        al_confirmar.assert_not_called()

    def test_a_una_cuenta_suspendida_no_se_le_puede_escribir(self):
        self.malo.seguidos.add(self.ana)
        self.ana.seguidos.add(self.malo)
        suspender(self.cuenta(self.malo))
        self.client.force_login(self.ana)
        r = self.client.post(reverse('chat_usuario', args=['malo']), {'contenido': 'hola'}, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(r.status_code, 403)
        self.assertIn('suspendida', json.loads(r.content)['error'])

    def test_acciones_del_panel_de_admin(self):
        modelo = UsuarioForoAdmin(UsuarioForo, AdminSite())
        peticion = RequestFactory().post('/')
        peticion.user = self.yo
        peticion.session = {}
        peticion._messages = FallbackStorage(peticion)
        modelo.suspender(peticion, self.cuenta(self.malo))
        self.assertFalse(Hilo.objects.get(pk=self.visible.pk).activo)  # antes, desde aquí no se ocultaba nada
        modelo.reactivar(peticion, self.cuenta(self.malo))
        self.assertTrue(Hilo.objects.get(pk=self.visible.pk).activo)
