# SPEC — Panel de gestión y reportes con chat agéntico (Universidad Indoamérica)

Estado: **BORRADOR v0.5** (plan por fases en PLAN.md) (se refina con preguntas iterativas)

## 1. Objetivo
Chat agéntico que funciona como panel de gestión informativo. Responde **solo** con información institucional precargada y validada, mostrando respuestas en texto y en componentes gráficos/interactivos (A2UI), y genera entregables en PowerPoint, Excel y Word, además de presentaciones sobre el tema consultado.

## 2. Usuarios
Directivos/Rectorado, decanos y coordinadores, unidades de calidad/planificación/acreditación, personal administrativo.
MVP sin login. Pendiente: roles/permisos por facultad en fase 2.

## 3. Alcance temático (MVP)
Matrícula y estudiantes · Docentes e investigación · Acreditación y calidad.
**Primer dominio con datos reales: docentes** (ver §4). Los otros dos se incorporan al cargar sus archivos.

## 4. Fuentes de datos

### 4.1 Reglas
- Carga manual: se colocan archivos validados en `data/inbox/`; el sistema los detecta, valida, indexa y registra versión (hash).
- El agente solo responde con lo cargado. Sin dato → lo dice, no inventa, sugiere qué sí puede consultar.
- **Citas obligatorias**: toda cifra indica archivo / hoja / filtros aplicados (y página en PDF/Word).

### 4.2 Dataset recibido: matriz de docentes consolidados
Archivos `a26_…xlsx` (641 filas) y `b25_…xlsx` (580 filas); hoja `reporte`, una fila por docente-carrera-periodo.
Columnas útiles: PERIODO (A26, B25), SEDE (MATRIZ, QUITO, LATACUNGA), CARRERA (43–47 distintas), DEDICACION, RELACION_IES, CATEGORIA, TOTAL_HORAS, HORAS_CLASE / TUTORIA / ADMINISTRA. / INVESTIGACION / VINCULACION / OTRAS, HORAS_CLASE_TECNICO / 3ER_NIVEL / 4TO_NIVEL, CALIF_ACT_DOCENCIA / INVEST / GESTION.

Problemas detectados que el ingestor debe resolver (no el LLM):
| Hallazgo | Tratamiento |
|---|---|
| Columna sin nombre (D) y `CODIGO_IES` 100 % vacías | Descartar |
| `RELACION_IES` con caracteres corruptos (`RELACI�N`) y ~32 % nulos | Corregir codificación; nulos → "SIN DATO" (nunca se imputan) |
| `CATEGORIA` nula en 12 (A26) y 18 (B25) filas | "SIN DATO", mostrar en notas de calidad de datos |
| Nombres de carrera difieren entre periodos (ej. PSICOLOGIA CLINICA vs PSICOLOGIA) | Tabla de equivalencias/alias editable; las comparativas entre periodos avisan si hay carreras sin equivalencia |
| Datos personales (cédula, correo, nombres) | Las consultas nominales **están permitidas** (ej. horas de un docente). Por defecto el LLM trabaja con agregados; solo cuando el usuario pide a una persona concreta se trae esa fila (solo los campos necesarios). Las cédulas y correos no se envían al LLM salvo que la pregunta lo exija. Cada consulta nominal queda en un registro de auditoría |
| Periodos con código A26/B25 | Catálogo de periodos con orden cronológico y etiqueta legible |

### 4.3 Preguntas de ejemplo (a validar contigo)
1. ¿Cuántos docentes hay en el periodo A26 por sede?
2. Compara docentes a tiempo completo vs. parcial entre B25 y A26.
3. ¿Qué carreras tienen más horas de investigación en A26?
4. ¿Cuál es el promedio de calificación de docencia por carrera y sede?
5. ¿Qué porcentaje de docentes son titulares (principal/agregado/auxiliar)?
6. Genera un informe de la planta docente de Medicina y una presentación de 8 diapositivas.

## 5. Modelo de lenguaje
- Qwen3-8B-AWQ en vLLM, API compatible OpenAI: `http://<servidor-vllm>:8000/v1`, modelo `Qwen/Qwen3-8B-AWQ` (todo en `.env`).
- `enable_thinking` **apagado siempre salvo casos puntuales** (el razonamiento consume la ventana de 8K); las comparaciones y cálculos se hacen en herramientas.
- **Los números los calculan herramientas deterministas (SQL/pandas sobre DuckDB o SQLite); el LLM solo interpreta, elige herramientas y redacta.**
- **Ventana de contexto real: 8132 tokens** (entrada + salida). Es el límite que domina todo el diseño (§6).
- Pendiente confirmar si el servidor tiene `--enable-prefix-caching` y tool-calling (`--enable-auto-tool-choice`) activos; si no, el sistema usa un protocolo de herramientas propio en JSON con validación (ver §6.4).

## 6. Gestión de contexto y caché (ventana de 8132 tokens)

Supuesto firme: **8132 tokens en total por llamada, incluida la respuesta**. Meta: entrada ≤ 6.4K y salida ≤ 1.5K, dejando ~20 % de margen. El valor se lee de configuración (`MAX_CONTEXT=8132`) para poder subirlo si cambia el servidor.

### 6.1 Presupuesto de tokens (`ContextBudgeter`)
Cuenta tokens con el tokenizer de Qwen y arma cada prompt por cuotas fijas:
| Bloque | Cuota |
|---|---|
| System prompt + reglas (telegráfico) | 600 |
| Esquemas de herramientas (máx. 3, en formato compacto) | 800 |
| Catálogo de datos compacto | 500 |
| Memoria de sesión (estado + resumen) | 400 |
| Historial reciente (últimos 2–3 turnos) | 1200 |
| Resultados de herramientas | 1500 |
| Reserva de respuesta | 1500 |
| **Total planificado** | **6500** (margen ≈ 1630) |
Si un bloque excede su cuota se comprime o trunca con política explícita; si aun así no cabe, se avisa al usuario en lugar de fallar. Con esta ventana, **el LLM nunca ve tablas ni documentos completos**: solo resúmenes, y las respuestas del modelo son cortas.

### 6.2 Optimizaciones
1. **Manejadores de resultado (result handles)**: las herramientas guardan el resultado completo en un almacén del servidor y devuelven al LLM solo un resumen compacto (forma, columnas, top-N, totales) + un `result_id`. Gráficos A2UI, tablas y exportaciones se construyen desde el `result_id`, **no** haciendo que el LLM reescriba los datos. Esto elimina el mayor consumo de contexto y los errores de transcripción.
2. **Enrutador de intención en código + herramientas dinámicas**: reglas y palabras clave (sin LLM, o con una llamada mínima de ~300 tokens) clasifican la consulta (datos / documento / reporte / presentación / charla) y exponen **máximo 3 herramientas**. Un solo tool call por turno cuando sea posible; las consultas compuestas se descomponen en pasos secuenciales.
3. **Catálogo de datos compacto**: el prompt lleva diccionario de columnas y métricas, no valores. Los valores (carreras, sedes) se resuelven con una herramienta de coincidencia aproximada (`resolve_entity`) sobre el catálogo.
4. **Memoria de sesión en dos capas**: (a) *estado estructurado* (periodo, sede, carrera, filtros, último `result_id`) que sobrevive siempre; (b) *resumen rodante* del historial antiguo, generado por el propio modelo cuando el historial supera su cuota. Se eliminan los bloques `<think>` del historial.
5. **RAG acotado para PDF/Word**: fragmentos de ~250 tokens con metadatos, búsqueda híbrida (BM25 + embeddings), top-k = 3 como máximo, compresión extractiva y cita de página. Para preguntas amplias, resumen precalculado por documento/sección (indexado al ingestar).
6. **Documentos largos por map-reduce**: reportes y presentaciones se generan **sección por sección** (o diapositiva por diapositiva), cada llamada con contexto fresco (instrucción de sección + resumen del `result_id`, ~1.5K), y se ensamblan en el servidor. Las cifras de tablas y gráficos las inserta el programa; el LLM solo redacta texto breve alrededor.
9. **Salida mínima para A2UI**: el LLM no escribe JSON A2UI completo; emite una especificación de ~100 tokens (tipo de gráfico, `result_id`, ejes, título) y el servidor la expande a A2UI válido.
10. **Streaming y corte de salida**: `max_tokens` por tipo de llamada; si una respuesta se corta, se continúa en otra llamada en vez de ampliar el contexto.
7. **Paginación**: tablas y listados largos se paginan en la interfaz; el LLM solo ve la primera página y los totales.
8. **Guardas de desbordamiento**: pre-chequeo de tokens antes de cada llamada; recorte progresivo (historial → resultados → herramientas); reintento con contexto reducido ante error 400 de longitud.

### 6.3 Caché
- **Prefix caching de vLLM**: el prompt se arma con orden estable — system → herramientas → catálogo (idénticos entre peticiones, serializados de forma determinista) → memoria → historial → mensaje nuevo. Lo variable va siempre al final para maximizar aciertos del prefijo.
- **Caché de resultados de herramientas**: clave = hash(herramienta + argumentos normalizados + versión de datos). Se invalida solo cuando cambia el hash del archivo fuente.
- **Caché de respuestas**: preguntas repetidas con mismo estado y versión de datos devuelven la respuesta (con su A2UI y citas) sin llamar al LLM.
- **Caché de plantillas y gráficos** ya renderizados para exportación.
- Métricas visibles en un panel de depuración: tokens por bloque, % de ventana usada, aciertos de caché, resúmenes disparados.

### 6.4 Tool calling con comprobación ejecutada por el programa
Regla: el LLM **propone** (llama herramientas) y el programa **ejecuta y comprueba**. Ninguna cifra, gráfico ni archivo llega al usuario sin pasar por una verificación en código.
- **Herramientas de datos** (`query_metric`, `compare_periods`, `resolve_entity`, `search_documents`): validan argumentos con esquema (JSON Schema/Pydantic) antes de ejecutar; si falla, devuelven un error claro al modelo para que corrija (máx. 2 reintentos).
- **Verificadores post-respuesta** (`verify_answer`), ejecutados siempre:
  1. *Cifras*: cada número del texto debe coincidir con un valor del `result_id` usado (tolerancia de redondeo). Si no coincide, se corrige con el valor real o se bloquea la respuesta.
  2. *Citas*: toda afirmación numérica lleva fuente; si falta, se añade desde los metadatos del resultado.
  3. *Entidades*: carreras, sedes y periodos citados deben existir en el catálogo.
  4. *A2UI*: validación contra el esquema del catálogo y coherencia datos-gráfico (series y totales iguales al `result_id`).
  5. *Sin dato*: si ninguna herramienta devolvió resultados, la respuesta debe ser la negativa estándar, no texto libre.
  6. *Privacidad*: detector de cédulas, correos y nombres en la salida; se enmascaran si no hay aprobación.
- **Herramientas de entregables** (`build_docx`, `build_xlsx`, `build_pptx`): tras generar, un chequeo abre el archivo y comprueba secciones obligatorias de la plantilla, que no queden marcadores vacíos, que las cifras coincidan con los `result_id` y que exista la sección de fuentes.
- Todo chequeo fallido queda registrado en el historial y en el panel de depuración; el modelo solo recibe el motivo breve del fallo (no el resultado completo) para respetar el presupuesto de contexto.

### 6.5 Traza de revisión (puertas de validación + trazabilidad)
Todo tool call pasa por un **pipeline de pasos** donde cada paso es una *puerta* ejecutada en código: **Entrada → Verificación → Consulta/Búsqueda → Hallazgos → Salida** (para entregables: **Verificación de plantilla y cifras → Generación → Comprobación del archivo → Salida**).

**Reglas**
1. Antes de ejecutar una herramienta, la puerta valida que periodo, sede, carrera, docente, métrica y formato existan en el catálogo. Si falla: se genera un *hallazgo* (motivo, nivel de riesgo bajo/medio/alto, evidencia), el flujo **se detiene**, los pasos dependientes se marcan **Omitida** ("el flujo se detuvo antes de este paso") y la salida es una respuesta controlada con estado **Lista / Detenida / Sin dato**, que explica qué se esperaba y sugiere valores válidos (ej. A26, B25). El LLM no inventa respuesta.
2. La misma lógica aplica a **Word, Excel y PowerPoint**: se detiene la generación si falta una sección obligatoria de la plantilla, si queda un marcador vacío, si una cifra no coincide con su `result_id` o si falta la sección de fuentes; tras generar, se reabre el archivo y se comprueba.
3. Cada paso registra: estado (ejecutado / omitido / detenido), marca de tiempo, tipo de evidencia (lectura / evidencia / alerta), fuente (archivo, hoja, filtros) y riesgo.
4. La traza la construye el servidor (no el LLM): coste en tokens ≈ 0.

**Interfaz**
- **Traza por respuesta**: en cada mensaje del agente, un menú **colapsable** "Traza de revisión" (cerrado por defecto) como componente A2UI: red de evidencias (origen → fuentes → pasos → hallazgos → destinos), lista de hallazgos con motivo y riesgo, y balance (pasos ejecutados X/N, alertas). Usa la paleta institucional (#3A1467 / #F47220).
- **Panel de auditoría** (pantalla aparte): historial de todas las trazas con filtros por fecha, estado, riesgo y herramienta; registro de actividad con tiempos; matriz de riesgo; balance global; consultas nominales; fallos de verificación; métricas de contexto y caché (§6.3). Cada traza enlaza a su conversación.
- Todas las trazas se persisten (§7).

## 7. Persistencia
- Historial de conversaciones guardado en SQLite (conversaciones, mensajes, mensajes A2UI, resúmenes, `result_id`s, entregables generados).
- Trazas de revisión, hallazgos y registro de auditoría (incluye consultas nominales) se guardan por mensaje y alimentan el panel de auditoría.
- Los resultados cacheados llevan la versión de datos con la que se calcularon, para poder reabrir una conversación y saber si sus cifras están desactualizadas.

## 8. Interfaz de chat y A2UI
- Respuesta = texto en streaming + componentes A2UI.
- Catálogo del MVP: gráficos de barras, líneas y pastel; tablas interactivas (orden, filtro, paginación); controles (filtros por periodo/sede/carrera, selectores, botones "Exportar a Excel", "Generar informe", "Generar presentación").
- El backend valida cada mensaje A2UI contra el esquema del catálogo y repara/reintenta si el modelo genera JSON inválido. Cuando sea posible, el A2UI se **genera por plantilla desde el `result_id`** (el LLM solo elige el tipo de gráfico y el título).
- Las interacciones de los controles (ej. cambiar filtro) llaman herramientas directamente, sin pasar por el LLM cuando no hace falta.

## 9. Entregables
- **Word (informes)**: plantilla institucional `ANEXO 0011. INFORMES GENERALES.docx` (formato FOR-INF-2.0-0011, v2.0). Estructura: Datos generales (fecha, No. de informe, dirigido a, cargo, asunto) → Antecedentes → Alcance → Objetivos → Desarrollo o análisis → Conclusiones → Recomendaciones → Validación (elaborado / revisado / aprobado por). Encabezado con logo, código y numeración de página. Fuente Calibri Light. Se rellena preservando encabezado y estilos. **Destinatario**: el campo "Informe dirigido a" propone por defecto al usuario de la sesión y **es editable** por quien solicita el informe en el paso de confirmación (decisión del 2026-12-10); el cambio queda registrado en la traza con el valor original y el final. "Elaborado por" es siempre el usuario de la sesión; el "No. de Informe" se autonumera.
- **Paleta institucional (tomada del logo)**: morado `#3A1467` (principal), naranja `#F47220` (acento), blanco y grises neutros. Se usa en la interfaz, gráficos, Excel y PowerPoint.
- **Excel**: sin plantilla oficial → diseño propio sobrio con la paleta institucional; hojas: Resumen, Datos, Fuentes/Notas.
- **PowerPoint**: sin plantilla oficial → diseño propio con la paleta institucional y el logo.
- Flujo de presentaciones: el agente propone esquema en el chat → el usuario ajusta/aprueba → se genera el PPTX (datos, gráficos nativos, conclusiones, fuentes).
- Todos los entregables incluyen fuentes y versión de datos usada.

### 9.1 Verificación humana (decidido el 2026-12-10)
Solo donde un error tiene impacto institucional; las consultas normales no la requieren (las cifras ya se verifican en código).

| Prioridad | Momento | Verificación |
|---|---|---|
| Alta | Nueva versión de datos cargada | Aprobación por Calidad antes de publicarla (muestra el informe de calidad y las diferencias). |
| Alta | Informe Word oficial | Nace como **Borrador** (marca de agua); lo aprueba otra persona (Calidad o Rectorado), nunca quien lo elaboró; al aprobar se completan "Revisado por" / "Aprobado por". |
| Alta | Antes de generar un entregable | Confirmación por quien lo pide (ver tabla de edición). **Implementado para el informe Word** (2026-12-10); el Excel se genera directo y la presentación ya se confirma con su esquema. |
| Media | Interpretación de nombres (alias o coincidencia aproximada) | Aviso «Interpreté X como Y · Cambiar» sin frenar la respuesta. |
| Media | Consulta nominal ambigua | Botones para elegir al docente correcto. |
| Posterior | Respuestas con riesgo medio/alto o texto reemplazado por el verificador | Cola de revisión en el panel de auditoría. |

**Edición en la confirmación** (solo quien hizo el pedido, en su propia solicitud y con permiso `entregables`; quien aprueba no edita, aprueba o devuelve con observaciones):

| Campo | Editable |
|---|---|
| Alcance (carrera, sede, periodos), asunto, **dirigido a (nombre y cargo)** | Sí |
| Conclusiones y recomendaciones | Sí, con aviso si se agregan cifras que no están en los resultados |
| Cifras, tablas y gráficos | No (salen de resultados verificados) |
| Elaborado por, fecha, N.º de informe | No (los pone el sistema) |
| Revisado por / aprobado por | Solo al aprobar |

Todo cambio queda en la traza con el antes y el después. Con roles simulados, la regla de dos personas es un control de proceso, no de seguridad, hasta integrar el inicio de sesión institucional.

### 9.2 Entrevista previa del documento (implementada el 2026-12-10)
Antes de preparar un informe Word o una presentación, el sistema muestra un formulario breve de **opciones cerradas**, ya marcadas con una sugerencia (preferencias anteriores del usuario + lo que dice su pedido, p. ej. «para el consejo» → Comité o consejo). El Excel se genera directo.

| Pregunta | Opciones | Efecto en el documento |
|---|---|---|
| Propósito | Rendición de cuentas, Acreditación o evaluación, Comité o consejo, Seguimiento interno, Otro (texto libre ≤ 160 caracteres, tratado como dato) | Antecedentes |
| ¿Quién lo leerá? | Rectorado o directivos, Decanos y coordinadores, Equipo técnico, Evaluadores externos | Antecedentes |
| Lenguaje | Ejecutivo (resumen ejecutivo, un hallazgo por apartado), Técnico (nota metodológica por apartado), Académico (redacción contextual) | Redacción del desarrollo |
| ¿Más gráfico o más texto? | Más visual (figuras más grandes, texto mínimo), Equilibrado, Más narrativo (máximo 2 figuras, análisis completo) | Figuras y comprobación de balance |
| ¿Qué debe incluir? | Dedicación, Categoría, Sede, Horas, Calificaciones, Carreras con más investigación | Apartados (la evolución total siempre se incluye) |
| Extensión | Breve (máx. 3 apartados / 5 diapositivas), Estándar (8), Detallado (12) | Longitud |

Las respuestas se validan en código, quedan en la traza («Perfil del documento: …») y se recuerdan por solicitante. Las cifras no dependen del perfil. Después siguen la confirmación del Word (§9.1) o el esquema de la presentación.

## 10. Stack
- Backend: Python + FastAPI (streaming SSE/WebSocket), DuckDB/SQLite, pandas.
- Frontend: React + renderizador A2UI.
- Generación: python-docx (con la plantilla), openpyxl, python-pptx.
- LLM: cliente `openai` apuntando a vLLM.
- Despliegue MVP: local en un equipo; el LLM por red interna.

## 11. Fuera de alcance (MVP)
Búsqueda web, finanzas, login/roles, pantalla de administración de fuentes, despliegue multiusuario.

## 12. Requisitos pendientes y preguntas abiertas
**Pendientes de documentación (se pedirán al comenzar la codificación):**
1. Documentación de **equivalencias de carreras** entre periodos (confirmación humana, tabla de alias).
2. Archivos adicionales (matrícula, investigación, acreditación, PDFs/Word) cuando estén disponibles.
3. Archivo del logo en alta resolución (el recibido es una imagen PNG).

**Resueltas:** ventana de contexto = 8132 tokens · consultas nominales permitidas · destinatario = usuario de la sesión · colores = logo (#3A1467 / #F47220) · historial guardado · stack confirmado.

**Aún abiertas:**
1. **Requisito técnico (Fase 0)**: el usuario no sabe si el servidor vLLM tiene tool calling nativo (`--enable-auto-tool-choice`) ni caché por prefijo. Se **validan al iniciar la codificación** con un script de diagnóstico (consulta a `/v1/models`, prueba de tool call y medición de latencia con prefijo repetido). Si no hay tool calling nativo → protocolo de herramientas en JSON con validación propia; si no hay prefix caching → se compensa con caché de resultados/respuestas en la aplicación.
2. ¿Cuántos usuarios simultáneos esperas en el MVP? (afecta la cola hacia el servidor Qwen).
3. ~~¿Las consultas nominales requieren algún aviso más allá del log de auditoría?~~ **Resuelta: no, basta el registro de auditoría.**
4. Calificación 0 = «sin evaluar» (confirmado); equivalencias de carreras confirmadas (ver `config/alias_carreras.csv`).
