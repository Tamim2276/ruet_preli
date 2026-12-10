from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

class _Missing:
    __slots__ = ()
    def __repr__(self) -> str: return "MISSING"
MISSING: Any = _Missing()

MONEY_IN  = frozenset({"SALARY_CREDIT", "REMITTANCE_IN"})
MONEY_OUT = frozenset({"TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY"})
EVENT_TYPES = frozenset({"ANALYST_VERDICT","BENEFICIARY_ADD","BILL_PAY","CARD_TXN","DEVICE_CHANGE","LOGIN",
    "MFS_CASHOUT","PASSWORD_RESET","REMITTANCE_IN","RULES_UPDATE","SALARY_CREDIT","SESSION_END",
    "SESSION_START","SIM_SWAP","TRANSFER"})
SEVERITY = {"APPROVE": 0, "HOLD": 1, "DECLINE": 2}

@dataclass(frozen=True)
class Event:
    session_id: str
    seq: int
    type: str
    ts: datetime            # aware, +06:00
    epoch: int              # int(ts.timestamp())
    raw: dict               # validated body (treat as read-only)
    payload_hash: str       # sha256(canonical body without received_at)

@dataclass(frozen=True)
class CompiledRule:
    id: str
    priority: int
    when: dict              # condition in the spec's JSON form
    decision: str           # APPROVE | HOLD | DECLINE
    reason: str             # ACCOUNT_TAKEOVER | MULE_ACTIVITY | ... | NONE
    freeze: bool
    stop: bool

@dataclass(frozen=True)
class CompiledRuleset:
    version: str
    default_decision: str
    default_reason: str
    rules: tuple[CompiledRule, ...]     # enabled + compiled, sorted by (priority, id)
    fact_keywords: tuple[str, ...]      # built-ins + features read (no event.*, no undefined)

@dataclass(frozen=True)
class RuleOutcome:
    decision: str
    reason_codes: list[str]
    matched_rules: list[str]
    freeze: bool                        # a matched DECLINE rule has freeze
    facts: dict[str, Any]               # keyword -> value | None

class FactSource(Protocol):
    def get(self, keyword: str) -> Any: ...          # value or MISSING

class LedgerView(Protocol):
    def available(self, account_id: str) -> int: ...
    def is_confirmed_fraud(self, payee_account_id: str) -> bool: ...

class RuleEngine(Protocol):
    def decide(self, rs: CompiledRuleset, facts: FactSource) -> RuleOutcome: ...

class RuleCompiler(Protocol):
    async def compile(self, raw_ruleset: dict) -> CompiledRuleset: ...
    def prefetch(self, raw_ruleset: dict) -> None: ...

class FeatureEngine(Protocol):
    def facts_for(self, ev: Event, history: list[Event], ledger: LedgerView) -> FactSource: ...

class ApiError(Exception):
    def __init__(self, status: int, code: str):
        super().__init__(code); self.status, self.code = status, code
