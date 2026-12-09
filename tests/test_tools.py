import duckdb
import pytest

from backend.app.data import ingest
from backend.app.tools import store as st
from backend.app.tools.core import Ctx, run_tool
from tests._persona import persona

INBOX = ingest.settings.inbox_dir
pytestmark = pytest.mark.skipif(len(list(INBOX.glob("*.xlsx"))) < 2, reason="sin archivos en inbox")


@pytest.fixture()
def ctx():
    c = duckdb.connect(":memory:"); c.execute(ingest.SCHEMA); ingest.ingestar(INBOX, c)
    return Ctx(c, st.open_store(":memory:"), "conv1")


def test_q1_docentes_por_sede(ctx):
    r = run_tool(ctx, "query_metric", {"metric": "n_docentes", "group_by": ["sede"], "filters": {"periodo": "a26"}})
    assert r["estado"] == "Lista" and r["result_id"]
    assert {f[0] for f in r["resumen"]["filas"]} == {"MATRIZ", "QUITO", "LATACUNGA"}
    assert r["resumen"]["total"] == 641 and "a26_matriz" in r["fuente"]
    assert r["traza"]["balance"]["ejecutados"] == 5


def test_q2_compare_dedicacion(ctx):
    r = run_tool(ctx, "compare_periods", {"metric": "n_docentes", "group_by": ["dedicacion"], "periods": ["B25", "A26"]})
    assert r["estado"] == "Lista"
    fila = next(f for f in r["resumen"]["filas"] if f[0] == "TIEMPO COMPLETO")
    assert fila[1:4] == [288.0, 306.0, 18.0]


def test_q3_horas_investigacion(ctx):
    r = run_tool(ctx, "query_metric", {"metric": "horas_investigacion", "group_by": ["carrera"], "filters": {"periodo": "A26"}, "top_n": 5})
    assert r["estado"] == "Lista" and len(r["resumen"]["filas"]) == 5
    v = [f[1] for f in r["resumen"]["filas"]]; assert v == sorted(v, reverse=True)


def test_q4_calif_por_carrera_sede(ctx):
    r = run_tool(ctx, "query_metric", {"metric": "prom_calif_docencia", "group_by": ["carrera", "sede"], "filters": {"periodo": "A26"}})
    assert r["estado"] == "Lista"
    assert any(h["motivo"].startswith("Promedio excluye") for h in r["traza"]["hallazgos"])


def test_q5_porcentaje_titulares(ctx):
    r = run_tool(ctx, "query_metric", {"metric": "n_docentes", "group_by": ["categoria"], "filters": {"periodo": "A26"}, "percent": True})
    assert "porcentaje" in r["resumen"]["columnas"]


def test_puerta_periodo_invalido_detiene(ctx):
    r = run_tool(ctx, "query_metric", {"metric": "n_docentes", "filters": {"periodo": "C99"}})
    assert r["estado"] == "Detenida" and r["result_id"] is None
    p = {x["nombre"]: x["estado"] for x in r["traza"]["pasos"]}
    assert p["Verificación"] == "detenido" and p["Consulta"] == "omitido"
    assert "A26" in r["mensaje"] and "B25" in r["mensaje"]


def test_metrica_e_herramienta_invalidas(ctx):
    assert run_tool(ctx, "query_metric", {"metric": "inventada"})["estado"] == "Detenida"
    assert run_tool(ctx, "query_metric", {"metric": "n_docentes", "top_n": 0})["estado"] == "Detenida"
    assert run_tool(ctx, "no_existe", {})["estado"] == "Detenida"


def test_sin_dato(ctx):
    r = run_tool(ctx, "query_metric", {"metric": "n_docentes", "filters": {"periodo": "A26", "sede": "LATACUNGA", "categoria": "TITULAR AGREGADO"}})
    assert r["estado"] == "Sin dato"


def test_cache_y_version(ctx):
    a = {"metric": "n_docentes", "group_by": ["sede"], "filters": {"periodo": "A26"}}
    r1, r2 = run_tool(ctx, "query_metric", a), run_tool(ctx, "query_metric", a)
    assert r1["result_id"] == r2["result_id"] and r2["traza"]["cache_hit"]
    assert not st.is_stale(ctx.db, r1["result_id"], ctx.catalogo["version_datos"])
    assert st.is_stale(ctx.db, r1["result_id"], "otraversion")


def test_resolve_entity(ctx):
    r = run_tool(ctx, "resolve_entity", {"dim": "carrera", "text": "diseno grafico"})
    assert r["resolucion"]["match"] == "DISEÑO DE MEDIOS INTERACTIVOS" and r["resolucion"]["tipo"] == "alias"  # nombre anterior confirmado
    r = run_tool(ctx, "resolve_entity", {"dim": "sede", "text": "guayaquil"})
    assert r["resolucion"]["match"] is None


def test_compare_avisa_carreras_sin_equivalencia(ctx):
    r = run_tool(ctx, "compare_periods", {"metric": "n_docentes", "group_by": ["carrera"], "periods": ["B25", "A26"]})
    assert any("sin dato en uno de los periodos" in h["motivo"] for h in r["traza"]["hallazgos"])


def test_get_person_audita_y_no_expone_pii(ctx):
    P = persona()
    if P is None:
        pytest.skip("sin datos")
    r = run_tool(ctx, "get_person", {"query": P["consulta"]})
    assert r["estado"] == "Lista"
    txt = str(r)
    assert P["cedula"] not in txt and "indoamerica.edu.ec" not in txt
    assert ctx.db.execute("SELECT COUNT(*) FROM auditoria_nominal").fetchone()[0] == 1
    assert run_tool(ctx, "get_person", {"query": "zzzzzz nadie"})["estado"] == "Sin dato"
    assert run_tool(ctx, "get_person", {"query": "ab"})["estado"] == "Detenida"
    assert ctx.db.execute("SELECT COUNT(*) FROM auditoria_nominal").fetchone()[0] == 2  # corta no se audita


def test_trazas_persistidas(ctx):
    run_tool(ctx, "query_metric", {"metric": "n_docentes"})
    assert ctx.db.execute("SELECT COUNT(*) FROM trazas").fetchone()[0] == 1
