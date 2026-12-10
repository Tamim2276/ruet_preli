"""Single source of truth for the Rule Language keyword table (Rule Language §2)."""
from __future__ import annotations

OUT_TYPES = ("TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY")

ENUMS = {
    "event.type": ["ANALYST_VERDICT", "BENEFICIARY_ADD", "BILL_PAY", "CARD_TXN", "DEVICE_CHANGE", "LOGIN",
                   "MFS_CASHOUT", "PASSWORD_RESET", "REMITTANCE_IN", "RULES_UPDATE", "SALARY_CREDIT",
                   "SESSION_END", "SESSION_START", "SIM_SWAP", "TRANSFER"],
    "event.rail": ["NPSB", "BEFTN", "RTGS", "INTERNAL"],
    "event.customer.segment": ["STUDENT", "SALARIED", "BUSINESS", "ELDERLY", "EXPAT_FAMILY", "GENERAL"],
    "event.customer.age_band": ["18-25", "26-35", "36-45", "46-59", "60+"],
    "event.entry_mode": ["ONLINE", "POS"],
    "event.verdict": ["FRAUD", "LEGIT"],
}

EVENT_FIELDS = {
    "event.type": "The event type, one of the event types.",
    "event.amount": "The amount in whole Taka (money events).",
    "event.account_id": "The customer's own account at the bank (money events).",
    "event.customer.id": "The customer.",
    "event.customer.segment": "The customer's segment: STUDENT, SALARIED, BUSINESS, ELDERLY, EXPAT_FAMILY or GENERAL.",
    "event.customer.age_band": "The customer's age band: 18-25, 26-35, 36-45, 46-59 or 60+.",
    "event.customer.account_age_days": "Days since the customer's account was opened.",
    "event.customer.last_active_days": "Days since the customer was last active before tonight.",
    "event.customer.avg_monthly_out": "The customer's average monthly outgoing amount in Taka.",
    "event.customer.home_geo": "The customer's usual city or district.",
    "event.geo": "Where this event was made (transfer, MFS cash-out, login).",
    "event.device_id": "The device used (transfer, login, password reset).",
    "event.rail": "The transfer rail: NPSB, BEFTN, RTGS or INTERNAL.",
    "event.memo": "Free text the customer wrote on a transfer or MFS cash-out; may be absent or null.",
    "event.counterparty.account_id": "The payee's account (transfer).",
    "event.counterparty.bank": "The payee's bank (transfer).",
    "event.counterparty.name": "The payee's name (transfer).",
    "event.counterparty.first_seen": "The date this customer first paid this payee, or null if never (transfer).",
    "event.agent_id": "The MFS agent who paid the cash out.",
    "event.card_id": "The card used (card payment).",
    "event.merchant.id": "The merchant (card payment).",
    "event.merchant.category": "What the merchant sells, e.g. GROCERY (card payment).",
    "event.merchant.country": "The merchant's country, e.g. BD (card payment).",
    "event.entry_mode": "How the card was used: ONLINE or POS.",
    "event.biller_category": "What kind of bill, e.g. ELECTRICITY (bill payment).",
    "event.source": "Who paid the salary (salary credit).",
    "event.source_country": "Where the remittance came from (incoming remittance).",
    "event.success": "Whether the login worked (login).",
    "event.old_device_id": "The device before the change (device change).",
    "event.new_device_id": "The device after the change (device change).",
    "event.method": "How the password was reset, e.g. SMS_OTP or CALL_CENTER (password reset).",
    "event.beneficiary.account_id": "The account saved as a payee (beneficiary add).",
    "event.beneficiary.bank": "The saved payee's bank (beneficiary add).",
    "event.beneficiary.name": "The saved payee's name (beneficiary add).",
    "event.ref_seq": "The seq of the earlier event the verdict is about (analyst verdict).",
    "event.verdict": "FRAUD or LEGIT (analyst verdict).",
}

BUILTINS = {
    "account.balance": ("int", "What the customer could still spend from account_id just before this event. Money-out events only."),
    "txn.hour": ("int", "The hour a clock in Dhaka showed when the event happened, 0-23. Money-out events only."),
    "txn.geo_is_home": ("bool", "Whether geo is exactly customer.home_geo. Money-out events that carry a geo; missing on the others."),
    "txn.amount_pct_of_monthly_avg": ("int", "floor(amount x 100 / max(1, avg_monthly_out)). Money-out events only."),
    "counterparty.is_new": ("bool", "Whether this is a transfer to a payee this customer has never paid before: first_seen is null. Transfers only."),
    "counterparty.first_seen_days": ("int", "How many days ago, counted on a calendar in Dhaka, the customer first paid this payee. Missing if first_seen is null. Transfers only."),
    "counterparty.confirmed_fraud": ("bool", "Whether the bank's analysts have confirmed this payee as a fraudster (a FRAUD verdict on an earlier transfer to it). Transfers only."),
    "counterparty.mins_since_beneficiary_add": ("int", "Full minutes that had passed, when this event happened, since this customer last added this payee as a beneficiary (beneficiary.account_id equal to counterparty.account_id). Missing if never. Transfers only."),
}

_PLAIN = {"TRANSFER": "transfers", "MFS_CASHOUT": "MFS cash-outs", "CARD_TXN": "card payments", "BILL_PAY": "bill payments",
          "LOGIN": "logins", "DEVICE_CHANGE": "device changes", "SIM_SWAP": "SIM swaps", "PASSWORD_RESET": "password resets"}
_KEYS = {"account_id": "the same account (account_id)", "card_id": "the same card (card_id)",
         "customer.id": "the same customer (customer.id)", "device_id": "the same device (device_id)",
         "counterparty.account_id": "the same payee account (counterparty.account_id)"}

# name: (types, key, agg, field, window, include_current, filter_text)
_F = {
    "f.agents_90m": (("MFS_CASHOUT",), "account_id", "distinct", "event.agent_id", 90, True, None),
    "f.bills_20m": (("BILL_PAY",), "account_id", "count", None, 20, False, None),
    "f.card_30m": (("CARD_TXN",), "card_id", "count", None, 30, False, None),
    "f.card_cnt_5m": (("CARD_TXN",), "card_id", "count", None, 5, False, None),
    "f.card_count_10m": (("CARD_TXN",), "card_id", "count", None, 10, False, None),
    "f.card_max_120m": (("CARD_TXN",), "card_id", "max", "event.amount", 120, True, None),
    "f.card_max_30m": (("CARD_TXN",), "card_id", "max", "event.amount", 30, False, None),
    "f.card_txn_15m": (("CARD_TXN",), "card_id", "count", None, 15, False, None),
    "f.cash_count_60m": (("MFS_CASHOUT",), "customer.id", "count", None, 60, False, None),
    "f.cash_max_45m": (("MFS_CASHOUT",), "account_id", "max", "event.amount", 45, False, None),
    "f.cashouts_10m": (("MFS_CASHOUT",), "account_id", "count", None, 10, False, None),
    "f.cp_senders_30m": (("TRANSFER",), "counterparty.account_id", "distinct", "event.account_id", 30, True, None),
    "f.cust_amt_60m": (("TRANSFER", "LOGIN"), "customer.id", "sum", "event.amount", 60, False, None),
    "f.dev_big_60m": (("TRANSFER", "MFS_CASHOUT"), "device_id", "count", None, 60, False, "whose event.amount is at least 10000"),
    "f.dev_fail_30m": (("LOGIN",), "device_id", "count", None, 30, False, "whose event.success equals false"),
    "f.dev_people_60m": (("LOGIN", "TRANSFER"), "device_id", "distinct", "event.customer.id", 60, False, None),
    "f.devices_60m": (("LOGIN",), "customer.id", "distinct", "event.device_id", 60, False, None),
    "f.failed_25m": (("LOGIN",), "customer.id", "count", None, 25, False, "whose event.success equals false"),
    **{f"f.failed_logins_{n}m": (("LOGIN",), "customer.id", "count", None, n, False, "whose event.success equals false") for n in (20, 30, 45, 60)},
    "f.last_memo": (("TRANSFER",), "account_id", "latest", "event.memo", None, False, None),
    "f.last_out_memo": (("TRANSFER", "MFS_CASHOUT"), "account_id", "latest", "event.memo", None, False, None),
    "f.last_reset_method": (("PASSWORD_RESET",), "customer.id", "latest", "event.method", None, False, None),
    "f.mins_since_device_change": (("DEVICE_CHANGE",), "customer.id", "mins_since", None, None, False, None),
    "f.mins_since_fail": (("LOGIN",), "customer.id", "mins_since", None, None, False, "whose event.success equals false"),
    "f.mins_since_login": (("LOGIN",), "customer.id", "mins_since", None, None, False, "whose event.success equals true"),
    "f.mins_since_out": (OUT_TYPES, "account_id", "mins_since", None, None, False, None),
    "f.mins_since_reset": (("PASSWORD_RESET",), "customer.id", "mins_since", None, None, False, None),
    "f.mins_since_sim_swap": (("SIM_SWAP",), "customer.id", "mins_since", None, None, False, None),
    "f.new_device": (("DEVICE_CHANGE",), "customer.id", "latest", "event.new_device_id", None, False, None),
    "f.out_cnt_60m": (OUT_TYPES, "account_id", "count", None, 60, False, None),
    **{f"f.out_count_{n}m": (OUT_TYPES, "account_id", "count", None, n, False, None) for n in (10, 15, 20, 25, 30)},
    "f.out_new_sum_90m": (("TRANSFER",), "account_id", "sum", "event.amount", 90, False, "whose event.counterparty.first_seen is missing or null"),
    "f.out_sum_30m_inc": (OUT_TYPES, "account_id", "sum", "event.amount", 30, True, None),
    **{f"f.out_sum_{n}m": (OUT_TYPES, "account_id", "sum", "event.amount", n, False, None) for n in (15, 30, 60, 90)},
    "f.payers_60m": (("TRANSFER",), "counterparty.account_id", "distinct", "event.account_id", 60, False, None),
    "f.senders_15m": (("TRANSFER",), "counterparty.account_id", "distinct", "event.account_id", 15, True, None),
    "f.senders_to_cp_60m": (("TRANSFER",), "counterparty.account_id", "distinct", "event.account_id", 60, True, None),
    "f.small_card_10m": (("CARD_TXN",), "card_id", "count", None, 10, False, "whose event.amount is at most 100"),
    "f.tr_max_60m": (("TRANSFER",), "account_id", "max", "event.amount", 60, False, None),
}


def _meaning(types, key, agg, field, window, inc, flt) -> str:
    kinds = " or ".join(_PLAIN[t] for t in types) if len(types) < 4 else "transfers, MFS cash-outs, card payments or bill payments"
    src = f"the earlier {kinds} ({', '.join(types)}) of {_KEYS[key]}" + (f" {flt}" if flt else "")
    win = f", whose time is in the {window} minutes before this event (both ends of the window included)" if window else ""
    cur = (" The current event also counts if it qualifies." if inc else " The current event does not count.") if window else ""
    if agg == "count":
        return f"Number of {src}{win}.{cur} 0 if none."
    if agg == "distinct":
        return f"Number of different values of {field} among {src}{win}.{cur} 0 if none."
    if agg == "sum":
        return f"Sum of event.amount over {src}{win}; events without event.amount are skipped.{cur} 0 if none."
    if agg == "max":
        return f"Largest event.amount among {src}{win}.{cur} Missing if none."
    if agg == "latest":
        return f"The {field} of the latest earlier event among {src.replace('the earlier ', 'the ')}. Missing if there is none, or if that event has no {field}."
    return f"Whole minutes, rounded down, from the latest earlier event among {src.replace('the earlier ', 'the ')} to this event. Missing if there is none."


FEATURES = {name: _meaning(*spec) for name, spec in _F.items()}
FEATURE_SPECS = _F
FEATURE_TYPE = {n: ("str" if s[2] == "latest" else "int") for n, s in _F.items()}
assert len(FEATURES) == 49, len(FEATURES)

DECISIONS = ("APPROVE", "HOLD", "DECLINE")
REASONS = ("ACCOUNT_TAKEOVER", "MULE_ACTIVITY", "SOCIAL_ENGINEERING_SCAM", "CARD_TESTING", "DORMANT_REACTIVATION", "NONE")
OPS = ("eq", "neq", "gt", "gte", "lt", "lte", "in", "not_in", "contains_any", "is_missing")


def is_reportable(name: str) -> bool:
    """Built-ins and features go into response facts; event.* and undefined names do not (PS §8.2)."""
    return name in BUILTINS or name in FEATURES


def is_known(name: str) -> bool:
    return name in EVENT_FIELDS or is_reportable(name)


def facts_read(cond) -> list[str]:
    """Every fact name in a condition, in text order (duplicates kept)."""
    if not isinstance(cond, dict):
        return []
    if "all" in cond or "any" in cond:
        return [f for c in (cond.get("all") or cond.get("any") or []) for f in facts_read(c)]
    if "not" in cond:
        return facts_read(cond["not"])
    f = cond.get("fact")
    return [f] if isinstance(f, str) else []


def catalog_text() -> str:
    lines = ["# Event fields (read from the current event)"]
    for k, m in EVENT_FIELDS.items():
        enum = f" ENUM {ENUMS[k]}" if k in ENUMS else ""
        lines.append(f"{k} | {m}{enum}")
    lines.append("# Built-in facts")
    lines += [f"{k} | {t} | {m}" for k, (t, m) in BUILTINS.items()]
    lines.append("# Features (only these names and windows exist)")
    lines += [f"{k} | {FEATURE_TYPE[k]} | {m}" for k, m in FEATURES.items()]
    return "\n".join(lines)
