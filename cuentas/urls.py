from django.contrib.auth.views import LogoutView
from django.urls import path
from . import admin_views, views

app_name = "cuentas"

urlpatterns = [
    path("login/", views.login_seguro, name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("auditoria/", views.auditoria_ti, name="auditoria"),
    path("usuarios/", admin_views.gestion_usuarios, name="gestion_usuarios"),
    path("causales/", admin_views.gestion_causales, name="gestion_causales"),
]