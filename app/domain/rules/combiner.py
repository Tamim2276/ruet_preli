"""D1: how several matched rules combine. One switch: COMBINE=severity|first."""
from __future__ import annotations

from app.domain.contracts import SEVERITY


def _dedupe(xs):
    seen, out = set(), []
    for x in xs:
        if x not in seen:
            seen.add(x); out.append(x)
    return out


class Combiner:
    def __init__(self, strategy: str = "severity"):
        self.strategy = strategy if strategy in ("severity", "first") else "severity"

    def combine(self, matched, default_decision: str, default_reason: str):
        """matched: CompiledRules in evaluation order -> (decision, reason_codes, freeze)."""
        if not matched:
            return default_decision, [default_reason], False
        if self.strategy == "first":
            decision = matched[0].decision
        else:
            decision = max((r.decision for r in matched), key=SEVERITY.__getitem__)
        # Organizer clarification: reasons only from matched rules whose decision is the winning decision.
        reasons = _dedupe([r.reason for r in matched
                           if r.decision == decision and r.reason != "NONE"]) or ["NONE"]
        freeze = any(r.decision == "DECLINE" and r.freeze for r in matched)
        return decision, reasons, freeze
