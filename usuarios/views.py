import json
import logging
import re
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import login, logout, update_session_auth_hash
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.views import LoginView
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.password_validation import validate_password
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Exists, F, IntegerField, OuterRef, Q, Subquery, Value
from django.db.models.functions import Coalesce, Length
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.text import Truncator
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST
from django.views.generic import CreateView, DetailView, ListView, TemplateView, UpdateView
from django_ratelimit.core import is_ratelimited
from django_ratelimit.decorators import ratelimit

from config.utils import ip_key
from foro.limites import (
    limite_busqueda,
    limite_chat,
    limite_excedido,
    limite_perfil,
    limite_registro,
    limite_reportes,
    limite_seguir,
)
from foro.models import Hilo, Reporte, Sugerencia
from foro.moderacion import crear_reporte
from foro.push import avisar, foto_de
from usuarios import invitaciones
from foro import filtro_imagenes
from usuarios.correos import enviar_codigo
from foro.utils import MAX_LADO, MAX_LADO_AVATAR, MAX_MENSAJE, a_int, asignar_imagenes_en_paralelo, limpiar_texto, procesar_imagenes
from usuarios.forms import (
    CodigoEmailForm,
    RecuperarConCodigoForm,
    EditarPerfilForm,
    LoginForm,
    NuevaPasswordForm,
    RegistroForm,
    SolicitarResetPasswordForm,
    VerificarCodigoResetForm,
)
from usuarios.bloqueos import bloquear, desbloquear, hay_bloqueo, ids_bloqueo
from usuarios.models import MINUTOS_PARA_EDITAR, Mensaje, PersonaDescartada, Sticker, Universidad, UsuarioForo
from usuarios import presencia, sugeridos
from usuarios.stickers import CLAVES_UNIVOZ, MAX_STICKERS, PAQUETE_UNIVOZ, procesar_sticker
from usuarios.audios import validar_nota_voz

logger = logging.getLogger(__name__)

RESET_VERIFICACION_SEGUNDOS = 10 * 60  
CLAVES_SESION_RESET = ('reset_usuario_id', 'reset_esperando', 'reset_verificado_id', 'reset_verificado_en', 'reset_via_codigo')
SESION_CODIGO_NUEVO = 'codigo_recuperacion_nuevo'  # se muestra una sola vez y se borra de la sesión
SESION_VOLVER = 'volver_tras_registro'  # a dónde ir al terminar de registrarse (el hilo o perfil que estaba viendo)

@method_decorator(limite_registro, name='post')
class RegistroUsuarioView(CreateView):
    template_name = 'usuarios/registro.html'
    form_class = RegistroForm
    success_url = reverse_lazy('login')

    def post(self, request, *args, **kwargs):
        if getattr(request, 'limited', False):
            messages.error(request, 'Demasiados registros desde esta red. Intenta más tarde.')
            return redirect(request.path)
        return super().post(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['universidades'] = Universidad.cacheadas()
        context['invita'] = invitaciones.quien_invita(self.request)  # “Te invitó X”
        return context

    def form_valid(self, form):
        usuario = form.save()
        # De dónde llegó (lo anotó foro/actividad.py al ver la portada), para las estadísticas.
        usuario.origen = (self.request.COOKIES.get('uv_origen') or 'Directo')[:20]
        usuario.save(update_fields=['origen'])
        # Con enlace de invitación: quedan conectados con quien le invitó (usuarios/invitaciones.py)
        invitaciones.aplicar_al_registrarse(self.request, usuario)
        # Entra directamente y recibe su código de recuperación (el correo es opcional, así que
        # sin este código no podría recuperar la cuenta si olvida la contraseña).
        login(self.request, usuario, backend='django.contrib.auth.backends.ModelBackend')
        self.request.session[SESION_CODIGO_NUEVO] = usuario.generar_codigo_recuperacion()
        volver = self.request.GET.get('next', '')
        if volver and url_has_allowed_host_and_scheme(volver, allowed_hosts={self.request.get_host()}, require_https=self.request.is_secure()):
            self.request.session[SESION_VOLVER] = volver
        respuesta = redirect('codigo_recuperacion')
        respuesta.delete_cookie(invitaciones.COOKIE)  # ya se usó
        return respuesta


class LoginLimitadoView(LoginView):
    """
    Login con un tope de intentos por conexión (IP), además del bloqueo de django-axes por
    usuario+IP. Así no se puede probar la misma contraseña contra miles de usuarios. El tope es
    alto a propósito: en una universidad muchas personas comparten la misma IP del wifi.
    """
    template_name = 'usuarios/login.html'
    authentication_form = LoginForm  # el usuario sin importar mayúsculas

    def post(self, request, *args, **kwargs):
        if is_ratelimited(request, group='login_ip', key=ip_key, rate='300/h', method='POST', increment=True):
            return redirect(f"{reverse('login')}?locked=1")
        return super().post(request, *args, **kwargs)


@require_POST
def logout_view(request):
    # Solo POST (con CSRF): un GET permitiría que cualquier web externa cerrara tu sesión.
    logout(request)
    return redirect('login')


class PerfilView(DetailView):
    """El carnet de alguien. Se puede ver sin cuenta (enlace compartido); seguir o escribir piden cuenta."""
    model = UsuarioForo
    template_name = 'usuarios/perfil.html'
    context_object_name = 'perfil_usuario'
    slug_field = 'username'
    slug_url_kwarg = 'username'
    hilos_por_pagina = 15

    def get(self, request, *args, **kwargs):
        # "Cargar más" al hacer scroll: solo la siguiente tanda de hilos (paginación por cursor).
        if request.headers.get('HX-Request') and a_int(request.GET.get('antes')):
            self.object = self.get_object()
            if self.object.lo_bloquee:
                raise Http404
            return render(request, 'foro/partials/hilos_lista.html', self.pagina_de_hilos())
        return super().get(request, *args, **kwargs)

    def pagina_de_hilos(self):
        hilos = (
            Hilo.objects.filter(autor=self.object)
            .visibles_para(self.request.user)
            .con_conteos(self.request.user)
            .order_by('-id')
        )
        if self.object != self.request.user:
            hilos = hilos.filter(anonimo=False)  # lo anónimo no sale en su carnet (solo lo ve su autor)
        antes = a_int(self.request.GET.get('antes'))
        if antes:
            hilos = hilos.filter(id__lt=antes)
        pagina = list(hilos[:self.hilos_por_pagina + 1])
        hay_mas = len(pagina) > self.hilos_por_pagina
        pagina = pagina[:self.hilos_por_pagina]
        return {
            'page_obj': pagina,
            'has_next': hay_mas,
            'cursor_siguiente': pagina[-1].id if pagina else '',
        }

    def get_queryset(self):
        # Contadores y "lo sigo" en la misma consulta del usuario, en vez de 3 consultas extra.
        Seguimiento = UsuarioForo.seguidos.through
        def contar(campo):
            return Coalesce(Subquery(
                Seguimiento.objects.filter(**{campo: OuterRef('pk')}).order_by()
                .values(campo).annotate(total=Count('*')).values('total'),
                output_field=IntegerField(),
            ), Value(0))
        return UsuarioForo.objects.select_related('universidad').annotate(
            num_seguidos=contar('from_usuarioforo'),
            num_seguidores=contar('to_usuarioforo'),
            lo_sigo=Exists(Seguimiento.objects.filter(
                from_usuarioforo_id=self.request.user.pk, to_usuarioforo_id=OuterRef('pk'),
            )),
            num_hilos=Coalesce(Subquery(
                Hilo.objects.filter(autor=OuterRef('pk'), activo=True, anonimo=False).order_by()
                .values('autor').annotate(total=Count('*')).values('total'),
                output_field=IntegerField(),
            ), Value(0)),
            # Amigos que trajo y ya cuentan (insignia del carnet, usuarios/invitaciones.py)
            num_invitados=Coalesce(Subquery(
                UsuarioForo.objects.filter(invitado_por=OuterRef('pk'), invitacion_contada__isnull=False, is_active=True)
                .order_by().values('invitado_por').annotate(total=Count('*')).values('total'),
                output_field=IntegerField(),
            ), Value(0)),
        )

    def get_object(self, queryset=None):
        perfil = super().get_object(queryset)
        perfil.lo_bloquee = False
        if hay_bloqueo(self.request.user, perfil):
            perfil.lo_bloquee = self.request.user.bloqueados.filter(pk=perfil.pk).exists()
            if not perfil.lo_bloquee:
                raise Http404  # te bloqueó: su perfil no existe para ti
        return perfil

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['lo_sigo'] = self.object.lo_sigo
        context['lo_bloquee'] = self.object.lo_bloquee
        # “Retar” a un juego: solo entre amigos que se siguen mutuamente (juegos/servicio.py)
        context['puede_retar'] = (self.object.lo_sigo and not self.object.lo_bloquee and self.request.user != self.object
                                  and self.object.is_active and self.object.seguidos.filter(pk=self.request.user.pk).exists())
        # Insignia por traer amigos (Conector, Embajador, Leyenda del campus): sale en el carnet
        context['insignia_invitaciones'] = invitaciones.insignia(self.object.num_invitados)
        # Reverso del carnet: QR a su enlace de invitación (usuarios/carnet_qr.py)
        from usuarios.carnet_qr import qr_del_carnet
        context['qr_carnet'] = qr_del_carnet(self.request, self.object)
        # Su estilo: colores y dibujitos del carnet y de su página (usuarios/estilo_carnet.py)
        from usuarios import estilo_carnet
        context['estilo_carnet'] = estilo_carnet.clases(self.object)
        p = self.object
        partes = ([p.universidad.nombre] if p.universidad else []) + ([' '.join(p.descripcion.split())] if p.descripcion else [])
        context.update(
            og_titulo=f'{p.username} en UniVoz',
            og_descripcion=Truncator('. '.join(partes)).chars(180)
            or f'Mira lo que publica {p.username} en UniVoz, la red social universitaria de los dominicanos.',
            og_imagen=self.request.build_absolute_uri(p.avatar.url) if p.avatar else '',
            og_noindex=True,
        )
        if self.object.lo_bloquee:
            context['hilos_usuario'] = []
            return context
        pagina = self.pagina_de_hilos()
        context.update(pagina)
        context['hilos_usuario'] = pagina['page_obj']  # la galería usa las fotos de esta primera tanda
        context['sugerencias_usuario'] = Sugerencia.objects.filter(usuario=self.object).con_conteos(self.request.user)[:50]
        return context


@login_required
@require_POST
@limite_seguir
def seguir_usuario(request, username):
    destino = reverse('perfil_usuario', kwargs={'username': username})
    if request.POST.get('volver') == 'chat':
        destino = reverse('chat_usuario', kwargs={'username': username})

    if getattr(request, 'limited', False):
        return limite_excedido(request, 'Estás siguiendo usuarios muy rápido. Espera un momento.', destino)

    with transaction.atomic():
        usuario_a_seguir = get_object_or_404(UsuarioForo.objects.select_for_update(), username=username)
        if hay_bloqueo(request.user, usuario_a_seguir):
            messages.error(request, 'No puedes seguir a este usuario.')
            return redirect(destino)
        if request.user != usuario_a_seguir:
            if request.user.seguidos.filter(id=usuario_a_seguir.id).exists():
                request.user.seguidos.remove(usuario_a_seguir)
            else:
                request.user.seguidos.add(usuario_a_seguir)
    if request.headers.get('HX-Request'):  # desde las listas de seguidores o Explorar: solo el botón, ya cambiado
        plantilla = ('usuarios/partials/seguir_explorar.html' if request.POST.get('vista') == 'explorar'
                     else 'usuarios/partials/boton_seguir.html')
        return render(request, plantilla, {
            'persona': usuario_a_seguir,
            'lo_sigo': request.user.seguidos.filter(id=usuario_a_seguir.id).exists(),
            'me_sigue': usuario_a_seguir.seguidos.filter(id=request.user.id).exists(),
        })
    return redirect(destino)


PERSONAS_POR_PAGINA = 50


@login_required
def lista_seguimiento(request, username, tipo):
    """
    /perfil/<usuario>/seguidores/ y /siguiendo/: quién sigue a esta persona y a quién sigue (como en
    Instagram), lo más reciente primero. Sin cuentas suspendidas ni bloqueos con quien mira.
    """
    perfil = get_object_or_404(UsuarioForo, username=username)
    if hay_bloqueo(request.user, perfil) and not request.user.bloqueados.filter(pk=perfil.pk).exists():
        raise Http404  # te bloqueó: su perfil no existe para ti (igual que PerfilView)
    Seguimiento = UsuarioForo.seguidos.through
    if tipo == 'seguidores':
        filas = Seguimiento.objects.filter(to_usuarioforo=perfil)
        campo = 'from_usuarioforo_id'
    else:
        filas = Seguimiento.objects.filter(from_usuarioforo=perfil)
        campo = 'to_usuarioforo_id'
    filas = filas.filter(**{campo.replace('_id', '') + '__is_active': True}).exclude(**{campo + '__in': ids_bloqueo(request.user)})
    # El orden de la tabla de seguimientos es el de llegada: el id más alto, el seguimiento más reciente.
    antes = a_int(request.GET.get('antes'))
    if antes:
        filas = filas.filter(id__lt=antes)
    pagina = list(filas.order_by('-id').values_list('id', campo)[:PERSONAS_POR_PAGINA + 1])
    hay_mas = len(pagina) > PERSONAS_POR_PAGINA
    pagina = pagina[:PERSONAS_POR_PAGINA]
    ids = [uid for _, uid in pagina]
    por_id = UsuarioForo.objects.filter(id__in=ids).select_related('universidad').in_bulk()
    sigo = set(Seguimiento.objects.filter(from_usuarioforo=request.user, to_usuarioforo_id__in=ids).values_list('to_usuarioforo_id', flat=True))
    me_siguen = set(Seguimiento.objects.filter(to_usuarioforo=request.user, from_usuarioforo_id__in=ids).values_list('from_usuarioforo_id', flat=True))
    nuevos = set()
    if tipo == 'seguidores' and perfil == request.user:
        # “Nuevo”: quienes aparecen en tus notificaciones de seguidores de los últimos 7 días.
        from foro.models import Notificacion
        nuevos = set(Notificacion.actores.through.objects.filter(
            notificacion__destinatario=request.user, notificacion__tipo=Notificacion.TIPO_SEGUIDOR,
            notificacion__ultima_actividad__gte=timezone.now() - timedelta(days=7),
        ).values_list('usuarioforo_id', flat=True))
    personas = []
    for uid in ids:
        if uid in por_id:
            p = por_id[uid]
            p.lo_sigo, p.me_sigue, p.es_nuevo = uid in sigo, uid in me_siguen, uid in nuevos
            personas.append(p)
    contexto = {'personas': personas, 'hay_mas': hay_mas, 'cursor': pagina[-1][0] if pagina else ''}
    if request.headers.get('HX-Request') and antes:
        return render(request, 'usuarios/partials/filas_seguidores.html', contexto)
    contexto.update({
        'perfil_usuario': perfil, 'tipo': tipo,
        'num_seguidores': Seguimiento.objects.filter(to_usuarioforo=perfil, from_usuarioforo__is_active=True).count(),
        'num_siguiendo': Seguimiento.objects.filter(from_usuarioforo=perfil, to_usuarioforo__is_active=True).count(),
    })
    return render(request, 'usuarios/seguidores.html', contexto)

@login_required
@require_POST
@limite_seguir
def accion_persona_sugerida(request, username, accion):
    """
    "Personas que quizás conozcas". Seguir: la tarjeta se queda, ya con "Siguiendo" (o "Amigos"), para ver que funcionó
    y poder deshacerlo. Quitar (X): devuelve la siguiente sugerencia en su lugar (o nada si no quedan).
    """
    if accion not in ('seguir', 'descartar'):
        raise Http404
    if getattr(request, 'limited', False):
        return HttpResponse(status=429)
    persona = get_object_or_404(UsuarioForo, username=username, is_active=True)
    if persona != request.user and not hay_bloqueo(request.user, persona):
        if accion == 'seguir':
            request.user.seguidos.add(persona)
            sugeridos.olvidar(request.user)  # cambian los amigos en común: se recalcula
        else:
            PersonaDescartada.objects.get_or_create(usuario=request.user, descartada=persona)
    if accion == 'seguir':
        persona.lo_sigo = request.user.seguidos.filter(pk=persona.pk).exists()
        persona.me_sigue = persona.seguidos.filter(pk=request.user.pk).exists()
        return render(request, 'foro/partials/carnet_mini.html', {'u': persona, 'ya_sugerida': True})
    mostrados = UsuarioForo.objects.filter(username__in=request.POST.getlist('mostrados')[:30]).values_list('id', flat=True)
    siguiente = sugeridos.para(request.user, 1, sin={persona.pk, *mostrados})
    if not siguiente:
        return HttpResponse('')
    return render(request, 'foro/partials/tarjeta_persona.html', {'persona': siguiente[0]})


@login_required
@require_POST
@limite_perfil
def actualizar_avatar(request):
    if getattr(request, 'limited', False):
        return JsonResponse(
            {'status': 'error', 'message': 'Has cambiado tu avatar muchas veces. Intenta más tarde.'}, status=429
        )

    archivo = request.FILES.get('avatar')
    if not archivo:
        return JsonResponse({'status': 'error', 'message': 'No se recibió ninguna imagen.'}, status=400)

    limpios, error = procesar_imagenes([archivo], max_mb=4, max_lado=MAX_LADO_AVATAR)
    if error:
        return JsonResponse({'status': 'error', 'message': error}, status=400)

    request.user.avatar = limpios[0]
    request.user.save(update_fields=['avatar'])
    filtro_imagenes.pedir_revision(limpios, request.user, descripcion='[Foto de perfil nueva]')
    return JsonResponse({'status': 'success'})


@login_required
@require_POST
def estilo_carnet_vista(request):
    """Guarda el estilo del carnet (usuarios/estilo_carnet.py). Con fetch responde JSON; si no, vuelve a Editar carnet."""
    from usuarios import estilo_carnet
    if is_ratelimited(request, group='estilo_carnet', key='user', rate='60/h', method='POST', increment=True):
        if request.headers.get('X-Requested-With') == 'fetch':
            return JsonResponse({'error': 'Has cambiado el estilo muchas veces. Espera un rato.'}, status=429)
        messages.error(request, 'Has cambiado el estilo muchas veces. Espera un rato.')
        return redirect(reverse('editar_perfil') + '#estilo')
    campos = estilo_carnet.guardar(request.user, request.POST)
    request.user.save(update_fields=campos)
    if request.headers.get('X-Requested-With') == 'fetch':
        return JsonResponse({'ok': True})
    messages.success(request, 'Listo: tu carnet ya tiene su nuevo estilo.')
    return redirect('perfil_usuario', username=request.user.username)


MAX_LADO_FONDO = 1920  # el fondo ocupa toda la pantalla de la PC: un poco más grande que las fotos del tablón


@login_required
@require_POST
def fondo_foto_vista(request):
    """
    Sube (campo “foto”) o quita (“quitar”) la foto de fondo de la página de perfil. La foto pasa por el filtro de
    imágenes como la portada: si es sexual se rechaza; si es dudosa se pone, pero el staff recibe un reporte.
    Con fetch responde JSON; sin JavaScript vuelve a Editar carnet.
    """
    con_fetch = request.headers.get('X-Requested-With') == 'fetch'

    def responder(error=None, **datos):
        if con_fetch:
            return JsonResponse({'error': error} if error else {'ok': True, **datos}, status=400 if error else 200)
        if error:
            messages.error(request, error)
        else:
            messages.success(request, 'Listo: tu página ya tiene su nuevo fondo.' if datos.get('url') else 'Quitaste la foto del fondo.')
        return redirect(reverse('editar_perfil') + '#estilo')

    yo = request.user
    if request.POST.get('quitar'):
        yo.fondo_foto = None
        yo.carnet_usa_foto = False  # vuelve a su color de fondo (carnet_fondo no se toca)
        yo.save(update_fields=['fondo_foto', 'carnet_usa_foto'])
        return responder()

    if is_ratelimited(request, group='fondo_foto', key='user', rate='20/h', method='POST', increment=True):
        return responder('Has subido muchas fotos de fondo. Espera un rato.')
    archivo = request.FILES.get('foto')
    if not archivo:
        return responder('Elige una foto.')
    limpios, error = procesar_imagenes([archivo], max_mb=4, max_lado=MAX_LADO_FONDO)
    if error:
        return responder(error)
    try:
        with transaction.atomic():
            yo.fondo_foto = limpios[0]
            yo.carnet_usa_foto = True
            yo.save(update_fields=['fondo_foto', 'carnet_usa_foto'])
            filtro_imagenes.pedir_revision(limpios, yo, descripcion='[Foto nueva del fondo de su perfil]')
    except Exception:
        logger.exception('No se pudo guardar la foto de fondo (usuario %s)', yo.pk)
        return responder('No se pudo guardar la foto. Prueba de nuevo.')
    return responder(url=yo.fondo_foto.url)


def editar_perfil_viejo(request, username):
    """La dirección antigua /editar-perfil/<usuario>/ (enlaces guardados): a /editar-perfil/."""
    return redirect('editar_perfil', permanent=True)


@method_decorator(limite_perfil, name='post')
class EditarPerfilView(LoginRequiredMixin, UpdateView):
    model = UsuarioForo
    form_class = EditarPerfilForm
    template_name = 'usuarios/editar_perfil.html'

    def get_object(self, queryset=None):
        return self.request.user

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        from foro.templatetags.univoz import uni_color
        from usuarios import estilo_carnet as ec
        yo = UsuarioForo.objects.get(pk=self.request.user.pk)  # lo guardado (no lo que trae un formulario rechazado)
        context['estilo'] = ec.clases(yo)
        context['opciones_estilo'] = {
            'arriba': ec.ARRIBA, 'patrones': ec.PATRONES, 'cuerpo': ec.CUERPO, 'fondo': ec.FONDO,
            'oscuros': sorted(ec.ARRIBA_OSCUROS), 'uni_clase': uni_color(yo.universidad), 'efectos': ec.EFECTOS,
        }
        context['foto_guardada'] = yo.fondo_foto.url if yo.fondo_foto else ''
        Seguimiento = UsuarioForo.seguidos.through
        context['num_hilos'] = Hilo.objects.filter(autor=yo, activo=True, anonimo=False).count()
        context['num_seguidores'] = Seguimiento.objects.filter(to_usuarioforo=yo).count()
        context['num_siguiendo'] = Seguimiento.objects.filter(from_usuarioforo=yo).count()
        return context

    def post(self, request, *args, **kwargs):
        if getattr(request, 'limited', False):
            messages.error(request, 'Has editado tu perfil muchas veces. Intenta de nuevo más tarde.')
            return redirect(request.path)
        return super().post(request, *args, **kwargs)

    def form_invalid(self, form):
        # El formulario deja la foto rechazada "puesta" en el perfil (sin guardar) y la página
        # intentaba mostrarla rota: se vuelve a enseñar la que de verdad tiene guardada.
        guardado = UsuarioForo.objects.only('avatar', 'banner').get(pk=self.request.user.pk)
        form.instance.avatar, form.instance.banner = guardado.avatar, guardado.banner
        return super().form_invalid(form)

    def form_valid(self, form):
        self.fotos_nuevas = []
        for campo in ('avatar', 'banner'):
            archivo = self.request.FILES.get(campo)
            if archivo:
                max_lado = MAX_LADO_AVATAR if campo == 'avatar' else MAX_LADO
                limpios, error = procesar_imagenes([archivo], max_mb=4, max_lado=max_lado)
                if error:
                    form.add_error(campo, error)
                    return self.form_invalid(form)
                setattr(form.instance, campo, limpios[0])
                self.fotos_nuevas.append(limpios[0])

        nuevo_email = form.cleaned_data.get('email')
        pedir_confirmacion = False
        if form.email_cambiado():
            if not nuevo_email:
                form.instance.email = None  # quitar el correo no necesita verificación
            elif not self.request.user.puede_pedir_codigo_email():
                form.add_error('email', 'Espera un minuto antes de pedir otro código.')
                return self.form_invalid(form)
            else:
                pedir_confirmacion = True

        respuesta = super().form_valid(form)
        filtro_imagenes.pedir_revision(self.fotos_nuevas, self.object, descripcion='[Foto de perfil o portada nueva]')

        if pedir_confirmacion:
            usuario = self.object
            codigo = usuario.generar_codigo_cambio_email(nuevo_email)
            try:
                enviar_codigo(
                    nuevo_email, 'Confirma tu correo - UniVoz', 'Confirma tu correo',
                    f'Hola, {usuario.username}. Escribe este código en UniVoz para confirmar que este correo es tuyo '
                    'y poder recuperar tu cuenta si algún día olvidas la contraseña.',
                    codigo, 'Si no fuiste tú, ignora este mensaje.',
                )
            except Exception:
                logger.exception('No se pudo enviar el correo de confirmación (usuario %s)', usuario.id)
                usuario.cancelar_cambio_email()
                messages.error(self.request, 'No pudimos enviar el código a ese correo. Inténtalo más tarde.')
                return respuesta
            messages.success(self.request, f'Te enviamos un código a {nuevo_email} para confirmarlo.')
            return redirect('confirmar_email')

        return respuesta

    def get_success_url(self):
        return reverse('perfil_usuario', kwargs={'username': self.object.username})


@login_required
@never_cache
def confirmar_email(request):
    usuario = request.user
    if not usuario.email_pendiente:
        return redirect('editar_perfil')

    form = CodigoEmailForm(request.POST or None)
    if request.method == 'POST':
        if request.POST.get('accion') == 'cancelar':
            usuario.cancelar_cambio_email()
            messages.info(request, 'Cambio de correo cancelado.')
            return redirect('editar_perfil')

        if is_ratelimited(request, group='confirmar_email', key='user', rate='20/h', method='POST', increment=True):
            messages.error(request, 'Demasiados intentos. Espera unos minutos.')
        elif form.is_valid():
            if usuario.confirmar_cambio_email(form.cleaned_data['codigo']):
                messages.success(request, 'Correo confirmado.')
                return redirect('perfil_usuario', username=usuario.username)
            messages.error(request, 'Código incorrecto o expirado.')

    return render(request, 'usuarios/confirmar_email.html', {'form': form, 'email_pendiente': usuario.email_pendiente})


class VerTodasLasImagenesSubidasPorUsuario(LoginRequiredMixin, ListView):
    model = Hilo
    template_name = 'usuarios/imagenes_subidas.html'
    context_object_name = 'imagenes_subidas'
    paginate_by = 20

    def get_queryset(self):
        autor = get_object_or_404(UsuarioForo, username=self.kwargs.get('username'))
        if hay_bloqueo(self.request.user, autor):
            raise Http404
        return (
            Hilo.objects.filter(autor=autor, anonimo=False).visibles_para(self.request.user)
            .exclude(imagen='').exclude(imagen__isnull=True).order_by('-id')
        )

MENSAJES_POR_PAGINA = 50


def marcar_fechas(mensajes, fecha_anterior=None):
    """msj.mostrar_fecha: si con él empieza un día nuevo (separador “12 de octubre” en el chat)."""
    for msj in mensajes:
        fecha = timezone.localtime(msj.fecha_envio).date()
        msj.mostrar_fecha = fecha != fecha_anterior
        fecha_anterior = fecha
    return mensajes


def leidos_hasta(usuario, otro):
    """Id del último mensaje de `usuario` que `otro` ya leyó (se leen en orden: los anteriores también)."""
    return (Mensaje.objects.filter(remitente=usuario, destinatario=otro, leido=True)
            .order_by('-id').values_list('id', flat=True).first() or 0)


def leer_conversacion(usuario, otro):
    if Mensaje.objects.filter(remitente=otro, destinatario=usuario, leido=False).update(leido=True):
        from foro.notificaciones import avisar_lectura_en_chat
        avisar_lectura_en_chat(otro)  # a quien los envió se le pone el doble check en vivo


def con_hilos_compartidos(mensajes, usuario):
    """
    msj.hilo_visible: el hilo que se compartió en ese mensaje, solo si `usuario` (quien mira el chat)
    puede verlo: no borrado ni oculto por moderación, y sin bloqueo con su autor. Una consulta para todos.
    """
    ids = {m.hilo_compartido_id for m in mensajes if m.hilo_compartido_id}
    visibles = {}
    if ids:
        visibles = {h.id: h for h in Hilo.objects.visibles_para(usuario).filter(id__in=ids).select_related('autor', 'universidad')}
    for m in mensajes:
        m.hilo_visible = visibles.get(m.hilo_compartido_id)
    return mensajes


def amigos_para_chatear(usuario):
    """Quienes se siguen mutuamente con `usuario`, con sus mensajes sin leer; el chat más reciente primero."""
    ultimo = Mensaje.objects.filter(
        Q(remitente=OuterRef('pk'), destinatario=usuario) | Q(remitente=usuario, destinatario=OuterRef('pk'))
    ).order_by('-id').values('id')[:1]
    return usuario.seguidos.filter(seguidos=usuario).annotate(
        mensajes_sin_leer=Count('mensajes_enviados', filter=Q(mensajes_enviados__destinatario=usuario, mensajes_enviados__leido=False)),
        ultimo_mensaje=Subquery(ultimo, output_field=IntegerField()),
    ).order_by(F('ultimo_mensaje').desc(nulls_last=True), 'username')


class BandejaMensajesView(LoginRequiredMixin, TemplateView):
    template_name = 'usuarios/mensajes.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        from usuarios.grupos import amigos_de, conversaciones
        context['amigos'] = conversaciones(self.request.user)
        context['amigos_grupo'] = list(amigos_de(self.request.user).order_by('username'))
        return context


@login_required
@require_GET
def chat_nuevos(request, username):
    """
    Lo que cambió en un chat abierto desde el mensaje `despues`, sin recargar la página: los
    mensajes nuevos (ya con su diseño), hasta dónde leyó el otro (doble check), la lista de chats
    y si está en línea. Antes se volvía a pedir la conversación entera con cada mensaje.
    """
    otro = get_object_or_404(UsuarioForo, username=username)
    if hay_bloqueo(request.user, otro):
        raise Http404
    if request.GET.get('solo') == 'presencia':
        return JsonResponse({'presencia': presencia.de(request.user, otro)})
    if request.GET.get('leer') == '1':
        leer_conversacion(request.user, otro)
    despues = a_int(request.GET.get('despues')) or 0
    conversacion = Mensaje.objects.filter(
        Q(remitente=request.user, destinatario=otro) | Q(remitente=otro, destinatario=request.user)
    )
    nuevos = list(conversacion.filter(id__gt=despues).select_related(
        'remitente', 'sticker', 'mensaje_respondido', 'mensaje_respondido__remitente', 'llamada').order_by('id')[:100])
    anterior = conversacion.filter(id__lte=despues).order_by('-id').values_list('fecha_envio', flat=True).first()
    marcar_fechas(nuevos, timezone.localtime(anterior).date() if anterior else None)
    con_hilos_compartidos(nuevos, request.user)
    html = ''.join(render_to_string('usuarios/partials/mensaje_chat.html', {'msj': m}, request) for m in nuevos)
    from usuarios.grupos import conversaciones
    amigos = render_to_string('usuarios/partials/lista_chats.html', {
        'amigos': conversaciones(request.user), 'chat_activo': otro,
    }, request)
    return JsonResponse({
        'mensajes': html, 'ultimo_id': nuevos[-1].id if nuevos else despues,
        'leidos_hasta': leidos_hasta(request.user, otro), 'amigos': amigos,
        'presencia': presencia.de(request.user, otro),
    })


MAX_DESTINATARIOS = 10


@login_required
@require_GET
def amigos_para_enviar(request):
    """Lista de tus chats para la ventana “Enviar” de un hilo (la pide static/js/enviar.js)."""
    return render(request, 'usuarios/partials/amigos_para_enviar.html', {
        'amigos': amigos_para_chatear(request.user), 'max': MAX_DESTINATARIOS,
    })


@login_required
@require_POST
@limite_chat
def enviar_hilo(request, public_id):
    """
    Envía un hilo por el chat a uno o varios amigos (los que se siguen mutuamente contigo), con un
    mensaje opcional. Cada uno lo recibe como un mensaje normal con la tarjeta del hilo.
    """
    if getattr(request, 'limited', False):
        return JsonResponse({'error': 'Estás enviando mensajes muy rápido. Espera un momento.'}, status=429)
    hilo = get_object_or_404(Hilo.objects.visibles_para(request.user), public_id=public_id)
    nombres = list(dict.fromkeys(n for n in request.POST.getlist('destinatario') if n))
    if not nombres:
        return JsonResponse({'error': 'Elige al menos a una persona.'}, status=400)
    if len(nombres) > MAX_DESTINATARIOS:
        return JsonResponse({'error': f'Puedes enviarlo a {MAX_DESTINATARIOS} personas como máximo.'}, status=400)
    contenido, error = limpiar_texto(request.POST.get('mensaje'), MAX_MENSAJE, requerido=False, nombre='El mensaje')
    if error:
        return JsonResponse({'error': error}, status=400)

    amigos = [a for a in request.user.seguidos.filter(seguidos=request.user, username__in=nombres, is_active=True)
              if not hay_bloqueo(request.user, a)]
    if not amigos:
        return JsonResponse({'error': 'Solo puedes enviarlo a quienes se siguen contigo.'}, status=403)

    for amigo in amigos:
        Mensaje.objects.create(
            remitente=request.user, destinatario=amigo, contenido=contenido or None,
            hilo_compartido=hilo, comparte_hilo=True,
        )
        avisar(
            amigo, request.user.username, contenido or '🔗 Te envió una publicación',
            reverse('chat_usuario', kwargs={'username': request.user.username}),
            clave_antispam=f'chat:{request.user.pk}', repetir_en_silencio=True,
            extra={'acumular': True, 'remitente': request.user.username, 'icono': foto_de(request.user)},
        )
    if len(amigos) == 1:
        texto = f'Enviado a {amigos[0].username}.'
    else:
        texto = f'Enviado a {len(amigos)} personas.'
    return JsonResponse({
        'status': 'success', 'mensaje': texto, 'hilo': hilo.id,
        'envios': Mensaje.objects.filter(hilo_compartido=hilo).values('remitente').distinct().count(),
        'chat': reverse('chat_usuario', kwargs={'username': amigos[0].username}) if len(amigos) == 1 else '',
    })


@login_required
@require_GET
def presencia_amigos(request):
    """“En línea” / “Activo hace...” de todos tus amigos del chat (cabecera y lista de chats, cada 15 s)."""
    return JsonResponse({'amigos': presencia.de_amigos(request.user, amigos_para_chatear(request.user))})


MENCIONES_RESULTADOS = 8


@login_required
@require_GET
@limite_busqueda
def buscar_mencion(request):
    """
    Lista del autocompletado al escribir @... en hilos, comentarios e ideas (static/js/menciones.js):
    primero quienes empiezan por lo escrito, y entre ellos antes a quien sigues; sin bloqueos ni
    cuentas suspendidas. Sin texto, sugiere a quien sigues.
    """
    if getattr(request, 'limited', False):
        return JsonResponse({'personas': []}, status=429)
    q = (request.GET.get('q') or '').strip().lstrip('@')[:30]
    from usuarios.bloqueos import ids_bloqueo
    base = UsuarioForo.objects.filter(is_active=True).exclude(pk__in={request.user.pk, *ids_bloqueo(request.user)})
    lo_sigo = Exists(UsuarioForo.seguidos.through.objects.filter(from_usuarioforo_id=request.user.pk, to_usuarioforo_id=OuterRef('pk')))
    base = base.annotate(lo_sigo=lo_sigo).select_related('universidad')
    if not q:
        personas = list(base.filter(lo_sigo=True).order_by('username')[:MENCIONES_RESULTADOS])
    else:
        personas = list(base.filter(username__istartswith=q).order_by('-lo_sigo', Length('username'), 'username')[:MENCIONES_RESULTADOS])
        if len(personas) < MENCIONES_RESULTADOS:
            personas += list(base.filter(username__icontains=q).exclude(username__istartswith=q)
                             .order_by('-lo_sigo', 'username')[:MENCIONES_RESULTADOS - len(personas)])
    return JsonResponse({'personas': [{
        'usuario': p.username,
        'avatar': p.avatar.url if p.avatar else '',
        'universidad': p.universidad.nombre if p.universidad else '',
        'lo_sigo': p.lo_sigo,
    } for p in personas]})


@login_required
@require_POST
def cerrar_primeros_pasos(request):
    """La X de la tarjeta “Primeros pasos” del tablón: no vuelve a salir."""
    request.user.ocultar_primeros_pasos = True
    request.user.save(update_fields=['ocultar_primeros_pasos'])
    return HttpResponse('')


@login_required
@require_POST
def preferencia_en_linea(request):
    request.user.mostrar_en_linea = request.POST.get('mostrar') == '1'
    request.user.save(update_fields=['mostrar_en_linea'])
    messages.success(request, 'Tus amigos verán cuándo estás en línea.' if request.user.mostrar_en_linea
                     else 'Ya nadie verá cuándo estás en línea (y tú tampoco el de los demás).')
    return redirect('seguridad')


@method_decorator(limite_chat, name='post')
class ChatView(LoginRequiredMixin, TemplateView):
    template_name = 'usuarios/mensajes.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        otro_usuario = get_object_or_404(UsuarioForo, username=self.kwargs['username'])
        if hay_bloqueo(self.request.user, otro_usuario):
            raise Http404

        leer_conversacion(self.request.user, otro_usuario)

        from usuarios.grupos import amigos_de, conversaciones
        context['amigos'] = conversaciones(self.request.user)
        context['amigos_grupo'] = list(amigos_de(self.request.user).order_by('username'))
        context['chat_activo'] = otro_usuario
        from usuarios.fondos import PRESETS, fondo_para
        context['fondo'] = fondo_para(self.request.user, amigo=otro_usuario)
        context['fondos_presets'] = PRESETS
        context['presencia'] = presencia.de(self.request.user, otro_usuario)
        context['lo_sigo'] = self.request.user.seguidos.filter(pk=otro_usuario.pk).exists()
        context['me_sigue'] = otro_usuario.seguidos.filter(pk=self.request.user.pk).exists()
        context['puede_escribir'] = context['lo_sigo'] and context['me_sigue']
        context['mis_stickers'] = self.request.user.stickers.filter(oculto=False)[:MAX_STICKERS]
        context['paquete_univoz'] = PAQUETE_UNIVOZ

        conversacion = Mensaje.objects.filter(
            (Q(remitente=self.request.user, destinatario=otro_usuario)) |
            (Q(remitente=otro_usuario, destinatario=self.request.user))
        ).select_related('remitente', 'sticker', 'mensaje_respondido', 'mensaje_respondido__remitente', 'llamada')

        # ?antes=<id>: la página anterior (botón "Ver mensajes anteriores").
        # ?desde=<id>: todo a partir de ese mensaje (refresco en vivo cuando ya se cargó historial).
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
        context['hay_anteriores'] = hay_mas
        context['primer_id'] = lista[-1].id if lista else None
        context['mensajes'] = con_hilos_compartidos(marcar_fechas(lista[::-1]), self.request.user)
        return context

    def post(self, request, *args, **kwargs):
        if getattr(request, 'limited', False):
            return JsonResponse({'error': 'Estás enviando mensajes muy rápido. Espera un momento.'}, status=429)

        otro_usuario = get_object_or_404(UsuarioForo, username=self.kwargs['username'])
        if hay_bloqueo(request.user, otro_usuario):
            return JsonResponse({'error': 'No puedes escribir a este usuario.'}, status=403)
        if not otro_usuario.is_active:  # suspendida (usuarios/suspension.py)
            return JsonResponse({'error': 'Esta cuenta está suspendida: no se le puede escribir.'}, status=403)
        son_amigos = request.user.seguidos.filter(id=otro_usuario.id).exists() and otro_usuario.seguidos.filter(id=request.user.id).exists()

        if not son_amigos:
            return JsonResponse({'error': 'No tienen permisos para chatear.'}, status=403)

        conversacion = Mensaje.objects.filter(
            Q(remitente=request.user, destinatario=otro_usuario) | Q(remitente=otro_usuario, destinatario=request.user)
        )
        url_chat = reverse('chat_usuario', kwargs={'username': request.user.username})

        def notificar(texto):
            # Como WhatsApp: de título solo el nombre, con su foto; los mensajes se van sumando en la misma
            # notificación (extra “acumular”, static/js/sw.js)
            avisar(otro_usuario, request.user.username, texto, url_chat, clave_antispam=f'chat:{request.user.pk}',
                   repetir_en_silencio=True,
                   extra={'acumular': True, 'remitente': request.user.username, 'icono': foto_de(request.user)})

        respuesta = enviar_mensaje(request, conversacion, {'destinatario': otro_usuario}, notificar)
        if respuesta is not None:
            return respuesta
        return redirect('chat_usuario', username=otro_usuario.username)


def enviar_mensaje(request, conversacion, destino, notificar):
    """
    Como _guardar_mensaje, pero cada envío del navegador trae una marca única (`envio_id`, static: mensajes.html):
    si la misma llega dos veces (doble toque, o la red que reintenta tras cortarse con la foto ya subida), el
    mensaje se guarda una sola vez y la segunda recibe la misma respuesta. Si el envío falla, la marca se libera
    para poder reintentar.
    """
    envio = (request.POST.get('envio_id') or '').strip()
    if not re.fullmatch(r'[A-Za-z0-9-]{8,64}', envio):
        return _guardar_mensaje(request, conversacion, destino, notificar)
    clave = f'chat-envio:{request.user.pk}:{envio}'
    if not cache.add(clave, 'en-curso', ENVIO_RECORDAR_SEGUNDOS):
        anterior = cache.get(clave)
        return JsonResponse({'status': 'success', 'id': anterior if isinstance(anterior, int) else None, 'repetido': True})
    try:
        respuesta = _guardar_mensaje(request, conversacion, destino, notificar)
    except Exception:
        cache.delete(clave)
        raise
    datos = json.loads(respuesta.content) if isinstance(respuesta, JsonResponse) else {}
    if datos.get('status') == 'success':
        cache.set(clave, datos.get('id') or 'hecho', ENVIO_RECORDAR_SEGUNDOS)
    else:
        cache.delete(clave)
    return respuesta


ENVIO_RECORDAR_SEGUNDOS = 15 * 60


def _guardar_mensaje(request, conversacion, destino, notificar):
    """
    Guarda un mensaje (texto, hasta 4 fotos, sticker, nota de voz y/o respuesta a otro) en un chat de dos o en un
    grupo (usuarios/grupos.py). `conversacion`: los mensajes de esa conversación (para validar a cuál
    se responde); `destino`: {'destinatario': u} o {'grupo': g}; `notificar(texto)`: el aviso push.
    Devuelve el JsonResponse para fetch/htmx, o None si fue un envío normal de formulario.
    """
    contenido, error = limpiar_texto(
        request.POST.get('contenido'), MAX_MENSAJE, requerido=False, nombre='El mensaje'
    )
    if error:
        return JsonResponse({'error': error}, status=400)

    mensaje_padre = None
    mensaje_respondido_id = a_int(request.POST.get('mensaje_respondido_id'))
    if mensaje_respondido_id:
        mensaje_padre = conversacion.filter(eliminado=False, es_aviso=False, id=mensaje_respondido_id).first()

    sticker_id = a_int(request.POST.get('sticker_id'))
    sticker_univoz = (request.POST.get('sticker_univoz') or '').strip()
    if sticker_id or sticker_univoz:
        sticker = None
        if sticker_id:
            # Solo se envían stickers propios (los recibidos se copian antes con "Guardar").
            sticker = Sticker.objects.filter(pk=sticker_id, propietario=request.user).first()
            if sticker is None:
                return JsonResponse({'error': 'Ese sticker ya no existe.'}, status=400)
        elif sticker_univoz not in CLAVES_UNIVOZ:
            return JsonResponse({'error': 'Ese sticker ya no existe.'}, status=400)
        nuevo = Mensaje.objects.create(
            remitente=request.user, mensaje_respondido=mensaje_padre,
            sticker=sticker, sticker_univoz='' if sticker else sticker_univoz, **destino,
        )
        notificar('🖼️ Sticker')
        return JsonResponse({'status': 'success', 'id': nuevo.id})

    nota = request.FILES.get('audio')
    if nota:
        # Nota de voz (static/js/notas_voz.js): va sola, sin texto ni fotos
        if is_ratelimited(request, group='chat_audios', key='user', rate='20/m', method='POST', increment=True):
            return JsonResponse({'error': 'Estás enviando notas de voz muy rápido. Espera un momento.'}, status=429)
        audio, segundos, onda = validar_nota_voz(nota, request.POST.get('audio_duracion'), request.POST.get('audio_onda'))
        if audio is None:
            return JsonResponse({'error': onda}, status=400)
        nuevo_mensaje = Mensaje(remitente=request.user, mensaje_respondido=mensaje_padre, audio_duracion=segundos,
                                audio_onda=onda, **destino)
        try:
            nuevo_mensaje.audio.save(audio.name, audio, save=False)
            nuevo_mensaje.save()
        except Exception:
            logger.exception('Error enviando nota de voz (usuario %s)', request.user.id)
            if nuevo_mensaje.audio:
                nuevo_mensaje.audio.delete(save=False)
            return JsonResponse({'error': 'No se pudo enviar la nota de voz. Intenta de nuevo.'}, status=500)
        notificar(f'🎤 Nota de voz ({nuevo_mensaje.duracion_audio})')
        return JsonResponse({'status': 'success', 'id': nuevo_mensaje.id})

    archivos_subidos = request.FILES.getlist('imagen')
    if len(archivos_subidos) > 4:
        return JsonResponse({'error': 'No puedes enviar más de 4 imágenes.'}, status=400)

    if archivos_subidos and is_ratelimited(
        request, group='chat_imagenes', key='user', rate='10/m', method='POST', increment=True
    ):
        return JsonResponse({'error': 'Estás enviando imágenes muy rápido. Espera un momento.'}, status=429)

    archivos, error = procesar_imagenes(archivos_subidos, max_mb=5)
    if error:
        return JsonResponse({'error': error}, status=400)

    if not contenido and not archivos:
        return JsonResponse({'error': 'El mensaje está vacío.'}, status=400)

    nuevo_mensaje = Mensaje(remitente=request.user, contenido=contenido or None, mensaje_respondido=mensaje_padre, **destino)
    deshacer_subida = None
    try:
        if archivos:
            deshacer_subida = asignar_imagenes_en_paralelo(
                nuevo_mensaje, ('imagen', 'imagen2', 'imagen3', 'imagen4'), archivos
            )
        nuevo_mensaje.save()
    except Exception:
        logger.exception('Error enviando mensaje (usuario %s)', request.user.id)
        if deshacer_subida:
            deshacer_subida()
        return JsonResponse({'error': 'No se pudo enviar el mensaje. Intenta de nuevo.'}, status=500)

    notificar(contenido or '📷 Foto')

    if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.headers.get('HX-Request') or request.POST.get('envio_id'):
        return JsonResponse({'status': 'success', 'id': nuevo_mensaje.id})
    return None


def key_email(group, request):
    return (request.POST.get('email') or '').strip().lower() or 'sin-email'


def _limpiar_sesion_reset(request):
    for clave in CLAVES_SESION_RESET:
        request.session.pop(clave, None)


def _usuario_verificado_reset(request):
    usuario_id = request.session.get('reset_verificado_id')
    verificado_en = request.session.get('reset_verificado_en')
    if not usuario_id or not verificado_en:
        return None
    if timezone.now().timestamp() - verificado_en > RESET_VERIFICACION_SEGUNDOS:
        return None
    return UsuarioForo.objects.filter(id=usuario_id, is_active=True).first()


@never_cache
def solicitar_reset_password(request):
    if request.user.is_authenticated:
        return redirect('inicio')

    form_email = SolicitarResetPasswordForm()
    form_codigo = VerificarCodigoResetForm()

    if request.method == 'POST':
        accion = request.POST.get('accion')

        if accion == 'enviar_codigo':
            form_email = SolicitarResetPasswordForm(request.POST)
            if form_email.is_valid():
                email = form_email.cleaned_data['email'].strip().lower()

                if (
                    is_ratelimited(request, group='reset_ip', key=ip_key, rate='30/h', method='POST', increment=True)
                    or is_ratelimited(request, group='reset_email', key=key_email, rate='3/h', method='POST', increment=True)
                ):
                    messages.error(request, 'Demasiados intentos. Espera unos minutos e inténtalo de nuevo.')
                else:
                    usuario = UsuarioForo.objects.filter(email__iexact=email, is_active=True).first()
                    if usuario:
                        if usuario.puede_pedir_codigo_reset():
                            codigo = usuario.generar_codigo_reset_password()
                            try:
                                enviar_codigo(
                                    email, 'Tu código de recuperación - UniVoz', 'Recupera tu cuenta',
                                    f'Hola, {usuario.username}. Pediste cambiar tu contraseña: escribe este código en '
                                    'UniVoz para crear una nueva.',
                                    codigo, 'Si no lo pediste tú, ignora este correo: tu contraseña sigue igual.',
                                )
                            except Exception:
                                logger.exception('No se pudo enviar el correo de reset (usuario %s)', usuario.id)
                        request.session['reset_usuario_id'] = usuario.id
                    else:
                        request.session.pop('reset_usuario_id', None)

                    request.session['reset_esperando'] = True
                    messages.success(request, 'Si ese correo está registrado, te enviamos un código de verificación.')
                    return redirect('recuperar_password')

        elif accion == 'verificar_codigo':
            if not request.session.get('reset_esperando'):
                messages.error(request, 'Tu sesión expiró, solicita el código de nuevo.')
                return redirect('recuperar_password')

            form_codigo = VerificarCodigoResetForm(request.POST)
            if is_ratelimited(request, group='reset_verificar', key=ip_key, rate='30/h', method='POST', increment=True):
                messages.error(request, 'Demasiados intentos. Espera unos minutos e inténtalo de nuevo.')
            elif form_codigo.is_valid():
                usuario_id = request.session.get('reset_usuario_id')
                usuario = UsuarioForo.objects.filter(id=usuario_id, is_active=True).first() if usuario_id else None

                if usuario and usuario.verificar_codigo_reset_password(form_codigo.cleaned_data['codigo']):
                    usuario.limpiar_codigo_reset_password()
                    request.session.pop('reset_usuario_id', None)
                    request.session.pop('reset_esperando', None)
                    request.session['reset_verificado_id'] = usuario.id
                    request.session['reset_verificado_en'] = timezone.now().timestamp()
                    return redirect('nueva_password')

                messages.error(request, 'Código incorrecto o expirado.')

        elif accion == 'reenviar':
            request.session.pop('reset_usuario_id', None)
            request.session.pop('reset_esperando', None)
            return redirect('recuperar_password')

    esperando_codigo = request.session.get('reset_esperando', False)
    return render(request, 'usuarios/solicitar_reset.html', {
        'form_email': form_email,
        'form_codigo': form_codigo,
        'esperando_codigo': esperando_codigo,
    })


@never_cache
@ratelimit(key=ip_key, group='nueva_password', rate='10/h', method='POST', block=False)
def nueva_password(request):
    usuario = _usuario_verificado_reset(request)

    if not usuario:
        _limpiar_sesion_reset(request)
        messages.error(request, 'Tu verificación expiró. Solicita el código de nuevo.')
        return redirect('recuperar_password')

    form = NuevaPasswordForm(request.POST or None)
    if request.method == 'POST':
        if getattr(request, 'limited', False):
            messages.error(request, 'Demasiados intentos. Espera unos minutos e inténtalo de nuevo.')
        elif form.is_valid():
            try:
                validate_password(form.cleaned_data['password1'], usuario)
            except ValidationError as e:
                form.add_error('password1', e)
            else:
                usuario.set_password(form.cleaned_data['password1'])
                usuario.save(update_fields=['password'])
                via_codigo = request.session.get('reset_via_codigo')
                _limpiar_sesion_reset(request)
                login(request, usuario, backend='django.contrib.auth.backends.ModelBackend')
                messages.success(request, 'Tu contraseña fue cambiada correctamente.')
                if via_codigo:
                    # El código es de un solo uso: se reemplaza por uno nuevo que se muestra ahora.
                    request.session[SESION_CODIGO_NUEVO] = usuario.generar_codigo_recuperacion()
                    return redirect('codigo_recuperacion')
                return redirect('inicio')

    return render(request, 'usuarios/nueva_password.html', {'form': form})


class TerminosView(TemplateView):
    template_name = 'usuarios/terminos.html'


class PrivacidadView(TemplateView):
    template_name = 'usuarios/privacidad.html'


def key_username(group, request):
    return (request.POST.get('username') or '').strip().lower() or 'sin-usuario'


@never_cache
def recuperar_con_codigo(request):
    """Recuperar la cuenta con el código de recuperación (para quien no puso correo)."""
    if request.user.is_authenticated:
        return redirect('inicio')

    form = RecuperarConCodigoForm(request.POST or None)
    if request.method == 'POST':
        if (
            is_ratelimited(request, group='recuperar_codigo_ip', key=ip_key, rate='20/h', method='POST', increment=True)
            or is_ratelimited(request, group='recuperar_codigo_usuario', key=key_username, rate='5/h', method='POST', increment=True)
        ):
            messages.error(request, 'Demasiados intentos. Espera un rato e inténtalo de nuevo.')
        elif form.is_valid():
            usuario = UsuarioForo.objects.filter(
                username__iexact=form.cleaned_data['username'].strip(), is_active=True
            ).first()
            # Mismo mensaje si el usuario no existe o el código falla: no revelamos qué cuentas existen.
            if usuario and usuario.verificar_codigo_recuperacion(form.cleaned_data['codigo']):
                _limpiar_sesion_reset(request)
                request.session['reset_verificado_id'] = usuario.id
                request.session['reset_verificado_en'] = timezone.now().timestamp()
                request.session['reset_via_codigo'] = True
                return redirect('nueva_password')
            messages.error(request, 'El usuario o el código no son correctos.')

    return render(request, 'usuarios/recuperar_con_codigo.html', {'form': form})


@login_required
@never_cache
def codigo_recuperacion(request):
    """Muestra el código recién generado (una sola vez) o permite generar uno nuevo."""
    if request.method == 'POST':
        if is_ratelimited(request, group='nuevo_codigo', key='user', rate='5/h', method='POST', increment=True):
            messages.error(request, 'Has generado muchos códigos. Inténtalo más tarde.')
            return redirect('seguridad')
        request.session[SESION_CODIGO_NUEVO] = request.user.generar_codigo_recuperacion()
        return redirect('codigo_recuperacion')  # PRG: recargar no genera otro código

    codigo = request.session.pop(SESION_CODIGO_NUEVO, None)
    if not codigo:
        return redirect('seguridad')
    continuar = request.session.pop(SESION_VOLVER, None) or reverse('inicio')
    return render(request, 'usuarios/codigo_recuperacion.html', {'codigo': codigo, 'continuar': continuar})


@login_required
@never_cache
def eliminar_cuenta_view(request):
    """Borra la cuenta y sus datos tras confirmar con la contraseña (ver usuarios/borrado.py)."""
    from usuarios.borrado import eliminar_cuenta
    error = None
    if request.method == 'POST':
        if is_ratelimited(request, group='eliminar_cuenta', key='user', rate='10/h', method='POST', increment=True):
            error = 'Demasiados intentos. Espera unos minutos.'
        elif request.user.is_superuser:
            error = 'Las cuentas de administración no se pueden eliminar desde aquí.'
        elif not request.user.check_password(request.POST.get('password') or ''):
            error = 'La contraseña no es correcta.'
        elif request.POST.get('confirmar') != 'on':
            error = 'Marca la casilla para confirmar que entiendes que no se puede deshacer.'
        else:
            usuario = request.user
            logger.info('Cuenta eliminada por su dueño: %s (id %s)', usuario.username, usuario.pk)
            logout(request)
            eliminar_cuenta(usuario)
            messages.success(request, 'Tu cuenta y tus datos se eliminaron. ¡Gracias por haber sido parte de UniVoz!')
            return redirect('inicio')
    return render(request, 'usuarios/eliminar_cuenta.html', {'error': error, 'url_seguridad': reverse('seguridad')})


@login_required
@never_cache
def seguridad(request):
    """Cambiar contraseña, código de recuperación y estado del correo."""
    form = PasswordChangeForm(request.user, request.POST or None)
    if request.method == 'POST':
        if is_ratelimited(request, group='cambiar_password', key='user', rate='10/h', method='POST', increment=True):
            messages.error(request, 'Demasiados intentos. Espera unos minutos.')
        elif form.is_valid():
            form.save()
            update_session_auth_hash(request, form.user)  # no cerrar la sesión actual
            messages.success(request, 'Tu contraseña se cambió correctamente.')
            return redirect('seguridad')
    return render(request, 'usuarios/seguridad.html', {
        'form': form,
        'bloqueados': request.user.bloqueados.order_by('username'),
    })


MSG_MUCHOS_REPORTES = 'Has enviado muchos reportes. Intenta más tarde.'


@login_required
@require_POST
@limite_seguir
def bloquear_usuario(request, username):
    """POST accion=bloquear|desbloquear. Responde JSON (fetch) o redirige."""
    otro = get_object_or_404(UsuarioForo, username=username)
    destino = reverse('perfil_usuario', kwargs={'username': otro.username})
    if getattr(request, 'limited', False):
        return JsonResponse({'error': 'Vas muy rápido. Espera un momento.'}, status=429)
    if otro == request.user:
        return JsonResponse({'error': 'No puedes bloquearte a ti mismo.'}, status=400)

    if request.POST.get('accion') == 'desbloquear':
        desbloquear(request.user, otro)
        mensaje = f'Desbloqueaste a {otro.username}.'
    else:
        bloquear(request.user, otro)
        mensaje = f'Bloqueaste a {otro.username}. No verán el contenido del otro ni podrán escribirse.'

    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return JsonResponse({'ok': True, 'mensaje': mensaje, 'destino': destino})
    messages.success(request, mensaje)
    return redirect(destino)


@login_required
@require_POST
@limite_reportes
def reportar_usuario(request, username):
    if getattr(request, 'limited', False):
        return JsonResponse({'error': MSG_MUCHOS_REPORTES}, status=429)
    otro = get_object_or_404(UsuarioForo, username=username)
    if otro == request.user:
        return JsonResponse({'error': 'No puedes reportarte a ti mismo.'}, status=400)
    crear_reporte(request, Reporte.TIPO_USUARIO, otro, otro.descripcion or '')
    return JsonResponse({'ok': True, 'mensaje': 'Gracias por tu reporte. Lo revisaremos pronto.'})


MAX_MB_PRUEBA = 8


@login_required
@require_POST
@limite_reportes
def denunciar_usuario(request, username):
    """
    Denunciar a alguien desde la lista de chats (mantener presionado o “⋯”): motivo, explicación larga
    y hasta 6 fotos de prueba que solo ve el equipo (foro/moderacion.py crear_denuncia). Opcionalmente
    lo bloquea a la vez.
    """
    from foro.moderacion import MAX_PRUEBAS, crear_denuncia
    from foro.utils import limpiar_imagen, validar_imagen
    if getattr(request, 'limited', False):
        return JsonResponse({'error': MSG_MUCHOS_REPORTES}, status=429)
    otro = get_object_or_404(UsuarioForo, username=username)
    if otro == request.user:
        return JsonResponse({'error': 'No puedes denunciarte a ti mismo.'}, status=400)
    archivos = request.FILES.getlist('prueba')
    if len(archivos) > MAX_PRUEBAS:
        return JsonResponse({'error': f'Puedes adjuntar {MAX_PRUEBAS} fotos como máximo.'}, status=400)
    pruebas = []
    for archivo in archivos:
        error = validar_imagen(archivo, max_mb=MAX_MB_PRUEBA)
        if error:
            return JsonResponse({'error': error}, status=400)
        try:
            # Sin el filtro de contenido sexual: una captura de acoso puede ser justo eso, y es la prueba.
            pruebas.append(limpiar_imagen(archivo))
        except Exception:
            logger.exception('No se pudo procesar una prueba de denuncia')
            return JsonResponse({'error': 'No se pudo procesar una de las fotos. Prueba con otra.'}, status=400)
    # Desde un grupo: se adjuntan los últimos mensajes del grupo (si los dos son integrantes)
    copia = None
    sus_mensajes = Mensaje.objects.filter(remitente=otro, destinatario=request.user)  # de aquí, sus notas de voz
    grupo_id = a_int(request.GET.get('grupo'))
    if grupo_id:
        from usuarios.grupos import copia_de_grupo
        from usuarios.models import Integrante
        mia = Integrante.objects.filter(grupo_id=grupo_id, usuario=request.user).select_related('grupo').first()
        if mia and Integrante.objects.filter(grupo_id=grupo_id, usuario=otro).exists():
            copia = f'[Grupo “{mia.grupo.nombre}”]\n' + copia_de_grupo(mia.grupo, desde=mia.desde)
            sus_mensajes = Mensaje.objects.filter(remitente=otro, grupo_id=grupo_id, id__gt=mia.desde)
    try:
        crear_denuncia(request, otro, pruebas, copia=copia, sus_mensajes=sus_mensajes)
    except Exception:
        logger.exception('No se pudo guardar la denuncia (usuario %s)', request.user.id)
        return JsonResponse({'error': 'No se pudo enviar la denuncia. Intenta de nuevo.'}, status=500)
    mensaje = 'Gracias por tu denuncia. El equipo la revisará pronto.'
    if request.POST.get('bloquear') == '1':
        bloquear(request.user, otro)
        mensaje = f'Denuncia enviada y bloqueaste a {otro.username}.'
    return JsonResponse({'ok': True, 'mensaje': mensaje, 'bloqueado': request.POST.get('bloquear') == '1'})


def datos_sticker(sticker):
    return {'id': sticker.pk, 'url': sticker.imagen.url, 'quitar': reverse('quitar_sticker', args=[sticker.pk])}


@login_required
@require_POST
@ratelimit(key='user', rate='30/h', method='POST', block=False)
def crear_sticker(request):
    """Guarda en "Mis stickers" la imagen que sale del editor (modo sticker)."""
    if getattr(request, 'limited', False):
        return JsonResponse({'error': 'Estás creando stickers muy rápido. Espera un rato.'}, status=429)
    if request.user.stickers.filter(oculto=False).count() >= MAX_STICKERS:
        return JsonResponse({'error': f'Ya tienes {MAX_STICKERS} stickers. Quita alguno para crear otro.'}, status=400)
    archivo = request.FILES.get('imagen')
    if not archivo:
        return JsonResponse({'error': 'Elige una imagen.'}, status=400)
    limpio, error = procesar_sticker(archivo)
    if error:
        return JsonResponse({'error': error}, status=400)
    sticker = Sticker.objects.create(propietario=request.user, imagen=limpio)
    return JsonResponse(datos_sticker(sticker), status=201)


@login_required
@require_POST
def quitar_sticker(request, sticker_id):
    """
    Quita un sticker de "Mis stickers". Si ya se envió en algún chat solo se oculta, para que
    esos mensajes lo sigan mostrando; si no, se borra (y su archivo, ver foro/archivos.py).
    """
    sticker = get_object_or_404(Sticker, pk=sticker_id, propietario=request.user)
    if Mensaje.objects.filter(sticker=sticker).exists():
        sticker.oculto = True
        sticker.save(update_fields=['oculto'])
    else:
        sticker.delete()
    return JsonResponse({'ok': True})


@login_required
@require_POST
@ratelimit(key='user', rate='30/h', method='POST', block=False)
def guardar_sticker(request, mensaje_id):
    """Copia a "Mis stickers" el sticker de un mensaje de una conversación propia."""
    if getattr(request, 'limited', False):
        return JsonResponse({'error': 'Estás guardando stickers muy rápido. Espera un rato.'}, status=429)
    mensaje = get_object_or_404(
        Mensaje.objects.select_related('sticker'),
        Q(remitente=request.user) | Q(destinatario=request.user)
        | Q(grupo__integrantes__usuario=request.user, id__gt=F('grupo__integrantes__desde')),
        pk=mensaje_id, sticker__isnull=False,
    )
    if request.user.stickers.filter(oculto=False).count() >= MAX_STICKERS:
        return JsonResponse({'error': f'Ya tienes {MAX_STICKERS} stickers. Quita alguno para guardar otro.'}, status=400)
    try:
        with mensaje.sticker.imagen.open('rb') as original:
            limpio, error = procesar_sticker(original)
    except Exception:
        logger.exception('No se pudo copiar el sticker del mensaje %s', mensaje.pk)
        limpio, error = None, 'No se pudo guardar el sticker. Intenta de nuevo.'
    if error:
        return JsonResponse({'error': error}, status=400)
    sticker = Sticker.objects.create(propietario=request.user, imagen=limpio)
    return JsonResponse({**datos_sticker(sticker), 'mensaje': 'Guardado en Mis stickers.'}, status=201)


@login_required
@require_POST
def eliminar_mensaje(request, mensaje_id):
    """Elimina para todos un mensaje propio: se borran texto, fotos, nota de voz (también del almacenamiento) y sticker."""
    mensaje = get_object_or_404(Mensaje, pk=mensaje_id, remitente=request.user, es_aviso=False)
    if not mensaje.eliminado:
        mensaje.eliminado = True
        mensaje.contenido = None
        mensaje.imagen = mensaje.imagen2 = mensaje.imagen3 = mensaje.imagen4 = None
        mensaje.audio, mensaje.audio_duracion, mensaje.audio_onda = None, None, ''
        mensaje.sticker = None
        mensaje.sticker_univoz = ''
        mensaje.save()
        avisar_cambio_de_mensaje(mensaje)
    return JsonResponse({'ok': True})


def avisar_cambio_de_mensaje(mensaje):
    """Se editó o borró un mensaje: el chat abierto de los involucrados (los dos, o todo el grupo) se refresca."""
    from foro.notificaciones import avisar_cambio_en_chat
    if mensaje.grupo_id:
        from usuarios.grupos import avisar_integrantes
        avisar_integrantes(mensaje.grupo, cambio=True)
    else:
        avisar_cambio_en_chat(mensaje.remitente, mensaje.destinatario)


@login_required
@require_POST
@ratelimit(key='user', rate='30/m', method='POST', block=False)
def editar_mensaje(request, mensaje_id):
    """Cambia el texto de un mensaje propio durante los primeros minutos."""
    if getattr(request, 'limited', False):
        return JsonResponse({'error': 'Estás editando muy rápido. Espera un momento.'}, status=429)
    mensaje = get_object_or_404(Mensaje, pk=mensaje_id, remitente=request.user)
    if not mensaje.se_puede_editar:
        return JsonResponse({'error': f'Solo puedes editar mensajes de texto durante {MINUTOS_PARA_EDITAR} minutos.'}, status=400)
    contenido, error = limpiar_texto(request.POST.get('contenido'), MAX_MENSAJE, nombre='El mensaje')
    if error:
        return JsonResponse({'error': error}, status=400)
    if contenido != mensaje.contenido:
        mensaje.contenido = contenido
        mensaje.editado = True
        mensaje.save(update_fields=['contenido', 'editado'])
        avisar_cambio_de_mensaje(mensaje)
    return JsonResponse({'ok': True})


@login_required
@require_POST
@limite_reportes
def reportar_mensaje(request, mensaje_id):
    """Solo se pueden reportar mensajes recibidos."""
    if getattr(request, 'limited', False):
        return JsonResponse({'error': MSG_MUCHOS_REPORTES}, status=429)
    mensaje = get_object_or_404(Mensaje, pk=mensaje_id, destinatario=request.user)
    copia = mensaje.contenido or ''
    if mensaje.es_sticker:
        copia += '\n[sticker]'
    if mensaje.imagenes_lista:
        copia += f"\n[{len(mensaje.imagenes_lista)} imagen(es) adjunta(s)]"
    crear_reporte(request, Reporte.TIPO_MENSAJE, mensaje.remitente, copia.strip(), mensaje=mensaje)
    return JsonResponse({
        'ok': True,
        'mensaje': 'Gracias por tu reporte. Si quieres dejar de recibir sus mensajes, bloquéalo desde su perfil.',
    })
