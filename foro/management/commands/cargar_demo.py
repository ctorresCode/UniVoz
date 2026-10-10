"""
Llena la base de datos LOCAL con datos de ejemplo para desarrollar:
    python manage.py cargar_demo
Se niega a ejecutarse con DEBUG=False (nunca debe tocar producción).
"""
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from foro.models import Hilo, Respuesta, Sugerencia
from usuarios.models import Universidad, UsuarioForo

UNIVERSIDADES = [
    'UASD', 'PUCMM', 'INTEC', 'UNPHU', 'UNIBE', 'UNAPEC', 'O&M', 'UTESA', 'UCSD', 'UNEV',
    'UAPA', 'UNAD', 'UFHEC', 'UCE', 'UDE', 'ISFODOSU', 'UNICARIBE', 'UAFAM',
]
USUARIOS = [('demo', 'UASD'), ('mariela', 'PUCMM'), ('jose', 'INTEC'), ('ana', 'UNPHU')]
CONTRASENA = 'UniVoz-demo-2026'
HILOS = [
    ('mariela', '¿Alguien sabe si la biblioteca central abre este sábado? Tengo parcial el lunes.'),
    ('jose', 'Grupo de estudio de Programación los martes y jueves. Cabe uno más.'),
    ('ana', 'Feria de empleo la próxima semana en el auditorio. ¡Hay pasantías pagadas!'),
    ('demo', 'Bienvenidos al tablón de pruebas de UniVoz.'),
]


class Command(BaseCommand):
    help = 'Crea universidades, usuarios y publicaciones de ejemplo en la base de datos local.'

    def handle(self, *args, **opciones):
        if not settings.DEBUG:
            raise CommandError('cargar_demo solo se puede usar en desarrollo (DEBUG=True).')

        with transaction.atomic():
            unis = {n: Universidad.objects.get_or_create(nombre=n)[0] for n in UNIVERSIDADES}
            usuarios = {}
            for nombre, uni in USUARIOS:
                usuario, creado = UsuarioForo.objects.get_or_create(username=nombre, defaults={'universidad': unis[uni]})
                if creado:
                    usuario.set_password(CONTRASENA)
                    usuario.save()
                usuarios[nombre] = usuario
            for a in usuarios.values():
                for b in usuarios.values():
                    if a != b:
                        a.seguidos.add(b)
            if not Hilo.objects.exists():
                for autor, texto in HILOS:
                    h = Hilo.objects.create(titulo='Demo', contenido=texto, autor=usuarios[autor],
                                            universidad=usuarios[autor].universidad)
                    Respuesta.objects.create(hilo=h, autor=usuarios['demo'], contenido='¡Buena idea!')
                Sugerencia.objects.create(usuario=usuarios['ana'], contenido='Un calendario de exámenes por universidad.')

        self.stdout.write(self.style.SUCCESS(
            f'Listo: {len(UNIVERSIDADES)} universidades y {len(USUARIOS)} usuarios.\n'
            f'Entra con usuario "demo" y contraseña "{CONTRASENA}".'
        ))
