"""Rule evaluator: strict operators (Rule Language §1.3-1.4), priority/id order, stop, combine (PLAN Appendix B)."""
from __future__ import annotations

import os
import unicodedata

from app.domain.contracts import MISSING, CompiledRuleset, RuleOutcome
from app.domain.jtypes import jtype

from .catalog import facts_read, is_reportable
from .combiner import Combiner


def _nfc_lower(s: str) -> str:
    return unicodedata.normalize("NFC", s).lower()


def leaf(f, op, v) -> bool:
    if op == "is_missing":
        return f is MISSING or f is None
    if f is MISSING or f is None:
        return False                                    # includes neq and not_in
    ft = jtype(f)
    if op in ("eq", "neq"):
        if ft in ("other", None) or jtype(v) != ft:
            return False
        return (f == v) if op == "eq" else (f != v)
    if op in ("gt", "gte", "lt", "lte"):
        if ft != "int" or jtype(v) != "int":
            return False
        return {"gt": f > v, "gte": f >= v, "lt": f < v, "lte": f <= v}[op]
    if op in ("in", "not_in"):
        if not isinstance(v, list):
            return False
        hit = any(jtype(x) == ft and x == f for x in v)
        return hit if op == "in" else not hit
    if op == "contains_any":
        if ft != "str" or not isinstance(v, list):
            return False
        s = _nfc_lower(f)
        return any(isinstance(x, str) and _nfc_lower(x) in s for x in v)
    return False


def evaluate(c, facts) -> bool:
    if not isinstance(c, dict):
        return False
    if "all" in c:
        return all(evaluate(x, facts) for x in (c["all"] or []))
    if "any" in c:
        return any(evaluate(x, facts) for x in (c["any"] or []))
    if "not" in c:
        return not evaluate(c["not"], facts)
    return leaf(facts.get(c.get("fact")), c.get("op"), c.get("value"))


def ruleset_fact_keywords(rules) -> tuple[str, ...]:
    out: list[str] = []
    for r in rules:
        for f in facts_read(r.when):
            if is_reportable(f) and f not in out:
                out.append(f)
    return tuple(out)


class Evaluator:
    def __init__(self, combine: str | None = None):
        self.combiner = Combiner(combine or os.getenv("COMBINE", "severity"))

    def decide(self, rs: CompiledRuleset, facts) -> RuleOutcome:
        rules = sorted(rs.rules, key=lambda r: (r.priority, r.id))
        matched = []
        for r in rules:
            if evaluate(r.when, facts):
                matched.append(r)
                if r.stop:
                    break
        decision, reasons, freeze = self.combiner.combine(matched, rs.default_decision, rs.default_reason)
        keys = rs.fact_keywords or ruleset_fact_keywords(rules)
        out_facts = {}
        for k in keys:                                   # D6: every fact of every enabled rule, no short-circuit
            if not is_reportable(k):
                continue
            v = facts.get(k)
            out_facts[k] = None if v is MISSING else v
        return RuleOutcome(decision, reasons, [r.id for r in matched], freeze, out_facts)
