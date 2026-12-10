"""TEMPORARY stand-ins used only while a teammate's module is not merged yet (see app/main.py).

Each one follows the contract in app/domain/contracts.py so the real module drops in with no change.
"""
from __future__ import annotations

import hashlib
from datetime import datetime

import orjson

from app.domain.contracts import (EVENT_TYPES, MISSING, MONEY_IN, MONEY_OUT, ApiError, CompiledRuleset, Event,
                                  RuleOutcome)
from app.domain.pipeline import default_only


def payload_hash(obj: dict) -> str:
    """PLAN D2: sha256 of the canonical body without received_at."""
    canon = {k: v for k, v in obj.items() if k != "received_at"}
    return hashlib.sha256(orjson.dumps(canon, option=orjson.OPT_SORT_KEYS)).hexdigest()


def validate(body: bytes, sessions) -> Event:
    """Minimal validator (Arif's app/domain/validation.py replaces it)."""
    try:
        obj = orjson.loads(body)
    except orjson.JSONDecodeError:
        raise ApiError(400, "MALFORMED_JSON")
    if not isinstance(obj, dict):
        raise ApiError(400, "MALFORMED_JSON")
    for k in ("session_id", "seq", "type", "ts", "received_at"):
        if obj.get(k) is None:
            raise ApiError(400, "MISSING_FIELD")
    if obj["type"] not in EVENT_TYPES:
        raise ApiError(400, "UNKNOWN_TYPE")
    if isinstance(obj["seq"], bool) or not isinstance(obj["seq"], int) or obj["seq"] < 1:
        raise ApiError(400, "INVALID_FIELD")
    try:
        ts = datetime.fromisoformat(obj["ts"])
    except (TypeError, ValueError):
        raise ApiError(400, "INVALID_FIELD")
    if obj["type"] != "SESSION_START":
        accounts = sessions.accounts_of(obj["session_id"])
        if accounts is None:
            raise ApiError(400, "UNKNOWN_SESSION")
        if obj["type"] in MONEY_IN or obj["type"] in MONEY_OUT:
            if obj.get("account_id") not in accounts:
                raise ApiError(400, "UNKNOWN_ACCOUNT")
    return Event(obj["session_id"], obj["seq"], obj["type"], ts, int(ts.timestamp()), obj, payload_hash(obj))


class NullFeatures:
    """Every fact reads as missing (Arif's FeatureEngine replaces it)."""
    def facts_for(self, ev, history, ledger):
        return _NoFacts()


class _NoFacts:
    def get(self, keyword):
        return MISSING


class DefaultEngine:
    """Always the ruleset default (Alif's Evaluator replaces it)."""
    def decide(self, rs: CompiledRuleset, facts) -> RuleOutcome:
        return RuleOutcome(rs.default_decision, [rs.default_reason], [], False, {})


class DefaultOnlyCompiler:
    """Compiles every ruleset to its default only (Alif's compiler replaces it)."""
    async def compile(self, raw_ruleset: dict) -> CompiledRuleset:
        return default_only(raw_ruleset)

    def prefetch(self, raw_ruleset: dict) -> None:
        pass
