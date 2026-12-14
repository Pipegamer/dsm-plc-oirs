import re
from datetime import date, timedelta
from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from oirs.models import SolicitudOIRS

FERIADOS_CHILE_2026 = {
    date(2026, 1, 1),
    date(2026, 4, 3),
    date(2026, 4, 4),
    date(2026, 5, 1),
    date(2026, 5, 21),
    date(2026, 6, 21),
    date(2026, 6, 29),
    date(2026, 7, 16),
    date(2026, 8, 15),
    date(2026, 9, 18),
    date(2026, 9, 19),
    date(2026, 10, 12),
    date(2026, 10, 31),
    date(2026, 11, 1),
    date(2026, 12, 8),
    date(2026, 12, 25),
}


def normalizar_rut(rut: str) -> str:
    limpio = re.sub(r"[^0-9kK]", "", rut or "").upper()
    if len(limpio) < 8:
        return limpio
    return f"{limpio[:-1]}-{limpio[-1]}"


def validar_rut(rut: str) -> bool:
    limpio = re.sub(r"[^0-9kK]", "", (rut or "").strip()).upper()
    if len(limpio) < 8 or len(limpio) > 9 or not limpio[:-1].isdigit():
        return False

    cuerpo, dv = limpio[:-1], limpio[-1]
    if int(cuerpo) < 1_000_000 or len(set(cuerpo)) == 1:
        return False

    suma, mult = 0, 2
    for digito in reversed(cuerpo):
        suma += int(digito) * mult
        mult = 2 if mult == 7 else mult + 1

    resto = 11 - (suma % 11)
    esperado = "0" if resto == 11 else ("K" if resto == 10 else str(resto))
    return dv == esperado


def validar_telefono_chile(telefono: str) -> str | None:
    raw = (telefono or "").strip()
    if not raw:
        return ""
    if not re.fullmatch(r"[\d\s\+\-\(\)]+", raw):
        return None
    digitos = re.sub(r"\D", "", raw)
    if digitos.startswith("56") and len(digitos) == 11:
        digitos = digitos[2:]
    if len(digitos) != 9 or digitos[0] not in "2345679":
        return None
    if len(set(digitos)) <= 2 or digitos in ("123456789", "987654321"):
        return None
    return f"+56 {digitos[0]} {digitos[1:5]} {digitos[5:]}"


def obtener_ip_cliente(request) -> str | None:
    if request is None:
        return None
    xff = request.META.get("HTTP_X_FORWARDED_FOR")
    if xff:
        return xff.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")


class BusinessDaysCalculator:
    def __init__(self, feriados=None):
        self.feriados = set(feriados) if feriados is not None else FERIADOS_CHILE_2026

    def es_dia_habil(self, fecha: date) -> bool:
        return fecha.weekday() < 5 and fecha not in self.feriados

    def calcular_vencimiento_legal(self, fecha_inicio: date, dias_habiles: int = 15) -> date:
        actual = fecha_inicio
        contados = 0
        while contados < dias_habiles:
            actual += timedelta(days=1)
            if self.es_dia_habil(actual):
                contados += 1
        return actual

    def dias_habiles_entre(self, fecha_inicio: date, fecha_fin: date) -> int:
        if fecha_fin <= fecha_inicio:
            return 0
        actual = fecha_inicio
        conteo = 0
        while actual < fecha_fin:
            actual += timedelta(days=1)
            if self.es_dia_habil(actual):
                conteo += 1
        return conteo

    def dias_habiles_restantes(self, fecha_vencimiento: date, hoy: date | None = None) -> int:
        hoy = hoy or date.today()
        if hoy == fecha_vencimiento:
            return 0
        paso = 1 if fecha_vencimiento > hoy else -1
        actual = hoy
        conteo = 0
        while actual != fecha_vencimiento:
            actual += timedelta(days=paso)
            if self.es_dia_habil(actual):
                conteo += paso
        return conteo

    def estado_semaforo(self, fecha_vencimiento: date, estado_actual: str, hoy: date | None = None) -> dict:
        if estado_actual in ("RESPONDIDO", "CERRADO"):
            return {"color": "cerrado", "etiqueta": "Resuelto", "restantes": 0}
        restantes = self.dias_habiles_restantes(fecha_vencimiento, hoy=hoy)
        transcurridos = 15 - restantes
        if transcurridos <= 8:
            return {"color": "verde", "etiqueta": "En Plazo", "restantes": restantes}
        if 9 <= transcurridos <= 12:
            return {"color": "amarillo", "etiqueta": "En Alerta", "restantes": restantes}
        return {"color": "rojo", "etiqueta": "Critico / Vencido", "restantes": restantes}


def generar_folio_atomico() -> str:
    anio = date.today().year
    prefijo = f"OIRS-{anio}-PLC-"
    with transaction.atomic():
        ultimo = (
            SolicitudOIRS.objects.select_for_update()
            .filter(folio__startswith=prefijo)
            .order_by("-id_solicitud")
            .first()
        )
        siguiente = 1
        if ultimo:
            siguiente = int(ultimo.folio.split("-")[-1]) + 1
        return f"{prefijo}{siguiente:04d}"


def notificar_ingreso_oirs(solicitud: SolicitudOIRS) -> bool:
    if not solicitud.autoriza_notificacion_email or not solicitud.solicitante.email:
        return False
    asunto = f"[DSM Padre Las Casas] Comprobante OIRS {solicitud.folio}"
    cuerpo = (
        f"Estimado/a {solicitud.solicitante.nombres} {solicitud.solicitante.apellidos},\n\n"
        f"Su requerimiento ({solicitud.get_tipo_solicitud_display()}) ha sido registrado en el "
        f"Departamento de Salud Municipal de Padre Las Casas.\n"
        f"- Folio único: {solicitud.folio}\n"
        f"- Establecimiento: {solicitud.establecimiento.nombre}\n"
        f"- Causal: {solicitud.categoria.nombre_causal}\n"
        f"- Fecha límite legal de respuesta (Ley N° 20.584 - 15 días hábiles): "
        f"{solicitud.fecha_vencimiento_legal.strftime('%d/%m/%Y')}\n\n"
        f"Puede revisar el avance en cualquier momento usando su folio en el portal institucional.\n"
    )
    send_mail(asunto, cuerpo, settings.DEFAULT_FROM_EMAIL, [solicitud.solicitante.email], fail_silently=True)
    return True


def notificar_resolucion_oirs(solicitud: SolicitudOIRS, texto_respuesta: str) -> bool:
    if not solicitud.autoriza_notificacion_email or not solicitud.solicitante.email:
        return False
    asunto = f"[DSM Padre Las Casas] Resolución Oficial Folio {solicitud.folio}"
    cuerpo = (
        f"Estimado/a {solicitud.solicitante.nombres} {solicitud.solicitante.apellidos},\n\n"
        f"Informamos que la Dirección correspondiente ha aprobado la respuesta oficial para su "
        f"expediente OIRS {solicitud.folio} ({solicitud.establecimiento.nombre}):\n\n"
        f"{texto_respuesta}\n\n"
        f"Estado actual: {solicitud.get_estado_actual_display()}.\n"
        f"Departamento de Salud Municipal de Padre Las Casas · Ley N° 20.584.\n"
    )
    send_mail(asunto, cuerpo, settings.DEFAULT_FROM_EMAIL, [solicitud.solicitante.email], fail_silently=True)
    return True