"""“Guerra de Campus”: ranking semanal de universidades (foro/guerra.py)."""
from datetime import timedelta
from unittest import mock

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from foro import guerra
from foro.models import Encuesta, Hilo, OpcionEncuesta, Respuesta, VotoEncuesta
from usuarios.models import Universidad, UsuarioForo


class GuerraDeCampusTest(TestCase):
    def setUp(self):
        cache.clear()
        self.intec = Universidad.objects.create(nombre='INTEC')
        self.uasd = Universidad.objects.create(nombre='UASD')
        hace_un_mes = timezone.now() - timedelta(days=30)  # cuentas “veteranas” (las nuevas no suman)
        crear = lambda n, uni: UsuarioForo.objects.create_user(n, password='x', universidad=uni, date_joined=hace_un_mes)
        self.ana, self.bea = crear('ana', self.intec), crear('bea', self.intec)
        self.carlos = crear('carlos', self.uasd)

    def puntos(self):
        cache.clear()
        return {u.nombre: p for u, p in guerra.ranking(guerra.inicio_semana())}

    def test_cada_cosa_suma_a_la_universidad_de_quien_la_hace(self):
        hilo = Hilo.objects.create(titulo='t', contenido='x', autor=self.carlos, universidad=self.uasd)  # UASD +5
        Respuesta.objects.create(hilo=hilo, autor=self.ana, contenido='y')                               # INTEC +2
        hilo.likes.add(self.ana, self.bea)                                                              # INTEC +2
        encuesta = Encuesta.objects.create(hilo=hilo, cierra=timezone.now() + timedelta(days=1))
        opcion = OpcionEncuesta.objects.create(encuesta=encuesta, texto='a', orden=0)
        VotoEncuesta.objects.create(encuesta=encuesta, opcion=opcion, usuario=self.bea)                 # INTEC +1
        self.assertEqual(self.puntos(), {'INTEC': 5, 'UASD': 5})
        self.assertEqual([u.nombre for u, _ in guerra.ranking(guerra.inicio_semana())], ['INTEC', 'UASD'])  # empate: por nombre

    def test_trampas_que_no_suman(self):
        hilo = Hilo.objects.create(titulo='t', contenido='x', autor=self.ana)
        hilo.likes.add(self.ana)                       # darte like a ti misma
        self.assertEqual(self.puntos(), {'INTEC': 5})
        otro = Hilo.objects.create(titulo='t', contenido='y', autor=self.carlos)
        for _ in range(3):                             # dar y quitar like no acumula
            otro.likes.add(self.bea)
            otro.likes.remove(self.bea)
        self.assertEqual(self.puntos(), {'INTEC': 5, 'UASD': 5})
        otro.delete()                                  # lo borrado deja de sumar
        Hilo.objects.filter(pk=hilo.pk).update(activo=False)  # y lo ocultado por moderación
        self.assertEqual(self.puntos(), {})

    def test_comentarte_a_ti_mismo_no_suma(self):
        hilo = Hilo.objects.create(titulo='t', contenido='x', autor=self.ana)              # INTEC +5
        for i in range(10):
            Respuesta.objects.create(hilo=hilo, autor=self.ana, contenido=f'yo misma {i}')  # 0
        Respuesta.objects.create(hilo=hilo, autor=self.carlos, contenido='en hilo ajeno')  # UASD +2
        ajeno = Hilo.objects.create(titulo='t', contenido='y', autor=self.carlos)          # UASD +5
        Respuesta.objects.create(hilo=ajeno, autor=self.ana, contenido='respondo a otro')  # INTEC +2
        self.assertEqual(self.puntos(), {'INTEC': 7, 'UASD': 7})

    def test_votar_en_tu_propia_encuesta_no_suma(self):
        hilo = Hilo.objects.create(titulo='t', contenido='x', autor=self.ana)               # INTEC +5
        encuesta = Encuesta.objects.create(hilo=hilo, cierra=timezone.now() + timedelta(days=1))
        opcion = OpcionEncuesta.objects.create(encuesta=encuesta, texto='a', orden=0)
        VotoEncuesta.objects.create(encuesta=encuesta, opcion=opcion, usuario=self.ana)     # 0
        VotoEncuesta.objects.create(encuesta=encuesta, opcion=opcion, usuario=self.carlos)  # UASD +1
        self.assertEqual(self.puntos(), {'INTEC': 5, 'UASD': 1})

    def test_dos_cuentas_no_pueden_alimentarse_sin_fin(self):
        hilos = [Hilo.objects.create(titulo='t', contenido=str(i), autor=self.carlos) for i in range(6)]  # UASD 30
        for hilo in hilos:
            Respuesta.objects.create(hilo=hilo, autor=self.ana, contenido='¡buenísimo!')  # 6 comentarios a carlos
            hilo.likes.add(self.ana)                                                       # y 6 likes a carlos
        # de ana a carlos solo cuentan 3 comentarios (6) y 3 likes (3); bea, que es otra persona, sí suma aparte
        hilos[0].likes.add(self.bea)
        self.assertEqual(self.puntos(), {'UASD': 30, 'INTEC': 3 * 2 + 3 + 1})

    def test_las_cuentas_nuevas_no_suman_y_se_les_avisa(self):
        nueva = UsuarioForo.objects.create_user('nueva', password='x', universidad=self.uasd)
        hilo = Hilo.objects.create(titulo='t', contenido='x', autor=self.ana)
        Hilo.objects.create(titulo='t', contenido='spam', autor=nueva)
        Respuesta.objects.create(hilo=hilo, autor=nueva, contenido='y')
        hilo.likes.add(nueva)
        self.assertEqual(self.puntos(), {'INTEC': 5})              # nada de la cuenta nueva
        self.client.force_login(nueva)
        self.assertContains(self.client.get(reverse('inicio')), 'Tus puntos empiezan a contar en 3 días (cuenta nueva)')
        UsuarioForo.objects.filter(pk=nueva.pk).update(date_joined=timezone.now() - timedelta(days=4))
        self.assertEqual(self.puntos(), {'INTEC': 5, 'UASD': 5 + 2 + 1})  # a los 3 días ya cuenta (también lo de antes)

    def test_likes_a_comentarios_y_por_el_otro_lado_de_la_relacion(self):
        hilo = Hilo.objects.create(titulo='t', contenido='x', autor=self.ana)                 # INTEC +5
        comentario = Respuesta.objects.create(hilo=hilo, autor=self.carlos, contenido='c')    # UASD +2
        comentario.likes.add(self.bea)                                                        # INTEC +1 (like a comentario)
        comentario.likes.add(self.carlos)                                                     # 0 (a su propio comentario)
        self.carlos.hilos_likes.add(hilo)                                                     # UASD +1 (desde el usuario)
        self.ana.hilos_likes.add(hilo)                                                        # 0 (a su propio hilo)
        self.assertEqual(self.puntos(), {'INTEC': 6, 'UASD': 3})
        self.carlos.hilos_likes.remove(hilo)                                                  # quitarlo resta
        comentario.likes.remove(self.bea)
        self.assertEqual(self.puntos(), {'INTEC': 5, 'UASD': 2})

    def test_tope_por_estudiante(self):
        Hilo.objects.bulk_create(Hilo(titulo='t', contenido=str(i), autor=self.ana) for i in range(40))  # 200 pts
        Hilo.objects.create(titulo='t', contenido='z', autor=self.bea)
        self.assertEqual(self.puntos(), {'INTEC': guerra.TOPE_POR_ESTUDIANTE + 5})

    def test_publicar_actualiza_el_marcador_al_momento(self):
        guerra.ranking_de_la_semana()                          # queda en caché (vacío)
        with self.captureOnCommitCallbacks(execute=True):
            Hilo.objects.create(titulo='t', contenido='x', autor=self.carlos)
        self.assertEqual({u.nombre: p for u, p in guerra.ranking_de_la_semana()}, {'UASD': 5})
        hilo = Hilo.objects.get()
        with self.captureOnCommitCallbacks(execute=True):
            hilo.likes.add(self.ana)
        self.assertEqual({u.nombre: p for u, p in guerra.ranking_de_la_semana()}, {'UASD': 5, 'INTEC': 1})

    def test_cuentas_suspendidas_no_cuentan(self):
        Hilo.objects.create(titulo='t', contenido='x', autor=self.carlos)
        UsuarioForo.objects.filter(pk=self.carlos.pk).update(is_active=False)
        self.assertEqual(self.puntos(), {})

    def test_la_semana_va_de_lunes_a_domingo_hora_de_rd_y_la_ganadora_lleva_corona(self):
        lunes = guerra.inicio_semana()
        self.assertEqual((timezone.localtime(lunes).weekday(), timezone.localtime(lunes).hour), (0, 0))
        h = Hilo.objects.create(titulo='t', contenido='x', autor=self.carlos)
        Hilo.objects.filter(pk=h.pk).update(fecha_creacion=lunes - timedelta(minutes=1))  # domingo 23:59
        self.assertEqual(self.puntos(), {})                    # ya no cuenta esta semana...
        self.assertEqual(guerra.campeona_id(), self.uasd.pk)   # ...y ganó la pasada: corona
        self.client.force_login(self.ana)
        html = self.client.get(reverse('inicio')).content.decode()
        self.assertIn('Guerra de Campus', html)
        self.assertIn('Campeona de la semana pasada', html)

    def test_el_tablon_muestra_el_podio_y_tu_lugar(self):
        Hilo.objects.create(titulo='t', contenido='x', autor=self.carlos)
        Hilo.objects.create(titulo='t', contenido='y', autor=self.carlos)
        Hilo.objects.create(titulo='t', contenido='z', autor=self.ana)
        self.client.force_login(self.ana)
        html = self.client.get(reverse('inicio')).content.decode()
        self.assertIn(f'data-guerra-uni="{self.uasd.pk}" data-guerra-puntos="10"', html)
        self.assertIn('Tu uni: <strong class="text-white">INTEC</strong>, 2.º lugar con 5 pts.', html)
        self.assertIn('A INTEC le faltan 6 pts para pasar a UASD', html)         # la frase que pica
        self.assertIn('¿Tu uni?', html)                                           # el 3.er escalón está libre
        self.assertContains(self.client.get(reverse('guerra_de_campus')), 'id="guerra-campus"')  # se refresca en vivo
        # abierta como página (escribiendo la dirección) sería un trozo sin estilos: al tablón
        self.assertRedirects(self.client.get(reverse('guerra_de_campus'), HTTP_SEC_FETCH_MODE='navigate'), reverse('inicio'), fetch_redirect_response=False)
        with mock.patch.object(guerra, 'inicio_semana', return_value=guerra.inicio_semana() + timedelta(days=7)):
            cache.clear()
            self.assertContains(self.client.get(reverse('inicio')), 'Nadie suma todavía: la primera publicación de la semana pone a su U en el podio')
