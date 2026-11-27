from datetime import timedelta
from django.core.management.base import BaseCommand
from django.utils import timezone

from cuentas.models import Usuario
from oirs.models import CategoriaCausal, Establecimiento, HistorialEstado, RespuestaOficial, Solicitante, SolicitudOIRS
from oirs.services import BusinessDaysCalculator


class Command(BaseCommand):
    help = "Carga 5 expedientes OIRS ficticios (Verde, Amarillo, Rojo, Borrador y Cerrado) para demo y capturas."

    def handle(self, *args, **options):
        calc = BusinessDaysCalculator()
        hoy = timezone.localdate()
        ahora = timezone.now()

        centros = {c.codigo_deis: c for c in Establecimiento.objects.all()}
        causales = {c.nombre_causal: c for c in CategoriaCausal.objects.all()}
        u_colinas = Usuario.objects.filter(username="oirs.colinas").first()
        u_dir_colinas = Usuario.objects.filter(username="director.colinas").first()
        u_dsm = Usuario.objects.filter(username="admin.dsm").first()

        if not centros or not causales or not u_dsm:
            self.stderr.write("Primero ejecuta 'python manage.py seed_dsm'.")
            return

        c_default = next(iter(causales.values()))

        casos = [
            {
                "folio": "OIRS-2026-PLC-0001",
                "tipo": "RECLAMO",
                "deis": "DEIS-102",
                "causal": "Tiempos de Espera",
                "rut": "11111111-1",
                "nombres": "Camila Andrea",
                "apellidos": "Rojas Morales",
                "email": "camila.rojas.demo@correo.cl",
                "hechos": "Espera superior a 90 minutos en ventanilla de SOME para confirmación de control crónico cardiovascular.",
                "peticion": "Informar criterios de priorización y optimizar tiempos de entrega de horas presenciales.",
                "estado": "INGRESADO",
                "dias_restantes_obj": 13,  # VERDE
                "dias_atras_ingreso": 2,
                "modo_respuesta": None,
            },
            {
                "folio": "OIRS-2026-PLC-0002",
                "tipo": "RECLAMO",
                "deis": "DEIS-102",
                "causal": "Fármacos e Insumos",
                "rut": "12345678-5",
                "nombres": "Jorge Luis",
                "apellidos": "Paredes Soto",
                "email": "jorge.paredes.demo@correo.cl",
                "hechos": "Quiebre temporal de stock de medicamento antihipertensivo al acudir al retiro mensual en farmacia.",
                "peticion": "Asegurar reposición oportuna y aviso de fecha de retiro para pacientes crónicos.",
                "estado": "EN_PROCESO",
                "dias_restantes_obj": 5,   # AMARILLO (En Alerta)
                "dias_atras_ingreso": 12,
                "modo_respuesta": "borrador",
            },
            {
                "folio": "OIRS-2026-PLC-0003",
                "tipo": "RECLAMO",
                "deis": "DEIS-103",
                "causal": "Trato al Usuario",
                "rut": "12345675-0",
                "nombres": "Elena Patricia",
                "apellidos": "Huenchulaf Millán",
                "email": "elena.demo@correo.cl",
                "hechos": "Atención poco clara en mesón de orientación al consultar por derivación hacia rehabilitación.",
                "peticion": "Reforzar trato amable y entrega de indicaciones claras para personas mayores.",
                "estado": "EN_PROCESO",
                "dias_restantes_obj": 1,   # ROJO (Crítico)
                "dias_atras_ingreso": 18,
                "modo_respuesta": None,
            },
            {
                "folio": "OIRS-2026-PLC-0004",
                "tipo": "SUGERENCIA",
                "deis": "DEIS-101",
                "causal": "Infraestructura e Higiene",
                "rut": "18345675-K",
                "nombres": "Matías Ignacio",
                "apellidos": "Vera Contreras",
                "email": "matias.vera.demo@correo.cl",
                "hechos": "Se sugiere incorporar señalética más grande y bilingüe en la sala de espera del sector vacunación.",
                "peticion": "Evaluar instalación de señalética accesible para adultos mayores y comunidades rurales.",
                "estado": "CERRADO",
                "dias_restantes_obj": 8,   # Resuelto dentro de plazo
                "dias_atras_ingreso": 6,
                "modo_respuesta": "aprobada",
            },
            {
                "folio": "OIRS-2026-PLC-0005",
                "tipo": "FELICITACION",
                "deis": "DEIS-105",
                "causal": "Atención Clínica",
                "rut": "15000000-9",
                "nombres": "Rosa María",
                "apellidos": "Calfuqueo Díaz",
                "email": "rosa.demo@correo.cl",
                "hechos": "Agradecimiento al equipo de turno nocturno del SAR por la rápida atención pediátrica y trato humano.",
                "peticion": "Dejar constancia de reconocimiento en la hoja de vida del equipo clínico de turno.",
                "estado": "CERRADO",
                "dias_restantes_obj": 10,  # Resuelto dentro de plazo
                "dias_atras_ingreso": 4,
                "modo_respuesta": "aprobada",
            },
        ]

        creados = 0
        for item in casos:
            if SolicitudOIRS.objects.filter(folio=item["folio"]).exists():
                continue

            solicitante, _ = Solicitante.objects.update_or_create(
                rut=item["rut"],
                defaults={
                    "nombres": item["nombres"],
                    "apellidos": item["apellidos"],
                    "email": item["email"],
                    "pueblo_originario": item["rut"] in ("12345675-0", "15000000-9"),
                },
            )
            fecha_venc = calc.calcular_vencimiento_legal(hoy, item["dias_restantes_obj"])
            sol = SolicitudOIRS.objects.create(
                folio=item["folio"],
                tipo_solicitud=item["tipo"],
                descripcion_hechos=item["hechos"],
                peticion_concreta=item["peticion"],
                canal_ingreso="WEB",
                fecha_vencimiento_legal=fecha_venc,
                estado_actual=item["estado"],
                autoriza_notificacion_email=True,
                solicitante=solicitante,
                establecimiento=centros.get(item["deis"], next(iter(centros.values()))),
                categoria=causales.get(item["causal"], c_default),
            )
            fecha_ing = ahora - timedelta(days=item["dias_atras_ingreso"])
            SolicitudOIRS.objects.filter(pk=sol.pk).update(fecha_ingreso=fecha_ing)

            HistorialEstado.objects.create(
                solicitud=sol,
                usuario=None,
                estado_anterior="NUEVO",
                estado_nuevo="INGRESADO",
                observaciones="Ingreso ciudadano registrado vía portal web (caso de demostración).",
                ip_origen="127.0.0.1",
            )

            if item["modo_respuesta"] == "borrador":
                RespuestaOficial.objects.create(
                    solicitud=sol,
                    usuario=u_colinas or u_dsm,
                    texto_respuesta="Se coordinó reposición de stock con bodega central DSM; medicamento disponible para retiro desde el próximo día hábil.",
                    aprobada=False,
                )
                HistorialEstado.objects.create(
                    solicitud=sol,
                    usuario=u_colinas or u_dsm,
                    estado_anterior="INGRESADO",
                    estado_nuevo="EN_PROCESO",
                    observaciones="Propuesta de respuesta (borrador) redactada en espera de validación de Dirección.",
                    ip_origen="127.0.0.1",
                )
            elif item["modo_respuesta"] == "aprobada":
                aprobador = u_dir_colinas if item["deis"] == "DEIS-102" and u_dir_colinas else u_dsm
                RespuestaOficial.objects.create(
                    solicitud=sol,
                    usuario=u_dsm,
                    texto_respuesta="Agradecemos su participación. Su requerimiento fue revisado y resuelto formalmente por la Dirección conforme a la Ley N° 20.584.",
                    aprobada=True,
                    aprobada_por=aprobador,
                    fecha_aprobacion=ahora - timedelta(days=1),
                )
                HistorialEstado.objects.create(
                    solicitud=sol,
                    usuario=aprobador,
                    estado_anterior="INGRESADO",
                    estado_nuevo="CERRADO",
                    observaciones="Resolución oficial aprobada y notificada dentro del plazo legal de 15 días hábiles.",
                    ip_origen="127.0.0.1",
                )
            elif item["estado"] == "EN_PROCESO":
                HistorialEstado.objects.create(
                    solicitud=sol,
                    usuario=u_dsm,
                    estado_anterior="INGRESADO",
                    estado_nuevo="EN_PROCESO",
                    observaciones="Expediente en revisión por jefatura del establecimiento (alerta próxima a vencimiento).",
                    ip_origen="127.0.0.1",
                )
            creados += 1

        self.stdout.write(self.style.SUCCESS(f"Casos OIRS demo listos ({creados} nuevos creados; total actual: {SolicitudOIRS.objects.count()})."))