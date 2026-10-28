"""
Suspender y reactivar cuentas: lo mismo venga de donde venga (panel /moderacion/, o el panel de admin desde un
reporte o desde Usuarios).

  * Suspender: no puede iniciar sesión (su sesión abierta deja de valer en la siguiente petición), nadie puede
    escribirle ni llamarle, no recibe notificaciones y sus hilos y comentarios se ocultan. Esos llevan la marca
    oculto_por_suspension; lo que ya estaba oculto (por un reporte, por el equipo) no la lleva.
  * Reactivar: vuelve a entrar y vuelve a verse SOLO lo que ocultó la suspensión.
Nunca se suspende a un admin.
"""
from foro.models import Hilo, Respuesta
from foro.vivo import actualizar_visibilidad
from usuarios.models import UsuarioForo


def suspender(usuarios):
    """`usuarios`: queryset de UsuarioForo. Devuelve cuántas cuentas se suspendieron."""
    ids = list(usuarios.filter(is_active=True).exclude(rol=UsuarioForo.ROL_ADMIN).values_list('pk', flat=True))
    if not ids:
        return 0
    UsuarioForo.objects.filter(pk__in=ids).update(is_active=False)
    for modelo in (Hilo, Respuesta):
        modelo.objects.filter(autor_id__in=ids, activo=True).update(oculto_por_suspension=True)
        actualizar_visibilidad(modelo.objects.filter(autor_id__in=ids, oculto_por_suspension=True, activo=True), False)
    return len(ids)


def reactivar(usuarios):
    """Devuelve cuántas cuentas se reactivaron."""
    ids = list(usuarios.filter(is_active=False).values_list('pk', flat=True))
    if not ids:
        return 0
    UsuarioForo.objects.filter(pk__in=ids).update(is_active=True)
    for modelo in (Hilo, Respuesta):
        actualizar_visibilidad(modelo.objects.filter(autor_id__in=ids, oculto_por_suspension=True), True)
        modelo.objects.filter(autor_id__in=ids, oculto_por_suspension=True).update(oculto_por_suspension=False)
    return len(ids)
