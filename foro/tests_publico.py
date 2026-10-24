"""Enlaces compartidos: un hilo o un carnet se pueden LEER sin cuenta (y la vista previa de WhatsApp muestra
el hilo, no la página de entrar); comentar, dar like, votar o seguir siguen pidiendo cuenta."""
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from foro.models import Hilo, Respuesta
from usuarios.models import Universidad, UsuarioForo


class EnlaceCompartidoTest(TestCase):
    def setUp(self):
        cache.clear()
        self.uni = Universidad.objects.create(nombre='UNAPEC')
        self.autora = UsuarioForo.objects.create_user('autoraxyz', password='x', universidad=self.uni, descripcion='Estudio medicina')
        self.hilo = Hilo.objects.create(autor=self.autora, titulo='t', contenido='¿Alguien tiene los apuntes\nde anatomía?', universidad=self.uni)
        self.amigo = UsuarioForo.objects.create_user('amigoabc', password='x')
        Respuesta.objects.create(hilo=self.hilo, autor=self.amigo, contenido='Yo los tengo')
        self.url = reverse('detalle_hilo', args=[self.hilo.public_id])

    def test_un_visitante_sin_cuenta_lee_el_hilo_y_sus_respuestas(self):
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'apuntes')
        self.assertContains(r, 'Yo los tengo')
        self.assertContains(r, 'id="dialogo-unete"')        # la invitación a unirse
        self.assertContains(r, 'js/publico.js')
        self.assertNotContains(r, 'id="form-respuesta-hilo"')  # no hay caja para comentar
        self.assertNotContains(r, 'js/llamadas.js')

    def test_la_vista_previa_muestra_el_hilo_y_no_sale_en_google(self):
        r = self.client.get(self.url)
        self.assertContains(r, '<meta property="og:title" content="autoraxyz en UniVoz" />', html=False)
        self.assertContains(r, 'content="¿Alguien tiene los apuntes de anatomía?"')  # en una sola línea
        self.assertContains(r, '<meta name="robots" content="noindex" />')

    def test_hilo_anonimo_no_delata_a_nadie_en_la_vista_previa(self):
        self.hilo.anonimo = True
        self.hilo.save()
        r = self.client.get(self.url)
        self.assertContains(r, 'content="Anónimo de UNAPEC en UniVoz"')
        self.assertNotContains(r, 'autoraxyz')

    def test_hilo_oculto_por_moderacion_no_se_ve(self):
        Hilo.objects.filter(pk=self.hilo.pk).update(activo=False)
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_comentar_sin_cuenta_lleva_a_entrar_y_no_publica_nada(self):
        r = self.client.post(self.url, {'contenido': 'spam'})
        self.assertEqual(r.status_code, 302)
        self.assertIn(reverse('login'), r['Location'])
        self.assertFalse(Respuesta.objects.filter(contenido='spam').exists())
        r = self.client.post(reverse('boton_like', args=[self.hilo.id]))
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.hilo.likes.count(), 0)

    def test_el_carnet_se_ve_sin_cuenta_pero_sin_lo_anonimo(self):
        Hilo.objects.create(autor=self.autora, titulo='t', contenido='SECRETO-ANONIMO', anonimo=True, universidad=self.uni)
        r = self.client.get(reverse('perfil_usuario', args=['autoraxyz']))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'apuntes')
        self.assertNotContains(r, 'SECRETO-ANONIMO')
        self.assertContains(r, 'content="autoraxyz en UniVoz"')
        self.assertContains(r, 'content="UNAPEC · Estudio medicina"')
        self.assertContains(r, '<meta name="robots" content="noindex" />')

    def test_lo_demas_sigue_pidiendo_cuenta(self):
        for nombre, args in (('seguidores', ['autoraxyz']), ('bandeja_mensajes', []), ('explorar', []), ('notificaciones', [])):
            r = self.client.get(reverse(nombre, args=args))
            self.assertEqual(r.status_code, 302, nombre)
            self.assertIn(reverse('login'), r['Location'])

    def test_con_sesion_todo_sigue_igual(self):
        self.client.force_login(self.autora)
        r = self.client.get(self.url)
        self.assertContains(r, 'id="form-respuesta-hilo"')
        self.assertNotContains(r, 'id="dialogo-unete"')

    def test_al_registrarse_desde_el_enlace_vuelve_al_hilo(self):
        datos = {'username': 'nuevo', 'password1': 'Xk9!mPq2zL', 'password2': 'Xk9!mPq2zL',
                 'mayor_edad': 'on', 'consentimiento': 'on', 'universidad': self.uni.id}
        r = self.client.post(reverse('registro') + '?next=' + self.url, datos, follow=True)
        self.assertContains(r, f'href="{self.url}" id="btn-continuar"')

    def test_un_next_de_otra_web_se_ignora(self):
        datos = {'username': 'nuevo2', 'password1': 'Xk9!mPq2zL', 'password2': 'Xk9!mPq2zL',
                 'mayor_edad': 'on', 'consentimiento': 'on', 'universidad': self.uni.id}
        r = self.client.post(reverse('registro') + '?next=https://malo.example/robar', datos, follow=True)
        self.assertNotContains(r, 'malo.example')
        self.assertContains(r, f'href="{reverse("inicio")}" id="btn-continuar"')
