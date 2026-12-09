"""Catálogo de datos (SPEC §6.2.3): diccionario de dimensiones y métricas + valores válidos.
Es la fuente de verdad que usarán las puertas de validación y el prompt compacto."""
from __future__ import annotations

from .ingest import connect

# Métrica -> (descripción, expresión SQL, unidad). El LLM nunca escribe SQL: elige estas claves.
METRICAS = {
    "n_docentes": ("Docentes distintos", "COUNT(DISTINCT docente_id)", "docentes"),
    "n_registros": ("Filas docente-carrera", "COUNT(*)", "registros"),
    "total_horas": ("Suma de horas totales", "SUM(total_horas)", "horas"),
    "horas_clase": ("Suma de horas de clase", "SUM(horas_clase)", "horas"),
    "horas_tutoria": ("Suma de horas de tutoría", "SUM(horas_tutoria)", "horas"),
    "horas_administra": ("Suma de horas de gestión administrativa", "SUM(horas_administra)", "horas"),
    "horas_investigacion": ("Suma de horas de investigación", "SUM(horas_investigacion)", "horas"),
    "horas_vinculacion": ("Suma de horas de vinculación", "SUM(horas_vinculacion)", "horas"),
    "horas_otras": ("Suma de otras actividades", "SUM(horas_otras)", "horas"),
    "prom_calif_docencia": ("Promedio calificación docencia (excluye 0 = sin evaluar)", "AVG(NULLIF(calif_docencia,0))", "puntos"),
    "prom_calif_investigacion": ("Promedio calificación investigación (excluye 0 = sin evaluar)", "AVG(NULLIF(calif_investigacion,0))", "puntos"),
    "prom_calif_gestion": ("Promedio calificación gestión (excluye 0 = sin evaluar)", "AVG(NULLIF(calif_gestion,0))", "puntos"),
}
DIMENSIONES = {"periodo": "periodo", "sede": "sede", "carrera": "carrera_canonica",
               "dedicacion": "dedicacion", "relacion_ies": "relacion_ies", "categoria": "categoria"}


def valores(dim: str, con=None) -> list[str]:
    con = con or connect(read_only=True)
    col = DIMENSIONES[dim]
    order = "ORDER BY orden" if dim == "periodo" else f"ORDER BY {col}"
    if dim == "periodo":
        return [r[0] for r in con.execute("SELECT codigo FROM periodos ORDER BY orden").fetchall()]
    return [r[0] for r in con.execute(f"SELECT DISTINCT {col} FROM docentes {order}").fetchall()]


def get_catalog(con=None) -> dict:
    con = con or connect(read_only=True)
    return {
        "dimensiones": {d: valores(d, con) for d in DIMENSIONES},
        "metricas": {k: {"descripcion": v[0], "unidad": v[2]} for k, v in METRICAS.items()},
        "fuentes": [dict(zip(("archivo", "periodo", "filas", "version", "hash"), r)) for r in con.execute(
            "SELECT archivo, periodo, filas, version, hash FROM fuentes WHERE vigente ORDER BY periodo").fetchall()],
        "documentos": documentos(con),
        "version_datos": version_datos(con),
    }


def documentos(con) -> list[dict]:
    try:
        return [dict(zip(("doc_id", "archivo", "tipo", "paginas", "version"), r)) for r in con.execute(
            "SELECT doc_id, archivo, tipo, paginas, version FROM documentos WHERE vigente ORDER BY archivo").fetchall()]
    except Exception:  # noqa: BLE001
        return []


def version_datos(con=None) -> str:
    """Huella de los archivos vigentes: base de la caché de resultados (SPEC §6.3)."""
    import hashlib
    con = con or connect(read_only=True)
    hs = [r[0] for r in con.execute("SELECT hash FROM fuentes WHERE vigente ORDER BY hash").fetchall()]
    try:
        hs += [r[0] for r in con.execute("SELECT hash FROM documentos WHERE vigente ORDER BY hash").fetchall()]
    except Exception:  # noqa: BLE001 — base creada antes de la Fase 7
        pass
    return hashlib.sha256("".join(hs).encode()).hexdigest()[:12]
