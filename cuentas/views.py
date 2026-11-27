from datetime import timedelta
from django.contrib import messages
from django.contrib.auth import authenticate, login
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.utils import timezone

from oirs.models import HistorialEstado
from .models import Usuario

MAX_INTENTOS_FALLIDOS = 5
MINUTOS_BLOQUEO = 15


def login_seguro(request):
    if request.user.is_authenticated:
        return _redirigir_segun_rol(request.user)

    error = None
    username_val = ""

    if request.method == "POST":
        username_val = request.POST.get("username", "").strip()
        password = request.POST.get("password", "")
        usuario_obj = Usuario.objects.filter(username=username_val).first()

        if usuario_obj and usuario_obj.esta_bloqueado:
            minutos_rest = max(1, int((usuario_obj.bloqueado_hasta - timezone.now()).total_seconds() // 60) + 1)
            error = f"Cuenta bloqueada preventivamente por exceso de intentos fallidos. Reintente en {minutos_rest} min."
        else:
            user = authenticate(request, username=username_val, password=password)
            if user is not None:
                if user.intentos_fallidos or user.bloqueado_hasta:
                    user.intentos_fallidos = 0
                    user.bloqueado_hasta = None
                    user.save(update_fields=["intentos_fallidos", "bloqueado_hasta"])
                login(request, user)
                next_url = request.POST.get("next") or request.GET.get("next")
                if next_url and next_url.startswith("/"):
                    return redirect(next_url)
                return _redirigir_segun_rol(user)
            else:
                if usuario_obj:
                    usuario_obj.intentos_fallidos += 1
                    if usuario_obj.intentos_fallidos >= MAX_INTENTOS_FALLIDOS:
                        usuario_obj.bloqueado_hasta = timezone.now() + timedelta(minutes=MINUTOS_BLOQUEO)
                        usuario_obj.save(update_fields=["intentos_fallidos", "bloqueado_hasta"])
                        error = f"Cuenta bloqueada por {MINUTOS_BLOQUEO} minutos tras {MAX_INTENTOS_FALLIDOS} intentos fallidos."
                    else:
                        restantes = MAX_INTENTOS_FALLIDOS - usuario_obj.intentos_fallidos
                        usuario_obj.save(update_fields=["intentos_fallidos"])
                        error = f"Credenciales inválidas. Intentos restantes antes de bloqueo: {restantes}."
                else:
                    error = "Credenciales inválidas. Verifique usuario y contraseña."

    return render(
        request,
        "cuentas/login.html",
        {"error": error, "username_val": username_val, "next": request.GET.get("next", "")},
    )


def _redirigir_segun_rol(user):
    if user.puede_gestionar_oirs:
        return redirect("oirs:panel")
    if user.puede_publicar_avisos:
        return redirect("portal:gestion_avisos")
    if user.puede_ver_auditoria:
        return redirect("cuentas:auditoria")
    return redirect("portal:home")


@login_required
def auditoria_ti(request):
    if not request.user.puede_ver_auditoria:
        return render(
            request,
            "403.html",
            {"mensaje": "Acceso exclusivo para Administrador TI o Encargado OIRS DSM."},
            status=403,
        )

    if request.method == "POST":
        desbloquear_id = request.POST.get("desbloquear_id")
        if desbloquear_id:
            target = Usuario.objects.filter(pk=desbloquear_id).first()
            if target:
                target.intentos_fallidos = 0
                target.bloqueado_hasta = None
                target.save(update_fields=["intentos_fallidos", "bloqueado_hasta"])
                messages.success(request, f"Cuenta '{target.username}' desbloqueada correctamente.")
            return redirect("cuentas:auditoria")

    trazas = HistorialEstado.objects.select_related("solicitud", "usuario", "solicitud__establecimiento").all()[:100]
    usuarios = Usuario.objects.select_related("establecimiento").all().order_by("username")
    return render(request, "cuentas/auditoria.html", {"trazas": trazas, "usuarios": usuarios})