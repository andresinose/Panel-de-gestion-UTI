"""Agente orquestador (SPEC §6): enruta en código, el LLM propone la herramienta, el programa ejecuta y verifica."""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime

from ..llm.client import chat, strip_think
from ..tools import store as st
from ..tools.core import Ctx, run_tool
from . import prompts
from ..deliver import scope as dscope, service as dservice, datasets as ddatasets, solicitudes as dsolicitudes, perfil as dperfil
from .budget import ContextBudgeter, ContextoExcedido
from .memory import SessionMemory
from .router import DOC, PRES, RESP_FIJAS, XLS, clasificar, herramientas_para, norm
from .verify import PERIODO as RE_PERIODO, numeros_en, verify_answer

BLOQUEANTES = {"cifras", "entidades", "sin_dato"}
REINTENTABLES = ("Argumentos inválidos", "Dimensión", "Métrica", "Herramienta", "Filtro por")
EXTRA_SCHEMA = """
CREATE TABLE IF NOT EXISTS respuestas_cache(clave TEXT PRIMARY KEY, version_datos TEXT, payload TEXT, creado TEXT);
CREATE TABLE IF NOT EXISTS fallos_verificacion(id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, conversation_id TEXT,
  verificador TEXT, motivo TEXT, mensaje TEXT);
CREATE TABLE IF NOT EXISTS metricas_contexto(id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, conversation_id TEXT,
  fase TEXT, entrada INTEGER, salida_max INTEGER, pct_ventana REAL, recortes TEXT, bloques TEXT);
"""


class LLMNoDisponible(Exception):
    """El servidor del modelo no responde (red, caída o tiempo agotado)."""


def _es_error_contexto(e: Exception) -> bool:
    t = str(e).lower()
    return "maximum context length" in t or "context length" in t or "too many tokens" in t


def _es_error_red(e: Exception) -> bool:
    n = type(e).__name__
    return n in ("APIConnectionError", "APITimeoutError", "ConnectError", "ReadTimeout", "ConnectTimeout", "TimeoutException", "InternalServerError")


def _llm_default(messages, max_tokens, json_mode=False):
    r = chat(messages, max_tokens=max_tokens, json_mode=json_mode)
    return strip_think(r.choices[0].message.content or "")


def extraer_json(txt: str) -> dict | None:
    txt = re.sub(r"^```(?:json)?|```$", "", txt.strip(), flags=re.M).strip()
    try:
        return json.loads(txt)
    except Exception:  # noqa: BLE001
        m = re.search(r"\{.*\}", txt, re.S)
        if m:
            try:
                return json.loads(m.group(0))
            except Exception:  # noqa: BLE001
                return None
    return None


FORMATO_V = 2  # sube al cambiar el formato de redacción: invalida respuestas en caché con el formato anterior


def _n(v):
    """Cifra legible: 256.0 → 256; 11.30 → 11.3."""
    if isinstance(v, float):
        return int(v) if v.is_integer() else round(v, 2)
    return v


def resumen_para_llm(res: dict) -> str:
    r = res["resumen"]
    lin = [f"MÉTRICA: {res.get('metric', 'consulta')} ({res.get('unidad', '')})" if res.get("metric") else "CONSULTA NOMINAL",
           "COLUMNAS: " + " | ".join(r["columnas"])]
    lin += [" | ".join("" if c is None else str(_n(c)) for c in f) for f in r["filas"]]
    if r.get("truncado"):
        lin.append(f"(mostrando {len(r['filas'])} de {r['n_filas']} filas)")
    if r.get("total") is not None:
        lin.append(f"TOTAL: {_n(r['total'])}")
    if res.get("filtros"):
        lin.append("FILTROS: " + "; ".join(f"{k}={'/'.join(v)}" for k, v in res["filtros"].items()))
    return "\n".join(lin)


def resumen_doc_llm(res: dict) -> str:
    lin = [f"DOCUMENTOS (consulta: {res.get('query')})"]
    for f in res["filas"]:
        lin.append(f"[{f[0]}, pág. {f[1]}] ({f[2]}) {f[3]}")
    return "\n".join(lin)


def doc_verif_result(res: dict) -> dict:
    """Pseudo-resultado para verify_answer: cifras y entidades permitidas = las de los fragmentos entregados."""
    texto = " ".join(str(c) for f in res["filas"] for c in f)
    nums = sorted(set(numeros_en(texto)) | {float(f[1]) for f in res["filas"] if isinstance(f[1], (int, float))})
    return {"filas": [nums], "fuente": " ".join(res.get("citas", [])) + " " + texto}


def respuesta_determinista(res: dict) -> str:
    if res.get("tipo") == "documentos":
        out = ["Según los documentos cargados:"]
        for f in res["filas"][:3]:
            out.append(f"- «{f[3]}» ({f[0]}, pág. {f[1]})")
        return "\n".join(out)
    """Último recurso (sin LLM): texto en Markdown armado por código directamente desde el resultado."""
    cols = res["columnas"]
    out = [f"**Resultado: {res.get('metric', 'consulta').replace('_', ' ')}** ({res.get('unidad', '')})".replace(" ()", "")]
    for f in res["filas"][:12]:
        resto = " · ".join(f"{c.replace('_', ' ')} {'' if v is None else _n(v)}" for c, v in zip(cols[1:], f[1:]))
        out.append(f"- **{f[0]}**: {resto}" if resto else f"- {f[0]}")
    if len(res["filas"]) > 12:
        out.append(f"(12 de {len(res['filas'])} filas; el detalle completo está en la tabla)")
    if res.get("total") is not None:
        out.append(f"\n**Total**: {_n(res['total'])}")
    return "\n".join(out)


class Agent:
    def __init__(self, ctx: Ctx, llm=None, memory: SessionMemory | None = None, budgeter: ContextBudgeter | None = None):
        self.ctx, self.llm = ctx, llm or _llm_default
        self.mem = memory or SessionMemory()
        self.budget = budgeter or ContextBudgeter()
        ctx.db.executescript(EXTRA_SCHEMA)
        self.metricas: list[dict] = []
        self.usuario: dict = {}
        self._nombres: list[str] | None = None

    # ---------- utilidades ----------
    def _nombres_personas(self) -> list[str]:
        if self._nombres is None:
            self._nombres = [r[0] for r in self.ctx.con.execute("SELECT nombres FROM personas").fetchall() if r[0]]
        return self._nombres

    def _llamar(self, fase, messages, pr, max_tokens, json_mode=False) -> str:
        m = {"fase": fase, "entrada": pr.total_entrada, "salida_max": pr.max_salida, "pct_ventana": pr.pct_ventana,
             "recortes": pr.recortes, "bloques": pr.bloques}
        self.metricas.append(m)
        self.ctx.db.execute("INSERT INTO metricas_contexto(ts,conversation_id,fase,entrada,salida_max,pct_ventana,recortes,bloques) "
                            "VALUES (?,?,?,?,?,?,?,?)",
                            [datetime.now().isoformat(timespec="seconds"), self.ctx.conversation_id, fase, pr.total_entrada,
                             pr.max_salida, pr.pct_ventana, ",".join(pr.recortes), json.dumps(pr.bloques)])
        self.ctx.db.commit()  # nunca dejar una transacción abierta durante la llamada lenta al LLM
        try:
            return self.llm(messages, max_tokens, json_mode)
        except Exception as e:  # noqa: BLE001
            if _es_error_contexto(e):  # SPEC §6.2.8: reintento con contexto reducido (sin historial ni memoria)
                self._evento("reintento_contexto_reducido")
                red = [x for x in messages[:2] if x["role"] == "system"] + [{"role": "user", "content": messages[-1]["content"][:2500]}]
                try:
                    return self.llm(red, min(max_tokens, 300), json_mode)
                except Exception as e2:  # noqa: BLE001
                    if _es_error_red(e2):
                        raise LLMNoDisponible(str(e2)) from e2
                    raise
            if _es_error_red(e):
                raise LLMNoDisponible(str(e)) from e
            raise

    def _persona_en(self, mensaje: str) -> str | None:
        """Detección en código de una consulta nominal: ≥2 palabras del mensaje coinciden con un mismo nombre."""
        pal = {w for w in re.findall(r"[a-z]{4,}", norm(mensaje))}
        if len(pal) < 2:
            return None
        mejor, mejor_n = None, 1
        for n in self._nombres_personas():
            toks = set(re.findall(r"[a-z]{4,}", norm(n)))
            k = pal & toks
            if len(k) > mejor_n:
                mejor, mejor_n = k, len(k)
        return " ".join(sorted(mejor)) if mejor else None

    def _resumir(self, texto: str) -> str:
        msgs = [{"role": "system", "content": "Resume en máximo 80 palabras los temas, filtros y conclusiones de esta conversación. Conserva cifras clave."},
                {"role": "user", "content": texto[:3500]}]
        return strip_think(self.llm(msgs, 200, False))

    def _evento(self, fase: str):
        """Eventos sin llamada al LLM (acierto de caché, resumen rodante) para el panel de métricas."""
        self.ctx.db.execute("INSERT INTO metricas_contexto(ts,conversation_id,fase,entrada,salida_max,pct_ventana,recortes,bloques) VALUES (?,?,?,0,0,0,'','{}')",
                            [datetime.now().isoformat(timespec="seconds"), self.ctx.conversation_id, fase])
        self.ctx.db.commit()

    def _fallo(self, v, mensaje):
        for f in v.fallos:
            self.ctx.db.execute("INSERT INTO fallos_verificacion(ts,conversation_id,verificador,motivo,mensaje) VALUES (?,?,?,?,?)",
                                [datetime.now().isoformat(timespec="seconds"), self.ctx.conversation_id,
                                 f["verificador"], f["motivo"], mensaje[:300]])
        self.ctx.db.commit()

    def _fin(self, texto, estado, **kw) -> dict:
        self.mem.agregar_turno(kw.pop("_usuario"), texto)
        if self.mem.excede():
            self.mem.comprimir(self._resumir)
            self._evento("resumen_rodante")
        return {"texto": texto, "estado": estado, "metricas": self.metricas[-3:], **kw}

    # ---------- entregables (Fase 5) ----------
    def _llm_texto(self, msgs, max_tokens, json_mode=False):
        return self.llm(msgs, max_tokens, json_mode)

    def _resp_entregable(self, texto, estado, mensaje, archivos=None, traza=None, intent="entregable", confirmaciones=None, entrevistas=None):
        return self._fin(texto, estado, _usuario=mensaje, intent=intent, result_id=None, traza=traza, cache_hit=False,
                         archivos=archivos or [], confirmaciones=confirmaciones or [], entrevistas=entrevistas or [])

    def _generar_y_resumir(self, tipos, al, mensaje, esquema=None, perfil=None):
        textos, archivos, confirmaciones, traza, estado = [], [], [], None, "Lista"
        etq = {"docx": "el informe Word", "xlsx": "el libro Excel", "pptx": "la presentación"}
        for tp in tipos:
            if tp == "docx":  # el informe Word pasa antes por la confirmación de quien lo pide (SPEC §9.1)
                p = dsolicitudes.preparar(self.ctx, al, self.usuario, llm=self._llm_texto)
                if p["estado"] == "Pendiente":
                    confirmaciones.append(p)
                    textos.append("Preparé la propuesta del informe Word. Revísela y confirme: puede ajustar el alcance, el asunto, "
                                  "a quién va dirigido y las conclusiones y recomendaciones antes de generarlo.")
                else:
                    estado = p["estado"]; textos.append(p["mensaje"])
                continue
            p_obj = dperfil.validar(perfil)[0] if perfil else None
            r = dservice.generar(self.ctx, tp, al, self.usuario, llm=self._llm_texto, esquema=esquema, ajustes={"perfil": p_obj} if p_obj else None)
            traza = r["traza"]
            if r["estado"] == "Lista":
                archivos.append(r["archivo"])
                textos.append(f"Generé {etq[tp]}: {r['archivo']['nombre']}. Comprobado tras generarse: secciones obligatorias, "
                              "sin marcadores vacíos, cifras iguales a los resultados y fuentes incluidas.")
            else:
                estado = r["estado"]
                textos.append(r["mensaje"])
        if archivos:
            self.mem.actualizar_estado({"filters": {k: v for k, v in al.filtros().items()}}, None)
        estado = "Lista" if archivos else ("Aclaración" if confirmaciones else estado)
        return self._resp_entregable("\n".join(textos), estado, mensaje, archivos, traza, confirmaciones=confirmaciones)

    def _pendiente(self, mensaje):
        pend = self.mem.pendiente
        al = dscope.Alcance(**pend["alcance"])
        esq, accion = dservice.ajustar(pend["esquema"], mensaje)
        if accion == "confirmar":
            self.mem.pendiente = None
            return self._generar_y_resumir(["pptx"], al, mensaje, esquema=esq, perfil=pend.get("perfil"))
        if accion == "cancelar":
            self.mem.pendiente = None
            return self._resp_entregable("De acuerdo, cancelé la presentación.", "Lista", mensaje)
        if accion == "ajustado":
            pend["esquema"] = esq
            return self._resp_entregable(dservice.texto_esquema(esq, al), "Aclaración", mensaje)
        if re.search(r"\b(quita|elimina|borra|cambia|renombra)", norm(mensaje)):
            return self._resp_entregable("No pude aplicar ese ajuste. Indique, por ejemplo, «quita la 3» o «cambia el título de la 4 a …» "
                                         "(la portada, las conclusiones y las fuentes no se pueden quitar).", "Aclaración", mensaje)
        self.mem.pendiente = None  # mensaje nuevo: se descarta el esquema pendiente
        return None

    def _entregable(self, mensaje):
        al = dscope.parsear(self.ctx, mensaje)
        n = norm(mensaje)
        if not al.carrera and not al.sede and re.search(r"\b(estos|esos|los) datos|lo anterior|esta consulta|esa consulta", n):
            al.carrera = self.mem.estado.get("carrera") if isinstance(self.mem.estado.get("carrera"), str) else None
            al.sede = self.mem.estado.get("sede") if isinstance(self.mem.estado.get("sede"), str) else None
        if al.desconocida and not al.carrera:
            return self._resp_entregable(f"Consulta detenida. La carrera '{al.desconocida}' no existe en los datos cargados. "
                                         f"Se esperaba una como: {', '.join(al.sugerencias)}.", "Detenida", mensaje)
        if al.ambiguas:
            return self._resp_entregable("Hay varias carreras que coinciden: " + "; ".join(al.ambiguas) + ". ¿A cuál se refiere?", "Aclaración", mensaje)
        tipos = [t for t, rx in (("docx", DOC), ("xlsx", XLS)) if rx.search(n)]
        documentos = [t for t in ("docx", "pptx") if (t == "pptx" and PRES.search(n)) or (t == "docx" and (t in tipos or not tipos and not PRES.search(n)))]
        if documentos:  # informe y presentación: primero la entrevista sobre propósito, estilo y contenido (SPEC §9.2)
            e = dsolicitudes.iniciar_entrevista(self.ctx, documentos, al, self.usuario, mensaje)
            if e["estado"] != "Pendiente":
                return self._resp_entregable(e["mensaje"], e["estado"], mensaje)
            extra = self._generar_y_resumir(["xlsx"], al, mensaje) if "xlsx" in tipos else None
            if extra:
                self.mem.historial = self.mem.historial[:-2]
            que = " y ".join({"docx": "el informe", "pptx": "la presentación"}[t] for t in documentos)
            texto = (extra["texto"] + "\n\n" if extra else "") + (
                f"Antes de preparar {que}, responda unas preguntas breves sobre el propósito, el estilo y el contenido del documento. "
                "Ya marqué las opciones sugeridas según su pedido y sus preferencias anteriores.")
            return self._resp_entregable(texto, "Aclaración", mensaje, extra["archivos"] if extra else None, entrevistas=[e])
        if PRES.search(n):
            try:
                bloques, _, _ = ddatasets.construir(self.ctx, al)
            except LookupError as e:
                return self._resp_entregable(f"Sin datos para esa presentación: {e}.", "Sin dato", mensaje)
            except ValueError as e:
                return self._resp_entregable(f"Consulta detenida. {e}", "Detenida", mensaje)
            esq = dservice.proponer_esquema(bloques, al)
            self.mem.pendiente = {"alcance": al.to_dict(), "esquema": esq}
            prefijo = ""
            if tipos:
                r = self._generar_y_resumir(tipos, al, mensaje)
                prefijo = r["texto"] + "\n\n"
                texto = prefijo + dservice.texto_esquema(esq, al)
                self.mem.historial = self.mem.historial[:-2]  # se reemplaza el turno parcial
                return self._resp_entregable(texto, "Lista" if r.get("archivos") else "Aclaración", mensaje, r.get("archivos"), r.get("traza"),
                                             confirmaciones=r.get("confirmaciones"))
            return self._resp_entregable(dservice.texto_esquema(esq, al), "Aclaración", mensaje)
        return self._generar_y_resumir(tipos or ["docx"], al, mensaje)

    # ---------- turno ----------
    def turn(self, mensaje: str) -> dict:
        try:
            return self._turn(mensaje)
        finally:
            self.ctx.db.commit()  # incluso si el turno falla, se libera el bloqueo de escritura de SQLite

    def _turn(self, mensaje: str) -> dict:
        self.metricas = []
        if self.mem.pendiente:
            r = self._pendiente(mensaje)
            if r is not None:
                return r
        intent = clasificar(mensaje)
        if intent == "entregable":
            return self._entregable(mensaje)
        if intent in RESP_FIJAS:
            return self._fin(RESP_FIJAS[intent], "Lista" if intent == "charla" else "Sin dato",
                             _usuario=mensaje, intent=intent, result_id=None, traza=None, cache_hit=False)
        cat = self.ctx.catalogo
        ver = cat["version_datos"]
        clave = hashlib.sha256(json.dumps([norm(mensaje), self.mem.estado, ver, FORMATO_V], sort_keys=True).encode()).hexdigest()[:24]
        hit = self.ctx.db.execute("SELECT payload FROM respuestas_cache WHERE clave=? AND version_datos=?", [clave, ver]).fetchone()
        if hit:
            r = json.loads(hit[0])
            self._evento("cache_respuesta")
            return self._fin(r["texto"], r["estado"], _usuario=mensaje, intent=intent, result_id=r.get("result_id"),
                             traza=r.get("traza"), cache_hit=True, fuente=r.get("fuente"))

        # 0) Puerta previa en código: periodos inexistentes en el mensaje (no se gasta LLM)
        malos = [p for p in set(RE_PERIODO.findall(mensaje.upper())) if p not in cat["dimensiones"]["periodo"]] if intent != "documentos" else []
        if malos:
            tr = run_tool(self.ctx, "query_metric", {"metric": "n_docentes", "filters": {"periodo": malos[0]}})
            return self._fin(tr["mensaje"], tr["estado"], _usuario=mensaje, intent=intent, result_id=None,
                             traza=tr["traza"], cache_hit=False)

        # 1) El LLM propone la herramienta (JSON propio, validado en código; hasta 2 reintentos)
        nombres = ["search_documents", "summarize_document"] if intent == "documentos" else herramientas_para(mensaje)
        plan_msgs_extra, tool_res, args, tool = [], None, {}, None
        persona = self._persona_en(mensaje) if intent != "documentos" else None
        if persona:  # consulta nominal detectada en código → herramienta directa
            per = (RE_PERIODO.findall(mensaje.upper()) or [None])[0]
            args = {"query": persona, **({"periodo": per} if per else {})}
            tool, nombres = "get_person", ["get_person"]
            tool_res = run_tool(self.ctx, tool, args)
        for intento in range(0 if persona else 3):
            try:
                msgs, pr = self.budget.armar(system=prompts.SYSTEM, herramientas=prompts.herramientas_texto(nombres),
                                             catalogo=prompts.catalogo_compacto(cat), memoria=self.mem.texto(),
                                             historial=self.mem.historial, usuario=mensaje + "".join(plan_msgs_extra),
                                             max_salida=300)
            except ContextoExcedido as e:
                return self._fin(f"No puedo procesar esa consulta: es demasiado larga para mi ventana de contexto ({e}). "
                                 "Intente una pregunta más corta.", "Detenida", _usuario=mensaje, intent=intent,
                                 result_id=None, traza=None, cache_hit=False)
            plan = extraer_json(self._llamar("plan", msgs, pr, 300, json_mode=True))
            if not plan or not isinstance(plan, dict):
                plan_msgs_extra = ["\n[Error: responde solo JSON válido con 'tool' y 'args']"]
                continue
            if "pregunta" in plan and "?" not in str(plan["pregunta"]):
                plan_msgs_extra = ["\n[Error: si no puedes consultar, formula una pregunta de aclaración; no afirmes datos]"]
                continue
            if "pregunta" in plan:
                return self._fin(str(plan["pregunta"]), "Aclaración", _usuario=mensaje, intent=intent,
                                 result_id=None, traza=None, cache_hit=False)
            tool, args = plan.get("tool"), plan.get("args") or {}
            if tool not in nombres:
                plan_msgs_extra = [f"\n[Error: herramienta '{tool}' no disponible; use una de {nombres}]"]
                tool_res = None
                continue
            tool_res = run_tool(self.ctx, tool, args)
            h = tool_res["traza"]["hallazgos"]
            if tool_res["estado"] == "Detenida" and h and h[0]["motivo"].startswith(REINTENTABLES) and intento < 2:
                plan_msgs_extra = [f"\n[Error de la herramienta: {tool_res['mensaje'][:200]}. Corrige los argumentos.]"]
                continue
            break
        if tool_res is None:
            return self._fin("No pude interpretar la consulta como una operación sobre los datos. ¿Puede reformularla? "
                             "Ejemplo: «¿Cuántos docentes hay en A26 por sede?»", "Detenida", _usuario=mensaje,
                             intent=intent, result_id=None, traza=None, cache_hit=False)

        # 2) Negativas controladas (código, no LLM): Detenida / Sin dato
        if tool_res["estado"] != "Lista":
            texto = tool_res["mensaje"]
            v = verify_answer(texto, None, cat, mensaje_usuario=mensaje)
            return self._fin(texto, tool_res["estado"], _usuario=mensaje, intent=intent, result_id=None,
                             traza=tool_res["traza"], cache_hit=False)
        if tool == "resolve_entity":
            return self._fin(tool_res["mensaje"], "Lista", _usuario=mensaje, intent=intent, result_id=None,
                             traza=tool_res["traza"], cache_hit=False)

        # 3) Redacción: el LLM ve solo el resumen compacto; el detalle vive en el result_id
        res = st.get_result(self.ctx.db, tool_res["result_id"])
        nominal = tool == "get_person"
        es_doc = res.get("tipo") == "documentos"
        texto, fallos, intentos_red = None, [], 0
        aviso = ""
        for intento in range(2):
            try:
                msgs, pr = self.budget.armar(system=prompts.SYSTEM + "\n" + (prompts.RESPUESTA_DOC if es_doc else prompts.RESPUESTA),
                                             herramientas="", catalogo="", memoria=self.mem.texto(), historial=self.mem.historial,
                                             usuario=mensaje + aviso, max_salida=500 if es_doc else 450,
                                             resultados="RESULTADO\n" + (resumen_doc_llm(res) if es_doc else resumen_para_llm(res)))
            except ContextoExcedido:
                break
            cand = self._llamar("respuesta", msgs, pr, 450)
            v = verify_answer(cand, doc_verif_result(res) if es_doc else res, cat, mensaje_usuario=mensaje, nombres_personas=self._nombres_personas(),
                              nominal_autorizada=nominal)
            if v.fallos:
                self._fallo(v, mensaje)
            bloq = [f for f in v.fallos if f["verificador"] in BLOQUEANTES]
            if not bloq:
                texto = v.texto
                break
            aviso = f"\n[Corrige: {bloq[0]['motivo']}. Usa solo cifras del resultado.]"
        if texto is None:  # bloqueo: se sustituye por el texto determinista con los valores reales
            texto = respuesta_determinista(res)
        notas = [h["motivo"] for h in tool_res["traza"]["hallazgos"] if h["riesgo"] in ("medio", "alto")]
        pie = f"\n\nFuente: {'; '.join(res['citas']) if es_doc else res['fuente']} · datos v{res['version_datos']}" + (f"\nNota: {'; '.join(notas)}" if notas else "")
        texto = re.sub(r"(?im)^\s*\**fuentes?\**:.*$", "", texto).strip() + pie

        self.mem.actualizar_estado(args, tool_res["result_id"])
        out = {"texto": texto, "estado": "Lista", "result_id": tool_res["result_id"], "traza": tool_res["traza"], "fuente": res["fuente"]}
        if not nominal:
            self.ctx.db.execute("INSERT OR REPLACE INTO respuestas_cache VALUES (?,?,?,?)",
                                [clave, ver, json.dumps(out, ensure_ascii=False), datetime.now().isoformat(timespec="seconds")])
            self.ctx.db.commit()
        return self._fin(texto, "Lista", _usuario=mensaje, intent=intent, result_id=tool_res["result_id"],
                         traza=tool_res["traza"], cache_hit=False, fuente=res["fuente"])
