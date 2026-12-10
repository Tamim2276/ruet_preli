import asyncio
import json
import os
import time

import pytest

from app.infrastructure.llm.cache import CompileCache
from app.infrastructure.llm.compiler_graph import RulesetCompiler, RuleTextCompiler, build_compiler

R2 = ("If the customer's SIM was swapped 60 minutes ago or less, and the account has already sent 1 or more outgoing "
      "payments (transfers, MFS cash-outs, card payments or bill payments) in the 10 minutes before this one, then "
      "decline it as an account takeover, freeze the account, and don't check any further rules.")
GOLD = {"when": {"all": [{"fact": "f.mins_since_sim_swap", "op": "lte", "value": 60},
                         {"fact": "f.out_count_10m", "op": "gte", "value": 1}]},
        "decision": "DECLINE", "reason": "ACCOUNT_TAKEOVER", "freeze": True, "stop": True}


class FakeLLM:
    name = "fake"

    def __init__(self, *answers, delay=0.0):
        self.answers, self.calls, self.delay = list(answers), 0, delay

    async def complete_json(self, system, user, timeout):
        self.calls += 1
        await asyncio.sleep(self.delay)
        a = self.answers[min(self.calls - 1, len(self.answers) - 1)]
        if isinstance(a, Exception):
            raise a
        return json.loads(json.dumps(a))


def mk(primary, fallback=None, budget=2.0):
    return RuleTextCompiler(primary, None, fallback, cache=CompileCache(path=""), prompt_version="t", budget=budget)


def bad_window():
    g = json.loads(json.dumps(GOLD)); g["when"]["all"][1]["fact"] = "f.out_count_15m"; return g


def bad_number():
    g = json.loads(json.dumps(GOLD)); g["when"]["all"][0]["value"] = 61; return g


async def test_good_first_try_and_regex_outcome_wins():
    wrong_outcome = {**GOLD, "decision": "HOLD", "freeze": False, "stop": False}
    c = mk(FakeLLM(wrong_outcome))
    assert await c.compile_rule(R2) == GOLD


@pytest.mark.parametrize("bad", [bad_window(), bad_number()])
async def test_repair_fixes(bad):
    llm = FakeLLM(bad, GOLD)
    assert await mk(llm).compile_rule(R2) == GOLD
    assert llm.calls == 2


async def test_fallback_after_repairs():
    llm, fb = FakeLLM(bad_window()), FakeLLM(GOLD)
    assert await mk(llm, fb).compile_rule(R2) == GOLD
    assert llm.calls == 3 and fb.calls == 1


async def test_total_failure_skips_rule_only():
    good_text = R2
    bad_text = "If the customer's risk score is more than 70, hold it as mule activity and keep checking the rest."

    class Router(FakeLLM):
        async def complete_json(self, system, user, timeout):
            if "risk score" in user:
                raise RuntimeError("boom")
            return json.loads(json.dumps(GOLD))
    comp = RulesetCompiler(mk(Router()))
    raw = {"version": "v", "default": {"decision": "APPROVE", "reason": "NONE"}, "rules": [
        {"id": "A", "priority": 2, "enabled": True, "text": good_text},
        {"id": "B", "priority": 1, "enabled": True, "text": bad_text},
        {"id": "C", "priority": 0, "enabled": False, "text": "ignored"}]}
    rs = await comp.compile(raw)
    assert [r.id for r in rs.rules] == ["A"]
    assert rs.fact_keywords == ("f.mins_since_sim_swap", "f.out_count_10m")


async def test_all_fail_returns_none():
    comp = RulesetCompiler(mk(FakeLLM(RuntimeError("x"))))
    raw = {"version": "v", "default": {"decision": "APPROVE", "reason": "NONE"},
           "rules": [{"id": "A", "priority": 1, "enabled": True, "text": R2}]}
    assert await comp.compile(raw) is None


async def test_cache_is_fast_and_prefetch_compiles_once():
    llm = FakeLLM(GOLD, delay=0.05)
    comp = RulesetCompiler(mk(llm))
    raw = {"version": "v", "default": {"decision": "APPROVE", "reason": "NONE"},
           "rules": [{"id": "A", "priority": 1, "enabled": True, "text": R2},
                     {"id": "B", "priority": 2, "enabled": True, "text": R2}]}
    comp.prefetch(raw)
    rs = await comp.compile(raw)
    assert len(rs.rules) == 2 and llm.calls == 1
    t0 = time.perf_counter()
    await comp.compile(raw)
    assert time.perf_counter() - t0 < 0.005 and llm.calls == 1


def test_build_compiler_without_keys(monkeypatch):
    for k in list(os.environ):
        if k.startswith(("LLM_", "PRIMARY_", "SECONDARY_")):
            monkeypatch.delenv(k)
    assert build_compiler() is not None


def test_env_file_loader(tmp_path, monkeypatch):
    from app.infrastructure.llm.env import load_env
    f = tmp_path / ".env"
    f.write_text('# c\nNW_T_A=1\nexport NW_T_B="two"\nNW_T_C=\nNW_T_D=file\n', encoding="utf-8")
    monkeypatch.setenv("NW_T_D", "real")
    monkeypatch.delenv("NW_T_A", raising=False); monkeypatch.delenv("NW_T_B", raising=False)
    assert load_env(f) == {}                                  # skipped under pytest unless forced
    load_env(f, force=True)
    assert (os.environ["NW_T_A"], os.environ["NW_T_B"], os.getenv("NW_T_C"), os.environ["NW_T_D"]) == ("1", "two", None, "real")
    for k in ("NW_T_A", "NW_T_B"):
        monkeypatch.delenv(k)


async def test_race_skips_failing_and_slow_providers():
    from app.infrastructure.llm.providers import race
    slow = FakeLLM(GOLD, delay=5)                               # like a model stuck retrying 503s
    broken = FakeLLM(RuntimeError("403 key limit"))             # fails at once
    good = FakeLLM({"ok": 1}, delay=0.05)
    t0 = time.perf_counter()
    assert await race([slow, broken, good], "s", "u", delay=0.2, timeout=3) == {"ok": 1}
    assert time.perf_counter() - t0 < 0.6 and good.calls == 1
