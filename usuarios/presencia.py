"""
“En línea” y “Activo hace...” en el chat.

Mientras alguien tiene UniVoz abierto y a la vista, su página avisa “sigo aquí” cada 20 s por el
websocket privado (foro/consumidores.py; sin websocket, sus consultas a /estado/ cuentan igual) y
aquí se guarda la hora en la caché (Redis en producción). Está en línea si avisó hace menos de
EN_LINEA_SEGUNDOS; si no, se muestra cuándo estuvo por última vez. Al volver a estar en línea se
avisa al momento a sus amigos (websocket); el resto lo recogen las páginas cada 15 s.

Solo lo ven sus amigos del chat (quienes se siguen mutuamente). Quien desactiva “Mostrar cuándo
estoy en línea” deja de aparecer y, como en Instagram, tampoco ve el de los demás.
"""
import time

from django.core.cache import cache

EN_LINEA_SEGUNDOS = 45          # dos latidos (cada 20 s) y un poco de margen
GUARDAR_SEGUNDOS = 7 * 24 * 3600


def _clave(usuario_id):
    return f'presencia:{usuario_id}'


def marcar(usuario_id):
    """Anota “sigo aquí”. Devuelve True si acaba de volver a estar en línea."""
    anterior = cache.get(_clave(usuario_id))
    cache.set(_clave(usuario_id), int(time.time()), GUARDAR_SEGUNDOS)
    return not texto(anterior)[0]


def ids_amigos(usuario_id):
    """Quienes se siguen mutuamente con esta persona (los únicos que ven su “en línea”)."""
    from usuarios.models import UsuarioForo
    Seguimiento = UsuarioForo.seguidos.through
    sigo = Seguimiento.objects.filter(from_usuarioforo_id=usuario_id).values('to_usuarioforo_id')
    return list(Seguimiento.objects.filter(to_usuarioforo_id=usuario_id, from_usuarioforo_id__in=sigo)
                .values_list('from_usuarioforo_id', flat=True)[:500])


def avisar_que_volvio(usuario):
    """Sus amigos con UniVoz abierto lo ven “En línea” al momento (websocket privado)."""
    if not getattr(usuario, 'mostrar_en_linea', True):
        return
    try:
        from asgiref.sync import async_to_sync
        from channels.layers import get_channel_layer
        from foro.notificaciones import grupo_usuario
        capa = get_channel_layer()
        for amigo_id in ids_amigos(usuario.pk):
            async_to_sync(capa.group_send)(grupo_usuario(amigo_id), {'type': 'privado.presencia', 'de': usuario.username})
    except Exception:
        import logging
        logging.getLogger(__name__).warning('No se pudo avisar que volvió a estar en línea', exc_info=True)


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


async def aultima(usuario_id):
    return await cache.aget(_clave(usuario_id))


def de_amigos(quien_mira, amigos):
    """{usuario: {'en_linea', 'texto'}} de una lista de amigos (una sola lectura de la caché)."""
    if not puede_ver(quien_mira):
        return {}
    amigos = [a for a in amigos if getattr(a, 'mostrar_en_linea', True)]
    horas = cache.get_many([_clave(a.pk) for a in amigos])
    ahora = time.time()
    resultado = {}
    for a in amigos:
        en_linea, txt = texto(horas.get(_clave(a.pk)), ahora)
        resultado[a.username] = {'en_linea': en_linea, 'texto': txt}
    return resultado


def anotar_lista(quien_mira, usuarios):
    """Pone .en_linea a cada usuario de la lista (una sola lectura de la caché)."""
    usuarios = list(usuarios)
    ver = puede_ver(quien_mira)
    horas = cache.get_many([_clave(u.pk) for u in usuarios]) if ver else {}
    ahora = time.time()
    for u in usuarios:
        u.en_linea = ver and getattr(u, 'mostrar_en_linea', True) and texto(horas.get(_clave(u.pk)), ahora)[0]
    return usuarios
