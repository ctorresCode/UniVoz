"""Páginas de Juegos: la portada (/juegos/), retar a un amigo y la partida en vivo. La lógica está en servicio.py."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST
from django_ratelimit.core import is_ratelimited

from juegos import servicio
from juegos.models import Partida
from usuarios import presencia
from usuarios.models import UsuarioForo


def _es_fetch(request):
    return request.headers.get('X-Requested-With') == 'fetch'


@login_required
@require_GET
def inicio(request):
    yo = request.user
    ahora = timezone.now()
    mias = Partida.objects.filter(Q(jugador_x=yo) | Q(jugador_o=yo)).select_related('jugador_x', 'jugador_o', 'retador', 'retado')
    retos = list(mias.filter(estado=Partida.RETO, retado=yo, reto_vence__gt=ahora).order_by('-creada')[:10])
    en_curso = list(mias.filter(Q(estado=Partida.JUGANDO) | Q(estado=Partida.RETO, retador=yo, reto_vence__gt=ahora))
                    .order_by('-actualizada')[:10])
    for p in en_curso:
        p.rival = p.otro(yo)
        p.te_toca = p.estado == Partida.JUGANDO and p.turno == p.marca_de(yo)
    amigos = presencia.anotar_lista(yo, servicio.amigos_de(yo)[:200])
    amigos.sort(key=lambda a: (not a.en_linea, a.username.lower()))
    return render(request, 'juegos/inicio.html', {
        'retos': retos, 'en_curso': en_curso, 'amigos': amigos, 'numeros': servicio.numeros(yo),
        'stickers': servicio.STICKERS,
    })


@login_required
@require_POST
def retar(request, username):
    otro = get_object_or_404(UsuarioForo, username=username, is_active=True)
    if is_ratelimited(request, group='juegos_retar', key='user', rate='40/h', method='POST', increment=True):
        messages.error(request, 'Has retado a mucha gente seguido. Espera un rato.')
        return redirect('juegos')
    try:
        partida = servicio.retar(request.user, otro)
    except servicio.NoSePuede as e:
        messages.error(request, str(e))
        return redirect(request.POST.get('volver') or 'juegos')
    return redirect('juegos_partida', partida.pk)


def _mia(request, pk):
    partida = get_object_or_404(Partida, pk=pk)
    if not partida.es_de(request.user):
        raise Http404
    return partida


@login_required
@require_GET
def partida(request, pk):
    _mia(request, pk)
    p = servicio.resolver_tiempo(pk)
    return render(request, 'juegos/partida.html', {
        'p': p, 'estado': servicio.estado_para(p, request.user), 'stickers': servicio.STICKERS,
    })


@login_required
@require_GET
def estado(request, pk):
    _mia(request, pk)
    return JsonResponse(servicio.estado_para(servicio.resolver_tiempo(pk), request.user))


ACCIONES = ('aceptar', 'rechazar', 'jugar', 'rendirse', 'sticker', 'revancha')


@login_required
@require_POST
def accion(request, pk, que):
    if que not in ACCIONES:
        raise Http404
    _mia(request, pk)
    yo = request.user
    try:
        if que == 'aceptar':
            p = servicio.aceptar(pk, yo)
        elif que == 'rechazar':
            p = servicio.rechazar(pk, yo)
        elif que == 'jugar':
            try:
                casilla = int(request.POST.get('casilla', ''))
            except ValueError:
                raise servicio.NoSePuede('Casilla no válida.')
            p = servicio.jugar(pk, yo, casilla)
        elif que == 'rendirse':
            p = servicio.rendirse(pk, yo)
        elif que == 'sticker':
            p = servicio.mandar_sticker(pk, yo, request.POST.get('k', ''))
        else:  # revancha
            nueva = servicio.revancha(pk, yo)
            if _es_fetch(request):
                return JsonResponse({'ir': f'/juegos/partida/{nueva.pk}/'})
            return redirect('juegos_partida', nueva.pk)
    except servicio.NoSePuede as e:
        if _es_fetch(request):
            datos = servicio.estado_para(servicio.resolver_tiempo(pk), yo)
            return JsonResponse({'error': str(e), **datos}, status=409)
        messages.error(request, str(e))
        return redirect('juegos')
    if _es_fetch(request):
        return JsonResponse(servicio.estado_para(p, yo))
    if que == 'rechazar':
        return redirect('juegos')
    return redirect('juegos_partida', pk)
