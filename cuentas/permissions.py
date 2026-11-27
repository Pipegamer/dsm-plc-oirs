from django.core.exceptions import PermissionDenied


def verificar_acceso_oirs(usuario) -> None:
    if not usuario.is_authenticated:
        raise PermissionDenied("Autenticación requerida.")
    if not usuario.puede_gestionar_oirs:
        raise PermissionDenied(
            f"Acceso denegado: el rol '{usuario.get_rol_display()}' no tiene permisos para gestionar expedientes OIRS."
        )


def verificar_acceso_expediente(usuario, solicitud) -> None:
    """Control RBAC + Row-Level Security (RLS) contra vulnerabilidades IDOR."""
    verificar_acceso_oirs(usuario)
    if usuario.tiene_alcance_comunal:
        return
    if usuario.establecimiento_id != solicitud.establecimiento_id:
        raise PermissionDenied(
            "Acceso denegado (RLS/IDOR): este expediente pertenece a otro establecimiento de la red."
        )