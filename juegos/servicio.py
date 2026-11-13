"""
Lógica de los juegos entre amigos. El servidor manda: decide qué jugadas valen, quién gana y cuánto
tiempo queda. Las pantallas solo muestran lo que dice aquí (no se puede hacer trampa desde el navegador).

  * Solo juegan quienes se siguen mutuamente, sin bloqueos y con la cuenta activa.
  * Un reto vence a los VENCE_RETO si nadie lo acepta.
  * Cada turno dura SEGUNDOS_TURNO. Si se acaba, el servidor juega una casilla al azar por ti; si te pasa
    FALTAS_PARA_PERDER veces seguidas, pierdes por abandono. Esto se resuelve «al mirar» (resolver_tiempo):
    cualquiera que consulte la partida pone el reloj al día, aunque el otro haya cerrado UniVoz.
  * Cada cambio sube `version` y avisa a los dos por su websocket privado ({'t': 'juego', 'id', 'v'}):
    la pantalla pide el estado nuevo. Sin websocket, la pantalla consulta cada pocos segundos.
"""
import logging
import random
from datetime import timedelta

from django.core.cache import cache
from django.db import transaction
from django.db import models
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from juegos import gato
from juegos.models import Partida

logger = logging.getLogger(__name__)

SEGUNDOS_TURNO = 20
FALTAS_PARA_PERDER = 3
VENCE_RETO = timedelta(minutes=10)
MARGEN = timedelta(milliseconds=300)  # la red tarda: no robarle el turno a quien jugó en el último instante
STICKERS = ('ta_facil', 'wao', 'jaja', 'fuego', 'en_serio', 'dale', 'suerte', 'gg')
ESPERA_STICKER = 1.2  # segundos entre stickers de la misma persona


class NoSePuede(Exception):
    """La acción no está permitida; el mensaje se le puede mostrar al usuario."""


# ───────── Amistad ─────────

def son_amigos(a, b):
    """Se siguen mutuamente, sin bloqueos y con las dos cuentas activas."""
    from usuarios.bloqueos import hay_bloqueo
    from usuarios.models import UsuarioForo
    if a.pk == b.pk or not (a.is_active and b.is_active):
        return False
    Seguimiento = UsuarioForo.seguidos.through
    mutuo = Seguimiento.objects.filter(from_usuarioforo_id=a.pk, to_usuarioforo_id=b.pk).exists() \
        and Seguimiento.objects.filter(from_usuarioforo_id=b.pk, to_usuarioforo_id=a.pk).exists()
    return mutuo and not hay_bloqueo(a, b)


def amigos_de(usuario):
    """Sus amigos para jugar (se siguen mutuamente, activos y sin bloqueos), por nombre."""
    from usuarios.bloqueos import ids_bloqueo
    from usuarios.models import UsuarioForo
    Seguimiento = UsuarioForo.seguidos.through
    sigo = Seguimiento.objects.filter(from_usuarioforo_id=usuario.pk).values('to_usuarioforo_id')
    me_siguen = Seguimiento.objects.filter(to_usuarioforo_id=usuario.pk).values('from_usuarioforo_id')
    return (UsuarioForo.objects.filter(pk__in=sigo, is_active=True).filter(pk__in=me_siguen)
            .exclude(pk__in=ids_bloqueo(usuario)).order_by('username'))


# ───────── Avisos ─────────

def _avisar(partida):
    """Las pantallas de los dos piden el estado nuevo (cuando se confirme la transacción)."""
    datos = {'t': 'juego', 'id': partida.pk, 'v': partida.version}
    ids = (partida.jugador_x_id, partida.jugador_o_id)

    def enviar():
        _olvidar_pendientes(*ids)
        try:
            from asgiref.sync import async_to_sync
            from channels.layers import get_channel_layer
            from foro.notificaciones import grupo_usuario
            capa = get_channel_layer()
            for uid in ids:
                async_to_sync(capa.group_send)(grupo_usuario(uid), {'type': 'privado.juego', 'datos': datos})
        except Exception:
            logger.warning('No se pudo avisar de la partida %s por el websocket', partida.pk, exc_info=True)
    transaction.on_commit(enviar)


def _cambio_en_menu(*usuarios):
    """El puntito rojo de Juegos (lo cuenta /estado/) se pone al día."""
    from foro.notificaciones import avisar_en_vivo, grupo_usuario
    avisar_en_vivo(*(grupo_usuario(u.pk) for u in usuarios))


def _a_la_campanita(partida):
    """El reto queda en la campanita del retado (sin otro push: el reto ya manda el suyo)."""
    from foro.models import Notificacion
    notif = Notificacion.objects.create(destinatario=partida.retado, tipo=Notificacion.TIPO_RETO, partida=partida)
    notif.actores.add(partida.retador)


def _push_reto(partida, revancha=False):
    from foro.push import avisar
    quien = partida.retador.username
    titulo = f'🔁 {quien} quiere la revancha' if revancha else f'🎮 ¡{quien} te retó!'
    cuerpo = 'Otra partida de 0 mata 0. ¿Te atreves? 😏' if revancha else 'Te retó a una partida de 0 mata 0. ¿Aceptas? 😏'
    url = reverse('juegos_partida', args=[partida.pk])
    transaction.on_commit(lambda: avisar(partida.retado, titulo, cuerpo, url, clave_antispam=f'reto:{partida.pk}', etiqueta=f'juego-{partida.pk}'))


def _guardar(partida):
    partida.version += 1
    partida.save()
    _avisar(partida)
    if partida.revancha_de_id and partida.estado != Partida.TERMINADA:
        # La pantalla de la partida anterior muestra cómo va la revancha (y te lleva a ella al aceptarla)
        anterior = Partida.objects.filter(pk=partida.revancha_de_id)
        anterior.update(version=models.F('version') + 1)
        a = anterior.only('pk', 'version', 'jugador_x_id', 'jugador_o_id').first()
        if a:
            _avisar(a)


# ───────── Retos ─────────

def activa_entre(a, b):
    """La partida en curso o el reto pendiente entre los dos (como mucho hay una)."""
    return (Partida.objects.filter(estado__in=Partida.ACTIVAS)
            .filter(Q(retador=a, retado=b) | Q(retador=b, retado=a)).first())


@transaction.atomic
def retar(de, para, revancha_de=None):
    """Crea el reto (o devuelve la partida que ya tienen). Si `para` ya te había retado, lo acepta."""
    if not son_amigos(de, para):
        raise NoSePuede('Solo puedes retar a amigos que te siguen y a quienes sigues.')
    # Uno a la vez por pareja: el candado en el retador evita dos retos cruzados al mismo tiempo
    from django.contrib.auth import get_user_model
    list(get_user_model().objects.select_for_update().filter(pk__in=sorted([de.pk, para.pk])).values_list('pk', flat=True))
    existente = activa_entre(de, para)
    if existente:
        existente = resolver_tiempo(existente.pk)
        if existente.estado in Partida.ACTIVAS:
            if existente.estado == Partida.RETO and existente.retado_id == de.pk:
                return aceptar(existente.pk, de)
            return existente
    x, o = de, para
    if revancha_de is not None:  # en la revancha empieza quien iba segundo
        x, o = revancha_de.jugador_o, revancha_de.jugador_x
    partida = Partida.objects.create(retador=de, retado=para, jugador_x=x, jugador_o=o,
                                     revancha_de=revancha_de, reto_vence=timezone.now() + VENCE_RETO, version=1)
    _push_reto(partida, revancha=revancha_de is not None)
    _a_la_campanita(partida)
    _avisar(partida)
    _cambio_en_menu(para)
    return partida


def _bloquear(partida_id):
    return Partida.objects.select_for_update().select_related('jugador_x', 'jugador_o', 'retador', 'retado').get(pk=partida_id)


@transaction.atomic
def aceptar(partida_id, usuario):
    p = _bloquear(partida_id)
    _poner_al_dia(p)
    if p.estado != Partida.RETO or p.retado_id != usuario.pk:
        raise NoSePuede('Este reto ya no está disponible.')
    if not son_amigos(p.retador, p.retado):
        raise NoSePuede('Ya no pueden jugar juntos.')
    p.notificacion_set.filter(destinatario=usuario).update(leido=True)
    p.estado = Partida.JUGANDO
    p.turno = 'x'
    p.turno_vence = timezone.now() + timedelta(seconds=SEGUNDOS_TURNO)
    _guardar(p)
    _cambio_en_menu(p.retador, p.retado)
    return p


@transaction.atomic
def rechazar(partida_id, usuario):
    p = _bloquear(partida_id)
    if p.estado == Partida.RETO and usuario.pk in (p.retado_id, p.retador_id):
        p.estado = Partida.RECHAZADA if usuario.pk == p.retado_id else Partida.CANCELADA
        p.notificacion_set.update(leido=True)
        _guardar(p)
        _cambio_en_menu(p.retador, p.retado)
    return p


# ───────── Jugar ─────────

def _terminar(p, ganador, resultado, linea=None):
    p.estado = Partida.TERMINADA
    p.ganador = ganador or ''
    p.ganador_usuario = p.jugador(ganador) if ganador else None
    p.resultado = resultado
    p.linea = ','.join(map(str, linea)) if linea else ''
    p.turno_vence = None
    p.terminada = timezone.now()


def _aplicar(p, casilla, marca):
    """Pone la marca y decide si terminó; si no, pasa el turno (con el reloj desde `desde`)."""
    p.tablero = gato.poner(p.tablero, casilla, marca)
    hay = gato.linea_ganadora(p.tablero)
    if hay:
        _terminar(p, hay[0], Partida.POR_LINEA, hay[1])
    elif gato.lleno(p.tablero):
        _terminar(p, None, Partida.POR_EMPATE)
    else:
        p.turno = gato.otra(marca)


def _poner_al_dia(p, ahora=None):
    """Retos vencidos y turnos que se pasaron de tiempo (el servidor juega por ti). Sin guardar. True si cambió."""
    ahora = ahora or timezone.now()
    cambio = False
    if p.estado == Partida.RETO and p.reto_vence and ahora >= p.reto_vence:
        p.estado = Partida.VENCIDA
        return True
    while p.estado == Partida.JUGANDO and p.turno_vence and ahora >= p.turno_vence + MARGEN:
        cambio = True
        marca = p.turno
        campo = f'faltas_{marca}'
        setattr(p, campo, getattr(p, campo) + 1)
        if getattr(p, campo) >= FALTAS_PARA_PERDER:
            if not (p.jugadas_x or p.jugadas_o):
                # Aceptaron y se fueron los dos: nadie gana ni pierde
                _terminar(p, None, Partida.SIN_RESULTADO)
                p.cuenta = False
            else:
                _terminar(p, gato.otra(marca), Partida.POR_ABANDONO)
            break
        vencio = p.turno_vence
        _aplicar(p, random.choice(gato.libres(p.tablero)), marca)
        if p.estado == Partida.JUGANDO:
            # El turno del otro empieza cuando se acabó este (aunque nadie estuviera mirando)
            p.turno_vence = vencio + timedelta(seconds=SEGUNDOS_TURNO)
    return cambio


@transaction.atomic
def resolver_tiempo(partida_id):
    """Pone la partida al día (al consultarla) y la devuelve."""
    p = _bloquear(partida_id)
    if _poner_al_dia(p):
        _guardar(p)
        _cambio_en_menu(p.jugador_x, p.jugador_o)
    return p


@transaction.atomic
def jugar(partida_id, usuario, casilla):
    p = _bloquear(partida_id)
    if _poner_al_dia(p):
        _guardar(p)  # se le acabó el tiempo justo antes: su jugada ya no vale
    marca = p.marca_de(usuario)
    if p.estado != Partida.JUGANDO:
        raise NoSePuede('La partida ya terminó.')
    if marca is None or p.turno != marca:
        raise NoSePuede('No es tu turno.')
    try:
        _aplicar(p, casilla, marca)
    except ValueError:
        raise NoSePuede('Esa casilla no está libre.')
    setattr(p, f'faltas_{marca}', 0)
    setattr(p, f'jugadas_{marca}', getattr(p, f'jugadas_{marca}') + 1)
    if p.estado == Partida.JUGANDO:
        p.turno_vence = timezone.now() + timedelta(seconds=SEGUNDOS_TURNO)
    _guardar(p)
    if p.estado != Partida.JUGANDO:
        _cambio_en_menu(p.jugador_x, p.jugador_o)
    return p


@transaction.atomic
def rendirse(partida_id, usuario):
    p = _bloquear(partida_id)
    _poner_al_dia(p)
    marca = p.marca_de(usuario)
    if p.estado != Partida.JUGANDO or marca is None:
        raise NoSePuede('La partida ya terminó.')
    _terminar(p, gato.otra(marca), Partida.POR_RENDICION)
    p.cuenta = bool(p.jugadas_x and p.jugadas_o)  # rendirse al instante no infla las victorias de nadie
    _guardar(p)
    _cambio_en_menu(p.jugador_x, p.jugador_o)
    return p


@transaction.atomic
def mandar_sticker(partida_id, usuario, clave):
    if clave not in STICKERS:
        raise NoSePuede('Ese sticker no existe.')
    if not cache.add(f'juego-sticker:{usuario.pk}', 1, ESPERA_STICKER):
        raise NoSePuede('Espera un momento.')
    p = _bloquear(partida_id)
    marca = p.marca_de(usuario)
    if marca is None or p.estado not in (Partida.JUGANDO, Partida.TERMINADA):
        raise NoSePuede('No puedes mandar stickers aquí.')
    setattr(p, f'sticker_{marca}', clave)
    setattr(p, f'sticker_{marca}_n', getattr(p, f'sticker_{marca}_n') + 1)
    _guardar(p)
    return p


def revancha(partida_id, usuario):
    """Pide la revancha. Si el otro ya la había pedido, se acepta y empieza al momento."""
    p = Partida.objects.select_related('jugador_x', 'jugador_o').get(pk=partida_id)
    if p.estado != Partida.TERMINADA or not p.es_de(usuario):
        raise NoSePuede('Primero tiene que terminar la partida.')
    pendiente = p.revanchas.filter(estado__in=Partida.ACTIVAS).first()
    if pendiente:
        if pendiente.estado == Partida.RETO and pendiente.retado_id == usuario.pk:
            return aceptar(pendiente.pk, usuario)
        return pendiente
    nueva = retar(usuario, p.otro(usuario), revancha_de=p)
    p.version += 1  # la pantalla de la partida vieja muestra «X quiere la revancha»
    p.save(update_fields=['version'])
    _avisar(p)
    return nueva


# ───────── Lo que ve cada uno ─────────

def marcador(a, b):
    """(victorias de a, victorias de b, empates) en todas sus partidas terminadas."""
    terminadas = Partida.objects.filter(estado=Partida.TERMINADA, cuenta=True).filter(
        Q(jugador_x=a, jugador_o=b) | Q(jugador_x=b, jugador_o=a))
    datos = list(terminadas.values_list('ganador_usuario_id', flat=True))
    return datos.count(a.pk), datos.count(b.pk), datos.count(None)


def racha(usuario):
    """Victorias seguidas de `usuario` (sus últimas partidas terminadas, contra quien sea)."""
    seguidas = 0
    for ganador_id in (Partida.objects.filter(estado=Partida.TERMINADA, cuenta=True).filter(Q(jugador_x=usuario) | Q(jugador_o=usuario))
                       .order_by('-terminada').values_list('ganador_usuario_id', flat=True)[:50]):
        if ganador_id != usuario.pk:
            break
        seguidas += 1
    return seguidas


def numeros(usuario):
    """Ganadas, perdidas y empates de `usuario`."""
    datos = list(Partida.objects.filter(estado=Partida.TERMINADA, cuenta=True).filter(Q(jugador_x=usuario) | Q(jugador_o=usuario))
                 .values_list('ganador_usuario_id', flat=True))
    ganadas, empates = datos.count(usuario.pk), datos.count(None)
    return {'ganadas': ganadas, 'perdidas': len(datos) - ganadas - empates, 'empates': empates}


def _clave_pendientes(usuario_id):
    return f'juegos-pendientes:{usuario_id}'


def _olvidar_pendientes(*ids):
    cache.delete_many([_clave_pendientes(i) for i in ids])


def pendientes(usuario):
    """Para el puntito rojo de Juegos: retos que te esperan + partidas en las que te toca.
    Lo pide /estado/ a cada rato: se guarda en la caché y se recalcula cuando cambia alguna de sus partidas."""
    clave = _clave_pendientes(usuario.pk)
    total = cache.get(clave)
    if total is None:
        ahora = timezone.now()
        total = Partida.objects.filter(
            Q(estado=Partida.RETO, retado=usuario, reto_vence__gt=ahora)
            | Q(estado=Partida.JUGANDO, jugador_x=usuario, turno='x')
            | Q(estado=Partida.JUGANDO, jugador_o=usuario, turno='o')
        ).count()
        cache.set(clave, total, 60)  # como mucho un minuto de atraso si un reto vence sin que nadie mire
    return total


def reto_para_cartel(usuario):
    """El reto más reciente que espera a `usuario` (para el cartel al instante en cualquier página), o None."""
    p = (Partida.objects.filter(estado=Partida.RETO, retado=usuario, reto_vence__gt=timezone.now())
         .select_related('retador').order_by('-creada').first())
    if p is None:
        return None
    r = p.retador
    return {'id': p.pk, 'de': r.username, 'avatar': r.avatar.url if getattr(r, 'avatar', None) else '',
            'revancha': bool(p.revancha_de_id), 'url': reverse('juegos_partida', args=[p.pk]),
            'quedan_s': max(0, int((p.reto_vence - timezone.now()).total_seconds()))}


def _persona(u, quien_mira):
    from usuarios import presencia
    return {'nombre': u.username, 'avatar': u.avatar.url if getattr(u, 'avatar', None) else '',
            'en_linea': presencia.de(quien_mira, u)['en_linea'], 'perfil': reverse('perfil_usuario', args=[u.username])}


def estado_para(p, usuario):
    """Todo lo que la pantalla de `usuario` necesita para pintar la partida."""
    yo, otro = (p.jugador_x, p.jugador_o) if usuario.pk == p.jugador_x_id else (p.jugador_o, p.jugador_x)
    mia = p.marca_de(usuario)
    ahora = timezone.now()
    gane, gano, empates = marcador(yo, otro)
    datos = {
        'id': p.pk, 'version': p.version, 'estado': p.estado,
        'tablero': list(p.tablero), 'turno': p.turno, 'mia': mia, 'te_toca': p.estado == Partida.JUGANDO and p.turno == mia,
        'quedan_ms': max(0, int((p.turno_vence - ahora).total_seconds() * 1000)) if p.turno_vence and p.estado == Partida.JUGANDO else 0,
        'seg_turno': SEGUNDOS_TURNO,
        'yo': _persona(yo, usuario), 'otro': _persona(otro, usuario),
        'soy_retador': p.retador_id == usuario.pk,
        'marcador': {'yo': gane, 'otro': gano, 'empates': empates},
        'resultado': p.resultado, 'linea': [int(i) for i in p.linea.split(',')] if p.linea else [],
        'gane': None if p.estado != Partida.TERMINADA else ('empate' if not p.ganador else p.ganador == mia),
        'stickers': {'yo': {'k': getattr(p, f'sticker_{mia}'), 'n': getattr(p, f'sticker_{mia}_n')},
                     'otro': {'k': getattr(p, f'sticker_{gato.otra(mia)}'), 'n': getattr(p, f'sticker_{gato.otra(mia)}_n')}},
        'faltas': getattr(p, f'faltas_{mia}'),
        'cuenta': p.cuenta,
        'revancha': None, 'racha': 0,
    }
    if p.estado == Partida.TERMINADA:
        r = p.revanchas.order_by('-creada').first()
        if r:
            datos['revancha'] = {'id': r.pk, 'url': reverse('juegos_partida', args=[r.pk]), 'estado': r.estado,
                                 'la_pedi': r.retador_id == usuario.pk}
        if datos['gane'] is True and p.cuenta:
            datos['racha'] = racha(usuario)
    return datos
