# Persistent Isekai: Expanded Design

> **Status: history, not normative.** This is the original working document with its research trail. Superseded by `Design_v2.md`, then `Design_v3.md`. Read it for the reasoning behind early decisions only.

Oct 30, 2026 · @Jon

## 1. Purpose, goals, principles

Build a single-player, turn-based story engine where the campaign lives on disk as an append-only event log plus versioned records, and the model sees only a scored, budgeted slice of it per turn. Everything below expands the original plan into buildable specifications; where this document changes the original, it says so.

**Goals**

- A campaign of 1,000+ turns keeps continuity: promises, debts, deaths, inventory and NPC knowledge stay correct without the player policing them.
- Every state change is attributable to an event, replayable from the log, and reversible only by an explicit correction or branch.
- Per-turn context stays bounded regardless of campaign length.
- A fresh session on any machine resumes from the repository alone.

**Non-goals for v1**

- Multiplayer, real-time play, voice, images, a hosted service (the hosted multi-account design is the v2 track in section 19).
- Perfect spoiler protection (a repo owner can always read secrets).
- A rules-heavy tabletop system. Mechanics exist to keep numbers honest, not to simulate combat in detail.

**Design principles**

1. **Code owns truth, the model owns prose.** The model proposes; deterministic code decides what is canonical.
2. **Events are the source of truth for change.** Records are projections that can be rebuilt (section 3 tightens the original's "records must agree with events" into a replay guarantee).
3. **One authoritative home per fact.** Indexes and graphs are generated, never hand-edited.
4. **Retrieve by relevance, not by recency.** A promise from turn 40 outranks small talk from turn 998.
5. **Fail closed.** A turn that cannot validate is not saved and not presented as saved.
6. **The player decides for the player character.** No invented dialogue, choices or consent.
7. **Build the smallest loop first.** One city, five NPCs, three threads, played for real before anything scales.

## 2. System architecture

The runner is a single process that owns the repository and calls two model roles: a private **Resolver** that sees secrets and proposes structured outcomes, and a player-facing **Narrator** that sees only what the player character can perceive. Everything between them is deterministic code.

&#91;embedded content: turn flow · 12 components, private layer shaded\]

One turn runs left to right, then back, then forward again; the Narrator only ever receives the perception filter's output. A failed state or prose check sends the turn back to the Resolver or Narrator (at most twice) instead of forward. The committed state is what the next turn's Retriever reads.

| Component | Kind | Responsibility | Inputs | Outputs |
| --- | --- | --- | --- | --- |
| Runner | code | Orchestrates the turn transaction, owns the write lock and campaign pointer | Player input, repo | Committed turn |
| Store | git + files | Event log, records, scenes, indexes, checkpoints | Staged tree | Revisions |
| Indexer | code | Rebuilds graphs and indexes from records | Changed record IDs | `indexes/*` |
| Retriever | code | Scores and packs context under a token budget | Player state, intent, indexes | Context packet + manifest |
| Intent Parser | small model or rules | Turns free text into a structured intent | Player input, scene | Intent object |
| Resolver | model (private) | Proposes consequences, NPC reactions, state deltas | Full-visibility packet | Proposal JSON |
| Mechanics Engine | code | Applies rules, rolls, costs, travel, bounds | Proposal, rules | Resolved deltas + roll log |
| Scheduler | code | Fires due off-screen events in game-time order | Clock, `scheduled-events` | Injected events |
| Validator | code + optional model | Structural invariants; optional prose/spoiler review | Staged tree, narration | Pass / reject + reasons |
| Narrator | model (player-facing) | Writes the scene from validated outcome + perception filter | Perception packet | Scene text |
| Committer | code | Stages, validates, commits, advances pointer, pushes | Staged tree | Commit SHA, receipt |

**Why split Resolver and Narrator.** One model with secrets in context will eventually leak them in prose. The Narrator never receives facts the player character cannot observe, so leaks become structurally impossible in normal operation rather than a matter of instruction-following. Cost is a second model call per turn; section 16 covers mitigation. The split is in place from the prototype onward: two separately configured model roles, each with its own context and prompt.

**Process model.** One writer per campaign, enforced by a lock file plus the base-revision check at commit. The runner can run as a CLI first (`play.py`), then behind a thin local web UI. A coding agent can drive the CLI during development, but the runner, not agent instructions, enforces the rules.

## 3. Source of truth, IDs, time

The event log is canonical for every mechanical fact; records are materialized projections plus prose that events cannot encode. The original plan said records "must agree" with events. This version makes it testable: `rebuild_state.py` replays all events from the last checkpoint and must reproduce every record's front matter byte-for-byte.

**Three classes of data**

| Class | Examples | Changed by | Rebuildable from events? |
| --- | --- | --- | --- |
| Mechanical state | Location, HP, coin, item owner, NPC status, relationship stance, thread status, known claims | Events only, via typed `changes` | Yes, must be exact |
| Authored prose | Backstory, voice, appearance, location description | `author` or `develop` events carrying the new text or a patch | Yes, text stored in the event |
| Derived views | Graphs, indexes, presence lists, recap | Indexer | Yes, always regenerated |

If a front-matter field cannot be produced by replay, it is a bug: either the field is missing from an event schema or something wrote outside the transaction.

**ID scheme**

- Format `TYPE-NNNNNN`, zero-padded, never reused, allocated by the runner from counters in `campaign/manifest.json`. Types: `PC, NPC, FAC, REG, CITY, LOC, ITEM, ITYPE, ABL, THREAD, CLAIM, EVT, TURN, SCN, SCHED, PLANT, CORR`.
- `ITEM` is a unique instance (a named sword). `ITYPE` is a fungible stack type (arrows, copper). Inventories hold instances and `{ITYPE: qty}` stacks.
- Names live in `indexes/names.json` mapping normalized name and aliases to IDs, with collisions flagged. The Intent Parser resolves names through this, never by guessing.
- Every record carries `schema_version`, `revision`, `last_event_id`, `created_event_id`.

**Time model**

- Game time is an integer count of minutes since campaign epoch, stored on every event as `t_start` and `t_end`.
- `rules/calendar.json` defines day length, week, month and year names, seasons, holidays and moon phases. A formatter renders `t` as an in-world date; the model never computes dates itself.
- Every action has a duration. Talk defaults to 5–20 minutes, travel comes from the route graph, rest and crafting from rules. The Mechanics Engine sets `t_end`; the Resolver may only propose a duration class.
- Real time between sessions never advances game time; the world moves forward only through player interaction. There is no `realtime: true`.

## 4. Data model

Every record is either Markdown with YAML front matter (things with prose) or JSON (things that are pure data). JSON Schemas in `runtime/schemas/` validate both; front matter is validated after YAML parse.

**Revised repository layout** (additions to the original marked +)

```
AGENTS.md  README.md
campaign/ manifest.json  config.json(+)  recap.md  checkpoints/  ledger.json(+)
rules/ world-rules.md  narration-rules.md  mechanics.json  calendar.json(+)  economy.json(+)
player/ profile.md  state.json  journal.md  known.json(+)
world/ regions/REG-*/ overview.md  cities/CITY-*/ overview.md  locations/LOC-*.md
       routes.json(+)
entities/ npcs/  factions/  items/  itypes/(+)  abilities/  extras.jsonl(+)
knowledge/ claims/CLAIM-*.md(+)
threads/ THREAD-*.md
narrative/ plants.json(+)  pacing.json(+)
schedule/ SCHED-*.json(+)
events/ CH-*/EVT-*.json (open chapter)  CH-*.jsonl (closed)(+)
scenes/ CH-*/TURN-*.md (open chapter)  CH-*.md (closed)(+)
.cache/ memory.db (gitignored, rebuilt from canon)(+)
indexes/ (generated) entities  edges  names  presence  events-by-entity
         active-threads  scheduled  claims-by-holder  salience
runtime/ schemas/  prompts/(+)  *.py  tests/(+)  fixtures/(+)
```

The original put graphs at `world/.../graph.md`. Here all derived views live under `indexes/` so nothing generated sits beside authored files. A Markdown rendering of each graph can still be generated for humans.

**Core record types**

| Record | Format | Key mechanical fields | Prose sections |
| --- | --- | --- | --- |
| Player state | JSON | location, t, hp/stamina/mana, coin stacks, inventory, equipped, conditions, abilities, reputation by faction | — |
| Player profile | MD | origin-world facts, appearance, declared goals | Background, personality notes the player authored |
| NPC | MD | location, status, faction, role, routine\_id, goals\[\], relationships\[\], salience, tier | Identity, backstory, voice, behavior, private facts, memories |
| Faction | MD | members\[\], territory\[\], resources, agenda clocks\[\], stance toward factions | Ideology, structure, methods |
| Location | MD | parent, kind, exits\[\], occupants (derived), access rules, hours | Description, sensory notes, customs |
| Item / ItemType | MD / JSON | owner, location, condition, charges, value, tags | Description, history |
| Ability | MD | cost, cooldown, range, prerequisites, scaling, hard limits | What it can and cannot do |
| Thread | MD | status, stakes, participants, deadline\_t, visibility, clock | Summary, open questions, intentions |
| Claim | MD | statement, truth, holders\[\] with stance and source | Origin |
| Event | JSON | sequence, turn, t\_start, t\_end, kind, participants, changes\[\], causes\[\], visibility | summary |
| Scheduled event | JSON | due\_t, prerequisites, cancel\_if, effects, interruptible | — |
| Scene | MD | turn, t span, location, participants, context manifest hash | Narration as shown |

**NPC tiers** (new). `tier: major | named | extra`. Majors get full profiles, routines and agenda participation. Named NPCs get profiles but no routine simulation. Extras are one-line rows in `entities/extras.jsonl` (`id, label, location, one_detail, first_seen_turn`) and are promoted under the rules in section 11.

**Event kinds** (closed set, each with its own schema): `move, transfer, consume, damage, heal, learn, tell, relate, promise, fulfil, break_promise, create_entity, author, develop, status_change, thread_update, schedule, cancel_schedule, roll, time_pass, correction`. A turn usually emits 2–8 events. Adding a kind requires a schema, a projector function and a test.

**Event `changes` contract.** Each change is `{entity, path, op, before, after}` with `op` in `set | add | remove | inc`. The projector applies it only if the current value equals `before`; otherwise the turn is rejected as stale. This makes concurrent or replayed writes fail loudly.

**Rules version on every event.** Each event also records `rules_version` (the hash of `mechanics.json`, `economy.json` and the projector code) and `recorded_at`. Replay applies each event under the rules it was resolved with, so balancing a formula later never rewrites history; a deliberate rebalance of existing state is its own `correction` event.

**Relationships have several axes.** A relationship edge carries separate values for affection, trust, respect, fear and resentment (each −3 to +3), each changed only by events with reasons. Affection and mistrust can coexist, and a serious betrayal lowers trust by more than one apology can restore: recovery per event is capped below the size of the original drop.

**NPC psychology fields.** Major NPCs add: `values` (ranked), `contradictions` ("honest, except to shield her apprentice"), `regulation` (how emotion shows or is suppressed, and before whom), `social_roles` (how they behave alone, at work, with superiors, with friends), `fears`, and `active_plan`. These feed the NPC voice packet; they are authored at creation and changed only by `develop` events.

## 5. Knowledge, claims and rumor propagation

Knowledge is modeled as **claims** with separate truth and belief, so the engine can represent lies, rumors, secrets and dramatic irony without the model tracking them in its head.

**Claim record**

```yaml
id: CLAIM-000031
statement: "PC-000001 carries the royal seal of House Arden"
subject_ids: [PC-000001, ITEM-000021, FAC-000009]
truth: true            # true | false | partial | unknown_to_world
sensitivity: secret    # public | local | private | secret
holders:
  - id: NPC-000014
    stance: believes     # knows | believes | suspects | doubts | denies
    confidence: high
    source: {kind: witnessed, event: EVT-000061}
  - id: PC-000001
    stance: knows
    source: {kind: self}
```

**Rules**

1. An entity can only gain a claim through a `learn` or `tell` event naming its route: `witnessed`, `told_by`, `read`, `overheard`, `inferred_from` (list of claim IDs), `rumor` (with hop count).
2. `knows` requires `truth: true` and a direct route. Anything secondhand caps at `believes`.
3. The Narrator's perception packet includes only claims the PC holds plus what is observable in the current scene. NPC dialogue may assert claims the NPC holds at any stance, including false ones.
4. Player knowledge is `player/known.json`: claim IDs, plus lore entries the PC has read or been told. The journal is generated from it.

**Faction sharing policy.** Each faction declares `intel: {share_with_members: [kinds], delay_minutes, leak_chance}`. When a member learns a claim, the Scheduler queues propagation to the faction's leadership after the delay. Nothing is instant or omniscient.

**Rumor propagation (new).** Public and local claims spread through a deterministic model run on time advance:

- Each city has a `gossip_rate` (claims per day that move one hop) and route links to other cities.
- A rumor travels at most at the speed of the fastest route plus a dwell time, so news of a fight in the capital cannot reach a village three days away in an hour.
- Each hop applies `distortion`: with seeded probability, the copy attaches to a mutated sibling claim (`truth: partial` or `false`) linked by `derived_from`. The world can then hold several versions of one story.
- Secret claims never spread by gossip; they move only via explicit `tell` events or a faction leak roll.

**Inference.** The Resolver may propose that an NPC infers a claim. The Validator accepts it only if every claim in `inferred_from` is held by that NPC at proposal time. Inferred claims start at `suspects`.

**Storage.** Claims and holder beliefs are indexed in the `claim` and `belief` tables (section 6.2) with game-time validity intervals, so "what did Elara believe on day 40" is a query, not a reading exercise. A belief that changes stance closes its old row and opens a new one; nothing is overwritten.

## 6. Memory: storage, indexing and recall

Memory accuracy rests on three separations: canon versus derived caches, current state versus history, and world truth versus belief. Recall runs structured lookups first, full-text search second and embeddings last, and it stops at a score floor instead of filling the token budget. Supporting research is in the companion report *Game memory indexing and recall*.

**Why this shape**

- **Irrelevant context costs accuracy.** In Chroma's 2025 context-rot study of 18 models, a single distractor dropped accuracy below the needle-only baseline. On LongMemEval, focused \~300-token inputs beat the \~113k-token full history for every model, and full history cut GPT-4o from 87.0% (oracle evidence) to 60.6%.
- **Structured, timestamped memory beats chunk search.** Zep's bitemporal graph scored 71.2% against 60.2% for full context on LongMemEval using 1.6k instead of 115k tokens (vendor-reported). LongMemEval's own time-aware query expansion raised temporal-question recall from 0.550 to 0.722.
- **Updates and contradictions are the hard part.** MemoryAgentBench and LongMemEval both rank knowledge updates, conflict resolution and temporal reasoning as the weakest abilities. Versioned state tables answer these exactly; summaries do not.
- **Consolidation can destroy facts.** Agents that kept raw episodes outperformed forced consolidators in a 2026 study, and repeated re-summarisation drifts. Raw events stay; summaries are caches.

### 6.1 Storage layers

| Layer | Contents | Where | Authoritative | Rebuilt by |
| --- | --- | --- | --- | --- |
| L0 Canon | Events, scene transcripts, authored prose, seed | Git. Open chapter: one file per event. Closed chapter: one `events.jsonl` and one `scenes.md` | Yes | — |
| L1 State | Current projection: record front matter, player state | Git (records) and SQLite tables | Derived; must replay exactly | Replay from checkpoint |
| L2 Indexes | IDs, aliases, postings, edges, beliefs, open items, full text, optional vectors | `.cache/memory.db` (SQLite, gitignored) | No | `rebuild_indexes.py` |
| L3 Digests | Recaps, chapter summaries, NPC memory sections, entity cards | Git, Markdown with event-ID citations | No; keyed by event range and prompt version | Regenerate |

The SQLite index is never committed. A fresh clone rebuilds it from canon, which keeps binary churn out of git. Digests are committed so every session shows the model identical text, but each carries `covers: [seq range]`, `prompt_version` and a `stale` flag.

### 6.2 Time and belief model

Every fact and edge is **bitemporal**: `valid_from`/`valid_to` in game minutes (when it was true in the world) and `rec_from`/`rec_to` in event sequence (when the log recorded or superseded it). Current state is `valid_to IS NULL AND rec_to IS NULL`. "True at game time T" filters on valid time; "what did the campaign record before correction C" filters on record time, which is how retcon dependency scans work (section 13).

```sql
entity(id PRIMARY KEY, type, name, tier, status, location_id, salience, card, rev)
alias(alias_norm, entity_id, scope_id, valid_from, valid_to)
fact(entity_id, attr, value, valid_from, valid_to, rec_from, rec_to, event_id)
edge(src, type, dst, valid_from, valid_to, rec_from, rec_to, event_id, visibility, weight)  -- WITHOUT ROWID, plus reverse index
claim(id, statement, truth, sensitivity, derived_from)
belief(holder_id, claim_id, stance, confidence, source_kind, source_event, valid_from, valid_to)
event(seq PRIMARY KEY, id, t_start, t_end, kind, location_id, salience, summary, file, offset)
event_entity(entity_id, seq, role)  -- actor | target | witness | mentioned
thread_event(thread_id, seq)
open_item(id, kind, holder, counterparty, due_t, status, event_id)  -- promises, debts, deadlines, plants
fts USING fts5(names, aliases, title, body, content='', contentless_delete=1, tokenize="unicode61 tokenchars '-_'")
fts_names USING fts5(names, tokenize='trigram', detail='none')
```

- **Cardinality is declared per attribute.** Single-valued attributes (location, status, owner, condition) auto-close the previous interval when a new value arrives. Multi-valued ones (member\_of, knows, owes) close only through an explicit event. This is the rule Graphiti uses for edge invalidation, made deterministic.
- **Belief is separate from truth.** `claim.truth` is world truth; `belief` rows say who holds what, at which stance, since when, learned how. The Narrator's perception packet reads only rows where `holder_id` is the PC.
- **Aliases carry scope and validity.** "The Copper Smith" resolves to NPC-000014 only within her city and only from the time the title was earned. A rename is an event, not an edit.

### 6.3 Index catalog

| Index | Answers | Cost per lookup |
| --- | --- | --- |
| `entity` | What is X now (card + status) | O(1) |
| `alias` | Name to ID, with local-first disambiguation | O(log n) |
| `fact` / `edge` with intervals | Where is X, who owes whom, what was true at T | O(log n) + rows |
| `event_entity` postings | History of X, last meeting with the PC | O(log n) + rows |
| `event.t_start` | What happened between A and B | Range scan |
| `open_item` | Every binding obligation; always queried | Small table |
| `belief` | What does X know or believe, and since when | O(log n) + rows |
| `fts` (BM25) | Descriptions, scene text, keyword callbacks | Sub-millisecond at 10k turns |
| `fts_names` (trigram) | Misspelled or partial names | \~0.3 ms |
| Vectors (phase 2) | Vague paraphrased callbacks only | Brute force, < 100 ms at 500k vectors |

Full-text columns are weighted names 10, aliases 8, title 4, body 1, and `tokenchars '-_'` keeps IDs like NPC-000014 as single tokens. Every indexed document is prefixed with a deterministic context header: names and aliases, location, game date, thread title and participants. Anthropic's contextual retrieval cut top-20 retrieval failures from 5.7% to 2.9% by adding this kind of context, and to 1.9% with reranking; the game gets the header for free because the record already knows its context.

Embeddings are deferred until the `/correct` log shows misses that names and keywords cannot catch. If added: one 384-dimension int8 vector per scene and per event (384 bytes each, about 97% of float32 retrieval quality), searched by brute force in `sqlite-vec`.

### 6.4 Recall pipeline

Each turn runs these steps in order. Steps 1–4 are exact lookups; only steps 5–6 rank anything.

1. **Resolve references.** Names in the parsed intent go through `alias`, scoped current city, then region, then global; a tie with material impact asks the player. Time phrases become game-time ranges: dates through the calendar, "last winter" through the season table, "before the fire" through the anchor event's `t_start`.
2. **Pinned set.** Operating, narration and relevant ability rules; player state; the current location; full profiles of major and named participants; every `open_item` involving a participant or the PC that is due before `t_end + 24h`; due scheduled events; the last two scenes. The pinned set is never trimmed; if it overflows, the scene is split.
3. **Bounded graph expansion.** Seeds are participants, named entities, carried plot items and the three hottest threads. Follow whitelisted edge types at depth 1; go to depth 2 only through event or thread nodes. Cap fan-out at 8 per node by weight × recency, and for hubs (degree over 50) keep only edges whose far end is already a seed. Measured on a 1M-edge table, depth 2 runs in 0.14 ms median but depth 4 in 309 ms, and a depth-2 walk from a hub took 1.8 s, so the cap is a performance guard as well as a precision guard.
4. **History pull.** For each seed entity, read `event_entity` postings: all events tied to an open item or with salience 4–5, the last three interactions with the PC, and any events inside the time range from step 1.
5. **Text fill.** An FTS5 query from intent keywords and resolved names, filtered by location scope, time range and visibility. Vector search runs only if FTS returns fewer than k results above the floor and the input contains a vague reference. Results are merged by reciprocal rank fusion.
6. **Score, floor, stop.** Candidates from steps 3–5 get the score below; an optional cross-encoder (`bge-reranker-v2-m3`) reranks their 1–3 line cards, not full records, since it truncates at 512 tokens. Anything under the floor is dropped, and packing stops when candidates run out rather than padding the budget.
7. **Pack and order.** Binding facts go first and the current scene and player input last, the two positions models attend to best. Retrieved history sits between them in chronological order. Every item carries its ID and game date, and every claim its holder and stance ("NPC-000014 believes, since EVT-000061: …").
8. **Say what is not known.** A lookup that misses is stated as `not established`, `ungenerated` or `forbidden` (classification below), never silently omitted, so the Resolver does not invent around a gap.
9. **One follow-up lookup.** The Resolver may return `need: [query]` once per turn (superseded by the Ledger-Lens recall tool, section 24.3). The runner answers it with the same pipeline or a direct read of the event files, and SQL handles counting questions ("how many times have I paid her?"). A LongMemEval follow-up found file access plus an agent reached 72.5% against 48.5% for the best plain retrieval baseline, mainly on aggregation and false-premise questions.

**Score**

```latex
score = w_r R + w_s S + w_t T + w_u U + w_m M + w_e E
```

| Term | Meaning | Computed from |
| --- | --- | --- |
| R relevance | Graph distance to the scene | 1 / (1 + hops) |
| S salience | Narrative weight | `salience` column (section 12) |
| T thread heat | On an active, rising thread | `pacing.json` |
| U unresolved | Open item, question or plant | 1 or 0 |
| M mention | Named in this turn's input | 1 or 0 |
| E recency | Game time since last access | 0.995 per game hour, as in Generative Agents |

All terms are min-max normalised. Starting weights R 0.25, S 0.2, T 0.1, U 0.2, M 0.15, E 0.1, tuned against the golden set in section 15, never by feel.

**Renderings.** Items have three renderings: full, card (front matter plus 3–5 lines) and line (ID, name, one fact). The packer downgrades low-scored items to cards and then lines before dropping anything.

**Query plans**

| Question | Plan |
| --- | --- |
| What is true about X now | `entity` card + open `fact` rows |
| What was true at game time T | `fact`/`edge` where valid\_from ≤ T < valid\_to |
| What does X know | `belief` where holder = X and interval open |
| What happened between A and B | `event` range scan, joined to participants |
| When did we last meet | `event_entity` for both IDs, newest first |
| How many, how much, in total | SQL aggregate; the model never counts |
| A vague callback | FTS, then vectors, then ask the player |

**Manifest.** Each packet records `{id, revision, rendering, score, step}` for every item. A continuity bug then reads as a retrieval miss (fact absent), a model miss (present and ignored) or a canon error (fact wrong). Stored as JSON in scene front matter, an 80-item manifest measured 6.1 KB, more than twice the scene it belongs to, so it is not stored that way. During the open chapter it lives in a `manifest` table as 8-byte binary rows (640 B per turn). At chapter close only `retriever_version`, `base_rev` and the parsed intent are kept: retrieval is deterministic, so any manifest can be recomputed on demand. Full manifests are kept permanently only for turns flagged by `/correct`.

**Unknown vs new.** A lookup that misses is classified before the Resolver sees it: `established_unknown` (the record exists and the field is explicitly unknown, so it must stay consistent with what exists), `ungenerated` (no record; the Resolver may invent within constraints and the result is canonized), or `forbidden` (a named entity whose history is defined elsewhere; retrieve it, do not invent). The Resolver is told which case applies per entity.

### 6.5 Accuracy safeguards (review, 2026-10-30)

A review of the recall design found six gaps where the model could still be handed wrong or incomplete memory. Each safeguard below closes one.

| Gap | Failure it causes | Safeguard |
| --- | --- | --- |
| Narration adds details no event records | The Narrator says Elara has a scarred left hand; 300 turns later it says her right. ConStory-Bench found factual and character-detail errors the most common kind | Detail canonization (below) |
| Indirect references | "Ask the old man from the bridge" or "him" finds no alias, so the right NPC is never retrieved | Focus stack and descriptor index |
| Resolver brings in an entity that was not retrieved | A proposal involves an NPC whose state was never loaded, so it acts on stale assumptions | Two-pass retrieval |
| Old facts presented as current | The model mixes a past location or stance with the present one; knowledge updates are the weakest ability in LongMemEval and MemoryAgentBench | Tense labelling |
| Importance is judged too early | A throwaway detail at turn 40 becomes the key to a mystery at turn 900 but was indexed at salience 1 | Retroactive salience |
| Archived history is unsearchable by entity | "Have I met this woman before?" misses meetings in archived chapters | Full mention postings |

**Detail canonization.** The Narrator already returns `assertions[]` (section 7). It now also returns `new_details[]`: every concrete fact it introduced that no record holds (appearance, a named object, a room's layout, a spoken name, an offhand promise). The Validator checks each against existing descriptive facts; a conflict sends the scene back for regeneration. Accepted details are committed as `author` events into `fact` rows on the entity (`attr: appearance.hands`, `value: scarred left`), so they are retrieved on every later appearance. Details are capped at 8 per scene to keep the Narrator from inventing to fill the list. Only details about persistent things are canonized: named NPCs, locations, items and factions. Incidental description (weather, passers-by, the smell of the market) is not, so the record does not fill with trivia and later scenes keep room to vary it.

**Focus stack and descriptor index.** The runner keeps a ranked list of entities mentioned in the last three scenes, passed to the Intent Parser to resolve pronouns and short references ("her", "the guard"). Descriptive facts from canonization feed a small FTS table over appearance and role tags, so "the red-haired guard at the north gate" resolves to an ID through `descriptor` matches filtered by location before any vector search. Two candidates with material impact still trigger one clarifying question.

**Two-pass retrieval.** After the Resolver proposes, the runner extracts every entity ID and name in the proposal. Any that is not in the manifest is fetched (card, open facts, open items, beliefs) and the proposal is validated against that state; if it conflicts, the Resolver gets one revision call with the new cards. This replaces simply rejecting proposals that cite unretrieved IDs, which wasted a turn on an honest omission.

**Tense labelling.** Packed items are grouped under `NOW` (open fact, edge and belief rows) and `PAST` (history, each line prefixed with its game date). Digest sentences whose cited events have been superseded are dropped by the packer. When a digest and a state row disagree, the state row wins and the digest is marked stale.

**Retroactive salience.** When a new event lists an older one in `causes`, pays off a plant, or is linked to it by a correction, the older event's salience rises to at least one below the new event's. The rise is itself an indexed change, so the warm index (section 19.2) picks it up even for archived chapters.

**Full mention postings.** Every entity-to-event link is kept in the index for the whole campaign, including archived chapters. Delta-encoded and compressed, a link measured 0.94 bytes, so a 1,000-turn campaign's roughly 22,000 links take about 22 KB. "Have we met" and "every time she appeared" are then exact queries over all history without opening an archive.

**Correction feedback loop.** Every `/correct` whose root cause is a retrieval miss adds that turn, with the IDs it needed, to the golden set (section 15). Retrieval changes are only accepted if the golden set does not regress.

## 7. Turn pipeline

A turn is a transaction with a request ID, a base revision, and three model calls at most (intent, resolve, narrate). Nothing is visible to the player until the commit succeeds.

**Step contracts**

| Step | Owner | Input | Output | Failure handling |
| --- | --- | --- | --- | --- |
| 1. Intake | Runner | Raw text, `request_id`, `base_rev` | Ledger row `received` | Duplicate `request_id` → return stored scene |
| 2. Parse intent | Intent Parser | Text, scene, names index | `{verb, targets[], method, ability?, dialogue?, ooc?}` | Ambiguous with material impact → one clarifying question, no turn |
| 3. Fire due schedule | Scheduler | `t_now`, intent duration estimate | Injected events, possible interrupt | Interrupt shortens the action; player is shown the interruption |
| 4. Retrieve | Retriever | Intent, state | Packet + manifest | Budget overflow → split scene |
| 5. Resolve | Resolver | Full-visibility packet | Proposal JSON (below) | Schema-invalid → one repair retry, then abort |
| 6. Mechanics | Engine | Proposal, rules, seeded RNG | Resolved deltas, roll log | Illegal action → proposal rewritten as a failed attempt |
| 7. Validate state | Validator | Staged events | Pass / reasons | Fixable → back to 5 with reasons (max 2), else abort |
| 8. Perception filter | Code | Resolved outcome | Perception packet | — |
| 9. Narrate | Narrator | Perception packet | Scene text + `assertions[]` | Assertion mismatch → regenerate once |
| 10. Validate prose | Validator | Scene text, assertions | Pass / reasons | Leak or contradiction → regenerate |
| 11. Stage and commit | Committer | Full turn tree | Commit, pointer advance | Base moved → abort, nothing written |
| 12. Deliver and push | Runner | Commit | Scene to player, receipt | Push fail → warn, keep local |

**Resolver proposal schema** (abbreviated)

```json
{
  "intent_echo": "Ask Elara to repair the sword cheaply",
  "checks": [{"kind": "persuade", "actor": "PC-000001", "vs": "NPC-000014",
               "difficulty": "hard", "modifiers": [{"src": "CLAIM-000031", "value": -1}]}],
  "outcomes_by_band": {
    "success": {"events": [...], "beats": ["Elara agrees at 8 copper, asks about the seal"]},
    "partial": {"events": [...], "beats": ["Full price, but she owes you one less"]},
    "failure": {"events": [...], "beats": ["She refuses until you explain the seal"]}
  },
  "duration_class": "short",
  "npc_intents": [{"npc": "NPC-000014", "intent": "learn seal origin", "visible": false}],
  "new_entities": [],
  "stop_at": "Elara's question about the seal"
}
```

Rolls go through a tool (section 20.2): the Resolver first commits to checks, difficulty and modifier sources, then calls \`roll\`; the engine rolls and returns only the band, and the Resolver writes outcomes for that band alone. Difficulty is fixed before the result is known, so the model still cannot steer the dice, and it no longer writes two outcomes that get thrown away.

**Narrator assertions.** The Narrator returns its prose plus a short list of factual assertions it made (`{"npc": "NPC-000014", "said_claim": "CLAIM-000040"}`, `{"item": "ITEM-000021", "condition": "repaired"}`). The Validator checks each against the resolved outcome and the perception packet. Prose that asserts something unbacked is regenerated. This catches the most common drift: narration inventing a state change the events never recorded.

**Determinism.** RNG seed = hash(`campaign_id`, `request_id`, check index). Retries reproduce identical rolls. Rolls are logged as `roll` events.

**Truncated output.** If a call stops on `max_tokens` before the stop marker, the output is treated as a system failure, not a turn: the runner asks the model to continue from the cut point once, then falls back to repair (truncate to the last complete beat) if that fails. A truncated or failed generation never counts against the player's turns.

**Commit protocol**

1. Build the turn in a git worktree on a temp branch from `base_rev`.
2. Apply projector, rebuild affected indexes, run all validators on the worktree.
3. `git commit` on the temp branch.
4. Compare-and-swap `refs/campaign/head` from `base_rev` to the new SHA (`git update-ref` with old value). Failure means another writer won; discard.
5. Mark the ledger row `committed` with the SHA; then `delivered` after display.
6. `git push` the ref. Unpushed commits are listed at session start.

`campaign/ledger.json` holds `request_id → {status, sha, scene_path}` for the last N thousand turns, which is what makes retries idempotent.

## 8. Mechanics

Mechanics stay light: one resolution roll, explicit resources, and hard ability limits. Their job is to make costs real and stop the model from granting whatever the player wants.

**Resolution.** 2d6 + modifier against a difficulty ladder: trivial (no roll), easy 6, standard 8, hard 10, extreme 12. Bands: 2+ over = success, within 1 either side = partial (success with a cost), 2+ under = failure. Modifiers come only from listed sources (skill rank, ability, item tag, claim-based leverage, condition), each capped at ±2, total capped at ±4. The Resolver proposes difficulty and modifiers with sources; the engine rejects unlisted sources. Dice are hidden: the player sees only the outcome in the narration, never numbers, difficulties or modifiers. Rolls stay in the event log and the dev-mode debug view.

**Resources**

| Resource | Range | Recovers | Notes |
| --- | --- | --- | --- |
| HP | 0–max | Rest, healing | 0 = dying; death is permanent (see Permadeath) |
| Stamina | 0–10 | 1 per hour rest, full on sleep | Spent on exertion, sprinting, heavy labor |
| Mana / ability charges | per ability | per ability rule | Abilities declare their own pool |
| Coin | ITYPE stacks | — | Economy in `rules/economy.json` |
| Reputation | −3 to +3 per faction | Events only | Drives prices, access, NPC default stance |

**Permadeath.** Death is final. At 0 HP the PC is dying: a further failure in a lethal scene, or no aid within the dying window set in `mechanics.json`, kills them. The Resolver may only kill the PC in a scene already flagged lethal, and the narration must signal mortal danger before that scene begins. With hidden dice, the warning is the player's only fair signal. A death event ends the campaign on that branch: the runner writes an epilogue, closes the chapter and marks the branch read-only. `/undo` cannot cross a death event.

**Abilities.** Each ability record states `cost`, `cooldown`, `range`, `targets`, `scaling` by rank, and a `cannot` list written as hard constraints ("cannot raise the dead", "cannot affect warded iron"). Growth happens only through `develop` events tied to use, training time or a story milestone, with a per-chapter cap. This blocks the classic drift where a cheat skill quietly does more each session.

**Economy.** `economy.json` lists base prices by item type and service, regional multipliers, and a scarcity modifier that events can change (a siege raises bread prices). Shopkeepers quote from the table with reputation and haggle-roll adjustments. Coin transfers must balance across the event.

**Travel.** `world/routes.json` is a weighted graph: edges have distance, terrain, mode (foot, horse, cart, boat), base hours, danger rating and toll. Travel time = path cost by mode. Long journeys generate one encounter check per danger segment and run the Scheduler at each leg boundary so deadlines can interrupt.

**Isekai-specific rules (new)**

- **Outsider knowledge.** The PC's origin-world knowledge is real but not free. Applying it (soap, double-entry bookkeeping, germ theory) requires materials, time and a feasibility check against the world's tech level in `world-rules.md`. Success creates a `develop` event that can change the world: an item type, a price, a faction's interest.
- **Anachronism reactions.** Using outsider concepts in public can create claims about the PC (`"strange foreign scholar"`, `"heretic"`) that spread like any rumor.
- **The arrival secret.** Whether the PC is known to be from another world is a claim like any other, with holders and sensitivity. Revealing it is a player choice, never a narration convenience.
- **No status screen.** The world is described in words only: no levels, stat windows, skill notifications or numbers in the narration. The PC learns their condition through the body and the world (fatigue, wounds, a healer's verdict, a weapon that feels lighter after training). Numbers exist only in code.
- **Origin profile.** `player/profile.md` records what the PC knew and could do before arrival. The Validator rejects proposals that grant skills the profile and training history do not support.

## 9. World simulation

The world advances only when game time advances, in strict chronological order, through four mechanisms of increasing cost: routines, scheduled events, faction clocks and on-demand materialization.

**Routines (cheap, deterministic).** Major NPCs have a `routine_id` pointing to a weekly schedule of `{days, from, to, location}` blocks with exceptions for holidays. The presence index for any time `t` is computed, not stored. "Is Elara at the forge at midnight?" is answered by code. A scheduled event or story event overrides the routine until it ends.

**Scheduled events (cheap, deterministic).** `schedule/SCHED-*.json` entries fire when `due_t <= t`. Fields: `prerequisites` (claims, statuses), `cancel_if`, `effects` (an event template), `interruptible` (whether it can cut into a PC action), `visibility`. Firing produces normal events in the turn's commit. A cancelled entry records why.

**Faction clocks (medium, model-assisted).** Each faction has 1–3 agenda clocks, borrowed from tabletop practice: a named goal with 4–8 segments.

```yaml
clocks:
  - id: FAC-000009.c1
    goal: "Locate the stolen seal"
    segments: 6
    filled: 2
    tick_every_days: 3
    tick_roll: standard
    on_segment: ["SCHED template: search party reaches next city on route"]
    on_complete: "Faction learns CLAIM-000031"
    pressure_from: [THREAD-000008]
```

On each tick interval the engine rolls; success fills a segment and may emit its scheduled consequence. Player actions can add or remove segments through events. When a clock completes, its outcome is canonical. Clocks give distant factions momentum without simulating every member.

**On-demand materialization (expensive, model).** When the PC arrives somewhere not visited for a long time, the runner computes `elapsed = t_now − last_simulated_t` for that city. If elapsed exceeds a threshold, it calls the Resolver once with the city's state, fired clock outcomes affecting it, and rumor arrivals, and asks for a bounded list of local changes (prices, a shop closed, a named NPC moved, a new extra). Each change must cite a cause already in the log or be marked `local_drift` with low impact. Results commit as events dated within the elapsed window, ordered before the arrival.

**Guard against retroactive contradiction.** Materialized changes cannot alter any entity the PC has observed after the change's proposed timestamp. The Validator checks `events-by-entity` for PC observations in the window and rejects violations.

**Simulation tiers**

| Tier | Who | Mechanism |
| --- | --- | --- |
| Foreground | Scene participants | Full Resolver per turn |
| Watched | Majors with active threads, factions with clocks | Routines, schedule, clocks |
| Background | Named NPCs, extras, unvisited cities | Frozen until materialized |

## 10. Narrative direction

Story quality comes from three tracked structures, not from asking the model to "be interesting": thread heat, a foreshadowing ledger, and a scene-mix budget. All three are data the Resolver reads; none of them forces outcomes.

**Thread heat.** `narrative/pacing.json` holds per-thread `heat` 0–5 and `last_touched_turn`. Heat rises when a thread's clock ticks, a deadline nears or the PC acts on it; it decays slowly when ignored. The Resolver gets the top 3 threads by heat and may surface at most one unprompted hook per scene. Cold threads stay cold unless the PC picks them up, which avoids every tavern conversation bending toward the main plot.

**Foreshadowing ledger (new).** `narrative/plants.json` records details the narration deliberately introduced: `{id, turn, detail, intended_payoff?, status: planted | reinforced | paid | abandoned}`. Plants surface in retrieval under the U term. When a payoff happens, the event cites the plant. A chapter review lists plants older than N turns with no reinforcement so they can be paid, reinforced or formally abandoned. This turns Chekhov's gun into a checklist instead of a hope.

**Scene-mix budget.** Track the last 20 scenes by type: `action, social, exploration, downtime, travel, revelation`. If any type exceeds 50% or quiet types fall to zero, the Resolver is told so as a soft nudge ("recent scenes have been all conflict; a downtime beat is welcome if the player allows it"). The player's intent always wins.

**NPC agency.** Every major NPC has 1–3 goals with a current step. When present, the Resolver must consider whether the NPC pursues their step this scene. NPCs can refuse, lie (asserting a false claim they hold or invent), bargain, leave or act first. A lie is recorded as a `tell` event with a claim marked `truth: false` in the private layer.

**Narration rules worth encoding in `narration-rules.md`**

- Second person, present tense (or campaign config). Stop at the next real decision.
- No speech, thought or action for the PC beyond what the player wrote; brief physical continuity ("you set the sword down") is allowed only if implied.
- Consequences persist: an injury mentioned is an injury recorded.
- Repetition guard: the runner passes the last 10 distinctive phrases and descriptions used for the current location and participants; avoid reuse.
- Show NPC knowledge through behavior; never narrate a secret the PC has not learned.
- Length target by scene type, e.g. 120–250 words for social beats, up to 400 for arrivals.

**Player agency guard.** Prompt rules alone do not stop a model from speaking for the player or playing past the decision point; competitors rely on them and players complain about exactly this. Here the rules are enforced by output structure and code, so a violating scene never reaches the player.

| Failure | Example | Enforcement |
| --- | --- | --- |
| Speaking for the PC | `"Fine, I'll do it," you say.` | The Narrator's output has no PC-speech channel. Any quoted line attributed to the PC that is not verbatim from the player's input fails validation |
| Acting for the PC | `You draw your sword and step between them.` | PC actions in the scene must match the parsed intent. Involuntary physical consequences are allowed only when the resolved outcome lists them (`you are knocked back`) |
| Deciding the PC's mind | `You feel relieved and decide to trust her.` | No PC emotions, decisions or opinions by default. Sensations are allowed (`the cold bites`). A per-campaign setting, `inner_voice: off / light`, lets players opt into brief inner reactions |
| Playing past the decision | The NPC asks a question, and the scene continues with the PC's answer and the next exchange | The Resolver's `stop_at` beat is the last beat. The Narrator ends its output with a stop marker sent as an API stop sequence, so generation cannot continue past it; `max_tokens` is set from the scene-type length target |
| NPCs taking over | Three NPC actions and a monologue before the player can respond | At most one meaningful action per NPC per turn, plus reactions. Fights resolve one exchange per turn, never the whole fight |
| Skipping time | `Hours later, you arrive...` when only a short exchange was resolved | Narration may not describe events outside the resolved `t_start`–`t_end` window (checked through assertions, section 7) |

**How it is checked.** The Narrator returns its prose in tagged segments (`narration`, `npc_speech` with speaker ID, `pc_action` with the intent it echoes, `consequence`), and the runner renders them into plain prose. Code checks the tags: every `pc_action` must map to the parsed intent, every quoted line must belong to a tagged NPC or be the player's own words, and the last segment must be the `stop_at` beat. A regex screen over the rendered prose catches untagged slips (second person followed by speech, decision or emotion verbs such as `you say`, `you agree`, `you decide`, `you feel`), and the prose review (section 15) adds a model check on salience ≥ 3 scenes.

**Repair before regenerate.** When a violation is in the last few sentences and the scene still ends at a valid beat without them, the runner truncates instead of calling the model again; otherwise the Narrator regenerates once with the violation named. Truncation costs nothing and covers the most common case, a scene that simply ran on.

**Player controls.** `/pace slow | normal | fast` sets how much one turn may cover (a single exchange, a short scene, or a scene up to the next decision). `/renarrate` rewrites the last scene's prose from the same resolved outcome; state does not change, so it is not an undo and works under permadeath. It is limited to 5 a day on the free plan. `/ooc that was my character` flags a violation, which logs it and adds the turn to the eval set.

**Target.** Fewer than 1 in 200 shown scenes with a PC-agency violation, measured from player flags and a weekly sample review.

**Dialogue quality.** Conversation is the largest share of turns (section 20.5), so NPC speech has its own rules, carried in the cached style block and checked by code.

- **Natural speech.** Answer the actual question before adding context. One-word and incomplete replies are allowed. Do not end replies with a question, moral, warning or cliffhanger by default. Long speeches need a reason in the scene. Narration's descriptive voice never bleeds into an NPC's dialogue.
- **Dialogue acts and loop detection.** Each NPC reply is tagged with what it does: answer, question, deflect, refuse, joke, reassure, reveal, threaten, negotiate, decide, or small talk. The runner tracks acts and topics per scene. When the same act repeats three times on one topic with no new fact, the next turn's packet says so, and the NPC must change something: decide, refuse outright, leave, or reveal.
- **No echoing the player.** A reply that restates the player's line is rejected by a word-overlap check against the player's input (more than 40% shared content words, excluding names). The NPC reacts to what was said instead of repeating it.
- **Four kinds of repetition, per speaker.** Wording (repeated phrases), structure (every reply shaped reaction → recap → lesson → question), meaning (the same sentiment reworded), and gestures (a sigh or raised eyebrow every turn). Each is tracked per speaker and across narration. Wording and gestures are checked by code on every turn; structure and meaning are checked by sampled model review.
- **Don't over-correct.** Each voice card whitelists the character's real habits: catchphrases, verbal tics, recurring subjects. Whitelisted phrases are exempt from repetition checks, so characters keep their voice instead of being forced into novelty.
- **Repair the span, not the scene.** A flagged sentence is rewritten or dropped on its own. Retries are capped at one; after that, the shorter safe reply is used.

**Naming and reference.** Repeating a character's full name where a pronoun is clear is one of the plainest signs of machine-written prose, and it wastes tokens: "Elara Venn" is three or four tokens where "she" is one. People in conversation almost never say each other's full names. The runner manages references the way a careful writer does.

- **Reference sheet.** The scene block carries one line per entity: full name, short name, pronouns, and up to two epithets (`§NPC14 Elara Venn · Elara · she/her · the smith`). It costs about 15 tokens per entity, cached for the scene.
- **Focus tracking.** From the focus stack (section 6.5) the runner tells the Narrator, per turn, which entity each pronoun currently points at (`she=NPC14; he=NPC31; it=ITEM21`). A pronoun is "safe" when only one recent entity matches it.
- **The ladder.** First mention in a scene: full name or a descriptive phrase if the PC does not know the name. After that: pronoun when safe, short name when two same-pronoun characters share the scene, an epithet occasionally for variety. The full name returns only to resolve ambiguity, when someone new enters, or for deliberate emphasis.
- **Names in dialogue.** Characters address each other by name rarely: at most one direct address per five lines of an NPC's speech, and only when the voice card says that character habitually uses names (a formal steward does; a friend mostly does not). Titles and nicknames from the relationship ("lad", "Captain") count as address too.
- **Enforced by code.** After generation, the checker counts mentions per entity. A second full name in a scene is automatically shortened to the short name, a safe substitution needing no model. If the short name appears more than twice in a paragraph while the pronoun is safe, that span goes to repair. A name and a pronoun for the same character in one sentence ("Elara set down her hammer; Elara looked up") is always repaired.
- **Unnamed people stay unnamed.** Characters the PC has not learned the name of are referred to by description ("the woman at the bellows") until the PC learns it, which also keeps the perception filter honest.

**Stock-phrase controls.** Models reuse a recognisable set of phrases and shapes across every story. A maintained list of these, with frequency caps rather than bans, keeps them from piling up without making prose stilted.

| Kind | Examples | Cap |
| --- | --- | --- |
| Stock phrases | "a testament to", "the air thick with", "couldn't help but", "a mix of X and Y", "barely above a whisper", "sent a shiver down", "let out a breath she didn't know she was holding" | Once per 20 scenes per phrase |
| Over-signalled emotion | "eyes sparkling with mischief", "a hint of a smile", "her voice laced with" | Once per 10 scenes |
| Sentence shapes | Opening most paragraphs with a name or pronoun; strings of "X did Y, Z-ing"; lists of three for rhythm | No more than half of paragraphs open the same way; participial tails ≤ 2 per scene |
| Punctuation habits | Dashes as all-purpose connectors, rhetorical questions in narration | Dashes ≤ 2 per scene; no rhetorical questions in narration |
| Closing beats | Every scene ending on a meaningful look, a lingering silence or a question | Varies; flagged when 3 consecutive scenes end the same way |

The list starts from these and grows from the repetition detector's findings across all campaigns (section 15). Phrases on a character's voice-card whitelist are exempt.

**Style fingerprints instead of model checks.** Each voice card gets a small numeric profile: typical sentence length, contraction rate, question rate, formality (Latinate words versus plain words), how often they use names, swearing rate, and favourite openers. Code computes the same numbers from each reply, which costs nothing. A reply far outside the profile (the gruff smith suddenly speaking in long subordinate clauses) is flagged for span repair. This replaces most of the sampled model drift checks with arithmetic, and the same numbers power the speaker-recognition metric in section 15. Narration has its own fingerprint, so its voice cannot bleed into dialogue either.

**Exemplars teach more than rules.** Models copy the examples they are shown. The two or three exemplar scenes in the cached style block are written to the target standard: pronouns used whenever clear, names rare, short plain sentences mixed with longer ones, no stock phrases. A rule list alone does not override a bad example. Sampling penalties for repetition are not available on every API, so code checks, not sampling settings, do the enforcing.

**Effect on tokens.** Shorter references, no stock-phrase filler and no recap sentences cut narration and dialogue output an estimated 10–20% with no loss of content. Output tokens cost five times input on these models, so this is one of the larger per-turn savings left. The estimate should be measured on the first playtest scenes before and after the checker.

**Anti-patterns the Validator or review pass flags**

| Pattern | Detection |
| --- | --- |
| Every idea succeeds | Success rate over last 30 checks above 80% |
| Constant escalation | 5+ consecutive scenes tagged action |
| NPC sycophancy | Relationship stance only rising for 10+ events with one NPC |
| Mystery boxes never opened | Plants older than 100 turns, unreinforced |
| Deus ex machina | New entity introduced at a crisis resolving it in the same turn |
| Narrated player choice | Narration contains PC dialogue not present in input (string check plus model review) |

## 11. Generation and canonization

Anything the model invents becomes canon the moment it is shown to the player, so invention passes through the same transaction as any other change: proposed in `new_entities`, validated, committed with a `create_entity` event.

**World bible constraints.** `world-rules.md` defines tech level, magic laws, religions, languages, naming conventions per culture, currency, and a list of explicit "does not exist" items (gunpowder, resurrection, teleportation). Generated entities are checked against the culture's naming pattern and the forbidden list.

**Name registry.** New names are checked against `indexes/names.json`. Exact collisions are rejected unless the proposal marks it intentional (a common name, a namesake). Near collisions within the same city (edit distance ≤ 2) are flagged for a rename. A per-culture name pool, pre-generated at world creation, gives the Resolver names to draw from instead of producing the same five fantasy names.

**Granularity on creation.** New content is generated at the coarsest useful level: a city gets a card (name, size, ruler, two notable features, one tension) until visited. Districts and locations materialize on entry. This keeps the world large without paying for detail nobody sees.

**Promotion of extras**

| Trigger | Promotion |
| --- | --- |
| Named by the PC or narration twice | extra → named (profile generated from the extras row and scenes it appeared in) |
| Gains a relationship, debt, promise or claim | extra → named |
| Joins a thread as participant | named → major |
| Player asks to follow or recruit them | named → major |

Promotion generates a profile consistent with every scene the extra appeared in; the scenes are retrieved as evidence and listed in the creation event.

**Seeding from the player's brief.** The player describes the game they want in a few sentences: tone, genre blend, kind of protagonist, themes to include or avoid. `seed.py` asks follow-up questions only for gaps that change the world (magic level, how dark, the PC's origin-world background), then generates in order: world rules and forbidden list, calendar, one region, a starting city with 6–10 locations, 8–12 NPCs (3 major), 2 factions with clocks, 3 threads (personal, local, regional), routes and per-culture name pools. The player sees a spoiler-free summary (tone, starting situation, PC background) and can regenerate before turn one; the private layer stays hidden. The brief is saved as `campaign/brief.md` and kept in the Resolver's static prefix so later generation stays on-theme. The seed is a normal commit with `create_entity` events so replay works from turn zero.

## 12. Memory lifecycle

Nothing is ever deleted from the log; what changes over time is how much of it is rendered into profiles and summaries. Salience decides that.

**Salience.** Every event gets `salience` 0–5 at commit. Code assigns a floor by kind (deaths, promises, betrayals, first meetings, ability changes start at 4; purchases and small talk at 0–1); the Resolver may raise it by one with a reason. Entity salience is the decayed sum of its events' salience, recomputed into `indexes/salience.json`.

**NPC memory rendering.** An NPC profile's `Important memories` section is regenerated, not appended. It lists, in order: unresolved commitments (always), formative events (salience 5, always), the top-K remaining events involving the PC by salience × recency, then a one-line rollup ("has bought from you 14 times; you always paid"). K defaults to 8. The section is rebuilt from the event log each time, never edited from its previous version. The full history stays one query away in `events-by-entity`.

**NPC forgetting (optional).** Minor NPCs can lose low-salience claims after a configured time unless reinforced. This is a realism dial; leave it off until play shows NPCs recalling trivia unnaturally.

**Summaries are indexes, not substitutes.** Every summary sentence ends with the event IDs it compresses, e.g. "Allied with the smiths' guild after the fire \[EVT-000210, EVT-000214\]." A retriever can expand any sentence to its evidence. A summary sentence without IDs fails validation.

**Consolidation rules**

- **Build from evidence, never from the last summary.** Every recap and chapter summary is generated from events and the structured projection for its range. Summarising a summary compounds drift, and research on iterative summarisation names this "semantic drift".
- **Raw events are never discarded.** Consolidation adds a digest and keeps every event and scene it covers; the 2026 consolidation study found agents that kept raw episodes roughly doubled the accuracy of forced consolidators.
- **Citations are checked.** After generation, every cited event ID must exist, fall inside `covers`, and involve the entity the sentence is about. A sentence failing the check is regenerated or dropped.
- **Digests go stale explicitly.** A correction or retcon touching an event marks every digest whose `covers` includes it as `stale`; stale digests are regenerated before their next use.
- **Impressions, not reflections.** When an NPC's summed salience since the last update passes a threshold (Generative Agents used 150 on a 1–10 scale), the runner regenerates a short `Impressions` list for that NPC ("thinks the PC is hiding something"), each line citing events. Impressions are belief, stored as claims with the NPC as holder.

**Layers**

| Layer | Scope | Regenerated | Size target |
| --- | --- | --- | --- |
| Scene transcript | 1 turn | Never | As written |
| Session recap | Last \~20 turns | Each turn, rolling | 300 words |
| Chapter summary | One chapter | At chapter close | 600 words |
| Campaign recap | Whole campaign | At chapter close | 800 words |
| Entity memory section | Per NPC | When the NPC's events change | 8 items + rollup |

**Chapters and checkpoints.** A chapter closes on a player command, a major thread resolution, or every 150 turns. Closing writes the chapter summary, refreshes the campaign recap, runs the plant review (section 10), and writes a checkpoint: a snapshot of all projected state at that sequence number plus a hash. Replay tests start from the latest checkpoint; a full replay from zero runs nightly or on demand.

**Chapter compaction.** While a chapter is open, each event and scene is its own file, so commits stay small and diffs readable. Closing the chapter concatenates them into one `events/CH-NNN.jsonl` and one `scenes/CH-NNN.md`, and `event.file`/`event.offset` in the index point at the new location. Event and scene IDs never change. In testing at 10k turns this cut tracked files from 84,791 to 200, the on-disk working tree from 371 MB to 46 MB and `git status` from 0.36 s to 0.012 s (synthetic data; section 16).

## 13. Corrections, retcons, branches

There are three distinct operations, and mixing them is how campaigns rot: a **correction** fixes a record that disagrees with what happened, a **retcon** changes what happened going forward, and a **branch** tries a different past.

| Operation | When | Mechanism | History |
| --- | --- | --- | --- |
| Correction | Projection bug, narration said X but events recorded Y | `correction` event citing the bad record and the true value; projector reapplies | Original stays; correction is additive |
| Retcon | Player wants a past fact changed ("Elara should have a brother") | `author` event at current sequence with `retcon: true`; dependency scan lists affected scenes | Old scenes remain as shown; recap notes the retcon |
| Branch | Undo a choice, try again | New git branch from the chosen commit; `campaign/branches.json` names it | Two timelines, never merged |

**Dependency scan.** For a correction or retcon touching entity E at sequence S, the runner lists every later event that read or changed E (from `events-by-entity` plus context manifests that included E). Each is classified: unaffected, needs a follow-up correction, or contradicted. Contradictions are shown to the player for a decision, never auto-resolved.

**Undo is branching.** A `/undo` command creates a branch from the previous turn's commit and switches to it. The abandoned timeline stays addressable. Undo cannot cross a death event (section 8). No knowledge, items or relationships cross branches; the Validator checks that no event on the new branch references an ID created only on the old one.

**Integrity check at session start.** `doctor.py` verifies the head commit's replay hash against the latest checkpoint plus subsequent events, the ledger has no `committed`-but-undelivered rows (deliver them), indexes match their source revisions, and unpushed commits are reported.

## 14. Player interface

Plain text in, scene out, plus slash commands that never consume game time. Meta-commands are handled by code wherever possible, so they cost no model call.

| Command | Effect | Model call |
| --- | --- | --- |
| `/status` | Out-of-character summary in words ("lightly wounded, tired, about a day's wages"); no numbers | No |
| `/inv` | Inventory with item conditions | No |
| `/journal [query]` | PC knowledge: claims known, people met, open promises | No |
| `/threads` | Threads visible to the PC with status and known deadlines | No |
| `/map` | Known locations and routes, Markdown or Mermaid | No |
| `/recap` | Session and chapter recap | No |
| `/who <name>` | What the PC knows about a person (never private facts) | No |
| `/wait <duration>` | Pass time; scheduler fires | Only if something fires |
| `/ooc <text>` | Out-of-character question to the game master; answered from PC-visible knowledge only | Yes, read-only |
| `/correct <text>` | Flags a continuity error; opens the correction flow | Yes |
| `/undo` | Branch from previous turn; blocked across a death | No |
| `/branch [name]` / `/timeline` | Manage timelines | No |
| `/chapter` | Close chapter, write summaries and checkpoint | Yes |
| `/debug` (dev mode) | Show context manifest, rolls, rejected proposals | No |

Also: `/pace slow | normal | fast` (how much one turn covers), `/renarrate` (new prose for the same outcome, no state change), and `/ooc that was my character` (flags an agency violation). See section 10, Player agency guard.

**Input conventions.** Quoted text is PC speech, delivered verbatim. Unquoted text is action or intent. `>` prefix marks an action the player wants attempted carefully (raises time cost, grants a modifier). The Intent Parser never fills in speech the player did not write; if the action requires speech ("I persuade her"), the Narrator summarizes it as indirect speech without inventing lines.

**Front ends, in order.** CLI first. Then a local web page served by the runner: scene pane, status sidebar, journal tab, and a dev panel showing the manifest. A chat-agent front end (a coding agent driving the CLI) works for development but is the weakest enforcement layer, so validation stays in the runner.

## 15. Validation and testing

Testing has three layers: deterministic invariants on every turn, scripted continuity scenarios run in CI without a live model, and a small model-graded eval suite run before changing prompts or models.

**Invariants (every turn, blocking)**

- Schema validity for every changed file; all referenced IDs exist; no ID reused.
- Replay of this turn's events over the base state reproduces the staged records exactly.
- Every `changes[].before` matched the base value.
- Item conservation: each instance has exactly one owner or location; stack transfers sum to zero except `create`/`consume` events with a cause.
- Bounds: HP, stamina, reputation, ability ranks within range.
- Movement follows `routes.json` or a listed ability; `t_end − t_start` ≥ route time.
- Dead or departed NPCs do not act or speak (unless the event is a `status_change` back, which needs a cause).
- Every new claim holder has a valid route; inferences reference held claims.
- Due scheduled events fired or carry a deferral reason.
- Summary sentences carry event IDs.
- Narrator assertions match resolved outcome; narration names no entity absent from the perception packet.
- Player agency (section 10): no PC speech except the player's verbatim words, PC actions match the parsed intent, the scene ends at `stop_at`, and nothing happens outside the resolved time window.

**Continuity scenarios (CI, model stubbed).** Fixtures are small campaigns plus a scripted list of intents and canned Resolver proposals. The test asserts on state and on the context manifest ("turn 40's packet must include THREAD-000003's promise"). The original's ten cases become fixtures:

1. Promise made at turn 5, revisited at turn 200 after 190 unrelated turns: promise in mandatory set.
2. Two NPCs named Mara in different cities: name resolution picks the local one, asks if ambiguous.
3. NPC moves cities: presence index updates; old city no longer lists her; her file path unchanged.
4. False rumor: NPC acts on it; PC's `known.json` does not mark it true.
5. Crash between commit and delivery: retry returns stored scene, no double reward.
6. Duplicate `request_id`: same response, ledger unchanged.
7. Stale concurrent turn: second writer's CAS fails, nothing written.
8. Three-day journey crossing a day-two deadline: journey interrupted at the deadline time.
9. Scene proposal referencing a dead NPC speaking: rejected.
10. Correction to turn 30's item transfer: dependency scan lists turns 31–45 that used the item.

Added: ability creep over 50 uses stays within caps; materialization cannot contradict a PC observation; branch isolation; rumor travel slower than routes allow is rejected; secret claim never appears in a perception packet.

**Retrieval evaluation (before any retrieval change).** No published benchmark covers game-master memory, so the game builds its own from play.

- **Golden set.** 50–100 real turns from the playtest log, each labelled with the record and event IDs the turn needed. Cover the five ability types LongMemEval tests: single-fact recall, multi-session reasoning, knowledge updates, temporal reasoning and abstention (questions whose answer is "not established").
- **Metrics.** Recall of required IDs within budget (target 100% for pinned items, 95% overall), precision (share of packed tokens that were needed), stale-fact rate (superseded facts or closed beliefs that got packed), abstention accuracy, tokens per turn, and detail-contradiction rate (canonized details later contradicted by narration, target zero).
- **Ceiling and ablation.** Run the same set once with the full history in context as a ceiling, then with each pipeline step disabled to show what it contributes. A step that adds nothing measurable is removed.
- **Needle tests.** Plant facts with near-duplicate distractors (two smiths, two seals, a renamed tavern) and confirm the right one is retrieved at turn 500 and turn 5,000 of a synthetic campaign.
- **Injected contradictions.** Corrupt one fact in a copy of the campaign and check the invariants or the prose review catch the resulting scene. A story-consistency benchmark (ConStory-Bench, 2026) found contradictions usually sit far from the fact they contradict, so these tests deliberately place the fact hundreds of turns back.

**Model evals (before prompt or model changes).** 30–50 frozen context packets with rubric-graded criteria: does the Resolver keep NPC motives, respect ability `cannot` lists, avoid granting unlisted modifiers, and stop at a decision; does the Narrator leak secrets, invent PC dialogue or contradict the outcome. A separate grading call scores each; track pass rates per criterion across versions.

Model-based review is a net, not a guarantee. ConStory-Bench's automated checker found errors with 0.884 precision but only 0.550 recall, so deterministic invariants stay the primary defence and the review pass is reserved for scenes with salience 3 or higher.

**Test horizons.**

| Horizon | What it checks | When |
| --- | --- | --- |
| 10 turns | Intent parsing, agency, speech rules, mechanics | Every prompt or code change touching a turn |
| 100 turns | Continuity, personality, relationship and thread transitions | Regression batch on each merge |
| 1,000 turns | Distant recall, unresolved promises, scene variety, loop rate | Nightly and release candidates |
| 10,000 turns | Memory growth, cost per turn, storage, compaction | Major architecture changes |

Long horizons use bot players driving a synthetic campaign, so they cost model calls; run them on the Batch API.

**Character and dialogue metrics** (starting targets, to be reset after the first baseline run):

| Metric | Definition | Target |
| --- | --- | --- |
| Speaker recognition | Blind reviewers name the speaker from one line of dialogue | ≥ 85% |
| Input relevance | Reply addresses what the player actually said or did | ≥ 95% |
| Unjustified repetition | Turns with repeated wording, structure or meaning not on a whitelist | ≤ 3% |
| Loop rate | Scenes where the loop detector fires twice | ≤ 2% |
| Emotional credibility | Reviewers rate behaviour plausible in context | ≥ 85% |
| Knowledge leakage | Character uses information it could not have | 0 critical |

**Adversarial scenarios** (added to the fixtures): a formal NPC joins a scene and the others must not adopt their register; a grieving NPC is reserved, practical, angry or wry rather than delivering exposition; a romantic interest declines without the story punishing either side; the player asks an NPC the same question three times and gets a natural reaction, not three paraphrases; two witnesses disagree and both beliefs survive without canon changing; an NPC believes a new rumor that contradicts what they saw, with canon unchanged.

**Playtest log.** During development, each `/correct` is logged with its root cause category: retrieval miss, model ignored present fact, schema gap, rule gap, prose drift. That histogram decides what to build next.

## 16. Operations

The Resolver is the expensive call; everything else can be small or cached. Section 20 supersedes the model-role and caching details below with a measured cost model. Design the packet order for prompt caching from day one.

**Model roles**

| Role | Model class | Typical input | Typical output |
| --- | --- | --- | --- |
| Intent Parser | Small/fast, or rules for common verbs | 1–2k tokens | 100–200 |
| Resolver | Strongest available | 12–30k tokens | 800–1,500 (JSON, all bands) |
| Narrator | Mid-tier, strong prose | 4–8k tokens | 200–500 |
| Prose review | Small/fast, only for high-salience scenes | 3–5k | 100 |
| Materialization, chapter summaries | Strong, infrequent | 20–40k | 1–2k |

Token figures are planning estimates; measure them from the manifest once the loop runs.

**Storage sizing.** These are estimates from a synthetic test corpus (templated events about 0.38 KB, scenes about 2.4 KB, roughly 7.5 events per turn), not real play. Real events of 1 KB would roughly double the canon figures.

| Component | 10k turns | 50k turns (scaled estimate) |
| --- | --- | --- |
| Raw canon, events and scenes (\~5.3 KB per turn) | 53 MB | 263 MB |
| Git pack, per-chapter files, `git gc --aggressive` | 14 MB | \~75–225 MB |
| Working tree, per-chapter files | 46 MB | \~230 MB |
| Working tree, file per event (rejected) | 371 MB | \~1.9 GB |
| FTS5 index, `contentless_delete=1` | 17 MB | \~85 MB |
| Edge table with reverse index | \~8–14 MB | \~40–70 MB |
| Vectors, 384-d int8, scene + event (phase 2) | 33 MB | 163 MB |
| Vectors, 1024-d float32 (not recommended) | 348 MB | 1.74 GB |

Everything fits comfortably under GitHub's 10 GB repository limit and recommended 1 MB per file. The design choices this sizing drives: compact closed chapters, keep the full-text index contentless (text stays in canon, so no `snippet()`), keep trigram indexing to the names column, and if vectors are added use small int8 vectors with brute-force search, which stays under 100 ms up to about 500k vectors. MessagePack and per-file compression are not worth adding: git's pack compression already captures most of the gain.

**Caching.** The static prefix (rules, narration rules, world rules, calendar) and the chapter-level summary sit first and change rarely, so they cache across turns. The scene block onward changes every turn. Keep anything volatile out of the prefix, including timestamps.

**Latency.** Target under 20 seconds per turn end to end. The Narrator can stream to a hidden buffer while validation runs, but text is shown only after commit. For a perceived-speed boost, show the roll result and a "resolving" line immediately.

**Cost controls.** Skip the Intent Parser for slash commands and simple verbs; skip prose review for salience ≤ 2 scenes; batch rumor and clock ticks in code; run materialization at most once per city per visit.

**Repo hygiene.** One commit per turn, message `turn TURN-000051: <one-line summary>` with no tool or model attribution. Tag checkpoints `ch-001-close`. Private remote only. Keep API keys in environment variables, never in the repo; a pre-commit hook scans for key patterns.

**Portability.** All model calls go through one adapter with `resolve()`, `narrate()`, `parse()` and `summarize()` so a model swap touches one file and re-runs the eval suite.

**Language.** Python for the prototype CLI, with a TypeScript port kept possible: schemas as JSON Schema, data as JSON, YAML and Markdown, prompts as plain files in `runtime/prompts/`, no Python-specific serialization, and continuity fixtures that drive the CLI rather than Python internals so the same suite can run against a TypeScript runner.

## 17. Milestones

Seven milestones, each ending in a gate that must pass before the next starts. M3 is the first point where the game is playable; everything after it is driven by what playtesting breaks.

1. **M0 Schemas and seed.** Schemas for all record and event kinds, ID allocator, calendar, `seed.py` producing one region, one city, 8 locations, 10 NPCs, 2 factions, 3 threads.
   - Gate: seed commit validates; replay from zero reproduces every record.
2. **M1 Projector and indexes.** Event projector with `before` checks, SQLite memory index rebuild (section 6.2–6.3), `doctor.py`, checkpoint writer.
   - Gate: hand-written 30-event script replays exactly; corrupting one record is detected.
3. **M2 Transaction core.** Ledger, worktree staging, CAS commit, idempotent retry, mechanics engine with seeded rolls. Model stubbed.
   - Gate: continuity fixtures 5, 6, 7 pass; kill-test at each step leaves no partial state.
4. **M3 Playable loop.** Recall pipeline steps 1–4 and 6–9 with manifest (no vectors), separate Resolver and Narrator roles with perception filter stubbed to pass-through, CLI, `/status /inv /journal /debug`.
   - Gate: 50 real turns played; every `/correct` logged with a root cause; at least one session where the player wanted to keep going.
5. **M4 Knowledge and perception.** Claims, routes of learning, perception filter, Narrator assertions, detail canonization, focus stack, two-pass retrieval, tense labelling, secret-leak check.
   - Gate: fixtures 4 and the secret-claim case pass; zero leaks across the 50-turn replay.
6. **M5 Living world.** Routines, scheduler, faction clocks, rumor spread, materialization with contradiction guard, travel.
   - Gate: fixture 8 passes; a 3-day journey shows at least one off-screen consequence on arrival that cites a cause.
7. **M6 Long-run memory.** Salience, regenerated NPC memories, chapter close, plants ledger, pacing nudges, branches and corrections.
   - Gate: fixtures 1, 2, 3, 9, 10 pass; a 300-turn synthetic campaign keeps per-turn context under budget; the retrieval golden set meets its section 15 targets.

After M6: local web UI, eval suite automation, optional semantic search only if the `/correct` log shows retrieval misses that IDs and names cannot catch.

## 18. Risks and open decisions

The largest risk is building infrastructure for 1,000 turns before learning whether 50 turns are fun. Milestone 3 exists to force that test early.

| Risk | Likelihood | Impact | Mitigation |
| --- | --- | --- | --- |
| Resolver JSON is brittle or verbose | High | Turn failures, cost | Strict schema with repair retry; keep event kinds few; measure output size |
| Over-validation makes play feel rigid | Medium | Fun | Soft checks (pacing, mix) never block; only invariants block |
| Retrieval misses a fact that matters | High early | Continuity breaks | Manifest + `/correct` root-cause log; fixtures for every miss found |
| Two-call latency feels slow | Medium | Fun | Caching, streaming to buffer, show roll first |
| Schema churn breaks replay | High early | Lost campaigns | `schema_version` on every record and event; migration scripts tested by replay |
| Prose quality degrades over long play | Medium | Fun | Repetition guard, eval suite, model swap via adapter |
| Player reads secrets in repo | Certain | Spoilers | Accept for personal use; optional encrypted `private/` dir later |

**Decisions**

| Question | Decision | Sections affected |
| --- | --- | --- |
| Resolver and Narrator | Split from the start | 2, 17 |
| Dice visibility | Hidden; outcome shown only in narration | 8, 14 |
| PC death | Permadeath, with mandatory danger warning before lethal scenes | 8, 13, 14 |
| Status screen | None; words only | 8, 14 |
| Language | Python CLI now, TypeScript port kept possible | 16 |
| Real-time world advance | Off; world moves only on player interaction | 3, 9 |
| World authoring | Seeded from a short player brief | 11 |

**Still open**

- [ ] Should `/undo` exist outside development at all, given permadeath?
- [ ] Dying window length and whether NPC allies can stabilize the PC.
- [ ] Legal read on Anthropic Commercial Terms before training any narrator on the provider's model output (section 21.2).
- [ ] Blind A/B narration eval, Haiku vs Sonnet, before fixing launch prices (section 21.2).

## 19. Hosted multi-account storage (v2)

The database only ever holds what active players need this session; everything else lives in object storage as one compressed blob per closed chapter. Database size then grows with the number of concurrently active campaigns, not with total accounts or total history. At 100k accounts the estimate is about 40 GB in Postgres and 400 GB in object storage, roughly $7 a month in storage; model calls, not storage, dominate cost. Supporting research is in the report *Multi account storage reduction*.

### 19.1 Backend

**Choice: one shared Postgres for hot data, Cloudflare R2 for cold data.**

| Option | Hot storage $/GB-month | Fit | Why not chosen / chosen |
| --- | --- | --- | --- |
| Shared Postgres (Supabase or Neon), campaign\_id in every key | 0.125 (Supabase) – 0.35 (Neon) | Chosen | Rated for millions of tenants; one migration path; mature backups; maps directly to the section 6.2 tables |
| Schema or database per account in one Postgres | same | Rejected | Catalog bloat: backend cache grew from \~4 MB to 221 MB at 20k tables; upgrades take 20+ minutes at that scale |
| SQLite per campaign (Turso, D1, Durable Objects) | 0.20 – 0.75 | Strong alternative | Hibernation is trivial (the file is the unit) and it matches the single-player design, but fleet migrations are on you and D1 caps at 50,000 databases |
| Cold: Cloudflare R2 | 0.015 Standard, 0.01 IA | Chosen | No egress fees; no small-object minimum found |
| Cold: Backblaze B2 | \~0.007 | Fallback | Cheapest per GB; egress fees apply |
| Cold: S3 IA / Glacier Instant | 0.0125 / 0.004 | Rejected for per-event objects | Bills every object as at least 128 KB with 30–90 day minimums; a 1k-turn campaign stored as \~9,500 small objects would bill \~1.2 GB instead of \~5 MB |

The runner's storage layer stays behind one interface (`load_hot`, `append_turn`, `seal_chapter`, `hibernate`, `rehydrate`) so the single-player git/SQLite backend and the hosted Postgres/R2 backend share the same game code.

### 19.2 What lives where

| Tier | Contents | Store | Size target per campaign |
| --- | --- | --- | --- |
| Hot | Current state, entity cards, open facts/edges/beliefs, open items, schedule, clocks, open chapter's turns, digests, chapter manifest | Postgres | ≤ 2 MB |
| Warm index | For each closed chapter: digest, event index rows for salience ≥ 3 events, all entity mention postings (section 6.5), keyword list, blob key, checksum | Postgres | \~20–50 KB per chapter |
| Cold | Closed chapters: all events and scenes as one zstd blob | R2 | \~1.3 KB per turn (measured, section 19.3) |
| Hibernated | Whole campaign: snapshot + all chapters | R2 | Campaign total; \~1 KB row left in Postgres |

The warm index is what keeps recall accurate without restoring archives. Section 6's pipeline queries it like any other table; only when a turn needs the full text of an archived event (a verbatim quote, a disputed detail) does the runner fetch that chapter blob, a single 100–400 KB read cached for the session. Pinned items (open items, current state, beliefs) are always hot, so binding facts never wait on cold storage.

### 19.3 Reducing what each campaign stores

- **One row per turn, not per event.** Postgres only compresses values over about 2 KB, so 400-byte events stored one per row are never compressed. In testing, 200k events took 84 MB as one row each (104 MB as jsonb), and 32 MB batched 50 to a row. The open chapter stores each turn's events as one array in a single row; scalar fields the indexes need (seq, t\_start, kind, salience, entity IDs) live in typed columns beside it.
- **App-level zstd with shared dictionaries.** Measured on public-domain novels split into 2.7 KB scenes (dictionaries trained on different authors than the test set): a scene alone compresses 2.0x; with a 110 KB dictionary 2.5x at zstd-3 and 2.8x at zstd-19. Hot scenes use the dictionary at zstd-3 (about 1.07 KB each). Events compress 1.34x alone and 3.2x with a 16 KB dictionary. Prose dictionaries are trained on public-domain fiction and bot-played test campaigns, event dictionaries on synthetic events, never player input or player campaigns, so a shared dictionary cannot carry personal data. Dictionary ID is stored with each blob so dictionaries can be versioned.
- **lz4 for remaining large columns.** Set `COMPRESSION lz4` on text and jsonb columns over 2 KB (entity prose, digests); it beat pglz in testing (1.33x vs 1.22x on scenes) and is faster.
- **Index only hot data.** Full-text uses an expression GIN index (0.30x of text) over the open chapter and entity cards, never a stored tsvector column, which was larger than the scene itself. Trigram indexing stays on the names column (0.87x of text otherwise). Closed chapters are searched through their warm keyword lists.
- **Store once what is shared.** Rules, prompts, calendars, name pools, economy tables and seed templates are content-addressed and referenced by hash from each campaign; a campaign stores only its overrides. LLM-written prose itself does not deduplicate, so no content-addressing for scenes.
- **Regenerate instead of store.** Indexes, entity cards, presence lists and embeddings are rebuilt on rehydrate. Digests are kept because they are not reproducible and later prompts depended on them.
- **No embeddings by default.** If added, only for hot data, as `halfvec` (2 bytes per dimension) or binary (1 bit per dimension), dropped on chapter close.
- **Interning IDs to integers is not worth it for storage.** It saved 7.5% raw but nothing after compression; keep string IDs for readability.
- **Chapter blobs at zstd-19, events in columns.** A sealed chapter is written once and read rarely, so it uses zstd-19. 150 scenes compressed together reached 3.3x (about 805 B per scene); long-distance matching added nothing at this size. Events are written as one stream per field (sequence and time delta-encoded, IDs derivable from sequence dropped) instead of JSON lines: 57 B per event against 77 B for compressed JSONL, 26% smaller on synthetic events. Stripping `before` values at seal saves a further \~8%; replay against the checkpoint hash still verifies the chapter.
- **Manifests are recomputed, not stored** (section 6.4). As JSON they would have been the largest per-turn item at 6.1 KB.
- **Model transcripts are not canon.** Raw Resolver and Narrator prompts and responses (12–30k tokens a turn) are kept 7 days for debugging, then deleted. Unused outcome bands are never stored.
- **Prose edits are patches.** `develop` and `author` events that change entity prose store a diff when less than half the text changes, not the full new text.

With these changes a sealed turn measures about 1.3 KB (805 B scene + 7.5 events × 57 B), down from the 2 KB assumed in 19.7 and roughly 6 KB naive. Scene prose is still about 60% of it. The novels used here are a stand-in for LLM narration, which tends to be more repetitive, so real scenes from bot-played campaigns should compress at least as well; confirm once the Narrator exists.

### 19.4 Lifecycle

1. **Active.** Turns append to the open chapter in Postgres.
2. **Chapter close** (section 12): write the chapter blob to R2, verify its checksum by reading it back, write the warm index rows and snapshot, then delete the chapter's event and scene rows. The job is idempotent and never deletes before the checksum verifies.
3. **Dormant at 30 days without a turn:** hibernate. The open chapter is sealed as a partial chapter, the snapshot and all hot rows go to one R2 object, and the database keeps a \~1 KB campaign row (`status`, `archive_key`, `size`, `last_active`). Since game time only advances on player input (section 3), nothing needs simulating while asleep.
4. **Rehydrate on next login.** Load snapshot and open chapter, rebuild indexes, then play. Expect a few seconds; show a "returning to the world" screen.
5. **Cold class at 180 days:** move the objects to R2 Infrequent Access.
6. **Ended campaigns** (permadeath, section 8) are read-only from the moment of death and hibernate immediately; the player can still read or export them.
7. **Account deletion** deletes the campaign rows and R2 objects outright. Because dictionaries hold no player text, nothing personal survives in shared data.

Corrections that touch an archived chapter are written as a `correction` event in the open chapter (section 13); archived blobs are immutable.

### 19.5 Quotas and abuse limits

| Limit | Free | Paid |
| --- | --- | --- |
| Active (non-hibernated) campaigns | 1 | 3 |
| Total campaigns kept | 3 | 20 |
| Player input per turn | 1,000 characters | 2,000 characters |
| Scene length | Set by scene type (section 10), hard cap 600 words | same |
| Hot storage per campaign | 4 MB, then forced chapter close | 8 MB |

Per-campaign size is tracked on the campaign row after every turn, and a nightly job reports the 20 largest. These limits are starting values to tune, not researched figures.

### 19.6 Backups

Closed chapters are already immutable, checksummed objects, so the backup problem shrinks to the hot database. Each open chapter's new turns are flushed to R2 as a small journal object every 10 turns, and a nightly logical dump of Postgres goes to R2 with 14-day retention. Chapter blobs get a second copy on Backblaze B2, so losing one provider loses nothing older than 10 turns. Point-in-time recovery is deferred: on Supabase it is a flat $100 a month for 7 days, more than the storage itself at this scale. On Neon, history is billed on bytes changed, which is one more reason to append turn rows instead of rewriting state blobs.

### 19.7 Estimates

Assumptions: 20% of accounts active at a time, one campaign each, hot ≤ 2 MB per active campaign; dormant campaigns average 1,000 turns at \~2 KB per turn compressed plus snapshot, \~2.5 MB. Prices: Supabase $0.125/GB beyond its 8 GB included, R2 Standard $0.015/GB beyond 10 GB free. All figures are estimates.

| Accounts | Postgres (hot) | R2 (cold) | Storage cost / month | Naive all-in-Postgres (\~5.9 KB/turn uncompressed, 1,000 turns each) |
| --- | --- | --- | --- | --- |
| 10,000 | 2,000 × 2 MB = 4 GB | 8,000 × 2.5 MB = 20 GB | $0 + $0.15 ≈ $0.15 | 59 GB, \~$6.40 |
| 50,000 | 20 GB | 100 GB | $1.50 + $1.35 ≈ $2.85 | 295 GB, \~$36 |
| 100,000 | 40 GB | 200 GB | $4.00 + $2.85 ≈ $6.85 | 590 GB, \~$73 |

The naive column assumes campaigns stop at 1,000 turns; in practice they keep growing, so the naive database grows without bound, while the tiered database stays tied to how many people are playing right now. The table counts storage only. Adding R2 request fees and the B2 copy brings the 100k figure to about $16 a month; compute and the platform plan fee bring the all-in total to roughly $250 a month at 100k accounts, almost all of it database compute.

## 20. Usage, memory and performance budget

Model calls, not storage, are the cost of running this game: about $0.12 a turn as specified, against well under a cent of storage. Seven changes bring the estimate to about $0.015 a turn (8x lower, $15 instead of $120 per 1,000-turn campaign), roughly halve the Resolver's response time, and fit more history into each packet. Prices are from Anthropic's pricing page as of 2026-11-01; turn mix and token counts are estimates to replace with measurements from the first playtests.

Section 21 lowers the default further to a Haiku-first stack (about $0.003 a turn) for the hosted, priced product; the techniques below apply to both.

### 20.1 Cost model

| Call | As specified | Optimized |
| --- | --- | --- |
| Intent parse | Haiku 5.5 every turn: $0.0002 | Rules for \~60% of turns, Haiku with cached prefix for the rest: < $0.0001 |
| Resolver | Opus 5.5 every turn, 20k tokens uncached, 1,200 output tokens (all three bands): $0.104 | Skipped on 40% of turns; Sonnet 5.5 on 45%, Opus 5.5 on 15%; cached packet; one band via roll tool: $0.010 averaged |
| Narrator | Sonnet 5.5, 6k uncached: $0.0155 | Sonnet with cached prefix on full turns, Haiku on light turns: $0.0046 averaged |
| Prose review | — | Haiku on salience ≥ 3 scenes (\~20%): < $0.0001 |
| **Total per turn** | **$0.120** | **$0.015** |
| Per 1,000 turns | $120 | $15 |

Model prices used ($/million tokens: input, output, cache read): Opus 5.5 $4, $20, $0.20; Sonnet 5.5 $2, $10, $0.10; Haiku 5.5 $0.10, $0.50, $0.01. Cache writes cost 1.25x input for a 5-minute entry. The cost model script is in the scratchpad (`usage_model.py`).

### 20.2 Reducing usage

1. **Cache layout with four breakpoints.** The API allows four cache breakpoints, read at 5% of the input price on Opus and Sonnet 5.5, and a cached block must be at least 512 tokens. The packet is ordered most-stable first: (1) tool definitions and static rules, (2) chapter block (campaign recap, chapter digest, PC sheet), (3) scene-stable block (location, participant profiles, binding facts), which changes only when the scene changes, (4) the per-turn delta (new retrievals, last scene, input). Nothing volatile, including timestamps or turn counters, sits above a breakpoint. The cache lives 5 minutes and refreshes free on each read, which covers normal play; the static block alone uses the 1-hour TTL (2x write) once playtests show players often pause longer.
2. **Roll as a tool.** Writing all three outcome bands made the Resolver's output about 1,200 tokens. With a `roll` tool it writes \~120 tokens of checks, receives the band, and writes \~450 tokens for that band. On cached Sonnet the cost is similar ($0.013 against $0.017), but output length, which sets response time, falls by more than half.
3. **Model routing.** A **light path** handles turns with no hidden stakes: travel along known routes, buying at listed prices, waiting, repeated actions, and small talk with extras. Code resolves the mechanics and Haiku narrates from the perception packet; no Resolver call. Sonnet is the default Resolver. Opus is used for lethal scenes, revelations of secret claims, confrontations with major NPCs, materialization and seeding. The router decides from intent verb, participant tiers, scene flags and thread heat; a light-path turn that turns out to touch a secret claim is escalated before narration.
4. **Compact rendering.** Cards are rendered as short lines with in-packet aliases (`NPC14`, `E42`) and a legend, and the runner expands aliases in model output back to full IDs. The Elara card took about 90 estimated tokens in this format against about 300 as indented JSON and 165 as YAML (character-based estimate; confirm with the API's token counter). Front matter stays YAML on disk; only the rendering changes.
5. **Rules-first intent parsing.** A verb table and the alias index handle common inputs ("go to", "buy", "ask X about Y", "wait"); the model parses only what rules cannot.
6. **Batch for anything not blocking a turn.** Chapter summaries, digest regeneration, NPC impressions, eval runs and dictionary training go through the Batch API at 50% off, which stacks with caching. Most batches finish within an hour; chapter close does not need to be instant.
7. **Output caps.** `max_tokens` is set per call from the scene-type length target, and the Narrator's length targets (section 10) double as cost control.

### 20.3 More memory per token

Caching makes stable context cheap, but distractors still cost accuracy (section 6), so the gain comes from denser memory, not more of it.

- **Relationship ledgers.** For each PC–NPC pair, the projector maintains one card: each relationship axis and its reasons (section 4), open debts and promises, interaction count, first and last meeting, the three most salient shared events, and notable quotes. Everything except a one-line tone sentence is derived from events by code. About 120 tokens carries a relationship of any length, with event IDs to expand any line.
- **Entity timelines.** Each major NPC, faction and thread gets a chronological list of its salience ≥ 3 events, one line each, built from event summaries with no model call. History costs about 15 tokens an event, and the packer can include a slice by date range.
- **Quote ledger.** Promises, oaths, threats and prophecies are stored with their exact wording as claims (flagged through `new_details`, section 6.5). Recall returns the verbatim line instead of a paraphrase, which matters when an NPC holds the PC to their word.
- **Bounded chapter block.** Because cached reads are 5% of the price, the campaign recap, region card and the PC's relationship index ride in the cached chapter block every turn. It is capped at 3,000 tokens so it stays a summary, not a distractor pile.

### 20.4 Performance

| Step | Target | How |
| --- | --- | --- |
| Intent parse | < 50 ms (rules) / < 1 s (model) | Rules first; model call runs in parallel with retrieval of the focus stack |
| Retrieval and packing | < 50 ms | In-memory projection; graph depth capped (section 6.4) |
| Resolver | \~half of the three-band time | Cached prefix cuts time to first token; roll tool halves output |
| Mechanics and validation | < 100 ms | Code only |
| Narrator, first words | \~1 s after start | Streamed (below) |
| Commit | < 200 ms | One transaction, one round trip |

- **Session lease and in-memory state.** When a player starts a session, one runner process takes a lease on the campaign and loads its hot state into memory. Retrieval then runs against memory in microseconds, and the database sees one write transaction per turn. The lease expires after 10 idle minutes, and the base-revision check (section 7) still guards against a second writer.
- **Prefetch and cache pre-warming.** While the player reads and types (often 30–90 seconds), the runner builds the likely next scene-stable block from the focus stack and sends a pre-warming request, so the real turn starts on a warm cache. The write is paid once either way.
- **Streamed narration with a pending marker.** State is fully validated before the Narrator runs, so prose failures are rare. Narration streams to the player marked pending and turns final when the commit lands. If the prose check fails, the scene is replaced by the regenerated one with a one-line notice. Nothing is shown as saved before it is saved, which keeps the fail-closed rule.
- **Query shape.** Every hot index leads with `campaign_id`; open facts, edges and beliefs have partial indexes on `valid_to IS NULL`; packet assembly is a few prepared statements, never one query per item.

### 20.5 Scene modes and per-scene caching

Because every turn now stops at the next decision (section 10), most turns are small: one line of dialogue, one exchange of a fight. Running the full Resolver and Narrator pipeline for each of them wastes most of its cost. The runner picks a **scene mode** when a scene opens and caches everything that will not change until it closes, so each turn pays only for the new lines. A one-on-one conversation turn drops to about $0.0002 on Haiku or $0.003 on Sonnet.

| Mode | When | Calls per turn | Est. $/turn (Haiku / Sonnet) |
| --- | --- | --- | --- |
| Light | Travel, shopping at list price, waiting | Code + one short narration | $0.0003 (Haiku) |
| Conversation | PC and one NPC talking, no check needed | One NPC-voice call over a cached scene | $0.0002 / $0.0034 |
| Skirmish | Fight against minor foes | Code resolves the exchange, one short narration | $0.0002 / $0.0026 |
| Full | Group scenes, named foes, anything with hidden stakes | Resolver + Narrator (section 7) | $0.0012 Haiku both, $0.0084 Haiku + Sonnet narration |
| Hard | Lethal, secret reveals, thread climaxes | Full pipeline on Sonnet | $0.021 |

**Conversation mode.**

- **One call, NPC-scoped.** The call voices the NPC from that NPC's own packet: profile, voice, goals, the relationship ledger, and the NPC's own beliefs. It does not see world truth or other characters' secrets. An NPC may say anything it believes, including lies (section 5), so no separate Resolver is needed to stop leaks: the NPC simply cannot reveal what it does not know. Claims the NPC holds but guards are marked `guarded`, with a disposition rule for when it will share them.
- **Short output.** The reply is the NPC's line plus at most one small action tag, typically 60–150 tokens instead of a full scene. A small structured tail lists any state changes (`tell`, `learn`, `promise`, `relate`), which code validates as usual: the NPC must hold any claim it tells, and promises go to the quote ledger verbatim.
- **The cache moves with the conversation.** At scene start the runner writes one cached block (static rules, NPC packet, location, relevant thread lines; about 9k tokens). Each turn appends the player's line and the NPC's reply to the cached history and moves the last breakpoint forward, so the only new tokens are those two lines (\~300). Retrieval runs again only when the player names an entity not in the scene packet or changes topic to an open thread; the new card is appended as an aside, not a rebuild.
- **History is compacted, not resent.** After 12 exchanges the oldest are folded into a short running summary and the cache is rewritten once, keeping the last 4 exchanges verbatim. Promises, oaths and new details are already in the ledgers, so nothing binding is lost.
- **Escalation exits the mode for one turn.** A persuasion, deception or intimidation attempt, a request for a guarded claim, a physical action, or a third character arriving sends that turn through the full pipeline (with roll) and then returns to conversation mode. The router decides from the parsed intent; the NPC call can also return `escalate: true`.
- **Agency stays enforced.** The output has no channel for PC speech, and the stop rule is trivially met because the turn ends at the NPC's line.
- **Quality checks stay cheap here.** The reply's tail includes its dialogue act. Echo, wording and gesture repetition, loop, naming and stock-phrase checks and style fingerprints run in code on every turn; structure and meaning checks run on a sample. Running a model judge on every conversation turn would cost more than the turn itself.

**Skirmish mode.** Minor foes fight from code: initiative, a tactic table per enemy type, HP and conditions tracked by the mechanics engine. Each exchange gets a short narration (\~120 tokens) from the cached scene block. Named foes, or a fight that turns lethal for the PC, switch to Full or Hard mode for those exchanges.

**Group scenes.** In Full mode a code-side director picks which NPCs act this turn from salience, relationship and initiative. Only their packets are added to the turn's delta; everyone else stays a one-line card in the cached scene block.

**Cache lifetime.** The 5-minute cache refreshes on every read, which covers a live conversation. If the player idles longer, the next turn rewrites the scene block once (about $0.0015 on Haiku, $0.03 on Sonnet). The runner pre-warms it when the player returns to the tab. Scenes flagged long, such as a negotiation or interrogation, use the 1-hour TTL on the scene block.

**Blended effect** (turn mix assumed: 25% light, 40% conversation, 10% skirmish, 20% full, 5% hard; a conversation scene averages 10 turns):

| Stack | Est. $/turn | Per 1,000 turns |
| --- | --- | --- |
| Haiku everywhere, Sonnet only on hard turns | $0.0015 | $1.54 |
| Haiku conversation and resolver, Sonnet narration | $0.0032 | $3.21 |
| Sonnet NPC voice and narration, Haiku resolver | $0.0053 | $5.31 |

This compares with $6.40 per 1,000 turns for the middle stack before scene modes. The turn mix is an assumption; playtest logs should record the mode of every turn (section 20.6). Script: `scene_modes.py` in the scratchpad.

### 20.6 What to measure first

The estimates above rest on assumed numbers. The first playtests should log, per turn: scene mode and route taken (light, conversation, skirmish, full, hard; Haiku or Sonnet), input tokens split by cached and uncached, output tokens, time to first token and total time per call, and cache hit rate. Re-run `usage_model.py` with those numbers before setting prices or free-tier limits.

## 21. Competing with OOC at lower cost

Compete on a flat monthly price and on memory that holds, not on images or catalogue size. OOC charges per reply in credits; a player taking 1,500 turns a month would spend an estimated $45–$495 there, against $5.99 here. A Haiku-first model stack at about $0.003 a turn (estimated) keeps that price profitable with fair-use caps. The risk to manage is narration quality on the cheaper model.

### 21.1 What OOC is

*OOC: The Playable Anime* is the North American edition of Wrtn Technologies' Korean app Crack (Kyarapu in Japan), launched in spring 2026.

| Aspect | OOC | This game |
| --- | --- | --- |
| Format | Chat and interactive-novel hybrid; free text or branch choices; AI scene images; visible stats (health, affinity) | Words-only, turn-based, single persistent world |
| Content | User-created stories and characters, follows and comments | One deep campaign per player, seeded from their brief |
| Memory | Four text layers (long-term, temporary, relationships, goals) plus a user-editable Saved Memories tab | Event-sourced state, NPC beliefs with timestamps, verified recall (section 6) |
| Consequences | Dice-based "AI RPG" mode added August 2026 with one title | Hidden dice, permadeath, faction clocks (sections 8–9) |
| Pricing | No subscription, no ads. Credits: 300 free a day, iOS packs about $1.39 per 1,000 with almost no bulk discount; better models cost more per reply | Flat monthly plans, no ads (21.3) |
| Models | Routes between OpenAI, Anthropic and Google; no in-house model | Haiku-first with escalation (21.2) |
| Scale | 1M+ Google Play downloads, 4.3 stars; Wrtn raised about $72M (Series C, August 2026) at a reported $720–870M valuation | Solo developer |

Published revenue figures disagree by about 10x (from \~$2.75M cumulative to \~$7M a month for Wrtn's character apps), so treat OOC's scale as large but unverified. The per-reply estimate assumes OOC charges what Crack did (25–230 credits a reply); OOC has not published its rates.

**Where OOC is weak.** Store reviews return to the same complaints: credits burn fast, run out mid-story and expire; 300 free credits a day is too few; reviewers ask for a subscription. Memory reviews are mixed: some praise it, others say the AI loses the plot. Across the category, players call ads in chat, shrinking free limits and silent model downgrades predatory, and call flat unlimited text and stable free tiers fair (Janitor AI, NovelAI).

**Where OOC is strong and we should not compete at launch:** AI images, user-generated catalogue, anime art direction, ad budget (ad volume roughly quadrupled in July–August 2026), and funding.

### 21.2 Model stack for a sub-cent turn

Haiku 5.5 costs $0.10 in, $0.50 out and $0.01 cached per million tokens, the same price bracket as the cheapest open-weight "Flash" models (DeepSeek V4.1 Flash $0.15/$0.60 off-peak, $0.003 cached; GLM-5.3-Flash on Together $0.15/$0.50). Staying on one vendor avoids a second integration, data-residency questions and peak-hour pricing, so Haiku becomes the default for both roles and Sonnet is reserved for moments that carry the story.

| Stack | Estimated $/turn | 1,500 turns |
| --- | --- | --- |
| Section 20 (Sonnet/Opus Resolver, Sonnet Narrator) | $0.0148 | $22.12 |
| **Haiku-first: Haiku Resolver and Narrator; Sonnet both roles on \~10% high-stakes turns** | **$0.0029** | **$4.28** |
| Haiku Resolver, Sonnet Narrator on all full turns | $0.0064 | $9.64 |
| DeepSeek V4.1 Flash everywhere (off-peak; about double at peak) | $0.0009 | $1.31 |
| Haiku only, no escalation (free tier) | \~$0.0008 | \~$1.25 |

Same token assumptions as section 20 (cached prefix, roll tool, 40% light path). In the Haiku-first stack about three-quarters of the cost is the 10% of turns escalated to Sonnet, so the escalation budget, not the base model, is the lever. Script: `compete.py` in the scratchpad.

**Escalation rule.** Sonnet handles a turn when it opens a new scene in a new location, is flagged lethal, reveals a secret claim, is a major-NPC confrontation, or resolves a thread. Each plan has a monthly escalation budget; when it is spent, those turns run on Haiku with the same packet.

**Protecting narration quality on Haiku.**

- A style block in the cached prefix: voice rules plus two or three exemplar scenes (\~1,500 tokens), cheap because it is cached.
- Memory does more of the work: the relationship ledgers, quote ledger and detail canonization (sections 6.5 and 20.3) give a smaller model the specifics that make prose feel personal.
- A blind A/B eval before launch: 200 frozen packets narrated by Haiku and by Sonnet, rated by players without labels. If Haiku loses on more than a set share, widen the escalation rule before cutting price.
- Prose review (section 15) stays on salience ≥ 3 scenes regardless of model.

**Fine-tuned narrator: deferred, with a legal check.** Fine-tuning is cheap (LoRA on a 7–8B model costs dollars), but Anthropic's Commercial Terms bar using the services to "build a competing product or service, including to train competing AI models". Whether training a game narrator on the provider's model output falls under that needs a legal read before any distillation. Distilling from an open-weight teacher avoids the question but needs its own licence review.

**Self-hosting: not yet.** A rented H100 narrator only beats the Flash APIs above roughly 23% sustained utilization (estimate), which a launch-stage game will not reach. The model adapter (section 16) keeps the option open.

### 21.3 Pricing

| Plan | Price | Turns | Sonnet escalations | Campaigns | Worst-case model cost | Typical model cost |
| --- | --- | --- | --- | --- | --- | --- |
| Free | $0 | 20 a day | None (Haiku only) | 1 active | \~$0.50/month | \~$0.20 |
| Adventurer | $5.99 web / $7.99 in-app | 60 a day fair use | 100 a month | 2 active | $3.53 at 1,800 turns | $1.71 at 600 turns |
| Legend | $11.99 web / $14.99 in-app | 150 a day fair use | 300 a month | 5 active | $9.83 at 4,500 turns | $4.28 at 1,500 turns |

Net revenue after fees: Adventurer about $5.69 web (5% processing) or $5.59 in-app (30%); Legend about $11.39 or $10.49. Every plan stays positive at its worst-case usage under these estimates. Sell on the web first, where fees are about 5–10% against about 30% in app stores, and price in-app plans higher to absorb the store fee.

The pitch against OOC follows from the numbers: one flat price, no credits to run out mid-story, no ads, a world that remembers. Words-only also avoids the per-scene image cost OOC carries.

**With scene modes (section 20.5)** the costs above fall further: Sonnet for every NPC voice and every narration costs an estimated $5.31 per 1,000 turns, so a $9.99 plan with 1,000 Sonnet-quality turns keeps about $4 margin on the web. Haiku conversation with Sonnet narration costs about $3.21 per 1,000 turns.

### 21.4 Differentiators to build first

1. **Memory you can see working.** `/journal`, `/who` and the relationship ledger show players that the world remembers, which addresses the category's most-cited quality complaint directly.
2. **Consequences.** Hidden dice, permadeath and faction clocks make choices matter; OOC's dice mode is one title old.
3. **Price transparency.** Show remaining daily turns and escalation budget plainly; never silently swap models, the complaint that hurt other products in 2026.
4. **Seed from a brief.** Any premise, including isekai and anime-style worlds the player describes, without competing on licensed art.
5. **The story never plays your character.** OOC players report the AI writing their responses and running scenes ahead of them. Here the narrator has no channel for the player's speech, stops at the decision by API stop sequence, and is checked by code before anything is shown (section 10). Market it plainly: "You decide. Always."

### 21.5 Risks

| Risk | Mitigation |
| --- | --- |
| Haiku narration reads as noticeably worse than OOC's frontier models | Blind A/B gate before launch; widen escalation; Sonnet Narrator plan if needed ($0.0064/turn still supports $11.99) |
| OOC adds a subscription | Compete on memory and consequences, which take architecture to copy, not a pricing change |
| Fair-use abuse by scripted clients | Daily caps, per-account rate limits, quotas from section 19.5 |
| Price estimates wrong by 2x | Re-run `compete.py` with playtest token logs (section 20.5) before setting final prices |
| Market instability | Character.AI reportedly filed for Chapter 11 in October 2026 (single secondary source); keep fixed costs low and avoid long commitments |

## 22. Turning OOC's weaknesses into features

Each complaint players make about OOC and its category becomes a promise this game can keep cheaply, because the architecture already does the hard part. Complaints marked *OOC* come from OOC store reviews; *category* complaints come from players of AI Dungeon, Character.AI and similar apps (section 21 sources); *user-reported* comes from the project owner's own play.

### 22.1 Fix map

| Complaint | Source | Fix | Added cost |
| --- | --- | --- | --- |
| Credits run out mid-story | OOC | **Never cut mid-scene.** When daily turns run out, the current scene finishes on grace turns (up to 10) and closes at a natural rest point the world honours: night falls, the caravan camps. The cutoff becomes a chapter beat instead of a wall | \~10 Haiku-mode turns a day at most, \~$0.002 |
| Credits expire | OOC | **Turns roll over** up to one month's allowance. Nothing a player paid for disappears | None; most rollover goes unused |
| 300 free credits a day is too few | OOC | Free tier runs on Haiku with scene modes (section 20.5) at \~$0.0015 a turn, so the free plan's 20 turns a day (section 21.3) costs about $0.90 a month for a player who uses every one, and the cap can rise to 30 if conversion holds | Budgeted |
| The AI loses the plot | OOC | **The memory guarantee.** If a `/correct` is confirmed as the game forgetting or contradicting canon, that turn is refunded and the fix is shown. Plus a "Previously…" recap at every session start, built from digests, and a browsable Chronicle (`/journal`, `/who`, ledgers) | Refunds are rare by design; recap \~$0.0005 per session on Haiku |
| The AI plays my character and runs the scene ahead | User-reported | Player agency guard (section 10) | Saves cost (truncation, shorter output) |
| Ads in the middle of a chat | Category | No ads, ever. State it on the pricing page | None |
| Models silently swapped for cheaper ones | Category | **Model transparency.** Each scene shows a small Standard or Premium mark, and model changes go in a public changelog with a date | None |
| Player stories used for training by default | Category | No training on player campaigns without explicit opt-in, stated on signup | None |
| Everyone falls in love with the player; NPCs agree with everything | Category | Stances move only through events with reasons (section 4); NPCs have goals and can refuse, lie or leave; sycophancy detector (section 10) | None |
| Characters drift from their personality | Category | Voice cards with 3 exemplar lines and a numeric style fingerprint per NPC; code compares every reply against the fingerprint (section 10), with a sampled model check as backup | \~$0.0001 per check |
| Same phrases every scene | Category | Repetition guard (section 10) plus a per-campaign list of retired phrases that grows from detected repeats, except habits whitelisted on each character's voice card | None |
| Nothing matters | Category | Hidden dice, permadeath, faction clocks, off-screen consequences (sections 8–9) | Built |
| My story is trapped in the app | Category | **Your story as a book.** Export any campaign or chapter as EPUB or PDF, assembled from scene text the player saw, with chapter titles from digests | Code only; optional title page on Haiku |

### 22.2 Outside-the-box ideas

1. **Letters between sessions.** When a player has been away for a day or more, one NPC who has reason to write sends a short in-world letter: the smith asking about the debt, a rival's taunt, news of a faction move that already happened in canon. Letters are generated by Batch API on Haiku (about $0.0005 each including retrieval) from events and open items only, so they never invent canon, and they arrive as email or a push notification. A retention hook that costs almost nothing and comes from the memory system rather than a loot box.
2. **Echoes: legends across worlds.** When a character dies (permadeath), the player can publish an opt-in **legend card**: name, deeds summary, epitaph, generated from their chronicle and moderated before sharing. Friends who import it get the legend as a rumor claim in their own world, and sometimes a grave, a song in a tavern, or a sword with a story. Social spread without the cost or moderation load of multiplayer, and a reason to share a death instead of rage-quitting.
3. **The world waits for you.** Because game time only advances on player input (section 3), a player who returns after a month finds the world exactly where they left it, with a recap. Competitors' "the AI forgot everything" becomes "nothing moved without you".
4. **Free voice.** Offer read-aloud through the browser's built-in speech synthesis, which runs on the player's device at no server cost. Premium voices can come later if players ask.
5. **Short-session arcs for mobile.** Optional 15-minute session goals that end on a decision or cliffhanger, set by the pacing system (section 10). Fits commutes and makes the turn caps feel like episodes, not limits.
6. **Chapter covers instead of scene images.** One illustration per closed chapter, generated in batch, as a Legend-plan perk. About one image per 150 turns instead of OOC's image-per-scene model, so the visual appeal costs about 1% as much.
7. **Seeds, not catalogues.** Players can share the brief that seeded their world, not the campaign. Others start fresh from the same premise with their own history. A growing library of premises without hosting or moderating user-written characters.
8. **On-device light path (later).** Light-mode narrations (travel, shopping) are short and low-stakes; once small in-browser models are good enough, they can run on the player's device for zero server cost, with server fallback.

### 22.3 Guardrails on these ideas

- Content policy is published, stable, and changed only with notice; mature themes stay within app store rules and the model provider's usage policies, with any mature setting on the web behind age verification.
- Legend cards and shared seeds pass moderation before anyone else sees them, and contain no player-written text beyond the character name unless reviewed.
- Letters respect notification settings and stop after two unanswered.
- Refunds under the memory guarantee are capped per month to prevent farming, and every confirmed miss becomes a golden-set case (section 15).

### 22.4 Launch order

1. At launch: never cut mid-scene, rollover, no ads, no training by default, model transparency, the memory guarantee and recaps, book export.
2. First update: letters between sessions, voice cards with drift checks, browser read-aloud.
3. Growth: echoes and legend cards, shared seeds, chapter covers, short-session arcs.
4. Later: on-device light path.

## 23. Expansion ideas by section

This is an idea backlog from a pass over every section, not yet part of the design; ideas move into their sections once accepted. Most reuse data the engine already keeps, so they add story value without adding much model cost. **When:** Now = worth doing before launch, Next = first updates, Later = growth.

**Ten to promote first:** safety tools (1), Showrunner batch pass (2), item and place history (4), rumors as a player tool (5), pinned memories (6), intent preview for risky actions (7), three-clue mysteries (10), deterministic name and map generation (11), canon review at chapter close (12), and travel vignettes (20).

| § | Idea | Why it helps | Cost | When |
| --- | --- | --- | --- | --- |
| 1 | **Safety tools from tabletop play.** Lines (never include) and veils (happens off-screen) chosen at seeding, plus an `/xcard` that instantly re-narrates the last scene without the content. State is untouched | Players set boundaries once; cheaper and kinder than moderation after the fact | `/renarrate` cost | Now |
| 1 | **"Every turn changes something" principle.** Each turn must change state, information, a relationship or tension; turns that change nothing are logged | Turns stalling and conversations looping become measurable | Code | Now |
| 1 | **North-star metric: callbacks per session.** Count moments where an old event resurfaces and the player engages with it | Measures whether memory is felt, not just stored | Code | Next |
| 2 | **Showrunner pass.** A Batch API job at chapter close (and after long absences) reviews threads, plants, clocks and pacing, and writes suggestions the Resolver sees next chapter: payoffs due, neglected NPCs, an arc that needs a turn | Story-level planning without per-turn cost; 50% batch discount | \~$0.05 per chapter | Now |
| 2 | **Shadow models.** Run a candidate model on a sample of real packets offline and compare outputs blind before switching | Model upgrades and downgrades become evidence-based | Batch | Next |
| 3 | **Calendar-driven events.** Festivals, market days, tax collection and moon phases in `calendar.json` generate scheduled events automatically | The world has rhythm without anyone authoring each event | Code | Next |
| 3 | **World time-lapse.** Replay the event log to show how the world changed: borders, deaths, prices, who allied with whom, as a text timeline | Replay already exists; this turns it into a reward screen | Code | Later |
| 4 | **Item provenance.** Items keep their owner chain and notable events ("blooded at the bridge fight"). NPCs who recognise an item react to its history | Heirlooms and stolen goods become stories automatically | Code | Now |
| 4 | **Place memory.** Locations index events that happened there; scenes at that place get one line of local history ("the charred beam from the fire is still there") | The world visibly remembers without any new storage | Code | Now |
| 4 | **Secrets with reveal conditions.** Every major NPC gets 1–3 secrets at creation with conditions for revealing them (trust ≥ 2, shown evidence, drunk) | Guarantees depth to discover and makes the trust axis matter | Seeding only | Now |
| 5 | **Rumors as a player tool.** The player can deliberately start a rumor; it spreads and distorts by the same rules as any claim, and can backfire | A social-engineering mechanic the engine already simulates | Code | Now |
| 5 | **`/rumors`: what people say about you.** Per region, aggregated claims about the PC, heard in taverns and from NPCs | Reputation becomes concrete and occasionally wrong, which is more interesting | Code | Next |
| 5 | **Secret pressure.** The more people hold a secret, the higher its daily leak chance | Keeping secrets becomes a choice with cost | Code | Next |
| 5 | **Information as currency.** Brokers and factions buy and sell claims; true and false information both have prices | A trade loop built entirely from the knowledge system | Code + content | Later |
| 6 | **Pinned memories.** The player pins up to 10 things the world must never forget (a vow, a name, a grudge); pins join the mandatory set | Players directly control what matters; tiny token cost | \~50 tokens | Now |
| 6 | **Callback budget.** The packer surfaces one relevant old event per session when it naturally fits, flagged so the Narrator can bring it up | Memory is shown, not just kept | \~30 tokens | Now |
| 6 | **Graceful NPC recall.** NPCs recall low-salience events vaguely ("spring, I think?") while exact facts stay exact in canon | Realistic, and softens rare retrieval gaps without contradicting canon | None | Next |
| 6 | **Shadow retrieval.** Run vector retrieval offline on logged turns and flag cases where it found something the live pipeline missed | Finds misses without paying for vectors on live turns | Batch | Next |
| 7 | **Intent preview for risky actions.** Before a lethal, irreversible or high-stakes attempt, show "You will attempt: ..." for one-tap confirmation; dice stay hidden | Prevents deaths from a misparsed sentence, which permadeath makes essential | Code | Now |
| 7 | **Predictive prefetch from partial input.** While the player types, match partial text to likely intents and pre-load those cards | Lower latency on the turn that follows | Code | Next |
| 7 | **Margin notes.** Optional quiet notes in words beside the scene: "Elara now owes you", "the guard remembers your face" | Shows consequences without a stats UI | Code | Next |
| 8 | **Scars and lasting injuries.** Serious failures leave wounds that persist as canonized details and occasionally matter (a limp slows travel) | Failure has weight without always killing; permadeath feels fair | Code | Now |
| 8 | **Outsider inventions spread.** Things the PC introduces (soap, bookkeeping) become goods, competitors copy them, prices shift, factions take interest | The isekai fantasy of changing the world, driven by the economy | Code + events | Next |
| 8 | **Omens.** With hidden dice, the world gives diegetic hints before dangerous scenes: crows, a healer's warning, a bad dream | Fair warning that fits words-only and permadeath | \~20 tokens | Now |
| 8 | **Businesses and holdings.** A shop, farm or ship runs on a background clock that produces income, problems and visitors | A slow loop that gives players a reason to return | Code | Later |
| 9 | **Town crier digest.** Each in-game week, a short news sheet from public events and rumor arrivals, readable via `/news` | Makes the living world visible for almost nothing | Haiku, \~$0.0005 | Next |
| 9 | **NPC-to-NPC lives.** Deterministic rules let NPCs befriend, feud, marry and move off-screen from their relationships and goals | The world changes around the player, not just because of them | Code | Later |
| 9 | **Showrunner-driven faction turns.** Faction clocks advance at chapter close in the batch pass (section 2) instead of per tick | Richer faction behaviour at lower cost | Batch | Next |
| 10 | **Three-clue rule for mysteries.** Mysteries are authored with the solution first; every conclusion has at least three clue claims placed in different locations or NPCs | Mysteries are always solvable, which LLM improvisation rarely manages | Seeding | Now |
| 10 | **Arc scaffolds.** Thread templates (heist, mystery, romance, war, rise to power) with beats the Showrunner checks against | Structure without railroading; beats can happen in any order | Content | Next |
| 10 | **Player "I want" goals.** Players declare a desire in plain words ("find my sister"); it becomes a personal thread with stakes | Puts the player's own story at the centre | Code | Now |
| 11 | **Deterministic names and maps.** Per-culture name generators from sound rules, and procedural region maps in code; the model describes, it does not invent geography | Consistent naming, no geography contradictions, fewer tokens | Code | Now |
| 11 | **Partial regeneration at seeding.** Keep the city, reroll the factions; keep the factions, reroll the starting situation | Players shape the seed without starting over | Seeding | Next |
| 11 | **Seed reuse.** Popular briefs reuse a generated base world (rules, map, calendar) and only personalise NPCs and threads | Cuts seeding cost for common premises | Cache | Later |
| 12 | **Canon review at chapter close.** Show the player a short list of new facts canonized this chapter; they can flag mistakes before the chapter seals | Cheapest possible correction point, and builds trust in memory | Code | Now |
| 12 | **Episodes and seasons.** Chapters get titles, a cold open and a closing line; every few chapters close as a season with a recap | Natural stopping points and shareable recaps | Haiku | Next |
| 12 | **Legacy of the dead.** Dead NPCs keep claims, debts and graves; heirs inherit grudges and promises | Death stays meaningful in the world | Code | Next |
| 13 | **"What if" sandboxes after death.** After a permadeath, the player can explore an alternate branch from earlier as a read-only sandbox clearly separate from canon | Satisfies "what would have happened" without undoing permadeath; possible paid perk | Normal turns | Later |
| 13 | **In-world corrections.** Where it fits, a fixed continuity error is voiced in the world ("you misremember; it was the eastern gate") instead of a system notice | Repairs immersion while correcting | None | Next |
| 14 | **Suggested actions (optional).** Three short, specific suggestions from scene verbs and open items for mobile players; never choices that limit free text | Faster mobile play and fewer blank-input moments | Code | Next |
| 14 | **`/plans`.** A player's notebook of intentions; the Resolver reads it to understand longer goals | Better intent understanding across turns | \~50 tokens | Next |
| 14 | **Accessibility pack.** Dyslexia-friendly font, adjustable text size and contrast, read-aloud (section 22), keyboard-only play | Wider audience at low cost; words-only makes it easy | Front end | Now |
| 15 | **Persona bots.** Long-horizon tests use bot players with personas: violent wanderer, romancer, explorer, rules-lawyer, trickster | Each persona stresses different systems | Batch | Now |
| 15 | **Chaos tests.** Kill the process mid-commit, drop the network, expire the cache, and check that no turn is lost or doubled | Turns the reliability promises into tests | Code | Now |
| 16 | **Per-account cost meter and alerts.** Live cost per turn by route; alerts on accounts or prompts that drift above budget | Catches runaway costs early | Code | Now |
| 16 | **Prompt versions behind an eval gate.** Every prompt change is versioned and must pass the golden set and agency tests before rollout | Quality never silently regresses | Code | Now |
| 17 | **Wizard-of-Oz test before M3.** The developer plays Resolver by hand for a few sessions while the Narrator writes, to test fun before building the engine | Cheapest possible test of whether the loop is fun | Time | Now |
| 17 | **Vertical slice.** One handcrafted 50-turn scenario exercising every system, used as the demo and regression anchor | Focus, and a marketing asset | Time | Now |
| 18 | **Scope-cut list.** Pre-agree which features are cut first if a milestone slips | Protects a solo developer from scope creep | None | Now |
| 19 | **Export and self-host.** Players can download their full campaign (canon plus a runnable save) and delete it from the service | Trust, privacy, and resilience against the service shutting down | Code | Next |
| 20 | **Travel vignettes.** Each route gets a small set of vignettes generated once and reused with variable slots (weather, season, companions) and a repetition check | Light-path travel turns approach zero cost | One-time per route | Now |
| 20 | **Learned router.** After playtests, train a small classifier on logged turns to predict which need Sonnet | Spends premium tokens only where they change quality | Code | Next |
| 20 | **Off-peak precompute.** Letters, recaps and town-crier sheets are generated in batch overnight | All non-urgent text at half price | Batch | Next |
| 21 | **Launch in more than English.** Spanish and Portuguese launch cheaply because the models are multilingual; prompts and style blocks are localised | Markets OOC serves less well | Prompt work | Later |
| 21 | **Annual and gift plans.** An annual discount and gifted months; skip lifetime plans, which carry unbounded model cost | Better cash flow and word-of-mouth without long-term liability | None | Next |
| 21 | **Streamer and writer program.** Campaign export as a script or serial for streamers and fiction communities | Organic reach instead of ad spend | Code | Later |
| 22 | **Reply to letters.** Players can answer an NPC's letter between sessions; the reply is an asynchronous turn resolved in batch | Play continues lightly outside sessions | Batch Haiku | Next |
| 22 | **Hall of Legends.** An opt-in public gallery of notable deaths and epitaphs from echoes | Social proof and a reason to play boldly | Code + moderation | Later |
| 22 | **Print your saga.** Print-on-demand books from campaign exports | A new revenue line from the book export | Third-party POD | Later |

## 24. Ledger-Lens: the proprietary recall layer

Ledger-Lens is the layer between the event log and the model. It makes every fact individually addressable, shows the model each fact at the smallest size that does the job, lets the model expand anything on demand, and refuses any statement about the past that it cannot trace to a fact. Storage and transfer follow the same idea: knowledge is inherited instead of copied, and archived history is stored so any one turn can be fetched alone. Measured and estimated effects: retrieved-history tokens 3–4x lower, belief rows about 28x fewer, one archived turn recalled with about 1 KB of transfer instead of 86 KB, and recall quality tested nightly per campaign.

### 24.1 Guarantees

The layer is built to make four promises, each backed by a mechanism that can be tested.

| # | Guarantee | Mechanism |
| --- | --- | --- |
| G1 | **Complete:** every binding fact (open items, current state of participants, their beliefs about the PC) is in the packet, and every other fact is at most one `recall` away | Coverage contract (24.4), zoom levels (24.3) |
| G2 | **Grounded:** no statement about the past reaches the player unless it cites a fact the model was actually shown | Prove-it citations (24.6) |
| G3 | **Lean:** per-turn new input is close to the size of what changed; detail is paid for only when used | Stubs, scene journal deltas, adaptive salience (24.3–24.4, 24.10) |
| G4 | **Light:** storage grows with what is unique, and recalling one past turn transfers about one turn's worth of bytes | Inheritance (24.7), folding (24.2), seekable frames (24.8), client mirror (24.9) |

### 24.2 The atom: one fact, one code

Every row the model might need is an **atom**: one fact, edge, belief, claim, event or open item.

```
atom(code, kind, subject, attr, value, valid_from, valid_to, rec_from, rec_to, event_code, salience, zoom, supersedes)
```

- **Code format.** Four base32 characters from a per-campaign counter plus one check character, written with a sigil: `§k3f9q`. Counters never repeat, so codes never collide, and four characters cover about a million atoms per campaign. The check character is a Luhn mod-32 digit: it catches every single-character slip and most swapped pairs, so a mistyped or invented code fails before any lookup.
- **Shown or recalled, or invalid.** A cited code is accepted only if it appeared in this turn's packet or in a `recall` result this turn. A model that guesses a real code it was never shown is rejected the same as one that invents a code.
- **Supersession chains.** A changed fact gets a new code, and `supersedes` points at the old one. The old code stays valid for questions about the past, so "Elara was in the forge on day 40" and "Elara is in the capital now" each have their own citable code.
- **Competitors.** For single-valued attributes the index keeps, per atom, the codes that cannot be true in the same interval. Checking a prose assertion for contradiction is one lookup.
- **Folding.** At chapter close, repeated low-salience events between the same parties fold into one counted atom: `§m2c8x PC bought bread from NPC31 ×14, days 3–90, 42 copper total`. The originals stay in the archive; the hot index and every packet carry one atom instead of fourteen. Anything with salience 2 or more, an open item, or a citation never folds.

### 24.3 Zoom levels

Every atom can be rendered at four sizes. Levels L0–L2 are generated by code from the atom's fields, never by a model, so they are free, deterministic and cannot drift from canon.

| Level | Built by | Example | Tokens |
| --- | --- | --- | --- |
| L0 gist | Chapter digest (section 12) | `ch3: fire at the forge; seal discovered` | 8–10 per chapter |
| L1 stub | Template per atom kind | `§k3f9q d212 PC rescued apprentice of NPC14` | \~12 |
| L2 card | Template + record front matter | Status, location, relationship axes, 3–5 lines | \~90 |
| L3 full | Stored text | The scene the player saw, or the full record | 300–700 |

Stub templates exist for each atom kind (`move`, `transfer`, `promise`, `tell`, relationship change, and so on), always in the same order: code, game date, actor, verb, object. Fixed structure keeps stubs short and makes them easy for the model to scan.

### 24.4 The packet compiler

The compiler replaces the packer of section 6.4. It builds the packet in three passes.

1. **Coverage contract.** For each scene participant, the packet must contain: identity card, relationship axes with the PC, open items, last meeting, and a knowledge sheet (24.7) for the scene's topics. For the location: current state and occupants. For the PC: state, pinned memories, active goals. The compiler checks every slot before sending; an empty slot is filled or explicitly marked `none`. This is what makes G1 testable.
2. **Fill by score.** Remaining candidates (section 6.4 steps 3–5) go in as L1 stubs, with L2 cards for the highest scored few. **Speculative pre-expansion:** items that this campaign's history shows are usually recalled in this kind of scene are sent at L2 already, which avoids a recall round trip on the turns where it would have happened.
3. **Journal deltas.** Within a scene, after the first turn, the compiler emits only changes against the cached base (`Δ` for changed atoms, `+` for new stubs, `−` for atoms no longer relevant). It recompiles the base at scene change or when deltas pass about 400 tokens.

```
Δ §k7a2r NPC14→PC trust +1 (§k7a1m)
+ §k3f9q d212 PC rescued apprentice of NPC14
∅ §c0001 PC↔NPC22 no meeting since arrival
```

### 24.5 The recall tool

`recall(codes[], level)` returns the requested atoms at L2 or L3. Rules:

- Available to the Resolver (2 calls per turn) and to the NPC voice in conversation mode (1 call per turn).
- Answered from the runner's in-memory state, the hot database, or a range read of an archive frame (24.8), in that order.
- **Recall before assert.** If the model wants to state a detail it only has as a stub (exact wording of a promise, what was said in a past scene), it must recall that atom first. The grounding check (24.6) enforces this for exact quotes and numbers.
- Every call is logged with what it asked for, which feeds speculative pre-expansion and adaptive salience.

A recall costs one extra model round trip over a cached prefix: cheap in tokens, about a second in latency. Pre-expansion exists to keep that latency off most turns.

### 24.6 Grounding: citations and absence certificates

**Prove-it citations.** Every statement about the past in a Resolver proposal or Narrator assertion carries a code. Uncited historical claims are matched against the index: a match is attached; no match means the claim is removed and marked `not established`. Exact quotes and numbers must cite an L3 or folded atom the model actually saw this turn.

**Absence certificates.** Because every entity-to-event link is kept (section 6.5), negatives can be proven: never met, never visited, never told, never owned. Certificates are generated only when needed: when the player's input asserts shared history, or when the Resolver proposes something that presupposes a past event. They are scoped in words ("no meeting since arrival") because the index covers only the campaign's span.

- **Pre-canon.** Relationships and history created at seeding are atoms with sequence 0, so a seeded childhood friend is not "never met".
- **PC backstory.** Claims about the PC's life before arrival belong to the player and are saved to the profile if consistent with it. Claims about shared history in this world since arrival are checked against the index.
- **Reaction, not refusal.** A false certificate does not block the turn; the NPC reacts as a person would to a false memory (confused, wary, politely correcting), which is both honest and good drama.

### 24.7 Epistemic inheritance

`knows(npc, claim, t)` is answered by layers, first match wins:

| Layer | Source | Stance it gives |
| --- | --- | --- |
| 1 Personal | Witnessed, told, read, inferred; explicit exceptions ("away at sea", "refuses to believe it") | As recorded |
| 2 Household and faction | Claims shared under the group's sharing policy, after its delay | `believes` |
| 3 Place | Public and local claims that reached the NPC's city by `t`, from one arrival row per city per claim | `heard`, with that city's distorted variant |
| 4 None |  | Unknown |

- **Overrides run both ways.** A personal witness beats a rumor; a personal `doubts` or `denies` beats group belief; an NPC flagged `isolated` (hermit, prisoner) skips the place layer.
- **Knowledge sheets.** At scene start the compiler materializes `knows` for each participant over the scene's topics and the PC, and caches the result in the scene block. Lookups during the scene are free; the layered query runs once per participant per scene.
- **Storage.** In an illustrative 1,000-turn campaign (400 NPCs, 3,000 claims) inheritance needs about 9,000 rows against about 254,000 materialized ones. A rumor reaching a city writes one row and every resident is correct at once.

### 24.8 Storage format: seekable turn frames

Closed chapters (section 19) are stored as concatenated, independently compressed frames, one per turn.

- **Frame:** a zstd frame using the shared dictionary, containing the scene text and that turn's events in column order (section 19.3).
- **Index:** 10 bytes per turn in the hot table (offset 4 bytes, length 2 bytes, xxHash-32 checksum 4 bytes; sequence is implicit by position), about 10 KB per 1,000 turns.
- **Reads:** one HTTP range request per recalled turn. Recalls of nearby turns are coalesced into one request when the gap between them is under 4 KB.
- **Integrity:** each frame's checksum is verified on read; a mismatch falls back to the B2 copy (section 19.6).
- **Encryption and erasure.** Each campaign has its own key; every frame is encrypted with AES-GCM using the turn sequence as nonce, so frames still decrypt independently. Deleting an account deletes the key, which makes every copy unreadable at once, including backups and the second provider, with no need to find and delete each object.

Measured on public-domain novels (100-scene chapters, dictionary trained on other authors):

| Layout | Bytes per scene stored | Bytes to recall one scene |
| --- | --- | --- |
| One blob per chapter (section 19) | 858 | \~86,000 |
| Frames of 8 scenes, shared dictionary | 873 | \~6,700 |
| **One frame per turn, shared dictionary** | **913** | **\~900** |
| Frames of 8, no dictionary | 1,081 | \~8,600 |

One frame per turn stores about 6% more and transfers about 95x less per recall. A dictionary trained on the campaign's own earlier chapters was only about 1% better than the shared one, so campaigns do not train their own.

### 24.9 Client mirror

The player's perception layer lives on their device in IndexedDB: scenes they saw, journal, claims the PC holds, known map, relationship ledgers as the PC understands them.

- **Sync.** Server-authoritative and append-only. Each turn the server sends `(seq, frame, journal ops)`. The scene arrives as the same compressed frame stored in the archive, so the client decompresses with the shared dictionary it downloads once (about 110 KB). Per-turn transfer is about 1 KB of scene plus about 200 bytes of journal operations.
- **Gaps and devices.** Each device tracks its last sequence. A gap (missed message, second device, reinstall) is filled by fetching the missing frames by range read.
- **Size.** About 1.2 MB per 1,000 turns on the device.
- **Local features.** `/journal`, `/who`, `/map`, `/rumors`, the Chronicle, search over past scenes and book export run on the device with no server call and no tokens; the whole story is readable offline.
- **Privacy.** Only perception-filtered data is mirrored, so the device never holds an unlearned secret. Logging out wipes the mirror.

### 24.10 Self-tuning: recall oracle and adaptive salience

**Recall oracle.** Each night a batch job tests each active campaign with 20 questions generated from its own canon by templates (who owes whom, where two characters first met, what an NPC believes about the PC, what was promised and by whom, where an item is now). Questions are spread across age buckets (under 100 turns ago, 100–500, over 500), weighted toward high salience. Each runs through the live compiler and Haiku. The result is a **recall curve** per campaign: accuracy by age of fact, with a target of 98% in every bucket.

- A **retrieval miss** (the answer was not in the packet) raises salience for that atom kind and adds missing aliases, for that campaign.
- A **model miss** (the answer was in the packet and the model got it wrong) is not tuned per campaign; it is logged globally because it points at rendering or prompt problems.
- Cost: about $0.003 per active campaign per night at batch prices (estimate).

**Adaptive salience.** Each time an atom is packed and not cited, its usage score decays by 10%; each citation or recall adds 1. Atoms below a threshold drop one zoom level; atoms above rise one. Two safeguards stop it from forgetting things that matter: a **never-fade set** (pinned memories, open items, participants' beliefs, the mandatory set) is exempt, and 5% of faded atoms are shown as stubs anyway each scene so a returning topic can recover.

### 24.11 Worked example

Turn 812, conversation mode with Elara (NPC14) at the forge. The player types: *"You still owe me for the apprentice, remember?"*

1. Name and focus resolution: Elara is the only participant; "the apprentice" matches the stub `§k3f9q` in the cached relationship ledger.
2. Coverage contract already satisfied from the cached scene block (card, axes, open items, knowledge sheet).
3. Journal delta: the player's line (\~15 tokens) and one line marking the debt as raised (\~12 tokens).
4. The NPC voice wants the exact terms of the debt, so it calls `recall([§k3f9q], L3)` and gets the original scene's promise line (\~60 tokens).
5. It replies in character, citing `§k3f9q`; the validator checks the code was recalled this turn and that the quoted terms match.
6. Commit: one `relate` event; the client receives about 1 KB.

New input is about 90 tokens plus about 60 from the recall, over a cached prefix of about 9,000; output about 140. On Haiku that is about $0.0003 for the turn. Without Ledger-Lens the same accuracy needed the full relationship history as cards in the packet, about 2,000 tokens more.

### 24.12 Failure modes

| Failure | Detection | Response |
| --- | --- | --- |
| Model cites a code it was not shown | Shown-or-recalled rule | Reject; one revision with the real atom recalled |
| Model states history without a code | Grounding check | Attach the matching atom or strip as `not established` |
| Model needs detail but does not recall | Quote and number check; oracle | Force recall of that atom; promote its kind in pre-expansion |
| Model over-recalls | Per-turn cap | Cap reached: answer from what is packed; log for tuning |
| Recall latency on a busy turn | Timing logs | Speculative pre-expansion; recall answered from memory first |
| Rumor arrival missing, so inheritance is wrong | Player `/correct`; oracle | Correction adds the arrival row or a personal exception |
| Certificate wrong because an interaction was never recorded | Player `/correct` | Add a pre-canon or correction atom; certificate wording already scoped |
| Archive frame corrupted | Checksum on read | Read the B2 copy; re-seal the chapter |
| Client mirror out of step | Sequence gap | Fetch the missing frames by range |

### 24.13 Metrics

| Metric | Target |
| --- | --- |
| Oracle recall, every age bucket | ≥ 98% |
| Coverage contract filled before send | 100% |
| Ungrounded historical claims reaching the player | 0 |
| Recall calls per 100 turns | Tracked; rising means stubs are too thin |
| Expansion rate (stubs recalled ÷ stubs shown) | Tracked; tunes pre-expansion |
| History tokens per turn, by scene mode | Tracked against section 20 |
| Bytes transferred per archive recall | ≤ 2 KB |
| Client bytes per turn | ≤ 2 KB |

### 24.14 Where it plugs in

| Section | Change |
| --- | --- |
| 5 Knowledge | Belief storage becomes inherited layers (24.7) |
| 6.4 Recall | The packer becomes the packet compiler (24.4); the follow-up lookup becomes `recall` (24.5) |
| 6.5 Safeguards | Absence certificates and folding join the safeguards |
| 7 Turn pipeline | Proposals and assertions must cite codes (24.6) |
| 12 Memory lifecycle | Folding runs at chapter close (24.2) |
| 15 Testing | The oracle feeds the golden set; recall curve and expansion rate become tracked metrics |
| 19 Storage | Chapter archives use seekable, encrypted turn frames (24.8) |
| 20.5 Scene modes | Journal deltas replace re-rendering within a scene |
| 22 Weaknesses | The recall curve backs the memory guarantee |

### 24.15 Build order

1. **With M3 (playable loop):** atoms and codes with check characters, stub templates, the coverage contract, prove-it citations. These define the packet format, so they come first.
2. **With M4 (knowledge):** epistemic inheritance, knowledge sheets, absence certificates.
3. **With M6 (long-run memory):** folding, the recall tool with speculative pre-expansion, journal deltas.
4. **With hosted storage (section 19):** seekable encrypted frames and crypto-shredding.
5. **With the web front end:** the client mirror.
6. **Once real campaigns exist:** the recall oracle and adaptive salience.

Script: `ledgerlens_bench.py` in the scratchpad. Frame compression is measured; token savings, belief row counts and oracle cost are model estimates to replace with playtest data.

## Sources

Research cited in sections 6, 12, 15, 16, 19, 20 and 21. Vendor benchmark figures (Zep, Mem0, Letta) are self-reported; storage figures come from synthetic test runs.

- [LongMemEval](https://arxiv.org/pdf/2410.10813) · [LongMemEval follow-up, file access vs retrieval](https://arxiv.org/pdf/2605.12493) · [MemoryAgentBench](https://arxiv.org/html/2507.05257v1)
- [Zep / Graphiti temporal knowledge graph](https://arxiv.org/pdf/2501.13956) · [Mem0](https://arxiv.org/pdf/2504.19413) · [Letta memory benchmarking](https://www.letta.com/blog/benchmarking-ai-agent-memory)
- [Generative Agents](https://arxiv.org/pdf/2304.03442) · [HippoRAG](https://arxiv.org/abs/2405.14831) · [RAPTOR](https://arxiv.org/abs/2401.18059) · [GraphRAG](https://arxiv.org/abs/2404.16130)
- [Chroma context rot](https://www.trychroma.com/research/context-rot) · [Lost in the Middle](https://arxiv.org/abs/2307.03172) · [Anthropic contextual retrieval](https://www.anthropic.com/news/contextual-retrieval)
- [Elastic hybrid retrieval](https://www.elastic.co/search-labs/blog/improving-information-retrieval-elastic-stack-hybrid) · [BEIR](https://arxiv.org/abs/2104.08663) · [bge-reranker-v2-m3](https://huggingface.co/BAAI/bge-reranker-v2-m3)
- [Memory consolidation study](https://arxiv.org/abs/2605.12978) · [ConStory-Bench](https://arxiv.org/html/2603.05890) · [LoCoMo audit](https://github.com/dial481/locomo-audit)
- [Fowler, bitemporal history](https://martinfowler.com/articles/bitemporal-history.html) · [Event sourcing pitfalls](https://hapnd.pages.dev/blog/five-event-sourcing-pitfalls-that-bite-you-after-the-tutorial) · [SillyTavern World Info](https://docs.sillytavern.app/usage/core-concepts/worldinfo/)
- [SQLite FTS5](https://www.sqlite.org/fts5.html) · [sqlite-vec](https://alexgarcia.xyz/blog/2024/sqlite-vec-stable-release/index.html) · [Embedding quantization](https://huggingface.co/blog/embedding-quantization) · [GitHub repository limits](https://docs.github.com/en/repositories/creating-and-managing-repositories/repository-limits)
- Hosted storage pricing (seen 2026-10-30): [Supabase](https://supabase.com/pricing) · [Supabase backups](https://supabase.com/docs/guides/platform/backups) · [Neon](https://neon.com/pricing) · [Cloudflare R2](https://developers.cloudflare.com/r2/pricing/) · [Amazon S3](https://aws.amazon.com/s3/pricing/) · [Backblaze B2](https://www.backblaze.com/cloud-storage/pricing) · [Turso](https://turso.tech/pricing) · [D1 limits](https://developers.cloudflare.com/d1/platform/limits/) · [Durable Objects pricing](https://developers.cloudflare.com/durable-objects/platform/pricing/)
- Tenancy and tiering: [Crunchy, Postgres multi-tenancy](https://www.crunchydata.com/blog/designing-your-postgres-database-for-multi-tenancy) · [Cybertec, too many tables](https://cybertec-postgresql.com/en/too-many-tables-are-bad) · [AWS SaaS partitioning models](https://docs.aws.amazon.com/whitepapers/latest/multi-tenant-saas-storage-strategies/saas-partitioning-models.html) · [pg\_partman retention](https://www.crunchydata.com/blog/auto-archiving-and-data-retention-management-in-postgres-with-pg_partman) · [Marten archiving](https://martendb.io/events/archiving) · [Marten compaction](https://martendb.io/events/compacting) · [KurrentDB archiving](https://docs.kurrent.io/server/v25.1/features/archiving) · [Uber Kafka tiered storage](https://www.uber.com/blog/kafka-tiered-storage)
- Compression: [Postgres TOAST](https://www.postgresql.org/docs/current/storage-toast.html) · [credativ, JSONB compression tests](https://www.credativ.de/en/blog/postgresql-en/toasted-jsonb-data-in-postgresql-performance-tests-of-different-compression-algorithms/) · [zstd](https://facebook.github.io/zstd/) · [pgvector](https://github.com/pgvector/pgvector) · [Citus columnar](https://pgxn.org/dist/citus/src/backend/columnar/README.html) · [Discord message storage](https://discord.com/blog/how-discord-stores-trillions-of-messages)
- Model usage (seen 2026-11-01): [Model pricing](https://platform.claude.com/docs/en/about-claude/pricing) · [Prompt caching](https://platform.claude.com/docs/en/build-with-claude/prompt-caching) · [Batch processing](https://platform.claude.com/docs/en/build-with-claude/batch-processing)
- OOC and Wrtn (seen 2026-11-01): [Business Wire launch release](https://www.businesswire.com/news/home/20260415199414/en/Wrtn-Technologies-Unveils-its-AI-Interactive-Storytelling-Platform-OOC-The-Playable-Anime-in-North-America) · [App Store listing](https://apps.apple.com/us/app/ooc-the-playable-anime/id6761247061) · [Google Play listing](https://play.google.com/store/apps/details?id=com.newai.ooc&hl=en_US) · [ScreensDesign teardown](https://screensdesign.com/apps/ooc-the-playable-anime/) · [Woshipm analysis](https://www.woshipm.com/ai/6451807.html) · [Sacra on Wrtn](https://sacra.com/c/wrtn/) · [Series C report](https://www.digitaltoday.co.kr/en/view/96553/wrtn-raises-series-c-100-billion-won-valued-at-1-trillion) · [AppGoblin estimates](https://appgoblin.info/apps/6761247061)
- Competitor pricing: [AI Dungeon plans](https://help.aidungeon.com/faq/membership-plan-overview) · [NovelAI subscription](https://docs.novelai.net/en/subscription) · [Isekai Zero transparency](https://docs.isekaizero.ai/books/transparency/export/html) · [Janitor+ launch](https://www.usagepricing.com/blueprint/activity/janitor-ai-2026-06-24-janitor-plus-subscription-launch) · [Character.AI inference costs](https://blog.character.ai/optimizing-ai-inference-at-character-ai)
- Low-cost inference: [DeepSeek pricing](https://api-docs.deepseek.com/quick_start/pricing) · [Together pricing](https://www.together.ai/pricing) · [Creative-writing leaderboards compared](https://www.digitalapplied.com/blog/which-ai-model-writes-best-leaderboards-disagree) · [RunPod GPU pricing](https://www.runpod.io/pricing) · [Anthropic Commercial Terms](https://www.anthropic.com/legal/commercial-terms)
