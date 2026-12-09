"""Memoria de sesión en dos capas (SPEC §6.2.4): estado estructurado + resumen rodante."""
from __future__ import annotations

from dataclasses import dataclass, field

from .tokens import contar

PRIORIDAD_ESTADO = ("periodo", "sede", "carrera", "dedicacion", "categoria")


@dataclass
class SessionMemory:
    estado: dict = field(default_factory=dict)  # filtros vigentes y último result_id
    resumen: str = ""
    historial: list[dict] = field(default_factory=list)  # [{role, content}] solo texto, sin <think>
    resumenes_disparados: int = 0
    pendiente: dict | None = None  # esquema de presentación esperando ajuste/aprobación

    def actualizar_estado(self, args: dict, result_id: str | None):
        for k, v in (args.get("filters") or {}).items():
            self.estado[k] = v[0] if isinstance(v, list) and len(v) == 1 else v
        if args.get("periods"):
            self.estado["periodo"] = args["periods"][-1]
        if result_id:
            self.estado["ultimo_result_id"] = result_id

    def texto(self) -> str:
        partes = []
        if self.estado:
            partes.append("ESTADO: " + "; ".join(f"{k}={v}" for k, v in sorted(self.estado.items())))
        if self.resumen:
            partes.append("RESUMEN PREVIO: " + self.resumen)
        return "\n".join(partes)

    def agregar_turno(self, usuario: str, asistente: str):
        self.historial += [{"role": "user", "content": usuario}, {"role": "assistant", "content": asistente}]

    def excede(self, cuota: int = 1200) -> bool:
        return sum(contar(m["content"]) for m in self.historial) > cuota

    def comprimir(self, resumir_fn, conservar: int = 4):
        """Resume los turnos antiguos (deja los últimos `conservar` mensajes)."""
        if len(self.historial) <= conservar:
            return
        viejo, self.historial = self.historial[:-conservar], self.historial[-conservar:]
        texto = (self.resumen + "\n" if self.resumen else "") + "\n".join(f"{m['role']}: {m['content']}" for m in viejo)
        self.resumen = resumir_fn(texto)
        self.resumenes_disparados += 1
