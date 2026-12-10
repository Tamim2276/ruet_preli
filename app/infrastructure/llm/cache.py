"""Compile cache: in-memory dict + SQLite, keyed by sha256(text + PROMPT_VERSION)."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import sqlite3
import threading
import time

log = logging.getLogger("compile_cache")


def cache_key(text: str, prompt_version: str) -> str:
    return hashlib.sha256((text + "\x00" + prompt_version).encode("utf-8")).hexdigest()


class CompileCache:
    def __init__(self, path: str | None = None):
        self.mem: dict[str, dict] = {}
        self.path = path if path is not None else os.getenv("COMPILE_CACHE_PATH", "data/compile_cache.sqlite")
        self._lock = threading.Lock()
        self._db = None
        if self.path:
            try:
                os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
                self._db = sqlite3.connect(self.path, check_same_thread=False)
                self._db.execute("CREATE TABLE IF NOT EXISTS compile_cache (text_sha256 TEXT PRIMARY KEY, "
                                 "rule_text TEXT NOT NULL, compiled_json TEXT NOT NULL, model TEXT, created_at TEXT)")
                for k, v in self._db.execute("SELECT text_sha256, compiled_json FROM compile_cache"):
                    self.mem[k] = json.loads(v)
                log.info("compile cache loaded %d entries from %s", len(self.mem), self.path)
            except Exception:
                log.exception("compile cache disabled (sqlite error)")
                self._db = None

    def get(self, key: str) -> dict | None:
        return self.mem.get(key)

    def put(self, key: str, text: str, compiled: dict, model: str = "") -> None:
        self.mem[key] = compiled
        if self._db is None:
            return
        try:
            with self._lock:
                self._db.execute("INSERT OR REPLACE INTO compile_cache VALUES (?,?,?,?,?)",
                                 (key, text, json.dumps(compiled, ensure_ascii=False), model,
                                  time.strftime("%Y-%m-%dT%H:%M:%S")))
                self._db.commit()
        except Exception:
            log.exception("compile cache write failed")
