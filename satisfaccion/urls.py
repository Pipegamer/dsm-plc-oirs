from django.urls import path
from . import views

app_name = "satisfaccion"

urlpatterns = [
    path("totem/", views.totem, name="totem"),
    path("web/", views.encuesta_web, name="web"),
    path("dashboard/", views.dashboard_hibrido, name="dashboard"),
    path("dashboard/exportar-csv/", views.exportar_dashboard_csv, name="exportar_csv"),
]