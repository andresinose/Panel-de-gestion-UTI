"""Perfil del documento: respuestas de la entrevista previa (opciones cerradas, validadas en código).
El perfil decide qué contenido entra, cuánto pesan las figuras frente al texto y en qué registro se redacta."""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

from ..agent.router import norm

PROPOSITOS = {"rendicion": "Rendición de cuentas", "acreditacion": "Acreditación o evaluación", "comite": "Comité o consejo",
              "seguimiento": "Seguimiento interno", "otro": "Otro"}
AUDIENCIAS = {"directivos": "Rectorado o directivos", "decanos": "Decanos y coordinadores", "tecnico": "Equipo técnico",
              "externos": "Evaluadores externos"}
ESTILOS = {"ejecutivo": "Ejecutivo", "tecnico": "Técnico", "academico": "Académico"}
BALANCES = {"visual": "Más visual", "equilibrado": "Equilibrado", "narrativo": "Más narrativo"}
EXTENSIONES = {"breve": "Breve", "estandar": "Estándar", "detallado": "Detallado"}
CONTENIDOS = {"dedicacion": "Dedicación", "categoria": "Categoría", "sede": "Sede", "horas": "Horas por actividad",
              "calif": "Calificaciones", "carreras_inv": "Carreras con más investigación"}
DIAPOSITIVAS = {"breve": 5, "estandar": 8, "detallado": 12}
OPCIONES = {"proposito": PROPOSITOS, "audiencia": AUDIENCIAS, "estilo": ESTILOS, "balance": BALANCES,
            "extension": EXTENSIONES, "contenido": CONTENIDOS}


@dataclass(frozen=True)
class Perfil:
    proposito: str = "seguimiento"
    audiencia: str = "directivos"
    estilo: str = "ejecutivo"
    balance: str = "equilibrado"
    extension: str = "estandar"
    contenido: tuple = field(default_factory=lambda: tuple(k for k in CONTENIDOS if k != "carreras_inv"))
    proposito_libre: str = ""

    def to_dict(self) -> dict:
        d = asdict(self); d["contenido"] = list(self.contenido)
        return d

    def resumen(self) -> str:
        p = self.proposito_libre if self.proposito == "otro" and self.proposito_libre else PROPOSITOS[self.proposito]
        return " · ".join([p, AUDIENCIAS[self.audiencia], ESTILOS[self.estilo], BALANCES[self.balance], EXTENSIONES[self.extension]])

    def diapositivas(self) -> int:
        return DIAPOSITIVAS[self.extension]


def recomendado(tipo: str) -> Perfil:
    return Perfil()


def validar(datos: dict) -> tuple[Perfil | None, str]:
    """(perfil, error). Solo se aceptan opciones del catálogo; el propósito libre es dato (una línea, acotado)."""
    d = {**recomendado("docx").to_dict(), **(datos or {})}
    for campo in ("proposito", "audiencia", "estilo", "balance", "extension"):
        if d[campo] not in OPCIONES[campo]:
            return None, f"Opción no válida en {campo}: «{d[campo]}»."
    contenido = list(dict.fromkeys(d.get("contenido") or []))
    if not contenido:
        return None, "Elija al menos un contenido para el documento."
    malos = [c for c in contenido if c not in CONTENIDOS]
    if malos:
        return None, f"Opción no válida en contenido: {', '.join(malos)}."
    libre = re.sub(r"\s+", " ", str(d.get("proposito_libre") or "")).strip()[:160]
    return Perfil(d["proposito"], d["audiencia"], d["estilo"], d["balance"], d["extension"],
                  tuple(c for c in CONTENIDOS if c in contenido), libre), ""


REGLAS = [  # (patrón en el pedido, campo, valor): inferencias simples y explicables
    (r"\b(consejo|comite|comision)\b", "proposito", "comite"),
    (r"\bacreditacion|evaluacion externa|caces\b", "proposito", "acreditacion"),
    (r"\brendicion de cuentas\b", "proposito", "rendicion"),
    (r"\bacreditacion|academic\w*\b", "estilo", "academico"),
    (r"\btecnic\w*|metrica\w*|metodolog\w*\b", "estilo", "tecnico"),
    (r"\bejecutiv\w*|rector\w*\b", "estilo", "ejecutivo"),
    (r"\b(grafic\w*|visual)\b", "balance", "visual"),
    (r"\b(breve|corto|resumen)\b", "extension", "breve"),
    (r"\b(detallad\w*|complet\w*|exhaustiv\w*)\b", "extension", "detallado"),
]


def sugerir(mensaje: str, tipo: str, previas: dict | None = None) -> Perfil:
    """Perfil propuesto: preferencias previas del usuario (si las hay), ajustadas por lo que dice el pedido."""
    base = validar(previas)[0] if previas else None
    d = (base or recomendado(tipo)).to_dict()
    n = norm(mensaje)
    for patron, campo, valor in REGLAS:
        if re.search(patron, n):
            d[campo] = valor
    m = re.search(r"(\d{1,2})\s*(diapositivas|slides|laminas)", n)
    if m:
        k = int(m.group(1))
        d["extension"] = "breve" if k <= 6 else "detallado" if k >= 10 else "estandar"
    return validar(d)[0]
