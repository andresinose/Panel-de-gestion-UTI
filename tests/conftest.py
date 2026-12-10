"""Configuración común de pruebas.
- Pruebas herméticas: el conteo de tokens no consulta al servidor del modelo (TOKENS_OFFLINE=1).
- Marca automáticamente como `datos_reales` las pruebas que dependen de data/inbox."""
import os

os.environ.setdefault("TOKENS_OFFLINE", "1")

import pytest  # noqa: E402

RAZONES_DATOS = ("sin archivos", "sin datos")


def pytest_collection_modifyitems(config, items):
    for item in items:
        for m in item.iter_markers("skipif"):
            if any(r in str(m.kwargs.get("reason", "")) for r in RAZONES_DATOS):
                item.add_marker(pytest.mark.datos_reales)
                break
