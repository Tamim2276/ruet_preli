"""LLM clients. Keys come from environment variables only."""
from __future__ import annotations

import asyncio
import json
import os
import re
from typing import Protocol

import httpx

RETRY_STATUS = {429, 500, 502, 503, 504}


class LLMClient(Protocol):
    name: str
    async def complete_json(self, system: str, user: str, timeout: float) -> dict: ...


def _parse(text: str) -> dict:
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()
    text = re.sub(r"^```(?:json)?|```$", "", text.strip()).strip()
    obj = json.loads(text)
    if not isinstance(obj, dict):
        raise ValueError("LLM output is not a JSON object")
    return obj


def _env(*names: str, default: str | None = None) -> str | None:
    for n in names:
        v = os.getenv(n)
        if v:
            return v
    return default


class OpenAICompatClient:
    """Any OpenAI-compatible /chat/completions endpoint (OpenAI, Groq, OpenRouter, DeepSeek, Together, ...)."""
    def __init__(self, base_url: str, api_key: str, model: str, name: str = "openai-compat"):
        self.base_url, self.api_key, self.model, self.name = base_url.rstrip("/"), api_key, model, name
        self._http = httpx.AsyncClient(timeout=httpx.Timeout(30.0, connect=5.0))

    async def complete_json(self, system: str, user: str, timeout: float) -> dict:
        body = {"model": self.model, "temperature": 0, "response_format": {"type": "json_object"},
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        loop = asyncio.get_running_loop()
        end, backoff = loop.time() + timeout, 0.25
        while True:                                          # retry 429/5xx (e.g. "high demand") inside the budget
            r = await self._http.post(f"{self.base_url}/chat/completions", json=body,
                                      timeout=max(0.1, end - loop.time()),
                                      headers={"Authorization": f"Bearer {self.api_key}"})
            if r.status_code in RETRY_STATUS and end - loop.time() > backoff + 0.3:
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 1.0)
                continue
            r.raise_for_status()
            return _parse(r.json()["choices"][0]["message"]["content"])


class OllamaClient:
    def __init__(self, model: str | None = None, base_url: str | None = None, schema: dict | None = None):
        self.model = model or _env("OLLAMA_MODEL", default="qwen3:14b")
        self.base_url = (base_url or _env("OLLAMA_BASE_URL", default="http://localhost:11434")).rstrip("/")
        self.schema, self.name = schema, f"ollama:{self.model}"
        self._http = httpx.AsyncClient(timeout=httpx.Timeout(120.0, connect=5.0))

    async def complete_json(self, system: str, user: str, timeout: float) -> dict:
        body = {"model": self.model, "stream": False, "think": False, "format": self.schema or "json",
                "options": {"temperature": 0},
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        r = await self._http.post(f"{self.base_url}/api/chat", json=body, timeout=timeout)
        r.raise_for_status()
        return _parse(r.json()["message"]["content"])


def from_env(slot: str) -> OpenAICompatClient | None:
    """slot = PRIMARY | SECONDARY. Accepts LLM_<slot>_API_KEY or LLM_<slot>_KEY; <slot>_MODEL or LLM_<slot>_MODEL."""
    key = _env(f"LLM_{slot}_API_KEY", f"LLM_{slot}_KEY")
    model = _env(f"LLM_{slot}_MODEL", f"{slot}_MODEL")
    if not key or not model:
        return None
    provider = (_env(f"LLM_{slot}_PROVIDER", default="") or "").lower()
    if provider == "gemini_live" or (not provider and model.endswith("-live")):
        from .gemini_live import GeminiLiveClient           # audio-only Live model, text via transcript
        return GeminiLiveClient(key, model, name=f"{slot.lower()}:{model}")
    base = _env(f"LLM_{slot}_BASE_URL", default="https://api.openai.com/v1")
    return OpenAICompatClient(base, key, model, name=f"{slot.lower()}:{model}")


async def hedged(primary: LLMClient, secondary: LLMClient | None, system: str, user: str,
                 delay: float = 2.5, timeout: float = 5.0) -> dict:
    """Start primary; if no answer after `delay`, also start secondary. First result that parses wins."""
    tasks = [asyncio.ensure_future(primary.complete_json(system, user, timeout))]
    errors = []
    try:
        done, _ = await asyncio.wait(tasks, timeout=delay)
        if not done and secondary is not None:
            tasks.append(asyncio.ensure_future(secondary.complete_json(system, user, max(0.5, timeout - delay))))
        pending = set(tasks)
        loop = asyncio.get_running_loop()
        end = loop.time() + timeout
        while pending:
            done, pending = await asyncio.wait(pending, timeout=max(0.0, end - loop.time()),
                                               return_when=asyncio.FIRST_COMPLETED)
            if not done:
                break
            for t in done:
                if t.exception() is None:
                    return t.result()
                errors.append(t.exception())
            if not pending and secondary is not None and len(tasks) == 1:
                tasks.append(asyncio.ensure_future(secondary.complete_json(system, user, max(0.5, end - loop.time()))))
                pending = {tasks[-1]}
        raise TimeoutError(f"no LLM answer: {errors!r}")
    finally:
        for t in tasks:
            if not t.done():
                t.cancel()
