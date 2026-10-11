from django.apps import AppConfig


class ForoConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'foro'

    def ready(self):
        import foro.archivos  # noqa: F401 (borra de R2 las fotos que dejan de usarse)
        import foro.signals  # noqa: F401
