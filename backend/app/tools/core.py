"""Herramientas deterministas + puertas de validación (SPEC §6.4–6.5).
El LLM propone (nombre + argumentos); este módulo valida, ejecuta y comprueba."""
from __future__ import annotations

import difflib
import re
from dataclasses import dataclass
from typing import Any, Literal

import pandas as pd
from pydantic import BaseModel, Field, ValidationError

from ..data import catalog as cat
from ..data.ingest import connect, sin_tildes
from . import store as st
from .trace import Traza

MAX_FILAS_LLM = 12  # filas que ve el LLM; el resto vive en el result_id


@dataclass
class Ctx:
    con: Any
    db: Any
    conversation_id: str | None = None
    rol: str | None = None   # rol simulado de quien consulta; None = sin restricción (pruebas, CLI)
    _cat: dict | None = None

    def puede(self, permiso: str) -> bool:
        from .. import roles
        return self.rol is None or roles.permitido(self.rol, permiso)

    @classmethod
    def default(cls, conversation_id=None) -> "Ctx":
        return cls(connect(read_only=True), st.open_store(), conversation_id)

    @property
    def catalogo(self) -> dict:
        if self._cat is None:
            self._cat = cat.get_catalog(self.con)
        return self._cat


# ---------- esquemas de argumentos (validados antes de ejecutar) ----------
class QueryMetricArgs(BaseModel):
    metric: str
    group_by: list[str] = Field(default_factory=list, max_length=2)
    filters: dict[str, str | list[str]] = Field(default_factory=dict)
    order: Literal["asc", "desc"] = "desc"
    top_n: int = Field(20, ge=1, le=100)
    percent: bool = False


class ComparePeriodsArgs(BaseModel):
    metric: str
    group_by: list[str] = Field(default_factory=list, max_length=1)
    periods: list[str] = Field(min_length=2, max_length=2)  # [base, comparado]
    filters: dict[str, str | list[str]] = Field(default_factory=dict)


class ResolveEntityArgs(BaseModel):
    dim: str
    text: str


class SearchDocsArgs(BaseModel):
    query: str = Field(min_length=1)
    doc: str | None = None
    top_k: int = Field(3, ge=1, le=10)  # se recorta a 3 (SPEC §6.2.5)


class SummarizeDocArgs(BaseModel):
    doc: str = Field(min_length=1)
    seccion: str | None = None


class GetPersonArgs(BaseModel):
    query: str = Field(min_length=1)
    periodo: str | None = None


# ---------- resolve_entity ----------
def _norm(s: str) -> str:
    return " ".join(sin_tildes(str(s)).upper().split())


def resolve(ctx: Ctx, dim: str, text: str) -> dict:
    """Coincidencia exacta → única por contención → aproximada (solo sugiere)."""
    vals = ctx.catalogo["dimensiones"][dim]
    n = _norm(text)
    por_norm = {_norm(v): v for v in vals}
    if n in por_norm:
        return {"match": por_norm[n], "tipo": "exacta", "sugerencias": []}
    if dim == "carrera":  # nombres anteriores o alternativos confirmados (config/alias_carreras.csv)
        try:
            for a, c in ctx.con.execute("SELECT alias, canonica FROM alias_carreras WHERE confirmado").fetchall():
                if _norm(a) == n and c in vals:
                    return {"match": c, "tipo": "alias", "sugerencias": []}
        except Exception:  # noqa: BLE001 — base anterior a la tabla de alias
            pass
    cont = [v for k, v in por_norm.items() if n and (n in k or k in n)]
    if len(cont) == 1:
        return {"match": cont[0], "tipo": "contenida", "sugerencias": []}
    cand = cont or [por_norm[k] for k in difflib.get_close_matches(n, list(por_norm), n=3, cutoff=0.5)]
    return {"match": None, "tipo": "ambigua" if cont else "sin_coincidencia", "sugerencias": cand[:5]}


# ---------- puertas ----------
def _puerta_filtros_y_dims(ctx: Ctx, t: Traza, group_by, filters) -> dict | None:
    """Verifica que dims y valores existan. Devuelve filtros normalizados o None si detuvo el flujo."""
    for d in group_by:
        if d not in cat.DIMENSIONES:
            t.detener("Verificación", f"Dimensión '{d}' no existe", "medio",
                      f"Dimensiones válidas: {', '.join(cat.DIMENSIONES)}")
            return None
    norm: dict[str, list[str]] = {}
    for d, v in filters.items():
        if d not in cat.DIMENSIONES:
            t.detener("Verificación", f"Filtro por '{d}' no existe", "medio",
                      f"Dimensiones válidas: {', '.join(cat.DIMENSIONES)}")
            return None
        ok = []
        crudos = [v] if isinstance(v, str) else list(v)
        if len(crudos) == 1 and isinstance(crudos[0], str) and resolve(ctx, d, crudos[0])["match"] is None:
            partes = [p.strip() for p in re.split(r"\s*[,;/]\s*|\s+y\s+", crudos[0]) if p.strip()]
            if len(partes) > 1:  # el modelo a veces escribe varios valores en un solo texto
                crudos = partes
        for x in crudos:
            r = resolve(ctx, d, x)
            if r["match"] is None:
                sug = r["sugerencias"] or ctx.catalogo["dimensiones"][d][:6]
                t.detener("Verificación", f"{d} '{x}' no existe en los datos cargados", "medio",
                          f"Se esperaba uno de: {', '.join(sug)}")
                return None
            if r["tipo"] != "exacta":
                t.hallazgo(f"{d} '{x}' interpretado como '{r['match']}'", "bajo")
            ok.append(r["match"])
        norm[d] = ok
    return norm


def _fuente(ctx: Ctx, periodos: list[str], filtros: dict) -> str:
    fs = [f"{f['archivo']} (hoja reporte)" for f in ctx.catalogo["fuentes"] if not periodos or f["periodo"] in periodos]
    filt = "; ".join(f"{k}={'/'.join(v)}" for k, v in filtros.items()) or "sin filtros"
    return f"{', '.join(fs)} · filtros: {filt}"


def _where(filtros: dict[str, list[str]]):
    cl, pr = [], []
    for d, vs in filtros.items():
        cl.append(f"{cat.DIMENSIONES[d]} IN ({','.join('?' * len(vs))})")
        pr += vs
    return (" WHERE " + " AND ".join(cl)) if cl else "", pr


def _num(x):
    return None if pd.isna(x) else round(float(x), 2)


def _resumen(df: pd.DataFrame, total=None) -> dict:
    """Resumen compacto para el LLM (el detalle completo queda en el result_id)."""
    filas = df.head(MAX_FILAS_LLM).where(df.notna(), None).values.tolist()
    return {"columnas": list(df.columns), "filas": filas, "n_filas": len(df),
            "truncado": len(df) > MAX_FILAS_LLM, "total": total}


# ---------- ejecución común ----------
def _finalizar(ctx: Ctx, t: Traza, tool: str, args: dict, payload: dict | None, key: str | None,
               version: str, sin_dato=False) -> dict:
    t.cerrar(sin_dato=sin_dato)
    rid = None
    if payload is not None and t.estado == "Lista":
        rid = st.put_result(ctx.db, key, tool, args, version, payload)
        payload = {**payload, "result_id": rid}
    td = t.to_dict()
    tid = st.put_trace(ctx.db, td, rid, ctx.conversation_id)
    return {"estado": t.estado, "result_id": rid, "trace_id": tid, "traza": td,
            "resumen": payload["resumen"] if payload and t.estado == "Lista" else None,
            "fuente": payload["fuente"] if payload else None,
            "mensaje": _mensaje(t)}


def _mensaje(t: Traza) -> str:
    if t.estado == "Lista":
        return "ok"
    h = t.hallazgos[0] if t.hallazgos else None
    base = "Sin datos para esa consulta." if t.estado == "Sin dato" else "Consulta detenida."
    return f"{base} {h.motivo}. {h.evidencia}".strip() if h else base


def _entrada(tool, raw, model):
    t = Traza(tool)
    try:
        a = model(**raw)
    except ValidationError as e:
        t.ok("Entrada", evidencia="alerta")
        t.detener("Verificación", "Argumentos inválidos", "medio", "; ".join(
            f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()[:3]))
        return t, None
    t.ok("Entrada")
    return t, a


def _cache(ctx, tool, args, t, v):
    key = st.cache_key(tool, args, v)
    hit = st.get_cached(ctx.db, key)
    return key, hit


def _replay(ctx, t, hit, tool):
    t.cache_hit = True
    t.ok("Verificación", nota="resultado en caché (misma versión de datos)")
    t.ok("Consulta", evidencia="evidencia", nota="caché")
    t.cerrar()
    td = t.to_dict()
    tid = st.put_trace(ctx.db, td, hit["result_id"], ctx.conversation_id)
    return {"estado": "Lista", "result_id": hit["result_id"], "trace_id": tid, "traza": td,
            "resumen": hit["resumen"], "fuente": hit["fuente"], "mensaje": "ok (caché)"}


# ---------- herramientas ----------
def query_metric(ctx: Ctx, **raw) -> dict:
    t, a = _entrada("query_metric", raw, QueryMetricArgs)
    if a is None:
        return _finalizar(ctx, t, "query_metric", raw, None, None, "")
    v = ctx.catalogo["version_datos"]
    if a.metric not in cat.METRICAS:
        t.detener("Verificación", f"Métrica '{a.metric}' no existe", "medio",
                  f"Métricas válidas: {', '.join(cat.METRICAS)}")
        return _finalizar(ctx, t, "query_metric", raw, None, None, v)
    filtros = _puerta_filtros_y_dims(ctx, t, a.group_by, a.filters)
    if filtros is None:
        return _finalizar(ctx, t, "query_metric", raw, None, None, v)
    args = {**a.model_dump(), "filters": filtros}
    key, hit = _cache(ctx, "query_metric", args, t, v)
    if hit:
        return _replay(ctx, t, hit, "query_metric")
    t.ok("Verificación")
    expr = cat.METRICAS[a.metric][1]
    where, params = _where(filtros)
    cols = [cat.DIMENSIONES[d] for d in a.group_by]
    sel = ", ".join(f"{c} AS {d}" for c, d in zip(cols, a.group_by))
    sql = f"SELECT {sel + ', ' if sel else ''}{expr} AS valor FROM docentes{where}" + \
          (f" GROUP BY {', '.join(map(str, range(1, len(cols) + 1)))}" if cols else "")
    df = ctx.con.execute(sql, params).df()
    total = ctx.con.execute(f"SELECT {expr} FROM docentes{where}", params).fetchone()[0]
    n_base = ctx.con.execute(f"SELECT COUNT(*) FROM docentes{where}", params).fetchone()[0]
    if n_base == 0 or df.empty:
        t.ok("Consulta", evidencia="alerta", fuente=_fuente(ctx, filtros.get("periodo", []), filtros))
        t.hallazgo("Los filtros no devolvieron registros", "bajo", "Pruebe con otro periodo, sede o carrera")
        return _finalizar(ctx, t, "query_metric", args, None, key, v, sin_dato=True)
    if "periodo" in a.group_by:
        orden = {p: i for i, p in enumerate(ctx.catalogo["dimensiones"]["periodo"])}
        df = df.sort_values(by="periodo", key=lambda s: s.map(orden), kind="stable")
    else:
        df = df.sort_values("valor", ascending=a.order == "asc", kind="stable")
    df = df.head(a.top_n).reset_index(drop=True)
    df["valor"] = df["valor"].map(_num)
    if a.percent:
        if total:
            df["porcentaje"] = (df["valor"] / float(total) * 100).round(1)
        if a.metric == "n_docentes" and len(a.group_by) == 1:
            t.hallazgo("Un docente en varias filas del grupo se cuenta en cada una; los % pueden sumar más de 100", "bajo")
    if a.metric.startswith("prom_"):
        t.hallazgo("Promedio excluye calificaciones 0 (sin evaluar)", "bajo")
    fuente = _fuente(ctx, filtros.get("periodo", []), filtros)
    t.ok("Consulta", evidencia="evidencia", fuente=fuente)
    payload = {"metric": a.metric, "unidad": cat.METRICAS[a.metric][2], "group_by": a.group_by, "filtros": filtros,
               "columnas": list(df.columns), "filas": df.where(df.notna(), None).values.tolist(),
               "total": _num(total), "fuente": fuente, "version_datos": v, "resumen": _resumen(df, _num(total))}
    return _finalizar(ctx, t, "query_metric", args, payload, key, v)


def compare_periods(ctx: Ctx, **raw) -> dict:
    t, a = _entrada("compare_periods", raw, ComparePeriodsArgs)
    if a is None:
        return _finalizar(ctx, t, "compare_periods", raw, None, None, "")
    v = ctx.catalogo["version_datos"]
    if a.metric not in cat.METRICAS:
        t.detener("Verificación", f"Métrica '{a.metric}' no existe", "medio", f"Métricas válidas: {', '.join(cat.METRICAS)}")
        return _finalizar(ctx, t, "compare_periods", raw, None, None, v)
    pers = []
    for p in a.periods:
        r = resolve(ctx, "periodo", p)
        if r["match"] is None:
            t.detener("Verificación", f"Periodo '{p}' no existe en los datos cargados", "medio",
                      f"Se esperaba uno de: {', '.join(ctx.catalogo['dimensiones']['periodo'])}")
            return _finalizar(ctx, t, "compare_periods", raw, None, None, v)
        pers.append(r["match"])
    if pers[0] == pers[1]:
        t.detener("Verificación", "Los dos periodos son iguales", "bajo", "Indique dos periodos distintos")
        return _finalizar(ctx, t, "compare_periods", raw, None, None, v)
    filtros = _puerta_filtros_y_dims(ctx, t, a.group_by, {k: x for k, x in a.filters.items() if k != "periodo"})
    if filtros is None:
        return _finalizar(ctx, t, "compare_periods", raw, None, None, v)
    args = {"metric": a.metric, "group_by": a.group_by, "periods": pers, "filters": filtros}
    key, hit = _cache(ctx, "compare_periods", args, t, v)
    if hit:
        return _replay(ctx, t, hit, "compare_periods")
    t.ok("Verificación")
    expr = cat.METRICAS[a.metric][1]
    where, params = _where({**filtros, "periodo": pers})
    sel = "".join(f"{cat.DIMENSIONES[d]} AS {d}, " for d in a.group_by)
    grp = ", ".join(str(i + 1) for i in range(1 + len(a.group_by)))
    df = ctx.con.execute(f"SELECT periodo, {sel}{expr} AS valor FROM docentes{where} GROUP BY {grp}", params).df()
    fuente = _fuente(ctx, pers, filtros)
    if df.empty:
        t.ok("Consulta", evidencia="alerta", fuente=fuente)
        t.hallazgo("Los filtros no devolvieron registros en ninguno de los periodos", "bajo")
        return _finalizar(ctx, t, "compare_periods", args, None, key, v, sin_dato=True)
    idx = a.group_by or ["_total"]
    if not a.group_by:
        df["_total"] = "TOTAL"
    pv = df.pivot_table(index=idx, columns="periodo", values="valor", aggfunc="first").reindex(columns=pers)
    pv.columns = [f"{c}" for c in pv.columns]
    b, c = pers
    pv["diferencia"] = pv[c] - pv[b]
    pv["variacion_pct"] = (pv["diferencia"] / pv[b].where(pv[b] != 0) * 100).round(1)
    parciales = pv[pv[[b, c]].isna().any(axis=1)]
    parciales = parciales[parciales.index != "SIN DATO"]  # filas sin valor ya se avisan como «sin dato»; no son carreras sin equivalencia
    if len(parciales):
        nombres = ", ".join(map(str, parciales.index.tolist()[:6]))
        t.hallazgo(f"{len(parciales)} grupo(s) sin dato en uno de los periodos (sin equivalencia o nuevos/cerrados): {nombres}",
                   "medio", "Confirmar equivalencias en config/alias_carreras.csv" if "carrera" in a.group_by else "")
    pv = pv.reset_index().rename(columns={"_total": "grupo"})
    pv = pv.sort_values("diferencia", key=lambda s: s.abs(), ascending=False, na_position="last")
    for col in (b, c, "diferencia"):
        pv[col] = pv[col].map(_num)
    pv["variacion_pct"] = pv["variacion_pct"].map(_num)
    t.ok("Consulta", evidencia="evidencia", fuente=fuente)
    payload = {"metric": a.metric, "unidad": cat.METRICAS[a.metric][2], "periods": pers, "group_by": a.group_by,
               "filtros": filtros, "columnas": list(pv.columns), "filas": pv.where(pv.notna(), None).values.tolist(),
               "fuente": fuente, "version_datos": v, "resumen": _resumen(pv)}
    return _finalizar(ctx, t, "compare_periods", args, payload, key, v)


def resolve_entity(ctx: Ctx, **raw) -> dict:
    t, a = _entrada("resolve_entity", raw, ResolveEntityArgs)
    if a is None:
        return _finalizar(ctx, t, "resolve_entity", raw, None, None, "")
    if a.dim not in cat.DIMENSIONES:
        t.detener("Verificación", f"Dimensión '{a.dim}' no existe", "medio", f"Válidas: {', '.join(cat.DIMENSIONES)}")
        return _finalizar(ctx, t, "resolve_entity", raw, None, None, "")
    t.ok("Verificación")
    r = resolve(ctx, a.dim, a.text)
    t.ok("Consulta", evidencia="lectura", fuente="catálogo de datos")
    if r["match"] is None:
        r["sugerencias"] = r["sugerencias"] or ctx.catalogo["dimensiones"][a.dim][:8]  # sin parecidos: se listan los valores válidos
        t.hallazgo(f"'{a.text}' no coincide con ningún valor de {a.dim}", "bajo", f"Valores válidos: {', '.join(r['sugerencias'])}")
    t.cerrar()
    td = t.to_dict()
    tid = st.put_trace(ctx.db, td, None, ctx.conversation_id)
    return {"estado": "Lista", "trace_id": tid, "traza": td, "resolucion": r, "result_id": None,
            "mensaje": "ok" if r["match"] else f"No existe «{a.text}» en {a.dim}. Valores válidos: {', '.join(r['sugerencias'])}"}


CAMPOS_PERSONA = ["periodo", "sede", "carrera", "dedicacion", "categoria", "total_horas", "horas_clase",
                  "horas_tutoria", "horas_administra", "horas_investigacion", "horas_vinculacion", "horas_otras",
                  "calif_docencia", "calif_investigacion", "calif_gestion"]


def get_person(ctx: Ctx, **raw) -> dict:
    """Consulta nominal: devuelve solo los campos necesarios; nunca cédula ni correo. Siempre audita."""
    t, a = _entrada("get_person", raw, GetPersonArgs)
    if a is None:
        return _finalizar(ctx, t, "get_person", raw, None, None, "")
    v = ctx.catalogo["version_datos"]
    if not ctx.puede("nominal"):
        t.detener("Verificación", "Su rol no permite consultas nominales (por docente)", "medio",
                  "Puede consultar datos agregados (por sede, carrera, dedicación…)")
        return _finalizar(ctx, t, "get_person", raw, None, None, v)
    q = _norm(a.query)
    if len(q) < 4:
        t.detener("Verificación", "Consulta nominal demasiado corta", "bajo", "Indique al menos 4 letras del nombre o la identificación")
        return _finalizar(ctx, t, "get_person", raw, None, None, v)
    per = None
    if a.periodo:
        r = resolve(ctx, "periodo", a.periodo)
        if r["match"] is None:
            t.detener("Verificación", f"Periodo '{a.periodo}' no existe", "medio",
                      f"Se esperaba uno de: {', '.join(ctx.catalogo['dimensiones']['periodo'])}")
            return _finalizar(ctx, t, "get_person", raw, None, None, v)
        per = r["match"]
    t.ok("Verificación", evidencia="alerta", nota="consulta nominal (auditada)")
    pers = ctx.con.execute("SELECT docente_id, nombres FROM personas").fetchall()
    toks = q.split()
    hits = [(i, n) for i, n in pers if all(tk in _norm(n) for tk in toks)]
    if not hits:  # identificación exacta
        row = ctx.con.execute("SELECT docente_id, nombres FROM personas WHERE identificacion=?", [a.query.strip()]).fetchall()
        hits = row
    st.log_nominal(ctx.db, ctx.conversation_id, "[identificación]" if a.query.strip().isdigit() else a.query,
                   hits[0][0] if len(hits) == 1 else None, CAMPOS_PERSONA, len(hits), ctx.rol)
    fuente = _fuente(ctx, [per] if per else [], {"periodo": [per]} if per else {})
    if not hits:
        t.ok("Consulta", evidencia="alerta", fuente=fuente)
        t.hallazgo("No hay docente que coincida", "bajo", "Revise la ortografía o use apellidos y nombres")
        return _finalizar(ctx, t, "get_person", raw, None, None, v, sin_dato=True)
    if len(hits) > 1:
        t.detener("Consulta", f"{len(hits)} docentes coinciden; se necesita precisar", "bajo",
                  "Coincidencias: " + "; ".join(sorted(n for _, n in hits)[:5]))
        return _finalizar(ctx, t, "get_person", raw, None, None, v)
    did, nombre = hits[0]
    w, pr = ("WHERE docente_id=?" + (" AND periodo=?" if per else "")), [did] + ([per] if per else [])
    df = ctx.con.execute(f"SELECT {', '.join(CAMPOS_PERSONA)} FROM docentes {w} ORDER BY periodo", pr).df()
    t.ok("Consulta", evidencia="evidencia", fuente=fuente)
    payload = {"docente": nombre, "columnas": list(df.columns), "filas": df.where(df.notna(), None).values.tolist(),
               "fuente": fuente, "version_datos": v, "resumen": {**_resumen(df), "docente": nombre}}
    # consulta nominal: sin caché compartida (siempre queda auditada); se guarda el result_id igualmente
    return _finalizar(ctx, t, "get_person", {"query": a.query, "periodo": per}, payload,
                      st.cache_key("get_person", {"q": a.query, "p": per, "n": ctx.db.total_changes}, v), v)


_INDICES: dict = {}


def _indice(ctx: Ctx):
    """Índice híbrido en memoria, reconstruido solo cuando cambia la versión de los documentos."""
    from ..docs.search import Indice
    clave = ctx.catalogo["version_datos"]
    if clave not in _INDICES:
        _INDICES.clear()
        rows = ctx.con.execute("SELECT f.doc_id, d.archivo, f.pagina, f.seccion, f.texto, f.aproximada FROM fragmentos f "
                               "JOIN documentos d USING(doc_id) WHERE d.vigente ORDER BY f.doc_id, f.orden").fetchall()
        _INDICES[clave] = Indice([dict(zip(("doc_id", "archivo", "pagina", "seccion", "texto", "aproximada"), r)) for r in rows])
    return _INDICES[clave]


def _resolver_docs(ctx: Ctx, texto: str | None) -> tuple[list[dict], list[dict]]:
    """(coincidencias, todos). Coincide por nombre normalizado o por todas las palabras."""
    docs = ctx.catalogo.get("documentos", [])
    if not texto:
        return docs, docs
    n = _norm(texto)
    tk = [w for w in n.replace(".", " ").replace("_", " ").split() if len(w) > 2]
    return [d for d in docs if n in _norm(d["archivo"]) or (tk and all(w in _norm(d["archivo"]).replace("_", " ") for w in tk))], docs


def _cita(f: dict) -> str:
    return f"{f['archivo']}, pág. {'~' if f.get('aproximada') else ''}{f['pagina']}"


def search_documents(ctx: Ctx, **raw) -> dict:
    """Búsqueda híbrida (BM25 + n-gramas) top-3, fragmentos comprimidos y citados por página."""
    from ..docs.search import comprimir
    t, a = _entrada("search_documents", raw, SearchDocsArgs)
    if a is None:
        return _finalizar(ctx, t, "search_documents", raw, None, None, "")
    v = ctx.catalogo["version_datos"]
    if len(a.query.strip()) < 3:
        t.detener("Verificación", "Consulta demasiado corta", "bajo", "Escriba al menos 3 letras")
        return _finalizar(ctx, t, "search_documents", raw, None, None, v)
    sel, todos = _resolver_docs(ctx, a.doc)
    if not todos:
        t.ok("Verificación")
        t.ok("Consulta", evidencia="alerta", fuente="catálogo de documentos")
        t.hallazgo("No hay documentos PDF/Word cargados", "bajo", "Coloque archivos en data/inbox")
        return _finalizar(ctx, t, "search_documents", raw, None, None, v, sin_dato=True)
    if a.doc and not sel:
        t.detener("Verificación", f"Documento '{a.doc}' no existe", "medio", "Disponibles: " + ", ".join(d["archivo"] for d in todos[:6]))
        return _finalizar(ctx, t, "search_documents", raw, None, None, v)
    args = {"query": a.query.strip(), "doc": [d["doc_id"] for d in sel] if a.doc else None, "top_k": min(a.top_k, 3)}
    key, hit = _cache(ctx, "search_documents", args, t, v)
    if hit:
        return _replay(ctx, t, hit, "search_documents")
    t.ok("Verificación")
    hallazgos = _indice(ctx).buscar(a.query, args["top_k"], {d["doc_id"] for d in sel} if a.doc else None)
    fuente = "; ".join(sorted({_cita(f) for f in hallazgos})) or ", ".join(d["archivo"] for d in sel)
    if not hallazgos:
        t.ok("Consulta", evidencia="alerta", fuente=", ".join(d["archivo"] for d in sel))
        t.hallazgo("Ningún fragmento de los documentos cargados responde a la consulta", "bajo", "Reformule o indique el documento")
        return _finalizar(ctx, t, "search_documents", args, None, key, v, sin_dato=True)
    filas = [[f["archivo"], f["pagina"], f["seccion"], comprimir(f["texto"], a.query)] for f in hallazgos]
    if any(f.get("aproximada") for f in hallazgos):
        t.hallazgo("Paginación de Word aproximada", "bajo")
    t.ok("Consulta", evidencia="evidencia", fuente=fuente)
    cols = ["documento", "pagina", "seccion", "fragmento"]
    payload = {"tipo": "documentos", "query": a.query, "columnas": cols, "filas": filas, "fuente": fuente, "version_datos": v,
               "citas": sorted({_cita(f) for f in hallazgos}),
               "resumen": {"columnas": cols, "filas": filas, "n_filas": len(filas), "truncado": False, "total": None}}
    return _finalizar(ctx, t, "search_documents", args, payload, key, v)


def summarize_document(ctx: Ctx, **raw) -> dict:
    """Resumen precalculado (extractivo, generado al ingestar) del documento o de una sección."""
    t, a = _entrada("summarize_document", raw, SummarizeDocArgs)
    if a is None:
        return _finalizar(ctx, t, "summarize_document", raw, None, None, "")
    v = ctx.catalogo["version_datos"]
    sel, todos = _resolver_docs(ctx, a.doc)
    if not todos:
        t.ok("Verificación"); t.ok("Consulta", evidencia="alerta")
        t.hallazgo("No hay documentos PDF/Word cargados", "bajo")
        return _finalizar(ctx, t, "summarize_document", raw, None, None, v, sin_dato=True)
    if len(sel) != 1:
        motivo = f"Documento '{a.doc}' no existe" if not sel else f"'{a.doc}' coincide con varios documentos"
        t.detener("Verificación", motivo, "medio", "Disponibles: " + ", ".join(d["archivo"] for d in (sel or todos)[:6]))
        return _finalizar(ctx, t, "summarize_document", raw, None, None, v)
    d = sel[0]
    args = {"doc": d["doc_id"], "seccion": a.seccion}
    key, hit = _cache(ctx, "summarize_document", args, t, v)
    if hit:
        return _replay(ctx, t, hit, "summarize_document")
    t.ok("Verificación")
    secs = ctx.con.execute("SELECT seccion, pagina_ini, resumen FROM secciones WHERE doc_id=? ORDER BY pagina_ini", [d["doc_id"]]).fetchall()
    if a.seccion:
        secs = [x for x in secs if _norm(a.seccion) in _norm(x[0])]
        if not secs:
            t.ok("Consulta", evidencia="alerta", fuente=d["archivo"]); t.hallazgo(f"La sección '{a.seccion}' no existe en el documento", "bajo")
            return _finalizar(ctx, t, "summarize_document", args, None, key, v, sin_dato=True)
    res = ctx.con.execute("SELECT resumen FROM documentos WHERE doc_id=? AND vigente", [d["doc_id"]]).fetchone()[0]
    filas = [[d["archivo"], 1, "(documento completo)", res]] if not a.seccion else []
    filas += [[d["archivo"], x[1], x[0], x[2]] for x in secs[:8]]
    fuente = f"{d['archivo']}, págs. {min(r[1] for r in filas)}–{d['paginas']}"
    t.ok("Consulta", evidencia="evidencia", fuente=fuente)
    cols = ["documento", "pagina", "seccion", "fragmento"]
    payload = {"tipo": "documentos", "query": a.doc, "columnas": cols, "filas": filas, "fuente": fuente, "version_datos": v,
               "citas": [f"{d['archivo']}, págs. 1–{d['paginas']}"],
               "resumen": {"columnas": cols, "filas": filas, "n_filas": len(filas), "truncado": len(secs) > 8, "total": None}}
    return _finalizar(ctx, t, "summarize_document", args, payload, key, v)


TOOLS = {"search_documents": search_documents, "summarize_document": summarize_document, "query_metric": query_metric, "compare_periods": compare_periods,
         "resolve_entity": resolve_entity, "get_person": get_person}


def run_tool(ctx: Ctx, name: str, args: dict) -> dict:
    """Punto de entrada único. Herramienta desconocida → respuesta controlada, no excepción."""
    fn = TOOLS.get(name)
    if fn is None:
        t = Traza(name); t.ok("Entrada")
        t.detener("Verificación", f"Herramienta '{name}' no existe", "medio", f"Disponibles: {', '.join(TOOLS)}")
        return _finalizar(ctx, t, name, args, None, None, "")
    return fn(ctx, **(args or {}))
