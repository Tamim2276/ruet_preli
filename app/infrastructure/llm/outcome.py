"""Deterministic outcome parsing (PLAN Appendix E). None means 'not certain'."""
from __future__ import annotations

import re

DEC = [("APPROVE", r"\bapprov(e|ed|es|ing)\b"), ("HOLD", r"\b(hold|holds|held|holding)\b"),
       ("DECLINE", r"\bdeclin(e|ed|es|ing)\b")]
RSN = [("ACCOUNT_TAKEOVER", r"\baccount takeover\b"), ("MULE_ACTIVITY", r"\bmule activity\b"),
       ("SOCIAL_ENGINEERING_SCAM", r"\bsocial engineering scam\b"), ("CARD_TESTING", r"\bcard testing\b"),
       ("DORMANT_REACTIVATION", r"\bdormant reactivation\b"), ("NONE", r"\bno fraud reason\b")]


def _clean(text: str) -> str:
    t = re.sub(r'"[^"]*"|“[^”]*”', " ", text)                 # quoted values never carry the outcome
    return t.replace("’", "'").replace("‘", "'").lower()


def parse_outcome(text: str) -> dict:
    t = _clean(text)
    decs = {d for d, p in DEC if re.search(p, t)}
    rsns = {r for r, p in RSN if re.search(p, t)}
    freeze = bool(re.search(r"\bfreez(e|es|ing)\b[^.]*?\baccount\b|\baccount\b[^.]*?\bfrozen\b", t))
    stop_yes = re.search(r"\b(don't|do not|dont)\s+check\s+any\s+further\s+rules?\b", t)
    stop_no = re.search(r"\bkeep\s+checking\s+the\s+rest\b", t)
    stop = True if stop_yes and not stop_no else False if stop_no and not stop_yes else None
    return {"decision": next(iter(decs)) if len(decs) == 1 else None,
            "reason": next(iter(rsns)) if len(rsns) == 1 else None,
            "freeze": freeze, "stop": stop}
