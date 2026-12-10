"""Gemini Live client: text comes from the output-audio transcript; stop at generation_complete."""
import asyncio
from types import SimpleNamespace as NS

import pytest

from app.infrastructure.llm.gemini_live import GeminiLiveClient, parse_transcript_json


def msg(text=None, gen=False, turn=False, audio=False):
    tr = NS(text=text) if text is not None else None
    if audio:
        return NS(server_content=NS(output_transcription=None, generation_complete=False, turn_complete=False))
    return NS(server_content=NS(output_transcription=tr, generation_complete=gen, turn_complete=turn))


class FakeSession:
    def __init__(self, script):
        self.script, self.sent, self.read_after_done = script, [], 0

    async def send_client_content(self, turns, turn_complete):
        self.sent.append((turns, turn_complete))

    async def receive(self):
        for m in self.script:
            await asyncio.sleep(0)
            yield m


class FakeConnect:
    def __init__(self, session):
        self.session, self.config, self.closed = session, None, False

    def __call__(self, model, config):
        self.config = config
        return self

    async def __aenter__(self):
        return self.session

    async def __aexit__(self, *a):
        self.closed = True


def client_with(script):
    sess = FakeSession(script)
    conn = FakeConnect(sess)
    fake = NS(aio=NS(live=NS(connect=conn)))
    return GeminiLiveClient("k", "gemini-3.8-live", client=fake), conn, sess


async def test_transcript_joined_and_stops_at_generation_complete():
    script = [msg(text='{"when": {"fact": "event.amount", '), msg(audio=True),
              msg(text='"op": "gte", "value": 50000}, "decision": "DECLINE"}'),
              msg(gen=True),
              msg(text=" late words that must be ignored"), msg(turn=True)]
    c, conn, sess = client_with(script)
    out = await c.complete_json("SYS", "TEXT", timeout=5)
    assert out == {"when": {"fact": "event.amount", "op": "gte", "value": 50000}, "decision": "DECLINE"}
    assert conn.closed and sess.sent[0][1] is True
    cfg = conn.config
    assert cfg.response_modalities == ["AUDIO"] and cfg.output_audio_transcription is not None
    assert cfg.temperature == 0


async def test_turn_complete_ends_only_after_text():
    script = [msg(turn=True), msg(text='{"a": 1}'), msg(turn=True), msg(text="never read")]
    c, _, _ = client_with(script)
    assert await c.complete_json("S", "U", timeout=5) == {"a": 1}


async def test_timeout():
    class Slow(FakeSession):
        async def receive(self):
            await asyncio.sleep(10)
            yield msg(gen=True)
    sess = Slow([])
    conn = FakeConnect(sess)
    c = GeminiLiveClient("k", "m-live", client=NS(aio=NS(live=NS(connect=conn))))
    with pytest.raises(asyncio.TimeoutError):
        await c.complete_json("S", "U", timeout=0.05)


@pytest.mark.parametrize("text,expected", [
    ('Sure! ```json\n{"x": true}\n``` done', {"x": True}),
    ('“{”', None),
    ('{“x”: “y”}', {"x": "y"}),
])
def test_parse_transcript(text, expected):
    if expected is None:
        with pytest.raises(ValueError):
            parse_transcript_json(text)
    else:
        assert parse_transcript_json(text) == expected


def test_from_env_picks_live(monkeypatch):
    from app.infrastructure.llm import providers
    monkeypatch.setenv("LLM_PRIMARY_API_KEY", "k")
    monkeypatch.setenv("LLM_PRIMARY_MODEL", "gemini-3.8-live")
    monkeypatch.delenv("LLM_PRIMARY_PROVIDER", raising=False)
    assert isinstance(providers.from_env("PRIMARY"), GeminiLiveClient)
    monkeypatch.setenv("LLM_PRIMARY_MODEL", "gemini-2.5-flash")
    assert not isinstance(providers.from_env("PRIMARY"), GeminiLiveClient)
    monkeypatch.setenv("LLM_PRIMARY_PROVIDER", "gemini_live")
    assert isinstance(providers.from_env("PRIMARY"), GeminiLiveClient)
