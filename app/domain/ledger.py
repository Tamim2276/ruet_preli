"""In-memory aggregate for one night (PLAN §5.4). Implements the LedgerView protocol."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from .contracts import Event


@dataclass
class Account:
    id: str
    customer_id: str
    available: int
    frozen: bool = False


@dataclass
class Hold:
    account_id: str
    amount: int
    internal_payee: str | None          # receiving A- account of a held INTERNAL transfer
    status: str = "OPEN"                # OPEN | RELEASED | CAPTURED


@dataclass
class SessionState:
    session_id: str
    capacity: int                       # hold_capacity_per_hour
    gap_ms: int
    accounts: dict[str, Account]
    history: list[Event] = field(default_factory=list)       # processed, seq order
    by_seq: dict[int, Event] = field(default_factory=dict)
    holds: dict[int, Hold] = field(default_factory=dict)     # key = held event's seq
    holds_used: Counter = field(default_factory=Counter)      # "YYYY-MM-DDTHH" (Dhaka) -> final HOLDs
    fraud_payees: set[str] = field(default_factory=set)
    ruleset: Any = None                                       # RulesetHandle: await .get(deadline)
    raw_ruleset: dict | None = None                           # the English ruleset in force (for defaults)

    # ---- LedgerView ----
    def available(self, account_id: str) -> int:
        return self.accounts[account_id].available

    def is_confirmed_fraud(self, payee_account_id: str) -> bool:
        return payee_account_id in self.fraud_payees

    @staticmethod
    def from_start(ev: Event) -> "SessionState":
        cfg = ev.raw["config"]
        accounts = {a["account_id"]: Account(a["account_id"], a.get("customer_id"), a["balance"])
                    for a in cfg["accounts"]}
        return SessionState(session_id=ev.session_id, capacity=cfg["hold_capacity_per_hour"],
                            gap_ms=cfg.get("gap_timeout_ms", 1500), accounts=accounts,
                            raw_ruleset=cfg.get("rules"))
