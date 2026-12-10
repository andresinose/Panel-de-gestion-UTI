"""API FastAPI (SPEC §8): chat con streaming SSE, historial persistente, controles sin LLM, catálogo."""
from __future__ import annotations

import asyncio
import json
import threading
import uuid
from collections import OrderedDict
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from . import a2ui, audit, roles
from .agent.agent import Agent, LLMNoDisponible
from .agent.memory import SessionMemory
from .config import ROOT, settings
from .data import ingest
from .data.catalog import get_catalog
from .tools import store as st
from .deliver import perfil as dperfil, scope as dscope, service as dservice, solicitudes as dsolicitudes
from .tools.core import Ctx, run_tool

APP_SCHEMA = """
CREATE TABLE IF NOT EXISTS conversaciones(id TEXT PRIMARY KEY, titulo TEXT, usuario_nombre TEXT, usuario_cargo TEXT,
  creada TEXT, actualizada TEXT, memoria TEXT);
CREATE TABLE IF NOT EXISTS mensajes(id TEXT PRIMARY KEY, conversation_id TEXT, rol TEXT, texto TEXT, a2ui TEXT,
  traza TEXT, estado TEXT, metricas TEXT, result_id TEXT, cache_hit INTEGER, ts TEXT);
CREATE INDEX IF NOT EXISTS ix_msg_conv ON mensajes(conversation_id, ts);
CREATE TABLE IF NOT EXISTS conversaciones_eliminadas(id TEXT, ts TEXT, titulo TEXT, usuario_nombre TEXT, rol TEXT, mensajes INTEGER);
"""


def rol_de(x_rol: str | None = Header(default=None)) -> str:
    """Rol SIMULADO declarado por el usuario en la cabecera X-Rol (el MVP no tiene autenticación)."""
    return roles.normalizar(x_rol)


def exige(permiso: str):
    def dep(rol: str = Depends(rol_de)) -> str:
        if not roles.permitido(rol, permiso):
            raise HTTPException(403, f"Su rol ({roles.roles()[rol]['nombre']}) no tiene acceso a esta sección")
        return rol
    return dep


class Usuario(BaseModel):
    nombre: str = ""
    cargo: str = ""


class ChatIn(BaseModel):
    message: str
    conversation_id: str | None = None
    usuario: Usuario = Usuario()


class RerunIn(BaseModel):
    conversation_id: str | None = None
    tool: str
    args: dict


class EntrevistaIn(BaseModel):
    perfil: dict = {}
    usuario: Usuario = Usuario()
    conversation_id: str | None = None


class ConfirmarIn(BaseModel):
    cambios: dict = {}
    usuario: Usuario = Usuario()
    conversation_id: str | None = None


class DeliverIn(BaseModel):
    conversation_id: str | None = None
    kind: str
    filters: dict = {}
    usuario: Usuario = Usuario()


class _ConexionPorHilo:
    """SQLite de la aplicación: una conexión por hilo (sin compartir cursores entre usuarios concurrentes)."""

    def __init__(self, path):
        self.path, self.tl, self.unica = path, threading.local(), None
        if str(path) == ":memory:":
            self.unica = self._abrir()

    def _abrir(self):
        c = st.open_store(self.path); c.executescript(APP_SCHEMA); return c

    def _c(self):
        if self.unica is not None:
            return self.unica
        if getattr(self.tl, "c", None) is None:
            self.tl.c = self._abrir()
        return self.tl.c

    def execute(self, *a):
        return self._c().execute(*a)

    def executescript(self, *a):
        return self._c().executescript(*a)

    def commit(self):
        return self._c().commit()


MAX_AGENTES = 200


def create_app(*, con=None, store_path=None, agent_factory=None, ingest_on_start: bool = True) -> FastAPI:
    state: dict = {"con": con, "agents": OrderedDict()}
    cupo = asyncio.Semaphore(settings.max_concurrent)  # cola hacia el servidor Qwen
    locks: dict[str, asyncio.Lock] = {}

    @asynccontextmanager
    async def lifespan(app):
        if state["con"] is None:
            if ingest_on_start:
                w = ingest.connect()
                ingest.ingestar(db=w)
                from .docs.ingest_docs import ingestar_documentos
                ingestar_documentos(w)
                w.close()
            state["con"] = ingest.connect(read_only=True)
        yield

    app = FastAPI(title="PIGI — Panel Inteligente de Gestión Institucional (Indoamérica)", lifespan=lifespan)
    shared_db = _ConexionPorHilo(store_path)

    def new_ctx(conv_id: str | None) -> Ctx:
        return Ctx(state["con"].cursor(), st.open_store(store_path), conv_id)

    def get_agent(conv_id: str) -> Agent:
        ag = state["agents"].get(conv_id)
        if ag:
            state["agents"].move_to_end(conv_id)
            return ag
        mem = SessionMemory()
        r = shared_db.execute("SELECT memoria FROM conversaciones WHERE id=?", [conv_id]).fetchone()
        if r and r[0]:
            m = json.loads(r[0])
            mem.estado, mem.resumen, mem.historial = m.get("estado", {}), m.get("resumen", ""), m.get("historial", [])
            mem.pendiente = m.get("pendiente")
        ctx = new_ctx(conv_id)
        ag = agent_factory(ctx, mem) if agent_factory else Agent(ctx, memory=mem)
        state["agents"][conv_id] = ag
        while len(state["agents"]) > MAX_AGENTES:  # la memoria se restaura desde SQLite al volver a usarlos
            state["agents"].popitem(last=False)
        return ag

    def guardar_msg(conv_id, rol, texto, *, a2ui_=None, traza=None, estado=None, metricas=None, result_id=None, cache_hit=False):
        mid = "m_" + uuid.uuid4().hex[:10]
        shared_db.execute("INSERT INTO mensajes VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                          [mid, conv_id, rol, texto, json.dumps(a2ui_, ensure_ascii=False) if a2ui_ else None,
                           json.dumps(traza, ensure_ascii=False) if traza else None, estado,
                           json.dumps(metricas, ensure_ascii=False) if metricas else None, result_id,
                           int(cache_hit), datetime.now().isoformat(timespec="milliseconds")])
        shared_db.execute("UPDATE conversaciones SET actualizada=? WHERE id=?", [datetime.now().isoformat(timespec="seconds"), conv_id])
        shared_db.commit()
        return mid

    def componentes_de(ctx: Ctx, result_id: str | None, surface: str):
        if not result_id:
            return None
        res = st.get_result(ctx.db, result_id)
        row = ctx.db.execute("SELECT tool, args FROM results WHERE result_id=?", [result_id]).fetchone()
        if not res or not row:
            return None
        try:
            comps = a2ui.construir(res, opciones=ctx.catalogo["dimensiones"], tool=row[0], args=json.loads(row[1]))
        except a2ui.A2UIError as e:  # el gráfico no pasa la verificación: se omite, el texto y la tabla siguen
            return {"error": str(e)}
        return a2ui.mensaje(surface, comps)

    # ---------- rutas ----------
    @app.get("/api/health")
    def health(deep: bool = False):
        out = {"ok": True, "datos": state["con"] is not None, "max_concurrentes": settings.max_concurrent}
        if deep:  # prueba real del servidor del modelo
            try:
                import httpx
                r = httpx.get(settings.llm_url.rstrip("/") + "/models", timeout=4)
                out["llm"] = r.status_code == 200
            except Exception:  # noqa: BLE001
                out["llm"] = False
            out["ok"] = out["ok"] and out["llm"]
        return out

    @app.get("/api/catalog")
    def catalogo():
        return get_catalog(state["con"].cursor())

    @app.post("/api/conversations")
    def crear(u: Usuario):
        cid = "c_" + uuid.uuid4().hex[:10]
        now = datetime.now().isoformat(timespec="seconds")
        shared_db.execute("INSERT INTO conversaciones VALUES (?,?,?,?,?,?,?)", [cid, "Nueva conversación", u.nombre, u.cargo, now, now, None])
        shared_db.commit()
        return {"id": cid}

    @app.get("/api/conversations")
    def listar():
        rows = shared_db.execute("SELECT id, titulo, actualizada FROM conversaciones ORDER BY actualizada DESC LIMIT 100").fetchall()
        return [{"id": a, "titulo": b, "actualizada": c} for a, b, c in rows]

    @app.get("/api/conversations/{cid}")
    def abrir(cid: str):
        if not shared_db.execute("SELECT 1 FROM conversaciones WHERE id=?", [cid]).fetchone():
            raise HTTPException(404, "Conversación no encontrada")
        ver = state["con"].cursor()
        actual = get_catalog(ver)["version_datos"]
        out = []
        for (mid, rol, texto, a, tz, est, met, rid, ch, ts) in shared_db.execute(
                "SELECT id, rol, texto, a2ui, traza, estado, metricas, result_id, cache_hit, ts FROM mensajes WHERE conversation_id=? ORDER BY ts",
                [cid]).fetchall():
            stale = bool(rid) and st.is_stale(st.open_store(store_path), rid, actual)
            out.append({"id": mid, "rol": rol, "texto": texto, "a2ui": json.loads(a) if a else None,
                        "traza": json.loads(tz) if tz else None, "estado": est, "metricas": json.loads(met) if met else None,
                        "result_id": rid, "cache_hit": bool(ch), "desactualizado": stale, "ts": ts})
        return {"id": cid, "mensajes": out}

    def _eliminar(cid: str, rol: str) -> bool:
        """Borra la conversación y sus mensajes. Las trazas y la auditoría se conservan; se registra quién la eliminó."""
        r = shared_db.execute("SELECT titulo, usuario_nombre FROM conversaciones WHERE id=?", [cid]).fetchone()
        if not r:
            return False
        n = shared_db.execute("SELECT COUNT(*) FROM mensajes WHERE conversation_id=?", [cid]).fetchone()[0]
        shared_db.execute("INSERT INTO conversaciones_eliminadas VALUES (?,?,?,?,?,?)",
                          [cid, datetime.now().isoformat(timespec="seconds"), r[0], r[1], rol, n])
        shared_db.execute("DELETE FROM mensajes WHERE conversation_id=?", [cid])
        shared_db.execute("DELETE FROM conversaciones WHERE id=?", [cid])
        shared_db.commit()
        state["agents"].pop(cid, None)
        locks.pop(cid, None)
        return True

    @app.delete("/api/conversations/{cid}")
    def borrar(cid: str, rol: str = Depends(rol_de)):
        if not _eliminar(cid, rol):
            raise HTTPException(404, "Conversación no encontrada")
        return {"ok": True, "eliminadas": 1}

    @app.delete("/api/conversations")
    def borrar_todas(rol: str = Depends(rol_de)):
        ids = [r[0] for r in shared_db.execute("SELECT id FROM conversaciones").fetchall()]
        n = sum(_eliminar(i, rol) for i in ids)
        return {"ok": True, "eliminadas": n}

    @app.post("/api/chat")
    async def chat(body: ChatIn, rol: str = Depends(rol_de)):
        msg = body.message.strip()
        if not msg:
            raise HTTPException(400, "Mensaje vacío")
        if len(msg) > settings.max_message_chars:
            raise HTTPException(413, f"El mensaje supera {settings.max_message_chars} caracteres")
        cid = body.conversation_id
        if not cid or not shared_db.execute("SELECT 1 FROM conversaciones WHERE id=?", [cid]).fetchone():
            cid = crear(body.usuario)["id"]
        n = shared_db.execute("SELECT COUNT(*) FROM mensajes WHERE conversation_id=?", [cid]).fetchone()[0]
        if n == 0:
            shared_db.execute("UPDATE conversaciones SET titulo=? WHERE id=?", [msg[:60], cid]); shared_db.commit()
        guardar_msg(cid, "user", msg)

        async def gen():
            def ev(name, data):
                return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
            yield ev("meta", {"conversation_id": cid})
            if cupo.locked():
                yield ev("status", {"texto": "Alta demanda: su consulta está en cola…"})
            else:
                yield ev("status", {"texto": "Consultando los datos…"})
            lock = locks.setdefault(cid, asyncio.Lock())  # un turno a la vez por conversación
            try:
                async with lock, cupo:
                    ag = get_agent(cid)
                    ag.usuario = body.usuario.model_dump()
                    ag.ctx.rol = rol
                    r = await run_in_threadpool(ag.turn, msg)
            except Exception as e:  # noqa: BLE001
                if isinstance(e, LLMNoDisponible):
                    err = "El servidor del modelo no responde en este momento. Intente de nuevo en unos minutos."
                else:
                    err = f"No pude completar la consulta ({type(e).__name__}). Intente de nuevo en unos segundos."
                guardar_msg(cid, "assistant", err, estado="Error")
                yield ev("text", {"delta": err}); yield ev("done", {"estado": "Error"})
                return
            surface = "s_" + uuid.uuid4().hex[:8]
            ui = componentes_de(ag.ctx, r.get("result_id"), surface)
            if r.get("archivos") or r.get("confirmaciones") or r.get("entrevistas"):
                ui = a2ui.mensaje(surface, a2ui.descargas(r.get("archivos") or []) + a2ui.confirmaciones(r.get("confirmaciones") or [])
                                  + a2ui.entrevistas(r.get("entrevistas") or []))
            texto = r["texto"]
            ws = texto.split(" ")
            for i in range(0, len(ws), 4):  # texto ya verificado → se emite en streaming
                yield ev("text", {"delta": " ".join(ws[i:i + 4]) + (" " if i + 4 < len(ws) else "")})
                await asyncio.sleep(0.01)
            if ui and "components" in ui:
                yield ev("a2ui", ui)
            mid = guardar_msg(cid, "assistant", texto, a2ui_=ui if ui and "components" in ui else None, traza=r.get("traza"),
                              estado=r["estado"], metricas=r.get("metricas"), result_id=r.get("result_id"), cache_hit=r.get("cache_hit", False))
            _guardar_memoria(cid, ag)
            yield ev("done", {"message_id": mid, "estado": r["estado"], "traza": r.get("traza"), "metricas": r.get("metricas"),
                              "cache_hit": r.get("cache_hit", False), "a2ui_error": (ui or {}).get("error")})

        return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.post("/api/rerun")
    async def rerun(body: RerunIn):
        """Controles de la UI: llama la herramienta directamente, sin LLM (SPEC §8)."""
        ctx = new_ctx(body.conversation_id)
        args = json.loads(json.dumps(body.args))
        f = args.get("filters") or {}
        args["filters"] = {k: v for k, v in f.items() if v not in (None, "", "(todos)")}
        r = await run_in_threadpool(run_tool, ctx, body.tool, args)
        if r["estado"] != "Lista":
            return {"estado": r["estado"], "mensaje": r["mensaje"], "traza": r["traza"], "a2ui": None}
        ui = componentes_de(ctx, r["result_id"], "s_" + uuid.uuid4().hex[:8])
        return {"estado": "Lista", "mensaje": "ok", "traza": r["traza"], "result_id": r["result_id"],
                "a2ui": ui if ui and "components" in ui else None}

    @app.get("/api/overview")
    def overview(rol: str = Depends(rol_de)):
        """Resumen institucional: indicadores y gráficos clave calculados con las mismas herramientas verificadas."""
        ctx = new_ctx(None); ctx.rol = rol
        per = ctx.catalogo["dimensiones"]["periodo"]
        if not per:
            return {"kpis": [], "charts": [], "periodos": []}
        actual, previo = per[-1], (per[-2] if len(per) > 1 else None)

        def consulta(args):
            r = run_tool(ctx, "query_metric", args)
            return st.get_result(ctx.db, r["result_id"]) if r["estado"] == "Lista" else None

        def por_periodo(res):
            return {f[0]: f[1] for f in res["filas"]} if res else {}

        total = por_periodo(consulta({"metric": "n_docentes", "group_by": ["periodo"]}))
        tc = por_periodo(consulta({"metric": "n_docentes", "group_by": ["periodo"], "filters": {"dedicacion": "TIEMPO COMPLETO"}}))
        inv = por_periodo(consulta({"metric": "horas_investigacion", "group_by": ["periodo"]}))
        cal = por_periodo(consulta({"metric": "prom_calif_docencia", "group_by": ["periodo"]}))
        pct_tc = {p: round(tc[p] / total[p] * 100, 1) for p in tc if total.get(p)}
        defs = [("docentes", "Docentes", total, "docentes", "¿Cuántos docentes hay en A26 por sede?", 0),
                ("tc", "Docentes a tiempo completo", pct_tc, "% de la planta", "Compara docentes a tiempo completo vs. parcial entre B25 y A26", 1),
                ("inv", "Horas de investigación", inv, "horas", "¿Qué carreras tienen más horas de investigación en A26?", 0),
                ("cal", "Calificación de docencia (prom.)", cal, "puntos · excluye «sin evaluar»", "¿Cuál es el promedio de calificación de docencia por sede en A26?", 1)]
        kpis = []
        for key, label, d, unidad, q, dec in defs:
            if actual in d:
                v, pv = d[actual], d.get(previo) if previo else None
                kpis.append({"key": key, "label": label, "value": v, "unit": unidad, "decimals": dec, "periodo": actual, "previo": previo,
                             "prev_value": pv, "delta_pct": round((v - pv) / pv * 100, 1) if pv else None, "question": q})
        charts = []
        for dim, titulo in (("sede", "Docentes por sede"), ("dedicacion", "Docentes por dedicación"), ("categoria", "Docentes por categoría")):
            res = consulta({"metric": "n_docentes", "group_by": [dim, "periodo"], "top_n": 100})
            if not res:
                continue
            try:
                ch = next(c for c in a2ui.construir(res) if c["type"] == "chart")
            except (a2ui.A2UIError, StopIteration):
                continue
            ch["title"] = titulo
            orden = {p: i for i, p in enumerate(per)}
            ch["series"] = sorted(ch["series"], key=lambda x: orden.get(x["name"], 99))
            ult = ch["series"][-1]["values"]  # categorías de mayor a menor en el periodo más reciente
            idx = sorted(range(len(ch["categories"])), key=lambda i: -(ult[i] or 0))
            ch["categories"] = [ch["categories"][i] for i in idx]
            for sr in ch["series"]:
                sr["values"] = [sr["values"][i] for i in idx]
            ch["kind"] = "bar"
            charts.append(ch)
        fuentes = [f"{f['archivo']}" for f in ctx.catalogo["fuentes"]]
        return {"periodo_actual": actual, "periodo_previo": previo, "periodos": per, "kpis": kpis, "charts": charts,
                "fuentes": fuentes, "version_datos": ctx.catalogo["version_datos"]}

    @app.get("/api/roles")
    def lista_roles():
        return {"roles": roles.roles()}

    @app.get("/api/me")
    def yo(rol: str = Depends(rol_de)):
        return {"rol": rol, **roles.roles()[rol]}

    # ---------- auditoría (solo lectura; requiere el permiso «auditoria») ----------
    @app.get("/api/audit/summary", dependencies=[Depends(exige("auditoria"))])
    def a_resumen(desde: str | None = None, hasta: str | None = None):
        return audit.resumen(shared_db, desde, hasta)

    @app.get("/api/audit/traces", dependencies=[Depends(exige("auditoria"))])
    def a_trazas(desde: str | None = None, hasta: str | None = None, estado: str | None = None, riesgo: str | None = None,
                 herramienta: str | None = None, q: str | None = None, conversation_id: str | None = None, limit: int = 50, offset: int = 0):
        return audit.listar_trazas(shared_db, limit=min(limit, 200), offset=offset, desde=desde, hasta=hasta, estado=estado,
                                   riesgo=riesgo, herramienta=herramienta, q=q, conversation_id=conversation_id)

    @app.get("/api/audit/traces/{tid}", dependencies=[Depends(exige("auditoria"))])
    def a_traza(tid: str):
        d = audit.detalle_traza(shared_db, tid)
        if not d:
            raise HTTPException(404, "Traza no encontrada")
        return d

    @app.get("/api/audit/nominal", dependencies=[Depends(exige("auditoria"))])
    def a_nominal(desde: str | None = None, hasta: str | None = None, limit: int = 100, offset: int = 0):
        return audit.nominales(shared_db, desde, hasta, min(limit, 500), offset)

    @app.get("/api/audit/verifications", dependencies=[Depends(exige("auditoria"))])
    def a_verif(desde: str | None = None, hasta: str | None = None, verificador: str | None = None, limit: int = 100, offset: int = 0):
        return audit.verificaciones(shared_db, desde, hasta, verificador, min(limit, 500), offset)

    @app.get("/api/audit/context", dependencies=[Depends(exige("auditoria"))])
    def a_ctx(desde: str | None = None, hasta: str | None = None):
        return audit.contexto(shared_db, desde, hasta)

    @app.get("/api/audit/activity", dependencies=[Depends(exige("auditoria"))])
    def a_act(desde: str | None = None, hasta: str | None = None, limit: int = 100):
        return audit.actividad(shared_db, desde, hasta, min(limit, 300))

    @app.get("/api/files/{fid}")
    def archivo(fid: str):
        row = shared_db.execute("SELECT nombre, ruta FROM entregables WHERE id=?", [fid]).fetchone() if _tiene_tabla() else None
        if not row or not Path(row[1]).exists():
            raise HTTPException(404, "Archivo no encontrado")
        return FileResponse(row[1], filename=row[0])

    def _tiene_tabla():
        return bool(shared_db.execute("SELECT 1 FROM sqlite_master WHERE name='entregables'").fetchone())

    def _alcance_de_filtros(ctx: Ctx, filtros: dict) -> dscope.Alcance:
        """Alcance de un entregable pedido desde los botones (filtros del gráfico); todos los periodos."""
        al = dscope.Alcance(periodos=list(ctx.catalogo["dimensiones"]["periodo"]))
        for k in ("carrera", "sede"):
            v = filtros.get(k); v = v[0] if isinstance(v, list) and v else v
            if isinstance(v, str) and v and v != "(todos)":
                setattr(al, k, v)
        return al

    @app.post("/api/deliver")
    async def deliver(body: DeliverIn, rol: str = Depends(rol_de)):
        """Botones de la UI (Excel / informe): generan directamente, sin LLM de planificación."""
        if body.kind == "docx":  # el informe pasa por la confirmación de quien lo pide
            ctx = new_ctx(body.conversation_id); ctx.rol = rol
            al = _alcance_de_filtros(ctx, body.filters)
            ag = get_agent(body.conversation_id) if body.conversation_id else None
            e = dsolicitudes.iniciar_entrevista(ctx, ["docx"], al, body.usuario.model_dump(), "informe")
            if e["estado"] != "Pendiente":
                return {"estado": e["estado"], "mensaje": e["mensaje"], "traza": None, "components": None}
            return {"estado": "Aclaración", "mensaje": "Responda la entrevista del informe.", "traza": None, "components": a2ui.entrevistas([e])}
        if body.kind not in ("xlsx", "docx"):
            raise HTTPException(400, "Tipo no soportado por este botón")
        ctx = new_ctx(body.conversation_id); ctx.rol = rol
        al = _alcance_de_filtros(ctx, body.filters)
        ag = get_agent(body.conversation_id) if body.conversation_id else None
        llm = ag._llm_texto if ag else None
        r = await run_in_threadpool(dservice.generar, ctx, body.kind, al, body.usuario.model_dump(), llm)
        ui = a2ui.descargas([r["archivo"]]) if r.get("archivo") else None
        return {"estado": r["estado"], "mensaje": r["mensaje"], "traza": r["traza"], "components": ui}

    def _guardar_memoria(cid: str, ag) -> None:
        m = ag.mem
        shared_db.execute("UPDATE conversaciones SET memoria=? WHERE id=?",
                          [json.dumps({"estado": m.estado, "resumen": m.resumen, "historial": m.historial, "pendiente": m.pendiente}, ensure_ascii=False), cid])
        shared_db.commit()

    def _reemplazar_tarjeta(sid: str, nuevos: list[dict]):
        """En el mensaje guardado, la tarjeta de confirmación se sustituye por su resultado (descarga o nada)."""
        for mid, raw in shared_db.execute("SELECT id, a2ui FROM mensajes WHERE a2ui LIKE ?", [f"%{sid}%"]).fetchall():
            ui = json.loads(raw)
            comps = []
            for c in ui.get("components", []):
                comps += nuevos if c.get("type") in ("confirm_report", "interview") and c.get("id") == sid else [c]
            ui["components"] = comps
            shared_db.execute("UPDATE mensajes SET a2ui=? WHERE id=?", [json.dumps(ui, ensure_ascii=False) if comps else None, mid])
        shared_db.commit()

    @app.post("/api/entrevistas/{eid}/responder")
    async def responder_entrevista(eid: str, body: EntrevistaIn, rol: str = Depends(rol_de)):
        """Las respuestas de la entrevista preparan la propuesta del informe y/o el esquema de la presentación (nuevo mensaje)."""
        cid = body.conversation_id
        ctx = new_ctx(cid); ctx.rol = rol
        ag = get_agent(cid) if cid else None
        r = await run_in_threadpool(dsolicitudes.responder_entrevista, ctx, eid, body.perfil, body.usuario.model_dump(), ag._llm_texto if ag else None)
        if r["estado"] != "Aclaración":
            return {"estado": r["estado"], "error": r["mensaje"], "mensaje": None}
        resumen = dperfil.validar(r["perfil"])[0].resumen()
        partes, comps = [], []
        if r["confirmacion"]:
            partes.append(f"Preparé la propuesta del informe con el perfil «{resumen}». Revísela y confirme.")
            comps += a2ui.confirmaciones([r["confirmacion"]])
        if r["presentacion"]:
            pres = r["presentacion"]
            partes.append(dservice.texto_esquema(pres["esquema"], dscope.Alcance(**pres["alcance"])))
            if ag:  # el esquema sigue el flujo del chat: «quita la 3», «genera»…
                ag.mem.pendiente = pres
                _guardar_memoria(cid, ag)
        texto = "\n\n".join(partes)
        ui = a2ui.mensaje("s_" + uuid.uuid4().hex[:8], comps) if comps else None
        mid = guardar_msg(cid, "assistant", texto, a2ui_=ui, estado="Aclaración") if cid else None
        _reemplazar_tarjeta(eid, [])
        return {"estado": "Aclaración", "mensaje": {"id": mid, "rol": "assistant", "texto": texto, "a2ui": ui, "estado": "Aclaración"}}

    @app.post("/api/solicitudes/{sid}/confirmar")
    async def confirmar_solicitud(sid: str, body: ConfirmarIn, rol: str = Depends(rol_de)):
        """Quien pidió el informe confirma (con sus cambios) y recién entonces se genera."""
        ctx = new_ctx(body.conversation_id); ctx.rol = rol
        ag = get_agent(body.conversation_id) if body.conversation_id else None
        r = await run_in_threadpool(dsolicitudes.confirmar, ctx, sid, body.cambios, body.usuario.model_dump(), ag._llm_texto if ag else None)
        comps = a2ui.descargas([r["archivo"]]) if r.get("archivo") else None
        if comps:
            _reemplazar_tarjeta(sid, comps)
        return {"estado": r["estado"], "mensaje": r["mensaje"], "traza": r.get("traza"), "components": comps}

    @app.post("/api/solicitudes/{sid}/cancelar")
    def cancelar_solicitud(sid: str, body: ConfirmarIn, rol: str = Depends(rol_de)):
        ctx = new_ctx(body.conversation_id); ctx.rol = rol
        r = dsolicitudes.cancelar(ctx, sid, body.usuario.model_dump())
        if r["estado"] == "Cancelada":
            _reemplazar_tarjeta(sid, [])
        return {"estado": r["estado"], "mensaje": r["mensaje"]}

    dist = ROOT / "frontend" / "dist"
    if dist.exists():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/{full:path}")
        def spa(full: str):
            f = dist / full
            return FileResponse(f if f.is_file() else dist / "index.html")

    return app


app = create_app()
