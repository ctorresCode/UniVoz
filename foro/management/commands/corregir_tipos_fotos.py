"""
Corrige el tipo (Content-Type) de las fotos ya subidas a R2.

Hasta oct-2026 las .webp se subían como application/octet-stream (Heroku no conocía la extensión):
en UniVoz se veían bien, pero al abrir una foto aparte el navegador la descargaba. Solo cambia la
etiqueta del archivo (copia sobre sí mismo con los metadatos nuevos); no toca ni borra ninguna foto.

    python manage.py corregir_tipos_fotos            # solo informa
    python manage.py corregir_tipos_fotos --aplicar  # corrige
"""
import mimetypes

from django.conf import settings
from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = 'Corrige el Content-Type de las fotos ya subidas a R2 (solo metadatos).'

    def add_arguments(self, parser):
        parser.add_argument('--aplicar', action='store_true', help='Corrige de verdad (sin esto, solo informa).')

    def handle(self, *args, aplicar=False, **opciones):
        from usuarios.almacen import almacen_privado
        almacenes = [('fotos públicas', default_storage)]
        if getattr(settings, 'R2_PRIVADO_BUCKET', ''):
            almacenes.append(('fotos del chat y stickers', almacen_privado))
        for nombre, almacen in almacenes:
            bucket = getattr(almacen, 'bucket', None)
            if bucket is None:
                self.stdout.write(f'{nombre}: no están en R2 (desarrollo), nada que hacer.')
                continue
            revisadas = mal = corregidas = 0
            for resumen in bucket.objects.all():
                tipo = mimetypes.guess_type(resumen.key)[0]
                if not tipo or not tipo.startswith('image/'):
                    continue
                revisadas += 1
                objeto = bucket.Object(resumen.key)
                if objeto.content_type == tipo:
                    continue
                mal += 1
                if aplicar:
                    extra = {'CacheControl': objeto.cache_control} if objeto.cache_control else {}
                    objeto.copy_from(CopySource={'Bucket': bucket.name, 'Key': resumen.key},
                                     MetadataDirective='REPLACE', ContentType=tipo, Metadata=objeto.metadata or {}, **extra)
                    corregidas += 1
            accion = f'corregidas {corregidas}' if aplicar else 'usa --aplicar para corregirlas'
            self.stdout.write(f'{nombre}: {revisadas} fotos, {mal} con el tipo equivocado ({accion}).')
