"""Enrutador de intención en código (sin LLM) y selección dinámica de herramientas (máx. 3)."""
from __future__ import annotations

import re

from ..data.ingest import sin_tildes

SALUDO = re.compile(r"^\s*(hola|buenas|buenos dias|buenas tardes|buenas noches|gracias|ok|vale|chao|adios)\W*$")
DOC = re.compile(r"\b(informe|reporte|word|docx)\b")
PRES = re.compile(r"\b(presentacion|diapositiva|powerpoint|pptx|slides)\b")
XLS = re.compile(r"\b(excel|xlsx|hoja de calculo)\b")
COMPARA = re.compile(r"\b(compar\w+|versus|vs|entre .* y|variacion|cambio|evolucion|aumento|disminuyo|crecimiento)\b")
NOMINAL = re.compile(r"\b(cedula|identificacion|correo|horas de (el |la )?(docente|profesor|ing|dr|dra|msc|lic)|docente [a-z]+ [a-z]+|profesor[a]? [a-z]+ [a-z]+)\b")
DATOS = re.compile(r"\b(docente|docentes|profesor|profesores|carrera|carreras|sede|sedes|hora|horas|periodo|"
                   r"titular|titulares|dedicacion|tiempo completo|parcial|calificacion|promedio|investigacion|"
                   r"vinculacion|tutoria|cuant\w+|porcentaje|total|categoria|planta)\b")
DOCS = re.compile(r"\b(documento|documentos|pdf|reglamento|reglamentos|norma|normativa|resolucion|acta|politica|manual|segun el|segun la|pagina|paginas|articulo|procedimiento|instructivo|lineamiento|lineamientos|estatuto|plan estrategico|modelo educativo)\b")
PERIODO = re.compile(r"\b([ab]\d{2})\b", re.I)


def norm(s: str) -> str:
    return sin_tildes(s).lower()


def clasificar(msg: str) -> str:
    n = norm(msg)
    if SALUDO.match(n):
        return "charla"
    if PRES.search(n) or DOC.search(n) or XLS.search(n):
        return "entregable"
    if DOCS.search(n):
        return "documentos"
    if DATOS.search(n) or PERIODO.search(n):
        return "datos"
    return "fuera_de_alcance"


def herramientas_para(msg: str) -> list[str]:
    """Máximo 3, la más probable primero."""
    n = norm(msg)
    if NOMINAL.search(n):
        return ["get_person", "query_metric", "resolve_entity"]
    if COMPARA.search(n) or len(set(m.lower() for m in PERIODO.findall(n))) >= 2:
        return ["compare_periods", "query_metric", "resolve_entity"]
    return ["query_metric", "compare_periods", "resolve_entity"]


RESP_FIJAS = {
    "charla": "Hola. Soy el asistente de gestión de la Universidad Indoamérica. Puedo consultar la planta docente "
              "(docentes por sede, carrera, dedicación, categoría, horas y calificaciones) en los periodos cargados.",
    "fuera_de_alcance": "Solo puedo responder con la información institucional cargada (por ahora, planta docente de los "
                        "periodos A26 y B25). Puede preguntarme, por ejemplo: «¿Cuántos docentes hay en A26 por sede?».",
    "documento": "La generación de informes en Word aún no está disponible en esta versión (llega en la Fase 5).",
    "reporte": "La generación de informes aún no está disponible en esta versión (llega en la Fase 5). "
               "Puedo mostrarle las cifras de docentes en texto mientras tanto.",
    "presentacion": "La generación de presentaciones aún no está disponible en esta versión (llega en la Fase 5).",
    "excel": "La exportación a Excel aún no está disponible en esta versión (llega en la Fase 5).",
}
