from django.http import JsonResponse
from django.shortcuts import render


class SecurityHeadersMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)

        # Evita exponer URLconf / rutas internas en errores 404 incluso en entorno local (DEBUG=True)
        if response.status_code == 404 and not getattr(response, "_custom_error_page", False):
            if request.path.startswith("/api/"):
                if "application/json" not in response.get("Content-Type", ""):
                    response = JsonResponse(
                        {"error": "Endpoint o recurso de API no encontrado.", "codigo": 404, "ruta": request.path},
                        status=404,
                    )
            elif not request.path.startswith(("/static/", "/media/", "/admin/")):
                response = render(request, "404.html", {"ruta_invalida": request.path}, status=404)
                response._custom_error_page = True

        response["X-Frame-Options"] = "SAMEORIGIN"
        response["X-Content-Type-Options"] = "nosniff"
        response["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response["Content-Security-Policy"] = (
            "default-src 'self'; "
            "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://fonts.googleapis.com; "
            "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
            "font-src 'self' https://cdn.jsdelivr.net https://fonts.gstatic.com data:; "
            "img-src 'self' data: https:; "
            "connect-src 'self' https://cdn.jsdelivr.net; "
            "frame-src 'self' https://www.openstreetmap.org;"
        )
        return response