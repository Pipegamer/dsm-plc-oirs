from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from cuentas.permissions import verificar_acceso_expediente, verificar_acceso_oirs
from .forms import ActualizarExpedienteForm, RespuestaOficialForm, SolicitudOIRSForm
from .models import Afectado, Establecimiento, HistorialEstado, RespuestaOficial, Solicitante, SolicitudOIRS
from .services import (
    BusinessDaysCalculator,
    generar_folio_atomico,
    notificar_ingreso_oirs,
    notificar_resolucion_oirs,
    obtener_ip_cliente,
)


def crear_solicitud(request):
    es_funcionario_asistido = request.user.is_authenticated and request.user.rol in ("OIRS_CESFAM", "ADMIN_DSM")
    if request.method == "POST":
        form = SolicitudOIRSForm(request.POST)
        if form.is_valid():
            datos = form.cleaned_data
            canal = datos["canal_ingreso"] if es_funcionario_asistido and datos.get("canal_ingreso") else "WEB"
            calc = BusinessDaysCalculator()
            fecha_venc = calc.calcular_vencimiento_legal(timezone.localdate(), 15)
            ip_cliente = obtener_ip_cliente(request)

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
                afectado = None
                if datos.get("es_otro_afectado"):
                    afectado = Afectado.objects.create(
                        rut=datos["afectado_rut"],
                        nombres=datos["afectado_nombres"].strip(),
                        apellidos=datos["afectado_apellidos"].strip(),
                        prevision=datos.get("afectado_prevision") or None,
                        relacion_solicitante=datos["afectado_relacion"].strip(),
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
                    afectado=afectado,
                    establecimiento=datos["establecimiento"],
                    categoria=datos["categoria"],
                )
                HistorialEstado.objects.create(
                    solicitud=solicitud,
                    usuario=request.user if es_funcionario_asistido else None,
                    estado_anterior="NUEVO",
                    estado_nuevo="INGRESADO",
                    observaciones=f"Ingreso registrado por canal {canal}.",
                    ip_origen=ip_cliente,
                )

            notificar_ingreso_oirs(solicitud)
            messages.success(request, f"Solicitud registrada con éxito. Folio asignado: {solicitud.folio}")
            return redirect("oirs:comprobante", folio=solicitud.folio)
    else:
        initial = {}
        if es_funcionario_asistido and request.user.establecimiento_id:
            initial["establecimiento"] = request.user.establecimiento_id
            initial["canal_ingreso"] = "PRESENCIAL_PAPEL"
        form = SolicitudOIRSForm(initial=initial)

    return render(request, "oirs/crear.html", {"form": form, "es_funcionario": es_funcionario_asistido})


def comprobante_solicitud(request, folio):
    solicitud = get_object_or_404(
        SolicitudOIRS.objects.select_related("solicitante", "afectado", "establecimiento", "categoria"),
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
            respuesta = RespuestaOficial.objects.filter(solicitud=solicitud, aprobada=True).first()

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
    try:
        verificar_acceso_oirs(request.user)
    except PermissionDenied as exc:
        return render(request, "403.html", {"mensaje": str(exc)}, status=403)

    qs = SolicitudOIRS.objects.select_related("solicitante", "establecimiento", "categoria")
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
        SolicitudOIRS.objects.select_related("solicitante", "afectado", "establecimiento", "categoria"),
        pk=pk,
    )

    try:
        verificar_acceso_expediente(request.user, solicitud)
    except PermissionDenied as exc:
        return render(request, "403.html", {"mensaje": str(exc)}, status=403)

    respuesta = RespuestaOficial.objects.select_related("usuario", "aprobada_por").filter(solicitud=solicitud).first()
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
    ip_cliente = obtener_ip_cliente(request)

    if request.method == "POST":
        accion = request.POST.get("accion")

        if accion == "actualizar":
            form_estado = ActualizarExpedienteForm(request.POST)
            if form_estado.is_valid():
                d = form_estado.cleaned_data
                anterior = solicitud.estado_actual
                centro_ant = solicitud.establecimiento.nombre
                with transaction.atomic():
                    solicitud.estado_actual = d["estado_nuevo"]
                    solicitud.categoria = d["categoria"]
                    nota_extra = ""
                    if request.user.tiene_alcance_comunal and d.get("establecimiento") and d["establecimiento"] != solicitud.establecimiento:
                        solicitud.establecimiento = d["establecimiento"]
                        nota_extra = f" [Derivado de {centro_ant} a {solicitud.establecimiento.nombre}]"
                    solicitud.save()
                    HistorialEstado.objects.create(
                        solicitud=solicitud,
                        usuario=request.user,
                        estado_anterior=anterior,
                        estado_nuevo=solicitud.estado_actual,
                        observaciones=d["observaciones"].strip() + nota_extra,
                        ip_origen=ip_cliente,
                    )
                messages.success(request, "Expediente actualizado y registrado en historial de auditoría.")
                return redirect("oirs:detalle", pk=solicitud.pk)

        elif accion == "borrador":
            form_respuesta = RespuestaOficialForm(request.POST)
            if form_respuesta.is_valid():
                d = form_respuesta.cleaned_data
                anterior = solicitud.estado_actual
                with transaction.atomic():
                    RespuestaOficial.objects.update_or_create(
                        solicitud=solicitud,
                        defaults={
                            "usuario": request.user,
                            "texto_respuesta": d["texto_respuesta"].strip(),
                            "enviado_email": solicitud.autoriza_notificacion_email,
                            "aprobada": False,
                            "aprobada_por": None,
                            "fecha_aprobacion": None,
                        },
                    )
                    if solicitud.estado_actual == "INGRESADO":
                        solicitud.estado_actual = "EN_PROCESO"
                        solicitud.save(update_fields=["estado_actual"])
                    HistorialEstado.objects.create(
                        solicitud=solicitud,
                        usuario=request.user,
                        estado_anterior=anterior,
                        estado_nuevo=solicitud.estado_actual,
                        observaciones="Propuesta de respuesta (borrador) guardada en espera de aprobación de Dirección.",
                        ip_origen=ip_cliente,
                    )
                messages.info(request, "Propuesta guardada como borrador. Pendiente de validación por Dirección/DSM.")
                return redirect("oirs:detalle", pk=solicitud.pk)

        elif accion == "aprobar":
            if not request.user.puede_aprobar_resolucion:
                return render(
                    request,
                    "403.html",
                    {"mensaje": "Acción no autorizada (RBAC): solo la Dirección del Establecimiento o Encargado DSM puede aprobar y cerrar una resolución oficial."},
                    status=403,
                )
            form_respuesta = RespuestaOficialForm(request.POST)
            if form_respuesta.is_valid():
                d = form_respuesta.cleaned_data
                anterior = solicitud.estado_actual
                nuevo_estado = "CERRADO" if d["cerrar_caso"] else "RESPONDIDO"
                texto_res = d["texto_respuesta"].strip()
                with transaction.atomic():
                    RespuestaOficial.objects.update_or_create(
                        solicitud=solicitud,
                        defaults={
                            "usuario": respuesta.usuario if respuesta else request.user,
                            "texto_respuesta": texto_res,
                            "enviado_email": solicitud.autoriza_notificacion_email,
                            "aprobada": True,
                            "aprobada_por": request.user,
                            "fecha_aprobacion": timezone.now(),
                        },
                    )
                    solicitud.estado_actual = nuevo_estado
                    solicitud.save(update_fields=["estado_actual"])
                    HistorialEstado.objects.create(
                        solicitud=solicitud,
                        usuario=request.user,
                        estado_anterior=anterior,
                        estado_nuevo=nuevo_estado,
                        observaciones=f"Resolución oficial validada y despachada por {request.user.get_rol_display()}.",
                        ip_origen=ip_cliente,
                    )
                notificar_resolucion_oirs(solicitud, texto_res)
                messages.success(request, f"Resolución oficial aprobada y publicada. Estado actual: {nuevo_estado}.")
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