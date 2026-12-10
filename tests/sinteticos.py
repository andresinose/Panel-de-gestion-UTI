"""Matrices de docentes SINTÉTICAS con el mismo formato que las reales (hoja `reporte`, 27 columnas).
Nombres, cédulas (99…) y correos (@ejemplo.edu.ec) son ficticios. `ESPERADO` se calcula de las mismas filas,
así las pruebas nunca escriben cifras a mano."""
from __future__ import annotations

from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

import pandas as pd

COLUMNAS = ["PERIODO", "SEDE", "CARRERA", "", "CODIGO_IES", "TIPO_IDENTIFICACION", "IDENTIFICACION", "NUMERO_DOCUMENTO",
            "APELLIDOS Y NOMBRES", "CORREO", "USUARIO", "DEDICACION", "RELACION_IES", "CATEGORIA", "TOTAL_HORAS",
            "HORAS_CLASE", "HORAS_TUTORIA", "HORAS_ADMINISTRA.", "HORAS_INVESTIGACION", "HORAS_VINCULACION",
            "HORAS_OTRAS_ACTIVIDADES", "HORAS_CLASE_TECNICO", "HORAS_CLASE_3ER_NIVEL", "HORAS_CLASE_4TO_NIVEL",
            "CALIF_ACT_DOCENCIA", "CALIF_ACT_INVEST", "CALIF_ACT_GESTION"]
GRIEGAS = ["ALFA", "BETA", "GAMMA", "DELTA", "EPSILON", "ZETA", "THETA", "IOTA", "KAPPA", "LAMBDA", "OMICRON", "SIGMA"]
SEDES = ["MATRIZ", "MATRIZ", "QUITO", "QUITO", "LATACUNGA"]
CARRERAS = ["MEDICINA", "DERECHO", "ARQUITECTURA", "ADMINISTRACION DE EMPRESAS"]
SOLO_B25 = "MAESTRIA EN CIENCIA DE DATOS"
DEDICACIONES = ["TIEMPO COMPLETO", "TIEMPO PARCIAL", "MEDIO TIEMPO"]
CATEGORIAS = ["TITULAR AUXILIAR", "NO TITULAR INVITADO", "TITULAR PRINCIPAL", "NO TITULAR OCASIONAL"]
RELACIONES = ["CONTRATO CON RELACI�N DE DEPENDENCIA", None, "NOMBRAMIENTO"]  # incluye la codificación corrupta real

NOMBRES = [f"{a} {b} PRUEBA" for a, b in combinations(GRIEGAS, 2)]
PERIODOS = {"A26": range(0, 40), "B25": range(4, 40)}  # 36 docentes comparten ambos periodos


def _fila(per: str, k: int) -> list:
    clase, tut, adm, inv, vin, otr = 10 + k % 8, k % 3, (k % 4) * 2, (k % 5) * 3, k % 2, k % 6
    carrera = SOLO_B25 if per == "B25" and k % 9 == 0 else CARRERAS[k % len(CARRERAS)]
    return [per, SEDES[k % len(SEDES)], carrera, None, None, "CEDULA", f"99{k:08d}", f"PRO-{per}-{k:04d}",
            NOMBRES[k], f"docente{k}@ejemplo.edu.ec", f"docente{k}", DEDICACIONES[k % 3], RELACIONES[k % 3],
            None if k % 11 == 0 else CATEGORIAS[k % 4], clase + tut + adm + inv + vin + otr, clase, tut, adm, inv, vin, otr,
            0, clase, 0, 70 + (k * 7) % 30, 0 if k % 3 else 80 + k % 15, 0 if k % 4 else 75 + k % 20]


FILAS = {per: [_fila(per, k) for k in ks] for per, ks in PERIODOS.items()}
TODAS = [f for filas in FILAS.values() for f in filas]


def _esperado() -> dict:
    por_sede: dict = defaultdict(Counter)
    for per, filas in FILAS.items():
        for f in filas:
            por_sede[per][f[1]] += 1
    k0 = PERIODOS["A26"][0]
    return {
        "filas": {per: len(f) for per, f in FILAS.items()},
        "docentes_distintos": {per: len(f) for per, f in FILAS.items()},  # cada fila es un docente distinto
        "por_sede": {per: dict(c) for per, c in por_sede.items()},
        "categoria_sin_dato": sum(1 for f in TODAS if f[13] is None),
        "carrera_solo_b25": SOLO_B25,
        "carrera_principal": "MEDICINA",
        "cedulas": [f[6] for f in TODAS],
        "correos": [f[9] for f in TODAS],
        "persona": {"consulta": " ".join(NOMBRES[k0].split()[:3]).lower(), "cedula": f"99{k0:08d}"},
    }


ESPERADO = _esperado()


def generar_inbox(carpeta: Path) -> Path:
    """Escribe a26_sintetico.xlsx y b25_sintetico.xlsx en `carpeta` y la devuelve."""
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    for per, filas in FILAS.items():
        pd.DataFrame(filas, columns=COLUMNAS).to_excel(carpeta / f"{per.lower()}_sintetico.xlsx", sheet_name="reporte", index=False)
    return carpeta
