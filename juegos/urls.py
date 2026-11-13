from django.urls import path

from juegos import views

urlpatterns = [
    path('', views.inicio, name='juegos'),
    path('retar/<str:username>/', views.retar, name='juegos_retar'),
    path('partida/<int:pk>/', views.partida, name='juegos_partida'),
    path('partida/<int:pk>/estado/', views.estado, name='juegos_estado'),
    path('partida/<int:pk>/<str:que>/', views.accion, name='juegos_accion'),
]
