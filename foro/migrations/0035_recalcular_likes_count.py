"""Hilo.likes_count se creó en 0015 con valor 0 para todos, sin contar los likes que ya existían: los hilos
anteriores quedaron por debajo de su número real y, al quitar un like, llegaban a -1. Se recalcula desde los likes."""
from django.db import migrations
from django.db.models import Count


def recalcular(apps, schema_editor):
    Hilo = apps.get_model('foro', 'Hilo')
    for hilo in Hilo.objects.annotate(reales=Count('likes')).only('id', 'likes_count'):
        if hilo.likes_count != hilo.reales:
            Hilo.objects.filter(pk=hilo.pk).update(likes_count=hilo.reales)


class Migration(migrations.Migration):

    dependencies = [
        ('foro', '0034_guerra_de_campus'),
    ]

    operations = [
        migrations.RunPython(recalcular, migrations.RunPython.noop),
    ]
