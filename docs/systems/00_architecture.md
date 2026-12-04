# Isekai Engine: Integrated Architecture (Phase 0)

Status: **in force, governs phases 1-43** · Date: 2026-11-04 (module map and commands regenerated 2026-11-04 from `runtime/*.py`) · Docs in `docs/systems/`.

This is the single architecture every category document builds on. The 30 categories are ways of *measuring* the game; they are not 30 engines. Each phase adds or extends a module of one integrated runtime, under one authority model, one event contract, one store and one cost ledger. Where a later phase changes something decided here, it amends this file in the same commit.

## 1. Baseline and lineage decision

The built runtime (`runtime/`: event projector, bitemporal atoms, Luhn codes, SQLite index, knowledge query, hash chain, checkpoints, seeding) together with `docs/Design_v3.md` and `docs/Implementation_Spec.md` is the baseline. The Continuum papers (Psychology report v1, Continuity Fabric v2, Continuum v3.1-v3.8 and their kernels under `Isekai_Continuum_v3_1_Reference_Implementation/`) are research input: each idea is adopted when it is better, with the reason recorded, and never by importing their separate stores.

Decisions taken where the two lines disagree:

| Topic | Decision | Why |
| --- | --- | --- |
| Authoritative store | One SQLite database per campaign (`campaign.db`, WAL) holding the canonical event log, scenes, turn chain, request ledger, turn ledger and usage ledger. Hosted: a PostgreSQL port with `campaign_id` leading every key is planned, not built; the current DDL and `Store` are SQLite-specific (`BEGIN IMMEDIATE`, `PRAGMA`, the backup API). Git worktree staging is dropped. | One transaction commits events, scene, chain row and ledger state together; a git process per turn costs 30-80 ms and gives no extra guarantee. Fabric v2 reached the same conclusion. |
| Derived state | `index.py` stays a rebuildable projection. Every subsystem that keeps state (emotion, variety, pacing debt, opportunity ledger) keeps it as a projection of events, never in its own authoritative table. | The four Continuum kernels each kept private SQLite truth, which is why none of them could join the runtime. |
| Event contract | Spec section 2 (`EVT-` ids, `t_start/t_end`, participants, `changes` with `before`, `rules_version`). New kinds are added to the same schema. | Built, tested, replayable. |
| Ids and codes | Keep `EVT-NNNNNN` and `§xxxxc` codes, always printed beside readable text in packets. | Codes give the validator something exact to check; the Continuum worry about opaque codes is answered by never showing a bare code. Telemetry measures citation accuracy. |
| Time | Integer game minutes; the world advances only on player input; off-screen life is settled lazily when time advances (phase 16/19). | Fixed decision in Design v3; owner decision on real-time flow remains open and is noted in STATUS. |
| Model calls | 0 calls for deterministic turns, 1 for ordinary expressive turns, 2 only when an open-ended action needs a truth-seeing referee separate from the perception-bound narrator. | Keeps the truth/perception firewall (Design v3) while meeting Fabric v2's one-call goal for most turns. |
| Psychology scale | Tiered: every NPC gets a compact core; major NPCs get full psychology. The 50-trait and 300-state catalogs are vocabulary; executable rules are promoted only with tests (phases 6, 13, 14). | Cost and testability. |
| Pricing frame | Owner's four tiers: Adventurer $14.99/1,050, Hero $19.99/1,600, Legend $24.99/2,250, Extreme $49.99/5,500 turns. | Owner's latest commercial plan. Cost engineering targets these. |
| Turn definition | One accepted player action plus its committed response. Billed only on commit; OOC commands, clarifications and platform failures are free. | Owner's plan; enforced by the turn ledger (phases 28-29). |

## 2. Authority model

Eight planes, each with exactly one owner. A module may read any plane it is entitled to; it may write only its own plane, and only through events.

| Plane | What it holds | Owner (writes) | Readers |
| --- | --- | --- | --- |
| Reality | Entities, attributes, items, locations, open items, schedule | Projector, via events proposed by mechanics, resolver, scheduler, autonomy | All code; never the narrator directly |
| Knowledge | Who learned which claim, by what route, when | Perception + projector (`learn`, `tell` events) | Cognition, speech, packets for that holder only |
| Belief | Stance, confidence, slant per holder | Projector from knowledge events; corroboration | Cognition, speech |
| Cognition | Appraisal, emotion episodes, goals, decisions | Mind modules (phases 6, 13-18) as projections; decisions become events | Speech, pacing hints |
| Expression | What NPCs say and how | Speech module (model) under a contract from cognition | Narration |
| Presentation | Scene prose shown to the player | Narration module (model) under a contract from the turn outcome | Player |
| History | Event log, scenes, chain, ledgers | Store commit only | Recall, continuity, audits |
| Execution | Requests, leases, usage, cost, telemetry | Turn engine and store | Ops, cost controls |

Hard rules derived from it:

1. **Only the player writes the player character's will.** Speech, decisions, voluntary actions, feelings, consent and thoughts of the PC enter canon only from the player's own input (phase 21 makes this a type-level guarantee).
2. **The narrator never sees truth it cannot show.** It receives a perception frame built from what the PC can perceive this turn, never the resolver's packet.
3. **A model proposes; code disposes.** Any model output that would change canon is parsed into a typed proposal, validated, and applied as events, or rejected.
4. **Beliefs are not facts.** A claim enters reality only through an event that makes it true; testimony stays a belief of its holder.
5. **Presentation-only systems (pacing, variety) cannot create world events.** They choose emphasis, order and length among things that already happened or are already eligible.

## 3. Turn lifecycle

`runtime/turn.py` runs one turn as a transaction. Steps marked *model* call a provider; everything else is code.

| # | Step | Module | Model? | Output |
| --- | --- | --- | --- | --- |
| 1 | Intake: request id, payload hash, base head | `store` | no | Duplicate id returns the stored result; different payload under the same id is rejected |
| 2 | Commands: `/ooc /pace /renarrate /correct /chronicle /recap` and the rest of the table in section 4a | `turn.command` | no | No game time, no turn charge |
| 3 | Intent compile: free text to typed `Intent` | `intent`, `interpret` | rules first; the gated model reader (`interpret.AssistedReader`, purpose `interpret`, rules/interpret_model.json) only when `model_gate` finds the rule reading unsettled; its proposal is recorded once per request id and adopted only as code renders and re-reads it, else the rule reading stands | `Intent` or `Clarify` |
| 4 | Scheduler and off-screen settle up to the intent's time estimate | `autonomy`, `offscreen` | no | Fired events, interrupts |
| 5 | Resolve the attempt | `mechanics` (code) or `referee` (model, phase 3+) | only for open-ended attempts | `Outcome`: proposed events, beats, stop point, involuntary consequences |
| 6 | NPC responses for present NPCs | `affect`, `psychology`, `social`, `speech` planning | no (decision), model only for wording | Speech acts, NPC actions as events |
| 7 | Stage: assign seq/ids, schema-validate, apply through the projector on a copy | `store`, `project` | no | Staged state or rejection |
| 8 | Perception: what the PC perceives; knowledge events for witnesses | `perception` | no | `PerceptionFrame`, `learn` events |
| 9 | Plan presentation: beats, emphasis, word target, senses, variety hints | `pacing`, `variety` | no | `NarrationContract` |
| 10 | Narrate | `narration` | yes (or template for reflex turns) | Tagged segments |
| 11 | Validate prose; repair span, regenerate once, else truncate | `prose` | repair only | Clean segments |
| 12 | Commit: events, scene, chain row, ledger, usage in one transaction with head CAS | `store` | no | Committed turn |
| 13 | Deliver and account | `turn`, `cost` | no | `TurnResult`, turn charge |

Lanes, chosen in step 3 from the intent and outcome:

| Lane | Typical turns | Calls |
| --- | --- | --- |
| Reflex | inventory, look again at an unchanged place, short wait, repeated travel leg | 0 (template narration) |
| Express | movement, buying, ordinary talk, simple checks resolved by mechanics | 1 (narration, or NPC voice in conversation) |
| Deliberate | open-ended attempts, secrets, lethal or thread-climax scenes | 2 (referee + narration), premium model when justified |

## 4. Module map

One module per responsibility, regenerated from `runtime/*.py` (one module docstring each); `runtime/schemas/` holds the event schema. Phase documents say which phase owns each module.

| Module | Responsibility |
| --- | --- |
| `store.py` | Authoritative campaign database (SQLite), atomic turn commit, ledgers, head MAC, backup |
| `llm.py` | Provider abstraction, usage accounting, deterministic scripted provider |
| `turn.py` | Turn engine: lanes, command dispatch (`command()`), guards, health |
| `play.py` | Command-line play loop (new campaign, offline scripted narrator) |
| `intent.py` | Player text to typed intent |
| `mechanics.py` | Deterministic resolution of typed intents into an Outcome |
| `referee.py` | Resolution of open-ended attempts (grammar plus model referee) |
| `opportunity.py` | Causally grounded opportunities and hooks |
| `narration.py` | Narration contract, prompt layout, model call, repair ladder |
| `prose.py` | Segment protocol and prose validators |
| `speech.py` | Dialogue acts decided in code; wording is the model's |
| `pacing.py` | Rhythm, word targets, time compression, hook budget, interruptions |
| `variety.py` | Long-window repetition control over committed scenes |
| `affect.py` | Emotion appraisal, episodes, decay, regulation |
| `personality.py` | Stable trait profile for every NPC |
| `psychology.py` | Goals, motives and weighted decisions |
| `relationships.py` | Directional bonds that change only through events |
| `social.py` | Rank, manners, lies told and caught, privacy |
| `adaptation.py` | Habits and bounded trait shifts from experience |
| `autonomy.py` | Routines, schedules and off-screen meetings |
| `offscreen.py` | Near/far day-by-day settlement life and personal agendas |
| `texture.py` | Optional texture packs for a settlement; never canon |
| `world.py` | Trade, prices, rumors, drift and news |
| `consistency.py` | Hours, access, carry limits, state check, invented-name check |
| `agency.py` | Authority over PC events, risky-action confirmation, inner voice |
| `consequence.py` | Reputation, debts, covert acts surfacing |
| `progression.py` | Practice-based skill growth and audited roll modifiers |
| `emergence.py` | Needs read from canon become consented errands |
| `conditions.py` | Lasting injuries: recovery, treatment, scars |
| `lifecourse.py` | Aging, illness, death, births, succession, season rest |
| `language.py` | Regional tongues, comprehension, customs |
| `factions.py` | Faction treasury, influence, typed plans, offices |
| `watch.py` | Town watch: cases, warrants, sentences, from what was seen or reported |
| `mystery.py` | Hidden-crime threads: clues, accusations judged on evidence |
| `home.py` | Rented room, stash, keepsakes, burglary |
| `codex.py` | The PC's own encyclopedia of people, places, factions, stories |
| `chronicle.py` | The PC's journal by day, each line cited to its event |
| `inspection.py` | Free spoiler-safe look at places, things and people |
| `memory.py` | Engine history versus character memory strength |
| `recall.py` | Perspective-correct evidence packets |
| `continuity.py` | Binding details, prose-against-canon checks, corrections, audits |
| `context.py` | One derived picture of the current scene |
| `causality.py` | Cause graph and reasons |
| `perception.py` | Who perceives an event |
| `knowledge.py` | Knowledge separation firewall |
| `knows.py` | Epistemic inheritance query (ported from `reference_impl/knows.py`) |
| `project.py` | Pure event projector: all event kinds, atoms, beliefs, side tables |
| `index.py` | Derived SQLite index: rebuild or per-event update, checksums |
| `chain.py` | Per-turn hash chain, verify, doctor |
| `checkpoint.py` | zstd checkpoint writer and loader |
| `scale.py` | Checkpoint use, tail catch-up, first-visit settlement population |
| `efficiency.py` | Model calls and tokens per turn, lane prompt budgets |
| `cost.py` | Billing ledger, plan economics, premium routing (reads `rules/pricing.json`) |
| `security.py` | Input hardening, redaction, rate limit, safe paths |
| `codes.py` | Canon codes with Luhn mod-32 check (ported from `reference_impl/codes.py`) |
| `survival.py` | Hunger, fatigue and the staged road on the Realism difficulty (phase 47) |
| `difficulty.py` | The three ways to play: easy, moderate, realism |
| `calendar.py` | Game-time formatting and weather |
| `names.py` | Culture name generators and sociolects |
| `region.py` | Procedural region map |
| `seed.py` | Campaign seeding from a brief and three anchors |

### 4a. Commands

Free: no game time, no turn charge. Dispatch is `Game.command()` in `runtime/turn.py`; any text starting with `/` goes there. `/help` prints the list below (the `/x` alias is not in the `/help` string). `runtime/play.py` also accepts `/quit` and `/exit`.

| Command | Effect |
| --- | --- |
| `/recap` | Text of the last scene |
| `/where` | Current place and time |
| `/standing` | Talk about you here, what you owe, faction standing |
| `/progress` | Skill growth summary |
| `/stats` | Per-turn timings |
| `/usage` | Model calls and token report |
| `/health` | Full self-check of chain, replay, checkpoint, index |
| `/plan` | Plan allowance and ledger |
| `/codex [name]` | Your encyclopedia; with a name, one entry. `/codex words` (also `customs`, `language`, `languages`) lists tongues, known words and customs |
| `/who <name>`, `/place <name>` | Codex lookups for a person or place |
| `/chronicle [arg]` | Your journal by day |
| `/home` | Your rented room and stash |
| `/inspect <thing>`, `/x <thing>` | Spoiler-safe look (`/x` is an alias) |
| `/rest season` | Rest a season at home or an inn, after confirmation |
| `/mortality standard\|gentle\|off` | Natural-death tone |
| `/difficulty [easy\|moderate\|realism]` | The way to play; a change is recorded (phase 47) |
| `/status` | Hunger and rest in words (Realism, phase 47) |
| `/pace quiet\|balanced\|eventful` | Pacing preference |
| `/voice off\|light` | Inner voice |
| `/confirm [off]` | Confirmation for risky actions |
| `/flag <text>` | Report an agency problem; then `/renarrate` |
| `/renarrate` | Rewrite the last scene (history is kept) |
| `/correct <text>` | Player correction of a detail |
| `/verify` | Verify history and chain |
| `/ooc` | Out-of-character note |
| `/help` | List commands |

### 4b. Glossary

- **thread**: a story-line record (entity of type `thread`, with a `kind`).
- **mystery**: a thread of a hidden crime, fixed in canon at creation (`mystery.py`).
- **case**: the watch's legal record (a thread of kind `case`; `watch.py`).
- **claim**: a canon statement with a truth flag (`claim` events).
- **belief**: who holds a claim, with source and validity (derived by the projector and `knows.py`).
- **rumor**: the identifier spelling in code, events (`rumor`) and `rules/rumor.json`; "talk" is the player-facing word.
- **sim_day**: the last simulated day of a settlement (`town.sim_day`, advanced by `advance` events).
- **chapter**: a block of turns (an integer counter, `state["chapter"]`, `chapter` column on indexed events and checkpoint header) that groups events into an archive unit; not the same as the chronicle, which is organised by day (chapter headings there are a future idea).

## 5. Determinism and replay rules

- Every function that affects canon is a pure function of (state, event or input, rules). Randomness uses `random.Random(f"{seed}:{purpose}:{key}")`.
- New projector state is created lazily (`setdefault`) so campaigns recorded before a phase replay to byte-identical records.
- Tunables live in `rules/*.json`; a tunable in Python source is a defect.
- Model outputs are stored with the turn so a scene can be re-rendered without a new call, and retries reuse stored outputs.

### Replay versions

- `project.SEMANTICS` is a hand-bumped integer. Bump it whenever the projector's output for an existing event stream
  changes on purpose; `test_project.py::test_golden_replay_guard` fails until the golden fixture is regenerated.
- `project.rules_version()` (the replay identifier) hashes SEMANTICS plus only what replay reads: the rules files in
  `project.REPLAY_RULES` and the modules in `project.REPLAY_CODE`. A checkpoint is trusted only under the identifier
  that wrote it; other rules files (codex, watch, economy, ...) can change without forcing a full replay. Add a file to
  those lists as soon as `project.apply` reads it.
- New events carry `semantics` (an integer; absent means 0). A projector fix changes behaviour only for events stamped
  with the SEMANTICS that introduced it (`ev.get("semantics", 0) >= N`), so history replays exactly as it was played.
  Example: `BELIEF_CONFIDENCE_SEMANTICS` (2), a weaker retelling no longer supersedes a surer belief in its claim family.
- Every open for writing stamps store meta `written_by = {semantics, schema_version}`. It is never lowered: if a release
  with a lower SEMANTICS opens a campaign a newer one wrote (a rollback), the campaign opens and reads, but turns are
  refused before any model call and `commit_turn`/`add_revision` raise `store.NewerCampaign`, unless it is opened with
  `force_write=True` (`Game.open(..., force_write=True)`, an operator's deliberate choice). The release canary
  (`python3 -m runtime.compat`) opens read-only and reports such campaigns as `read-only`
  (it opens through a `mode=ro` URI; a missing or unreadable path is `blocked`, exit status 1).
  Such a campaign is read-only: turns and every command that writes (`turn.WRITE_COMMANDS`: `/pace`, `/voice`,
  `/mortality`, `/rest`, `/confirm`, `/flag`, `/correct`, `/renarrate`) are refused before any model call with the same
  read-only message, and a pending confirmation is left as it is; read-only commands (`/codex`, `/chronicle`, `/who`,
  `/recap`, `/inspect`, `/help`, ...) keep working.
- One-time migrations use "covered up to" marks, never one-shot flags: `scene_hook_covered` is the last turn whose hook
  rows are complete; each open backfills the scenes after it, so turns written by an older release are indexed later.

## 6. Fallbacks and kill switches

Every optional subsystem has a switch in `campaign/config` and a defined fallback, so a failing feature degrades play instead of stopping it. Invariant checks, the agency guard and the commit protocol have no switch.

## 7. Evidence ladder and maturity

Every category reports two things in `docs/systems/STATUS.md`:

- **Ladder:** Designed, Prototyped, Implemented, Tested, Integrated, Production-validated. Production-validated needs live model calls and human playtests and is not claimed for anything in this repository until telemetry and blind evaluations exist.
- **Maturity 0-5** (owner's scale): 0 missing, 1 basic, 2 developing, 3 strong, 4 advanced, 5 exceptional. Offline evidence can justify at most 3; 4 and 5 need long-run live play.

Non-negotiable minimums: Player Agency, Knowledge Separation, Reliability and Security must be at least 3 before any paid launch, whatever the other scores.
