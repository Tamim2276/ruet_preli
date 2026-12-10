from __future__ import annotations

from dataclasses import dataclass


def ACK() -> dict:
    """A fresh plain ACK body (never share one mutable dict between replies)."""
    return {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}


@dataclass(frozen=True)
class Reply:
    status: int
    body: dict

    @staticmethod
    def ok(body: dict) -> "Reply":
        return Reply(200, body)

    @staticmethod
    def error(status: int, code: str) -> "Reply":
        return Reply(status, {"error": code})
