import json

import docx
import duckdb
import openpyxl
import pytest
from fastapi.testclient import TestClient
from pptx import Presentation

from backend.app.agent.agent import Agent
from backend.app.api import create_app
from backend.app.config import settings
from backend.app.data import ingest
from backend.app.deliver import check, docx_builder, scope, service
from backend.app.tools import store as st
from backend.app.tools.core import Ctx
from tests._flujo import entrevista_de, eventos, responder_agente, responder_api

INBOX = ingest.settings.inbox_dir
pytestmark = pytest.mark.skipif(len(list(INBOX.glob("*.xlsx"))) < 2, reason="sin archivos")
U = {"nombre": "Ana Prueba", "cargo": "Decana de pruebas"}


@pytest.fixture(scope="module")
def con():
    c = duckdb.connect(":memory:"); c.execute(ingest.SCHEMA); ingest.ingestar(INBOX, c); return c


@pytest.fixture()
def ctx(con, tmp_path):
    object.__setattr__(settings, "outputs_dir", tmp_path)
    return Ctx(con.cursor(), st.open_store(":memory:"), "c1")


def test_scope(ctx):
    a = scope.parsear(ctx, "Genera un informe de la planta docente de Medicina y una presentación de 8 diapositivas")
    assert a.carrera == "MEDICINA" and a.n_diapositivas == 8 and a.periodos == ["B25", "A26"]
    a = scope.parsear(ctx, "informe de Derecho en Quito A26"); assert (a.carrera, a.sede, a.periodos) == ("DERECHO", "QUITO", ["A26"])
    assert scope.parsear(ctx, "informe de la educación").ambiguas  # varias carreras de educación
    assert scope.parsear(ctx, "informe C99").invalidos == ["C99"]


def test_docx_ok_y_reabierto(ctx):
    al = scope.parsear(ctx, "informe de medicina")
    r = service.generar(ctx, "docx", al, U, llm=None)
    assert r["estado"] == "Lista" and r["traza"]["balance"]["ejecutados"] == 6
    ruta = next(settings.outputs_dir.glob("*.docx"))
    d = docx.Document(str(ruta))
    assert d.tables[0].cell(2, 1).text == "Ana Prueba" and d.tables[0].cell(1, 3).text.startswith("INF-")
    assert "FOR-INF-2.0-0011" in d.sections[0].header.tables[0].cell(1, 0).text  # encabezado preservado
    assert check.docx_(ruta, set(), {}) != []  # sin cifras permitidas la comprobación SÍ falla (prueba el verificador)


def test_docx_con_llm_que_inventa_cifras_cae_a_determinista(ctx):
    llm = lambda m, n, j=False: "1. Hay 99999 docentes.\n2. El total es 88888 en todo."
    r = service.generar(ctx, "docx", scope.parsear(ctx, "informe de medicina"), U, llm=llm)
    assert r["estado"] == "Lista"
    txt = "\n".join(p.text for p in docx.Document(str(next(settings.outputs_dir.glob("*.docx")))).paragraphs)
    assert "99999" not in txt and "88888" not in txt


def test_xlsx_y_pptx(ctx):
    al = scope.parsear(ctx, "planta docente de derecho")
    rx = service.generar(ctx, "xlsx", al, U); assert rx["estado"] == "Lista"
    wb = openpyxl.load_workbook(str(next(settings.outputs_dir.glob("*.xlsx"))))
    assert wb.sheetnames == ["Resumen", "Datos", "Fuentes y notas"]
    rp = service.generar(ctx, "pptx", al, U); assert rp["estado"] == "Lista"
    prs = Presentation(str(next(settings.outputs_dir.glob("*.pptx"))))
    assert len(prs.slides) == 8 and any(sh.has_chart for sh in prs.slides[2].shapes)


def test_puertas_detienen(ctx, monkeypatch):
    r = service.generar(ctx, "docx", scope.parsear(ctx, "informe C99"), U)
    assert r["estado"] == "Detenida" and "A26" in r["mensaje"]
    p = {x["nombre"]: x["estado"] for x in r["traza"]["pasos"]}
    assert p["Generación"] == "omitido" and p["Verificación de plantilla y cifras"] == "detenido"
    assert service.generar(ctx, "docx", scope.parsear(ctx, "informe de medicina"), {"nombre": ""})["estado"] == "Detenida"
    monkeypatch.setattr(docx_builder, "PLANTILLA", docx_builder.PLANTILLA.with_name("no_existe.docx"))
    assert "plantilla" in service.generar(ctx, "docx", scope.parsear(ctx, "informe de medicina"), U)["mensaje"].lower()
    assert list(settings.outputs_dir.glob("*")) == []  # nada generado


def test_sin_dato(ctx):
    al = scope.Alcance(carrera="MEDICINA", sede="LATACUNGA", periodos=["A26"])
    assert service.generar(ctx, "xlsx", al, U)["estado"] == "Sin dato"


def test_comprobacion_posterior_descarta_archivo_adulterado(ctx, monkeypatch):
    real = docx_builder.construir
    def adulterado(ruta, **kw):
        real(ruta, **kw)
        d = docx.Document(str(ruta)); c = d.tables[1].cell(1, 1)
        c.paragraphs[0].runs[0].text = "98765"; d.save(str(ruta))
    monkeypatch.setattr(docx_builder, "construir", adulterado)
    r = service.generar(ctx, "docx", scope.parsear(ctx, "informe de medicina"), U)
    assert r["estado"] == "Detenida" and "comprobación" in r["mensaje"] and list(settings.outputs_dir.glob("*.docx")) == []
    assert ctx.db.execute("SELECT valor FROM contadores").fetchone()[0] == 0  # el número no se consume


def test_flujo_presentacion_esquema_ajuste_generacion(ctx):
    ag = Agent(ctx, llm=lambda m, n, j=False: "x"); ag.usuario = U
    r = ag.turn("Genera un informe de la planta docente de Medicina y una presentación de 8 diapositivas")
    assert not r["archivos"] and r["entrevistas"][0]["tipos"] == ["docx", "pptx"]  # primero la entrevista
    rr = responder_agente(ctx, ag, r)
    assert rr["confirmacion"] and "Propongo esta presentación" in service.texto_esquema(rr["presentacion"]["esquema"], scope.Alcance(**rr["presentacion"]["alcance"]))
    r = ag.turn("quita la 3"); assert "Propongo" in r["texto"] and len(ag.mem.pendiente["esquema"]) == 5
    r = ag.turn("cambia el título de la 2 a Panorama docente"); assert "Panorama docente" in r["texto"]
    r = ag.turn("genera")
    assert [a["tipo"] for a in r["archivos"]] == ["pptx"] and ag.mem.pendiente is None
    assert len(Presentation(str(next(settings.outputs_dir.glob("*.pptx")))).slides) == 7


def test_api_descarga_y_botones(con, tmp_path):
    object.__setattr__(settings, "outputs_dir", tmp_path / "out")
    app = create_app(con=con, store_path=tmp_path / "t.sqlite", ingest_on_start=False,
                     agent_factory=lambda ctx, mem: Agent(ctx, llm=lambda m, n, j=False: "x", memory=mem))
    c = TestClient(app, headers={"X-Rol": "decano"})
    txt = c.post("/api/chat", json={"message": "Genera un informe de la planta docente de Medicina", "usuario": U}).text
    ev = [(l[6:].strip(), None) for l in txt.splitlines() if l.startswith("event:")]
    data = [json.loads(l[5:]) for l in txt.splitlines() if l.startswith("data:")]
    sol = responder_api(c, entrevista_de(eventos(txt)), U)["a2ui"]["components"][0]
    assert sol["type"] == "confirm_report"  # entrevista → propuesta a confirmar → archivo
    conf = c.post(f"/api/solicitudes/{sol['id']}/confirmar", json={"cambios": {}, "usuario": U}).json()
    dl = conf["components"][0]; assert dl["type"] == "download" and dl["kind"] == "docx"
    f = c.get(dl["url"]); assert f.status_code == 200 and f.content[:2] == b"PK"
    r = c.post("/api/deliver", json={"kind": "xlsx", "filters": {"carrera": "MEDICINA"}, "usuario": U}).json()
    assert r["estado"] == "Lista" and r["components"][0]["kind"] == "xlsx"
    assert c.get("/api/files/nope").status_code == 404


def test_informe_equilibrado_texto_tablas_figuras(ctx):
    r = service.generar(ctx, "docx", scope.parsear(ctx, "informe de medicina"), U, llm=None)
    assert r["estado"] == "Lista"
    d = docx.Document(str(next(settings.outputs_dir.glob("*.docx"))))
    textos = [p.text for p in d.paragraphs]
    ini = next(i for i, t in enumerate(textos) if t.strip().upper().startswith("DESARROLLO"))
    fin = next(i for i, t in enumerate(textos) if t.strip().upper() == "CONCLUSIONES")
    palabras = sum(len(t.split()) for t in textos[ini + 1:fin])
    figuras, tablas = len(d.inline_shapes), len(d.tables) - 2
    assert 0 < figuras < tablas and palabras >= 70 * figuras  # más texto que gráficos, y nunca más figuras que tablas
    todo = "\n".join(textos)
    assert "Tabla 1." in todo and "Figura 1." in todo and "Fuente: matrices consolidadas" in todo
    assert "1.596" in "".join(c.text for t in d.tables for r_ in t.rows for c in r_.cells) or "2.512" in "".join(c.text for t in d.tables for r_ in t.rows for c in r_.cells)  # formato español de miles
    assert "en los periodos B25 y A26" in todo and "variación" in todo.lower() or "incremento" in todo.lower()


def test_analisis_formal_cifras_derivadas():
    from backend.app.deliver.analysis import analisis, n, sintesis
    from backend.app.deliver.datasets import Bloque
    assert (n(1596), n(85.25, 2), n(11.3, 1), n(0)) == ("1.596", "85,25", "11,3", "0")
    b = Bloque("dedicacion", "x", ["Dedicacion", "B25", "A26"], [["TIEMPO PARCIAL", 52.0, 54.0], ["TIEMPO COMPLETO", 32.0, 35.0], ["MEDIO TIEMPO", 9.0, 18.0]], [], [], "docentes", ["r"])
    a = analisis(b, ["B25", "A26"], "Medicina", 2, 1)
    assert "Tabla 2" in a["intro"] and "Figura 1" in a["intro"]
    assert "50,5 %" in a["parrafos"][0] and "54 docentes" in a["parrafos"][0]            # 54 de 107 = 50,5 %
    assert "mayor incremento" in a["parrafos"][1] and "+9 docentes" in a["parrafos"][1]   # medio tiempo 9 → 18


def test_formato_es_de_cifras_en_texto_redactado():
    from backend.app.deliver.content import formato_es
    assert formato_es("89.79 puntos, 1686.4 horas, 2512 horas, año 2026, periodo A26, 641 docentes") == "89,79 puntos, 1.686,4 horas, 2.512 horas, año 2026, periodo A26, 641 docentes"
