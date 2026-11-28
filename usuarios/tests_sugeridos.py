from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from foro.models import Hilo, Respuesta
from usuarios import sugeridos
from usuarios.bloqueos import bloquear
from usuarios.models import PersonaDescartada, Universidad, UsuarioForo


ULTIMAS = []


def nombres(usuario, cantidad=20):
    return [(p.username, p.motivo) for p in sugeridos.para(usuario, cantidad)]


class PersonasSugeridasTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.intec = Universidad.objects.create(nombre='INTEC')
        cls.uasd = Universidad.objects.create(nombre='UASD')
        crear = lambda n, uni=None: UsuarioForo.objects.create_user(n, password='x', universidad=uni)
        cls.yo = crear('yo', cls.intec)
        cls.ana = crear('ana', cls.uasd)        # la sigo
        cls.bea = crear('bea', cls.uasd)        # la sigue ana: amiga en común
        cls.caro = crear('caro', cls.uasd)      # me sigue
        cls.dani = crear('dani', cls.intec)     # misma universidad
        cls.eva = crear('eva', cls.uasd)        # le gustan los mismos hilos
        cls.lejos = crear('lejos', cls.uasd)    # nada en común
        cls.yo.seguidos.add(cls.ana)
        cls.ana.seguidos.add(cls.bea)
        cls.caro.seguidos.add(cls.yo)
        hilo = Hilo.objects.create(titulo='t', contenido='x', autor=cls.lejos)
        hilo.likes.add(cls.yo, cls.eva)

    def setUp(self):
        cache.clear()

    def test_orden_y_motivos(self):
        lista = nombres(self.yo)
        self.assertEqual(lista[0], ('caro', 'Te sigue'))
        self.assertEqual(lista[1], ('bea', 'Seguido por @ana'))
        motivos = dict(lista)
        self.assertEqual(motivos['dani'], 'También estudia en INTEC')
        self.assertEqual(motivos['eva'], 'Les gustan cosas parecidas')  # nunca dice qué hilo le gustó
        self.assertNotIn('yo', motivos)
        self.assertNotIn('ana', motivos)  # ya la sigo

    def test_nunca_salen_bloqueos_suspendidas_ni_descartadas(self):
        bloquear(self.bea, self.yo)
        UsuarioForo.objects.filter(pk=self.dani.pk).update(is_active=False)
        PersonaDescartada.objects.create(usuario=self.yo, descartada=self.caro)
        motivos = dict(nombres(self.yo))
        for fuera in ('bea', 'dani', 'caro'):
            self.assertNotIn(fuera, motivos)

    def test_quien_no_sigue_a_nadie_ve_gente_de_su_universidad(self):
        nuevo = UsuarioForo.objects.create_user('nuevo', password='x', universidad=self.uasd)
        motivos = dict(nombres(nuevo))
        self.assertTrue(motivos)
        self.assertEqual(motivos['ana'], 'También estudia en UASD')

    def test_consultas_no_crecen_con_los_usuarios(self):
        def medir():
            cache.clear()
            from django.db import connection
            from django.test.utils import CaptureQueriesContext
            with CaptureQueriesContext(connection) as q:
                sugeridos.para(self.yo, 8)
            ULTIMAS[:] = q.captured_queries
            return len(q)
        antes = medir()
        for i in range(30):
            otro = UsuarioForo.objects.create_user(f'extra{i}', password='x', universidad=self.intec)
            self.ana.seguidos.add(otro)
            Respuesta.objects.create(hilo=Hilo.objects.get(), autor=otro, contenido='r')
        self.assertLessEqual(medir(), antes, ' || '.join(q['sql'][:150] for q in ULTIMAS))


class ExplorarSugeridasTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        uni = Universidad.objects.create(nombre='PUCMM')
        cls.yo = UsuarioForo.objects.create_user('yo', password='x', universidad=uni)
        for n in ('uno', 'dos', 'tres'):
            UsuarioForo.objects.create_user(n, password='x', universidad=uni)

    def setUp(self):
        cache.clear()
        self.client.force_login(self.yo)

    def test_explorar_las_muestra_pero_no_el_buscador_del_tablon(self):
        r = self.client.get(reverse('explorar'))
        self.assertContains(r, 'Personas que quizás conozcas')
        self.assertContains(r, 'También estudia en PUCMM')
        lateral = self.client.get(reverse('explorar'), HTTP_HX_REQUEST='true', HTTP_HX_TARGET='resultados-sidebar')
        self.assertNotContains(lateral, 'Personas que quizás conozcas')
        busqueda = self.client.get(reverse('explorar'), {'q_usuarios': 'uno'})
        self.assertNotContains(busqueda, 'Personas que quizás conozcas')

    def test_seguir_deja_la_tarjeta_con_siguiendo(self):
        r = self.client.post(reverse('accion_persona_sugerida', args=['uno', 'seguir']), {'mostrados': ['uno', 'dos']})
        self.assertTrue(self.yo.seguidos.filter(username='uno').exists())
        self.assertContains(r, 'value="uno"')        # la misma persona, que sigue contando como "mostrada"
        self.assertContains(r, 'Siguiendo')
        self.assertNotContains(r, 'No me interesa')  # ya no es sugerencia: sin X

    def test_seguir_y_deshacer_desde_la_misma_tarjeta(self):
        self.client.post(reverse('accion_persona_sugerida', args=['uno', 'seguir']), {'mostrados': ['uno']}, HTTP_HX_REQUEST='true')
        self.assertTrue(self.yo.seguidos.filter(username='uno').exists())
        r = self.client.post(reverse('seguir_usuario', args=['uno']), {'vista': 'explorar'}, HTTP_HX_REQUEST='true')
        self.assertFalse(self.yo.seguidos.filter(username='uno').exists())
        self.assertContains(r, '+ Seguir')

    def test_quitar_trae_otra_tarjeta_que_no_este_en_pantalla(self):
        r = self.client.post(reverse('accion_persona_sugerida', args=['uno', 'descartar']), {'mostrados': ['uno', 'dos']})
        self.assertContains(r, 'value="tres"')
        self.assertNotContains(r, 'value="dos"')
        # ya no queda nadie más que mostrar: la tarjeta se va sin reemplazo
        r = self.client.post(reverse('accion_persona_sugerida', args=['dos', 'descartar']), {'mostrados': ['dos', 'tres']})
        self.assertEqual(r.content, b'')

    def test_descartar_es_para_siempre(self):
        self.client.post(reverse('accion_persona_sugerida', args=['dos', 'descartar']))
        self.assertFalse(self.yo.seguidos.filter(username='dos').exists())
        self.assertNotIn('dos', [p.username for p in sugeridos.para(self.yo, 10)])
        cache.clear()  # ni siquiera al recalcular
        self.assertNotIn('dos', [p.username for p in sugeridos.para(self.yo, 10)])

    def test_acciones_protegidas(self):
        self.assertEqual(self.client.get(reverse('accion_persona_sugerida', args=['uno', 'seguir'])).status_code, 405)
        self.assertEqual(self.client.post(reverse('accion_persona_sugerida', args=['uno', 'borrar'])).status_code, 404)
        bloquear(UsuarioForo.objects.get(username='tres'), self.yo)
        self.client.post(reverse('accion_persona_sugerida', args=['tres', 'seguir']))
        self.assertFalse(self.yo.seguidos.filter(username='tres').exists())
        self.client.logout()
        self.assertEqual(self.client.post(reverse('accion_persona_sugerida', args=['uno', 'seguir'])).status_code, 302)

    def test_sin_relacion_ni_actividad_igual_hay_sugerencias(self):
        sola = UsuarioForo.objects.create_user('sola', password='x')  # sin universidad, sin seguir a nadie
        callada = UsuarioForo.objects.create_user('callada', password='x')  # sin actividad ni seguidores
        motivos = dict(nombres(sola))
        self.assertEqual(motivos.get('callada'), 'Nuevo en UniVoz')
