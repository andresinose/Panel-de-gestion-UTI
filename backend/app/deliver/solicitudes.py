"""Confirmación previa del informe Word (SPEC §9.1): el sistema propone, quien lo pidió revisa y edita, y solo entonces se genera.
Solo son editables el alcance, el asunto, el destinatario y los textos redactados; las cifras nunca."""
from __future__ import annotations

import json
import uuid
from datetime import datetime

from ..agent.verify import numeros_en
from ..tools.core import Ctx, resolve
from . import content, datasets, perfil as pf, service
from .scope import Alcance

SCHEMA = """CREATE TABLE IF NOT EXISTS solicitudes_entregable(id TEXT PRIMARY KEY, conversation_id TEXT, tipo TEXT,
  solicitante TEXT, rol TEXT, estado TEXT, propuesta TEXT, final TEXT, archivo_id TEXT, creado TEXT, actualizado TEXT);
CREATE TABLE IF NOT EXISTS entrevistas_entregable(id TEXT PRIMARY KEY, conversation_id TEXT, tipos TEXT, solicitante TEXT,
  rol TEXT, estado TEXT, alcance TEXT, sugerido TEXT, perfil TEXT, pedido TEXT, creado TEXT, actualizado TEXT);
CREATE TABLE IF NOT EXISTS preferencias_perfil(solicitante TEXT PRIMARY KEY, perfil TEXT, actualizado TEXT);"""
EDITABLES = {"carrera", "sede", "periodos", "asunto", "dirigido_a", "conclusiones", "recomendaciones"}
CAMPOS_ALCANCE = ("carrera", "sede", "periodos")


def _ahora() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _negativa(estado: str, mensaje: str) -> dict:
    return {"estado": estado, "mensaje": mensaje, "traza": None, "archivo": None}


def _bloques(ctx: Ctx, al: Alcance, perfil: pf.Perfil | None = None):
    return datasets.construir(ctx, al, contenido=perfil.contenido if perfil else None,
                              max_bloques=3 if perfil and perfil.extension == "breve" else None)[0]


def _textos(ctx: Ctx, al: Alcance, llm, perfil: pf.Perfil | None = None):
    """Bloques verificados + conclusiones y recomendaciones propuestas para ese alcance."""
    bloques = _bloques(ctx, al, perfil)
    conc, _ = content.conclusiones(llm, bloques, ctx.catalogo, al)
    reco, _ = content.recomendaciones(llm, bloques, ctx.catalogo, al, service._notas(ctx, al.periodos))
    return bloques, conc, reco


def _puertas(ctx: Ctx, al: Alcance, usuario: dict) -> dict | None:
    """Comprobaciones previas comunes a la entrevista y a la propuesta (None si todo está en orden)."""
    cat = ctx.catalogo
    if not ctx.puede("entregables"):
        return _negativa("Detenida", "Su rol no permite generar entregables.")
    if not (usuario or {}).get("nombre", "").strip():
        return _negativa("Detenida", "Falta su nombre: ingréselo en la pantalla inicial.")
    if al.invalidos:
        return _negativa("Detenida", f"Periodo(s) inexistente(s): {', '.join(al.invalidos)}. Se esperaba uno de: {', '.join(cat['dimensiones']['periodo'])}.")
    if al.desconocida:
        return _negativa("Detenida", f"La carrera '{al.desconocida}' no existe en los datos cargados.")
    return None


def preparar(ctx: Ctx, al: Alcance, usuario: dict, llm=None, perfil: pf.Perfil | None = None) -> dict:
    """Arma la propuesta del informe sin generar el archivo. Aplica las mismas puertas que la generación."""
    ctx.db.executescript(SCHEMA)
    cat = ctx.catalogo
    bloqueo = _puertas(ctx, al, usuario)
    if bloqueo:
        return bloqueo
    try:
        _, conc, reco = _textos(ctx, al, llm, perfil)
    except LookupError as e:
        return _negativa("Sin dato", f"Sin datos: {e}.")
    except ValueError as e:
        return _negativa("Detenida", f"Alcance inválido: {e}.")
    p = {"id": "sol_" + uuid.uuid4().hex[:10], "tipo": "docx", "estado": "Pendiente",
         "alcance": {"carrera": al.carrera, "sede": al.sede, "periodos": list(al.periodos)},
         "dirigido_a": {"nombre": usuario["nombre"].strip(), "cargo": (usuario.get("cargo") or "").strip()},
         "asunto": service.asunto_por_defecto(al), "conclusiones": conc, "recomendaciones": reco,
         "opciones": {"carrera": cat["dimensiones"]["carrera"], "sede": cat["dimensiones"]["sede"], "periodo": cat["dimensiones"]["periodo"]},
         "perfil": perfil.to_dict() if perfil else None}
    ctx.db.execute("INSERT INTO solicitudes_entregable VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                   [p["id"], ctx.conversation_id, "docx", p["dirigido_a"]["nombre"], ctx.rol, "Pendiente",
                    json.dumps(p, ensure_ascii=False), None, None, _ahora(), _ahora()])
    ctx.db.commit()
    return p


def _cargar(ctx: Ctx, sid: str, usuario: dict):
    """(propuesta, error). Valida existencia, estado pendiente y que quien actúa sea quien solicitó."""
    ctx.db.executescript(SCHEMA)
    fila = ctx.db.execute("SELECT solicitante, estado, propuesta FROM solicitudes_entregable WHERE id=?", [sid]).fetchone()
    if not fila:
        return None, _negativa("Detenida", "La solicitud no existe.")
    solicitante, estado, propuesta = fila
    if estado != "Pendiente":
        return None, _negativa("Detenida", f"La solicitud ya fue {estado.lower()}.")
    if solicitante != (usuario or {}).get("nombre", "").strip():
        return None, _negativa("Detenida", "Solo quien solicitó el informe puede confirmarlo o cancelarlo.")
    return json.loads(propuesta), None


def _alcance(ctx: Ctx, base: dict, cambios: dict) -> tuple[Alcance | None, str]:
    """Alcance final validado contra el catálogo (los valores se aceptan solo si existen)."""
    dims = ctx.catalogo["dimensiones"]
    carrera, sede = cambios.get("carrera", base["carrera"]), cambios.get("sede", base["sede"])
    periodos = cambios.get("periodos", base["periodos"])
    if carrera:
        r = resolve(ctx, "carrera", carrera)
        if r["match"] is None or r["tipo"] == "contenida":
            return None, f"La carrera «{carrera}» no existe en los datos cargados."
        carrera = r["match"]
    if sede and sede not in dims["sede"]:
        return None, f"La sede «{sede}» no existe. Opciones: {', '.join(dims['sede'])}."
    if not periodos or any(p not in dims["periodo"] for p in periodos):
        return None, f"Periodos no válidos. Opciones: {', '.join(dims['periodo'])}."
    return Alcance(carrera=carrera or None, sede=sede or None, periodos=sorted(periodos, key=dims["periodo"].index)), ""


def _original(p: dict, campo: str):
    """Valor propuesto por el sistema para un campo editable."""
    return p["alcance"][campo] if campo in CAMPOS_ALCANCE else p.get(campo)


def _texto(v) -> str:
    if isinstance(v, dict):
        return f"{v.get('nombre', '')} ({v.get('cargo') or 'sin cargo'})"
    if isinstance(v, list):
        return " / ".join(map(str, v))
    return str(v or "—")


def confirmar(ctx: Ctx, sid: str, cambios: dict, usuario: dict, llm=None) -> dict:
    """Aplica los cambios permitidos y genera el informe. Cada cambio queda en la traza con el antes y el después."""
    p, error = _cargar(ctx, sid, usuario)
    if error:
        return error
    cambios = dict(cambios or {})
    no_editables = sorted(set(cambios) - EDITABLES)
    if no_editables:
        return _negativa("Detenida", f"Campo no editable: {', '.join(no_editables)}. Las cifras, la fecha, el número y «Elaborado por» los pone el sistema.")
    if not ctx.puede("entregables"):
        return _negativa("Detenida", "Su rol no permite generar entregables.")
    if "dirigido_a" in cambios:
        d = cambios["dirigido_a"] or {}
        cambios["dirigido_a"] = {"nombre": str(d.get("nombre", "")).strip()[:120], "cargo": str(d.get("cargo", "")).strip()[:120]}
        if not cambios["dirigido_a"]["nombre"]:
            return _negativa("Detenida", "Indique el nombre de la persona a quien va dirigido el informe.")
    al, motivo = _alcance(ctx, p["alcance"], cambios)
    if al is None:
        return _negativa("Detenida", motivo)
    alcance_cambio = any(cambios.get(k, _original(p, k)) != _original(p, k) for k in CAMPOS_ALCANCE)
    perfil = pf.validar(p["perfil"])[0] if p.get("perfil") else None
    try:
        bloques, conc, reco = _textos(ctx, al, llm, perfil) if alcance_cambio else (_bloques(ctx, al, perfil), p["conclusiones"], p["recomendaciones"])
    except LookupError as e:
        return _negativa("Sin dato", f"Sin datos para el nuevo alcance: {e}.")
    final = {"dirigido_a": cambios.get("dirigido_a", p["dirigido_a"]),
             "asunto": cambios.get("asunto") or (service.asunto_por_defecto(al) if alcance_cambio else p["asunto"]),
             "conclusiones": [x.strip() for x in cambios.get("conclusiones", conc) if str(x).strip()],
             "recomendaciones": [x.strip() for x in cambios.get("recomendaciones", reco) if str(x).strip()]}
    hallazgos = [(f"Cambio del solicitante en «{campo.replace('_', ' ')}»: «{_texto(_original(p, campo))}» → «{_texto(cambios[campo])}»", "bajo")
                 for campo in cambios if _original(p, campo) != cambios[campo]]
    permitidas = {round(x, 2) for b in bloques for x in b.numeros()}
    for campo in ("conclusiones", "recomendaciones"):
        for linea in cambios.get(campo, []):
            raras = [n for n in numeros_en(str(linea)) if round(n, 2) not in permitidas]
            if raras:
                hallazgos.append((f"Texto editado en {campo} con cifras que no están en los resultados: {', '.join(f'{n:g}' for n in raras)}", "medio"))
    r = service.generar(ctx, "docx", al, usuario, llm, ajustes={**final, "hallazgos": hallazgos, "perfil": perfil})
    if r["estado"] == "Lista":
        ctx.db.execute("UPDATE solicitudes_entregable SET estado='Generada', final=?, archivo_id=?, actualizado=? WHERE id=?",
                       [json.dumps(final, ensure_ascii=False), r["archivo"]["id"], _ahora(), sid])
        ctx.db.commit()
    return r


def cancelar(ctx: Ctx, sid: str, usuario: dict) -> dict:
    _, error = _cargar(ctx, sid, usuario)
    if error:
        return error
    ctx.db.execute("UPDATE solicitudes_entregable SET estado='Cancelada', actualizado=? WHERE id=?", [_ahora(), sid])
    ctx.db.commit()
    return {"estado": "Cancelada", "mensaje": "Solicitud cancelada; no se generó ningún archivo.", "traza": None, "archivo": None}


# ---------- Entrevista previa (perfil del documento) ----------
def _preferencias(ctx: Ctx, solicitante: str) -> dict | None:
    fila = ctx.db.execute("SELECT perfil FROM preferencias_perfil WHERE solicitante=?", [solicitante]).fetchone()
    return json.loads(fila[0]) if fila else None


def iniciar_entrevista(ctx: Ctx, tipos: list[str], al: Alcance, usuario: dict, pedido: str) -> dict:
    """Abre la entrevista con un perfil sugerido (preferencias previas del usuario + lo que dice el pedido)."""
    ctx.db.executescript(SCHEMA)
    bloqueo = _puertas(ctx, al, usuario)
    if bloqueo:
        return bloqueo
    nombre = usuario["nombre"].strip()
    sugerido = pf.sugerir(pedido, tipos[0], previas=_preferencias(ctx, nombre))
    e = {"id": "ent_" + uuid.uuid4().hex[:10], "tipos": list(tipos), "estado": "Pendiente", "alcance": al.to_dict(),
         "sugerido": sugerido.to_dict(), "opciones": {k: dict(v) for k, v in pf.OPCIONES.items()}}
    ctx.db.execute("INSERT INTO entrevistas_entregable VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                   [e["id"], ctx.conversation_id, json.dumps(e["tipos"]), nombre, ctx.rol, "Pendiente", json.dumps(e["alcance"]),
                    json.dumps(e["sugerido"], ensure_ascii=False), None, pedido[:500], _ahora(), _ahora()])
    ctx.db.commit()
    return e


def responder_entrevista(ctx: Ctx, eid: str, datos: dict, usuario: dict, llm=None) -> dict:
    """Valida las respuestas, recuerda las preferencias y prepara la propuesta (Word) y/o el esquema (presentación)."""
    ctx.db.executescript(SCHEMA)
    fila = ctx.db.execute("SELECT solicitante, estado, tipos, alcance FROM entrevistas_entregable WHERE id=?", [eid]).fetchone()
    if not fila:
        return _negativa("Detenida", "La entrevista no existe.")
    solicitante, estado, tipos, alcance = fila
    if estado != "Pendiente":
        return _negativa("Detenida", f"La entrevista ya fue {estado.lower()}.")
    if solicitante != (usuario or {}).get("nombre", "").strip():
        return _negativa("Detenida", "Solo quien solicitó el documento puede responder la entrevista.")
    perfil, error = pf.validar(datos)
    if error:
        return _negativa("Detenida", error)
    al = Alcance(**json.loads(alcance))
    r = {"estado": "Aclaración", "mensaje": "ok", "perfil": perfil.to_dict(), "confirmacion": None, "presentacion": None}
    tipos = json.loads(tipos)
    if "docx" in tipos:
        p = preparar(ctx, al, usuario, llm, perfil)
        if p["estado"] != "Pendiente":
            return p
        r["confirmacion"] = p
    if "pptx" in tipos:
        al.n_diapositivas = perfil.diapositivas()
        try:
            bloques = _bloques(ctx, al, perfil)
        except LookupError as e:
            return _negativa("Sin dato", f"Sin datos: {e}.")
        r["presentacion"] = {"alcance": al.to_dict(), "esquema": service.proponer_esquema(bloques, al), "perfil": perfil.to_dict()}
    ctx.db.execute("UPDATE entrevistas_entregable SET estado='Respondida', perfil=?, actualizado=? WHERE id=?",
                   [json.dumps(perfil.to_dict(), ensure_ascii=False), _ahora(), eid])
    ctx.db.execute("INSERT OR REPLACE INTO preferencias_perfil VALUES (?,?,?)",
                   [solicitante, json.dumps(perfil.to_dict(), ensure_ascii=False), _ahora()])
    ctx.db.commit()
    return r
