# Prueba de carga — 2026-12-09 11:06

API `http://127.0.0.1:8000` · cupo de turnos simultáneos hacia Qwen: 4 · 3 turnos por usuario (preguntas de datos reales, **distintas en cada turno** (no se miden aciertos de la caché de respuestas)).

| Usuarios | Turnos | OK | Errores | En cola | p50 (s) | p95 (s) | Máx (s) | Turnos/min |
|---|---|---|---|---|---|---|---|---|
| 1 | 3 | 3 | 0 | 0 | 4.2 | 4.3 | 4.3 | 13.0 |
| 4 | 12 | 12 | 0 | 0 | 4.8 | 6.7 | 6.7 | 37.9 |
| 8 | 24 | 24 | 0 | 20 | 10.3 | 12.5 | 13.5 | 41.7 |
| 12 | 36 | 36 | 0 | 32 | 17.4 | 21.6 | 21.6 | 36.5 |