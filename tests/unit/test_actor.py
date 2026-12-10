"""R3: ordering, gap timeout, duplicates, mismatch, stale, isolation, concurrency (gap_ms = 200)."""
import asyncio
import hashlib
import json
import time
from datetime import datetime, timedelta, timezone

import pytest

from app.api.replies import ACK, Reply
from app.application.session_registry import SessionRegistry
from app.domain.contracts import ApiError, Event

GAP_MS = 200
T0 = datetime(2026, 12, 10, 22, 30, tzinfo=timezone(timedelta(hours=6)))


def mk(sid: str, seq: int, typ: str = "LOGIN", **extra) -> Event:
    ts = T0 + timedelta(minutes=seq)
    raw = {"session_id": sid, "seq": seq, "type": typ, "ts": ts.isoformat(), **extra}
    if typ == "SESSION_START":
        raw["config"] = {"gap_timeout_ms": GAP_MS, "accounts": [{"account_id": "A-1", "customer_id": "C-1",
                                                                  "balance": 100}]}
    h = hashlib.sha256(json.dumps(raw, sort_keys=True).encode()).hexdigest()
    return Event(sid, seq, typ, ts, int(ts.timestamp()), raw, h)


class StubPipeline:
    def __init__(self, delay: float = 0.0):
        self.order: dict[str, list[int]] = {}
        self.delay = delay

    def new_state(self, ev):
        return {"session_id": ev.session_id}

    async def start(self, state, ev, deadline):
        return Reply.ok(ACK())

    async def process(self, state, ev, deadline):
        if self.delay:
            await asyncio.sleep(self.delay)
        self.order.setdefault(ev.session_id, []).append(ev.seq)
        body = ACK()
        body["seen"] = len(self.order[ev.session_id])   # differs per processing: proves replay of stored reply
        return Reply.ok(body)


def deadline(s: float = 7.5) -> float:
    return time.monotonic() + s


@pytest.fixture
def pipe():
    return StubPipeline()


@pytest.fixture
def reg(pipe):
    return SessionRegistry(pipe)


async def started(reg, sid="S"):
    r = await reg.start(mk(sid, 1, "SESSION_START"), deadline())
    assert r.status == 200
    return await reg.get(sid, deadline())


async def test_in_order(reg, pipe):
    a = await started(reg)
    for s in (2, 3, 4):
        r = await a.submit(mk("S", s), deadline())
        assert r.status == 200
    assert pipe.order["S"] == [2, 3, 4]


async def test_wave_4_3_reordered(reg, pipe):
    a = await started(reg)
    await a.submit(mk("S", 2), deadline())

    async def late3():
        await asyncio.sleep(0.05)
        return await a.submit(mk("S", 3), deadline())

    t = time.monotonic()
    r4, r3 = await asyncio.gather(a.submit(mk("S", 4), deadline()), late3())
    assert r3.status == r4.status == 200
    assert pipe.order["S"] == [2, 3, 4]
    assert time.monotonic() - t < GAP_MS / 1000      # no gap wait once 3 arrived


async def test_duplicate_after_processing_identical(reg):
    a = await started(reg)
    r1 = await a.submit(mk("S", 2), deadline())
    await a.submit(mk("S", 3), deadline())
    r2 = await a.submit(mk("S", 2), deadline())
    assert r2 == r1 and r2.body["seen"] == 1


async def test_duplicate_while_pending(reg, pipe):
    a = await started(reg)
    r = await asyncio.gather(a.submit(mk("S", 3), deadline()), a.submit(mk("S", 3), deadline()),
                             a.submit(mk("S", 2), deadline()))
    assert r[0] == r[1]
    assert pipe.order["S"] == [2, 3]


async def test_payload_mismatch(reg, pipe):
    a = await started(reg)
    await a.submit(mk("S", 2), deadline())
    r = await a.submit(mk("S", 2, success=True), deadline())
    assert (r.status, r.body) == (409, {"error": "PAYLOAD_MISMATCH"})
    # mismatch while pending
    res = await asyncio.gather(a.submit(mk("S", 4), deadline()), a.submit(mk("S", 4, x=1), deadline()),
                               a.submit(mk("S", 3), deadline()))
    assert res[1].body == {"error": "PAYLOAD_MISMATCH"} and res[0].status == 200
    assert pipe.order["S"] == [2, 3, 4]


async def test_drop_then_stale(reg, pipe):
    a = await started(reg)
    for s in (2, 3, 4):
        await a.submit(mk("S", s), deadline())
    t = time.monotonic()
    r6 = await a.submit(mk("S", 6), deadline())     # 5 dropped
    waited = time.monotonic() - t
    assert r6.status == 200 and GAP_MS / 1000 * 0.9 <= waited < 1.0
    assert pipe.order["S"] == [2, 3, 4, 6]
    r5 = await a.submit(mk("S", 5), deadline())
    assert (r5.status, r5.body) == (409, {"error": "STALE_SEQ"})
    # the stale copy took no turn and nothing was stored
    assert 5 not in a.done


async def test_two_sessions_do_not_block(reg, pipe):
    a = await started(reg, "S1")
    b = await started(reg, "S2")
    t = time.monotonic()
    blocked = asyncio.create_task(a.submit(mk("S1", 5), deadline()))   # S1 waits on a gap
    rb = await b.submit(mk("S2", 2), deadline())
    assert rb.status == 200 and time.monotonic() - t < 0.1
    await blocked


async def test_30_concurrent_in_seq_order(pipe):
    pipe.delay = 0.001
    reg = SessionRegistry(pipe)
    a = await started(reg)
    seqs = list(range(2, 32))
    import random
    random.Random(7).shuffle(seqs)
    res = await asyncio.gather(*(a.submit(mk("S", s), deadline()) for s in seqs))
    assert all(r.status == 200 for r in res)
    assert pipe.order["S"] == list(range(2, 32))


async def test_registry_unknown_session_and_dup_start(reg):
    with pytest.raises(ApiError) as e:
        await reg.get("nope", deadline())
    assert e.value.code == "UNKNOWN_SESSION"
    assert reg.accounts_of("nope") is None
    await started(reg)
    assert reg.accounts_of("S") == frozenset({"A-1"})
    assert (await reg.start(mk("S", 1, "SESSION_START"), deadline())).status == 200
    other = mk("S", 1, "SESSION_START", extra=1)
    assert (await reg.start(other, deadline())).body == {"error": "PAYLOAD_MISMATCH"}
