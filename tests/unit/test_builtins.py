import json
from datetime import datetime, timedelta
from pathlib import Path

from app.domain.contracts import MISSING, Event
from app.domain.facts.fact_source import FeatureEngine

T0 = datetime.fromisoformat("2026-12-10T23:00:00+06:00")
CUST = {"id": "C-1", "segment": "SALARIED", "age_band": "26-35", "avg_monthly_out": 30000,
        "home_geo": "Dhaka", "account_age_days": 100, "last_active_days": 1}
_n = [0]


def mk(type_, at_min=0, **raw):
    _n[0] += 1
    ts = T0 + timedelta(minutes=at_min)
    body = {"session_id": "S", "seq": _n[0], "type": type_, "ts": ts.isoformat(), "customer": dict(CUST), **raw}
    return Event("S", _n[0], type_, ts, int(ts.timestamp()), body, "h")


def tr(at_min=0, amount=15000, cp="X-1", first_seen=None, geo="Dhaka", **kw):
    return mk("TRANSFER", at_min, account_id="A-1", amount=amount, rail="NPSB", device_id="D", geo=geo,
              counterparty={"account_id": cp, "bank": "B", "name": "N", "first_seen": first_seen}, **kw)


def card(at_min=0):
    return mk("CARD_TXN", at_min, account_id="A-1", amount=500, card_id="K", entry_mode="POS",
              merchant={"id": "M", "category": "c", "country": "BD"})


def bill(at_min=0):
    return mk("BILL_PAY", at_min, account_id="A-1", amount=500, biller_category="power")


class Ledger:
    def __init__(self, bal=80000, fraud=()):
        self.bal, self.fraud = bal, set(fraud)
    def available(self, a): return self.bal
    def is_confirmed_fraud(self, p): return p in self.fraud


def facts(ev, history=(), ledger=None):
    return FeatureEngine().facts_for(ev, list(history), ledger or Ledger())


def test_account_balance_from_ledger():
    assert facts(tr(), ledger=Ledger(12345)).get("account.balance") == 12345
    assert facts(mk("LOGIN", device_id="D", geo="g", success=True)).get("account.balance") is MISSING


def test_txn_hour_dhaka():
    assert facts(tr(65)).get("txn.hour") == 0          # 00:05 next day
    assert facts(tr(10)).get("txn.hour") == 23


def test_geo_is_home_scope():
    assert facts(tr(geo="Dhaka")).get("txn.geo_is_home") is True
    assert facts(tr(geo="Sylhet")).get("txn.geo_is_home") is False
    assert facts(card()).get("txn.geo_is_home") is MISSING
    assert facts(bill()).get("txn.geo_is_home") is MISSING
    cash = mk("MFS_CASHOUT", account_id="A-1", amount=10, agent_id="G", geo="Dhaka")
    assert facts(cash).get("txn.geo_is_home") is True


def test_amount_pct():
    assert facts(tr(amount=15000)).get("txn.amount_pct_of_monthly_avg") == 50
    e = tr(amount=15000); e.raw["customer"]["avg_monthly_out"] = 0
    assert facts(e).get("txn.amount_pct_of_monthly_avg") == 1500000
    e = tr(amount=1); e.raw["customer"]["avg_monthly_out"] = 3
    assert facts(e).get("txn.amount_pct_of_monthly_avg") == 33


def test_counterparty_scope():
    for k in ("counterparty.is_new", "counterparty.first_seen_days", "counterparty.confirmed_fraud",
              "counterparty.mins_since_beneficiary_add"):
        assert facts(card()).get(k) is MISSING, k


def test_is_new_and_first_seen_days():
    f = facts(tr(first_seen=None))
    assert f.get("counterparty.is_new") is True
    assert f.get("counterparty.first_seen_days") is MISSING
    f = facts(tr(first_seen="2026-12-09"))
    assert f.get("counterparty.is_new") is False
    assert f.get("counterparty.first_seen_days") == 1
    assert facts(tr(65, first_seen="2026-12-10")).get("counterparty.first_seen_days") == 1   # 00:05 on the 11th


def test_confirmed_fraud():
    assert facts(tr(cp="X-9"), ledger=Ledger(fraud={"X-9"})).get("counterparty.confirmed_fraud") is True
    assert facts(tr(cp="X-1"), ledger=Ledger(fraud={"X-9"})).get("counterparty.confirmed_fraud") is False


def test_mins_since_beneficiary_add():
    def badd(m, cust="C-1", acct="X-1"):
        e = mk("BENEFICIARY_ADD", m, beneficiary={"account_id": acct, "bank": "B", "name": "N"})
        e.raw["customer"]["id"] = cust
        return e
    k = "counterparty.mins_since_beneficiary_add"
    assert facts(tr(30, cp="X-1"), [badd(0), badd(10)]).get(k) == 20
    assert facts(tr(30, cp="X-1"), [badd(10, cust="C-2")]).get(k) is MISSING      # other customer
    assert facts(tr(30, cp="X-1"), [badd(10, acct="X-2")]).get(k) is MISSING      # other payee
    assert facts(tr(30, cp="X-1"), []).get(k) is MISSING


def test_event_paths_and_undefined():
    f = facts(tr(memo=""))
    assert f.get("event.amount") == 15000
    assert f.get("event.customer.segment") == "SALARIED"
    assert f.get("event.memo") == ""
    assert f.get("event.counterparty.first_seen") is MISSING          # null -> missing
    assert f.get("event.nope") is MISSING
    assert f.get("undefined.risk_score") is MISSING
    assert f.get("f.out_count_12m") is MISSING


def test_night0_seq6_all_four_facts():
    night = json.loads((Path(__file__).parents[1] / "scenarios" / "night0.json").read_text(encoding="utf-8"))
    by = {}
    for d in night["deliveries"]:
        r = d["event"]; ts = datetime.fromisoformat(r["ts"])
        by[r["seq"]] = Event(r["session_id"], r["seq"], r["type"], ts, int(ts.timestamp()), r, "h")
    f = facts(by[6], [by[s] for s in range(1, 6)], Ledger(80000))
    got = {k: f.get(k) for k in ("f.mins_since_sim_swap", "counterparty.is_new", "f.out_count_10m", "f.failed_logins_45m")}
    assert got == {"f.mins_since_sim_swap": 15, "counterparty.is_new": True, "f.out_count_10m": 0, "f.failed_logins_45m": 2}
    assert f.get("account.balance") == 80000
