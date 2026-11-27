from django.contrib.auth.decorators import login_required
from django.shortcuts import render


def crear_solicitud(request):
    return render(request, "oirs/placeholder.html", {"titulo": "Formulario OIRS Web"})


def consultar_folio(request):
    return render(request, "oirs/placeholder.html", {"titulo": "Consulta de Folio OIRS"})


@login_required
def panel_funcionarios(request):
    return render(request, "oirs/placeholder.html", {"titulo": "Panel Administrativo OIRS"})