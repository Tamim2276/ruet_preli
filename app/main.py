"""Composition root: builds the FastAPI app. /decide parses the raw body itself (never 422)."""
from __future__ import annotations

import orjson
from fastapi import FastAPI, Request
from fastapi.responses import Response

from app.api.replies import ACK, Reply

app = FastAPI(title="Night Watch")


def _json(reply: Reply) -> Response:
    return Response(content=orjson.dumps(reply.body), status_code=reply.status,
                    media_type="application/json")


@app.get("/health")
async def health() -> Response:
    return _json(Reply.ok({"status": "ok"}))


@app.post("/decide")
async def decide(request: Request) -> Response:
    body = await request.body()
    try:
        data = orjson.loads(body)
    except orjson.JSONDecodeError:
        return _json(Reply.error(400, "MALFORMED_JSON"))
    if not isinstance(data, dict):
        return _json(Reply.error(400, "MALFORMED_JSON"))
    return _json(Reply.ok(ACK()))  # R1 stub; replaced by HandleEvent in R5
