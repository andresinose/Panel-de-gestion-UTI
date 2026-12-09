"""Panel de auditoría (SPEC §6.5): consultas sobre trazas, hallazgos, consultas nominales,
fallos de verificación y métricas de contexto/caché. Solo lectura; todo sale de lo persistido."""
from __future__ import annotations

import json
from collections import Counter, defaultdict

RIESGOS = ["bajo", "medio", "alto"]
ESTADOS = ["Lista", "Detenida", "Sin dato"]


def _rango(col: str, desde, hasta):
    cl, pr = [], []
    if desde:
        cl.append(f"date({col}) >= date(?)"); pr.append(desde)
    if hasta:
        cl.append(f"date({col}) <= date(?)"); pr.append(hasta)
    return cl, pr


def _where(desde=None, hasta=None, estado=None, riesgo=None, herramienta=None, q=None, conversation_id=None):
    cl, pr = _rango("creada", desde, hasta)
    for col, v in (("estado", estado), ("riesgo", riesgo), ("herramienta", herramienta), ("conversation_id", conversation_id)):
        if v:
            cl.append(f"{col}=?"); pr.append(v)
    if q:
        cl.append("payload LIKE ?"); pr.append(f"%{q}%")
    return (" WHERE " + " AND ".join(cl)) if cl else "", pr


def listar_trazas(db, *, limit=50, offset=0, **f) -> dict:
    w, pr = _where(**f)
    total = db.execute(f"SELECT COUNT(*) FROM trazas{w}", pr).fetchone()[0]
    rows = db.execute(f"SELECT trace_id, herramienta, estado, riesgo, creada, conversation_id, result_id, payload FROM trazas{w} "
                      f"ORDER BY creada DESC, rowid DESC LIMIT ? OFFSET ?", pr + [limit, offset]).fetchall()
    out = []
    for tid, h, e, r, c, cid, rid, pl in rows:
        t = json.loads(pl)
        out.append({"trace_id": tid, "herramienta": h, "estado": e, "riesgo": r, "creada": c, "conversation_id": cid,
                    "result_id": rid, "duracion_ms": t.get("duracion_ms"), "cache_hit": t.get("cache_hit", False),
                    "balance": t.get("balance"), "primer_hallazgo": (t["hallazgos"][0]["motivo"] if t.get("hallazgos") else None)})
    return {"total": total, "items": out, "limit": limit, "offset": offset}


def detalle_traza(db, trace_id: str) -> dict | None:
    r = db.execute("SELECT trace_id, conversation_id, result_id, riesgo, payload FROM trazas WHERE trace_id=?", [trace_id]).fetchone()
    if not r:
        return None
    titulo = None
    if r[1]:
        t = db.execute("SELECT titulo FROM conversaciones WHERE id=?", [r[1]]).fetchone() if _existe(db, "conversaciones") else None
        titulo = t[0] if t else None
    return {"trace_id": r[0], "conversation_id": r[1], "conversacion_titulo": titulo, "result_id": r[2], "riesgo": r[3], "traza": json.loads(r[4])}


def _existe(db, tabla):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE name=?", [tabla]).fetchone())


def resumen(db, desde=None, hasta=None) -> dict:
    w, pr = _where(desde=desde, hasta=hasta)
    estados, herr, matriz, tiempos = Counter(), Counter(), defaultdict(Counter), defaultdict(list)
    riesgos = Counter(); pasos = Counter(); alertas = hits = n = 0
    for h, e, r, pl in db.execute(f"SELECT herramienta, estado, riesgo, payload FROM trazas{w}", pr).fetchall():
        t = json.loads(pl); n += 1
        estados[e] += 1; herr[h] += 1; riesgos[r] += 1; matriz[h][r] += 1
        for p in t["pasos"]:
            pasos[p["estado"]] += 1
        alertas += len(t["hallazgos"]); hits += bool(t.get("cache_hit"))
        if t.get("duracion_ms") is not None:
            tiempos[h].append(t["duracion_ms"])
    cl, p2 = _rango("ts", desde, hasta)
    w2 = (" WHERE " + " AND ".join(cl)) if cl else ""
    nom = db.execute(f"SELECT COUNT(*) FROM auditoria_nominal{w2}", p2).fetchone()[0]
    fall = dict(db.execute(f"SELECT verificador, COUNT(*) FROM fallos_verificacion{w2} GROUP BY 1", p2).fetchall()) if _existe(db, "fallos_verificacion") else {}
    ctx = contexto(db, desde, hasta)
    return {
        "balance": {"trazas": n, "por_estado": {e: estados.get(e, 0) for e in ESTADOS}, "alertas": alertas,
                    "pasos": {k: pasos.get(k, 0) for k in ("ejecutado", "omitido", "detenido")},
                    "pct_listas": round(100 * estados.get("Lista", 0) / n, 1) if n else None,
                    "aciertos_cache_herramientas": hits},
        "riesgo": {"por_nivel": {r: riesgos.get(r, 0) for r in RIESGOS},
                   "matriz": [{"herramienta": h, **{r: matriz[h].get(r, 0) for r in RIESGOS}, "total": herr[h]} for h in sorted(herr)]},
        "tiempos": [{"herramienta": h, "n": len(v), "prom_ms": round(sum(v) / len(v), 1), "max_ms": max(v)} for h, v in sorted(tiempos.items())],
        "consultas_nominales": nom, "fallos_verificacion": {"total": sum(fall.values()), "por_verificador": fall},
        "contexto": ctx,
    }


def contexto(db, desde=None, hasta=None) -> dict:
    cl, pr = _rango("ts", desde, hasta)
    w = (" WHERE " + " AND ".join(cl)) if cl else ""
    if not _existe(db, "metricas_contexto"):
        return {"llamadas_llm": 0, "por_fase": [], "recientes": [], "eventos": {}}
    por = db.execute(f"SELECT fase, COUNT(*), AVG(entrada), AVG(pct_ventana), MAX(pct_ventana) FROM metricas_contexto{w} "
                     f"{'AND' if w else 'WHERE'} fase IN ('plan','respuesta') GROUP BY fase", pr).fetchall()
    ev = dict(db.execute(f"SELECT fase, COUNT(*) FROM metricas_contexto{w} {'AND' if w else 'WHERE'} fase NOT IN ('plan','respuesta') GROUP BY fase", pr).fetchall())
    rec = db.execute(f"SELECT ts, conversation_id, fase, entrada, salida_max, pct_ventana, recortes, bloques FROM metricas_contexto{w} "
                     f"{'AND' if w else 'WHERE'} fase IN ('plan','respuesta') ORDER BY id DESC LIMIT 30", pr).fetchall()
    recortes = db.execute(f"SELECT COUNT(*) FROM metricas_contexto{w} {'AND' if w else 'WHERE'} recortes<>''", pr).fetchone()[0]
    return {"llamadas_llm": sum(r[1] for r in por),
            "por_fase": [{"fase": f, "llamadas": c, "entrada_prom": round(e or 0), "pct_prom": round(p or 0, 1), "pct_max": round(m or 0, 1)} for f, c, e, p, m in por],
            "llamadas_con_recorte": recortes, "eventos": ev,
            "recientes": [{"ts": t, "conversation_id": c, "fase": f, "entrada": e, "salida_max": s, "pct_ventana": p,
                           "recortes": rc, "bloques": json.loads(b or "{}")} for t, c, f, e, s, p, rc, b in rec]}


def nominales(db, desde=None, hasta=None, limit=100, offset=0) -> dict:
    cl, pr = _rango("ts", desde, hasta)
    w = (" WHERE " + " AND ".join(cl)) if cl else ""
    total = db.execute(f"SELECT COUNT(*) FROM auditoria_nominal{w}", pr).fetchone()[0]
    rows = db.execute(f"SELECT id, ts, conversation_id, consulta, docente_id, campos, filas, rol FROM auditoria_nominal{w} ORDER BY id DESC LIMIT ? OFFSET ?", pr + [limit, offset]).fetchall()
    return {"total": total, "items": [dict(zip(("id", "ts", "conversation_id", "consulta", "docente_id", "campos", "filas", "rol"), r)) for r in rows]}


def verificaciones(db, desde=None, hasta=None, verificador=None, limit=100, offset=0) -> dict:
    if not _existe(db, "fallos_verificacion"):
        return {"total": 0, "items": []}
    cl, pr = _rango("ts", desde, hasta)
    if verificador:
        cl.append("verificador=?"); pr.append(verificador)
    w = (" WHERE " + " AND ".join(cl)) if cl else ""
    total = db.execute(f"SELECT COUNT(*) FROM fallos_verificacion{w}", pr).fetchone()[0]
    rows = db.execute(f"SELECT id, ts, conversation_id, verificador, motivo, mensaje FROM fallos_verificacion{w} ORDER BY id DESC LIMIT ? OFFSET ?", pr + [limit, offset]).fetchall()
    return {"total": total, "items": [dict(zip(("id", "ts", "conversation_id", "verificador", "motivo", "mensaje"), r)) for r in rows]}


def actividad(db, desde=None, hasta=None, limit=100) -> list[dict]:
    """Registro cronológico unificado: trazas, consultas nominales y fallos de verificación."""
    ev = []
    for r in listar_trazas(db, desde=desde, hasta=hasta, limit=limit)["items"]:
        ev.append({"ts": r["creada"], "tipo": "traza", "titulo": f"{r['herramienta']} → {r['estado']}", "riesgo": r["riesgo"],
                   "duracion_ms": r["duracion_ms"], "conversation_id": r["conversation_id"], "trace_id": r["trace_id"],
                   "detalle": r["primer_hallazgo"] or ("caché" if r["cache_hit"] else "")})
    for r in nominales(db, desde, hasta, limit)["items"]:
        ev.append({"ts": r["ts"], "tipo": "nominal", "titulo": "Consulta nominal", "riesgo": "medio", "conversation_id": r["conversation_id"],
                   "detalle": f"{r['consulta']} · {r['filas']} coincidencia(s)"})
    for r in verificaciones(db, desde, hasta, limit=limit)["items"]:
        ev.append({"ts": r["ts"], "tipo": "verificacion", "titulo": f"Verificador: {r['verificador']}", "riesgo": "alto" if r["verificador"] in ("cifras", "entidades") else "medio",
                   "conversation_id": r["conversation_id"], "detalle": r["motivo"]})
    if _existe(db, "conversaciones_eliminadas"):
        cl, pr = _rango("ts", desde, hasta)
        w = (" WHERE " + " AND ".join(cl)) if cl else ""
        for cid, ts, titulo, usuario, rol, n in db.execute(f"SELECT id, ts, titulo, usuario_nombre, rol, mensajes FROM conversaciones_eliminadas{w} ORDER BY ts DESC LIMIT ?", pr + [limit]).fetchall():
            ev.append({"ts": ts, "tipo": "eliminacion", "titulo": "Conversación eliminada", "riesgo": "bajo", "conversation_id": None,
                       "detalle": f"«{titulo}» ({n} mensajes) · {usuario or 'sin nombre'} · rol {rol or '—'}"})
    ev.sort(key=lambda x: x["ts"], reverse=True)
    return ev[:limit]
