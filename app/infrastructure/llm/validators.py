"""Deterministic checks on a compiled rule (PLAN Appendix E). Each returns readable error strings."""
from __future__ import annotations

import re

from app.domain.jtypes import jtype
from app.domain.rules.catalog import (DECISIONS, ENUMS, FEATURE_SPECS, OPS, REASONS, is_known)

_TEMPLATE = re.compile(r"^f\.(failed_logins|out_count|out_sum|out_cnt|card_count|card_cnt|card_txn|card_max|"
                       r"cash_count|cash_max|cashouts|bills|card|senders|payers|cp_senders|senders_to_cp|"
                       r"cust_amt|dev_big|dev_fail|dev_people|devices|failed|small_card|tr_max|agents|out_new_sum)_\d+m$")


def canonical(x):
    """Whole floats -> ints, recursively; is_missing value -> None."""
    if isinstance(x, float) and x.is_integer():
        return int(x)
    if isinstance(x, list):
        return [canonical(i) for i in x]
    if isinstance(x, dict):
        d = {k: canonical(v) for k, v in x.items()}
        if d.get("op") == "is_missing":
            d["value"] = None
        return d
    return x


def fact_allowed(f: str) -> bool:
    return is_known(f) or f.startswith("undefined.") or bool(_TEMPLATE.match(f))


def _leaves(c, depth=1, errs=None, out=None):
    errs = [] if errs is None else errs
    out = [] if out is None else out
    if not isinstance(c, dict):
        errs.append(f"condition must be an object, got {c!r}"); return errs, out
    if depth > 6:
        errs.append("condition nested too deep"); return errs, out
    keys = set(c)
    if keys & {"all", "any"}:
        k = "all" if "all" in c else "any"
        if not isinstance(c[k], list):
            errs.append(f'"{k}" must be a list')
        else:
            for ch in c[k]:
                _leaves(ch, depth + 1, errs, out)
    elif "not" in c:
        _leaves(c["not"], depth + 1, errs, out)
    elif "fact" in c:
        if not isinstance(c["fact"], str):
            errs.append("fact must be a string")
        elif c.get("op") not in OPS:
            errs.append(f'unknown op {c.get("op")!r} for {c["fact"]}')
        elif "value" not in c and c.get("op") != "is_missing":
            errs.append(f'leaf on {c["fact"]} has no value')
        else:
            out.append(c)
    else:
        errs.append(f"unrecognised condition {c!r}")
    return errs, out


def _numbers_in(text: str) -> set[int]:
    return {int(m) for m in re.findall(r"(?<![\w.])-?\d+", text)}


def _quoted_in(text: str) -> set[str]:
    return set(re.findall(r'"([^"]*)"', text)) | set(re.findall(r"“([^”]*)”", text))


def validate(rule: dict, text: str) -> list[str]:
    errs: list[str] = []
    if not isinstance(rule, dict) or "when" not in rule:
        return ['output must be an object with "when", "decision", "reason", "freeze", "stop"']
    shape_errs, leaves = _leaves(rule["when"])
    errs += shape_errs
    nums, quoted = _numbers_in(text), _quoted_in(text)
    for lf in leaves:
        f, op, v = lf["fact"], lf["op"], lf.get("value")
        if not fact_allowed(f):
            errs.append(f'"{f}" is not a keyword of the table; use the exact keyword, or "undefined.<name>" '
                        f"if the table does not define what the text says")
            continue
        spec = FEATURE_SPECS.get(f)
        if spec and spec[4] is not None and not re.search(rf"\b{spec[4]}\s*minute", text):
            errs.append(f'"{f}" has a {spec[4]}-minute window but the text never says "{spec[4]} minutes"; '
                        f"pick the feature whose window matches the text, or undefined.<name>")
        if op in ("gt", "gte", "lt", "lte") and jtype(v) != "int":
            errs.append(f"{op} on {f} needs an integer value, got {v!r}")
        if op in ("in", "not_in", "contains_any") and not isinstance(v, list):
            errs.append(f"{op} on {f} needs a list value")
        if op == "contains_any" and isinstance(v, list) and not all(isinstance(x, str) for x in v):
            errs.append(f"contains_any on {f} needs a list of strings")
        vals = v if isinstance(v, list) else [v]
        for x in vals:
            if jtype(x) == "int" and x not in nums:
                errs.append(f"the number {x} on {f} does not appear in the text; copy numbers exactly")
            if jtype(x) == "float":
                errs.append(f"the value {x} on {f} must be a whole number")
            if jtype(x) == "str":
                if f in ENUMS:
                    if x not in ENUMS[f] and x not in quoted:
                        errs.append(f'"{x}" is not a valid value of {f}; valid: {ENUMS[f]}')
                elif x not in quoted:
                    errs.append(f'the string "{x}" on {f} is not quoted verbatim in the text; copy quoted text exactly')
    if rule.get("decision") not in DECISIONS:
        errs.append(f'decision must be one of {list(DECISIONS)}')
    if rule.get("reason") not in REASONS:
        errs.append(f'reason must be one of {list(REASONS)}')
    if not isinstance(rule.get("freeze"), bool):
        errs.append("freeze must be true or false")
    elif rule.get("freeze") and rule.get("decision") != "DECLINE":
        errs.append("freeze can only be true on a DECLINE rule")
    if not isinstance(rule.get("stop"), bool):
        errs.append("stop must be true or false")
    return errs
