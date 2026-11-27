from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone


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
    intentos_fallidos = models.PositiveSmallIntegerField(default=0)
    bloqueado_hasta = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "usuario"

    @property
    def esta_bloqueado(self) -> bool:
        return bool(self.bloqueado_hasta and self.bloqueado_hasta > timezone.now())

    @property
    def tiene_alcance_comunal(self) -> bool:
        return self.rol in ("ADMIN_DSM", "ADMIN_TI") or self.is_superuser

    @property
    def puede_gestionar_oirs(self) -> bool:
        return self.rol in ("ADMIN_DSM", "OIRS_CESFAM", "DIRECTOR") or self.is_superuser

    @property
    def puede_aprobar_resolucion(self) -> bool:
        return self.rol in ("ADMIN_DSM", "DIRECTOR") or self.is_superuser

    @property
    def puede_publicar_avisos(self) -> bool:
        return self.rol in ("COMUNICACIONES", "ADMIN_DSM") or self.is_superuser

    @property
    def puede_ver_auditoria(self) -> bool:
        return self.rol in ("ADMIN_TI", "ADMIN_DSM") or self.is_superuser