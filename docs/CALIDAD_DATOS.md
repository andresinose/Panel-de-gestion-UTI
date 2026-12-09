# Informe de calidad de datos — 2026-12-09 11:32

## Fuentes vigentes
| Archivo | Periodo | Filas | Versión | Hash |
|---|---|---|---|---|
| a26_matriz_docentes_consolidados20261208_155456.xlsx | A26 | 641 | 1 | `2f0eea1336d6` |
| b25_matriz_docentes_consolidados20261208_160454.xlsx | B25 | 580 | 1 | `9f04bd3ed1e2` |

## Hallazgos
| Nivel | Tema | Detalle | Archivo |
|---|---|---|---|
| alerta | carrera_sin_equivalencia | 'MAESTRIA EN ARQUITECTURA Y HABITAT SOSTENIBLE' solo aparece en ['B25']; falta equivalencia en alias_carreras.csv o es carrera nueva/cerrada | (entre periodos) |
| alerta | carrera_sin_equivalencia | 'MAESTRIA EN CIBERSEGURIDAD' solo aparece en ['B25']; falta equivalencia en alias_carreras.csv o es carrera nueva/cerrada | (entre periodos) |
| alerta | carrera_sin_equivalencia | 'MAESTRIA EN DERECHO' solo aparece en ['B25']; falta equivalencia en alias_carreras.csv o es carrera nueva/cerrada | (entre periodos) |
| alerta | sin_dato | 12 filas con categoria nulo → 'SIN DATO' | a26_matriz_docentes_consolidados20261208_155456.xlsx |
| alerta | sin_dato | 1 filas con carrera nulo → 'SIN DATO' | b25_matriz_docentes_consolidados20261208_160454.xlsx |
| alerta | sin_dato | 18 filas con categoria nulo → 'SIN DATO' | b25_matriz_docentes_consolidados20261208_160454.xlsx |
| info | calificacion_cero | 2 filas con calif_docencia=0 (= «sin evaluar», confirmado; se conservan en los datos y se excluyen de los promedios) | a26_matriz_docentes_consolidados20261208_155456.xlsx |
| info | calificacion_cero | 453 filas con calif_investigacion=0 (= «sin evaluar», confirmado; se conservan en los datos y se excluyen de los promedios) | a26_matriz_docentes_consolidados20261208_155456.xlsx |
| info | calificacion_cero | 427 filas con calif_gestion=0 (= «sin evaluar», confirmado; se conservan en los datos y se excluyen de los promedios) | a26_matriz_docentes_consolidados20261208_155456.xlsx |
| info | calificacion_cero | 3 filas con calif_docencia=0 (= «sin evaluar», confirmado; se conservan en los datos y se excluyen de los promedios) | b25_matriz_docentes_consolidados20261208_160454.xlsx |
| info | calificacion_cero | 374 filas con calif_investigacion=0 (= «sin evaluar», confirmado; se conservan en los datos y se excluyen de los promedios) | b25_matriz_docentes_consolidados20261208_160454.xlsx |
| info | calificacion_cero | 380 filas con calif_gestion=0 (= «sin evaluar», confirmado; se conservan en los datos y se excluyen de los promedios) | b25_matriz_docentes_consolidados20261208_160454.xlsx |
| info | columnas_vacias | Columnas 100% vacías descartadas: ['Unnamed: 3', 'CODIGO_IES'] | a26_matriz_docentes_consolidados20261208_155456.xlsx |
| info | columnas_vacias | Columnas 100% vacías descartadas: ['Unnamed: 3', 'CODIGO_IES'] | b25_matriz_docentes_consolidados20261208_160454.xlsx |
| info | sin_dato | 206 filas con relacion_ies nulo → 'SIN DATO' | a26_matriz_docentes_consolidados20261208_155456.xlsx |
| info | sin_dato | 185 filas con relacion_ies nulo → 'SIN DATO' | b25_matriz_docentes_consolidados20261208_160454.xlsx |

## Carreras sin equivalencia confirmada
Editar `config/alias_carreras.csv` (alias,canonica,confirmado) y volver a ejecutar la ingesta.