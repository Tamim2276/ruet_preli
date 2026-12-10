# Night Watch

**Byte City AI Hackathon · RUET CSE Fest 2K27 · Mission 01 — Team MIST_Dreamers (Ragib · Alif · Ariful)**

Night Watch is Byte City Bank's real-time rule engine. The grader streams the events of many simulated
nights to `POST /decide`. For every event the service:

1. puts it back in its night's `seq` order (out-of-order delivery, gaps, duplicates),
2. keeps the night's ledger exact (balances, holds, hold capacity, freezes, verdicts),
3. turns the risk desk's **English** rules into exact rule JSON and evaluates them, and
4. answers synchronously, within 8 s, with the single correct response.

- **Live base URL:** `https://nightwatch.cse-app.me` (`GET /health` → `{"status":"ok"}`)
- **Video:** https://www.youtube.com/watch?v=iXgKhqCSZOo

The only AI in the system is the English → rule-JSON compiler. There is no fraud model and no
fraud check of our own: the score is only right when the official rules are applied exactly.

---

## API

| Method | Path | Response |
|---|---|---|
| GET | `/health` | `200 {"status":"ok"}` (no I/O) |
| POST | `/decide` | `200` decision body, or `400` / `409` with `{"error": CODE}`. Never 422, never 5xx by design |

Non-money events get exactly `{"decision":"ACK","reason_codes":["NONE"],"matched_rules":[],"actions":[]}`.
Money events add `balance_after`, `explanation` and (money-out that reaches the rules) `facts`.

Error codes: `MALFORMED_JSON`, `MISSING_FIELD`, `INVALID_FIELD`, `UNKNOWN_TYPE`, `UNKNOWN_SESSION`,
`UNKNOWN_ACCOUNT` (400) and `PAYLOAD_MISMATCH`, `STALE_SEQ` (409).

---

## Architecture

Clean architecture: **api → application → domain ← infrastructure**. The domain imports no framework code,
so every rule of the problem is unit-tested without HTTP or an LLM.

```mermaid
flowchart LR
  G[Grader] -->|POST /decide| API[FastAPI<br/>raw body, orjson]
  API --> V[Validator<br/>400 codes]
  V -->|Event| REG[SessionRegistry]
  REG --> ACT[SessionActor per night<br/>reorder buffer, gap timer,<br/>idempotency store]
  ACT --> PIPE[DecisionPipeline<br/>steps 1-7]
  PIPE --> LED[Ledger<br/>balances, holds, capacity,<br/>freeze, fraud payees]
  PIPE --> FS[FeatureEngine<br/>event.*, 8 built-ins, 49 features]
  PIPE --> RE[Evaluator + Combiner]
  API -. SESSION_START / RULES_UPDATE .-> COMP[RuleCompiler<br/>regex outcome + LLM condition<br/>+ validators + repair + cache]
```

| Layer | Module | What it does |
|---|---|---|
| api | `app/main.py`, `app/api/replies.py` | Composition root. Reads the raw body itself (a Pydantic model would answer 422). |
| application | `session_registry.py`, `session_actor.py` | One asyncio **actor per night** owns that night's state: no locks, isolation by construction. Reorders by `seq`, runs the gap timer, stores every reply for duplicates. |
| application | `handle_event.py`, `ruleset_handle.py` | validate → registry → actor; starts compiling a `RULES_UPDATE` as soon as it arrives. |
| domain | `validation.py` | All 400 codes, strict types (`bool` is never an `int`), strict `+06:00` timestamps. |
| domain | `ledger.py`, `pipeline.py` | Money pipeline steps 1–7: credit, frozen, insufficient funds, rules, hold capacity, freeze, apply. Verdicts. |
| domain | `facts/features.py` | The 49 history features as **data rows** (`FeatureSpec`) with one generic `compute()`. |
| domain | `facts/builtins.py`, `facts/fact_source.py` | 8 built-in facts with their scopes; `FeatureEngine` resolves `event.*` / built-in / feature / undefined. |
| domain | `rules/evaluator.py`, `rules/combiner.py` | Strict operators, `priority` then `id` order, `stop`, combine (D1). |
| infrastructure | `llm/*` | Rule compiler: deterministic outcome regex, LLM for the condition only, deterministic validators, repair loop, fallback provider, cache. |

### Money pipeline (PS §10)

```
money-in  → 1. credit, APPROVE ["NONE"], no rules (even into a frozen account)
money-out → 2. frozen?            → DECLINE ["ACCOUNT_FROZEN"]
            3. available < amount → DECLINE ["INSUFFICIENT_FUNDS"]
            4. facts (balance BEFORE the event) → evaluate rules
            5. HOLD but this hour's capacity is used up → APPROVE ["HOLD_CAPACITY_EXCEEDED"]
            6. DECLINE and a matched DECLINE rule has freeze → actions [FREEZE]
            7. APPROVE debits (+ INTERNAL credit) · HOLD reserves · DECLINE changes nothing
```

### Features and facts

- Window is inclusive on `ts`: `t − W·60 ≤ e.ts ≤ t`; only events with the **same key** as the current one count.
- The current event counts only where the table says so (`f.senders_to_cp_60m` yes, `f.payers_60m` no).
- If the current event has no value at the key, the feature is missing (e.g. `f.dev_big_60m` on an MFS_CASHOUT).
- Undefined names (`f.out_count_12m`, `undefined.risk_score`) always read as missing, so they never match.
- Distinct counts treat values of different types as different.

---

## Locked decisions

| # | Decision |
|---|---|
| D1 | Several rules match → the most severe decision wins (DECLINE > HOLD > APPROVE); `reason_codes` are the reasons of the matched rules **whose decision is the winning one** (organizer clarification), in evaluation order, de-duplicated, `NONE` dropped (`["NONE"]` if empty). No match → the ruleset default. One flag (`COMBINE`) switches to first-match. |
| D2 | A duplicate is the same `seq` with the same sha256 of the canonical body **without `received_at`**. |
| D3 | Gap: when the next `seq` is missing and a later one is waiting, wait `gap_timeout_ms`, then give the missing seq up. A late copy gets `409 STALE_SEQ`. |
| D4 | Never 422. Rules compile one by one; a rule that fails is skipped and logged. |
| D5 | Timestamps must match `YYYY-MM-DDTHH:MM:SS+06:00`. Hold capacity is counted per Dhaka clock hour of `ts`. |
| D6 | `facts` lists every built-in and feature read by any enabled rule, with no short-circuiting; missing → `null`; `event.*` and undefined names are left out. |
| D7 | `explanation` is a deterministic template, not LLM output. |
| D8 | A FRAUD verdict on a processed TRANSFER marks its payee for the rest of the night (`counterparty.confirmed_fraud`). |
| D9 | Compile cache key = sha256(rule text) + `PROMPT_VERSION`; disabled rules are not compiled; a `RULES_UPDATE` starts compiling on arrival. |

---

## Run locally

Python 3.12. Use a project-local virtual environment.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1          # Linux/macOS: source .venv/bin/activate
python -m pip install -r requirements.txt
copy .env.example .env                # fill in the LLM keys
uvicorn app.main:app --port 8000      # add --loop uvloop --http httptools on Linux
```

At startup the log says `using <module>` for each real component. A `STAND-IN` line means that module
is missing and a placeholder is used.

## Test

```powershell
python -m pytest -q                   # unit tests, all offline
python tools/replay.py --base-url http://localhost:8000 -v --file tests/scenarios/night0.json tests/scenarios/s_validation.json tests/scenarios/s_dup.json tests/scenarios/s_drop.json tests/scenarios/s_freeze.json
bash tools/smoke.sh https://nightwatch.cse-app.me   # quick check of a deployment
python tools/burst.py --base-url http://localhost:8000 --sessions 5   # 5 nights x 30 concurrent transfers
```

`tools/replay.py` is our grader. It plays a night file (Night 0 format) against a base URL, sends
out-of-order waves concurrently, rewrites `session_id` per run, and diffs every graded field. Extra
per-delivery keys: `sleep_before_ms`, `send: false` (a dropped event), `expect_status`, `raw_body`.

| Scenario | Proves |
|---|---|
| `night0.json` | The official sample, including the out-of-order wave [4, 3] and seq 6 HOLD with its facts |
| `s_validation.json` | Every 400 code inside a live night; an invalid event does not take its seq's turn |
| `s_dup.json` | Duplicate after a `RULES_UPDATE` returns the stored reply; mismatch is 409; duplicate while pending |
| `s_drop.json`, `s_drop2.json` | Dropped seq → the next one runs after the gap; the late copy gets `STALE_SEQ`; duplicate / mismatch after it |
| `s_freeze.json`, `s_freeze2.json` | DECLINE + freeze (confirmed-fraud payee / amount rule); the next money-out is `ACCOUNT_FROZEN`; money-in still credits |
| `s_burst.json` | 30 concurrent transfers on one account: exactly 20 APPROVE, 10 `INSUFFICIENT_FUNDS`, exact final balance |
| `s_capacity.json` | Hold capacity per Dhaka hour; over capacity → APPROVE `HOLD_CAPACITY_EXCEEDED`; a verdict never returns capacity |
| `s_verdict.json` | FRAUD releases a hold, LEGIT captures it and credits an INTERNAL receiver; repeated / unknown verdicts do nothing |

Arif's hand-written nights carry a `_why` key on every expectation; `s_burst`, `s_capacity`, `s_verdict`, `s_drop` and `s_freeze` are generated by `tools/make_scenarios.py`.

## Deploy

One Ubuntu VM on Azure: **nginx (HTTPS, Let's Encrypt) → uvicorn with exactly one worker** under systemd.
All night state lives in that one process's memory, so there is never more than one worker or instance.

```bash
sudo DOMAIN=<domain> EMAIL=<email> bash deploy/setup_vm.sh      # once, on the VM, from the synced code folder
VM=user@ip KEY=~/.ssh/key.pem bash deploy/redeploy.sh           # every deploy, from a laptop
```

nginx never retries a `/decide` (it would apply an event twice) and allows 30 s for requests held back for
ordering. API keys live only in `/opt/nightwatch/.env` (mode 600), never in git. The hostname has no
underscore on purpose: certificate authorities do not issue certificates for names containing `_`. A `Dockerfile` is included as an alternative.

## Team

| Who | Owns |
|---|---|
| Ragib | FastAPI app, SessionActor (ordering, gaps, idempotency), ledger + pipeline, deployment, load tests |
| Alif | Rule compiler (LLM + validators + repair), evaluator, combiner, explanation |
| Ariful | Validator, 49 features, built-in facts, scenario nights, video, submission |
