from django.conf import settings
from django.db import models
from django.utils import timezone


class AvisoSalud(models.Model):
    CATEGORIAS = [
        ("CAMPANA", "Campañas"),
        ("COMUNIDAD", "Comunidad"),
        ("INTERCULTURALIDAD", "Interculturalidad"),
        ("CONCURSOS", "Concursos Públicos"),
        ("HORARIOS", "Horarios y Turnos"),
        ("AVISO", "Aviso Comunal"),
        ("PROGRAMA", "Programas APS"),
    ]

    id_aviso = models.AutoField(primary_key=True)
    titulo = models.CharField(max_length=255)
    categoria = models.CharField(max_length=20, choices=CATEGORIAS, default="COMUNIDAD")
    resumen = models.CharField(max_length=400)
    contenido = models.TextField()
    imagen_local = models.CharField(max_length=255, blank=True, default="")
    url_original = models.URLField(max_length=350, blank=True, default="")
    destacado = models.BooleanField(default=False)
    activo = models.BooleanField(default=True)
    publicado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.RESTRICT, db_column="id_usuario"
    )
    fecha_publicacion = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "aviso_salud"
        ordering = ["-fecha_publicacion"]

    def __str__(self):
        return self.titulo