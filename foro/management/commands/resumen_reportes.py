"""
Resumen diario de moderación por correo (CORREOS_MODERACION) y, si está configurado, en el canal
#moderación del Discord del equipo (solo cifras y el enlace: nada de nombres ni textos de nadie).

    python manage.py resumen_reportes

Lo lanza Heroku Scheduler una vez al día. Si no hay reportes pendientes, no envía nada.
"""
from collections import Counter
from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.core.management.base import BaseCommand
from django.urls import reverse
from django.utils import timezone
from django.utils.text import Truncator

from foro.alertas import MOTIVOS_GRAVES, correos_de_moderacion, url_del_sitio
from foro.models import Reporte


class Command(BaseCommand):
    help = 'Envía al equipo de moderación el resumen de reportes pendientes.'

    def handle(self, *args, **opciones):
        pendientes = list(Reporte.objects.filter(estado=Reporte.PENDIENTE).select_related('reportado').order_by('-fecha'))
        if not pendientes:
            self.stdout.write('Sin reportes pendientes: no se envía nada.')
            return
        correos = correos_de_moderacion()
        hace_un_dia = timezone.now() - timedelta(days=1)
        nuevos = [r for r in pendientes if r.fecha >= hace_un_dia]
        graves = [r for r in pendientes if r.motivo in MOTIVOS_GRAVES]
        por_motivo = Counter(r.get_motivo_display() for r in pendientes)
        reincidentes = Counter(r.reportado.username for r in pendientes if r.reportado).most_common(5)

        lineas = [
            f'Resumen de moderación de UniVoz · {timezone.localtime():%d/%m/%Y}',
            '',
            f'Pendientes: {len(pendientes)} (nuevos en las últimas 24 h: {len(nuevos)}; graves: {len(graves)})',
            '',
            'Por motivo:',
            *[f'  · {motivo}: {n}' for motivo, n in por_motivo.most_common()],
            '',
            'Usuarios con más reportes pendientes:',
            *[f'  · {nombre}: {n}' for nombre, n in reincidentes],
            '',
            'Últimos reportes:',
        ]
        for r in pendientes[:15]:
            texto = Truncator(r.contenido_copia or '').chars(90) or '(sin texto)'
            lineas.append(f'  · [{r.get_motivo_display()}] {r.get_tipo_display()} de {r.reportado or "?"}: {texto}')
        lineas += ['', f"Revisarlos: {url_del_sitio(reverse('moderacion'))}"]

        from foro import discord
        if discord.configurado('moderacion'):
            ok = discord.avisar('moderacion', '\n'.join([
                f'📋 **Resumen de moderación** · {timezone.localtime():%d/%m/%Y}',
                f'Pendientes: **{len(pendientes)}** · nuevos en 24 h: {len(nuevos)} · graves: **{len(graves)}**',
                'Por motivo: ' + ', '.join(f'{motivo} {n}' for motivo, n in por_motivo.most_common()),
                f"Revísalos en el panel: {url_del_sitio(reverse('moderacion'))}",
            ]), esperar=True)
            self.stdout.write('Resumen publicado en Discord.' if ok else self.style.WARNING('No se pudo publicar en Discord.'))

        if not correos:
            self.stdout.write(self.style.WARNING('CORREOS_MODERACION está vacío: sin correo.'))
            return
        send_mail(
            f'UniVoz · {len(pendientes)} reportes pendientes' + (f' ({len(graves)} graves)' if graves else ''),
            '\n'.join(lineas), settings.DEFAULT_FROM_EMAIL, correos, fail_silently=False,
        )
        self.stdout.write(self.style.SUCCESS(f'Resumen enviado a {len(correos)} persona(s).'))
