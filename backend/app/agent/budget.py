"""ContextBudgeter (SPEC §6.1): cuotas por bloque, recorte progresivo, pre-chequeo de ventana."""
from __future__ import annotations

from dataclasses import dataclass, field

from ..config import settings
from .tokens import contar, contar_mensajes

CUOTAS = {"system": 600, "herramientas": 800, "catalogo": 500, "memoria": 400,
          "historial": 1200, "resultados": 1500, "respuesta": 1500}


class ContextoExcedido(Exception):
    pass


@dataclass
class Presupuesto:
    bloques: dict[str, int] = field(default_factory=dict)
    total_entrada: int = 0
    max_salida: int = 0
    recortes: list[str] = field(default_factory=list)

    @property
    def pct_ventana(self) -> float:
        return round((self.total_entrada + self.max_salida) / settings.max_context * 100, 1)


def truncar_a_cuota(text: str, cuota: int) -> str:
    """Trunca por líneas (conserva el inicio) hasta caber en la cuota."""
    if contar(text) <= cuota:
        return text
    out = []
    for ln in text.splitlines():
        if contar("\n".join(out + [ln])) > cuota:
            break
        out.append(ln)
    return "\n".join(out) + "\n[…recortado]"


class ContextBudgeter:
    def __init__(self, max_context: int | None = None):
        self.max_context = max_context or settings.max_context

    def armar(self, *, system: str, herramientas: str, catalogo: str, memoria: str,
              historial: list[dict], usuario: str, max_salida: int, resultados: str = "") -> tuple[list[dict], Presupuesto]:
        """Orden estable (prefix cache): system+catálogo → herramientas → memoria → historial → mensaje."""
        pr = Presupuesto(max_salida=min(max_salida, CUOTAS["respuesta"]))
        system = truncar_a_cuota(system, CUOTAS["system"])
        catalogo = truncar_a_cuota(catalogo, CUOTAS["catalogo"])
        herramientas = truncar_a_cuota(herramientas, CUOTAS["herramientas"])
        memoria = truncar_a_cuota(memoria, CUOTAS["memoria"])
        resultados = truncar_a_cuota(resultados, CUOTAS["resultados"]) if resultados else ""
        hist = list(historial)
        while hist and sum(contar(m["content"]) for m in hist) > CUOTAS["historial"]:
            hist = hist[2:] if len(hist) > 2 else []
            pr.recortes.append("historial")
        usuario = truncar_a_cuota(usuario, 600)

        def build(h):
            msgs = [{"role": "system", "content": system + "\n" + catalogo},
                    {"role": "system", "content": herramientas}]
            if memoria:
                msgs.append({"role": "system", "content": memoria})
            cuerpo = usuario + ("\n\n" + resultados if resultados else "")
            return msgs + h + [{"role": "user", "content": cuerpo}]

        msgs = build(hist)
        total = contar_mensajes(msgs)
        # Guarda de desbordamiento: recorta historial hasta caber (entrada + salida ≤ ventana)
        while total + pr.max_salida > self.max_context and hist:
            hist = hist[2:] if len(hist) > 2 else []
            pr.recortes.append("historial(ventana)")
            msgs = build(hist)
            total = contar_mensajes(msgs)
        if total + pr.max_salida > self.max_context:
            raise ContextoExcedido(f"entrada {total} + salida {pr.max_salida} > {self.max_context}")
        pr.total_entrada = total
        pr.bloques = {"system+catalogo": contar(system + catalogo), "herramientas": contar(herramientas),
                      "memoria": contar(memoria), "historial": sum(contar(m["content"]) for m in hist),
                      "resultados": contar(resultados), "usuario": contar(usuario)}
        return msgs, pr
