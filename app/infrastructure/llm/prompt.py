"""System prompt and few-shots. The keyword catalog is generated from catalog.py."""
from __future__ import annotations

import json
import os

from app.domain.rules.catalog import catalog_text

PROMPT_VERSION = os.getenv("PROMPT_VERSION", "1")

_HEAD = """You compile one fraud rule, written in English by a bank's risk desk, into exact JSON.
Return ONLY a JSON object: {"when": <condition>, "decision": "APPROVE|HOLD|DECLINE",
 "reason": "ACCOUNT_TAKEOVER|MULE_ACTIVITY|SOCIAL_ENGINEERING_SCAM|CARD_TESTING|DORMANT_REACTIVATION|NONE",
 "freeze": true|false, "stop": true|false}
<condition> = {"fact": <keyword>, "op": <op>, "value": <json>} | {"all": [..]} | {"any": [..]} | {"not": <condition>}
ops: eq neq gt gte lt lte in not_in contains_any is_missing

KEYWORDS (keyword | type | meaning). Every phrase of the text names exactly one keyword by its meaning:
"""

_RULES = """
HOW THE DESK SPEAKS (follow strictly):
- "X or more"/"at least X" -> gte; "X or less"/"no more than X" -> lte; "more than X" -> gt; "less than X" -> lt.
- "N minutes ago or less" about a past event -> the matching f.mins_since_* feature with lte N.
- "is not equal to"/"is something other than" -> neq. "it is not the case that ..." -> {"not": ...} over that whole group.
- "is missing or null" -> is_missing (value null). "is one of" -> in; "is none of" -> not_in (also for one element).
- "contains any of these, ignoring case: ..." -> contains_any with the quoted strings.
- "both A and B" / "all of these" / "three things: ..." / "A, and B" -> all.  "either A or B" / "any one of these" -> any.
- "one of an empty list of values, which is never true" -> in []. "all of an empty list of conditions are met,
  which is always true" -> {"all": []}. "any one of an empty list of conditions, which is never true" -> {"any": []}.
- Numbers: copy the digits exactly as ints. Quoted text: copy EXACTLY (case, spaces, Bangla) as JSON strings.
- Booleans: true/false. "the number 1" -> 1 (int). "the string \\"7000\\"" -> "7000". Keep a type mismatch as written; never fix it.
- Plain words for published enum values map to the exact enum: "sent by RTGS" -> event.rail eq "RTGS";
  "elderly customers" -> event.customer.segment eq "ELDERLY"; "aged 60 or more" -> event.customer.age_band eq "60+".
- "it's a transfer to a payee they have never paid before" -> counterparty.is_new eq true (do NOT add an event.type check).
- FEATURE CHOICE: pick the feature whose event kinds, key, measure, filter, window AND current-event rule all match the
  text. The window decides the name: failed logins in 25 minutes is f.failed_25m, outgoing payment count in 60 minutes
  is f.out_cnt_60m. If NO listed feature matches (a window the table does not have, or a measure it does not define,
  e.g. a risk score), output fact "undefined.<short_name>" — never round to a listed window.
- Outcome words: approve/hold/decline; "as an account takeover", "as mule activity", "as a social engineering scam",
  "as card testing", "as a dormant reactivation", "with no fraud reason"; "freeze the account" -> freeze true;
  "don't check any further rules" -> stop true; "keep checking the rest" -> stop false.
- Encode every part of the condition and nothing else. Do not add event-type checks the text does not say.
"""

FEW_SHOTS = [
    ("If the customer's SIM was swapped 60 minutes ago or less, and it's a transfer to a payee they have never paid before, and on top of both of those either the amount is 50000 Taka or more or the account has already sent 1 or more outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 10 minutes before this one, then decline it as an account takeover, freeze the account, and don't check any further rules.",
     {"when": {"all": [{"fact": "f.mins_since_sim_swap", "op": "lte", "value": 60},
                       {"fact": "counterparty.is_new", "op": "eq", "value": True},
                       {"any": [{"fact": "event.amount", "op": "gte", "value": 50000},
                                {"fact": "f.out_count_10m", "op": "gte", "value": 1}]}]},
      "decision": "DECLINE", "reason": "ACCOUNT_TAKEOVER", "freeze": True, "stop": True}),
    ("If the customer has failed to log in 2 or more times in the 45 minutes before this event, and their SIM was swapped 60 minutes ago or less, hold it for the analysts as an account takeover, and keep checking the rest.",
     {"when": {"all": [{"fact": "f.failed_logins_45m", "op": "gte", "value": 2},
                       {"fact": "f.mins_since_sim_swap", "op": "lte", "value": 60}]},
      "decision": "HOLD", "reason": "ACCOUNT_TAKEOVER", "freeze": False, "stop": False}),
    ("Decline it as a social engineering scam and keep checking the rest if whether the payee is new equals the number 1.",
     {"when": {"fact": "counterparty.is_new", "op": "eq", "value": 1},
      "decision": "DECLINE", "reason": "SOCIAL_ENGINEERING_SCAM", "freeze": False, "stop": False}),
    ("Hold it for the analysts as mule activity and keep checking the rest when either the number of different accounts that sent transfers to the same payee account in the 15 minutes before this event, the current transfer also counting, is at least 3, or the customer's risk score is more than 70.",
     {"when": {"any": [{"fact": "f.senders_15m", "op": "gte", "value": 3},
                       {"fact": "undefined.risk_score", "op": "gt", "value": 70}]},
      "decision": "HOLD", "reason": "MULE_ACTIVITY", "freeze": False, "stop": False}),
    ("If both the memo contains any of these, ignoring case: \"lottery\", \"প্রাইজ\", and it is not the case that the customer is an elderly customer, decline it as a social engineering scam, freeze the account, and don't check any further rules.",
     {"when": {"all": [{"fact": "event.memo", "op": "contains_any", "value": ["lottery", "প্রাইজ"]},
                       {"not": {"fact": "event.customer.segment", "op": "eq", "value": "ELDERLY"}}]},
      "decision": "DECLINE", "reason": "SOCIAL_ENGINEERING_SCAM", "freeze": True, "stop": True}),
    ("Approve it with no fraud reason and keep checking the rest if the number of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from the same account in the 12 minutes before this one is 2 or more.",
     {"when": {"fact": "undefined.out_count_12m", "op": "gte", "value": 2},
      "decision": "APPROVE", "reason": "NONE", "freeze": False, "stop": False}),
]


def system_prompt() -> str:
    shots = "\n\n".join(f"TEXT: {t}\nJSON: {json.dumps(j, ensure_ascii=False)}" for t, j in FEW_SHOTS)
    return _HEAD + catalog_text() + "\n" + _RULES + "\nEXAMPLES:\n" + shots


def user_prompt(text: str) -> str:
    return f"TEXT: {text}\nJSON:"


def repair_prompt(text: str, bad: dict, errors: list[str]) -> str:
    return (f"TEXT: {text}\nYour previous JSON was:\n{json.dumps(bad, ensure_ascii=False)}\n"
            f"It has these problems:\n- " + "\n- ".join(errors) + "\nReturn the corrected JSON only.\nJSON:")
