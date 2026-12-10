"""Composition root: builds the objects, wires them and creates the FastAPI app.

Teammates' modules are loaded by these exact names; until one exists, a stand-in from
app/application/interim.py is used and a WARNING is logged at startup:
  app.domain.validation.validate(body: bytes, sessions) -> Event          (Arif)
  app.domain.facts.fact_source.FeatureEngine()  .facts_for(ev, history, ledger) -> FactSource  (Arif)
  app.domain.rules.evaluator.Evaluator(combine=...)  .decide(rs, facts) -> RuleOutcome          (Alif)
  app.infrastructure.llm.compiler_graph.build_compiler() -> RuleCompiler  (async compile, prefetch) (Alif)
  app.domain.explain.explain(ev, decision, reasons, matched, facts) -> str (Alif)
"""
from __future__ import annotations

import importlib
import logging
import os
import time
from pathlib import Path


def _load_dotenv(path: Path) -> None:
    """Minimal .env loader (KEY=VALUE lines). Real environment variables win. Runs before app imports,
    because some modules read settings at import time."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if k and v and k not in os.environ:
            os.environ[k] = v


_load_dotenv(Path(__file__).resolve().parents[1] / ".env")

import orjson
from fastapi import FastAPI, Request
from fastapi.responses import Response

from app.api.replies import Reply
from app.application import interim
from app.application.handle_event import HandleEvent
from app.application.ruleset_handle import HandleFactory
from app.application.session_registry import SessionRegistry
from app.domain.pipeline import DecisionPipeline, default_explain

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("main")
reqlog = logging.getLogger("req")


def _load(module: str, name: str, fallback):
    try:
        obj = getattr(importlib.import_module(module), name)
        log.info("using %s.%s", module, name)
        return obj
    except (ImportError, AttributeError) as e:
        log.warning("STAND-IN for %s.%s (%s)", module, name, e)
        return fallback


validate = _load("app.domain.validation", "validate", interim.validate)
features = _load("app.domain.facts.fact_source", "FeatureEngine", interim.NullFeatures)()
_Evaluator = _load("app.domain.rules.evaluator", "Evaluator", None)
engine = _Evaluator(combine=os.getenv("COMBINE", "severity")) if _Evaluator else interim.DefaultEngine()
build_compiler = _load("app.infrastructure.llm.compiler_graph", "build_compiler", interim.DefaultOnlyCompiler)
explain = _load("app.domain.explain", "explain", default_explain)

handles = HandleFactory(build_compiler())
pipeline = DecisionPipeline(features, engine, handles, explain)
registry = SessionRegistry(pipeline)
handle_event = HandleEvent(validate, registry, handles)

app = FastAPI(title="Night Watch")


def _json(reply: Reply) -> Response:
    return Response(content=orjson.dumps(reply.body), status_code=reply.status, media_type="application/json")


@app.get("/health")
async def health() -> Response:
    return _json(Reply.ok({"status": "ok"}))


@app.post("/decide")
async def decide(request: Request) -> Response:
    t0 = time.monotonic()
    body = await request.body()
    reply, ev = await handle_event(body)
    reqlog.info(orjson.dumps({
        "session_id": ev.session_id if ev else None, "seq": ev.seq if ev else None,
        "type": ev.type if ev else None, "status": reply.status,
        "decision": reply.body.get("decision") or reply.body.get("error"),
        "latency_ms": round((time.monotonic() - t0) * 1000, 1)}).decode())
    return _json(reply)
