"""Built-in facts (Arif), PLAN section 4.7. Each has a scope; outside it the fact is MISSING.

account.balance is read through the ledger, which gives the balance just BEFORE this event.
"""
from __future__ import annotations

from datetime import date

from ..contracts import MISSING, MONEY_OUT
from ..jtypes import get_path, jtype

GEO_TYPES = frozenset({"TRANSFER", "MFS_CASHOUT"})


def _cp(ev):
    return get_path(ev.raw, "counterparty.account_id")


def account_balance(ev, history, ledger):
    if ev.type not in MONEY_OUT:
        return MISSING
    acct = ev.raw.get("account_id")
    if acct is None:
        return MISSING
    try:
        return ledger.available(acct)
    except KeyError:
        return MISSING


def txn_hour(ev, history, ledger):
    return ev.ts.hour if ev.type in MONEY_OUT else MISSING        # ts is already +06:00 (Dhaka)


def txn_geo_is_home(ev, history, ledger):
    if ev.type not in GEO_TYPES:
        return MISSING
    geo, home = get_path(ev.raw, "geo"), get_path(ev.raw, "customer.home_geo")
    if geo is MISSING or home is MISSING:
        return MISSING
    return geo == home


def txn_amount_pct(ev, history, ledger):
    if ev.type not in MONEY_OUT:
        return MISSING
    amt, avg = ev.raw.get("amount"), get_path(ev.raw, "customer.avg_monthly_out")
    if jtype(amt) != "int" or jtype(avg) != "int":
        return MISSING
    return amt * 100 // max(1, avg)


def cp_is_new(ev, history, ledger):
    if ev.type != "TRANSFER":
        return MISSING
    cp = ev.raw.get("counterparty")
    if not isinstance(cp, dict) or "first_seen" not in cp:
        return MISSING
    return cp["first_seen"] is None


def cp_first_seen_days(ev, history, ledger):
    if ev.type != "TRANSFER":
        return MISSING
    fs = get_path(ev.raw, "counterparty.first_seen")
    if fs is MISSING:
        return MISSING
    try:
        return (ev.ts.date() - date.fromisoformat(fs)).days     # calendar days in Dhaka
    except (TypeError, ValueError):
        return MISSING


def cp_confirmed_fraud(ev, history, ledger):
    if ev.type != "TRANSFER":
        return MISSING
    cp = _cp(ev)
    if cp is MISSING:
        return MISSING
    return bool(ledger.is_confirmed_fraud(cp))


def cp_mins_since_beneficiary_add(ev, history, ledger):
    if ev.type != "TRANSFER":
        return MISSING
    cp, cust = _cp(ev), get_path(ev.raw, "customer.id")
    if cp is MISSING or cust is MISSING:
        return MISSING
    for e in reversed(history):                                   # latest earlier one
        if (e.type == "BENEFICIARY_ADD"
                and get_path(e.raw, "customer.id") == cust
                and get_path(e.raw, "beneficiary.account_id") == cp):
            return (ev.epoch - e.epoch) // 60
    return MISSING


BUILTINS = {
    "account.balance": account_balance,
    "txn.hour": txn_hour,
    "txn.geo_is_home": txn_geo_is_home,
    "txn.amount_pct_of_monthly_avg": txn_amount_pct,
    "counterparty.is_new": cp_is_new,
    "counterparty.first_seen_days": cp_first_seen_days,
    "counterparty.confirmed_fraud": cp_confirmed_fraud,
    "counterparty.mins_since_beneficiary_add": cp_mins_since_beneficiary_add,
}
