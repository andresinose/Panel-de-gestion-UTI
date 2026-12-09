import shutil
from pathlib import Path

import duckdb
import pandas as pd
import pytest

from backend.app.data import ingest
from backend.app.data.catalog import METRICAS, get_catalog, version_datos
from backend.app.data.ingest import limpiar_texto, periodo_info

INBOX = ingest.settings.inbox_dir
tiene_datos = len(list(INBOX.glob("*.xlsx"))) >= 2


@pytest.fixture()
def con(tmp_path):
    c = duckdb.connect(":memory:")
    c.execute(ingest.SCHEMA)
    if tiene_datos:
        ingest.ingestar(INBOX, c)
    return c


def test_limpiar_texto():
    assert limpiar_texto("contrato con relaci\ufffdn ") == ("CONTRATO CON RELACIÓN", False)
    assert limpiar_texto(None) == ("SIN DATO", False)
    assert limpiar_texto(float("nan")) == ("SIN DATO", False)
    assert limpiar_texto("x\ufffdy")[1] is True  # no reparable -> se reporta


def test_periodos_orden():
    assert periodo_info("B25")[0] < periodo_info("A26")[0]
    assert periodo_info("A26")[1].startswith("2026")


@pytest.mark.skipif(not tiene_datos, reason="sin archivos en inbox")
def test_conteos_y_limpieza(con):
    q = lambda s: con.execute(s).fetchone()[0]
    assert q("SELECT COUNT(*) FROM docentes WHERE periodo='A26'") == 641
    assert q("SELECT COUNT(*) FROM docentes WHERE periodo='B25'") == 580
    assert q("SELECT COUNT(*) FROM docentes WHERE categoria='SIN DATO' AND periodo='A26'") == 12
    assert q("SELECT COUNT(*) FROM docentes WHERE categoria='SIN DATO' AND periodo='B25'") == 18
    assert q("SELECT COUNT(*) FROM docentes WHERE relacion_ies LIKE '%\ufffd%' OR carrera LIKE '%\ufffd%'") == 0
    assert q("SELECT COUNT(*) FROM docentes WHERE relacion_ies='SIN DATO'") > 0
    assert q("SELECT COUNT(*) FROM docentes WHERE carrera LIKE 'DISEÑO%'") > 0
    # cédulas y correos no están en la tabla analítica
    cols = [d[0] for d in con.execute("SELECT * FROM docentes LIMIT 0").description]
    assert not {"identificacion", "correo", "nombres"} & set(cols)


@pytest.mark.skipif(not tiene_datos, reason="sin archivos en inbox")
def test_consultas_ejemplo(con):
    por_sede = dict(con.execute("SELECT sede, COUNT(DISTINCT docente_id) FROM docentes WHERE periodo='A26' GROUP BY 1").fetchall())
    assert set(por_sede) == {"MATRIZ", "QUITO", "LATACUNGA"}
    assert sum(por_sede.values()) == con.execute("SELECT COUNT(DISTINCT docente_id) FROM docentes WHERE periodo='A26'").fetchone()[0]
    for k, (_, expr, _) in METRICAS.items():
        con.execute(f"SELECT {expr} FROM docentes").fetchone()  # todas las métricas son SQL válido


@pytest.mark.skipif(not tiene_datos, reason="sin archivos en inbox")
def test_idempotencia_y_version(con):
    r = ingest.ingestar(INBOX, con)
    assert all(x["estado"] == "sin_cambios" for x in r)
    assert con.execute("SELECT COUNT(*) FROM docentes").fetchone()[0] == 1221


@pytest.mark.skipif(not tiene_datos, reason="sin archivos en inbox")
def test_cambio_de_archivo_reemplaza_periodo(con, tmp_path):
    f = next(INBOX.glob("a26*.xlsx"))
    df = pd.read_excel(f, sheet_name="reporte").iloc[:50]
    df.to_excel(tmp_path / "a26_nuevo.xlsx", sheet_name="reporte", index=False)
    r = ingest.ingestar(tmp_path, con)
    assert r[0]["estado"] == "cargado" and r[0]["version"] == 2
    assert con.execute("SELECT COUNT(*) FROM docentes WHERE periodo='A26'").fetchone()[0] == 50
    assert con.execute("SELECT COUNT(*) FROM fuentes WHERE periodo='A26' AND vigente").fetchone()[0] == 1


def test_archivo_invalido_rechazado(tmp_path):
    c = duckdb.connect(":memory:"); c.execute(ingest.SCHEMA)
    pd.DataFrame({"X": [1]}).to_excel(tmp_path / "malo.xlsx", sheet_name="otra", index=False)
    r = ingest.ingestar(tmp_path, c)
    assert r[0]["estado"] == "rechazado"


@pytest.mark.skipif(not tiene_datos, reason="sin archivos en inbox")
def test_catalogo_y_version(con):
    cat = get_catalog(con)
    assert cat["dimensiones"]["periodo"] == ["B25", "A26"]
    assert len(cat["fuentes"]) == 2
    assert version_datos(con) == version_datos(con)


@pytest.mark.skipif(not tiene_datos, reason="sin archivos en inbox")
def test_alias_aplica(con, tmp_path, monkeypatch):
    csv = tmp_path / "a.csv"
    csv.write_text("alias,canonica,confirmado\nDISEÑO GRAFICO,DISEÑO DIGITAL Y MULTIMEDIA,si\n", encoding="utf-8")
    monkeypatch.setattr(ingest, "ALIAS_CSV", csv)
    ingest.registrar_alias_pendientes(con)
    assert con.execute("SELECT COUNT(*) FROM docentes WHERE carrera_canonica='DISEÑO GRAFICO'").fetchone()[0] == 0
    assert con.execute("SELECT COUNT(*) FROM calidad WHERE tema='carrera_sin_equivalencia' AND detalle LIKE '%DISEÑO GRAFICO%'").fetchone()[0] == 0


@pytest.mark.skipif(not tiene_datos, reason="sin archivos en inbox")
def test_alias_confirmados_del_proyecto(con):
    """Los alias reales de config/alias_carreras.csv unen carreras renombradas entre B25 y A26."""
    ingest.registrar_alias_pendientes(con)
    q = lambda car, per: con.execute("SELECT COUNT(DISTINCT docente_id) FROM docentes WHERE carrera_canonica=? AND periodo=?", [car, per]).fetchone()[0]
    assert (q("ADMINISTRACION DE EMPRESAS", "A26"), q("ADMINISTRACION DE EMPRESAS", "B25")) == (14, 11)
    assert q("DISEÑO DE MEDIOS INTERACTIVOS", "B25") == 12 and q("MAESTRIA EN DESARROLLO TEMPRANO Y EDUCACION INFANTIL", "B25") == 3
    for alias, canonica in ingest.cargar_alias().items():  # toda canónica destino existe en los datos
        assert con.execute("SELECT COUNT(*) FROM docentes WHERE carrera_canonica=?", [canonica[0]]).fetchone()[0] > 0
    sin = [r[0] for r in con.execute("SELECT detalle FROM calidad WHERE tema='carrera_sin_equivalencia'").fetchall()]
    assert not any("SIN DATO" in d or "DISEÑO" in d for d in sin)
