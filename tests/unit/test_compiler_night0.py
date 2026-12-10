"""Real-LLM test: run with `pytest -m llm` and LLM_PRIMARY_KEY/PRIMARY_MODEL set."""
import json
import os
from pathlib import Path

import pytest

from app.infrastructure.llm.cache import CompileCache
from app.infrastructure.llm.compiler_graph import RuleTextCompiler
from app.infrastructure.llm.providers import from_env

from app.infrastructure.llm.env import load_env

load_env(force=True)
pytestmark = [pytest.mark.llm,
              pytest.mark.skipif(not (os.getenv("LLM_PRIMARY_KEY") or os.getenv("LLM_PRIMARY_API_KEY")), reason="no LLM key")]


@pytest.fixture(autouse=True)
def _only_with_m_llm(request):
    """Network tests run only with `pytest -m llm`; plain `pytest -q` stays offline."""
    if "llm" not in (request.config.getoption("-m") or ""):
        pytest.skip("real-LLM test: run with pytest -m llm")

N0 = json.loads(Path("tests/scenarios/night0.json").read_text(encoding="utf-8"))
ATO2 = {"when": {"all": [{"fact": "f.mins_since_sim_swap", "op": "lte", "value": 60},
                         {"fact": "counterparty.is_new", "op": "eq", "value": True},
                         {"any": [{"fact": "event.amount", "op": "gte", "value": 50000},
                                  {"fact": "f.out_count_10m", "op": "gte", "value": 1}]}]},
        "decision": "DECLINE", "reason": "ACCOUNT_TAKEOVER", "freeze": True, "stop": True}
ATO3 = {"when": {"all": [{"fact": "f.failed_logins_45m", "op": "gte", "value": 2},
                         {"fact": "f.mins_since_sim_swap", "op": "lte", "value": 60}]},
        "decision": "HOLD", "reason": "ACCOUNT_TAKEOVER", "freeze": False, "stop": False}


def _texts():
    out = []
    for d in N0["deliveries"]:
        ev = d["event"]
        rs = ev.get("config", {}).get("rules") or ev.get("rules")
        if rs:
            out += [(r["id"], r["text"]) for r in rs["rules"]]
    return out


@pytest.mark.parametrize("rid,text", _texts())
async def test_night0_exact(rid, text):
    c = RuleTextCompiler(from_env("PRIMARY"), from_env("SECONDARY"), None, cache=CompileCache(path=""), prompt_version="t", budget=15)
    got = await c.compile_rule(text)
    gold = {"R-ATO-02": ATO2, "R-ATO-03": ATO3}[rid]
    assert json.dumps(got, sort_keys=True) == json.dumps(gold, sort_keys=True)
