import json

import docx
import duckdb
import pymupdf
import pytest

from backend.app.agent.agent import Agent, doc_verif_result, resumen_doc_llm
from backend.app.agent.tokens import contar
from backend.app.data import ingest
from backend.app.data.catalog import version_datos
from backend.app.docs import chunk, extract
from backend.app.docs.ingest_docs import ingestar_documentos
from backend.app.docs.search import TOP_K_MAX, comprimir, tokens
from backend.app.tools import core, store as st
from backend.app.tools.core import Ctx, run_tool

PAGINAS = [
    "REGLAMENTO DE CARGA HORARIA DOCENTE\n1. Disposiciones generales\nEl presente reglamento regula la distribución de horas de los docentes de la universidad. "
    "Se aplica a todas las carreras y sedes. La dirección académica es responsable de su cumplimiento.",
    "2. Horas de tutoría\nLos docentes a tiempo completo dedicarán 6 horas semanales a tutorías académicas y acompañamiento estudiantil. "
    "Las tutorías se registran en el sistema institucional cada semana. Los docentes a tiempo parcial dedicarán 2 horas.",
    "3. Investigación y vinculación\nLa investigación se planifica anualmente. Los docentes titulares dedicarán hasta 12 horas semanales a investigación. "
    "La vinculación con la sociedad se registra por proyecto y semestre.",
]


@pytest.fixture()
def inbox(tmp_path):
    d = pymupdf.open()
    for t in PAGINAS:
        pg = d.new_page(); pg.insert_textbox(pymupdf.Rect(50, 50, 550, 780), t, fontsize=11)
    d.save(str(tmp_path / "reglamento_carga_horaria.pdf"))
    d2 = pymupdf.open(); d2.new_page(); d2.save(str(tmp_path / "escaneado.pdf"))  # sin texto
    w = docx.Document(); w.add_heading("Plan de acreditación", 1)
    w.add_paragraph("El plan de acreditación define los criterios de calidad que deben cumplir las carreras. " * 3)
    w.add_page_break(); w.add_heading("Cronograma", 1)
    w.add_paragraph("La visita de evaluación externa se realizará en el mes de octubre de 2027 con tres pares evaluadores.")
    w.save(str(tmp_path / "plan_acreditacion.docx"))
    return tmp_path


@pytest.fixture()
def ctx(inbox):
    c = duckdb.connect(":memory:"); c.execute(ingest.SCHEMA)
    ingestar_documentos(c, inbox)
    core._INDICES.clear()
    return Ctx(c, st.open_store(":memory:"), "c1")


def test_extraccion_y_fragmentos(inbox):
    pg = extract.pdf(inbox / "reglamento_carga_horaria.pdf")
    assert [p["pagina"] for p in pg] == [1, 2, 3] and extract.pdf(inbox / "escaneado.pdf") == []
    fr = chunk.fragmentar(pg)
    assert all(len(f["texto"]) <= 900 for f in fr) and {f["pagina"] for f in fr} == {1, 2, 3}
    assert any("tutoría" in f["seccion"].lower() for f in fr)
    dw = extract.docx_(inbox / "plan_acreditacion.docx")
    assert [p["pagina"] for p in dw] == [1, 2] and all(p["aproximada"] for p in dw)


def test_ingesta_idempotente_version_y_escaneado(inbox):
    c = duckdb.connect(":memory:"); c.execute(ingest.SCHEMA)
    r = {x["archivo"]: x for x in ingestar_documentos(c, inbox)}
    assert r["reglamento_carga_horaria.pdf"]["estado"] == "cargado" and r["escaneado.pdf"]["estado"] == "rechazado"
    assert c.execute("SELECT COUNT(*) FROM calidad WHERE tema='documento_sin_texto'").fetchone()[0] == 1
    assert c.execute("SELECT COUNT(*) FROM calidad WHERE tema='paginacion_aproximada'").fetchone()[0] == 1
    assert c.execute("SELECT resumen FROM documentos WHERE archivo='reglamento_carga_horaria.pdf'").fetchone()[0]
    assert c.execute("SELECT COUNT(*) FROM secciones").fetchone()[0] >= 3
    v1 = version_datos(c)
    assert all(x["estado"] in ("sin_cambios", "rechazado") for x in ingestar_documentos(c, inbox))
    (inbox / "nuevo.docx").write_bytes(b"")  # inválido → rechazado, sin tocar lo demás
    assert {x["archivo"]: x["estado"] for x in ingestar_documentos(c, inbox)}["nuevo.docx"] == "rechazado"
    w = docx.Document(); w.add_paragraph("Documento nuevo con contenido suficiente para indexar en el sistema."); w.save(str(inbox / "otro.docx"))
    ingestar_documentos(c, inbox)
    assert version_datos(c) != v1  # la huella cambia → invalida cachés


def test_busqueda_top3_pagina_y_citas(ctx):
    r = run_tool(ctx, "search_documents", {"query": "¿cuántas horas de tutoría dedican los docentes a tiempo completo?"})
    assert r["estado"] == "Lista" and len(r["resumen"]["filas"]) <= TOP_K_MAX
    top = r["resumen"]["filas"][0]
    assert top[0] == "reglamento_carga_horaria.pdf" and top[1] == 2 and "6 horas" in top[3]
    assert "reglamento_carga_horaria.pdf, pág. 2" in r["fuente"]
    r2 = run_tool(ctx, "search_documents", {"query": "visita de evaluación externa", "top_k": 10})
    assert r2["resumen"]["filas"][0][0] == "plan_acreditacion.docx" and "~" in r2["fuente"]  # página aproximada marcada


def test_busqueda_robusta_a_acentos_y_plurales(ctx):
    r = run_tool(ctx, "search_documents", {"query": "tutorias academicas docente"})
    assert r["resumen"]["filas"][0][1] == 2


def test_sin_dato_y_puertas(ctx):
    assert run_tool(ctx, "search_documents", {"query": "zzzqqq xxyyww"})["estado"] == "Sin dato"
    assert run_tool(ctx, "search_documents", {"query": "ab"})["estado"] == "Detenida"
    d = run_tool(ctx, "search_documents", {"query": "tutorías", "doc": "inexistente"})
    assert d["estado"] == "Detenida" and "reglamento_carga_horaria.pdf" in d["mensaje"]
    assert run_tool(ctx, "search_documents", {"query": "tutorías", "doc": "plan_acreditacion"})["estado"] == "Sin dato"  # filtro por doc
    vacio = Ctx(duckdb.connect(":memory:"), st.open_store(":memory:")); vacio.con.execute(ingest.SCHEMA)
    assert run_tool(vacio, "search_documents", {"query": "tutorías"})["estado"] == "Sin dato"


def test_resumen_precalculado(ctx):
    r = run_tool(ctx, "summarize_document", {"doc": "reglamento"})
    assert r["estado"] == "Lista" and r["resumen"]["filas"][0][2] == "(documento completo)"
    assert run_tool(ctx, "summarize_document", {"doc": "reglamento", "seccion": "tutoría"})["resumen"]["filas"][0][1] == 2
    assert run_tool(ctx, "summarize_document", {"doc": "nada"})["estado"] == "Detenida"


def test_cache_y_presupuesto(ctx):
    a = {"query": "horas de investigación para titulares"}
    r1, r2 = run_tool(ctx, "search_documents", a), run_tool(ctx, "search_documents", a)
    assert r1["result_id"] == r2["result_id"] and r2["traza"]["cache_hit"]
    res = st.get_result(ctx.db, r1["result_id"])
    assert contar(resumen_doc_llm(res)) < 700  # 3 fragmentos comprimidos caben holgadamente en la cuota de resultados (1500)
    assert len(comprimir("Frase corta. " * 80, "frase", 420)) < 520 and tokens("Docentes docente DOCENCIA")[:2] == ["docent", "docent"]


class FakeLLM:
    def __init__(self, plan, red): self.plan, self.red = plan, red
    def __call__(self, m, n, json_mode=False): return json.dumps(self.plan) if json_mode else self.red


def test_agente_documentos_responde_con_cita_y_bloquea_cifras_falsas(ctx):
    plan = {"tool": "search_documents", "args": {"query": "horas de tutoría docentes tiempo completo"}}
    ag = Agent(ctx, llm=FakeLLM(plan, "Según el reglamento, los docentes a tiempo completo dedican 6 horas semanales a tutorías (pág. 2)."))
    r = ag.turn("¿Qué dice el reglamento sobre las horas de tutoría de los docentes a tiempo completo?")
    assert r["estado"] == "Lista" and "6 horas" in r["texto"] and "reglamento_carga_horaria.pdf, pág. 2" in r["texto"]
    ag2 = Agent(ctx, llm=FakeLLM(plan, "Los docentes dedican 99 horas semanales a tutorías."))
    r2 = ag2.turn("Según el documento reglamento, ¿cuántas horas de tutoría deben dedicar los docentes a tiempo completo?")
    assert "99 horas" not in r2["texto"] and "Según los documentos cargados" in r2["texto"]
    assert ctx.db.execute("SELECT COUNT(*) FROM fallos_verificacion WHERE verificador='cifras'").fetchone()[0] >= 1


def test_agente_documentos_sin_dato_sin_llm_de_redaccion(ctx):
    llm = FakeLLM({"tool": "search_documents", "args": {"query": "zzzqqq xxyyww"}}, "invento 1234")
    r = Agent(ctx, llm=llm).turn("¿Qué dice el documento sobre zzzqqq xxyyww?")
    assert r["estado"] == "Sin dato" and "1234" not in r["texto"]


def test_a2ui_fragmentos(ctx):
    from backend.app import a2ui
    r = run_tool(ctx, "search_documents", {"query": "tutorías"})
    comps = a2ui.construir(st.get_result(ctx.db, r["result_id"]))
    assert comps[0]["type"] == "table" and comps[0]["columns"] == ["documento", "pagina", "seccion", "fragmento"]


def test_informe_general_institucional_se_indexa_con_su_estructura(tmp_path):
    """Un informe en el formato FOR-INF-2.0-0011 (tabla de datos generales + secciones numeradas) conserva orden y secciones."""
    from backend.app.deliver import scope, service
    from backend.app.config import settings as cfg
    object.__setattr__(cfg, "outputs_dir", tmp_path / "out")
    if len(list(ingest.settings.inbox_dir.glob("*.xlsx"))) < 2:
        pytest.skip("sin datos")
    c = duckdb.connect(":memory:"); c.execute(ingest.SCHEMA); ingest.ingestar(ingest.settings.inbox_dir, c)
    ctx0 = Ctx(c, st.open_store(":memory:"), "c")
    r = service.generar(ctx0, "docx", scope.parsear(ctx0, "informe de medicina"), {"nombre": "Ana Prueba", "cargo": "Decana"}, llm=None)
    assert r["estado"] == "Lista"
    d = tmp_path / "docs"; d.mkdir()
    import shutil; shutil.copy(next((tmp_path / "out").glob("*.docx")), d / "informe_medicina.docx")
    c2 = duckdb.connect(":memory:"); c2.execute(ingest.SCHEMA); ingestar_documentos(c2, d)
    secs = [x[0] for x in c2.execute("SELECT seccion FROM secciones ORDER BY pagina_ini, rowid").fetchall()]
    assert secs[0] == "DATOS GENERALES" and {"ANTECEDENTES", "ALCANCE", "OBJETIVOS", "RECOMENDACIONES"} <= set(secs)
    assert not any(s.startswith(("1. Docentes por periodo —", "2. En A26", "1. Completar")) for s in secs)  # ítems de lista ≠ títulos
    primero = c2.execute("SELECT texto FROM fragmentos WHERE seccion='DATOS GENERALES' ORDER BY orden LIMIT 1").fetchone()[0]
    assert "Ana Prueba" in primero and "INF-" in primero  # la tabla inicial quedó al comienzo, en su lugar
