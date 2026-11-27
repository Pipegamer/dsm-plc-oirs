from django.core.management.base import BaseCommand
from django.utils import timezone
from oirs.models import SolicitudOIRS
from oirs.services import BusinessDaysCalculator


class Command(BaseCommand):
    help = "Cron diario de monitoreo semafórico de plazos legales (Ley N° 20.584 - 15 días hábiles)."

    def handle(self, *args, **options):
        calc = BusinessDaysCalculator()
        hoy = timezone.localdate()
        abiertas = SolicitudOIRS.objects.select_related("establecimiento").filter(
            estado_actual__in=["INGRESADO", "EN_PROCESO"]
        )
        conteo = {"verde": 0, "amarillo": 0, "rojo": 0}
        alertas = []

        for sol in abiertas:
            sem = calc.estado_semaforo(sol.fecha_vencimiento_legal, sol.estado_actual, hoy=hoy)
            conteo[sem["color"]] += 1
            if sem["color"] in ("amarillo", "rojo"):
                alertas.append((sem["color"].upper(), sol.folio, sol.establecimiento.nombre, sem["restantes"]))

        self.stdout.write(
            f"[CRON SEMÁFORO {hoy.isoformat()}] Abiertas: {abiertas.count()} | "
            f"Verde: {conteo['verde']} | Amarillo: {conteo['amarillo']} | Rojo: {conteo['rojo']}"
        )
        for nivel, folio, centro, rest in alertas:
            self.stdout.write(f"  -> ALERTA {nivel}: {folio} ({centro}) | Días hábiles restantes: {rest}")