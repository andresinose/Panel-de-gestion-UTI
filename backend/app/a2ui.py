"""A2UI por plantilla desde un result_id (SPEC §6.2.9, §8). El LLM no escribe JSON de UI:
el servidor elige tipo de gráfico y construye componentes; después los valida contra el esquema del catálogo
y comprueba que series y totales coincidan con el resultado."""
from __future__ import annotations

from typing import Annotated, Literal, Union

from pydantic import BaseModel, Field, TypeAdapter

VERSION = "0.1"
MAX_CATEGORIAS = 12
PIE_MAX = 7


# ---------- catálogo de componentes (esquema) ----------
class Serie(BaseModel):
    name: str
    values: list[float | None]


class Chart(BaseModel):
    type: Literal["chart"] = "chart"
    kind: Literal["bar", "line", "pie"]
    title: str
    categories: list[str]
    series: list[Serie] = Field(min_length=1)
    unit: str = ""
    result_id: str


class Table(BaseModel):
    type: Literal["table"] = "table"
    title: str
    columns: list[str]
    rows: list[list[str | float | int | None]]
    result_id: str
    page_size: int = 10


class Kpi(BaseModel):
    type: Literal["kpi"] = "kpi"
    label: str
    value: float
    unit: str = ""
    result_id: str


class Selector(BaseModel):
    dim: str
    label: str
    options: list[str]
    value: str | None = None


class Boton(BaseModel):
    label: str
    action: Literal["export_xlsx", "report_docx", "report_pptx"]
    enabled: bool = False
    hint: str = ""


class Controls(BaseModel):
    type: Literal["controls"] = "controls"
    tool: Literal["query_metric", "compare_periods"]
    args: dict
    selectors: list[Selector] = Field(default_factory=list)
    buttons: list[Boton] = Field(default_factory=list)
    result_id: str


class Descarga(BaseModel):
    type: Literal["download"] = "download"
    label: str
    filename: str
    kind: Literal["docx", "xlsx", "pptx"]
    url: str
    checks: list[str] = Field(default_factory=list)


class ConfirmarInforme(BaseModel):
    """Propuesta de informe Word que quien lo pidió revisa, edita y confirma antes de generarse (SPEC §9.1)."""
    type: Literal["confirm_report"] = "confirm_report"
    id: str
    alcance: dict
    dirigido_a: dict
    asunto: str
    conclusiones: list[str]
    recomendaciones: list[str]
    opciones: dict


class Entrevista(BaseModel):
    """Entrevista previa al informe o la presentación: opciones cerradas con un perfil sugerido."""
    type: Literal["interview"] = "interview"
    id: str
    tipos: list[str]
    sugerido: dict
    opciones: dict


Componente = Annotated[Union[Chart, Table, Kpi, Controls, Descarga, ConfirmarInforme, Entrevista], Field(discriminator="type")]
_adapter = TypeAdapter(list[Componente])


class A2UIError(ValueError):
    pass


NOMBRES = {"n_docentes": "Docentes", "n_registros": "Registros", "total_horas": "Horas totales",
           "horas_clase": "Horas de clase", "horas_tutoria": "Horas de tutoría", "horas_administra": "Horas de gestión",
           "horas_investigacion": "Horas de investigación", "horas_vinculacion": "Horas de vinculación",
           "horas_otras": "Otras horas", "prom_calif_docencia": "Calificación de docencia (prom.)",
           "prom_calif_investigacion": "Calificación de investigación (prom.)",
           "prom_calif_gestion": "Calificación de gestión (prom.)"}
BOTONES = [Boton(label="Exportar a Excel", action="export_xlsx", enabled=True, hint="Libro con Resumen, Datos y Fuentes"),
           Boton(label="Generar informe", action="report_docx", enabled=True, hint="Informe Word con la plantilla institucional"),
           Boton(label="Generar presentación", action="report_pptx", enabled=True, hint="Propone un esquema para su aprobación")]


def _titulo(res: dict) -> str:
    base = NOMBRES.get(res.get("metric", ""), "Resultado")
    if res.get("periods"):
        return f"{base}: {res['periods'][0]} vs {res['periods'][1]}"
    g = res.get("group_by") or []
    f = res.get("filtros") or {}
    per = f.get("periodo")
    return base + (f" por {' y '.join(g)}" if g else "") + (f" · {'/'.join(per)}" if per else "")


def _pivot(cols, filas, dims):
    """Dos dimensiones → categorías (1.ª) × series (2.ª)."""
    cats = list(dict.fromkeys(f[0] for f in filas))
    sers = list(dict.fromkeys(f[1] for f in filas))
    vi = cols.index("valor")
    val = {(f[0], f[1]): f[vi] for f in filas}
    return cats, [Serie(name=str(s), values=[val.get((c, s)) for c in cats]) for s in sers]


def construir(res: dict, *, opciones: dict[str, list[str]] | None = None, tool: str | None = None, args: dict | None = None) -> list[dict]:
    """result payload → lista de componentes A2UI (dicts ya validados)."""
    rid, cols, filas = res["result_id"], res["columnas"], res["filas"]
    comps: list = []
    if res.get("tipo") == "documentos":  # fragmentos citados (búsqueda en documentos)
        comps.append(Table(title="Fragmentos citados", columns=cols, rows=filas, result_id=rid, page_size=5))
        return _validar(comps, res)
    if res.get("docente"):  # consulta nominal: solo tabla
        comps.append(Table(title=f"Carga horaria de {res['docente']}", columns=cols, rows=filas, result_id=rid))
        return _validar(comps, res)
    titulo, unidad = _titulo(res), res.get("unidad", "")
    gb = res.get("group_by") or []
    if res.get("periods"):  # compare_periods
        b, c = res["periods"]
        cuerpo = [f for f in filas if f[cols.index(b)] is not None or f[cols.index(c)] is not None][:MAX_CATEGORIAS]
        comps.append(Chart(kind="bar", title=titulo, unit=unidad, result_id=rid,
                           categories=[str(f[0]) for f in cuerpo],
                           series=[Serie(name=b, values=[f[cols.index(b)] for f in cuerpo]),
                                   Serie(name=c, values=[f[cols.index(c)] for f in cuerpo])]))
    elif not gb:
        comps.append(Kpi(label=titulo, value=filas[0][cols.index("valor")], unit=unidad, result_id=rid))
    elif len(gb) == 1:
        ci, vi = 0, cols.index("valor")
        cuerpo = filas[:MAX_CATEGORIAS]
        kind = "line" if gb[0] == "periodo" else ("pie" if len(cuerpo) <= PIE_MAX and (res.get("metric") in ("n_docentes", "n_registros") or "porcentaje" in cols) and len(filas) <= PIE_MAX else "bar")
        comps.append(Chart(kind=kind, title=titulo, unit=unidad, result_id=rid, categories=[str(f[ci]) for f in cuerpo],
                           series=[Serie(name=NOMBRES.get(res["metric"], "Valor"), values=[f[vi] for f in cuerpo])]))
    else:
        cats, sers = _pivot(cols, filas, gb)
        if gb[0] == "periodo":
            kind = "line"
        else:
            kind = "bar"
        # limitar categorías a las más grandes
        if len(cats) > MAX_CATEGORIAS:
            tot = [sum(s.values[i] or 0 for s in sers) for i in range(len(cats))]
            top = sorted(range(len(cats)), key=lambda i: -tot[i])[:MAX_CATEGORIAS]
            cats = [cats[i] for i in top]
            sers = [Serie(name=s.name, values=[s.values[i] for i in top]) for s in sers]
        if len(sers) > 6:
            sers = sers[:6]
        comps.append(Chart(kind=kind, title=titulo, unit=unidad, result_id=rid, categories=[str(c) for c in cats], series=sers))
    comps.append(Table(title="Detalle", columns=cols, rows=filas, result_id=rid))
    if tool in ("query_metric", "compare_periods") and args is not None and opciones:
        sel = []
        for d in ("periodo", "sede"):
            if d in opciones and not (tool == "compare_periods" and d == "periodo"):
                actual = (args.get("filters") or {}).get(d)
                sel.append(Selector(dim=d, label=d.capitalize(), options=["(todos)"] + opciones[d],
                                    value=(actual[0] if isinstance(actual, list) and actual else actual) or "(todos)"))
        comps.append(Controls(tool=tool, args=args, selectors=sel, buttons=BOTONES, result_id=rid))
    return _validar(comps, res)


def _validar(comps: list, res: dict) -> list[dict]:
    """Esquema + coherencia datos–gráfico (SPEC §6.4.4)."""
    data = [c.model_dump() for c in comps]
    try:
        _adapter.validate_python(data)
    except Exception as e:  # noqa: BLE001
        raise A2UIError(f"A2UI inválido: {e}") from e
    permitidos = {round(float(c), 4) for f in res["filas"] for c in f if isinstance(c, (int, float))}
    for c in data:
        if c["type"] == "chart":
            for s in c["series"]:
                for v in s["values"]:
                    if v is not None and round(float(v), 4) not in permitidos:
                        raise A2UIError(f"Serie '{s['name']}' con valor {v} que no está en el resultado {res['result_id']}")
        if c["type"] == "kpi" and round(c["value"], 4) not in permitidos:
            raise A2UIError("KPI no coincide con el resultado")
        if c["type"] == "table" and c["rows"] != res["filas"]:
            raise A2UIError("Tabla no coincide con el resultado")
        if c["type"] not in ("download", "confirm_report", "interview") and c.get("result_id") not in (None, res["result_id"]):
            raise A2UIError("result_id inconsistente")
    return data


def descargas(archivos: list[dict]) -> list[dict]:
    """Tarjetas de descarga de entregables ya comprobados (SPEC §9)."""
    nombres = {"docx": "Informe Word", "xlsx": "Libro Excel", "pptx": "Presentación PowerPoint"}
    comps = [Descarga(label=nombres[a["tipo"]], filename=a["nombre"], kind=a["tipo"], url=a["url"], checks=a.get("comprobaciones", [])) for a in archivos]
    data = [c.model_dump() for c in comps]
    _adapter.validate_python(data)
    return data


def confirmaciones(propuestas: list[dict]) -> list[dict]:
    data = [ConfirmarInforme(**{k: p[k] for k in ConfirmarInforme.model_fields if k != "type"}).model_dump() for p in propuestas]
    _adapter.validate_python(data)
    return data


def entrevistas(lista: list[dict]) -> list[dict]:
    data = [Entrevista(**{k: e[k] for k in Entrevista.model_fields if k != "type"}).model_dump() for e in lista]
    _adapter.validate_python(data)
    return data


def mensaje(surface_id: str, comps: list[dict]) -> dict:
    return {"a2ui": VERSION, "surface": surface_id, "components": comps}
