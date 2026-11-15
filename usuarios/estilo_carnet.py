"""
Estilo del carnet: cada quien elige el color y el dibujito de arriba, el tono del cuerpo, si los números van a
juego y el fondo de su página de perfil. Solo colores de UniVoz (siempre se lee bien) y en modo oscuro cada
uno tiene su versión oscura. Las clases están en static/css/input.css («Estilo del carnet»).

Sin elegir nada, el carnet queda como siempre: arriba el color de su universidad con puntitos, cuerpo blanco,
números de colores y el fondo de papel con puntitos.
"""

ARRIBA = [('uni', 'De mi universidad'), ('sol', 'Amarillo'), ('azul', 'Azul'), ('coral', 'Coral'), ('menta', 'Menta'),
          ('lila', 'Lila'), ('cielo', 'Celeste'), ('rosa', 'Rosa'), ('noche', 'Azul noche')]
ARRIBA_OSCUROS = {'azul', 'coral', 'lila', 'noche'}  # sobre estos, el dibujito y la marca van en blanco
PATRONES = [('puntos', 'Puntitos'), ('rayas', 'Rayas'), ('cuadritos', 'Cuadritos'), ('ondas', 'Ondas'), ('liso', 'Liso')]
CUERPO = [('blanco', 'Blanco'), ('crema', 'Crema'), ('azul', 'Azul clarito'), ('menta', 'Verde clarito'),
          ('lila', 'Lila clarito'), ('rosa', 'Rosa clarito')]
FONDO = [('papel', 'Como siempre'), ('sol', 'Amarillo'), ('azul', 'Azul'), ('menta', 'Menta'), ('lila', 'Lila'),
         ('rosa', 'Rosa'), ('noche', 'Azul noche')]

# Foto de fondo (opcional): carnet_usa_foto y la foto en fondo_foto; encima, un velo según el efecto. El color de
# fondo (carnet_fondo) se guarda aparte: al quitar la foto se vuelve a él.
EFECTOS = [('suave', 'Suave'), ('borroso', 'Borroso'), ('nada', 'Sin efecto')]

POR_DEFECTO = {'arriba': 'uni', 'patron': 'puntos', 'cuerpo': 'blanco', 'fondo': 'papel', 'fondo_patron': 'puntos', 'juego': False}
NUMEROS_NORMALES = ['bg-sol-claro', 'bg-azul-claro', 'bg-menta-claro']


def _valido(valor, opciones, defecto):
    return valor if valor in {k for k, _ in opciones} else defecto


def del_usuario(u):
    """Lo que eligió (o lo de siempre), ya validado."""
    return {
        'arriba': _valido(u.carnet_arriba, ARRIBA, 'uni'),
        'patron': _valido(u.carnet_patron, PATRONES, 'puntos'),
        'cuerpo': _valido(u.carnet_cuerpo, CUERPO, 'blanco'),
        'fondo': _valido(u.carnet_fondo, FONDO, 'papel'),
        'foto': bool(u.carnet_usa_foto and u.fondo_foto),
        'efecto': _valido(u.carnet_fondo_efecto, EFECTOS, 'suave'),
        'fondo_patron': _valido(u.carnet_fondo_patron, PATRONES, 'puntos'),
        'juego': bool(u.carnet_numeros_juego),
    }


def clases(u):
    """Clases CSS para pintar el carnet y la página de `u`."""
    e = del_usuario(u)
    oscuro = e['arriba'] in ARRIBA_OSCUROS
    num = None
    if e['juego']:
        if e['arriba'] == 'uni':  # a juego con el color de su universidad
            from foro.templatetags.univoz import uni_color
            num = uni_color(u.universidad) or 'uv-num-uni'
        else:
            num = f"uv-num-{e['arriba']}"
    return {
        'estilo': e,
        # La franja de arriba: con «uni» se usa la clase del color de su universidad (uni_color en la plantilla)
        'arriba': '' if e['arriba'] == 'uni' else f"uv-arriba-{e['arriba']}",
        'patron': f"uv-pat uv-pat-{e['patron']}" + (' uv-pat-claro' if oscuro else ''),
        'marca': 'uv-marca-clara' if oscuro else 'text-tinta/10',
        'cuerpo': f"uv-cuerpo-{e['cuerpo']}",
        'numeros': [num] * 3 if num else NUMEROS_NORMALES,
        'pagina': (f"uv-pag-foto uv-efecto-{e['efecto']}" if e['foto']
                   else '' if (e['fondo'], e['fondo_patron']) == ('papel', 'puntos')
                   else f"uv-pag uv-pag-{e['fondo']} uv-pagpat-{e['fondo_patron']}"),
        'foto': u.fondo_foto.url if e['foto'] else '',
    }


def guardar(u, datos):
    """Aplica lo que llega del formulario (lo que no sea una opción válida se ignora). Devuelve los campos cambiados."""
    campos = {
        'carnet_arriba': _valido(datos.get('arriba'), ARRIBA, u.carnet_arriba),
        'carnet_patron': _valido(datos.get('patron'), PATRONES, u.carnet_patron),
        'carnet_cuerpo': _valido(datos.get('cuerpo'), CUERPO, u.carnet_cuerpo),
        'carnet_fondo': _valido(datos.get('fondo'), FONDO, u.carnet_fondo),
        'carnet_usa_foto': (datos.get('fondo_tipo') == 'foto' and bool(u.fondo_foto)) if 'fondo_tipo' in datos else u.carnet_usa_foto,
        'carnet_fondo_efecto': _valido(datos.get('efecto'), EFECTOS, u.carnet_fondo_efecto),
        'carnet_fondo_patron': _valido(datos.get('fondo_patron'), PATRONES, u.carnet_fondo_patron),
        'carnet_numeros_juego': datos.get('juego') in ('1', 'on', 'true'),
    }
    for k, v in campos.items():
        setattr(u, k, v)
    return list(campos)
