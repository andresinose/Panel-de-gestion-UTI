"""Verificadores post-respuesta (SPEC §6.4). Código puro: el LLM nunca valida al LLM."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..data.ingest import sin_tildes

NUM = re.compile(r"(?<![\w.])\d+(?:[.,]\d+)*")
CEDULA = re.compile(r"\b\d{10}\b")
CORREO = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
PERIODO = re.compile(r"\b[A-Z]\d{2}\b")
MAYUS = re.compile(r"\b[A-ZÁÉÍÓÚÑ]{3,}(?: (?:[A-ZÁÉÍÓÚÑ]{2,}|EN|DE|Y|DEL|LA|LAS|LOS))+\b")


@dataclass
class Verificacion:
    ok: bool = True
    fallos: list[dict] = field(default_factory=list)  # {verificador, motivo}
    texto: str = ""  # texto resultante (puede estar corregido/enmascarado)

    def fallar(self, v: str, motivo: str):
        self.ok = False
        self.fallos.append({"verificador": v, "motivo": motivo})


def parse_num(tok: str) -> float | None:
    t = tok
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", t):          # separador de miles
        t = re.sub(r"[.,]", "", t)
    else:
        t = t.replace(",", ".")
    try:
        return float(t)
    except ValueError:
        return None


def numeros_en(texto: str) -> list[float]:
    limpio = PERIODO.sub(" ", texto)
    limpio = re.sub(r"\b20\d{2}\b", " ", limpio)
    limpio = re.sub(r"(?m)^\s*\d+[.)]\s", " ", limpio)  # viñetas numeradas
    out = []
    for m in NUM.finditer(limpio):
        v = parse_num(m.group(0))
        if v is not None:
            out.append(v)
    return out


def numeros_permitidos(resultado: dict, mensaje_usuario: str = "") -> set[float]:
    ok: set[float] = set()
    for fila in resultado.get("filas", []):
        for c in fila:
            if isinstance(c, (int, float)) and not isinstance(c, bool):
                ok.add(float(c))
    for k in ("total",):
        if isinstance(resultado.get(k), (int, float)):
            ok.add(float(resultado[k]))
    ok.add(float(len(resultado.get("filas", []))))
    ok |= set(numeros_en(mensaje_usuario))
    return ok


def _cerca(a: float, permitidos: set[float]) -> bool:
    return any(abs(a - b) <= max(0.011, 0.005 * abs(b)) for b in permitidos)


def verify_answer(texto: str, resultado: dict | None, catalogo: dict, *, mensaje_usuario: str = "",
                  nombres_personas: list[str] | None = None, nominal_autorizada: bool = False) -> Verificacion:
    v = Verificacion(texto=texto)
    # 5. Sin dato: sin resultado no se admiten cifras
    if resultado is None:
        if numeros_en(texto):
            v.fallar("sin_dato", "Hay cifras sin respaldo de herramienta")
    else:
        # 1. Cifras
        perm = numeros_permitidos(resultado, mensaje_usuario)
        malas = [n for n in numeros_en(texto) if not _cerca(n, perm)]
        if malas:
            v.fallar("cifras", f"Cifras sin respaldo en el resultado: {sorted(set(malas))[:5]}")
    # 3. Entidades
    validos = {p for p in catalogo["dimensiones"]["periodo"]}
    for p in set(PERIODO.findall(texto)):
        if p not in validos:
            v.fallar("entidades", f"Periodo inexistente: {p}")
    conocidos = {sin_tildes(x).upper() for vs in catalogo["dimensiones"].values() for x in vs}
    fuente = sin_tildes(" ".join(str(resultado.get("fuente", "")) if resultado else "")).upper()
    for m in set(MAYUS.findall(texto)):
        mn = sin_tildes(m).upper()
        if not any(mn in c or c in mn for c in conocidos) and mn not in fuente and mn not in sin_tildes(mensaje_usuario).upper():
            v.fallar("entidades", f"Entidad no encontrada en el catálogo: {m}")
    # 6. Privacidad (enmascara; no bloquea)
    t = v.texto
    if CEDULA.search(t) or CORREO.search(t):
        v.texto = CORREO.sub("[correo oculto]", CEDULA.sub("[identificación oculta]", t))
        v.fallar("privacidad", "Cédula/correo enmascarados")
    if not nominal_autorizada and nombres_personas:
        tn = " " + sin_tildes(v.texto).upper() + " "
        for n in nombres_personas:
            if len(n) > 8 and f" {sin_tildes(n).upper()} " in tn:
                v.texto = re.sub(re.escape(n), "[nombre oculto]", v.texto, flags=re.I)
                v.fallar("privacidad", "Nombre de docente en consulta no nominal")
                break
    return v
