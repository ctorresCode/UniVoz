"""
Avisos al Discord del equipo (foro/discord.py): reportes graves y resumen diario en #moderación.
Discord es de fuera: nunca deben salir nombres de usuario ni textos reportados.
"""
import json
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.test import override_settings
from django.urls import reverse

from foro import discord
from foro.models import Hilo
from foro.tests_seguridad import AJAX, BaseSeguridad

WEBHOOK = 'https://discord.com/api/webhooks/1/prueba'


class DiscordTest(BaseSeguridad):
    def setUp(self):
        super().setUp()
        self.hilo = Hilo.objects.create(titulo='t', contenido='foto turbia de alguien', autor=self.victima)
        self.enviados = []

        def urlopen(peticion, timeout):
            self.enviados.append((peticion.full_url, peticion.headers, json.loads(peticion.data)))
            return mock.MagicMock(**{'__enter__.return_value.status': 204})

        # Los hilos se lanzan al momento para poder mirar qué se mandó
        def hilo_inmediato(target, args=(), daemon=None, **_):
            return mock.Mock(start=lambda: target(*args))

        for parche in (mock.patch('foro.discord.urllib.request.urlopen', side_effect=urlopen),
                       # solo el threading de foro/discord.py (cambiar threading.Thread de todo Python cuelga Channels)
                       mock.patch.object(discord, 'threading', mock.Mock(Thread=hilo_inmediato))):
            parche.start()
            self.addCleanup(parche.stop)

    def reportar(self, motivo):
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse('reportar_hilo', args=[self.hilo.public_id]), {'motivo': motivo}, **AJAX)

    def textos(self):
        return [cuerpo['content'] for _, _, cuerpo in self.enviados]

    @override_settings(DISCORD_WEBHOOK_MODERACION=WEBHOOK)
    def test_reporte_grave_avisa_en_moderacion_sin_datos_de_nadie(self):
        self.reportar('sexual')
        self.assertEqual(len(self.enviados), 1)
        url, cabeceras, cuerpo = self.enviados[0]
        self.assertEqual(url, WEBHOOK)
        self.assertIn('Contenido sexual', cuerpo['content'])
        self.assertIn(reverse('moderacion'), cuerpo['content'])
        self.assertNotIn('victima', cuerpo['content'])
        self.assertNotIn('atacante', cuerpo['content'])
        self.assertNotIn('turbia', cuerpo['content'])
        self.assertEqual(cuerpo['allowed_mentions'], {'parse': []})
        self.assertNotIn('Python-urllib', cabeceras.get('User-agent', ''))

    @override_settings(DISCORD_WEBHOOK_MODERACION=WEBHOOK)
    def test_reporte_leve_no_avisa(self):
        self.reportar('spam')
        self.assertEqual(self.enviados, [])

    @override_settings(DISCORD_WEBHOOK_MODERACION='')
    def test_sin_webhook_no_se_manda_nada(self):
        self.reportar('acoso')
        self.assertEqual(self.enviados, [])
        self.assertFalse(discord.avisar('moderacion', 'hola'))

    @override_settings(DISCORD_WEBHOOK_MODERACION=WEBHOOK)
    def test_si_discord_falla_no_rompe_nada(self):
        with mock.patch('foro.discord.urllib.request.urlopen', side_effect=OSError('caído')):
            self.reportar('violencia')
            self.assertFalse(discord.avisar('moderacion', 'hola', esperar=True))

    @override_settings(DISCORD_WEBHOOK_MODERACION=WEBHOOK)
    def test_resumen_diario_solo_cifras(self):
        self.reportar('spam')
        self.client.force_login(self.otro)  # cada persona reporta un hilo una sola vez
        self.reportar('acoso')
        self.enviados.clear()
        salida = StringIO()
        call_command('resumen_reportes', stdout=salida)
        self.assertIn('Resumen publicado en Discord', salida.getvalue())
        texto, = self.textos()
        self.assertIn('Pendientes: **2**', texto)
        self.assertIn('graves: **1**', texto)
        self.assertIn(reverse('moderacion'), texto)
        self.assertNotIn('victima', texto)
        self.assertNotIn('turbia', texto)

    @override_settings(DISCORD_WEBHOOK_MODERACION=WEBHOOK, CORREOS_MODERACION=[])
    def test_resumen_sin_correos_igual_sale_en_discord(self):
        from django.core import mail
        self.reportar('spam')
        call_command('resumen_reportes', stdout=StringIO())
        self.assertEqual(len(self.textos()), 1)
        self.assertEqual(mail.outbox, [])
