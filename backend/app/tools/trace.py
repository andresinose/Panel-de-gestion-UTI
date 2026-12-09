"""Traza de revisión (SPEC §6.5). La construye el servidor, no el LLM: coste en tokens ≈ 0."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import time
from datetime import datetime

PASOS = ["Entrada", "Verificación", "Consulta", "Hallazgos", "Salida"]
EJECUTADO, OMITIDO, DETENIDO = "ejecutado", "omitido", "detenido"
LISTA, DETENIDA, SIN_DATO = "Lista", "Detenida", "Sin dato"


@dataclass
class Hallazgo:
    motivo: str
    riesgo: str  # bajo | medio | alto
    evidencia: str = ""


@dataclass
class Paso:
    nombre: str
    estado: str = OMITIDO
    ts: str = ""
    evidencia: str = "lectura"  # lectura | evidencia | alerta
    fuente: str = ""
    riesgo: str = "bajo"
    nota: str = ""


@dataclass
class Traza:
    herramienta: str
    orden: list[str] | None = None  # pasos propios (p. ej. entregables); por defecto PASOS
    pasos: list[Paso] = field(default_factory=list)
    hallazgos: list[Hallazgo] = field(default_factory=list)
    estado: str = LISTA
    cache_hit: bool = False
    creada: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    duracion_ms: int | None = None
    _t0: float = field(default_factory=time.perf_counter, repr=False)

    def __post_init__(self):
        if not self.pasos:
            self.pasos = [Paso(n) for n in (self.orden or PASOS)]

    def _fin_tiempo(self):
        self.duracion_ms = int((time.perf_counter() - self._t0) * 1000)

    def paso(self, nombre: str) -> Paso:
        return next(p for p in self.pasos if p.nombre == nombre)

    def ok(self, nombre: str, *, evidencia="lectura", fuente="", nota=""):
        p = self.paso(nombre)
        p.estado, p.ts, p.evidencia, p.fuente, p.nota = EJECUTADO, datetime.now().isoformat(timespec="seconds"), evidencia, fuente, nota

    def hallazgo(self, motivo: str, riesgo: str, evidencia: str = ""):
        self.hallazgos.append(Hallazgo(motivo, riesgo, evidencia))

    def detener(self, nombre: str, motivo: str, riesgo: str, evidencia: str = ""):
        """Detiene el flujo: este paso queda 'detenido' y los siguientes 'omitidos' (excepto Hallazgos y Salida)."""
        self.hallazgo(motivo, riesgo, evidencia)
        p = self.paso(nombre)
        p.estado, p.ts, p.evidencia, p.riesgo, p.nota = DETENIDO, datetime.now().isoformat(timespec="seconds"), "alerta", riesgo, motivo
        self.estado = DETENIDA
        self._fin_tiempo()
        nombres = [p.nombre for p in self.pasos]
        for n in nombres[nombres.index(nombre) + 1:]:
            if n not in ("Hallazgos", "Salida"):
                self.paso(n).nota = "el flujo se detuvo antes de este paso"
        self.ok("Hallazgos", evidencia="alerta")
        self.ok("Salida", evidencia="alerta", nota="respuesta controlada: Detenida")

    def cerrar(self, sin_dato: bool = False):
        if self.estado == DETENIDA:
            return self
        self._fin_tiempo()
        if sin_dato:
            self.estado = SIN_DATO
        self.ok("Hallazgos", evidencia="alerta" if self.hallazgos else "lectura",
                nota=f"{len(self.hallazgos)} hallazgo(s)")
        self.ok("Salida", nota=f"estado: {self.estado}")
        return self

    def balance(self) -> dict:
        ej = sum(p.estado == EJECUTADO for p in self.pasos)
        return {"ejecutados": ej, "total": len(self.pasos), "alertas": len(self.hallazgos)}

    def to_dict(self) -> dict:
        d = asdict(self)
        d.pop('orden', None); d.pop('_t0', None)
        d["balance"] = self.balance()
        return d
