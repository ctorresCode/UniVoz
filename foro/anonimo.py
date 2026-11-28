"""
Publicar como “🎭 Anónimo de <tu universidad>” (el interruptor de la caja de publicar del tablón).

Para que el anonimato no se use para hacer daño:
  * Solo cuentas con al menos ANTIGUEDAD de antigüedad (no basta con crear una cuenta para atacar).
  * Como mucho POR_DIA publicaciones anónimas al día por persona.
  * No se puede mencionar a nadie (@usuario): un “Anónimo te mencionó” sería un arma de acoso.
  * Es anónimo para los estudiantes, NO para el equipo: en Moderación se ve quién lo publicó, y
    las reglas y los reportes funcionan igual (se oculta, se suspende la cuenta...).
"""
from datetime import timedelta

from django.utils import timezone
from django_ratelimit.core import is_ratelimited

ANTIGUEDAD = timedelta(days=1)
POR_DIA = 5


def error_anonimo(request, contenido):
    """None si puede publicar `contenido` como anónimo; si no, el motivo para mostrarle."""
    from foro.menciones import extraer, nombres_reales
    if request.user.date_joined > timezone.now() - ANTIGUEDAD:
        return 'Podrás publicar como anónimo cuando tu cuenta tenga al menos un día.'
    if nombres_reales(extraer(contenido)):
        return 'Las publicaciones anónimas no pueden mencionar a nadie. Quita el @usuario o publícalo con tu nombre.'
    if is_ratelimited(request, group='hilos_anonimos', key='user', rate=f'{POR_DIA}/d', method='POST', increment=True):
        return f'Ya publicaste {POR_DIA} veces como anónimo hoy. Mañana podrás de nuevo.'
    return None
