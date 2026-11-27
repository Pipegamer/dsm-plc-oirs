from django.core.management.base import BaseCommand
from cuentas.models import Usuario
from oirs.models import Establecimiento, CategoriaCausal
from satisfaccion.mongo_service import inicializar_coleccion_mongodb


class Command(BaseCommand):
    help = "Inicializa datos base del DSM Padre Las Casas en PostgreSQL y MongoDB."

    def handle(self, *args, **options):
        centros = [
            ("CESFAM Padre Las Casas", "DEIS-101", "Barros Arana 1230", "CESFAM"),
            ("CESFAM Las Colinas", "DEIS-102", "Av. Las Colinas 450", "CESFAM"),
            ("CESFAM Pulmahue", "DEIS-103", "Pulmahue 890", "CESFAM"),
            ("CESFAM Conunhuenu", "DEIS-104", "Calle Sur 320", "CESFAM"),
            ("SAR Padre Las Casas", "DEIS-105", "Av. La Paz 100", "SAR"),
            ("CCR Padre Las Casas", "DEIS-106", "Maquehue 55", "CCR"),
        ]
        objs_centros = {}
        for nombre, deis, direccion, tipo in centros:
            obj, _ = Establecimiento.objects.update_or_create(
                codigo_deis=deis,
                defaults={"nombre": nombre, "direccion": direccion, "tipo": tipo, "activo": True},
            )
            objs_centros[deis] = obj

        causales = [
            ("Trato al Usuario", "Reclamos referidos a amabilidad, respeto o conducta del personal."),
            ("Tiempos de Espera", "Demoras en atencion medica, SOME o entrega de farmacos."),
            ("Atencion Clinica", "Disconformidad con procedimientos medicos o diagnosticos."),
            ("Infraestructura e Higiene", "Problemas de aseo, calefaccion o estado de boxes y salas."),
            ("Otro", "Situaciones no tipificadas en las categorias anteriores."),
        ]
        for nombre, desc in causales:
            CategoriaCausal.objects.get_or_create(nombre_causal=nombre, defaults={"descripcion": desc})

        usuarios_demo = [
            ("admin.dsm", "DemoDSM2026!", "ADMIN_DSM", None, True),
            ("oirs.colinas", "DemoColinas2026!", "OIRS_CESFAM", objs_centros["DEIS-102"], False),
            ("oirs.pulmahue", "DemoPulmahue2026!", "OIRS_CESFAM", objs_centros["DEIS-103"], False),
        ]
        for username, pwd, rol, centro, is_staff in usuarios_demo:
            user, created = Usuario.objects.get_or_create(
                username=username,
                defaults={"rol": rol, "establecimiento": centro, "is_staff": is_staff, "is_superuser": is_staff},
            )
            if created:
                user.set_password(pwd)
                user.save()

        inicializar_coleccion_mongodb()
        self.stdout.write(self.style.SUCCESS("Seed DSM completado: PostgreSQL y MongoDB listos."))