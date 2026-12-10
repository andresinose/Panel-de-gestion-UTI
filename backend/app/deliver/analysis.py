"""Redacción formal de los entregables a partir de los datos (determinista, sin LLM).
Todas las cifras salen de los bloques verificados; las derivadas (variaciones, porcentajes) las calcula este código."""
from __future__ import annotations

from .datasets import Bloque, frase_destacada

TITULOS = {
    "total": "Evolución del número de docentes",
    "dedicacion": "Distribución del personal docente por dedicación",
    "categoria": "Distribución del personal docente por categoría",
    "sede": "Distribución del personal docente por sede",
    "horas": "Distribución de las horas por actividad",
    "calif": "Calificación promedio por ámbito de evaluación",
    "carreras_inv": "Carreras con mayor carga horaria de investigación",
}
DIMENSION = {"dedicacion": "dedicación", "categoria": "categoría", "sede": "sede"}


def n(x, d: int = 0) -> str:
    """Número en formato español: 1.596 · 85,25."""
    if x is None:
        return "—"
    s = f"{x:,.{d}f}"
    s = s.replace(",", "X").replace(".", ",").replace("X", ".")
    return s.rstrip("0").rstrip(",") if d and "," in s else s


def pct(a, b):
    return None if not b else a / b * 100


def signo(x, d: int = 0) -> str:
    return ("+" if x > 0 else "") + n(x, d)


def _lista(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " y " + items[-1]


def _cambio(v1, v2, unidad: str, d: int = 0) -> str:
    dif = v2 - v1
    if abs(dif) < 10 ** -(d + 1):
        return "sin variación"
    p = pct(dif, v1)
    return f"{'un incremento' if dif > 0 else 'una disminución'} de {n(abs(dif), d)} {unidad}" + (f" ({signo(p, 1)} %)" if p is not None else "")


def analisis(b: Bloque, periodos: list[str], alcance: str, tabla_n: int, figura_n: int | None) -> dict:
    """{'intro': str, 'parrafos': [str], 'bullets': [str]} — redacción formal y concisa del bloque."""
    p1, p2 = (periodos[0], periodos[-1]) if len(periodos) > 1 else (None, periodos[0])
    ref_t = f"La Tabla {tabla_n}"
    ref_f = f" y la Figura {figura_n}" if figura_n else ""
    cols = b.columnas
    filas = b.filas
    out = {"intro": "", "parrafos": [], "bullets": []}

    if b.key == "total":
        vals = {f[0]: f[1] for f in filas}
        out["intro"] = f"{ref_t} muestra el número de docentes registrados en {alcance} en cada periodo académico analizado."
        if p1 and p1 in vals and p2 in vals:
            out["parrafos"].append(f"En el periodo {p1} se registraron {n(vals[p1])} docentes, mientras que en {p2} la cifra fue de {n(vals[p2])}, lo que representa {_cambio(vals[p1], vals[p2], 'docentes', 0)}.")
        else:
            out["parrafos"].append(f"En el periodo {p2} se registraron {n(vals[p2])} docentes.")
        out["bullets"] = [out["parrafos"][0]]
        return out

    if b.key in DIMENSION:
        dim = DIMENSION[b.key]
        ult = [(f[0], f[-1] or 0) for f in filas]
        tot = sum(v for _, v in ult) or 1
        orden = sorted(ult, key=lambda x: -x[1])
        out["intro"] = f"{ref_t}{ref_f} presenta la distribución del personal docente de {alcance} según {dim}" + (f", en los periodos {p1} y {p2}." if p1 else f", en el periodo {p2}.")
        top = [f"«{c.title() if c.isupper() else c}» ({n(v)} docentes; {n(pct(v, tot), 1)} %)" for c, v in orden[:3] if v]
        if top:
            out["parrafos"].append(f"En {p2}, la {dim} con mayor número de docentes es {top[0]}" + (f", seguida de {_lista(top[1:])}" if len(top) > 1 else "") + ".")
        if p1:
            dif = [(f[0], (f[-1] or 0) - (f[1] or 0)) for f in filas if f[1] is not None and f[-1] is not None]
            suben = max(dif, key=lambda x: x[1], default=None); bajan = min(dif, key=lambda x: x[1], default=None)
            frases = []
            if suben and suben[1] > 0:
                frases.append(f"el mayor incremento corresponde a «{suben[0].title() if suben[0].isupper() else suben[0]}» ({signo(suben[1])} docentes)")
            if bajan and bajan[1] < 0:
                frases.append(f"la mayor disminución, a «{bajan[0].title() if bajan[0].isupper() else bajan[0]}» ({signo(bajan[1])} docentes)")
            if frases:
                out["parrafos"].append(f"Respecto de {p1}, " + " y ".join(frases) + ".")
        out["bullets"] = out["parrafos"][:3]
        return out

    if b.key == "horas":
        idx = {f[0]: f for f in filas}
        total = idx.get("Total de horas")
        out["intro"] = f"{ref_t}{ref_f} detalla la suma de horas semanales asignadas al personal docente de {alcance}, según el tipo de actividad."
        if total:
            t2 = total[-1] or 0
            if p1 and total[1] is not None:
                out["parrafos"].append(f"El total de horas asignadas pasó de {n(total[1])} en {p1} a {n(t2)} en {p2}, lo que significa {_cambio(total[1], t2, 'horas', 0)}.")
            else:
                out["parrafos"].append(f"En {p2} se asignaron {n(t2)} horas en total.")
            act = sorted([(k, v[-1] or 0) for k, v in idx.items() if k != "Total de horas"], key=lambda x: -x[1])
            if act and t2:
                top = [f"{k.lower()} ({n(v)} horas; {n(pct(v, t2), 1)} %)" for k, v in act[:3] if v]
                if top:
                    out["parrafos"].append(f"En {p2}, las actividades con mayor asignación son {_lista(top)}.")
                sin = [k.lower() for k, v in act if not v]
                if sin:
                    out["parrafos"].append(f"No se registran horas de {_lista(sin)} en dicho periodo.")
        out["bullets"] = out["parrafos"][:3]
        return out

    if b.key == "calif":
        out["intro"] = f"{ref_t}{ref_f} resume el promedio de las calificaciones de la evaluación del desempeño docente en {alcance}."
        for f in filas:
            if f[-1] is None:
                continue
            if p1 and f[1] is not None:
                dif = f[-1] - f[1]
                tend = "se mantuvo estable" if abs(dif) < 0.05 else ("aumentó" if dif > 0 else "disminuyó")
                out["parrafos"].append(f"El promedio en {f[0].lower()} {tend}: de {n(f[1], 2)} en {p1} a {n(f[-1], 2)} en {p2}" + ("" if tend == "se mantuvo estable" else f" ({signo(dif, 2)} puntos)") + ".")
            else:
                out["parrafos"].append(f"El promedio en {f[0].lower()} en {p2} fue de {n(f[-1], 2)} puntos.")
        out["parrafos"].append("Los valores iguales a cero se interpretan como «sin evaluar» y se excluyen del cálculo de los promedios.")
        out["bullets"] = out["parrafos"][:3]
        return out

    if b.key == "carreras_inv":
        out["intro"] = f"{ref_t}{ref_f} presenta las carreras con mayor número de horas de investigación asignadas en el periodo {p2}."
        top = [f"{f[0].title()} ({n(f[-1])} horas)" for f in filas[:3] if f[-1]]
        if top:
            out["parrafos"].append(f"Las carreras con mayor carga horaria de investigación son {_lista(top)}.")
        out["bullets"] = out["parrafos"][:3]
        return out

    out["intro"] = f"{ref_t}{ref_f} presenta {b.titulo.lower()}."
    fd = frase_destacada(b)
    if fd:
        out["parrafos"].append(fd)
    out["bullets"] = out["parrafos"][:3]
    return out


DEFINICIONES = {
    "total": "cada docente se cuenta una sola vez por periodo, según su identificación.",
    "dedicacion": "número de docentes distintos por dedicación; un docente con más de una asignación puede figurar en más de un grupo.",
    "categoria": "número de docentes distintos por categoría del escalafón; los registros sin categoría figuran como «SIN DATO».",
    "sede": "número de docentes distintos por sede; un docente asignado a dos sedes se cuenta en ambas.",
    "horas": "suma de las horas semanales asignadas en la matriz consolidada, por tipo de actividad.",
    "calif": "promedio aritmético de las calificaciones de la evaluación del desempeño; los valores iguales a cero (sin evaluar) se excluyen.",
    "carreras_inv": "suma de las horas semanales de investigación asignadas por carrera.",
}


def aplicar_estilo(a: dict, b: Bloque, estilo: str | None, balance: str | None = None) -> dict:
    """Ajusta la redacción del bloque al perfil: ejecutivo (directo), técnico (con nota metodológica), académico (contextual)."""
    a = {**a, "parrafos": list(a["parrafos"])}
    if balance == "visual" or (estilo == "ejecutivo" and balance != "narrativo"):
        a["parrafos"] = a["parrafos"][:1]  # más peso a la figura o lectura directa: solo el hallazgo principal
    if estilo == "tecnico":  # después del recorte, para que la nota no se pierda
        a["parrafos"].append(f"Nota metodológica: {DEFINICIONES.get(b.key, 'cifras calculadas por el sistema a partir de la matriz consolidada.')}")
    elif estilo == "academico" and a["intro"]:
        a["intro"] = "En el marco del análisis institucional, " + a["intro"][0].lower() + a["intro"][1:]
    a["bullets"] = a["parrafos"][:2 if estilo == "ejecutivo" else 3]
    return a


def resumen_ejecutivo(bloques: list[Bloque], periodos: list[str], alcance: str) -> list[str]:
    """Hallazgos clave (primer hallazgo de cada bloque) para abrir el desarrollo en el estilo ejecutivo."""
    return [a["parrafos"][0] for a in (analisis(b, periodos, alcance, 0, None) for b in bloques) if a["parrafos"]][:4]


def sintesis(bloques: list[Bloque], periodos: list[str], alcance: str) -> str:
    """Párrafo de síntesis al inicio del desarrollo."""
    a = {b.key: b for b in bloques}
    partes = [f"El presente informe analiza la planta docente de {alcance} en los periodos {', '.join(periodos)}, a partir de la información institucional validada."]
    t = a.get("total")
    if t and len(t.filas) > 1:
        v1, v2 = t.filas[0][1], t.filas[-1][1]
        partes.append(f"El número de docentes registra {_cambio(v1, v2, 'docentes', 0)} entre {t.filas[0][0]} y {t.filas[-1][0]}.")
    d = a.get("dedicacion")
    if d and d.filas:
        top = max(d.filas, key=lambda f: f[-1] or 0)
        partes.append(f"En {periodos[-1]} predomina la dedicación «{top[0].title() if top[0].isupper() else top[0]}».")
    partes.append("En los apartados siguientes se detallan la composición del personal docente, la distribución de sus horas y las calificaciones de la evaluación del desempeño; cada apartado incluye su tabla y, cuando corresponde, su figura.")
    return " ".join(partes)
