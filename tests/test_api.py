import json

import duckdb
import pytest
from fastapi.testclient import TestClient

from backend.app import a2ui
from backend.app.agent.agent import Agent
from backend.app.api import create_app
from backend.app.data import ingest
from backend.app.tools import store as st
from backend.app.tools.core import Ctx, run_tool

INBOX = ingest.settings.inbox_dir
pytestmark = pytest.mark.skipif(len(list(INBOX.glob("*.xlsx"))) < 2, reason="sin archivos")


class Fake:
    def __init__(self, plan, red): self.plan, self.red = plan, red
    def __call__(self, messages, max_tokens, json_mode=False):
        return json.dumps(self.plan) if json_mode else self.red


@pytest.fixture(scope="module")
def con():
    c = duckdb.connect(":memory:"); c.execute(ingest.SCHEMA); ingest.ingestar(INBOX, c); return c


def mk(con, plan, red):
    return TestClient(create_app(con=con, store_path=":memory:" if False else None, agent_factory=lambda ctx, mem: Agent(ctx, llm=Fake(plan, red), memory=mem), ingest_on_start=False))


def sse(resp):
    ev, out = None, []
    for ln in resp.text.splitlines():
        if ln.startswith("event:"): ev = ln[6:].strip()
        elif ln.startswith("data:"): out.append((ev, json.loads(ln[5:])))
    return out


def test_chat_stream_a2ui_y_persistencia(con, tmp_path):
    app = create_app(con=con, store_path=tmp_path / "t.sqlite", ingest_on_start=False,
                     agent_factory=lambda ctx, mem: Agent(ctx, llm=Fake({"tool": "query_metric", "args": {"metric": "n_docentes", "group_by": ["sede"], "filters": {"periodo": "A26"}}}, "En A26 hay 641 docentes."), memory=mem))
    c = TestClient(app)
    r = c.post("/api/chat", json={"message": "¿Cuántos docentes hay en A26 por sede?", "usuario": {"nombre": "Ana", "cargo": "Decana"}})
    ev = sse(r); nombres = [e for e, _ in ev]
    assert nombres[0] == "meta" and "text" in nombres and "a2ui" in nombres and nombres[-1] == "done"
    ui = next(d for e, d in ev if e == "a2ui")
    tipos = [x["type"] for x in ui["components"]]
    assert tipos == ["chart", "table", "controls"] and ui["components"][0]["kind"] == "pie"
    cid = ev[0][1]["conversation_id"]
    conv = c.get(f"/api/conversations/{cid}").json()
    assert [m["rol"] for m in conv["mensajes"]] == ["user", "assistant"]
    assert conv["mensajes"][1]["traza"]["balance"]["ejecutados"] == 5 and conv["mensajes"][1]["a2ui"]
    assert c.get("/api/conversations").json()[0]["titulo"].startswith("¿Cuántos")


def test_negativa_sin_a2ui(con, tmp_path):
    c = TestClient(create_app(con=con, store_path=tmp_path / "t.sqlite", ingest_on_start=False,
                              agent_factory=lambda ctx, mem: Agent(ctx, llm=Fake({}, ""), memory=mem)))
    ev = sse(c.post("/api/chat", json={"message": "¿Cuántos docentes hay en C99?"}))
    assert "a2ui" not in [e for e, _ in ev] and ev[-1][1]["estado"] == "Detenida"


def test_rerun_sin_llm_y_catalogo(con, tmp_path):
    c = TestClient(create_app(con=con, store_path=tmp_path / "t.sqlite", ingest_on_start=False))
    r = c.post("/api/rerun", json={"tool": "query_metric", "args": {"metric": "n_docentes", "group_by": ["sede"], "filters": {"periodo": "B25", "sede": "(todos)"}}}).json()
    assert r["estado"] == "Lista" and r["a2ui"]["components"][0]["series"][0]["values"] == [348.0, 211.0, 21.0]
    assert c.get("/api/catalog").json()["dimensiones"]["periodo"] == ["B25", "A26"]
    bad = c.post("/api/rerun", json={"tool": "query_metric", "args": {"metric": "n_docentes", "filters": {"periodo": "C99"}}}).json()
    assert bad["estado"] == "Detenida" and bad["a2ui"] is None


def test_a2ui_variantes_y_validacion(con):
    ctx = Ctx(con.cursor(), st.open_store(":memory:"))
    def comps(tool, args):
        r = run_tool(ctx, tool, args); res = st.get_result(ctx.db, r["result_id"])
        return a2ui.construir(res, opciones=ctx.catalogo["dimensiones"], tool=tool, args=args), res
    c, _ = comps("query_metric", {"metric": "n_docentes", "filters": {"periodo": "A26"}}); assert c[0]["type"] == "kpi" and c[0]["value"] == 641
    c, _ = comps("query_metric", {"metric": "n_docentes", "group_by": ["periodo", "sede"]}); assert c[0]["kind"] == "line" and len(c[0]["series"]) == 3
    c, _ = comps("query_metric", {"metric": "horas_investigacion", "group_by": ["carrera"], "filters": {"periodo": "A26"}}); assert c[0]["kind"] == "bar" and len(c[0]["categories"]) == 12
    c, res = comps("compare_periods", {"metric": "n_docentes", "group_by": ["dedicacion"], "periods": ["B25", "A26"]}); assert [s["name"] for s in c[0]["series"]] == ["B25", "A26"]
    # un gráfico manipulado no pasa la verificación de coherencia
    bad = dict(res); bad["filas"] = [[f[0], 1.23456] + f[2:] for f in res["filas"]]
    ok_comps = [a2ui.Chart(kind="bar", title="x", categories=["a"], series=[a2ui.Serie(name="s", values=[999.0])], result_id=res["result_id"])]
    with pytest.raises(a2ui.A2UIError): a2ui._validar(ok_comps, res)
    with pytest.raises(a2ui.A2UIError): a2ui._validar([a2ui.Table(title="t", columns=["a"], rows=[["z"]], result_id=res["result_id"])], res)


def test_overview_resumen_institucional(con, tmp_path):
    c = TestClient(create_app(con=con, store_path=tmp_path / "o.sqlite", ingest_on_start=False))
    d = c.get("/api/overview").json()
    k = {x["key"]: x for x in d["kpis"]}
    assert d["periodo_actual"] == "A26" and d["periodo_previo"] == "B25"
    assert k["docentes"]["value"] == 641 and k["docentes"]["prev_value"] == 580 and k["docentes"]["delta_pct"] == 10.5
    assert 0 < k["tc"]["value"] < 100 and k["cal"]["unit"].startswith("puntos")
    assert [ch["title"] for ch in d["charts"]] == ["Docentes por sede", "Docentes por dedicación", "Docentes por categoría"]
    sede = d["charts"][0]
    assert [s["name"] for s in sede["series"]] == ["B25", "A26"] and sede["categories"][0] == "MATRIZ"  # mayor a menor en A26
    assert sede["series"][1]["values"][0] == 395


def test_borrar_conversaciones_conserva_la_auditoria(con, tmp_path):
    from backend.app.agent.agent import Agent as _A
    app = create_app(con=con, store_path=tmp_path / "d.sqlite", ingest_on_start=False,
                     agent_factory=lambda ctx, mem: _A(ctx, llm=Fake({"tool": "query_metric", "args": {"metric": "n_docentes", "filters": {"periodo": "A26"}}}, "Hay 641 docentes."), memory=mem))
    c = TestClient(app, headers={"X-Rol": "calidad"})
    ids = []
    for q in ("¿Cuántos docentes hay en A26?", "¿Cuántos docentes hay en A26 por favor?"):
        t = c.post("/api/chat", json={"message": q, "usuario": {"nombre": "Ana", "cargo": "x"}}).text
        ids.append(next(json.loads(l[5:])["conversation_id"] for l in t.splitlines() if l.startswith("data:") and "conversation_id" in l))
    antes = c.get("/api/audit/traces").json()["total"]
    assert c.delete(f"/api/conversations/{ids[0]}").json() == {"ok": True, "eliminadas": 1}
    assert c.get(f"/api/conversations/{ids[0]}").status_code == 404 and c.delete(f"/api/conversations/{ids[0]}").status_code == 404
    assert [x["id"] for x in c.get("/api/conversations").json()] == [ids[1]]
    assert c.get("/api/audit/traces").json()["total"] == antes  # la auditoría no se borra con la conversación
    act = c.get("/api/audit/activity").json()
    assert any(a["tipo"] == "eliminacion" and "rol calidad" in a["detalle"] and "Ana" in a["detalle"] for a in act)
    assert c.delete("/api/conversations").json()["eliminadas"] == 1 and c.get("/api/conversations").json() == []
