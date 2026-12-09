"""Excel: diseño propio sobrio (paleta institucional). Hojas: Resumen, Datos, Fuentes/Notas."""
from __future__ import annotations

from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.drawing.image import Image as XImage
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from ..config import ROOT

PURPLE, ORANGE, SOFT = "3A1467", "F47220", "EDE6F5"
LOGO = ROOT / "config" / "assets" / "logo_web.png"
thin = Side(style="thin", color="D9D3E3")


def _hdr(ws, row, cols, start=1):
    for j, c in enumerate(cols, start):
        x = ws.cell(row=row, column=j, value=str(c).replace("_", " "))
        x.font = Font(bold=True, color="FFFFFF"); x.fill = PatternFill("solid", fgColor=PURPLE)
        x.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True); x.border = Border(bottom=Side(style="medium", color=ORANGE))


def _tabla(ws, row, columnas, filas, start=1):
    _hdr(ws, row, columnas, start)
    for i, f in enumerate(filas, 1):
        for j, v in enumerate(f, start):
            c = ws.cell(row=row + i, column=j, value=v)
            c.border = Border(bottom=thin)
            if isinstance(v, (int, float)):
                c.number_format = "#,##0.##"; c.alignment = Alignment(horizontal="right")
            if i % 2 == 0:
                c.fill = PatternFill("solid", fgColor="F8F5FC")
    return row + len(filas)


def construir(ruta, *, titulo, subtitulo, usuario, bloques, fuentes, notas, version, fecha):
    wb = Workbook()
    rs = wb.active; rs.title = "Resumen"
    rs.sheet_view.showGridLines = False
    if LOGO.exists():
        img = XImage(str(LOGO)); img.width, img.height = 200, 50; rs.add_image(img, "A1")
    rs["A4"] = titulo; rs["A4"].font = Font(size=16, bold=True, color=PURPLE)
    rs["A5"] = subtitulo; rs["A5"].font = Font(size=10, color="6B6577")
    rs["A6"] = f"Elaborado para: {usuario.get('nombre', '')} · {usuario.get('cargo', '')} · {fecha}"; rs["A6"].font = Font(size=10, color="6B6577")
    r = 8
    for b in bloques:
        rs.cell(row=r, column=1, value=b.titulo).font = Font(bold=True, size=12, color=ORANGE)
        fin = _tabla(rs, r + 1, b.columnas, b.filas)
        if len(b.columnas) > 1 and len(b.filas) >= 1:
            ch = LineChart() if b.kind == "line" else BarChart()
            if b.kind != "line":
                ch.type = "bar"
            ch.title = b.titulo; ch.height, ch.width = 6.5, 14
            data = Reference(rs, min_col=2, max_col=len(b.columnas), min_row=r + 1, max_row=fin)
            ch.add_data(data, titles_from_data=True); ch.set_categories(Reference(rs, min_col=1, min_row=r + 2, max_row=fin))
            colores = [PURPLE, ORANGE, "7B4BB3", "F9A66C", "5A5A6E", "B79BD9"]
            for k, s in enumerate(ch.series):
                s.graphicalProperties.solidFill = colores[k % 6]; s.graphicalProperties.line.solidFill = colores[k % 6]
            rs.add_chart(ch, f"{get_column_letter(len(b.columnas) + 2)}{r}")
        r = max(fin + 2, r + 15)
    rs.column_dimensions["A"].width = 38
    for col in "BCDEFG":
        rs.column_dimensions[col].width = 14

    ds = wb.create_sheet("Datos")
    r = 1
    for b in bloques:
        ds.cell(row=r, column=1, value=b.titulo).font = Font(bold=True, color=PURPLE)
        ds.cell(row=r, column=len(b.columnas) + 1, value=f"Unidad: {b.unidad} · result_id: {', '.join(b.result_ids)}").font = Font(italic=True, color="6B6577", size=9)
        r = _tabla(ds, r + 1, b.columnas, b.filas) + 3
    ds.column_dimensions["A"].width = 42
    ds.freeze_panes = "A2"

    fs = wb.create_sheet("Fuentes y notas")
    fs["A1"] = "Fuentes"; fs["A1"].font = Font(bold=True, size=13, color=PURPLE)
    r = _tabla(fs, 2, ["Archivo", "Hoja", "Periodo", "Filas", "Hash (SHA-256)"], fuentes) + 2
    fs.cell(row=r, column=1, value=f"Versión de datos: {version}").font = Font(bold=True)
    fs.cell(row=r + 1, column=1, value=f"Generado: {fecha}")
    fs.cell(row=r + 3, column=1, value="Notas de calidad y alcance").font = Font(bold=True, size=13, color=PURPLE)
    for i, n in enumerate(notas, r + 4):
        fs.cell(row=i, column=1, value=n).alignment = Alignment(wrap_text=True)
    fs.column_dimensions["A"].width = 70; fs.column_dimensions["E"].width = 60
    wb.save(str(ruta))
