"""
Invitaciones: los estudiantes traen a sus amigos con su propio enlace (univoz.com.do/i/<usuario>).

  * Al abrir el enlace se guarda quién invita (cookie COOKIE, 30 días) y se muestra “X te invita a UniVoz”.
  * Al registrarse con esa cookie: invitado_por = quien invitó, se siguen los dos (pueden chatear desde el
    primer momento) y su origen en las estadísticas es “Invitación”.
  * La invitación “cuenta” (insignias, ranking y puntos de la Guerra de Campus) cuando el amigo entra a UniVoz
    DIAS_PARA_CONTAR días distintos: crear cuentas falsas no sirve, porque no vuelven. Se revisa una vez al día
    por persona, al anotar su actividad (foro/actividad.py), y a quien invitó le llega un aviso.
"""
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET

COOKIE = 'uv_invita'
DIAS_COOKIE = 30
DIAS_PARA_CONTAR = 3
TOP_RANKING = 10

# (amigos que cuentan, nombre, icono de foro/templatetags/univoz.py, fondo de su tarjeta en /invitar/,
#  estilo de la insignia del carnet en static/css/input.css)
NIVELES = [
    (3, 'Conector', 'enlace', 'bg-azul-claro', 'uv-insignia-conector'),
    (10, 'Embajador', 'trofeo', 'bg-sol-claro', 'uv-insignia-embajador'),
    (25, 'Leyenda del campus', 'corona', 'bg-coral-claro', 'uv-insignia-leyenda'),
]


def contados(usuario):
    """Amigos que trajo y que ya cuentan (siguen con la cuenta activa)."""
    return usuario.invitados.filter(invitacion_contada__isnull=False, is_active=True).count()


def insignia(total):
    """La insignia más alta que tiene con `total` amigos, o None."""
    nivel = None
    for minimo, nombre, icono, color, clase in NIVELES:
        if total >= minimo:
            nivel = {'minimo': minimo, 'nombre': nombre, 'icono': icono, 'color': color, 'clase': clase}
    return nivel


def siguiente_nivel(total):
    for minimo, nombre, icono, _color, _clase in NIVELES:
        if total < minimo:
            return {'minimo': minimo, 'nombre': nombre, 'icono': icono, 'faltan': minimo - total}
    return None


def quien_invita(request):
    """La persona del enlace de invitación que abrió este navegador (si sigue existiendo y activa)."""
    from usuarios.models import UsuarioForo
    nombre = (request.COOKIES.get(COOKIE) or '')[:150]
    if not nombre:
        return None
    return UsuarioForo.objects.filter(username__iexact=nombre, is_active=True).select_related('universidad').first()


def aplicar_al_registrarse(request, usuario):
    """Recién creada la cuenta: si llegó con un enlace de invitación, quedan conectados."""
    invita = quien_invita(request)
    if invita is None or invita.pk == usuario.pk:
        return None
    usuario.invitado_por = invita
    usuario.origen = 'Invitación'
    usuario.save(update_fields=['invitado_por', 'origen'])
    usuario.seguidos.add(invita)   # a quien invitó le llega “X empezó a seguirte”
    invita.seguidos.add(usuario)   # y ya pueden escribirse (el chat pide seguirse los dos)
    return invita


def revisar(usuario_id):
    """Llamar cuando la persona entra un día nuevo: si su invitación ya cumple, empieza a contar."""
    from foro.models import ActividadDiaria
    from foro.push import avisar, foto_de
    from usuarios.models import UsuarioForo
    usuario = (UsuarioForo.objects.filter(pk=usuario_id, invitado_por__isnull=False, invitacion_contada__isnull=True,
                                          is_active=True).select_related('invitado_por').first())
    if usuario is None or ActividadDiaria.objects.filter(usuario_id=usuario_id).count() < DIAS_PARA_CONTAR:
        return False
    # Si dos peticiones llegan a la vez, solo una la marca (y solo una avisa)
    if not UsuarioForo.objects.filter(pk=usuario_id, invitacion_contada__isnull=True).update(invitacion_contada=timezone.now()):
        return False
    invita = usuario.invitado_por
    if invita.is_active:
        total = contados(invita)
        nueva = next((n for minimo, n, *_ in NIVELES if minimo == total), None)
        cuerpo = (f'¡Ganaste la insignia “{nueva}”! Ya trajiste a {total} amigos.' if nueva
                  else f'{usuario.username} ya es parte de UniVoz. Llevas {total} amigo{"s" if total != 1 else ""}.')
        avisar(invita, 'Tu invitación cuenta', cuerpo, reverse('invitar'), clave_antispam=f'invitacion:{usuario.pk}',
               extra={'icono': foto_de(usuario)})
    return True


def ranking(universidad, limite=TOP_RANKING):
    """[(usuario, amigos), ...]: quienes más amigos han traído en esa universidad."""
    from usuarios.models import UsuarioForo
    if universidad is None:
        return []
    filas = (UsuarioForo.objects.filter(universidad=universidad, is_active=True)
             .annotate(amigos=Count('invitados', filter=Q(invitados__invitacion_contada__isnull=False,
                                                          invitados__is_active=True)))
             .filter(amigos__gt=0).order_by('-amigos', 'username')[:limite])
    return [(u, u.amigos) for u in filas]


@require_GET
def enlace(request, username):
    """univoz.com.do/i/<usuario>: “X te invita a UniVoz”. Se puede ver sin cuenta (es lo que se comparte)."""
    from usuarios.models import UsuarioForo
    invita = UsuarioForo.objects.filter(username__iexact=username, is_active=True).select_related('universidad').first()
    if invita is None:
        return redirect('registro')
    if request.user.is_authenticated:  # ya tiene cuenta: su carnet
        return redirect('perfil_usuario', username=invita.username)
    respuesta = render(request, 'usuarios/invitacion.html', {
        'invita': invita,
        # Vista previa en WhatsApp: “carlos te invita a UniVoz” con la imagen de UniVoz. Fuera de Google (es personal).
        'og_titulo': f'{invita.username} te invita a UniVoz',
        'og_descripcion': 'La red social de los universitarios dominicanos: lo que se habla en tu campus, chat y llamadas con tus amigos.',
        'og_noindex': True,
    })
    respuesta.set_cookie(COOKIE, invita.username, max_age=DIAS_COOKIE * 24 * 3600, httponly=True, samesite='Lax',
                         secure=request.is_secure())
    return respuesta


@login_required
def invitar(request):
    """“Invitar amigos”: su enlace, a cuántos ha traído, su insignia y el ranking de su universidad."""
    yo = request.user
    amigos = list(yo.invitados.filter(is_active=True).order_by('-date_joined')
                  .only('username', 'avatar', 'invitacion_contada', 'date_joined'))
    total = sum(1 for a in amigos if a.invitacion_contada)
    enlace_propio = request.build_absolute_uri(reverse('invitacion', args=[yo.username]))
    return render(request, 'usuarios/invitar.html', {
        'enlace': enlace_propio,
        'texto_compartir': ('Únete a UniVoz, la red de los universitarios dominicanos. '
                            f'Aquí está todo lo que se habla en el campus 👉 {enlace_propio}'),
        'amigos': amigos,
        'total': total,
        'pendientes': len(amigos) - total,
        'insignia': insignia(total),
        'siguiente': siguiente_nivel(total),
        'niveles': [{'minimo': m, 'nombre': n, 'icono': i, 'color': c, 'clase': k, 'logrado': total >= m}
                    for m, n, i, c, k in NIVELES],
        'ranking': ranking(yo.universidad),
        'dias_para_contar': DIAS_PARA_CONTAR,
    })
