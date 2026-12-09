"""Prueba de carga (Fase 8): N usuarios simultáneos contra la API real y el servidor Qwen real.
Uso: python scripts/load_test.py [--url http://127.0.0.1:8000] [--niveles 1,4,8] [--turnos 3]
Recomendado: arrancar el servidor con STORE_DIR=<carpeta temporal> para no mezclar con datos reales."""
import argparse, io, json, statistics, sys, threading, time
from datetime import datetime
from pathlib import Path

import httpx

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
POOL = ["¿Cuántos docentes hay en A26 por sede?", "Compara docentes a tiempo completo vs. parcial entre B25 y A26",
        "¿Qué carreras tienen más horas de investigación en A26?", "¿Qué porcentaje de docentes son titulares en A26?",
        "¿Cuál es el promedio de calificación de docencia por sede en B25?", "¿Cuántas horas de vinculación hay en A26 por sede?",
        "¿Cuántos docentes de tiempo completo hay en la sede QUITO?", "¿Cuántos docentes hay en B25 por dedicación?"]


import itertools
_METS = ["el número de docentes", "las horas de investigación", "las horas de clase", "las horas de vinculación", "las horas de tutoría",
         "el promedio de calificación de docencia"]
_COMBOS = [f"Dime {m} en {p} para la sede {sd} {extra}".strip() for extra in ("", "con dedicación tiempo completo", "con categoría titular auxiliar")
           for p in ("A26", "B25") for sd in ("MATRIZ", "QUITO", "LATACUNGA") for m in _METS]
_TURNO = itertools.count()
_LOCK = threading.Lock()


def siguiente_pregunta():
    """Preguntas distintas en cada turno: así no se miden aciertos de la caché de respuestas, sino al modelo."""
    with _LOCK:
        return _COMBOS[next(_TURNO) % len(_COMBOS)]


def usuario(url, uid, turnos, out, offset):
    with httpx.Client(base_url=url, timeout=300) as c:
        cid = None
        for t in range(turnos):
            q = siguiente_pregunta()
            t0 = time.time(); estado, cola, err = None, False, ""
            try:
                with c.stream("POST", "/api/chat", json={"message": q, "conversation_id": cid, "usuario": {"nombre": f"Carga {uid}", "cargo": "Prueba"}}) as r:
                    if r.status_code != 200:
                        err = f"HTTP {r.status_code}"
                    ev = None
                    for ln in r.iter_lines():
                        if ln.startswith("event:"):
                            ev = ln[6:].strip()
                        elif ln.startswith("data:"):
                            d = json.loads(ln[5:])
                            if ev == "meta": cid = d["conversation_id"]
                            if ev == "status" and "cola" in d.get("texto", ""): cola = True
                            if ev == "done": estado = d.get("estado")
            except Exception as e:  # noqa: BLE001
                err = f"{type(e).__name__}"
            out.append({"uid": uid, "s": time.time() - t0, "estado": estado, "cola": cola, "err": err or ("sin 'done'" if estado is None else "")})
            time.sleep(0.5)


def nivel(url, n, turnos, offset):
    out = []; t0 = time.time()
    hs = [threading.Thread(target=usuario, args=(url, i, turnos, out, offset)) for i in range(n)]
    [h.start() for h in hs]; [h.join() for h in hs]
    dur = time.time() - t0
    lat = sorted(x["s"] for x in out); ok = [x for x in out if not x["err"] and x["estado"] in ("Lista", "Detenida", "Sin dato", "Aclaración")]
    q = lambda p: lat[min(len(lat) - 1, int(p * len(lat)))]
    return {"usuarios": n, "turnos": len(out), "ok": len(ok), "errores": len(out) - len(ok), "en_cola": sum(x["cola"] for x in out),
            "p50": round(q(.5), 1), "p95": round(q(.95), 1), "max": round(lat[-1], 1), "media": round(statistics.mean(lat), 1),
            "turnos_por_min": round(len(out) / dur * 60, 1), "detalle_err": sorted({x["err"] for x in out if x["err"]})}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--url", default="http://127.0.0.1:8000"); ap.add_argument("--niveles", default="1,4,8"); ap.add_argument("--turnos", type=int, default=3)
    a = ap.parse_args()
    h = httpx.get(a.url + "/api/health", params={"deep": 1}, timeout=10).json(); print("health:", h)
    res = []
    for i, n in enumerate(int(x) for x in a.niveles.split(",")):
        r = nivel(a.url, n, a.turnos, i * 2); res.append(r); print(r)
    L = [f"# Prueba de carga — {datetime.now():%Y-%m-%d %H:%M}", "", f"API `{a.url}` · cupo de turnos simultáneos hacia Qwen: {h.get('max_concurrentes')} · {a.turnos} turnos por usuario (preguntas de datos reales, **distintas en cada turno** (no se miden aciertos de la caché de respuestas)).", "",
         "| Usuarios | Turnos | OK | Errores | En cola | p50 (s) | p95 (s) | Máx (s) | Turnos/min |", "|---|---|---|---|---|---|---|---|---|"]
    for r in res:
        L.append(f"| {r['usuarios']} | {r['turnos']} | {r['ok']} | {r['errores']} | {r['en_cola']} | {r['p50']} | {r['p95']} | {r['max']} | {r['turnos_por_min']} |")
    Path(__file__).resolve().parents[1].joinpath("docs", "PRUEBA_CARGA.md").write_text("\n".join(L), encoding="utf-8")
    print("→ docs/PRUEBA_CARGA.md")
