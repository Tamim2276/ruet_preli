"""R5: the whole app in-process on Night 0 (out-of-order wave, duplicate, stale)."""
import asyncio
import json
import uuid
from pathlib import Path

import httpx
import pytest

from app.main import app

NIGHT0 = json.loads((Path(__file__).parents[1] / "scenarios" / "night0.json").read_text())
ACK = {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}


@pytest.fixture
async def client():
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        yield c


def events(sid):
    out = []
    for d in NIGHT0["deliveries"]:
        e = dict(d["event"]); e["session_id"] = sid; out.append(e)
    return {e["seq"]: e for e in out}


async def post(c, e):
    r = await c.post("/decide", content=json.dumps(e))
    return r.status_code, r.json()


async def test_night0_flow(client):
    sid = f"T-{uuid.uuid4().hex[:6]}"
    ev = events(sid)
    assert await post(client, ev[1]) == (200, ACK)
    assert await post(client, ev[2]) == (200, ACK)

    async def later(e):
        await asyncio.sleep(0.05)
        return await post(client, e)

    r4, r3 = await asyncio.gather(post(client, ev[4]), later(ev[3]))
    assert r4 == r3 == (200, ACK)
    assert await post(client, ev[5]) == (200, ACK)
    st, b = await post(client, ev[6])
    assert st == 200 and b["balance_after"] == 65000 and b["decision"] in ("HOLD", "APPROVE")
    # duplicate (different received_at) gets the identical stored reply
    dup = dict(ev[6]); dup["received_at"] = "2026-12-10T23:25:00+06:00"
    assert await post(client, dup) == (200, b)
    changed = dict(ev[6]); changed["amount"] = 1
    assert await post(client, changed) == (409, {"error": "PAYLOAD_MISMATCH"})
    assert await post(client, ev[7]) == (200, ACK)


async def test_unknown_account(client):
    sid = f"T-{uuid.uuid4().hex[:6]}"
    ev = events(sid)
    await post(client, ev[1])
    bad = dict(ev[6]); bad["account_id"] = "A-999"
    assert await post(client, bad) == (400, {"error": "UNKNOWN_ACCOUNT"})
