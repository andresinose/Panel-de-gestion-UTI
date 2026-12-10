"""Confirmación previa del informe Word (SPEC §9.1): preparar → (editar) → confirmar → generar."""
import docx
import duckdb
import pytest

from backend.app.config import settings
from backend.app.data import ingest
from backend.app.deliver import scope, solicitudes
from backend.app.tools import store as st
from backend.app.tools.core import Ctx
from tests.sinteticos import ESPERADO, generar_inbox

ANA = {"nombre": "Ana Solicitante", "cargo": "Decana"}


@pytest.fixture(scope="module")
def con(tmp_path_factory):
    c = duckdb.connect(":memory:"); c.execute(ingest.SCHEMA); ingest.ingestar(generar_inbox(tmp_path_factory.mktemp("in")), c)
    return c


@pytest.fixture()
def ctx(con, tmp_path):
    object.__setattr__(settings, "outputs_dir", tmp_path)
    return Ctx(con.cursor(), st.open_store(":memory:"), "conv1", rol="decano")


def preparar(ctx):
    al = scope.parsear(ctx, f"informe de la planta docente de {ESPERADO['carrera_principal']}")
    return solicitudes.preparar(ctx, al, ANA, llm=None)


def tabla_datos(ruta):
    d = docx.Document(str(ruta))
    return d.tables[0], d.tables[-1]


def test_preparar_propone_sin_generar_archivo(ctx):
    p = preparar(ctx)
    assert p["estado"] == "Pendiente" and p["id"]
    assert p["dirigido_a"] == {"nombre": "Ana Solicitante", "cargo": "Decana"}  # por defecto, el usuario de la sesión
    assert p["alcance"]["carrera"] == ESPERADO["carrera_principal"]
    assert p["asunto"] and p["conclusiones"] and p["recomendaciones"]
    assert list(settings.outputs_dir.glob("*")) == []  # todavía no hay archivo


def test_confirmar_con_otro_destinatario_lo_usa_y_mantiene_elaborado_por(ctx):
    p = preparar(ctx)
    r = solicitudes.confirmar(ctx, p["id"], {"dirigido_a": {"nombre": "Rector Prueba", "cargo": "Rector"}}, ANA)
    assert r["estado"] == "Lista", r["mensaje"]
    datos, validacion = tabla_datos(next(settings.outputs_dir.glob("*.docx")))
    assert datos.cell(2, 1).text == "Rector Prueba" and datos.cell(2, 2).text == "Rector"
    assert validacion.cell(2, 1).text == "Ana Solicitante"  # «Elaborado por» no cambia
    cambios = [h["motivo"] for h in r["traza"]["hallazgos"] if "dirigido" in h["motivo"].lower()]
    assert cambios and "Ana Solicitante" in cambios[0] and "Rector Prueba" in cambios[0]  # antes y después en la traza


def test_campos_no_editables_se_rechazan(ctx):
    p = preparar(ctx)
    r = solicitudes.confirmar(ctx, p["id"], {"numero": "INF-9999", "cifras": [1, 2]}, ANA)
    assert r["estado"] == "Detenida" and "no editable" in r["mensaje"].lower()
    assert list(settings.outputs_dir.glob("*")) == []


def test_solo_quien_solicito_puede_confirmar(ctx):
    p = preparar(ctx)
    r = solicitudes.confirmar(ctx, p["id"], {}, {"nombre": "Otra Persona", "cargo": "x"})
    assert r["estado"] == "Detenida" and "solicitó" in r["mensaje"]


def test_conclusion_editada_con_cifra_no_respaldada_genera_aviso(ctx):
    p = preparar(ctx)
    r = solicitudes.confirmar(ctx, p["id"], {"conclusiones": ["La planta creció a 99999 docentes."]}, ANA)
    assert r["estado"] == "Lista"
    assert any(h["riesgo"] == "medio" and "99999" in h["motivo"] for h in r["traza"]["hallazgos"])


def test_cambiar_alcance_regenera_el_contenido(ctx):
    p = preparar(ctx)
    r = solicitudes.confirmar(ctx, p["id"], {"carrera": "DERECHO"}, ANA)
    assert r["estado"] == "Lista"
    datos, _ = tabla_datos(next(settings.outputs_dir.glob("*.docx")))
    assert "Derecho" in datos.cell(5, 1).text  # el asunto se actualiza con el nuevo alcance


def test_alcance_invalido_se_rechaza(ctx):
    p = preparar(ctx)
    r = solicitudes.confirmar(ctx, p["id"], {"carrera": "ASTRONOMIA"}, ANA)
    assert r["estado"] == "Detenida" and "carrera" in r["mensaje"].lower()


def test_no_se_confirma_dos_veces_y_se_puede_cancelar(ctx):
    p = preparar(ctx)
    assert solicitudes.confirmar(ctx, p["id"], {}, ANA)["estado"] == "Lista"
    assert "ya fue" in solicitudes.confirmar(ctx, p["id"], {}, ANA)["mensaje"]
    q = preparar(ctx)
    assert solicitudes.cancelar(ctx, q["id"], ANA)["estado"] == "Cancelada"
    assert "ya fue" in solicitudes.confirmar(ctx, q["id"], {}, ANA)["mensaje"]


# ---------- Ciclo 2: agente y API ----------
import json  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402

from backend.app.agent.agent import Agent  # noqa: E402
from backend.app.api import create_app  # noqa: E402
from tests._flujo import entrevista_de, responder_agente, responder_api  # noqa: E402


def _sse(texto):
    ev, out = None, []
    for ln in texto.splitlines():
        if ln.startswith("event:"):
            ev = ln[6:].strip()
        elif ln.startswith("data:"):
            out.append((ev, json.loads(ln[5:])))
    return out


def test_agente_propone_confirmacion_en_vez_de_generar_el_word(ctx):
    ag = Agent(ctx, llm=lambda m, n, j=False: "x"); ag.usuario = ANA
    r = ag.turn(f"Genera un informe de la planta docente de {ESPERADO['carrera_principal']}")
    assert r["estado"] == "Aclaración" and not r.get("archivos") and r["entrevistas"]
    conf = responder_agente(ctx, ag, r)["confirmacion"]  # tras la entrevista llega la propuesta a confirmar
    assert conf["id"].startswith("sol_")
    assert list(settings.outputs_dir.glob("*")) == []


def test_api_chat_confirmar_y_descargar(con, tmp_path):
    object.__setattr__(settings, "outputs_dir", tmp_path / "out")
    app = create_app(con=con, store_path=tmp_path / "a.sqlite", ingest_on_start=False,
                     agent_factory=lambda c, m: Agent(c, llm=lambda *a, **k: "x", memory=m))
    cli = TestClient(app, headers={"X-Rol": "decano"})
    ev = _sse(cli.post("/api/chat", json={"message": f"Genera un informe de la planta docente de {ESPERADO['carrera_principal']}", "usuario": ANA}).text)
    msg = responder_api(cli, entrevista_de(ev), ANA, ev[0][1]["conversation_id"])
    comp = msg["a2ui"]["components"][0]
    assert comp["type"] == "confirm_report" and comp["dirigido_a"]["nombre"] == "Ana Solicitante"
    # otra persona no puede confirmarla
    ajena = cli.post(f"/api/solicitudes/{comp['id']}/confirmar", json={"cambios": {}, "usuario": {"nombre": "Intruso"}}).json()
    assert ajena["estado"] == "Detenida"
    r = cli.post(f"/api/solicitudes/{comp['id']}/confirmar",
                 json={"cambios": {"dirigido_a": {"nombre": "Rector Prueba", "cargo": "Rector"}}, "usuario": ANA}).json()
    assert r["estado"] == "Lista" and r["components"][0]["type"] == "download"
    assert cli.get(r["components"][0]["url"]).status_code == 200
    # al reabrir la conversación ya no aparece el formulario sino la descarga
    cid = ev[0][1]["conversation_id"]
    guardado = [m for m in cli.get(f"/api/conversations/{cid}").json()["mensajes"] if m["a2ui"]][0]["a2ui"]["components"]
    assert [c["type"] for c in guardado] == ["download"]


def test_api_cancelar_solicitud(con, tmp_path):
    object.__setattr__(settings, "outputs_dir", tmp_path / "out")
    cli = TestClient(create_app(con=con, store_path=tmp_path / "a.sqlite", ingest_on_start=False), headers={"X-Rol": "decano"})
    ent = cli.post("/api/deliver", json={"kind": "docx", "filters": {"carrera": ESPERADO["carrera_principal"]}, "usuario": ANA}).json()["components"][0]
    assert ent["type"] == "interview"  # el botón «Generar informe» también pasa por la entrevista y la confirmación
    comp = responder_api(cli, ent, ANA)["a2ui"]["components"][0]
    assert comp["type"] == "confirm_report"
    assert cli.post(f"/api/solicitudes/{comp['id']}/cancelar", json={"usuario": ANA}).json()["estado"] == "Cancelada"
    xlsx = cli.post("/api/deliver", json={"kind": "xlsx", "filters": {}, "usuario": ANA}).json()
    assert xlsx["components"][0]["type"] == "download"  # Excel se genera directo (sin textos formales que confirmar)
