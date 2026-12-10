"""Entrevista previa: antes del informe o la presentación el sistema pregunta propósito, audiencia, estilo, balance, contenido y extensión."""
import json

import duckdb
import pytest
from fastapi.testclient import TestClient
from pptx import Presentation

from backend.app.agent.agent import Agent
from backend.app.api import create_app
from backend.app.config import settings
from backend.app.data import ingest
from backend.app.deliver import perfil as pf, scope, solicitudes
from backend.app.tools import store as st
from backend.app.tools.core import Ctx
from tests.sinteticos import ESPERADO, generar_inbox

ANA = {"nombre": "Ana Solicitante", "cargo": "Decana"}
PEDIDO = f"Genera un informe de la planta docente de {ESPERADO['carrera_principal']} para el consejo universitario"


@pytest.fixture(scope="module")
def con(tmp_path_factory):
    c = duckdb.connect(":memory:"); c.execute(ingest.SCHEMA); ingest.ingestar(generar_inbox(tmp_path_factory.mktemp("in")), c)
    return c


@pytest.fixture()
def ctx(con, tmp_path):
    object.__setattr__(settings, "outputs_dir", tmp_path)
    return Ctx(con.cursor(), st.open_store(":memory:"), "conv1", rol="decano")


def iniciar(ctx, tipos=("docx",), pedido=PEDIDO, usuario=ANA):
    return solicitudes.iniciar_entrevista(ctx, list(tipos), scope.parsear(ctx, pedido), usuario, pedido)


# ---------- servicio ----------
def test_iniciar_sugiere_perfil_segun_el_pedido_y_no_genera_nada(ctx):
    e = iniciar(ctx)
    assert e["estado"] == "Pendiente" and e["id"].startswith("ent_")
    assert e["sugerido"]["proposito"] == "comite"  # «para el consejo universitario»
    assert set(e["opciones"]) == {"proposito", "audiencia", "estilo", "balance", "extension", "contenido"}
    assert list(settings.outputs_dir.glob("*")) == []


def test_responder_informe_prepara_la_propuesta_con_ese_perfil(ctx):
    e = iniciar(ctx)
    r = solicitudes.responder_entrevista(ctx, e["id"], {**e["sugerido"], "estilo": "tecnico"}, ANA)
    assert r["estado"] == "Aclaración" and r["confirmacion"]["perfil"]["estilo"] == "tecnico"
    g = solicitudes.confirmar(ctx, r["confirmacion"]["id"], {}, ANA)
    assert g["estado"] == "Lista"
    assert any(h["motivo"].startswith("Perfil del documento:") and "Técnico" in h["motivo"] for h in g["traza"]["hallazgos"])


def test_responder_presentacion_devuelve_esquema_del_largo_elegido(ctx):
    e = iniciar(ctx, ("pptx",), f"presentación de la planta docente de {ESPERADO['carrera_principal']}")
    r = solicitudes.responder_entrevista(ctx, e["id"], {**e["sugerido"], "extension": "breve"}, ANA)
    assert r["presentacion"]["alcance"]["n_diapositivas"] == 5 and len(r["presentacion"]["esquema"]) == 3


def test_las_respuestas_se_recuerdan_para_la_proxima_vez(ctx):
    e = iniciar(ctx, pedido=f"informe de {ESPERADO['carrera_principal']}")
    solicitudes.responder_entrevista(ctx, e["id"], {**e["sugerido"], "estilo": "academico", "balance": "visual"}, ANA)
    otra = iniciar(ctx, pedido=f"informe de {ESPERADO['carrera_principal']}")
    assert otra["sugerido"]["estilo"] == "academico" and otra["sugerido"]["balance"] == "visual"


def test_validaciones_de_la_respuesta(ctx):
    e = iniciar(ctx)
    assert "no válida" in solicitudes.responder_entrevista(ctx, e["id"], {**e["sugerido"], "estilo": "coloquial"}, ANA)["mensaje"]
    assert "solicitó" in solicitudes.responder_entrevista(ctx, e["id"], e["sugerido"], {"nombre": "Otra Persona"})["mensaje"]
    assert solicitudes.responder_entrevista(ctx, e["id"], e["sugerido"], ANA)["estado"] == "Aclaración"
    assert "ya fue" in solicitudes.responder_entrevista(ctx, e["id"], e["sugerido"], ANA)["mensaje"]


# ---------- agente ----------
def test_agente_abre_la_entrevista_para_informe_y_presentacion_pero_no_para_excel(ctx):
    ag = Agent(ctx, llm=lambda *a, **k: "x"); ag.usuario = ANA
    r = ag.turn(PEDIDO)
    assert r["entrevistas"] and not r.get("confirmaciones") and not r.get("archivos") and r["estado"] == "Aclaración"
    r = ag.turn(f"Exporta a Excel la planta docente de {ESPERADO['carrera_principal']}")
    assert [a["tipo"] for a in r["archivos"]] == ["xlsx"]


# ---------- API ----------
def _sse(t):
    ev, out = None, []
    for ln in t.splitlines():
        if ln.startswith("event:"):
            ev = ln[6:].strip()
        elif ln.startswith("data:"):
            out.append((ev, json.loads(ln[5:])))
    return out


def test_api_entrevista_informe_y_presentacion(con, tmp_path):
    object.__setattr__(settings, "outputs_dir", tmp_path / "out")
    app = create_app(con=con, store_path=tmp_path / "a.sqlite", ingest_on_start=False,
                     agent_factory=lambda c, m: Agent(c, llm=lambda *a, **k: "x", memory=m))
    cli = TestClient(app, headers={"X-Rol": "decano"})
    ev = _sse(cli.post("/api/chat", json={"message": f"Genera un informe y una presentación de la planta docente de {ESPERADO['carrera_principal']}",
                                          "usuario": ANA}).text)
    cid = ev[0][1]["conversation_id"]
    ent = next(d for e, d in ev if e == "a2ui")["components"][0]
    assert ent["type"] == "interview" and ent["tipos"] == ["docx", "pptx"]
    r = cli.post(f"/api/entrevistas/{ent['id']}/responder",
                 json={"perfil": {**ent["sugerido"], "extension": "breve"}, "usuario": ANA, "conversation_id": cid}).json()
    msg = r["mensaje"]
    assert msg["a2ui"]["components"][0]["type"] == "confirm_report" and "Propongo esta presentación de 5" in msg["texto"]
    guardados = cli.get(f"/api/conversations/{cid}").json()["mensajes"]
    assert guardados[-1]["texto"] == msg["texto"] and not any(  # la tarjeta de entrevista respondida ya no se muestra
        c["type"] == "interview" for m in guardados if m["a2ui"] for c in m["a2ui"]["components"])
    # la presentación sigue su flujo de esquema en el chat, con el perfil elegido
    fin = _sse(cli.post("/api/chat", json={"message": "genera", "conversation_id": cid, "usuario": ANA}).text)
    assert any(e == "a2ui" and d["components"][0]["kind"] == "pptx" for e, d in fin)
    assert len(Presentation(str(next((tmp_path / "out").glob("*.pptx")))).slides) == 5
