from django.http import JsonResponse
from django.shortcuts import render


def error_404(request, exception=None):
    if request.path.startswith("/api/"):
        return JsonResponse(
            {"error": "Endpoint o recurso de API no encontrado.", "codigo": 404, "ruta": request.path},
            status=404,
        )
    resp = render(request, "404.html", {"ruta_invalida": request.path}, status=404)
    resp._custom_error_page = True
    return resp


def error_500(request):
    if request.path.startswith("/api/"):
        return JsonResponse({"error": "Error interno del servidor.", "codigo": 500}, status=500)
    return render(request, "500.html", status=500)