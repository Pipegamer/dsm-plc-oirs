from django.urls import path
from . import views

app_name = "oirs"

urlpatterns = [
    path("nueva/", views.crear_solicitud, name="crear"),
    path("consultar/", views.consultar_folio, name="consultar"),
    path("panel/", views.panel_funcionarios, name="panel"),
]