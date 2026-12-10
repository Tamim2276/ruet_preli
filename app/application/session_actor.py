"""SessionActor: owns one night. Ordering, gap timeout, idempotency (PLAN §4.5, Appendix D).

Only the actor task mutates the night's state, so no locks are needed and nights are isolated.
"""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.api.replies import ACK, Reply
from app.domain.contracts import Event

log = logging.getLogger("actor")


class Pipeline(Protocol):
    async def process(self, state: Any, ev: Event, deadline: float) -> Reply: ...


@dataclass
class _Pending:
    event: Event
    deadline: float
    futures: list = field(default_factory=list)


def _resolve(fut: asyncio.Future, reply: Reply) -> None:
    if not fut.done():
        fut.set_result(reply)


class SessionActor:
    def __init__(self, state: Any, pipeline: Pipeline, gap_ms: int, start_hash: str, start_reply: Reply):
        self.s = state
        self.pipeline = pipeline
        self.gap = gap_ms / 1000
        self.next_seq = 2                                   # seq 1 = SESSION_START, handled by the registry
        self.pending: dict[int, _Pending] = {}
        self.done: dict[int, tuple[str, Reply]] = {1: (start_hash, start_reply)}
        self.skipped: set[int] = set()
        self.gap_since: float | None = None
        self.inbox: asyncio.Queue = asyncio.Queue()
        self.task = asyncio.create_task(self._run())

    # ---- called by request handlers -------------------------------------------------------
    async def submit(self, ev: Event, deadline: float) -> Reply:
        fut = asyncio.get_running_loop().create_future()
        self.inbox.put_nowait((ev, fut, deadline))
        remaining = max(0.0, deadline - time.monotonic())
        try:
            return await asyncio.wait_for(asyncio.shield(fut), remaining)
        except asyncio.TimeoutError:
            log.error("deadline hit session=%s seq=%s next=%s", ev.session_id, ev.seq, self.next_seq)
            fb = getattr(self.pipeline, "safe_fallback", None)
            return fb(self.s, ev) if fb else Reply.ok(ACK())

    # ---- actor loop -----------------------------------------------------------------------
    async def _run(self) -> None:
        while True:
            timeout = None
            if self.gap_since is not None:
                timeout = max(0.0, self.gap_since + self.gap - time.monotonic())
            try:
                item = await asyncio.wait_for(self.inbox.get(), timeout)
                self._accept(*item)
                while True:                                 # take everything already queued
                    try:
                        self._accept(*self.inbox.get_nowait())
                    except asyncio.QueueEmpty:
                        break
            except asyncio.TimeoutError:
                # D3: the head is lost. Give up its slot; a late copy gets STALE_SEQ.
                log.info("give up session=%s seq=%s", getattr(self.s, "session_id", "?"), self.next_seq)
                self.skipped.add(self.next_seq)
                self.next_seq += 1
                self.gap_since = None
            except Exception:                               # never kill the actor
                log.exception("actor loop error")
            await self._drain()

    def _accept(self, ev: Event, fut: asyncio.Future, deadline: float) -> None:
        seq, h = ev.seq, ev.payload_hash
        if seq in self.done:
            ph, reply = self.done[seq]
            _resolve(fut, reply if ph == h else Reply.error(409, "PAYLOAD_MISMATCH"))
        elif seq in self.skipped or seq < self.next_seq:
            _resolve(fut, Reply.error(409, "STALE_SEQ"))
        elif seq in self.pending:
            p = self.pending[seq]
            if p.event.payload_hash == h:
                p.futures.append(fut)
            else:
                _resolve(fut, Reply.error(409, "PAYLOAD_MISMATCH"))
        else:
            self.pending[seq] = _Pending(ev, deadline, [fut])
            if seq > self.next_seq and self.gap_since is None:
                self.gap_since = time.monotonic()

    async def _drain(self) -> None:
        while self.next_seq in self.pending:
            p = self.pending.pop(self.next_seq)
            try:
                reply = await self.pipeline.process(self.s, p.event, p.deadline)
            except Exception:
                log.exception("pipeline crash session=%s seq=%s", p.event.session_id, p.event.seq)
                fb = getattr(self.pipeline, "safe_fallback", None)
                reply = fb(self.s, p.event) if fb else Reply.ok(ACK())
            self.done[self.next_seq] = (p.event.payload_hash, reply)
            for f in p.futures:
                _resolve(f, reply)
            self.next_seq += 1
            self.gap_since = None
        if self.pending and self.gap_since is None:
            self.gap_since = time.monotonic()               # new head is missing while later seqs wait
