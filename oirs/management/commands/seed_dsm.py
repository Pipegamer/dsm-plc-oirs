from django.core.management.base import BaseCommand
from cuentas.models import Usuario
from oirs.models import CategoriaCausal, Establecimiento
from portal.models import AvisoSalud
from satisfaccion.mongo_service import inicializar_coleccion_mongodb


class Command(BaseCommand):
    help = "Inicializa datos completos del DSM Padre Las Casas en PostgreSQL y MongoDB."

    def handle(self, *args, **options):
        centros = [
            {
                "nombre": "CESFAM Padre Las Casas",
                "codigo_deis": "DEIS-101",
                "direccion": "Barros Arana 1230, Padre Las Casas",
                "tipo": "CESFAM",
                "telefono": "45 2 590 100",
                "horario": "Lunes a Jueves 08:00–17:00 · Viernes 08:00–16:00",
                "es_urgencia_24h": False,
                "prestaciones": "Medicina General, Control Niño Sano, Salud Cardiovascular, Dental, Matronería, Vacunatorio, Farmacia y Programa Salud Intercultural (PESPI).",
                "sectores_cobertura": "Centro Padre Las Casas, Barros Arana, Villa Alegre, Maquehue Norte, Población Meza, Corvalán, Huichahue bajo",
                "color_sector": "Sector Azul / Verde",
                "url_mapa": "https://www.google.com/maps/search/?api=1&query=CESFAM+Padre+Las+Casas",
            },
            {
                "nombre": "CESFAM Las Colinas",
                "codigo_deis": "DEIS-102",
                "direccion": "Av. Las Colinas 450, Padre Las Casas",
                "tipo": "CESFAM",
                "telefono": "45 2 590 200",
                "horario": "Lunes a Jueves 08:00–17:00 · Viernes 08:00–16:00",
                "es_urgencia_24h": False,
                "prestaciones": "Medicina Familiar, SOME, Farmacia, Kinesiología Respiratoria (IRA/ERA), Salud Mental, Control Crónicos y Vacunatorio.",
                "sectores_cobertura": "Las Colinas, Villa Las Colinas, Lomas de Maquehue, San Ramón, Metrenco, Licanco, Camino a Niágara",
                "color_sector": "Sector Amarillo / Rojo",
                "url_mapa": "https://www.google.com/maps/search/?api=1&query=CESFAM+Las+Colinas+Padre+Las+Casas",
            },
            {
                "nombre": "CESFAM Pulmahue",
                "codigo_deis": "DEIS-103",
                "direccion": "Pulmahue 890, Padre Las Casas",
                "tipo": "CESFAM",
                "telefono": "45 2 590 300",
                "horario": "Lunes a Jueves 08:00–17:00 · Viernes 08:00–16:00",
                "es_urgencia_24h": False,
                "prestaciones": "Atención Médica, Dental, Nutrición, Enfermería, Programa Adulto Mayor (EMPAM), Entrega de Alimentación (PNAC/PACAM) y Farmacia.",
                "sectores_cobertura": "Pulmahue, Villa Pulmahue, Los Caciques, Villa Los Ríos, Tres Cerros, Camino a Huichahue",
                "color_sector": "Sector Verde / Naranja",
                "url_mapa": "https://www.google.com/maps/search/?api=1&query=CESFAM+Pulmahue+Padre+Las+Casas",
            },
            {
                "nombre": "CESFAM Conunhuenu",
                "codigo_deis": "DEIS-104",
                "direccion": "Calle Sur 320, Padre Las Casas",
                "tipo": "CESFAM",
                "telefono": "45 2 590 400",
                "horario": "Lunes a Jueves 08:00–17:00 · Viernes 08:00–16:00",
                "es_urgencia_24h": False,
                "prestaciones": "Medicina General, Salud Familiar, Control Embarazo, Psicología, Trabajo Social, Curaciones, Toma de Muestras y Postas Rurales asociadas.",
                "sectores_cobertura": "Conunhuenu, Cerro Conunhuenu, Maquehue Sur, Roble Huacho, Laurel Huacho, Quepe rural, Chomío",
                "color_sector": "Sector Rojo / Celeste",
                "url_mapa": "https://www.google.com/maps/search/?api=1&query=CESFAM+Conunhuenu+Padre+Las+Casas",
            },
            {
                "nombre": "SAR Padre Las Casas",
                "codigo_deis": "DEIS-105",
                "direccion": "Av. La Paz 100, Padre Las Casas",
                "tipo": "SAR",
                "telefono": "45 2 590 500",
                "horario": "Atención de Urgencia 24/7 (continuado)",
                "es_urgencia_24h": True,
                "prestaciones": "Urgencia APS de Baja y Mediana Complejidad, Rayos X Osteopulmonar, Laboratorio Básico de Urgencia, Observación y Categorización ESI.",
                "sectores_cobertura": "Toda la comuna de Padre Las Casas (Urgencia Comunal)",
                "color_sector": "Urgencia Comunal",
                "url_mapa": "https://www.google.com/maps/search/?api=1&query=SAR+Padre+Las+Casas",
            },
            {
                "nombre": "CCR Padre Las Casas",
                "codigo_deis": "DEIS-106",
                "direccion": "Maquehue 55, Padre Las Casas",
                "tipo": "CCR",
                "telefono": "45 2 590 600",
                "horario": "Lunes a Jueves 08:00–17:00 · Viernes 08:00–16:00",
                "es_urgencia_24h": False,
                "prestaciones": "Rehabilitación Integral Comunitaria, Kinesiología Motora, Terapia Ocupacional, Ayudas Técnicas y Talleres para Personas Mayores.",
                "sectores_cobertura": "Derivación desde los 4 CESFAM de Padre Las Casas",
                "color_sector": "Rehabilitación Comunal",
                "url_mapa": "https://www.google.com/maps/search/?api=1&query=Padre+Las+Casas+Salud+Municipal",
            },
        ]
        objs_centros = {}
        for c in centros:
            deis = c.pop("codigo_deis")
            obj, _ = Establecimiento.objects.update_or_create(
                codigo_deis=deis,
                defaults={**c, "activo": True},
            )
            objs_centros[deis] = obj

        # 6 categorías causales completas (NEC-02 / RF-05 Informe 1)
        causales = [
            ("Trato al Usuario", "Reclamos referidos a amabilidad, respeto o conducta del personal."),
            ("Tiempos de Espera", "Demoras en atención médica, SOME o entrega de horas."),
            ("Atención Clínica", "Disconformidad con procedimientos médicos, diagnósticos o indicaciones."),
            ("Fármacos e Insumos", "Falta de stock, demoras o inconvenientes en entrega de medicamentos e insumos."),
            ("Infraestructura e Higiene", "Problemas de aseo, calefacción o estado de boxes y salas de espera."),
            ("Otro", "Situaciones no tipificadas en las categorías anteriores."),
        ]
        for nombre, desc in causales:
            CategoriaCausal.objects.get_or_create(nombre_causal=nombre, defaults={"descripcion": desc})

        usuarios_demo = [
            ("admin.dsm", "DemoDSM2026!", "ADMIN_DSM", None, True),
            ("oirs.colinas", "DemoColinas2026!", "OIRS_CESFAM", objs_centros["DEIS-102"], False),
            ("director.colinas", "DemoDirCol2026!", "DIRECTOR", objs_centros["DEIS-102"], False),
            ("oirs.pulmahue", "DemoPulmahue2026!", "OIRS_CESFAM", objs_centros["DEIS-103"], False),
            ("comunicaciones.dsm", "DemoCom2026!", "COMUNICACIONES", None, False),
            ("admin.ti", "DemoTI2026!", "ADMIN_TI", None, True),
        ]
        objs_users = {}
        for username, pwd, rol, centro, is_staff in usuarios_demo:
            user, created = Usuario.objects.get_or_create(
                username=username,
                defaults={"rol": rol, "establecimiento": centro, "is_staff": is_staff, "is_superuser": username == "admin.ti"},
            )
            if created:
                user.set_password(pwd)
                user.save()
            objs_users[username] = user

        # Noticias base inspiradas en el portal institucional salud.padrelascasas.cl
        noticias_base = [
            (
                "Inauguran moderno equipamiento clínico para fortalecer la red de atención primaria",
                "COMUNIDAD",
                "El Departamento de Salud Municipal incorporó nuevo equipamiento diagnóstico y de rehabilitación para beneficio directo de las familias de Padre Las Casas.",
                "Con el objetivo de mejorar la resolutividad en la atención primaria comunal, el DSM Padre Las Casas concretó la incorporación de equipamiento clínico moderno distribuido entre los CESFAM y el SAR comunal, reduciendo derivaciones innecesarias y agilizando exámenes preventivos.",
                True,
            ),
            (
                "Entrega de invernadero comunitario y fortalecimiento del programa de salud intercultural",
                "INTERCULTURALIDAD",
                "Iniciativa conjunta con comunidades y usuarios promueve el cultivo de lawen (hierbas medicinales) y la alimentación saludable con pertinencia mapuche.",
                "En el marco del Programa Especial de Salud y Pueblos Indígenas (PESPI), equipos de salud y organizaciones comunitarias celebraron la entrega de un invernadero destinado al cultivo de plantas medicinales tradicionales y talleres participativos abiertos a la comunidad.",
                True,
            ),
            (
                "Campaña Comunal de Vacunación Preventiva en los 4 CESFAM",
                "CAMPANA",
                "Vacunación gratuita para personas mayores, embarazadas, niños y pacientes crónicos en los vacunatorios de la red municipal.",
                "El Departamento de Salud Municipal invita a todos los grupos prioritarios a acercarse con su cédula de identidad a los vacunatorios de CESFAM Padre Las Casas, Las Colinas, Pulmahue y Conunhuenu, además de los operativos móviles en sectores rurales.",
                True,
            ),
            (
                "Horario Continuado de Urgencia en SAR Padre Las Casas",
                "HORARIOS",
                "Servicio de Alta Resolutividad operativo 24/7 para urgencias respiratorias, traumatológicas y categorización prioritaria.",
                "Recordamos a la comunidad que ante urgencias médicas de baja y mediana complejidad pueden acudir al SAR Padre Las Casas ubicado en Av. La Paz 100. Para consultas telefónicas de orientación sanitaria está disponible Salud Responde al 600 360 7777.",
                False,
            ),
            (
                "Operativos de rondas médicas rurales en comunidades de Maquehue y Licanco",
                "COMUNIDAD",
                "Equipos multidisciplinarios acercan controles crónicos, entrega de medicamentos y atención dental a sectores rurales de la comuna.",
                "Los equipos rurales dependientes del DSM Padre Las Casas mantienen el calendario mensual de rondas médicas en postas y sedes comunitarias, asegurando continuidad de cuidados para adultos mayores y familias con dificultad de traslado.",
                False,
            ),
            (
                "Convocatorias y Concursos Públicos del Departamento de Salud Municipal",
                "CONCURSOS",
                "Revisa las bases vigentes y postulaciones para cargos técnicos, administrativos y profesionales de la red APS comunal.",
                "El DSM Padre Las Casas informa a la comunidad profesional sobre los procesos de selección vigentes conforme al Estatuto de Atención Primaria de Salud Municipal (Ley N° 19.378). Las bases oficiales se publican a través de la Dirección de Salud y Transparencia Activa.",
                False,
            ),
        ]
        for titulo, cat, resumen, contenido, dest in noticias_base:
            AvisoSalud.objects.update_or_create(
                titulo=titulo,
                defaults={
                    "categoria": cat,
                    "resumen": resumen,
                    "contenido": contenido,
                    "destacado": dest,
                    "activo": True,
                    "publicado_por": objs_users["comunicaciones.dsm"],
                },
            )

        inicializar_coleccion_mongodb()
        self.stdout.write(
            self.style.SUCCESS(
                "Seed DSM completo: 6 centros con horarios/sectores, 6 causales, 6 usuarios (5 roles), 6 noticias base y MongoDB listos."
            )
        )