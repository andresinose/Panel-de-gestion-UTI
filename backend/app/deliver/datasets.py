"""Datos del entregable: todo sale de run_tool (con traza y result_id); nada lo calcula el LLM."""
from __future__ import annotations

from dataclasses import dataclass, field

from .. import a2ui
from ..tools import store as st
from ..tools.core import Ctx, run_tool
from .scope import Alcance

ACTIVIDADES = [("horas_clase", "Clase"), ("horas_tutoria", "Tutoría"), ("horas_investigacion", "Investigación"),
               ("horas_vinculacion", "Vinculación"), ("horas_administra", "Gestión"), ("horas_otras", "Otras actividades"),
               ("total_horas", "Total de horas")]
CALIFS = [("prom_calif_docencia", "Docencia"), ("prom_calif_investigacion", "Investigación"), ("prom_calif_gestion", "Gestión")]


@dataclass
class Bloque:
    key: str
    titulo: str
    columnas: list[str]
    filas: list[list]
    categorias: list[str]
    series: list[dict]          # [{name, values}]
    unidad: str
    result_ids: list[str]
    kind: str = "bar"           # tipo de gráfico sugerido
    notas: list[str] = field(default_factory=list)

    def numeros(self) -> set[float]:
        out = set()
        for f in self.filas:
            out |= {float(c) for c in f if isinstance(c, (int, float)) and not isinstance(c, bool)}
        for s in self.series:
            out |= {float(v) for v in s["values"] if v is not None}
        return out


def _ok(r: dict) -> bool:
    return r["estado"] == "Lista"


def _llamar(ctx, tool, args, trazas, avisos):
    r = run_tool(ctx, tool, args)
    trazas.append(r["traza"])
    if r["estado"] == "Detenida":
        raise ValueError(r["mensaje"])
    if r["estado"] == "Sin dato":
        avisos.append(f"Sin datos para {args.get('metric')} con el alcance indicado")
        return None
    return st.get_result(ctx.db, r["result_id"])


def _cruzado(ctx, key, titulo, metric, dim, al: Alcance, trazas, avisos, kind="bar", top=None):
    args = {"metric": metric, "group_by": [dim, "periodo"], "filters": {**al.filtros(), "periodo": al.periodos}, "top_n": 100}
    res = _llamar(ctx, "query_metric", args, trazas, avisos)
    if not res:
        return None
    cats, sers = a2ui._pivot(res["columnas"], res["filas"], [dim, "periodo"])
    orden = {p: i for i, p in enumerate(al.periodos)}
    sers = sorted(sers, key=lambda s: orden.get(s.name, 99))
    if top:
        tot = [sum(s.values[i] or 0 for s in sers) for i in range(len(cats))]
        idx = sorted(range(len(cats)), key=lambda i: -tot[i])[:top]
        cats = [cats[i] for i in idx]; sers = [a2ui.Serie(name=s.name, values=[s.values[i] for i in idx]) for s in sers]
    if not top:  # de mayor a menor en el periodo más reciente (lectura más clara en tablas y gráficos)
        idx = sorted(range(len(cats)), key=lambda i: -(sers[-1].values[i] or 0))
        cats = [cats[i] for i in idx]; sers = [a2ui.Serie(name=s.name, values=[s.values[i] for i in idx]) for s in sers]
    filas = [[c] + [s.values[i] for s in sers] for i, c in enumerate(cats)]
    return Bloque(key, titulo, [dim.capitalize()] + [s.name for s in sers], filas, cats,
                  [s.model_dump() for s in sers], res["unidad"], [res["result_id"]], kind, notas=[])


def _metricas_por_periodo(ctx, key, titulo, lista, al, trazas, avisos, kind="bar"):
    rows, rids, unidad = {}, [], ""
    for metric, etiqueta in lista:
        res = _llamar(ctx, "query_metric", {"metric": metric, "group_by": ["periodo"], "filters": {**al.filtros(), "periodo": al.periodos}}, trazas, avisos)
        if not res:
            continue
        rids.append(res["result_id"]); unidad = res["unidad"]
        rows[etiqueta] = {f[0]: f[1] for f in res["filas"]}
    if not rows:
        return None
    filas = [[et] + [rows[et].get(p) for p in al.periodos] for et in rows]
    sers = [{"name": p, "values": [rows[et].get(p) for et in rows]} for p in al.periodos]
    return Bloque(key, titulo, ["Concepto"] + al.periodos, filas, list(rows), sers, unidad, rids, kind)


def construir(ctx: Ctx, al: Alcance, contenido=None, max_bloques: int | None = None) -> tuple[list[Bloque], list[dict], list[str]]:
    """Devuelve (bloques, trazas de herramientas, avisos). Lanza ValueError si una puerta detiene el flujo.
    `contenido` (perfil de la entrevista) limita los bloques; la evolución total siempre se incluye como contexto."""
    trazas, avisos, B = [], [], []
    args = {"metric": "n_docentes", "group_by": ["periodo"], "filters": {**al.filtros(), "periodo": al.periodos}}
    res = _llamar(ctx, "query_metric", args, trazas, avisos)
    if not res:
        raise LookupError("No hay docentes para el alcance solicitado")
    b = Bloque("total", "Docentes por periodo", ["Periodo", "Docentes"], res["filas"], [f[0] for f in res["filas"]],
               [{"name": "Docentes", "values": [f[1] for f in res["filas"]]}], res["unidad"], [res["result_id"]], "line")
    B.append(b)
    candidatos = [
        ("dedicacion", lambda: _cruzado(ctx, "dedicacion", "Docentes por dedicación", "n_docentes", "dedicacion", al, trazas, avisos)),
        ("categoria", lambda: _cruzado(ctx, "categoria", "Docentes por categoría", "n_docentes", "categoria", al, trazas, avisos)),
        ("sede", lambda: None if al.sede else _cruzado(ctx, "sede", "Docentes por sede", "n_docentes", "sede", al, trazas, avisos)),
        ("horas", lambda: _metricas_por_periodo(ctx, "horas", "Horas por actividad (suma)", ACTIVIDADES[:-1] + ACTIVIDADES[-1:], al, trazas, avisos)),
        ("calif", lambda: _metricas_por_periodo(ctx, "calif", "Calificación promedio (sin evaluar excluido)", CALIFS, al, trazas, avisos)),
        ("carreras_inv", lambda: None if al.carrera else _cruzado(ctx, "carreras_inv", "Carreras con más horas de investigación",
                                                                  "horas_investigacion", "carrera", al, trazas, avisos, top=8)),
    ]
    for clave, construir_bloque in candidatos:
        if max_bloques and len(B) >= max_bloques:
            break
        if contenido is not None and clave not in contenido:
            continue
        blq = construir_bloque()
        if blq:
            B.append(blq)
    return B, trazas, avisos


def etiqueta_periodos(ctx, pers):
    return ", ".join(pers)


def frase_destacada(b: Bloque) -> str:
    """Frase determinista sobre el bloque (cifras tomadas del propio bloque)."""
    if b.key == "total":
        v = [f"{f[0]}: {f[1]:g}" for f in b.filas]
        return "Docentes por periodo — " + "; ".join(v) + "."
    if not b.categorias or not b.series:
        return ""
    s = b.series[-1]
    pares = [(c, v) for c, v in zip(b.categorias, s["values"]) if v is not None and c != "Total de horas"]
    if not pares:
        return ""
    top = max(pares, key=lambda x: x[1])
    return f"En {s['name']}, el mayor valor de «{b.titulo.lower()}» corresponde a {top[0]} ({top[1]:g} {b.unidad})."
