# Night Watch — video script (3:30–4:00)

Record 21:00–21:20 · 1080p · OBS or Loom · upload **unlisted** (YouTube) or Drive "anyone with the link"
by 21:20 · open the link in an incognito window before submitting.

**Before recording:** prod is up; one terminal ready in the repo with the venv active; the README
architecture diagram open in the browser; font size large; notifications off.

---

## 0:00–0:20 · Ariful · The problem
**On screen:** title slide or README top + live URL.

> "We're MIST_Dreamers. Night Watch is Byte City Bank's real-time fraud rule engine. Three things make it hard:
> the rules arrive in plain English and change mid-night, the money is real so every balance must be exact,
> and the events arrive messy — out of order, duplicated, sometimes dropped. Every event needs the one correct
> answer within 8 seconds."

## 0:20–1:10 · Ragib · Architecture
**On screen:** README architecture diagram, then `app/application/session_actor.py`.

> "Clean architecture: API, application, domain, infrastructure. The domain has no framework code, so we test
> every rule without HTTP or an LLM.
> Each night gets its own asyncio actor. It owns that night's state, so we need no locks and nights can't leak
> into each other. It buffers events until their seq is next, waits the gap timeout for a missing one and then
> gives it up — a late copy gets STALE_SEQ — and stores every reply, so a duplicate gets exactly the same answer,
> even after the rules change.
> Money events go through the seven pipeline steps from the spec: credit, frozen, insufficient funds, rules,
> hold capacity, freeze, apply. One process, one worker, because all state is in memory."

## 1:10–2:00 · Alif · Rules AI
**On screen:** compiler flow diagram (PLAN §4.8), then a compiled R-ATO-02 JSON.

> "The only AI is the compiler that turns the desk's English into rule JSON. The outcome — decline, hold, reason,
> freeze, stop — is parsed with a deterministic regex. The LLM only writes the condition, at temperature 0.
> Then deterministic validators check it: every fact name exists, every number and quoted string really appears
> in the text, windows match exactly. If a check fails we send the errors back for a repair, then try a second
> provider, and a rule that still fails is skipped — never a 422. Results are cached, so the same text always
> gives the same rule. We used a local Qwen model on an RTX 5060 Ti to generate paraphrased test rules and measure
> accuracy. Here's R-ATO-02 compiled: both of its English wordings give exactly this JSON."

## 2:00–2:50 · Ariful · Live demo
**On screen:** terminal.

```powershell
python tools/replay.py --base-url https://<BASE_URL> -v --file tests/scenarios/night0.json
```
> "This is our own grader, replaying Night 0 against production. Seq 4 arrives before seq 3 — watch, both come back
> in order. Seq 6 is a 15,000 Taka transfer: two failed logins in 45 minutes and a SIM swap 15 minutes ago, so
> R-ATO-03 holds it as an account takeover, balance 65,000, and these four facts are exactly the spec's."

```powershell
python tools/replay.py --base-url https://<BASE_URL> --file tests/scenarios/s_dup.json tests/scenarios/s_drop.json tests/scenarios/s_validation.json
```
> "Duplicates get the stored reply, a changed payload gets 409, a dropped seq is given up after the gap and its late
> copy is STALE. Every 400 code — and the invalid events don't take their seq's turn."

## 2:50–3:30 · Ragib · Testing + hosting
**On screen:** `python -m pytest -q` output, then the burst test output.

> "Over a hundred unit tests: the operator truth table, every feature family and window edge, every validation code,
> the actor's ordering cases, every ledger step. Our scenario nights cover duplicates, drops, freezes and verdicts,
> and a burst of 30 concurrent transfers on one account never overdraws. It runs on an Azure VM: nginx with HTTPS in
> front of exactly one uvicorn worker under systemd, with a health ping every five minutes."

## 3:30–3:50 · Ariful · Close
**On screen:** team names + URL.

> "Exact rules, no fraud checks of our own, deterministic answers. Night Watch — MIST_Dreamers. Thank you."

---

### Checklist
- [ ] Replace `<BASE_URL>` with the live URL before recording
- [ ] Run each command once before recording (warms the compile cache)
- [ ] Under 4:00
- [ ] Unlisted link opens logged-out
- [ ] Link added to the README (`<VIDEO_LINK>`) and the submission form
