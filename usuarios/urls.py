from django.urls import path

from usuarios import fondos, grupos, invitaciones, llamadas

from usuarios.views import (
    EditarPerfilView,
    amigos_para_enviar,
    enviar_hilo,
    editar_perfil_viejo,
    estilo_carnet_vista,
    PerfilView, 
    RegistroUsuarioView,
    VerTodasLasImagenesSubidasPorUsuario, 
    actualizar_avatar, 
    confirmar_email,
    codigo_recuperacion,
    recuperar_con_codigo,
    seguridad,
    preferencia_en_linea,
    cerrar_primeros_pasos,
    buscar_mencion,
    chat_nuevos,
    presencia_amigos,
    eliminar_cuenta_view,
    logout_view,
    nueva_password, 
    seguir_usuario,
    lista_seguimiento,
    accion_persona_sugerida,
    LoginLimitadoView,
    bloquear_usuario,
    reportar_usuario,
    denunciar_usuario,
    reportar_mensaje,
    eliminar_mensaje,
    editar_mensaje,
    crear_sticker,
    quitar_sticker,
    guardar_sticker,
    BandejaMensajesView, 
    ChatView,
    TerminosView,
    PrivacidadView,
    solicitar_reset_password
)

urlpatterns = [
    path('registro/', RegistroUsuarioView.as_view(), name='registro' ),
    path('i/<str:username>/', invitaciones.enlace, name='invitacion'),
    path('invitar/', invitaciones.invitar, name='invitar'),
    path('login/', LoginLimitadoView.as_view(), name='login'),
    path('logout/', logout_view, name='logout' ),

    #urls del perfil del usuario
    path('perfil/actualizar-avatar/', actualizar_avatar, name='actualizar_avatar'),
    path('perfil/<str:username>/', PerfilView.as_view(), name='perfil_usuario'),
    path('perfil/<str:username>/seguir/', seguir_usuario, name='seguir_usuario'),
    path('perfil/<str:username>/seguidores/', lista_seguimiento, {'tipo': 'seguidores'}, name='seguidores'),
    path('perfil/<str:username>/siguiendo/', lista_seguimiento, {'tipo': 'siguiendo'}, name='siguiendo'),
    path('sugeridas/<str:username>/<str:accion>/', accion_persona_sugerida, name='accion_persona_sugerida'),
    path('perfil/<str:username>/bloquear/', bloquear_usuario, name='bloquear_usuario'),
    path('perfil/<str:username>/reportar/', reportar_usuario, name='reportar_usuario'),
    path('perfil/<str:username>/denunciar/', denunciar_usuario, name='denunciar_usuario'),
    path('mensaje/<int:mensaje_id>/reportar/', reportar_mensaje, name='reportar_mensaje'),
    path('mensaje/<int:mensaje_id>/eliminar/', eliminar_mensaje, name='eliminar_mensaje'),
    path('mensaje/<int:mensaje_id>/editar/', editar_mensaje, name='editar_mensaje'),
    path('mensaje/<int:mensaje_id>/guardar-sticker/', guardar_sticker, name='guardar_sticker'),
    path('stickers/crear/', crear_sticker, name='crear_sticker'),
    path('stickers/<int:sticker_id>/quitar/', quitar_sticker, name='quitar_sticker'),
    # Siempre se edita la cuenta con la sesión iniciada: la URL no lleva nombre de usuario.
    path('editar-perfil/', EditarPerfilView.as_view(), name='editar_perfil'),
    path('editar-perfil/estilo/', estilo_carnet_vista, name='estilo_carnet'),
    path('editar-perfil/<str:username>/', editar_perfil_viejo),
    path('confirmar-email/', confirmar_email, name='confirmar_email'),
    path('imagenes-subidas/<str:username>/', VerTodasLasImagenesSubidasPorUsuario.as_view(), name='imagenes_subidas_usuario'),

    #urls para el lanzamiento y recibimiento de mensajes
    path('mensajes/', BandejaMensajesView.as_view(), name='bandeja_mensajes'),
    path('mensajes/grupos/crear/', grupos.crear_grupo, name='crear_grupo'),
    path('mensajes/fondo/guardar/', fondos.guardar_fondo, name='guardar_fondo'),
    # Llamadas de voz (usuarios/llamadas.py)
    path('llamadas/iniciar/', llamadas.iniciar, name='llamada_iniciar'),
    path('llamadas/<int:pk>/contestar/', llamadas.contestar, name='llamada_contestar'),
    path('llamadas/<int:pk>/rechazar/', llamadas.rechazar, name='llamada_rechazar'),
    path('llamadas/<int:pk>/colgar/', llamadas.colgar, name='llamada_colgar'),
    path('llamadas/<int:pk>/repicar/', llamadas.repicar, name='llamada_repicar'),
    path('llamadas/<int:pk>/rechazar-aviso/', llamadas.rechazar_desde_push, name='llamada_rechazar_push'),
    path('cuenta/llamadas/', llamadas.preferencia, name='preferencia_llamadas'),
    path('mensajes/grupo/<int:pk>/', grupos.GrupoView.as_view(), name='chat_grupo'),
    path('mensajes/grupo/<int:pk>/nuevos/', grupos.grupo_nuevos, name='grupo_nuevos'),
    path('mensajes/grupo/<int:pk>/<str:accion>/', grupos.accion_grupo, name='accion_grupo'),
    path('chat/presencia/', presencia_amigos, name='presencia_amigos'),
    path('chat/para-enviar/', amigos_para_enviar, name='amigos_para_enviar'),
    path('hilo/<uuid:public_id>/enviar/', enviar_hilo, name='enviar_hilo'),
    path('mensajes/<str:username>/', ChatView.as_view(), name='chat_usuario'),
    path('mensajes/<str:username>/nuevos/', chat_nuevos, name='chat_nuevos'),

    #urls para recuperar contraseña si se le olvidó al usuario
    path('recuperar/', solicitar_reset_password, name='recuperar_password'),
    path('recuperar/nueva-password/', nueva_password, name='nueva_password'),
    path('recuperar/con-codigo/', recuperar_con_codigo, name='recuperar_con_codigo'),

    #seguridad de la cuenta
    path('cuenta/seguridad/', seguridad, name='seguridad'),
    path('cuenta/en-linea/', preferencia_en_linea, name='preferencia_en_linea'),
    path('cuenta/primeros-pasos/cerrar/', cerrar_primeros_pasos, name='cerrar_primeros_pasos'),
    path('menciones/buscar/', buscar_mencion, name='buscar_mencion'),
    path('cuenta/eliminar/', eliminar_cuenta_view, name='eliminar_cuenta'),
    path('cuenta/codigo-recuperacion/', codigo_recuperacion, name='codigo_recuperacion'),

    #terminos de privacidad y condiciones
    path('terminos/', TerminosView.as_view(), name='terminos'),
    path('privacidad/', PrivacidadView.as_view(), name='privacidad'),
]
