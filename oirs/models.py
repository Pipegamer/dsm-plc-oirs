from django.conf import settings
from django.db import models
from django.db.models import Q


class Establecimiento(models.Model):
    TIPOS = [
        ("CESFAM", "CESFAM"),
        ("SAR", "SAR"),
        ("CECOSF", "CECOSF"),
        ("CCR", "CCR"),
        ("DIRECCION_DSM", "Direccion DSM"),
    ]

    id_establecimiento = models.AutoField(primary_key=True)
    nombre = models.CharField(max_length=100)
    codigo_deis = models.CharField(max_length=20, unique=True)
    direccion = models.CharField(max_length=200)
    tipo = models.CharField(max_length=50, choices=TIPOS)
    telefono = models.CharField(max_length=40, blank=True, default="")
    horario = models.CharField(max_length=150, blank=True, default="")
    es_urgencia_24h = models.BooleanField(default=False)
    prestaciones = models.TextField(blank=True, default="")
    sectores_cobertura = models.TextField(blank=True, default="")
    color_sector = models.CharField(max_length=60, blank=True, default="")
    url_mapa = models.URLField(max_length=300, blank=True, default="")
    activo = models.BooleanField(default=True)

    class Meta:
        db_table = "establecimiento"
        ordering = ["nombre"]

    def __str__(self):
        return f"{self.nombre} ({self.codigo_deis})"


class CategoriaCausal(models.Model):
    id_categoria = models.AutoField(primary_key=True)
    nombre_causal = models.CharField(max_length=100, unique=True)
    descripcion = models.TextField(blank=True)
    activa = models.BooleanField(default=True)

    class Meta:
        db_table = "categoria_causal"
        ordering = ["nombre_causal"]

    def __str__(self):
        return self.nombre_causal


class Solicitante(models.Model):
    id_solicitante = models.AutoField(primary_key=True)
    rut = models.CharField(max_length=12, unique=True, db_index=True)
    nombres = models.CharField(max_length=100)
    apellidos = models.CharField(max_length=100)
    email = models.EmailField(max_length=150, blank=True, null=True)
    telefono = models.CharField(max_length=20, blank=True, null=True)
    direccion = models.CharField(max_length=255, blank=True, null=True)
    pueblo_originario = models.BooleanField(default=False)
    es_prais = models.BooleanField(default=False)
    fecha_registro = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "solicitante"

    def __str__(self):
        return f"{self.nombres} {self.apellidos} ({self.rut})"


class Afectado(models.Model):
    id_afectado = models.AutoField(primary_key=True)
    rut = models.CharField(max_length=12)
    nombres = models.CharField(max_length=100)
    apellidos = models.CharField(max_length=100)
    prevision = models.CharField(max_length=50, blank=True, null=True)
    relacion_solicitante = models.CharField(max_length=50)

    class Meta:
        db_table = "afectado"

    def __str__(self):
        return f"{self.nombres} {self.apellidos} ({self.relacion_solicitante})"


class SolicitudOIRS(models.Model):
    TIPOS = [
        ("RECLAMO", "Reclamo"),
        ("SUGERENCIA", "Sugerencia"),
        ("CONSULTA", "Consulta"),
        ("FELICITACION", "Felicitacion"),
        ("SOLICITUD", "Solicitud"),
    ]
    CANALES = [
        ("WEB", "Web"),
        ("PRESENCIAL_PAPEL", "Presencial / Papel"),
        ("TOTEM", "Totem"),
    ]
    ESTADOS = [
        ("INGRESADO", "Ingresado"),
        ("EN_PROCESO", "En Proceso"),
        ("RESPONDIDO", "Respondido"),
        ("CERRADO", "Cerrado"),
    ]

    id_solicitud = models.AutoField(primary_key=True)
    folio = models.CharField(max_length=30, unique=True, db_index=True)
    tipo_solicitud = models.CharField(max_length=20, choices=TIPOS)
    descripcion_hechos = models.TextField()
    peticion_concreta = models.TextField(blank=True)
    canal_ingreso = models.CharField(max_length=20, choices=CANALES, default="WEB")
    fecha_ingreso = models.DateTimeField(auto_now_add=True)
    fecha_vencimiento_legal = models.DateField()
    estado_actual = models.CharField(max_length=20, choices=ESTADOS, default="INGRESADO")
    autoriza_notificacion_email = models.BooleanField(default=True)

    solicitante = models.ForeignKey(
        Solicitante, on_delete=models.RESTRICT, db_column="id_solicitante", related_name="solicitudes"
    )
    afectado = models.ForeignKey(
        Afectado, on_delete=models.SET_NULL, null=True, blank=True, db_column="id_afectado"
    )
    establecimiento = models.ForeignKey(
        Establecimiento, on_delete=models.RESTRICT, db_column="id_establecimiento", related_name="solicitudes"
    )
    categoria = models.ForeignKey(
        CategoriaCausal, on_delete=models.RESTRICT, db_column="id_categoria", related_name="solicitudes"
    )

    class Meta:
        db_table = "solicitud_oirs"
        ordering = ["-fecha_ingreso"]
        indexes = [
            models.Index(fields=["estado_actual", "fecha_vencimiento_legal"], name="idx_solicitud_semaforo"),
            models.Index(fields=["establecimiento"], name="idx_solicitud_centro"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(tipo_solicitud__in=["RECLAMO", "SUGERENCIA", "CONSULTA", "FELICITACION", "SOLICITUD"]),
                name="chk_tipo_solicitud",
            ),
            models.CheckConstraint(
                condition=Q(estado_actual__in=["INGRESADO", "EN_PROCESO", "RESPONDIDO", "CERRADO"]),
                name="chk_estado_actual",
            ),
        ]

    def __str__(self):
        return f"{self.folio} - {self.estado_actual}"


class HistorialEstado(models.Model):
    id_traza = models.AutoField(primary_key=True)
    solicitud = models.ForeignKey(
        SolicitudOIRS, on_delete=models.CASCADE, db_column="id_solicitud", related_name="historial"
    )
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.RESTRICT, db_column="id_usuario", null=True, blank=True
    )
    estado_anterior = models.CharField(max_length=20)
    estado_nuevo = models.CharField(max_length=20)
    observaciones = models.TextField(blank=True)
    ip_origen = models.GenericIPAddressField(null=True, blank=True)
    fecha_cambio = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "historial_estado"
        ordering = ["-fecha_cambio"]


class RespuestaOficial(models.Model):
    id_respuesta = models.AutoField(primary_key=True)
    solicitud = models.OneToOneField(
        SolicitudOIRS, on_delete=models.CASCADE, db_column="id_solicitud", related_name="respuesta_oficial"
    )
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.RESTRICT,
        db_column="id_usuario",
        related_name="respuestas_redactadas",
    )
    texto_respuesta = models.TextField()
    ruta_pdf = models.CharField(max_length=255, blank=True)
    fecha_envio = models.DateTimeField(auto_now_add=True)
    enviado_email = models.BooleanField(default=True)
    aprobada = models.BooleanField(default=False)
    aprobada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        db_column="id_usuario_aprobador",
        related_name="respuestas_aprobadas",
    )
    fecha_aprobacion = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "respuesta_oficial"