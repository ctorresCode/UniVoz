import io
import json
import shutil
from unittest import mock
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from foro.models import Hilo, Notificacion, Reporte, Respuesta, RespuestaSugerencia, Sugerencia
from usuarios.models import Mensaje, Universidad, UsuarioForo


def tearDownModule():
    shutil.rmtree(settings.MEDIA_ROOT, ignore_errors=True)


def imagen_png(nombre='a.png'):
    buffer = io.BytesIO()
    Image.new('RGB', (20, 20), 'red').save(buffer, 'PNG')
    return SimpleUploadedFile(nombre, buffer.getvalue(), content_type='image/png')


class BaseForoTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.uni = Universidad.objects.create(nombre='UASD')
        cls.ana = UsuarioForo.objects.create_user('ana', password='x', universidad=cls.uni)
        cls.bob = UsuarioForo.objects.create_user('bob', password='x', universidad=cls.uni)

    def setUp(self):
        cache.clear()
        self.client.force_login(self.ana)

    def como(self, usuario):
        self.client.force_login(usuario)


class AccesoTest(BaseForoTest):
    def test_paginas_privadas_redirigen_a_login(self):
        self.client.logout()
        for nombre in ['explorar', 'notificaciones', 'sugerencias', 'estado_tiempo_real']:
            respuesta = self.client.get(reverse(nombre))
            self.assertEqual(respuesta.status_code, 302, nombre)
            self.assertIn('/login/', respuesta['Location'])

    def test_paginacion_con_valores_raros_no_falla(self):
        for q in ['?page=0', '?page=-5', '?page=abc', '?page=99999999999999', '?uni=abc', '?q=UA']:
            self.assertEqual(self.client.get(reverse('inicio') + q).status_code, 200, q)


class CrearHiloTest(BaseForoTest):
    def publicar(self, **datos):
        return self.client.post(reverse('inicio'), datos)

    def test_crea_hilo_con_imagenes_limpias(self):
        self.publicar(titulo='T', contenido='Hola', imagen=[imagen_png(), imagen_png()])
        hilo = Hilo.objects.get()
        self.assertEqual(hilo.universidad, self.uni)
        self.assertRegex(hilo.imagen.name, r'[0-9a-f]{32}\.jpg$')  # PNG sin transparencia: se guarda en JPG (pesa menos)
        self.assertTrue(hilo.imagen2)

    def test_rechaza_contenido_invalido(self):
        self.publicar(contenido='   ')
        self.publicar(contenido='x' * 501)
        self.publicar(contenido='hola', imagen=[imagen_png() for _ in range(5)])
        self.publicar(contenido='hola', imagen=[SimpleUploadedFile('x.png', b'no soy imagen')])
        self.assertFalse(Hilo.objects.exists())

    def test_errores_de_validacion_no_gastan_cuota(self):
        for _ in range(6):
            self.publicar(contenido='')
        self.publicar(contenido='valido')
        self.assertEqual(Hilo.objects.count(), 1)

    def test_cuota_de_publicacion(self):
        for i in range(6):
            self.publicar(contenido=f'hilo {i}')
        self.assertEqual(Hilo.objects.count(), 5)

    def test_token_idempotente_evita_duplicados(self):
        self.publicar(contenido='uno', idem_token='tok')
        self.publicar(contenido='uno', idem_token='tok')
        self.assertEqual(Hilo.objects.count(), 1)

    def test_publica_aunque_redis_no_responda(self):
        """Con Redis caído, django-redis (IGNORE_EXCEPTIONS) devuelve None en add(): no es un duplicado."""
        with mock.patch('foro.views.cache.add', return_value=None):
            self.publicar(contenido='con redis caido', idem_token='tok', imagen=[imagen_png()])
        self.assertTrue(Hilo.objects.filter(contenido='con redis caido').exists())

    def test_error_htmx_devuelve_status_y_toast(self):
        respuesta = self.client.post(reverse('inicio'), {'contenido': ''}, HTTP_HX_REQUEST='true')
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn('mostrarError', json.loads(respuesta['HX-Trigger']))

    def test_htmx_devuelve_tarjeta(self):
        respuesta = self.client.post(reverse('inicio'), {'contenido': 'por htmx'}, HTTP_HX_REQUEST='true')
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'por htmx')

    def test_contenido_se_escapa(self):
        self.publicar(contenido='<script>alert(1)</script>')
        self.assertNotContains(self.client.get(reverse('inicio')), '<script>alert(1)</script>')


class ImagenesTest(BaseForoTest):
    def foto(self, ancho, alto, formato='JPEG'):
        buffer = io.BytesIO()
        Image.new('RGB', (ancho, alto), 'green').save(buffer, formato)
        return SimpleUploadedFile(f'foto.{formato.lower()}', buffer.getvalue())

    def test_se_reducen_a_1600px_manteniendo_proporcion(self):
        self.client.post(reverse('inicio'), {'contenido': 'grande', 'imagen': [self.foto(4000, 3000)]})
        hilo = Hilo.objects.get()
        with Image.open(hilo.imagen.path) as img:
            self.assertEqual(img.size, (1600, 1200))

    def test_imagen_pequena_no_se_agranda(self):
        self.client.post(reverse('inicio'), {'contenido': 'chica', 'imagen': [self.foto(800, 600, 'PNG')]})
        with Image.open(Hilo.objects.get().imagen.path) as img:
            self.assertEqual(img.size, (800, 600))

    def test_avatar_a_512px(self):
        self.client.post(reverse('actualizar_avatar'), {'avatar': self.foto(2000, 2000)})
        self.ana.refresh_from_db()
        with Image.open(self.ana.avatar.path) as img:
            self.assertEqual(img.size, (512, 512))

    def test_cuatro_imagenes_se_suben_y_asignan(self):
        self.client.post(reverse('inicio'), {'contenido': 'cuatro', 'imagen': [self.foto(100, 100) for _ in range(4)]})
        hilo = Hilo.objects.get()
        nombres = [getattr(hilo, c).name for c in ('imagen', 'imagen2', 'imagen3', 'imagen4')]
        self.assertEqual(len(set(nombres)), 4)
        for nombre in nombres:
            self.assertTrue(hilo.imagen.storage.exists(nombre))

    def test_si_falla_la_bd_se_borran_las_imagenes_subidas(self):
        storage = Hilo._meta.get_field('imagen').storage
        antes = set(storage.listdir('hilos/imagenes')[1]) if storage.exists('hilos/imagenes') else set()
        with mock.patch.object(Hilo, 'save', side_effect=RuntimeError('BD caída')):
            respuesta = self.client.post(reverse('inicio'), {'contenido': 'x', 'imagen': [self.foto(100, 100)]},
                                         HTTP_HX_REQUEST='true')
        self.assertEqual(respuesta.status_code, 500)
        self.assertEqual(set(storage.listdir('hilos/imagenes')[1]), antes)


class ConsultasTest(BaseForoTest):
    """El número de consultas no debe crecer con el número de elementos (sin N+1)."""

    def consultas(self, url):
        with CaptureQueriesContext(connection) as ctx:
            self.assertEqual(self.client.get(url).status_code, 200)
        return len(ctx)

    def crear_contenido(self, n):
        for _ in range(n):
            hilo = Hilo.objects.create(titulo='t', contenido='c', autor=self.bob, universidad=self.uni)
            Respuesta.objects.create(hilo=hilo, autor=self.ana, contenido='r')
            sugerencia = Sugerencia.objects.create(usuario=self.bob, contenido='s')
            sugerencia.likes.add(self.ana)

    def test_inicio_sugerencias_y_perfil_sin_n_mas_1(self):
        self.crear_contenido(2)
        urls = ['/', '/sugerencias/', '/perfil/bob/']
        for url in urls:
            self.consultas(url)  # calienta la caché de universidades
        antes = {u: self.consultas(u) for u in urls}
        self.crear_contenido(8)
        despues = {u: self.consultas(u) for u in antes}
        self.assertEqual(antes, despues)

    def test_presupuesto_de_consultas(self):
        """Cada consulta es un viaje de red a la BD: si alguien añade consultas, este test avisa."""
        self.crear_contenido(3)
        presupuesto = {'/': 4, '/sugerencias/': 3, '/perfil/bob/': 5, '/explorar/': 4, reverse('estado_tiempo_real'): 2}  # tablón: +1 “primeros pasos” (solo cuentas de <30 días); perfil: +1 por la pestaña de ideas; explorar: +2 por “personas que quizás conozcas”
        for url in presupuesto:
            self.consultas(url)  # calienta cachés (sesión, universidades, avisos)
        for url, maximo in presupuesto.items():
            self.assertLessEqual(self.consultas(url), maximo, url)

    def test_paginacion_por_cursor(self):
        hilos = [Hilo.objects.create(titulo='t', contenido=f'hilo {i}', autor=self.bob) for i in range(20)]
        respuesta = self.client.get('/')
        self.assertEqual(len(respuesta.context['page_obj']), 15)
        cursor = respuesta.context['cursor_siguiente']
        self.assertEqual(cursor, hilos[5].id)
        pagina2 = self.client.get(f'/?antes={cursor}', HTTP_HX_REQUEST='true')
        self.assertEqual([h.id for h in pagina2.context['page_obj']], [h.id for h in reversed(hilos[:5])])
        self.assertFalse(pagina2.context['has_next'])

    def test_html_comprimido(self):
        respuesta = self.client.get('/', HTTP_ACCEPT_ENCODING='gzip')
        self.assertEqual(respuesta.get('Content-Encoding'), 'gzip')

    def test_contador_de_respuestas_ignora_inactivas(self):
        hilo = Hilo.objects.create(titulo='t', contenido='c', autor=self.bob)
        Respuesta.objects.create(hilo=hilo, autor=self.ana, contenido='visible')
        Respuesta.objects.create(hilo=hilo, autor=self.ana, contenido='oculta', activo=False)
        self.assertEqual(Hilo.objects.con_conteos().get(pk=hilo.pk).conteo_respuestas, 1)


class DetalleYComentariosTest(BaseForoTest):
    def setUp(self):
        super().setUp()
        self.hilo = Hilo.objects.create(titulo='t', contenido='c', autor=self.ana)

    def test_comentar_notifica_al_autor(self):
        self.como(self.bob)
        self.client.post(reverse('detalle_hilo', args=[self.hilo.public_id]), {'contenido': 'buen hilo'})
        self.assertTrue(Notificacion.objects.filter(destinatario=self.ana, tipo='comentario').exists())
        respuesta = Respuesta.objects.get()
        self.assertEqual(self.client.get(reverse('detalle_respuesta', args=[respuesta.public_id])).status_code, 200)

    def test_respuesta_de_hilo_oculto_da_404(self):
        respuesta = Respuesta.objects.create(hilo=self.hilo, autor=self.bob, contenido='r')
        Hilo.objects.filter(pk=self.hilo.pk).update(activo=False)
        self.assertEqual(self.client.get(reverse('detalle_respuesta', args=[respuesta.public_id])).status_code, 404)


class LikesTest(BaseForoTest):
    def test_like_y_quitar_like_de_hilo(self):
        hilo = Hilo.objects.create(titulo='t', contenido='c', autor=self.ana)
        self.como(self.bob)
        self.assertEqual(self.client.get(reverse('boton_like', args=[hilo.id])).status_code, 405)

        self.client.post(reverse('boton_like', args=[hilo.id]))
        hilo.refresh_from_db()
        self.assertEqual(hilo.likes_count, 1)
        self.assertTrue(Notificacion.objects.filter(destinatario=self.ana, tipo='like_hilo').exists())

        self.client.post(reverse('boton_like', args=[hilo.id]))
        hilo.refresh_from_db()
        self.assertEqual(hilo.likes_count, 0)
        self.assertFalse(Notificacion.objects.filter(destinatario=self.ana, tipo='like_hilo').exists())

    def test_contador_desfasado_se_corrige_y_nunca_baja_de_cero(self):
        # Hilo de antes de existir el contador: tiene 2 likes, pero el contador guardado dice 0
        hilo = Hilo.objects.create(titulo='t', contenido='c', autor=self.ana)
        hilo.likes.add(self.ana, self.bob)
        Hilo.objects.filter(pk=hilo.pk).update(likes_count=0)
        self.como(self.bob)
        r = self.client.post(reverse('boton_like', args=[hilo.id]))  # bob quita su like
        hilo.refresh_from_db()
        self.assertEqual(hilo.likes_count, 1)
        self.assertContains(r, f'<span id="contador-like-{hilo.id}">1</span>', html=False)

    def test_like_respuesta(self):
        hilo = Hilo.objects.create(titulo='t', contenido='c', autor=self.ana)
        respuesta = Respuesta.objects.create(hilo=hilo, autor=self.ana, contenido='r')
        self.como(self.bob)
        self.assertContains(self.client.post(reverse('like_respuesta', args=[respuesta.id])), 'aria-pressed="true"')
        self.assertEqual(respuesta.likes.count(), 1)


class NotificacionesTest(BaseForoTest):
    def test_pagina_completa_sin_htmx(self):
        """Antes daba 500 (TemplateDoesNotExist)."""
        respuesta = self.client.get(reverse('notificaciones'))
        self.assertEqual(respuesta.status_code, 200)
        self.assertTemplateUsed(respuesta, 'foro/notificaciones.html')

    def test_panel_htmx_marca_leidas(self):
        Notificacion.objects.create(destinatario=self.ana, tipo='seguidor').actores.add(self.bob)
        respuesta = self.client.get(reverse('notificaciones'), HTTP_HX_REQUEST='true')
        self.assertTemplateUsed(respuesta, 'foro/partials/notificaciones_lista.html')
        self.assertFalse(Notificacion.objects.filter(leido=False).exists())

    def test_estado_tiempo_real(self):
        Notificacion.objects.create(destinatario=self.ana, tipo='seguidor')
        mensaje = Mensaje.objects.create(remitente=self.bob, destinatario=self.ana, contenido='hola')
        datos = self.client.get(reverse('estado_tiempo_real')).json()
        self.assertEqual(datos, {'notificaciones': 1, 'mensajes': 1, 'ultimo_mensaje_id': mensaje.id, 'cambios_chat': 0, 'leidos_chat': 0, 'juegos': 0})

    def test_badge_de_mensajes_en_contexto(self):
        Mensaje.objects.create(remitente=self.bob, destinatario=self.ana, contenido='hola')
        self.assertEqual(self.client.get(reverse('inicio')).context['total_mensajes_sin_leer'], 1)


class SugerenciasTest(BaseForoTest):
    def setUp(self):
        super().setUp()
        self.sugerencia = Sugerencia.objects.create(usuario=self.ana, contenido='mejorar X')

    def interactuar(self, accion):
        return self.client.post(reverse('interaccion_sugerencia', args=[self.sugerencia.public_id, accion]))

    def test_crear_y_limite_de_longitud(self):
        self.client.post(reverse('sugerencias'), {'contenido': 'nueva'})
        self.client.post(reverse('sugerencias'), {'contenido': 'x' * 1001})
        self.assertEqual(Sugerencia.objects.count(), 2)

    def test_botones_like_son_formularios_post(self):
        """Antes eran <a href> (GET) contra una vista que exige POST -> 405."""
        html = self.client.get(reverse('sugerencias')).content.decode()
        url_like = reverse('interaccion_sugerencia', args=[self.sugerencia.public_id, 'like'])
        self.assertIn(f'action="{url_like}"', html)
        self.assertNotIn(f'href="{url_like}"', html)

    def test_like_dislike(self):
        self.como(self.bob)
        self.interactuar('like')
        self.assertTrue(self.sugerencia.likes.filter(pk=self.bob.pk).exists())
        self.interactuar('dislike')
        self.assertFalse(self.sugerencia.likes.filter(pk=self.bob.pk).exists())
        self.assertTrue(self.sugerencia.dislikes.filter(pk=self.bob.pk).exists())
        self.assertEqual(self.interactuar('hack').status_code, 404)

    def test_like_unlike_no_duplica_notificaciones(self):
        self.como(self.bob)
        for _ in range(3):
            self.interactuar('like')
            Notificacion.objects.update(leido=True)
            self.interactuar('like')
        self.interactuar('like')
        self.assertEqual(Notificacion.objects.filter(tipo='like_sug').count(), 1)

    def test_quitar_like_retira_notificacion(self):
        self.como(self.bob)
        self.interactuar('like')
        self.interactuar('like')
        self.assertFalse(Notificacion.objects.filter(tipo='like_sug').exists())

    def test_comentar_con_notificaciones_duplicadas_no_revienta(self):
        """Antes: MultipleObjectsReturned (500) con get_or_create(..., leido=False)."""
        for _ in range(2):
            Notificacion.objects.create(destinatario=self.ana, tipo='coment_sug', sugerencia=self.sugerencia)
        self.como(self.bob)
        respuesta = self.client.post(reverse('detalle_sugerencia', args=[self.sugerencia.public_id]), {'contenido': 'si'})
        self.assertEqual(respuesta.status_code, 302)

    def test_hilos_de_respuestas(self):
        self.como(self.bob)
        url = reverse('detalle_sugerencia', args=[self.sugerencia.public_id])
        self.client.post(url, {'contenido': 'primera'})
        padre = RespuestaSugerencia.objects.get()
        self.como(self.ana)
        self.client.post(url, {'contenido': 'respuesta', 'respuesta_padre_id': padre.id})
        self.assertEqual(padre.respuestas_hijas.count(), 1)
        self.assertEqual(self.client.post(url, {'contenido': 'x', 'respuesta_padre_id': 'abc'}).status_code, 404)
        self.assertEqual(self.client.get(reverse('detalle_respuesta_sugerencia', args=[padre.id])).status_code, 200)
        self.client.post(reverse('like_respuesta_sugerencia', args=[padre.id]))
        self.assertEqual(padre.likes.count(), 1)


class EditarEliminarTest(BaseForoTest):
    def setUp(self):
        super().setUp()
        self.hilo = Hilo.objects.create(titulo='t', contenido='original', autor=self.ana)

    def test_solo_el_autor(self):
        self.como(self.bob)
        self.assertEqual(self.client.get(reverse('editar_hilo', args=[self.hilo.public_id])).status_code, 404)
        self.assertEqual(self.client.post(reverse('eliminar_hilo', args=[self.hilo.public_id])).status_code, 404)
        self.assertTrue(Hilo.objects.filter(pk=self.hilo.pk).exists())

    def test_editar_y_eliminar(self):
        url = reverse('editar_hilo', args=[self.hilo.public_id])
        self.client.post(url, {'contenido': '  editado  '})
        self.hilo.refresh_from_db()
        self.assertEqual(self.hilo.contenido, 'editado')
        self.assertEqual(self.client.post(url, {'contenido': 'y' * 600}).status_code, 200)

        self.client.post(reverse('eliminar_hilo', args=[self.hilo.public_id]))
        self.assertFalse(Hilo.objects.filter(pk=self.hilo.pk).exists())


@override_settings(REPORTES_PARA_OCULTAR=3, REPORTES_ANTIGUEDAD_MINIMA=timedelta(days=3))
class ReportesTest(BaseForoTest):
    def setUp(self):
        super().setUp()
        self.hilo = Hilo.objects.create(titulo='t', contenido='reportame', autor=self.bob)

    def reportar(self, usuario):
        self.como(usuario)
        return self.client.post(reverse('reportar_hilo', args=[self.hilo.public_id]))

    def crear_cuentas(self, n, antiguedad_dias):
        cuentas = []
        for i in range(n):
            u = UsuarioForo.objects.create_user(f'rep{antiguedad_dias}_{i}', password='x')
            UsuarioForo.objects.filter(pk=u.pk).update(date_joined=timezone.now() - timedelta(days=antiguedad_dias))
            cuentas.append(u)
        return cuentas

    def test_el_hilo_reportado_desaparece_para_quien_reporta(self):
        respuesta = self.reportar(self.ana)
        self.assertEqual(respuesta.status_code, 200)
        self.assertNotContains(self.client.get(reverse('inicio')), 'reportame')
        self.como(self.bob)
        self.assertContains(self.client.get(reverse('inicio')), 'reportame')

    def test_cuentas_nuevas_no_ocultan_hilos(self):
        for u in self.crear_cuentas(5, antiguedad_dias=0):
            self.reportar(u)
        self.hilo.refresh_from_db()
        self.assertTrue(self.hilo.activo)

    def test_cuentas_antiguas_ocultan_al_llegar_al_umbral(self):
        for u in self.crear_cuentas(3, antiguedad_dias=10):
            self.reportar(u)
        self.hilo.refresh_from_db()
        self.assertFalse(self.hilo.activo)

    def test_no_puedes_reportar_tu_propio_hilo(self):
        self.reportar(self.bob)
        self.assertFalse(self.hilo.reportes.exists())

    def test_limite_de_reportes(self):
        self.como(self.ana)
        for i in range(21):
            h = Hilo.objects.create(titulo='t', contenido='c', autor=self.bob)
            respuesta = self.client.post(reverse('reportar_hilo', args=[h.public_id]), HTTP_HX_REQUEST='true')
        self.assertEqual(respuesta.status_code, 429)


class RediseñoTest(BaseForoTest):
    def test_detalle_muestra_todas_las_imagenes(self):
        """Antes el detalle del hilo solo mostraba la primera de hasta 4 fotos."""
        self.client.post(reverse('inicio'), {'contenido': 'fotos', 'imagen': [imagen_png() for _ in range(3)]})
        hilo = Hilo.objects.get()
        html = self.client.get(reverse('detalle_hilo', args=[hilo.public_id])).content.decode()
        for img in hilo.imagenes_lista:
            self.assertIn(img.url, html)

    def test_like_en_comentario_de_sugerencia_por_post(self):
        """Antes era un enlace GET contra una vista que exige POST (error 405)."""
        sugerencia = Sugerencia.objects.create(usuario=self.bob, contenido='idea')
        comentario = RespuestaSugerencia.objects.create(sugerencia=sugerencia, autor=self.bob, contenido='c')
        html = self.client.get(reverse('detalle_sugerencia', args=[sugerencia.public_id])).content.decode()
        url = reverse('like_respuesta_sugerencia', args=[comentario.pk])
        self.assertIn(f'action="{url}"', html)
        self.assertNotIn(f'href="{url}"', html)
        self.client.post(url)
        self.assertTrue(comentario.likes.filter(pk=self.ana.pk).exists())

    def test_tiempo_relativo_sin_hace_0_minutos(self):
        Sugerencia.objects.create(usuario=self.bob, contenido='recien')
        html = self.client.get(reverse('sugerencias')).content.decode()
        self.assertNotIn('0 minutos', html)
        self.assertIn('ahora', html)

    def test_todas_las_paginas_internas_usan_el_nuevo_diseno(self):
        hilo = Hilo.objects.create(titulo='t', contenido='c', autor=self.ana)
        respuesta = Respuesta.objects.create(hilo=hilo, autor=self.bob, contenido='r')
        sugerencia = Sugerencia.objects.create(usuario=self.bob, contenido='idea')
        self.ana.seguidos.add(self.bob)
        self.bob.seguidos.add(self.ana)
        urls = [
            reverse('inicio'), reverse('detalle_hilo', args=[hilo.public_id]),
            reverse('detalle_respuesta', args=[respuesta.public_id]), reverse('perfil_usuario', args=['bob']),
            reverse('editar_perfil'), reverse('imagenes_subidas_usuario', args=['ana']),
            reverse('bandeja_mensajes'), reverse('chat_usuario', args=['bob']), reverse('sugerencias'),
            reverse('detalle_sugerencia', args=[sugerencia.public_id]), reverse('explorar'),
            reverse('notificaciones'), reverse('editar_hilo', args=[hilo.public_id]),
            reverse('eliminar_hilo', args=[hilo.public_id]),
        ]
        for url in urls:
            respuesta_http = self.client.get(url)
            self.assertEqual(respuesta_http.status_code, 200, url)
            self.assertContains(respuesta_http, 'uv-fondo', msg_prefix=url)
            self.assertNotContains(respuesta_http, '#093D77', msg_prefix=url)


AJAX = {'HTTP_X_REQUESTED_WITH': 'XMLHttpRequest'}


@override_settings(REPORTES_PARA_OCULTAR=3, REPORTES_ANTIGUEDAD_MINIMA=timedelta(days=3))
class ModeracionComentariosTest(BaseForoTest):
    def setUp(self):
        super().setUp()
        self.carla = UsuarioForo.objects.create_user('carla', password='x')
        self.hilo = Hilo.objects.create(titulo='t', contenido='hilo de bob', autor=self.bob)
        self.comentario = Respuesta.objects.create(hilo=self.hilo, autor=self.carla, contenido='comentario feo')

    def eliminar(self, respuesta=None):
        return self.client.post(reverse('eliminar_respuesta', args=[(respuesta or self.comentario).public_id]), **AJAX)

    def reportar(self, motivo='acoso'):
        return self.client.post(
            reverse('reportar_respuesta', args=[self.comentario.public_id]), {'motivo': motivo, 'detalle': 'me insulta'}, **AJAX
        )

    def test_el_autor_borra_su_comentario_y_sus_respuestas(self):
        hija = Respuesta.objects.create(hilo=self.hilo, autor=self.ana, respuesta_padre=self.comentario, contenido='hija')
        self.como(self.carla)
        respuesta = self.eliminar()
        self.assertEqual(respuesta.json()['destino'], reverse('detalle_hilo', args=[self.hilo.public_id]))
        self.assertFalse(Respuesta.objects.filter(pk__in=[self.comentario.pk, hija.pk]).exists())

    def test_el_autor_del_hilo_puede_borrar_comentarios_de_su_hilo(self):
        self.como(self.bob)
        self.assertEqual(self.eliminar().status_code, 200)
        self.assertFalse(Respuesta.objects.filter(pk=self.comentario.pk).exists())

    def test_otros_no_pueden_borrar(self):
        self.assertEqual(self.eliminar().status_code, 404)  # ana no es autora ni dueña del hilo
        self.assertEqual(self.client.get(reverse('eliminar_respuesta', args=[self.comentario.public_id])).status_code, 405)
        self.assertTrue(Respuesta.objects.filter(pk=self.comentario.pk).exists())

    def test_menu_del_comentario_segun_quien_mira(self):
        url = reverse('detalle_hilo', args=[self.hilo.public_id])
        borrar = reverse('eliminar_respuesta', args=[self.comentario.public_id])
        reportar = reverse('reportar_respuesta', args=[self.comentario.public_id])
        html = self.client.get(url).content.decode()  # ana: solo puede reportar
        self.assertIn(reportar, html)
        self.assertNotIn(borrar, html)
        self.como(self.bob)  # dueño del hilo: borrar y reportar
        html = self.client.get(url).content.decode()
        self.assertIn(borrar, html)
        self.assertIn(reportar, html)
        self.como(self.carla)  # autora: solo borrar
        html = self.client.get(url).content.decode()
        self.assertIn(borrar, html)
        self.assertNotIn(reportar, html)

    def test_reportar_comentario(self):
        self.assertEqual(self.reportar().status_code, 200)
        reporte = Reporte.objects.get()
        self.assertEqual((reporte.tipo, reporte.motivo, reporte.reportado, reporte.detalle),
                         (Reporte.TIPO_COMENTARIO, 'acoso', self.carla, 'me insulta'))
        self.assertEqual(reporte.contenido_copia, 'comentario feo')
        # Desaparece para quien reporta, pero no para los demás
        url = reverse('detalle_hilo', args=[self.hilo.public_id])
        self.assertNotContains(self.client.get(url), 'comentario feo')
        self.como(self.bob)
        self.assertContains(self.client.get(url), 'comentario feo')

    def test_reportar_dos_veces_cuenta_una(self):
        self.reportar()
        self.reportar('spam')
        self.assertEqual(Reporte.objects.count(), 1)

    def test_motivo_inventado_se_guarda_como_otro(self):
        self.reportar(motivo='<script>')
        self.assertEqual(Reporte.objects.get().motivo, 'otro')

    def test_no_puedes_reportar_tu_comentario(self):
        self.como(self.carla)
        self.assertEqual(self.reportar().status_code, 400)
        self.assertFalse(Reporte.objects.exists())

    def test_varios_reportes_de_cuentas_antiguas_lo_ocultan(self):
        for i in range(3):
            u = UsuarioForo.objects.create_user(f'vieja{i}', password='x')
            UsuarioForo.objects.filter(pk=u.pk).update(date_joined=timezone.now() - timedelta(days=10))
            self.como(u)
            self.reportar()
        self.comentario.refresh_from_db()
        self.assertFalse(self.comentario.activo)

    def test_cuentas_nuevas_no_lo_ocultan(self):
        for i in range(3):
            self.como(UsuarioForo.objects.create_user(f'nueva{i}', password='x'))
            self.reportar()
        self.comentario.refresh_from_db()
        self.assertTrue(self.comentario.activo)

    def test_borrar_el_comentario_conserva_la_copia_del_reporte(self):
        self.reportar()
        self.como(self.carla)
        self.eliminar()
        reporte = Reporte.objects.get()
        self.assertIsNone(reporte.respuesta)
        self.assertEqual(reporte.contenido_copia, 'comentario feo')

    def test_reportar_hilo_desde_la_ventana_guarda_el_motivo(self):
        respuesta = self.client.post(reverse('reportar_hilo', args=[self.hilo.public_id]), {'motivo': 'privado'}, **AJAX)
        self.assertTrue(respuesta.json()['ok'])
        reporte = Reporte.objects.get()
        self.assertEqual((reporte.tipo, reporte.motivo, reporte.hilo), (Reporte.TIPO_HILO, 'privado', self.hilo))
        self.assertTrue(self.hilo.reportes.filter(pk=self.ana.pk).exists())


class ReportarMensajesYUsuariosTest(BaseForoTest):
    def test_reportar_mensaje_recibido(self):
        mensaje = Mensaje.objects.create(remitente=self.bob, destinatario=self.ana, contenido='amenaza')
        respuesta = self.client.post(reverse('reportar_mensaje', args=[mensaje.pk]), {'motivo': 'violencia'}, **AJAX)
        self.assertTrue(respuesta.json()['ok'])
        reporte = Reporte.objects.get()
        self.assertEqual((reporte.tipo, reporte.reportado, reporte.contenido_copia), (Reporte.TIPO_MENSAJE, self.bob, 'amenaza'))

    def test_no_se_pueden_reportar_mensajes_ajenos_ni_propios(self):
        carla = UsuarioForo.objects.create_user('carla', password='x')
        ajeno = Mensaje.objects.create(remitente=self.bob, destinatario=carla, contenido='x')
        propio = Mensaje.objects.create(remitente=self.ana, destinatario=self.bob, contenido='x')
        for mensaje in (ajeno, propio):
            self.assertEqual(self.client.post(reverse('reportar_mensaje', args=[mensaje.pk]), **AJAX).status_code, 404)
        self.assertFalse(Reporte.objects.exists())

    def test_reportar_usuario(self):
        respuesta = self.client.post(reverse('reportar_usuario', args=['bob']), {'motivo': 'suplantacion'}, **AJAX)
        self.assertTrue(respuesta.json()['ok'])
        self.assertEqual(Reporte.objects.get().reportado, self.bob)
        self.assertEqual(self.client.post(reverse('reportar_usuario', args=['ana']), **AJAX).status_code, 400)

    def test_perfil_tiene_reportar_y_bloquear(self):
        html = self.client.get(reverse('perfil_usuario', args=['bob'])).content.decode()
        self.assertIn(reverse('reportar_usuario', args=['bob']), html)
        self.assertIn(reverse('bloquear_usuario', args=['bob']), html)


class BloqueoTest(BaseForoTest):
    def setUp(self):
        super().setUp()
        self.ana.seguidos.add(self.bob)
        self.bob.seguidos.add(self.ana)
        self.hilo_bob = Hilo.objects.create(titulo='t', contenido='hilo de bob', autor=self.bob)
        self.hilo_ana = Hilo.objects.create(titulo='t', contenido='hilo de ana', autor=self.ana)

    def bloquear(self, accion='bloquear'):
        return self.client.post(reverse('bloquear_usuario', args=['bob']), {'accion': accion}, **AJAX)

    def test_bloquear_deja_de_seguirse_en_ambos_sentidos(self):
        self.assertTrue(self.bloquear().json()['ok'])
        self.assertFalse(self.ana.seguidos.filter(pk=self.bob.pk).exists())
        self.assertFalse(self.bob.seguidos.filter(pk=self.ana.pk).exists())

    def test_ninguno_ve_el_contenido_del_otro(self):
        self.bloquear()
        self.assertNotContains(self.client.get('/'), 'hilo de bob')
        self.assertEqual(self.client.get(reverse('detalle_hilo', args=[self.hilo_bob.public_id])).status_code, 404)
        self.como(self.bob)
        self.assertNotContains(self.client.get('/'), 'hilo de ana')
        self.assertEqual(self.client.get(reverse('detalle_hilo', args=[self.hilo_ana.public_id])).status_code, 404)

    def test_comentarios_del_bloqueado_no_se_ven(self):
        Respuesta.objects.create(hilo=self.hilo_ana, autor=self.bob, contenido='comentario de bob')
        self.bloquear()
        self.assertNotContains(self.client.get(reverse('detalle_hilo', args=[self.hilo_ana.public_id])), 'comentario de bob')

    def test_perfil(self):
        self.bloquear()
        self.assertContains(self.client.get(reverse('perfil_usuario', args=['bob'])), 'Bloqueaste a bob')
        self.assertNotContains(self.client.get(reverse('perfil_usuario', args=['bob'])), 'hilo de bob')
        self.como(self.bob)
        self.assertEqual(self.client.get(reverse('perfil_usuario', args=['ana'])).status_code, 404)

    def test_no_pueden_seguirse_ni_escribirse(self):
        self.bloquear()
        self.como(self.bob)
        self.client.post(reverse('seguir_usuario', args=['ana']))
        self.assertFalse(self.bob.seguidos.filter(pk=self.ana.pk).exists())
        respuesta = self.client.post(reverse('chat_usuario', args=['ana']), {'contenido': 'hola'}, **AJAX)
        self.assertEqual(respuesta.status_code, 403)
        self.assertEqual(self.client.get(reverse('chat_usuario', args=['ana'])).status_code, 404)

    def test_no_llegan_notificaciones_del_bloqueado(self):
        self.bloquear()
        self.como(self.bob)
        self.client.post(reverse('boton_like', args=[self.hilo_ana.id]))
        Respuesta.objects.create(hilo=self.hilo_ana, autor=self.bob, contenido='x')
        self.assertFalse(Notificacion.objects.filter(destinatario=self.ana, actores=self.bob).exists())

    def test_explorar_no_lo_muestra(self):
        self.bloquear()
        self.assertNotContains(self.client.get(reverse('explorar'), {'q_usuarios': 'bo'}), '>bob<')

    def test_desbloquear(self):
        self.bloquear()
        self.assertTrue(self.bloquear('desbloquear').json()['ok'])
        self.assertContains(self.client.get('/'), 'hilo de bob')
        self.assertFalse(self.ana.bloqueados.exists())

    def test_seguridad_lista_bloqueados(self):
        self.bloquear()
        self.assertContains(self.client.get(reverse('seguridad')), 'Desbloquear')

    def test_el_feed_no_gasta_consultas_extra(self):
        """Los bloqueos se cachean: filtrar el feed no añade viajes a la BD."""
        self.client.get('/')
        with CaptureQueriesContext(connection) as sin_bloqueo:
            self.client.get('/')
        self.bloquear()
        self.client.get('/')
        with CaptureQueriesContext(connection) as con_bloqueo:
            self.client.get('/')
        self.assertLessEqual(len(con_bloqueo), len(sin_bloqueo))


class AdminReportesTest(BaseForoTest):
    def setUp(self):
        super().setUp()
        self.admin = UsuarioForo.objects.create_superuser('jefe', password='x')
        self.hilo = Hilo.objects.create(titulo='t', contenido='malo', autor=self.bob)
        self.reporte = Reporte.objects.create(tipo=Reporte.TIPO_HILO, reportante=self.ana, reportado=self.bob,
                                              hilo=self.hilo, contenido_copia='malo')
        self.como(self.admin)
        self.url = reverse('admin:foro_reporte_changelist')

    def test_lista_de_pendientes(self):
        self.assertRedirects(self.client.get(self.url), self.url + '?estado__exact=pendiente')
        self.assertContains(self.client.get(self.url + '?estado__exact=pendiente'), 'malo')
        self.assertEqual(self.client.get(reverse('admin:foro_reporte_change', args=[self.reporte.pk])).status_code, 200)

    def accion(self, nombre):
        return self.client.post(self.url + '?estado__exact=pendiente',
                                {'action': nombre, '_selected_action': [self.reporte.pk]})

    def test_ocultar_contenido(self):
        self.accion('ocultar_contenido')
        self.hilo.refresh_from_db()
        self.reporte.refresh_from_db()
        self.assertFalse(self.hilo.activo)
        self.assertEqual(self.reporte.estado, Reporte.RESUELTO)

    def test_suspender_cuenta(self):
        self.accion('suspender_cuenta')
        self.bob.refresh_from_db()
        self.hilo.refresh_from_db()
        self.assertFalse(self.bob.is_active)
        self.assertFalse(self.hilo.activo)


class BorradoDeArchivosTest(BaseForoTest):
    """Las fotos que dejan de usarse se borran del almacenamiento (R2 en producción)."""

    def guardar(self, nombre='x.png'):
        from django.core.files.storage import default_storage
        return default_storage.save(f'hilos/imagenes/{nombre}', imagen_png())

    def existe(self, nombre):
        from django.core.files.storage import default_storage
        return default_storage.exists(nombre)

    def test_borrar_hilo_borra_sus_fotos(self):
        nombres = [self.guardar(), self.guardar()]
        hilo = Hilo.objects.create(titulo='t', contenido='c', autor=self.ana, imagen=nombres[0], imagen2=nombres[1])
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse('eliminar_hilo', args=[hilo.public_id]))
        self.assertFalse(any(self.existe(n) for n in nombres))

    def test_reemplazar_y_quitar_fotos_al_editar(self):
        vieja, quitar = self.guardar(), self.guardar()
        hilo = Hilo.objects.create(titulo='t', contenido='c', autor=self.ana, imagen=vieja, imagen2=quitar)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse('editar_hilo', args=[hilo.public_id]),
                             {'contenido': 'editado', 'imagen': imagen_png(), 'imagen2-clear': 'on'})
        hilo.refresh_from_db()
        self.assertFalse(self.existe(vieja))
        self.assertFalse(self.existe(quitar))
        self.assertTrue(hilo.imagen and self.existe(hilo.imagen.name))

    def test_cambiar_avatar_borra_el_anterior(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse('actualizar_avatar'), {'avatar': imagen_png()})
        self.ana.refresh_from_db()
        anterior = self.ana.avatar.name
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse('actualizar_avatar'), {'avatar': imagen_png()})
        self.ana.refresh_from_db()
        self.assertFalse(self.existe(anterior))
        self.assertTrue(self.existe(self.ana.avatar.name))

    def test_borrar_mensaje_borra_sus_fotos(self):
        nombre = self.guardar()
        Mensaje.objects.create(remitente=self.ana, destinatario=self.bob, imagen=nombre)
        with self.captureOnCommitCallbacks(execute=True):
            Mensaje.objects.all().delete()
        self.assertFalse(self.existe(nombre))

    def test_si_la_transaccion_falla_la_foto_no_se_borra(self):
        from django.db import transaction
        nombre = self.guardar()
        hilo = Hilo.objects.create(titulo='t', contenido='c', autor=self.ana, imagen=nombre)
        pk = hilo.pk  # delete() deja hilo.pk en None
        with self.captureOnCommitCallbacks(execute=True):
            try:
                with transaction.atomic():
                    hilo.delete()
                    raise RuntimeError('fallo después de borrar')
            except RuntimeError:
                pass
        self.assertTrue(self.existe(nombre))
        self.assertTrue(Hilo.objects.filter(pk=pk).exists())

    def test_guardados_sin_fotos_no_consultan_de_mas(self):
        """Guardar last_login o likes_count no debe añadir la consulta de comparar fotos."""
        hilo = Hilo.objects.create(titulo='t', contenido='c', autor=self.ana)
        with self.assertNumQueries(1):
            self.ana.save(update_fields=['last_login'])
        with self.assertNumQueries(1):
            hilo.save(update_fields=['likes_count'])


class LimpiarHuerfanosTest(BaseForoTest):
    def preparar(self):
        import os
        import time
        from django.core.files.storage import default_storage
        en_uso = default_storage.save('hilos/imagenes/usada.png', imagen_png())
        Hilo.objects.create(titulo='t', contenido='c', autor=self.ana, imagen=en_uso)
        viejo = default_storage.save('avatars/huerfano.png', imagen_png())
        reciente = default_storage.save('banners/subiendo.png', imagen_png())
        hace_un_dia = time.time() - 86400
        for nombre in (en_uso, viejo):
            os.utime(default_storage.path(nombre), (hace_un_dia, hace_un_dia))
        return en_uso, viejo, reciente

    def ejecutar(self, *args):
        from io import StringIO
        from django.core.management import call_command
        salida = StringIO()
        call_command('limpiar_archivos_huerfanos', *args, stdout=salida)
        return salida.getvalue()

    def setUp(self):
        super().setUp()
        shutil.rmtree(settings.MEDIA_ROOT, ignore_errors=True)

    def test_sin_borrar_solo_lista(self):
        from django.core.files.storage import default_storage
        _, viejo, _ = self.preparar()
        salida = self.ejecutar()
        self.assertIn(viejo, salida)
        self.assertTrue(default_storage.exists(viejo))

    def test_borra_solo_huerfanos_antiguos(self):
        from django.core.files.storage import default_storage
        en_uso, viejo, reciente = self.preparar()
        default_storage.save('avatars/otro_usado.png', imagen_png())  # para que no superen la mitad...
        UsuarioForo.objects.filter(pk=self.bob.pk).update(avatar='avatars/otro_usado.png')
        self.ejecutar('--borrar')
        self.assertFalse(default_storage.exists(viejo))
        self.assertTrue(default_storage.exists(en_uso))
        self.assertTrue(default_storage.exists(reciente))  # menos de 2 horas: podría estar subiéndose

    def test_se_niega_si_casi_todo_parece_huerfano(self):
        from django.core.files.storage import default_storage
        _, viejo, _ = self.preparar()
        Hilo.objects.all().delete()  # como si fuera otra base de datos
        salida = self.ejecutar('--borrar')
        self.assertIn('No se borró nada', salida)
        self.assertTrue(default_storage.exists(viejo))


class TiempoRealTest(BaseForoTest):
    """/vivo/: eventos en tiempo real con solo ids públicos."""

    def eventos(self, desde):
        return self.client.get(reverse('vivo'), {'desde': desde}).json()['eventos']

    def setUp(self):
        super().setUp()
        from foro import vivo
        vivo._cache_local['hasta'] = 0  # sin la caché de 1 s entre consultas del test

    def inicio(self):
        from foro import vivo
        vivo._cache_local['hasta'] = 0
        return self.client.get(reverse('vivo')).json()['ultimo']

    def test_hilo_nuevo_comentario_y_like(self):
        desde = self.inicio()
        with self.captureOnCommitCallbacks(execute=True):
            hilo = Hilo.objects.create(titulo='t', contenido='secreto', autor=self.bob)
        with self.captureOnCommitCallbacks(execute=True):
            Respuesta.objects.create(hilo=hilo, autor=self.bob, contenido='otro secreto')
        with self.captureOnCommitCallbacks(execute=True):
            hilo.likes.add(self.ana)
        from foro import vivo
        vivo._cache_local['hasta'] = 0
        eventos = self.eventos(desde)
        self.assertEqual([(e['eventType'], e['table']) for e in eventos],
                         [('INSERT', 'foro_hilo'), ('INSERT', 'foro_respuesta'), ('INSERT', 'foro_hilo_likes')])
        self.assertEqual(eventos[0]['new']['id'], hilo.id)
        self.assertEqual(eventos[2]['new'], {'hilo_id': hilo.id, 'usuarioforo_id': self.ana.id})
        self.assertNotIn('secreto', json.dumps(eventos))  # nunca contenido

    def test_solo_eventos_nuevos(self):
        with self.captureOnCommitCallbacks(execute=True):
            Hilo.objects.create(titulo='t', contenido='c', autor=self.bob)
        desde = self.inicio()
        self.assertEqual(self.eventos(desde), [])

    def test_quitar_like_y_borrar_comentario(self):
        hilo = Hilo.objects.create(titulo='t', contenido='c', autor=self.bob)
        respuesta = Respuesta.objects.create(hilo=hilo, autor=self.ana, contenido='r')
        respuesta.likes.add(self.bob)
        desde = self.inicio()
        with self.captureOnCommitCallbacks(execute=True):
            respuesta.likes.remove(self.bob)
        with self.captureOnCommitCallbacks(execute=True):
            respuesta.delete()
        from foro import vivo
        vivo._cache_local['hasta'] = 0
        eventos = self.eventos(desde)
        self.assertEqual([(e['eventType'], e['table']) for e in eventos],
                         [('DELETE', 'foro_respuesta_likes'), ('DELETE', 'foro_respuesta')])
        self.assertEqual(eventos[1]['old']['hilo_id'], hilo.id)

    def test_no_consulta_la_base_de_datos(self):
        self.client.logout()
        with self.assertNumQueries(0):
            self.assertEqual(self.client.get(reverse('vivo'), {'desde': 0}).status_code, 200)


class EncuestasTest(BaseForoTest):
    def publicar(self, opciones, **extra):
        datos = {'contenido': '¿Dónde estudiamos?', 'encuesta': '1', 'opcion': opciones, 'duracion': '3', **extra}
        return self.client.post(reverse('inicio'), datos, HTTP_HX_REQUEST='true')

    def test_crear_encuesta(self):
        from foro.models import Encuesta
        r = self.publicar(['Biblioteca', 'Cafetería', ''])
        self.assertEqual(r.status_code, 200)
        encuesta = Encuesta.objects.get()
        self.assertEqual([o.texto for o in encuesta.opciones.all()], ['Biblioteca', 'Cafetería'])
        self.assertAlmostEqual((encuesta.cierra - timezone.now()).total_seconds(), 3 * 86400, delta=60)
        self.assertContains(r, 'Biblioteca')  # la tarjeta nueva ya muestra las opciones

    def test_encuestas_invalidas(self):
        from foro.models import Encuesta, Hilo
        casos = [
            (['Sola'], 'entre 2 y 6'),
            (['a', 'b', 'c', 'd', 'e', 'f', 'g'], 'entre 2 y 6'),
            (['Igual', 'igual'], 'no pueden repetirse'),
            (['x' * 81, 'b'], '80 caracteres'),
        ]
        for opciones, aviso in casos:
            r = self.publicar(opciones)
            self.assertEqual(r.status_code, 400, opciones)
            self.assertIn(aviso, r.headers.get('HX-Trigger', '') + r.content.decode(), opciones)
        self.assertFalse(Encuesta.objects.exists())
        self.assertFalse(Hilo.objects.exists())

    def test_hasta_seis_opciones(self):
        from foro.models import Encuesta
        seis = ['UASD', 'INTEC', 'PUCMM', 'UNIBE', 'UNAPEC', 'O&M']
        self.publicar(seis)
        encuesta = Encuesta.objects.get()
        self.assertEqual(list(encuesta.opciones.order_by('id').values_list('texto', flat=True)), seis)
        self.assertContains(self.client.get(reverse('inicio')), 'data-max="6"')  # el formulario deja añadir hasta 6
        self.assertContains(self.client.get(reverse('editar_hilo', args=[encuesta.hilo.public_id])), 'data-max="6"')
        detalle = self.client.get(reverse('detalle_hilo', args=[encuesta.hilo.public_id]))
        for texto in ['UASD', 'INTEC', 'PUCMM', 'UNIBE', 'UNAPEC', 'O&amp;M']:
            self.assertContains(detalle, texto)

    def test_encuesta_con_fotos_no(self):
        from foro.models import Hilo
        imagen = SimpleUploadedFile('a.png', b'x', content_type='image/png')
        r = self.publicar(['a', 'b'], imagen=imagen)
        self.assertEqual(r.status_code, 400)
        self.assertFalse(Hilo.objects.exists())

    def test_sin_marcar_encuesta_las_opciones_se_ignoran(self):
        from foro.models import Encuesta
        self.client.post(reverse('inicio'), {'contenido': 'hola', 'opcion': ['a', 'b']}, HTTP_HX_REQUEST='true')
        self.assertFalse(Encuesta.objects.exists())

    def test_votar_cambiar_y_un_voto_por_persona(self):
        from foro.models import Hilo, VotoEncuesta
        self.publicar(['Biblioteca', 'Cafetería'])
        hilo = Hilo.objects.get()
        a, b = hilo.encuesta.opciones.all()
        self.como(self.bob)
        antes = self.client.get(reverse('detalle_hilo', args=[hilo.public_id])).content.decode()
        self.assertNotIn('%', antes.split('encuesta-')[1][:3000])  # sin votar no ve resultados
        url = reverse('votar_encuesta', args=[hilo.public_id])
        r = self.client.post(url, {'opcion': a.pk}, HTTP_HX_REQUEST='true')
        self.assertContains(r, '100%')
        self.assertContains(r, 'Tu voto')
        self.client.post(url, {'opcion': b.pk}, HTTP_HX_REQUEST='true')  # cambia el voto
        self.assertEqual(VotoEncuesta.objects.count(), 1)
        self.assertEqual(VotoEncuesta.objects.get().opcion, b)
        self.como(self.ana)
        r = self.client.post(url, {'opcion': a.pk}, HTTP_HX_REQUEST='true')
        self.assertContains(r, '50%')
        self.assertContains(r, '2 votos')

    def test_no_se_vota_con_opcion_ajena_ni_cerrada(self):
        from foro.models import Encuesta, Hilo
        self.publicar(['a', 'b'])
        self.publicar(['c', 'd'])
        h1, h2 = Hilo.objects.order_by('id')
        url = reverse('votar_encuesta', args=[h1.public_id])
        otra = h2.encuesta.opciones.first()
        self.assertEqual(self.client.post(url, {'opcion': otra.pk}, HTTP_HX_REQUEST='true').status_code, 404)
        Encuesta.objects.filter(hilo=h1).update(cierra=timezone.now() - timedelta(minutes=1))
        r = self.client.post(url, {'opcion': h1.encuesta.opciones.first().pk}, HTTP_HX_REQUEST='true')
        self.assertEqual(r.status_code, 200)  # devuelve el resultado final para reemplazar los botones
        self.assertContains(r, 'Encuesta cerrada')
        self.assertIn('ya cerr', r['HX-Trigger'])
        from foro.models import VotoEncuesta
        self.assertFalse(VotoEncuesta.objects.exists())
        self.assertContains(self.client.get(reverse('detalle_hilo', args=[h1.public_id])), 'Encuesta cerrada')

    def test_no_se_vota_en_hilos_de_bloqueados_ni_sin_sesion(self):
        from foro.models import Hilo
        from usuarios.bloqueos import bloquear
        self.publicar(['a', 'b'])
        hilo = Hilo.objects.get()
        url = reverse('votar_encuesta', args=[hilo.public_id])
        bloquear(self.bob, self.ana)
        self.como(self.bob)
        self.assertEqual(self.client.post(url, {'opcion': hilo.encuesta.opciones.first().pk}).status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.post(url, {'opcion': hilo.encuesta.opciones.first().pk}).status_code, 302)

    def test_el_tablon_con_encuestas_no_hace_n_mas_1(self):
        for i in range(5):
            self.publicar([f'a{i}', f'b{i}'])
        self.client.get(reverse('inicio'))
        with self.assertNumQueries(5):  # sesión/usuario + hilos + opciones de todas las encuestas (+ avisos) + primeros pasos (cuenta nueva)
            self.client.get(reverse('inicio'))


class EditarEncuestaTest(BaseForoTest):
    def setUp(self):
        super().setUp()
        self.client.post(reverse('inicio'), {'contenido': '¿Mejor sitio?', 'encuesta': '1', 'opcion': ['Biblioteca', 'Cafetería'], 'duracion': '1'},
                         HTTP_HX_REQUEST='true')
        from foro.models import Hilo
        self.hilo = Hilo.objects.get()
        self.url = reverse('editar_hilo', args=[self.hilo.public_id])

    def editar(self, **datos):
        return self.client.post(self.url, {'contenido': datos.pop('contenido', '¿Mejor sitio para estudiar?'), **datos})

    def test_la_pagina_muestra_la_encuesta_y_no_las_imagenes(self):
        html = self.client.get(self.url).content.decode()
        self.assertIn('value="Biblioteca"', html)
        self.assertIn('Duración', html)
        self.assertNotIn('Elegir foto', html)

    def test_sin_votos_se_cambian_opciones_y_duracion(self):
        r = self.editar(opcion=['Biblioteca central', 'Cafetería', 'En casa'], duracion='7')
        self.assertEqual(r.status_code, 302)
        self.hilo.refresh_from_db()
        enc = self.hilo.encuesta
        self.assertEqual([o.texto for o in enc.opciones.all()], ['Biblioteca central', 'Cafetería', 'En casa'])
        self.assertAlmostEqual((enc.cierra - self.hilo.fecha_creacion).total_seconds(), 7 * 86400, delta=5)
        self.assertEqual(self.hilo.contenido, '¿Mejor sitio para estudiar?')

    def test_error_no_pierde_lo_escrito(self):
        r = self.editar(opcion=['Igual', 'igual', 'Otra'], duracion='1')
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'no pueden repetirse')
        self.assertContains(r, 'value="Otra"')
        self.assertEqual([o.texto for o in self.hilo.encuesta.opciones.all()], ['Biblioteca', 'Cafetería'])

    def test_con_votos_las_opciones_no_cambian_pero_si_la_duracion(self):
        from foro.models import VotoEncuesta
        opcion = self.hilo.encuesta.opciones.first()
        VotoEncuesta.objects.create(encuesta=self.hilo.encuesta, opcion=opcion, usuario=self.bob)
        self.assertContains(self.client.get(self.url), 'no se pueden cambiar')
        self.editar(opcion=['Trampa', 'Cambiada'], duracion='3')
        self.hilo.refresh_from_db()
        self.assertEqual([o.texto for o in self.hilo.encuesta.opciones.all()], ['Biblioteca', 'Cafetería'])
        self.assertEqual(VotoEncuesta.objects.get().opcion, opcion)
        self.assertAlmostEqual((self.hilo.encuesta.cierra - self.hilo.fecha_creacion).total_seconds(), 3 * 86400, delta=5)
        r = self.editar(quitar_encuesta='1', duracion='3')
        self.assertContains(r, 'no se puede quitar')

    def test_cerrar_ya(self):
        self.editar(opcion=['Biblioteca', 'Cafetería'], duracion='1', cerrar_encuesta='1')
        self.hilo.refresh_from_db()
        self.assertFalse(self.hilo.encuesta.abierta)

    def test_quitar_la_encuesta_sin_votos(self):
        from foro.models import Encuesta
        self.editar(quitar_encuesta='1')
        self.assertFalse(Encuesta.objects.exists())
        self.assertContains(self.client.get(self.url), 'Elegir foto')  # ahora es una publicación normal

    def test_no_se_cuelan_fotos_en_una_encuesta(self):
        import io as _io
        from PIL import Image
        buffer = _io.BytesIO(); Image.new('RGB', (20, 20), 'red').save(buffer, 'PNG')
        foto = SimpleUploadedFile('a.png', buffer.getvalue(), content_type='image/png')
        self.editar(opcion=['Biblioteca', 'Cafetería'], duracion='1', imagen=foto)
        self.hilo.refresh_from_db()
        self.assertFalse(self.hilo.imagen)

    def test_otro_usuario_no_edita(self):
        self.como(self.bob)
        self.assertEqual(self.client.get(self.url).status_code, 404)


class EncuestaEnVivoTest(BaseForoTest):
    def setUp(self):
        super().setUp()
        self.client.post(reverse('inicio'), {'contenido': '¿Sí o no?', 'encuesta': '1', 'opcion': ['Sí', 'No']}, HTTP_HX_REQUEST='true')
        from foro.models import Hilo
        self.hilo = Hilo.objects.get()

    def test_votar_avisa_en_vivo_sin_datos_del_voto(self):
        from foro import vivo
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse('votar_encuesta', args=[self.hilo.public_id]),
                             {'opcion': self.hilo.encuesta.opciones.first().pk}, HTTP_HX_REQUEST='true')
        vivo._cache_local['hasta'] = 0
        eventos, _ = vivo.eventos_recientes()
        evento = next(e for e in eventos if e['table'] == 'foro_encuesta')
        self.assertEqual(evento['new'], {'hilo_id': self.hilo.pk})  # ni quién votó ni qué opción

    def test_ver_encuesta_trae_los_votos_de_quien_mira(self):
        self.client.post(reverse('votar_encuesta', args=[self.hilo.public_id]),
                         {'opcion': self.hilo.encuesta.opciones.first().pk}, HTTP_HX_REQUEST='true')
        self.como(self.bob)
        r = self.client.get(reverse('ver_encuesta', args=[self.hilo.pk]))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, f'id="encuesta-{self.hilo.pk}"')
        self.assertNotContains(r, '%')  # bob no ha votado: no ve resultados
        self.assertContains(r, '1 voto')

    def test_ver_encuesta_respeta_bloqueos_y_hilos_sin_encuesta(self):
        from foro.models import Hilo
        from usuarios.bloqueos import bloquear
        normal = Hilo.objects.create(titulo='x', contenido='normal', autor=self.ana, universidad=self.uni)
        self.assertEqual(self.client.get(reverse('ver_encuesta', args=[normal.pk])).status_code, 404)
        bloquear(self.bob, self.ana)
        self.como(self.bob)
        self.assertEqual(self.client.get(reverse('ver_encuesta', args=[self.hilo.pk])).status_code, 404)


class EditarEliminarSugerenciasTest(BaseForoTest):
    def setUp(self):
        super().setUp()
        self.idea = Sugerencia.objects.create(usuario=self.ana, contenido='idea original')
        RespuestaSugerencia.objects.create(sugerencia=self.idea, autor=self.bob, contenido='buen punto')
        self.idea.likes.add(self.bob)

    def test_el_autor_la_edita_y_queda_marcada(self):
        url = reverse('editar_sugerencia', args=[self.idea.public_id])
        self.assertContains(self.client.get(url), 'idea original')
        r = self.client.post(url, {'contenido': 'idea mejorada'})
        self.assertRedirects(r, reverse('sugerencias') + f'#sugerencia-{self.idea.id}', fetch_redirect_response=False)
        self.idea.refresh_from_db()
        self.assertEqual((self.idea.contenido, self.idea.editada), ('idea mejorada', True))
        self.assertEqual(self.idea.likes.count(), 1)  # los votos se mantienen
        self.assertContains(self.client.get(reverse('sugerencias')), '(editada)')

    def test_guardar_sin_cambios_no_la_marca(self):
        self.client.post(reverse('editar_sugerencia', args=[self.idea.public_id]), {'contenido': 'idea original'})
        self.idea.refresh_from_db()
        self.assertFalse(self.idea.editada)

    def test_vacia_no_se_guarda(self):
        r = self.client.post(reverse('editar_sugerencia', args=[self.idea.public_id]), {'contenido': '   '})
        self.assertContains(r, 'El texto de la idea no puede estar vacío')
        self.idea.refresh_from_db()
        self.assertEqual(self.idea.contenido, 'idea original')

    def test_nadie_mas_puede_editarla_ni_borrarla(self):
        self.como(self.bob)
        self.assertEqual(self.client.get(reverse('editar_sugerencia', args=[self.idea.public_id])).status_code, 404)
        self.assertEqual(self.client.post(reverse('editar_sugerencia', args=[self.idea.public_id]), {'contenido': 'x'}).status_code, 404)
        self.assertEqual(self.client.post(reverse('eliminar_sugerencia', args=[self.idea.public_id])).status_code, 404)
        self.idea.refresh_from_db()
        self.assertEqual(self.idea.contenido, 'idea original')
        # y no ve el menú de editar/borrar en la idea ajena
        self.assertNotContains(self.client.get(reverse('detalle_sugerencia', args=[self.idea.public_id])), 'Opciones de la idea')

    def test_el_autor_la_borra_con_sus_comentarios(self):
        self.assertEqual(self.client.get(reverse('eliminar_sugerencia', args=[self.idea.public_id])).status_code, 405)
        r = self.client.post(reverse('eliminar_sugerencia', args=[self.idea.public_id]), HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(r.json(), {'ok': True, 'mensaje': 'Idea eliminada.', 'destino': reverse('sugerencias')})
        self.assertFalse(Sugerencia.objects.exists())
        self.assertFalse(RespuestaSugerencia.objects.exists())

    def test_las_rutas_like_dislike_siguen_funcionando(self):
        self.como(self.bob)
        self.client.post(reverse('interaccion_sugerencia', args=[self.idea.public_id, 'dislike']))
        self.assertTrue(self.idea.dislikes.filter(pk=self.bob.pk).exists())

    def test_historial_de_ideas_en_el_perfil(self):
        Sugerencia.objects.create(usuario=self.bob, contenido='idea de bob')
        mio = self.client.get(reverse('perfil_usuario', args=['ana'])).content.decode()
        self.assertIn('id="content-ideas"', mio)
        self.assertIn('idea original', mio)
        self.assertNotIn('idea de bob', mio)
        self.assertIn(reverse('editar_sugerencia', args=[self.idea.public_id]), mio)  # en las suyas, el menú
        ajeno = self.client.get(reverse('perfil_usuario', args=['bob'])).content.decode()
        self.assertIn('idea de bob', ajeno)
        self.assertNotIn('Opciones de la idea', ajeno)  # en las de otro, sin menú

    def test_borrarla_avisa_en_vivo(self):
        from foro import vivo
        vivo._cache_local['hasta'] = 0
        desde = self.client.get(reverse('vivo')).json()['ultimo']
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse('eliminar_sugerencia', args=[self.idea.public_id]))
        vivo._cache_local['hasta'] = 0
        eventos = self.client.get(reverse('vivo'), {'desde': desde}).json()['eventos']
        self.assertIn(('DELETE', 'foro_sugerencia', self.idea.id), [(e['eventType'], e['table'], e['old'].get('id')) for e in eventos])


class EnlacesAlCarnetEnIdeasTest(BaseForoTest):
    def test_autor_y_comentaristas_llevan_a_su_carnet(self):
        idea = Sugerencia.objects.create(usuario=self.bob, contenido='idea de bob')
        RespuestaSugerencia.objects.create(sugerencia=idea, autor=self.ana, contenido='opino')
        Sugerencia.objects.create(usuario=None, contenido='idea huerfana')  # cuenta eliminada: sin enlace
        detalle = self.client.get(reverse('detalle_sugerencia', args=[idea.public_id])).content.decode()
        self.assertIn(f'href="{reverse("perfil_usuario", args=["bob"])}"', detalle)
        self.assertIn(f'href="{reverse("perfil_usuario", args=["ana"])}"', detalle)
        buzon = self.client.get(reverse('sugerencias')).content.decode()
        self.assertIn(f'href="{reverse("perfil_usuario", args=["bob"])}"', buzon)
        self.assertIn('Anónimo', buzon)
