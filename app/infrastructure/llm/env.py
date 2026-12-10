"""Load LLM settings from a .env file (repo root, or ENV_FILE). Real environment variables always win.

The same file format is read by systemd on the server (deploy/nightwatch.service: EnvironmentFile=/opt/nightwatch/.env),
so one .env controls the keys and models everywhere. .env is git-ignored: never commit it.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[3]
_loaded: set[str] = set()


def load_env(path: str | os.PathLike | None = None, force: bool = False) -> dict[str, str]:
    """force=False skips loading under pytest, so offline tests never call a real LLM (pytest -m llm forces it)."""
    if not force and "pytest" in sys.modules:
        return {}
    p = Path(path or os.getenv("ENV_FILE") or _ROOT / ".env")
    if not p.is_file():
        return {}
    found: dict[str, str] = {}
    for line in p.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip().removeprefix("export ").strip(), v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
            v = v[1:-1]
        found[k] = v
        if v and (k not in os.environ or k in _loaded):   # never override a real env var
            os.environ[k] = v
            _loaded.add(k)
    return found
