from django.urls import path
from . import views

app_name = "portal"

urlpatterns = [
    path("", views.home, name="home"),
    path("noticias/", views.noticias_lista, name="noticias"),
    path("noticias/<int:pk>/", views.noticia_detalle, name="noticia_detalle"),
    path("programas/", views.programas_tramites, name="programas"),
    path("sectorizacion/", views.buscar_sector, name="sectorizacion"),
    path("avisos/gestion/", views.gestion_avisos, name="gestion_avisos"),
]