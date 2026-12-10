"""Adapter: contracts.RuleCompiler (async compile / prefetch) -> the pipeline's start_ruleset(raw, previous).

A handle starts compiling at once. get(deadline) waits for it; if compilation fails or runs past the
deadline, the night keeps using the previous ruleset (RULES_UPDATE) or the raw ruleset's default
(SESSION_START), per Rule Language §1.8.
"""
from __future__ import annotations

import asyncio
import logging
import time

from app.domain.contracts import CompiledRuleset
from app.domain.pipeline import default_only

log = logging.getLogger("ruleset")


class RulesetHandle:
    def __init__(self, compiler, raw: dict | None, previous: "RulesetHandle | None"):
        self.raw, self.previous = raw, previous
        self._task = asyncio.ensure_future(compiler.compile(raw))
        self._task.add_done_callback(self._log_failure)

    def _log_failure(self, t: asyncio.Task) -> None:
        if not t.cancelled() and t.exception() is not None:
            log.error("compile failed version=%s: %r", (self.raw or {}).get("version"), t.exception())

    async def get(self, deadline: float) -> CompiledRuleset:
        try:
            remaining = max(0.0, deadline - time.monotonic())
            rs = await asyncio.wait_for(asyncio.shield(self._task), remaining)
            if rs is not None:
                return rs
        except asyncio.TimeoutError:
            log.error("compile not ready by deadline version=%s; using fallback", (self.raw or {}).get("version"))
        except Exception:
            pass                                            # logged by _log_failure
        if self.previous is not None:
            return await self.previous.get(deadline)
        return default_only(self.raw)


class HandleFactory:
    def __init__(self, compiler):
        self.compiler = compiler

    def start_ruleset(self, raw: dict | None, previous: RulesetHandle | None = None) -> RulesetHandle:
        return RulesetHandle(self.compiler, raw, previous)

    def prefetch(self, raw: dict) -> None:
        try:
            self.compiler.prefetch(raw)
        except Exception:
            log.exception("prefetch failed")
