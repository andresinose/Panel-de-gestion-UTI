"""Almacén de result_id, caché por versión de datos, trazas y auditoría nominal (SPEC §6.2.1, §6.3, §7)."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from datetime import datetime

from ..config import settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS results(result_id TEXT PRIMARY KEY, cache_key TEXT, tool TEXT, args TEXT,
  version_datos TEXT, creado TEXT, payload TEXT);
CREATE INDEX IF NOT EXISTS ix_cache ON results(cache_key);
CREATE TABLE IF NOT EXISTS trazas(trace_id TEXT PRIMARY KEY, result_id TEXT, herramienta TEXT, estado TEXT,
  riesgo TEXT, creada TEXT, conversation_id TEXT, payload TEXT);
CREATE TABLE IF NOT EXISTS auditoria_nominal(id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, conversation_id TEXT,
  consulta TEXT, docente_id TEXT, campos TEXT, filas INTEGER);
"""


def open_store(path=None) -> sqlite3.Connection:
    if path is None:
        settings.store_dir.mkdir(parents=True, exist_ok=True)
        path = settings.store_dir / "app.sqlite"
    db = sqlite3.connect(str(path), check_same_thread=False, timeout=20)
    if str(path) != ":memory:":
        db.execute("PRAGMA journal_mode=WAL")  # lectores y escritores concurrentes (varios usuarios)
    db.executescript(SCHEMA)
    try:  # migración: rol que hizo la consulta nominal
        db.execute("ALTER TABLE auditoria_nominal ADD COLUMN rol TEXT")
    except sqlite3.OperationalError:
        pass
    return db


def cache_key(tool: str, args: dict, version: str) -> str:
    return hashlib.sha256(json.dumps([tool, args, version], sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:24]


def get_cached(db, key: str) -> dict | None:
    r = db.execute("SELECT payload FROM results WHERE cache_key=?", [key]).fetchone()
    return json.loads(r[0]) if r else None


def put_result(db, key: str, tool: str, args: dict, version: str, payload: dict) -> str:
    rid = "r_" + uuid.uuid4().hex[:10]
    payload = {**payload, "result_id": rid}
    db.execute("INSERT INTO results VALUES (?,?,?,?,?,?,?)",
               [rid, key, tool, json.dumps(args, ensure_ascii=False), version,
                datetime.now().isoformat(timespec="seconds"), json.dumps(payload, ensure_ascii=False)])
    db.commit()
    return rid


def get_result(db, rid: str) -> dict | None:
    r = db.execute("SELECT payload FROM results WHERE result_id=?", [rid]).fetchone()
    return json.loads(r[0]) if r else None


def is_stale(db, rid: str, version_actual: str) -> bool:
    """¿El resultado se calculó con otra versión de los datos? (SPEC §7)"""
    r = db.execute("SELECT version_datos FROM results WHERE result_id=?", [rid]).fetchone()
    return bool(r) and r[0] != version_actual


def put_trace(db, trace: dict, result_id: str | None, conversation_id: str | None) -> str:
    tid = "t_" + uuid.uuid4().hex[:10]
    riesgos = [h["riesgo"] for h in trace["hallazgos"]]
    riesgo = "alto" if "alto" in riesgos else "medio" if "medio" in riesgos else "bajo"
    db.execute("INSERT INTO trazas VALUES (?,?,?,?,?,?,?,?)",
               [tid, result_id, trace["herramienta"], trace["estado"], riesgo, trace["creada"],
                conversation_id, json.dumps(trace, ensure_ascii=False)])
    db.commit()
    return tid


def log_nominal(db, conversation_id, consulta: str, docente_id: str | None, campos: list[str], filas: int, rol: str | None = None):
    db.execute("INSERT INTO auditoria_nominal(ts,conversation_id,consulta,docente_id,campos,filas,rol) VALUES (?,?,?,?,?,?,?)",
               [datetime.now().isoformat(timespec="seconds"), conversation_id, consulta, docente_id,
                ",".join(campos), filas, rol])
    db.commit()
