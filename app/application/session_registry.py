"""SessionRegistry: session_id -> SessionActor. Handles SESSION_START and duplicate seq 1."""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Any, Protocol

from app.api.replies import ACK, Reply
from app.application.session_actor import SessionActor
from app.domain.contracts import ApiError, Event

log = logging.getLogger("registry")


class StartingPipeline(Protocol):
    def new_state(self, ev: Event) -> Any: ...
    async def start(self, state: Any, ev: Event, deadline: float) -> Reply: ...
    async def process(self, state: Any, ev: Event, deadline: float) -> Reply: ...


@dataclass
class _Entry:
    start_hash: str
    ready: asyncio.Future            # resolves to the SESSION_START reply
    accounts: frozenset[str]
    state: Any = None
    actor: SessionActor | None = None


class SessionRegistry:
    def __init__(self, pipeline: StartingPipeline):
        self.pipeline = pipeline
        self._sessions: dict[str, _Entry] = {}

    async def start(self, ev: Event, deadline: float) -> Reply:
        entry = self._sessions.get(ev.session_id)
        if entry is not None:                               # duplicate (or conflicting) seq 1
            if entry.start_hash != ev.payload_hash:
                return Reply.error(409, "PAYLOAD_MISMATCH")
            return await _await_reply(entry.ready, deadline)

        cfg = ev.raw.get("config") or {}
        accounts = frozenset(a["account_id"] for a in cfg.get("accounts") or [] if isinstance(a, dict))
        entry = _Entry(ev.payload_hash, asyncio.get_running_loop().create_future(), accounts)
        self._sessions[ev.session_id] = entry               # registered before any await
        try:
            entry.state = self.pipeline.new_state(ev)
            reply = await self.pipeline.start(entry.state, ev, deadline)
        except Exception:
            log.exception("session start failed session=%s", ev.session_id)
            reply = Reply.ok(ACK())                         # never 422 / 5xx (PLAN D4)
        entry.actor = SessionActor(entry.state, self.pipeline, int(cfg.get("gap_timeout_ms") or 1500),
                                   ev.payload_hash, reply)
        if not entry.ready.done():
            entry.ready.set_result(reply)
        return reply

    async def get(self, session_id: str, deadline: float) -> SessionActor:
        """The night's actor. Raises ApiError(400, UNKNOWN_SESSION) if it never had a SESSION_START."""
        entry = self._sessions.get(session_id)
        if entry is None:
            raise ApiError(400, "UNKNOWN_SESSION")
        if entry.actor is None:                             # start still compiling
            await _await_reply(entry.ready, deadline)
        return entry.actor

    def exists(self, session_id: str) -> bool:
        return session_id in self._sessions

    def accounts_of(self, session_id: str) -> frozenset[str] | None:
        """For the validator: the night's A- accounts, or None if the session is unknown."""
        entry = self._sessions.get(session_id)
        return None if entry is None else entry.accounts


async def _await_reply(fut: asyncio.Future, deadline: float) -> Reply:
    remaining = max(0.0, deadline - time.monotonic())
    try:
        return await asyncio.wait_for(asyncio.shield(fut), remaining)
    except asyncio.TimeoutError:
        return Reply.ok(ACK())
