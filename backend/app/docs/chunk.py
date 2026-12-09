"""Fragmentación (~250 tokens ≈ 650 caracteres) con metadatos de documento, página y sección."""
from __future__ import annotations

import re

from .extract import es_encabezado

OBJETIVO_CHARS = 650
MAX_CHARS = 900


def _oraciones(t: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.;:!?])\s+|\n+", t) if s.strip()]


def fragmentar(paginas: list[dict]) -> list[dict]:
    """[{pagina, seccion, texto, orden}]. Un fragmento no cruza de página (cita exacta)."""
    out, seccion, orden = [], "(sin sección)", 0
    for pg in paginas:
        buf = ""
        for linea in pg["texto"].splitlines():
            if es_encabezado(linea):
                if buf.strip():
                    orden += 1; out.append({"pagina": pg["pagina"], "seccion": seccion, "texto": buf.strip(), "orden": orden, "aproximada": pg.get("aproximada", False)})
                    buf = ""
                seccion = re.sub(r"^##\s+", "", linea.strip())[:90]
                continue
            for s in _oraciones(linea):
                if len(buf) + len(s) + 1 > OBJETIVO_CHARS and buf:
                    orden += 1; out.append({"pagina": pg["pagina"], "seccion": seccion, "texto": buf.strip(), "orden": orden, "aproximada": pg.get("aproximada", False)})
                    buf = ""
                while len(s) > MAX_CHARS:  # oración gigante
                    orden += 1; out.append({"pagina": pg["pagina"], "seccion": seccion, "texto": s[:MAX_CHARS], "orden": orden, "aproximada": pg.get("aproximada", False)})
                    s = s[MAX_CHARS:]
                buf += (" " if buf else "") + s
        if buf.strip():
            orden += 1; out.append({"pagina": pg["pagina"], "seccion": seccion, "texto": buf.strip(), "orden": orden, "aproximada": pg.get("aproximada", False)})
    return out
