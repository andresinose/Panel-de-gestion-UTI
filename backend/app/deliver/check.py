"""Comprobación POSTERIOR a la generación: se reabre el archivo y se verifica (SPEC §6.4, §6.5)."""
from __future__ import annotations

import re

import docx
import openpyxl
from pptx import Presentation

from ..agent.router import norm
from .docx_builder import SECCIONES

PLACEHOLDERS = ("Nombre - Apellido", "Informe de ejecución de actividades", "{{", "}}")
NUM = re.compile(r"(?<![\w.])\d+(?:[.,]\d+)*")


def _nums(texto: str) -> list[float]:
    out = []
    for m in NUM.finditer(texto):
        t = m.group(0)
        t = re.sub(r"[.,]", "", t) if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", t) else t.replace(",", ".")
        try:
            out.append(float(t))
        except ValueError:
            pass
    return out


def _cerca(a, perm):
    return any(abs(a - b) <= max(0.011, 0.005 * abs(b)) for b in perm)


def docx_(ruta, permitidos: set[float], esperado: dict) -> list[str]:
    f = []
    d = docx.Document(str(ruta))
    ps = d.paragraphs
    idx = {}
    for i, p in enumerate(ps):
        n = norm(p.text).strip().upper()
        for s in SECCIONES:
            if n == s:
                idx[s] = i
    for s in SECCIONES:
        if s not in idx:
            f.append(f"Falta la sección {s}")
    orden = sorted(idx.items(), key=lambda x: x[1])
    for k, (s, i) in enumerate(orden):
        fin = orden[k + 1][1] if k + 1 < len(orden) else len(ps)
        cuerpo = [p.text for p in ps[i + 1:fin] if p.text.strip()]
        hay_tabla = s.startswith("DESARROLLO")  # el desarrollo lleva tablas/imágenes
        if not cuerpo and not hay_tabla:
            f.append(f"Sección {s} vacía")
    t0, t1 = d.tables[0], d.tables[-1]  # datos generales y validación (última)
    campos = {"fecha": t0.cell(1, 1).text, "número": t0.cell(1, 3).text, "dirigido a": t0.cell(2, 1).text,
              "cargo": t0.cell(2, 2).text, "asunto": t0.cell(5, 1).text, "elaborado por": t1.cell(2, 1).text}
    for k, v in campos.items():
        if not v.strip():
            f.append(f"Campo vacío: {k}")
    if esperado.get("numero") and esperado["numero"] not in campos["número"]:
        f.append("El número de informe no coincide")
    todo = "\n".join(p.text for p in ps) + "\n".join(c.text for t in d.tables for r in t.rows for c in r.cells)
    for ph in PLACEHOLDERS:
        if ph.lower() in todo.lower():
            f.append(f"Marcador sin reemplazar: {ph}")
    if "fuentes de información" not in todo.lower():
        f.append("Falta la sección de fuentes")
    # Equilibrio formal entre texto y gráficos: leyendas numeradas, texto suficiente por figura, sin más figuras que tablas
    figuras = len(d.inline_shapes)
    tablas_datos = len(d.tables) - 2
    if "Tabla 1." not in todo:
        f.append("Faltan las leyendas numeradas de tablas y figuras")
    if figuras > tablas_datos:
        f.append("Hay más figuras que tablas de datos")
    if "DESARROLLO O ANALISIS" in idx and "CONCLUSIONES" in idx:
        palabras = sum(len(p.text.split()) for p in ps[idx["DESARROLLO O ANALISIS"] + 1:idx["CONCLUSIONES"]])
        minimo = esperado.get("min_palabras_figura", 70)  # 40 en el perfil «más visual»
        if figuras and palabras < minimo * figuras:
            f.append(f"Desarrollo con poco texto para {figuras} figuras ({palabras} palabras; mínimo {minimo * figuras})")
    for t in d.tables[1:-1]:  # tablas de datos añadidas
        for r in t.rows[1:]:
            for c in r.cells:
                for n in _nums(c.text):
                    if not _cerca(n, permitidos):
                        f.append(f"Cifra {n:g} de una tabla no coincide con ningún resultado"); break
    return f[:10]


def xlsx_(ruta, permitidos: set[float], esperado: dict) -> list[str]:
    f = []
    wb = openpyxl.load_workbook(str(ruta))
    for h in ("Resumen", "Datos", "Fuentes y notas"):
        if h not in wb.sheetnames:
            f.append(f"Falta la hoja {h}")
    if f:
        return f
    if not wb["Resumen"]["A4"].value:
        f.append("Resumen sin título")
    if wb["Fuentes y notas"].max_row < 4:
        f.append("Falta la sección de fuentes")
    for row in wb["Datos"].iter_rows(values_only=True):
        for v in row:
            if isinstance(v, (int, float)) and not _cerca(float(v), permitidos):
                f.append(f"Cifra {v} en Datos no coincide con ningún resultado")
            if isinstance(v, str) and any(p.lower() in v.lower() for p in ("{{", "}}")):
                f.append("Marcador sin reemplazar en Datos")
    return f[:10]


def pptx_(ruta, permitidos: set[float], esperado: dict) -> list[str]:
    f = []
    prs = Presentation(str(ruta))
    if esperado.get("n") and len(prs.slides) != esperado["n"]:
        f.append(f"Se esperaban {esperado['n']} diapositivas y hay {len(prs.slides)}")
    for i, sl in enumerate(prs.slides, 1):
        textos = [sh.text_frame.text for sh in sl.shapes if sh.has_text_frame]
        if not any(t.strip() for t in textos):
            f.append(f"Diapositiva {i} sin texto")
        if any(p in " ".join(textos) for p in ("{{", "}}")):
            f.append(f"Marcador sin reemplazar en la diapositiva {i}")
        for sh in sl.shapes:
            if sh.has_chart:
                for pl in sh.chart.plots:
                    for s in pl.series:
                        for v in s.values:
                            if v and not _cerca(float(v), permitidos):
                                f.append(f"Gráfico de la diapositiva {i}: valor {v} no coincide con el resultado")
    ultimo = " ".join(sh.text_frame.text for sh in prs.slides[len(prs.slides) - 1].shapes if sh.has_text_frame)
    if "fuentes" not in ultimo.lower():
        f.append("Falta la diapositiva de fuentes")
    return f[:10]
