#!/usr/bin/env python3
"""Load + isolation test: N nights at once, each firing 30 concurrent transfers on one account.

    python tools/burst.py --base-url http://localhost:8000 --sessions 5

Every night uses the SAME account id (isolation). Each: 100000 balance, 30 x 5000 sent at once in shuffled
order -> exactly 20 APPROVE + 10 INSUFFICIENT_FUNDS, then a salary credit of 1 -> balance_after must be 1.
Reports p50/p95/max latency and any status other than 200/400/409. Exit 1 on any problem.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import random
import statistics
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone

import httpx

T0 = datetime(2026, 12, 10, 22, 30, tzinfo=timezone(timedelta(hours=6)))
CUST = {"id": "C-1", "segment": "SALARIED", "age_band": "26-35", "account_age_days": 1000,
        "last_active_days": 1, "avg_monthly_out": 30000, "home_geo": "Dhaka"}


def ev(sid, seq, typ, sec, **f):
    ts = (T0 + timedelta(seconds=sec)).isoformat()
    return {"session_id": sid, "seq": seq, "type": typ, "ts": ts, "received_at": ts, **f}


async def night(client, url, k, lat, bad):
    sid = f"BURST-{uuid.uuid4().hex[:6]}-{k}"
    problems = []

    async def post(e):
        t = time.monotonic()
        r = await client.post(url, content=json.dumps(e))
        lat.append((time.monotonic() - t) * 1000)
        if r.status_code not in (200, 400, 409):
            bad.append((sid, e["seq"], r.status_code))
        return r.status_code, r.json()

    start = ev(sid, 1, "SESSION_START", 0, config={
        "night_start": T0.isoformat(), "night_end": (T0 + timedelta(hours=5)).isoformat(),
        "hold_capacity_per_hour": 5, "gap_timeout_ms": 1500,
        "accounts": [{"account_id": "A-1", "customer_id": "C-1", "balance": 100000}],
        "rules": {"version": "B", "default": {"decision": "APPROVE", "reason": "NONE"}, "rules": []}})
    await post(start)
    txs = [ev(sid, s, "TRANSFER", 60 + s, customer=CUST, account_id="A-1", amount=5000, rail="NPSB",
              device_id="D-1", geo="Dhaka",
              counterparty={"account_id": f"X-{s}", "bank": "B", "name": "N", "first_seen": None})
           for s in range(2, 32)]
    random.shuffle(txs)
    res = await asyncio.gather(*(post(e) for e in txs))
    decisions = [b.get("decision") for _, b in res]
    if decisions.count("APPROVE") != 20 or decisions.count("DECLINE") != 10:
        problems.append(f"approve={decisions.count('APPROVE')} decline={decisions.count('DECLINE')}")
    st, b = await post(ev(sid, 32, "SALARY_CREDIT", 200, customer=CUST, account_id="A-1", amount=1,
                          source="Employer"))
    if b.get("balance_after") != 1:
        problems.append(f"final balance {b.get('balance_after')} != 1")
    await post(ev(sid, 33, "SESSION_END", 300))
    return sid, problems


async def main_async(base_url, sessions):
    url = base_url.rstrip("/") + "/decide"
    lat, bad = [], []
    async with httpx.AsyncClient(timeout=10.0, limits=httpx.Limits(max_connections=200)) as c:
        t = time.monotonic()
        results = await asyncio.gather(*(night(c, url, k, lat, bad) for k in range(sessions)))
        wall = time.monotonic() - t
    lat.sort()
    p = lambda q: lat[min(len(lat) - 1, int(q * len(lat)))]
    print(f"{sessions} nights, {len(lat)} requests in {wall:.2f}s  "
          f"p50={statistics.median(lat):.0f}ms p95={p(0.95):.0f}ms max={lat[-1]:.0f}ms")
    ok = not bad
    for sid, problems in results:
        print(("PASS " if not problems else "FAIL ") + sid + ("" if not problems else "  " + "; ".join(problems)))
        ok &= not problems
    if bad:
        print("unexpected statuses:", bad[:10])
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", required=True)
    ap.add_argument("--sessions", type=int, default=5)
    a = ap.parse_args()
    sys.exit(asyncio.run(main_async(a.base_url, a.sessions)))


if __name__ == "__main__":
    main()
