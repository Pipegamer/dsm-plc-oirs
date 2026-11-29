# dsm-plc-oirs

## Validación cruzada de instalación y verificación de pruebas

- **Validación en copia limpia (Fernando Pailahueque):** Verificada la instalación desde cero sobre entorno Windows con Python 3.14, PostgreSQL 17 y MongoDB. Se confirmó la necesidad de crear la base de datos `dsm_oirs_db` limpia previo a `migrate`, mantener codificación UTF-8 en `requirements.txt` y ejecutar `collectstatic` para el servicio de archivos estáticos vía WhiteNoise bajo `waitress-serve`.
- **Verificación de calidad:** Suite automatizada `python manage.py test oirs -v 2` (15/15 pruebas `OK`) y prueba de carga/estrés `scripts/stress_test.py --users 100 --requests 600` (P95 `550,15 ms`, `340,95 req/s`, `0,00 %` fallos).
