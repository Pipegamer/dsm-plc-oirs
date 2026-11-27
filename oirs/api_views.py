import json
import uuid
from datetime import datetime, timedelta, timezone as dt_timezone

import jwt
from django.conf import settings
from django.contrib.auth import authenticate
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST
from pymongo.errors import PyMongoError

from cuentas.models import Usuario
from cuentas.permissions import verificar_acceso_expediente, verificar_acceso_oirs
from satisfaccion.mongo_service import registrar_encuesta_anonima
from satisfaccion.views import _construir_datos_dashboard
from .models import CategoriaCausal, Establecimiento, HistorialEstado, Solicitante, SolicitudOIRS
from .services import (
    BusinessDaysCalculator,
    generar_folio_atomico,
    normalizar_rut,
    notificar_ingreso_oirs,
    obtener_ip_cliente,
    validar_rut,
)

JWT_ALGORITHM = "HS256"
ACCESS_TTL_SECONDS = 900       # 15 minutos (Politica 7.2)
REFRESH_TTL_SECONDS = 86400    # 24 horas
MAX_INTENTOS_FALLIDOS = 5
MINUTOS_BLOQUEO = 15


def _parse_json(request):
    try:
        return json.loads(request.body.decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError):
        return None


def _emitir_jwt(user: Usuario, token_type: str, ttl_seconds: int) -> str:
    ahora = datetime.now(dt_timezone.utc)
    payload = {
        "token_type": token_type,
        "jti": uuid.uuid4().hex,
        "iat": ahora,
        "exp": ahora + timedelta(seconds=ttl_seconds),
        "user_id": user.pk,
        "username": user.username,
        "rol": user.rol,
        "establecimiento_id": user.establecimiento_id,
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=JWT_ALGORITHM)


def _decodificar_jwt(token: str, expected_type: str = "access"):
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[JWT_ALGORITHM])
        if payload.get("token_type") != expected_type:
            return None
        return payload
    except (jwt.ExpiredSignatureError, jwt.InvalidTokenError):
        return None


def _autenticar_api(request):
    auth = request.headers.get("Authorization", "")
    if auth.startswith("Bearer "):
        token = auth[7:].strip()
        payload = _decodificar_jwt(token, expected_type="access")
        if not payload:
            return None
        return (
            Usuario.objects.select_related("establecimiento")
            .filter(pk=payload.get("user_id"), is_active=True)
            .first()
        )
    if request.user.is_authenticated:
        return request.user
    return None


@csrf_exempt
@require_POST
def api_login(request):
    data = _parse_json(request)
    if data is None:
        return JsonResponse({"error": "JSON inválido."}, status=400)

    username = (data.get("username") or "").strip()
    password = data.get("password") or ""
    usuario_obj = Usuario.objects.filter(username=username).first()

    if usuario_obj and usuario_obj.esta_bloqueado:
        return JsonResponse(
            {"error": "Cuenta bloqueada preventivamente por exceso de intentos fallidos."},
            status=429,
        )

    user = authenticate(request, username=username, password=password)
    if user is None:
        if usuario_obj:
            usuario_obj.intentos_fallidos += 1
            if usuario_obj.intentos_fallidos >= MAX_INTENTOS_FALLIDOS:
                usuario_obj.bloqueado_hasta = timezone.now() + timedelta(minutes=MINUTOS_BLOQUEO)
            usuario_obj.save(update_fields=["intentos_fallidos", "bloqueado_hasta"])
        return JsonResponse({"error": "Credenciales inválidas."}, status=401)

    if user.intentos_fallidos or user.bloqueado_hasta:
        user.intentos_fallidos = 0
        user.bloqueado_hasta = None
        user.save(update_fields=["intentos_fallidos", "bloqueado_hasta"])

    access = _emitir_jwt(user, "access", ACCESS_TTL_SECONDS)
    refresh = _emitir_jwt(user, "refresh", REFRESH_TTL_SECONDS)
    return JsonResponse(
        {
            "access": access,
            "refresh": refresh,
            "access_token": access,
            "token_type": "Bearer",
            "expires_in": ACCESS_TTL_SECONDS,
            "username": user.username,
            "rol": user.rol,
            "establecimiento_id": user.establecimiento_id,
        },
        status=200,
    )


@csrf_exempt
@require_POST
def api_refresh(request):
    data = _parse_json(request)
    if data is None or not data.get("refresh"):
        return JsonResponse({"error": "Debe enviar el campo 'refresh'."}, status=400)

    payload = _decodificar_jwt(data["refresh"], expected_type="refresh")
    if not payload:
        return JsonResponse({"error": "Refresh token inválido o expirado."}, status=401)

    user = Usuario.objects.filter(pk=payload.get("user_id"), is_active=True).first()
    if not user:
        return JsonResponse({"error": "Usuario no válido."}, status=401)

    nuevo_access = _emitir_jwt(user, "access", ACCESS_TTL_SECONDS)
    return JsonResponse(
        {"access": nuevo_access, "access_token": nuevo_access, "token_type": "Bearer", "expires_in": ACCESS_TTL_SECONDS},
        status=200,
    )


@require_GET
def api_establecimientos(request):
    centros = list(
        Establecimiento.objects.filter(activo=True).values(
            "id_establecimiento", "nombre", "codigo_deis", "tipo", "direccion",
            "telefono", "horario", "es_urgencia_24h", "sectores_cobertura", "url_mapa"
        )
    )
    return JsonResponse({"establecimientos": centros}, status=200)


@csrf_exempt
@require_POST
def api_crear_solicitud(request):
    data = _parse_json(request)
    if data is None:
        return JsonResponse({"error": "JSON inválido."}, status=400)

    rut = (data.get("rut_solicitante") or "").strip()
    if not validar_rut(rut):
        return JsonResponse({"error": "RUT inválido según regla Módulo 11."}, status=400)

    tipo = (data.get("tipo") or "RECLAMO").upper()
    tipos_validos = {t[0] for t in SolicitudOIRS.TIPOS}
    if tipo not in tipos_validos:
        return JsonResponse({"error": "Tipo de solicitud no permitido."}, status=400)

    hechos = (data.get("hechos") or "").strip()
    nombres = (data.get("nombres") or "").strip()
    apellidos = (data.get("apellidos") or "").strip()
    if len(hechos) < 10 or not nombres or not apellidos:
        return JsonResponse({"error": "Campos obligatorios incompletos (nombres, apellidos, hechos >= 10 chars)."}, status=400)

    centro = Establecimiento.objects.filter(pk=data.get("id_establecimiento"), activo=True).first()
    categoria = CategoriaCausal.objects.filter(pk=data.get("id_categoria"), activa=True).first()
    if not centro or not categoria:
        return JsonResponse({"error": "Establecimiento o categoría causal inexistente."}, status=400)

    fecha_venc = BusinessDaysCalculator().calcular_vencimiento_legal(timezone.localdate(), 15)
    ip_cliente = obtener_ip_cliente(request)
    with transaction.atomic():
        solicitante, _ = Solicitante.objects.update_or_create(
            rut=normalizar_rut(rut),
            defaults={
                "nombres": nombres,
                "apellidos": apellidos,
                "email": (data.get("email") or "").strip() or None,
                "telefono": (data.get("telefono") or "").strip() or None,
            },
        )
        folio = generar_folio_atomico()
        solicitud = SolicitudOIRS.objects.create(
            folio=folio,
            tipo_solicitud=tipo,
            descripcion_hechos=hechos,
            peticion_concreta=(data.get("peticion_concreta") or "").strip(),
            canal_ingreso="WEB",
            fecha_vencimiento_legal=fecha_venc,
            estado_actual="INGRESADO",
            autoriza_notificacion_email=bool(data.get("autoriza_notificacion", True)),
            solicitante=solicitante,
            establecimiento=centro,
            categoria=categoria,
        )
        HistorialEstado.objects.create(
            solicitud=solicitud,
            usuario=None,
            estado_anterior="NUEVO",
            estado_nuevo="INGRESADO",
            observaciones="Ingreso registrado vía API REST.",
            ip_origen=ip_cliente,
        )

    notificar_ingreso_oirs(solicitud)
    return JsonResponse(
        {
            "id_solicitud": solicitud.id_solicitud,
            "folio": solicitud.folio,
            "estado_actual": solicitud.estado_actual,
            "fecha_vencimiento_legal": solicitud.fecha_vencimiento_legal.isoformat(),
        },
        status=201,
    )


@require_GET
def api_consultar_folio(request, folio):
    solicitud = (
        SolicitudOIRS.objects.select_related("establecimiento", "categoria")
        .filter(folio__iexact=folio.strip())
        .first()
    )
    if not solicitud:
        return JsonResponse({"error": "Folio no encontrado."}, status=404)

    sem = BusinessDaysCalculator().estado_semaforo(solicitud.fecha_vencimiento_legal, solicitud.estado_actual)
    return JsonResponse(
        {
            "folio": solicitud.folio,
            "tipo_solicitud": solicitud.tipo_solicitud,
            "establecimiento": solicitud.establecimiento.nombre,
            "causal": solicitud.categoria.nombre_causal,
            "estado_actual": solicitud.estado_actual,
            "fecha_vencimiento_legal": solicitud.fecha_vencimiento_legal.isoformat(),
            "semaforo": sem,
        },
        status=200,
    )


@require_GET
def api_detalle_expediente(request, pk):
    user = _autenticar_api(request)
    if user is None:
        return JsonResponse({"error": "Token Bearer JWT o sesión válida requerida."}, status=401)

    solicitud = (
        SolicitudOIRS.objects.select_related("solicitante", "establecimiento", "categoria")
        .filter(pk=pk)
        .first()
    )
    if not solicitud:
        return JsonResponse({"error": "Expediente no encontrado."}, status=404)

    try:
        verificar_acceso_expediente(user, solicitud)
    except PermissionDenied as exc:
        return JsonResponse({"error": str(exc)}, status=403)

    sem = BusinessDaysCalculator().estado_semaforo(solicitud.fecha_vencimiento_legal, solicitud.estado_actual)
    return JsonResponse(
        {
            "id_solicitud": solicitud.id_solicitud,
            "folio": solicitud.folio,
            "establecimiento": solicitud.establecimiento.nombre,
            "codigo_deis": solicitud.establecimiento.codigo_deis,
            "causal": solicitud.categoria.nombre_causal,
            "solicitante_rut": solicitud.solicitante.rut,
            "estado_actual": solicitud.estado_actual,
            "fecha_vencimiento_legal": solicitud.fecha_vencimiento_legal.isoformat(),
            "semaforo": sem,
        },
        status=200,
    )


@csrf_exempt
@require_POST
def api_registrar_encuesta(request):
    data = _parse_json(request)
    if data is None:
        return JsonResponse({"error": "JSON inválido."}, status=400)

    codigo_deis = (data.get("codigo_deis") or "").strip()
    centro = Establecimiento.objects.filter(codigo_deis=codigo_deis, activo=True).first()
    if not centro:
        return JsonResponse({"error": "Código DEIS inválido."}, status=400)

    canal = (data.get("canal") or "TOTEM_SALA_ESPERA").strip()
    if canal not in ("WEB", "TOTEM_SALA_ESPERA"):
        return JsonResponse({"error": "Canal no permitido."}, status=400)

    ev = data.get("evaluaciones") or {}
    try:
        notas = {
            "trato_usuario": int(ev["trato_usuario"]),
            "tiempo_espera": int(ev["tiempo_espera"]),
            "claridad_indicaciones": int(ev["claridad_indicaciones"]),
            "higiene_recinto": int(ev["higiene_recinto"]),
        }
        if any(v < 1 or v > 5 for v in notas.values()):
            raise ValueError("Rango fuera de 1..5")
    except (KeyError, TypeError, ValueError):
        return JsonResponse({"error": "Las 4 dimensiones de evaluación deben ser enteros entre 1 y 5."}, status=400)

    try:
        inserted_id = registrar_encuesta_anonima(
            codigo_deis=centro.codigo_deis,
            establecimiento=centro.nombre,
            canal=canal,
            notas=notas,
            comentario=data.get("comentario_opcional"),
        )
    except PyMongoError as exc:
        return JsonResponse({"error": f"Error de persistencia NoSQL: {exc}"}, status=500)

    return JsonResponse({"status": "created", "id": str(inserted_id), "anonimo": True}, status=201)


@require_GET
def api_dashboard_metricas(request):
    user = _autenticar_api(request)
    if user is None:
        return JsonResponse({"error": "Autenticación JWT requerida."}, status=401)

    try:
        verificar_acceso_oirs(user)
    except PermissionDenied as exc:
        return JsonResponse({"error": str(exc)}, status=403)

    data = _construir_datos_dashboard(user)
    return JsonResponse(data, status=200)