"""Informe de calidad de datos → docs/CALIDAD_DATOS.md (SPEC §4.2)."""
from __future__ import annotations

from datetime import datetime

from ..config import settings
from .ingest import connect


def generar_informe() -> str:
    con = connect(read_only=True)
    L = [f"# Informe de calidad de datos — {datetime.now():%Y-%m-%d %H:%M}", "", "## Fuentes vigentes",
         "| Archivo | Periodo | Filas | Versión | Hash |", "|---|---|---|---|---|"]
    for a, p, f, v, h in con.execute(
            "SELECT archivo, periodo, filas, version, substr(hash,1,12) FROM fuentes WHERE vigente ORDER BY periodo").fetchall():
        L.append(f"| {a} | {p} | {f} | {v} | `{h}` |")
    L += ["", "## Hallazgos", "| Nivel | Tema | Detalle | Archivo |", "|---|---|---|---|"]
    for n, t, d, a in con.execute(
            "SELECT nivel, tema, detalle, COALESCE(archivo,'(entre periodos)') FROM calidad ORDER BY nivel, tema").fetchall():
        L.append(f"| {n} | {t} | {d} | {a} |")
    L += ["", "## Carreras sin equivalencia confirmada",
          "Editar `config/alias_carreras.csv` (alias,canonica,confirmado) y volver a ejecutar la ingesta."]
    out = settings.docs_dir / "CALIDAD_DATOS.md"
    out.write_text("\n".join(L), encoding="utf-8")
    return str(out)


if __name__ == "__main__":
    print(generar_informe())
