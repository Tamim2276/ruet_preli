import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from app.domain.contracts import MISSING, Event
from app.domain.facts.features import FEATURES, feature

T0 = datetime.fromisoformat("2026-12-10T23:00:00+06:00")
CUST = {"id": "C-1", "segment": "SALARIED", "age_band": "26-35", "avg_monthly_out": 30000,
        "home_geo": "Dhaka", "account_age_days": 100, "last_active_days": 1}
_seq = [0]


def mk(type_, at_min=0, at_sec=0, **raw):
    """Event at T0 + at_min minutes (+ at_sec seconds)."""
    _seq[0] += 1
    ts = T0 + timedelta(minutes=at_min, seconds=at_sec)
    body = {"session_id": "S", "seq": _seq[0], "type": type_, "ts": ts.isoformat(), "customer": CUST, **raw}
    return Event("S", _seq[0], type_, ts, int(ts.timestamp()), body, f"h{_seq[0]}")


def tr(at_min=0, at_sec=0, amount=1000, acct="A-1", cp="X-1", **kw):
    raw = {"account_id": acct, "amount": amount, "rail": "NPSB", "device_id": "D-1", "geo": "Dhaka",
           "counterparty": {"account_id": cp, "bank": "B", "name": "N", "first_seen": kw.pop("first_seen", "2026-01-01")}}
    raw.update(kw)
    return mk("TRANSFER", at_min, at_sec, **raw)


def login(at_min, ok=False, dev="D-1", cust=None):
    c = dict(CUST, id=cust) if cust else CUST
    e = mk("LOGIN", at_min, device_id=dev, geo="Dhaka", success=ok)
    e.raw["customer"] = c
    return e


def test_49_features():
    assert len(FEATURES) == 49


def test_undefined_is_missing():
    assert feature("f.out_count_12m", tr(60), []) is MISSING
    assert feature("f.failed_logins_25m", tr(60), []) is MISSING


# ---- count + window edges ----
def test_count_window_edges():
    cur = tr(60)
    exactly = tr(50)                      # exactly 10 min before -> counts
    just_out = tr(49, 59)                 # 10 min + 1 s before -> not
    assert feature("f.out_count_10m", cur, [just_out, exactly]) == 1


def test_count_none_is_zero_and_other_account_ignored():
    assert feature("f.out_count_10m", tr(60), []) == 0
    assert feature("f.out_count_10m", tr(60), [tr(55, acct="A-2")]) == 0


def test_count_out_mixes_types():
    cash = mk("MFS_CASHOUT", 55, account_id="A-1", amount=50, agent_id="G", geo="Dhaka")
    bill = mk("BILL_PAY", 56, account_id="A-1", amount=50, biller_category="x")
    assert feature("f.out_count_10m", tr(60), [cash, bill, login(57)]) == 2


def test_count_with_filter():
    h = [login(30), login(40, ok=True), login(50)]
    assert feature("f.failed_logins_45m", tr(60), h) == 2


# ---- distinct ----
def test_distinct_and_include_current():
    h = [tr(10, acct="A-2", cp="X-9"), tr(20, acct="A-3", cp="X-9"), tr(30, acct="A-2", cp="X-9")]
    cur = tr(40, acct="A-1", cp="X-9")
    assert feature("f.payers_60m", cur, h) == 2               # current not counted
    assert feature("f.senders_to_cp_60m", cur, h) == 3        # current counted


def test_distinct_types_differ():
    a = mk("LOGIN", 10, device_id="D-1", geo="g", success=True); a.raw["customer"] = dict(CUST, id="7")
    b = mk("LOGIN", 20, device_id="D-1", geo="g", success=True); b.raw["customer"] = dict(CUST, id=7)
    cur = mk("LOGIN", 30, device_id="D-1", geo="g", success=True)
    assert feature("f.dev_people_60m", cur, [a, b]) == 2


# ---- sum ----
def test_sum_skips_no_amount():
    h = [tr(40, amount=100), login(45), tr(50, amount=200)]
    cur = tr(60, amount=999)
    assert feature("f.out_sum_30m", cur, h) == 300
    assert feature("f.out_sum_30m_inc", cur, h) == 1299
    assert feature("f.cust_amt_60m", cur, h) == 300


def test_out_new_sum_only_new_payees():
    h = [tr(10, amount=100, first_seen=None), tr(20, amount=200)]
    assert feature("f.out_new_sum_90m", tr(30), h) == 100


# ---- max ----
def test_max_missing_when_none():
    assert feature("f.tr_max_60m", tr(60), []) is MISSING
    assert feature("f.tr_max_60m", tr(60), [tr(10, amount=5), tr(20, amount=9)]) == 9


def test_card_max_include_current():
    card = lambda m, a: mk("CARD_TXN", m, account_id="A-1", amount=a, card_id="K", entry_mode="POS",
                           merchant={"id": "M", "category": "c", "country": "BD"})
    assert feature("f.card_max_120m", card(60, 500), [card(10, 100)]) == 500
    assert feature("f.card_max_30m", card(60, 500), [card(10, 100)]) is MISSING


# ---- latest ----
def test_latest():
    assert feature("f.last_memo", tr(60), []) is MISSING
    assert feature("f.last_memo", tr(60), [tr(10, memo="a"), tr(20)]) is MISSING     # latest has no memo
    assert feature("f.last_memo", tr(60), [tr(10, memo="a"), tr(20, memo="")]) == ""  # "" is a value
    assert feature("f.last_memo", tr(60), [tr(10, memo="b")]) == "b"


# ---- mins_since ----
def test_mins_since_floored():
    swap = mk("SIM_SWAP", 0)
    assert feature("f.mins_since_sim_swap", tr(15, 59), [swap]) == 15
    assert feature("f.mins_since_sim_swap", tr(15), []) is MISSING


# ---- current event without the key ----
def test_current_without_key_is_missing():
    cur = mk("MFS_CASHOUT", 60, account_id="A-1", amount=20000, agent_id="G", geo="Dhaka")
    assert feature("f.dev_big_60m", cur, [tr(10, amount=20000)]) is MISSING
    assert feature("f.card_30m", tr(60), []) is MISSING


# ---- Night 0 seq 6 ----
def test_night0_seq6():
    night = json.loads((Path(__file__).parents[1] / "scenarios" / "night0.json").read_text(encoding="utf-8"))
    by = {}
    for d in night["deliveries"]:
        r = d["event"]
        ts = datetime.fromisoformat(r["ts"])
        by[r["seq"]] = Event(r["session_id"], r["seq"], r["type"], ts, int(ts.timestamp()), r, "h")
    hist = [by[s] for s in (1, 2, 3, 4, 5)]
    cur = by[6]
    assert feature("f.failed_logins_45m", cur, hist) == 2
    assert feature("f.mins_since_sim_swap", cur, hist) == 15
    assert feature("f.out_count_10m", cur, hist) == 0
