from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from foro.menciones import MAX_MENCIONES, extraer
from foro.models import Hilo, Notificacion, Respuesta, RespuestaSugerencia, Sugerencia
from usuarios.bloqueos import bloquear
from usuarios.models import UsuarioForo


class MencionesTest(TestCase):
    def setUp(self):
        cache.clear()
        crear = lambda n: UsuarioForo.objects.create_user(n, password='x')
        self.ana, self.bob, self.caro, self.dani = crear('ana'), crear('bob'), crear('caro'), crear('kevin.ing')
        self.client.force_login(self.ana)

    def menciones(self, quien):
        return Notificacion.objects.filter(destinatario=quien, tipo=Notificacion.TIPO_MENCION)

    def test_extraer(self):
        self.assertEqual(extraer('Hola @Bob y @kevin.ing, ¿vienen? (@caro) correo: ana@mail.com @bob @x.'),
                         ['bob', 'kevin.ing', 'caro', 'x'])
        self.assertEqual(len(extraer(' '.join(f'@u{i}' for i in range(30)))), MAX_MENCIONES)

    def test_hilo_avisa_a_los_mencionados(self):
        self.client.post(reverse('inicio'), {'contenido': 'Estudiemos juntos @bob y @kevin.ing (y @nadie, y yo @ana)'})
        hilo = Hilo.objects.get()
        n = self.menciones(self.bob).get()
        self.assertEqual((n.hilo, n.texto_accion(), n.url()), (hilo, 'te mencionó en un hilo', reverse('detalle_hilo', args=[hilo.public_id])))
        self.assertTrue(self.menciones(self.dani).exists())
        self.assertFalse(self.menciones(self.ana).exists())  # mencionarse a uno mismo no avisa
        self.client.force_login(self.bob)
        self.assertContains(self.client.get(reverse('notificaciones')), 'te mencionó en un hilo')

    def test_bloqueos_y_suspendidas_no(self):
        bloquear(self.bob, self.ana)
        UsuarioForo.objects.filter(pk=self.caro.pk).update(is_active=False)
        self.client.post(reverse('inicio'), {'contenido': '@bob @caro'})
        self.assertFalse(self.menciones(self.bob).exists())
        self.assertFalse(self.menciones(self.caro).exists())

    def test_editar_solo_avisa_a_los_nuevos(self):
        hilo = Hilo.objects.create(titulo='t', contenido='hola @bob', autor=self.ana)
        self.assertEqual(self.menciones(self.bob).count(), 1)
        Notificacion.objects.filter(destinatario=self.bob).update(leido=True)
        hilo.contenido = 'hola @bob y @caro'
        hilo.save()
        self.assertEqual(self.menciones(self.caro).count(), 1)
        self.assertTrue(self.menciones(self.bob).get().leido)  # a bob no se le vuelve a avisar
        Hilo.objects.filter(pk=hilo.pk).update(likes_count=3)
        hilo.likes_count = 4
        hilo.save(update_fields=['likes_count'])                 # guardar otra cosa no avisa de nuevo
        self.assertEqual(self.menciones(self.caro).count(), 1)

    def test_comentario(self):
        hilo = Hilo.objects.create(titulo='t', contenido='x', autor=self.bob)
        r = Respuesta.objects.create(hilo=hilo, autor=self.ana, contenido='@bob @caro miren esto')
        # bob ya recibe “comentó en tu hilo”: no también la mención
        self.assertFalse(self.menciones(self.bob).exists())
        self.assertTrue(Notificacion.objects.filter(destinatario=self.bob, tipo=Notificacion.TIPO_COMENTARIO).exists())
        n = self.menciones(self.caro).get()
        self.assertEqual((n.respuesta, n.texto_accion()), (r, 'te mencionó en un comentario'))
        self.assertEqual(n.url(), reverse('detalle_respuesta', args=[r.public_id]))

    def test_ideas_y_sus_respuestas(self):
        s = Sugerencia.objects.create(usuario=self.ana, contenido='Propongo un club, @bob')
        self.assertEqual(self.menciones(self.bob).get().texto_accion(), 'te mencionó en una idea')
        RespuestaSugerencia.objects.create(sugerencia=s, autor=self.caro, contenido='Sí @kevin.ing y @ana')
        self.assertEqual(self.menciones(self.dani).get().texto_accion(), 'te mencionó en una respuesta a una idea')
        self.assertFalse(self.menciones(self.ana).exists())  # ana es la dueña: ya recibe “respondió a tu sugerencia”

    def test_se_ven_como_enlace_al_carnet(self):
        hilo = Hilo.objects.create(titulo='t', contenido='Hola @Bob y @nadie <b>ojo</b> @bob.', autor=self.ana)
        r = self.client.get(reverse('detalle_hilo', args=[hilo.public_id]))
        html = r.content.decode()
        self.assertIn('>@Bob</a>', html)
        self.assertIn('>@bob</a>.', html)                       # el punto final no es parte del nombre
        self.assertNotIn('>@nadie</a>', html)                  # quien no existe queda como texto
        self.assertIn('&lt;b&gt;ojo&lt;/b&gt;', html)            # el resto se sigue escapando
        self.assertContains(self.client.get(reverse('inicio')), '>@Bob</a>')  # también en el tablón

    def test_buscar_para_autocompletar(self):
        UsuarioForo.objects.create_user('bobby', password='x')
        UsuarioForo.objects.create_user('bobsuspendido', password='x', is_active=False)
        self.ana.seguidos.add(UsuarioForo.objects.get(username='bobby'))
        nombres = lambda q: [p['usuario'] for p in self.client.get(reverse('buscar_mencion'), {'q': q}).json()['personas']]
        self.assertEqual(nombres('bo'), ['bobby', 'bob'])         # primero a quien sigues
        self.assertEqual(nombres('@KEV'), ['kevin.ing'])
        self.assertEqual(nombres('an'), [])                       # tú no te mencionas
        bloquear(self.ana, self.bob)
        self.assertNotIn('bob', nombres('bo'))
        self.assertEqual(nombres(''), ['bobby'])                  # sin texto: a quien sigues
        self.client.logout()
        self.assertEqual(self.client.get(reverse('buscar_mencion'), {'q': 'bo'}).status_code, 302)

    def test_campos_con_autocompletado(self):
        self.assertContains(self.client.get(reverse('inicio')), 'id="textarea-hilo"')
        self.assertContains(self.client.get(reverse('inicio')), 'data-menciones')
        self.assertContains(self.client.get(reverse('inicio')), 'js/menciones.js')


class VolverAlTablonTest(TestCase):
    def test_hilos_nuevos_despues_de_uno(self):
        ana = UsuarioForo.objects.create_user('ana', password='x')
        self.client.force_login(ana)
        viejos = [Hilo.objects.create(titulo='t', contenido=f'viejo {i}', autor=ana) for i in range(3)]
        nuevo = Hilo.objects.create(titulo='t', contenido='NUEVO', autor=ana)
        r = self.client.get(reverse('inicio'), {'despues': viejos[-1].id}, HTTP_HX_REQUEST='true')
        self.assertContains(r, f'id="hilo-card-{nuevo.id}"')
        self.assertNotContains(r, f'id="hilo-card-{viejos[0].id}"')
        self.assertNotContains(r, '<html')
        self.assertContains(self.client.get(reverse('inicio')), "univoz:tablon:")


class OrdenDeIdeasTest(TestCase):
    def test_la_idea_nueva_sale_primero(self):
        ana = UsuarioForo.objects.create_user('ana', password='x')
        bob = UsuarioForo.objects.create_user('bob', password='x')
        self.client.force_login(ana)
        vieja = Sugerencia.objects.create(usuario=bob, contenido='VIEJA')
        vieja.likes.add(ana, bob)  # aunque la vieja tenga más apoyos y comentarios
        RespuestaSugerencia.objects.create(sugerencia=vieja, autor=bob, contenido='x')
        self.client.post(reverse('sugerencias'), {'contenido': 'MI IDEA NUEVA'})
        html = self.client.get(reverse('sugerencias')).content.decode()
        self.assertLess(html.index('MI IDEA NUEVA'), html.index('VIEJA'))
        self.assertIn('univoz:buzon:', html)
        carnet = self.client.get(reverse('perfil_usuario', args=['ana'])).content.decode()
        self.assertIn('MI IDEA NUEVA', carnet)
