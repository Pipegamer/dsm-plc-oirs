r"""
Prueba de carga y estrés concurrente sobre la aplicación real DSM Padre Las Casas.
Uso:
  1) En una terminal: python manage.py runserver --noreload
  2) En otra terminal: python scripts\stress_test.py --users 30 --requests 300
"""
import argparse
import json
import statistics
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from pymongo import MongoClient
import os
from dotenv import load_dotenv

load_dotenv()


def ejecutar_peticion(base_url: str, idx: int):
    t0 = time.perf_counter()
    # 70% escritura de encuestas anónimas en MongoDB, 30% consulta de establecimientos PostgreSQL
    if idx % 10 < 7:
        url = f"{base_url}/api/satisfaccion/encuesta/"
        payload = json.dumps({
            "codigo_deis": "DEIS-102" if idx % 2 == 0 else "DEIS-103",
            "canal": "TOTEM_SALA_ESPERA",
            "evaluaciones": {
                "trato_usuario": 5,
                "tiempo_espera": 4,
                "claridad_indicaciones": 5,
                "higiene_recinto": 4,
            },
            "comentario_opcional": "[STRESS-TEST]",
        }).encode("utf-8")
        req = Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
        endpoint = "POST /api/satisfaccion/encuesta/"
        expected_code = 201
    else:
        url = f"{base_url}/api/establecimientos/"
        req = Request(url, method="GET")
        endpoint = "GET /api/establecimientos/"
        expected_code = 200

    try:
        with urlopen(req, timeout=10) as resp:
            code = resp.status
            resp.read()
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return endpoint, code == expected_code, code, elapsed_ms
    except HTTPError as e:
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return endpoint, False, e.code, elapsed_ms
    except URLError:
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return endpoint, False, 0, elapsed_ms


def percentile(sorted_vals, p):
    if not sorted_vals:
        return 0.0
    k = int(round((len(sorted_vals) - 1) * p))
    return sorted_vals[k]


def main():
    parser = argparse.ArgumentParser(description="Prueba de carga/estrés DSM Padre Las Casas")
    parser.add_argument("--url", default="http://127.0.0.1:8000", help="URL base del servidor Django")
    parser.add_argument("--users", type=int, default=30, help="Hilos/usuarios concurrentes")
    parser.add_argument("--requests", type=int, default=300, help="Total de peticiones")
    parser.add_argument("--keep-data", action="store_true", help="No limpiar encuestas [STRESS-TEST] al finalizar")
    args = parser.parse_args()

    print(f"Iniciando prueba de estrés: {args.requests} peticiones con {args.users} usuarios concurrentes -> {args.url}")
    inicio = time.perf_counter()
    resultados = []

    with ThreadPoolExecutor(max_workers=args.users) as pool:
        futuros = [pool.submit(ejecutar_peticion, args.url, i) for i in range(args.requests)]
        for f in as_completed(futuros):
            resultados.append(f.result())

    duracion_s = time.perf_counter() - inicio
    exitosas = [r for r in resultados if r[1]]
    fallidas = [r for r in resultados if not r[1]]
    latencias = sorted(r[3] for r in resultados)

    print("\n================ RESULTADOS PRUEBA DE ESTRES ================")
    print(f"Total peticiones (Samples): {len(resultados)}")
    print(f"Exitosas:                   {len(exitosas)}")
    print(f"Fallidas:                   {len(fallidas)} ({(len(fallidas)/len(resultados))*100:.2f}%)")
    print(f"Duración total:             {duracion_s:.2f} s")
    print(f"Throughput:                 {len(resultados)/duracion_s:.2f} req/s")
    print(f"Latencia Promedio:          {statistics.mean(latencias):.2f} ms")
    print(f"Mediana (P50):              {percentile(latencias, 0.50):.2f} ms")
    print(f"Percentil 90 (P90):         {percentile(latencias, 0.90):.2f} ms")
    print(f"Percentil 95 (P95):         {percentile(latencias, 0.95):.2f} ms")
    print(f"Latencia Máxima:            {max(latencias):.2f} ms")
    print("Umbral RNF-02 (< 2500 ms):  " + ("CUMPLIDO" if percentile(latencias, 0.95) < 2500 else "EXCEDIDO"))
    print("=============================================================\n")

    if not args.keep_data:
        client = MongoClient(os.getenv("MONGO_URI", "mongodb://127.0.0.1:27017/"), serverSelectionTimeoutMS=3000)
        db = client[os.getenv("MONGO_DB_NAME", "dsm_satisfaccion_db")]
        borrados = db[os.getenv("MONGO_COLLECTION", "encuestas_anonimas")].delete_many(
            {"comentario_opcional": "[STRESS-TEST]"}
        ).deleted_count
        print(f"Limpieza automática completada: {borrados} encuestas sintéticas [STRESS-TEST] eliminadas de MongoDB.")


if __name__ == "__main__":
    main()