"""Portada pública (foro/portada.py): textos, cifras reales y la Guerra de Campus; ningún hilo."""
import json
import re

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from foro import portada
from foro.models import Hilo
from usuarios.models import Universidad, UsuarioForo


class PortadaTest(TestCase):
    def setUp(self):
        cache.clear()
        self.uni = Universidad.objects.create(nombre='UNAPEC')
        self.ana = UsuarioForo.objects.create_user('ana_secreta', password='x', universidad=self.uni)
        Hilo.objects.create(titulo='t', contenido='Como les fue en los parciales, to jevi?', autor=self.ana, universidad=self.uni)

    def portada(self):
        return self.client.get(reverse('inicio')).content.decode()

    def test_titulo_y_ningun_hilo(self):
        html = self.portada()
        self.assertIn('La red social <span class="uv-subrayado uv-pf-trazo">universitaria</span> de los dominicanos', html)
        self.assertNotIn('to jevi', html)            # lo que se publica solo lo ven quienes tienen cuenta
        self.assertNotIn('ana_secreta', html)

    def test_cifras_solo_cuando_ya_no_son_poca_cosa(self):
        self.assertIn('Es gratis y toma menos de un minuto.', self.portada())    # 1 hilo: no se enseña
        Hilo.objects.bulk_create(Hilo(titulo='t', contenido=f'hilo {i}', autor=self.ana) for i in range(30))
        cache.delete(portada.CLAVE_CIFRAS)
        self.assertIn('Van 31 hilos.', re.sub(r'<[^>]+>', '', self.portada()))   # cada número va en su <span data-contar>

    def test_guerra_publica_y_en_vivo(self):
        html = self.portada()
        self.assertIn('id="guerra-portada"', html)
        self.assertNotIn('Elige tu universidad en tu perfil', html)          # nada de “tu cuenta” en la portada
        self.assertContains(self.client.get(reverse('guerra_portada')), 'id="guerra-portada"')
        r = self.client.get(reverse('guerra_portada'), HTTP_SEC_FETCH_MODE='navigate')
        self.assertRedirects(r, reverse('inicio'), fetch_redirect_response=False)
        self.assertIn('Disallow: /portada/', self.client.get('/robots.txt').content.decode())

    def test_datos_estructurados_validos(self):
        bloque = re.search(r'<script type="application/ld\+json">(.*?)</script>', self.portada(), re.S).group(1)
        preguntas = next(g for g in json.loads(bloque)['@graph'] if g['@type'] == 'FAQPage')['mainEntity']
        self.assertEqual(len(preguntas), 6)
        self.assertEqual(preguntas[1]['acceptedAnswer']['text'], 'Nada. Es gratis.')
