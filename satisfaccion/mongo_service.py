from datetime import date, datetime, time, timezone
import threading

from django.conf import settings
from pymongo import ASCENDING, DESCENDING, MongoClient
from pymongo.errors import CollectionInvalid

ENCUESTA_SCHEMA = {
    "$jsonSchema": {
        "bsonType": "object",
        "required": ["codigo_deis", "establecimiento", "canal", "timestamp", "evaluaciones", "escala_promedio"],
        "additionalProperties": False,
        "properties": {
            "_id": {"bsonType": "objectId"},
            "codigo_deis": {"bsonType": "string"},
            "establecimiento": {"bsonType": "string"},
            "canal": {"enum": ["WEB", "TOTEM_SALA_ESPERA"]},
            "timestamp": {"bsonType": "date"},
            "evaluaciones": {
                "bsonType": "object",
                "required": ["trato_usuario", "tiempo_espera", "claridad_indicaciones", "higiene_recinto"],
                "additionalProperties": False,
                "properties": {
                    "trato_usuario": {"bsonType": "int", "minimum": 1, "maximum": 5},
                    "tiempo_espera": {"bsonType": "int", "minimum": 1, "maximum": 5},
                    "claridad_indicaciones": {"bsonType": "int", "minimum": 1, "maximum": 5},
                    "higiene_recinto": {"bsonType": "int", "minimum": 1, "maximum": 5},
                },
            },
            "escala_promedio": {"bsonType": "double"},
            "comentario_opcional": {"bsonType": ["string", "null"], "maxLength": 300},
        },
    }
}

_MONGO_CLIENTS = {}
_MONGO_LOCK = threading.Lock()


def _get_client():
    uri = settings.MONGO_URI
    client = _MONGO_CLIENTS.get(uri)
    if client is None:
        with _MONGO_LOCK:
            client = _MONGO_CLIENTS.get(uri)
            if client is None:
                client = MongoClient(uri, maxPoolSize=100, serverSelectionTimeoutMS=3000)
                _MONGO_CLIENTS[uri] = client
    return client


def get_mongo_collection():
    client = _get_client()
    db = client[settings.MONGO_DB_NAME]
    return db, db[settings.MONGO_COLLECTION]


def inicializar_coleccion_mongodb():
    db, col = get_mongo_collection()
    try:
        db.create_collection(settings.MONGO_COLLECTION, validator=ENCUESTA_SCHEMA)
    except CollectionInvalid:
        db.command("collMod", settings.MONGO_COLLECTION, validator=ENCUESTA_SCHEMA)
    col.create_index([("codigo_deis", ASCENDING), ("timestamp", DESCENDING)])
    col.create_index([("canal", ASCENDING)])
    return col


def registrar_encuesta_anonima(codigo_deis: str, establecimiento: str, canal: str, notas: dict, comentario: str | None = None):
    """Inserta encuesta estrictamente anónima (additionalProperties: False impide RUT o IP)."""
    _, col = get_mongo_collection()
    trato = int(notas["trato_usuario"])
    espera = int(notas["tiempo_espera"])
    claridad = int(notas["claridad_indicaciones"])
    higiene = int(notas["higiene_recinto"])
    promedio = round((trato + espera + claridad + higiene) / 4.0, 2)

    documento = {
        "codigo_deis": str(codigo_deis),
        "establecimiento": str(establecimiento),
        "canal": canal,
        "timestamp": datetime.now(timezone.utc),
        "evaluaciones": {
            "trato_usuario": trato,
            "tiempo_espera": espera,
            "claridad_indicaciones": claridad,
            "higiene_recinto": higiene,
        },
        "escala_promedio": float(promedio),
        "comentario_opcional": (comentario or "").strip()[:300] or None,
    }
    return col.insert_one(documento).inserted_id


def _normalizar_fecha(valor, fin_dia: bool = False):
    if valor is None:
        return None
    if isinstance(valor, str):
        valor = valor.strip()
        if not valor:
            return None
        try:
            valor = date.fromisoformat(valor[:10])
        except ValueError:
            return None
    if isinstance(valor, datetime):
        return valor if valor.tzinfo else valor.replace(tzinfo=timezone.utc)
    if isinstance(valor, date):
        hora = time(23, 59, 59, 999999) if fin_dia else time(0, 0, 0)
        return datetime.combine(valor, hora, tzinfo=timezone.utc)
    return None


def metricas_por_establecimiento(
    codigo_deis: str | None = None,
    fecha_desde=None,
    fecha_hasta=None,
) -> list[dict]:
    _, col = get_mongo_collection()
    match_filter = {}
    if codigo_deis:
        match_filter["codigo_deis"] = codigo_deis

    dt_desde = _normalizar_fecha(fecha_desde, fin_dia=False)
    dt_hasta = _normalizar_fecha(fecha_hasta, fin_dia=True)
    if dt_desde or dt_hasta:
        rango = {}
        if dt_desde:
            rango["$gte"] = dt_desde
        if dt_hasta:
            rango["$lte"] = dt_hasta
        match_filter["timestamp"] = rango

    pipeline = []
    if match_filter:
        pipeline.append({"$match": match_filter})
    pipeline.extend([
        {
            "$group": {
                "_id": "$codigo_deis",
                "establecimiento": {"$first": "$establecimiento"},
                "total_evaluaciones": {"$sum": 1},
                "prom_trato": {"$avg": "$evaluaciones.trato_usuario"},
                "prom_espera": {"$avg": "$evaluaciones.tiempo_espera"},
                "prom_claridad": {"$avg": "$evaluaciones.claridad_indicaciones"},
                "prom_higiene": {"$avg": "$evaluaciones.higiene_recinto"},
                "satisfaccion_neta": {"$avg": "$escala_promedio"},
            }
        },
        {
            "$project": {
                "_id": 0,
                "codigo_deis": "$_id",
                "establecimiento": 1,
                "total_evaluaciones": 1,
                "prom_trato": {"$round": ["$prom_trato", 2]},
                "prom_espera": {"$round": ["$prom_espera", 2]},
                "prom_claridad": {"$round": ["$prom_claridad", 2]},
                "prom_higiene": {"$round": ["$prom_higiene", 2]},
                "satisfaccion_neta": {"$round": ["$satisfaccion_neta", 2]},
            }
        },
        {"$sort": {"satisfaccion_neta": -1}},
    ])
    return list(col.aggregate(pipeline))