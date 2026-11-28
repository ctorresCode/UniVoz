import json
import logging
from datetime import timedelta
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.views import redirect_to_login
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.db.models import Count, Exists, F, OuterRef, Q
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.text import Truncator
from django.views.decorators.http import require_GET, require_POST
from django.views.generic import CreateView, DeleteView, DetailView, TemplateView, UpdateView
from django_ratelimit.core import is_ratelimited

from foro.limites import (
    consumir_cuota,
    cuota_agotada,
    error_peticion,
    limite_busqueda,
    limite_excedido,
    limite_likes,
    limite_reportes,
)
from foro.models import (
    AvisoGlobal,
    Encuesta,
    Hilo,
    Notificacion,
    OpcionEncuesta,
    Reporte,
    Respuesta,
    RespuestaSugerencia,
    Sugerencia,
    Universidad,
    VotoEncuesta,
)
from foro import adjuntos_respuesta, filtro_imagenes
from foro.moderacion import crear_reporte, ocultar_si_llega_al_umbral
from foro.notificaciones import contadores_usuario, notificar, retirar_notificacion
from foro.utils import (
    MAX_COMENTARIO,
    MAX_HILO,
    MAX_SUGERENCIA,
    MAX_TITULO,
    a_int,
    asignar_imagenes_en_paralelo,
    es_htmx,
    limpiar_texto,
    pide_json,
    procesar_imagenes,
    referer_seguro,
)
from usuarios.bloqueos import hay_bloqueo, ids_bloqueo
from usuarios.models import MINUTOS_PARA_EDITAR, UsuarioForo
from usuarios import sugeridos

logger = logging.getLogger(__name__)

CAMPOS_IMAGEN_HILO = ('imagen', 'imagen2', 'imagen3', 'imagen4')
MSG_COMENTANDO_RAPIDO = "Estás comentando muy rápido. Espera un momento."
MSG_MUCHOS_REPORTES = "Has enviado muchos reportes. Intenta más tarde."


PREGUNTAS_BIENVENIDA = [
    ('¿Qué es UniVoz?', 'Una red social para los universitarios de República Dominicana.'),
    ('¿Cuánto cuesta?', 'Nada. Es gratis.'),
    ('¿Necesito el correo de la universidad?', 'No. Solo un nombre de usuario, una contraseña y tu universidad.'),
    ('¿Quién puede entrar?', 'Cualquier universitario de República Dominicana mayor de 18 años.'),
    ('¿Quién ve lo que publico?', 'Solo las personas que tienen cuenta en UniVoz.'),
    ('¿Cómo la pongo en el celular?', 'Abre univoz.com.do y toca “Instalar app”. En iPhone: Compartir y luego “Agregar a pantalla de inicio”.'),
]


def bienvenida(request):
    """Portada pública (sin sesión): qué es UniVoz, con las cifras y la Guerra de Campus reales (foro/portada.py). Es también lo que indexa Google."""
    from foro import portada
    return render(request, 'foro/bienvenida.html', {
        'cifras': portada.cifras(),
        'guerra': portada.guerra_publica(),
        'preguntas': PREGUNTAS_BIENVENIDA,
        'universidades': Universidad.cacheadas(),
    })


def leer_encuesta(request, archivos_subidos):
    """((opciones, días), None) si el hilo trae encuesta válida; (None, None) si no trae; (None, error)."""
    if request.POST.get('encuesta') != '1':
        return None, None
    if archivos_subidos:
        return None, 'Una encuesta no puede llevar fotos.'
    opciones, error = validar_opciones_encuesta(request.POST.getlist('opcion'))
    if error:
        return None, error
    dias = a_int(request.POST.get('duracion'))
    return (opciones, dias if dias in Encuesta.DURACIONES else 1), None


def validar_opciones_encuesta(textos):
    """(opciones limpias, None) o (None, error): de MIN a MAX_OPCIONES, de hasta 80 caracteres y sin repetir."""
    opciones = [t.strip() for t in textos if t and t.strip()]
    if not Encuesta.MIN_OPCIONES <= len(opciones) <= Encuesta.MAX_OPCIONES:
        return None, f'La encuesta necesita entre {Encuesta.MIN_OPCIONES} y {Encuesta.MAX_OPCIONES} opciones.'
    if any(len(t) > Encuesta.MAX_TEXTO_OPCION for t in opciones):
        return None, f'Cada opción puede tener como máximo {Encuesta.MAX_TEXTO_OPCION} caracteres.'
    if len({t.lower() for t in opciones}) != len(opciones):
        return None, 'Las opciones de la encuesta no pueden repetirse.'
    return opciones, None


DIAS_PRIMEROS_PASOS = 30


def primeros_pasos(usuario):
    """
    Tarjeta “Primeros pasos” del tablón para cuentas nuevas: foto de carnet, correo (para recuperar la
    cuenta), seguir a 3 personas y publicar el primer hilo. Cada paso se marca solo; desaparece al completarlos o al cerrarla.
    """
    if usuario.ocultar_primeros_pasos or usuario.date_joined < timezone.now() - timedelta(days=DIAS_PRIMEROS_PASOS):
        return None
    fila = UsuarioForo.objects.filter(pk=usuario.pk).annotate(
        n_seguidos=Count('seguidos', distinct=True),
        tiene_hilo=Exists(Hilo.objects.filter(autor_id=OuterRef('pk'))),
    ).values('n_seguidos', 'tiene_hilo').first() or {}
    n_seguidos = fila.get('n_seguidos', 0)
    pasos = [
        {'clave': 'foto', 'texto': 'Pon tu foto de carnet', 'hecho': bool(usuario.avatar),
         'url': reverse('editar_perfil')},
        {'clave': 'correo', 'texto': 'Añade tu correo', 'hecho': bool(usuario.email),
         'detalle': 'Falta confirmarlo' if usuario.email_pendiente else 'Para recuperar tu cuenta',
         'url': reverse('editar_perfil') + '#id_email'},
        {'clave': 'seguir', 'texto': 'Sigue a 3 personas', 'detalle': f'{min(n_seguidos, 3)} de 3',
         'hecho': n_seguidos >= 3, 'url': reverse('explorar')},
        {'clave': 'publicar', 'texto': 'Publica tu primer hilo', 'hecho': bool(fila.get('tiene_hilo')), 'url': '#publicar'},
    ]
    hechos = sum(p['hecho'] for p in pasos)
    if hechos == len(pasos):
        # Completada queda cerrada para siempre: si luego borras tu primer hilo (o dejas de seguir a
        # alguien) no vuelve a salir.
        UsuarioForo.objects.filter(pk=usuario.pk).update(ocultar_primeros_pasos=True)
        usuario.ocultar_primeros_pasos = True
        return None
    return {'pasos': pasos, 'hechos': hechos, 'total': len(pasos)}


class InicioView(LoginRequiredMixin, TemplateView):
    template_name = 'foro/inicio.html'
    items_por_pagina = 15

    def dispatch(self, request, *args, **kwargs):
        # Sin sesión, univoz.com.do muestra la portada pública en vez de mandar al login.
        if not request.user.is_authenticated and request.method in ('GET', 'HEAD'):
            return bienvenida(request)
        return super().dispatch(request, *args, **kwargs)

    def get(self, request, *args, **kwargs):
        busqueda = request.GET.get('q', '').strip()[:50]
        if 'universidad' in request.GET:
            # Buscador de universidades sin JavaScript (con JS la página va directa a ?uni=<id>).
            from usuarios.universidades import buscar
            uni = buscar(request.GET['universidad'][:80], Universidad.cacheadas())
            if uni is None:
                messages.info(request, 'No encontramos esa universidad. Prueba con su sigla, por ejemplo INTEC.')
            destino = reverse('inicio') + (f'?uni={uni.id}' if uni else '')
            if busqueda:
                destino += ('&' if uni else '?') + urlencode({'q': busqueda})
            return redirect(destino)
        universidad_id = a_int(request.GET.get('uni'))
        # Paginación por cursor ("los anteriores a este id"): cuesta lo mismo en la página 1 que en
        # la 100, a diferencia de OFFSET, que obliga a la BD a recorrer todo lo anterior.
        antes = a_int(request.GET.get('antes'))

        hilos = Hilo.objects.visibles_para(request.user).con_conteos(request.user)
        if universidad_id:
            hilos = hilos.filter(universidad_id=universidad_id)
        despues = a_int(request.GET.get('despues'))
        if despues and request.headers.get('HX-Request'):
            # Al volver al tablón donde estabas: los hilos publicados mientras tanto (para la pastilla
            # “↑ N hilos nuevos”), del más viejo al más nuevo.
            nuevos = list(hilos.filter(id__gt=despues).order_by('id')[:30])
            return render(request, 'foro/partials/hilos_lista.html', {'page_obj': nuevos, 'has_next': False})
        if antes:
            hilos = hilos.filter(id__lt=antes)
        hilos = hilos.order_by('-id')  # los ids crecen con la fecha de creación

        hilos_pagina = list(hilos[:self.items_por_pagina + 1])
        hay_siguiente = len(hilos_pagina) > self.items_por_pagina
        if hay_siguiente:
            hilos_pagina.pop()

        contexto_lista = {
            'page_obj': hilos_pagina,
            'has_next': hay_siguiente,
            'cursor_siguiente': hilos_pagina[-1].id if hilos_pagina else '',
            'busqueda_actual': busqueda,
            'uni_actual': universidad_id or '',
        }
        if request.headers.get('HX-Request') and antes:
            return render(request, 'foro/partials/hilos_lista.html', contexto_lista)

        universidades = Universidad.cacheadas()
        if busqueda:
            universidades = [u for u in universidades if busqueda.lower() in u.nombre.lower()]

        context = self.get_context_data(**kwargs)
        from foro.guerra import resumen as guerra_de_campus
        context.update(contexto_lista, universidades=universidades, primeros_pasos=primeros_pasos(request.user),
                       guerra=guerra_de_campus(request.user),
                       encuesta_max_opciones=Encuesta.MAX_OPCIONES)
        return self.render_to_response(context)

    def post(self, request, *args, **kwargs):
        referer = referer_seguro(request)

        if cuota_agotada(request, 'hilos'):
            return limite_excedido(request, "Estás publicando hilos muy rápido. Por favor, espera un momento.", referer)

        titulo, error = limpiar_texto(request.POST.get('titulo'), MAX_TITULO, requerido=False, nombre='El título')
        if error:
            return error_peticion(request, error, referer)

        contenido, error = limpiar_texto(request.POST.get('contenido'), MAX_HILO)
        if error:
            return error_peticion(request, error, referer)

        archivos_subidos = request.FILES.getlist('imagen')
        if len(archivos_subidos) > len(CAMPOS_IMAGEN_HILO):
            return error_peticion(request, "Solo puedes subir un máximo de 4 imágenes.", referer)

        encuesta, error = leer_encuesta(request, archivos_subidos)
        if error:
            return error_peticion(request, error, referer)

        anonimo = request.POST.get('anonimo') == '1'
        if anonimo:
            from foro.anonimo import error_anonimo
            error = error_anonimo(request, contenido)
            if error:
                return error_peticion(request, error, referer)

        imagenes, error = procesar_imagenes(archivos_subidos, max_mb=5)
        if error:
            return error_peticion(request, error, referer)

        idem_token = (request.POST.get('idem_token') or '')[:64]
        idem_key = f'idem_{request.user.id}_{idem_token}' if idem_token else None
        # add() es atómico: True = primera vez, False = ya existía (duplicado).
        # Con Redis caído (IGNORE_EXCEPTIONS) devuelve None: se deja publicar en vez de bloquear.
        if idem_key and cache.add(idem_key, True, 60) is False:
            return error_peticion(request, "Petición duplicada", referer, status=409)

        deshacer_subida = None
        try:
            nuevo_hilo = Hilo(
                titulo="Publicación anónima" if anonimo else (titulo or "Sin título"),  # el del formulario lleva tu usuario
                contenido=contenido,
                autor=request.user,
                universidad=request.user.universidad,
                anonimo=anonimo,
            )
            if imagenes:
                deshacer_subida = asignar_imagenes_en_paralelo(nuevo_hilo, CAMPOS_IMAGEN_HILO, imagenes)
            with transaction.atomic():
                nuevo_hilo.save()
                if encuesta:
                    opciones, dias = encuesta
                    nueva = Encuesta.objects.create(hilo=nuevo_hilo, cierra=timezone.now() + timedelta(days=dias))
                    OpcionEncuesta.objects.bulk_create(
                        OpcionEncuesta(encuesta=nueva, texto=texto, orden=i) for i, texto in enumerate(opciones)
                    )
        except Exception:
            logger.exception("Error creando hilo (usuario %s)", request.user.id)
            if deshacer_subida:
                deshacer_subida()  # no dejar imágenes huérfanas en R2
            if idem_key:
                cache.delete(idem_key)  # deja reintentar con el mismo token
            return error_peticion(
                request, "Ocurrió un error al intentar publicar. Intenta de nuevo.", referer, status=500
            )

        consumir_cuota(request, 'hilos')
        filtro_imagenes.pedir_revision(imagenes or [], request.user, hilo=nuevo_hilo)
        primeros_pasos(request.user)  # si era el último paso, la tarjeta queda cerrada para siempre

        if es_htmx(request):
            nuevo_hilo.conteo_respuestas = 0
            nuevo_hilo.les_gusta_al_usuario = False
            return render(request, 'foro/partials/tarjeta_hilo.html', {'hilo': nuevo_hilo})
        return redirect(referer)


COMENTARIOS_POR_TANDA = 30


def tanda_de_respuestas(respuestas, antes=None):
    """
    Los comentarios más recientes (30) en orden de conversación; los anteriores se piden con
    “Ver N comentarios anteriores” (?antes=<id>). Un hilo viral con cientos de comentarios ya no
    carga una página enorme, y tu comentario nuevo y los que llegan en vivo siguen apareciendo abajo.
    """
    if antes:
        respuestas = respuestas.filter(id__lt=antes)
    tanda = list(respuestas.order_by('-id')[:COMENTARIOS_POR_TANDA + 1])
    hay_mas = len(tanda) > COMENTARIOS_POR_TANDA
    tanda = tanda[:COMENTARIOS_POR_TANDA][::-1]
    anteriores = respuestas.filter(id__lt=tanda[0].id).count() if hay_mas else 0
    return {'respuestas': tanda, 'anteriores': anteriores, 'cursor': tanda[0].id if tanda else ''}


def vista_previa_hilo(request, hilo):
    """Lo que enseñan WhatsApp, Instagram, X... al compartir el enlace del hilo (etiquetas og: de base.html)."""
    if hilo.anonimo:  # ni nombre ni foto del autor, como dentro de la app
        quien = 'Anónimo' + (f' de {hilo.universidad.nombre}' if hilo.universidad else '')
    else:
        quien = hilo.autor.username
    imagenes = hilo.imagenes_lista
    return {
        'og_titulo': f'{quien} en UniVoz',
        'og_descripcion': Truncator(' '.join(hilo.contenido.split())).chars(180) or 'Mira esta publicación en UniVoz.',
        'og_imagen': request.build_absolute_uri(imagenes[0].url) if imagenes else '',
        'og_noindex': True,  # se ve con el enlace, pero no sale en Google
    }


class detalleHilo(DetailView):
    """
    El hilo con sus respuestas. Se puede LEER sin cuenta (quien recibe el enlace por WhatsApp ve el hilo,
    no la página de entrar); comentar, dar like o votar sí piden cuenta (static/js/publico.js).
    """
    model = Hilo
    template_name = 'foro/detalle_hilo.html'
    context_object_name = 'hilo'
    slug_field = 'public_id'
    slug_url_kwarg = 'public_id'

    def dispatch(self, request, *args, **kwargs):
        if request.method != 'GET' and not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        return super().dispatch(request, *args, **kwargs)

    def get_queryset(self):
        return Hilo.objects.filter(activo=True, autor__isnull=False).con_conteos(self.request.user)

    def get_object(self, queryset=None):
        hilo = super().get_object(queryset)
        if hay_bloqueo(self.request.user, hilo.autor_id):
            raise Http404
        return hilo

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['moderador_hilo'] = self.object.autor_id == self.request.user.pk
        respuestas = self.respuestas_visibles()
        context.update(tanda_de_respuestas(respuestas))
        context['total_respuestas'] = context['anteriores'] + len(context['respuestas'])
        context.update(vista_previa_hilo(self.request, self.object))
        context.update(adjuntos_respuesta.contexto_stickers(self.request.user))
        return context

    def respuestas_visibles(self):
        return Respuesta.objects.visibles_para(self.request.user).filter(
            hilo=self.object, respuesta_padre__isnull=True
        ).select_related('autor', 'autor__universidad').annotate(
            conteo_likes=Count('likes', distinct=True),
            conteo_respuestas_hijas=Count('respuestas_hijas', filter=Q(respuestas_hijas__activo=True), distinct=True),
            les_gusta_al_usuario=Exists(
                Respuesta.likes.through.objects.filter(respuesta_id=OuterRef('pk'), usuarioforo_id=self.request.user.pk)
            ),
        )

    def get(self, request, *args, **kwargs):
        antes = a_int(request.GET.get('antes'))
        if antes and request.headers.get('HX-Request'):  # “Ver comentarios anteriores”
            self.object = self.get_object()
            return render(request, 'foro/partials/tanda_respuestas.html', {
                **tanda_de_respuestas(self.respuestas_visibles(), antes),
                'moderador_hilo': self.object.autor_id == request.user.pk,
            })
        return super().get(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        self.object = self.get_object()
        destino = reverse('detalle_hilo', kwargs={'public_id': self.object.public_id})

        if cuota_agotada(request, 'comentarios'):
            return limite_excedido(request, MSG_COMENTANDO_RAPIDO, destino)

        campos, archivos, error = adjuntos_respuesta.leer(request)
        if error:
            return error_peticion(request, error, destino)

        with transaction.atomic():
            respuesta = self.object.respuestas.create(autor=request.user, **campos)
            filtro_imagenes.pedir_revision(archivos, request.user, respuesta=respuesta)
        consumir_cuota(request, 'comentarios')
        return redirect(destino)


@login_required
def detalle_respuesta(request, public_id):
    destino = reverse('detalle_respuesta', kwargs={'public_id': public_id})
    respuesta_actual = get_object_or_404(
        Respuesta.objects.select_related('autor', 'autor__universidad', 'hilo', 'hilo__autor', 'respuesta_padre'), public_id=public_id, activo=True, hilo__activo=True,
        autor__isnull=False, hilo__autor__isnull=False,
    )
    if hay_bloqueo(request.user, respuesta_actual.autor_id) or hay_bloqueo(request.user, respuesta_actual.hilo.autor_id):
        raise Http404

    if request.method == 'POST':
        if cuota_agotada(request, 'comentarios'):
            return limite_excedido(request, MSG_COMENTANDO_RAPIDO, destino)

        campos, archivos, error = adjuntos_respuesta.leer(request)
        if error:
            return error_peticion(request, error, destino)

        with transaction.atomic():
            nueva = Respuesta.objects.create(
                autor=request.user, hilo=respuesta_actual.hilo, respuesta_padre=respuesta_actual, **campos,
            )
            filtro_imagenes.pedir_revision(archivos, request.user, respuesta=nueva)
        consumir_cuota(request, 'comentarios')
        return redirect(destino)

    respuestas_hijas = Respuesta.objects.visibles_para(request.user).filter(
        respuesta_padre=respuesta_actual
    ).select_related('autor', 'autor__universidad').annotate(
        conteo_likes=Count('likes', distinct=True),
        conteo_respuestas_hijas=Count('respuestas_hijas', filter=Q(respuestas_hijas__activo=True), distinct=True),
        les_gusta_al_usuario=Exists(
            Respuesta.likes.through.objects.filter(respuesta_id=OuterRef('pk'), usuarioforo_id=request.user.pk)
        ),
    )
    antes = a_int(request.GET.get('antes'))
    tanda = tanda_de_respuestas(respuestas_hijas, antes)
    if antes and request.headers.get('HX-Request'):  # “Ver respuestas anteriores”
        return render(request, 'foro/partials/tanda_respuestas.html', {
            **tanda, 'moderador_hilo': respuesta_actual.hilo.autor_id == request.user.pk,
        })

    return render(request, 'foro/detalle_respuesta.html', {
        **adjuntos_respuesta.contexto_stickers(request.user),
        'respuesta': respuesta_actual,
        **tanda, 'total_respuestas': tanda['anteriores'] + len(tanda['respuestas']),
        'moderador_hilo': respuesta_actual.hilo.autor_id == request.user.pk,
    })


@login_required
@require_POST
def editar_respuesta(request, public_id):
    """Su autor la edita (texto y foto) durante los primeros 15 minutos. Responde JSON (static/js/editar-respuesta.js)."""
    respuesta = get_object_or_404(Respuesta, public_id=public_id, autor=request.user, activo=True, hilo__activo=True)
    if not respuesta.se_puede_editar:
        return JsonResponse({'error': f'Solo puedes editar tu respuesta durante los primeros {MINUTOS_PARA_EDITAR} minutos.'}, status=400)
    if is_ratelimited(request, group='editar_respuesta', key='user', rate='30/h', method='POST', increment=True):
        return JsonResponse({'error': 'Estás editando muy rápido. Espera un momento.'}, status=429)
    archivos, error = adjuntos_respuesta.editar(request, respuesta)
    if error:
        return JsonResponse({'error': error}, status=400)
    respuesta.editado = True
    with transaction.atomic():
        respuesta.save(update_fields=['contenido', 'imagen', 'editado'])
        filtro_imagenes.pedir_revision(archivos, request.user, respuesta=respuesta)
    return JsonResponse({'ok': True})


@login_required
@require_POST
@limite_likes
def boton_like(request, hilo_id):
    if getattr(request, 'limited', False):
        return limite_excedido(request, "Vas muy rápido con los likes. Espera un momento.", referer_seguro(request))

    with transaction.atomic():
        hilo = get_object_or_404(Hilo.objects.select_for_update(), pk=hilo_id, activo=True)

        if hilo.likes.filter(id=request.user.id).exists():
            hilo.likes.remove(request.user)
            hilo.les_gusta_al_usuario = False
        else:
            hilo.likes.add(request.user)
            hilo.les_gusta_al_usuario = True

        # Se cuentan los likes reales (no ±1): si el contador guardado se desfasó alguna vez
        # (p. ej. hilos de antes de crearlo), se corrige solo en vez de llegar a -1.
        hilo.likes_count = hilo.likes.count()
        hilo.save(update_fields=['likes_count'])

    return render(request, 'foro/partials/boton_like.html', {'hilo': hilo})


@login_required
@require_POST
@limite_likes
def Like_respuesta(request, respuesta_id):
    if getattr(request, 'limited', False):
        return limite_excedido(request, "Vas muy rápido con los likes. Espera un momento.", referer_seguro(request))

    with transaction.atomic():
        respuesta = get_object_or_404(
            Respuesta.objects.select_for_update(), id=respuesta_id, activo=True, hilo__activo=True
        )
        if respuesta.likes.filter(id=request.user.id).exists():
            respuesta.likes.remove(request.user)
            respuesta.les_gusta_al_usuario = False
        else:
            respuesta.likes.add(request.user)
            respuesta.les_gusta_al_usuario = True
        respuesta.conteo_likes = respuesta.likes.count()
    return render(request, 'foro/partials/boton_like_respuesta.html', {'respuesta': respuesta})


@login_required
@limite_busqueda
def explorar_usuarios(request):
    """
    Explorar: buscar por nombre y/o filtrar por universidad. Cada resultado es un mini carnet con el estilo que
    eligió esa persona (usuarios/estilo_carnet.py), su universidad, su insignia y el botón de seguir.
    En el buscador del lateral del tablón (HX-Target resultados-sidebar) va la lista compacta.
    """
    if getattr(request, 'limited', False):
        return limite_excedido(request, "Estás buscando muy rápido. Espera un momento.", referer_seguro(request))

    from usuarios import invitaciones
    from usuarios.models import Universidad

    query = request.GET.get('q_usuarios', '').strip()[:50]
    lateral = request.headers.get('HX-Target') == 'resultados-sidebar'
    universidades = Universidad.cacheadas()
    uni_id = a_int(request.GET.get('uni'))
    uni_actual = next((u for u in universidades if u.pk == uni_id), None)
    usuarios = []

    if query or uni_actual:
        Seguimiento = UsuarioForo.seguidos.through
        qs = UsuarioForo.objects.filter(is_active=True).exclude(id__in={request.user.id, *ids_bloqueo(request.user)})
        if query:
            qs = qs.filter(username__icontains=query)
        if uni_actual:
            qs = qs.filter(universidad=uni_actual)
        qs = qs.select_related('universidad').annotate(
            lo_sigo=Exists(Seguimiento.objects.filter(from_usuarioforo_id=request.user.pk, to_usuarioforo_id=OuterRef('pk'))),
            me_sigue=Exists(Seguimiento.objects.filter(from_usuarioforo_id=OuterRef('pk'), to_usuarioforo_id=request.user.pk)),
            n_seguidores=Count('seguidores', distinct=True),
            n_invitados=Count('invitados', filter=Q(invitados__invitacion_contada__isnull=False, invitados__is_active=True),
                              distinct=True),
        )
        # Con búsqueda: primero quien empieza por lo escrito; sin búsqueda: los más seguidos de esa universidad
        qs = qs.order_by('-n_seguidores', 'username') if not query else qs.order_by('username')
        usuarios = list(qs[:50])
        if query:
            q = query.lower()
            usuarios.sort(key=lambda u: (not u.username.lower().startswith(q), u.username.lower()))
        for u in usuarios:
            u.insignia = invitaciones.insignia(u.n_invitados)

    contexto = {'usuarios': usuarios, 'query': query, 'lateral': lateral, 'universidades': universidades,
                'uni_actual': uni_actual, 'buscando': bool(query or uni_actual)}
    # "Personas que quizás conozcas": solo en Explorar sin búsqueda ni filtro
    if not contexto['buscando'] and not lateral:
        contexto['sugeridas'] = sugeridos.para(request.user, 8)
    if request.headers.get('HX-Request') and not request.headers.get('HX-Boosted'):
        return render(request, 'foro/partials/resultados_usuarios.html', contexto)
    return render(request, 'foro/explorar.html', contexto)


@login_required
def notificaciones(request):
    todas = list(
        Notificacion.objects.filter(destinatario=request.user)
        .select_related('hilo', 'respuesta', 'sugerencia', 'respuesta_sugerencia', 'destinatario', 'partida')
        .prefetch_related('actores')[:200]
    )

    ahora = timezone.now()
    grupos = {'semana': [], 'mes': [], 'anteriores': []}
    ids_no_leidas = set()

    for notif in todas:
        if not notif.leido:
            ids_no_leidas.add(notif.id)

        if notif.ultima_actividad >= ahora - timedelta(days=7):
            grupos['semana'].append(notif)
        elif notif.ultima_actividad >= ahora - timedelta(days=30):
            grupos['mes'].append(notif)
        else:
            grupos['anteriores'].append(notif)

    if ids_no_leidas:
        # update() no dispara auto_now, así que no reordena las notificaciones.
        Notificacion.objects.filter(id__in=ids_no_leidas).update(leido=True)

    contexto = {'grupos': grupos, 'ids_no_leidas': ids_no_leidas}

    if request.headers.get('HX-Request') == 'true':
        return render(request, 'foro/partials/notificaciones_lista.html', contexto)
    return render(request, 'foro/notificaciones.html', contexto)


@login_required
@require_GET
def estado_tiempo_real(request):
    """
    Contadores privados para refrescar badges y el chat del usuario (nunca pasan por /vivo/, que es público).
    La web lo consulta periódicamente (ver base.html) en lugar de escuchar tablas privadas.
    """
    from usuarios import presencia
    # “En línea” también sin websocket (la página solo consulta si está a la vista). Lo detecte quien
    # lo detecte primero (esta consulta o el websocket), los amigos lo ven al momento.
    if presencia.marcar(request.user.pk):
        presencia.avisar_que_volvio(request.user)
    from juegos.servicio import pendientes, reto_para_cartel
    # + retos que te esperan y partidas en las que te toca: el puntito rojo de Juegos (solo aquí, no en cada página).
    # Si hay alguno, el reto más reciente para el cartel al instante (static/js/retos.js).
    datos = contadores_usuario(request.user) | {'juegos': pendientes(request.user)}
    if datos['juegos']:
        reto = reto_para_cartel(request.user)
        if reto:
            datos['reto'] = reto
    return JsonResponse(datos)


class SugerenciasCreateView(LoginRequiredMixin, CreateView):
    model = Sugerencia
    fields = ['contenido']
    template_name = 'foro/sugerencias.html'
    success_url = reverse_lazy('sugerencias')

    def post(self, request, *args, **kwargs):
        if cuota_agotada(request, 'sugerencias'):
            return limite_excedido(request, 'Estás enviando sugerencias muy rápido.', reverse('sugerencias'))
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        contenido, error = limpiar_texto(form.cleaned_data['contenido'], MAX_SUGERENCIA, nombre='El texto de la idea')
        if error:
            form.add_error('contenido', error)
            return self.form_invalid(form)
        form.instance.contenido = contenido
        form.instance.usuario = self.request.user
        respuesta = super().form_valid(form)
        consumir_cuota(self.request, 'sugerencias')
        return respuesta

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['sugerencias'] = Sugerencia.objects.con_conteos(self.request.user)[:50]
        return context


@login_required
def editar_sugerencia(request, public_id):
    """Solo el autor puede editar su idea (a los demás: 404). Queda marcada como “editada”."""
    sugerencia = get_object_or_404(Sugerencia, public_id=public_id, usuario=request.user)
    # Al terminar se vuelve al buzón, justo a la tarjeta de esta idea (no a la idea sola).
    destino = reverse('sugerencias') + f'#sugerencia-{sugerencia.id}'
    contenido, error = sugerencia.contenido, None
    if request.method == 'POST':
        if is_ratelimited(request, group='editar_sugerencia', key='user', rate='30/h', method='POST', increment=True):
            return limite_excedido(request, 'Estás editando muy rápido. Espera un momento.', destino)
        contenido, error = limpiar_texto(request.POST.get('contenido'), MAX_SUGERENCIA, nombre='El texto de la idea')
        if not error:
            if contenido != sugerencia.contenido:
                sugerencia.contenido = contenido
                sugerencia.editada = True
                sugerencia.save(update_fields=['contenido', 'editada'])
                messages.success(request, 'Idea actualizada.')
            return redirect(destino)
    return render(request, 'foro/editar_sugerencia.html', {
        'sugerencia': sugerencia, 'contenido': contenido, 'error': error, 'max': MAX_SUGERENCIA, 'destino': destino,
    })


@login_required
@require_POST
def eliminar_sugerencia(request, public_id):
    """Solo el autor puede borrar su idea; se van con ella sus comentarios, votos y notificaciones."""
    sugerencia = get_object_or_404(Sugerencia, public_id=public_id, usuario=request.user)
    sugerencia.delete()
    destino = reverse('sugerencias')
    if pide_json(request):
        return JsonResponse({'ok': True, 'mensaje': 'Idea eliminada.', 'destino': destino})
    messages.success(request, 'Idea eliminada.')
    return redirect(destino)


@login_required
def detalle_sugerencia(request, public_id):
    destino = reverse('detalle_sugerencia', kwargs={'public_id': public_id})
    sugerencia = get_object_or_404(Sugerencia.objects.con_conteos(request.user), public_id=public_id)

    if request.method == 'POST':
        if cuota_agotada(request, 'comentarios'):
            return limite_excedido(request, MSG_COMENTANDO_RAPIDO, destino)

        contenido, error = limpiar_texto(request.POST.get('contenido'), MAX_COMENTARIO, nombre='El comentario')
        if error:
            return error_peticion(request, error, destino)

        respuesta_padre = None
        padre_raw = request.POST.get('respuesta_padre_id')
        if padre_raw:
            padre_id = a_int(padre_raw)
            if padre_id is None:
                raise Http404
            respuesta_padre = get_object_or_404(RespuestaSugerencia, pk=padre_id, sugerencia=sugerencia)

        nueva = RespuestaSugerencia.objects.create(
            sugerencia=sugerencia,
            respuesta_padre=respuesta_padre,
            autor=request.user,
            contenido=contenido
        )
        consumir_cuota(request, 'comentarios')

        destinatario = respuesta_padre.autor if respuesta_padre else sugerencia.usuario
        notificar(
            destinatario, Notificacion.TIPO_COMENTARIO_SUGERENCIA, request.user,
            actualizar={'respuesta_sugerencia': nueva}, sugerencia=sugerencia,
        )
        return redirect(destino)

    respuestas_principales = sugerencia.respuestas.filter(respuesta_padre__isnull=True).select_related('autor', 'autor__universidad').prefetch_related(
        'likes',
        'respuestas_hijas__autor__universidad',
        'respuestas_hijas__likes',
        'respuestas_hijas__respuestas_hijas'
    )

    return render(request, 'foro/detalle_sugerencia.html', {
        'sugerencia': sugerencia,
        'respuestas': respuestas_principales
    })


@login_required
@require_POST
@limite_likes
def interaccion_sugerencia(request, public_id, accion):
    destino = referer_seguro(request, reverse('sugerencias'))

    if getattr(request, 'limited', False):
        return limite_excedido(request, "Vas muy rápido. Espera un momento.", destino)

    if accion not in ('like', 'dislike'):
        raise Http404

    with transaction.atomic():
        sugerencia = get_object_or_404(Sugerencia.objects.select_for_update(), public_id=public_id)
        ya_like = sugerencia.likes.filter(id=request.user.id).exists()

        if accion == 'like':
            if ya_like:
                sugerencia.likes.remove(request.user)
            else:
                sugerencia.likes.add(request.user)
                sugerencia.dislikes.remove(request.user)
        else:
            if sugerencia.dislikes.filter(id=request.user.id).exists():
                sugerencia.dislikes.remove(request.user)
            else:
                sugerencia.dislikes.add(request.user)
                sugerencia.likes.remove(request.user)

        tiene_like = accion == 'like' and not ya_like
        if tiene_like:
            notificar(sugerencia.usuario, Notificacion.TIPO_LIKE_SUGERENCIA, request.user, sugerencia=sugerencia)
        elif ya_like:
            retirar_notificacion(
                sugerencia.usuario, Notificacion.TIPO_LIKE_SUGERENCIA, [request.user.pk], sugerencia=sugerencia
            )

    return redirect(destino)


@login_required
@require_POST
@limite_likes
def like_respuesta_sugerencia(request, respuesta_id):
    if getattr(request, 'limited', False):
        return limite_excedido(request, "Vas muy rápido con los likes. Espera un momento.", referer_seguro(request))

    respuesta = get_object_or_404(RespuestaSugerencia.objects.select_related('sugerencia'), id=respuesta_id)
    if respuesta.likes.filter(id=request.user.id).exists():
        respuesta.likes.remove(request.user)
    else:
        respuesta.likes.add(request.user)
    return redirect(referer_seguro(request, reverse('detalle_sugerencia', kwargs={'public_id': respuesta.sugerencia.public_id})))


@login_required
def detalle_respuesta_sugerencia(request, pk):
    destino = reverse('detalle_respuesta_sugerencia', kwargs={'pk': pk})
    respuesta_actual = get_object_or_404(RespuestaSugerencia.objects.select_related('sugerencia', 'autor'), pk=pk)
    sugerencia = respuesta_actual.sugerencia

    if request.method == 'POST':
        if cuota_agotada(request, 'comentarios'):
            return limite_excedido(request, 'Estás comentando muy rápido.', destino)

        contenido, error = limpiar_texto(request.POST.get('contenido'), MAX_COMENTARIO, nombre='El comentario')
        if error:
            return error_peticion(request, error, destino)

        nueva_respuesta = RespuestaSugerencia.objects.create(
            sugerencia=sugerencia,
            respuesta_padre=respuesta_actual,
            autor=request.user,
            contenido=contenido
        )
        consumir_cuota(request, 'comentarios')
        notificar(
            respuesta_actual.autor, Notificacion.TIPO_COMENTARIO_SUGERENCIA, request.user,
            actualizar={'respuesta_sugerencia': nueva_respuesta}, sugerencia=sugerencia,
        )
        return redirect(destino)

    respuestas_hijas = respuesta_actual.respuestas_hijas.all().select_related('autor', 'autor__universidad').prefetch_related('likes').order_by('fecha_creacion')

    return render(request, 'foro/detalle_respuesta_sugerencia.html', {
        'respuesta_padre': respuesta_actual,
        'sugerencia': sugerencia,
        'respuestas': respuestas_hijas,
    })


class HiloPropioMixin(LoginRequiredMixin):
    """Solo el autor puede editar/eliminar; a los demás les responde 404 (no revela que existe)."""
    model = Hilo
    slug_field = 'public_id'
    slug_url_kwarg = 'public_id'
    success_url = reverse_lazy('inicio')

    def get_queryset(self):
        return Hilo.objects.filter(autor=self.request.user)


class EditarHilos(HiloPropioMixin, UpdateView):
    fields = ['contenido', 'imagen', 'imagen2', 'imagen3', 'imagen4']
    template_name = 'foro/editar_hilo.html'

    def encuesta(self):
        encuesta = Encuesta.objects.filter(hilo=self.object).first()
        if encuesta:
            encuesta.lista = list(encuesta.opciones.annotate(n_votos=Count('votos')).order_by('orden'))
            encuesta.total = sum(o.n_votos for o in encuesta.lista)
            encuesta.dias = round((encuesta.cierra - self.object.fecha_creacion).total_seconds() / 86400)
        return encuesta

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['encuesta'] = self.encuesta()
        context['duraciones'] = Encuesta.DURACIONES.items()
        context['encuesta_max_opciones'] = Encuesta.MAX_OPCIONES
        context['opciones_enviadas'] = self.request.POST.getlist('opcion') if self.request.method == 'POST' else None
        return context

    def guardar_encuesta(self, form, encuesta):
        """
        Cambios en la encuesta. Sin votos: opciones, duración o quitarla. Con votos las opciones
        no cambian (alterarían los resultados): solo la duración o cerrarla ya.
        """
        post = self.request.POST
        if post.get('quitar_encuesta') == '1':
            if encuesta.total:
                form.add_error(None, 'La encuesta ya tiene votos: no se puede quitar, solo cerrar.')
                return False
            encuesta.delete()
            return True
        if not encuesta.total:
            opciones, error = validar_opciones_encuesta(post.getlist('opcion'))
            if error:
                form.add_error(None, error)
                return False
            if opciones != [o.texto for o in encuesta.lista]:
                encuesta.opciones.all().delete()
                OpcionEncuesta.objects.bulk_create(
                    OpcionEncuesta(encuesta=encuesta, texto=t, orden=i) for i, t in enumerate(opciones)
                )
        if post.get('cerrar_encuesta') == '1':
            encuesta.cierra = timezone.now()
        else:
            dias = a_int(post.get('duracion'))
            if dias in Encuesta.DURACIONES:
                encuesta.cierra = self.object.fecha_creacion + timedelta(days=dias)
        encuesta.save(update_fields=['cierra'])
        return True

    def form_valid(self, form):
        contenido, error = limpiar_texto(form.cleaned_data.get('contenido'), MAX_HILO)
        if error:
            form.add_error('contenido', error)
            return self.form_invalid(form)
        if self.object.anonimo:
            from foro.menciones import extraer, nombres_reales
            if nombres_reales(extraer(contenido)):
                form.add_error('contenido', 'Las publicaciones anónimas no pueden mencionar a nadie.')
                return self.form_invalid(form)
        form.instance.contenido = contenido

        encuesta = self.encuesta()
        if encuesta:
            # Una encuesta no lleva fotos: se ignora cualquier archivo que llegue en la petición.
            originales = Hilo.objects.filter(pk=self.object.pk).values(*CAMPOS_IMAGEN_HILO).first()
            for campo in CAMPOS_IMAGEN_HILO:
                setattr(form.instance, campo, originales[campo] or None)
            with transaction.atomic():
                if self.guardar_encuesta(form, encuesta):
                    return super().form_valid(form)
                transaction.set_rollback(True)
            return self.form_invalid(form)  # fuera de la transacción deshecha: aquí ya se puede consultar

        nuevas = []
        for campo in CAMPOS_IMAGEN_HILO:
            archivo = self.request.FILES.get(campo)
            if archivo:
                limpios, error = procesar_imagenes([archivo], max_mb=5)
                if error:
                    form.add_error(campo, error)
                    return self.form_invalid(form)
                setattr(form.instance, campo, limpios[0])
                nuevas.append(limpios[0])
        respuesta = super().form_valid(form)
        filtro_imagenes.pedir_revision(nuevas, self.request.user, hilo=self.object)
        return respuesta


class EliminarHilos(HiloPropioMixin, DeleteView):
    template_name = 'foro/eliminar_hilo.html'


@login_required
@require_POST
@limite_likes
def votar_encuesta(request, public_id):
    """Vota (o cambia el voto) en la encuesta de un hilo visible y devuelve la encuesta actualizada."""
    hilos = Hilo.objects.visibles_para(request.user).con_conteos(request.user)
    hilo = get_object_or_404(hilos, public_id=public_id)
    encuesta = get_object_or_404(Encuesta, hilo=hilo)
    if getattr(request, 'limited', False):
        return error_peticion(request, 'Estás votando muy rápido. Espera un momento.', '/', status=429)
    if not encuesta.abierta:
        # Cerró mientras la página estaba abierta: se muestra el resultado final y se avisa.
        respuesta = render(request, 'foro/partials/encuesta.html', {'hilo': hilo})
        respuesta['HX-Trigger'] = json.dumps({'mostrarError': 'Esta encuesta ya cerró.'})
        return respuesta
    opcion = get_object_or_404(OpcionEncuesta, pk=a_int(request.POST.get('opcion')), encuesta=encuesta)
    try:
        with transaction.atomic():
            VotoEncuesta.objects.update_or_create(encuesta=encuesta, usuario=request.user, defaults={'opcion': opcion})
    except IntegrityError:
        # Doble toque: otra petición creó el voto a la vez. Se queda el último.
        VotoEncuesta.objects.filter(encuesta=encuesta, usuario=request.user).update(opcion=opcion)
    from foro.vivo import avisar_cambio_encuesta
    avisar_cambio_encuesta(hilo.pk)  # los demás ven el resultado actualizarse solo
    hilo = hilos.get(pk=hilo.pk)  # con los votos ya contados
    return render(request, 'foro/partials/encuesta.html', {'hilo': hilo})


@login_required
@require_GET
def ver_encuesta(request, hilo_id):
    """La encuesta de un hilo visible, para refrescarla en vivo cuando alguien vota."""
    hilo = get_object_or_404(Hilo.objects.visibles_para(request.user).con_conteos(request.user), pk=hilo_id)
    if not Encuesta.objects.filter(hilo=hilo).exists():
        raise Http404
    return render(request, 'foro/partials/encuesta.html', {'hilo': hilo})


@login_required
@require_GET
def guerra_de_campus(request):
    """El marcador de la Guerra de Campus (el tablón lo vuelve a pedir en vivo cuando alguien suma puntos)."""
    if request.headers.get('Sec-Fetch-Mode') == 'navigate':
        return redirect('inicio')  # es un trozo del tablón: abierto como página se vería sin estilos
    from foro.guerra import resumen
    return render(request, 'foro/partials/guerra_campus.html', {'guerra': resumen(request.user)})


@login_required
def obtener_tarjeta_hilo(request, hilo_id):
    hilos = Hilo.objects.visibles_para(request.user).con_conteos(request.user)
    universidad_id = a_int(request.GET.get('uni'))
    if universidad_id:  # el tablón filtrado por universidad solo recibe hilos de esa universidad
        hilos = hilos.filter(universidad_id=universidad_id)
    hilo = get_object_or_404(hilos, id=hilo_id)
    return render(request, 'foro/partials/tarjeta_hilo.html', {'hilo': hilo})


@login_required
def obtener_tarjeta_respuesta(request, respuesta_id):
    respuesta = get_object_or_404(
        Respuesta.objects.visibles_para(request.user).select_related('autor', 'autor__universidad', 'hilo').annotate(
            conteo_likes=Count('likes', distinct=True),
            conteo_respuestas_hijas=Count('respuestas_hijas', filter=Q(respuestas_hijas__activo=True), distinct=True),
        ),
        id=respuesta_id, hilo__activo=True,
    )
    return render(request, 'foro/partials/tarjeta_respuesta.html', {
        'hijo': respuesta, 'moderador_hilo': respuesta.hilo.autor_id == request.user.pk,
    })


@login_required
def obtener_tarjeta_sugerencia(request, sugerencia_id):
    sugerencia = get_object_or_404(Sugerencia.objects.con_conteos(request.user), id=sugerencia_id)
    return render(request, 'foro/partials/tarjeta_sugerencia.html', {'sugerencia': sugerencia})


@login_required
def obtener_tarjeta_respuesta_sugerencia(request, respuesta_id):
    resp = get_object_or_404(RespuestaSugerencia.objects.select_related('autor', 'autor__universidad'), id=respuesta_id)
    return render(request, 'foro/partials/item_respuesta_sug.html', {'resp': resp})


@login_required
@require_POST
def marcar_aviso_visto(request, aviso_id):
    try:
        aviso = AvisoGlobal.objects.get(id=aviso_id, activo=True)
    except AvisoGlobal.DoesNotExist:
        return JsonResponse({'status': 'error', 'mensaje': 'Aviso no encontrado'}, status=404)
    aviso.visto_por.add(request.user)
    return JsonResponse({'status': 'ok', 'mensaje': 'Aviso marcado como visto'})


@login_required
@require_POST
@limite_reportes
def reportar_hilo(request, public_id):
    if getattr(request, 'limited', False):
        if pide_json(request):
            return JsonResponse({'error': MSG_MUCHOS_REPORTES}, status=429)
        return limite_excedido(request, MSG_MUCHOS_REPORTES, referer_seguro(request))

    hilo = get_object_or_404(Hilo, public_id=public_id, activo=True)
    if hilo.autor_id == request.user.id:
        if pide_json(request):
            return JsonResponse({'error': 'No puedes reportar tu propio hilo.'}, status=400)
        return error_peticion(request, "No puedes reportar tu propio hilo.", referer_seguro(request))

    hilo.reportes.add(request.user)  # add() ignora duplicados; filtra el feed de quien reporta
    crear_reporte(request, Reporte.TIPO_HILO, hilo.autor, hilo.contenido, hilo=hilo)
    # Los hilos ocultados se pueden revisar/reactivar desde el admin.
    ocultar_si_llega_al_umbral(hilo, hilo=hilo, tipo=Reporte.TIPO_HILO)

    if pide_json(request):
        return JsonResponse({'ok': True, 'mensaje': 'Gracias por tu reporte. Ya no verás este hilo.'})
    resp = HttpResponse(status=200)
    resp['HX-Trigger'] = json.dumps({'mostrarAviso': 'Gracias por tu reporte. Ya no verás este hilo.'})
    resp['HX-Reswap'] = 'delete'
    return resp


@login_required
@require_POST
@limite_reportes
def reportar_respuesta(request, public_id):
    if getattr(request, 'limited', False):
        return JsonResponse({'error': MSG_MUCHOS_REPORTES}, status=429)

    respuesta = get_object_or_404(Respuesta, public_id=public_id, activo=True)
    if respuesta.autor_id == request.user.id:
        return JsonResponse({'error': 'No puedes reportar tu propio comentario.'}, status=400)

    crear_reporte(request, Reporte.TIPO_COMENTARIO, respuesta.autor, respuesta.resumen, respuesta=respuesta)
    ocultar_si_llega_al_umbral(respuesta, respuesta=respuesta, tipo=Reporte.TIPO_COMENTARIO)
    return JsonResponse({'ok': True, 'mensaje': 'Gracias por tu reporte. Ya no verás este comentario.'})


@login_required
@require_POST
def eliminar_respuesta(request, public_id):
    """Borra un comentario (y sus respuestas). Puede hacerlo su autor o el autor del hilo."""
    respuesta = get_object_or_404(Respuesta.objects.select_related('hilo', 'respuesta_padre'), public_id=public_id)
    if request.user.pk not in (respuesta.autor_id, respuesta.hilo.autor_id):
        raise Http404

    hilo = respuesta.hilo
    padre = respuesta.respuesta_padre
    respuesta.delete()

    if padre is not None:
        destino = reverse('detalle_respuesta', kwargs={'public_id': padre.public_id})
    else:
        destino = reverse('detalle_hilo', kwargs={'public_id': hilo.public_id})
    if pide_json(request):
        return JsonResponse({'ok': True, 'mensaje': 'Comentario eliminado.', 'destino': destino})
    return redirect(destino)
