from django.contrib.auth.models import AbstractUser
from django.db import models


class Usuario(AbstractUser):
    ROLES = [
        ("ADMIN_DSM", "Encargado OIRS DSM (Comunal)"),
        ("ADMIN_TI", "Administrador TI"),
        ("OIRS_CESFAM", "Encargado OIRS Establecimiento"),
        ("DIRECTOR", "Director de Establecimiento"),
        ("COMUNICACIONES", "Comunicaciones"),
    ]

    rol = models.CharField(max_length=30, choices=ROLES, default="OIRS_CESFAM")
    establecimiento = models.ForeignKey(
        "oirs.Establecimiento",
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        db_column="id_establecimiento",
    )

    class Meta:
        db_table = "usuario"

    @property
    def tiene_alcance_comunal(self) -> bool:
        return self.rol in ("ADMIN_DSM", "ADMIN_TI") or self.is_superuser