# PLAN POR FASES — Panel de gestión y reportes (Indoamérica)

Referencia: [SPEC.md](SPEC.md). Cada fase termina en algo ejecutable y verificable. Las fases 1–4 forman el núcleo; no se avanza si los criterios de salida de la fase anterior no se cumplen.

## Fase 0 — Cimientos y diagnóstico del servidor
- Estructura del repo (backend FastAPI, frontend React, `data/inbox`, `config`), `.env` con `LLM_URL`, `MODEL`, `MAX_CONTEXT=8132`.
- Script de diagnóstico del servidor Qwen (<servidor-vllm>:8000): lista de modelos, **prueba de tool calling nativo**, **prueba de prefix caching** (latencia con prefijo repetido), latencia y límite real de contexto.
- Decisión registrada: tool calling nativo o protocolo JSON propio; con o sin prefix caching.
- *Salida*: informe de diagnóstico y cliente LLM funcionando con streaming.

## Fase 1 — Ingesta y catálogo de datos
- Ingestor de `data/inbox`: detección de archivos, hash/versión, limpieza (columnas vacías, codificación de `RELACION_IES`, nulos como "SIN DATO").
- Almacén DuckDB/SQLite con las matrices A26 y B25; catálogo de periodos, sedes, carreras, dimensiones y métricas.
- Tabla de alias de carreras (se piden las equivalencias al usuario aquí).
- Informe de calidad de datos.
- *Salida*: consultas SQL correctas sobre docentes, con pruebas automáticas.

## Fase 2 — Herramientas deterministas y puertas de validación
- Herramientas: `resolve_entity`, `query_metric`, `compare_periods`, `get_person` (nominal, con auditoría).
- Puertas de validación en código y pipeline de traza (§6.5): hallazgos, riesgo, estados ejecutado/omitido/detenido.
- Almacén de `result_id` y caché de resultados por versión de datos.
- *Salida*: preguntas de ejemplo (§4.3) resueltas por código, con trazas y negativas controladas.

## Fase 3 — Agente con control de contexto
- `ContextBudgeter` (8132 tokens), enrutador de intención, herramientas dinámicas (máx. 3), memoria de sesión y resumen rodante, orden estable del prompt.
- Verificadores post-respuesta (cifras, citas, entidades, privacidad).
- Panel de métricas de tokens y caché.
- *Salida*: el chat responde en texto con citas, nunca excede la ventana, y bloquea cifras no verificadas.

## Fase 4 — Interfaz de chat y A2UI
- Frontend React con paleta institucional, streaming, historial persistente (SQLite) y pantalla de nombre/cargo del usuario.
- Renderizador A2UI: barras, líneas, pastel, tablas interactivas, controles (filtros, botones).
- Generación de A2UI por plantilla desde `result_id`; validación de esquema.
- Menú colapsable "Traza de revisión" en cada respuesta.
- *Salida*: preguntas de ejemplo resueltas con gráficos y trazas en el chat.

## Fase 5 — Entregables
- Word con la plantilla FOR-INF-2.0-0011 (destinatario = usuario de la sesión, autonumeración).
- Excel y PowerPoint con diseño propio (#3A1467 / #F47220, logo).
- Flujo de presentaciones: esquema propuesto → ajuste del usuario → generación por diapositiva.
- Verificación de entregables (secciones obligatorias, marcadores, cifras, fuentes) con traza.
- *Salida*: informe, libro y presentación de un tema de docentes generados y comprobados.

## Fase 6 — Panel de auditoría
- Pantalla aparte: historial de trazas con filtros, registro de actividad, matriz de riesgo, consultas nominales, fallos de verificación, métricas de contexto/caché.
- *Salida*: toda traza y consulta nominal consultable y enlazada a su conversación.

## Fase 7 — Documentos (PDF/Word) y nuevos dominios
- Ingesta de PDF/Word, fragmentación, RAG acotado (top-3), resúmenes precalculados, citas por página.
- Incorporar matrícula, investigación y acreditación cuando lleguen los archivos.
- *Salida*: preguntas sobre documentos respondidas con citas dentro del presupuesto de contexto.

## Fase 8 — Pruebas, endurecimiento y entrega MVP
- Batería de preguntas de aceptación (con y sin dato, entradas inválidas), pruebas de desbordamiento de contexto, y de carga con varios usuarios contra el servidor Qwen.
- Manual de operación (cómo cargar archivos, arrancar, interpretar la traza).
- *Salida*: MVP local estable.

## Pendientes del usuario
- Fase 0: nada (se valida con el servidor).
- Fase 1: equivalencias de carreras entre periodos.
- Fase 5: logo en alta resolución.
- Fase 7: documentación adicional.
