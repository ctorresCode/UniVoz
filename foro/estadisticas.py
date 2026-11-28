"""
Panel de estadísticas de UniVoz: /estadisticas/ — SOLO para el rol admin (a cualquier otro, 404).

Combina dos fuentes:
  * El historial completo (registros, hilos, comentarios, mensajes, ideas, votos...), así que casi
    todo funciona desde el primer día de UniVoz.
  * Lo que anota foro/actividad.py desde que existe el panel: quién entra cada día (aunque no
    publique) y las visitas a la portada con su origen.

“Activo” = entró a UniVoz (registrado por ActividadDiaria) o participó (publicó, comentó, escribió,
votó...) ese día. Todo se calcula al abrir el panel.
"""
from collections import Counter, defaultdict
from datetime import datetime, time, timedelta

from django.db.models import Count, F, Q, Sum
from django.db.models.functions import ExtractHour, ExtractWeekDay, TruncDate
from django.http import Http404
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache

from foro.actividad import DIRECTO
from foro.models import (
    ActividadDiaria, ContadorDiario, Encuesta, Hilo, Reporte, Respuesta, RespuestaSugerencia, Sugerencia, VotoEncuesta,
)
from usuarios.models import Mensaje, Sticker, SuscripcionPush, UsuarioForo

PERIODOS = (7, 30, 90)
DIAS_SEMANA = ('Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb', 'Dom')
MESES = ('ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic')

# Qué cuenta como "participar": (modelo, campo de la persona, campo de fecha)
PARTICIPACION = (
    (Hilo, 'autor_id', 'fecha_creacion'),
    (Respuesta, 'autor_id', 'fecha_creacion'),
    (Mensaje, 'remitente_id', 'fecha_envio'),
    (Sugerencia, 'usuario_id', 'created_at'),
    (RespuestaSugerencia, 'autor_id', 'fecha_creacion'),
    (VotoEncuesta, 'usuario_id', 'fecha'),
)


def fecha_corta(d):
    return f'{d.day} {MESES[d.month - 1]}'


def pct(parte, total):
    return round(100 * parte / total) if total else 0


def css_pct(parte, total):
    """Alto/ancho para CSS como texto ('37.5'): la plantilla en español escribiría '37,5', que CSS no entiende."""
    return f'{100 * parte / total:.1f}' if total else '0'


def desde(fecha):
    """Medianoche local de `fecha`: filtrar por fecha-hora aprovecha los índices (__date no)."""
    return timezone.make_aware(datetime.combine(fecha, time.min))


def participacion(inicio):
    """{usuario_id: {fechas}} de participación (publicar, comentar, escribir, votar...) desde `inicio`."""
    dias = defaultdict(set)
    for modelo, campo_usuario, campo_fecha in PARTICIPACION:
        filas = (modelo.objects.filter(**{f'{campo_fecha}__gte': desde(inicio)}).exclude(**{campo_usuario: None})
                 .annotate(d=TruncDate(campo_fecha)).values_list(campo_usuario, 'd').distinct())
        for usuario_id, fecha in filas:
            dias[usuario_id].add(fecha)
    return dias


def serie_diaria(inicio, hoy, valores):
    """Barras verticales: una por día, alto en % del máximo."""
    dias = [inicio + timedelta(days=i) for i in range((hoy - inicio).days + 1)]
    maximo = max([valores.get(d, 0) for d in dias] + [0])
    barras = [{
        'fecha': fecha_corta(d), 'valor': valores.get(d, 0),
        'alto': css_pct(valores.get(d, 0), maximo),
        'hoy': d == hoy,
    } for d in dias]
    marcas = [barras[0]['fecha'], barras[len(barras) // 2]['fecha'], barras[-1]['fecha']] if barras else []
    return {'barras': barras, 'maximo': maximo, 'total': sum(b['valor'] for b in barras), 'marcas': marcas}


def barras_horizontales(pares):
    """[(nombre, valor)] → filas con ancho en % del mayor."""
    maximo = max([v for _, v in pares] + [0])
    return [{'nombre': n, 'valor': v, 'ancho': css_pct(v, maximo)} for n, v in pares]


def calcular(dias_periodo):
    hoy = timezone.localdate()
    inicio = hoy - timedelta(days=dias_periodo - 1)
    hace7, hace30 = hoy - timedelta(days=6), hoy - timedelta(days=29)
    semana_actual = hoy - timedelta(days=hoy.weekday())
    inicio_cohortes = semana_actual - timedelta(weeks=7)
    desde_datos = min(inicio, hace30, inicio_cohortes)

    usuarios = UsuarioForo.objects.all()
    activos_cuenta = usuarios.filter(is_active=True)
    total = activos_cuenta.count()
    participa = participacion(desde_datos)
    actividad = defaultdict(set)  # entradas registradas + participación
    for u, fechas in participa.items():
        actividad[u] |= fechas
    for u, fecha in ActividadDiaria.objects.filter(fecha__gte=desde_datos).values_list('usuario_id', 'fecha'):
        actividad[u].add(fecha)
    t0 = desde(inicio)

    # Quién estuvo activo cada día, calculado una sola vez (luego los rangos solo unen días).
    por_fecha = defaultdict(set)
    for u, fechas in actividad.items():
        for f in fechas:
            por_fecha[f].add(u)

    def activos_entre(a, b):
        resultado = set()
        for i in range((b - a).days + 1):
            resultado |= por_fecha.get(a + timedelta(days=i), set())
        return resultado

    dau, wau, mau = len(activos_entre(hoy, hoy)), len(activos_entre(hace7, hoy)), len(activos_entre(hace30, hoy))
    promedio_diario_7 = sum(len(activos_entre(hace7 + timedelta(days=i), hace7 + timedelta(days=i))) for i in range(7)) / 7
    activos_periodo = activos_entre(inicio, hoy)
    participantes_periodo = {u for u, fechas in participa.items() if any(inicio <= f <= hoy for f in fechas)}

    # ---------- registros ----------
    registros = dict(usuarios.filter(date_joined__gte=t0).annotate(d=TruncDate('date_joined'))
                     .values('d').annotate(n=Count('id')).values_list('d', 'n'))
    nuevos_periodo = sum(registros.values())
    total_al_inicio = usuarios.filter(date_joined__lt=t0).count()
    por_dia_activos = {f: len(us) for f, us in por_fecha.items() if inicio <= f <= hoy}

    # ---------- activación: participó en sus primeros 7 días ----------
    nuevos = list(usuarios.filter(date_joined__gte=t0).values_list('id', 'date_joined'))
    activados = 0
    for uid, alta in nuevos:
        d0 = timezone.localtime(alta).date()
        if any(d0 <= f <= d0 + timedelta(days=7) for f in participa.get(uid, ())):
            activados += 1

    # ---------- retención por semana de registro ----------
    cohortes = []
    altas = usuarios.filter(date_joined__gte=desde(inicio_cohortes)).values_list('id', 'date_joined')
    por_semana = defaultdict(list)
    for uid, alta in altas:
        d0 = timezone.localtime(alta).date()
        por_semana[d0 - timedelta(days=d0.weekday())].append(uid)
    for i in range(8):
        lunes = inicio_cohortes + timedelta(weeks=i)
        grupo = por_semana.get(lunes, [])
        celdas = []
        for k in range(1, 5):
            a = lunes + timedelta(weeks=k)
            if a > hoy:
                celdas.append(None)  # esa semana aún no llega
                continue
            b = a + timedelta(days=6)
            volvieron = sum(1 for uid in grupo if any(a <= f <= b for f in actividad.get(uid, ())))
            celdas.append(pct(volvieron, len(grupo)) if grupo else None)
        cohortes.append({'semana': fecha_corta(lunes), 'tamano': len(grupo), 'celdas': celdas})

    # ---------- universidades ----------
    hilos_periodo = Hilo.objects.filter(fecha_creacion__gte=t0)
    por_uni = defaultdict(lambda: {'usuarios': 0, 'nuevos': 0, 'activos': 0, 'hilos': 0})
    nombre_uni = {}
    for uid, uni_id, uni, alta in activos_cuenta.values_list('id', 'universidad_id', 'universidad__nombre', 'date_joined'):
        clave = uni_id or 0
        nombre_uni[clave] = uni or 'Sin universidad'
        por_uni[clave]['usuarios'] += 1
        if timezone.localtime(alta).date() >= inicio:
            por_uni[clave]['nuevos'] += 1
        if uid in activos_periodo:
            por_uni[clave]['activos'] += 1
    for uni_id, n in hilos_periodo.values('autor__universidad_id').annotate(n=Count('id')).values_list('autor__universidad_id', 'n'):
        por_uni[uni_id or 0]['hilos'] += n
    max_usuarios_uni = max([v['usuarios'] for v in por_uni.values()] + [1])
    universidades = sorted(
        ({'nombre': nombre_uni.get(k, 'Sin universidad'), **v, 'ancho': css_pct(v['usuarios'], max_usuarios_uni)}
         for k, v in por_uni.items() if v['usuarios'] or v['hilos']),
        key=lambda f: (-f['usuarios'], f['nombre']))

    # ---------- contenido ----------
    def cuenta(modelo, campo):
        return modelo.objects.filter(**{f'{campo}__gte': t0}).count()

    publicaciones_dia = Counter()
    for modelo, campo in ((Hilo, 'fecha_creacion'), (Respuesta, 'fecha_creacion')):
        for d, n in modelo.objects.filter(**{f'{campo}__gte': t0}).annotate(d=TruncDate(campo)).values('d').annotate(n=Count('id')).values_list('d', 'n'):
            publicaciones_dia[d] += n
    mensajes_dia = dict(Mensaje.objects.filter(fecha_envio__gte=t0).annotate(d=TruncDate('fecha_envio'))
                        .values('d').annotate(n=Count('id')).values_list('d', 'n'))
    fotos = sum(Hilo.objects.filter(fecha_creacion__gte=t0).aggregate(
        a=Count('id', filter=~Q(imagen='') & ~Q(imagen=None)), b=Count('id', filter=~Q(imagen2='') & ~Q(imagen2=None)),
        c=Count('id', filter=~Q(imagen3='') & ~Q(imagen3=None)), d=Count('id', filter=~Q(imagen4='') & ~Q(imagen4=None)),
    ).values())
    contenido = [
        ('Hilos', cuenta(Hilo, 'fecha_creacion'), Hilo.objects.count()),
        ('Comentarios', cuenta(Respuesta, 'fecha_creacion'), Respuesta.objects.count()),
        ('Mensajes privados', cuenta(Mensaje, 'fecha_envio'), Mensaje.objects.count()),
        ('Ideas del buzón', cuenta(Sugerencia, 'created_at'), Sugerencia.objects.count()),
        ('Encuestas', Encuesta.objects.filter(hilo__fecha_creacion__gte=t0).count(), Encuesta.objects.count()),
        ('Votos en encuestas', cuenta(VotoEncuesta, 'fecha'), VotoEncuesta.objects.count()),
        ('Fotos en hilos', fotos, None),
        ('Stickers creados', cuenta(Sticker, 'creado'), Sticker.objects.count()),
    ]

    # ---------- horas y días con más actividad ----------
    calor = [[0] * 24 for _ in range(7)]
    for modelo, _, campo in PARTICIPACION[:4]:  # la base de datos agrupa por día de la semana y hora (hora local)
        for dia, hora, n in (modelo.objects.filter(**{f'{campo}__gte': t0})
                             .annotate(ds=ExtractWeekDay(campo), h=ExtractHour(campo))
                             .values('ds', 'h').annotate(n=Count('id')).values_list('ds', 'h', 'n')):
            calor[(dia + 5) % 7][hora] += n  # ExtractWeekDay: 1 = domingo ... 7 = sábado
    max_calor = max([max(fila) for fila in calor] + [0])
    mapa_calor = [{'dia': DIAS_SEMANA[i], 'celdas': [
        {'hora': h, 'valor': v, 'intensidad': 15 + round(85 * v / max_calor) if max_calor else 0} for h, v in enumerate(fila)
    ]} for i, fila in enumerate(calor)]
    pico = max(((v, i, h) for i, fila in enumerate(calor) for h, v in enumerate(fila)), default=(0, 0, 0))
    totales_dia = [sum(fila) for fila in calor]
    totales_hora = [sum(calor[i][h] for i in range(7)) for h in range(24)]

    # ---------- personas más activas y hilos más populares ----------
    aportes = defaultdict(Counter)
    for etiqueta, modelo, campo_u, campo_f in (('hilos', Hilo, 'autor_id', 'fecha_creacion'), ('comentarios', Respuesta, 'autor_id', 'fecha_creacion'),
                                               ('mensajes', Mensaje, 'remitente_id', 'fecha_envio'), ('ideas', Sugerencia, 'usuario_id', 'created_at')):
        for uid, n in (modelo.objects.filter(**{f'{campo_f}__gte': t0}).exclude(**{campo_u: None})
                       .values(campo_u).annotate(n=Count('id')).values_list(campo_u, 'n')):
            aportes[uid][etiqueta] += n
    top_ids = sorted(aportes, key=lambda u: -sum(aportes[u].values()))[:10]
    nombres = {u.id: u for u in usuarios.filter(id__in=top_ids).select_related('universidad')}
    top_usuarios = [{'usuario': nombres[u], **aportes[u], 'total': sum(aportes[u].values())} for u in top_ids if u in nombres]
    top_hilos = list(hilos_periodo.filter(activo=True).select_related('autor')
                     .annotate(n_comentarios=Count('respuestas', filter=Q(respuestas__activo=True)))
                     .annotate(puntos=F('likes_count') + F('n_comentarios')).order_by('-puntos', '-fecha_creacion')[:5])

    # ---------- de dónde llegan ----------
    contadores = ContadorDiario.objects.filter(fecha__gte=inicio)
    visitantes = contadores.filter(clave='visitantes').aggregate(n=Sum('valor'))['n'] or 0
    origen_visitas = sorted(((c[len('origen:'):], n) for c, n in contadores.filter(clave__startswith='origen:')
                             .values('clave').annotate(n=Sum('valor')).values_list('clave', 'n')), key=lambda p: -p[1])
    origen_registros = sorted(((o or 'Antes de medirlo', n) for o, n in usuarios.filter(date_joined__gte=t0)
                               .values('origen').annotate(n=Count('id')).values_list('origen', 'n')), key=lambda p: -p[1])
    primera_medicion = ContadorDiario.objects.filter(clave='visitantes').order_by('fecha').values_list('fecha', flat=True).first()
    primera_actividad = ActividadDiaria.objects.order_by('fecha').values_list('fecha', flat=True).first()

    # ---------- comunidad ----------
    Seguimiento = UsuarioForo.seguidos.through
    seguimientos = Seguimiento.objects.count()
    con_seguidores = Seguimiento.objects.values('to_usuarioforo_id').distinct().count()
    pares = set()
    for a, b in Mensaje.objects.filter(fecha_envio__gte=t0, destinatario__isnull=False).values_list('remitente_id', 'destinatario_id').distinct():
        pares.add(tuple(sorted((a, b))))
    comunidad = [
        ('Relaciones de seguimiento', seguimientos, f'{seguimientos / total:.1f} por persona'.replace('.', ',') if total else ''),
        ('Personas con al menos 1 seguidor', con_seguidores, f'{pct(con_seguidores, total)} %'),
        ('Conversaciones activas', len(pares), f'en los últimos {dias_periodo} días'),
        ('Con foto de perfil', activos_cuenta.exclude(avatar='').exclude(avatar=None).count(), None),
        ('Con correo confirmado', activos_cuenta.exclude(email='').exclude(email=None).count(), None),
        ('Con notificaciones push', SuscripcionPush.objects.values('usuario_id').distinct().count(), None),
        ('Staff', usuarios.filter(rol=UsuarioForo.ROL_STAFF).count(), None),
    ]
    comunidad = [(n, v, extra if extra is not None else f'{pct(v, total)} %') for n, v, extra in comunidad]

    # ---------- moderación ----------
    reportes = Reporte.objects.filter(fecha__gte=t0)
    revisados = list(reportes.exclude(revisado_en=None).values_list('fecha', 'revisado_en'))
    horas_revision = (sum((r - f).total_seconds() for f, r in revisados) / len(revisados) / 3600) if revisados else None
    moderacion = {
        'reportes': reportes.count(),
        'graves': reportes.filter(motivo__in=('acoso', 'sexual', 'privado', 'violencia')).count(),
        'pendientes': Reporte.objects.filter(estado=Reporte.PENDIENTE).count(),
        'horas_revision': horas_revision,
        'acciones': list(reportes.exclude(accion='').values('accion').annotate(n=Count('id')).order_by('-n').values_list('accion', 'n')),
        'fotos_bloqueadas': contadores.filter(clave='fotos_bloqueadas').aggregate(n=Sum('valor'))['n'] or 0,
        'suspendidas': usuarios.filter(is_active=False).count(),
    }
    nombres_accion = dict(Reporte.ACCIONES)
    moderacion['acciones'] = [(nombres_accion.get(a, a), n) for a, n in moderacion['acciones']]

    return {
        'dias': dias_periodo, 'periodos': PERIODOS, 'hoy': hoy, 'inicio': inicio,
        'total': total, 'nuevos_hoy': registros.get(hoy, 0), 'nuevos_periodo': nuevos_periodo,
        'crecimiento': pct(nuevos_periodo, total_al_inicio) if total_al_inicio else None,
        'dau': dau, 'wau': wau, 'mau': mau, 'pegajosidad': pct(promedio_diario_7, mau),
        'activos_periodo': len(activos_periodo), 'participantes_periodo': len(participantes_periodo),
        'activacion': pct(activados, len(nuevos)), 'activados': activados, 'nuevos_n': len(nuevos),
        'serie_registros': serie_diaria(inicio, hoy, registros),
        'serie_activos': serie_diaria(inicio, hoy, por_dia_activos),
        'serie_publicaciones': serie_diaria(inicio, hoy, publicaciones_dia),
        'serie_mensajes': serie_diaria(inicio, hoy, mensajes_dia),
        'cohortes': cohortes, 'universidades': universidades, 'contenido': contenido,
        'mapa_calor': mapa_calor, 'horas': range(24),
        'pico': {'dia': DIAS_SEMANA[pico[1]], 'hora': pico[2], 'valor': pico[0]} if pico[0] else None,
        'mejor_dia': DIAS_SEMANA[totales_dia.index(max(totales_dia))] if any(totales_dia) else None,
        'mejor_hora': totales_hora.index(max(totales_hora)) if any(totales_hora) else None,
        'top_usuarios': top_usuarios, 'top_hilos': top_hilos,
        'visitantes': visitantes, 'conversion': pct(nuevos_periodo, visitantes) if visitantes else None,
        'origen_visitas': barras_horizontales(origen_visitas), 'origen_registros': barras_horizontales(origen_registros),
        'primera_medicion': primera_medicion, 'primera_actividad': primera_actividad,
        'comunidad': comunidad, 'moderacion': moderacion, 'directo': DIRECTO,
    }


@never_cache
def estadisticas(request):
    if not getattr(request.user, 'es_admin', False):
        raise Http404  # como el panel de administración: para cualquier otro, no existe
    try:
        dias = int(request.GET.get('dias', 30))
    except ValueError:
        dias = 30
    if dias not in PERIODOS:
        dias = 30
    return render(request, 'foro/estadisticas.html', calcular(dias))
