# app/domain/jtypes.py
from .contracts import MISSING


def jtype(v):
    """Strict JSON type. bool is NOT int."""
    if v is None or v is MISSING:
        return None
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, int):
        return "int"
    if isinstance(v, str):
        return "str"
    if isinstance(v, float):
        return "float"
    return "other"


def get_path(d, dotted: str):
    """Walk dicts by dotted path. MISSING if a part is absent, None, or the parent is not a dict."""
    cur = d
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return MISSING
        cur = cur[part]
        if cur is None:
            return MISSING
    return cur
