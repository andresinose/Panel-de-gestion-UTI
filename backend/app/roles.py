"""Roles simulados del MVP (SPEC §2): permisos por rol leídos de config/roles.json.
No hay autenticación: el rol lo declara el usuario, pero el servidor lo aplica y lo registra."""
from __future__ import annotations

import json
from functools import lru_cache

from .config import ROOT

RUTA = ROOT / "config" / "roles.json"


@lru_cache(maxsize=1)
def _cfg() -> dict:
    return json.loads(RUTA.read_text(encoding="utf-8"))


def recargar():
    _cfg.cache_clear()


def roles() -> dict:
    c = _cfg()
    return {k: {"nombre": v["nombre"], "permisos": v["permisos"]} for k, v in c["roles"].items()}


def normalizar(rol: str | None) -> str:
    """Rol válido; si falta o no existe → rol sin declarar (el más restringido)."""
    c = _cfg()
    return rol if rol in c["roles"] else c["rol_sin_declarar"]


def permitido(rol: str | None, permiso: str) -> bool:
    return permiso in _cfg()["roles"][normalizar(rol)]["permisos"]
