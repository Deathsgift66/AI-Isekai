# Account usage ledger, v1 (design)

Status: designed and implemented offline (`runtime/account.py`, `rules/account.json`, `runtime/tests/test_account_ledger.py`).
The owner authorised design, documentation and offline implementation only. This document authorises no infrastructure,
deployment, production billing, payment provider integration or paid model call.

Binding inputs:
- the owner's rulings of 2026-11-05 on the ledger and Genesis: turn classification, subscription model, Genesis credits;
- the owner's Genesis v1.2 rulings (same date), sections 1, 5, 6, 7, 8, 10 and 12: tiers, turn 0, credit reservation,
  Genesis model failure, play after exhaustion, retention, cost targets;
- Round 4 risk A4 (`docs/systems/audits/round_4/C_architecture_risks.md`) and decision P3 (`E_owner_decisions.md`).

Where this design and P3 differ, the 2026-11-05 rulings are newer and win (`/renarrate`, section 1). The owner's priority
order holds throughout: state integrity, then player agency, world consistency, narration quality, generation
performance, and cost optimization last.

Reused, not rebuilt: the campaign request ledger and its exactly-once commit (`store.commit_turn`, `add_revision`,
`record_usage_only`, `finish_free`), the per-campaign billing meter (`cost.record`), the tier prices and turns in
`rules/pricing.json`, the per-campaign rate limit (`security.rate_ok`), the R7-I authorisation ledger in scene meta
(`agency.ledger`), the outcome kinds set by `turn.Game._play`, the engine's no-model path (the provider breaker) and the
price table (`llm.price`).

## 1. Two counters

Each request gets one classification and two numbers:

- **campaign turn**: counts toward the 120,000-turn support commitment (and the 190,000 engineering target). It is a
  lifetime count per campaign and never resets. The subscription terms must keep it distinct from the post-cancellation
  retention period (section 9).
- **billable**: counts toward the account's AI allowance. It resets each billing period (a trial never resets).

The owner's table, exactly, with the Genesis rows of the v1.2 rulings:

| Outcome | Campaign turn | Billable | Ledger class |
|---|---|---|---|
| World generation | 0 | 0 | `genesis` (the credit covers it) |
| Initial narrated opening | turn 0 (not counted) | 0 | `genesis` (the credit covers it) |
| AI-narrated gameplay (the first is turn 1) | 1 | 1 | `gameplay_ai` |
| Local action that changes world state or advances time | 1 | 0 | `local_action` |
| Local-only observation or inventory | 0 | 0 | `observation` |
| /inspect, /chronicle, /journal | 0 | 0 | `free_command` |
| Clarification or confirmation request | 0 | 0 | `clarify`, `confirm` |
| Cancelled action | 0 | 0 | `cancelled` |
| Failed or rolled-back action, model error | 0 (nothing committed) | 0 | `failed` |
| Rate-limited request | 0 | 0 | `rate_limited` |
| /renarrate | 0 | separate 10/day allowance | `renarrate` (column `renarrate` = 1) |

Classes the table implies but does not name, all 0/0 unless stated: `exhausted` (refused or waiting because the AI
allowance is used up), `archived` (the subscription has lapsed), `disclosure` (a charge was disclosed and not yet
accepted, section 5), `replayed` (a resend of a committed request: the stored answer is returned and nothing is charged
again), `rejected` (the same request id is in flight elsewhere) and `ai_command` (0/1: a command that used a model after
the player accepted a disclosed charge).

### How a request is classified

`account.classify(store, request_id)` reads only the campaign store, so the live settlement and a reconciliation after a
crash reach the same answer. Every signal is typed; no player words are inspected.

1. No request row: refused before the campaign registered it (the campaign rate limit) or never reached it.
2. Request `received`: still in flight; not classified yet.
3. Request `failed`: `refused: ai_required` (the local-only gate, section 7) is `exhausted`; any other `refused: ...` is
   `rate_limited`; anything else is `failed` (stage error, invariant, lost compare-and-swap, internal error).
4. Request `committed` with a scene carrying this request id (a played turn):
   - a usage row of that turn whose outcome is a model answer (`end_turn`, `stop_sequence`, `max_tokens`) makes it
     `gameplay_ai`;
   - otherwise, if the turn's authorisation ledger (scene meta `authority`, R7-I) holds an event authorised by the
     action itself (`intent`, `confirm`, `referee` or `offer`, not `simulation`), it is `local_action`: the PC's own
     action changed something or spent game time ("wait an hour");
   - otherwise it is `observation` ("look around", "check my inventory"): off-screen life the engine simulated in the
     same commit (a town's `advance`, a `tell`) is the world's doing, not the player's.
   - Scenes written before the authorisation ledger fall back to the events: any change or any span of game time.
5. Request `committed` without a scene: a re-narration (usage rows with purpose `renarrate`), `/cancel`, a
   confirmation, a clarification, a refusal by a campaign limit, or a free command.

Notes:

- Turn numbers: Genesis commits the opening as scene 0 (`Game.create`), so the first played turn is turn 1. A local-only
  observation is still committed as a scene (the engine needs the history), but it is not a campaign turn for the
  commitment: the commitment counter is the ledger's, not the scene table's row count.
- A turn narrated without a model because the provider breaker was open is not billed (P3).
- **Model error, known gap.** The v1.2 ruling says a model error commits nothing. The engine today falls back to template
  narration after a narration provider error and commits the turn; the ledger bills it 0 (no model answer), but it still
  counts as a campaign turn if the action acted. Making a model error commit nothing is an engine change in `turn._play`
  (the narration path, which other batches own); it is staged for the turn owner, not done here.
- `/correct` commits a correction but is a command: 0/0.
- An explicit cancel is the new `/cancel` command (two lines in `turn.command`; `_play` already clears a pending
  confirmation on any command). A different input after a confirmation request is a new request, classified on its own.
- `/renarrate` is a separate allowance of 10 a day (P3 had it count against the premium allowance; the newer ruling
  replaces that). The cap is account-wide and per UTC day, on top of the existing per-campaign cap of 10 per game day.

## 2. Every request is recorded

One SQLite file per account holds a `ledger` table with one row per request attempt, keyed `(request_id, attempt)`:
campaign, billing period, UTC day, time, input type (`text` or `/command`, never the player's words), state (`open`,
`settled`), the allowance hold while open, class, the two counters, the `/renarrate` and assist counts, whether this row
settles the campaign commit, turn, tokens, model cost, a reason, and who settled it (`live`, `reconcile`,
`reconcile-late`, `account`).

Requests the account refuses before the campaign sees them (account rate limit, exhausted allowance, archived account,
renarrate cap, undisclosed charge, refused Genesis) are written settled at once. Everything else is written `open` before
the game runs and settled after it, so a crash in between still leaves the request on record. Genesis requests are
ledger rows too (`/genesis`: refused, committed as turn 0, failed with the credit released, abandoned). A resend of the
same request id is a new attempt row; at most one row per request id settles its commit (section 8). Zero-charge
requests are recorded exactly like charged ones: the property test checks that the ledger's request ids equal the
requests sent. A flood of rate-limited requests is recorded row by row; compacting such rows into per-minute counts
after a retention window is a later storage option that keeps every count.

## 3. Tiers and the shared allowance

Planned commercial allowances (owner, 2026-11-05), not yet cost-validated guarantees:

| Tier | Price | AI turns | Genesis credits |
|---|---|---|---|
| Adventurer (was "Low") | $14.99 | 1,050 a month | 3 a month |
| Hero (was "Mid") | $19.99 | 1,600 a month | 4 a month |
| Legend (was "High") | $24.99 | 2,250 a month | 6 a month |
| Extreme, provisional (pending full-use cost testing) | $49.99 | 5,500 a month | 6 a month (more turns do not mean more credits) |
| Free trial | $0 | 30 in total | 1 in total |

Prices and monthly turns are read from `rules/pricing.json` (the one place they already lived); `rules/account.json` adds
the Genesis credits, the trial and the provisional flag. `low`, `mid` and `high` are kept as aliases. An allowance set to
null fails closed: gameplay raises `account.Unconfigured`; free commands still work.

All campaigns of an account share one allowance. The period is the UTC calendar month (anchoring it to the renewal date
is an owner TODO for when billing exists); a request belongs to the period in which it started. The trial has a single
lifetime period: its turns and its credit never renew; when they are gone, play waits for a subscription.

The allowance check is `billed + held < allowance`, where `held` counts open gameplay rows holding a reservation; the
check and the hold are one `BEGIN IMMEDIATE` transaction on the account file, so campaigns of one account played at once
cannot both take the last turn (section 8).

Account-wide rate limits protect the free operations, which no allowance bounds: `requests_per_minute` (all requests),
`free_per_minute` and `free_per_day` (requests not billed). Rows refused by the limit do not count toward it, so a flood
cannot extend its own lockout. The trial has tighter limits. Trial abuse controls beyond that (one trial per verified
identity, payment instrument and device) belong to the service layer and are not built offline. The per-campaign limit
(`security.rate_ok`, 20 a minute) stays.

When the ledger goes live, the per-campaign turn allowance in `cost.admit` must stop binding, or one campaign would hit
its own plan limit before the shared one: set `pricing.over_allowance` to `"account"` (any value but `"block"` turns that
check off). The per-campaign token cap stays as a safety cap; premium routing (`cost.route`) stays per campaign. Not
changed here, because live billing is not authorised.

## 4. Genesis credits

API: `begin_genesis(id, regenerates=None)`, `genesis_attempt(id, error=None, kept=None, calls=())`,
`commit_genesis(id, game)`, `fail_genesis(id, reason)`, `abandon_genesis(id)`, `credits_left(period)`,
`delete_campaign(campaign_id)`.

- **Reserve, finalise, release.** `begin_genesis` reserves a credit when the player requests creation. `commit_genesis`
  finalises it when the opening commits (a successful Genesis). A failure releases it (`fail_genesis`, or the last
  failed attempt). Each step is one account transaction; `begin_genesis` is idempotent per Genesis id, so a server
  retry reserves nothing new, and simultaneous requests are serialised (the test runs six threads, each retrying, against
  three credits: exactly three win).
- **No rollover.** Credits are per billing cycle. The cycle in which a Genesis begins pays: one begun at 23:59 before the
  reset and committed after it uses the original cycle's reserved credit and leaves the new cycle's credits whole.
- **Turn 0.** World generation and the opening scene are covered by the credit: the ledger records the committed opening
  as turn 0 with no campaign turn and no billable turn; the first successful AI-narrated action is turn 1, billed 1.
- **Model failure.** At most `max_attempts` (3) generation attempts. `genesis_attempt` records each attempt's model calls
  (provider cost and errors, section 6) and merges the valid intermediate outputs to keep (`kept`) for the next attempt.
  The third failure releases the credit; the player may request creation again. No fourth attempt is accepted, and no
  simpler substitute world is produced: a deterministic fallback may come later only if it meets the same quality and
  consistency requirements.
- Deleting a campaign never restores a credit. Regenerating a completed opening is a new Genesis and consumes a new
  credit (`regenerates` records which campaign it replaces). Existing campaigns stay playable across cycles and need no
  credit to continue. A lapsed account cannot start a Genesis.
- **Abandoned openings (proposed rule).** An opening generated but never committed is abandoned, by the player or
  automatically after `open_expires_hours` (24). Each cycle the first `credits x free_abandons_per_credit` abandons are
  free; after that every new Genesis that cycle is charged its credit when it starts, and abandoning it does not refund
  it (a system failure still does). At most `max_open` (1) opening may be open at a time. The free Genesis work an
  account can cause is therefore at most twice its credits a cycle; a player who commits their openings never meets the
  rule.

## 5. Unexpected model calls in free requests

| Where | What happens | Why |
|---|---|---|
| Referee call that ends in a confirmation request (`out.confirm_proposal`) | assist budget | the call is what discovers the risk; it cannot be disclosed before it is made |
| Paid calls of a turn that then failed or lost its compare-and-swap | assist budget | P3: failed-turn spend stays with the operator |
| A free command (`/inspect`, `/chronicle`, `/journal`, ...) that calls a model although it should not | assist budget, plus an operator alert | a defect, not a feature; the player is never charged for it |
| A command meant to use a model (none today; e.g. a future prose `/chronicle`) | disclose first | listed in `disclose_commands`; the first send returns the charge and the remaining allowance, the resend with `accept_charge` holds one turn and is billed only if a model actually answered |
| `/renarrate` | its own 10/day allowance | owner table |
| The model interpreter (future) | billed with its turn when the turn is gameplay; assist when the request ends free | part of resolving the turn |

The assist budget is operator-funded: `assist_fraction` (5%) of the tier's allowance, counted in model calls. Every
assisted call is on the ledger row (`assist`); exceeding the budget raises an operator alert. The account's provider
recorder sees every call, so a call the campaign did not record as usage is detected and still counted.

## 6. Provider cost and cost targets

`Account.attach(game)` wraps the game's provider in a recorder (`account.Recorder`). Every call of a request, failed ones
included, becomes a `provider_call` row: request id, attempt, campaign, time, model, purpose, the four token counts, the
cost the response reported, a list-price estimate (`est_usd`, from `llm.price`, also for offline simulated calls, so the
first authorised tests measure real numbers), `simulated`, `unpriced`, the provider's request id, latency and stop reason.
Genesis attempts record their calls the same way, keyed by the Genesis id. This is independent of the player-facing
counters: a call made for a free request is still a provider cost.

Daily reconciliation, design hook only: `reconcile_provider(day, report)` takes the provider's usage export for a day and
reports calls only in the ledger, calls only at the provider, calls without a provider id, and the cost difference; the
result is kept per day. Fetching the export is service work and is not built. Round 4 A4 asked for the provider request
id to be stored: it is.

Cost targets (owner): ordinary gameplay at most **$0.00140 per accepted turn** blended, stretch **$0.00105**. Genesis is
measured separately and added to full-subscriber profitability projections. `cost_report(period)` gives gameplay
provider cost per accepted turn (a committed campaign turn) against both targets, with Genesis cost apart. All figures are
estimates until paid testing is authorised; none is authorised here.

## 7. When the allowance runs out

Owner ruling (resolves the earlier open choice): local, deterministic actions that the engine fully validates continue,
rate-limited; actions that need AI narration, generated NPC dialogue or new world content wait for renewal or an
authorised additional purchase. Campaigns, inventories, journals, maps, character statistics and memories stay
accessible.

Implementation (`exhaustion_mode: local_only`, the default): the account runs the turn with the provider recorder
blocked and the engine's no-model path on (the open-breaker path, so the referee and narrator ask no model), and sets
`game.require_local`. In `turn._play`, after the action is resolved and staged in memory but before narration and the
commit, a turn whose narration contract is not in the reflex lane (the lane the engine narrates itself: waiting, looking,
checking one's things) is refused with `refused: ai_required` and commits nothing. So:

- "wait an hour", "look around", "check my inventory": committed, billed 0 (`local_action` or `observation`);
- "I juggle", "go to the market", "talk to the innkeeper": nothing committed, `exhausted`, with the renewal date;
- every read command works; canon-writing commands that need no model (`/correct`) work; a disclosed command that needs
  a model waits.

The campaign is never touched by a refused request: the test checks the state hash, the hash chain, the campaign-turn
count (the remaining supported lifespan), the per-campaign meter and the model-call count, reopens the file, plays a
local action, and plays an AI turn after renewal. `read_only` remains a configurable alternative (no request may append
to campaign history).

## 8. Exactly once across two stores

The campaign file and the account file are separate SQLite databases; there is no shared transaction. The protocol:

1. **Reserve** (account transaction): rate limits, allowance check, and an `open` ledger row keyed `(request_id,
   attempt)` with a hold. A retry of a request that already holds a reservation takes no second hold. No model call has
   happened yet.
2. **Commit** (campaign transaction, unchanged): events, scene, chain row, usage rows, the billing meter row and the
   request row move to `committed` together (`store.commit_turn`), or the request ends `failed` / is answered free.
3. **Settle** (account transaction): classify from the campaign's rows (section 1); claim the request's campaign usage
   rows (`usage_claim`, primary key `(campaign_id, usage_id)`); write the class, counters, tokens and cost on the open
   row; release the hold. If another row already settles this request's commit, this row is `replayed`.
4. **Reconcile** (`reconcile(stores)`, on start-up and periodically): settle every open row from its campaign; release one
   whose campaign request never committed and is older than `stale_after_s` (120 s, the store's own takeover
   threshold); then scan each campaign's committed requests since the last scan (with a margin) and settle any that has
   no committed ledger row (`reconcile-late`).

**No double charge.** A charge is only ever on a row with `committed = 1`. A unique index allows one such row per request
id, and step 3 checks it inside the account transaction. The campaign commits a request at most once (request primary
key, compare-and-swap on the head, a committed request is never re-run). Usage rows are claimed once each, so tokens and
cost are not counted twice either. Replays, retries after a crash and reconciliation are all idempotent.

**No lost charge.** The campaign's committed rows are the source of truth, and every committed request is settled by
some path: the live settle right after the commit; the reconciler for an open row a crash left behind; the late scan for
a commit the account never saw (a slow process that committed after its open row was released as stale, a request that
reached the campaign without the wrapper). The late scan can overshoot the allowance by the few requests that committed
after their reservation was released; it never misses one.

| Crash point | Campaign | Account | Recovery |
|---|---|---|---|
| before reserve | nothing | nothing | the client retries |
| after reserve, before commit | `received` or nothing | open row, hold | reconcile releases it as `failed` (free); a retry reserves again |
| after commit, before settle | `committed` | open row, hold | a retry is `replayed` from the store and settles the commit; or reconcile settles it |
| after settle | `committed` | settled | nothing to do |

**Concurrency.** Each process or thread opens its own connection to the account file. The allowance check and the hold
share one `BEGIN IMMEDIATE` transaction, so two campaigns of one account playing at once are serialised at the
reservation and cannot both spend the last turn. No account lock is held during the model call or the campaign commit.
Two attempts of the same request id run concurrently are resolved by the campaign (`DuplicateRequest`: the second is
`rejected`) and by the unique committed row. Genesis reservations use the same pattern.

## 9. Retention, archival, deletion and export

- **Ledger.** A separate file, never touched when a campaign file is deleted or archived: `delete_campaign` only marks
  the registry row; the test deletes the campaign file itself and finds every ledger row unchanged. This resolves the
  Round 4 A4 conflict (legal retention vs deleting the campaign file). The ledger stores no player text, only the input
  type, the command name and the classification, so keeping it does not keep the story. Its own retention after account
  closure is a legal TODO.
- **Lapse.** When the subscription lapses (`lapse()`), the account's campaigns are archived for 24 months
  (`archive_months`): they stay readable and exportable, but play, canon writes, `/renarrate` and new Genesis are refused
  (`archived`). Resubscribing in that period (`resubscribe()`) restores play exactly where it stopped. Storage compaction
  during archival must keep everything needed to restore the campaign faithfully.
- **Deletion notices.** `archive_status()` reports the end of the archive and the notices due 90 and 30 days before it,
  each once, with the export offered (P7: data file and Markdown story). Players may request deletion earlier; an export
  is offered before any permanent deletion. Sending notices and the export itself are service work.
- P2's pruning of refused and failed rows in a campaign's own request table is unaffected: the account ledger keeps its
  own record of those requests. `export()` returns every ledger row, deleted campaigns included.

## 10. Integration and replay safety

- `Account.play(game, text, request_id, accept_charge=False)` wraps `Game.play`. It is the single classification hook;
  the rate limits, archive gate, renarrate cap, disclosure gate and allowance reservation run inside it, before the game.
- `turn.py`, about eight lines: `/cancel` (two lines and the help text), and the local-only gate in `_play` (three lines
  and its message) that refuses a non-reflex turn while `require_local` is set; the flag is off unless the account sets
  it for one request.
- `store.py`: `add_revision` now writes the re-narration's request id on its usage rows (it wrote NULL), so its tokens
  are attributed to the request that paid for them.
- Not changed: `project.py`, any replay file or rule, the event log, scene meta, checkpoints. `account.py` is not in
  `REPLAY_CODE` and `account.json` is not in `REPLAY_RULES`; `rules_version` and `SEMANTICS` are unchanged.
  `test_the_account_ledger_is_not_canon` plays the same inputs with and without the wrapper and gets identical event
  logs and state hashes.

## 11. Open decisions

- **O1** The Extreme tier: provisional until full-use cost testing (needs paid-test authorisation).
- **O2** Whether `/renarrate` stays available when the AI allowance is used up (`renarrate_when_exhausted`, now yes,
  because the owner made it a separate allowance).
- **O3** The assist budget size (now 5% of the allowance) and what happens past it (now an operator alert only).
- **O4** Billing period anchor: calendar month (now) or the subscription renewal date.
- **O5** Legal retention period for ledger rows after account closure.
- **O6** Abandoned-opening rule parameters (free abandons per credit, 24-hour expiry, one open opening at a time).
- **O7** Model error during gameplay: the engine change that makes it commit nothing (section 1), for the turn owner.
- **O8** The "authorised additional purchase" that lifts an exhausted allowance: product and pricing not defined.
