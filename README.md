# Panel Inteligente de Gestión Institucional (PIGI) — Universidad Indoamérica

Chat agéntico que funciona como **panel de gestión informativo**: responde **solo** con información institucional cargada y validada, la muestra en texto y en componentes gráficos/interactivos, y genera **informes Word, libros Excel y presentaciones PowerPoint**. Cada cifra la calcula el programa (no el modelo de lenguaje), se verifica antes de mostrarse y deja una traza de revisión auditable.

> Estado: **MVP funcional** (dominio *planta docente*; periodos B25 y A26). Matrícula, investigación y acreditación se incorporan cuando se entreguen sus archivos ([guía](docs/NUEVOS_DOMINIOS.md)).

## Qué incluye

| Área | Descripción |
|---|---|
| **Chat con datos** | Preguntas sobre docentes por sede, carrera, dedicación, categoría, horas y calificaciones; comparaciones entre periodos; consulta nominal por docente (con auditoría). |
| **Respuestas verificables** | Texto en Markdown + gráfico, tabla, filtros y **traza de revisión** (Entrada → Verificación → Consulta → Hallazgos → Salida). Si no hay dato, el sistema lo dice y sugiere valores válidos. |
| **Entregables** | Word con la plantilla institucional FOR-INF-2.0-0011, Excel (Resumen · Datos · Fuentes) y PowerPoint con gráficos nativos. Estructura formal y equilibrada (texto, tablas y figuras numeradas) y **comprobación del archivo tras generarlo**. |
| **Documentos PDF/Word** | Ingesta, fragmentación, búsqueda híbrida (BM25 + n-gramas) top-3 con **cita de página** y resúmenes precalculados. |
| **Resumen institucional** | Indicadores y gráficos clave calculados con las mismas herramientas verificadas. |
| **Panel de auditoría** | Trazas, matriz de riesgo, consultas nominales, fallos de verificación, consumo de contexto y caché. |
| **Roles simulados (MVP)** | Rectorado, Decano/Coordinador, Calidad, Administrativo e Invitado, con permisos aplicados en el servidor. |

## Cómo funciona (diseño)

```
Usuario ──► Interfaz React ──► API FastAPI ──► Agente
                                              │  1. Enrutador de intención (código)
                                              │  2. LLM propone la herramienta (JSON)         ┌─────────────┐
                                              │  3. Herramientas deterministas + puertas ───► │ DuckDB      │
                                              │  4. LLM solo redacta con un resumen            │ (datos)     │
                                              │  5. Verificadores post-respuesta (código)      └─────────────┘
                                              └► SQLite: conversaciones, trazas, auditoría, caché
```

- El LLM (Qwen3-8B en vLLM, API compatible con OpenAI) **propone y redacta**; el programa **ejecuta y comprueba**. La ventana de contexto real es de ~8K tokens, por lo que el modelo nunca ve tablas completas: recibe resúmenes con un `result_id` y las gráficas/tablas/archivos se construyen desde el resultado almacenado.
- Verificadores en código: cifras contra el `result_id`, citas, entidades (periodos/sedes/carreras), datos personales, y comprobación de entregables (secciones, marcadores, cifras, fuentes y equilibrio texto/figuras).
- Más detalle en [SPEC.md](SPEC.md), [PLAN.md](PLAN.md) y [progress.md](progress.md).

## Requisitos

- Python 3.13 y Node.js 18+ (probado con Node 24).
- Acceso a un servidor vLLM con un modelo compatible con la API de OpenAI (por defecto `Qwen/Qwen3-8B-AWQ`).
- Windows (los scripts de arranque son PowerShell); el código es multiplataforma.

## Puesta en marcha

```powershell
# 1. Dependencias
python -m pip install -r requirements.txt
cd frontend; npm install; npm run build; cd ..

# 2. Configuración
Copy-Item .env.example .env        # y edite LLM_URL con la dirección de su servidor vLLM

# 3. Datos (no se incluyen en el repositorio)
#    Copie sus archivos validados a data/inbox/  (ver «Datos» más abajo)

# 4. Arranque
./run.ps1                          # http://127.0.0.1:8000
```

Comprobación del servidor del modelo: `http://127.0.0.1:8000/api/health?deep=1`.

### Configuración (`.env`)

| Variable | Por defecto | Para qué |
|---|---|---|
| `LLM_URL` | `http://localhost:8000/v1` | Servidor vLLM |
| `LLM_MODEL` | `Qwen/Qwen3-8B-AWQ` | Modelo |
| `LLM_API_KEY` | `EMPTY` | Clave del servidor (si aplica) |
| `MAX_CONTEXT` | `8132` | Ventana de tokens |
| `MAX_CONCURRENT` | `4` | Turnos simultáneos hacia el modelo (el resto espera en cola) |
| `MAX_MESSAGE_CHARS` | `4000` | Largo máximo de una consulta |
| `STORE_DIR` | `data/store` | Carpeta de las bases de datos |

## Datos

**Los datos institucionales NO se versionan** (contienen datos personales). Coloque en `data/inbox/`:

- **Matrices de docentes**: `.xlsx` con una hoja `reporte` por periodo (columnas `PERIODO`, `SEDE`, `CARRERA`, `DEDICACION`, `CATEGORIA`, `TOTAL_HORAS`, `HORAS_*`, `CALIF_ACT_*`, identificación y nombres).
- **Documentos**: `.pdf` y `.docx` (los PDF escaneados sin texto se rechazan: requieren OCR previo).

La ingesta corre al arrancar, es idempotente y versiona por hash. Las equivalencias de nombres de carrera entre periodos se editan en [`config/alias_carreras.csv`](config/alias_carreras.csv). Informe de calidad: `python -m backend.app.data.quality` → `docs/CALIDAD_DATOS.md`.

## Pruebas y desarrollo con TDD

El proyecto se desarrolla con **TDD** (rojo → verde → refactorizar); las reglas completas están en [CLAUDE.md](CLAUDE.md).

```powershell
python -m pytest -q -m "not lento and not datos_reales"   # ciclo rápido (≈10 s): herméticas, sin red ni datos reales
python -m pytest -q                                        # suite completa
python -m pytest -q --cov=backend --cov-report=term-missing   # cobertura
cd frontend; npm test                                      # front (Vitest + Testing Library)
python scripts/acceptance.py                               # batería de aceptación contra el modelo real
python scripts/load_test.py --niveles 1,4,8                # carga multiusuario (con la API en marcha)
python scripts/diagnose_llm.py                             # diagnóstico del servidor vLLM
```

- Las pruebas herméticas usan **datos sintéticos** (`tests/sinteticos.py`: nombres, cédulas y correos ficticios) y un LLM simulado; corren en cualquier equipo.
- Las pruebas marcadas `datos_reales` verifican además con las matrices de `data/inbox/` y se omiten si no están.

## Estructura del repositorio

```
backend/app/
  agent/        Agente: enrutador, presupuesto de contexto, memoria, verificadores
  tools/        Herramientas deterministas, puertas de validación, traza y almacén de resultados
  data/         Ingesta, catálogo de métricas y calidad de datos
  docs/         Ingesta y búsqueda en PDF/Word
  deliver/      Generación de Word, Excel y PowerPoint + comprobación
  api.py        API FastAPI (SSE, historial, auditoría, resumen, roles)
frontend/       Interfaz React (Vite)
config/         Plantilla Word institucional, logos, alias de carreras y roles
docs/           Manual de operación, informes de aceptación/carga/diagnóstico
scripts/        Diagnóstico, aceptación y carga
tests/          Pruebas automáticas
```

## Documentación

- [Manual de operación](docs/MANUAL_OPERACION.md) — instalación, datos, lectura de la traza, auditoría, roles, copias de seguridad.
- [Especificación](SPEC.md) y [plan por fases](PLAN.md).
- [Batería de aceptación](docs/ACEPTACION.md) · [Prueba de carga](docs/PRUEBA_CARGA.md) · [Diagnóstico del servidor](docs/DIAGNOSTICO_LLM.md) · [Calidad de datos](docs/CALIDAD_DATOS.md).
- [Cómo incorporar nuevos dominios](docs/NUEVOS_DOMINIOS.md).

## Privacidad y seguridad

- Cédulas y correos nunca se envían al modelo ni se muestran; los nombres solo se entregan en consultas nominales, que quedan auditadas con el rol de quien consultó.
- Los **roles son simulados** (control de uso, no de seguridad): no hay autenticación hasta integrar el inicio de sesión institucional (Microsoft 365, fase 2).
- No suba a ningún repositorio el contenido de `data/` ni su archivo `.env`.

## Limitaciones conocidas

- Solo el dominio *planta docente*; sin permisos por facultad (falta el mapa carrera→facultad).
- La búsqueda en documentos usa similitud léxica (sin embeddings semánticos) y la página de Word es aproximada.
- Sin OCR para PDF escaneados.

---

Universidad Indoamérica · Panel Inteligente de Gestión Institucional (PIGI)
