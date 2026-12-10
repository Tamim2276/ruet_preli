from app.infrastructure.llm.validators import canonical, validate

TEXT = ('If the account made 2 or more outgoing payments (transfers, MFS cash-outs, card payments or bill payments) '
        'in the 10 minutes before this one and the memo contains any of these, ignoring case: "Cash", '
        'hold it as mule activity and keep checking the rest.')
GOOD = {"when": {"all": [{"fact": "f.out_count_10m", "op": "gte", "value": 2},
                         {"fact": "event.memo", "op": "contains_any", "value": ["Cash"]}]},
        "decision": "HOLD", "reason": "MULE_ACTIVITY", "freeze": False, "stop": False}


def _with(leaf0):
    return {**GOOD, "when": {"all": [leaf0, GOOD["when"]["all"][1]]}}


def test_good_passes():
    assert validate(GOOD, TEXT) == []


def test_wrong_window():
    assert any("window" in e for e in validate(_with({"fact": "f.out_count_15m", "op": "gte", "value": 2}), TEXT))


def test_invented_number():
    assert any("does not appear" in e for e in validate(_with({"fact": "f.out_count_10m", "op": "gte", "value": 3}), TEXT))


def test_unquoted_string():
    bad = {**GOOD, "when": {"all": [GOOD["when"]["all"][0], {"fact": "event.memo", "op": "contains_any", "value": ["cash"]}]}}
    assert any("quoted" in e for e in validate(bad, TEXT))


def test_unknown_fact_and_undefined_ok():
    assert any("not a keyword" in e for e in validate(_with({"fact": "f.sim_mins", "op": "gte", "value": 2}), TEXT))
    assert validate(_with({"fact": "undefined.risk", "op": "gte", "value": 2}), TEXT) == []


def test_enum_and_types_and_freeze():
    t = "If it is sent by RTGS, decline it as mule activity and keep checking the rest."
    ok = {"when": {"fact": "event.rail", "op": "eq", "value": "RTGS"}, "decision": "DECLINE", "reason": "MULE_ACTIVITY",
          "freeze": False, "stop": False}
    assert validate(ok, t) == []
    assert validate({**ok, "when": {"fact": "event.rail", "op": "eq", "value": "SWIFT"}}, t)
    assert validate({**ok, "decision": "HOLD", "freeze": True}, t)
    assert validate({**ok, "when": {"fact": "event.amount", "op": "gt", "value": "5"}}, t)


def test_canonical():
    assert canonical({"fact": "x", "op": "is_missing", "value": 0}) == {"fact": "x", "op": "is_missing", "value": None}
    assert canonical({"v": [1.0, 2.5]}) == {"v": [1, 2.5]}
