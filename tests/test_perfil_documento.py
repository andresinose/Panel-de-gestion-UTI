"""El perfil de la entrevista cambia el contenido, el peso de las figuras y la redacción (sin romper las comprobaciones)."""
import docx
import duckdb
import pytest
from pptx import Presentation

from backend.app.config import settings
from backend.app.data import ingest
from backend.app.deliver import datasets, perfil as pf, scope, service
from backend.app.tools import store as st
from backend.app.tools.core import Ctx
from tests.sinteticos import ESPERADO, generar_inbox

U = {"nombre": "Ana Solicitante", "cargo": "Decana"}


@pytest.fixture(scope="module")
def con(tmp_path_factory):
    c = duckdb.connect(":memory:"); c.execute(ingest.SCHEMA); ingest.ingestar(generar_inbox(tmp_path_factory.mktemp("in")), c)
    return c


@pytest.fixture()
def ctx(con, tmp_path):
    object.__setattr__(settings, "outputs_dir", tmp_path)
    return Ctx(con.cursor(), st.open_store(":memory:"), "c", rol="decano")


def alcance(ctx):
    return scope.parsear(ctx, f"informe de la planta docente de {ESPERADO['carrera_principal']}")


def word(ctx, **cambios):
    p = pf.validar({**pf.recomendado("docx").to_dict(), **cambios})[0]
    r = service.generar(ctx, "docx", alcance(ctx), U, ajustes={"perfil": p})
    assert r["estado"] == "Lista", r["mensaje"]
    ruta = max(settings.outputs_dir.glob("*.docx"), key=lambda f: f.stat().st_mtime)
    d = docx.Document(str(ruta))
    textos = [x.text for x in d.paragraphs]
    ini = next(i for i, t in enumerate(textos) if t.strip().upper().startswith("DESARROLLO"))
    fin = next(i for i, t in enumerate(textos) if t.strip().upper() == "CONCLUSIONES")
    return {"figuras": len(d.inline_shapes), "palabras": sum(len(t.split()) for t in textos[ini + 1:fin]),
            "texto": "\n".join(textos), "traza": r["traza"]}


def test_el_contenido_elegido_filtra_los_bloques(ctx):
    b = datasets.construir(ctx, alcance(ctx), contenido=("dedicacion",))[0]
    assert [x.key for x in b] == ["total", "dedicacion"]  # la evolución total siempre da contexto


def test_balance_visual_pone_mas_figuras_y_narrativo_mas_texto(ctx):
    visual, narrativo = word(ctx, balance="visual"), word(ctx, balance="narrativo")
    assert visual["figuras"] > narrativo["figuras"] and narrativo["figuras"] <= 2
    assert narrativo["palabras"] > visual["palabras"]


def test_estilos_de_redaccion(ctx):
    assert "Resumen ejecutivo" in word(ctx, estilo="ejecutivo")["texto"]
    assert "Nota metodológica" in word(ctx, estilo="tecnico")["texto"]
    assert "En el marco del análisis institucional" in word(ctx, estilo="academico")["texto"]


def test_proposito_y_audiencia_en_antecedentes(ctx):
    t = word(ctx, proposito="acreditacion", audiencia="externos")["texto"]
    assert "acreditación o evaluación" in t and "evaluadores externos" in t


def test_extension_breve_limita_los_apartados(ctx):
    breve, estandar = word(ctx, extension="breve"), word(ctx, extension="estandar")
    assert breve["figuras"] < estandar["figuras"] and breve["palabras"] < estandar["palabras"]


def test_el_perfil_queda_en_la_traza(ctx):
    tr = word(ctx, estilo="tecnico")["traza"]
    assert any(h["motivo"].startswith("Perfil del documento:") and "Técnico" in h["motivo"] for h in tr["hallazgos"])


def test_presentacion_respeta_extension_y_contenido(ctx):
    p = pf.validar({**pf.recomendado("pptx").to_dict(), "extension": "breve", "contenido": ["dedicacion", "horas"]})[0]
    r = service.generar(ctx, "pptx", alcance(ctx), U, ajustes={"perfil": p})
    assert r["estado"] == "Lista", r["mensaje"]
    prs = Presentation(str(next(settings.outputs_dir.glob("*.pptx"))))
    assert len(prs.slides) == 5
    todo = " ".join(sh.text_frame.text for s in prs.slides for sh in s.shapes if sh.has_text_frame)
    assert "dedicación" in todo.lower() and "categoría" not in todo.lower()


def test_tecnico_y_visual_conserva_la_nota_metodologica(ctx):
    assert "Nota metodológica" in word(ctx, estilo="tecnico", balance="visual")["texto"]
