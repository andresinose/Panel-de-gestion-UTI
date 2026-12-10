# Reglas del proyecto — Panel de gestión y reportes (Indoamérica)

Idioma: español en código, comentarios, mensajes de commit y documentación. Registrar cada avance en `progress.md`.

## Desarrollo con TDD (obligatorio)

Todo cambio de comportamiento sigue el ciclo clásico, en este orden y mostrándole al usuario la salida de cada paso:

1. **Rojo** — escribir primero una prueba pequeña para un único comportamiento o requisito y **ejecutarla para verificar que falla** por la razón esperada (la función o lógica aún no existe). Si pasa sin cambiar el código, la prueba no sirve: corregirla hasta que falle.
2. **Verde** — escribir el **código mínimo** necesario para que esa prueba pase, sin preocuparse aún por dejarlo perfecto.
3. **Refactorizar** — limpiar (duplicados, nombres, estructura) manteniendo **todas** las pruebas en verde.

Reglas complementarias:
- No escribir código de producción sin una prueba que lo exija. Los arreglos de errores empiezan con una prueba que reproduce el error.
- Pruebas **herméticas**: sin red ni servidor del modelo (`TOKENS_OFFLINE=1` lo fija `tests/conftest.py`), con el LLM simulado (`Fake`/`FakeLLM`) y con **datos sintéticos** (`tests/sinteticos.py`, valores esperados en `ESPERADO`).
- **Nunca** escribir datos personales reales (nombres, cédulas, correos) en pruebas ni en documentación: el repositorio es público. Si hace falta un docente real, tomarlo en tiempo de ejecución (`tests/_persona.py`).
- La calidad de redacción del modelo no se prueba con TDD: se prueba el contrato (herramienta pedida, cifras verificadas, formato) y se mide aparte con `scripts/acceptance.py`.
- Antes de cerrar un cambio: suite completa en verde (backend y front).

## Comandos

```powershell
# Ciclo rápido (≈10 s, herméticas): durante rojo/verde/refactor
python -m pytest -q -m "not lento and not datos_reales"
python -m pytest -q tests/test_<modulo>.py -k <nombre>     # una sola prueba

# Suite completa (incluye verificación con datos reales si existen en data/inbox)
python -m pytest -q

# Cobertura
python -m pytest -q --cov=backend --cov-report=term-missing

# Front (Vitest + Testing Library)
cd frontend; npm test            # una pasada
cd frontend; npm run test:watch  # modo observación durante el ciclo
```

Marcas de pytest: `lento` (más de 3 s, fuera del ciclo rápido) y `datos_reales` (se asigna sola a las pruebas que dependen de `data/inbox`).

## Arquitectura (resumen)
- El LLM propone y redacta; las cifras las calculan herramientas deterministas (`backend/app/tools/core.py`) con puertas de validación y traza.
- Verificadores en código (`backend/app/agent/verify.py`) y comprobación de entregables (`backend/app/deliver/check.py`).
- Más detalle: `README.md`, `SPEC.md`, `PLAN.md`, `docs/MANUAL_OPERACION.md`.
