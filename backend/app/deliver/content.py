"""Textos del entregable. Estructura/cifras = código; el LLM solo redacta conclusiones y recomendaciones,
sección por sección con contexto fresco (map-reduce, SPEC §6.2.6) y verificadas por código."""
from __future__ import annotations

import re
from datetime import date

from ..agent.budget import truncar_a_cuota
from ..agent.verify import verify_answer
from .analysis import analisis
from .datasets import Bloque, frase_destacada
from .scope import Alcance

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]


def fecha_larga(d: date | None = None) -> str:
    d = d or date.today()
    return f"{d.day} de {MESES[d.month - 1]} de {d.year}"


def resumen_texto(bloques: list[Bloque], cuota=1100) -> str:
    out = []
    for b in bloques:
        out.append(f"## {b.titulo} ({b.unidad})\n" + " | ".join(b.columnas))
        out += [" | ".join("" if c is None else (f"{c:g}" if isinstance(c, (int, float)) else str(c)) for c in f) for f in b.filas]
    return truncar_a_cuota("\n".join(out), cuota)


def _pseudo_resultado(bloques, fuente=""):
    return {"filas": [[v for v in sorted(b.numeros())] for b in bloques], "fuente": fuente}


def _validar(texto, bloques, catalogo, mensaje="") -> tuple[bool, str]:
    v = verify_answer(texto, _pseudo_resultado(bloques), catalogo, mensaje_usuario=mensaje)
    bloq = [f for f in v.fallos if f["verificador"] in ("cifras", "entidades")]
    return (not bloq), v.texto


def formato_es(t: str) -> str:
    """Cifras en formato español (85,25 · 1.686,4 · 2.512) sin tocar años (1900–2100) ni códigos de periodo."""
    t = re.sub(r"(?<![\w.,])(\d{1,3}(?:\.\d{3})*|\d+)\.(\d{1,2})(?![\d\w])", lambda m: (f"{int(m.group(1)):,}".replace(",", ".") if m.group(1).isdigit() and len(m.group(1)) >= 4 else m.group(1)) + "," + m.group(2), t)
    def miles(m):
        v = m.group(1)
        return v if 1900 <= int(v) <= 2100 else f"{int(v):,}".replace(",", ".")
    return re.sub(r"(?<![\w.,])(\d{4,})(?![\d\w.,])", miles, t)


def _lineas(txt: str) -> list[str]:
    out = []
    for ln in txt.splitlines():
        ln = re.sub(r"^\s*(?:[-•*]|\d+[.)])\s*", "", ln).strip()
        if len(ln) > 15:
            out.append(ln)
    return out[:6]


def conclusiones(llm, bloques, catalogo, al: Alcance) -> tuple[list[str], str]:
    """(líneas, origen) origen = 'llm' o 'determinista'."""
    # Respaldo determinista: el primer hallazgo analítico de cada bloque (cifras y variaciones calculadas por código)
    base = [a["parrafos"][0] for a in (analisis(b, al.periodos, al.etiqueta(), 0, None) for b in bloques) if a["parrafos"]]
    if llm:
        msgs = [{"role": "system", "content": "Redactas conclusiones de un informe institucional universitario. Español formal, en tercera persona, sin coloquialismos. Usa SOLO cifras del resumen, copiadas tal cual."},
                {"role": "user", "content": f"Alcance: {al.etiqueta()} · periodos {', '.join(al.periodos)}.\n{resumen_texto(bloques)}\n\n"
                 "Escribe 4 conclusiones numeradas, una frase cada una."}]
        for _ in range(2):
            try:
                t = llm(msgs, 450, False)
            except Exception:  # noqa: BLE001
                break
            ok, limpio = _validar(t, bloques, catalogo)
            ls = [formato_es(x) for x in _lineas(limpio)]
            if ok and len(ls) >= 2:
                return ls, "llm"
            msgs[-1]["content"] += "\n[Corrige: usa únicamente cifras presentes en el resumen.]"
    return base[:5], "determinista"


def recomendaciones(llm, bloques, catalogo, al: Alcance, notas: list[str]) -> tuple[list[str], str]:
    fallback = ["Completar en la matriz de origen los campos «categoría» y «relación con la IES» que figuran como SIN DATO.",
                "Confirmar las equivalencias de nombres de carrera entre periodos para habilitar comparaciones completas.",
                "Verificar las calificaciones iguales a cero para distinguir entre «sin evaluar» y desempeño nulo.",
                "Revisar la distribución de horas de investigación y vinculación frente a la dedicación de la planta."]
    if llm:
        msgs = [{"role": "system", "content": "Redactas recomendaciones de gestión para directivos universitarios. Español formal, en tercera persona e infinitivo o «se recomienda». No incluyas cifras."},
                {"role": "user", "content": f"Alcance: {al.etiqueta()}.\n{resumen_texto(bloques, 700)}\nNotas de calidad: {'; '.join(notas[:3]) or 'ninguna'}\n\n"
                 "Escribe 3 recomendaciones numeradas, una frase cada una, sin números."}]
        for _ in range(2):
            try:
                t = llm(msgs, 350, False)
            except Exception:  # noqa: BLE001
                break
            ls = _lineas(t)
            if len(ls) >= 2 and not re.search(r"\d", " ".join(ls)):
                return ls, "llm"
            msgs[-1]["content"] += "\n[Corrige: sin números.]"
    return fallback, "determinista"


def antecedentes(al, fuentes, usuario, version, perfil=None) -> str:
    texto = (f"La Universidad Indoamérica mantiene matrices consolidadas de la planta docente por periodo académico. "
             f"Por solicitud de {usuario.get('nombre') or 'la unidad requirente'}, se elabora este informe con los archivos validados "
             f"{', '.join(f['archivo'] for f in fuentes)} (versión de datos {version}).")
    if perfil:
        from .perfil import AUDIENCIAS, PROPOSITOS
        fin = perfil.proposito_libre if perfil.proposito == "otro" and perfil.proposito_libre else PROPOSITOS[perfil.proposito]
        texto += f" El documento se elabora con fines de {fin.lower()} y está dirigido a {AUDIENCIAS[perfil.audiencia].lower()}."
    return texto


def alcance(al, bloques) -> str:
    return (f"El informe abarca {al.etiqueta()} en los periodos {', '.join(al.periodos)}. Incluye: "
            + "; ".join(b.titulo.lower() for b in bloques) + ".")


def objetivos(al) -> list[str]:
    return [f"Objetivo general: presentar la situación de la planta docente de {al.etiqueta()} a partir de la información institucional validada.",
            "Objetivo específico 1: describir el número de docentes, su dedicación y su categoría por periodo.",
            "Objetivo específico 2: describir la distribución de horas por actividad y las calificaciones promedio."]
