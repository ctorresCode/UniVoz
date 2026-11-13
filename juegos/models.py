"""
Juegos entre amigos (quienes se siguen mutuamente). Ver juegos/servicio.py.

Una Partida nace como reto (estado RETO). Si el retado acepta pasa a JUGANDO; si no, queda
RECHAZADA, CANCELADA (la retiró quien retó) o VENCIDA (nadie contestó a tiempo). Al acabar,
TERMINADA con su ganador. La revancha es una partida nueva que apunta a la anterior.
"""
from django.conf import settings
from django.db import models

from juegos import gato


class Partida(models.Model):
    GATO = 'gato'  # 0 mata 0
    JUEGOS = [(GATO, '0 mata 0')]

    RETO, JUGANDO, TERMINADA, RECHAZADA, CANCELADA, VENCIDA = 'reto', 'jugando', 'terminada', 'rechazada', 'cancelada', 'vencida'
    ESTADOS = [(RETO, 'Reto pendiente'), (JUGANDO, 'Jugando'), (TERMINADA, 'Terminada'),
               (RECHAZADA, 'Rechazada'), (CANCELADA, 'Cancelada'), (VENCIDA, 'Vencida')]
    ACTIVAS = (RETO, JUGANDO)

    POR_LINEA, POR_EMPATE, POR_RENDICION, POR_ABANDONO, SIN_RESULTADO = 'linea', 'empate', 'rendicion', 'abandono', 'nadie'
    RESULTADOS = [(POR_LINEA, 'Tres en raya'), (POR_EMPATE, 'Empate'), (POR_RENDICION, 'Se rindió'), (POR_ABANDONO, 'Abandonó'),
                  (SIN_RESULTADO, 'Nadie jugó')]

    juego = models.CharField(max_length=20, choices=JUEGOS, default=GATO)
    retador = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='retos_enviados')
    retado = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='retos_recibidos')
    jugador_x = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')  # empieza
    jugador_o = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    estado = models.CharField(max_length=10, choices=ESTADOS, default=RETO, db_index=True)

    tablero = models.CharField(max_length=9, default=gato.VACIO)
    turno = models.CharField(max_length=1, default='x')
    turno_vence = models.DateTimeField(null=True, blank=True)  # el servidor juega por ti si se pasa
    faltas_x = models.PositiveSmallIntegerField(default=0)     # turnos seguidos que se le acabó el tiempo
    faltas_o = models.PositiveSmallIntegerField(default=0)
    jugadas_x = models.PositiveSmallIntegerField(default=0)    # jugadas hechas por la persona (no por el reloj)
    jugadas_o = models.PositiveSmallIntegerField(default=0)
    # ¿Suma al marcador, a «Tus números» y a la racha? No si nadie jugó o si se rindió antes de que jugaran los dos
    cuenta = models.BooleanField(default=True)

    ganador = models.CharField(max_length=1, blank=True)  # 'x', 'o' o '' (empate / sin terminar)
    ganador_usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    resultado = models.CharField(max_length=10, choices=RESULTADOS, blank=True)
    linea = models.CharField(max_length=8, blank=True)  # '0,4,8'

    # Último sticker de cada uno: la otra pantalla lo muestra cuando sube el contador
    sticker_x = models.CharField(max_length=20, blank=True)
    sticker_x_n = models.PositiveIntegerField(default=0)
    sticker_o = models.CharField(max_length=20, blank=True)
    sticker_o_n = models.PositiveIntegerField(default=0)

    revancha_de = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True, related_name='revanchas')
    version = models.PositiveIntegerField(default=0)  # sube con cada cambio: las pantallas saben si refrescar
    reto_vence = models.DateTimeField(null=True, blank=True)
    creada = models.DateTimeField(auto_now_add=True)
    actualizada = models.DateTimeField(auto_now=True)
    terminada = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-creada']
        indexes = [
            models.Index(fields=['retado', 'estado']),
            models.Index(fields=['retador', 'estado']),
            models.Index(fields=['jugador_x', 'estado']),
            models.Index(fields=['jugador_o', 'estado']),
        ]

    def __str__(self):
        return f'{self.get_juego_display()} #{self.pk}: {self.jugador_x} vs {self.jugador_o} ({self.estado})'

    def marca_de(self, usuario):
        if usuario.pk == self.jugador_x_id:
            return 'x'
        if usuario.pk == self.jugador_o_id:
            return 'o'
        return None

    def jugador(self, marca):
        return self.jugador_x if marca == 'x' else self.jugador_o

    def otro(self, usuario):
        return self.jugador_o if usuario.pk == self.jugador_x_id else self.jugador_x

    def es_de(self, usuario):
        return usuario.pk in (self.jugador_x_id, self.jugador_o_id)
