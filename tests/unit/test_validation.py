import copy
import json
from pathlib import Path

import orjson
import pytest

from app.domain.contracts import ApiError
from app.domain.validation import payload_hash, validate

NIGHT0 = json.loads((Path(__file__).parents[1] / "scenarios" / "night0.json").read_text(encoding="utf-8"))
EVENTS = {d["event"]["seq"]: d["event"] for d in NIGHT0["deliveries"]}


class FakeSessions:
    def __init__(self, accounts=None):
        self.accounts = accounts if accounts is not None else {"S-014": frozenset({"A-113", "A-200"})}

    def accounts_of(self, sid):
        return self.accounts.get(sid)


S = FakeSessions()


def ev(seq):
    return copy.deepcopy(EVENTS[seq])


def transfer(**over):
    e = ev(6)
    e.update(over)
    return e


def code(obj, sessions=S):
    body = obj if isinstance(obj, bytes) else orjson.dumps(obj)
    with pytest.raises(ApiError) as ex:
        validate(body, sessions)
    assert ex.value.status == 400
    return ex.value.code


def ok(obj, sessions=S):
    return validate(orjson.dumps(obj), sessions)


# ---- every night0 event validates ----
@pytest.mark.parametrize("seq", sorted(EVENTS))
def test_night0_all_valid(seq):
    e = ok(EVENTS[seq])
    assert e.seq == seq and e.type == EVENTS[seq]["type"]
    assert e.raw == EVENTS[seq]


def test_event_fields():
    e = ok(EVENTS[6])
    assert e.session_id == "S-014"
    assert e.epoch == int(e.ts.timestamp())
    assert e.ts.utcoffset().total_seconds() == 6 * 3600


# ---- one test per error code ----
def test_malformed_json():
    assert code(b"{bad") == "MALFORMED_JSON"
    assert code(b"[]") == "MALFORMED_JSON"
    assert code(b"42") == "MALFORMED_JSON"
    assert code(b"") == "MALFORMED_JSON"


def test_missing_envelope():
    for k in ("session_id", "seq", "type", "ts", "received_at"):
        e = ev(2); del e[k]
        assert code(e) == "MISSING_FIELD", k
        e = ev(2); e[k] = None
        assert code(e) == "MISSING_FIELD", k


def test_unknown_type():
    assert code(dict(ev(2), type="WIRE")) == "UNKNOWN_TYPE"
    assert code(dict(ev(2), type=5)) == "INVALID_FIELD"


def test_missing_per_type():
    e = ev(2); del e["device_id"]
    assert code(e) == "MISSING_FIELD"
    e = ev(2); e["customer"]["segment"] = None
    assert code(e) == "MISSING_FIELD"
    e = ev(4); del e["customer"]
    assert code(e) == "MISSING_FIELD"


def test_invalid_field():
    assert code(dict(ev(2), success="false")) == "INVALID_FIELD"
    assert code(dict(ev(4), customer="C-113")) == "INVALID_FIELD"


def test_unknown_session():
    assert code(dict(ev(2), session_id="S-999")) == "UNKNOWN_SESSION"


def test_session_start_never_unknown_session():
    e = ev(1); e["session_id"] = "S-NEW"
    assert ok(e, FakeSessions({})).type == "SESSION_START"


def test_unknown_account():
    assert code(transfer(account_id="A-999")) == "UNKNOWN_ACCOUNT"


# ---- edge cases ----
@pytest.mark.parametrize("amt", [True, 1.5, 0, -5, "5"])
def test_bad_amount(amt):
    assert code(transfer(amount=amt)) == "INVALID_FIELD"


@pytest.mark.parametrize("seq", [True, 0, 1.0, "2"])
def test_bad_seq(seq):
    assert code(dict(ev(2), seq=seq)) == "INVALID_FIELD"


def test_rail_swift():
    assert code(transfer(rail="SWIFT")) == "INVALID_FIELD"


@pytest.mark.parametrize("ts", ["2026-12-10T23:20:00", "2026-13-10T23:20:00+06:00", "2026-12-10T23:20:00Z",
                                "2026-12-10T23:20:00+05:00", "2026-12-10 23:20:00+06:00"])
def test_bad_ts(ts):
    assert code(transfer(ts=ts)) == "INVALID_FIELD"


def test_first_seen_key_rules():
    e = transfer(); del e["counterparty"]["first_seen"]
    assert code(e) == "MISSING_FIELD"
    e = transfer(); e["counterparty"]["first_seen"] = None
    assert ok(e)
    e = transfer(); e["counterparty"]["first_seen"] = "2026-11-01"
    assert ok(e)
    e = transfer(); e["counterparty"]["first_seen"] = "2026-02-30"
    assert code(e) == "INVALID_FIELD"


def test_memo_optional():
    e = transfer(); del e["memo"]
    assert ok(e)
    assert ok(transfer(memo=None))
    assert code(transfer(memo=5)) == "INVALID_FIELD"


def test_segment_vip():
    e = transfer(); e["customer"]["segment"] = "VIP"
    assert code(e) == "INVALID_FIELD"


def test_customer_ints_strict():
    e = transfer(); e["customer"]["avg_monthly_out"] = True
    assert code(e) == "INVALID_FIELD"
    e = transfer(); e["customer"]["account_age_days"] = -1
    assert code(e) == "INVALID_FIELD"


def test_internal_counterparty_must_be_known():
    e = transfer(rail="INTERNAL"); e["counterparty"]["account_id"] = "A-555"
    assert code(e) == "UNKNOWN_ACCOUNT"
    e = transfer(rail="INTERNAL"); e["counterparty"]["account_id"] = "A-200"
    assert ok(e)
    e = transfer(rail="NPSB"); e["counterparty"]["account_id"] = "X-123"
    assert ok(e)


def test_extra_fields_ignored():
    assert ok(dict(ev(2), whatever={"x": 1}))


def test_session_start_config():
    e = ev(1); e["config"]["hold_capacity_per_hour"] = "5"
    assert code(e) == "INVALID_FIELD"
    e = ev(1); del e["config"]["rules"]
    assert code(e) == "MISSING_FIELD"
    e = ev(1); e["config"]["accounts"] = [{"account_id": "A-1", "customer_id": "C-1", "balance": True}]
    assert code(e) == "INVALID_FIELD"


def test_verdict_and_types():
    v = {"session_id": "S-014", "seq": 8, "type": "ANALYST_VERDICT", "ts": "2026-12-10T23:40:00+06:00",
         "received_at": "x", "ref_seq": 6, "verdict": "FRAUD"}
    assert ok(v)
    assert code(dict(v, verdict="MAYBE")) == "INVALID_FIELD"
    assert code(dict(v, ref_seq=0)) == "INVALID_FIELD"


def test_money_in_and_card():
    cust = ev(6)["customer"]
    base = {"session_id": "S-014", "seq": 9, "ts": "2026-12-10T23:40:00+06:00", "received_at": "x",
            "customer": cust, "account_id": "A-113", "amount": 100}
    assert ok(dict(base, type="SALARY_CREDIT", source="ACME"))
    card = dict(base, type="CARD_TXN", card_id="K-1", entry_mode="POS",
                merchant={"id": "M-1", "category": "food", "country": "BD"})
    assert ok(card)
    assert code(dict(card, entry_mode="ATM")) == "INVALID_FIELD"
    assert code(dict(card, merchant={"id": "M-1", "category": "food"})) == "MISSING_FIELD"
    assert code(dict(base, type="BILL_PAY", account_id="A-404", biller_category="power")) == "UNKNOWN_ACCOUNT"


# ---- duplicate hash ----
def test_payload_hash_ignores_received_at():
    a = ev(6)
    b = dict(a, received_at="2026-12-10T23:59:59+06:00")
    assert payload_hash(a) == payload_hash(b)
    assert ok(a).payload_hash == ok(b).payload_hash
    assert payload_hash(dict(a, amount=15001)) != payload_hash(a)


def test_payload_hash_key_order():
    a = ev(6)
    b = dict(reversed(list(a.items())))
    assert ok(a).payload_hash == ok(b).payload_hash


def test_unknown_session_wins_over_bad_fields():
    e = {"session_id": "NOPE", "seq": 2, "type": "SIM_SWAP", "ts": "2026-12-10T22:40:00+06:00",
         "received_at": "x", "customer": {"id": "C-1"}}
    assert code(e) == "UNKNOWN_SESSION"
