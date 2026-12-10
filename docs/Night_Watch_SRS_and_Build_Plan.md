# NIGHT WATCH: SRS + 3-Hour Build Plan

**Byte City AI Hackathon · RUET CSE Fest 2K27 · Mission 01 (online preliminary)**
**Team:** Ragib (engine + hosting) · Alif (rules AI) · Arif (facts, validation, video)
**Hard lock: 22:00 BST.** Base URL, GitHub repo and explanation video must all be submitted by then. Our plan runs 19:00 → **21:50 submit**, which leaves 10 minutes of buffer.

> **Goal in one line:** a FastAPI service that, for every event, puts it back in `seq` order, keeps each night's ledger exact, turns the desk's English rules into the exact rule JSON, evaluates them, and answers synchronously within 8 s.

---

## 0. Read this first (everyone, 3 minutes)

**What earns marks (Problem Statement §11):** Facts & features 18 · Rule engine 14 · Concurrency 12 · Out-of-order 12 · Consequences (Taka) 12 · Ledger 10 · Idempotency 9 · Validation 7 · Isolation 6. Every graded field is compared exactly. A frontend is not judged.

### Hard truths
1. **No model training.** The rules doc says adding your own fraud checks, however sensible, makes answers wrong. The Taka score is 1.0 only when the official rules are applied exactly. A fraud classifier can only lose marks. The only AI in this system is the **English → rule-JSON compiler** (Alif). Alif's RTX 5060 Ti runs a local LLM for compiler evaluation, paraphrase generation and offline fallback, not for training.
2. **One process, one worker, one instance.** State lives in memory per `session_id`. Never use `--workers > 1`, autoscaling or serverless (Vercel, Lambda).
3. **Never answer 422.** A 422 is never the expected answer. Always ACK `SESSION_START` and `RULES_UPDATE`, and compile in the background if needed. A rule that will not compile is skipped, which is the closest you can get to correct.
4. **Parse the raw body yourself.** Pydantic body models make FastAPI answer 422 on bad JSON. The grader wants `400 {"error":"MALFORMED_JSON"}`.
5. **`bool` is not `int`.** In Python, `isinstance(True, int)` is `True` and `True == 1`. Use one strict `jtype()` helper everywhere: validation, evaluator, distinct counts.
6. **Ignore `received_at`.** Order comes from `seq`. Time math uses `ts`.
7. **Build, test, then move on.** Each step below ends with a test. Night 0 replay is our grader, so run it after every merge.

### Locked decisions (agree at kickoff; change only with all three present)

| # | Decision | Why |
|---|---|---|
| **D1** | **When several rules match:** the final decision is the most severe matched decision (DECLINE > HOLD > APPROVE). `reason_codes` lists the matched rules' reasons in evaluation order, de-duplicated, with `NONE` dropped; if the list ends up empty it is `["NONE"]`. If nothing matches: `default.decision`, `[default.reason]`. Freeze happens if any matched DECLINE rule has `freeze`. | Neither PDF states the combine rule (we searched both texts). "The final decision is DECLINE and any matched DECLINE rule has freeze" (PS §10.2 step 6) implies aggregation. Put it in **one class `Combiner`** behind a flag `COMBINE = "severity" \| "first"` so it can be flipped in one line. **At kickoff, read the Participant Guidelines for a sentence that settles this.** |
| **D2** | A duplicate is detected by sha256 of the canonical JSON body **minus `received_at`**. | Same `seq` + same payload means duplicate. `received_at` is network metadata. |
| **D3** | **Gap timer:** when the head `seq` is missing and at least one later `seq` is buffered, wait `gap_timeout_ms` from that moment. Then mark the head SKIPPED and move on; each missing seq gets its own wait. A late copy of a skipped seq gets `409 STALE_SEQ`. | PS §6.2. A late copy arrives at least 4 s after its slot was given up. |
| **D4** | Never 422 (hard truth 3). Compile rule by rule; a failure is skipped and logged. | Rule Language §1.8 |
| **D5** | Timestamps are strict: `^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+06:00$` plus `datetime.fromisoformat`. The hour bucket for hold capacity is `ts` truncated to the hour (`YYYY-MM-DDTHH`). | PS §7.2, §10.3 |
| **D6** | `facts` holds every built-in and feature keyword read by any **enabled** rule of the live ruleset. Compute them for every money-out event that reaches step 4, with no short-circuiting; missing values become `null`; `event.*` and undefined names are left out. | PS §8.2 (Night 0 seq 6 echoes the facts of R-ATO-02, which did not match) |
| **D7** | `explanation` is a deterministic template, not LLM output. | It is not scored, and a template costs no latency. |
| **D8** | A FRAUD verdict on a processed TRANSFER, whatever its decision, marks that transfer's payee for the rest of the night. A verdict on an unknown, skipped or future seq has no effect. | PS §10.4 |
| **D9** | The compile cache key is sha256(rule text) + `PROMPT_VERSION`. Disabled rules are not compiled. A `RULES_UPDATE` starts compiling **as soon as it arrives**, before it is in order. | Determinism and latency |

---

## 1. Timeline (BST)

| Time | Ragib: engine + hosting | Alif: rules AI | Arif: facts, gatekeeper, video | Gate |
|---|---|---|---|---|
| **18:55–19:05** | Repo, skeleton, hosting service created | API key returns JSON; `ollama pull qwen3:14b` | Read §4.7 and §3.3 | **Kickoff:** D1–D9 and `contracts.py` (Appendix A) agreed |
| **19:05–19:45** Sprint 1 | R1 skeleton + deploy · R2 replay tool · R3 actor v1 | A1 evaluator + truth-table tests · A2 compiler v1 (both Night 0 texts compile exactly) | C1 validator + tests · C2 feature engine core + first 20 features | **G1 19:45:** prod `/health` is 200; all unit tests green |
| **19:45–20:35** Sprint 2 | R3 actor done (gap, dup, stale) · R4 ledger + pipeline · R5 wiring | A3 validators + repair graph + cache + parallel compile + async ACK · A4 fact collector + explanation | C3 remaining features + built-ins + tests · C4 scenario nights | **G2 20:35:** Night 0 replay 100% green locally |
| **20:35–21:10** Sprint 3 | R6 prod deploy · burst, isolation and drop tests on prod · keep-warm | A5 compiler eval with local Qwen paraphrases · prompt fixes · hedged fallback | C5 scenario suite on prod · bug fixes · video script | **G3 21:10:** prod passes Night 0 and the scenario suite |
| **21:15** | **CODE FREEZE.** P0 fixes only, and re-run the replay after every deploy. | | | |
| **21:15–21:40** | Record a 45 s architecture segment; watch prod logs | Record a 45 s compiler segment; README | **Lead recording, edit, upload** | Video link opens in an incognito window |
| **21:40–21:50** | Final prod check; pinger on | Final README push | **Submit the form** (URL, repo, video) | Screenshot of the confirmation |
| **21:50–22:00** | Buffer. **No commits or redeploys after 22:00.** | | | |

**If a gate is red:** the owner keeps the component and whoever is greenest pairs with them for 15 minutes. Cut stretch items first (§11).

---

## 2. Ownership

| Area | Owner | Reviewer | Marks at stake |
|---|---|---|---|
| FastAPI skeleton, error mapping, replay tool | Ragib | Arif | all |
| **SessionActor:** ordering, gap timeout, duplicates, mismatch, stale, isolation, concurrency | **Ragib** | Alif | OOO 12, Idempotency 9, Concurrency 12, Isolation 6 |
| **Ledger + DecisionPipeline** (steps 1–7): holds, capacity, freeze, verdicts, INTERNAL credit | **Ragib** | Arif | Ledger 10, Consequences 12 |
| **Hosting**, secrets, keep-warm, monitoring, load tests | **Ragib** | n/a | uptime affects everything |
| **Rule compiler:** regex outcome + LLM condition + validators + LangGraph repair + cache + fallback | **Alif** | Ragib | Rule engine 14, and Facts 18 (a wrong fact name means wrong facts) |
| **Evaluator:** strict operators, priority/id order, stop, combiner, fact collector, explanation | **Alif** | Arif | Rule engine 14 |
| **Local LLM** on the RTX 5060 Ti (Qwen3-14B via Ollama): compiler eval set, paraphrases, offline fallback | **Alif** | n/a | compiler accuracy |
| **Validator** (all 400 codes) | **Arif** | Ragib | Validation 7 |
| **Feature engine** (49 keywords, table-driven) + built-in facts | **Arif** | Alif | Facts & features 18 |
| Scenario nights, **video**, README, **submission** | **Arif** | all | tie-break |

**Frontend (TypeScript):** skip it, because it is not judged. The video demo uses the replay tool's terminal output plus an optional read-only `GET /debug/session/{id}`.

---

## 3. Software Requirements Specification

### 3.1 Purpose and scope
Night Watch is Byte City Bank's real-time rule engine. The grader streams the events of many small simulated nights (`session_id`) to `POST /decide`. For each event the service must (1) put it in its place in the night's order, (2) keep the night's state (balances, holds, freezes, history), (3) apply the live ruleset, which is written in English and replaced mid-night, and (4) return the single correct response synchronously.

**Out of scope:** UI, auth, real payments, ML scoring, multi-instance scale-out.

### 3.2 Definitions
- **Night / session:** one `session_id`, with events `seq = 1..N`. seq 1 is `SESSION_START` and seq N is `SESSION_END`.
- **Money-in:** `SALARY_CREDIT`, `REMITTANCE_IN`.
- **Money-out:** `TRANSFER`, `MFS_CASHOUT`, `CARD_TXN`, `BILL_PAY`.
- **Money events:** money-in and money-out together.
- **History:** every valid, non-duplicate event already processed in this night, in seq order, whatever decision it got.
- **Available balance:** opening balance + credits − approved debits − open hold reservations.
- **Gap:** the next expected seq is missing while a later seq is waiting.

### 3.3 Functional requirements

**API**
- **FR-API-1** `GET /health` returns 200 `{"status":"ok"}` in under 50 ms with no I/O.
- **FR-API-2** `POST /decide` takes one JSON object and returns 200 with a response, or 400/409 with `{"error": CODE}`. It never returns 422 or 5xx by design.
- **FR-API-3** Every request is answered within 8 s, including events held back for ordering. The internal deadline is 7.5 s.

**Validation (400).** An invalid event changes no state, is not stored, and does not take its seq's turn.
- **FR-VAL-1** `MALFORMED_JSON`: the body is not JSON, or not a JSON object.
- **FR-VAL-2** `MISSING_FIELD`: a required field is absent or `null`. This covers the envelope (`session_id, seq, type, ts, received_at`), the per-type fields (PS §7.3) and nested block fields. Exceptions: `memo` may be absent or null; the `counterparty.first_seen` **key** is required but its value may be null.
- **FR-VAL-3** `INVALID_FIELD`: wrong type or impossible value. Examples: non-int or bool `seq`/`amount`; `amount ≤ 0`; unknown `rail`, `entry_mode`, `verdict`, `segment` or `age_band`; malformed `ts` or `first_seen` date; non-bool `success`; a block that is not an object.
- **FR-VAL-4** `UNKNOWN_TYPE`: `type` is not one of the 14 event types.
- **FR-VAL-5** `UNKNOWN_SESSION`: any event other than `SESSION_START` for a session that has had no `SESSION_START`.
- **FR-VAL-6** `UNKNOWN_ACCOUNT`: a money event's `account_id` is not in `config.accounts`, or an INTERNAL transfer's `counterparty.account_id` is not.

**Sequencing and idempotency**
- **FR-SEQ-1** Process each session's events strictly in seq order. seq 1 (`SESSION_START`) arrives alone.
- **FR-SEQ-2** Buffer out-of-order events and hold their HTTP requests open until they are processed.
- **FR-SEQ-3** Gap timeout as in D3.
- **FR-SEQ-4** A duplicate (same seq, same payload) gets exactly the stored first response (status and body), even after a rules change. This also applies while the original is still buffered: both requests get the same answer.
- **FR-SEQ-5** Same seq with a different payload: `409 PAYLOAD_MISMATCH`, not stored.
- **FR-SEQ-6** A seq that was already given up: `409 STALE_SEQ`, not stored.
- **FR-SEQ-7** Sessions are fully isolated and run concurrently.

**Rules**
- **FR-RUL-1** The live ruleset comes from `SESSION_START.config.rules` and is replaced wholesale by each `RULES_UPDATE` for later seqs.
- **FR-RUL-2** Compile each enabled rule's English `text` into `{when, then:{decision, reason, freeze}, stop}` using the keyword table and §1.7 conventions. A name the table does not define becomes undefined and always reads as missing.
- **FR-RUL-3** Evaluate enabled rules in order of `priority` ascending, then `id` in ascending code-point order. Stop after a matching stop rule. Combine as in D1.
- **FR-RUL-4** Operators follow Rule Language §1.4 exactly: strict types; a missing fact is false for every operator except `is_missing` (including `neq` and `not_in`); `contains_any` uses NFC + lower-case on both sides.
- **FR-RUL-5** The same rule text always yields the same compiled rule (cache).

**Facts and features**
- **FR-FAC-1** `event.<path>`: missing if absent or null; `""` counts as present; array elements cannot be addressed.
- **FR-FAC-2** Built-ins, each with its scope (money-out only or TRANSFER only): `account.balance`, `txn.hour`, `txn.geo_is_home`, `txn.amount_pct_of_monthly_avg`, `counterparty.is_new`, `counterparty.first_seen_days`, `counterparty.confirmed_fraud`, `counterparty.mins_since_beneficiary_add`.
- **FR-FAC-3** The 49 feature keywords per §4.7: key match; inclusive window `[t−W, t]` on `ts`; the current event is included only where the table says so; defaults as given.
- **FR-FAC-4** The response `facts` follow D6.

**Ledger and pipeline (money events, PS §10)**
- **FR-LED-1** Opening balances come from `config.accounts`.
- **FR-LED-2** Steps 1–7 run in order. The first step that produces a response ends the pipeline, except that steps 5–7 always follow step 4.
- **FR-LED-3** APPROVE debits, HOLD reserves, DECLINE changes nothing. Money-in is always credited, even to a frozen account. An approved INTERNAL transfer credits the receiver immediately; a held INTERNAL transfer credits it only on LEGIT.
- **FR-LED-4** Hold capacity is counted per Dhaka clock-hour of the event's `ts`. Only final HOLDs consume it, and it never comes back within that hour.
- **FR-LED-5** Freeze as in step 6. A frozen account declines every later money-out at step 2. A freeze is permanent for the night.
- **FR-LED-6** `ANALYST_VERDICT` as in PS §10.4. The response is ACK.
- **FR-LED-7** `balance_after` is the available balance after the event, on money events only. `explanation` appears on every money event.

**Response**
- **FR-RES-1** Every non-money event gets exactly `{"decision":"ACK","reason_codes":["NONE"],"matched_rules":[],"actions":[]}`.
- **FR-RES-2** Enum strings are exact. `actions` is `[]` or one `FREEZE`.

### 3.4 Non-functional requirements
| ID | Requirement |
|---|---|
| NFR-1 Latency | p95 under 300 ms for non-compile events, excluding intentional gap waits. `SESSION_START`/`RULES_UPDATE` ACK within 6.5 s. |
| NFR-2 Load | Bursts of about 30 concurrent requests across several nights on a 0.5–1 vCPU instance. |
| NFR-3 Availability | Up continuously from 22:00 on 10 Dec to 22:00 on 12 Dec. Health answers within 90 s of the first call, and the service never sleeps. |
| NFR-4 Determinism | The same night gives the same responses: compile cache, temperature 0, ordered iteration. Wall-clock time is used only by the gap timer. |
| NFR-5 Security | API keys live only in host env vars. The repo is public and has no secrets in its history. Memos are data and are never sent to an LLM. |
| NFR-6 Observability | One JSON log line per request (session, seq, type, status, decision, wait_ms, latency_ms). Compile logs record model, latency and validator result. |
| NFR-7 Maintainability | Clean architecture. The domain layer has no framework imports. Every FR group has at least one unit test. |

### 3.5 Acceptance criteria (mapped to marks)
| Dimension | Acceptance test |
|---|---|
| Facts & features (18) | Unit test for every feature family (count, distinct, sum, max, latest, mins_since; current-included vs not; key missing) plus Night 0 seq 6 facts |
| Rule engine (14) | Operator truth table (types, missing, `not`, empty `all`/`any`, NFC); ordering by priority then id; stop; combiner; Night 0 R-2 compiled exactly |
| Concurrency (12) | 30 concurrent TRANSFERs on one account: no overdraft, exact final balance |
| Out-of-order (12) | Night 0 wave [4,3]; shuffled block [7,5,6]; drop + late copy gives STALE |
| Consequences (12) | Freeze + later decline; HOLD + FRAUD release; LEGIT capture |
| Ledger (10) | balance_after on every money event; INTERNAL credit; capacity |
| Idempotency (9) | Duplicate after a RULES_UPDATE returns the identical response; payload mismatch gives 409 |
| Validation (7) | One test per 400 code; an invalid event does not take its seq's turn |
| Isolation (6) | 5 nights in parallel with the same account ids |

---

## 4. System design

### 4.1 Architecture

```mermaid
flowchart LR
  G[Grader] -->|POST /decide| API[FastAPI routes<br/>raw body, orjson]
  API --> V[Validator<br/>400 codes]
  V -->|Event| REG[SessionRegistry]
  REG --> ACT[SessionActor per night<br/>reorder buffer, gap timer,<br/>idempotency store]
  ACT --> PIPE[DecisionPipeline<br/>steps 1-7]
  PIPE --> LED[Ledger<br/>balances, holds, capacity,<br/>freeze, fraud payees]
  PIPE --> FS[FactSource<br/>event.*, built-ins, 49 features]
  PIPE --> RE[RuleEngine<br/>evaluator + combiner]
  RE --> RS[(Compiled ruleset<br/>future per night)]
  API -. SESSION_START / RULES_UPDATE .-> COMP[RuleCompiler<br/>LangGraph]
  COMP --> CACHE[(Compile cache<br/>memory + SQLite)]
  COMP --> L1[API LLM primary]
  COMP --> L2[API LLM secondary]
  COMP -. dev / eval .-> OLL[Ollama Qwen3-14B<br/>Alif's 5060 Ti]
  ACT -. write-behind .-> DB[(SQLite WAL<br/>events, responses, rulesets)]
```

### 4.2 Clean architecture: layers and folders
The dependency rule: **api → application → domain ← infrastructure**. The domain imports nothing outward; infrastructure implements the domain ports.

```
nightwatch/
  app/
    main.py                       # composition root: builds objects, wires DI, creates FastAPI app
    api/
      routes.py                   # /health, /decide: raw body -> HandleEvent -> JSONResponse
      replies.py                  # Reply(status, body), ACK constant, error(code)
    application/
      handle_event.py             # HandleEventUseCase: validate -> registry -> actor
      session_registry.py         # session_id -> SessionActor; SESSION_START creation + dup seq 1
      session_actor.py            # ORDERING, gap timer, duplicates, stale, mismatch (Ragib)
    domain/
      contracts.py                # Appendix A: shared types + ports (agreed at kickoff)
      jtypes.py                   # jtype(), get_path(), MISSING
      validation.py               # pure 400 rules (Arif)
      ledger.py                   # SessionState, Account, Hold (Ragib)
      pipeline.py                 # DecisionPipeline steps 1-7 + verdicts (Ragib)
      explain.py                  # explanation template (Alif)
      rules/
        catalog.py                # SINGLE SOURCE: keyword table, enums, event paths (Alif + Arif)
        evaluator.py              # operators, ordering, stop (Alif)
        combiner.py               # D1 strategy (Alif)
      facts/
        features.py               # FeatureSpec table + generic engine (Arif)
        builtins.py               # account.balance, txn.*, counterparty.* (Arif)
        fact_source.py            # resolves event.* / built-in / feature / undefined (Arif)
    infrastructure/
      llm/
        providers.py              # async API clients + Ollama client (Alif)
        prompt.py                 # system prompt + few-shots, built from catalog.py (Alif)
        outcome.py                # deterministic outcome regex (Alif)
        validators.py             # deterministic compile checks (Alif)
        compiler_graph.py         # LangGraph: outcome -> llm -> validate -> repair -> fallback (Alif)
        cache.py                  # compile cache: dict + SQLite (Alif)
      persistence/
        sqlite_log.py             # write-behind worker (stretch, Ragib)
  tests/
    unit/        test_validation.py test_evaluator.py test_features.py test_builtins.py
                 test_ledger.py test_actor.py test_compiler_night0.py test_outcome.py
    scenarios/   night0.json s_dup.json s_drop.json s_burst.json s_capacity.json
                 s_freeze.json s_verdict.json s_isolation.json s_types.json
  tools/
    replay.py           # OUR GRADER: plays a night file against BASE_URL and diffs (Ragib)
    gen_cases.py        # random rule AST -> desk-style English -> (text, gold) pairs (Alif)
    paraphrase.py       # local Qwen paraphrases of gen_cases texts (Alif, GPU)
    compiler_eval.py    # exact-match accuracy of the compiler on the case set (Alif)
  requirements.txt  Dockerfile  README.md  .env.example  .gitignore
```

### 4.3 Request lifecycle (Night 0 out-of-order wave [4, 3])

```mermaid
sequenceDiagram
  participant G as Grader
  participant A as API + Validator
  participant S as SessionActor S-014
  participant P as Pipeline
  G->>A: seq 4 SIM_SWAP
  A->>S: submit(seq 4)
  Note over S: next = 3 is missing, so buffer 4<br/>and start the gap timer (1500 ms)
  G->>A: seq 3 LOGIN (at most 100 ms later)
  A->>S: submit(seq 3)
  S->>P: process 3, ACK
  S->>P: process 4, ACK
  S-->>A: resolve futures for 3 and 4
  A-->>G: 200 ACK (seq 3), 200 ACK (seq 4)
```

### 4.4 HandleEvent use case (Ragib)
```python
async def handle(body: bytes) -> Reply:
    ev = validator.parse(body, registry)            # returns Event or raises ApiError(400, CODE)
    if ev.type == "SESSION_START":
        return await registry.start(ev)             # creates state + actor, compiles (<= 6 s), ACK; dup seq 1 -> stored
    actor = registry.get(ev.session_id)
    if ev.type == "RULES_UPDATE":
        compiler.prefetch(ev.raw["rules"])          # D9: start compiling now, out of order is fine
    try:
        return await asyncio.wait_for(actor.submit(ev), timeout=7.5)
    except asyncio.TimeoutError:
        log.error(...); return ACK_OR_LAST_RESORT   # should never happen; log loudly
```

### 4.5 SessionActor: ordering, gaps and idempotency (Ragib)
**Pattern:** one asyncio task per night (actor model) owns that night's state. No locks are needed because only the actor mutates the state, and isolation holds by construction. Full code is in Appendix D.

Invariants:
- Every seq below `next_seq` is either in `done` (it has a stored reply) or in `skipped`.
- `pending` only holds seqs at or above `next_seq`.
- `gap_since` is set if and only if `next_seq` is missing and `pending` is non-empty.

| Arrival case | Reply |
|---|---|
| seq in `done`, same hash | the stored reply (status + body) |
| seq in `done`, different hash | 409 `PAYLOAD_MISMATCH` |
| seq in `skipped` | 409 `STALE_SEQ` |
| seq in `pending`, same hash | join the waiters (same reply later) |
| seq in `pending`, different hash | 409 `PAYLOAD_MISMATCH` |
| new seq | add to `pending`, then drain |

### 4.6 Decision pipeline (Ragib), PS §10.2
```
money-in  → 1. credit, APPROVE ["NONE"], no rules
money-out → 2. frozen?            → DECLINE ["ACCOUNT_FROZEN"]     (matched [], actions [])
            3. available < amount → DECLINE ["INSUFFICIENT_FUNDS"]
            4. rules: facts (balance BEFORE the effect) → evaluate → RuleOutcome
            5. HOLD and capacity[hour(ts)] used up → APPROVE ["HOLD_CAPACITY_EXCEEDED"] (matched_rules kept)
            6. final DECLINE and a matched DECLINE rule has freeze → actions [FREEZE], account frozen
            7. apply: APPROVE debits (+ INTERNAL credit) · HOLD reserves · DECLINE nothing → balance_after
non-money → ACK (RULES_UPDATE swaps the ruleset handle; ANALYST_VERDICT resolves the hold and marks the fraud payee)
every processed event → history.append(ev); by_seq[seq] = ev
```
Full code is in Appendix F.

### 4.7 Feature engine: the complete table (Arif)
The window is inclusive: `t − W·60 ≤ e.ts ≤ t`. Only events with the **same key value** as the current event count. If the current event has no value at the key, the feature is **missing**. `OUT` means TRANSFER, MFS_CASHOUT, CARD_TXN and BILL_PAY.

| Keyword | Event types | Key (same as current) | Aggregation | W (min) | Current counts? | Filter | None → |
|---|---|---|---|---|---|---|---|
| f.agents_90m | MFS_CASHOUT | account_id | distinct agent_id | 90 | **yes** | | 0 |
| f.bills_20m | BILL_PAY | account_id | count | 20 | no | | 0 |
| f.card_30m | CARD_TXN | card_id | count | 30 | no | | 0 |
| f.card_cnt_5m | CARD_TXN | card_id | count | 5 | no | | 0 |
| f.card_count_10m | CARD_TXN | card_id | count | 10 | no | | 0 |
| f.card_max_120m | CARD_TXN | card_id | max amount | 120 | **yes** | | missing |
| f.card_max_30m | CARD_TXN | card_id | max amount | 30 | no | | missing |
| f.card_txn_15m | CARD_TXN | card_id | count | 15 | no | | 0 |
| f.cash_count_60m | MFS_CASHOUT | **customer.id** | count | 60 | no | | 0 |
| f.cash_max_45m | MFS_CASHOUT | account_id | max amount | 45 | no | | missing |
| f.cashouts_10m | MFS_CASHOUT | account_id | count | 10 | no | | 0 |
| f.cp_senders_30m | TRANSFER | counterparty.account_id | distinct account_id | 30 | **yes** | | 0 |
| f.cust_amt_60m | TRANSFER, LOGIN | customer.id | sum amount (skip events without amount) | 60 | no | | 0 |
| f.dev_big_60m | TRANSFER, MFS_CASHOUT | device_id | count | 60 | no | amount ≥ 10000 | 0 |
| f.dev_fail_30m | LOGIN | device_id | count | 30 | no | success is false | 0 |
| f.dev_people_60m | LOGIN, TRANSFER | device_id | distinct customer.id | 60 | no | | 0 |
| f.devices_60m | LOGIN | customer.id | distinct device_id | 60 | no | | 0 |
| f.failed_25m | LOGIN | customer.id | count | 25 | no | success is false | 0 |
| f.failed_logins_{20,30,45,60}m | LOGIN | customer.id | count | N | no | success is false | 0 |
| f.last_memo | TRANSFER | account_id | memo of the latest earlier event | all night | no | | missing (also if that event has no memo) |
| f.last_out_memo | TRANSFER, MFS_CASHOUT | account_id | memo of the latest earlier event | all night | no | | missing |
| f.last_reset_method | PASSWORD_RESET | customer.id | method of the latest earlier event | all night | no | | missing |
| f.mins_since_device_change | DEVICE_CHANGE | customer.id | ⌊(t − latest)/60⌋ | all night | no | | missing |
| f.mins_since_fail | LOGIN | customer.id | ⌊(t − latest)/60⌋ | all night | no | success is false | missing |
| f.mins_since_login | LOGIN | customer.id | ⌊(t − latest)/60⌋ | all night | no | success is true | missing |
| f.mins_since_out | OUT | account_id | ⌊(t − latest)/60⌋ | all night | no | | missing |
| f.mins_since_reset | PASSWORD_RESET | customer.id | ⌊(t − latest)/60⌋ | all night | no | | missing |
| f.mins_since_sim_swap | SIM_SWAP | customer.id | ⌊(t − latest)/60⌋ | all night | no | | missing |
| f.new_device | DEVICE_CHANGE | customer.id | new_device_id of the latest earlier event | all night | no | | missing |
| f.out_cnt_60m | OUT | account_id | count | 60 | no | | 0 |
| f.out_count_{10,15,20,25,30}m | OUT | account_id | count | N | no | | 0 |
| f.out_new_sum_90m | TRANSFER | account_id | sum amount | 90 | no | counterparty.first_seen missing or null | 0 |
| f.out_sum_30m_inc | OUT | account_id | sum amount | 30 | **yes** | | 0 |
| f.out_sum_{15,30,60,90}m | OUT | account_id | sum amount | N | no | | 0 |
| f.payers_60m | TRANSFER | counterparty.account_id | distinct account_id | 60 | **no** | | 0 |
| f.senders_15m | TRANSFER | counterparty.account_id | distinct account_id | 15 | **yes** | | 0 |
| f.senders_to_cp_60m | TRANSFER | counterparty.account_id | distinct account_id | 60 | **yes** | | 0 |
| f.small_card_10m | CARD_TXN | card_id | count | 10 | no | amount ≤ 100 | 0 |
| f.tr_max_60m | TRANSFER | account_id | max amount | 60 | no | | missing |

**Traps the compiler and the engine must respect**
- `f.payers_60m` and `f.senders_to_cp_60m` differ **only** in whether the current event counts.
- `f.out_sum_30m` and `f.out_sum_30m_inc` differ only in the same way.
- `f.cash_count_60m` is keyed by **customer**, but `f.cashouts_10m` is keyed by **account**.
- MFS_CASHOUT carries no `device_id`, so it never counts in `f.dev_big_60m`, and an MFS_CASHOUT as the current event makes that feature missing.
- LOGIN has no amount, so it is skipped in `f.cust_amt_60m`.
- Only the windows listed exist. `f.out_count_12m` or `f.failed_logins_25m` is **undefined**, so it reads as missing and never matches. `f.failed_25m` is a different, defined keyword.
- "Values of different types differ" in distinct counts, so count `(jtype(v), v)` pairs.

**Built-in facts**
| Keyword | Value | Scope (missing elsewhere) |
|---|---|---|
| account.balance | available balance of `account_id` **just before** this event | money-out |
| txn.hour | Dhaka hour of `ts`, 0–23 | money-out |
| txn.geo_is_home | `geo == customer.home_geo`, exact | money-out events that carry `geo` (TRANSFER, MFS_CASHOUT) |
| txn.amount_pct_of_monthly_avg | `amount * 100 // max(1, avg_monthly_out)` | money-out |
| counterparty.is_new | `first_seen is None` | TRANSFER |
| counterparty.first_seen_days | `(ts.date() - date(first_seen)).days`; missing if null | TRANSFER |
| counterparty.confirmed_fraud | payee is in the night's fraud set (D8) | TRANSFER |
| counterparty.mins_since_beneficiary_add | ⌊(t − latest earlier BENEFICIARY_ADD of the same customer whose beneficiary.account_id == counterparty.account_id)/60⌋; missing if none | TRANSFER |

### 4.8 Rule compiler (Alif): LangGraph
The desk's wording is regular (§1.7). Exploit that: parse the **outcome deterministically**, use the **LLM only for the condition**, and **check every output with deterministic validators**.

```mermaid
flowchart LR
  T([rule text]) --> C{cache hit?}
  C -- yes --> D([CompiledRule])
  C -- no --> O[parse_outcome<br/>regex]
  O --> L[llm_compile<br/>primary, hedged at 2.5 s]
  L --> V{validate}
  V -- ok --> S[cache.put] --> D
  V -- errors, tries < 2, time left --> R[llm_repair<br/>prompt + errors] --> V
  V -- still failing --> F[fallback model] --> V2{validate}
  V2 -- ok --> S
  V2 -- fail --> K([skip rule + log loudly])
```

- **Hard per-rule budget:** 5.0 s. All rules of a ruleset compile in parallel with `asyncio.gather`.
- **SESSION_START** waits for the compile for up to 6.0 s, then ACKs regardless. Money events wait on the ruleset future within their own deadline.
- **Hedging:** if the primary has not answered at 2.5 s, fire the secondary provider and take the first **valid** result.
- **Outcome regex wins** over the LLM's outcome whenever the regex is unambiguous.
- **Validators** (Appendix E) check:
  1. shape;
  2. fact ∈ catalog, or undefined (allowed);
  3. every numeric value appears as a number in the text;
  4. every feature window N appears in the text before "minute";
  5. every string value appears verbatim inside quotes, unless it is an enum fact;
  6. enum values are valid;
  7. the operator/value types fit (in, not_in and contains_any take lists; gt, gte, lt and lte take ints);
  8. freeze only with DECLINE.
- **Deliberate type mismatches stay as written:** "whether the payee is new equals the number 1" must compile to `{"fact":"counterparty.is_new","op":"eq","value":1}`, which never matches.
- **Models:** the primary is the fast API model you already have a key for, with JSON/structured output at `temperature=0`. The secondary is a different provider. **Local:** Ollama `qwen3:14b` (about 9.3 GB, fits the 5060 Ti's 16 GB) with the `format` = JSON-schema constraint. Use it for development, `tools/compiler_eval.py` and paraphrase generation. **It is not in the prod path:** a home PC cannot promise 48 h of uptime.
- **Stretch: dual-model agreement.** Compile with both providers in parallel. If the canonical JSONs are equal, accept. If they differ, make one repair call that shows both candidates and the validator results.

### 4.9 Evaluator semantics (Alif). Full code is in Appendix B.
| Operator | True when | False also when |
|---|---|---|
| eq / neq | same JSON type, then equal or not equal | fact missing or null, or the types differ (**neq too**) |
| gt, gte, lt, lte | both are int (not bool) and the comparison holds | fact missing or not an int |
| in / not_in | the fact equals one / none of the elements; elements of a different type never equal it; `in []` is false and `not_in []` is true | fact missing, or value not a list |
| contains_any | NFC + lower on both sides, substring; `""` matches any present string; `[]` is false | fact not a string, or value not a list |
| is_missing | fact missing or null | n/a |
| all / any / not | all of the children, with `all([])` true · any of the children, with `any([])` false · logical not | n/a |

### 4.10 Design patterns and principles used
| Pattern / principle | Where | Why |
|---|---|---|
| Clean architecture / ports & adapters | domain ↔ infrastructure | LLM provider and storage can be swapped; the domain can be unit-tested with no I/O |
| **Actor model** | SessionActor | Per-night serialization without locks; isolation by construction |
| **Pipeline / Chain of Responsibility** | DecisionPipeline steps 1–7 | Mirrors the spec; the first step that answers ends it |
| **Interpreter + Composite** | condition AST (all/any/not/leaf) | Exact, testable evaluation |
| **Specification / table-driven** | FeatureSpec, catalog.py | 49 features = 49 data rows; one source feeds the prompt, the validator, the evaluator and the features (DRY, open/closed) |
| **Strategy** | Combiner (D1), LLM providers, persistence | One-line switches for uncertain choices |
| **Cache-aside / memoization** | compile cache | Determinism, latency and cost |
| **Hedged requests + fallback** | LLM calls | Tail latency and outages during the 48 h evaluation |
| **Idempotency key** | (session_id, seq) + payload hash | Duplicates, mismatch |
| **Repository + write-behind** | SQLite log (stretch) | The hot path never blocks on disk |
| SOLID | everywhere | SRP per module; DIP: use cases depend on `contracts.py` protocols |
| Fail-safe defaults | never 422; skip an uncompilable rule | Maximizes graded correctness |

### 4.11 Concurrency and performance
- uvicorn, **1 worker**, `uvloop` + `httptools`, `orjson`. CPU work per event is tiny (history is at most a few hundred events).
- All LLM I/O is async (`httpx`/async SDKs). No blocking call ever runs on the event loop; wrap any sync SDK in `asyncio.to_thread`.
- Every request has a 7.5 s deadline. Compiles are capped at 5 s per rule and 6 s for `SESSION_START`.
- Compute rule fact sets once at compile time. `FactSource` caches values per event.

---

## 5. Database design

### 5.1 Strategy
- **The hot path is in memory:** one `SessionState` aggregate per night, owned by its actor. This is fastest and needs no locks.
- **SQLite (WAL) write-behind** through an `asyncio.Queue` and a background thread. It holds:
  1. the **global compile cache**: P1, shared across nights, which speeds up repeated rule texts;
  2. the event/response/ruleset log, used for debugging, the video and `GET /debug/session/{id}`: P2;
  3. a crash-recovery replay on boot: stretch only.
- Remember that free hosts wipe the disk on restart (see §8). The code freeze means no redeploys during evaluation anyway, so in-memory state is the design.

### 5.2 ERD
```mermaid
erDiagram
  SESSIONS ||--o{ ACCOUNTS : has
  SESSIONS ||--o{ EVENTS : logs
  SESSIONS ||--o{ RESPONSES : stores
  SESSIONS ||--o{ RULESETS : versions
  SESSIONS ||--o{ HOLDS : reserves
  SESSIONS ||--o{ FRAUD_PAYEES : marks
  EVENTS ||--|| RESPONSES : "same (session_id, seq)"
  RULESETS }o..o{ COMPILE_CACHE : "rule text sha256"
```

### 5.3 DDL
```sql
PRAGMA journal_mode=WAL;

CREATE TABLE compile_cache (                 -- P1, global
  text_sha256       TEXT PRIMARY KEY,        -- sha256(rule text + PROMPT_VERSION)
  rule_text         TEXT NOT NULL,
  compiled_json     TEXT NOT NULL,           -- {"when":..,"then":{decision,reason,freeze},"stop":..}
  model             TEXT NOT NULL,
  validator_version INTEGER NOT NULL,
  created_at        TEXT NOT NULL,
  hits              INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE sessions (
  session_id             TEXT PRIMARY KEY,
  night_start            TEXT NOT NULL,
  night_end              TEXT NOT NULL,
  hold_capacity_per_hour INTEGER NOT NULL,
  gap_timeout_ms         INTEGER NOT NULL,
  created_at             TEXT NOT NULL,
  ended_at               TEXT
);

CREATE TABLE accounts (
  session_id        TEXT NOT NULL REFERENCES sessions(session_id),
  account_id        TEXT NOT NULL,
  customer_id       TEXT NOT NULL,
  opening_balance   INTEGER NOT NULL,
  available_balance INTEGER NOT NULL,
  frozen            INTEGER NOT NULL DEFAULT 0,
  frozen_at_seq     INTEGER,
  PRIMARY KEY (session_id, account_id)
);

CREATE TABLE events (                        -- history + skipped slots
  session_id     TEXT NOT NULL REFERENCES sessions(session_id),
  seq            INTEGER NOT NULL,
  type           TEXT NOT NULL,
  ts             TEXT,
  status         TEXT NOT NULL CHECK (status IN ('PROCESSED','SKIPPED')),
  payload_json   TEXT,
  payload_sha256 TEXT,
  PRIMARY KEY (session_id, seq)
);
CREATE INDEX ix_events_type_ts ON events(session_id, type, ts);

CREATE TABLE responses (                     -- idempotency store
  session_id  TEXT NOT NULL,
  seq         INTEGER NOT NULL,
  http_status INTEGER NOT NULL,
  body_json   TEXT NOT NULL,
  latency_ms  INTEGER,
  PRIMARY KEY (session_id, seq),
  FOREIGN KEY (session_id, seq) REFERENCES events(session_id, seq)
);

CREATE TABLE rulesets (
  session_id    TEXT NOT NULL REFERENCES sessions(session_id),
  from_seq      INTEGER NOT NULL,            -- 1 = SESSION_START, k = RULES_UPDATE at seq k
  version       TEXT,
  raw_json      TEXT NOT NULL,
  compiled_json TEXT,
  status        TEXT NOT NULL CHECK (status IN ('PENDING','OK','PARTIAL','FAILED')),
  compile_ms    INTEGER,
  PRIMARY KEY (session_id, from_seq)
);

CREATE TABLE holds (
  session_id      TEXT NOT NULL REFERENCES sessions(session_id),
  seq             INTEGER NOT NULL,          -- the held event
  account_id      TEXT NOT NULL,
  amount          INTEGER NOT NULL,
  hour_bucket     TEXT NOT NULL,             -- 'YYYY-MM-DDTHH' (Dhaka)
  internal_payee  TEXT,                      -- A- account for INTERNAL transfers
  status          TEXT NOT NULL CHECK (status IN ('OPEN','RELEASED','CAPTURED')),
  resolved_by_seq INTEGER,
  PRIMARY KEY (session_id, seq)
);
-- capacity used = SELECT COUNT(*) FROM holds WHERE session_id=? AND hour_bucket=?  (never decreases)

CREATE TABLE fraud_payees (
  session_id       TEXT NOT NULL REFERENCES sessions(session_id),
  payee_account_id TEXT NOT NULL,
  verdict_seq      INTEGER NOT NULL,
  PRIMARY KEY (session_id, payee_account_id)
);

CREATE TABLE llm_calls (                     -- observability for the video
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  text_sha256 TEXT, provider TEXT, model TEXT,
  latency_ms  INTEGER, ok INTEGER, error TEXT, created_at TEXT
);
```

### 5.4 In-memory aggregate (authoritative)
```python
@dataclass
class Account:   id: str; customer_id: str; available: int; frozen: bool = False
@dataclass
class Hold:      account_id: str; amount: int; internal_payee: str | None; status: str = "OPEN"

@dataclass
class SessionState:
    session_id: str
    capacity: int                       # hold_capacity_per_hour
    gap_ms: int
    accounts: dict[str, Account]
    history: list[Event] = field(default_factory=list)      # processed, seq order
    by_seq: dict[int, Event] = field(default_factory=dict)
    holds: dict[int, Hold] = field(default_factory=dict)    # key = held event's seq
    holds_used: Counter = field(default_factory=Counter)     # hour_bucket -> final HOLDs
    fraud_payees: set[str] = field(default_factory=set)
    ruleset: RulesetHandle = None                            # awaitable CompiledRuleset
    # LedgerView protocol:
    def available(self, acct): return self.accounts[acct].available
    def is_confirmed_fraud(self, payee): return payee in self.fraud_payees
```

---

## 6. Task cards (build, then test, then move on)

Each step ends with a ✅ test. **Do not start the next step until the test is green.** Commit after every ✅ with a message like `feat(actor): gap timeout ✅`.

### 6.1 Ragib: engine room + hosting (the hardest parts)
| # | Build | ✅ Test before moving on | Time |
|---|---|---|---|
| R1 | Repo + folder tree (§4.2), `contracts.py` (Appendix A), FastAPI `main.py`: `/health`; `/decide` reads `await request.body()` and returns a `Reply`; `ApiError` mapping | `pytest`: health 200; garbage body gives 400 MALFORMED_JSON (temporary stub); non-object JSON `[]` gives 400 | 19:05–19:15 |
| R1b | **Deploy now** (§8): Railway Hobby or Render Starter, Singapore, 1 instance; start command from §8 | `curl https://<url>/health` gives `{"status":"ok"}`; post the URL in team chat | 19:15–19:25 |
| R2 | `tools/replay.py` (§7.1): plays Night 0 with waves, rewrites `session_id` per run, diffs graded fields | Runs against the stub and prints a diff table (failures expected) | 19:25–19:35 |
| R3 | `SessionRegistry` + `SessionActor` (Appendix D) with a stub pipeline that ACKs | `test_actor.py` with `gap_ms=200`: (a) in order; (b) [4,3] reordered; (c) dup gets the same reply; (d) dup while pending; (e) mismatch gives 409; (f) drop 5, send 6, wait > gap → 6 is processed, then late 5 gives STALE; (g) two sessions don't block each other | 19:35–20:05 |
| R4 | `ledger.py` + `pipeline.py` (Appendix F): steps 1–7, verdicts, INTERNAL, capacity, freeze, `balance_after`. Use **fake** RuleEngine/FeatureEngine until Alif's and Arif's are merged | `test_ledger.py`: credit; frozen decline; insufficient funds; HOLD reserves; capacity 2 → 3rd becomes APPROVE `HOLD_CAPACITY_EXCEEDED`; freeze then decline; FRAUD releases; LEGIT on INTERNAL credits the receiver; FRAUD marks the payee | 20:05–20:30 |
| R5 | Wire the real components: `RulesetHandle` futures, prefetch on RULES_UPDATE, deadlines | **G2: `replay.py night0.json` all green locally** | 20:30–20:40 |
| R6 | Deploy; run replay + scenario suite **against prod**; burst test (30 concurrent); 5 parallel nights; set up the keep-warm pinger; JSON logs | All green on prod; p95 under 300 ms; logs readable | 20:40–21:10 |
| R7 *(stretch)* | SQLite write-behind log + `GET /debug/session/{id}` | Debug endpoint shows balances, holds and compiled rules | only if G3 is green |

### 6.2 Alif: rules AI (LLM + LangGraph + local GPU)
| # | Build | ✅ Test before moving on | Time |
|---|---|---|---|
| A0 | API key: JSON/structured output, `temperature=0`. `ollama pull qwen3:14b`, test with `format` = JSON schema | One rule text returns valid JSON from both | 18:55–19:05 |
| A1 | `catalog.py` (keywords, types, scopes, enums, event paths, with Arif) + `evaluator.py` + `combiner.py` (Appendix B) | `test_evaluator.py`: the full §4.9 table, including bool vs int, `neq` on missing is false, `not` over missing is true, empty all/any, NFC + case, priority/id ordering, stop, D1 combine, facts collected from all enabled rules | 19:05–19:25 |
| A2 | Compiler v1: `outcome.py` regex + `prompt.py` (Appendix E) + one LLM call per rule, run in parallel | `test_compiler_night0.py`: both R-1 and R-2 texts of R-ATO-02 and R-ATO-03 compile to **exactly** the JSON on Rule Language p.8 (canonical compare); outcome regex unit tests | 19:25–19:45 |
| A3 | `validators.py` + LangGraph graph (§4.8): repair loop, fallback provider, hedging at 2.5 s, 5 s budget, `cache.py`, `RulesetHandle` (ACK first, compile continues) | Inject a bad LLM output (wrong window, invented number, missing quote) → the validator catches it → repair fixes it. Same text twice → second call returns in under 5 ms (cache) | 19:45–20:15 |
| A4 | Fact collector (D6) + `explain.py` template | Night 0 seq 6 `facts` are exactly the 4 keys with the right values; the explanation reads like the sample | 20:15–20:35 |
| A5 | `gen_cases.py` (random AST → desk-style English following §1.7) + `paraphrase.py` (local Qwen on the 5060 Ti, rejecting paraphrases that change numbers or quotes) + `compiler_eval.py` | At least 90% exact match on 60+ cases; fix the prompt and few-shots for each failing family | 20:35–21:05 |
| A6 *(stretch)* | Dual-model agreement (§4.8) | Disagreement rate logged | only if G3 is green |

### 6.3 Arif: facts, gatekeeper + video lead
| # | Build | ✅ Test before moving on | Time |
|---|---|---|---|
| C1 | `validation.py` (§3.3 FR-VAL): envelope, then type, then per-type required fields, then field types/enums/timestamps, then session, then account. Use strict `type(x) is int`, the `first_seen` key rule and the memo exception | `test_validation.py`: one test per code, plus `amount: true`, `amount: 1.5`, `amount: 0`, `rail: "SWIFT"`, `ts` without offset, `first_seen` key absent → MISSING_FIELD, `first_seen: null` → OK, `memo` absent → OK, INTERNAL to an unknown A- → UNKNOWN_ACCOUNT | 19:05–19:30 |
| C2 | `features.py`: `FeatureSpec` table (Appendix C) + generic engine; first 20 rows | `test_features.py`: one test per aggregation type; window edges (exactly W minutes before counts; W min + 1 s does not); current-included vs not; missing key → missing | 19:30–19:55 |
| C3 | All 49 rows + `builtins.py` + `fact_source.py` | Every row has a test. Night 0: `f.failed_logins_45m`=2, `f.mins_since_sim_swap`=15, `f.out_count_10m`=0, `counterparty.is_new`=true | 19:55–20:30 |
| C4 | Scenario nights (§7.3) in Night-0 format, with expected bodies worked out by hand | Each file is valid JSON; expectations reviewed with Ragib | 20:30–20:50 |
| C5 | Run the scenario suite against prod with Ragib; fix feature/validation bugs; write the video script (§9) | Suite green on prod | 20:50–21:15 |
| C6 | **Video:** record, edit, upload; README sections; **submit the form** | The link opens logged-out; form confirmation screenshot | 21:15–21:50 |

---

## 7. Test plan

### 7.1 `tools/replay.py` (our grader)
- **Input:** a night file in the Night 0 format and `BASE_URL`.
- **Rewrite `session_id`** to `f"{sid}-{run_id}"` on every event, so runs don't collide with each other's duplicates.
- `wave == "seq"`: send and await, one at a time.
- `wave == "ooo"`: collect the consecutive deliveries with the same `block`. Send them **concurrently** in `night["waves"][block]["order"]` with 50 ms stagger, then match responses back by seq.
- **Compare:** HTTP status; if the expected body has `error`, compare the code; otherwise compare `decision`, `reason_codes`, `matched_rules`, `actions`, `balance_after` (when expected) and **each key in `facts`**. Ignore `explanation`.
- **Print** a PASS/FAIL row per seq and a total. Exit code 1 on any failure, so it can run in CI or a loop.
- **Scenario extensions** (our own optional keys): `"sleep_before_ms"`, `"concurrent_group"`, `"send": false` (a dropped event), `"expect_status"`.

### 7.2 Unit tests checklist
- [ ] validation: one test per 400 code, plus the edge cases in C1
- [ ] evaluator: the §4.9 truth table, ordering, stop, combiner
- [ ] features: every row, window edges, include-current, missing key, distinct types
- [ ] built-ins: each scope (CARD_TXN has no `txn.geo_is_home`; non-TRANSFER has no `counterparty.*`)
- [ ] ledger: every pipeline step, verdict paths, capacity per hour bucket
- [ ] actor: cases (a)–(g) in R3
- [ ] compiler: Night 0 exact; outcome regex; validator catches injected errors

### 7.3 Scenario suite (`tests/scenarios/`)
| File | What it proves | Expected |
|---|---|---|
| night0.json | the official sample | all 7 deliveries match |
| s_dup.json | duplicate after RULES_UPDATE; duplicate while pending | identical stored responses |
| s_mismatch.json | same seq with a changed amount | 409 PAYLOAD_MISMATCH |
| s_drop.json | seq 4 dropped, 5 sent; late 4 sent 5 s later | 5 answered after ~1.5 s; late 4 gets 409 STALE_SEQ |
| s_ooo.json | block [7,5,6] | processed 5, 6, 7; features see the right history |
| s_burst.json | 30 concurrent TRANSFERs of 5,000 from a 100,000 account | exactly 20 APPROVE, 10 INSUFFICIENT_FUNDS, final balance 0 |
| s_isolation.json | 5 nights at once with the same account ids | independent balances |
| s_capacity.json | capacity 2, three HOLDs in one hour, one in the next hour | 3rd → APPROVE `HOLD_CAPACITY_EXCEEDED` with matched_rules kept; 4th is a HOLD again |
| s_freeze.json | DECLINE rule with freeze | actions FREEZE; the next money-out → ACCOUNT_FROZEN; a salary credit is still APPROVE |
| s_verdict.json | HOLD+FRAUD, HOLD+LEGIT on INTERNAL, FRAUD on an approved TRANSFER | release / capture + receiver credit / `counterparty.confirmed_fraud=true` later |
| s_types.json | "is new equals the number 1"; `contains_any` with Bangla; `not_in` on a missing fact | never matches; matches; false |
| s_validation.json | every 400 code inside a live night | errors returned, and the night continues |

### 7.4 Load and chaos (Ragib, against prod)
- 5 nights × 30-request bursts in parallel: p95 under 300 ms, no 5xx, no timeouts.
- Kill the LLM key in staging (an env var flag): SESSION_START still ACKs within 6.5 s and the night runs on the rules it did compile.

---

## 8. Hosting and ops (Ragib)

**Pick an always-on plan.** The 48 h evaluation sends nights at unknown times, and a sleeping service fails the first events of a night (the 8 s timeout is per request; only the very first health check waits 90 s). A restart also wipes in-memory nights.

| Option | Verdict |
|---|---|
| **Railway Hobby ($5/mo, includes $5 of usage)**, Singapore | ✅ Recommended. Deploys from GitHub, HTTPS domain, no idle sleep on paid plans. Railway's Free plan sleeps when idle, so do not use it. |
| **Render Starter ($7/mo)** | ✅ Also fine. Paid instances do not spin down. |
| Render **Free** | ❌ For this round. It spins down after 15 min without inbound traffic (about 1 min to wake), Render may restart free services at any time, and the disk is ephemeral. If it is truly the only option, run a pinger every 5 min and accept the risk. |
| Fly.io / Cloud Run | OK only with `min instances = 1`, `max instances = 1` and auto-stop off. More setup time. |
| Vercel / Netlify / Lambda | ❌ Stateless functions break per-night memory. |
| Poridhi.io / GOTMYHOST (event tech partners) | Ask the organizers whether they give participant credits. Not a dependency for tonight. |

**Settings**
```bash
# requirements.txt: fastapi uvicorn[standard] orjson httpx langgraph pydantic pytest pytest-asyncio + your LLM SDK
# Start command (exactly one worker):
uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1 --loop uvloop --http httptools --no-access-log
```
- **Env vars:** `LLM_PRIMARY_KEY`, `LLM_SECONDARY_KEY`, `PRIMARY_MODEL`, `SECONDARY_MODEL`, `PROMPT_VERSION`, `COMBINE=severity`, `LOG_LEVEL=INFO`. `.env` is in `.gitignore`, and only `.env.example` is committed.
- **Health:** pure, with no LLM and no DB. **Keep-warm + monitor:** a cron-job.org `GET /health` every 5 min, plus email alerts.
- **LLM quota:** enable billing and set a spend cap high enough for 48 h. Every unique rule text costs about one call thanks to the cache.
- **Region:** Singapore. **Instances:** exactly 1. **Autoscaling:** off.
- **After 21:15:** only P0 fixes; after each deploy, re-run `replay.py` against prod. **After 22:00:** nothing. Ragib checks `/health` and the logs on the morning of 11 and 12 Dec.

---

## 9. Explanation video (Arif leads, recording starts 21:15 sharp)
**Length 3:30–4:00, 1080p, OBS or Loom.** Upload **unlisted to YouTube or Google Drive ("anyone with the link")** by 21:40, and test it in incognito.

| Time | Speaker | Content | On screen |
|---|---|---|---|
| 0:00–0:20 | Arif | The problem in one line: rules arrive as English, money is real, delivery is messy | Title + live URL |
| 0:20–1:10 | Ragib | Architecture: the clean-architecture layers; SessionActor (reorder buffer, gap timer, idempotency store); the ledger pipeline steps 1–7; why one worker | §4.1 diagram, then §4.3 |
| 1:10–2:00 | Alif | Rules AI: regex outcome, LLM condition, deterministic validators, LangGraph repair, fallback; cache; local Qwen on the 5060 Ti for evaluation; show a compiled R-ATO-02 | §4.8 diagram + JSON |
| 2:00–2:50 | Arif | **Live demo:** `replay.py night0.json` against prod. The out-of-order wave [4,3] answered in order, then seq 6 HOLD with its facts; then duplicate and stale demos | Terminal |
| 2:50–3:30 | Ragib | Testing: unit tests, scenario suite, burst/isolation results; hosting + monitoring | Test output |
| 3:30–3:50 | Arif | Close: exact rules, no own fraud checks, deterministic answers | Team names |

---

## 10. Submission checklist (21:40–21:50)
- [ ] **Base URL:** `https://...` with `/health` returning 200 from a phone on mobile data
- [ ] **GitHub repo:** public (or shared with the organizer account); README covers architecture, decisions D1–D9, how to run and how to test; **no secrets in the git history**
- [ ] **Video link** opens logged-out
- [ ] Form submitted; confirmation screenshot posted in team chat
- [ ] Pinger active; LLM billing on; hosting plan cannot sleep
- [ ] Nobody commits or redeploys after 22:00

---

## 11. Risks and cut list
| Risk | Mitigation |
|---|---|
| D1 combine semantics wrong | One flag; re-read every document at kickoff; choose deliberately |
| LLM slow on SESSION_START | ACK at 6 s; rules finish in the background; money events await within their deadline |
| LLM outage or quota during the 48 h | Secondary provider, cache, spend cap |
| Host sleeps or restarts | Paid always-on plan + pinger |
| bool/int confusion | Single `jtype()`; tests |
| Gap-timer bugs | Actor unit tests with a 200 ms gap |
| Time overrun | **Cut in this order:** R7 debug/SQLite log → A6 dual-model → A5 eval size → scenario count. **Never cut:** Night 0 replay on prod, video, submission |

---

## Appendix A: `app/domain/contracts.py` (agree at 19:00)
```python
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

class _Missing:
    __slots__ = ()
    def __repr__(self) -> str: return "MISSING"
MISSING: Any = _Missing()

MONEY_IN  = frozenset({"SALARY_CREDIT", "REMITTANCE_IN"})
MONEY_OUT = frozenset({"TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY"})
EVENT_TYPES = frozenset({"ANALYST_VERDICT","BENEFICIARY_ADD","BILL_PAY","CARD_TXN","DEVICE_CHANGE","LOGIN",
    "MFS_CASHOUT","PASSWORD_RESET","REMITTANCE_IN","RULES_UPDATE","SALARY_CREDIT","SESSION_END",
    "SESSION_START","SIM_SWAP","TRANSFER"})
SEVERITY = {"APPROVE": 0, "HOLD": 1, "DECLINE": 2}

@dataclass(frozen=True)
class Event:
    session_id: str
    seq: int
    type: str
    ts: datetime            # aware, +06:00
    epoch: int              # int(ts.timestamp())
    raw: dict               # validated body (treat as read-only)
    payload_hash: str       # sha256(canonical body without received_at)

@dataclass(frozen=True)
class CompiledRule:
    id: str
    priority: int
    when: dict              # condition in the spec's JSON form
    decision: str           # APPROVE | HOLD | DECLINE
    reason: str             # ACCOUNT_TAKEOVER | MULE_ACTIVITY | ... | NONE
    freeze: bool
    stop: bool

@dataclass(frozen=True)
class CompiledRuleset:
    version: str
    default_decision: str
    default_reason: str
    rules: tuple[CompiledRule, ...]     # enabled + compiled, sorted by (priority, id)
    fact_keywords: tuple[str, ...]      # built-ins + features read (no event.*, no undefined)

@dataclass(frozen=True)
class RuleOutcome:
    decision: str
    reason_codes: list[str]
    matched_rules: list[str]
    freeze: bool                        # a matched DECLINE rule has freeze
    facts: dict[str, Any]               # keyword -> value | None

class FactSource(Protocol):
    def get(self, keyword: str) -> Any: ...          # value or MISSING

class LedgerView(Protocol):
    def available(self, account_id: str) -> int: ...
    def is_confirmed_fraud(self, payee_account_id: str) -> bool: ...

class RuleEngine(Protocol):
    def decide(self, rs: CompiledRuleset, facts: FactSource) -> RuleOutcome: ...

class RuleCompiler(Protocol):
    async def compile(self, raw_ruleset: dict) -> CompiledRuleset: ...
    def prefetch(self, raw_ruleset: dict) -> None: ...

class FeatureEngine(Protocol):
    def facts_for(self, ev: Event, history: list[Event], ledger: LedgerView) -> FactSource: ...

class ApiError(Exception):
    def __init__(self, status: int, code: str):
        super().__init__(code); self.status, self.code = status, code
```

## Appendix B: evaluator core (Alif)
```python
import unicodedata
from .contracts import MISSING, SEVERITY, RuleOutcome

def jtype(v):
    if v is None or v is MISSING: return None
    if isinstance(v, bool): return "bool"          # must come before int
    if isinstance(v, int): return "int"
    if isinstance(v, str): return "str"
    if isinstance(v, float): return "float"
    return "other"                                  # dict / list

def _nfc_lower(s: str) -> str:
    return unicodedata.normalize("NFC", s).lower()

def leaf(f, op, v) -> bool:
    if op == "is_missing":
        return f is MISSING or f is None
    if f is MISSING or f is None:
        return False                                # includes neq and not_in
    ft = jtype(f)
    if op in ("eq", "neq"):
        if ft in ("other", None) or jtype(v) != ft: return False
        return (f == v) if op == "eq" else (f != v)
    if op in ("gt", "gte", "lt", "lte"):
        if ft != "int" or jtype(v) != "int": return False
        return {"gt": f > v, "gte": f >= v, "lt": f < v, "lte": f <= v}[op]
    if op in ("in", "not_in"):
        if not isinstance(v, list): return False
        hit = any(jtype(x) == ft and x == f for x in v)
        return hit if op == "in" else not hit
    if op == "contains_any":
        if ft != "str" or not isinstance(v, list): return False
        s = _nfc_lower(f)
        return any(isinstance(x, str) and _nfc_lower(x) in s for x in v)
    return False

def ev(c: dict, facts) -> bool:
    if "all" in c: return all(ev(x, facts) for x in c["all"])    # all([]) is True
    if "any" in c: return any(ev(x, facts) for x in c["any"])    # any([]) is False
    if "not" in c: return not ev(c["not"], facts)
    return leaf(facts.get(c["fact"]), c["op"], c.get("value"))

def _dedupe(xs):
    seen, out = set(), []
    for x in xs:
        if x not in seen: seen.add(x); out.append(x)
    return out

class Evaluator:
    def __init__(self, combine: str = "severity"): self.combine = combine

    def decide(self, rs, facts) -> RuleOutcome:
        matched = []
        for r in rs.rules:                       # already sorted (priority, id); enabled only
            if ev(r.when, facts):
                matched.append(r)
                if r.stop: break
        if not matched:
            decision, reasons = rs.default_decision, [rs.default_reason]
        elif self.combine == "first":
            decision = matched[0].decision
            reasons = _dedupe([r.reason for r in matched if r.reason != "NONE"]) or ["NONE"]
        else:                                    # D1: most severe wins
            decision = max((r.decision for r in matched), key=SEVERITY.__getitem__)
            reasons = _dedupe([r.reason for r in matched if r.reason != "NONE"]) or ["NONE"]
        freeze = any(r.decision == "DECLINE" and r.freeze for r in matched)
        out_facts = {}
        for k in rs.fact_keywords:               # D6: every fact read, not short-circuited
            v = facts.get(k)
            out_facts[k] = None if v is MISSING else v
        return RuleOutcome(decision, reasons, [r.id for r in matched], freeze, out_facts)
```

## Appendix C: feature table + engine (Arif)
```python
from dataclasses import dataclass
from typing import Callable
from .contracts import MISSING
from .jtypes import jtype, get_path

OUT = frozenset({"TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY"})

@dataclass(frozen=True)
class FeatureSpec:
    name: str
    types: frozenset
    key: str                         # dotted path shared with the current event
    agg: str                         # count | distinct | sum | max | latest | mins_since
    window: int | None = None        # minutes; None = whole night
    include_current: bool = False
    where: Callable[[dict], bool] | None = None
    field: str | None = None         # for distinct / latest

def _ok_int(r, k): return jtype(r.get(k)) == "int"
FAILED = lambda r: r.get("success") is False
OK_LOGIN = lambda r: r.get("success") is True
BIG = lambda r: _ok_int(r, "amount") and r["amount"] >= 10000
SMALL = lambda r: _ok_int(r, "amount") and r["amount"] <= 100
NEW_PAYEE = lambda r: get_path(r, "counterparty.first_seen") is MISSING

S = FeatureSpec
SPECS = [
    S("f.agents_90m", frozenset({"MFS_CASHOUT"}), "account_id", "distinct", 90, True, field="agent_id"),
    S("f.bills_20m", frozenset({"BILL_PAY"}), "account_id", "count", 20),
    S("f.card_30m", frozenset({"CARD_TXN"}), "card_id", "count", 30),
    S("f.card_cnt_5m", frozenset({"CARD_TXN"}), "card_id", "count", 5),
    S("f.card_count_10m", frozenset({"CARD_TXN"}), "card_id", "count", 10),
    S("f.card_max_120m", frozenset({"CARD_TXN"}), "card_id", "max", 120, True),
    S("f.card_max_30m", frozenset({"CARD_TXN"}), "card_id", "max", 30),
    S("f.card_txn_15m", frozenset({"CARD_TXN"}), "card_id", "count", 15),
    S("f.cash_count_60m", frozenset({"MFS_CASHOUT"}), "customer.id", "count", 60),
    S("f.cash_max_45m", frozenset({"MFS_CASHOUT"}), "account_id", "max", 45),
    S("f.cashouts_10m", frozenset({"MFS_CASHOUT"}), "account_id", "count", 10),
    S("f.cp_senders_30m", frozenset({"TRANSFER"}), "counterparty.account_id", "distinct", 30, True, field="account_id"),
    S("f.cust_amt_60m", frozenset({"TRANSFER", "LOGIN"}), "customer.id", "sum", 60),
    S("f.dev_big_60m", frozenset({"TRANSFER", "MFS_CASHOUT"}), "device_id", "count", 60, where=BIG),
    S("f.dev_fail_30m", frozenset({"LOGIN"}), "device_id", "count", 30, where=FAILED),
    S("f.dev_people_60m", frozenset({"LOGIN", "TRANSFER"}), "device_id", "distinct", 60, field="customer.id"),
    S("f.devices_60m", frozenset({"LOGIN"}), "customer.id", "distinct", 60, field="device_id"),
    S("f.failed_25m", frozenset({"LOGIN"}), "customer.id", "count", 25, where=FAILED),
    *[S(f"f.failed_logins_{n}m", frozenset({"LOGIN"}), "customer.id", "count", n, where=FAILED) for n in (20, 30, 45, 60)],
    S("f.last_memo", frozenset({"TRANSFER"}), "account_id", "latest", field="memo"),
    S("f.last_out_memo", frozenset({"TRANSFER", "MFS_CASHOUT"}), "account_id", "latest", field="memo"),
    S("f.last_reset_method", frozenset({"PASSWORD_RESET"}), "customer.id", "latest", field="method"),
    S("f.mins_since_device_change", frozenset({"DEVICE_CHANGE"}), "customer.id", "mins_since"),
    S("f.mins_since_fail", frozenset({"LOGIN"}), "customer.id", "mins_since", where=FAILED),
    S("f.mins_since_login", frozenset({"LOGIN"}), "customer.id", "mins_since", where=OK_LOGIN),
    S("f.mins_since_out", OUT, "account_id", "mins_since"),
    S("f.mins_since_reset", frozenset({"PASSWORD_RESET"}), "customer.id", "mins_since"),
    S("f.mins_since_sim_swap", frozenset({"SIM_SWAP"}), "customer.id", "mins_since"),
    S("f.new_device", frozenset({"DEVICE_CHANGE"}), "customer.id", "latest", field="new_device_id"),
    S("f.out_cnt_60m", OUT, "account_id", "count", 60),
    *[S(f"f.out_count_{n}m", OUT, "account_id", "count", n) for n in (10, 15, 20, 25, 30)],
    S("f.out_new_sum_90m", frozenset({"TRANSFER"}), "account_id", "sum", 90, where=NEW_PAYEE),
    S("f.out_sum_30m_inc", OUT, "account_id", "sum", 30, True),
    *[S(f"f.out_sum_{n}m", OUT, "account_id", "sum", n) for n in (15, 30, 60, 90)],
    S("f.payers_60m", frozenset({"TRANSFER"}), "counterparty.account_id", "distinct", 60, field="account_id"),
    S("f.senders_15m", frozenset({"TRANSFER"}), "counterparty.account_id", "distinct", 15, True, field="account_id"),
    S("f.senders_to_cp_60m", frozenset({"TRANSFER"}), "counterparty.account_id", "distinct", 60, True, field="account_id"),
    S("f.small_card_10m", frozenset({"CARD_TXN"}), "card_id", "count", 10, where=SMALL),
    S("f.tr_max_60m", frozenset({"TRANSFER"}), "account_id", "max", 60),
]
FEATURES = {s.name: s for s in SPECS}
assert len(FEATURES) == 49

def _same(a, b): return jtype(a) == jtype(b) and a == b

def compute(spec: FeatureSpec, cur, history) -> object:
    k = get_path(cur.raw, spec.key)
    if k is MISSING: return MISSING
    lo = cur.epoch - spec.window * 60 if spec.window is not None else None
    rows = [e for e in history
            if e.type in spec.types
            and _same(get_path(e.raw, spec.key), k)
            and (lo is None or lo <= e.epoch <= cur.epoch)
            and (spec.where is None or spec.where(e.raw))]
    if spec.include_current and cur.type in spec.types and (spec.where is None or spec.where(cur.raw)):
        rows.append(cur)
    if spec.agg == "count":
        return len(rows)
    if spec.agg == "distinct":
        vals = {(jtype(v), v) for e in rows
                if (v := get_path(e.raw, spec.field)) is not MISSING and jtype(v) in ("str", "int", "bool")}
        return len(vals)
    if spec.agg in ("sum", "max"):
        amts = [a for e in rows if jtype(a := e.raw.get("amount")) == "int"]
        if spec.agg == "sum": return sum(amts)
        return max(amts) if amts else MISSING
    if not rows: return MISSING                                   # latest / mins_since
    last = rows[-1]                                               # history is in seq (= ts) order
    if spec.agg == "latest": return get_path(last.raw, spec.field)
    return (cur.epoch - last.epoch) // 60                         # mins_since

# jtypes.get_path: walk dicts by dotted path; MISSING if a part is absent, None, or the parent is not a dict.
```

## Appendix D: SessionActor (Ragib)
```python
import asyncio, time, logging
from dataclasses import dataclass, field
log = logging.getLogger("actor")

@dataclass
class _Pending:
    event: "Event"
    futures: list = field(default_factory=list)

class SessionActor:
    """Owns one night: ordering, gap timeout, idempotency. Only this task mutates the state."""
    def __init__(self, state, pipeline, gap_ms: int, start_hash: str, start_reply):
        self.s, self.pipeline, self.gap = state, pipeline, gap_ms / 1000
        self.next_seq = 2                                  # seq 1 = SESSION_START, already handled
        self.pending: dict[int, _Pending] = {}
        self.done: dict[int, tuple[str, object]] = {1: (start_hash, start_reply)}
        self.skipped: set[int] = set()
        self.gap_since: float | None = None
        self.inbox: asyncio.Queue = asyncio.Queue()
        self.task = asyncio.create_task(self._run())

    async def submit(self, ev):
        fut = asyncio.get_running_loop().create_future()
        self.inbox.put_nowait((ev, fut))
        return await fut

    async def _run(self):
        while True:
            timeout = None
            if self.gap_since is not None:
                timeout = max(0.0, self.gap_since + self.gap - time.monotonic())
            try:
                ev, fut = await asyncio.wait_for(self.inbox.get(), timeout)
                self._accept(ev, fut)
            except asyncio.TimeoutError:
                log.info("give up seq %s", self.next_seq)
                self.skipped.add(self.next_seq)            # D3: the missing head is lost
                self.next_seq += 1
                self.gap_since = None
            await self._drain()

    def _accept(self, ev, fut):
        seq, h = ev.seq, ev.payload_hash
        if seq in self.done:
            ph, reply = self.done[seq]
            fut.set_result(reply if ph == h else Reply.error(409, "PAYLOAD_MISMATCH"))
        elif seq in self.skipped or seq < self.next_seq:
            fut.set_result(Reply.error(409, "STALE_SEQ"))
        elif seq in self.pending:
            p = self.pending[seq]
            if p.event.payload_hash == h: p.futures.append(fut)
            else: fut.set_result(Reply.error(409, "PAYLOAD_MISMATCH"))
        else:
            self.pending[seq] = _Pending(ev, [fut])
            if seq > self.next_seq and self.gap_since is None:
                self.gap_since = time.monotonic()

    async def _drain(self):
        while self.next_seq in self.pending:
            p = self.pending.pop(self.next_seq)
            try:
                reply = await self.pipeline.process(self.s, p.event)
            except Exception:
                log.exception("pipeline crash seq=%s", p.event.seq)
                reply = Reply.safe_fallback(p.event)       # never kill the actor
            self.done[self.next_seq] = (p.event.payload_hash, reply)
            for f in p.futures:
                if not f.done(): f.set_result(reply)
            self.next_seq += 1
            self.gap_since = None
        if self.pending and self.gap_since is None:
            self.gap_since = time.monotonic()              # new head is missing, later seqs are waiting
```
**Registry rules:** `start(ev)` creates the state and actor and stores `done[1]`. A duplicate seq 1 with the same hash gets the stored ACK (or awaits the in-progress start); a different hash gets 409. `get(sid)` raises `ApiError(400, "UNKNOWN_SESSION")` if the session is absent; the validator calls it before the account checks.

## Appendix E: compiler pieces (Alif)

**Outcome regex (deterministic)**
```python
import re
DEC = [("APPROVE", r"\bapprov(e|ed|es|ing)\b"), ("HOLD", r"\b(hold|holds|held|holding)\b"),
       ("DECLINE", r"\bdeclin(e|ed|es|ing)\b")]
RSN = [("ACCOUNT_TAKEOVER", r"\baccount takeover\b"), ("MULE_ACTIVITY", r"\bmule activity\b"),
       ("SOCIAL_ENGINEERING_SCAM", r"\bsocial engineering scam\b"), ("CARD_TESTING", r"\bcard testing\b"),
       ("DORMANT_REACTIVATION", r"\bdormant reactivation\b"), ("NONE", r"\bno fraud reason\b")]

def parse_outcome(text: str):
    t = re.sub(r'"[^"]*"|“[^”]*”', " ", text).replace("’", "'").lower()   # drop quoted values first
    decs = {d for d, p in DEC if re.search(p, t)}
    rsns = {r for r, p in RSN if re.search(p, t)}
    freeze = bool(re.search(r"\bfreez(e|es|ing)\b[^.]*\baccount\b|\baccount\b[^.]*\bfrozen\b", t))
    if re.search(r"\b(don't|do not|dont)\s+check\s+any\s+further\s+rules\b", t): stop = True
    elif re.search(r"\bkeep\s+checking\s+the\s+rest\b", t): stop = False
    else: stop = None
    return {"decision": next(iter(decs)) if len(decs) == 1 else None,
            "reason": next(iter(rsns)) if len(rsns) == 1 else None,
            "freeze": freeze, "stop": stop}
```

**Validators (deterministic; each returns a list of error strings for the repair prompt)**
1. Shape: a leaf has `fact` (str), `op` ∈ {eq, neq, gt, gte, lt, lte, in, not_in, contains_any, is_missing} and `value`; `all`/`any` are lists; `not` is an object; depth ≤ 6.
2. Fact is a known `event.<path>`, a built-in or a feature. Otherwise it is allowed only if it starts with `undefined.` or matches a feature template with an **unlisted** window (for example `f.out_count_12m`). Both read as missing.
3. Every int value (including list elements) appears in the text as a number token (`-?\d+`).
4. For each feature with a window, its N appears in the text as `N minute`.
5. Every string value of a non-enum fact appears **verbatim inside quotes** in the text.
6. Enum facts (`event.type`, `rail`, `customer.segment`, `customer.age_band`, `entry_mode`, `verdict`) use valid enum values.
7. `gt`/`gte`/`lt`/`lte` take an int; `in`/`not_in`/`contains_any` take a list; `contains_any` takes strings.
8. `decision` ∈ {APPROVE, HOLD, DECLINE}; `reason` ∈ families ∪ {NONE}; `freeze` only with DECLINE; `stop` is a bool. They agree with `parse_outcome` wherever it is not None; otherwise the regex value replaces the LLM's.
9. Canonicalize: whole floats become ints; `is_missing` value → null; sort nothing (keep the text's order).

**System prompt (build the catalog section from `catalog.py`)**
```text
You compile one fraud rule, written in English by a bank's risk desk, into exact JSON.
Return ONLY a JSON object: {"when": <condition>, "decision": "APPROVE|HOLD|DECLINE",
 "reason": "ACCOUNT_TAKEOVER|MULE_ACTIVITY|SOCIAL_ENGINEERING_SCAM|CARD_TESTING|DORMANT_REACTIVATION|NONE",
 "freeze": true|false, "stop": true|false}
<condition> = {"fact": <keyword>, "op": <op>, "value": <json>} | {"all": [..]} | {"any": [..]} | {"not": <condition>}
ops: eq neq gt gte lt lte in not_in contains_any is_missing

KEYWORDS (use exactly one of these names per phrase; every phrase names its keyword by meaning):
<<CATALOG: keyword | type | applies to | meaning, for every event field, built-in fact and feature>>

HOW THE DESK SPEAKS (follow strictly):
- "X or more"/"at least X" -> gte; "X or less"/"no more than X" -> lte; "more than X" -> gt; "less than X" -> lt.
- "is not equal to"/"is something other than" -> neq. "it is not the case that ..." -> {"not": ...} over that whole group.
- "is missing or null" -> is_missing (value null). "is one of" -> in; "is none of" -> not_in (also for one element).
- "contains any of these, ignoring case: ..." -> contains_any with the quoted strings.
- "both A and B" / "all of these" / "three things: ..." -> all.  "either A or B" / "any one of these" -> any.
- "one of an empty list of values, which is never true" -> in []. "all of an empty list of conditions are met,
  which is always true" -> {"all": []}. "any one of an empty list of conditions, which is never true" -> {"any": []}.
- Numbers: copy the digits exactly as ints. Quoted text: copy EXACTLY (case, spaces, Bangla) as JSON strings.
- Booleans: true/false. "the number 1" -> 1 (int). "the string \"7000\"" -> "7000". Keep a type mismatch as written;
  never "fix" it.
- Plain words for published enum values map to the exact enum: "sent by RTGS" -> event.rail eq "RTGS";
  "elderly customers" -> event.customer.segment eq "ELDERLY"; "aged 60 or more" -> event.customer.age_band eq "60+".
- Feature windows must match EXACTLY. If the text's window or measure is not in the table (e.g. 12 minutes), or the
  text names something the table does not define (e.g. a risk score), still output the leaf, with fact
  "f.<closest_name_with_the_stated_window>" or "undefined.<short_name>". Never round to a listed window.
- "the current event also counts"/"counting this one too" picks the *_inc / current-included keyword; otherwise the
  keyword whose current event does not count.
- Outcome words: approve/hold/decline; "as an account takeover", "as mule activity", "as a social engineering scam",
  "as card testing", "as a dormant reactivation", "with no fraud reason"; "freeze the account" -> freeze true;
  "don't check any further rules" -> stop true; "keep checking the rest" -> stop false.
- Encode every part of the condition and nothing else. Do not add event-type checks the text does not say.
```

**Few-shot examples** (the first three are the organizers'; the rest show the conventions)
```text
TEXT: If the customer's SIM was swapped 60 minutes ago or less, and it's a transfer to a payee they have never paid
before, and on top of both of those either the amount is 50000 Taka or more or the account has already sent 1 or more
outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 10 minutes before this one, then
decline it as an account takeover, freeze the account, and don't check any further rules.
JSON: {"when":{"all":[{"fact":"f.mins_since_sim_swap","op":"lte","value":60},
 {"fact":"counterparty.is_new","op":"eq","value":true},
 {"any":[{"fact":"event.amount","op":"gte","value":50000},{"fact":"f.out_count_10m","op":"gte","value":1}]}]},
 "decision":"DECLINE","reason":"ACCOUNT_TAKEOVER","freeze":true,"stop":true}

TEXT: (R-2 wording of the same rule: "Decline it as an account takeover and freeze the account when three things
come together: ...") -> the same JSON.

TEXT: If the customer has failed to log in 2 or more times in the 45 minutes before this event, and their SIM was
swapped 60 minutes ago or less, hold it for the analysts as an account takeover, and keep checking the rest.
JSON: {"when":{"all":[{"fact":"f.failed_logins_45m","op":"gte","value":2},
 {"fact":"f.mins_since_sim_swap","op":"lte","value":60}]},
 "decision":"HOLD","reason":"ACCOUNT_TAKEOVER","freeze":false,"stop":false}

TEXT: Decline it as a social engineering scam and keep checking the rest if whether the payee is new equals the
number 1.
JSON: {"when":{"fact":"counterparty.is_new","op":"eq","value":1},
 "decision":"DECLINE","reason":"SOCIAL_ENGINEERING_SCAM","freeze":false,"stop":false}

TEXT: Hold it for the analysts as mule activity and keep checking the rest when either the number of different
accounts that sent transfers to the same payee account in the 15 minutes before this event, the current transfer
also counting, is at least 3, or the customer's risk score is more than 70.
JSON: {"when":{"any":[{"fact":"f.senders_15m","op":"gte","value":3},{"fact":"undefined.risk_score","op":"gt","value":70}]},
 "decision":"HOLD","reason":"MULE_ACTIVITY","freeze":false,"stop":false}

TEXT: If both the memo contains any of these, ignoring case: "lottery", "প্রাইজ", and it is not the case that the
customer is an elderly customer, decline it as a social engineering scam, freeze the account, and don't check any
further rules.
JSON: {"when":{"all":[{"fact":"event.memo","op":"contains_any","value":["lottery","প্রাইজ"]},
 {"not":{"fact":"event.customer.segment","op":"eq","value":"ELDERLY"}}]},
 "decision":"DECLINE","reason":"SOCIAL_ENGINEERING_SCAM","freeze":true,"stop":true}

TEXT: Approve it with no fraud reason and keep checking the rest if the number of outgoing payments (transfers, MFS
cash-outs, card payments or bill payments) from the same account in the 12 minutes before this one is 2 or more.
JSON: {"when":{"fact":"f.out_count_12m","op":"gte","value":2},
 "decision":"APPROVE","reason":"NONE","freeze":false,"stop":false}      # 12 is not a listed window -> undefined
```

## Appendix F: pipeline core (Ragib)
```python
ACK = {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}

class DecisionPipeline:
    def __init__(self, features, engine, explain):
        self.features, self.engine, self.explain = features, engine, explain

    async def process(self, s, ev):
        t = ev.type
        try:
            if t == "RULES_UPDATE":
                s.ruleset = s.compiler_handle(ev.raw["rules"], previous=s.ruleset)   # failure keeps previous
                return Reply.ok(ACK)
            if t == "ANALYST_VERDICT":
                self._verdict(s, ev); return Reply.ok(ACK)
            if t in MONEY_IN or t in MONEY_OUT:
                return await self._money(s, ev)
            return Reply.ok(ACK)
        finally:
            s.history.append(ev); s.by_seq[ev.seq] = ev                # every processed event is history

    async def _money(self, s, ev):
        r = ev.raw; acct = s.accounts[r["account_id"]]; amt = r["amount"]
        if ev.type in MONEY_IN:                                          # step 1
            acct.available += amt
            return self._reply(ev, "APPROVE", ["NONE"], [], [], acct.available, None)
        if acct.frozen:                                                  # step 2
            return self._reply(ev, "DECLINE", ["ACCOUNT_FROZEN"], [], [], acct.available, None)
        if acct.available < amt:                                         # step 3
            return self._reply(ev, "DECLINE", ["INSUFFICIENT_FUNDS"], [], [], acct.available, None)
        rs = await s.ruleset.get(deadline=ev.deadline)                   # step 4 (default-only if none)
        facts = self.features.facts_for(ev, s.history, s)               # BEFORE any money effect
        out = self.engine.decide(rs, facts)
        decision, reasons = out.decision, out.reason_codes
        if decision == "HOLD":                                           # step 5
            bucket = ev.ts.strftime("%Y-%m-%dT%H")
            if s.holds_used[bucket] >= s.capacity:
                decision, reasons = "APPROVE", ["HOLD_CAPACITY_EXCEEDED"]
            else:
                s.holds_used[bucket] += 1
        actions = []
        if decision == "DECLINE" and out.freeze:                         # step 6
            acct.frozen = True
            actions = [{"type": "FREEZE", "account_id": acct.id}]
        payee = r["counterparty"]["account_id"] if r.get("rail") == "INTERNAL" else None
        if decision == "APPROVE":                                        # step 7
            acct.available -= amt
            if payee: s.accounts[payee].available += amt
        elif decision == "HOLD":
            acct.available -= amt
            s.holds[ev.seq] = Hold(acct.id, amt, payee)
        return self._reply(ev, decision, reasons, out.matched_rules, actions, acct.available, out.facts)

    def _verdict(self, s, ev):
        ref, verdict = ev.raw["ref_seq"], ev.raw["verdict"]
        h = s.holds.get(ref)
        if h is not None and h.status == "OPEN":
            if verdict == "FRAUD":
                s.accounts[h.account_id].available += h.amount; h.status = "RELEASED"
            else:
                h.status = "CAPTURED"
                if h.internal_payee: s.accounts[h.internal_payee].available += h.amount
        if verdict == "FRAUD":                                           # D8
            past = s.by_seq.get(ref)
            if past is not None and past.type == "TRANSFER":
                s.fraud_payees.add(past.raw["counterparty"]["account_id"])

    def _reply(self, ev, decision, reasons, matched, actions, balance, facts):
        body = {"decision": decision, "reason_codes": reasons, "matched_rules": matched,
                "actions": actions, "balance_after": balance,
                "explanation": self.explain(ev, decision, reasons, matched, facts)}
        if facts is not None: body["facts"] = facts
        return Reply.ok(body)
```

**Night 0 sanity check (must reproduce):** seq 6 TRANSFER of 15,000 from A-113 (balance 80,000). R-ATO-02 does not match (amount < 50000, `f.out_count_10m`=0). R-ATO-03 matches (2 failed logins in 45 min, SIM swap 15 min ago), so HOLD, which is within capacity 5. Response: `HOLD`, `["ACCOUNT_TAKEOVER"]`, `["R-ATO-03"]`, `[]`, `balance_after` 65000, facts `{f.mins_since_sim_swap: 15, counterparty.is_new: true, f.out_count_10m: 0, f.failed_logins_45m: 2}`.
