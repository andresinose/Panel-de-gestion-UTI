# Manual de operación — Panel de gestión y reportes (Universidad Indoamérica)

## 1. Qué es y qué garantiza
Chat agéntico que responde **solo** con la información institucional cargada. Los números los calculan herramientas deterministas (DuckDB); el modelo (Qwen) solo interpreta y redacta. Ninguna cifra, gráfico ni archivo llega al usuario sin pasar por una verificación en código, y cada respuesta tiene una **traza de revisión**.

## 2. Requisitos e instalación (una vez)
- Windows con Python 3.13 y Node 18+. Acceso de red al servidor del modelo (`<servidor-vllm>:8000`).
- En la carpeta del proyecto:
```powershell
python -m pip install -r requirements.txt
cd frontend; npm install; npm run build; cd ..
```
- Configuración en `.env` (copiar de `.env.example`):

| Variable | Valor por defecto | Para qué |
|---|---|---|
| `LLM_URL` | `http://<servidor-vllm>:8000/v1` | Servidor vLLM |
| `LLM_MODEL` | `Qwen/Qwen3-8B-AWQ` | Modelo |
| `MAX_CONTEXT` | `8132` | Ventana de tokens (subir solo si el servidor cambia) |
| `MAX_CONCURRENT` | `4` | Turnos simultáneos hacia el modelo (el resto espera en cola) |
| `MAX_MESSAGE_CHARS` | `4000` | Largo máximo de una consulta |
| `STORE_DIR` | `data/store` | Carpeta de las bases (conversaciones, trazas, datos) |

## 3. Arrancar y detener
```powershell
./run.ps1
```
Abre http://127.0.0.1:8000. Detener: `Ctrl+C` en esa ventana. Comprobar el estado (incluye el servidor del modelo): `http://127.0.0.1:8000/api/health?deep=1`.

## 4. Cargar o actualizar datos
1. Copiar los archivos validados a `data/inbox/`:
   - Matrices de docentes: `.xlsx` con hoja `reporte` (una por periodo).
   - Documentos: `.pdf` y `.docx` (los PDF escaneados sin texto se rechazan: requieren OCR previo).
2. Reiniciar el panel (la ingesta corre al arrancar). Es **idempotente**: un archivo sin cambios se omite; si cambia el contenido de un periodo, se reemplaza y sube su versión.
3. Revisar `docs/CALIDAD_DATOS.md` (se regenera con `python -m backend.app.data.quality`): nulos como `SIN DATO`, calificaciones en cero, carreras sin equivalencia entre periodos.
4. **Equivalencias de carreras**: editar `config/alias_carreras.csv` (`alias,canonica,confirmado`) y reiniciar.
5. Las cifras ya calculadas se invalidan solas: la «versión de datos» cambia con el hash de los archivos, y las conversaciones antiguas muestran un aviso de cifras desactualizadas.

## 5. Usar el chat
- Al entrar se pide **nombre y cargo**; se usan como destinatario de los informes.
- Preguntas de ejemplo: docentes por sede/carrera/dedicación/categoría, comparaciones entre B25 y A26, horas por actividad, calificaciones promedio, consulta de un docente por nombre, preguntas sobre documentos cargados.
- **Entregables**: «Genera un informe de la planta docente de Medicina» (Word, plantilla FOR-INF-2.0-0011), «Exporta a Excel…», «Genera una presentación de 8 diapositivas…» (propone un esquema; ajuste con «quita la 3», «cambia el título de la 4 a …» y apruebe con «genera»). Los botones bajo cada gráfico hacen lo mismo.
- Si el sistema no tiene el dato, **lo dice** y sugiere valores válidos (p. ej. «se esperaba A26 o B25»). No inventa.

- **Borrar conversaciones**: papelera junto a cada conversación o «Vaciar historial» (pide confirmación). Se elimina el contenido del chat; las trazas y el registro de auditoría se conservan y la eliminación queda registrada.

## 6. Cómo leer la «Traza de revisión»
Menú colapsable en cada respuesta: **Entrada → Verificación → Consulta → Hallazgos → Salida** (en entregables: *Verificación de plantilla y cifras → Generación → Comprobación del archivo*).
- Estado final: **Lista** (resuelta), **Detenida** (una puerta de validación frenó el flujo; los pasos siguientes figuran como *omitidos*), **Sin dato**.
- Cada hallazgo trae motivo, **riesgo** (bajo/medio/alto) y evidencia. «Medio» suele ser un dato inexistente o una carrera sin equivalencia; «alto» es una cifra que no coincide o un archivo que no superó la comprobación.
- Aparece la fuente (archivo, hoja, filtros), la versión de datos y los tokens usados por la llamada al modelo.

## 7. Panel de auditoría (`Panel de auditoría` en la barra lateral)
Resumen y matriz de riesgo, historial de trazas con filtros (fecha, estado, riesgo, herramienta, texto), actividad con tiempos, **consultas nominales** (quién preguntó por qué docente, qué campos se entregaron), fallos de verificación y consumo de contexto/caché. Cada traza enlaza a su conversación. Es de solo lectura y requiere un rol con el permiso `auditoria` (ver «Roles simulados»).

## 7 bis. Roles simulados (MVP)
No hay inicio de sesión: al entrar, cada persona **declara su rol** y el servidor aplica los permisos de ese rol y los registra (la cabecera `X-Rol` viaja en cada petición; un rol desconocido o ausente cae en «invitado», el más restringido). Es un control de uso, no de seguridad: quien tenga acceso a la web puede declarar otro rol hasta que se integre un login institucional (fase 2).

| Rol | Chat | Entregables | Consultas nominales | Panel de auditoría |
|---|---|---|---|---|
| Rectorado / Directivo | sí | sí | sí | sí |
| Calidad, Planificación y Acreditación | sí | sí | sí | sí |
| Decano / Coordinador | sí | sí | sí | no |
| Personal administrativo | sí | sí | no | no |
| Invitado (sin rol) | sí | no | no | no |

Se editan en `config/roles.json` (reiniciar el panel). Un intento no autorizado (p. ej. consulta nominal de un administrativo) responde «Detenida», queda en la traza con riesgo medio y es visible en el panel de auditoría; las consultas nominales servidas registran además el rol que las hizo. **Pendiente de la fase 2**: restringir a cada decano a su facultad/carreras (requiere un mapa carrera→facultad que hoy no existe en los datos) y autenticación real.

## 8. Datos personales
Las cédulas y correos nunca se envían al modelo ni se muestran. Los nombres solo se entregan cuando el usuario consulta por un docente concreto (consulta nominal), y cada una queda auditada. El detector de privacidad enmascara cédulas, correos y nombres de docentes que aparezcan en respuestas no nominales.

## 9. Copias de seguridad y mantenimiento
- Respaldar la carpeta `data/store/` (conversaciones, trazas, auditoría, bases de datos) y `data/inbox/` (archivos fuente). `data/outputs/` contiene los entregables generados (se puede vaciar).
- `data/store/` puede borrarse para empezar de cero: se reconstruye desde `data/inbox/` al arrancar (se pierden conversaciones y auditoría).

## 10. Problemas frecuentes
| Síntoma | Causa probable | Qué hacer |
|---|---|---|
| «El servidor del modelo no responde» | Red o caída del servidor vLLM | Probar `/api/health?deep=1`; verificar `LLM_URL`; reintentar |
| «Alta demanda: su consulta está en cola» | Más consultas simultáneas que `MAX_CONCURRENT` | Esperar; subir el valor si el servidor lo soporta |
| «Periodo/sede/carrera no existe… se esperaba …» | Valor fuera de los datos cargados | Usar uno de los valores sugeridos |
| Un archivo no aparece | Hoja distinta de `reporte`, columnas obligatorias ausentes o archivo mezclado de periodos | Ver el rechazo en la salida de arranque y corregir el archivo |
| Informe «Detenida: no superó la comprobación» | Cifra, sección o marcador inconsistente | Ver la traza (paso *Comprobación del archivo*); el archivo se descarta, no se entrega a medias |
| Las comparaciones muestran grupos sin dato | Carreras con nombres distintos entre periodos | Completar `config/alias_carreras.csv` |

## 11. Pruebas
```powershell
python -m pytest -q tests                 # pruebas automáticas (no necesitan el servidor Qwen)
python scripts/acceptance.py              # batería de aceptación contra Qwen real → docs/ACEPTACION.md
python scripts/load_test.py --niveles 1,4,8   # carga multiusuario contra la API en marcha → docs/PRUEBA_CARGA.md
python scripts/diagnose_llm.py            # diagnóstico del servidor de modelo → docs/DIAGNOSTICO_LLM.md
```
