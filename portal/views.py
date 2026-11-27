from django.shortcuts import render
from oirs.models import Establecimiento


def home(request):
    centros = Establecimiento.objects.filter(activo=True)
    return render(request, "portal/home.html", {"centros": centros})