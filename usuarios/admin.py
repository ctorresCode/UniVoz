from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.models import Group
from usuarios.models import Mensaje, Universidad, UsuarioForo

# Los permisos van por rol (UsuarioForo.rol), no por grupos de Django.
admin.site.unregister(Group)


@admin.register(UsuarioForo)
class UsuarioForoAdmin(UserAdmin):
    """El rol (estudiante / staff / admin) lo decide aquí el admin; los permisos de Django no se usan."""
    list_display = ('username', 'rol', 'universidad', 'date_joined', 'is_active')
    list_filter = ('rol', 'is_active', 'universidad')
    actions = ['hacer_staff', 'hacer_estudiante', 'suspender', 'reactivar']
    fieldsets = (
        (None, {'fields': ('username', 'password')}),
        ('Perfil', {'fields': ('email', 'universidad', 'descripcion')}),
        ('Rol y acceso', {
            'fields': ('rol', 'is_active'),
            'description': 'Estudiante: usuario normal. Staff: además modera los reportes en /moderacion/. '
                           'Admin: además entra a este panel y decide los roles.',
        }),
        ('Fechas', {'fields': ('last_login', 'date_joined')}),
    )
    readonly_fields = ('last_login', 'date_joined')

    def get_readonly_fields(self, request, obj=None):
        # Que el admin no se quite el rol (ni se suspenda) a sí mismo por error y se quede fuera.
        if obj is not None and obj.pk == request.user.pk:
            return self.readonly_fields + ('rol', 'is_active')
        return self.readonly_fields

    def formfield_for_choice_field(self, db_field, request, **kwargs):
        # Admin solo hay uno (el dueño): desde el panel no se puede nombrar a nadie más.
        if db_field.name == 'rol':
            kwargs['choices'] = [(v, t) for v, t in UsuarioForo.ROLES if v != UsuarioForo.ROL_ADMIN]
        return super().formfield_for_choice_field(db_field, request, **kwargs)

    def _cambiar_rol(self, request, queryset, rol):
        cambiados = 0
        for usuario in queryset.exclude(pk=request.user.pk).exclude(rol=UsuarioForo.ROL_ADMIN):
            usuario.rol = rol
            usuario.save(update_fields=['rol'])
            cambiados += 1
        self.message_user(request, f'{cambiados} usuario(s) ahora son {dict(UsuarioForo.ROLES)[rol]}. '
                                   'Los admins no se cambian desde esta acción.', messages.SUCCESS)

    @admin.action(description='Hacer staff (moderador)')
    def hacer_staff(self, request, queryset):
        self._cambiar_rol(request, queryset, UsuarioForo.ROL_STAFF)

    @admin.action(description='Quitar staff (volver a estudiante)')
    def hacer_estudiante(self, request, queryset):
        self._cambiar_rol(request, queryset, UsuarioForo.ROL_ESTUDIANTE)

    @admin.action(description='Suspender (no podrá iniciar sesión y se oculta su contenido)')
    def suspender(self, request, queryset):
        from usuarios.suspension import suspender
        n = suspender(queryset)
        self.message_user(request, f'{n} cuenta(s) suspendida(s).', messages.WARNING)

    @admin.action(description='Reactivar (vuelve a verse lo que ocultó la suspensión)')
    def reactivar(self, request, queryset):
        from usuarios.suspension import reactivar
        n = reactivar(queryset)
        self.message_user(request, f'{n} cuenta(s) reactivada(s).')

@admin.register(Universidad)
class UniversidadAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'id')
    search_fields = ('nombre',)

@admin.register(Mensaje)
class MensajeAdmin(admin.ModelAdmin):
    list_display = ('remitente', 'destinatario', 'fecha_envio', 'leido')
    list_filter = ('leido', 'fecha_envio')
    search_fields = ('contenido',)
    raw_id_fields = ('remitente', 'destinatario', 'mensaje_respondido')
