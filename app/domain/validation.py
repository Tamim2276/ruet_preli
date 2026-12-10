"""Request validator (Arif). validate(body, sessions) -> Event, or raises ApiError(400, CODE).

Check order (PLAN C1):
  1. parse                      -> MALFORMED_JSON (not JSON, or not an object)
  2. envelope present + valid   -> MISSING_FIELD / INVALID_FIELD
  3. type known                 -> UNKNOWN_TYPE (non-string type -> INVALID_FIELD)
  3b. session known             -> UNKNOWN_SESSION (every type except SESSION_START)
  4. per-type required fields   -> MISSING_FIELD (absent or null)
  5. field types and values     -> INVALID_FIELD
  7. accounts known             -> UNKNOWN_ACCOUNT (money account_id; INTERNAL counterparty)
Unknown extra fields are ignored. bool is never an int.
"""
from __future__ import annotations

import hashlib
import re
from datetime import date, datetime

import orjson

from .contracts import EVENT_TYPES, MONEY_IN, MONEY_OUT, ApiError, Event

TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+06:00$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

SEGMENTS = frozenset({"STUDENT", "SALARIED", "BUSINESS", "ELDERLY", "EXPAT_FAMILY", "GENERAL"})
AGE_BANDS = frozenset({"18-25", "26-35", "36-45", "46-59", "60+"})
RAILS = frozenset({"NPSB", "BEFTN", "RTGS", "INTERNAL"})
ENTRY_MODES = frozenset({"ONLINE", "POS"})
VERDICTS = frozenset({"FRAUD", "LEGIT"})

_ABSENT = object()


def payload_hash(obj: dict) -> str:
    """PLAN D2: sha256 of the canonical body without received_at.
    Copied exactly from app/application/interim.py so we agree on duplicates."""
    canon = {k: v for k, v in obj.items() if k != "received_at"}
    return hashlib.sha256(orjson.dumps(canon, option=orjson.OPT_SORT_KEYS)).hexdigest()


# ---------- value checks (return True when the value is valid) ----------

def _is_int(v) -> bool:
    return type(v) is int                       # bool is not int


def STR(v): return type(v) is str
def BOOL(v): return type(v) is bool
def OBJ(v): return isinstance(v, dict)
def INT0(v): return _is_int(v) and v >= 0
def INT1(v): return _is_int(v) and v >= 1
def INT(v): return _is_int(v)
def AMOUNT(v): return _is_int(v) and v > 0


def ENUM(allowed):
    return lambda v: type(v) is str and v in allowed


def TS(v) -> bool:
    if type(v) is not str or not TS_RE.match(v):
        return False
    try:
        datetime.fromisoformat(v)
    except ValueError:
        return False
    return True


def DATE_OR_NULL(v) -> bool:
    if v is None:
        return True
    if type(v) is not str or not DATE_RE.match(v):
        return False
    try:
        date.fromisoformat(v)
    except ValueError:
        return False
    return True


def STR_OR_NULL(v): return v is None or type(v) is str


def ACCOUNT_LIST(v) -> bool:
    if not isinstance(v, list):
        return False
    for a in v:
        if not isinstance(a, dict):
            return False
        if not (STR(a.get("account_id")) and STR(a.get("customer_id")) and INT(a.get("balance"))):
            return False
    return True


# ---------- field specs ----------
# (dotted path, check, kind) where kind is:
#   "req"      absent or null -> MISSING_FIELD
#   "key"      the key must exist (null allowed), e.g. counterparty.first_seen
#   "opt"      absent or null is fine, e.g. memo

CUSTOMER = [
    ("customer", OBJ, "req"),
    ("customer.id", STR, "req"),
    ("customer.segment", ENUM(SEGMENTS), "req"),
    ("customer.age_band", ENUM(AGE_BANDS), "req"),
    ("customer.account_age_days", INT0, "req"),
    ("customer.last_active_days", INT0, "req"),
    ("customer.avg_monthly_out", INT0, "req"),
    ("customer.home_geo", STR, "req"),
]
MONEY = [("account_id", STR, "req"), ("amount", AMOUNT, "req")]

FIELDS: dict[str, list] = {
    "ANALYST_VERDICT": [("ref_seq", INT1, "req"), ("verdict", ENUM(VERDICTS), "req")],
    "BENEFICIARY_ADD": CUSTOMER + [
        ("beneficiary", OBJ, "req"),
        ("beneficiary.account_id", STR, "req"),
        ("beneficiary.bank", STR, "req"),
        ("beneficiary.name", STR, "req"),
    ],
    "BILL_PAY": CUSTOMER + MONEY + [("biller_category", STR, "req")],
    "CARD_TXN": CUSTOMER + MONEY + [
        ("card_id", STR, "req"),
        ("merchant", OBJ, "req"),
        ("merchant.id", STR, "req"),
        ("merchant.category", STR, "req"),
        ("merchant.country", STR, "req"),
        ("entry_mode", ENUM(ENTRY_MODES), "req"),
    ],
    "DEVICE_CHANGE": CUSTOMER + [("old_device_id", STR, "req"), ("new_device_id", STR, "req")],
    "LOGIN": CUSTOMER + [("device_id", STR, "req"), ("geo", STR, "req"), ("success", BOOL, "req")],
    "MFS_CASHOUT": CUSTOMER + MONEY + [
        ("agent_id", STR, "req"), ("geo", STR, "req"), ("memo", STR_OR_NULL, "opt"),
    ],
    "PASSWORD_RESET": CUSTOMER + [("device_id", STR, "req"), ("method", STR, "req")],
    "REMITTANCE_IN": CUSTOMER + MONEY + [("source_country", STR, "req")],
    "RULES_UPDATE": [("rules", OBJ, "req")],
    "SALARY_CREDIT": CUSTOMER + MONEY + [("source", STR, "req")],
    "SESSION_END": [],
    "SESSION_START": [
        ("config", OBJ, "req"),
        ("config.night_start", TS, "req"),
        ("config.night_end", TS, "req"),
        ("config.hold_capacity_per_hour", INT0, "req"),
        ("config.gap_timeout_ms", INT0, "req"),
        ("config.accounts", ACCOUNT_LIST, "req"),
        ("config.rules", OBJ, "req"),
    ],
    "SIM_SWAP": CUSTOMER,
    "TRANSFER": CUSTOMER + MONEY + [
        ("rail", ENUM(RAILS), "req"),
        ("device_id", STR, "req"),
        ("geo", STR, "req"),
        ("counterparty", OBJ, "req"),
        ("counterparty.account_id", STR, "req"),
        ("counterparty.bank", STR, "req"),
        ("counterparty.name", STR, "req"),
        ("counterparty.first_seen", DATE_OR_NULL, "key"),
        ("memo", STR_OR_NULL, "opt"),
    ],
}
assert set(FIELDS) == set(EVENT_TYPES)


def _lookup(obj: dict, path: str):
    """Return (parent_is_dict, value). value is _ABSENT when the key is missing."""
    cur = obj
    parts = path.split(".")
    for p in parts[:-1]:
        if not isinstance(cur, dict):
            return False, _ABSENT
        cur = cur.get(p)
    if not isinstance(cur, dict):
        return False, _ABSENT
    return True, cur.get(parts[-1], _ABSENT)


def _fail(code: str):
    raise ApiError(400, code)


def validate(body: bytes, sessions) -> Event:
    # 1. parse
    try:
        obj = orjson.loads(body)
    except (orjson.JSONDecodeError, TypeError, ValueError):
        _fail("MALFORMED_JSON")
    if not isinstance(obj, dict):
        _fail("MALFORMED_JSON")

    # 2. envelope: present first, then valid
    for k in ("session_id", "seq", "type", "ts", "received_at"):
        if obj.get(k) is None:
            _fail("MISSING_FIELD")
    if not STR(obj["session_id"]) or not INT1(obj["seq"]) or not STR(obj["received_at"]):
        _fail("INVALID_FIELD")
    if not STR(obj["type"]):
        _fail("INVALID_FIELD")
    if not TS(obj["ts"]):
        _fail("INVALID_FIELD")

    # 3. type known
    t = obj["type"]
    if t not in EVENT_TYPES:
        _fail("UNKNOWN_TYPE")

    # 3b. session known (PS 8.4: each invalid test event has exactly one problem, so this order
    #     only matters for multi-problem events; checking the session early matches test_api.py)
    accounts = None
    if t != "SESSION_START":
        accounts = sessions.accounts_of(obj["session_id"])
        if accounts is None:
            _fail("UNKNOWN_SESSION")

    spec = FIELDS[t]
    # 4. required fields present (only where the parent block is an object; a bad block is INVALID in step 5)
    for path, _check, kind in spec:
        parent_ok, v = _lookup(obj, path)
        if not parent_ok:
            continue
        if kind == "req" and (v is _ABSENT or v is None):
            _fail("MISSING_FIELD")
        if kind == "key" and v is _ABSENT:
            _fail("MISSING_FIELD")

    # 5. types and values
    for path, check, kind in spec:
        parent_ok, v = _lookup(obj, path)
        if not parent_ok:
            _fail("INVALID_FIELD")             # e.g. customer is a string
        if kind == "opt" and (v is _ABSENT or v is None):
            continue
        if not check(v):
            _fail("INVALID_FIELD")

    # 7. accounts
    if accounts is not None:
        if t in MONEY_IN or t in MONEY_OUT:
            if obj["account_id"] not in accounts:
                _fail("UNKNOWN_ACCOUNT")
            if t == "TRANSFER" and obj["rail"] == "INTERNAL" and obj["counterparty"]["account_id"] not in accounts:
                _fail("UNKNOWN_ACCOUNT")

    ts = datetime.fromisoformat(obj["ts"])
    return Event(obj["session_id"], obj["seq"], t, ts, int(ts.timestamp()), obj, payload_hash(obj))
