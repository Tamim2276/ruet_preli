"""Rule compiler: English rule text -> exact rule JSON (PLAN §4.8).

Graph: outcome (regex) -> llm -> validate -> [repair <=2] -> [fallback provider -> validate] -> done | skip.
Nodes are plain async functions; LangGraph wires them when available, else a plain loop runs the same nodes.
Ragib's pipeline calls build_compiler() -> object with async compile(raw_ruleset) and prefetch(raw_ruleset).
"""
from __future__ import annotations

import asyncio
import logging
import os
import time
from typing import Any, TypedDict

from app.domain.contracts import CompiledRule, CompiledRuleset
from app.domain.rules.evaluator import ruleset_fact_keywords

from . import prompt as P
from .cache import CompileCache, cache_key
from .outcome import parse_outcome
from .env import load_env
from .providers import OllamaClient, from_env, hedged
from .validators import canonical, validate

log = logging.getLogger("compiler")
# A compile keeps running after an event's deadline (RulesetHandle shields it), so later events get the rules.
RULE_BUDGET_S = float(os.getenv("RULE_BUDGET_S", "20.0"))
MAX_REPAIRS = 2
HEDGE_DELAY_S = float(os.getenv("HEDGE_DELAY_S", "1.0"))
CALL_TIMEOUT_S = float(os.getenv("CALL_TIMEOUT_S", "8.0"))


class CompileError(Exception):
    pass


class S(TypedDict, total=False):
    text: str
    deadline: float
    outcome: dict
    candidate: dict | None
    errors: list[str]
    repairs: int
    fell_back: bool
    result: dict | None


def _normalize(obj: Any) -> dict | None:
    if not isinstance(obj, dict):
        return None
    if isinstance(obj.get("then"), dict):                      # accept the spec's {"when","then","stop"} shape too
        obj = {**{k: v for k, v in obj.items() if k != "then"}, **obj["then"]}
    out = {"when": canonical(obj.get("when")), "decision": obj.get("decision"), "reason": obj.get("reason"),
           "freeze": obj.get("freeze", False), "stop": obj.get("stop")}
    if isinstance(out["decision"], str):
        out["decision"] = out["decision"].upper()
    if isinstance(out["reason"], str):
        out["reason"] = out["reason"].upper()
    return out


class RuleTextCompiler:
    def __init__(self, primary=None, secondary=None, fallback=None, cache: CompileCache | None = None,
                 prompt_version: str | None = None, budget: float = RULE_BUDGET_S):
        self.primary, self.secondary, self.fallback = primary, secondary, fallback
        self.cache = cache if cache is not None else CompileCache()
        self.prompt_version = prompt_version or P.PROMPT_VERSION
        self.budget = budget
        self.system = P.system_prompt()
        self.inflight: dict[str, asyncio.Future] = {}
        self.llm_calls = 0
        self._graph = _build_graph(self)

    # ---------------- nodes ----------------
    async def n_outcome(self, s: S) -> S:
        return {"outcome": parse_outcome(s["text"]), "errors": [], "repairs": 0, "fell_back": False, "candidate": None}

    async def _ask(self, client_pair, user: str, s: S) -> dict | None:
        left = s["deadline"] - time.monotonic()
        if left <= 0.2:
            return None
        left = min(left, CALL_TIMEOUT_S)                    # one slow call must not eat the whole budget
        primary, secondary = client_pair
        self.llm_calls += 1
        try:
            if secondary is not None:
                return await hedged(primary, secondary, self.system, user, delay=min(HEDGE_DELAY_S, left / 2), timeout=left)
            return await asyncio.wait_for(primary.complete_json(self.system, user, left), left)
        except Exception as e:
            log.warning("llm call failed: %r", e)
            return None

    def _merge(self, cand: dict | None, outcome: dict) -> dict | None:
        cand = _normalize(cand)
        if cand is None:
            return None
        for k in ("decision", "reason", "stop"):                 # regex wins whenever it is certain
            if outcome.get(k) is not None:
                cand[k] = outcome[k]
        cand["freeze"] = bool(outcome["freeze"]) if outcome.get("decision") is not None or outcome["freeze"] \
            else bool(cand.get("freeze"))
        if cand["decision"] != "DECLINE":
            cand["freeze"] = False
        return cand

    async def n_llm(self, s: S) -> S:
        if self.primary is None:
            return {"candidate": None, "errors": ["no primary LLM configured"]}
        raw = await self._ask((self.primary, self.secondary), P.user_prompt(s["text"]), s)
        return {"candidate": self._merge(raw, s["outcome"])}

    async def n_validate(self, s: S) -> S:
        c = s.get("candidate")
        if c is None:
            return {"errors": (s.get("errors") or []) + ["no parseable answer"], "result": None}
        errs = validate(c, s["text"])
        return {"errors": errs, "result": c if not errs else None}

    async def n_repair(self, s: S) -> S:
        if s.get("candidate") is None:                       # nothing parsed (outage/timeout): plain retry, hedged
            raw = await self._ask((self.primary, self.secondary), P.user_prompt(s["text"]), s)
            return {"candidate": self._merge(raw, s["outcome"]), "repairs": s["repairs"] + 1}
        raw = await self._ask((self.primary, None), P.repair_prompt(s["text"], s["candidate"], s["errors"]), s)
        return {"candidate": self._merge(raw, s["outcome"]) or s.get("candidate"), "repairs": s["repairs"] + 1}

    async def n_fallback(self, s: S) -> S:
        raw = await self._ask((self.fallback, None), P.user_prompt(s["text"]), s)
        return {"candidate": self._merge(raw, s["outcome"]), "fell_back": True}

    def route(self, s: S) -> str:
        if s.get("result") is not None:
            return "done"
        left = s["deadline"] - time.monotonic()
        if left <= 0.2:
            return "done"
        if s.get("candidate") is None and not s["fell_back"] and self.fallback is not None:
            return "fallback"                                 # outage on primary/secondary: try the third model now
        if s["repairs"] < MAX_REPAIRS and not s["fell_back"] and self.primary:
            return "repair"
        if not s["fell_back"] and self.fallback is not None:
            return "fallback"
        if s.get("candidate") is None and s["repairs"] < MAX_REPAIRS + 2 and self.primary:
            return "repair"                                   # still nothing parsed: keep retrying while time is left
        return "done"

    async def run_loop(self, s: S) -> S:
        s = {**s, **await self.n_outcome(s)}
        s = {**s, **await self.n_llm(s)}
        s = {**s, **await self.n_validate(s)}
        while True:
            nxt = self.route(s)
            if nxt == "done":
                return s
            s = {**s, **await (self.n_repair(s) if nxt == "repair" else self.n_fallback(s))}
            s = {**s, **await self.n_validate(s)}

    # ---------------- public ----------------
    async def _compile_uncached(self, text: str, key: str) -> dict:
        t0 = time.monotonic()
        s0: S = {"text": text, "deadline": t0 + self.budget}
        s = await (self._graph.ainvoke(s0) if self._graph is not None else self.run_loop(s0))
        ms = round((time.monotonic() - t0) * 1000)
        if s.get("result") is None:
            log.error("COMPILE SKIP %dms errors=%s text=%r", ms, s.get("errors"), text[:120])
            raise CompileError("; ".join(s.get("errors") or ["failed"]))
        log.info("compiled %dms repairs=%s fallback=%s", ms, s.get("repairs"), s.get("fell_back"))
        self.cache.put(key, text, s["result"], getattr(self.primary, "name", ""))
        return s["result"]

    async def compile_rule(self, text: str) -> dict:
        key = cache_key(text, self.prompt_version)
        hit = self.cache.get(key)
        if hit is not None:
            return hit
        fut = self.inflight.get(key)
        if fut is None:
            fut = asyncio.ensure_future(self._compile_uncached(text, key))
            self.inflight[key] = fut
            fut.add_done_callback(lambda f, k=key: self.inflight.pop(k, None))
            fut.add_done_callback(lambda f: f.cancelled() or f.exception())   # never "exception never retrieved"
        return await asyncio.shield(fut)


def _build_graph(c: RuleTextCompiler):
    if os.getenv("COMPILER_GRAPH", "langgraph") != "langgraph":
        return None
    try:
        from langgraph.graph import END, START, StateGraph
    except Exception:
        log.warning("langgraph unavailable; using the plain loop")
        return None
    g = StateGraph(S)
    g.add_node("outcome", c.n_outcome)
    g.add_node("llm", c.n_llm)
    g.add_node("validate", c.n_validate)
    g.add_node("repair", c.n_repair)
    g.add_node("fallback", c.n_fallback)
    g.add_edge(START, "outcome")
    g.add_edge("outcome", "llm")
    g.add_edge("llm", "validate")
    g.add_conditional_edges("validate", c.route, {"done": END, "repair": "repair", "fallback": "fallback"})
    g.add_edge("repair", "validate")
    g.add_edge("fallback", "validate")
    return g.compile()


class RulesetCompiler:
    """The object Ragib's HandleFactory uses: async compile(raw) and prefetch(raw)."""
    def __init__(self, rules: RuleTextCompiler):
        self.rules = rules

    def _enabled(self, raw: dict) -> list[dict]:
        return [r for r in (raw or {}).get("rules") or [] if r.get("enabled") is True and isinstance(r.get("text"), str)]

    def prefetch(self, raw_ruleset: dict) -> None:
        for r in self._enabled(raw_ruleset):
            t = asyncio.ensure_future(self.rules.compile_rule(r["text"]))
            t.add_done_callback(lambda f: f.cancelled() or f.exception())

    async def compile(self, raw_ruleset: dict) -> CompiledRuleset | None:
        raw = raw_ruleset or {}
        enabled = self._enabled(raw)
        results = await asyncio.gather(*(self.rules.compile_rule(r["text"]) for r in enabled), return_exceptions=True)
        failed = [i for i, res in enumerate(results) if isinstance(res, BaseException)]
        if failed:                                            # provider outage: one more round for the failed rules
            log.warning("retrying %d failed rule(s) of %s", len(failed), raw.get("version"))
            again = await asyncio.gather(*(self.rules.compile_rule(enabled[i]["text"]) for i in failed),
                                         return_exceptions=True)
            for i, res in zip(failed, again):
                results[i] = res
        rules = []
        for r, res in zip(enabled, results):
            if isinstance(res, BaseException):
                log.error("rule %s skipped: %r", r.get("id"), res)
                continue
            rules.append(CompiledRule(id=r["id"], priority=r["priority"], when=res["when"], decision=res["decision"],
                                      reason=res["reason"], freeze=bool(res["freeze"]), stop=bool(res["stop"])))
        if enabled and not rules:
            log.error("no rule of ruleset %s compiled; keeping previous/default", raw.get("version"))
            return None
        rules.sort(key=lambda x: (x.priority, x.id))
        d = raw.get("default") or {}
        return CompiledRuleset(version=str(raw.get("version", "")), default_decision=d.get("decision", "APPROVE"),
                               default_reason=d.get("reason", "NONE"), rules=tuple(rules),
                               fact_keywords=ruleset_fact_keywords(rules))


def build_compiler() -> RulesetCompiler:
    load_env()                                               # .env (local) / EnvironmentFile (server)
    primary, secondary = from_env("PRIMARY"), from_env("SECONDARY")
    fallback = from_env("FALLBACK") or (OllamaClient() if os.getenv("OLLAMA_FALLBACK") == "1" else None)
    if primary is None:
        primary, secondary = secondary, None
    if primary is None and fallback is None:
        log.error("NO LLM CONFIGURED (set LLM_PRIMARY_KEY + PRIMARY_MODEL [+ LLM_PRIMARY_BASE_URL]); rules will be skipped")
    return RulesetCompiler(RuleTextCompiler(primary, secondary, fallback))
