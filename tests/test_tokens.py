"""Conteo de tokens: en pruebas (TOKENS_OFFLINE=1) nunca se consulta la red."""
import httpx

from backend.app.agent import tokens


def test_en_modo_offline_no_consulta_al_servidor(monkeypatch):
    llamadas = []
    monkeypatch.setenv("TOKENS_OFFLINE", "1")
    monkeypatch.setattr(tokens, "_ok", True)
    monkeypatch.setattr(httpx, "post", lambda *a, **k: llamadas.append(a))
    tokens._server_count.cache_clear()
    assert tokens.contar("texto de prueba único 123", exacto=True) == tokens.estimar("texto de prueba único 123")
    assert llamadas == []  # ninguna consulta a /tokenize


def test_sin_modo_offline_usa_el_servidor(monkeypatch):
    class R:
        status_code = 200
        def json(self):
            return {"count": 7}

    monkeypatch.delenv("TOKENS_OFFLINE", raising=False)
    monkeypatch.setattr(tokens, "_ok", True)
    monkeypatch.setattr(httpx, "post", lambda *a, **k: R())
    tokens._server_count.cache_clear()
    assert tokens.contar("otro texto distinto 456", exacto=True) == 7
