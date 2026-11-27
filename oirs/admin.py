from django.contrib import admin
from .models import (
    Establecimiento,
    CategoriaCausal,
    Solicitante,
    Afectado,
    SolicitudOIRS,
    HistorialEstado,
    RespuestaOficial,
)

admin.site.register(Establecimiento)
admin.site.register(CategoriaCausal)
admin.site.register(Solicitante)
admin.site.register(Afectado)
admin.site.register(SolicitudOIRS)
admin.site.register(HistorialEstado)
admin.site.register(RespuestaOficial)