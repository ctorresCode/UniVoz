"""
QR del reverso del carnet (usuarios/templates/usuarios/perfil.html): lleva a univoz.com.do/i/<usuario>.

Ese enlace ya hace lo correcto para cada quien (usuarios/invitaciones.enlace): a quien NO tiene cuenta le
muestra “X te invita a UniVoz” y, si se registra, cuenta como invitación de X (puntos para la Guerra de
Campus e insignias); a quien ya tiene cuenta lo lleva al carnet de X para seguirlo.

Se genera aquí (segno, sin servicios externos). Corrección de errores H (hasta ~30 %): así cabe el logo
de UniVoz en el centro sin que deje de leerse.
"""
import segno
from django.urls import reverse

TINTA = '#0f1b3d'


def qr_del_carnet(request, usuario):
    url = request.build_absolute_uri(reverse('invitacion', args=[usuario.username]))
    qr = segno.make(url, error='h', micro=False)
    filas = [''.join('1' if m else '0' for m in fila) for fila in qr.matrix]
    n = len(filas)
    # SVG propio: un cuadrito por módulo, en un solo trazo (nítido a cualquier tamaño)
    trazo = ''.join(f'M{x} {y}h1v1h-1z' for y, fila in enumerate(filas) for x, c in enumerate(fila) if c == '1')
    svg = (f'<svg viewBox="-2 -2 {n + 4} {n + 4}" shape-rendering="crispEdges" class="h-full w-full" role="img" '
           f'aria-label="Código QR de {usuario.username}"><rect x="-2" y="-2" width="{n + 4}" height="{n + 4}" fill="#fff"/>'
           f'<path d="{trazo}" fill="{TINTA}"/></svg>')
    return {'url': url, 'svg': svg, 'filas': filas}
