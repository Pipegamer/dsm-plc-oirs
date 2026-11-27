from django.core.exceptions import PermissionDenied


def verificar_acceso_expediente(usuario, solicitud) -> None:
    if not usuario.is_authenticated:
        raise PermissionDenied("Autenticacion requerida.")
    if usuario.tiene_alcance_comunal:
        return
    if usuario.establecimiento_id != solicitud.establecimiento_id:
        raise PermissionDenied(
            "Acceso denegado: este expediente pertenece a otro establecimiento de la red."
        )