"""Ingestor de data/inbox (SPEC §4). Detecta, valida, limpia, versiona (hash) y carga a DuckDB.
Toda la limpieza es determinista y se hace aquí, nunca en el LLM."""
from __future__ import annotations

import hashlib
import re
import unicodedata
import warnings
from datetime import datetime
from pathlib import Path

import duckdb
import pandas as pd

from ..config import ROOT, settings

DB_PATH = settings.store_dir / "panel.duckdb"
ALIAS_CSV = ROOT / "config" / "alias_carreras.csv"
SIN_DATO = "SIN DATO"
HOJA = "reporte"

# Nombre origen -> nombre limpio. Las que no están aquí se descartan salvo las opcionales.
COLS = {
    "PERIODO": "periodo", "SEDE": "sede", "CARRERA": "carrera", "DEDICACION": "dedicacion",
    "RELACION_IES": "relacion_ies", "CATEGORIA": "categoria", "TOTAL_HORAS": "total_horas",
    "HORAS_CLASE": "horas_clase", "HORAS_TUTORIA": "horas_tutoria", "HORAS_ADMINISTRA.": "horas_administra",
    "HORAS_INVESTIGACION": "horas_investigacion", "HORAS_VINCULACION": "horas_vinculacion",
    "HORAS_OTRAS_ACTIVIDADES": "horas_otras", "HORAS_CLASE_TECNICO": "horas_clase_tecnico",
    "HORAS_CLASE_3ER_NIVEL": "horas_clase_3er_nivel", "HORAS_CLASE_4TO_NIVEL": "horas_clase_4to_nivel",
    "CALIF_ACT_DOCENCIA": "calif_docencia", "CALIF_ACT_INVEST": "calif_investigacion",
    "CALIF_ACT_GESTION": "calif_gestion",
}
PERSONAL = {"IDENTIFICACION": "identificacion", "TIPO_IDENTIFICACION": "tipo_identificacion",
            "APELLIDOS Y NOMBRES": "nombres", "CORREO": "correo", "USUARIO": "usuario",
            "NUMERO_DOCUMENTO": "numero_documento"}
REQUERIDAS = ["PERIODO", "SEDE", "CARRERA", "DEDICACION", "TOTAL_HORAS", "IDENTIFICACION"]
NUMERICAS = [v for k, v in COLS.items() if k.startswith(("HORAS", "TOTAL", "CALIF"))]
TEXTO_CAT = ["sede", "carrera", "dedicacion", "relacion_ies", "categoria"]

# Codificación corrupta (U+FFFD) -> palabra correcta. Lo no resuelto se reporta.
REPARACIONES = {"RELACI\ufffdN": "RELACIÓN", "DISE\ufffdO": "DISEÑO", "EDUCACI\ufffdN": "EDUCACIÓN",
                "GESTI\ufffdN": "GESTIÓN", "ADMINISTRACI\ufffdN": "ADMINISTRACIÓN", "COMUNICACI\ufffdN": "COMUNICACIÓN",
                "PSICOLOG\ufffdA": "PSICOLOGÍA", "INFORM\ufffdTICA": "INFORMÁTICA", "TECNOLOG\ufffdA": "TECNOLOGÍA"}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def sin_tildes(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def limpiar_texto(v) -> tuple[str, bool]:
    """Devuelve (texto limpio, ¿quedó caracter corrupto?). Nulo -> SIN DATO."""
    if v is None or (isinstance(v, float) and pd.isna(v)) or str(v).strip() == "":
        return SIN_DATO, False
    s = re.sub(r"\s+", " ", str(v)).strip().upper()
    for mal, bien in REPARACIONES.items():
        s = s.replace(mal, bien)
    return s, "\ufffd" in s


def periodo_info(codigo: str) -> tuple[int, str]:
    """A26 -> (orden 20261, '2026 · semestre A'); B25 -> (20252, '2025 · semestre B')."""
    m = re.fullmatch(r"([AB])(\d{2})", codigo)
    if not m:
        return 0, codigo
    anio = 2000 + int(m.group(2))
    return anio * 10 + (1 if m.group(1) == "A" else 2), f"{anio} · semestre {m.group(1)}"


def leer_archivo(path: Path) -> tuple[pd.DataFrame, list[dict]]:
    """Lee y limpia un xlsx. Devuelve (df limpio, hallazgos de calidad)."""
    h: list[dict] = []
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        xl = pd.ExcelFile(path)
        if HOJA not in xl.sheet_names:
            raise ValueError(f"{path.name}: falta la hoja '{HOJA}' (hojas: {xl.sheet_names})")
        df = xl.parse(HOJA, dtype=object)
    df.columns = [str(c).strip() for c in df.columns]
    faltan = [c for c in REQUERIDAS if c not in df.columns]
    if faltan:
        raise ValueError(f"{path.name}: faltan columnas obligatorias {faltan}")
    vacias = [c for c in df.columns if df[c].isna().all()]
    if vacias:
        h.append({"nivel": "info", "tema": "columnas_vacias",
                  "detalle": f"Columnas 100% vacías descartadas: {vacias}"})
    df = df.dropna(how="all")
    df = df[df["PERIODO"].notna()].copy()

    out = pd.DataFrame(index=df.index)
    for src, dst in COLS.items():
        out[dst] = df[src] if src in df.columns else None
    for dst in TEXTO_CAT:
        res = out[dst].map(limpiar_texto)
        out[dst] = res.map(lambda t: t[0])
        corr = int(res.map(lambda t: t[1]).sum())
        if corr:
            h.append({"nivel": "alerta", "tema": "codificacion",
                      "detalle": f"{corr} valores de {dst} con caracteres corruptos sin reparar"})
        n = int((out[dst] == SIN_DATO).sum())
        if n:
            h.append({"nivel": "info" if dst == "relacion_ies" else "alerta", "tema": "sin_dato",
                      "detalle": f"{n} filas con {dst} nulo → '{SIN_DATO}'"})
    out["periodo"] = out["periodo"].astype(str).str.strip().str.upper()
    for c in NUMERICAS:
        out[c] = pd.to_numeric(out[c], errors="coerce")
    nulos_num = {c: int(out[c].isna().sum()) for c in NUMERICAS if out[c].isna().any()}
    if nulos_num:
        h.append({"nivel": "alerta", "tema": "numericos_nulos", "detalle": f"Valores numéricos nulos: {nulos_num}"})
    for c in ("calif_docencia", "calif_investigacion", "calif_gestion"):
        z = int((out[c] == 0).sum())
        if z:
            h.append({"nivel": "info", "tema": "calificacion_cero",
                      "detalle": f"{z} filas con {c}=0 (= «sin evaluar», confirmado; se conservan en los datos y se excluyen de los promedios)"})

    pers = pd.DataFrame(index=df.index)
    for src, dst in PERSONAL.items():
        pers[dst] = df[src].astype(str).str.strip() if src in df.columns else None
    pers["identificacion"] = pers["identificacion"].replace({"nan": None, "None": None})
    pers["nombres"] = pers["nombres"].str.upper().str.replace(r"\s+", " ", regex=True)
    sin_id = int(pers["identificacion"].isna().sum())
    if sin_id:
        h.append({"nivel": "alerta", "tema": "sin_identificacion", "detalle": f"{sin_id} filas sin identificación"})
    out["docente_id"] = pers["identificacion"].map(
        lambda x: hashlib.sha1(x.encode()).hexdigest()[:12] if x else None)
    out = pd.concat([out, pers.drop(columns=[])], axis=1)
    dup = int(out.duplicated(["docente_id", "carrera", "sede", "periodo"]).sum())
    if dup:
        h.append({"nivel": "alerta", "tema": "duplicados", "detalle": f"{dup} filas duplicadas docente-carrera-sede-periodo"})
    out["fila_origen"] = df.index + 2  # fila de Excel (encabezado = 1)
    return out.reset_index(drop=True), h


SCHEMA = """
CREATE TABLE IF NOT EXISTS fuentes(archivo VARCHAR, hash VARCHAR PRIMARY KEY, hoja VARCHAR, periodo VARCHAR,
  filas INTEGER, version INTEGER, cargado_en TIMESTAMP, vigente BOOLEAN);
CREATE TABLE IF NOT EXISTS periodos(codigo VARCHAR PRIMARY KEY, etiqueta VARCHAR, orden INTEGER);
CREATE TABLE IF NOT EXISTS docentes(periodo VARCHAR, sede VARCHAR, carrera VARCHAR, carrera_canonica VARCHAR,
  dedicacion VARCHAR, relacion_ies VARCHAR, categoria VARCHAR, total_horas DOUBLE, horas_clase DOUBLE,
  horas_tutoria DOUBLE, horas_administra DOUBLE, horas_investigacion DOUBLE, horas_vinculacion DOUBLE,
  horas_otras DOUBLE, horas_clase_tecnico DOUBLE, horas_clase_3er_nivel DOUBLE, horas_clase_4to_nivel DOUBLE,
  calif_docencia DOUBLE, calif_investigacion DOUBLE, calif_gestion DOUBLE,
  docente_id VARCHAR, fuente_hash VARCHAR, fila_origen INTEGER);
CREATE TABLE IF NOT EXISTS personas(docente_id VARCHAR PRIMARY KEY, identificacion VARCHAR, tipo_identificacion VARCHAR,
  nombres VARCHAR, correo VARCHAR, usuario VARCHAR);
CREATE TABLE IF NOT EXISTS calidad(fuente_hash VARCHAR, archivo VARCHAR, nivel VARCHAR, tema VARCHAR, detalle VARCHAR, creado_en TIMESTAMP);
CREATE TABLE IF NOT EXISTS alias_carreras(alias VARCHAR PRIMARY KEY, canonica VARCHAR, confirmado BOOLEAN);
CREATE TABLE IF NOT EXISTS documentos(doc_id VARCHAR, archivo VARCHAR, hash VARCHAR, tipo VARCHAR, paginas INTEGER,
  fragmentos INTEGER, version INTEGER, vigente BOOLEAN, cargado_en TIMESTAMP, resumen VARCHAR);
CREATE TABLE IF NOT EXISTS fragmentos(doc_id VARCHAR, orden INTEGER, pagina INTEGER, seccion VARCHAR, texto VARCHAR, aproximada BOOLEAN);
CREATE TABLE IF NOT EXISTS secciones(doc_id VARCHAR, seccion VARCHAR, pagina_ini INTEGER, resumen VARCHAR);
"""


def connect(read_only: bool = False) -> duckdb.DuckDBPyConnection:
    settings.store_dir.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(DB_PATH), read_only=read_only)
    if not read_only:
        con.execute(SCHEMA)
    return con


def cargar_alias() -> dict[str, tuple[str, bool]]:
    """config/alias_carreras.csv: alias,canonica,confirmado (editable por el usuario)."""
    if not ALIAS_CSV.exists():
        return {}
    df = pd.read_csv(ALIAS_CSV, dtype=str).fillna("")
    return {limpiar_texto(r.alias)[0]: (limpiar_texto(r.canonica)[0], r.confirmado.strip().lower() in ("1", "si", "sí", "true"))
            for r in df.itertuples()}


def ingestar(inbox: Path | None = None, db: duckdb.DuckDBPyConnection | None = None) -> list[dict]:
    """Procesa todo `inbox`. Idempotente: un archivo con hash ya cargado se omite;
    si cambia el hash de un periodo ya cargado, el periodo se reemplaza (nueva versión)."""
    inbox = inbox or settings.inbox_dir
    con = db or connect()
    informe = []
    alias = cargar_alias()
    for path in sorted(inbox.glob("*.xlsx")):
        if path.name.startswith("~$"):
            continue
        hx = sha256(path)
        if con.execute("SELECT 1 FROM fuentes WHERE hash=? AND vigente", [hx]).fetchone():
            informe.append({"archivo": path.name, "estado": "sin_cambios"})
            continue
        try:
            df, hall = leer_archivo(path)
        except Exception as e:  # noqa: BLE001 — archivo inválido: se registra y se sigue
            informe.append({"archivo": path.name, "estado": "rechazado", "motivo": str(e)})
            continue
        periodos = sorted(df["periodo"].unique())
        if len(periodos) != 1:
            informe.append({"archivo": path.name, "estado": "rechazado",
                            "motivo": f"el archivo mezcla periodos {periodos}"})
            continue
        per = periodos[0]
        ver = (con.execute("SELECT COALESCE(MAX(version),0) FROM fuentes WHERE periodo=?", [per]).fetchone()[0]) + 1
        con.execute("DELETE FROM docentes WHERE periodo=?", [per])
        con.execute("UPDATE fuentes SET vigente=false WHERE periodo=?", [per])
        df["fuente_hash"] = hx
        df["carrera_canonica"] = df["carrera"].map(lambda c: alias.get(c, (c, False))[0])
        orden, etiqueta = periodo_info(per)
        con.execute("INSERT OR REPLACE INTO periodos VALUES (?,?,?)", [per, etiqueta, orden])
        cols = [c for c in con.execute("SELECT * FROM docentes LIMIT 0").description]
        names = [c[0] for c in cols]
        con.register("df_in", df[names])
        con.execute("INSERT INTO docentes SELECT * FROM df_in")
        p = df.dropna(subset=["docente_id"]).drop_duplicates("docente_id")[
            ["docente_id", "identificacion", "tipo_identificacion", "nombres", "correo", "usuario"]]
        con.register("p_in", p)
        con.execute("INSERT OR REPLACE INTO personas SELECT * FROM p_in")
        con.execute("INSERT INTO fuentes VALUES (?,?,?,?,?,?,?,true)",
                    [path.name, hx, HOJA, per, len(df), ver, datetime.now()])
        for x in hall:
            con.execute("INSERT INTO calidad VALUES (?,?,?,?,?,?)",
                        [hx, path.name, x["nivel"], x["tema"], x["detalle"], datetime.now()])
        informe.append({"archivo": path.name, "estado": "cargado", "periodo": per, "filas": len(df),
                        "version": ver, "hallazgos": len(hall)})
    registrar_alias_pendientes(con)
    return informe


def registrar_alias_pendientes(con) -> None:
    """Carga alias confirmados y deja en 'calidad' las carreras sin equivalencia entre periodos."""
    alias = cargar_alias()
    con.execute("DELETE FROM alias_carreras")
    for a, (c, ok) in alias.items():
        con.execute("INSERT INTO alias_carreras VALUES (?,?,?)", [a, c, ok])
    con.execute("UPDATE docentes SET carrera_canonica = carrera")
    con.execute("UPDATE docentes SET carrera_canonica = a.canonica FROM alias_carreras a WHERE docentes.carrera = a.alias")
    con.execute("DELETE FROM calidad WHERE tema='carrera_sin_equivalencia'")
    pers = [r[0] for r in con.execute("SELECT codigo FROM periodos ORDER BY orden").fetchall()]
    if len(pers) < 2:
        return
    por_per = {p: {r[0] for r in con.execute(
        "SELECT DISTINCT carrera_canonica FROM docentes WHERE periodo=?", [p]).fetchall()} for p in pers}
    todas = set().union(*por_per.values())
    todas.discard(SIN_DATO)  # filas sin carrera: ya figuran en «sin_dato»; no es una carrera sin equivalencia
    for c in sorted(todas):
        en = [p for p in pers if c in por_per[p]]
        if len(en) < len(pers):
            con.execute("INSERT INTO calidad VALUES (NULL,NULL,'alerta','carrera_sin_equivalencia',?,?)",
                        [f"'{c}' solo aparece en {en}; falta equivalencia en alias_carreras.csv o es carrera nueva/cerrada",
                         datetime.now()])


if __name__ == "__main__":
    for r in ingestar():
        print(r)
