# Cómo incorporar matrícula, investigación y acreditación

Estado: **no incorporados** (no se han recibido sus archivos). La infraestructura de documentos (PDF/Word) sí está lista y probada.

## Lo que necesito de cada dominio
1. Un archivo de ejemplo real y validado (Excel/CSV con hoja y encabezados definitivos, o el PDF/Word).
2. Qué preguntas debe poder responder (3–5 ejemplos) y qué cifras son «oficiales» (definición de cada métrica).
3. Reglas de limpieza conocidas (campos que vienen vacíos, códigos, nombres que cambian entre periodos).
4. Si trae datos personales: qué se puede mostrar y a quién.

## Pasos técnicos (≈ medio día por dominio con archivo en mano)
1. **Ingesta**: añadir un lector en `backend/app/data/` (mismo patrón que `ingest.py`: hash/versión, limpieza determinista, tabla propia en DuckDB, hallazgos en `calidad`).
2. **Catálogo**: registrar dimensiones y métricas del dominio en `catalog.py` (SQL fijo; el LLM solo elige claves).
3. **Herramientas**: parametrizar `query_metric` / `compare_periods` con el dominio (o crear herramientas gemelas) manteniendo las puertas de validación.
4. **Agente**: ampliar glosario y catálogo compacto (respetando las cuotas de contexto) y las palabras clave del enrutador.
5. **Entregables**: añadir bloques del dominio a `deliver/datasets.py`.
6. **Pruebas** con las preguntas de aceptación de ese dominio.

## Documentos PDF/Word (ya disponible)
Colocar los archivos en `data/inbox/`; se indexan al arrancar (`python -m backend.app.docs.ingest_docs` también los procesa). Los PDF escaneados (sin texto) se rechazan con una alerta en el informe de calidad: requieren OCR previo.
