"""PowerPoint: diseño propio (paleta institucional + logo), gráficos nativos editables."""
from __future__ import annotations

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
from pptx.enum.text import PP_ALIGN
from pptx.util import Emu, Inches, Pt

from ..config import ROOT

P, O, G = RGBColor(0x3A, 0x14, 0x67), RGBColor(0xF4, 0x72, 0x20), RGBColor(0x6B, 0x65, 0x77)
LOGO = ROOT / "config" / "assets" / "logo_web.png"
LOGO_NEG = ROOT / "config" / "assets" / "logo_negativo_web.png"  # para fondos morados
COL = [RGBColor(0x3A, 0x14, 0x67), RGBColor(0xF4, 0x72, 0x20), RGBColor(0x7B, 0x4B, 0xB3), RGBColor(0xF9, 0xA6, 0x6C)]


def _txt(sl, x, y, w, h, texto, size=18, bold=False, color=P, align=None):
    tb = sl.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h)); tf = tb.text_frame; tf.word_wrap = True
    for i, ln in enumerate(texto if isinstance(texto, list) else [texto]):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.text = ln; p.font.size = Pt(size); p.font.bold = bold; p.font.color.rgb = color; p.font.name = "Calibri"
        p.space_after = Pt(6)
        if align:
            p.alignment = align
    return tb


def _base(prs, titulo, n, total):
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    bar = sl.shapes.add_shape(1, 0, 0, prs.slide_width, Inches(0.12)); bar.fill.solid(); bar.fill.fore_color.rgb = P; bar.line.fill.background()
    acc = sl.shapes.add_shape(1, 0, Inches(0.12), Inches(2.2), Inches(0.05)); acc.fill.solid(); acc.fill.fore_color.rgb = O; acc.line.fill.background()
    _txt(sl, 0.5, 0.3, 10.5, 0.8, titulo, 26, True)
    if LOGO.exists():
        sl.shapes.add_picture(str(LOGO), Inches(11.1), Inches(0.28), width=Inches(1.9))
    _txt(sl, 0.5, 7.0, 9, 0.3, "Universidad Indoamérica · Panel Inteligente de Gestión Institucional (PIGI)", 10, False, G)
    _txt(sl, 11.8, 7.0, 1.2, 0.3, f"{n}/{total}", 10, False, G, PP_ALIGN.RIGHT)
    return sl


def _chart(sl, b, x=0.5, y=1.5, w=7.6, h=5.2):
    cd = CategoryChartData(); cd.categories = b.categorias
    for s in b.series:
        cd.add_series(s["name"], [v if v is not None else 0 for v in s["values"]])
    tipo = XL_CHART_TYPE.LINE_MARKERS if b.kind == "line" else XL_CHART_TYPE.BAR_CLUSTERED
    ch = sl.shapes.add_chart(tipo, Inches(x), Inches(y), Inches(w), Inches(h), cd).chart
    ch.has_legend = len(b.series) > 1
    if ch.has_legend:
        ch.legend.position = XL_LEGEND_POSITION.BOTTOM; ch.legend.include_in_layout = False
    for k, s in enumerate(ch.plots[0].series):
        if b.kind == "line":
            s.format.line.color.rgb = COL[k % 4]
        else:
            s.format.fill.solid(); s.format.fill.fore_color.rgb = COL[k % 4]
    ch.plots[0].has_data_labels = True
    ch.plots[0].data_labels.font.size = Pt(10)
    ch.font.size = Pt(11)
    if b.kind != "line":
        ch.category_axis.reverse_order = True
    return ch


def construir(ruta, *, titulo, subtitulo, usuario, fecha, diapositivas: list[dict], fuentes: list[str], version):
    """diapositivas: [{tipo:'bloque'|'texto', titulo, bloque?, mensaje?, lineas?}] (la portada y fuentes se añaden aquí)."""
    prs = Presentation(); prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    total = len(diapositivas) + 2
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    fondo = sl.shapes.add_shape(1, 0, 0, prs.slide_width, prs.slide_height); fondo.fill.solid(); fondo.fill.fore_color.rgb = P; fondo.line.fill.background()
    ac = sl.shapes.add_shape(1, Inches(0.7), Inches(4.25), Inches(2.5), Inches(0.08)); ac.fill.solid(); ac.fill.fore_color.rgb = O; ac.line.fill.background()
    if LOGO_NEG.exists():
        sl.shapes.add_picture(str(LOGO_NEG), Inches(0.7), Inches(0.6), width=Inches(3.6))
    _txt(sl, 0.7, 2.2, 11.5, 1.8, titulo, 38, True, RGBColor(255, 255, 255))
    _txt(sl, 0.7, 4.5, 11.5, 1.6, [subtitulo, f"Presentado a: {usuario.get('nombre', '')} · {usuario.get('cargo', '')}", fecha], 16, False, RGBColor(0xE9, 0xE0, 0xF5))
    for i, d in enumerate(diapositivas, 2):
        s = _base(prs, d["titulo"], i, total)
        if d["tipo"] == "bloque":
            _chart(s, d["bloque"])
            _txt(s, 8.4, 1.6, 4.6, 4.9, d.get("lineas") or [d.get("mensaje", "")], 13, False, RGBColor(0x1F, 0x1B, 0x2B))
            if d.get("notas"):
                s.notes_slide.notes_text_frame.text = d["notas"]
        else:
            _txt(s, 0.7, 1.5, 11.8, 5.2, d["lineas"], 18, False, RGBColor(0x1F, 0x1B, 0x2B))
        if d.get("nota"):
            _txt(s, 0.5, 6.7, 12, 0.3, d["nota"], 10, False, G)
    s = _base(prs, "Fuentes de información", total, total)
    _txt(s, 0.7, 1.5, 11.8, 5, fuentes + [f"Versión de datos: {version}"], 14, False, RGBColor(0x1F, 0x1B, 0x2B))
    prs.save(str(ruta))
