#!/usr/bin/env python3
"""Our grader: replay a night file (Night 0 format) against BASE_URL and diff the graded fields.

    python tools/replay.py --base-url http://localhost:8000 --file tests/scenarios/night0.json

Night file: {"night", "waves": [{"kind": "ooo", "order": [seq, ...]}, ...], "deliveries": [...]}
Each delivery: {"wave": "seq" | "ooo", "block"?: int, "event": {...}, "status": int, "body": {...}}
Our optional per-delivery keys:
    "sleep_before_ms": int   wait this long before sending (e.g. a late copy after a gap)
    "send": false            a dropped event: never sent, not checked
    "expect_status": int     overrides "status"
    "raw_body": str          send this exact text instead of the event (for MALFORMED_JSON tests)
Exit code 1 on any failure.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
import uuid

import httpx

GRADED = ("decision", "reason_codes", "matched_rules", "actions")


def compare(expected_status: int, expected: dict, status: int, got) -> list[str]:
    diffs: list[str] = []
    if status != expected_status:
        diffs.append(f"status {status} != {expected_status}")
    if not isinstance(got, dict):
        return diffs + [f"body is not a JSON object: {got!r}"[:200]]
    if "error" in expected:
        if got.get("error") != expected["error"]:
            diffs.append(f"error {got.get('error')!r} != {expected['error']!r}")
        return diffs
    for k in GRADED:
        if got.get(k) != expected.get(k):
            diffs.append(f"{k} {got.get(k)!r} != {expected.get(k)!r}")
    if expected.get("balance_after") is not None and got.get("balance_after") != expected["balance_after"]:
        diffs.append(f"balance_after {got.get('balance_after')!r} != {expected['balance_after']!r}")
    exp_facts = expected.get("facts") or {}
    got_facts = got.get("facts") or {}
    for fk, fv in exp_facts.items():
        gv = got_facts.get(fk)
        # strict: bool is not int
        if gv != fv or type(gv) is not type(fv):
            diffs.append(f"facts[{fk}] {gv!r} != {fv!r}")
    return diffs


async def send(client: httpx.AsyncClient, url: str, d: dict, sid_suffix: str):
    if d.get("sleep_before_ms"):
        await asyncio.sleep(d["sleep_before_ms"] / 1000)
    if "raw_body" in d:
        content = d["raw_body"].encode()
    else:
        ev = dict(d["event"])
        if isinstance(ev.get("session_id"), str):
            ev["session_id"] = f"{ev['session_id']}-{sid_suffix}"
        content = json.dumps(ev, ensure_ascii=False).encode()
    t0 = time.monotonic()
    try:
        r = await client.post(url, content=content, headers={"content-type": "application/json"})
        ms = (time.monotonic() - t0) * 1000
        try:
            body = r.json()
        except ValueError:
            body = r.text
        return r.status_code, body, ms
    except httpx.HTTPError as e:
        return -1, f"{type(e).__name__}: {e}", (time.monotonic() - t0) * 1000


def seq_of(d: dict):
    ev = d.get("event") or {}
    return ev.get("seq")


async def run(base_url: str, path: str, stagger_ms: int, verbose: bool) -> int:
    night = json.load(open(path, encoding="utf-8"))
    deliveries = night["deliveries"]
    waves = night.get("waves", [])
    stagger_ms = night.get("stagger_ms", stagger_ms)       # a night file may set its own stagger
    run_id = uuid.uuid4().hex[:8]
    url = base_url.rstrip("/") + "/decide"
    results: list[tuple[dict, int, object, float]] = []

    async with httpx.AsyncClient(timeout=10.0) as client:
        i = 0
        ooo_block = 0
        while i < len(deliveries):
            d = deliveries[i]
            if d.get("wave", "seq") != "ooo":
                if d.get("send", True) is not False:
                    results.append((d, *await send(client, url, d, run_id)))
                i += 1
                continue
            # collect consecutive ooo deliveries of the same block
            block = d.get("block", ooo_block)
            group = []
            while i < len(deliveries) and deliveries[i].get("wave") == "ooo" \
                    and deliveries[i].get("block", ooo_block) == block:
                group.append(deliveries[i])
                i += 1
            order = waves[block]["order"] if block < len(waves) else [seq_of(g) for g in group]
            by_seq: dict = {}
            for g in group:
                by_seq.setdefault(seq_of(g), []).append(g)
            ordered = []
            for s in order:
                ordered.extend(by_seq.pop(s, []))
            for rest in by_seq.values():
                ordered.extend(rest)
            ordered = [g for g in ordered if g.get("send", True) is not False]

            async def fire(k: int, g: dict):
                await asyncio.sleep(k * stagger_ms / 1000)
                return (g, *await send(client, url, g, run_id))

            results.extend(await asyncio.gather(*(fire(k, g) for k, g in enumerate(ordered))))
            ooo_block = block + 1

    fails = 0
    print(f"night {night.get('night')}  run {run_id}  {url}")
    for d, status, body, ms in results:
        exp_status = d.get("expect_status", d.get("status", 200))
        diffs = compare(exp_status, d.get("body") or {}, status, body)
        ok = not diffs
        fails += not ok
        ev = d.get("event") or {}
        tag = "PASS" if ok else "FAIL"
        print(f"{tag} seq={ev.get('seq')!s:>4} {str(ev.get('type')):<16} {status:>4} {ms:7.0f}ms"
              + ("" if ok else "  " + "; ".join(diffs)))
        if verbose and not ok:
            print("       got:", json.dumps(body, ensure_ascii=False)[:600])
    print(f"{len(results) - fails}/{len(results)} passed")
    return 1 if fails else 0


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", required=True)
    ap.add_argument("--file", required=True, nargs="+")
    ap.add_argument("--stagger-ms", type=int, default=50)
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args()
    rc = 0
    for f in a.file:
        rc |= asyncio.run(run(a.base_url, f, a.stagger_ms, a.verbose))
    sys.exit(rc)


if __name__ == "__main__":
    main()
