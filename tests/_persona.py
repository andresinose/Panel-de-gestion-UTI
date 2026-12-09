"""Docente de prueba tomado de los propios datos cargados (nunca escrito en el código: el repositorio es público).
Devuelve None si no hay archivos en data/inbox; los tests que lo necesitan se omiten."""
from __future__ import annotations

import functools
import re
import unicodedata

from backend.app.data import ingest


def _n(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn").upper()


@functools.lru_cache(maxsize=1)
def persona() -> dict | None:
    archivos = sorted(ingest.settings.inbox_dir.glob("a26*.xlsx")) or sorted(ingest.settings.inbox_dir.glob("*.xlsx"))
    if not archivos:
        return None
    df, _ = ingest.leer_archivo(archivos[0])
    nombres = [x for x in df["nombres"].dropna().unique() if isinstance(x, str) and len(x.split()) >= 3]
    for nombre in nombres:
        toks = _n(nombre).split()[:3]
        coinciden = [x for x in nombres if all(t in _n(x) for t in toks)]
        if len(coinciden) == 1:  # consulta de 3 palabras que identifica a un único docente
            fila = df[df["nombres"] == nombre].iloc[0]
            correo = str(fila.get("correo") or "")
            return {"nombre": nombre, "consulta": " ".join(toks).lower(), "apellido": toks[0],
                    "cedula": str(fila["identificacion"]), "correo": correo, "correo_prefijo": correo.split("@")[0] + "@"}
    return None
