import importlib.util

import pytest

from app.domain.contracts import MISSING, CompiledRule, CompiledRuleset
from app.domain.rules import catalog
from app.domain.rules.evaluator import Evaluator, evaluate, leaf


class F:
    def __init__(self, **kw): self.d = {k.replace("__", "."): v for k, v in kw.items()}
    def get(self, k): return self.d.get(k, MISSING)


L = lambda f, op, v=None: {"fact": f, "op": op, "value": v}


@pytest.mark.parametrize("f,op,v,exp", [
    (True, "eq", 1, False), (True, "neq", 1, False), (1, "eq", True, False), (1, "eq", 1, True),
    ("a", "eq", "a", True), ("a", "eq", "A", False), ("a", "neq", "b", True),
    (MISSING, "eq", 1, False), (MISSING, "neq", 1, False), (MISSING, "not_in", [1], False),
    (MISSING, "in", [1], False), (MISSING, "gt", 1, False), (MISSING, "contains_any", ["a"], False),
    (None, "neq", 1, False), (MISSING, "is_missing", None, True), (None, "is_missing", None, True),
    (0, "is_missing", None, False), ("", "is_missing", None, False),
    (5, "in", [], False), (5, "not_in", [], True), (1, "in", [True, "1"], False), (1, "not_in", [True, "1"], True),
    (True, "in", [1, True], True), ("5", "gt", 1, False), (True, "gt", 0, False), (5, "gte", 5, True),
    (5, "gt", 5, False), (5, "lt", 6, True), (5, "lte", 4, False), (10**15, "gt", 2**40, True),
    ("Win a LOTTERY", "contains_any", ["lottery"], True), ("abc", "contains_any", [""], True),
    ("abc", "contains_any", [], False), (5, "contains_any", ["5"], False),
    ("বিকাশ প্রাইজ", "contains_any", ["প্রাইজ"], True),
    ("Café", "contains_any", ["CAFÉ"], True),                       # NFC on both sides
])
def test_leaf_table(f, op, v, exp):
    assert leaf(f, op, v) is exp


def test_groups():
    facts = F()
    assert evaluate({"all": []}, facts) is True
    assert evaluate({"any": []}, facts) is False
    assert evaluate({"not": L("x.y", "eq", 1)}, facts) is True          # not over missing is true
    assert evaluate({"not": L("x.y", "is_missing")}, facts) is False


def R(id, prio, when, dec="HOLD", reason="ACCOUNT_TAKEOVER", freeze=False, stop=False):
    return CompiledRule(id, prio, when, dec, reason, freeze, stop)


def RS(*rules, kw=()):
    return CompiledRuleset("v", "APPROVE", "NONE", tuple(rules), tuple(kw))


T = {"all": []}
NO = {"any": []}


def test_order_priority_then_codepoint_id_and_stop():
    ev = Evaluator("severity")
    out = ev.decide(RS(R("b", 10, T), R("a", 10, T), R("B", 10, T), R("z", 5, T)), F())
    assert out.matched_rules == ["z", "B", "a", "b"]
    out = ev.decide(RS(R("a", 1, NO, stop=True), R("b", 2, T, stop=True), R("c", 3, T)), F())
    assert out.matched_rules == ["b"]                                    # non-matching stop rule has no effect


def test_combine_severity_dedupe_none():
    ev = Evaluator("severity")
    out = ev.decide(RS(R("a", 1, T, "APPROVE", "NONE"), R("b", 2, T, "HOLD", "MULE_ACTIVITY"),
                       R("c", 3, T, "DECLINE", "MULE_ACTIVITY"), R("d", 4, T, "HOLD", "CARD_TESTING")), F())
    assert (out.decision, out.reason_codes) == ("DECLINE", ["MULE_ACTIVITY"])    # only the winning decision's reasons
    assert out.matched_rules == ["a", "b", "c", "d"]                                # every matched rule is still listed
    out = ev.decide(RS(R("a", 1, T, "APPROVE", "NONE")), F())
    assert (out.decision, out.reason_codes) == ("APPROVE", ["NONE"])
    first = Evaluator("first").decide(RS(R("a", 1, T, "HOLD", "NONE"), R("b", 2, T, "DECLINE", "CARD_TESTING")), F())
    assert first.decision == "HOLD"


def test_reasons_only_from_winning_decision():
    out = Evaluator("severity").decide(RS(R("A", 1, T, "HOLD", "ACCOUNT_TAKEOVER"),
                                          R("B", 2, T, "DECLINE", "MULE_ACTIVITY")), F())
    assert (out.decision, out.reason_codes, out.matched_rules) == ("DECLINE", ["MULE_ACTIVITY"], ["A", "B"])
    out = Evaluator("severity").decide(RS(R("A", 1, T, "HOLD", "CARD_TESTING"), R("B", 2, T, "DECLINE", "NONE"),
                                          R("C", 3, T, "DECLINE", "MULE_ACTIVITY"), R("D", 4, T, "DECLINE", "MULE_ACTIVITY")), F())
    assert (out.decision, out.reason_codes) == ("DECLINE", ["MULE_ACTIVITY"])
    out = Evaluator("severity").decide(RS(R("A", 1, T, "HOLD", "CARD_TESTING"), R("B", 2, T, "DECLINE", "NONE")), F())
    assert (out.decision, out.reason_codes) == ("DECLINE", ["NONE"])                # winning rules only say NONE


def test_default_and_freeze():
    out = Evaluator().decide(CompiledRuleset("v", "HOLD", "MULE_ACTIVITY", (R("a", 1, NO),), ()), F())
    assert (out.decision, out.reason_codes, out.matched_rules, out.freeze) == ("HOLD", ["MULE_ACTIVITY"], [], False)
    out = Evaluator().decide(RS(R("a", 1, T, "HOLD", freeze=True), R("b", 2, T, "DECLINE", freeze=False)), F())
    assert out.freeze is False
    out = Evaluator().decide(RS(R("a", 1, T, "DECLINE", freeze=True)), F())
    assert out.freeze is True and out.decision == "DECLINE"


def test_facts_collected_even_after_stop():
    w1 = {"all": [L("f.mins_since_sim_swap", "lte", 60), L("event.amount", "gte", 1)]}
    w2 = {"any": [L("f.failed_logins_45m", "gte", 2), L("undefined.risk", "gt", 1), L("f.out_count_12m", "gt", 1),
                  {"not": L("counterparty.is_new", "eq", True)}]}
    rs = RS(R("a", 1, w1, stop=True), R("b", 2, w2))
    out = Evaluator().decide(rs, F(f__mins_since_sim_swap=15, event__amount=5))
    assert out.matched_rules == ["a"]
    assert out.facts == {"f.mins_since_sim_swap": 15, "f.failed_logins_45m": None, "counterparty.is_new": None}


def test_night0_seq6():
    r2 = R("R-ATO-02", 10, {"all": [L("f.mins_since_sim_swap", "lte", 60), L("counterparty.is_new", "eq", True),
                                     {"any": [L("event.amount", "gte", 50000), L("f.out_count_10m", "gte", 1)]}]},
           "DECLINE", "ACCOUNT_TAKEOVER", True, True)
    r3 = R("R-ATO-03", 20, {"all": [L("f.failed_logins_45m", "gte", 2), L("f.mins_since_sim_swap", "lte", 60)]})
    facts = F(f__mins_since_sim_swap=15, counterparty__is_new=True, f__out_count_10m=0, f__failed_logins_45m=2,
              event__amount=15000)
    out = Evaluator().decide(RS(r2, r3), facts)
    assert (out.decision, out.reason_codes, out.matched_rules, out.freeze) == ("HOLD", ["ACCOUNT_TAKEOVER"], ["R-ATO-03"], False)
    assert out.facts == {"f.mins_since_sim_swap": 15, "counterparty.is_new": True, "f.out_count_10m": 0, "f.failed_logins_45m": 2}


@pytest.mark.skipif(importlib.util.find_spec("app.domain.facts.features") is None, reason="Arif's features.py not merged")
def test_catalog_matches_feature_engine():
    from app.domain.facts.features import FEATURES
    assert set(catalog.FEATURES) == set(FEATURES)
