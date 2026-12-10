#!/usr/bin/env python3
"""Generate our scenario nights (tests/scenarios/s_*.json) in the Night 0 format.

    python tools/make_scenarios.py

s_drop, s_burst, s_capacity, s_verdict use rulesets with NO rules (only the default), so they test
ordering and the ledger independently of the rule compiler. s_freeze needs the real compiler + evaluator.
"""
from __future__ import annotations

import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

DHAKA = timezone(timedelta(hours=6))
OUT = Path(__file__).resolve().parents[1] / "tests" / "scenarios"
ACK = {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}


def cust(cid="C-1", home="Dhaka", avg=30000):
    return {"id": cid, "segment": "SALARIED", "age_band": "26-35", "account_age_days": 1000,
            "last_active_days": 1, "avg_monthly_out": avg, "home_geo": home}


class Night:
    def __init__(self, name, start, accounts, rules, capacity=5, gap_ms=1500):
        self.name, self.t0, self.seq = name, start, 0
        self.sid = f"SC-{name}"
        self.deliveries, self.waves = [], []
        self.add(0, "SESSION_START", ACK, config={
            "night_start": start.isoformat(), "night_end": (start + timedelta(hours=5)).isoformat(),
            "hold_capacity_per_hour": capacity, "gap_timeout_ms": gap_ms,
            "accounts": [{"account_id": a, "customer_id": "C" + a[1:], "balance": b} for a, b in accounts],
            "rules": rules})

    def event(self, minutes, typ, **fields):
        self.seq += 1
        ts = (self.t0 + timedelta(minutes=minutes)).isoformat()
        return {"session_id": self.sid, "seq": self.seq, "type": typ, "ts": ts, "received_at": ts, **fields}

    def add(self, minutes, typ, body, status=200, wave="seq", extra=None, **fields):
        ev = self.event(minutes, typ, **fields)
        d = {"wave": wave, "event": ev, "status": status, "body": body}
        d.update(extra or {})
        self.deliveries.append(d)
        return ev

    def save(self, **meta):
        night = {"night": self.name, "path": "main", "waves": self.waves, **meta, "deliveries": self.deliveries}
        (OUT / f"s_{self.name}.json").write_text(json.dumps(night, indent=1, ensure_ascii=False))


def money(decision, reasons, balance, matched=(), actions=(), facts=None):
    b = {"decision": decision, "reason_codes": list(reasons), "matched_rules": list(matched),
         "actions": list(actions), "balance_after": balance}
    if facts is not None:
        b["facts"] = facts
    return b


def transfer_fields(amount, payee="X-9", rail="NPSB", acct="A-1", cid="C-1"):
    return dict(customer=cust(cid), account_id=acct, amount=amount, rail=rail, device_id="D-1", geo="Dhaka",
                counterparty={"account_id": payee, "bank": "Other Bank", "name": "Payee", "first_seen": None})


def ruleset(version, default=("APPROVE", "NONE"), rules=()):
    return {"version": version, "default": {"decision": default[0], "reason": default[1]}, "rules": list(rules)}


T0 = datetime(2026, 12, 10, 22, 30, tzinfo=DHAKA)


def s_drop():
    n = Night("drop", T0, [("A-1", 50000)], ruleset("D-1"))
    n.add(5, "LOGIN", ACK, customer=cust(), device_id="D-1", geo="Dhaka", success=True)
    n.add(6, "LOGIN", ACK, customer=cust(), device_id="D-1", geo="Dhaka", success=False)
    lost = n.add(7, "SIM_SWAP", {"error": "STALE_SEQ"}, status=409, extra={"send": False}, customer=cust())
    n.add(8, "TRANSFER", money("APPROVE", ["NONE"], 49000), **transfer_fields(1000))
    # the late copy of the lost event: given up >= 4 s ago -> STALE_SEQ, and it changes nothing
    n.deliveries.append({"wave": "seq", "event": lost, "status": 409, "body": {"error": "STALE_SEQ"},
                         "sleep_before_ms": 4000})
    n.add(9, "TRANSFER", money("APPROVE", ["NONE"], 48000), **transfer_fields(1000))
    # duplicate of seq 5 (the transfer) with a different received_at -> identical stored reply
    dup = dict(n.deliveries[4]["event"]); dup["received_at"] = (T0 + timedelta(minutes=20)).isoformat()
    n.deliveries.append({"wave": "seq", "event": dup, "status": 200, "body": n.deliveries[4]["body"]})
    changed = dict(dup); changed["amount"] = 7
    n.deliveries.append({"wave": "seq", "event": changed, "status": 409, "body": {"error": "PAYLOAD_MISMATCH"}})
    n.add(30, "SESSION_END", ACK)
    n.save(note="seq 4 dropped: seq 5 waits ~1.5 s; late seq 4 -> 409 STALE_SEQ")


def s_burst():
    n = Night("burst", T0, [("A-1", 100000)], ruleset("B-1"))
    evs = []
    for i in range(30):                                   # 30 transfers of 5000 from 100000
        approved = i < 20
        bal = 100000 - 5000 * (i + 1) if approved else 0
        body = money("APPROVE", ["NONE"], bal) if approved else money("DECLINE", ["INSUFFICIENT_FUNDS"], 0)
        evs.append(n.add(10 + i * 0.25, "TRANSFER", body, wave="ooo", extra={"block": 0},
                         **transfer_fields(5000, payee=f"X-{i}")))
    order = [e["seq"] for e in evs]
    random.Random(42).shuffle(order)
    n.waves.append({"kind": "ooo", "order": order})
    n.add(30, "SALARY_CREDIT", money("APPROVE", ["NONE"], 1), customer=cust(), account_id="A-1", amount=1,
          source="Employer")
    n.add(40, "SESSION_END", ACK)
    for d in n.deliveries:                                # ts with fractional minutes -> whole seconds
        d["event"]["ts"] = d["event"]["ts"][:19] + "+06:00"
        d["event"]["received_at"] = d["event"]["ts"]
    n.save(stagger_ms=2, note="30 concurrent transfers: exactly 20 APPROVE, 10 INSUFFICIENT_FUNDS")


def s_capacity():
    n = Night("capacity", T0, [("A-1", 100000)], ruleset("C-1", default=("HOLD", "NONE")), capacity=2)
    n.add(40, "TRANSFER", money("HOLD", ["NONE"], 99000), **transfer_fields(1000))           # 23:10
    n.add(50, "TRANSFER", money("HOLD", ["NONE"], 98000), **transfer_fields(1000))           # 23:20
    n.add(70, "TRANSFER", money("APPROVE", ["HOLD_CAPACITY_EXCEEDED"], 97000),               # 23:40 -> over
          **transfer_fields(1000))
    n.add(80, "ANALYST_VERDICT", ACK, ref_seq=2, verdict="FRAUD")                             # capacity never returns
    n.add(85, "TRANSFER", money("APPROVE", ["HOLD_CAPACITY_EXCEEDED"], 97000), **transfer_fields(1000))
    n.add(95, "TRANSFER", money("HOLD", ["NONE"], 96000), **transfer_fields(1000))           # 00:05 new hour
    n.add(100, "SESSION_END", ACK)
    n.save(note="capacity 2 per Dhaka hour; HOLD over capacity -> APPROVE HOLD_CAPACITY_EXCEEDED")


def s_verdict():
    n = Night("verdict", T0, [("A-1", 100000), ("A-2", 0)], ruleset("V-1", default=("HOLD", "NONE")),
              capacity=10)
    n.add(5, "TRANSFER", money("HOLD", ["NONE"], 80000), **transfer_fields(20000, payee="X-BAD"))
    n.add(6, "ANALYST_VERDICT", ACK, ref_seq=2, verdict="FRAUD")             # release -> 100000
    n.add(7, "TRANSFER", money("HOLD", ["NONE"], 93000), **transfer_fields(7000, payee="A-2", rail="INTERNAL"))
    n.add(8, "ANALYST_VERDICT", ACK, ref_seq=4, verdict="LEGIT")             # capture + credit A-2
    n.add(9, "ANALYST_VERDICT", ACK, ref_seq=4, verdict="FRAUD")             # already resolved: no effect
    n.add(10, "ANALYST_VERDICT", ACK, ref_seq=99, verdict="FRAUD")           # future / unknown: no effect
    n.add(11, "SALARY_CREDIT", money("APPROVE", ["NONE"], 7001), customer=cust("C-2"), account_id="A-2",
          amount=1, source="Employer")
    n.add(12, "REMITTANCE_IN", money("APPROVE", ["NONE"], 93500), customer=cust(), account_id="A-1",
          amount=500, source_country="MY")
    n.add(20, "SESSION_END", ACK)
    n.save(note="FRAUD releases, LEGIT captures + credits INTERNAL receiver, repeated/unknown verdicts no-op")


def s_freeze():
    rule = {"id": "R-MULE-01", "priority": 10, "enabled": True,
            "text": "If the bank's analysts have confirmed the payee as a fraudster, decline it as mule "
                    "activity, freeze the account, and don't check any further rules."}
    n = Night("freeze", T0, [("A-1", 100000)], ruleset("F-1", rules=[rule]))
    n.add(5, "TRANSFER", money("APPROVE", ["NONE"], 99900, facts={"counterparty.confirmed_fraud": False}),
          **transfer_fields(100, payee="X-BAD"))
    n.add(6, "ANALYST_VERDICT", ACK, ref_seq=2, verdict="FRAUD")             # approved transfer: payee marked
    n.add(7, "TRANSFER", money("DECLINE", ["MULE_ACTIVITY"], 99900, matched=["R-MULE-01"],
                               actions=[{"type": "FREEZE", "account_id": "A-1"}],
                               facts={"counterparty.confirmed_fraud": True}),
          **transfer_fields(200, payee="X-BAD"))
    n.add(8, "TRANSFER", money("DECLINE", ["ACCOUNT_FROZEN"], 99900), **transfer_fields(50, payee="X-OK"))
    n.add(9, "SALARY_CREDIT", money("APPROVE", ["NONE"], 100900), customer=cust(), account_id="A-1",
          amount=1000, source="Employer")
    n.add(20, "SESSION_END", ACK)
    n.save(note="NEEDS the real compiler + evaluator: confirmed fraud payee -> DECLINE + FREEZE")


if __name__ == "__main__":
    for f in (s_drop, s_burst, s_capacity, s_verdict, s_freeze):
        f()
        print("wrote", f.__name__)
