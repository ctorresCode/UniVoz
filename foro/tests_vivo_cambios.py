"""Editar y borrar en vivo: los demás lo ven sin recargar (foro/vivo.py + static/js/vivo.js)."""
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from foro import vivo
from foro.models import Hilo, Reporte, Respuesta, Sugerencia
from usuarios.models import UsuarioForo


class EditarYBorrarEnVivoTest(TestCase):
    def setUp(self):
        cache.clear()
        self.ana = UsuarioForo.objects.create_user('ana', password='x')
        self.hilo = Hilo.objects.create(titulo='t', contenido='original', autor=self.ana)
        self.client.force_login(self.ana)

    def eventos(self, hacer):
        """Los eventos que produce `hacer()` (ya confirmados), del más viejo al más nuevo."""
        vivo._cache_local['hasta'] = 0
        _, antes = vivo.eventos_recientes()
        with self.captureOnCommitCallbacks(execute=True):
            hacer()
        vivo._cache_local['hasta'] = 0
        eventos, _ = vivo.eventos_recientes()
        return [(e['eventType'], e['table'], e['new'] or e['old']) for e in reversed(eventos) if e['seq'] > antes]

    def test_editar_un_hilo_avisa(self):
        ev = self.eventos(lambda: self.client.post(reverse('editar_hilo', args=[self.hilo.public_id]), {'contenido': 'editado'}))
        self.assertIn(('UPDATE', 'foro_hilo', {'id': self.hilo.id, 'autor_id': self.ana.id, 'activo': True}), ev)

    def test_un_like_no_cuenta_como_edicion(self):
        bob = UsuarioForo.objects.create_user('bob', password='x')
        self.client.force_login(bob)
        ev = self.eventos(lambda: self.client.post(reverse('boton_like', args=[self.hilo.id]), HTTP_HX_REQUEST='true'))
        self.assertNotIn('UPDATE', [e[0] for e in ev if e[1] == 'foro_hilo'])
        self.assertIn('foro_hilo_likes', [e[1] for e in ev])

    def test_borrar_un_hilo_avisa(self):
        hid = self.hilo.id
        ev = self.eventos(lambda: self.client.post(reverse('eliminar_hilo', args=[self.hilo.public_id])))
        self.assertIn(('DELETE', 'foro_hilo', {'id': hid, 'autor_id': self.ana.id, 'activo': True}), ev)

    def test_editar_una_idea_avisa(self):
        s = Sugerencia.objects.create(usuario=self.ana, contenido='idea')
        ev = self.eventos(lambda: self.client.post(reverse('editar_sugerencia', args=[s.public_id]), {'contenido': 'idea mejor'}))
        self.assertIn(('UPDATE', 'foro_sugerencia', {'id': s.id, 'usuario_id': self.ana.id}), ev)

    def test_lo_que_oculta_moderacion_tambien_desaparece(self):
        r = Respuesta.objects.create(hilo=self.hilo, autor=self.ana, contenido='feo')
        Reporte.objects.create(tipo=Reporte.TIPO_COMENTARIO, motivo='odio', reportado=self.ana, respuesta=r)
        jefa = UsuarioForo.objects.create_user('jefa', password='x', rol=UsuarioForo.ROL_ADMIN)
        self.client.force_login(jefa)
        reporte = Reporte.objects.get()
        ev = self.eventos(lambda: self.client.post(reverse('moderar_reporte', args=[reporte.pk]), {'accion': 'ocultar'}))
        self.assertIn(('UPDATE', 'foro_respuesta', {'id': r.id, 'hilo_id': self.hilo.id, 'autor_id': self.ana.id,
                                                    'respuesta_padre_id': None, 'activo': False}), ev)
        self.assertFalse(Respuesta.objects.get(pk=r.pk).activo)
        # suspender: todos sus hilos se ocultan y avisan
        Reporte.objects.create(tipo=Reporte.TIPO_USUARIO, motivo='acoso', reportado=self.ana)
        reporte = Reporte.objects.filter(estado=Reporte.PENDIENTE).first()
        ev = self.eventos(lambda: self.client.post(reverse('moderar_reporte', args=[reporte.pk]), {'accion': 'suspender'}))
        self.assertIn(('UPDATE', 'foro_hilo', {'id': self.hilo.id, 'autor_id': self.ana.id, 'activo': False}), ev)

    def test_las_paginas_de_detalle_estan_marcadas(self):
        self.assertContains(self.client.get(reverse('detalle_hilo', args=[self.hilo.public_id])), f'data-vivo-hilo="{self.hilo.id}"')
        s = Sugerencia.objects.create(usuario=self.ana, contenido='idea')
        self.assertContains(self.client.get(reverse('detalle_sugerencia', args=[s.public_id])), f'data-vivo-sugerencia="{s.id}"')
