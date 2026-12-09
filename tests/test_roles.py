import json

import duckdb
import pytest
from fastapi.testclient import TestClient

from backend.app import roles
from backend.app.agent.agent import Agent
from backend.app.api import create_app
from backend.app.config import settings
from backend.app.data import ingest
from backend.app.tools import store as st
from backend.app.tools.core import Ctx, run_tool
from tests._persona import persona

P = persona()

INBOX = ingest.settings.inbox_dir
datos = pytest.mark.skipif(len(list(INBOX.glob("*.xlsx"))) < 2 or P is None, reason="sin archivos")


def test_matriz_de_permisos():
    assert roles.permitido("rectorado", "auditoria") and roles.permitido("calidad", "auditoria")
    assert not roles.permitido("decano", "auditoria") and roles.permitido("decano", "nominal")
    assert not roles.permitido("administrativo", "nominal") and roles.permitido("administrativo", "entregables")
    assert roles.normalizar(None) == "invitado" == roles.normalizar("hacker")  # rol desconocido → el más restringido
    assert roles.permitido("invitado", "chat") and not roles.permitido("invitado", "entregables")


@pytest.fixture(scope="module")
def con():
    c = duckdb.connect(":memory:"); c.execute(ingest.SCHEMA); ingest.ingestar(INBOX, c); return c


@datos
def test_consulta_nominal_segun_rol(con):
    db = st.open_store(":memory:")
    ok = run_tool(Ctx(con.cursor(), db, "c", rol="decano"), "get_person", {"query": P["consulta"]})
    assert ok["estado"] == "Lista"
    no = run_tool(Ctx(con.cursor(), db, "c", rol="administrativo"), "get_person", {"query": P["consulta"]})
    assert no["estado"] == "Detenida" and "rol no permite" in no["mensaje"] and no["result_id"] is None
    filas = db.execute("SELECT rol FROM auditoria_nominal").fetchall()
    assert filas == [("decano",)]  # solo la consulta realmente servida queda en el registro nominal, con su rol
    assert db.execute("SELECT riesgo FROM trazas WHERE estado='Detenida'").fetchone()[0] == "medio"  # el intento denegado queda en la traza


@datos
def test_agente_respeta_rol_en_consulta_nominal(con):
    ctx = Ctx(con.cursor(), st.open_store(":memory:"), "c", rol="administrativo")
    r = Agent(ctx, llm=lambda m, n, j=False: "x").turn(f"¿Cuántas horas tiene {P['consulta'].upper()} en A26?")
    assert r["estado"] == "Detenida" and P["apellido"] not in r["texto"].upper().replace("Consulta detenida", "")  # sin datos del docente


@datos
def test_api_auditoria_y_entregables_por_rol(con, tmp_path):
    object.__setattr__(settings, "outputs_dir", tmp_path / "out")
    app = create_app(con=con, store_path=tmp_path / "a.sqlite", ingest_on_start=False,
                     agent_factory=lambda ctx, mem: Agent(ctx, llm=lambda m, n, j=False: "x", memory=mem))
    c = TestClient(app)
    assert set(c.get("/api/roles").json()["roles"]) == {"rectorado", "decano", "calidad", "administrativo", "invitado"}
    assert c.get("/api/me", headers={"X-Rol": "decano"}).json()["permisos"] == ["chat", "entregables", "nominal"]
    # auditoría: 403 sin permiso (incluye sin cabecera y rol falso), 200 con permiso
    for h in ({}, {"X-Rol": "decano"}, {"X-Rol": "administrativo"}, {"X-Rol": "superadmin"}):
        assert c.get("/api/audit/summary", headers=h).status_code == 403, h
        assert c.get("/api/audit/traces", headers=h).status_code == 403
    assert c.get("/api/audit/summary", headers={"X-Rol": "rectorado"}).status_code == 200
    assert c.get("/api/audit/nominal", headers={"X-Rol": "calidad"}).status_code == 200
    # entregables: el botón de informe respeta el rol
    body = {"kind": "xlsx", "filters": {"carrera": "MEDICINA"}, "usuario": {"nombre": "Ana", "cargo": "x"}}
    r = c.post("/api/deliver", json=body, headers={"X-Rol": "invitado"}).json()
    assert r["estado"] == "Detenida" and "rol no permite" in r["mensaje"] and r["components"] is None
    assert c.post("/api/deliver", json=body, headers={"X-Rol": "administrativo"}).json()["estado"] == "Lista"
    # el intento denegado quedó en la auditoría
    t = c.get("/api/audit/traces", params={"estado": "Detenida"}, headers={"X-Rol": "calidad"}).json()
    assert any("rol no permite" in (i["primer_hallazgo"] or "") for i in t["items"])
