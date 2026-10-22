from django.contrib import admin, messages
from django.db.models import Count
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html
from django.utils.text import Truncator

from foro.vivo import actualizar_visibilidad
from foro.models import AvisoGlobal, Hilo, Notificacion, Reporte, Respuesta, RespuestaSugerencia, Sugerencia
from usuarios.models import UsuarioForo

@admin.register(Hilo)
class HiloAdmin(admin.ModelAdmin):
    list_display = ('titulo', 'autor', 'universidad', 'fecha_creacion', 'activo', 'total_reportes')
    list_filter = ('activo', 'universidad', 'fecha_creacion')
    search_fields = ('titulo', 'contenido')
    raw_id_fields = ('autor', 'universidad')
    exclude = ('likes', 'reportes')
    actions = ['reactivar_y_limpiar_reportes', 'ocultar']

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(_total_reportes=Count('reportes', distinct=True))

    @admin.display(description='Reportes', ordering='_total_reportes')
    def total_reportes(self, obj):
        return obj._total_reportes

    @admin.action(description='Reactivar y borrar sus reportes')
    def reactivar_y_limpiar_reportes(self, request, queryset):
        for hilo in queryset:
            hilo.reportes.clear()
        actualizar_visibilidad(queryset, True)

    @admin.action(description='Ocultar')
    def ocultar(self, request, queryset):
        actualizar_visibilidad(queryset, False)

@admin.register(Respuesta)
class RespuestaAdmin(admin.ModelAdmin):
    list_display = ('autor', 'resumen', 'hilo', 'fecha_creacion', 'activo')
    list_filter = ('activo', 'fecha_creacion')
    search_fields = ('contenido', 'autor__username')
    raw_id_fields = ('autor', 'hilo', 'respuesta_padre')
    exclude = ('likes',)
    actions = ['reactivar', 'ocultar']

    @admin.display(description='Comentario')
    def resumen(self, obj):
        return Truncator(obj.contenido).chars(80)

    @admin.action(description='Reactivar')
    def reactivar(self, request, queryset):
        actualizar_visibilidad(queryset, True)

    @admin.action(description='Ocultar')
    def ocultar(self, request, queryset):
        actualizar_visibilidad(queryset, False)


def _enlace_admin(obj, texto=None):
    if obj is None:
        return '—'
    url = reverse(f'admin:{obj._meta.app_label}_{obj._meta.model_name}_change', args=[obj.pk])
    return format_html('<a href="{}">{}</a>', url, texto or str(obj))


@admin.register(Reporte)
class ReporteAdmin(admin.ModelAdmin):
    """Todos los reportes (hilos, comentarios, mensajes y usuarios) en un solo sitio."""
    list_display = ('fecha', 'estado', 'tipo', 'motivo', 'usuario_reportado', 'veces_reportado', 'resumen', 'reportante', 'revisado_por')
    list_display_links = ('fecha',)
    list_filter = ('estado', 'tipo', 'motivo', 'fecha')
    search_fields = ('reportado__username', 'reportante__username', 'contenido_copia', 'detalle')
    readonly_fields = (
        'fecha', 'tipo', 'motivo', 'detalle', 'reportante', 'usuario_reportado', 'veces_reportado',
        'contenido', 'enlace_contenido', 'revisado_por', 'accion', 'revisado_en',
    )
    fields = readonly_fields[:-3] + ('estado', 'revisado_por', 'accion', 'revisado_en')
    list_select_related = ('reportado', 'reportante', 'revisado_por')
    actions = ['marcar_resuelto', 'descartar', 'ocultar_contenido', 'suspender_cuenta']
    list_per_page = 50

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(
            _veces=Count('reportado__reportes_recibidos', distinct=True)
        )

    def changelist_view(self, request, extra_context=None):
        # Por defecto, solo lo que falta por revisar.
        if request.method == 'GET' and not request.META.get('QUERY_STRING'):
            from django.shortcuts import redirect
            return redirect(f'{request.path}?estado__exact={Reporte.PENDIENTE}')
        return super().changelist_view(request, extra_context)

    def has_add_permission(self, request):
        return False

    @admin.display(description='Reportado')
    def usuario_reportado(self, obj):
        return _enlace_admin(obj.reportado)

    @admin.display(description='Reportes recibidos', ordering='_veces')
    def veces_reportado(self, obj):
        return getattr(obj, '_veces', None) or '—'

    @admin.display(description='Contenido')
    def resumen(self, obj):
        return Truncator(obj.contenido_copia).chars(70) or '—'

    @admin.display(description='Texto reportado (copia)')
    def contenido(self, obj):
        return obj.contenido_copia or '—'

    @admin.display(description='Ver original')
    def enlace_contenido(self, obj):
        if obj.hilo_id:
            return _enlace_admin(obj.hilo, 'Hilo en el admin')
        if obj.respuesta_id:
            return _enlace_admin(obj.respuesta, 'Comentario en el admin')
        if obj.mensaje_id:
            return _enlace_admin(obj.mensaje, 'Mensaje en el admin')
        if obj.tipo == Reporte.TIPO_USUARIO:
            return _enlace_admin(obj.reportado, 'Usuario en el admin')
        return 'El contenido ya fue borrado (queda la copia de arriba).'

    def _cerrar(self, request, queryset, estado, accion):
        from foro.notificaciones import avisar_cambio_en_moderacion
        avisar_cambio_en_moderacion()
        return queryset.update(estado=estado, accion=accion, revisado_por=request.user, revisado_en=timezone.now())

    @admin.action(description='Marcar como resuelto')
    def marcar_resuelto(self, request, queryset):
        self._cerrar(request, queryset, Reporte.RESUELTO, 'resolver')

    @admin.action(description='Descartar (no incumple las reglas)')
    def descartar(self, request, queryset):
        self._cerrar(request, queryset, Reporte.DESCARTADO, 'descartar')

    @admin.action(description='Ocultar el hilo o comentario reportado')
    def ocultar_contenido(self, request, queryset):
        actualizar_visibilidad(Hilo.objects.filter(pk__in=queryset.exclude(hilo=None).values('hilo')), False)
        actualizar_visibilidad(Respuesta.objects.filter(pk__in=queryset.exclude(respuesta=None).values('respuesta')), False)
        self._cerrar(request, queryset, Reporte.RESUELTO, 'ocultar')
        self.message_user(request, 'Contenido ocultado. Los mensajes privados no se ocultan: suspende la cuenta si hace falta.')

    @admin.action(description='Suspender la cuenta reportada y ocultar todo su contenido')
    def suspender_cuenta(self, request, queryset):
        ids = set(queryset.exclude(reportado=None).values_list('reportado_id', flat=True))
        ids -= set(UsuarioForo.objects.filter(pk__in=ids, is_superuser=True).values_list('pk', flat=True))
        UsuarioForo.objects.filter(pk__in=ids).update(is_active=False)
        actualizar_visibilidad(Hilo.objects.filter(autor_id__in=ids), False)
        actualizar_visibilidad(Respuesta.objects.filter(autor_id__in=ids), False)
        self._cerrar(request, Reporte.objects.filter(reportado_id__in=ids, estado=Reporte.PENDIENTE), Reporte.RESUELTO, 'suspender')
        self.message_user(request, f'{len(ids)} cuenta(s) suspendida(s). Ya no pueden iniciar sesión.', messages.WARNING)

@admin.register(Notificacion)
class NotificacionAdmin(admin.ModelAdmin):
    list_display = ('destinatario', 'tipo', 'leido', 'fecha_creacion')
    list_filter = ('tipo', 'leido', 'fecha_creacion')
    raw_id_fields = ('destinatario', 'hilo', 'respuesta', 'sugerencia', 'respuesta_sugerencia')


@admin.register(Sugerencia)
class SugerenciasAdmin(admin.ModelAdmin):
    list_display = ('usuario', 'contenido', 'created_at')
    list_filter = ('created_at',)
    search_fields = ('contenido',)

@admin.register(RespuestaSugerencia)
class RespuestaSugerenciaAdmin(admin.ModelAdmin):
    list_display = ('autor', 'sugerencia', 'respuesta_padre', 'fecha_creacion')
    list_filter = ('fecha_creacion',)
    search_fields = ('contenido',)

@admin.register(AvisoGlobal)
class AvisoGlobalAdmin(admin.ModelAdmin):
    list_display = ('titulo', 'tipo', 'activo', 'fecha_creacion', 'total_vistos')
    list_filter = ('tipo', 'activo', 'fecha_creacion')
    search_fields = ('titulo', 'mensaje')
    readonly_fields = ('fecha_creacion',)
    exclude = ('visto_por',)

    def total_vistos(self, obj):
        return obj.visto_por.count()
    total_vistos.short_description = 'Vistos por'    