"""Deterministic explanation text (PLAN D7). Not scored; never an LLM."""
from __future__ import annotations

from typing import Any

_SYSTEM = {
    "ACCOUNT_FROZEN": "the source account is frozen",
    "INSUFFICIENT_FUNDS": "the available balance is lower than the amount",
    "HOLD_CAPACITY_EXCEEDED": "the rules said HOLD but this hour's analyst capacity is used up",
}


def _fmt(v: Any) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, str):
        return f'"{v}"'
    return str(v)


def explain(ev, decision, reasons, matched, facts) -> str:
    reasons = list(reasons or [])
    etype = getattr(ev, "type", None)
    if etype in ("SALARY_CREDIT", "REMITTANCE_IN"):
        return f"APPROVE: money coming in ({etype}) is always credited."
    sys = [c for c in reasons if c in _SYSTEM]
    if sys and not matched:
        return f"{decision}: {_SYSTEM[sys[0]]}."
    if matched:
        head = f"{decision} by {', '.join(matched)} ({', '.join(reasons)})"
        if sys:
            head += f"; {_SYSTEM[sys[0]]}"
    else:
        head = f"{decision}: no rule matched, ruleset default ({', '.join(reasons) or 'NONE'})"
    if facts:
        head += "; facts: " + ", ".join(f"{k}={_fmt(v) if not isinstance(v, str) else v}" for k, v in facts.items())
    return head + "."
