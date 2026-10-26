"""
Avisos al servidor de Discord del equipo, con webhooks (uno por canal, en las config vars de Heroku):

    DISCORD_WEBHOOK_MODERACION   #moderación: reportes graves al instante y el resumen diario

Los avisos de despliegue (#despliegues) los manda GitHub Actions (.github/workflows/desplegar.yml).

Discord es de fuera de UniVoz: aquí NUNCA van datos de los estudiantes (nombres de usuario, textos
reportados, capturas). Solo el motivo, cuántos hay y el enlace al panel de moderación, que es privado.
Se envía en segundo plano: si Discord falla o no hay webhook, no pasa nada (los correos y los push siguen).
"""
import json
import logging
import threading
import urllib.request

from django.conf import settings

logger = logging.getLogger(__name__)


def configurado(canal):
    return bool(getattr(settings, f'DISCORD_WEBHOOK_{canal.upper()}', ''))


def _mandar(url, texto, canal):
    try:
        peticion = urllib.request.Request(
            url, method='POST',
            data=json.dumps({
                'username': 'UniVoz',
                'content': texto[:1900],              # Discord admite 2000 caracteres
                'allowed_mentions': {'parse': []},    # ningún @todos ni @rol por accidente
            }).encode(),
            # Con el User-Agent de Python («Python-urllib») Discord (Cloudflare) puede rechazar la petición
            headers={'Content-Type': 'application/json', 'User-Agent': 'UniVoz/1.0 (+https://univoz.com.do)'},
        )
        with urllib.request.urlopen(peticion, timeout=8) as respuesta:
            return 200 <= respuesta.status < 300
    except Exception:
        logger.warning('No se pudo avisar en Discord (#%s)', canal, exc_info=True)
        return False


def avisar(canal, texto, esperar=False):
    """Publica `texto` en el canal (`'moderacion'`). En segundo plano salvo con esperar=True (comandos)."""
    url = getattr(settings, f'DISCORD_WEBHOOK_{canal.upper()}', '')
    if not url:
        return False
    if esperar:
        return _mandar(url, texto, canal)
    threading.Thread(target=_mandar, args=(url, texto, canal), daemon=True).start()
    return True
