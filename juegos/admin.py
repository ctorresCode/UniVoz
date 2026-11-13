from django.contrib import admin

from juegos.models import Partida


@admin.register(Partida)
class PartidaAdmin(admin.ModelAdmin):
    list_display = ('id', 'juego', 'jugador_x', 'jugador_o', 'estado', 'resultado', 'creada')
    list_filter = ('juego', 'estado', 'resultado')
    search_fields = ('jugador_x__username', 'jugador_o__username')
    raw_id_fields = ('retador', 'retado', 'jugador_x', 'jugador_o', 'ganador_usuario', 'revancha_de')
    readonly_fields = [f.name for f in Partida._meta.fields]

    def has_add_permission(self, request):
        return False
