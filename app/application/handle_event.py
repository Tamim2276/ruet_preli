"""HandleEvent use case: validate -> registry/actor -> pipeline (PLAN §4.4)."""
from __future__ import annotations

import logging
import time
from typing import Callable

from app.api.replies import ACK, Reply
from app.domain.contracts import ApiError, Event

log = logging.getLogger("handle")
DEADLINE_S = 7.5


class HandleEvent:
    def __init__(self, validate: Callable, registry, handles):
        self.validate, self.registry, self.handles = validate, registry, handles

    async def __call__(self, body: bytes) -> tuple[Reply, Event | None]:
        deadline = time.monotonic() + DEADLINE_S
        try:
            ev = self.validate(body, self.registry)
        except ApiError as e:
            return Reply.error(e.status, e.code), None
        except Exception:
            log.exception("validator crashed")
            return Reply.error(400, "MALFORMED_JSON"), None
        try:
            if ev.type == "SESSION_START":
                return await self.registry.start(ev, deadline), ev
            actor = await self.registry.get(ev.session_id, deadline)
            if ev.type == "RULES_UPDATE":
                self.handles.prefetch(ev.raw["rules"])          # D9: start compiling before it is in order
            return await actor.submit(ev, deadline), ev
        except ApiError as e:
            return Reply.error(e.status, e.code), ev
        except Exception:
            log.exception("handle crashed session=%s seq=%s", ev.session_id, ev.seq)
            return Reply.ok(ACK()), ev
