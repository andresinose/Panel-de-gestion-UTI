"""Ingesta de PDF/Word (SPEC §4.1, Fase 7): hash/versión, fragmentos, resúmenes precalculados, notas de calidad."""
from __future__ import annotations

import hashlib
from datetime import datetime
from pathlib import Path

from ..config import settings
from ..data.ingest import sha256
from . import chunk, extract
from .search import resumen_extractivo

EXTS = (".pdf", ".docx")


def ingestar_documentos(con, inbox: Path | None = None) -> list[dict]:
    inbox = inbox or settings.inbox_dir
    informe = []
    for path in sorted(p for p in inbox.iterdir() if p.suffix.lower() in EXTS and not p.name.startswith("~$")):
        hx = sha256(path)
        if con.execute("SELECT 1 FROM documentos WHERE hash=? AND vigente", [hx]).fetchone():
            informe.append({"archivo": path.name, "estado": "sin_cambios"}); continue
        try:
            paginas = extract.extraer(path)
        except Exception as e:  # noqa: BLE001
            informe.append({"archivo": path.name, "estado": "rechazado", "motivo": f"{type(e).__name__}: {str(e)[:120]}"}); continue
        if not paginas:
            con.execute("INSERT INTO calidad VALUES (?,?,?,?,?,?)", [hx, path.name, "alerta", "documento_sin_texto",
                        "El documento no contiene texto extraíble (¿PDF escaneado?). No se indexó; requiere OCR.", datetime.now()])
            informe.append({"archivo": path.name, "estado": "rechazado", "motivo": "sin texto extraíble (¿escaneado?)"}); continue
        frags = chunk.fragmentar(paginas)
        doc_id = "d_" + hashlib.sha1(path.name.encode()).hexdigest()[:8]
        ver = con.execute("SELECT COALESCE(MAX(version),0) FROM documentos WHERE doc_id=?", [doc_id]).fetchone()[0] + 1
        con.execute("DELETE FROM fragmentos WHERE doc_id=?", [doc_id]); con.execute("DELETE FROM secciones WHERE doc_id=?", [doc_id])
        con.execute("UPDATE documentos SET vigente=false WHERE doc_id=?", [doc_id])
        por_sec: dict[str, list[dict]] = {}
        for f in frags:
            con.execute("INSERT INTO fragmentos VALUES (?,?,?,?,?,?)", [doc_id, f["orden"], f["pagina"], f["seccion"], f["texto"], f["aproximada"]])
            por_sec.setdefault(f["seccion"], []).append(f)
        for sec, fs in por_sec.items():
            con.execute("INSERT INTO secciones VALUES (?,?,?,?)", [doc_id, sec, fs[0]["pagina"], resumen_extractivo([x["texto"] for x in fs], 2, 360)])
        resumen = resumen_extractivo([f["texto"] for f in frags], 3, 520)
        con.execute("INSERT INTO documentos VALUES (?,?,?,?,?,?,?,?,?,?)",
                    [doc_id, path.name, hx, path.suffix.lower().lstrip("."), max(p["pagina"] for p in paginas), len(frags), ver, True,
                     datetime.now(), resumen])
        if path.suffix.lower() == ".docx":
            con.execute("INSERT INTO calidad VALUES (?,?,?,?,?,?)", [hx, path.name, "info", "paginacion_aproximada",
                        "Word no guarda paginación fija: las páginas citadas son aproximadas (saltos de página del documento).", datetime.now()])
        informe.append({"archivo": path.name, "estado": "cargado", "doc_id": doc_id, "paginas": len(paginas), "fragmentos": len(frags), "version": ver})
    return informe


if __name__ == "__main__":
    from ..data.ingest import connect
    c = connect()
    for r in ingestar_documentos(c):
        print(r)
