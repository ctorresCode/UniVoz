"""
Borra del almacenamiento (R2 o media/) las fotos que ya no usa ninguna fila: las que quedaron
de hilos, comentarios, mensajes o usuarios borrados, y de avatares/portadas reemplazados antes
de que existiera foro/archivos.py.

    python manage.py limpiar_archivos_huerfanos           # solo muestra qué borraría
    python manage.py limpiar_archivos_huerfanos --borrar  # borra de verdad

Por seguridad ignora los archivos de menos de 2 horas (podrían ser una subida en curso).
"""
import os
from datetime import datetime, timedelta, timezone as tz

from django.conf import settings
from django.core.management.base import BaseCommand

from foro.archivos import CAMPOS_ARCHIVO, borrar_archivos

MARGEN = timedelta(hours=2)


def carpetas_y_storage():
    carpetas, storage = set(), None
    for modelo, campos in CAMPOS_ARCHIVO.items():
        for campo in campos:
            field = modelo._meta.get_field(campo)
            carpetas.add(field.upload_to)
            storage = field.storage
    return sorted(carpetas), storage


def archivos_en_uso():
    en_uso = set()
    for modelo, campos in CAMPOS_ARCHIVO.items():
        for fila in modelo._default_manager.values_list(*campos).iterator(chunk_size=2000):
            en_uso.update(n for n in fila if n)
    return en_uso


def listar(storage, carpeta):
    """(nombre, fecha de modificación UTC) de cada archivo bajo `carpeta`."""
    if hasattr(storage, 'bucket'):  # S3 / R2
        for objeto in storage.bucket.objects.filter(Prefix=carpeta):
            yield objeto.key, objeto.last_modified
    else:
        raiz = os.path.join(settings.MEDIA_ROOT, carpeta)
        for directorio, _, ficheros in os.walk(raiz):
            for fichero in ficheros:
                ruta = os.path.join(directorio, fichero)
                nombre = os.path.relpath(ruta, settings.MEDIA_ROOT).replace(os.sep, '/')
                yield nombre, datetime.fromtimestamp(os.path.getmtime(ruta), tz.utc)


class Command(BaseCommand):
    help = 'Borra del almacenamiento las fotos que ya no usa nadie (por defecto solo las lista).'

    def add_arguments(self, parser):
        parser.add_argument('--borrar', action='store_true', help='Borrar de verdad (sin esto solo se listan).')
        parser.add_argument('--forzar', action='store_true', help='Borrar aunque sean más de la mitad (ver abajo).')

    def handle(self, *args, **opciones):
        carpetas, storage = carpetas_y_storage()
        en_uso = archivos_en_uso()
        limite = datetime.now(tz.utc) - MARGEN

        huerfanos, revisados = [], 0
        for carpeta in carpetas:
            for nombre, modificado in listar(storage, carpeta):
                revisados += 1
                if nombre not in en_uso and modificado < limite:
                    huerfanos.append(nombre)

        self.stdout.write(f'Almacenamiento: {type(storage).__name__}')
        self.stdout.write(f'Archivos revisados: {revisados} · en uso en la BD: {len(en_uso)} · huérfanos: {len(huerfanos)}')
        for nombre in huerfanos[:20]:
            self.stdout.write(f'  {nombre}')
        if len(huerfanos) > 20:
            self.stdout.write(f'  … y {len(huerfanos) - 20} más')

        if not huerfanos:
            self.stdout.write(self.style.SUCCESS('No hay nada que limpiar.'))
        elif opciones['borrar'] and len(huerfanos) > revisados / 2 and not opciones['forzar']:
            # Señal típica de estar usando la base de datos equivocada (p. ej. la local con el R2 real):
            # casi todo parecería huérfano. Mejor parar.
            self.stdout.write(self.style.ERROR(
                'Más de la mitad de los archivos parecen huérfanos: ¿es la base de datos correcta? '
                'No se borró nada. Si estás seguro, añade --forzar.'
            ))
        elif opciones['borrar']:
            for i in range(0, len(huerfanos), 200):
                borrar_archivos(storage, huerfanos[i:i + 200])
            self.stdout.write(self.style.SUCCESS(f'Borrados {len(huerfanos)} archivos.'))
        else:
            self.stdout.write(self.style.WARNING('Solo se listaron. Para borrarlos: --borrar'))
