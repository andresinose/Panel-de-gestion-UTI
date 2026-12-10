"""Word: rellena la plantilla institucional FOR-INF-2.0-0011 preservando encabezado, pie y estilos."""
from __future__ import annotations

import io
from copy import deepcopy

import docx
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Emu, Pt, RGBColor

from ..agent.router import norm
from ..config import ROOT
from . import charts
from .analysis import TITULOS, analisis as _analisis, aplicar_estilo, n as _n, resumen_ejecutivo, sintesis as _sintesis

PLANTILLA = ROOT / "config" / "plantillas" / "ANEXO_0011_INFORMES_GENERALES.docx"
SECCIONES = ["ANTECEDENTES", "ALCANCE", "OBJETIVOS", "DESARROLLO O ANALISIS", "CONCLUSIONES", "RECOMENDACIONES"]
PURPLE = "3A1467"


def _set_cell(cell, texto: str):
    """Reemplaza el texto conservando el formato del primer run."""
    p = cell.paragraphs[0]
    for extra in cell.paragraphs[1:]:
        extra._p.getparent().remove(extra._p)
    if p.runs:
        p.runs[0].text = texto
        for r in p.runs[1:]:
            r.text = ""
    else:
        r = p.add_run(texto); r.font.name = "Calibri Light"; r.font.size = Pt(10)


def _font(run, size=11, bold=False, color=None):
    run.font.name = "Calibri Light"; run.font.size = Pt(size); run.bold = bold
    run._r.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "Calibri Light")
    if color:
        run.font.color.rgb = RGBColor.from_string(color)


class _Cursor:
    def __init__(self, doc, anchor):
        self.doc, self.cur, self.first = doc, anchor._p, anchor

    def _place(self, el):
        self.cur.addnext(el); self.cur = el

    def parrafo(self, texto, *, bold=False, size=11, indent=450215, align=WD_ALIGN_PARAGRAPH.JUSTIFY, color=None, bullet=False, keep=False):
        if self.first is not None:  # reutiliza el párrafo vacío de la plantilla
            p, self.first = self.first, None
        else:
            p = self.doc.add_paragraph(); self._place(p._p)
        p.style = self.doc.styles["Normal"]
        p.paragraph_format.left_indent = Emu(indent)
        p.paragraph_format.space_after = Pt(4)
        p.alignment = align
        p.paragraph_format.keep_with_next = keep
        _font(p.add_run(("• " if bullet else "") + texto), size, bold, color)
        return p

    def tabla(self, columnas, filas):
        t = self.doc.add_table(rows=1 + len(filas), cols=len(columnas))
        tbl = t._tbl
        pr = tbl.tblPr
        b = OxmlElement("w:tblBorders")
        for lado in ("top", "left", "bottom", "right", "insideH", "insideV"):
            e = OxmlElement(f"w:{lado}"); e.set(qn("w:val"), "single"); e.set(qn("w:sz"), "4"); e.set(qn("w:color"), "BFB8CC"); b.append(e)
        pr.append(b)
        w = OxmlElement("w:tblW"); w.set(qn("w:w"), "5000"); w.set(qn("w:type"), "pct")
        for old in pr.findall(qn("w:tblW")):
            pr.remove(old)
        pr.append(w)
        for j, c in enumerate(columnas):
            cell = t.cell(0, j); cell.text = ""
            sh = OxmlElement("w:shd"); sh.set(qn("w:val"), "clear"); sh.set(qn("w:fill"), PURPLE); cell._tc.get_or_add_tcPr().append(sh)
            _font(cell.paragraphs[0].add_run(str(c).replace("_", " ")), 9, True, "FFFFFF")
        for i, f in enumerate(filas, 1):
            for j, v in enumerate(f):
                cell = t.cell(i, j); cell.text = ""
                num = isinstance(v, (int, float)) and not isinstance(v, bool)
                par = cell.paragraphs[0]
                if num:
                    par.alignment = WD_ALIGN_PARAGRAPH.RIGHT
                _font(par.add_run("—" if v is None else (_n(v, 0 if float(v).is_integer() else 2) if num else str(v))), 9)
        for r_i, row in enumerate(t.rows):
            trPr = row._tr.get_or_add_trPr(); cs = OxmlElement("w:cantSplit"); trPr.append(cs)
            if True:  # la tabla se mantiene unida en una página y con su línea de fuente
                for cell in row.cells:
                    for par in cell.paragraphs:
                        par.paragraph_format.keep_with_next = True
        self._place(tbl)
        return t

    def leyenda(self, etiqueta: str, texto: str, *, keep=False, align=WD_ALIGN_PARAGRAPH.LEFT):
        """Leyenda numerada de tabla o figura («Tabla 1. …»)."""
        p = self.doc.add_paragraph(); self._place(p._p)
        p.paragraph_format.left_indent = Emu(450215); p.paragraph_format.space_after = Pt(3); p.paragraph_format.space_before = Pt(6)
        p.paragraph_format.keep_with_next = keep; p.alignment = align
        _font(p.add_run(etiqueta), 9.5, True, PURPLE); r = p.add_run(texto); _font(r, 9.5); r.italic = True
        return p

    def fuente(self, texto: str):
        p = self.doc.add_paragraph(); self._place(p._p)
        p.paragraph_format.left_indent = Emu(450215); p.paragraph_format.space_after = Pt(8)
        r = p.add_run(texto); _font(r, 8.5, False, "6B6577"); r.italic = True
        return p

    def imagen(self, png: bytes, ancho_cm=12.5):
        self.doc.add_picture(io.BytesIO(png), width=Cm(ancho_cm))
        p = self.doc.paragraphs[-1]; p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        self._place(p._p)


def _anchor(doc, titulo):
    ps = doc.paragraphs
    for i, p in enumerate(ps):
        if norm(p.text).strip().upper() == titulo.lower().upper() or norm(p.text).strip() == norm(titulo):
            return ps[i + 1]
    raise ValueError(f"La plantilla no contiene la sección {titulo}")


def construir(ruta, *, usuario: dict, numero: str, dirigido_a: dict | None = None, fecha: str, asunto: str, antecedentes: str, alcance: str,
              objetivos: list[str], bloques, periodos: list[str], alcance_txt: str, fuente_corta: str,
              conclusiones: list[str], recomendaciones: list[str], fuentes: list[str], plantilla=PLANTILLA, perfil=None):
    d = docx.Document(str(plantilla))
    t0, t1 = d.tables[0], d.tables[1]
    _set_cell(t0.cell(1, 1), fecha)
    _set_cell(t0.cell(1, 3), numero)
    destino = dirigido_a or usuario  # «Dirigido a» editable; «Elaborado por» es siempre el usuario de la sesión
    _set_cell(t0.cell(2, 1), destino["nombre"])
    _set_cell(t0.cell(2, 2), destino.get("cargo") or "No especificado")
    _set_cell(t0.cell(5, 1), asunto)
    _set_cell(t1.cell(2, 1), usuario["nombre"]); _set_cell(t1.cell(2, 2), usuario.get("cargo") or "No especificado")
    _set_cell(t1.cell(2, 4), fecha)

    c = _Cursor(d, _anchor(d, "ANTECEDENTES")); c.parrafo(antecedentes, align=WD_ALIGN_PARAGRAPH.LEFT)
    c = _Cursor(d, _anchor(d, "ALCANCE")); c.parrafo(alcance, align=WD_ALIGN_PARAGRAPH.LEFT)
    c = _Cursor(d, _anchor(d, "OBJETIVOS"))
    for o in objetivos:
        c.parrafo(o, bullet=True)
    c = _Cursor(d, _anchor(d, "DESARROLLO O ANALISIS"))
    estilo, balance = (perfil.estilo, perfil.balance) if perfil else (None, None)
    if estilo == "ejecutivo":  # hallazgos clave primero
        c.parrafo("Resumen ejecutivo", bold=True, color=PURPLE, keep=True)
        for x in resumen_ejecutivo(bloques, periodos, alcance_txt):
            c.parrafo(x, bullet=True)
    c.parrafo(_sintesis(bloques, periodos, alcance_txt))
    tabla_n = fig_n = 0
    for i, b in enumerate(bloques, 1):
        tabla_n += 1
        con_figura = b.key != "total" and (balance != "narrativo" or fig_n < 2)  # «más narrativo»: solo 2 figuras clave
        if con_figura:
            fig_n += 1
        a = _analisis(b, periodos, alcance_txt, tabla_n, fig_n if con_figura else None)
        if perfil:  # redacción según el estilo y el balance elegidos en la entrevista
            a = aplicar_estilo(a, b, estilo, balance)
        titulo = TITULOS.get(b.key, b.titulo)
        c.parrafo(f"{i}. {titulo}", bold=True, color=PURPLE, keep=True)
        c.parrafo(a["intro"], keep=True)
        c.leyenda(f"Tabla {tabla_n}.", f" {titulo}. Periodos {' y '.join(periodos)}.", keep=True)
        c.tabla(b.columnas, b.filas)
        c.fuente(fuente_corta)
        if con_figura:
            c.imagen(charts.png(b), ancho_cm=14 if balance == "visual" else 12.5); c.leyenda(f"Figura {fig_n}.", f" {titulo}.", align=WD_ALIGN_PARAGRAPH.CENTER)
        for par in a["parrafos"]:
            c.parrafo(par)
    c.parrafo("Fuentes de información", bold=True, color=PURPLE)
    for f in fuentes:
        c.parrafo(f, bullet=True, size=10)
    c = _Cursor(d, _anchor(d, "CONCLUSIONES"))
    for k, x in enumerate(conclusiones, 1):
        c.parrafo(f"{k}. {x}")
    c = _Cursor(d, _anchor(d, "RECOMENDACIONES"))
    for k, x in enumerate(recomendaciones, 1):
        c.parrafo(f"{k}. {x}")
    d.save(str(ruta))
