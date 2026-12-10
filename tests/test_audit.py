import json

import duckdb
import pytest
from fastapi.testclient import TestClient

from backend.app.agent.agent import Agent
from backend.app.api import create_app
from backend.app.config import settings
from backend.app.data import ingest
from tests._persona import persona
from tests._flujo import entrevista_de, eventos, responder_api

INBOX = ingest.settings.inbox_dir
pytestmark = pytest.mark.skipif(len(list(INBOX.glob("*.xlsx"))) < 2 or persona() is None, reason="sin archivos")
U = {"nombre": "Ana Prueba", "cargo": "Decana"}


class Fake:
    def __call__(self, messages, max_tokens, json_mode=False):
        if json_mode:
            return json.dumps({"tool": "query_metric", "args": {"metric": "n_docentes", "group_by": ["sede"], "filters": {"periodo": "A26"}}})
        return "En A26 hay 641 docentes."


@pytest.fixture(scope="module")
def cli(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("aud")
    object.__setattr__(settings, "outputs_dir", tmp / "out")
    con = duckdb.connect(":memory:"); con.execute(ingest.SCHEMA); ingest.ingestar(INBOX, con)
    c = TestClient(create_app(con=con, store_path=tmp / "a.sqlite", ingest_on_start=False,
                              agent_factory=lambda ctx, mem: Agent(ctx, llm=Fake(), memory=mem)), headers={"X-Rol": "calidad"})
    ids = []
    for msg in ["¿Cuántos docentes hay en A26 por sede?", "¿Cuántos docentes hay en A26 por sede?",   # 2.ª = caché de respuesta
                "¿Cuántos docentes hay en C99?", f"¿Cuántas horas tiene {persona()['consulta'].upper()} en A26?",
                "Genera un informe de la planta docente de Medicina"]:
        t = c.post("/api/chat", json={"message": msg, "usuario": U}).text
        ids.append(next(json.loads(l[5:])["conversation_id"] for l in t.splitlines() if l.startswith("data:") and "conversation_id" in l))
    # el informe Word se genera recién cuando quien lo pidió confirma la propuesta (SPEC §9.1)
    sol = responder_api(c, entrevista_de(eventos(t)), U, ids[-1])["a2ui"]["components"][0]["id"]
    assert c.post(f"/api/solicitudes/{sol}/confirmar", json={"cambios": {}, "usuario": U, "conversation_id": ids[-1]}).json()["estado"] == "Lista"
    return c, ids


def test_trazas_filtros_y_enlace(cli):
    c, ids = cli
    todas = c.get("/api/audit/traces").json()
    assert todas["total"] >= 5 and all(it["conversation_id"] for it in todas["items"])
    det = c.get("/api/audit/traces", params={"estado": "Detenida"}).json()
    assert det["total"] >= 1 and all(i["estado"] == "Detenida" for i in det["items"])
    assert c.get("/api/audit/traces", params={"herramienta": "build_docx"}).json()["total"] == 1
    assert c.get("/api/audit/traces", params={"riesgo": "alto"}).json()["total"] == 0
    assert c.get("/api/audit/traces", params={"desde": "2999-01-01"}).json()["total"] == 0
    assert c.get("/api/audit/traces", params={"q": "C99"}).json()["total"] >= 1
    it = todas["items"][0]
    d = c.get(f"/api/audit/traces/{it['trace_id']}").json()
    assert d["conversation_id"] == it["conversation_id"] and d["conversacion_titulo"] and d["traza"]["pasos"]
    assert c.get(f"/api/conversations/{d['conversation_id']}").status_code == 200  # el enlace abre la conversación
    assert c.get("/api/audit/traces/nope").status_code == 404
    assert any(i["duracion_ms"] is not None for i in todas["items"])


def test_resumen_balance_matriz_y_metricas(cli):
    c, _ = cli
    r = c.get("/api/audit/summary").json()
    b = r["balance"]
    assert b["trazas"] == sum(b["por_estado"].values()) and b["por_estado"]["Detenida"] >= 1 and b["pasos"]["omitido"] >= 1
    assert sum(r["riesgo"]["por_nivel"].values()) == b["trazas"]
    assert {m["herramienta"] for m in r["riesgo"]["matriz"]} >= {"query_metric", "get_person", "build_docx"}
    assert r["consultas_nominales"] == 1
    ctx = r["contexto"]
    assert ctx["llamadas_llm"] >= 2 and ctx["eventos"].get("cache_respuesta") == 1
    assert all(f["pct_max"] < 100 for f in ctx["por_fase"])
    assert r["tiempos"]


def test_nominal_verificaciones_y_actividad(cli):
    c, ids = cli
    n = c.get("/api/audit/nominal").json()
    assert n["total"] == 1 and persona()["apellido"] in n["items"][0]["consulta"].upper()
    assert persona()["cedula"] not in json.dumps(n)  # ni cédula ni correo en el registro
    v = c.get("/api/audit/verifications").json(); assert "items" in v
    act = c.get("/api/audit/activity").json()
    assert {a["tipo"] for a in act} >= {"traza", "nominal"} and act == sorted(act, key=lambda x: x["ts"], reverse=True)
    assert c.get("/api/audit/context").json()["recientes"]
