"""Suite hermética: corre en cualquier equipo (sin data/inbox real, sin red, sin datos personales).
Los valores esperados se calculan desde el propio generador, nunca se escriben a mano."""
import json

import duckdb
import pytest
from fastapi.testclient import TestClient

from backend.app.agent.agent import Agent
from backend.app.api import create_app
from backend.app.config import settings
from backend.app.data import ingest
from backend.app.deliver import scope, service
from backend.app.tools import store as st
from backend.app.tools.core import Ctx, run_tool
from tests.sinteticos import ESPERADO, generar_inbox


@pytest.fixture(scope="module")
def inbox(tmp_path_factory):
    return generar_inbox(tmp_path_factory.mktemp("inbox"))


@pytest.fixture(scope="module")
def con(inbox):
    c = duckdb.connect(":memory:"); c.execute(ingest.SCHEMA); ingest.ingestar(inbox, c)
    return c


@pytest.fixture()
def ctx(con):
    return Ctx(con.cursor(), st.open_store(":memory:"), "s1")


class Fake:
    def __init__(self, plan, red="Resultado verificado."):
        self.plan, self.red = plan, red

    def __call__(self, m, n, json_mode=False):
        return json.dumps(self.plan) if json_mode else self.red


# ---------- generador ----------
def test_generador_crea_dos_periodos_sin_datos_personales_reales(inbox):
    archivos = sorted(p.name for p in inbox.glob("*.xlsx"))
    assert archivos == ["a26_sintetico.xlsx", "b25_sintetico.xlsx"]
    assert ESPERADO["filas"]["A26"] > 0 and ESPERADO["filas"]["B25"] > 0
    assert all(c.startswith("99") for c in ESPERADO["cedulas"])          # cédulas ficticias
    assert all(m.endswith("@ejemplo.edu.ec") for m in ESPERADO["correos"])


# ---------- ingesta ----------
def test_ingesta_limpia_y_separa_datos_personales(con):
    q = lambda s, *p: con.execute(s, list(p)).fetchone()[0]
    for per, n in ESPERADO["filas"].items():
        assert q("SELECT COUNT(*) FROM docentes WHERE periodo=?", per) == n
    assert q("SELECT COUNT(*) FROM docentes WHERE categoria='SIN DATO'") == ESPERADO["categoria_sin_dato"]
    assert q("SELECT COUNT(*) FROM docentes WHERE relacion_ies LIKE '%RELACIÓN%'") > 0       # codificación reparada
    assert q("SELECT COUNT(*) FROM docentes WHERE relacion_ies LIKE '%�%'") == 0
    cols = [d[0] for d in con.execute("SELECT * FROM docentes LIMIT 0").description]
    assert not {"identificacion", "correo", "nombres"} & set(cols)


# ---------- herramientas ----------
def test_docentes_por_sede_coincide_con_el_generador(ctx):
    r = run_tool(ctx, "query_metric", {"metric": "n_docentes", "group_by": ["sede"], "filters": {"periodo": "A26"}})
    assert r["estado"] == "Lista"
    assert {f[0]: f[1] for f in r["resumen"]["filas"]} == ESPERADO["por_sede"]["A26"]


def test_comparacion_avisa_carrera_que_solo_existe_en_un_periodo(ctx):
    r = run_tool(ctx, "compare_periods", {"metric": "n_docentes", "group_by": ["carrera"], "periods": ["B25", "A26"]})
    assert r["estado"] == "Lista"
    assert any(ESPERADO["carrera_solo_b25"] in h["motivo"] for h in r["traza"]["hallazgos"])


def test_periodo_inexistente_detiene_con_sugerencias(ctx):
    r = run_tool(ctx, "query_metric", {"metric": "n_docentes", "filters": {"periodo": "C99"}})
    assert r["estado"] == "Detenida" and "A26" in r["mensaje"] and "B25" in r["mensaje"]


def test_consulta_nominal_no_expone_cedula_ni_correo(ctx):
    r = run_tool(ctx, "get_person", {"query": ESPERADO["persona"]["consulta"]})
    assert r["estado"] == "Lista"
    assert ESPERADO["persona"]["cedula"] not in str(r) and "@ejemplo.edu.ec" not in str(r)


# ---------- agente ----------
def test_agente_responde_con_fuente_usando_llm_simulado(ctx):
    plan = {"tool": "query_metric", "args": {"metric": "n_docentes", "group_by": ["sede"], "filters": {"periodo": "A26"}}}
    total = sum(ESPERADO["por_sede"]["A26"].values())
    r = Agent(ctx, llm=Fake(plan, f"En A26 hay **{total:g}** docentes.")).turn("¿Cuántos docentes hay en A26 por sede?")
    assert r["estado"] == "Lista" and "Fuente:" in r["texto"] and "a26_sintetico.xlsx" in r["texto"]


# ---------- entregables ----------
@pytest.mark.parametrize("tipo", ["docx", "xlsx", "pptx"])
def test_entregables_se_generan_y_comprueban(ctx, tmp_path, tipo):
    object.__setattr__(settings, "outputs_dir", tmp_path)
    al = scope.parsear(ctx, f"informe de la planta docente de {ESPERADO['carrera_principal']}")
    r = service.generar(ctx, tipo, al, {"nombre": "Usuario Sintético", "cargo": "Pruebas"}, llm=None)
    assert r["estado"] == "Lista", r["mensaje"]
    assert len(list(tmp_path.glob(f"*.{tipo}"))) == 1


# ---------- API ----------
def test_api_chat_resumen_y_borrado(con, tmp_path):
    plan = {"tool": "query_metric", "args": {"metric": "n_docentes", "filters": {"periodo": "A26"}}}
    app = create_app(con=con, store_path=tmp_path / "a.sqlite", ingest_on_start=False,
                     agent_factory=lambda c, m: Agent(c, llm=Fake(plan), memory=m))
    cli = TestClient(app, headers={"X-Rol": "calidad"})
    t = cli.post("/api/chat", json={"message": "¿Cuántos docentes hay en A26?", "usuario": {"nombre": "U"}}).text
    cid = next(json.loads(l[5:])["conversation_id"] for l in t.splitlines() if l.startswith("data:") and "conversation_id" in l)
    assert "event: done" in t
    k = {x["key"]: x["value"] for x in cli.get("/api/overview").json()["kpis"]}
    assert k["docentes"] == ESPERADO["docentes_distintos"]["A26"]
    assert cli.delete(f"/api/conversations/{cid}").json()["eliminadas"] == 1
