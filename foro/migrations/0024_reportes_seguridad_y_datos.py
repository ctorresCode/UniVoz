"""
1. Cierra las tablas nuevas (reportes y bloqueos) a la API pública de Supabase, igual que hizo
   0021 con las demás: RLS activado y sin permisos para anon/authenticated.
2. Copia los reportes de hilos que ya existían (Hilo.reportes) al modelo Reporte, para que se
   vean en el panel de reportes del admin.
"""
from django.db import migrations

TABLAS_NUEVAS = ('foro_reporte', 'usuarios_usuarioforo_bloqueados')


def asegurar(apps, schema_editor):
    if schema_editor.connection.vendor != 'postgresql':
        return
    with schema_editor.connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM pg_roles WHERE rolname IN ('anon', 'authenticated')")
        if cursor.fetchone()[0] != 2:
            return
        for tabla in TABLAS_NUEVAS:
            cursor.execute(f"""
                REVOKE ALL ON public.{tabla} FROM anon, authenticated;
                ALTER TABLE public.{tabla} ENABLE ROW LEVEL SECURITY;
            """)


def copiar_reportes_de_hilos(apps, schema_editor):
    Hilo = apps.get_model('foro', 'Hilo')
    Reporte = apps.get_model('foro', 'Reporte')
    nuevos = []
    for hilo in Hilo.objects.filter(reportes__isnull=False).distinct():
        for usuario in hilo.reportes.all():
            nuevos.append(Reporte(
                tipo='hilo', motivo='otro', reportante=usuario, reportado_id=hilo.autor_id,
                hilo=hilo, contenido_copia=hilo.contenido,
                estado='pendiente' if hilo.activo else 'resuelto',
            ))
    Reporte.objects.bulk_create(nuevos, ignore_conflicts=True)


class Migration(migrations.Migration):

    dependencies = [
        ('foro', '0023_reportes'),
    ]

    operations = [
        migrations.RunPython(asegurar, migrations.RunPython.noop),
        migrations.RunPython(copiar_reportes_de_hilos, migrations.RunPython.noop),
    ]
