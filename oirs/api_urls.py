from django.urls import path
from . import api_views

app_name = "api"

urlpatterns = [
    path("auth/login/", api_views.api_login, name="login"),
    path("auth/refresh/", api_views.api_refresh, name="refresh"),
    path("establecimientos/", api_views.api_establecimientos, name="establecimientos"),
    path("oirs/solicitudes/", api_views.api_crear_solicitud, name="crear_solicitud"),
    path("oirs/consultar/<str:folio>/", api_views.api_consultar_folio, name="consultar_folio"),
    path("oirs/expediente/<int:pk>/", api_views.api_detalle_expediente, name="detalle_expediente"),
    path("satisfaccion/encuesta/", api_views.api_registrar_encuesta, name="registrar_encuesta"),
    path("dashboard/metricas/", api_views.api_dashboard_metricas, name="dashboard_metricas"),
]