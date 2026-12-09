"""Extracción de texto por página (PDF) o por bloque de página aproximada (Word)."""
from __future__ import annotations

import re
from pathlib import Path

import docx
import pymupdf


def pdf(path: Path) -> list[dict]:
    """[{pagina, texto}] — una entrada por página con texto. Páginas sin texto (escaneadas) se omiten."""
    out = []
    with pymupdf.open(str(path)) as d:
        for i, p in enumerate(d, 1):
            t = p.get_text("text").strip()
            if t:
                out.append({"pagina": i, "texto": t, "aproximada": False})
    return out


def docx_(path: Path) -> list[dict]:
    """Word no guarda paginación fija: se cuenta por saltos de página explícitos/renderizados (aproximada=True).
    Párrafos y tablas se leen en el orden real del documento (los informes institucionales empiezan con una tabla de datos generales)."""
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    d = docx.Document(str(path))
    pag, buf, out = 1, [], []

    def volcar():
        if buf:
            out.append({"pagina": pag, "texto": "\n".join(buf).strip(), "aproximada": True})
            buf.clear()

    for ch in d.element.body.iterchildren():
        tag = ch.tag.rsplit("}", 1)[-1]
        if tag == "p":
            p = Paragraph(ch, d)
            xml = ch.xml
            t = p.text.strip()
            if "w:lastRenderedPageBreak" in xml or 'w:br w:type="page"' in xml:
                volcar(); pag += 1
            if t:
                marca = "## " if p.style is not None and p.style.name.lower().startswith(("heading", "título", "titulo")) else ""
                buf.append(marca + t)
        elif tag == "tbl":
            for r in Table(ch, d).rows:
                celdas = []
                for c in r.cells:
                    x = c.text.strip().replace("\n", " ")
                    if x and x not in celdas:  # celdas combinadas repiten su texto
                        celdas.append(x)
                if celdas:
                    buf.append(" | ".join(celdas))
    volcar()
    return [x for x in out if x["texto"]]


def extraer(path: Path) -> list[dict]:
    ext = path.suffix.lower()
    if ext == ".pdf":
        return pdf(path)
    if ext == ".docx":
        return docx_(path)
    raise ValueError(f"Formato no soportado: {ext}")


ENCABEZADO = re.compile(r"^(?:##\s+|(?:\d+(?:\.\d+)*[.)]\s+)|(?:CAP[IÍ]TULO|ART[IÍ]CULO|SECCI[OÓ]N|T[IÍ]TULO)\b)")


def es_encabezado(linea: str) -> bool:
    l = linea.strip()
    if not l or len(l) > 90:
        return False
    if ENCABEZADO.match(l):
        numerado = re.match(r"^\d+(?:\.\d+)*[.)]\s", l)
        if numerado and (len(l) > 70 or l.endswith((".", ",", ";")) or ";" in l or "—" in l or ":" in l):
            return False  # ítem de lista o frase numerada, no un título
        return True
    letras = [c for c in l if c.isalpha()]
    return len(letras) >= 4 and l.upper() == l and not l.endswith((".", ","))  # línea corta en MAYÚSCULAS
