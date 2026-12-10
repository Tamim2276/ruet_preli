"""DecisionPipeline: PS §10.2 steps 1-7, analyst verdicts, RULES_UPDATE (PLAN §4.6, Appendix F).

Injected collaborators (teammates' code, or fakes in tests):
  features.facts_for(ev, history, ledger) -> FactSource          (Arif)
  engine.decide(compiled_ruleset, facts) -> RuleOutcome            (Alif)
  compiler.start_ruleset(raw_rules, previous) -> RulesetHandle     (Alif)
      RulesetHandle: async get(deadline: float) -> CompiledRuleset
      (a failed RULES_UPDATE compile must resolve to `previous`'s ruleset)
  explain(ev, decision, reasons, matched, facts) -> str            (Alif; template default below)
"""
from __future__ import annotations

import logging
import time
from datetime import timedelta, timezone
from typing import Any, Callable

from app.api.replies import ACK, Reply

from .contracts import MONEY_IN, MONEY_OUT, CompiledRuleset, Event, RuleOutcome
from .ledger import Hold, SessionState

log = logging.getLogger("pipeline")
DHAKA = timezone(timedelta(hours=6))
START_COMPILE_BUDGET_S = 6.0
# Stop waiting for a compiling ruleset this long before the request deadline, so the pipeline's own
# answer (stored for duplicates) is always the one returned, never the actor's timeout fallback.
RULES_WAIT_MARGIN_S = 0.5


def default_explain(ev: Event, decision: str, reasons: list, matched: list, facts: dict | None) -> str:
    by = f" by {', '.join(matched)}" if matched else ""
    fx = ""
    if facts:
        fx = "; facts: " + ", ".join(f"{k}={_fmt(v)}" for k, v in facts.items())
    return f"{decision}{by} ({', '.join(reasons)}){fx}."


def _fmt(v: Any) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v)


def default_only(raw_rules: dict | None) -> CompiledRuleset:
    d = (raw_rules or {}).get("default") or {}
    return CompiledRuleset(version=str((raw_rules or {}).get("version", "")),
                           default_decision=d.get("decision", "APPROVE"),
                           default_reason=d.get("reason", "NONE"), rules=(), fact_keywords=())


class DecisionPipeline:
    def __init__(self, features, engine, compiler, explain: Callable = default_explain):
        self.features, self.engine, self.compiler, self.explain = features, engine, compiler, explain

    # ---- session lifecycle (used by SessionRegistry) ---------------------------------------
    def new_state(self, ev: Event) -> SessionState:
        return SessionState.from_start(ev)

    async def start(self, s: SessionState, ev: Event, deadline: float) -> Reply:
        try:
            s.ruleset = self.compiler.start_ruleset(s.raw_ruleset, previous=None)
            await s.ruleset.get(min(deadline, time.monotonic() + START_COMPILE_BUDGET_S))
        except Exception:
            log.exception("start compile failed session=%s", s.session_id)
        s.history.append(ev)
        s.by_seq[ev.seq] = ev
        return Reply.ok(ACK())                              # never 422 (PLAN D4)

    # ---- every event after SESSION_START, in seq order ---------------------------------------
    async def process(self, s: SessionState, ev: Event, deadline: float) -> Reply:
        t = ev.type
        try:
            if t == "RULES_UPDATE":
                raw = ev.raw["rules"]
                try:
                    s.ruleset = self.compiler.start_ruleset(raw, previous=s.ruleset)
                    s.raw_ruleset = raw
                except Exception:
                    log.exception("rules update compile failed session=%s seq=%s", s.session_id, ev.seq)
                return Reply.ok(ACK())
            if t == "ANALYST_VERDICT":
                self._verdict(s, ev)
                return Reply.ok(ACK())
            if t in MONEY_IN or t in MONEY_OUT:
                return await self._money(s, ev, deadline)
            return Reply.ok(ACK())
        finally:
            s.history.append(ev)                            # every processed event is history
            s.by_seq[ev.seq] = ev

    def safe_fallback(self, s: SessionState, ev: Event) -> Reply:
        """Last resort after a crash: no state change. Logged loudly by the caller."""
        if ev.type in MONEY_IN or ev.type in MONEY_OUT:
            acct = s.accounts.get(ev.raw.get("account_id"))
            bal = acct.available if acct else None
            return Reply.ok({"decision": "APPROVE", "reason_codes": ["NONE"], "matched_rules": [],
                             "actions": [], "balance_after": bal, "facts": {},
                             "explanation": "APPROVE (fallback after internal error)."})
        return Reply.ok(ACK())

    # ---- money ------------------------------------------------------------------------------
    async def _ruleset(self, s: SessionState, deadline: float) -> CompiledRuleset:
        try:
            if s.ruleset is not None:
                rs = await s.ruleset.get(deadline - RULES_WAIT_MARGIN_S)
                if rs is not None:
                    return rs
        except Exception:
            log.exception("ruleset unavailable session=%s", s.session_id)
        return default_only(s.raw_ruleset)

    async def _money(self, s: SessionState, ev: Event, deadline: float) -> Reply:
        r = ev.raw
        acct = s.accounts[r["account_id"]]
        amt = r["amount"]
        if ev.type in MONEY_IN:                                          # step 1
            acct.available += amt
            return self._reply(ev, "APPROVE", ["NONE"], [], [], acct.available, None)
        if acct.frozen:                                                  # step 2
            return self._reply(ev, "DECLINE", ["ACCOUNT_FROZEN"], [], [], acct.available, None)
        if acct.available < amt:                                         # step 3
            return self._reply(ev, "DECLINE", ["INSUFFICIENT_FUNDS"], [], [], acct.available, None)

        rs = await self._ruleset(s, deadline)                            # step 4
        facts = self.features.facts_for(ev, s.history, s)                # balance BEFORE any effect
        out: RuleOutcome = self.engine.decide(rs, facts)
        decision, reasons = out.decision, list(out.reason_codes)

        if decision == "HOLD":                                           # step 5
            bucket = ev.ts.astimezone(DHAKA).strftime("%Y-%m-%dT%H")
            if s.holds_used[bucket] >= s.capacity:
                decision, reasons = "APPROVE", ["HOLD_CAPACITY_EXCEEDED"]
            else:
                s.holds_used[bucket] += 1

        actions: list = []
        if decision == "DECLINE" and out.freeze:                         # step 6
            acct.frozen = True
            actions = [{"type": "FREEZE", "account_id": acct.id}]

        payee = None                                                     # step 7
        if ev.type == "TRANSFER" and r.get("rail") == "INTERNAL":
            payee = r["counterparty"]["account_id"]
        if decision == "APPROVE":
            acct.available -= amt
            if payee in s.accounts:
                s.accounts[payee].available += amt
        elif decision == "HOLD":
            acct.available -= amt
            s.holds[ev.seq] = Hold(acct.id, amt, payee)
        return self._reply(ev, decision, reasons, list(out.matched_rules), actions, acct.available,
                           dict(out.facts))

    # ---- analyst verdicts (PS §10.4, PLAN D8) -----------------------------------------------
    def _verdict(self, s: SessionState, ev: Event) -> None:
        ref, verdict = ev.raw["ref_seq"], ev.raw["verdict"]
        h = s.holds.get(ref)
        if h is not None and h.status == "OPEN":
            if verdict == "FRAUD":
                s.accounts[h.account_id].available += h.amount
                h.status = "RELEASED"
            elif verdict == "LEGIT":
                h.status = "CAPTURED"
                if h.internal_payee in s.accounts:
                    s.accounts[h.internal_payee].available += h.amount
        if verdict == "FRAUD":
            past = s.by_seq.get(ref)
            if past is not None and past.type == "TRANSFER":
                s.fraud_payees.add(past.raw["counterparty"]["account_id"])

    def _reply(self, ev, decision, reasons, matched, actions, balance, facts) -> Reply:
        body = {"decision": decision, "reason_codes": reasons, "matched_rules": matched,
                "actions": actions, "balance_after": balance}
        if facts is not None:
            body["facts"] = facts
        try:
            body["explanation"] = self.explain(ev, decision, reasons, matched, facts)
        except Exception:
            body["explanation"] = default_explain(ev, decision, reasons, matched, facts)
        return Reply.ok(body)
