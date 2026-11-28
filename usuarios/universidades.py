"""
Buscar una universidad por su sigla o por su nombre completo (buscador del tablón).

En la base de datos solo está la sigla (INTEC, UASD...); aquí, su nombre completo, para que quien
escribe “tecnológico” o “autónoma” también la encuentre. Sin tildes ni mayúsculas.
"""
import unicodedata

NOMBRES_COMPLETOS = {
    'UASD': 'Universidad Autónoma de Santo Domingo',
    'PUCMM': 'Pontificia Universidad Católica Madre y Maestra',
    'INTEC': 'Instituto Tecnológico de Santo Domingo',
    'UNPHU': 'Universidad Nacional Pedro Henríquez Ureña',
    'UNIBE': 'Universidad Iberoamericana',
    'UNAPEC': 'Universidad APEC',
    'O&M': 'Universidad Organización y Método',
    'UTESA': 'Universidad Tecnológica de Santiago',
    'UCSD': 'Universidad Católica Santo Domingo',
    'UNEV': 'Universidad Nacional Evangélica',
    'UAPA': 'Universidad Abierta para Adultos',
    'UNAD': 'Universidad Adventista Dominicana',
    'UFHEC': 'Universidad Federico Henríquez y Carvajal',
    'UCE': 'Universidad Central del Este',
    'ISFODOSU': 'Instituto Superior de Formación Docente Salomé Ureña',
    'UNICARIBE': 'Universidad del Caribe',
    'UAFAM': 'Universidad Agroforestal Fernando Arturo de Meriño',
}


def normalizar(texto):
    """minúsculas, sin tildes ni espacios de más: “Autónoma ” -> “autonoma”."""
    texto = unicodedata.normalize('NFD', (texto or '').strip().lower())
    return ' '.join(''.join(c for c in texto if unicodedata.category(c) != 'Mn').split())


def texto_de_busqueda(universidad):
    """Sigla + nombre completo, normalizados (va en data-buscar de cada pastilla)."""
    return normalizar(f'{universidad.nombre} {NOMBRES_COMPLETOS.get(universidad.nombre, "")}')


def buscar(texto, universidades):
    """La mejor coincidencia: sigla exacta, luego la sigla que empieza así, luego el nombre completo."""
    q = normalizar(texto)
    if not q:
        return None
    lista = list(universidades)
    for prueba in (lambda u: normalizar(u.nombre) == q,
                   lambda u: normalizar(u.nombre).startswith(q),
                   lambda u: q in texto_de_busqueda(u)):
        for u in lista:
            if prueba(u):
                return u
    return None
