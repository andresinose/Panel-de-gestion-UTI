import json

import duckdb
import pytest

from backend.app.agent.agent import Agent, extraer_json
from backend.app.agent.budget import ContextBudgeter, ContextoExcedido
from backend.app.agent.memory import SessionMemory
from backend.app.agent.router import clasificar, herramientas_para
from backend.app.agent.verify import numeros_en, parse_num, verify_answer
from backend.app.config import settings
from backend.app.data import ingest
from backend.app.tools import store as st
from backend.app.tools.core import Ctx
from tests._persona import persona

P = persona()

INBOX = ingest.settings.inbox_dir
datos = pytest.mark.skipif(len(list(INBOX.glob("*.xlsx"))) < 2, reason="sin archivos")


@pytest.fixture()
def ctx():
    c = duckdb.connect(":memory:"); c.execute(ingest.SCHEMA); ingest.ingestar(INBOX, c)
    return Ctx(c, st.open_store(":memory:"), "c1")


class FakeLLM:
    """Primer llamado = plan JSON; siguientes = redacción configurable."""
    def __init__(self, plan, redaccion):
        self.plan, self.red, self.n = plan, redaccion, 0

    def __call__(self, messages, max_tokens, json_mode=False):
        self.n += 1
        if json_mode:
            return json.dumps(self.plan)
        r = self.red
        return r.pop(0) if isinstance(r, list) else r


# ---- router / parsing / verificadores (sin datos) ----
def test_router():
    assert clasificar("Hola") == "charla"
    assert clasificar("¿Cuántos docentes hay en A26 por sede?") == "datos"
    assert clasificar("genera una presentación de 8 diapositivas") == "entregable"
    assert clasificar("¿cuál es la capital de Francia?") == "fuera_de_alcance"
    assert herramientas_para("compara B25 y A26")[0] == "compare_periods"
    assert len(herramientas_para("lo que sea")) <= 3


def test_numeros():
    assert parse_num("1.221") == 1221 and parse_num("12,5") == 12.5 and parse_num("306") == 306
    assert numeros_en("En A26 hubo 641 docentes (2026)") == [641.0]


def test_extraer_json():
    assert extraer_json('```json\n{"a":1}\n```') == {"a": 1}
    assert extraer_json('texto {"a":1} fin') == {"a": 1}
    assert extraer_json("nada") is None


def test_budgeter_recorta_y_protege():
    b = ContextBudgeter(max_context=8132)
    hist = [{"role": "user", "content": "x " * 800}, {"role": "assistant", "content": "y " * 800}] * 3
    msgs, pr = b.armar(system="s", herramientas="h", catalogo="c", memoria="m", historial=hist, usuario="hola", max_salida=300)
    assert pr.total_entrada + pr.max_salida <= 8132 and pr.recortes
    assert msgs[-1]["content"] == "hola"
    with pytest.raises(ContextoExcedido):
        ContextBudgeter(max_context=300).armar(system="s " * 500, herramientas="", catalogo="", memoria="", historial=[], usuario="u", max_salida=300)


def test_memoria_resumen_rodante():
    m = SessionMemory(); m.actualizar_estado({"filters": {"periodo": ["A26"]}}, "r_1")
    assert "periodo=A26" in m.texto()
    for i in range(6):
        m.agregar_turno(f"pregunta {i} " * 50, f"respuesta {i} " * 50)
    m.comprimir(lambda t: "resumen")
    assert m.resumen == "resumen" and len(m.historial) == 4 and m.resumenes_disparados == 1


CAT = {"dimensiones": {"periodo": ["B25", "A26"], "sede": ["MATRIZ", "QUITO"], "carrera": ["MEDICINA"]}}


def test_verify_cifras_privacidad_entidades():
    res = {"filas": [["MATRIZ", 395.0]], "total": 395.0, "fuente": "f"}
    assert verify_answer("MATRIZ tiene 395 docentes", res, CAT).ok
    v = verify_answer("MATRIZ tiene 400 docentes", res, CAT); assert not v.ok and v.fallos[0]["verificador"] == "cifras"
    assert not verify_answer("En C99 hay 395", res, CAT).ok
    v = verify_answer("Cédula 1700000001 y a@b.com, 395", res, CAT)
    assert "1700000001" not in v.texto and "a@b.com" not in v.texto
    assert not verify_answer("Hay 5 docentes", None, CAT).ok  # sin dato: nada de cifras


# ---- agente con LLM simulado ----
@datos
def test_agente_flujo_ok(ctx):
    plan = {"tool": "query_metric", "args": {"metric": "n_docentes", "group_by": ["sede"], "filters": {"periodo": "A26"}}}
    a = Agent(ctx, llm=FakeLLM(plan, "En A26 hay 641 docentes: MATRIZ 395 (aprox)."))
    r = a.turn("¿Cuántos docentes hay en A26 por sede?")
    assert r["estado"] == "Lista" and r["result_id"] and "Fuente:" in r["texto"]
    assert a.mem.estado["periodo"] == "A26"
    assert all(m["pct_ventana"] < 100 for m in r["metricas"])


@datos
def test_agente_bloquea_cifra_inventada(ctx):
    plan = {"tool": "query_metric", "args": {"metric": "n_docentes", "group_by": ["sede"], "filters": {"periodo": "A26"}}}
    llm = FakeLLM(plan, ["Hay 9999 docentes.", "Hay 8888 docentes."])
    r = Agent(ctx, llm=llm).turn("¿Cuántos docentes hay en A26 por sede?")
    assert "9999" not in r["texto"] and "8888" not in r["texto"] and "MATRIZ" in r["texto"]  # texto determinista
    assert ctx.db.execute("SELECT COUNT(*) FROM fallos_verificacion WHERE verificador='cifras'").fetchone()[0] == 2


@datos
def test_agente_negativa_controlada_sin_llm_de_redaccion(ctx):
    plan = {"tool": "query_metric", "args": {"metric": "n_docentes", "filters": {"periodo": "C99"}}}
    llm = FakeLLM(plan, "invento 1234")
    r = Agent(ctx, llm=llm).turn("¿Cuántos docentes hay en C99?")
    assert r["estado"] == "Detenida" and "A26" in r["texto"] and "1234" not in r["texto"] and llm.n == 0  # la puerta previa evita gastar LLM


@datos
def test_agente_cache_respuesta(ctx):
    plan = {"tool": "query_metric", "args": {"metric": "n_docentes", "filters": {"periodo": "A26"}}}
    llm = FakeLLM(plan, "Hay 641 docentes en A26.")
    a = Agent(ctx, llm=llm)
    a.mem = SessionMemory(); r1 = a.turn("¿Cuántos docentes hay en A26?")
    a.mem = SessionMemory(); n = llm.n; r2 = a.turn("¿Cuántos docentes hay en A26?")
    assert r2["cache_hit"] and llm.n == n and r1["texto"] == r2["texto"]


@datos
def test_agente_fuera_de_alcance_y_entregables(ctx):
    a = Agent(ctx, llm=FakeLLM({}, ""))
    assert "Solo puedo responder" in a.turn("¿Quién ganó el mundial?")["texto"]
    a.usuario = {"nombre": "Prueba"}
    assert a.turn("Genera una presentación de docentes")["entrevistas"]  # primero la entrevista del documento


@datos
@pytest.mark.skipif(P is None, reason="sin datos")
def test_agente_no_filtra_nombres_en_consulta_agregada(ctx):
    plan = {"tool": "query_metric", "args": {"metric": "n_docentes"}}
    r = Agent(ctx, llm=FakeLLM(plan, f"Hay 1221 registros; {P['nombre']} es docente.")).turn("¿Cuántos docentes hay?")
    assert P["nombre"] not in r["texto"]


def test_formato_de_respuesta_cifras_limpias_y_markdown():
    from backend.app.agent.agent import _n, respuesta_determinista, resumen_para_llm
    assert (_n(256.0), _n(11.30), _n(82.91), _n("A26")) == (256, 11.3, 82.91, "A26")
    res = {"metric": "n_docentes", "unidad": "docentes", "columnas": ["dedicacion", "B25", "A26", "variacion_pct"], "total": None,
           "filas": [["TIEMPO PARCIAL", 256.0, 285.0, 11.3], ["TIEMPO COMPLETO", 288.0, 306.0, 6.2]],
           "resumen": {"columnas": ["dedicacion", "B25", "A26", "variacion_pct"], "filas": [["TIEMPO PARCIAL", 256.0, 285.0, 11.3]], "n_filas": 1, "truncado": False, "total": None}}
    assert "256 | 285 | 11.3" in resumen_para_llm(res) and "256.0" not in resumen_para_llm(res)
    md = respuesta_determinista(res)
    assert md.startswith("**Resultado:") and "- **TIEMPO PARCIAL**: B25 256 · A26 285 · variacion pct 11.3" in md and ".0" not in md
