import re
from datetime import date, timedelta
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
    limpio = re.sub(r"[^0-9kK]", "", rut or "").upper()
    if len(limpio) < 8 or not limpio[:-1].isdigit():
        return False

    cuerpo, dv = limpio[:-1], limpio[-1]
    suma, mult = 0, 2
    for digito in reversed(cuerpo):
        suma += int(digito) * mult
        mult = 2 if mult == 7 else mult + 1

    resto = 11 - (suma % 11)
    esperado = "0" if resto == 11 else ("K" if resto == 10 else str(resto))
    return dv == esperado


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