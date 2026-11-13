"""
Reglas del 0 mata 0 (tres en raya). Funciones puras, sin base de datos: las usa juegos/servicio.py.

El tablero es un texto de 9 letras, de izquierda a derecha y de arriba abajo:
'.' = libre, 'x' / 'o' = ocupada.   0 1 2
                                     3 4 5
                                     6 7 8
"""
VACIO = '.' * 9
LINEAS = ((0, 1, 2), (3, 4, 5), (6, 7, 8), (0, 3, 6), (1, 4, 7), (2, 5, 8), (0, 4, 8), (2, 4, 6))


def libres(tablero):
    return [i for i, c in enumerate(tablero) if c == '.']


def poner(tablero, casilla, marca):
    """El tablero con `marca` en `casilla`. ValueError si la casilla no existe o está ocupada."""
    if not isinstance(casilla, int) or not 0 <= casilla <= 8 or tablero[casilla] != '.':
        raise ValueError('Casilla no válida')
    return tablero[:casilla] + marca + tablero[casilla + 1:]


def linea_ganadora(tablero):
    """(marca, línea) si alguien hizo tres en raya; si no, None."""
    for linea in LINEAS:
        a, b, c = (tablero[i] for i in linea)
        if a != '.' and a == b == c:
            return a, linea
    return None


def lleno(tablero):
    return '.' not in tablero


def otra(marca):
    return 'o' if marca == 'x' else 'x'
