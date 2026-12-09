"""Alcance de un entregable: carrera / sede / periodos, extraídos del mensaje y validados contra el catálogo."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..agent.router import norm
from ..tools.core import Ctx, resolve

PARASITAS = {"docentes", "docente", "planta", "informe", "reporte", "presentacion", "diapositivas", "diapositiva",
             "periodo", "periodos", "sobre", "datos", "excel", "word", "genera", "generar", "tema", "completa", "general",
             "carrera", "sede", "para", "como", "esta", "este", "todos", "todas", "tiempo", "horas", "completo", "parcial"}
RE_PER = re.compile(r"\b([a-z]\d{2})\b")


@dataclass
class Alcance:
    carrera: str | None = None
    sede: str | None = None
    periodos: list[str] = field(default_factory=list)
    n_diapositivas: int = 8
    ambiguas: list[str] = field(default_factory=list)
    invalidos: list[str] = field(default_factory=list)
    desconocida: str | None = None   # nombre de carrera pedido que no existe en los datos
    sugerencias: list[str] = field(default_factory=list)

    def filtros(self) -> dict:
        f = {}
        if self.carrera: f["carrera"] = self.carrera
        if self.sede: f["sede"] = self.sede
        return f

    def etiqueta(self) -> str:
        partes = [self.carrera.title() if self.carrera else "toda la institución"]
        if self.sede: partes.append(f"sede {self.sede.title()}")
        return ", ".join(partes)

    def to_dict(self) -> dict:
        return {"carrera": self.carrera, "sede": self.sede, "periodos": self.periodos, "n_diapositivas": self.n_diapositivas}


def parsear(ctx: Ctx, mensaje: str) -> Alcance:
    n = norm(mensaje)
    dims = ctx.catalogo["dimensiones"]
    a = Alcance()
    for p in RE_PER.findall(n):
        P = p.upper()
        if P in dims["periodo"]:
            if P not in a.periodos:
                a.periodos.append(P)
        elif P not in a.invalidos:
            a.invalidos.append(P)
    if not a.periodos:
        a.periodos = list(dims["periodo"])
    a.periodos = sorted(set(a.periodos), key=dims["periodo"].index)
    for s in dims["sede"]:
        if re.search(rf"\b{norm(s)}\b", n):
            a.sede = s
    m = re.search(r"(\d{1,2})\s*(diapositivas|slides|laminas)", n)
    if m:
        a.n_diapositivas = max(5, min(int(m.group(1)), 12))
    pal = [w for w in re.findall(r"[a-z]+", n)]
    mejor, amb = None, []
    for ln in (4, 3, 2, 1):
        for i in range(len(pal) - ln + 1):
            fr = pal[i:i + ln]
            if len(" ".join(fr)) < 5 or all(w in PARASITAS or len(w) < 3 for w in fr) or fr[0] in PARASITAS or fr[-1] in PARASITAS:
                continue
            r = resolve(ctx, "carrera", " ".join(fr))
            if r["match"]:
                mejor = r["match"]; break
            if r["tipo"] == "ambigua" and not amb:
                amb = r["sugerencias"]
        if mejor:
            break
    a.carrera = mejor
    if not mejor and amb:
        a.ambiguas = amb
    if not mejor and not amb:
        cand = _carrera_pedida(n, dims)
        if cand:
            a.desconocida = cand
            import difflib
            a.sugerencias = difflib.get_close_matches(cand.upper(), dims["carrera"], n=3, cutoff=0.3) or dims["carrera"][:3]
    return a


IGNORAR = PARASITAS | {"la", "el", "los", "las", "de", "del", "un", "una", "toda", "todo", "institucion", "universidad", "indoamerica", "general",
                       "titulares", "titular", "categoria", "dedicacion", "investigacion", "vinculacion", "calificaciones", "calificacion",
                       "profesores", "profesor", "hasta", "con", "por", "mis", "estos", "esos", "datos", "ultimo", "actual", "nuevo", "resumen"}
CONJ = {"y", "e", "en", "con", "para", "que", "al", "a", "por"}


def _carrera_pedida(n: str, dims: dict) -> str | None:
    """Si el usuario nombra una carrera/programa que no existe (p. ej. «informe de Astronomía»), devuelve ese texto."""
    sedes = {w for s in dims["sede"] for w in re.findall(r"[a-z]+", norm(s))}
    for m in re.finditer(r"\b(?:carrera|programa|maestria|licenciatura|ingenieria|facultad)\s+(?:de|en|del)?\s*((?:[a-z]+\s*){1,4})|\b(?:de|del|sobre)\s+(?:la\s+|el\s+|los\s+|las\s+)?((?:[a-z]+\s*){1,4})", n):
        frase = m.group(1) or m.group(2)
        toks = []
        for w in re.findall(r"[a-z]+", frase):
            if w in CONJ or w.isdigit():
                break
            toks.append(w)
        toks = [w for w in toks if w not in IGNORAR and w not in sedes and not RE_PER.fullmatch(w) and len(w) > 2]
        if toks:
            return " ".join(toks)
    return None
