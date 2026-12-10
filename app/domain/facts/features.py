"""Feature engine (Arif): the 49 history features as data rows + one generic compute().

Window is inclusive: t - W*60 <= e.epoch <= t. Only events with the SAME key value as the
current event count. If the current event has no value at the key, the feature is MISSING.
`history` is every earlier processed event in seq order; the current event is NOT in it.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from ..contracts import MISSING
from ..jtypes import get_path, jtype

OUT = frozenset({"TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY"})


@dataclass(frozen=True)
class FeatureSpec:
    name: str
    types: frozenset
    key: str                         # dotted path shared with the current event
    agg: str                         # count | distinct | sum | max | latest | mins_since
    window: int | None = None        # minutes; None = whole night
    include_current: bool = False
    where: Callable[[dict], bool] | None = None
    field: str | None = None         # for distinct / latest


def _ok_int(r, k): return jtype(r.get(k)) == "int"


FAILED = lambda r: r.get("success") is False
OK_LOGIN = lambda r: r.get("success") is True
BIG = lambda r: _ok_int(r, "amount") and r["amount"] >= 10000
SMALL = lambda r: _ok_int(r, "amount") and r["amount"] <= 100
NEW_PAYEE = lambda r: get_path(r, "counterparty.first_seen") is MISSING   # missing or null

S = FeatureSpec
SPECS = [
    S("f.agents_90m", frozenset({"MFS_CASHOUT"}), "account_id", "distinct", 90, True, field="agent_id"),
    S("f.bills_20m", frozenset({"BILL_PAY"}), "account_id", "count", 20),
    S("f.card_30m", frozenset({"CARD_TXN"}), "card_id", "count", 30),
    S("f.card_cnt_5m", frozenset({"CARD_TXN"}), "card_id", "count", 5),
    S("f.card_count_10m", frozenset({"CARD_TXN"}), "card_id", "count", 10),
    S("f.card_max_120m", frozenset({"CARD_TXN"}), "card_id", "max", 120, True),
    S("f.card_max_30m", frozenset({"CARD_TXN"}), "card_id", "max", 30),
    S("f.card_txn_15m", frozenset({"CARD_TXN"}), "card_id", "count", 15),
    S("f.cash_count_60m", frozenset({"MFS_CASHOUT"}), "customer.id", "count", 60),
    S("f.cash_max_45m", frozenset({"MFS_CASHOUT"}), "account_id", "max", 45),
    S("f.cashouts_10m", frozenset({"MFS_CASHOUT"}), "account_id", "count", 10),
    S("f.cp_senders_30m", frozenset({"TRANSFER"}), "counterparty.account_id", "distinct", 30, True, field="account_id"),
    S("f.cust_amt_60m", frozenset({"TRANSFER", "LOGIN"}), "customer.id", "sum", 60),
    S("f.dev_big_60m", frozenset({"TRANSFER", "MFS_CASHOUT"}), "device_id", "count", 60, where=BIG),
    S("f.dev_fail_30m", frozenset({"LOGIN"}), "device_id", "count", 30, where=FAILED),
    S("f.dev_people_60m", frozenset({"LOGIN", "TRANSFER"}), "device_id", "distinct", 60, field="customer.id"),
    S("f.devices_60m", frozenset({"LOGIN"}), "customer.id", "distinct", 60, field="device_id"),
    S("f.failed_25m", frozenset({"LOGIN"}), "customer.id", "count", 25, where=FAILED),
    *[S(f"f.failed_logins_{n}m", frozenset({"LOGIN"}), "customer.id", "count", n, where=FAILED) for n in (20, 30, 45, 60)],
    S("f.last_memo", frozenset({"TRANSFER"}), "account_id", "latest", field="memo"),
    S("f.last_out_memo", frozenset({"TRANSFER", "MFS_CASHOUT"}), "account_id", "latest", field="memo"),
    S("f.last_reset_method", frozenset({"PASSWORD_RESET"}), "customer.id", "latest", field="method"),
    S("f.mins_since_device_change", frozenset({"DEVICE_CHANGE"}), "customer.id", "mins_since"),
    S("f.mins_since_fail", frozenset({"LOGIN"}), "customer.id", "mins_since", where=FAILED),
    S("f.mins_since_login", frozenset({"LOGIN"}), "customer.id", "mins_since", where=OK_LOGIN),
    S("f.mins_since_out", OUT, "account_id", "mins_since"),
    S("f.mins_since_reset", frozenset({"PASSWORD_RESET"}), "customer.id", "mins_since"),
    S("f.mins_since_sim_swap", frozenset({"SIM_SWAP"}), "customer.id", "mins_since"),
    S("f.new_device", frozenset({"DEVICE_CHANGE"}), "customer.id", "latest", field="new_device_id"),
    S("f.out_cnt_60m", OUT, "account_id", "count", 60),
    *[S(f"f.out_count_{n}m", OUT, "account_id", "count", n) for n in (10, 15, 20, 25, 30)],
    S("f.out_new_sum_90m", frozenset({"TRANSFER"}), "account_id", "sum", 90, where=NEW_PAYEE),
    S("f.out_sum_30m_inc", OUT, "account_id", "sum", 30, True),
    *[S(f"f.out_sum_{n}m", OUT, "account_id", "sum", n) for n in (15, 30, 60, 90)],
    S("f.payers_60m", frozenset({"TRANSFER"}), "counterparty.account_id", "distinct", 60, field="account_id"),
    S("f.senders_15m", frozenset({"TRANSFER"}), "counterparty.account_id", "distinct", 15, True, field="account_id"),
    S("f.senders_to_cp_60m", frozenset({"TRANSFER"}), "counterparty.account_id", "distinct", 60, True, field="account_id"),
    S("f.small_card_10m", frozenset({"CARD_TXN"}), "card_id", "count", 10, where=SMALL),
    S("f.tr_max_60m", frozenset({"TRANSFER"}), "account_id", "max", 60),
]
FEATURES = {s.name: s for s in SPECS}
assert len(FEATURES) == 49, len(FEATURES)


def _same(a, b): return jtype(a) == jtype(b) and a == b


def compute(spec: FeatureSpec, cur, history) -> object:
    k = get_path(cur.raw, spec.key)
    if k is MISSING:
        return MISSING
    lo = cur.epoch - spec.window * 60 if spec.window is not None else None
    rows = [e for e in history
            if e.type in spec.types
            and _same(get_path(e.raw, spec.key), k)
            and (lo is None or lo <= e.epoch <= cur.epoch)
            and (spec.where is None or spec.where(e.raw))]
    if spec.include_current and cur.type in spec.types and (spec.where is None or spec.where(cur.raw)):
        rows.append(cur)
    if spec.agg == "count":
        return len(rows)
    if spec.agg == "distinct":
        vals = {(jtype(v), v) for e in rows
                if (v := get_path(e.raw, spec.field)) is not MISSING and jtype(v) in ("str", "int", "bool")}
        return len(vals)
    if spec.agg in ("sum", "max"):
        amts = [a for e in rows if jtype(a := e.raw.get("amount")) == "int"]
        if spec.agg == "sum":
            return sum(amts)
        return max(amts) if amts else MISSING
    if not rows:                                                  # latest / mins_since
        return MISSING
    last = rows[-1]                                               # history is in seq (= ts) order
    if spec.agg == "latest":
        return get_path(last.raw, spec.field)
    return (cur.epoch - last.epoch) // 60                         # mins_since, floored


def feature(name: str, cur, history) -> object:
    """Value of one feature keyword, or MISSING if the name is not a defined feature."""
    spec = FEATURES.get(name)
    return MISSING if spec is None else compute(spec, cur, history)
