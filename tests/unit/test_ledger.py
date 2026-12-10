"""R4: ledger + pipeline steps 1-7 and analyst verdicts, with fake engine/features/compiler."""
import hashlib
import json
import time
from datetime import datetime, timedelta, timezone

import pytest

from app.domain.contracts import CompiledRuleset, Event, RuleOutcome
from app.domain.pipeline import DecisionPipeline

DHAKA = timezone(timedelta(hours=6))
T0 = datetime(2026, 12, 10, 22, 30, tzinfo=DHAKA)
CUST = {"id": "C-1", "segment": "GENERAL", "age_band": "26-35", "account_age_days": 100,
        "last_active_days": 1, "avg_monthly_out": 10000, "home_geo": "Dhaka"}


def mk(seq, typ, minutes=None, **raw) -> Event:
    ts = T0 + timedelta(minutes=seq if minutes is None else minutes)
    body = {"session_id": "S", "seq": seq, "type": typ, "ts": ts.isoformat(), **raw}
    return Event("S", seq, typ, ts, int(ts.timestamp()), body,
                 hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest())


def transfer(seq, amount, acct="A-1", payee="X-9", rail="NPSB", minutes=None):
    return mk(seq, "TRANSFER", minutes, customer=CUST, account_id=acct, amount=amount, rail=rail,
              device_id="D-1", geo="Dhaka",
              counterparty={"account_id": payee, "bank": "B", "name": "N", "first_seen": None})


RS = CompiledRuleset("R-1", "APPROVE", "NONE", (), ())


class FakeHandle:
    def __init__(self, rs=RS):
        self.rs = rs

    async def get(self, deadline):
        return self.rs


class FakeCompiler:
    def start_ruleset(self, raw, previous=None):
        return FakeHandle()


class FakeFeatures:
    def facts_for(self, ev, history, ledger):
        return {"account.balance": ledger.available(ev.raw["account_id"])}


class FakeEngine:
    """Returns the queued outcome (or APPROVE/NONE) and records the facts it was given."""
    def __init__(self):
        self.next: RuleOutcome | None = None
        self.seen = []

    def decide(self, rs, facts):
        self.seen.append(facts)
        out, self.next = self.next, None
        return out or RuleOutcome("APPROVE", ["NONE"], [], False, {})


def outcome(decision, reason="ACCOUNT_TAKEOVER", rid="R-X", freeze=False):
    return RuleOutcome(decision, [reason], [rid], freeze, {"f.x": 1})


@pytest.fixture
def env():
    eng = FakeEngine()
    p = DecisionPipeline(FakeFeatures(), eng, FakeCompiler())
    start = mk(1, "SESSION_START", config={
        "hold_capacity_per_hour": 2, "gap_timeout_ms": 1500,
        "accounts": [{"account_id": "A-1", "customer_id": "C-1", "balance": 100000},
                     {"account_id": "A-2", "customer_id": "C-2", "balance": 0}],
        "rules": {"version": "R-1", "default": {"decision": "APPROVE", "reason": "NONE"}, "rules": []}})
    s = p.new_state(start)
    return p, eng, s, start


async def run(p, s, ev):
    r = await p.process(s, ev, time.monotonic() + 7.5)
    assert r.status == 200
    return r.body


async def test_start_acks(env):
    p, _, s, start = env
    r = await p.start(s, start, time.monotonic() + 7.5)
    assert r.body == {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}


async def test_salary_credit_even_when_frozen(env):
    p, _, s, _ = env
    s.accounts["A-1"].frozen = True
    b = await run(p, s, mk(2, "SALARY_CREDIT", customer=CUST, account_id="A-1", amount=5000, source="X"))
    assert (b["decision"], b["reason_codes"], b["balance_after"]) == ("APPROVE", ["NONE"], 105000)
    assert b["matched_rules"] == [] and b["actions"] == [] and "explanation" in b


async def test_frozen_declines(env):
    p, eng, s, _ = env
    s.accounts["A-1"].frozen = True
    b = await run(p, s, transfer(2, 10))
    assert (b["decision"], b["reason_codes"], b["matched_rules"], b["actions"]) == \
        ("DECLINE", ["ACCOUNT_FROZEN"], [], [])
    assert b["balance_after"] == 100000 and eng.seen == []      # rules never reached


async def test_insufficient_funds(env):
    p, eng, s, _ = env
    b = await run(p, s, transfer(2, 100001))
    assert (b["decision"], b["reason_codes"], b["balance_after"]) == ("DECLINE", ["INSUFFICIENT_FUNDS"], 100000)
    assert eng.seen == []


async def test_approve_debits_and_facts_before_effect(env):
    p, eng, s, _ = env
    b = await run(p, s, transfer(2, 30000))
    assert (b["decision"], b["balance_after"]) == ("APPROVE", 70000)
    assert eng.seen[0]["account.balance"] == 100000


async def test_hold_reserves(env):
    p, eng, s, _ = env
    eng.next = outcome("HOLD")
    b = await run(p, s, transfer(2, 15000))
    assert (b["decision"], b["reason_codes"], b["matched_rules"], b["balance_after"], b["facts"]) == \
        ("HOLD", ["ACCOUNT_TAKEOVER"], ["R-X"], 85000, {"f.x": 1})
    assert s.holds[2].status == "OPEN"


async def test_capacity_per_hour(env):
    p, eng, s, _ = env
    for seq in (2, 3):
        eng.next = outcome("HOLD")
        assert (await run(p, s, transfer(seq, 1000, minutes=40)))["decision"] == "HOLD"   # 23:10
    eng.next = outcome("HOLD")
    b = await run(p, s, transfer(4, 1000, minutes=50))                                    # 23:20
    assert (b["decision"], b["reason_codes"], b["matched_rules"]) == \
        ("APPROVE", ["HOLD_CAPACITY_EXCEEDED"], ["R-X"])
    assert b["balance_after"] == 100000 - 3000                    # 2 reserved + 1 debited
    eng.next = outcome("HOLD")
    b = await run(p, s, transfer(5, 1000, minutes=95))            # 00:05 next day -> fresh hour
    assert b["decision"] == "HOLD"


async def test_decline_with_freeze_then_frozen(env):
    p, eng, s, _ = env
    eng.next = outcome("DECLINE", freeze=True)
    b = await run(p, s, transfer(2, 5000))
    assert b["actions"] == [{"type": "FREEZE", "account_id": "A-1"}] and b["balance_after"] == 100000
    assert s.accounts["A-1"].frozen
    b = await run(p, s, transfer(3, 5))
    assert b["reason_codes"] == ["ACCOUNT_FROZEN"]


async def test_decline_without_freeze(env):
    p, eng, s, _ = env
    eng.next = outcome("DECLINE", freeze=False)
    b = await run(p, s, transfer(2, 5000))
    assert b["actions"] == [] and not s.accounts["A-1"].frozen


async def test_fraud_verdict_releases_and_marks_payee(env):
    p, eng, s, _ = env
    eng.next = outcome("HOLD")
    await run(p, s, transfer(2, 20000, payee="X-BAD"))
    assert s.available("A-1") == 80000
    b = await run(p, s, mk(3, "ANALYST_VERDICT", ref_seq=2, verdict="FRAUD"))
    assert b["decision"] == "ACK"
    assert s.available("A-1") == 100000 and s.holds[2].status == "RELEASED"
    assert s.is_confirmed_fraud("X-BAD")
    await run(p, s, mk(4, "ANALYST_VERDICT", ref_seq=2, verdict="FRAUD"))   # repeat: nothing more
    assert s.available("A-1") == 100000


async def test_fraud_on_approved_transfer_marks_payee(env):
    p, _, s, _ = env
    await run(p, s, transfer(2, 100, payee="X-7"))
    await run(p, s, mk(3, "ANALYST_VERDICT", ref_seq=2, verdict="FRAUD"))
    assert s.is_confirmed_fraud("X-7") and s.available("A-1") == 99900


async def test_legit_on_internal_credits_receiver(env):
    p, eng, s, _ = env
    eng.next = outcome("HOLD")
    await run(p, s, transfer(2, 7000, payee="A-2", rail="INTERNAL"))
    assert s.available("A-2") == 0
    await run(p, s, mk(3, "ANALYST_VERDICT", ref_seq=2, verdict="LEGIT"))
    assert s.available("A-2") == 7000 and s.available("A-1") == 93000
    assert s.holds[2].status == "CAPTURED"


async def test_approved_internal_credits_receiver_immediately(env):
    p, _, s, _ = env
    await run(p, s, transfer(2, 500, payee="A-2", rail="INTERNAL"))
    assert s.available("A-2") == 500


async def test_verdict_unknown_seq_noop(env):
    p, _, s, _ = env
    await run(p, s, mk(2, "ANALYST_VERDICT", ref_seq=99, verdict="FRAUD"))
    assert s.available("A-1") == 100000 and not s.fraud_payees


async def test_history_and_by_seq(env):
    p, _, s, _ = env
    for ev in (mk(2, "LOGIN", customer=CUST, device_id="D", geo="G", success=False), transfer(3, 1),
               mk(4, "SESSION_END")):
        await run(p, s, ev)
    assert [e.seq for e in s.history] == [2, 3, 4] and set(s.by_seq) == {2, 3, 4}


async def test_rules_update_swaps_handle(env):
    p, _, s, _ = env
    old = s.ruleset
    b = await run(p, s, mk(2, "RULES_UPDATE", rules={"version": "R-2", "default": {}, "rules": []}))
    assert b["decision"] == "ACK" and s.ruleset is not old


async def test_safe_fallback_money(env):
    p, _, s, _ = env
    r = p.safe_fallback(s, transfer(2, 10))
    assert r.body["decision"] == "APPROVE" and r.body["balance_after"] == 100000


async def test_slow_ruleset_stops_before_deadline(env):
    """A ruleset still compiling at the deadline: the pipeline answers (with the fallback ruleset) before
    the request deadline, so the stored reply is the one returned."""
    import asyncio

    p, eng, s, _ = env

    class SlowHandle:
        async def get(self, deadline):
            await asyncio.sleep(max(0.0, deadline - time.monotonic()))
            return RS

    s.ruleset = SlowHandle()
    t = time.monotonic()
    r = await p.process(s, transfer(2, 100), t + 1.0)
    assert r.status == 200 and r.body["decision"] == "APPROVE"
    assert time.monotonic() - t < 1.0 - 0.3
