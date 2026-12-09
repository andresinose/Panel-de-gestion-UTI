"""Cliente LLM (OpenAI-compatible → vLLM). Thinking apagado por defecto (SPEC §5)."""
from __future__ import annotations

import re
from typing import Iterator

from openai import OpenAI

from ..config import settings

_THINK = re.compile(r"<think>.*?</think>", re.S)


def strip_think(text: str) -> str:
    return _THINK.sub("", text).strip()


def get_client(timeout: float = 60.0) -> OpenAI:
    return OpenAI(base_url=settings.llm_url, api_key=settings.llm_api_key, timeout=timeout)


def _extra(thinking: bool) -> dict:
    return {"chat_template_kwargs": {"enable_thinking": thinking}}


def chat(messages: list[dict], *, max_tokens: int = 512, temperature: float = 0.2,
         thinking: bool = False, tools: list[dict] | None = None, client: OpenAI | None = None,
         json_mode: bool = False):
    c = client or get_client()
    kw = dict(model=settings.llm_model, messages=messages, max_tokens=max_tokens,
              temperature=temperature, extra_body=_extra(thinking))
    if tools:
        kw["tools"] = tools
    if json_mode:
        kw["response_format"] = {"type": "json_object"}
    return c.chat.completions.create(**kw)


def stream_chat(messages: list[dict], *, max_tokens: int = 512, temperature: float = 0.2,
                thinking: bool = False, client: OpenAI | None = None) -> Iterator[str]:
    c = client or get_client()
    stream = c.chat.completions.create(
        model=settings.llm_model, messages=messages, max_tokens=max_tokens,
        temperature=temperature, stream=True, extra_body=_extra(thinking))
    for chunk in stream:
        if chunk.choices and chunk.choices[0].delta.content:
            yield chunk.choices[0].delta.content
