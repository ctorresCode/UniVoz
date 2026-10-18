"""
«En línea» y «Activo hace…» en el chat.

Mientras alguien tiene UniVoz abierto, su página avisa «sigo aquí» cada 30 s por el websocket
privado (foro/consumidores.py) y aquí se guarda la hora en la caché (Redis en producción). Está en
línea si avisó hace menos de EN_LINEA_SEGUNDOS; si no, se muestra cuándo estuvo por última vez.

Solo lo ven sus amigos del chat (quienes se siguen mutuamente). Quien desactiva «Mostrar cuándo
estoy en línea» deja de aparecer y, como en Instagram, tampoco ve el de los demás.
"""
import time

from django.core.cache import cache

EN_LINEA_SEGUNDOS = 70          # dos latidos (cada 30 s) y un poco de margen
GUARDAR_SEGUNDOS = 7 * 24 * 3600


def _clave(usuario_id):
    return f'presencia:{usuario_id}'


def marcar(usuario_id):
    cache.set(_clave(usuario_id), int(time.time()), GUARDAR_SEGUNDOS)


async def amarcar(usuario_id):
    await cache.aset(_clave(usuario_id), int(time.time()), GUARDAR_SEGUNDOS)


def texto(ultima, ahora=None):
    """(en_linea, texto) a partir de la hora del último aviso."""
    if not ultima:
        return False, ''
    segundos = (ahora or time.time()) - ultima
    if segundos < EN_LINEA_SEGUNDOS:
        return True, 'En línea'
    minutos = int(segundos // 60)
    if minutos < 60:
        return False, f'Activo hace {max(minutos, 1)} min'
    horas = minutos // 60
    if horas < 24:
        return False, f'Activo hace {horas} h'
    dias = horas // 24
    return False, 'Activo ayer' if dias == 1 else f'Activo hace {dias} días'


def puede_ver(quien_mira):
    return getattr(quien_mira, 'mostrar_en_linea', True)


def de(quien_mira, usuario):
    """{'en_linea', 'texto'} de `usuario` para `quien_mira` (vacío si alguno lo tiene desactivado)."""
    if not (puede_ver(quien_mira) and getattr(usuario, 'mostrar_en_linea', True)):
        return {'en_linea': False, 'texto': ''}
    en_linea, txt = texto(cache.get(_clave(usuario.pk)))
    return {'en_linea': en_linea, 'texto': txt}


def anotar_lista(quien_mira, usuarios):
    """Pone .en_linea a cada usuario de la lista (una sola lectura de la caché)."""
    usuarios = list(usuarios)
    ver = puede_ver(quien_mira)
    horas = cache.get_many([_clave(u.pk) for u in usuarios]) if ver else {}
    ahora = time.time()
    for u in usuarios:
        u.en_linea = ver and getattr(u, 'mostrar_en_linea', True) and texto(horas.get(_clave(u.pk)), ahora)[0]
    return usuarios
