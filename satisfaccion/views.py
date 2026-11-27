from django.shortcuts import render


def totem(request):
    return render(request, "satisfaccion/placeholder.html", {"titulo": "Totem de Satisfaccion Anonima"})