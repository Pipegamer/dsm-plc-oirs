import csv
from datetime import date
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from pymongo.errors import PyMongoError

from cuentas.permissions import verificar_acceso_oirs
from oirs.models import Establecimiento, SolicitudOIRS
from oirs.services import BusinessDaysCalculator
from .mongo_service import metricas_por_establecimiento, registrar_encuesta_anonima

DIMENSIONES = [
    ("trato_usuario", "1. Trato y amabilidad del personal"),
    ("tiempo_espera", "2. Tiempo de espera para su atención"),
    ("claridad_indicaciones", "3. Claridad en las indicaciones recibidas"),
    ("higiene_recinto", "4. Limpieza, orden e higiene del recinto"),
]

OPCIONES_LIKERT = [
    (1, "😠", "Muy Malo", "#BD2130"),
    (2, "🙁", "Malo", "#D9534F"),
    (3, "😐", "Regular", "#B7791F"),
    (4, "🙂", "Bueno", "#2A9D8F"),
    (5, "😄", "Muy Bueno", "#1E7E34"),
]


def _parse_fecha(valor: str | None) -> date | None:
    if not valor:
        return None
    try:
        return date.fromisoformat(valor.strip())
    except ValueError:
        return None


def _construir_datos_dashboard(user, fecha_desde: date | None = None, fecha_hasta: date | None = None):
    if user.tiene_alcance_comunal:
        centros = list(Establecimiento.objects.filter(activo=True))
        deis_filtro = None
        solicitudes_qs = SolicitudOIRS.objects.select_related("respuesta_oficial").all()
    else:
        centros = list(Establecimiento.objects.filter(pk=user.establecimiento_id))
        deis_filtro = user.establecimiento.codigo_deis if user.establecimiento else "__NONE__"
        solicitudes_qs = SolicitudOIRS.objects.select_related("respuesta_oficial").filter(
            establecimiento=user.establecimiento
        )

    if fecha_desde:
        solicitudes_qs = solicitudes_qs.filter(fecha_ingreso__date__gte=fecha_desde)
    if fecha_hasta:
        solicitudes_qs = solicitudes_qs.filter(fecha_ingreso__date__lte=fecha_hasta)

    conteo_oirs = {
        row["establecimiento__codigo_deis"]: row["total"]
        for row in solicitudes_qs.values("establecimiento__codigo_deis").annotate(total=Count("id_solicitud"))
    }
    causales_raw = list(
        solicitudes_qs.values("categoria__nombre_causal")
        .annotate(total=Count("id_solicitud"))
        .order_by("-total")
    )
    tipos_map = dict(SolicitudOIRS.TIPOS)
    tipos_raw = list(
        solicitudes_qs.values("tipo_solicitud")
        .annotate(total=Count("id_solicitud"))
        .order_by("-total")
    )

    total_oirs = sum(c["total"] for c in causales_raw)
    causales = [
        {
            "nombre": c["categoria__nombre_causal"],
            "total": c["total"],
            "porcentaje": round((c["total"] / total_oirs) * 100, 1) if total_oirs else 0,
        }
        for c in causales_raw
    ]
    por_tipo = [
        {
            "codigo": t["tipo_solicitud"],
            "nombre": tipos_map.get(t["tipo_solicitud"], t["tipo_solicitud"]),
            "total": t["total"],
            "porcentaje": round((t["total"] / total_oirs) * 100, 1) if total_oirs else 0,
        }
        for t in tipos_raw
    ]

    # Métricas Ley 20.584: promedio de días hábiles de respuesta y % cumplimiento <= 15 días
    calc = BusinessDaysCalculator()
    dias_respuesta = []
    resueltas_en_plazo = 0
    for sol in solicitudes_qs.filter(estado_actual__in=["RESPONDIDO", "CERRADO"]):
        resp = getattr(sol, "respuesta_oficial", None)
        fecha_cierre = (
            (resp.fecha_aprobacion or resp.fecha_envio).date()
            if resp
            else timezone.localdate()
        )
        dias = calc.dias_habiles_entre(sol.fecha_ingreso.date(), fecha_cierre)
        dias_respuesta.append(dias)
        if fecha_cierre <= sol.fecha_vencimiento_legal:
            resueltas_en_plazo += 1

    total_resueltas = len(dias_respuesta)
    promedio_dias_respuesta = round(sum(dias_respuesta) / total_resueltas, 1) if total_resueltas else None
    cumplimiento_legal_pct = round((resueltas_en_plazo / total_resueltas) * 100, 1) if total_resueltas else None

    mongo_error = None
    mongo_map = {}
    try:
        for doc in metricas_por_establecimiento(
            codigo_deis=deis_filtro, fecha_desde=fecha_desde, fecha_hasta=fecha_hasta
        ):
            mongo_map[doc["codigo_deis"]] = doc
    except PyMongoError as exc:
        mongo_error = f"No se pudo consultar MongoDB: {exc}"

    consolidado = []
    total_encuestas = 0
    suma_ponderada = 0.0

    for centro in centros:
        m = mongo_map.get(centro.codigo_deis)
        cant_enc = m["total_evaluaciones"] if m else 0
        sat_neta = m["satisfaccion_neta"] if m else None
        total_encuestas += cant_enc
        if sat_neta is not None:
            suma_ponderada += sat_neta * cant_enc

        consolidado.append(
            {
                "codigo_deis": centro.codigo_deis,
                "nombre": centro.nombre,
                "tipo": centro.tipo,
                "total_oirs": conteo_oirs.get(centro.codigo_deis, 0),
                "total_encuestas": cant_enc,
                "prom_trato": m["prom_trato"] if m else "-",
                "prom_espera": m["prom_espera"] if m else "-",
                "prom_claridad": m["prom_claridad"] if m else "-",
                "prom_higiene": m["prom_higiene"] if m else "-",
                "satisfaccion_neta": sat_neta,
                "pct_barra": round((sat_neta / 5.0) * 100, 1) if sat_neta else 0,
            }
        )

    promedio_global = round(suma_ponderada / total_encuestas, 2) if total_encuestas else None
    return {
        "consolidado": consolidado,
        "causales": causales,
        "por_tipo": por_tipo,
        "total_oirs": total_oirs,
        "total_resueltas": total_resueltas,
        "promedio_dias_respuesta": promedio_dias_respuesta,
        "cumplimiento_legal_pct": cumplimiento_legal_pct,
        "total_encuestas": total_encuestas,
        "promedio_global": promedio_global,
        "mongo_error": mongo_error,
        "desde": fecha_desde.isoformat() if fecha_desde else "",
        "hasta": fecha_hasta.isoformat() if fecha_hasta else "",
    }


def _procesar_encuesta(request, canal_default: str):
    centros = Establecimiento.objects.filter(activo=True)
    exito = request.GET.get("ok") == "1"
    centro_ok = request.GET.get("centro", "")
    error_msg = None

    if request.method == "POST":
        codigo_deis = request.POST.get("codigo_deis", "").strip()
        canal = request.POST.get("canal", canal_default).strip()
        if canal not in ("WEB", "TOTEM_SALA_ESPERA"):
            canal = canal_default

        centro = Establecimiento.objects.filter(codigo_deis=codigo_deis, activo=True).first()
        if not centro:
            error_msg = "Debe seleccionar un establecimiento válido antes de enviar."
        else:
            try:
                notas = {}
                for clave, _ in DIMENSIONES:
                    val = int(request.POST.get(clave, 0))
                    if val < 1 or val > 5:
                        raise ValueError("Seleccione una calificación de 1 a 5 en todas las preguntas.")
                    notas[clave] = val

                comentario = request.POST.get("comentario_opcional", "")
                registrar_encuesta_anonima(
                    codigo_deis=centro.codigo_deis,
                    establecimiento=centro.nombre,
                    canal=canal,
                    notas=notas,
                    comentario=comentario,
                )
                return redirect(f"{request.path}?ok=1&centro={centro.nombre}")
            except ValueError as exc:
                error_msg = str(exc)
            except PyMongoError as exc:
                error_msg = f"Error al registrar en MongoDB: {exc}"

    return render(
        request,
        "satisfaccion/totem.html",
        {
            "centros": centros,
            "dimensiones": DIMENSIONES,
            "opciones_likert": OPCIONES_LIKERT,
            "exito": exito,
            "centro_ok": centro_ok,
            "error_msg": error_msg,
            "canal_actual": canal_default,
        },
    )


def totem(request):
    return _procesar_encuesta(request, "TOTEM_SALA_ESPERA")


def encuesta_web(request):
    return _procesar_encuesta(request, "WEB")


@login_required
def dashboard_hibrido(request):
    try:
        verificar_acceso_oirs(request.user)
    except PermissionDenied as exc:
        return render(request, "403.html", {"mensaje": str(exc)}, status=403)

    f_desde = _parse_fecha(request.GET.get("desde"))
    f_hasta = _parse_fecha(request.GET.get("hasta"))
    data = _construir_datos_dashboard(request.user, fecha_desde=f_desde, fecha_hasta=f_hasta)
    if data["mongo_error"]:
        messages.warning(request, data["mongo_error"])
    return render(request, "satisfaccion/dashboard.html", data)


@login_required
def exportar_dashboard_csv(request):
    try:
        verificar_acceso_oirs(request.user)
    except PermissionDenied as exc:
        return render(request, "403.html", {"mensaje": str(exc)}, status=403)

    f_desde = _parse_fecha(request.GET.get("desde"))
    f_hasta = _parse_fecha(request.GET.get("hasta"))
    data = _construir_datos_dashboard(request.user, fecha_desde=f_desde, fecha_hasta=f_hasta)
    fecha = timezone.localdate().strftime("%Y%m%d")
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="reporte_dsm_plc_{fecha}.csv"'
    response.write("\ufeff")

    writer = csv.writer(response, delimiter=";")
    writer.writerow([
        "Codigo DEIS", "Establecimiento", "Tipo", "Total Casos OIRS (SQL)",
        "Total Encuestas (MongoDB)", "Prom. Trato", "Prom. Espera",
        "Prom. Claridad", "Prom. Higiene", "Satisfaccion Neta (1-5)",
    ])
    for row in data["consolidado"]:
        writer.writerow([
            row["codigo_deis"], row["nombre"], row["tipo"], row["total_oirs"],
            row["total_encuestas"], row["prom_trato"], row["prom_espera"],
            row["prom_claridad"], row["prom_higiene"],
            row["satisfaccion_neta"] if row["satisfaccion_neta"] is not None else "Sin datos",
        ])
    return response