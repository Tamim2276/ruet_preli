"""Fact resolution (Arif). Ragib's engine loads FeatureEngine from here.

EventFacts.get(keyword):
  "event.<path>"  -> get_path(ev.raw, path)   (missing if absent or null; "" is a value)
  built-in name   -> builtins.BUILTINS
  feature name    -> features.FEATURES
  anything else   -> MISSING (undefined names never match)
Values are cached per keyword for the event.
"""
from __future__ import annotations

from ..contracts import MISSING
from ..jtypes import get_path
from .builtins import BUILTINS
from .features import FEATURES, compute


class EventFacts:
    def __init__(self, ev, history, ledger):
        self.ev, self.history, self.ledger = ev, history, ledger
        self._cache: dict = {}

    def get(self, keyword):
        if keyword in self._cache:
            return self._cache[keyword]
        v = self._resolve(keyword)
        self._cache[keyword] = v
        return v

    def _resolve(self, k):
        if not isinstance(k, str):
            return MISSING
        if k.startswith("event."):
            return get_path(self.ev.raw, k[len("event."):])
        fn = BUILTINS.get(k)
        if fn is not None:
            return fn(self.ev, self.history, self.ledger)
        spec = FEATURES.get(k)
        if spec is not None:
            return compute(spec, self.ev, self.history)
        return MISSING


class FeatureEngine:
    """No-arg constructor. facts_for(ev, history, ledger) -> FactSource.
    history = earlier processed events in seq order (current event NOT included)."""

    def facts_for(self, ev, history, ledger):
        return EventFacts(ev, history, ledger)
