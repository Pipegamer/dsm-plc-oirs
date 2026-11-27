from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include("oirs.api_urls")),
    path("", include("portal.urls")),
    path("cuentas/", include("cuentas.urls")),
    path("oirs/", include("oirs.urls")),
    path("satisfaccion/", include("satisfaccion.urls")),
]