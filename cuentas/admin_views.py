from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render

from oirs.models import CategoriaCausal, Establecimiento
from .models import Usuario

ROLES_CON_CENTRO = {"OIRS_CESFAM", "DIRECTOR"}


def _solo_admin_ti(request):
    if not request.user.puede_ver_auditoria:
        return render(
            request,
            "403.html",
            {"mensaje": "Acceso restringido (RBAC): solo el perfil Administrador TI puede gestionar usuarios, roles y catálogos maestros."},
            status=403,
        )
    return None


@login_required
def gestion_usuarios(request):
    denegado = _solo_admin_ti(request)
    if denegado:
        return denegado

    roles_validos = {r[0] for r in Usuario.ROLES}

    if request.method == "POST":
        accion = request.POST.get("accion")

        if accion == "crear":
            username = request.POST.get("username", "").strip().lower()
            email = request.POST.get("email", "").strip()
            first_name = request.POST.get("first_name", "").strip()
            last_name = request.POST.get("last_name", "").strip()
            rol = request.POST.get("rol", "").strip()
            est_id = request.POST.get("establecimiento", "").strip()
            password = request.POST.get("password", "")

            if not username or " " in username:
                messages.error(request, "El nombre de usuario es obligatorio y no puede contener espacios.")
            elif Usuario.objects.filter(username__iexact=username).exists():
                messages.error(request, f"El usuario '{username}' ya existe en el sistema.")
            elif rol not in roles_validos:
                messages.error(request, "Rol RBAC no válido.")
            elif len(password) < 12:
                messages.error(request, "La contraseña debe tener al menos 12 caracteres (Política de Autenticación 7.2).")
            elif rol in ROLES_CON_CENTRO and not est_id:
                messages.error(request, "Los roles OIRS CESFAM y Dirección de Centro deben tener un establecimiento asignado (RLS).")
            else:
                centro = None
                if rol in ROLES_CON_CENTRO and est_id:
                    centro = Establecimiento.objects.filter(pk=est_id, activo=True).first()
                    if not centro:
                        messages.error(request, "El establecimiento seleccionado no es válido.")
                        return redirect("cuentas:gestion_usuarios")

                Usuario.objects.create_user(
                    username=username,
                    email=email,
                    password=password,
                    first_name=first_name,
                    last_name=last_name,
                    rol=rol,
                    establecimiento=centro,
                    is_staff=(rol == "ADMIN_TI"),
                )
                messages.success(request, f"Usuario '{username}' creado con rol {rol} y contraseña cifrada con Argon2id.")
                return redirect("cuentas:gestion_usuarios")

        elif accion == "editar":
            u = get_object_or_404(Usuario, pk=request.POST.get("usuario_id"))
            nuevo_rol = request.POST.get("rol", "").strip()
            est_id = request.POST.get("establecimiento", "").strip()

            if u.pk == request.user.pk and nuevo_rol != "ADMIN_TI":
                messages.error(request, "No puedes retirar tu propio rol de Administrador TI mientras tienes la sesión activa.")
            elif nuevo_rol not in roles_validos:
                messages.error(request, "Rol seleccionado no válido.")
            elif nuevo_rol in ROLES_CON_CENTRO and not est_id:
                messages.error(request, "Debes asignar un establecimiento para los roles OIRS CESFAM y Dirección.")
            else:
                u.rol = nuevo_rol
                u.establecimiento = (
                    Establecimiento.objects.filter(pk=est_id, activo=True).first()
                    if nuevo_rol in ROLES_CON_CENTRO
                    else None
                )
                u.is_staff = (nuevo_rol == "ADMIN_TI") or u.is_superuser
                u.save(update_fields=["rol", "establecimiento", "is_staff"])
                messages.success(request, f"Permisos RBAC de '{u.username}' actualizados correctamente.")
                return redirect("cuentas:gestion_usuarios")

        elif accion == "toggle_activo":
            u = get_object_or_404(Usuario, pk=request.POST.get("usuario_id"))
            if u.pk == request.user.pk:
                messages.error(request, "No puedes desactivar tu propia cuenta activa.")
            else:
                u.is_active = not u.is_active
                u.save(update_fields=["is_active"])
                estado = "activada" if u.is_active else "desactivada (baja lógica)"
                messages.info(request, f"Cuenta '{u.username}' {estado}.")
                return redirect("cuentas:gestion_usuarios")

        elif accion == "desbloquear":
            u = get_object_or_404(Usuario, pk=request.POST.get("usuario_id"))
            u.intentos_fallidos = 0
            u.bloqueado_hasta = None
            u.save(update_fields=["intentos_fallidos", "bloqueado_hasta"])
            messages.success(request, f"Cuenta '{u.username}' desbloqueada correctamente.")
            return redirect("cuentas:gestion_usuarios")

    usuarios = Usuario.objects.select_related("establecimiento").order_by("rol", "username")
    establecimientos = Establecimiento.objects.filter(activo=True).order_by("nombre")
    return render(
        request,
        "cuentas/usuarios.html",
        {
            "usuarios": usuarios,
            "roles": Usuario.ROLES,
            "establecimientos": establecimientos,
        },
    )


@login_required
def gestion_causales(request):
    denegado = _solo_admin_ti(request)
    if denegado:
        return denegado

    if request.method == "POST":
        accion = request.POST.get("accion")
        if accion == "crear":
            nombre = request.POST.get("nombre_causal", "").strip()
            descripcion = request.POST.get("descripcion", "").strip()
            if len(nombre) < 3:
                messages.error(request, "El nombre de la causal debe tener al menos 3 caracteres.")
            elif CategoriaCausal.objects.filter(nombre_causal__iexact=nombre).exists():
                messages.error(request, f"La categoría '{nombre}' ya existe.")
            else:
                CategoriaCausal.objects.create(nombre_causal=nombre, descripcion=descripcion, activa=True)
                messages.success(request, f"Categoría causal '{nombre}' agregada al catálogo OIRS.")
                return redirect("cuentas:gestion_causales")

        elif accion == "toggle":
            cat = get_object_or_404(CategoriaCausal, pk=request.POST.get("categoria_id"))
            cat.activa = not cat.activa
            cat.save(update_fields=["activa"])
            messages.info(request, f"Categoría '{cat.nombre_causal}' actualizada.")
            return redirect("cuentas:gestion_causales")

    causales = CategoriaCausal.objects.all().order_by("nombre_causal")
    return render(request, "cuentas/causales.html", {"causales": causales})