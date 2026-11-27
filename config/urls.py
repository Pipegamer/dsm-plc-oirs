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

handler404 = "config.error_views.error_404"
handler500 = "config.error_views.error_500"