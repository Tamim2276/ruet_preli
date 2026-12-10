"""LLM clients. Keys come from environment variables only."""
from __future__ import annotations

import asyncio
import json
import os
import re
from typing import Protocol

import httpx

from .env import load_env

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
    """slot = PRIMARY | SECONDARY | FALLBACK. Settings come from the environment or the .env file.
    Accepts LLM_<slot>_API_KEY or LLM_<slot>_KEY; <slot>_MODEL or LLM_<slot>_MODEL; LLM_<slot>_BASE_URL."""
    load_env()
    key = _env(f"LLM_{slot}_API_KEY", f"LLM_{slot}_KEY")
    model = _env(f"LLM_{slot}_MODEL", f"{slot}_MODEL")
    if not key or not model:
        return None
    base = _env(f"LLM_{slot}_BASE_URL", default="https://api.openai.com/v1")
    return OpenAICompatClient(base, key, model, name=f"{slot.lower()}:{model}")


async def race(clients: list, system: str, user: str, delay: float = 1.0, timeout: float = 5.0) -> dict:
    """Hedged requests over several providers: start clients[0]; start the next one after `delay`, or at once when a
    running one fails. The first answer that parses wins; the others are cancelled."""
    clients = [c for c in clients if c is not None]
    if not clients:
        raise RuntimeError("no LLM client")
    loop = asyncio.get_running_loop()
    end = loop.time() + timeout
    queue, running, errors = list(clients), set(), []

    def launch():
        c = queue.pop(0)
        running.add(asyncio.ensure_future(c.complete_json(system, user, max(0.5, end - loop.time()))))

    launch()
    try:
        while running:
            left = end - loop.time()
            if left <= 0:
                break
            done, _ = await asyncio.wait(running, timeout=min(left, delay) if queue else left,
                                         return_when=asyncio.FIRST_COMPLETED)
            if not done:
                if queue:
                    launch()                                  # hedge: nobody answered within `delay`
                continue
            for t in done:
                running.discard(t)
                if t.exception() is None:
                    return t.result()
                errors.append(t.exception())
            if queue:
                launch()                                      # a provider failed: try the next one right away
        raise TimeoutError(f"no LLM answer: {errors!r}")
    finally:
        for t in running:
            t.cancel()


async def hedged(primary: LLMClient, secondary: LLMClient | None, system: str, user: str,
                 delay: float = 2.5, timeout: float = 5.0) -> dict:
    return await race([primary, secondary], system, user, delay, timeout)
