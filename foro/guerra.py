"""
“Guerra de Campus”: ranking semanal de universidades en el tablón.

Cada estudiante suma puntos a SU universidad por lo que hace esa semana (lunes 00:00 a domingo
23:59, hora de RD):
  * publicar un hilo: 5 · comentar en el hilo de OTRA persona: 2 · dar like (a hilos o comentarios
    ajenos) o votar en una encuesta: 1
  * traer a un amigo con tu enlace de invitación: 10, la semana en que su invitación empieza a contar
    (cuando ya entró varios días distintos, ver usuarios/invitaciones.py)

Para que gane la universidad con más gente activa (y no quien más spamea):
  * cada estudiante aporta como mucho TOPE_POR_ESTUDIANTE puntos a la semana;
  * comentar en tu propio hilo, darte like o votar en tu propia encuesta no suma;
  * quitar un like resta lo que sumó;
  * de una misma persona a otra cuentan como mucho TOPE_POR_PAREJA comentarios y otros tantos
    likes por semana: dos cuentas no pueden “alimentarse” entre ellas sin fin;
  * solo suman las cuentas con al menos ANTIGUEDAD_MINIMA (crear cuentas para ganar no sirve);
  * lo borrado u ocultado por moderación deja de sumar, y las cuentas suspendidas no cuentan.

La universidad que gana la semana lleva la corona dorada toda la semana siguiente.
El ranking se calcula con unas pocas consultas y se guarda en caché un par de minutos.
"""
import math
from collections import defaultdict
from datetime import datetime, time, timedelta

from django.core.cache import cache
from django.db.models import Count, F
from django.utils import timezone

PUNTOS_HILO = 5
PUNTOS_COMENTARIO = 2
PUNTOS_LIKE = 1
PUNTOS_VOTO = 1
PUNTOS_INVITACION = 10
TOPE_POR_ESTUDIANTE = 100
TOPE_POR_PAREJA = 3
ANTIGUEDAD_MINIMA = timedelta(days=3)
CACHE_ACTUAL = 120          # segundos
CACHE_PASADA = 6 * 3600


def inicio_semana(momento=None):
    """El lunes 00:00 (hora de RD) de la semana de `momento`, como fecha y hora con zona."""
    local = timezone.localtime(momento or timezone.now())
    lunes = local.date() - timedelta(days=local.weekday())
    return timezone.make_aware(datetime.combine(lunes, time.min), timezone.get_current_timezone())


def puntos_por_estudiante(desde):
    """{usuario_id: puntos} de la semana que empieza en `desde` (ya con el tope por persona)."""
    from foro.models import Hilo, LikesSemana, Respuesta, VotoEncuesta
    hasta = desde + timedelta(days=7)
    puntos = defaultdict(int)
    fechas = {'__gte': desde, '__lt': hasta}

    def sumar(filas, valor):
        for uid, n in filas:
            puntos[uid] += n * valor

    sumar(Hilo.objects.filter(activo=True, **{f'fecha_creacion{k}': v for k, v in fechas.items()})
          .values('autor_id').annotate(n=Count('id')).values_list('autor_id', 'n'), PUNTOS_HILO)
    # Comentarios en hilos ajenos, con tope por pareja (quien comenta -> dueño del hilo)
    for uid, _dueño, n in (Respuesta.objects.filter(activo=True, **{f'fecha_creacion{k}': v for k, v in fechas.items()})
                           .exclude(autor_id=F('hilo__autor_id'))  # comentar en tu propio hilo no suma
                           .values('autor_id', 'hilo__autor_id').annotate(n=Count('id'))
                           .values_list('autor_id', 'hilo__autor_id', 'n')):
        puntos[uid] += min(n, TOPE_POR_PAREJA) * PUNTOS_COMENTARIO
    sumar(VotoEncuesta.objects.filter(**{f'fecha{k}': v for k, v in fechas.items()})
          .exclude(usuario_id=F('encuesta__hilo__autor_id'))  # votar en tu propia encuesta no suma
          .values('usuario_id').annotate(n=Count('id')).values_list('usuario_id', 'n'), PUNTOS_VOTO)
    # Likes a otras personas, con el mismo tope por pareja
    for uid, n in LikesSemana.objects.filter(semana=desde.date(), likes__gt=0).values_list('usuario_id', 'likes'):
        puntos[uid] += min(n, TOPE_POR_PAREJA) * PUNTOS_LIKE
    # Amigos que trajo con su enlace y que esta semana empezaron a contar (no se pueden fabricar: deben volver)
    from usuarios.models import UsuarioForo
    sumar(UsuarioForo.objects.filter(is_active=True, invitado_por__isnull=False,
                                     **{f'invitacion_contada{k}': v for k, v in fechas.items()})
          .values('invitado_por_id').annotate(n=Count('id')).values_list('invitado_por_id', 'n'), PUNTOS_INVITACION)
    return {uid: min(p, TOPE_POR_ESTUDIANTE) for uid, p in puntos.items() if uid and p > 0}


def ranking(desde):
    """[(universidad, puntos), ...] de más a menos (solo las que tienen puntos)."""
    from usuarios.models import Universidad, UsuarioForo
    por_estudiante = puntos_por_estudiante(desde)
    por_uni = defaultdict(int)
    veteranas = timezone.now() - ANTIGUEDAD_MINIMA  # las cuentas recién creadas aún no suman
    for uid, uni_id in (UsuarioForo.objects.filter(pk__in=por_estudiante, is_active=True, universidad__isnull=False,
                                                   date_joined__lte=veteranas)
                        .values_list('pk', 'universidad_id')):
        por_uni[uni_id] += por_estudiante[uid]
    universidades = {u.pk: u for u in Universidad.cacheadas()}
    filas = [(universidades[uid], p) for uid, p in por_uni.items() if uid in universidades]
    return sorted(filas, key=lambda f: (-f[1], f[0].nombre))


def _clave(desde):
    return f'guerra-campus:{desde.date().isoformat()}'


def ranking_de_la_semana():
    desde = inicio_semana()
    datos = cache.get(_clave(desde))
    if datos is None:
        datos = [(u.pk, p) for u, p in ranking(desde)]
        cache.set(_clave(desde), datos, CACHE_ACTUAL)
    return _con_universidades(datos)


def campeona_id():
    """Id de la universidad que ganó la semana pasada (lleva la corona esta semana), o None."""
    desde = inicio_semana() - timedelta(days=7)
    clave = _clave(desde) + ':campeona'
    uid = cache.get(clave)
    if uid is None:
        filas = ranking(desde)
        uid = filas[0][0].pk if filas else 0
        cache.set(clave, uid, CACHE_PASADA)
    return uid or None


def _con_universidades(datos):
    from usuarios.models import Universidad
    universidades = {u.pk: u for u in Universidad.cacheadas()}
    return [(universidades[uid], p) for uid, p in datos if uid in universidades]


ALTURAS = {1: 'h-20 sm:h-24', 2: 'h-14 sm:h-16', 3: 'h-10 sm:h-11'}


def invalidar():
    """Algo sumó o restó puntos: la próxima vez se recalcula (el tablón lo pide al momento)."""
    cache.delete(_clave(inicio_semana()))


def _rivalidad(filas, mia):
    """La frase que pica: cuánto le falta a alguien para alcanzar al de arriba."""
    if mia and mia['posicion'] == 1:
        if len(filas) > 1:
            return f"¡{mia['universidad'].nombre} va primera! Le saca {mia['puntos'] - filas[1][1]} pts a {filas[1][0].nombre}"
        return f"¡{mia['universidad'].nombre} va primera! Defiende el liderato"
    if mia:
        objetivo = filas[2] if mia['posicion'] > 3 else filas[mia['posicion'] - 2]
        meta = 'entrar al podio' if mia['posicion'] > 3 else f'pasar a {objetivo[0].nombre}'
        return f"A {mia['universidad'].nombre} le faltan {objetivo[1] - mia['puntos'] + 1} pts para {meta}"
    if len(filas) > 1:
        return f"{filas[1][0].nombre} necesita {filas[0][1] - filas[1][1] + 1} pts para pasar a {filas[0][0].nombre}"
    if filas:
        return f"{filas[0][0].nombre} va sola en la punta. ¿Quién la alcanza?"
    return 'Nadie suma todavía: la primera publicación de la semana pone a su U en el podio'


def resumen(usuario):
    """Lo que pinta el marcador del tablón: podio, tu universidad, la campeona y cuánto falta."""
    from usuarios.models import Universidad
    filas = ranking_de_la_semana()
    mia = None
    if getattr(usuario, 'universidad_id', None):
        for posicion, (uni, puntos) in enumerate(filas, 1):
            if uni.pk == usuario.universidad_id:
                mia = {'universidad': uni, 'posicion': posicion, 'puntos': puntos}
                break
    # El podio se pinta 2.º · 1.º · 3.º (el primero en el centro y más alto); los huecos quedan “¿Tu U?”
    escalones = []
    for posicion in (2, 1, 3):
        uni, puntos = filas[posicion - 1] if len(filas) >= posicion else (None, 0)
        escalones.append({'posicion': posicion, 'universidad': uni, 'puntos': puntos, 'alto': ALTURAS[posicion]})
    fin = inicio_semana() + timedelta(days=7)
    dias = (timezone.localtime(fin).date() - timezone.localdate()).days
    campeona = campeona_id()
    # Cuenta nueva: sus puntos empiezan a contar a los 3 días (se lo decimos para que no crea que no funciona)
    unido = getattr(usuario, 'date_joined', None)
    faltan = (unido + ANTIGUEDAD_MINIMA - timezone.now()).total_seconds() if unido else 0
    espera_dias = math.ceil(faltan / 86400) if faltan > 0 else 0
    return {
        'podio': filas[:3], 'escalones': escalones, 'mia': mia, 'campeona_id': campeona,
        'campeona': next((u for u in Universidad.cacheadas() if u.pk == campeona), None),
        'rivalidad': _rivalidad(filas, mia),
        'termina': 'Termina hoy a medianoche' if dias <= 1 else f'Termina en {dias} días',
        'espera_dias': espera_dias,
        'puntos': {'hilo': PUNTOS_HILO, 'comentario': PUNTOS_COMENTARIO, 'like': PUNTOS_LIKE, 'tope': TOPE_POR_ESTUDIANTE,
                   'invitacion': PUNTOS_INVITACION,
                   'pareja': TOPE_POR_PAREJA, 'antiguedad': ANTIGUEDAD_MINIMA.days},
    }


def contar_likes(usuario_id, destinatario_id, cuantos):
    """+n al dar likes a `destinatario`, −n al quitarlos (nunca por debajo de 0). Esta semana."""
    from django.db import transaction

    from foro.models import LikesSemana
    transaction.on_commit(invalidar)
    semana = inicio_semana().date()
    if cuantos > 0:
        fila, creada = LikesSemana.objects.get_or_create(usuario_id=usuario_id, destinatario_id=destinatario_id, semana=semana,
                                                         defaults={'likes': cuantos})
        if not creada:
            LikesSemana.objects.filter(pk=fila.pk).update(likes=F('likes') + cuantos)
    elif cuantos < 0:
        pareja = LikesSemana.objects.filter(usuario_id=usuario_id, destinatario_id=destinatario_id, semana=semana)
        pareja.filter(likes__gte=-cuantos).update(likes=F('likes') + cuantos)
        pareja.filter(likes__lt=-cuantos).update(likes=0)
