"""Gemini Live (audio-only) model used as a text-to-text LLM.

Live models such as gemini-3.8-live reject response_modalities=["TEXT"] (APIError 1007). So we ask for
AUDIO and turn on output_audio_transcription: the server sends a text transcript of what the model says,
and that transcript is our text reply. The audio bytes are ignored.

The full text is in when `generation_complete` arrives; `turn_complete` only comes after the audio would
have finished playing (often 20 s+), so we stop at generation_complete.

Each call opens its own Live session and closes it after the reply. That avoids the stale-message problems
of a long-lived chat session (leftover turn_complete / interrupted from the previous turn): whatever the
server still sends after generation_complete is discarded with the session.
"""
from __future__ import annotations

import asyncio
import json
import re

SPOKEN_JSON_HINT = (
    "\n\nOutput rule: your entire reply must be the single JSON object and nothing else, written exactly "
    "as JSON text (braces, double quotes, colons, commas, true/false/null), with no words before or after it.")

_QUOTES = str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'"})


def parse_transcript_json(text: str) -> dict:
    """Pull the JSON object out of a transcript: drop code fences / chatter, fix smart quotes."""
    t = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).translate(_QUOTES)
    t = re.sub(r"```(?:json)?", "", t)
    start, end = t.find("{"), t.rfind("}")
    if start < 0 or end <= start:
        raise ValueError(f"no JSON object in Live transcript: {text[:200]!r}")
    obj = json.loads(t[start:end + 1])
    if not isinstance(obj, dict):
        raise ValueError("Live transcript JSON is not an object")
    return obj


class GeminiLiveClient:
    """LLMClient for Gemini Live models: complete_json(system, user, timeout) -> dict."""

    def __init__(self, api_key: str, model: str, name: str | None = None, client=None):
        from google import genai
        from google.genai import types
        self._types = types
        self._client = client or genai.Client(api_key=api_key, http_options=types.HttpOptions(api_version="v1beta"))
        self.model = model
        self.name = name or f"gemini-live:{model}"

    async def complete_json(self, system: str, user: str, timeout: float) -> dict:
        text = await asyncio.wait_for(self.complete_text(system + SPOKEN_JSON_HINT, user), timeout)
        return parse_transcript_json(text)

    async def complete_text(self, system: str, user: str) -> str:
        t = self._types
        config = t.LiveConnectConfig(
            response_modalities=["AUDIO"],
            output_audio_transcription=t.AudioTranscriptionConfig(),
            system_instruction=system,
            temperature=0,
        )
        parts: list[str] = []
        async with self._client.aio.live.connect(model=self.model, config=config) as session:
            await session.send_client_content(
                turns=t.Content(role="user", parts=[t.Part(text=user)]), turn_complete=True)
            async for response in session.receive():
                content = response.server_content
                if not content:
                    continue
                tr = content.output_transcription
                if tr and tr.text:
                    parts.append(tr.text)
                # generation_complete: all text is in. turn_complete without it only counts once we have text.
                if content.generation_complete or (content.turn_complete and parts):
                    break
        return "".join(parts)
