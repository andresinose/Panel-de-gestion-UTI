# Diagnóstico del servidor LLM — 2026-12-09 09:06
Servidor: `http://<servidor-vllm>:8000/v1` · modelo `Qwen/Qwen3-8B-AWQ` · MAX_CONTEXT=8132

## Decisión
- Tool calling: **protocolo JSON propio con validación (SPEC §6.4)**
- Prefix caching: **activo (probable): mantener orden estable del prompt**

## Resultados
```json
{
  "modelos": {
    "ok": true,
    "modelos": [
      "Qwen/Qwen3-8B-AWQ"
    ],
    "max_model_len": 8192,
    "modelo_configurado_presente": true,
    "seg": 0.12
  },
  "chat_basico": {
    "ok": true,
    "respuesta": "OK",
    "uso": {
      "completion_tokens": 2,
      "prompt_tokens": 17,
      "total_tokens": 19,
      "completion_tokens_details": null,
      "prompt_tokens_details": null
    },
    "seg": 0.32
  },
  "streaming": {
    "ok": true,
    "primer_token_s": 1.04,
    "fragmentos": 45,
    "seg": 1.74
  },
  "tool_calling_nativo": {
    "ok": false,
    "error": "BadRequestError: Error code: 400 - {'error': {'message': '\"auto\" tool choice requires --enable-auto-tool-choice and --tool-call-parser to be set', 'type': 'BadRequestError', 'param': None, 'code': 400}}",
    "seg": 0.04
  },
  "prefix_caching": {
    "ok": true,
    "latencias_s": [
      0.576,
      0.245,
      0.244
    ],
    "prefix_caching_probable": true,
    "nota": "heurística; confirmar con métricas /metrics de vLLM si es posible",
    "seg": 1.07
  },
  "limite_contexto": {
    "ok": true,
    "rechaza_excedido": true,
    "mensaje": "Error code: 400 - {'error': {'message': \"This model's maximum context length is 8192 tokens. However, you requested 8 output tokens and your prompt contains at least 8185 input tokens, for a total of at least 8193 tokens. Please reduce the length of ",
    "seg": 0.17
  }
}
```