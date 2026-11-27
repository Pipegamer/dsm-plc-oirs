from django.contrib.auth.views import LogoutView
from django.urls import path
from . import views

app_name = "cuentas"

urlpatterns = [
    path("login/", views.login_seguro, name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("auditoria/", views.auditoria_ti, name="auditoria"),
]