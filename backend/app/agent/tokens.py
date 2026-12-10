"""Conteo de tokens. Exacto vía /tokenize de vLLM; si falla, estimación conservadora."""
from __future__ import annotations

import os
from functools import lru_cache

import httpx

from ..config import settings

_BASE = settings.llm_url.rsplit("/v1", 1)[0]
_ok = True


def estimar(text: str) -> int:
    return int(len(text) / 2.6) + 1  # español + JSON: conservador


@lru_cache(maxsize=4096)
def _server_count(text: str) -> int | None:
    global _ok
    if not _ok:
        return None
    try:
        r = httpx.post(_BASE + "/tokenize", json={"model": settings.llm_model, "prompt": text}, timeout=10)
        return int(r.json()["count"]) if r.status_code == 200 else None
    except Exception:  # noqa: BLE001
        _ok = False
        return None


def contar(text: str, exacto: bool = False) -> int:
    if exacto and os.getenv("TOKENS_OFFLINE") != "1":
        n = _server_count(text)
        if n is not None:
            return n
    return estimar(text)


def contar_mensajes(messages: list[dict]) -> int:
    """Tokens de un chat (+ ~6 por mensaje de plantilla). Exacto cuando hay servidor."""
    return sum(contar(m["content"], exacto=True) + 6 for m in messages) + 3
