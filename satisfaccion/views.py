from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.shortcuts import redirect, render
from pymongo.errors import PyMongoError

from oirs.models import Establecimiento, SolicitudOIRS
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


def totem(request):
    centros = Establecimiento.objects.filter(activo=True)
    exito = request.GET.get("ok") == "1"
    centro_ok = request.GET.get("centro", "")
    error_msg = None

    if request.method == "POST":
        codigo_deis = request.POST.get("codigo_deis", "").strip()
        canal = request.POST.get("canal", "TOTEM_SALA_ESPERA").strip()
        if canal not in ("WEB", "TOTEM_SALA_ESPERA"):
            canal = "TOTEM_SALA_ESPERA"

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
        },
    )


@login_required
def dashboard_hibrido(request):
    if request.user.tiene_alcance_comunal:
        centros = list(Establecimiento.objects.filter(activo=True))
        deis_filtro = None
        solicitudes_qs = SolicitudOIRS.objects.all()
    else:
        centros = list(Establecimiento.objects.filter(pk=request.user.establecimiento_id))
        deis_filtro = request.user.establecimiento.codigo_deis if request.user.establecimiento else "__NONE__"
        solicitudes_qs = SolicitudOIRS.objects.filter(establecimiento=request.user.establecimiento)

    # 1. Agregación PostgreSQL: volumen OIRS por centro y por causal
    conteo_oirs = {
        row["establecimiento__codigo_deis"]: row["total"]
        for row in solicitudes_qs.values("establecimiento__codigo_deis").annotate(total=Count("id_solicitud"))
    }
    causales_raw = list(
        solicitudes_qs.values("categoria__nombre_causal")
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

    # 2. Agregación MongoDB: satisfacción anónima por codigo_deis
    mongo_error = None
    mongo_map = {}
    try:
        for doc in metricas_por_establecimiento(codigo_deis=deis_filtro):
            mongo_map[doc["codigo_deis"]] = doc
    except PyMongoError as exc:
        mongo_error = f"No se pudo consultar MongoDB: {exc}"
        messages.warning(request, mongo_error)

    # 3. Cruce híbrido en memoria (SQL + NoSQL por codigo_deis)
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

    return render(
        request,
        "satisfaccion/dashboard.html",
        {
            "consolidado": consolidado,
            "causales": causales,
            "total_oirs": total_oirs,
            "total_encuestas": total_encuestas,
            "promedio_global": promedio_global,
            "mongo_error": mongo_error,
        },
    )