from datetime import date, datetime, timezone
from django.conf import settings
from pymongo import MongoClient, ASCENDING, DESCENDING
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


def get_mongo_collection():
    client = MongoClient(settings.MONGO_URI, serverSelectionTimeoutMS=3000)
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


def metricas_por_establecimiento(
    codigo_deis: str | None = None,
    fecha_desde: date | None = None,
    fecha_hasta: date | None = None,
) -> list[dict]:
    _, col = get_mongo_collection()
    match_stage = {}
    if codigo_deis:
        match_stage["codigo_deis"] = codigo_deis

    ts_filter = {}
    if fecha_desde:
        ts_filter["$gte"] = datetime(fecha_desde.year, fecha_desde.month, fecha_desde.day, 0, 0, 0, tzinfo=timezone.utc)
    if fecha_hasta:
        ts_filter["$lte"] = datetime(fecha_hasta.year, fecha_hasta.month, fecha_hasta.day, 23, 59, 59, tzinfo=timezone.utc)
    if ts_filter:
        match_stage["timestamp"] = ts_filter

    pipeline = []
    if match_stage:
        pipeline.append({"$match": match_stage})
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