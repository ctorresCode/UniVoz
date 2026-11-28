"""
“Personas que quizás conozcas” (en Explorar).

Cada candidata suma puntos por señales, como en las redes sociales habituales:

  * Te sigue y tú a ella no ........................ la sugerencia más obvia (“seguir también”)
  * Amigos en común (gente que sigues que la sigue)  la señal más fuerte, por cada amigo
  * Misma universidad
  * Gustos parecidos: dieron like a los mismos hilos
  * Te interesa: le diste like o comentaste sus hilos
  * Comentó tus hilos
  * Activa en las últimas 2 semanas, tiene foto ..... desempates

Nunca salen: tú, quien ya sigues, bloqueos en cualquier sentido, cuentas suspendidas y las que
quitaste con la X. El motivo nunca revela un like concreto (“Les gustan cosas parecidas”).

La lista ordenada se guarda 30 minutos por persona; al leerla se vuelven a quitar quienes ya
sigues o descartaste, así que seguir o descartar se nota al instante sin recalcular todo.
"""
from collections import Counter, defaultdict
from datetime import timedelta

from django.core.cache import cache
from django.db.models import Count
from django.utils import timezone

from usuarios.bloqueos import ids_bloqueo

CACHE_SEGUNDOS = 30 * 60
MAXIMO_LISTA = 40

PESO_TE_SIGUE = 50
PESO_AMIGO_COMUN, TOPE_AMIGOS = 20, 5
PESO_MISMA_UNI = 15
PESO_GUSTOS, TOPE_GUSTOS = 4, 5
PESO_TE_INTERESA, TOPE_INTERES = 6, 4
PESO_COMENTO_TUYOS, TOPE_COMENTARIOS = 6, 3
PESO_ACTIVO = 5
PESO_FOTO = 3


def _clave(usuario_id):
    return f'sugeridos:{usuario_id}'


def _excluidos(usuario):
    """Quienes nunca deben salirle: él mismo, a quién sigue, bloqueos y descartados."""
    from usuarios.models import PersonaDescartada, UsuarioForo
    sigo = set(UsuarioForo.seguidos.through.objects.filter(from_usuarioforo_id=usuario.pk)
               .values_list('to_usuarioforo_id', flat=True))
    descartados = set(PersonaDescartada.objects.filter(usuario_id=usuario.pk).values_list('descartada_id', flat=True))
    return sigo, {usuario.pk} | sigo | descartados | set(ids_bloqueo(usuario))


def calcular(usuario):
    """Lista ordenada de (id, motivo) para `usuario`. Unas 10 consultas, sin importar cuántos usuarios haya."""
    from foro.models import ActividadDiaria, Hilo, Respuesta
    from usuarios.models import UsuarioForo

    Seguimiento = UsuarioForo.seguidos.through
    Like = Hilo.likes.through
    sigo, excluidos = _excluidos(usuario)
    hace_90 = timezone.now() - timedelta(days=90)
    puntos = Counter()
    te_sigue = set()
    amigos = defaultdict(list)      # candidata -> amigos tuyos que la siguen
    gustos = set()
    misma_uni = set()

    # Te sigue y tú a ella no
    for uid in Seguimiento.objects.filter(to_usuarioforo_id=usuario.pk).values_list('from_usuarioforo_id', flat=True):
        te_sigue.add(uid)
        puntos[uid] += PESO_TE_SIGUE

    # Amigos en común
    if sigo:
        for amigo, uid in (Seguimiento.objects.filter(from_usuarioforo_id__in=sigo).exclude(to_usuarioforo_id__in=excluidos)
                           .values_list('from_usuarioforo_id', 'to_usuarioforo_id')):
            amigos[uid].append(amigo)
        for uid, lista in amigos.items():
            puntos[uid] += PESO_AMIGO_COMUN * min(len(lista), TOPE_AMIGOS)

    # Gustos parecidos: likes a los mismos hilos (tus 200 likes más recientes)
    mis_likes = list(Like.objects.filter(usuarioforo_id=usuario.pk).order_by('-id').values_list('hilo_id', flat=True)[:200])
    if mis_likes:
        for uid, n in (Like.objects.filter(hilo_id__in=mis_likes).exclude(usuarioforo_id__in=excluidos)
                       .values('usuarioforo_id').annotate(n=Count('id')).values_list('usuarioforo_id', 'n')):
            gustos.add(uid)
            puntos[uid] += PESO_GUSTOS * min(n, TOPE_GUSTOS)

    # Te interesa lo que publica: le diste like o comentaste sus hilos
    interes = Counter()
    for uid, n in (Hilo.objects.filter(likes=usuario, fecha_creacion__gte=hace_90, anonimo=False).exclude(autor_id=None)
                   .values('autor_id').annotate(n=Count('id')).values_list('autor_id', 'n')):
        interes[uid] += n
    for uid, n in (Respuesta.objects.filter(autor_id=usuario.pk, fecha_creacion__gte=hace_90, hilo__anonimo=False).exclude(hilo__autor_id=None)
                   .values('hilo__autor_id').annotate(n=Count('id')).values_list('hilo__autor_id', 'n')):
        interes[uid] += n
    for uid, n in interes.items():
        gustos.add(uid)
        puntos[uid] += PESO_TE_INTERESA * min(n, TOPE_INTERES)

    # Comentó tus hilos
    for uid, n in (Respuesta.objects.filter(hilo__autor_id=usuario.pk, activo=True, fecha_creacion__gte=hace_90)
                   .exclude(autor_id=None).values('autor_id').annotate(n=Count('id')).values_list('autor_id', 'n')):
        puntos[uid] += PESO_COMENTO_TUYOS * min(n, TOPE_COMENTARIOS)

    # Misma universidad (también es el relleno para quien aún no sigue a nadie) y, si falta, gente activa
    hace_14 = timezone.localdate() - timedelta(days=14)
    activos_recientes = (ActividadDiaria.objects.filter(fecha__gte=hace_14).values('usuario_id')
                         .annotate(n=Count('id')).order_by('-n').values_list('usuario_id', flat=True))
    if usuario.universidad_id:
        de_mi_uni = UsuarioForo.objects.filter(universidad_id=usuario.universidad_id, is_active=True).exclude(id__in=excluidos)
        relleno = list(de_mi_uni.filter(id__in=activos_recientes[:300]).values_list('id', flat=True)[:60])
        relleno += list(de_mi_uni.order_by('-date_joined').values_list('id', flat=True)[:30])
        for uid in relleno:
            puntos[uid] += 0
    populares = set()
    if len(set(puntos) - excluidos) < 12:
        for uid in activos_recientes[:40]:
            puntos[uid] += 0
        # y las cuentas más seguidas (sirve también antes de tener historial de actividad)
        populares = set(Seguimiento.objects.exclude(to_usuarioforo_id__in=excluidos).values('to_usuarioforo_id')
                        .annotate(n=Count('id')).order_by('-n').values_list('to_usuarioforo_id', flat=True)[:40])
        for uid in populares:
            puntos[uid] += 0
        # y lo más reciente: así nadie se queda con la sección vacía (p. ej. sin universidad ni seguidores)
        for uid in UsuarioForo.objects.filter(is_active=True).exclude(id__in=excluidos).order_by('-date_joined').values_list('id', flat=True)[:30]:
            puntos[uid] += 0

    candidatas = set(puntos) - excluidos
    if not candidatas:
        return []

    # Datos de cada candidata (y fuera las suspendidas)
    filas = UsuarioForo.objects.filter(id__in=candidatas, is_active=True).values_list('id', 'universidad_id', 'avatar', 'username')
    nombres = {}
    for uid, uni_id, avatar, username in filas:
        nombres[uid] = username
        if usuario.universidad_id and uni_id == usuario.universidad_id:
            misma_uni.add(uid)
            puntos[uid] += PESO_MISMA_UNI
        if avatar:
            puntos[uid] += PESO_FOTO
    activos = set(ActividadDiaria.objects.filter(usuario_id__in=nombres, fecha__gte=hace_14)
                  .values_list('usuario_id', flat=True).distinct())
    for uid in activos:
        puntos[uid] += PESO_ACTIVO

    # Los nombres de los amigos en común se muestran en el motivo
    ids_amigos = {a for uid in nombres for a in amigos.get(uid, ())}
    nombre_amigo = dict(UsuarioForo.objects.filter(id__in=ids_amigos).values_list('id', 'username')) if ids_amigos else {}

    def motivo(uid):
        if uid in te_sigue:
            return 'Te sigue'
        comunes = [nombre_amigo[a] for a in amigos.get(uid, ()) if a in nombre_amigo]
        if comunes:
            return f'Seguido por @{comunes[0]}' + (f' y {len(comunes) - 1} más' if len(comunes) > 1 else '')
        if uid in misma_uni:
            return 'También estudia en ' + (usuario.universidad.nombre if usuario.universidad else 'tu universidad')
        if uid in gustos:
            return 'Les gustan cosas parecidas'
        if uid in populares:
            return 'Popular en UniVoz'
        return 'Activo en UniVoz' if uid in activos else 'Nuevo en UniVoz'

    orden = sorted(nombres, key=lambda uid: (-puntos[uid], nombres[uid].lower()))[:MAXIMO_LISTA]
    return [(uid, motivo(uid)) for uid in orden]


def para(usuario, cantidad=8, sin=()):
    """Las `cantidad` mejores sugerencias, ya como objetos UsuarioForo con `.motivo`. `sin`: ids a saltar."""
    from usuarios.models import UsuarioForo
    lista = cache.get(_clave(usuario.pk))
    if lista is None:
        lista = calcular(usuario)
        cache.set(_clave(usuario.pk), lista, CACHE_SEGUNDOS)
    from usuarios.models import PersonaDescartada
    # A quién sigue y a quién descartó, en una sola consulta (puede haber cambiado desde que se guardó la lista)
    ya = (UsuarioForo.seguidos.through.objects.filter(from_usuarioforo_id=usuario.pk).values_list('to_usuarioforo_id', flat=True)
          .union(PersonaDescartada.objects.filter(usuario_id=usuario.pk).values_list('descartada_id', flat=True), all=True))
    excluidos = {usuario.pk, *ya, *ids_bloqueo(usuario), *sin}
    elegidas = [(uid, m) for uid, m in lista if uid not in excluidos][:cantidad]
    if not elegidas:
        return []
    por_id = UsuarioForo.objects.filter(id__in=[uid for uid, _ in elegidas], is_active=True).select_related('universidad').in_bulk()
    resultado = []
    for uid, m in elegidas:
        if uid in por_id:
            persona = por_id[uid]
            persona.motivo = m
            resultado.append(persona)
    return resultado


def olvidar(usuario):
    """Recalcula en la próxima visita (p. ej. tras seguir a alguien: cambian los amigos en común)."""
    cache.delete(_clave(usuario.pk))
