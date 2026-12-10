"""Herramientas de entregables build_docx / build_xlsx / build_pptx con puertas y traza (SPEC §6.4–6.5, §9)."""
from __future__ import annotations

import json
import re
import uuid
from datetime import date, datetime

import docx

from ..agent.router import norm
from ..config import settings
from ..tools.core import Ctx
from ..tools.trace import Traza
from . import analysis, check, content, datasets, docx_builder, pptx_builder, xlsx_builder
from .scope import Alcance

ORDEN = ["Entrada", "Verificación de plantilla y cifras", "Generación", "Comprobación del archivo", "Hallazgos", "Salida"]
V, G, C = ORDEN[1], ORDEN[2], ORDEN[3]
EXT = {"docx": ".docx", "xlsx": ".xlsx", "pptx": ".pptx"}
ENTREGABLES_SCHEMA = """
CREATE TABLE IF NOT EXISTS entregables(id TEXT PRIMARY KEY, conversation_id TEXT, tipo TEXT, nombre TEXT, ruta TEXT,
  version_datos TEXT, alcance TEXT, verificacion TEXT, result_ids TEXT, creado TEXT);
CREATE TABLE IF NOT EXISTS contadores(nombre TEXT PRIMARY KEY, valor INTEGER);
"""
SECCIONES_FALTANTES_MSG = "La plantilla institucional no contiene las secciones obligatorias"


def _numero_informe(db) -> str:
    db.executescript(ENTREGABLES_SCHEMA)
    anio = date.today().year
    db.execute("INSERT OR IGNORE INTO contadores VALUES (?,0)", [f"informe-{anio}"])
    db.execute("UPDATE contadores SET valor=valor+1 WHERE nombre=?", [f"informe-{anio}"])
    n = db.execute("SELECT valor FROM contadores WHERE nombre=?", [f"informe-{anio}"]).fetchone()[0]
    db.commit()
    return f"INF-{anio}-{n:04d}"


def _fuentes(ctx: Ctx, periodos):
    con = ctx.con
    return [r for r in con.execute(
        "SELECT archivo, hoja, periodo, filas, hash FROM fuentes WHERE vigente AND periodo IN (" + ",".join("?" * len(periodos)) + ") ORDER BY periodo",
        list(periodos)).fetchall()]


def _notas(ctx: Ctx, periodos) -> list[str]:
    hs = [h for (h,) in ctx.con.execute("SELECT hash FROM fuentes WHERE vigente AND periodo IN (" + ",".join("?" * len(periodos)) + ")", list(periodos)).fetchall()]
    q = ctx.con.execute("SELECT nivel, detalle FROM calidad WHERE fuente_hash IN (" + ",".join("?" * len(hs)) + ") AND tema IN ('sin_dato','calificacion_cero','duplicados') ORDER BY detalle",
                        hs).fetchall() if hs else []
    return [f"[{n}] {d}" for n, d in q] + ["Los promedios de calificación excluyen valores 0 (sin evaluar).",
                                          "Las cifras provienen de herramientas deterministas sobre los archivos citados; ningún valor fue estimado."]


def generar(ctx: Ctx, tipo: str, al: Alcance, usuario: dict, llm=None, esquema: list[dict] | None = None,
            ajustes: dict | None = None) -> dict:
    """Genera el entregable y persiste su traza (auditoría, Fase 6).
    `ajustes` (informe Word confirmado): dirigido_a, asunto, conclusiones, recomendaciones y hallazgos [(motivo, riesgo)]."""
    r = _generar(ctx, tipo, al, usuario, llm, esquema, ajustes or {})
    from ..tools import store as st
    r["trace_id"] = st.put_trace(ctx.db, r["traza"], None, ctx.conversation_id)
    return r


def asunto_por_defecto(al: Alcance) -> str:
    return f"Informe de la planta docente · {al.etiqueta()} · {', '.join(al.periodos)}"


def _generar(ctx: Ctx, tipo: str, al: Alcance, usuario: dict, llm=None, esquema: list[dict] | None = None,
             ajustes: dict | None = None) -> dict:
    """Devuelve {estado, traza, archivo?, mensaje}. Nunca lanza: las fallas son respuestas controladas."""
    t = Traza(f"build_{tipo}", orden=ORDEN)
    t.ok("Entrada")
    ctx.db.executescript(ENTREGABLES_SCHEMA)
    cat = ctx.catalogo
    version = cat["version_datos"]

    def parar(motivo, riesgo="medio", ev=""):
        t.detener(V, motivo, riesgo, ev)
        return {"estado": t.estado, "traza": t.to_dict(), "archivo": None, "mensaje": f"No se generó el archivo. {motivo}. {ev}".strip()}

    # ---- Puerta: verificación de plantilla y cifras ----
    if not ctx.puede("entregables"):
        return parar("Su rol no permite generar entregables", "medio", "Consulte con el administrador del panel")
    if al.invalidos:
        return parar(f"Periodo(s) inexistente(s): {', '.join(al.invalidos)}", "medio", f"Se esperaba uno de: {', '.join(cat['dimensiones']['periodo'])}")
    if al.desconocida:
        return parar(f"La carrera '{al.desconocida}' no existe en los datos cargados", "medio",
                     "Ejemplos disponibles: " + ", ".join(al.sugerencias or cat["dimensiones"]["carrera"][:3]))
    if tipo in ("docx", "pptx") and not (usuario or {}).get("nombre", "").strip():
        return parar("Falta el nombre del usuario (destinatario)", "medio", "Ingrese su nombre y cargo en la pantalla inicial")
    if tipo == "docx":
        if not docx_builder.PLANTILLA.exists():
            return parar("No se encuentra la plantilla institucional FOR-INF-2.0-0011", "alto", str(docx_builder.PLANTILLA))
        try:
            d = docx.Document(str(docx_builder.PLANTILLA))
            for s in docx_builder.SECCIONES:
                docx_builder._anchor(d, s)
        except Exception as e:  # noqa: BLE001
            return parar(SECCIONES_FALTANTES_MSG, "alto", str(e)[:150])
    aj = ajustes or {}
    perfil = aj.get("perfil")
    if perfil and tipo == "pptx":
        al.n_diapositivas = perfil.diapositivas()
    try:
        bloques, trazas, avisos = datasets.construir(ctx, al, contenido=perfil.contenido if perfil else None,
                                                     max_bloques=3 if perfil and perfil.extension == "breve" else None)
    except LookupError as e:
        t.ok(V, evidencia="alerta"); t.hallazgo(str(e), "bajo", "Pruebe otra carrera, sede o periodo")
        t.estado = "Sin dato"; t.cerrar()
        return {"estado": "Sin dato", "traza": t.to_dict(), "archivo": None, "mensaje": f"Sin datos: {e}"}
    except ValueError as e:
        return parar(f"Alcance inválido: {e}", "medio")
    # cotejo: cada cifra de cada bloque debe existir en sus result_id
    from ..tools import store as st
    permitidos: set[float] = set()
    rids = []
    for b in bloques:
        fuente = set()
        for rid in b.result_ids:
            r = st.get_result(ctx.db, rid); rids.append(rid)
            for f in r["filas"]:
                fuente |= {round(float(c), 4) for c in f if isinstance(c, (int, float)) and not isinstance(c, bool)}
        malas = [x for x in b.numeros() if round(x, 4) not in fuente]
        if malas:
            return parar(f"Bloque «{b.titulo}» con cifras que no coinciden con su resultado", "alto", str(malas[:3]))
        permitidos |= fuente
    for a in avisos:
        t.hallazgo(a, "bajo")
    if perfil:
        t.hallazgo(f"Perfil del documento: {perfil.resumen()}", "bajo")
    for motivo, riesgo in aj.get("hallazgos", []):  # cambios y avisos de la confirmación del solicitante
        t.hallazgo(motivo, riesgo)
    t.ok(V, evidencia="evidencia", fuente=f"{len(bloques)} bloques · {len(set(rids))} resultados verificados",
         nota="plantilla, destinatario, alcance y cifras verificados")

    # ---- Generación ----
    eid = "e_" + uuid.uuid4().hex[:10]
    fuentes = _fuentes(ctx, al.periodos)
    fuentes_txt = [f"{a} (hoja {h}, periodo {p}, {n} filas, SHA-256 {hs[:12]})" for a, h, p, n, hs in fuentes] + [f"Versión de datos: {version}", f"Alcance/filtros: {al.etiqueta()}; periodos {', '.join(al.periodos)}"]
    hoy = date.today()
    base = re.sub(r"[^A-Za-z0-9]+", "_", f"{('informe' if tipo == 'docx' else 'presentacion' if tipo == 'pptx' else 'datos')}_{al.carrera or 'institucional'}_{'_'.join(al.periodos)}").strip("_")
    nombre = f"{base}{EXT[tipo]}"; ruta = settings.outputs_dir / f"{eid}_{nombre}"
    settings.outputs_dir.mkdir(parents=True, exist_ok=True)
    esperado = {}
    try:
        if tipo == "docx":
            numero = _numero_informe(ctx.db); esperado["numero"] = numero
            conc, o1 = (aj["conclusiones"], "confirmadas por el solicitante") if "conclusiones" in aj else content.conclusiones(llm, bloques, cat, al)
            reco, o2 = (aj["recomendaciones"], "confirmadas por el solicitante") if "recomendaciones" in aj else content.recomendaciones(llm, bloques, cat, al, _notas(ctx, al.periodos))
            t.hallazgo(f"Conclusiones: {o1}; recomendaciones: {o2}", "bajo")
            docx_builder.construir(ruta, usuario=usuario, dirigido_a=aj.get("dirigido_a"), numero=numero, fecha=content.fecha_larga(hoy),
                                   asunto=aj.get("asunto") or asunto_por_defecto(al),
                                   antecedentes=content.antecedentes(al, [{"archivo": f[0]} for f in fuentes], usuario, version, perfil),
                                   alcance=content.alcance(al, bloques), objetivos=content.objetivos(al), bloques=bloques,
                                   periodos=al.periodos, alcance_txt=al.etiqueta(),
                                   fuente_corta=f"Fuente: matrices consolidadas de docentes, periodos {', '.join(al.periodos)} (versión de datos {version}). Elaboración: Panel Inteligente de Gestión Institucional (PIGI).",
                                   conclusiones=conc,
                                   recomendaciones=reco, fuentes=fuentes_txt, perfil=perfil)
            esperado["min_palabras_figura"] = 40 if perfil and perfil.balance == "visual" else 70
        elif tipo == "xlsx":
            xlsx_builder.construir(ruta, titulo=f"Planta docente · {al.etiqueta()}", subtitulo=f"Periodos {', '.join(al.periodos)} · versión de datos {version}",
                                   usuario=usuario or {}, bloques=bloques, fuentes=[[a, h, p, n, hs] for a, h, p, n, hs in fuentes],
                                   notas=_notas(ctx, al.periodos), version=version, fecha=content.fecha_larga(hoy))
        else:
            sl = esquema or proponer_esquema(bloques, al)
            diap = _diapositivas(sl, bloques, cat, al, llm, t, perfil)
            esperado["n"] = len(diap) + 2
            pptx_builder.construir(ruta, titulo=f"Planta docente: {al.etiqueta()}", subtitulo=f"Periodos {', '.join(al.periodos)}",
                                   usuario=usuario, fecha=content.fecha_larga(hoy), diapositivas=diap, fuentes=fuentes_txt, version=version)
    except Exception as e:  # noqa: BLE001
        t.ok(G, evidencia="alerta")
        t.detener(G, f"Error al generar el archivo ({type(e).__name__})", "alto", str(e)[:150])
        return {"estado": "Detenida", "traza": t.to_dict(), "archivo": None, "mensaje": "No se generó el archivo por un error interno."}
    t.ok(G, evidencia="evidencia", nota=nombre)

    # ---- Comprobación del archivo (se reabre) ----
    fallos = {"docx": check.docx_, "xlsx": check.xlsx_, "pptx": check.pptx_}[tipo](ruta, permitidos, esperado)
    if fallos:
        ruta.unlink(missing_ok=True)
        if esperado.get("numero"):  # el número no se consume si el informe se descarta
            ctx.db.execute("UPDATE contadores SET valor=valor-1 WHERE nombre=?", [f"informe-{date.today().year}"]); ctx.db.commit()
        t.ok(G, evidencia="evidencia", nota="archivo descartado tras la comprobación")
        t.detener(C, "El archivo no superó la comprobación: " + "; ".join(fallos[:3]), "alto", "; ".join(fallos[3:6]))
        return {"estado": "Detenida", "traza": t.to_dict(), "archivo": None, "mensaje": "El archivo no superó la comprobación y se descartó: " + "; ".join(fallos[:3])}
    t.ok(C, evidencia="evidencia", nota="secciones, marcadores, cifras y fuentes comprobados")
    t.cerrar()
    ctx.db.execute("INSERT INTO entregables VALUES (?,?,?,?,?,?,?,?,?,?)",
                   [eid, ctx.conversation_id, tipo, nombre, str(ruta), version, json.dumps(al.to_dict()), json.dumps({"fallos": []}),
                    json.dumps(sorted(set(rids))), datetime.now().isoformat(timespec="seconds")])
    ctx.db.commit()
    return {"estado": "Lista", "traza": t.to_dict(), "mensaje": "ok",
            "archivo": {"id": eid, "nombre": nombre, "tipo": tipo, "url": f"/api/files/{eid}", "version_datos": version,
                        "comprobaciones": ["secciones obligatorias", "sin marcadores vacíos", "cifras = resultados", "fuentes incluidas"]}}


# ---------- presentaciones: esquema → ajuste → generación ----------
PRIORIDAD = ["total", "dedicacion", "categoria", "horas", "calif", "sede", "carreras_inv"]


def proponer_esquema(bloques, al: Alcance) -> list[dict]:
    disp = {b.key: b for b in bloques}
    cupo = max(3, al.n_diapositivas - 2) - 1  # sin portada, fuentes ni conclusiones
    elegidos = [k for k in PRIORIDAD if k in disp][:cupo]
    return [{"id": k, "titulo": disp[k].titulo} for k in elegidos] + [{"id": "conclusiones", "titulo": "Conclusiones"}]


def texto_esquema(sl: list[dict], al: Alcance) -> str:
    n = len(sl) + 2
    lineas = [f"1. Portada: Planta docente · {al.etiqueta()}"] + [f"{i}. {s['titulo']}" for i, s in enumerate(sl, 2)] + [f"{n}. Fuentes de información"]
    return (f"Propongo esta presentación de {n} diapositivas (periodos {', '.join(al.periodos)}):\n" + "\n".join(lineas) +
            "\n\nPuede ajustarla («quita la 3», «cambia el título de la 4 a …») o escribir «genera» para crearla.")


def ajustar(sl: list[dict], texto: str) -> tuple[list[dict], str]:
    """Devuelve (esquema nuevo, acción): 'confirmar' | 'cancelar' | 'ajustado' | 'ninguna'."""
    n = norm(texto).strip()
    if re.fullmatch(r"(si|sí|ok|dale|adelante|genera(la|lo)?|generar|apruebo|aprobado|listo|confirmo)\W*(genera\w*|presentacion)?\W*", n) or n.startswith(("si,", "si ", "genera")):
        if not re.search(r"\b(quita|elimina|borra|cambia|renombra)", n):
            return sl, "confirmar"
    if re.fullmatch(r"(no|cancela\w*|olvida\w*)\W*", n):
        return sl, "cancelar"
    m = re.search(r"(?:quita|elimina|borra)\w*\s+(?:la\s+)?(?:diapositiva\s+)?(\d+)", n)
    if m:
        k = int(m.group(1)) - 2
        if 0 <= k < len(sl) and sl[k]["id"] != "conclusiones":
            nuevo = sl[:k] + sl[k + 1:]
            return nuevo, "ajustado"
        return sl, "ninguna"
    m = re.search(r"(?:cambia|renombra)\w*\s+(?:el\s+t[ií]tulo\s+de\s+)?(?:la\s+)?(?:diapositiva\s+)?(\d+)\s*(?:a|por|:)\s*(.+)", texto, re.I)
    if m:
        k = int(m.group(1)) - 2
        if 0 <= k < len(sl):
            nuevo = [dict(x) for x in sl]; nuevo[k]["titulo"] = m.group(2).strip().strip("«»\"'")[:80]
            return nuevo, "ajustado"
    return sl, "ninguna"


def _diapositivas(esquema, bloques, cat, al, llm, t, perfil=None) -> list[dict]:
    disp = {b.key: b for b in bloques}
    out = []
    for s in esquema:
        if s["id"] == "conclusiones":
            conc, origen = content.conclusiones(llm, bloques, cat, al)
            t.hallazgo(f"Diapositiva de conclusiones: {origen}", "bajo")
            out.append({"tipo": "texto", "titulo": s["titulo"], "lineas": [f"• {c}" for c in conc[:5]]})
        else:
            b = disp[s["id"]]
            a = analysis.analisis(b, al.periodos, al.etiqueta(), 0, None)
            if perfil:
                a = analysis.aplicar_estilo(a, b, perfil.estilo, perfil.balance)
            titulo = analysis.TITULOS.get(b.key, b.titulo) if s["titulo"] == b.titulo else s["titulo"]  # respeta el título editado por el usuario
            out.append({"tipo": "bloque", "titulo": titulo, "bloque": b, "lineas": [f"• {x}" for x in a["bullets"][:3]],
                        "notas": " ".join(a["parrafos"]), "nota": f"Unidad: {b.unidad}"})
    return out
