from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from cuentas.permissions import verificar_acceso_expediente
from .forms import ActualizarExpedienteForm, RespuestaOficialForm, SolicitudOIRSForm
from .models import Establecimiento, HistorialEstado, RespuestaOficial, Solicitante, SolicitudOIRS
from .services import BusinessDaysCalculator, generar_folio_atomico


def crear_solicitud(request):
    es_funcionario = request.user.is_authenticated
    if request.method == "POST":
        form = SolicitudOIRSForm(request.POST)
        if form.is_valid():
            datos = form.cleaned_data
            canal = datos["canal_ingreso"] if es_funcionario and datos.get("canal_ingreso") else "WEB"
            calc = BusinessDaysCalculator()
            fecha_venc = calc.calcular_vencimiento_legal(timezone.localdate(), 15)

            with transaction.atomic():
                solicitante, _ = Solicitante.objects.update_or_create(
                    rut=datos["rut"],
                    defaults={
                        "nombres": datos["nombres"].strip(),
                        "apellidos": datos["apellidos"].strip(),
                        "email": datos.get("email") or None,
                        "telefono": datos.get("telefono") or None,
                        "direccion": datos.get("direccion") or None,
                        "pueblo_originario": datos["pueblo_originario"],
                        "es_prais": datos["es_prais"],
                    },
                )
                folio = generar_folio_atomico()
                solicitud = SolicitudOIRS.objects.create(
                    folio=folio,
                    tipo_solicitud=datos["tipo_solicitud"],
                    descripcion_hechos=datos["descripcion_hechos"].strip(),
                    peticion_concreta=(datos.get("peticion_concreta") or "").strip(),
                    canal_ingreso=canal,
                    fecha_vencimiento_legal=fecha_venc,
                    estado_actual="INGRESADO",
                    autoriza_notificacion_email=datos["autoriza_notificacion_email"],
                    solicitante=solicitante,
                    establecimiento=datos["establecimiento"],
                    categoria=datos["categoria"],
                )
                HistorialEstado.objects.create(
                    solicitud=solicitud,
                    usuario=request.user if es_funcionario else None,
                    estado_anterior="NUEVO",
                    estado_nuevo="INGRESADO",
                    observaciones=f"Ingreso registrado por canal {canal}.",
                )

            messages.success(request, f"Solicitud registrada con éxito. Folio asignado: {solicitud.folio}")
            return redirect("oirs:comprobante", folio=solicitud.folio)
    else:
        initial = {}
        if es_funcionario and request.user.establecimiento_id:
            initial["establecimiento"] = request.user.establecimiento_id
            initial["canal_ingreso"] = "PRESENCIAL_PAPEL"
        form = SolicitudOIRSForm(initial=initial)

    return render(request, "oirs/crear.html", {"form": form, "es_funcionario": es_funcionario})


def comprobante_solicitud(request, folio):
    solicitud = get_object_or_404(
        SolicitudOIRS.objects.select_related("solicitante", "establecimiento", "categoria"),
        folio=folio,
    )
    return render(request, "oirs/comprobante.html", {"solicitud": solicitud})


def consultar_folio(request):
    folio_q = request.GET.get("folio", "").strip().upper()
    solicitud = None
    semaforo = None
    respuesta = None
    buscado = bool(folio_q)

    if folio_q:
        solicitud = (
            SolicitudOIRS.objects.select_related("establecimiento", "categoria")
            .prefetch_related("historial")
            .filter(folio__iexact=folio_q)
            .first()
        )
        if solicitud:
            semaforo = BusinessDaysCalculator().estado_semaforo(
                solicitud.fecha_vencimiento_legal, solicitud.estado_actual
            )
            respuesta = RespuestaOficial.objects.filter(solicitud=solicitud).first()

    return render(
        request,
        "oirs/consultar.html",
        {
            "folio_q": folio_q,
            "solicitud": solicitud,
            "semaforo": semaforo,
            "respuesta": respuesta,
            "buscado": buscado,
        },
    )


@login_required
def panel_funcionarios(request):
    qs = SolicitudOIRS.objects.select_related("solicitante", "establecimiento", "categoria")

    # Control Row-Level Security (RLS): cada centro solo ve sus propios casos
    if not request.user.tiene_alcance_comunal:
        qs = qs.filter(establecimiento=request.user.establecimiento)

    estado_f = request.GET.get("estado", "").strip()
    centro_f = request.GET.get("establecimiento", "").strip()
    q = request.GET.get("q", "").strip()

    if estado_f:
        qs = qs.filter(estado_actual=estado_f)
    if centro_f and request.user.tiene_alcance_comunal:
        qs = qs.filter(establecimiento_id=centro_f)
    if q:
        qs = qs.filter(
            Q(folio__icontains=q)
            | Q(solicitante__rut__icontains=q)
            | Q(solicitante__nombres__icontains=q)
            | Q(solicitante__apellidos__icontains=q)
        )

    calc = BusinessDaysCalculator()
    filas = []
    kpi = {"total": 0, "verde": 0, "amarillo": 0, "rojo": 0, "cerrado": 0}
    for sol in qs:
        sem = calc.estado_semaforo(sol.fecha_vencimiento_legal, sol.estado_actual)
        kpi["total"] += 1
        kpi[sem["color"]] += 1
        filas.append({"solicitud": sol, "semaforo": sem})

    centros = Establecimiento.objects.filter(activo=True) if request.user.tiene_alcance_comunal else []
    return render(
        request,
        "oirs/panel.html",
        {
            "filas": filas,
            "kpi": kpi,
            "centros": centros,
            "estados": SolicitudOIRS.ESTADOS,
            "estado_f": estado_f,
            "centro_f": centro_f,
            "q": q,
        },
    )


@login_required
def detalle_expediente(request, pk):
    solicitud = get_object_or_404(
        SolicitudOIRS.objects.select_related("solicitante", "establecimiento", "categoria"),
        pk=pk,
    )

    try:
        verificar_acceso_expediente(request.user, solicitud)
    except PermissionDenied as exc:
        return render(request, "403.html", {"mensaje": str(exc)}, status=403)

    respuesta = RespuestaOficial.objects.filter(solicitud=solicitud).first()
    form_estado = ActualizarExpedienteForm(
        initial={
            "estado_nuevo": "EN_PROCESO" if solicitud.estado_actual == "INGRESADO" else solicitud.estado_actual,
            "categoria": solicitud.categoria_id,
            "establecimiento": solicitud.establecimiento_id,
        }
    )
    form_respuesta = RespuestaOficialForm(
        initial={"texto_respuesta": respuesta.texto_respuesta if respuesta else ""}
    )

    if request.method == "POST":
        accion = request.POST.get("accion")
        if accion == "actualizar":
            form_estado = ActualizarExpedienteForm(request.POST)
            if form_estado.is_valid():
                d = form_estado.cleaned_data
                anterior = solicitud.estado_actual
                with transaction.atomic():
                    solicitud.estado_actual = d["estado_nuevo"]
                    solicitud.categoria = d["categoria"]
                    if request.user.tiene_alcance_comunal and d.get("establecimiento"):
                        solicitud.establecimiento = d["establecimiento"]
                    solicitud.save()
                    HistorialEstado.objects.create(
                        solicitud=solicitud,
                        usuario=request.user,
                        estado_anterior=anterior,
                        estado_nuevo=solicitud.estado_actual,
                        observaciones=d["observaciones"].strip(),
                    )
                messages.success(request, "Expediente actualizado y registrado en historial de auditoría.")
                return redirect("oirs:detalle", pk=solicitud.pk)

        elif accion == "responder":
            form_respuesta = RespuestaOficialForm(request.POST)
            if form_respuesta.is_valid():
                d = form_respuesta.cleaned_data
                anterior = solicitud.estado_actual
                nuevo_estado = "CERRADO" if d["cerrar_caso"] else "RESPONDIDO"
                with transaction.atomic():
                    RespuestaOficial.objects.update_or_create(
                        solicitud=solicitud,
                        defaults={
                            "usuario": request.user,
                            "texto_respuesta": d["texto_respuesta"].strip(),
                            "enviado_email": solicitud.autoriza_notificacion_email,
                        },
                    )
                    solicitud.estado_actual = nuevo_estado
                    solicitud.save()
                    HistorialEstado.objects.create(
                        solicitud=solicitud,
                        usuario=request.user,
                        estado_anterior=anterior,
                        estado_nuevo=nuevo_estado,
                        observaciones="Resolución oficial emitida desde panel administrativo.",
                    )
                messages.success(request, f"Respuesta oficial emitida. Estado actual: {nuevo_estado}.")
                return redirect("oirs:detalle", pk=solicitud.pk)

    semaforo = BusinessDaysCalculator().estado_semaforo(
        solicitud.fecha_vencimiento_legal, solicitud.estado_actual
    )
    historial = solicitud.historial.select_related("usuario").all()
    return render(
        request,
        "oirs/detalle.html",
        {
            "solicitud": solicitud,
            "semaforo": semaforo,
            "historial": historial,
            "respuesta": respuesta,
            "form_estado": form_estado,
            "form_respuesta": form_respuesta,
        },
    )