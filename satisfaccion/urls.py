from django.urls import path
from . import views

app_name = "satisfaccion"

urlpatterns = [
    path("totem/", views.totem, name="totem"),
    path("dashboard/", views.dashboard_hibrido, name="dashboard"),
]