"""
Correos con código (confirmar correo, recuperar contraseña) con la estética de UniVoz.

Van en HTML con estilos en línea y tablas (lo único que respetan Gmail, Outlook y compañía) y,
además, en texto plano para los clientes que no muestran HTML. Plantilla: usuarios/correos/codigo.html.
"""
from django.conf import settings
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.templatetags.static import static

from foro.alertas import url_del_sitio

MINUTOS_CODIGO = 15


def enviar_codigo(destino, asunto, titulo, explicacion, codigo, aviso):
    """Envía `codigo` a `destino`. Deja pasar la excepción si el envío falla (quien llama decide)."""
    contexto = {
        'titulo': titulo, 'explicacion': explicacion, 'codigo': codigo, 'aviso': aviso,
        'minutos': MINUTOS_CODIGO,
        'logo': url_del_sitio(static('img/icono-192.png')), 'sitio': url_del_sitio('/'),
    }
    texto = f'{titulo}\n\n{explicacion}\n\nTu código: {codigo}\n\nExpira en {MINUTOS_CODIGO} minutos. {aviso}\n\nEl equipo de UniVoz'
    send_mail(
        subject=asunto, message=texto, from_email=settings.DEFAULT_FROM_EMAIL, recipient_list=[destino],
        html_message=render_to_string('usuarios/correos/codigo.html', contexto), fail_silently=False,
    )
