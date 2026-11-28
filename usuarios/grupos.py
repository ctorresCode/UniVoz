"""
Grupos de chat entre amigos (quienes se siguen mutuamente).

  * Los mensajes de un grupo son Mensaje con `grupo` (sin destinatario): fotos privadas, stickers,
    responder, editar, borrar... funcionan igual que en un chat de dos (usuarios/views.py enviar_mensaje).
  * Solo se puede añadir a amigos mutuos sin bloqueos, como mucho Grupo.MAX_INTEGRANTES personas.
  * Quien crea el grupo es administrador: añade, quita, cambia nombre y foto y nombra administradores.
    Si se va el último administrador, pasa a serlo la persona más antigua del grupo.
  * Quien entra solo ve los mensajes desde que lo añadieron (Integrante.desde); quien sale o es
    quitado ya no puede leer el grupo. Cualquiera puede salir o silenciarlo (sin avisos push).
  * Los mensajes de alguien que bloqueaste se ven como “Mensaje de una persona que bloqueaste”.
  * Avisos del grupo en gris (“Ana creó el grupo”, “Bob salió del grupo”): Mensaje.es_aviso.
"""
import logging

from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count, F, IntegerField, Max, Min, OuterRef, Q, Subquery
from django.db.models.functions import Coalesce
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.http import require_GET, require_POST
from django.views.generic import TemplateView
from django.contrib.auth.mixins import LoginRequiredMixin
from django_ratelimit.core import is_ratelimited

from foro.limites import limite_chat
from foro.push import avisar, foto_de
from foro.utils import MAX_LADO_AVATAR, a_int, limpiar_texto, procesar_imagenes
from usuarios.bloqueos import hay_bloqueo, ids_bloqueo
from usuarios.models import Grupo, Integrante, Mensaje, UsuarioForo

logger = logging.getLogger(__name__)

MENSAJES_POR_PAGINA = 50


# ---------- Reglas ----------

def amigos_de(usuario):
    """Quienes se siguen mutuamente con `usuario` (los únicos que puede meter en un grupo)."""
    return usuario.seguidos.filter(seguidos=usuario, is_active=True)


def integrante_de(usuario, grupo_id):
    """Su fila de Integrante en ese grupo, o 404 (si no es integrante, el grupo “no existe”)."""
    return get_object_or_404(Integrante.objects.select_related('grupo'), grupo_id=grupo_id, usuario=usuario)


def mensajes_visibles(integrante):
    """Los mensajes que puede ver: solo desde que lo añadieron."""
    return Mensaje.objects.filter(grupo_id=integrante.grupo_id, id__gt=integrante.desde)


def ids_integrantes(grupo):
    return list(Integrante.objects.filter(grupo=grupo).values_list('usuario_id', flat=True))


def ultimo_id(grupo):
    return Mensaje.objects.filter(grupo=grupo).order_by('-id').values_list('id', flat=True).first() or 0


def aviso(grupo, actor, texto):
    """Aviso en gris dentro del grupo (“Ana añadió a Bob”)."""
    return Mensaje.objects.create(grupo=grupo, remitente=actor, contenido=texto, es_aviso=True)


def avisar_integrantes(grupo, cambio=False):
    """El websocket privado de cada integrante: hay algo nuevo (o, con cambio, algo editado/borrado)."""
    from foro.notificaciones import avisar_cambio_en_chat, avisar_en_vivo, grupo_usuario
    if cambio:
        avisar_cambio_en_chat(*UsuarioForo.objects.filter(pk__in=ids_integrantes(grupo)))
    else:
        avisar_en_vivo(*(grupo_usuario(uid) for uid in ids_integrantes(grupo)))


def notificar_mensaje(grupo, remitente, texto):
    """Push a los integrantes (menos quien escribe, quien lo silenció y quien tiene un bloqueo con él)."""
    bloqueos = ids_bloqueo(remitente)
    url = reverse('chat_grupo', args=[grupo.pk])
    for integrante in Integrante.objects.filter(grupo=grupo, silenciado=False).exclude(usuario=remitente).select_related('usuario'):
        if integrante.usuario_id in bloqueos:
            continue
        # Título: el grupo; cada línea “bob: hola” (sw.js); la foto de quien escribe (la del grupo es privada y caduca)
        avisar(integrante.usuario, grupo.nombre, texto, url, clave_antispam=f'grupo:{grupo.pk}', repetir_en_silencio=True,
               extra={'acumular': True, 'remitente': remitente.username, 'grupo': grupo.nombre, 'icono': foto_de(remitente)})


def asegurar_admin(grupo):
    """Si nadie es administrador, pasa a serlo la persona más antigua del grupo."""
    if not Integrante.objects.filter(grupo=grupo, admin=True).exists():
        primero = Integrante.objects.filter(grupo=grupo).order_by('unido', 'id').first()
        if primero:
            primero.admin = True
            primero.save(update_fields=['admin'])
            aviso(grupo, primero.usuario, f'{primero.usuario.username} ahora es administrador')


def validar_nuevos(usuario, nombres, grupo=None):
    """(personas, error): amigos mutuos de `usuario`, sin bloqueos, que caben en el grupo."""
    personas = list(amigos_de(usuario).filter(username__in=nombres))
    personas = [p for p in personas if not hay_bloqueo(usuario, p)]
    if grupo is not None:
        ya = set(ids_integrantes(grupo))
        personas = [p for p in personas if p.pk not in ya]
        total = len(ya) + len(personas)
    else:
        total = len(personas) + 1
    if not personas:
        return None, 'Elige a tus amigos (quienes se siguen contigo).'
    if total > Grupo.MAX_INTEGRANTES:
        return None, f'Un grupo puede tener como mucho {Grupo.MAX_INTEGRANTES} personas.'
    return personas, None


def lectura_de_todos(grupo, usuario):
    """Hasta qué mensaje leyeron TODOS los demás (para el doble check del grupo)."""
    return Integrante.objects.filter(grupo=grupo).exclude(usuario=usuario).aggregate(m=Min('leido_hasta'))['m'] or 0


def marcar_leido(integrante):
    """Leyó hasta el último mensaje: a los demás se les actualizan los checks al momento."""
    from foro.notificaciones import avisar_lectura_en_chat
    ultimo = ultimo_id(integrante.grupo)
    if ultimo > integrante.leido_hasta:
        integrante.leido_hasta = ultimo
        integrante.save(update_fields=['leido_hasta'])
        for otro in UsuarioForo.objects.filter(pk__in=ids_integrantes(integrante.grupo)).exclude(pk=integrante.usuario_id):
            avisar_lectura_en_chat(otro)


def grupos_de(usuario):
    """Sus grupos para la lista de chats, con el último mensaje que puede ver y cuántos no ha leído."""
    visibles = Mensaje.objects.filter(grupo=OuterRef('grupo'), id__gt=OuterRef('desde'))
    filas = (Integrante.objects.filter(usuario=usuario).select_related('grupo').annotate(
        _ultimo=Subquery(visibles.order_by('-id').values('id')[:1], output_field=IntegerField()),
        _sin_leer=Coalesce(Subquery(
            visibles.filter(id__gt=OuterRef('leido_hasta')).exclude(remitente=usuario).exclude(es_aviso=True)
            .order_by().values('grupo').annotate(n=Count('*')).values('n'), output_field=IntegerField()), 0),
        _n=Subquery(Integrante.objects.filter(grupo=OuterRef('grupo')).order_by().values('grupo')
                    .annotate(n=Count('*')).values('n'), output_field=IntegerField()),
    ))
    grupos = []
    for fila in filas:
        g = fila.grupo
        g.es_grupo, g.ultimo_mensaje, g.mensajes_sin_leer, g.n_integrantes = True, fila._ultimo or 0, fila._sin_leer, fila._n
        g.silenciado = fila.silenciado
        grupos.append(g)
    return grupos


def conversaciones(usuario):
    """La lista de chats: amigos y grupos mezclados, el de mensaje más reciente primero."""
    from usuarios import presencia
    from usuarios.views import amigos_para_chatear
    amigos = list(presencia.anotar_lista(usuario, amigos_para_chatear(usuario)))
    todos = amigos + grupos_de(usuario)
    return sorted(todos, key=lambda c: (-(c.ultimo_mensaje or 0), (getattr(c, 'nombre', None) or c.username).lower()))


def clave_tiene_grupos(usuario_id):
    return f'tiene-grupos:{usuario_id}'


def tiene_grupos(usuario_id):
    """¿Está en algún grupo? En caché: quien no tiene grupos no paga ninguna consulta extra por página."""
    from django.core.cache import cache
    valor = cache.get(clave_tiene_grupos(usuario_id))
    if valor is None:
        valor = Integrante.objects.filter(usuario_id=usuario_id).exists()
        cache.set(clave_tiene_grupos(usuario_id), valor, 24 * 3600)
    return valor


def olvidar_tiene_grupos(ids):
    from django.core.cache import cache
    cache.delete_many([clave_tiene_grupos(i) for i in ids])


def contadores(usuario):
    """Para /estado/: mensajes de grupo sin leer y el último id que puede ver (una consulta, si tiene grupos)."""
    if not tiene_grupos(usuario.pk):
        return 0, 0
    datos = Mensaje.objects.filter(
        grupo__integrantes__usuario=usuario, id__gt=F('grupo__integrantes__desde')
    ).aggregate(ultimo=Max('id'), sin_leer=Count('id', filter=Q(id__gt=F('grupo__integrantes__leido_hasta'))
                                                  & ~Q(remitente=usuario) & Q(es_aviso=False)))
    return datos['ultimo'] or 0, datos['sin_leer'] or 0


def copia_de_grupo(grupo, desde=0, cuantos=15):
    """Los últimos mensajes del grupo como texto (para una denuncia hecha desde el grupo)."""
    mensajes = list(Mensaje.objects.filter(grupo=grupo, id__gt=desde, es_aviso=False).select_related('remitente')
                    .order_by('-id')[:cuantos])[::-1]
    return '\n'.join(f'[{timezone.localtime(m.fecha_envio):%d/%m %H:%M}] {m.remitente.username}: {m.resumen or "(foto)"}' for m in mensajes)


# ---------- Vistas ----------

@login_required
@require_POST
def crear_grupo(request):
    if is_ratelimited(request, group='crear_grupo', key='user', rate='10/h', method='POST', increment=True):
        return JsonResponse({'error': 'Estás creando grupos muy rápido. Espera un rato.'}, status=429)
    nombre, error = limpiar_texto(request.POST.get('nombre'), Grupo.MAX_NOMBRE, nombre='El nombre del grupo')
    if error:
        return JsonResponse({'error': error}, status=400)
    personas, error = validar_nuevos(request.user, request.POST.getlist('integrante'))
    if error:
        return JsonResponse({'error': error}, status=400)
    if len(personas) < 2:
        return JsonResponse({'error': 'Un grupo necesita al menos 2 amigos además de ti.'}, status=400)
    foto = None
    if request.FILES.get('foto'):
        fotos, error = procesar_imagenes([request.FILES['foto']], max_mb=5, max_lado=MAX_LADO_AVATAR)
        if error:
            return JsonResponse({'error': error}, status=400)
        foto = fotos[0]
    with transaction.atomic():
        grupo = Grupo.objects.create(nombre=nombre, creador=request.user, foto=foto)
        Integrante.objects.create(grupo=grupo, usuario=request.user, admin=True)
        Integrante.objects.bulk_create(Integrante(grupo=grupo, usuario=p) for p in personas)
        olvidar_tiene_grupos(p.pk for p in personas)  # bulk_create no lanza señales
        aviso(grupo, request.user, f'{request.user.username} creó el grupo “{nombre}”')
    for p in personas:
        avisar(p, 'Nuevo grupo', f'{request.user.username} te añadió a “{nombre}”', reverse('chat_grupo', args=[grupo.pk]),
               clave_antispam=f'grupo:{grupo.pk}')
    return JsonResponse({'ok': True, 'url': reverse('chat_grupo', args=[grupo.pk])})


def _contexto_mensajes(usuario, integrante, mensajes, autor_anterior=None):
    """
    Lo que necesita cada mensaje del grupo: “leído por todos” (doble check), si se pone el nombre de
    quien habla (solo cuando cambia de persona o de día) y quién está bloqueado.
    """
    todos = lectura_de_todos(integrante.grupo, usuario)
    for m in mensajes:
        m.leido_por_todos = m.id <= todos
        m.mostrar_autor = m.es_aviso is False and (m.remitente_id != autor_anterior or getattr(m, 'mostrar_fecha', False))
        autor_anterior = None if m.es_aviso else m.remitente_id
    return {'ocultos': ids_bloqueo(usuario), 'en_grupo': True}


@method_decorator(limite_chat, name='post')
class GrupoView(LoginRequiredMixin, TemplateView):
    template_name = 'usuarios/mensajes.html'

    def get_context_data(self, **kwargs):
        from usuarios.stickers import MAX_STICKERS, PAQUETE_UNIVOZ
        from usuarios.views import con_hilos_compartidos, marcar_fechas
        context = super().get_context_data(**kwargs)
        yo = self.request.user
        integrante = integrante_de(yo, self.kwargs['pk'])
        grupo = integrante.grupo
        marcar_leido(integrante)

        conversacion = mensajes_visibles(integrante).select_related(
            'remitente', 'sticker', 'mensaje_respondido', 'mensaje_respondido__remitente', 'hilo_compartido')
        antes, desde = a_int(self.request.GET.get('antes')), a_int(self.request.GET.get('desde'))
        if desde:
            lista = list(conversacion.filter(id__gte=desde).order_by('-id')[:500])
            hay_mas = bool(lista) and conversacion.filter(id__lt=lista[-1].id).exists()
        else:
            if antes:
                conversacion = conversacion.filter(id__lt=antes)
            lista = list(conversacion.order_by('-id')[:MENSAJES_POR_PAGINA + 1])
            hay_mas = len(lista) > MENSAJES_POR_PAGINA
            lista = lista[:MENSAJES_POR_PAGINA]
        mensajes = con_hilos_compartidos(marcar_fechas(lista[::-1]), yo)
        context.update(_contexto_mensajes(yo, integrante, mensajes))

        from usuarios.fondos import PRESETS, fondo_para
        integrantes = list(Integrante.objects.filter(grupo=grupo).select_related('usuario').order_by('-admin', 'unido', 'id'))
        ya = {i.usuario_id for i in integrantes}
        context.update({
            'amigos': conversaciones(yo), 'grupo_activo': grupo, 'yo_integrante': integrante,
            'integrantes': integrantes, 'puede_escribir': True,
            'amigos_para_anadir': [a for a in amigos_de(yo).order_by('username') if a.pk not in ya] if integrante.admin else [],
            'max_integrantes': Grupo.MAX_INTEGRANTES,
            'hay_anteriores': hay_mas, 'primer_id': lista[-1].id if lista else None, 'mensajes': mensajes,
            'mis_stickers': yo.stickers.filter(oculto=False)[:MAX_STICKERS], 'paquete_univoz': PAQUETE_UNIVOZ,
            'amigos_grupo': list(amigos_de(yo).order_by('username')),
            'fondo': fondo_para(yo, grupo=grupo), 'fondos_presets': PRESETS,
        })
        return context

    def post(self, request, *args, **kwargs):
        from usuarios.views import enviar_mensaje
        if getattr(request, 'limited', False):
            return JsonResponse({'error': 'Estás enviando mensajes muy rápido. Espera un momento.'}, status=429)
        integrante = integrante_de(request.user, self.kwargs['pk'])
        grupo = integrante.grupo
        respuesta = enviar_mensaje(request, mensajes_visibles(integrante), {'grupo': grupo},
                                   lambda texto: notificar_mensaje(grupo, request.user, texto))
        if respuesta is not None:
            return respuesta
        return redirect('chat_grupo', pk=grupo.pk)


@login_required
@require_GET
def grupo_nuevos(request, pk):
    """Lo nuevo de un grupo abierto (como /mensajes/<usuario>/nuevos/): mensajes, checks y lista de chats."""
    from usuarios.views import con_hilos_compartidos, marcar_fechas
    integrante = integrante_de(request.user, pk)
    if request.GET.get('leer') == '1':
        marcar_leido(integrante)
    despues = a_int(request.GET.get('despues')) or 0
    visibles = mensajes_visibles(integrante)
    nuevos = list(visibles.filter(id__gt=despues).select_related(
        'remitente', 'sticker', 'mensaje_respondido', 'mensaje_respondido__remitente', 'hilo_compartido').order_by('id')[:100])
    anterior = visibles.filter(id__lte=despues).order_by('-id').values('fecha_envio', 'remitente_id', 'es_aviso').first()
    marcar_fechas(nuevos, timezone.localtime(anterior['fecha_envio']).date() if anterior else None)
    con_hilos_compartidos(nuevos, request.user)
    autor = anterior['remitente_id'] if anterior and not anterior['es_aviso'] else None
    extra = _contexto_mensajes(request.user, integrante, nuevos, autor_anterior=autor)
    html = ''.join(render_to_string('usuarios/partials/mensaje_chat.html', {'msj': m, **extra}, request) for m in nuevos)
    lista = render_to_string('usuarios/partials/lista_chats.html', {'amigos': conversaciones(request.user), 'grupo_activo': integrante.grupo}, request)
    n = Integrante.objects.filter(grupo=integrante.grupo).count()
    return JsonResponse({
        'mensajes': html, 'ultimo_id': nuevos[-1].id if nuevos else despues,
        'leidos_hasta': lectura_de_todos(integrante.grupo, request.user), 'amigos': lista,
        'presencia': {'en_linea': False, 'texto': f'{n} integrantes'},
    })


@login_required
@require_POST
def accion_grupo(request, pk, accion):
    """Añadir, quitar, hacer administrador, renombrar, cambiar foto, silenciar o salir."""
    if is_ratelimited(request, group='acciones_grupo', key='user', rate='60/h', method='POST', increment=True):
        return JsonResponse({'error': 'Vas muy rápido. Espera un momento.'}, status=429)
    yo = integrante_de(request.user, pk)
    grupo = yo.grupo
    usuario = request.user
    solo_admin = {'anadir', 'quitar', 'admin', 'renombrar', 'foto'}
    if accion in solo_admin and not yo.admin:
        return JsonResponse({'error': 'Solo los administradores pueden hacer eso.'}, status=403)

    if accion == 'silenciar':
        yo.silenciado = not yo.silenciado
        yo.save(update_fields=['silenciado'])
        return JsonResponse({'ok': True, 'mensaje': 'Grupo silenciado: no te llegarán avisos.' if yo.silenciado else 'Avisos del grupo activados.',
                             'silenciado': yo.silenciado})

    if accion == 'salir':
        with transaction.atomic():
            yo.delete()
            if not Integrante.objects.filter(grupo=grupo).exists():
                grupo.delete()  # el último en salir: el grupo desaparece (con sus mensajes)
                return JsonResponse({'ok': True, 'mensaje': 'Saliste del grupo.', 'destino': reverse('bandeja_mensajes')})
            aviso(grupo, usuario, f'{usuario.username} salió del grupo')
            asegurar_admin(grupo)
        avisar_integrantes(grupo)
        return JsonResponse({'ok': True, 'mensaje': 'Saliste del grupo.', 'destino': reverse('bandeja_mensajes')})

    if accion == 'anadir':
        personas, error = validar_nuevos(usuario, request.POST.getlist('integrante'), grupo)
        if error:
            return JsonResponse({'error': error}, status=400)
        with transaction.atomic():
            desde = ultimo_id(grupo)  # no verán lo de antes
            Integrante.objects.bulk_create(Integrante(grupo=grupo, usuario=p, desde=desde, leido_hasta=desde) for p in personas)
            olvidar_tiene_grupos(p.pk for p in personas)
            nombres = ', '.join(p.username for p in personas)
            aviso(grupo, usuario, f'{usuario.username} añadió a {nombres}')
        for p in personas:
            avisar(p, 'Nuevo grupo', f'{usuario.username} te añadió a “{grupo.nombre}”', reverse('chat_grupo', args=[grupo.pk]),
                   clave_antispam=f'grupo:{grupo.pk}')
        avisar_integrantes(grupo)
        return JsonResponse({'ok': True, 'mensaje': f'Añadiste a {nombres}.'})

    if accion in ('quitar', 'admin'):
        otro = Integrante.objects.filter(grupo=grupo, usuario__username=request.POST.get('usuario')).select_related('usuario').first()
        if otro is None or otro.pk == yo.pk:
            raise Http404
        if accion == 'quitar':
            otro.delete()
            aviso(grupo, usuario, f'{usuario.username} quitó a {otro.usuario.username}')
            mensaje = f'Quitaste a {otro.usuario.username} del grupo.'
        else:
            otro.admin = True
            otro.save(update_fields=['admin'])
            aviso(grupo, usuario, f'{usuario.username} hizo administrador a {otro.usuario.username}')
            mensaje = f'{otro.usuario.username} ahora es administrador.'
        avisar_integrantes(grupo)
        if accion == 'quitar':
            avisar_integrantes_usuario(otro.usuario_id)
        return JsonResponse({'ok': True, 'mensaje': mensaje})

    if accion == 'renombrar':
        nombre, error = limpiar_texto(request.POST.get('nombre'), Grupo.MAX_NOMBRE, nombre='El nombre del grupo')
        if error:
            return JsonResponse({'error': error}, status=400)
        if nombre != grupo.nombre:
            grupo.nombre = nombre
            grupo.save(update_fields=['nombre'])
            aviso(grupo, usuario, f'{usuario.username} cambió el nombre a “{nombre}”')
            avisar_integrantes(grupo)
        return JsonResponse({'ok': True, 'mensaje': 'Nombre actualizado.'})

    if accion == 'foto':
        if not request.FILES.get('foto'):
            return JsonResponse({'error': 'No se recibió ninguna imagen.'}, status=400)
        fotos, error = procesar_imagenes([request.FILES['foto']], max_mb=5, max_lado=MAX_LADO_AVATAR)
        if error:
            return JsonResponse({'error': error}, status=400)
        anterior = grupo.foto.name if grupo.foto else None
        grupo.foto = fotos[0]
        grupo.save(update_fields=['foto'])
        if anterior:
            try:
                grupo.foto.storage.delete(anterior)
            except Exception:
                logger.warning('No se pudo borrar la foto anterior del grupo %s', grupo.pk)
        aviso(grupo, usuario, f'{usuario.username} cambió la foto del grupo')
        avisar_integrantes(grupo)
        return JsonResponse({'ok': True, 'mensaje': 'Foto actualizada.'})

    raise Http404


def avisar_integrantes_usuario(usuario_id):
    from foro.notificaciones import avisar_en_vivo, grupo_usuario
    avisar_en_vivo(grupo_usuario(usuario_id))
