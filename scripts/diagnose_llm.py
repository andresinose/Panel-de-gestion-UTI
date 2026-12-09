"""Diagnóstico del servidor vLLM (Fase 0). Uso: python scripts/diagnose_llm.py
Prueba: modelos, chat básico, streaming, tool calling nativo, prefix caching, límite de contexto.
Escribe docs/DIAGNOSTICO_LLM.md con la decisión."""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.app.config import settings  # noqa: E402
from backend.app.llm.client import chat, get_client, stream_chat, strip_think  # noqa: E402

results: dict = {}
log: list[str] = []


def step(name):
    def deco(fn):
        def run():
            t = time.time()
            try:
                out = fn()
                results[name] = {"ok": True, **(out or {}), "seg": round(time.time() - t, 2)}
            except Exception as e:  # noqa: BLE001
                results[name] = {"ok": False, "error": f"{type(e).__name__}: {str(e)[:300]}",
                                 "seg": round(time.time() - t, 2)}
            print(f"[{'OK' if results[name]['ok'] else 'FALLO'}] {name}: {results[name]}")
        return run
    return deco


client = get_client(timeout=90)


@step("modelos")
def t_models():
    ms = client.models.list().data
    ids = [m.id for m in ms]
    mml = getattr(ms[0], "max_model_len", None) if ms else None
    return {"modelos": ids, "max_model_len": mml, "modelo_configurado_presente": settings.llm_model in ids}


@step("chat_basico")
def t_chat():
    r = chat([{"role": "user", "content": "Responde solo: OK"}], max_tokens=16, client=client)
    return {"respuesta": strip_think(r.choices[0].message.content or ""), "uso": r.usage.model_dump()}


@step("streaming")
def t_stream():
    t = time.time(); first = None; n = 0
    for tok in stream_chat([{"role": "user", "content": "Cuenta del 1 al 10."}], max_tokens=60, client=client):
        if first is None:
            first = time.time() - t
        n += 1
    return {"primer_token_s": round(first or -1, 3), "fragmentos": n}


TOOL = [{"type": "function", "function": {
    "name": "query_metric", "description": "Cuenta docentes por sede",
    "parameters": {"type": "object", "properties": {"periodo": {"type": "string"}}, "required": ["periodo"]}}}]


@step("tool_calling_nativo")
def t_tools():
    r = chat([{"role": "user", "content": "¿Cuántos docentes hay en el periodo A26?"}],
             max_tokens=200, tools=TOOL, client=client)
    tc = r.choices[0].message.tool_calls
    if not tc:
        return {"ok_nativo": False, "nota": "sin tool_calls (¿falta --enable-auto-tool-choice?)"}
    args = json.loads(tc[0].function.arguments)
    return {"ok_nativo": True, "llamada": tc[0].function.name, "args": args}


@step("prefix_caching")
def t_prefix():
    prefijo = "Eres un asistente institucional. " + ("Regla de ejemplo número uno. " * 220)
    tiempos = []
    for i in range(3):
        t = time.time()
        chat([{"role": "system", "content": prefijo}, {"role": "user", "content": f"Di {i}"}],
             max_tokens=4, client=client)
        tiempos.append(round(time.time() - t, 3))
    # si la 2ª/3ª son claramente más rápidas que la 1ª, probable caché
    probable = tiempos[0] > 0 and min(tiempos[1:]) < tiempos[0] * 0.75
    return {"latencias_s": tiempos, "prefix_caching_probable": probable,
            "nota": "heurística; confirmar con métricas /metrics de vLLM si es posible"}


@step("limite_contexto")
def t_ctx():
    relleno = "dato " * 9000
    try:
        chat([{"role": "user", "content": relleno}], max_tokens=8, client=client)
        return {"rechaza_excedido": False, "nota": "aceptó prompt >8K tokens: el límite real puede ser mayor"}
    except Exception as e:  # noqa: BLE001
        return {"rechaza_excedido": True, "mensaje": str(e)[:250]}


for f in (t_models, t_chat, t_stream, t_tools, t_prefix, t_ctx):
    f()

nativo = results.get("tool_calling_nativo", {}).get("ok_nativo", False)
cache = results.get("prefix_caching", {}).get("prefix_caching_probable", False)
decision = {
    "tool_calling": "nativo (OpenAI tools)" if nativo else "protocolo JSON propio con validación (SPEC §6.4)",
    "prefix_caching": "activo (probable): mantener orden estable del prompt" if cache
    else "no detectado: compensar con caché de resultados/respuestas en la app",
}
md = [f"# Diagnóstico del servidor LLM — {datetime.now():%Y-%m-%d %H:%M}",
      f"Servidor: `{settings.llm_url}` · modelo `{settings.llm_model}` · MAX_CONTEXT={settings.max_context}", "",
      "## Decisión", f"- Tool calling: **{decision['tool_calling']}**",
      f"- Prefix caching: **{decision['prefix_caching']}**", "", "## Resultados",
      "```json", json.dumps(results, ensure_ascii=False, indent=2), "```"]
out = settings.docs_dir / "DIAGNOSTICO_LLM.md"
out.parent.mkdir(exist_ok=True)
out.write_text("\n".join(md), encoding="utf-8")
print("\nDecisión:", decision, "\nInforme:", out)
