# Registro de avances — Panel de gestión y reportes (Indoamérica)

Se actualiza al cerrar cada tarea/fase. Referencias: [SPEC.md](SPEC.md) · [PLAN.md](PLAN.md)

## Estado por fase
| Fase | Estado |
|---|---|
| 0 Cimientos y diagnóstico | ✅ Completada (2026-12-09) |
| 1 Ingesta y catálogo | ✅ Completada (2026-12-09), pendiente alias de carreras del usuario |
| 2 Herramientas y puertas | ✅ Completada (2026-12-09) |
| 3 Agente y contexto | ✅ Completada (2026-12-09) |
| 4 Interfaz y A2UI | ✅ Completada (2026-12-09) |
| 5 Entregables | ⏳ Siguiente |
| 6–8 | Pendientes |

## Bitácora
### 2026-12-09 — Fase 0
- Estructura creada: `backend/app` (config, `llm/client.py`), `scripts/`, `data/inbox/`, `docs/`, `frontend/`, `requirements.txt`, `.env` / `.env.example`, `.gitignore`.
- `backend/app/config.py`: lee `.env` (LLM_URL, LLM_MODEL, LLM_API_KEY, MAX_CONTEXT=8132).
- `backend/app/llm/client.py`: cliente OpenAI-compatible con `chat`, `stream_chat`, thinking apagado por defecto, `strip_think`.
- `scripts/diagnose_llm.py` ejecutado contra <servidor-vllm>:8000. Informe: [docs/DIAGNOSTICO_LLM.md](docs/DIAGNOSTICO_LLM.md).
- **Hallazgos / decisiones**
  - Modelo `Qwen/Qwen3-8B-AWQ` disponible; chat y streaming OK (primer token ≈1 s).
  - **Tool calling nativo: NO** (falta `--enable-auto-tool-choice`) → se usa **protocolo JSON propio con validación** (SPEC §6.4).
  - **Prefix caching: probable activo** (latencia 0.58 s → 0.24 s con prefijo repetido) → mantener orden estable del prompt.
  - Límite real del servidor: `max_model_len = 8192` (el diseño usa 8132 por margen).
- Nota: `datos.zip` (matrices A26/B25) está en la raíz; se extrae en Fase 1 a una carpeta propia.

### 2026-12-09 — Fase 1
- `backend/app/data/ingest.py`: ingestor de `data/inbox` (hash SHA-256, versión por periodo, idempotente, rechaza archivos inválidos). Limpieza: columnas vacías descartadas, `RELACIÓN`/`DISEÑO` con codificación reparada, nulos → `SIN DATO`, periodo con orden cronológico (B25 < A26).
- DuckDB en `data/store/panel.duckdb`: `docentes` (sin datos personales), `personas` (cédula, correo, nombres; separada para consultas nominales), `fuentes`, `periodos`, `calidad`, `alias_carreras`.
- `catalog.py`: dimensiones, 12 métricas (SQL fijo, el LLM solo elige la clave) y `version_datos` (huella para caché).
- `quality.py` → [docs/CALIDAD_DATOS.md](docs/CALIDAD_DATOS.md). Cargados A26=641 y B25=580 filas; categoría sin dato 12/18 (coincide con SPEC).
- `config/alias_carreras.csv` (vacío, editable) y `tests/test_ingest.py`: **9 pruebas pasan**.
- **Hallazgos nuevos**: 1 fila de B25 sin carrera (→ SIN DATO); carreras en un solo periodo: ADMINISTRACION DE EMPRESAS Y NEGOCIOS, MAESTRIA EN DESARROLLO TEMPRANO Y EDUCACION INFANTIL (solo A26); DISEÑO DIGITAL Y MULTIMEDIA, DISEÑO GRAFICO, MAESTRIA EN ARQUITECTURA Y HABITAT SOSTENIBLE, CIBERSEGURIDAD, DERECHO, EDUCACION (solo B25). El ejemplo PSICOLOGIA del SPEC no aparece en estos archivos.
- **Decisión confirmada por el usuario**: calificación 0 = **sin evaluar** (~60 % de las de investigación/gestión). Se conservan en los datos y los promedios las excluyen; la métrica, la traza, los entregables y el informe de calidad lo indican.
- Datos extraídos de `datos.zip` en `datos_extraidos/` (ignorada por git); copiados a `data/inbox/`.

### 2026-12-09 — Fase 2
- `backend/app/tools/trace.py`: traza Entrada → Verificación → Consulta → Hallazgos → Salida; estados ejecutado/omitido/detenido, riesgo, evidencia; resultado Lista / Detenida / Sin dato; balance.
- `tools/store.py` (SQLite `data/store/app.sqlite`): `result_id`, caché por hash(herramienta+args+versión de datos), detección de resultado desactualizado, trazas persistidas, `auditoria_nominal`.
- `tools/core.py`: `resolve_entity`, `query_metric` (métrica + hasta 2 agrupaciones + filtros + % ), `compare_periods` (diferencia y variación; avisa de grupos sin dato en un periodo), `get_person` (nominal: sin cédula ni correo, ≥4 letras, ambigüedad → detiene, siempre audita). Argumentos validados con Pydantic; periodos/sedes/carreras/métricas verificados contra el catálogo con sugerencias; el SQL es fijo (el LLM solo elige claves). Punto de entrada único `run_tool` (herramienta desconocida → respuesta controlada).
- Resumen al LLM acotado a 12 filas + `result_id`; detalle completo queda en el almacén.
- `tests/test_tools.py`: preguntas 1–5 de SPEC §4.3 resueltas por código (pregunta 6 es de Fase 5), puertas, sin dato, caché, PII, auditoría. **22 pruebas pasan en total.**
- Nota: los % de `n_docentes` por grupo pueden sumar >100 si un docente está en varias filas; queda como hallazgo en la traza.

### 2026-12-09 — Fase 3
- `backend/app/agent/`: `tokens.py` (conteo exacto vía `/tokenize` de vLLM, estimación si falla), `budget.py` (ContextBudgeter con cuotas SPEC §6.1, recorte progresivo del historial, guarda de ventana → `ContextoExcedido`), `router.py` (intención en código: charla / datos / reporte / presentación / excel / fuera de alcance; máx. 3 herramientas), `prompts.py`, `memory.py` (estado estructurado + resumen rodante), `verify.py`, `agent.py`.
- **Protocolo de herramientas JSON propio** (el servidor no tiene tool calling nativo): el LLM devuelve `{"tool","args"}` o `{"pregunta"}` con `response_format=json_object`; validado en código, hasta 2 reintentos con el motivo breve del error.
- **Flujo**: puerta previa en código (periodo inexistente → negativa sin LLM; nombre de docente detectado → `get_person` directo) → plan (LLM) → `run_tool` → negativa controlada en código si Detenida/Sin dato → redacción (LLM ve solo el resumen ≤12 filas) → `verify_answer` → si bloquea (cifras/entidades/sin dato) reintenta 1 vez y luego sustituye por texto determinista → fuente y notas añadidas por código.
- **Verificadores** (código): cifras vs. `result_id`, entidades (periodos/MAYÚSCULAS vs. catálogo), sin dato, privacidad (cédula, correo y nombres en consultas no nominales se enmascaran). Fallos en tabla `fallos_verificacion`; métricas por llamada en `metricas_contexto` (tokens por bloque y % de ventana); caché de respuestas por (pregunta normalizada + estado + versión de datos).
- **Prueba real con Qwen**: preguntas 1–5 del SPEC respondidas con cifras correctas; ventana usada 9–25 % por llamada (muy por debajo de 8132). Pregunta con periodo C99 → negativa controlada sin LLM. `scripts/chat_cli.py` para probar en consola.
- `tests/`: **34 pruebas pasan** (router, tokens, presupuesto, memoria, verificadores, agente con LLM simulado).
- **Limitaciones conocidas**: (a) el verificador numérico comprueba que la cifra exista en el resultado, no que esté bien atribuida (ej. en una comparación el modelo mezcló una diferencia con otra fila); la tabla/gráfico de la Fase 4 mostrará siempre los datos exactos al lado del texto. (b) La orden de prompt es sistema+catálogo → herramientas → memoria → historial (catálogo antes que herramientas para mejorar el prefijo cacheable; difiere levemente del orden del SPEC). (c) «titulares» se reporta por categoría, sin sumar principal+agregado+auxiliar.

### 2026-12-09 — Fase 4
- `backend/app/a2ui.py`: A2UI **por plantilla desde el `result_id`** (el LLM no escribe UI). Catálogo con esquema Pydantic: `chart` (barras/líneas/pastel), `table`, `kpi`, `controls` (selectores periodo/sede + botones Excel/informe/presentación, aún deshabilitados). El tipo de gráfico lo elige el código (periodo → línea, ≤7 categorías con conteo → pastel, comparación → barras B25 vs A26, resto → barras). Validación de esquema y de coherencia: series, KPI y tabla deben coincidir con el resultado; si falla, se omite el gráfico y queda el texto.
- `backend/app/api.py` (FastAPI): `POST /api/chat` (SSE: meta → status → text → a2ui → done; el texto se emite en streaming **después** de verificarse), `POST /api/rerun` (controles sin LLM), `GET /api/conversations[/id]`, `GET /api/catalog`, `GET /api/health`; sirve `frontend/dist`. Persistencia SQLite: `conversaciones` (con memoria del agente restaurable) y `mensajes` (texto, A2UI, traza, métricas). Reabrir una conversación marca respuestas con cifras de una versión de datos anterior.
- Frontend React + Vite (`frontend/`): paleta #3A1467/#F47220, pantalla de nombre y cargo (localStorage), lista de conversaciones, chat con streaming, renderizador A2UI propio en SVG (sin dependencias de gráficos), tabla con orden/filtro/paginación, selectores que recalculan sin LLM, **menú colapsable «Traza de revisión»** (red de evidencias, pasos, hallazgos, métricas de contexto).
- `run.ps1` arranca todo en http://127.0.0.1:8000. En desarrollo: `uvicorn` + `npm run dev` (proxy a :8000).
- Verificado en el navegador integrado: pregunta de comparación → texto + gráfico + tabla + controles + traza; el selector Sede=QUITO recalculó sin LLM (111/116 y 85/87).
- Pruebas: `tests/test_api.py` (SSE, persistencia, negativa sin A2UI, rerun, variantes y validación A2UI). **38 pruebas pasan.**
- **Pendientes/limitaciones**: tras cambiar un selector, el texto del mensaje sigue describiendo la consulta original (la tabla y el gráfico sí se actualizan); el logo no está en el repo (se usa texto de marca; llega en Fase 5 en alta resolución); paginación del servidor no implementada (las tablas llevan hasta 100 filas completas, suficiente para el MVP).

### 2026-12-09 — Fase 6
- `backend/app/audit.py` + rutas `GET /api/audit/{summary,traces,traces/{id},nominal,verifications,context,activity}` (solo lectura, filtros por fecha, estado, riesgo, herramienta y texto; paginadas).
- Las trazas ahora registran **duración (ms)**; los entregables (`build_*`) también persisten su traza. Nuevos eventos en `metricas_contexto`: `cache_respuesta` y `resumen_rodante`.
- **Pantalla aparte** (menú «Panel de auditoría», `#/auditoria`), 6 pestañas: **Resumen** (balance de trazas/estados/pasos, % resueltas, alertas, aciertos de caché, **matriz de riesgo** herramienta × nivel con mapa de calor, tiempos por herramienta), **Trazas** (filtros + detalle con la misma traza colapsable), **Actividad** (registro cronológico unificado con tiempos), **Consultas nominales** (consulta, id interno, campos entregados; sin cédula ni correo), **Verificaciones** (fallos por verificador) y **Contexto y caché** (uso de la ventana por fase, tokens por bloque, recortes, aciertos de caché, resúmenes rodantes).
- **Cada traza enlaza a su conversación** (`#/c/<id>` la abre en el chat).
- `tests/test_audit.py` (3 pruebas): filtros, detalle y enlace, balance coherente, matriz, consulta nominal sin PII, caché y métricas de contexto. **50 pruebas pasan.** Verificado en el navegador (resumen, filtro por estado, traza detallada, enlace a conversación).
- **Pendientes/limitaciones**: el panel no tiene control de acceso (el MVP no tiene login; roles quedan para la fase 2 del SPEC); la base `data/store/app.sqlite` contiene trazas de mis pruebas manuales (conversaciones `cli`, `x`, etc.): es dato de desarrollo y puede borrarse antes de producción; las pruebas automáticas usan bases temporales y no la afectan.

### 2026-12-09 — Fase 7
- `backend/app/docs/`: `extract.py` (PDF por página con PyMuPDF; Word por saltos de página, **paginación aproximada marcada con «~»**), `chunk.py` (fragmentos de ~650 caracteres ≈ 250 tokens, sin cruzar páginas, con sección detectada), `ingest_docs.py` (hash/versión, idempotente, rechaza archivos inválidos y **PDF escaneados sin texto** con alerta en calidad; **resúmenes extractivos precalculados** por documento y sección), `search.py`.
- **Búsqueda híbrida acotada**: BM25 (con normalización de acentos y raíces) + similitud TF-IDF de trigramas de caracteres, fusión 0.6/0.4, **máximo 3 fragmentos**, corte por relevancia relativa, compresión extractiva por consulta y umbral mínimo de evidencia (si nada responde → «Sin dato» sin pasar por el LLM). Nota: no hay modelo de embeddings semánticos disponible (el servidor solo sirve Qwen); la parte densa es de n-gramas y está aislada en `puntuar_denso` para cambiarla por embeddings reales.
- Herramientas `search_documents` y `summarize_document` con puertas (consulta mínima, documento inexistente → sugerencias, sin documentos → sin dato), trazas, caché por versión, `result_id`. La versión de datos ahora incluye los hashes de los documentos (invalida cachés al cambiar un archivo). Tablas DuckDB: `documentos`, `fragmentos`, `secciones`.
- Agente: nueva intención `documentos` (reglamento, norma, pdf, «según el documento», página…), redacción con prompt propio, **verificación de cifras y entidades contra los fragmentos entregados**, respaldo determinista con citas literales, **cita `archivo, pág. N` añadida por código**. A2UI: tabla «Fragmentos citados».
- Presupuesto: 3 fragmentos comprimidos < 700 tokens (cuota de resultados 1500); llamada de respuesta ≈ 11–13 % de la ventana.
- `tests/test_docs.py` (10 pruebas con PDF y Word generados en carpeta temporal): extracción, ingesta/versionado, top-3 con página, robustez a acentos/plurales, sin dato, puertas, resumen, caché y presupuesto, agente con cita y bloqueo de cifra inventada, A2UI. **60 pruebas pasan en total.** Probado con Qwen real sobre un reglamento de ejemplo: respuestas con cita de página correcta.
- **No incorporados**: matrícula, investigación y acreditación (no se han recibido archivos). Guía en [docs/NUEVOS_DOMINIOS.md](docs/NUEVOS_DOMINIOS.md) con lo necesario de cada dominio.
- **Limitaciones**: la prueba usó documentos sintéticos (no hay PDF/Word reales de la universidad en el proyecto); la similitud densa es léxica, no semántica; sin OCR; la página de Word es aproximada.

### 2026-12-09 — Fase 8
- **Endurecimiento**: reintento con contexto reducido ante error 400 de longitud; servidor del modelo caído → mensaje amable (`LLMNoDisponible`); cupo de turnos simultáneos hacia Qwen (`MAX_CONCURRENT`, por defecto 4) con aviso «en cola»; un turno a la vez por conversación; límite de mensaje (`MAX_MESSAGE_CHARS`=4000 → HTTP 413); SQLite con WAL y una conexión por hilo; sin transacciones abiertas durante la llamada al LLM (bug de «database is locked» hallado por las pruebas); tope de agentes en memoria (memoria restaurable desde SQLite); `/api/health?deep=1` comprueba el servidor del modelo; `STORE_DIR` configurable.
- **Batería de aceptación con Qwen real** (`scripts/acceptance.py` → [docs/ACEPTACION.md](docs/ACEPTACION.md)): 25 casos (preguntas del SPEC, memoria, sin dato, entradas inválidas, seguridad/privacidad, documentos, entregables) + conversación de 14 turnos (ventana máx. 29.8 %). **Primera corrida 22/25; segunda 25/25** tras corregir tres defectos reales: (1) el modelo enviaba varios valores en un solo texto («TITULAR PRINCIPAL,TITULAR AGREGADO,…») y la consulta se detenía; (2) «informe de Astronomía» generaba el informe institucional en vez de rechazar la carrera inexistente; (3) `resolve_entity` respondía «Sugerencias:» vacío si no había parecidos.
- **Prueba de carga** (`scripts/load_test.py` → [docs/PRUEBA_CARGA.md](docs/PRUEBA_CARGA.md)), usuarios simultáneos con preguntas distintas en cada turno (sin caché): 1→p50 4.2 s; 4→p50 4.8 s; 8→p50 10.3 s; 12→p50 17.4 s, p95 21.6 s. **0 errores en 75 turnos.** El rendimiento se satura en ≈ 38–42 turnos/min con cupo 4: más usuarios solo alargan la cola. *Una primera corrida con preguntas repetidas dio resultados engañosos por la caché de respuestas y se descartó.*
- **Respuesta a la pregunta abierta «¿cuántos usuarios simultáneos?»**: con el cupo actual, hasta ≈ 4 usuarios consultando a la vez responden en < 7 s; hasta ≈ 8 en ≈ 10–13 s; con 12 ≈ 20 s. Si se esperan más, conviene subir `MAX_CONCURRENT` solo tras confirmar que el servidor vLLM tiene capacidad (no se probó otro valor).
- **Manual**: [docs/MANUAL_OPERACION.md](docs/MANUAL_OPERACION.md) (instalación, configuración, arranque, carga de archivos, lectura de la traza, auditoría, datos personales, copias de seguridad, problemas frecuentes, pruebas).
- **Pruebas automáticas**: `tests/test_hardening.py` (desbordamiento, servidor caído, inyecciones, concurrencia con 10 usuarios, límites, regresiones). **71 pruebas pasan.**
- **Pendientes del MVP** (actualizado): matrícula/investigación/acreditación (el usuario los entregará más adelante), control de acceso/roles (fase 2 del SPEC), embeddings semánticos reales para documentos, texto del mensaje tras usar los selectores. *Resueltos después de esta fase*: equivalencias de carreras, calificación 0 = sin evaluar y aviso de consultas nominales (ver más abajo).

### 2026-12-09 — Equivalencias de carreras (confirmadas por el usuario)
- `config/alias_carreras.csv` ahora tiene 4 alias confirmados: ADMINISTRACION DE EMPRESAS Y NEGOCIOS → ADMINISTRACION DE EMPRESAS (nombre actualizado); MAESTRIA EN EDUCACION → MAESTRIA EN DESARROLLO TEMPRANO Y EDUCACION INFANTIL (rediseño); DISEÑO GRAFICO y DISEÑO DIGITAL Y MULTIMEDIA → DISEÑO DE MEDIOS INTERACTIVOS (reestructuración de malla). El nombre canónico es el vigente en A26.
- Efecto verificado: ADMINISTRACION DE EMPRESAS 11 → 14 docentes (B25 → A26), DISEÑO DE MEDIOS INTERACTIVOS 12 → 12, MAESTRIA EN DESARROLLO TEMPRANO… 3 → 4; las comparaciones por carrera ya no marcan esos grupos como parciales.
- Sin alias, por decisión del usuario: MAESTRIA EN DERECHO (se ignora, sin relación en los datos) y la fila de B25 sin carrera (`SIN DATO`, ya no genera alerta de equivalencia).
- **Aclarado por el usuario**: MAESTRIA EN ARQUITECTURA Y HABITAT SOSTENIBLE (4 docentes) y MAESTRIA EN CIBERSEGURIDAD (1) sí están en B25 y no en A26; se dejan **sin alias** tal cual. Las comparaciones las muestran como «sin dato» en A26.
- Nueva prueba que valida los alias reales (`tests/test_ingest.py`). **72 pruebas pasan.**

### 2026-12-09 — Decisiones del usuario y ajuste de documentos
- **Consultas nominales**: no se requiere ningún aviso adicional al registro de auditoría (pregunta abierta nº 3 del SPEC cerrada).
- **Nuevos dominios**: matrícula, investigación y acreditación se incorporarán cuando el usuario entregue los archivos; mientras tanto se avanza con docentes (guía en `docs/NUEVOS_DOMINIOS.md`).
- **Documentos institucionales reales**: tendrán el formato del informe general FOR-INF-2.0-0011 (el mismo de la plantilla). Se verificó la ingesta con un informe generado en ese formato y se corrigieron dos defectos: (1) las tablas se leían al final del documento y ahora se leen **en su orden real** (la tabla de «Datos generales» queda al inicio: fecha, N.º de informe, dirigido a, asunto, cargo); (2) los ítems numerados de conclusiones/recomendaciones ya no se confunden con títulos de sección. Secciones detectadas: DATOS GENERALES, ANTECEDENTES, ALCANCE, OBJETIVOS, DESARROLLO…, CONCLUSIONES, RECOMENDACIONES. Prueba de regresión añadida (`tests/test_docs.py`).

### 2026-12-09 — Roles simulados para el MVP (decisión del usuario)
- El usuario indicó que el panel de auditoría debería tener control de acceso pero que **para el MVP basta con roles simulados**; y que **no tiene ejemplos reales de documentos, solo el formato de informe general** ya entregado (por eso la búsqueda en documentos se validó con informes generados en ese formato).
- `config/roles.json` + `backend/app/roles.py`: 5 roles (Rectorado/Directivo, Decano/Coordinador, Calidad-Planificación-Acreditación, Personal administrativo, Invitado) con permisos `chat`, `entregables`, `nominal`, `auditoria`. El rol lo elige el usuario al entrar (cabecera `X-Rol`); rol ausente o desconocido → «invitado».
- Aplicación en servidor: rutas `/api/audit/*` devuelven 403 sin el permiso `auditoria`; `get_person` se detiene («Su rol no permite consultas nominales») sin servir datos; los entregables (chat y botones) exigen `entregables`. Los intentos denegados quedan como trazas «Detenida», riesgo medio; el registro de consultas nominales guarda el **rol** (columna nueva, con migración automática).
- Interfaz: selector de rol obligatorio en la pantalla inicial, rol visible en la barra lateral, enlace «Panel de auditoría» solo para roles con permiso y pantalla «Acceso restringido» si se entra por URL. Verificado en el navegador (administrativo: sin auditoría ni consultas nominales; calidad: ve el panel con el intento denegado registrado).
- `tests/test_roles.py` (4 pruebas) + ajuste de pruebas existentes. **77 pruebas pasan.** Manual actualizado (sección «Roles simulados»).
- **Limitaciones**: es control de uso, no de seguridad (cualquiera puede declarar otro rol hasta tener login); sin restricción por facultad/carrera para decanos (no existe el mapa carrera→facultad en los datos).

### 2026-12-09 — Rediseño del front (propuesta aprobada por el usuario)
- **Referentes** (búsqueda web: EDUCAUSE, EdTech, estándares de tableros de USI, estudios CHI/InsightLens de chats analíticos, Kissflow/Edumerge/RWTH para acreditación y auditoría) → decisiones: fuente y versión visibles en cada respuesta, panel de evidencia junto al chat, vistas por rol, auditoría con resumen + detalle. No se encontró manual de marca de la UTI en la web: se usan los colores y el logo de la plantilla Word (#3A1467 / #F47220).
- **Marca**: logo a color en la barra superior y en el ingreso; **versión en negativo** (blanco + acento naranja) generada del PNG de alta resolución para fondos morados; escudo como favicon; banner de sedes de la plantilla en el ingreso. Activos en `frontend/public/` (el original sigue en `config/assets/logo.png`).
- **Sistema de diseño**: tokens CSS (morado/naranja, neutros, estados), tipografía **Plus Jakarta Sans** (paquete local `@fontsource`, sin CDN) e iconos Lucide; botón primario en morado y naranja solo como acento (el blanco sobre naranja no cumple AA). Contrastes verificados ≥ 4.5:1 en los pares de texto principales; foco visible, `aria-*` en pestañas/progreso, `prefers-reduced-motion`.
- **Estructura**: barra superior (logo, Consultas · Resumen · Auditoría según rol, rol y menú de usuario) + historial agrupado por fecha + chat + **panel de evidencia** (pestañas Gráfico · Tabla · Traza · Exportar, con filtros que recalculan sin LLM, descarga PNG del gráfico y CSV de la tabla). Respuestas con sello «Verificado n/n pasos» y chip de fuente/versión que abren la traza; tarjetas de descarga con las comprobaciones.
- **Gráficos**: barras verticales u horizontales según etiquetas, escala con números redondos, etiquetas de valor, dona con total al centro.
- **Resumen institucional** (nueva sección): endpoint `GET /api/overview` calcula con las mismas herramientas verificadas 4 indicadores (docentes, % tiempo completo, horas de investigación, calificación promedio con variación vs. el periodo anterior) y 3 gráficos; cada indicador abre la consulta en el chat.
- **Auditoría rediseñada**: tarjetas de resumen, barra de estados, matriz de riesgo con mapa de calor, actividad como línea de tiempo, traza en cajón lateral con enlace a la conversación. **Ingreso** con panel de marca y rol simulado.
- **Responsive**: ≥1180 px tres columnas; <1180 el panel de evidencia es un cajón; <820 el historial es un menú lateral y la barra se compacta. Verificado en el navegador en 1440 px, tablet/estrecho y móvil (375 px).
- Pruebas: `test_overview_resumen_institucional` + las existentes. **78 pruebas pasan.**
- **Pendientes/limitaciones**: la descarga PNG del gráfico usa la fuente del navegador si no hay la tipografía instalada; no se hizo auditoría con lector de pantalla real; el texto del mensaje no cambia al usar los filtros del panel (solo gráfico y tabla).

### 2026-12-09 — Ajustes de formato de respuestas y tamaño de gráficos (a pedido del usuario)
- **Texto de las respuestas**: el modelo ahora redacta en **Markdown** (frase inicial con las cifras clave en negrita + viñetas por categoría/periodo) y la interfaz lo renderiza con un renderizador seguro propio (`Markdown.jsx`: párrafos, viñetas, negritas, sin HTML). Las cifras llegan al modelo sin decimales innecesarios (256.0 → 256) y en pantalla se muestran con coma decimal (`11,3 %`). Las frases «Filtros aplicados…» ya no van en el texto: los filtros se muestran como **chips** («Dedicación: TIEMPO COMPLETO · TIEMPO PARCIAL»). El respaldo determinista también sale en Markdown. La caché de respuestas se invalidó (`FORMATO_V = 2`) para que no reaparezca el formato anterior.
- **Gráficos más grandes y legibles**: se redujo el lienzo de los SVG (de 640 a 480 unidades) para que las tipografías no se encojan al escalar, textos de 12–13 px, etiquetas de categoría en hasta 2 líneas sin solaparse y 2 gráficos por fila en Resumen (columnas de mín. 460 px, ancho máx. de página 1280 px).
- Prueba nueva del formato (`test_formato_de_respuesta_cifras_limpias_y_markdown`). **79 pruebas pasan.**

### 2026-12-09 — Borrado de conversaciones y revisión del panel de evidencia (a pedido del usuario)
- **Borrar conversaciones**: icono de papelera en cada conversación del historial (visible al pasar el cursor; siempre visible en pantallas táctiles) con **confirmación en línea** («¿Eliminar…? No se puede deshacer») y botón **«Vaciar historial»** (con confirmación). Avisos tipo toast; si se abre una conversación ya eliminada (p. ej. desde un enlace de auditoría) se informa en lugar de fallar.
- API: `DELETE /api/conversations/{id}` y `DELETE /api/conversations`. Se borran la conversación y sus mensajes; **las trazas y la auditoría se conservan** y cada eliminación queda registrada (tabla `conversaciones_eliminadas`: quién, rol, título y cantidad de mensajes) y visible en la pestaña Actividad del panel de auditoría. Los entregables ya generados siguen en `data/outputs/`.
- **Panel de evidencia revisado** en sus pestañas Gráfico, Tabla, Traza y Exportar (cajón en 768 px y columna en pantalla ancha): se corrigió que las etiquetas largas de las barras horizontales se cortaban por la izquierda (ahora en 2 líneas) y que las etiquetas de valor perdían decimales (156,3 → 156). 
- Prueba nueva (`test_borrar_conversaciones_conserva_la_auditoria`). **80 pruebas pasan.**

### 2026-12-09 — Corrección: pantalla en blanco al cerrar sesión
- **Causa**: al elegir «Cambiar usuario o rol», `App.jsx` salía temprano hacia la pantalla de ingreso, pero un `useMemo` (agrupación del historial por fecha) estaba después de ese retorno; React detectó un número distinto de hooks entre renders y la pantalla quedó en blanco.
- **Arreglo**: el `useMemo` se movió antes del retorno anticipado. Además se añadió un **límite de errores** global (`main.jsx`): si la interfaz falla por cualquier otra causa, muestra un aviso con botón «Recargar e ingresar de nuevo» en lugar de una página en blanco.
- Verificado en el navegador: cerrar sesión → pantalla de ingreso → volver a entrar → panel normal.

### 2026-12-09 — Prueba del flujo completo informe + presentación y nuevo login
- **Flujo probado en el navegador con Qwen real** (rol Decano): «Genera un informe de la planta docente de Medicina y una presentación de 8 diapositivas» → Word generado y comprobado + esquema de 8 diapositivas → «quita la 3» (7) → «cambia el título de la 2 a Panorama de la planta docente» → «genera» → PPTX de 7 diapositivas con el título renombrado. Tarjetas de descarga con sus comprobaciones. Archivos revisados visualmente (convertidos con LibreOffice).
- **Defectos encontrados en los archivos y corregidos**: (1) en la portada de la presentación el logo (texto morado) era casi invisible sobre el fondo morado → ahora usa el logo en negativo (`config/assets/logo_negativo_web.png`); (2) en el Word las tablas se partían entre páginas → ahora las filas y el título se mantienen juntos; (3) las barras no tenían orden → ahora de mayor a menor en el periodo más reciente (Word y PowerPoint); (4) los párrafos de antecedentes/alcance justificados dejaban huecos con nombres de archivo largos → alineación a la izquierda.
- **Nuevo diseño del login** (pedido del usuario, siguiendo la referencia): fondo con la foto del campus (`campus.webp`, tomada del proyecto Panel SGI del propio usuario) con velo morado, logo apilado en blanco, barra naranja, título y descripción a la izquierda y tarjeta blanca redondeada a la derecha con escudo, «Bienvenido al Panel de gestión», botón de cuenta institucional deshabilitado con aviso «Microsoft 365 en la fase 2» y recuadro punteado «Ingreso del MVP (rol simulado)» con nombre, cargo, rol y «Entrar». Responsive (en móvil la tarjeta pasa bajo el logo).
- **80 pruebas pasan.**

### 2026-12-09 — Entregables con estructura equilibrada y formal (pedido del usuario)
- **Word**: cada apartado del desarrollo sigue la secuencia formal *título → párrafo introductorio → «Tabla n.» con leyenda → línea de fuente → «Figura n.» con leyenda → párrafos de análisis*. Se añadió una **síntesis** inicial, se redujeron las figuras (la serie de 2 puntos va solo en tabla y texto) y se compactaron (12,5 cm). Cifras en formato español (1.596 · 85,25). Redacción determinista en `deliver/analysis.py` con cifras derivadas calculadas por código (variaciones, porcentajes, mayor incremento/disminución). Conclusiones y recomendaciones del LLM en tercera persona y formato español; el respaldo sin LLM usa el primer hallazgo analítico de cada bloque.
- **Comprobación de equilibrio** (paso «Comprobación del archivo»): leyendas numeradas presentes, nunca más figuras que tablas y al menos 70 palabras de desarrollo por figura; si no se cumple, el archivo se descarta.
- **PowerPoint**: títulos formales, 3 viñetas de hallazgos por diapositiva (en lugar de una frase) y el análisis completo en las **notas del orador**; se respeta el título que el usuario edite en el esquema.
- Pruebas nuevas (equilibrio, análisis formal, formato de cifras). **83 pruebas pasan.** Revisado visualmente (Word de 7 páginas y presentación de 8 diapositivas).

### 2026-12-10 — Adopción de TDD (validada y aplicada)
- **Viabilidad**: viable; se cerraron tres brechas detectadas: (1) pruebas que consultaban al servidor del modelo (`/tokenize`), lentas y no herméticas; (2) 61 de 83 pruebas dependían de los datos reales (se omitían al clonar el repositorio); (3) front sin pruebas.
- **Ciclos TDD aplicados** (rojo → verde → refactor, mostrados en la sesión):
  - Conteo de tokens sin red en pruebas (`TOKENS_OFFLINE=1`): la primera versión de la prueba pasaba sin implementar nada (la excepción se tragaba) y se corrigió hasta que fallara; la prueba más lenta bajó de 24 s a < 1 s.
  - Generador de **datos sintéticos** (`tests/sinteticos.py`, nombres/cédulas/correos ficticios, mismo formato de 27 columnas y la codificación corrupta real) + suite hermética `tests/test_sintetico.py` (11 pruebas: ingesta, herramientas, consulta nominal, agente, Word/Excel/PowerPoint y API). La prueba detectó un error del propio generador (nombres ambiguos) antes de llegar a verde.
  - Front: separador de miles en el texto de respuestas (`1686.4` → `1.686,4`), con Vitest.
- **Infraestructura**: `pytest.ini` (marcas `lento` y `datos_reales`, esta última asignada automáticamente en `tests/conftest.py`), `pytest-cov`, Vitest + Testing Library (`npm test`), reglas y comandos en **`CLAUDE.md`**, sección de TDD en el README.
- **Estado**: ciclo rápido hermético **35 pruebas en ≈ 9 s**; suite completa **96 pruebas backend + 9 front**, cobertura del backend **91 %**.
- Pendiente detectado (candidato a próximo ciclo TDD): avisos `ResourceWarning` por conexiones SQLite en memoria que las pruebas no cierran.

### 2026-12-10 — Diseño de la verificación humana (decisiones del usuario)
- El **arnés con autonomía creciente** (niveles 2–3) y la evaluación de modelos de NVIDIA (Nemotron 3.5 Lightning / Super VL, Nemotron 3 Ultra, Kimi K3.1 Pro) quedan **para una actualización futura**. Conclusión de la evaluación: técnicamente adecuados (contexto de hasta 1M, herramientas nativas, API compatible con OpenAI), pero la API gratuita es solo para pruebas y no debe recibir datos personales; la opción más sólida a evaluar sería alojar Lightning en local y usar Super VL solo para planificar.
- **Verificación humana** definida en `SPEC.md` §9.1: prioridad alta en (1) aprobación de nuevas versiones de datos por Calidad, (2) informes Word como Borrador hasta que otra persona los apruebe, (3) confirmación previa del entregable por quien lo pide; prioridad media en avisos de interpretación de nombres y selección del docente en consultas nominales ambiguas; revisión posterior de respuestas de riesgo medio/alto en una cola del panel de auditoría.
- **Decisión**: «Dirigido a» es **editable** por quien solicita el informe (por defecto, el usuario de la sesión); el cambio queda en la traza con el valor original y el final. Cifras, tablas, fecha, número y «Elaborado por» no se editan; quien aprueba no edita, aprueba o devuelve.
- Sin implementar todavía.

### 2026-12-10 — Confirmación previa del informe Word (verificación humana, prioridad alta 3) — con TDD
- **Comportamiento**: pedir un informe Word (en el chat o con el botón «Generar informe») ya no genera el archivo de inmediato: el sistema prepara una **propuesta** y muestra una tarjeta «Revise el informe antes de generarlo» donde **solo quien lo pidió** puede ajustar alcance (carrera, sede, periodos), asunto, **dirigido a** (nombre y cargo), conclusiones y recomendaciones; luego «Generar informe» o «Cancelar». Las cifras, la fecha, el número y «Elaborado por» no se editan. El Excel se sigue generando directo; la presentación ya se confirmaba con su esquema.
- **Traza**: cada cambio queda como hallazgo con el valor original y el final (p. ej. «dirigido a: «Usuario Prueba (Decano)» → «Rector Prueba (Rector)»»); un texto editado con cifras que no están en los resultados genera una alerta de riesgo medio (no bloquea).
- **Backend**: `backend/app/deliver/solicitudes.py` (`preparar`, `confirmar`, `cancelar`; tabla `solicitudes_entregable` con estados Pendiente/Generada/Cancelada), `service.generar(..., ajustes=…)`, `docx_builder` con destinatario separado de «Elaborado por»; componente A2UI `confirm_report`; rutas `POST /api/solicitudes/{id}/confirmar` y `/cancelar`; al confirmar o cancelar, la tarjeta guardada en el mensaje se reemplaza por la descarga (o desaparece).
- **Front**: `ConfirmarInforme.jsx` (envía solo los campos modificados) integrado en el chat.
- **TDD**: 3 ciclos rojo → verde → refactor (servicio: 8 pruebas; agente y API: 3 + reapertura de conversación; front: 4 con Vitest). Se actualizaron 4 pruebas antiguas que describían el requisito anterior (Word sin confirmar) y la batería de aceptación (SPEC-6). Refactores: `_original()` en solicitudes y `_alcance_de_filtros()` en la API. **107 pruebas backend + 13 front en verde.**
- Verificado en el navegador con Qwen real: propuesta → cambio de destinatario a «Rector Prueba (Rector)» → informe generado con «Elaborado por: Usuario Prueba (Decano)» y el cambio en la traza.

### 2026-12-10 — Entrevista previa del documento (perfil) — con TDD
- **Comportamiento**: al pedir un informe o una presentación, el sistema muestra primero «Cuénteme cómo necesita el informe»: propósito, a quién va dirigido, lenguaje (ejecutivo, técnico o académico), balance (más visual, equilibrado o más narrativo), contenido y extensión, con lo sugerido ya marcado (según el pedido y las preferencias anteriores del usuario). Al continuar llega la propuesta del Word para confirmar y/o el esquema de la presentación. El Excel sigue directo. Detalle en `SPEC.md` §9.2.
- **Efectos**: el contenido elegido filtra los apartados; «más visual» agranda las figuras y reduce el texto (mínimo de 40 palabras por figura en la comprobación); «más narrativo» deja máximo 2 figuras; el estilo ejecutivo abre con «Resumen ejecutivo», el técnico añade una nota metodológica por apartado y el académico usa redacción contextual; propósito y audiencia quedan en los antecedentes; la extensión fija las diapositivas (5/8/12) y limita los apartados en «breve». El perfil queda en la traza.
- **Backend**: `deliver/perfil.py` (catálogo, `validar`, `sugerir`, `resumen`), `datasets.construir(contenido, max_bloques)`, `analysis.aplicar_estilo` y `resumen_ejecutivo`, `solicitudes.iniciar_entrevista` / `responder_entrevista` (tablas `entrevistas_entregable` y `preferencias_perfil`), componente A2UI `interview`, ruta `POST /api/entrevistas/{id}/responder` (crea el nuevo mensaje y deja el esquema de la presentación en la memoria del chat).
- **Front**: `EntrevistaDocumento.jsx` integrado en el chat.
- **TDD**: 4 ciclos (perfil: 7 pruebas; efectos en el documento: 8; servicio, agente y API: 7; front: 4). Se actualizaron 9 pruebas antiguas al nuevo flujo con el ayudante `tests/_flujo.py`. La revisión en el navegador detectó que «Técnico» + «Más visual» perdía la nota metodológica: se reprodujo con una prueba (rojo) y se corrigió. **129 pruebas backend + 17 front en verde.**
- Verificado en el navegador con Qwen real: pedido «informe técnico … para el consejo universitario» → sugerencia Comité o consejo / Técnico → «Más visual» → propuesta → Word comprobado con el perfil en antecedentes y traza.

## Pendientes del usuario
- Archivos de matrícula, investigación y acreditación (cuando los tenga).
- Para la fase 2: login institucional (Microsoft 365) y mapa carrera→facultad (permisos por facultad).
