from django.urls import path
from foro import portada
from foro.informacion import (AcercaView, ContactoView, GuiasView, GuiaView, NormasView, PreguntasView, UniversidadView,
                              UniversidadesView)
from foro.vivo import vivo
from foro.panel_moderacion import moderacion, moderar_reporte
from foro.estadisticas import estadisticas
from foro.views import estado_tiempo_real, EditarHilos, EliminarHilos, eliminar_respuesta, editar_respuesta, reportar_hilo, reportar_respuesta, InicioView, Like_respuesta, SugerenciasCreateView, boton_like, detalle_respuesta, detalle_respuesta_sugerencia, detalle_sugerencia, detalleHilo, editar_sugerencia, eliminar_sugerencia, explorar_usuarios, interaccion_sugerencia, like_respuesta_sugerencia, marcar_aviso_visto, notificaciones, obtener_tarjeta_hilo, guerra_de_campus, obtener_tarjeta_respuesta, obtener_tarjeta_respuesta_sugerencia, obtener_tarjeta_sugerencia, votar_encuesta, ver_encuesta

urlpatterns = [
    path('', InicioView.as_view(), name='inicio'),
    # Páginas públicas de información (foro/informacion.py)
    path('acerca/', AcercaView.as_view(), name='acerca'),
    path('universidades/', UniversidadesView.as_view(), name='universidades'),
    path('universidades/<slug:slug>/', UniversidadView.as_view(), name='universidad'),
    path('guias/', GuiasView.as_view(), name='guias'),
    path('guias/<slug:slug>/', GuiaView.as_view(), name='guia'),
    path('normas/', NormasView.as_view(), name='normas'),
    path('preguntas-frecuentes/', PreguntasView.as_view(), name='preguntas_frecuentes'),
    path('contacto/', ContactoView.as_view(), name='contacto'),
    path('detalle/<uuid:public_id>/', detalleHilo.as_view(), name='detalle_hilo'),
    path('hilo/<int:hilo_id>/like/', boton_like, name='boton_like'),
    path('hilo/<uuid:public_id>/votar/', votar_encuesta, name='votar_encuesta'),
    path('hilo/<int:hilo_id>/encuesta/', ver_encuesta, name='ver_encuesta'),

    path('hilo/<uuid:public_id>/editar/', EditarHilos.as_view(), name='editar_hilo'),
    path('hilo/<uuid:public_id>/eliminar/', EliminarHilos.as_view(), name='eliminar_hilo'),
    path('hilo/<uuid:public_id>/reportar/', reportar_hilo, name='reportar_hilo'),
    
    path('respuesta/<int:respuesta_id>/like/', Like_respuesta, name='like_respuesta'),
    path('respuesta/<uuid:public_id>/', detalle_respuesta, name='detalle_respuesta'),
    path('respuesta/<uuid:public_id>/eliminar/', eliminar_respuesta, name='eliminar_respuesta'),
    path('respuesta/<uuid:public_id>/editar/', editar_respuesta, name='editar_respuesta'),
    path('respuesta/<uuid:public_id>/reportar/', reportar_respuesta, name='reportar_respuesta'),
    path('explorar/', explorar_usuarios, name='explorar'),
    path('notificaciones/', notificaciones, name='notificaciones'),
    path('estado/', estado_tiempo_real, name='estado_tiempo_real'),
    path('vivo/', vivo, name='vivo'),
    path('moderacion/', moderacion, name='moderacion'),
    path('estadisticas/', estadisticas, name='estadisticas'),
    path('moderacion/reporte/<int:pk>/', moderar_reporte, name='moderar_reporte'),
    path('sugerencias/', SugerenciasCreateView.as_view(), name='sugerencias'),
    path('sugerencias/<uuid:public_id>/', detalle_sugerencia, name='detalle_sugerencia'),
    # Antes que la ruta genérica <str:accion>/ (like/dislike), que si no se las quedaría.
    path('sugerencias/<uuid:public_id>/editar/', editar_sugerencia, name='editar_sugerencia'),
    path('sugerencias/<uuid:public_id>/eliminar/', eliminar_sugerencia, name='eliminar_sugerencia'),
    path('sugerencias/<uuid:public_id>/<str:accion>/', interaccion_sugerencia, name='interaccion_sugerencia'),
    path('respuesta-sugerencia/<int:respuesta_id>/like/', like_respuesta_sugerencia, name='like_respuesta_sugerencia'),
    path('respuesta-sugerencia/<int:pk>/detalle/', detalle_respuesta_sugerencia, name='detalle_respuesta_sugerencia'),

    #obtener hilo
    path('hilo/<int:hilo_id>/tarjeta/', obtener_tarjeta_hilo, name='obtener_tarjeta_hilo'),
    path('guerra-de-campus/', guerra_de_campus, name='guerra_de_campus'),
    # Portada pública (foro/portada.py)
    path('portada/guerra/', portada.guerra_portada, name='guerra_portada'),

    #obtener respuesta
    path('respuesta/<int:respuesta_id>/tarjeta/', obtener_tarjeta_respuesta, name='obtener_tarjeta_respuesta'),

    #obtener notificaciones

    #Obtener sugerencias
    path('sugerencia/<int:sugerencia_id>/tarjeta/', obtener_tarjeta_sugerencia, name='obtener_tarjeta_sugerencia'),
    #Obtener respuestas de sugerencias
    path('respuesta-sugerencia/<int:respuesta_id>/tarjeta/', obtener_tarjeta_respuesta_sugerencia, name='obtener_tarjeta_respuesta_sugerencia'),

    #ruta de los avisos
    path('avisos/marcar-visto/<int:aviso_id>/', marcar_aviso_visto, name='marcar_aviso_visto'),
]