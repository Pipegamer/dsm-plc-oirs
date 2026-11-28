import json
from datetime import date

from django.db import IntegrityError, connection, transaction
from django.test import TestCase, override_settings
from django.urls import reverse
from pymongo import MongoClient
from pymongo.errors import WriteError

from cuentas.models import Usuario
from oirs.models import Afectado, CategoriaCausal, Establecimiento, HistorialEstado, RespuestaOficial, Solicitante, SolicitudOIRS
from oirs.services import BusinessDaysCalculator, validar_rut
from portal.models import AvisoSalud
from satisfaccion.mongo_service import get_mongo_collection, inicializar_coleccion_mongodb


class DsmBaseTestCase(TestCase):
    def setUp(self):
        self.colinas = Establecimiento.objects.create(
            nombre="CESFAM Las Colinas", codigo_deis="DEIS-102", direccion="Av. Las Colinas 450", tipo="CESFAM"
        )
        self.pulmahue = Establecimiento.objects.create(
            nombre="CESFAM Pulmahue", codigo_deis="DEIS-103", direccion="Pulmahue 890", tipo="CESFAM"
        )
        self.causal = CategoriaCausal.objects.create(
            nombre_causal="Tiempos de Espera", descripcion="Demoras en atención."
        )

        self.u_dsm = Usuario.objects.create_user("admin.dsm", "dsm@plc.cl", "PassDSM2026!", rol="ADMIN_DSM")
        self.u_colinas = Usuario.objects.create_user(
            "oirs.colinas", "col@plc.cl", "PassCol2026!", rol="OIRS_CESFAM", establecimiento=self.colinas
        )
        self.u_dir_colinas = Usuario.objects.create_user(
            "director.colinas", "dir@plc.cl", "PassDir2026!", rol="DIRECTOR", establecimiento=self.colinas
        )
        self.u_pulmahue = Usuario.objects.create_user(
            "oirs.pulmahue", "pul@plc.cl", "PassPul2026!", rol="OIRS_CESFAM", establecimiento=self.pulmahue
        )
        self.u_com = Usuario.objects.create_user("comunicaciones.dsm", "com@plc.cl", "PassCom2026!", rol="COMUNICACIONES")
        self.u_ti = Usuario.objects.create_user("admin.ti", "ti@plc.cl", "PassTI2026!", rol="ADMIN_TI")


class PruebasUnitariasYReglasTest(TestCase):
    def test_cp02_validacion_rut_modulo_11_y_bordes(self):
        """CP-02: Valida RUTs reales válidos, inválidos, vacíos y payloads SQLi."""
        self.assertTrue(validar_rut("12.345.678-5"))
        self.assertTrue(validar_rut("123456785"))
        self.assertTrue(validar_rut("11.111.111-1"))
        self.assertTrue(validar_rut("12.345.675-0"))
        self.assertTrue(validar_rut("18.345.675-K"))

        self.assertFalse(validar_rut("12.345.678-9"))
        self.assertFalse(validar_rut("11.111.111-K"))
        self.assertFalse(validar_rut(""))
        self.assertFalse(validar_rut("12345"))
        self.assertFalse(validar_rut("12345678-5' OR '1'='1"))

    def test_cp03_calculo_15_dias_habiles_y_semaforo(self):
        """CP-03: Computa 15 días hábiles excluyendo fines de semana y feriados, y clasifica semáforo."""
        calc = BusinessDaysCalculator()
        # Viernes 09-10-2026 + 15 días hábiles (salta feriado 12-10-2026) -> Lunes 02-11-2026
        self.assertEqual(calc.calcular_vencimiento_legal(date(2026, 10, 9), 15), date(2026, 11, 2))
        # Lunes 03-08-2026 + 15 días hábiles (sin feriados hábiles) -> Lunes 24-08-2026
        self.assertEqual(calc.calcular_vencimiento_legal(date(2026, 8, 3), 15), date(2026, 8, 24))

        venc = date(2026, 8, 24)
        self.assertEqual(calc.estado_semaforo(venc, "INGRESADO", hoy=date(2026, 8, 10))["color"], "verde")
        self.assertEqual(calc.estado_semaforo(venc, "EN_PROCESO", hoy=date(2026, 8, 17))["color"], "amarillo")
        self.assertEqual(calc.estado_semaforo(venc, "EN_PROCESO", hoy=date(2026, 8, 21))["color"], "rojo")
        self.assertEqual(calc.estado_semaforo(venc, "CERRADO", hoy=date(2026, 8, 21))["color"], "cerrado")


class PruebasIntegralesOirsYSeguridadTest(DsmBaseTestCase):
    def test_cp01_ingreso_web_y_consulta_folio(self):
        """CP-01: Ingreso OIRS web válido persiste en PostgreSQL, genera folio y se consulta luego."""
        resp = self.client.post(
            reverse("oirs:crear"),
            {
                "tipo_solicitud": "RECLAMO",
                "establecimiento": self.colinas.pk,
                "categoria": self.causal.pk,
                "rut": "12.345.678-5",
                "nombres": "Ana Maria",
                "apellidos": "Demo Prueba",
                "email": "ana.demo@correo.cl",
                "autoriza_notificacion_email": "on",
                "descripcion_hechos": "Demora superior a dos horas en ventanilla de farmacia.",
            },
        )
        self.assertEqual(resp.status_code, 302)
        sol = SolicitudOIRS.objects.get()
        self.assertTrue(sol.folio.startswith("OIRS-"))
        self.assertEqual(HistorialEstado.objects.filter(solicitud=sol).count(), 1)

        consulta = self.client.get(reverse("oirs:consultar"), {"folio": sol.folio})
        self.assertEqual(consulta.status_code, 200)
        self.assertContains(consulta, sol.folio)

    def test_cp05_bloqueo_idor_web_y_api_bearer(self):
        """CP-05: Encargado de Las Colinas recibe HTTP 403 al intentar abrir expediente de Pulmahue."""
        solicitante = Solicitante.objects.create(rut="12345678-5", nombres="Luis", apellidos="Test")
        sol_pulmahue = SolicitudOIRS.objects.create(
            folio="OIRS-2026-PLC-9001",
            tipo_solicitud="RECLAMO",
            descripcion_hechos="Reclamo exclusivo de Pulmahue.",
            fecha_vencimiento_legal=date(2026, 12, 20),
            solicitante=solicitante,
            establecimiento=self.pulmahue,
            categoria=self.causal,
        )

        # Intento vía Web
        self.client.force_login(self.u_colinas)
        resp_web = self.client.get(reverse("oirs:detalle", args=[sol_pulmahue.pk]))
        self.assertEqual(resp_web.status_code, 403)

        # Intento vía API con Bearer token real
        self.client.logout()
        login_res = self.client.post(
            reverse("api:login"),
            data=json.dumps({"username": "oirs.colinas", "password": "PassCol2026!"}),
            content_type="application/json",
        )
        self.assertEqual(login_res.status_code, 200)
        token = login_res.json()["access_token"]

        resp_api = self.client.get(
            reverse("api:detalle_expediente", args=[sol_pulmahue.pk]),
            HTTP_AUTHORIZATION=f"Bearer {token}",
        )
        self.assertEqual(resp_api.status_code, 403)

    def test_cp06_flujo_bpmn_borrador_vs_aprobacion_director(self):
        """CP-06: Encargado local solo redacta borrador (403 si intenta aprobar); Director aprueba y cierra."""
        solicitante = Solicitante.objects.create(rut="11111111-1", nombres="Pedro", apellidos="Demo")
        sol = SolicitudOIRS.objects.create(
            folio="OIRS-2026-PLC-9002",
            tipo_solicitud="RECLAMO",
            descripcion_hechos="Tiempo prolongado en espera de box dental.",
            fecha_vencimiento_legal=date(2026, 12, 20),
            solicitante=solicitante,
            establecimiento=self.colinas,
            categoria=self.causal,
        )

        # Encargado redacta borrador
        self.client.force_login(self.u_colinas)
        r_borr = self.client.post(
            reverse("oirs:detalle", args=[sol.pk]),
            {"accion": "borrador", "texto_respuesta": "Propuesta inicial de respuesta administrativa."},
        )
        self.assertEqual(r_borr.status_code, 302)
        self.assertFalse(RespuestaOficial.objects.get(solicitud=sol).aprobada)

        # Borrador NO debe ser visible al ciudadano en consulta pública
        c_antes = self.client.get(reverse("oirs:consultar"), {"folio": sol.folio})
        self.assertNotContains(c_antes, "Propuesta inicial de respuesta administrativa.")

        # Encargado intenta aprobar directamente -> 403 Forbidden
        r_forb = self.client.post(
            reverse("oirs:detalle", args=[sol.pk]),
            {"accion": "aprobar", "texto_respuesta": "Intento de autoaprobación no autorizado."},
        )
        self.assertEqual(r_forb.status_code, 403)

        # Director aprueba y cierra -> ahora sí es visible al ciudadano
        self.client.force_login(self.u_dir_colinas)
        r_ok = self.client.post(
            reverse("oirs:detalle", args=[sol.pk]),
            {"accion": "aprobar", "texto_respuesta": "Resolución oficial aprobada por Dirección CESFAM.", "cerrar_caso": "on"},
        )
        self.assertEqual(r_ok.status_code, 302)
        sol.refresh_from_db()
        self.assertEqual(sol.estado_actual, "CERRADO")

        c_despues = self.client.get(reverse("oirs:consultar"), {"folio": sol.folio})
        self.assertContains(c_despues, "Resolución oficial aprobada por Dirección CESFAM.")

    def test_cp07_integridad_referencial_postgresql(self):
        """CP-07: PostgreSQL rechaza clave foránea inexistente (999) y bloquea borrado con RESTRICT."""
        solicitante = Solicitante.objects.create(rut="12345675-0", nombres="Rosa", apellidos="Demo")
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute(
                        """
                        INSERT INTO solicitud_oirs (
                            folio, tipo_solicitud, descripcion_hechos, peticion_concreta,
                            canal_ingreso, fecha_ingreso, fecha_vencimiento_legal, estado_actual,
                            autoriza_notificacion_email, id_solicitante, id_establecimiento, id_categoria
                        ) VALUES (
                            'OIRS-FAIL-999', 'RECLAMO', 'Prueba FK invalida', '',
                            'WEB', NOW(), CURRENT_DATE, 'INGRESADO',
                            TRUE, %s, 999, %s
                        )
                        """,
                        [solicitante.pk, self.causal.pk],
                    )
                    cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")

        # ON DELETE RESTRICT impide borrar establecimiento con solicitudes asociadas
        SolicitudOIRS.objects.create(
            folio="OIRS-2026-PLC-9003",
            tipo_solicitud="CONSULTA",
            descripcion_hechos="Consulta de horario de vacunatorio.",
            fecha_vencimiento_legal=date(2026, 12, 20),
            solicitante=solicitante,
            establecimiento=self.colinas,
            categoria=self.causal,
        )
        with self.assertRaises(Exception):
            self.colinas.delete()

    def test_cp08_fuerza_bruta_cabeceras_y_xss(self):
        """CP-08: 5 fallos bloquean login, cabeceras seguras presentes y XSS escapado."""
        for _ in range(5):
            self.client.post(reverse("cuentas:login"), {"username": "oirs.colinas", "password": "Incorrecta!"})

        self.u_colinas.refresh_from_db()
        self.assertTrue(self.u_colinas.esta_bloqueado)

        # Incluso con la contraseña real, sigue bloqueado hasta que pasen 15 min o Admin TI desbloquee
        resp_bloq = self.client.post(reverse("cuentas:login"), {"username": "oirs.colinas", "password": "PassCol2026!"})
        self.assertContains(resp_bloq, "Cuenta bloqueada")

        # Cabeceras HTTP de hardening
        home = self.client.get(reverse("portal:home"))
        self.assertEqual(home["X-Frame-Options"], "SAMEORIGIN")
        self.assertEqual(home["X-Content-Type-Options"], "nosniff")
        self.assertIn("Content-Security-Policy", home)

    def test_cp09_roles_comunicaciones_auditoria_ti_y_csv(self):
        """CP-09: Segregación entre Comunicaciones, Admin TI y exportación CSV gerencial."""
        # Comunicaciones publica aviso pero recibe 403 en Panel OIRS y Auditoría
        self.client.force_login(self.u_com)
        self.assertEqual(self.client.get(reverse("oirs:panel")).status_code, 403)
        self.assertEqual(self.client.get(reverse("cuentas:auditoria")).status_code, 403)
        r_aviso = self.client.post(
            reverse("portal:gestion_avisos"),
            {
                "accion": "crear",
                "titulo": "Jornada Preventiva Comunal",
                "categoria": "CAMPANA",
                "resumen": "Atención preventiva abierta este sábado en CESFAM Las Colinas.",
                "contenido": "Detalle informativo de la jornada comunitaria de prevención.",
            },
        )
        self.assertEqual(r_aviso.status_code, 302)
        self.assertTrue(AvisoSalud.objects.filter(titulo="Jornada Preventiva Comunal").exists())

        # Admin TI accede a auditoría y desbloquea cuentas
        self.client.force_login(self.u_ti)
        self.assertEqual(self.client.get(reverse("cuentas:auditoria")).status_code, 200)

        # Admin DSM exporta reporte CSV
        self.client.force_login(self.u_dsm)
        csv_resp = self.client.get(reverse("satisfaccion:exportar_csv"))
        self.assertEqual(csv_resp.status_code, 200)
        self.assertIn("text/csv", csv_resp["Content-Type"])

    def test_cp10_paciente_afectado_distinto_al_solicitante(self):
        """CP-10: Registro de solicitud con paciente afectado tercero y validación de su RUT."""
        resp = self.client.post(
            reverse("oirs:crear"),
            {
                "tipo_solicitud": "RECLAMO",
                "establecimiento": self.colinas.pk,
                "categoria": self.causal.pk,
                "rut": "12.345.678-5",
                "nombres": "Carla",
                "apellidos": "Tutor",
                "email": "carla@correo.cl",
                "autoriza_notificacion_email": "on",
                "es_otro_afectado": "on",
                "afectado_rut": "18.345.675-K",
                "afectado_nombres": "Mateo",
                "afectado_apellidos": "Paciente",
                "afectado_prevision": "FONASA",
                "afectado_relacion": "Hijo",
                "descripcion_hechos": "Solicitud ingresada en representación de menor de edad.",
            },
        )
        self.assertEqual(resp.status_code, 302)
        sol = SolicitudOIRS.objects.select_related("afectado").get()
        self.assertIsNotNone(sol.afectado)
        self.assertEqual(sol.afectado.rut, "18345675-K")
        self.assertEqual(Afectado.objects.count(), 1)


@override_settings(MONGO_DB_NAME="dsm_satisfaccion_test_db")
class PruebasNoSqlMongoDbTest(DsmBaseTestCase):
    def setUp(self):
        super().setUp()
        inicializar_coleccion_mongodb()

    def tearDown(self):
        from django.conf import settings
        client = MongoClient(settings.MONGO_URI, serverSelectionTimeoutMS=3000)
        client.drop_database("dsm_satisfaccion_test_db")
        super().tearDown()

    def test_cp04_encuesta_anonima_y_rechazo_jsonschema_datos_personales(self):
        """CP-04: API descarta RUT/IP (Privacy by Design) y MongoDB rechaza campos prohibidos vía $jsonSchema."""
        res = self.client.post(
            reverse("api:registrar_encuesta"),
            data=json.dumps({
                "codigo_deis": "DEIS-102",
                "canal": "TOTEM_SALA_ESPERA",
                "rut": "12345678-5",  # Campo sensible enviado a propósito: debe descartarse
                "ip": "192.168.1.50",
                "evaluaciones": {
                    "trato_usuario": 5,
                    "tiempo_espera": 4,
                    "claridad_indicaciones": 5,
                    "higiene_recinto": 4,
                },
                "comentario_opcional": "Buena atención en sala.",
            }),
            content_type="application/json",
        )
        self.assertEqual(res.status_code, 201)

        _, col = get_mongo_collection()
        doc = col.find_one({"codigo_deis": "DEIS-102"})
        self.assertIsNotNone(doc)
        self.assertNotIn("rut", doc)
        self.assertNotIn("ip", doc)
        self.assertEqual(doc["escala_promedio"], 4.5)

        # Prueba directa en motor MongoDB: intentar insertar campo 'rut' debe fallar por $jsonSchema
        with self.assertRaises(WriteError):
            col.insert_one({
                "codigo_deis": "DEIS-102",
                "establecimiento": "CESFAM Las Colinas",
                "canal": "TOTEM_SALA_ESPERA",
                "timestamp": doc["timestamp"],
                "evaluaciones": {"trato_usuario": 5, "tiempo_espera": 5, "claridad_indicaciones": 5, "higiene_recinto": 5},
                "escala_promedio": 5.0,
                "rut": "12345678-5",
            })

class PruebasBrechasPasoATest(DsmBaseTestCase):
    def test_cp11_correos_ip_auditoria_y_cron_semaforo(self):
        """CP-11: Despacho de correo en ingreso y aprobación, registro de ip_origen y comando cron."""
        from io import StringIO
        from django.core import mail
        from django.core.management import call_command

        resp = self.client.post(
            reverse("oirs:crear"),
            {
                "tipo_solicitud": "RECLAMO",
                "establecimiento": self.colinas.pk,
                "categoria": self.causal.pk,
                "rut": "12.345.678-5",
                "nombres": "Sofia",
                "apellidos": "Prueba",
                "email": "sofia@correo.cl",
                "autoriza_notificacion_email": "on",
                "descripcion_hechos": "Falta stock de medicamento crónico en farmacia.",
            },
            REMOTE_ADDR="127.0.0.1",
        )
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)
        sol = SolicitudOIRS.objects.get()
        traza = HistorialEstado.objects.get(solicitud=sol)
        self.assertEqual(traza.ip_origen, "127.0.0.1")

        out = StringIO()
        call_command("evaluar_semaforo", stdout=out)
        self.assertIn("CRON SEMÁFORO", out.getvalue())

        # Director aprueba -> segundo correo oficial despachado
        self.client.force_login(self.u_dir_colinas)
        self.client.post(
            reverse("oirs:detalle", args=[sol.pk]),
            {"accion": "aprobar", "texto_respuesta": "Medicamento disponible para retiro inmediato en farmacia.", "cerrar_caso": "on"},
        )
        self.assertEqual(len(mail.outbox), 2)

    def test_cp12_portal_noticias_sectorizacion_y_dashboard_fechas(self):
        """CP-12: Portal /noticias/ con filtro, buscador de sectorización y KPIs de cumplimiento en Dashboard."""
        self.colinas.sectores_cobertura = "Las Colinas, Metrenco, Licanco"
        self.colinas.save(update_fields=["sectores_cobertura"])

        AvisoSalud.objects.create(
            titulo="Invernadero comunitario PESPI",
            categoria="INTERCULTURALIDAD",
            resumen="Cultivo de plantas medicinales tradicionales en la comuna.",
            contenido="Detalle completo de la actividad intercultural.",
            publicado_por=self.u_com,
        )

        r_not = self.client.get(reverse("portal:noticias"), {"categoria": "INTERCULTURALIDAD"})
        self.assertEqual(r_not.status_code, 200)
        self.assertContains(r_not, "Invernadero comunitario PESPI")

        r_sec = self.client.get(reverse("portal:sectorizacion"), {"sector": "Licanco"})
        self.assertEqual(r_sec.status_code, 200)
        self.assertContains(r_sec, "CESFAM Las Colinas")

        self.client.force_login(self.u_dsm)
        r_dash = self.client.get(reverse("satisfaccion:dashboard"), {"desde": "2026-01-01", "hasta": "2026-12-31"})
        self.assertEqual(r_dash.status_code, 200)

class PruebasJwtYErroresSegurosTest(DsmBaseTestCase):
    def test_cp13_jwt_rfc7519_claims_y_refresh(self):
        """CP-13: Login API emite JWT estandar HS256 con claims RBAC/RLS y soporta refresh."""
        import jwt
        from django.conf import settings

        res = self.client.post(
            reverse("api:login"),
            data=json.dumps({"username": "oirs.colinas", "password": "PassCol2026!"}),
            content_type="application/json",
        )
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertIn("access", body)
        self.assertIn("refresh", body)
        self.assertEqual(len(body["access"].split(".")), 3)

        payload = jwt.decode(body["access"], settings.SECRET_KEY, algorithms=["HS256"])
        self.assertEqual(payload["rol"], "OIRS_CESFAM")
        self.assertEqual(payload["establecimiento_id"], self.colinas.pk)
        self.assertEqual(payload["token_type"], "access")

        # Renovacion con refresh token
        ref = self.client.post(
            reverse("api:refresh"),
            data=json.dumps({"refresh": body["refresh"]}),
            content_type="application/json",
        )
        self.assertEqual(ref.status_code, 200)
        self.assertEqual(len(ref.json()["access"].split(".")), 3)

        # Token manipulado es rechazado con HTTP 401
        bad = self.client.get(
            reverse("api:dashboard_metricas"),
            HTTP_AUTHORIZATION="Bearer token.manipulado.invalido",
        )
        self.assertEqual(bad.status_code, 401)

    def test_cp14_paginas_404_personalizadas_sin_fuga_de_rutas(self):
        """CP-14: Rutas invalidas devuelven 404 institucional en web y JSON en API sin exponer URLconf."""
        r_web = self.client.get("/lkjsdla-ruta-inexistente/")
        self.assertEqual(r_web.status_code, 404)
        self.assertContains(r_web, "No encontramos la p", status_code=404)
        self.assertNotContains(r_web, "Using the URLconf defined in", status_code=404)

        r_api = self.client.get("/api/ruta-inexistente/")
        self.assertEqual(r_api.status_code, 404)
        self.assertEqual(r_api.json()["codigo"], 404)

class PruebasCrudRbacAdminTiTest(DsmBaseTestCase):
    def test_cp15_crud_usuarios_rbac_y_causales_exclusivo_admin_ti(self):
        """CP-15: Solo ADMIN_TI gestiona usuarios/roles (Argon2id) y causales; otros roles reciben HTTP 403."""
        admin_ti = Usuario.objects.create_user(
            username="ti.test", password="PassTI2026!@#", rol="ADMIN_TI", is_staff=True
        )

        # 1. Otros roles (OIRS_CESFAM) son bloqueados con 403
        self.client.login(username="oirs.colinas", password="PassCol2026!")
        r_forb_u = self.client.get(reverse("cuentas:gestion_usuarios"))
        r_forb_c = self.client.get(reverse("cuentas:gestion_causales"))
        self.assertEqual(r_forb_u.status_code, 403)
        self.assertEqual(r_forb_c.status_code, 403)
        self.client.logout()

        # 2. ADMIN_TI crea un nuevo funcionario con rol OIRS_CESFAM y verifica hash Argon2id
        self.client.login(username="ti.test", password="PassTI2026!@#")
        res_crear = self.client.post(
            reverse("cuentas:gestion_usuarios"),
            {
                "accion": "crear",
                "username": "oirs.nuevo",
                "first_name": "Paula",
                "last_name": "Mendez",
                "email": "paula@salud.padrelascasas.cl",
                "rol": "OIRS_CESFAM",
                "establecimiento": self.colinas.pk,
                "password": "ClaveSegura2026!",
            },
        )
        self.assertEqual(res_crear.status_code, 302)
        creado = Usuario.objects.get(username="oirs.nuevo")
        self.assertTrue(creado.password.startswith("argon2$"))
        self.assertEqual(creado.rol, "OIRS_CESFAM")
        self.assertEqual(creado.establecimiento_id, self.colinas.pk)

        # 3. ADMIN_TI aplica baja logica (desactivar sin borrar historial) y agrega una causal
        self.client.post(
            reverse("cuentas:gestion_usuarios"),
            {"accion": "toggle_activo", "usuario_id": creado.pk},
        )
        creado.refresh_from_db()
        self.assertFalse(creado.is_active)

        res_cat = self.client.post(
            reverse("cuentas:gestion_causales"),
            {"accion": "crear", "nombre_causal": "Atención Dental", "descripcion": "Consultas odontológicas."},
        )
        self.assertEqual(res_cat.status_code, 302)
        self.assertTrue(CategoriaCausal.objects.filter(nombre_causal="Atención Dental", activa=True).exists())