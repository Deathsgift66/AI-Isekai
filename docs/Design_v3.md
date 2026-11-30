# Persistent Isekai: Design v3

> **Status: product intent (what the game is and why).** Implementation status lives in `docs/systems/STATUS.md`; mechanisms and decisions that differ from this text are recorded in `docs/systems/00_architecture.md` and the phase documents, and the code and `rules/` are authoritative. Algorithms and prompts: `Implementation_Spec.md` (see its banner for superseded parts).

Nov 1, 2026 · @Jon

The complete design after one improvement pass over every section of v2. Ideas from v2's review that earned a place are now part of their sections; the rest are listed in section 17 with the reason they wait.

## Changes from v2

| Section | What changed |
| --- | --- |
| 1 | Added a one-paragraph picture of a turn; two principles (degrade, don't stop; the player's reminders are recall failures) |
| 2 | Season pass; a public recall benchmark as a marketing asset; a clear line between measured and estimated claims |
| 3 | Novelty-proportional length and input mirroring; kill switches with defined fallbacks per subsystem |
| 4 | Default elision on cards; sensory anchors on high-salience events; habit residue as a fact kind |
| 5 | Spin tags on beliefs; corroboration; "who would know" leads |
| 6 | The unsaid channel; near-miss logging; prefix sharing across campaigns; cache keep-alive |
| 7 | Hash-chained turns; anniversaries |
| 8 | Complication ledger; NPCs learn repeated tricks |
| 9 | Return diffs; persistent weather and season; dramatic-irony planning in the Showrunner pass |
| 10 | Mood-modulated fingerprints; tension rhythm; sociolects; sense rotation |
| 11 | Anchor questions at seeding |
| 12 | Loose-threads card on leaving |
| 13 | Split-visibility frames; one encoding for storage, sync and recall |
| 14 | Updated lever list and token effects of the new controls |
| 15 | Time-machine regression on consented campaigns; human-likeness panel |
| 16 | Milestone gates updated for the new items; scope-cut list extended |
| 17 | Replaces v2's review table with the short list of ideas still deferred, and why |

## 1. Vision, principles and fixed decisions

A turn-based, words-only isekai story game in which one persistent world remembers everything the player has done, characters behave like distinct people, and choices carry real consequences, sold at a flat price far below credit-based competitors. The world lives as an append-only event log; models see only a small, verified slice of it each turn.

**A turn, as the player feels it.** They type what they do or say. Within a second the scene begins to appear, written in a voice that fits the moment and stops exactly where the next decision is theirs. Nobody speaks for them. A smith they helped three hundred turns ago mentions it, in her own words, because the engine knows she would. If they claim something that never happened, the character looks at them strangely. When they leave, the world waits.

**Goals**

- A campaign of 1,000+ turns keeps continuity without the player policing it.
- Every state change traces to an event, replays exactly, and changes only by explicit correction.
- Per-turn tokens stay bounded however long the campaign runs.
- NPC speech reads as written by a person: distinct voices, natural reference, no stock phrasing.
- The player always decides for their own character.

**Principles**

1. **Code owns truth; models own prose.** Models propose; deterministic code decides what is canon.
2. **Events are the only source of change.** Everything else is a rebuildable projection.
3. **One home per fact,** addressed by a stable code.
4. **Recall by relevance, prove by citation.** Nothing about the past reaches the player without a fact behind it.
5. **Pay for detail only when used.** Facts are shown at the smallest useful size and expanded on demand.
6. **Fail closed.** A turn that cannot validate is not saved and not shown as saved.
7. **Degrade, don't stop.** Every optional subsystem has a kill switch and a defined fallback.
8. **Every turn changes something:** state, information, a relationship or tension.
9. **A player reminding the world is a recall failure,** logged and learned from.
10. **Build the smallest loop first** and play it before scaling.

**Fixed decisions**

| Question | Decision |
| --- | --- |
| Model roles | Separate Resolver (sees truth) and Narrator / NPC voice (sees only what the PC can perceive) |
| Dice | Hidden; outcomes appear only in prose, with in-world warnings before danger |
| Death | Permadeath, with mandatory warning before lethal scenes; no undo across a death |
| Interface | Words only; no status screen, no numbers in prose |
| World time | Advances only on player input |
| World creation | Seeded from a short player brief, three anchor questions and follow-ups |
| Language | Python runner first; data, schemas and tests language-neutral for a later TypeScript port |
| Hosting | Local single-player first; hosted multi-account service as v2 of the product |

**Non-goals for launch:** multiplayer, real-time play, scene images, a user-generated catalogue, a self-trained model.

## 2. Market position, OOC and pricing

Compete with OOC on a flat price, memory that holds, and a narrator that never plays the player's character. Do not compete on images, a creator catalogue or ad spend.

**OOC at a glance.** *OOC: The Playable Anime* is the North American edition of Wrtn Technologies' Korean app Crack: a chat and interactive-novel hybrid with AI scene images, visible stats, user-created stories, and a four-layer text memory with an editable Saved Memories tab. No subscription, no ads; players buy credits (iOS about $1.39 per 1,000) and better models cost more per reply. It routes between OpenAI, Anthropic and Google models. Wrtn raised about $72M in August 2026; published revenue figures disagree by about 10x.

**What players complain about.** From OOC store reviews: credits burn fast, run out mid-story and expire; the free allowance is too small; memory is inconsistent. Across the category: ads in chat, silent model downgrades, training on player stories by default, sycophantic NPCs, repetitive phrasing, and narrators that speak or act for the player.

**Our answer**

| Their weakness | Our feature | Section |
| --- | --- | --- |
| Credits run out mid-story | Never cut mid-scene; unused turns roll over; season pass with no subscription | 12 |
| Paying to fix the AI's mistakes | Memory guarantee: confirmed memory errors are refunded | 12 |
| Forgetting and contradictions | Ledger-Lens: cited facts, nightly recall self-test, tamper-evident history | 6, 7 |
| Narrator plays your character | Agency guard enforced by code and API stop sequences | 10 |
| Same voice and phrases everywhere | Style fingerprints with mood, naming ladder, stock-phrase caps, sociolects | 10 |
| Ads, silent downgrades, default training | No ads; Standard or Premium mark on each scene; opt-in training only | 12 |

**Own the yardstick.** Publish a reproducible 300-turn recall benchmark for AI story apps (a promise at turn 10, a secret told to one character, a false rumor, a departed character, a false "remember when") with 20 questions at turns 50, 150 and 300, and report every product's score including ours. If memory is the category's deciding feature, the product that measures it in public sets the terms.

**Plans**

> **Superseded 2026-11-22 (C5, ACCT-01 to ACCT-03, `docs/systems/DECISIONS.md`):** the planned tiers are $14.99 / $19.99 / $24.99 / $49.99
> (provisional) for 1,050 / 1,600 / 2,250 / 5,500 AI turns a month, with a 30-turn trial. The table below is history.

| Plan | Price | Allowance | Models | Est. worst-case model cost |
| --- | --- | --- | --- | --- |
| Free | $0 | 20 turns a day, 1 active campaign | Haiku throughout | \~$0.90 a month |
| Adventurer | $5.99 web / $7.99 in-app | 60 turns a day fair use, 100 premium turns a month, 2 campaigns | Haiku-first, Sonnet on premium turns | \~$3.50 |
| Legend | $9.99 web / $12.99 in-app | 1,000 turns a month, Sonnet voice and narration, 5 campaigns | Sonnet voice and narration, Haiku Resolver | \~$5.30 |
| Season pass | $14.99 once | One campaign, 400 turns, Legend quality, book export; no renewal | As Legend | \~$2.20 |
| Extra turns | $1.99 per 100 | Any paid plan | Plan's model mix | \~$0.53 |

Fees assumed at about 5% on the web and 30% in app stores; sell on the web first. Model costs come from section 14.

**Measured versus estimated.** Measured: compression ratios, archive fetch sizes, graph query timings, provider prices. Estimated: OOC's cost per reply ($30–330 per 1,000 turns, derived from the Korean app's credit rates), our turn mix, token counts per call, and every cost per turn. Before final pricing: buy about $10 of OOC credits and measure, and re-run the cost model on playtest logs.

**Distribution.** Roleplay communities rather than ad spend; shareable artefacts (epitaphs, chapter recaps, exported books); referral rewards paid in turns; the public benchmark.

## 3. Architecture and turn pipeline

One runner process per active campaign owns its state in memory and calls models only for judgement and prose. A turn is a transaction: nothing is shown as final until it commits.

**Components**

| Component | Kind | Job | Fallback if switched off |
| --- | --- | --- | --- |
| Runner | Code | Orchestrates the turn, holds the campaign lease and in-memory projection | — |
| Store | Git (local) or Postgres + R2 (hosted) | Event log, records, archives | — |
| Intent parser | Rules first, Haiku fallback | Free text → `{verb, targets, method, speech, ooc}` | Model for every input |
| Router | Code | Picks scene mode, model and output budget per turn | Full mode on default model |
| Packet compiler | Code | Builds the Ledger-Lens packet (section 6) | Cards instead of stubs, no recall tool |
| Resolver | Model, sees truth | Proposes checks and consequences; calls `roll` and `recall` | — |
| Mechanics engine | Code | Rolls, costs, bounds, travel, minor combat | — |
| Scheduler | Code | Fires due events in game-time order | Events queue until re-enabled |
| Validator | Code, sampled model review | Invariants, citations, agency, style | Invariants only (never off) |
| Narrator / NPC voice | Model, sees only perception | Writes the scene or the NPC's line | — |
| Committer | Code | Stages, validates, compare-and-swap commit, delivery | — |

Every optional subsystem (inheritance, recall tool, style checks, oracle, Showrunner, letters) has a kill switch with the fallback above, so a failing feature degrades play instead of stopping it.

**Scene modes.** The router chooses one when a scene opens; most turns never touch the full pipeline.

| Mode | When | Calls | Est. $/turn |
| --- | --- | --- | --- |
| Light | Travel, list-price shopping, waiting | Code + short narration or reused travel vignette | \~$0.0003 |
| Conversation | PC and one NPC talking, no check | One NPC-voice call over a cached scene | $0.0002 Haiku / $0.003 Sonnet |
| Skirmish | Minor foes | Code resolves, short narration | $0.0002 / $0.0026 |
| Full | Groups, named foes, hidden stakes | Resolver + Narrator | $0.0012 / $0.0084 |
| Hard | Lethal, secret reveals, thread climaxes | Full pipeline on Sonnet | \~$0.021 |

Conversation mode exits to Full for one turn on persuasion, deception or intimidation, a request for a guarded secret, a physical action, or a third character arriving.

**Output budget per turn.** The router sets `max_tokens` from two signals rather than a fixed scene-type length. **Novelty:** how much the turn changed (state changes, new facts, new entities, a check resolved). A quiet beat gets two sentences; a revelation gets room. **Mirroring:** the player's own recent input length and density; terse players get terse scenes. Scene-type targets remain as ceilings. This is the largest remaining lever on output tokens, which cost five times input, and it also matches how people pace a conversation.

**Full-mode turn**

1. **Intake:** request ID and base revision; duplicate IDs return the stored scene.
2. **Parse intent;** ask one clarifying question only if a misreading would matter. Risky or lethal attempts show a one-tap *You will attempt…* confirmation.
3. **Fire due scheduled events;** an interrupt shortens the action.
4. **Compile the packet** (section 6.4) and set the output budget.
5. **Resolve:** the Resolver commits to checks, difficulty and modifier sources, then calls `roll`; code rolls and returns only the band; the Resolver writes that band's outcome with cited facts. Up to two `recall` calls.
6. **Mechanics** apply costs and bounds; an illegal action becomes a failed attempt.
7. **Validate state:** invariants, citations, replay of the staged events.
8. **Perception filter** strips everything the PC cannot know.
9. **Narrate** in tagged segments ending at the `stop_at` beat (API stop sequence).
10. **Validate prose:** agency, assertions, naming, style and fingerprint checks; repair the span or regenerate once.
11. **Commit** in a worktree or transaction, extend the turn hash chain, compare-and-swap the campaign head; a moved head aborts with nothing written.
12. **Deliver:** prose streams marked pending and turns final on commit.

**Reliability.** Rolls are seeded from campaign, request and check index, so retries reproduce them. A response cut off by `max_tokens` is resumed or trimmed and never charged. The ledger maps request IDs to committed scenes, so a crash between commit and delivery replays the stored scene.

## 4. Canon: event log, time, atoms and data model

The event log is canonical for every mechanical fact. Records are projections that replay must reproduce exactly; anything replay cannot produce is a bug.

**Data classes**

| Class | Examples | Changed by | Rebuildable |
| --- | --- | --- | --- |
| Mechanical state | Location, HP, coin, owners, statuses, relationship axes, beliefs | Typed event `changes` | Yes, exactly |
| Authored prose | Backstory, voice, descriptions | `author` / `develop` events (patches when under half changes) | Yes |
| Derived views | Indexes, ledgers, presence, digests | Projector and indexer | Yes (digests regenerated) |

**Atoms and codes.** Every fact, edge, belief, claim, event and open item is an atom with a code: four base32 characters from a per-campaign counter plus a Luhn mod-32 check character (`§k3f9q`). Changed facts get new codes that point at the ones they supersede, so past and present are each citable. Single-valued attributes record their competitors for one-lookup contradiction checks. Full specification in section 6.2.

**Bitemporal time.** Every atom has `valid_from`/`valid_to` in game minutes and `rec_from`/`rec_to` in event sequence. Game time is integer minutes since the campaign epoch, rendered through `calendar.json`; the model never computes dates. Every action has a duration set by the mechanics engine. Weather and season are small persistent state advanced by the calendar, so atmosphere stays continuous across scenes.

**Event contract.** A closed set of event kinds (`move, transfer, consume, damage, heal, learn, tell, relate, promise, fulfil, break_promise, create_entity, author, develop, status_change, thread_update, schedule, cancel_schedule, roll, time_pass, correction`), each with a schema, a projector and tests. Each change is `{entity, path, op, before, after}`; the projector applies it only if `before` matches, so stale or replayed writes fail loudly. Every event records `rules_version` and `recorded_at`, so replay uses the rules each event was resolved under. Each committed turn also extends a hash chain over its events and scene, so the story is tamper-evident: corrections are visible by design and the player can verify nothing was silently rewritten.

**Sensory anchors.** Each event with salience 3 or higher stores one concrete sensory detail from its scene (burnt honey, a cracked bell, rain on slate), about 20 bytes. Callbacks use the anchor instead of a summary, which is how human memory surfaces: "it smells like that night".

**Core records**

| Record | Key fields |
| --- | --- |
| Player | Location, time, resources, inventory, conditions, abilities, reputation, origin profile, pinned memories, goals, anchor answers |
| NPC | Tier (major / named / extra), status, location, routine, faction, goals with current step, relationship axes, voice card with fingerprint, mood and whitelist, psychology, secrets with reveal conditions, habits |
| Location | Parent, exits, access, hours, place memory (events here), last PC visit |
| Item | Owner, condition, provenance chain, tags |
| Thread | Status, stakes, participants, deadline, clock, heat, visibility |
| Claim | Statement, truth, sensitivity, distorted variants, corroboration count |
| Open item | Promise, debt, deadline, plant, complication; holder, counterparty, trigger, exact wording |

**Default elision.** Each record type has defaults (alive, unhurt, at home, neutral stance) cached once in the static block. Cards render only fields that differ from defaults, so most fields on most cards cost nothing.

**Relationships have five axes:** affection, trust, respect, fear and resentment, each −3 to +3 and changed only by events with reasons. Recovery per event is capped below the size of the original drop, so one apology does not erase a betrayal. Each axis keeps the events that contributed most, so NPCs can name their reasons.

**NPC psychology** (major NPCs): ranked values, contradictions, how emotion shows or is suppressed and before whom, behaviour by social role, fears, active plan, 1–3 secrets with reveal conditions, and **habits**: lasting small changes left by significant events ("keeps a bucket of water by the forge since the fire"), stored as facts and shown in later scenes.

**Folding.** At chapter close, repeated low-salience events between the same parties fold into one counted atom ("bought bread ×14, days 3–90, 42 copper"). Originals stay archived.

**Tiers of NPC.** Majors get full profiles and routines; named NPCs get profiles; extras are one-line rows promoted when named twice, given a relationship or obligation, or joining a thread. Promotion builds the profile from every scene the extra appeared in.

## 5. Knowledge: claims, beliefs, inheritance and rumors

Knowledge is stored as **claims** with world truth kept separate from who believes them. This lets the engine represent lies, rumors, secrets, slanted memories and dramatic irony without a model tracking them in its head.

**Claims.** A claim has a statement, its truth (true, false, partial), sensitivity (public, local, private, secret), the atoms it is about, distorted variants that arise as it spreads, and a corroboration count per holder.

**Routes of learning.** A character gains a claim only through an event naming the route: witnessed, told by, read, overheard, inferred from held claims, or rumor (with hop count). `knows` requires truth and a direct route; anything secondhand caps at `believes`; inferences start at `suspects`.

**Corroboration.** Confidence in a secondhand claim rises when it arrives from independent sources and falls with each hop from a single source. Repeated hearsay convinces; one source does not. Confidence is recomputed from the routes, not stored by hand.

**Spin tags.** Each personal belief about an event carries a one-byte slant: neutral, self-serving, fearful, bitter, romanticised, guilty. Canon stays exact; the NPC voice retells the event through its slant, so two witnesses to the same fight describe it differently without the engine storing alternate histories. Slant is set at the learning event from the character's psychology and relationship axes.

**Epistemic inheritance.** `knows(npc, claim, t)` is answered by layers; the first match wins.

| Layer | Source | Stance |
| --- | --- | --- |
| 1 Personal | Witnessed, told, read, inferred; explicit exceptions ("away at sea", "refuses to believe it") | As recorded, with slant |
| 2 Household and faction | Shared under the group's policy, after its delay | `believes` |
| 3 Place | Public and local claims that reached the NPC's city by `t` (one arrival row per city per claim) | `heard`, with that city's variant |
| 4 None |  | Unknown |

Overrides run both ways: a witness beats a rumor, a personal `doubts` beats group belief, and NPCs flagged `isolated` skip the place layer. At scene start the compiler materializes a **knowledge sheet** for each participant over the scene's topics and caches it. In an illustrative campaign (400 NPCs, 3,000 claims) this needs about 9,000 rows instead of about 254,000, and a rumor reaching a city updates one row.

**"Who would know?"** When the player wonders about something (`/ask who knows about the seal`, or an intent that seeks information), the inheritance index lists reachable characters who hold the claim, ranked by access and stance, and offers them as leads. Investigation gameplay comes from the index at zero tokens.

**Rumor propagation.** On time advance, public and local claims spread along routes at no more than travel speed plus dwell time, at each city's gossip rate. Each hop may attach a distorted variant linked by `derived_from`, so several versions of a story coexist. Secret claims never spread by gossip; they move only by explicit `tell` events or a faction leak roll whose chance rises with the number of holders.

**Player knowledge.** The PC's claims and read lore form `player/known`, which drives the journal and the perception filter. NPC dialogue may assert anything the NPC holds, including falsehoods, through its slant.

**Players can start rumors.** A deliberate rumor is a claim the PC seeds in a place; it spreads and distorts by the same rules and can return in unexpected forms.

## 6. Memory and recall: Ledger-Lens

Ledger-Lens sits between canon and the model. Every fact is addressable by code, shown at the smallest useful size, expandable on demand, and nothing about the past reaches the player unless it cites a fact the model was shown. Research behind this: irrelevant context lowers accuracy (one distractor drops accuracy below baseline across 18 models; focused 300-token inputs beat a 113k-token history), and structured, timestamped memory beats summary memory on knowledge updates and temporal questions.

### 6.1 Guarantees

| # | Guarantee | Mechanism |
| --- | --- | --- |
| G1 Complete | Every binding fact is in the packet; every other fact is at most one `recall` away | Coverage contract, zoom levels |
| G2 Grounded | No ungrounded history reaches the player | Prove-it citations, absence certificates |
| G3 Lean | Per-turn new input is about the size of what changed | Stubs, journal deltas, default elision, adaptive salience |
| G4 Light | Storage grows with what is unique; one past turn costs about one turn's bytes to fetch | Inheritance, folding, seekable frames, client mirror |

### 6.2 Atoms and codes

Codes (`§k3f9q`) carry a check character that catches typos and inventions before lookup. A cited code is valid only if it was shown in this turn's packet or returned by `recall` this turn. Supersession chains keep past facts citable; competitor lists make contradiction checks one lookup.

### 6.3 Zoom levels

| Level | Built by | Example | Tokens |
| --- | --- | --- | --- |
| L0 gist | Chapter digest | `ch3: fire at the forge; seal discovered` | 8–10 per chapter |
| L1 stub | Code template | `§k3f9q d212 PC rescued apprentice of NPC14 · burnt honey` | \~14 |
| L2 card | Code template, defaults elided | Non-default status, relationship axes, 3–5 lines | \~60–90 |
| L3 full | Stored text | The scene as shown, or the full record | 300–700 |

L0–L2 are built by code from atom fields, so they are free and cannot drift from canon. A stub carries the event's sensory anchor when it has one.

### 6.4 Packet compiler

1. **Resolve references:** names through the alias table (scoped current city, region, global), pronouns through the focus stack, descriptions through the descriptor index; time phrases to game-time ranges.
2. **Near-miss check:** if the player's input restates a fact the world already holds, log a near-miss against that atom and raise its salience; the player's reminders are the earliest signal of a recall gap.
3. **Coverage contract:** per participant, identity card, relationship axes, open items, last meeting, knowledge sheet and current mood; for the location, state, occupants and a return diff if the PC has been away (section 9); for the PC, state, pinned memories and goals. Every slot is filled or marked `none` before sending.
4. **Bounded expansion:** whitelisted edge types at depth 1, depth 2 only via events or threads, fan-out capped at 8, hubs restricted to edges back into the seed set. (Measured: depth 2 at 0.14 ms median on 1M edges; depth 4 at 309 ms.)
5. **History:** postings for each seed entity: open-item and high-salience events, the last three interactions with the PC, events inside any resolved time range, plus one callback candidate per session.
6. **Text fill:** FTS5 over names, aliases and descriptions; vectors deferred until misses justify them.
7. **Score, floor, stop:** relevance, salience, thread heat, unresolved, mention and recency; items below the floor are dropped and the budget is never padded.
8. **Render:** stubs by default, cards for the top few, speculative pre-expansion for items this campaign usually recalls in this kind of scene.
9. **Order:** binding facts first, scene and input last; history between, grouped `NOW` and `PAST` with game dates.
10. **Journal deltas:** within a scene, only `Δ`, `+` and `−` lines against the cached base; recompile at scene change or past about 400 delta tokens.

The manifest of what was packed is kept as 8-byte rows for the open chapter and recomputed on demand afterwards, since compilation is deterministic.

### 6.5 Recall tool

`recall(codes[], level)` returns L2 or L3 from memory, the hot database or an archive range read. Resolver: two calls per turn; NPC voice in conversation: one. Exact quotes and numbers require recalling the source atom first. Calls are logged to tune pre-expansion and salience.

### 6.6 Grounding

- **Prove-it citations:** every historical statement in proposals and assertions carries a code; uncited claims are matched or stripped as `not established`.
- **Absence certificates:** proven negatives (never met, never visited, never told) generated when input or a proposal presupposes shared history; scoped "since arrival"; seeded backstory is pre-canon at sequence 0; the player owns claims about the PC's life before arrival. The NPC reacts to a false memory as a person would.

### 6.7 The unsaid channel

The NPC voice may return, beside its spoken line, a short private note of what the character thought and chose not to say ("wanted to warn them about Bren; didn't"). It is stored as a private claim with the NPC as holder and the scene as source, never shown to the player, and surfaces only through later play: a confession, a slip, a letter. Subtext gains memory, and reveals pay off things the player sensed but never saw stated. About 30 output tokens when used; the voice is told to use it rarely.

### 6.8 Accuracy safeguards

| Gap | Safeguard |
| --- | --- |
| Narration invents details | **Detail canonization:** up to 8 new concrete details per scene about persistent entities, checked against existing facts and committed; incidental description is not canonized |
| Indirect references | Focus stack and descriptor index |
| Resolver involves an unloaded entity | Two-pass: fetch, validate, one revision |
| Past mistaken for present | `NOW` / `PAST` grouping; superseded digest lines dropped |
| Importance misjudged early | Retroactive salience when later events cite, pay off or correct an earlier one; near-miss logging |
| Archived history unsearchable | Full entity-to-event postings kept forever (about 0.94 bytes per link, measured) |

### 6.9 Self-tuning

- **Recall oracle:** nightly, 20 questions per active campaign generated from its canon across age buckets, run through the live compiler and Haiku. Output: a recall curve by age, target 98% in every bucket. Retrieval misses tune that campaign; model misses are logged globally. About $0.003 per campaign per night (estimate).
- **Adaptive salience:** unused packed atoms decay 10% per appearance; citations, recalls and near-misses add 1; crossing thresholds moves zoom level. Pinned items, open items, participants' beliefs and the mandatory set never fade; 5% of faded atoms are shown each scene so returning topics recover.
- **Pinned memories:** the player pins up to 10 things the world must never forget.

### 6.10 Worked example

Turn 812, conversation with Elara. The player says she still owes them for the apprentice. The compiler logs a near-miss only if the debt was absent from the ledger; here the stub `§k3f9q` is present. The NPC voice recalls it at L3 for the exact terms, replies citing it, and the validator confirms the code was recalled this turn. New input about 150 tokens over a 9,000-token cached prefix, output about 140: about $0.0003 on Haiku. The same accuracy without Ledger-Lens needed about 2,000 more tokens of history.

## 7. Memory lifecycle, corrections and chapters

Nothing is deleted from the log; what changes over time is how much of it is rendered. Summaries are caches built from evidence, never from earlier summaries.

**Salience.** Each event gets 0–5 at commit: code sets a floor by kind (deaths, promises, betrayals, first meetings, ability changes start at 4; purchases and small talk at 0–1), and the Resolver may raise it by one with a reason. Later events, citations, recalls and player near-misses can raise it retroactively.

**Digests.** Session recap (rolling, about 300 words), chapter summary (about 600), campaign recap (about 800) and each NPC's memory section are regenerated from events and the projection for their range. Every sentence cites event codes, citations are checked after generation, and a correction touching a covered event marks the digest stale. Chapter summaries and NPC impressions run on the Batch API.

**NPC impressions.** When an NPC's summed salience since its last update passes a threshold, a short list of impressions ("thinks the PC is hiding something") is regenerated, each citing events and stored as claims with the NPC as holder.

**Anniversaries.** The calendar watches for in-game anniversaries of salience 4–5 events. Characters tied to them may mark the day in a small way the Resolver is told about: a closed shop, a toast, a short temper. History feels lived in, and the trigger is a date lookup.

**Chapters.** A chapter closes on player command, a major thread resolution, or every 150 turns. Closing folds low-salience repeats, writes digests, runs the plant review and the Showrunner pass (section 9), shows the player a **canon review** (new facts canonized this chapter, any of which can be flagged before sealing), writes a checkpoint, and seals the chapter's archive (section 13).

**Corrections, retcons and branches**

| Operation | When | Mechanism |
| --- | --- | --- |
| Correction | A record disagrees with what happened | `correction` event; projector reapplies; dependency scan of later events |
| Retcon | Player wants a past fact changed | `author` event at current sequence with `retcon: true`; affected scenes listed |
| Renarrate | Player wants different prose for the same outcome | New prose, no state change; allowed under permadeath |
| Branch | Development only | New branch from a chosen commit; blocked across a death in play |

The dependency scan lists every later event that read or changed the corrected atom, using postings and manifests; contradictions go to the player for a decision. Where it fits, a fixed continuity error is voiced in the world ("you misremember; it was the eastern gate"). Because turns are hash-chained, a correction is always a visible new link, never a silent rewrite.

**Integrity at session start.** `doctor` verifies the head's replay hash and chain against the latest checkpoint, delivers any committed-but-undelivered scene, checks index generations, and reports unsynced commits.

## 8. Mechanics and isekai rules

Mechanics stay light: one hidden roll, explicit resources, hard ability limits. Their job is to make costs real and stop the model granting whatever the player wants.

**Resolution.** 2d6 + modifier against a ladder (easy 6, standard 8, hard 10, extreme 12; trivial actions do not roll). Two or more over is success, within one is success at a cost, two or more under is failure. Modifiers come only from listed sources (skill, ability, item tag, claim-based leverage, condition), each capped at ±2, total ±4. The Resolver commits to difficulty and sources before calling `roll`.

**Complication ledger.** A success at a cost rarely takes its price on the spot. Instead it writes a deferred complication: an open item with a trigger (returning to a place, meeting a person, a date, a faction clock segment) and a sketch of the cost. The scheduler fires it when the trigger comes. Consequences return later, the way stories work, using machinery that already exists.

**NPCs learn your tricks.** The same approach used on the same character (bluff, bribe, flattery, the same lie) raises its difficulty by one step per prior use, counted from postings. Repetition stops working on people who remember.

**Hidden dice, fair warnings.** Numbers never appear in prose. Danger is signalled in the world: omens, an NPC's warning, the look of a lock, the PC's own sense of risk. A lethal scene must be signalled before it begins.

> **Superseded 2026-11-22 (C3, MORT-01, `docs/systems/DECISIONS.md`):** a confirmed-risk death under standard mortality passes the
> campaign to an established heir with an epilogue for the dead PC; with no eligible heir, an epilogue and a read-only campaign. The
> text below is history.

**Permadeath.** At 0 HP the PC is dying; a further failure in a lethal scene or no aid within the dying window kills them. The Resolver may kill the PC only in a scene already flagged lethal. Death ends the branch: an epilogue is written, the campaign becomes read-only and exportable, and undo cannot cross it. Serious failures short of death leave **scars and lasting injuries** that persist as canonized details and occasionally matter.

**Resources**

| Resource | Notes |
| --- | --- |
| HP | 0 = dying |
| Stamina (0–10) | Exertion; recovers with rest and sleep |
| Ability charges | Per ability |
| Coin | Item-type stacks; economy table with regional and scarcity modifiers |
| Reputation (−3 to +3 per faction) | Drives prices, access, default NPC stance |

**Abilities** declare cost, cooldown, range, targets, scaling and a `cannot` list of hard limits. Growth comes only through `develop` events tied to use, training or milestones, with a per-chapter cap.

**Travel** follows a weighted route graph (distance, terrain, mode, hours, danger, tolls). Long journeys check encounters per danger segment and run the scheduler at each leg so deadlines can interrupt. Each route keeps a few **travel vignettes** generated once and reused with variable slots (weather, season, companions), so routine travel costs almost nothing.

**Isekai rules**

- **Outsider knowledge is real but not free:** applying it needs materials, time and a feasibility check against the world's tech level. Success can create new goods that spread through the economy, get copied by rivals and draw faction interest.
- **Anachronisms are noticed:** public use of outsider ideas creates claims about the PC that spread like any rumor.
- **The arrival secret** is a claim with holders like any other; revealing it is the player's choice.
- **Origin profile:** the Validator rejects skills the PC's origin and training cannot support.
- **No status screen:** the PC learns their condition through the body and the world.

## 9. World simulation

The world advances only when game time advances, in strict chronological order, through mechanisms of increasing cost.

| Mechanism | Cost | What it does |
| --- | --- | --- |
| Routines | Code | Weekly schedules for major NPCs; presence at any time is computed, not stored |
| Calendar events | Code | Festivals, market days, taxes, moon phases, weather and season, anniversaries |
| Scheduled events | Code | Fire when due, with prerequisites, cancel conditions and an interruptible flag; complications live here |
| Faction clocks | Code + batch | 1–3 clocks per faction (4–8 segments); ticks roll on interval; outcomes become canon |
| Showrunner pass | Batch, about $0.05 per chapter | At chapter close: reviews threads, plants, clocks and pacing; advances distant factions; plans dramatic irony (below); leaves suggestions for the next chapter |
| Materialization | Model, once per visit | On return after a long absence: a bounded list of local changes, each citing a cause or marked low-impact drift |

**Return diffs.** Every location records the PC's last visit. On return, the compiler builds a short "since you left" list from events there in the gap (a death, a new owner, a repaired roof) at about 40 tokens with no model call. Places visibly change between visits; the Narrator weaves the diff into the arrival.

**Dramatic irony.** The Showrunner queries the knowledge index for gaps: claims the player holds that a character does not, and the reverse. It proposes scenes that use the gap (the player watching a friend trust a traitor; a character acting on a rumor the player knows is false) as suggestions, never forced beats.

**No contradiction backwards.** Materialized changes cannot alter anything the PC observed after the change's proposed time; the Validator checks postings for PC observations in that window.

**Simulation tiers.** Scene participants get full resolution; majors with active threads and factions with clocks get routines, schedules and clocks; everyone else stays frozen until materialized.

**The world waits.** Because time moves only on player input, a player who returns after a month finds the world where they left it, with a recap.

**Visible life.** A weekly town-crier sheet (`/news`) summarizes public events and rumor arrivals from canon (Haiku, about $0.0005), and NPCs who have reason to write send letters between sessions (section 12).

## 10. Narration quality: agency, dialogue, naming and style

Every rule here is enforced by output structure and code after generation, not left to the prompt. A scene that breaks one is repaired at the offending span or regenerated once before the player sees it.

### 10.1 Player agency guard

| Failure | Enforcement |
| --- | --- |
| Speaking for the PC | No PC-speech channel exists; any quoted line attributed to the PC that is not the player's own words fails |
| Acting for the PC | PC actions must match the parsed intent; involuntary consequences only when the outcome lists them |
| Deciding the PC's mind | No PC emotions, decisions or opinions unless the player sets `inner_voice: light`; sensations allowed |
| Playing past the decision | Last segment must be the `stop_at` beat; a stop marker is sent as an API stop sequence; `max_tokens` from the output budget |
| NPCs taking over | One meaningful action per NPC per turn; fights one exchange per turn |
| Skipping time | Nothing outside the resolved time window |

Narration comes back as tagged segments (`narration`, `npc_speech` with speaker, `pc_action` with the intent it echoes, `consequence`, optional `unsaid`) that the runner renders into prose. A regex screen catches untagged slips ("you say", "you agree", "you decide", "you feel"). A run-on scene is truncated to its last valid beat at no cost. Target: fewer than 1 in 200 shown scenes with a violation. Players control `/pace`, `/renarrate` and `/ooc that was my character`.

### 10.2 Dialogue quality

- **Natural speech:** answer the question first; one-word and broken replies are fine; no default closing question, moral or cliffhanger; long speeches only with a reason.
- **Dialogue acts and loops:** each reply is tagged (answer, deflect, refuse, joke, reveal, threaten, negotiate, decide, small talk). Three of the same act on one topic with no new fact forces a change: decide, refuse outright, leave or reveal.
- **No echoing:** a reply sharing more than 40% of the player's content words is rejected.
- **Repetition by speaker,** in four kinds: wording, structure, meaning, gesture. Wording and gesture are checked by code every turn; structure and meaning by sampled review.
- **Whitelist habits:** catchphrases and tics on a voice card are exempt, so characters keep their voice.
- **Sociolects:** seeding generates 10–20 words of slang, greetings, oaths and idioms per culture or city, with usage rates. Residents use them; travellers notice them. Places sound different without extra prompt text per scene.

### 10.3 Naming and reference

- **Reference sheet** per scene: full name, short name, pronouns, two epithets, about 15 tokens per entity, cached.
- **Focus tracking** tells the Narrator what each pronoun currently points at; a pronoun is safe when only one recent entity matches.
- **Ladder:** full name at first mention, then pronoun when safe, short name when two same-pronoun characters share the scene, an epithet now and then. Full name again only for ambiguity, a new arrival or emphasis.
- **Names in dialogue:** at most one direct address per five lines, and only for characters whose voice card says they use names.
- **Code fixes:** a second full name is shortened automatically; a short name used more than twice in a paragraph while the pronoun is safe is repaired; a name and pronoun for the same character in one sentence is always repaired. Unnamed characters stay described until the PC learns their name.

### 10.4 Style controls

| Kind | Examples | Cap |
| --- | --- | --- |
| Stock phrases | "a testament to", "the air thick with", "couldn't help but", "barely above a whisper" | Once per 20 scenes each |
| Over-signalled emotion | "eyes sparkling with mischief", "a hint of a smile" | Once per 10 scenes |
| Sentence shapes | Same paragraph opener; "did X, doing Y" tails; triplets for rhythm | Half of paragraphs at most; tails ≤ 2 per scene |
| Punctuation | Dashes as connectors; rhetorical questions in narration | Dashes ≤ 2 per scene; none |
| Closing beats | Meaningful look, lingering silence, question | Flag 3 identical endings in a row |
| Senses | Sight-only description | Code tracks which senses the last five scenes used and asks for a neglected one (smell, touch, temperature, sound) |

**Style fingerprints with mood.** Each voice card and the narration voice carry a numeric profile: sentence length, contraction rate, question rate, formality, name use, swearing, favourite openers. Each NPC also has a short-term **mood** (anger, fear, warmth, grief) set by recent events and decaying over game hours; mood shifts the fingerprint targets (shorter sentences when angry, more questions when anxious, fewer contractions when formal fear sets in). Code measures every reply against the mood-adjusted profile; a reply far outside is repaired. Emotion shows in how a character speaks, and code can check it.

**Tension rhythm.** The scene's tension level (from stakes, hostility, time pressure) sets narration sentence-length targets: long and loose when calm, short and plain when danger rises. Measured, not hoped for.

**Exemplars.** Two or three cached exemplar scenes written to the target standard teach more than rules. The API offers no repetition penalty, so code does the enforcing. Expected effect of the naming and style controls together: narration and dialogue output 10–20% shorter with no loss of content.

## 11. Narrative direction and seeding

Story quality comes from tracked structures the Resolver reads, not from asking a model to be interesting. None of them forces outcomes; the player's intent always wins.

**Thread heat.** Each thread has heat 0–5 that rises with clock ticks, nearing deadlines and player attention, and decays when ignored. The Resolver sees the top three and may surface at most one unprompted hook per scene.

**Foreshadowing ledger.** Deliberate plants are recorded with status (planted, reinforced, paid, abandoned); payoffs cite them; the Showrunner flags plants left too long.

**Scene mix.** The last 20 scenes by type (action, social, exploration, downtime, travel, revelation); a soft nudge when one type dominates or quiet scenes vanish.

**NPC agency.** Each major NPC pursues 1–3 goals and may refuse, lie, bargain, leave or act first. Lies are `tell` events of claims marked false in the private layer, told through the NPC's slant.

**Mysteries use the three-clue rule.** The solution is authored first; every conclusion gets at least three clue claims placed in different locations or characters, so mysteries stay solvable. "Who would know?" (section 5) is how players find the holders.

**Player goals.** "I want" statements in plain words ("find my sister") become personal threads with stakes.

**Anti-patterns flagged:** success rate over 80% in the last 30 checks; five action scenes in a row; a relationship only ever rising; plants unreinforced past 100 turns; a new entity solving a crisis the turn it appears.

**Seeding.** The player describes the game they want in a few sentences (tone, genre, protagonist, themes in and out), answers three **anchor questions** (who you left behind, what you regret, what you want here), and sets lines and veils. The anchors become the PC's first personal threads and the first plants. Follow-up questions fill only gaps that change the world. Generation order: world rules and forbidden list; calendar with weather and seasons; procedural region map and culture name generators and sociolects (code); one region and starting city with 6–10 locations; 8–12 NPCs (3 major, each with secrets, reveal conditions and a fingerprint); 2 factions with clocks; 3 threads (personal, local, regional). The player sees a spoiler-free summary and can reroll parts. The brief and anchors stay in the cached prefix. Seeding runs on Opus; it happens once.

## 12. Player experience and fairness

The interface is plain text in, scene out, with commands that never consume game time and mostly run on the player's device.

**Commands**

| Command | Effect | Runs |
| --- | --- | --- |
| `/journal`, `/who`, `/map`, `/rumors`, `/threads`, `/recap` | What the PC knows, from the local mirror | Device |
| `/status` | Condition in words ("lightly wounded, tired, about a day's wages") | Device |
| `/ask who knows about …` | Leads from the knowledge index | Server, no model |
| `/pin` | Pin a memory the world must never forget (up to 10) | Server, no model |
| `/pace`, `/renarrate`, `/ooc that was my character` | Agency and pacing controls | Server |
| `/correct` | Flag a continuity error; confirmed errors are refunded | Server |
| `/xcard` | Re-narrate the last scene without the content; state untouched | Server |
| `/wait`, `/chapter`, `/news` | Pass time, close a chapter, read the town crier | Server |
| `/verify` | Show the turn hash chain and confirm nothing was rewritten | Device |

Quoted text is the PC's speech, delivered verbatim; unquoted text is action. Risky or lethal attempts get a one-tap confirmation.

**Leaving and returning.** On leaving, a **loose-threads card** lists open promises, threats and debts from open items (forward-looking, where recaps look back). On returning, a short "Previously…" from digests, then any letters that arrived.

**Fairness promises**

- **Never cut mid-scene:** when daily turns run out, the scene finishes on up to 10 grace turns and ends at a natural rest point.
- **Turns roll over** for up to one month's allowance; the season pass has no clock at all.
- **Memory guarantee:** a confirmed memory error refunds the turn (monthly cap) and becomes a test case; each campaign's recall score is visible.
- **No ads, no training on player campaigns without opt-in, and a Standard or Premium mark on each scene,** with model changes in a public changelog.
- **Your story as a book:** export any campaign as EPUB or PDF.
- **Stable content policy:** lines and veils set at seeding; mature themes within app-store rules and provider policies, behind age verification on the web.

**Retention without loot boxes.** Letters between sessions from NPCs who have reason to write, built only from canon (batch Haiku, about $0.0005 each, stop after two unanswered); players can reply, and the reply resolves as an asynchronous turn. Anniversaries and return diffs make time away visible. Optional 15-minute session arcs ending on a decision. Free read-aloud through the browser's built-in speech. When a PC dies, an opt-in moderated legend card that friends can import as a rumor, grave or song in their own worlds.

## 13. Storage: local, hosted, archives and lifecycle

The database holds only what active players need; everything else is archived per turn, compressed and encrypted, so database size tracks concurrent players, not total history. One encoding serves storage, sync and recall.

**Layers**

| Layer | Contents | Local | Hosted | Authoritative |
| --- | --- | --- | --- | --- |
| Canon | Events, scenes, authored prose | Git: open chapter file per event; closed chapter as frames | Postgres (open chapter) + R2 frames | Yes |
| State | Current projection | Records in git + SQLite | Postgres, shared tables keyed by campaign | Derived |
| Indexes | Atoms, aliases, postings, edges, beliefs, FTS | `.cache/memory.db`, gitignored | Postgres, hot and warm only | No |
| Digests | Recaps, summaries, impressions | Git, with `covers` and `stale` | Postgres | No |
| Mirror | PC-visible view | — | Player's device | No |

**Split-visibility turn frames.** Each closed turn becomes two zstd frames with the shared dictionary: a **public frame** (the scene as the player saw it, journal operations) and a **private frame** (events, secrets, unsaid notes, Resolver outputs). Both are encrypted with the campaign key (AES-GCM, sequence and frame kind as nonce). The public frame is byte-identical in the archive and on the player's device, so a turn is encoded once; the device reads public frames straight from storage through short-lived signed URLs, and private frames never leave the server. An index of 10 bytes per frame (offset, length, checksum) stays hot. One archived turn is one range read of about 900 bytes.

| Layout (measured on public-domain novels) | Bytes per scene stored | Bytes to fetch one scene |
| --- | --- | --- |
| One blob per chapter | 858 | \~86,000 |
| **One frame per turn, shared dictionary** | **913** | **\~900** |
| Frames of 8, no dictionary | 1,081 | \~8,600 |

**What each turn costs to keep.** Scene about 805–1,070 bytes compressed, events about 57 bytes each in column order (versus 516 raw), postings under 1 byte per link, sensory anchors about 20 bytes per high-salience event. A sealed turn is about 1.3 KB against about 6 KB naive. Manifests are recomputed, model transcripts kept 7 days only, prose edits stored as diffs.

**Hosted backend.** One shared Postgres (campaign ID leading every key, hash-partitioned) for hot data; Cloudflare R2 for frames with a second copy on Backblaze B2. Schema- or database-per-account was rejected (catalog bloat at tens of thousands); per-campaign SQLite is the alternative if fleet migrations become acceptable. S3 Infrequent Access is avoided for small objects (128 KB minimum billing).

**Lifecycle**

1. **Active:** open chapter in Postgres, one row per turn (rows under about 2 KB are never compressed by Postgres, so per-event rows would stay uncompressed).
2. **Chapter close:** write frames, verify checksums by reading back, write the warm index (digest, salience ≥ 3 event rows, all postings, keywords), then delete hot rows; idempotent.
3. **Dormant at 30 days:** hibernate the whole campaign to R2, leaving a \~1 KB row; rehydrate in seconds on login.
4. **180 days:** R2 Infrequent Access.
5. **Death:** read-only and hibernated at once; still readable and exportable.
6. **Account deletion:** delete the campaign key; every copy, including backups and the second provider, becomes unreadable at once.

**Estimates** (20% active, 1,000-turn average, storage only):

| Accounts | Postgres | R2 | Storage $/month |
| --- | --- | --- | --- |
| 10,000 | \~4 GB | \~13 GB | \~$0.05 |
| 50,000 | \~20 GB | \~65 GB | \~$2.30 |
| 100,000 | \~40 GB | \~130 GB | \~$5.80 |

Compute and plan fees dominate the all-in total (roughly $250 a month at 100,000 accounts). Backups: open-chapter journal to R2 every 10 turns and a nightly logical dump; point-in-time recovery deferred.

**Quotas.** Active and total campaigns per plan, input length caps, a hard 600-word scene cap, hot size per campaign (4 MB free, 8 MB paid, then forced chapter close), and a nightly report of the largest campaigns.

## 14. Model usage, cost and latency

Model calls are nearly all of the running cost. Prices (Anthropic, November 2026, $ per million tokens, input / output / cache read): Opus 5.5 $4 / $20 / $0.20; Sonnet 5.5 $2 / $10 / $0.10; Haiku 5.5 $0.10 / $0.50 / $0.01. Cache writes cost 1.25x input; Batch API is 50% off and stacks with caching.

**Stacks** (scene-mode mix assumed: 25% light, 40% conversation, 10% skirmish, 20% full, 5% hard)

| Stack | Est. $/turn | Per 1,000 turns | Used for |
| --- | --- | --- | --- |
| Haiku everywhere, Sonnet on hard turns | $0.0015 | $1.54 | Free, Adventurer |
| Haiku conversation and Resolver, Sonnet narration | $0.0032 | $3.21 | Option |
| Sonnet NPC voice and narration, Haiku Resolver | $0.0053 | $5.31 | Legend, season pass |
| Original design (Opus Resolver, no cache) | $0.12 | $120 | Rejected |

The output controls added since these estimates (novelty-proportional length, mirroring, naming and style caps) should lower all three stacks by a further 10–20% of output cost; treat that as upside until measured.

**Levers, in order of effect**

1. **Scene modes** (section 3): most turns never run the full pipeline.
2. **Cache layout with four breakpoints:** static rules, chapter block (capped 3,000 tokens), scene block, per-turn delta. Nothing volatile above a breakpoint. **Prefix sharing:** the static block is identical for every campaign on a model, so one campaign's write serves every other active campaign's reads within the cache lifetime (confirm with the provider that identical prefixes share across requests on one account).
3. **Cache keep-alive:** when a player is still active near the 5-minute expiry, a minimal request refreshes the cache (about $0.0009 on Sonnet) instead of rewriting a 9k scene block (about $0.0225). Long scenes use the 1-hour TTL.
4. **Roll as a tool:** one outcome band instead of three, halving Resolver output.
5. **Ledger-Lens:** stubs, journal deltas and default elision; history 3–4x smaller; per-turn input about the size of what changed.
6. **Output budget:** novelty-proportional length and input mirroring, plus naming and style caps; output tokens cost 5x input.
7. **Batch everything non-blocking:** digests, impressions, letters, town crier, Showrunner, oracle, evals, time-machine regression.
8. **Rules-first intent parsing** and travel vignettes.

**Latency.** Session lease keeps state in memory (retrieval under 50 ms); cache pre-warmed while the player reads; speculative pre-expansion keeps most recall round trips off the turn; prose streams marked pending; commit in one transaction. Targets: first words of narration about 1 second after the model starts; Resolver about half its three-band time.

**Own model.** Training from scratch is not viable (about $100–130k compute for one small run, still behind free open models). Fine-tuning an open 8–14B model for light and conversation turns is feasible later (compute $1–3k) but saves only about $1 per 1,000 turns against Haiku today. Revisit about six months after launch with opt-in player data, after a legal read of Anthropic's terms on training with its models' output.

**Measure first.** Log per turn: scene mode, model, output budget and actual output, cached and uncached input, time to first token, cache hit rate, recall calls, near-misses. Re-run the cost model before fixing prices.

## 15. Testing and evaluation

Three layers: deterministic invariants on every turn, scripted scenarios in CI with models stubbed, and model-graded and human evaluations before prompt or model changes.

**Invariants (blocking, every turn).** Schema validity; referenced IDs exist; replay reproduces the staged records; every `before` matched; item conservation; bounds; movement follows routes or abilities; dead or departed characters do not act; every belief has a route; due events fired or deferred with reason; digest sentences cite events; every cited code was shown or recalled this turn; coverage contract filled; agency rules met; scene ends at `stop_at`; hash chain extends from the previous head.

**Horizons**

| Horizon | Checks | When |
| --- | --- | --- |
| 10 turns | Intent, agency, speech rules, mechanics | Every turn-affecting change |
| 100 turns | Continuity, personality, relationship and thread transitions | Each merge |
| 1,000 turns | Distant recall, open promises, complications firing, scene variety, loop rate | Nightly, release candidates |
| 10,000 turns | Memory growth, cost, storage, compaction | Major architecture changes |

Long horizons use persona bots (violent wanderer, romancer, explorer, rules-lawyer, trickster, gaslighter who asserts false history) on the Batch API.

**Time-machine regression.** With explicit consent, real campaigns are replayed offline through a candidate prompt or model: every turn is re-resolved and re-narrated from the same packets, and decisions, citations, agency flags and fingerprints are diffed against what shipped. Real play becomes the regression corpus; synthetic scripts remain for cases real play has not covered.

**Metrics**

| Metric | Target |
| --- | --- |
| Oracle recall, every age bucket | ≥ 98% |
| Pinned and binding items packed | 100% |
| Ungrounded history reaching the player | 0 |
| Agency violations in shown scenes | < 1 in 200 |
| Speaker recognition (blind, one line) | ≥ 85% |
| Human-likeness panel: reviewers sorting a blind mix of human-written and generated NPC lines | No better than chance |
| Unjustified repetition | ≤ 3% of turns |
| Loop rate | ≤ 2% of scenes |
| Player near-misses per 100 turns | Tracked; falling |
| Knowledge leakage | 0 critical |
| Emotional credibility (reviewers) | ≥ 85% |
| Bytes per archive recall / per client turn | ≤ 2 KB each |

**Scenarios.** A promise from turn 10 honoured at 1,000; two NPCs with the same name; an NPC who moves cities; a false rumor acted on; a crash between commit and delivery; a duplicate request; a stale concurrent turn; a journey crossing a deadline; a dead NPC referenced; a correction affecting later turns; a formal NPC whose register must not spread; grief expressed without exposition; a romance that declines without punishment; the same question asked three times; two witnesses who disagree through different slants; a player claiming a meeting that never happened; a complication firing 300 turns after its cause; the same bluff tried twice on one character.

**Golden set and chaos.** 50–100 real turns labelled with the atoms they needed, grown automatically from `/correct` retrieval misses, oracle failures and near-misses. Chaos tests kill the process mid-commit, drop the network, expire the cache and flip each kill switch, and check no turn is lost or doubled and play continues on the fallback. Every prompt version passes the golden set and agency tests before rollout.

## 16. Build plan, risks and open decisions

**Milestones** (each ends in a gate that must pass before the next):

1. **M0 Fun test:** the developer plays Resolver by hand for a few sessions with a model narrating. Gate: the loop is worth building.
2. **M1 Schemas and seed:** atoms, codes, event kinds, calendar with weather, seeding from a brief with anchor questions, sociolect and name generators. Gate: replay from zero reproduces every record.
3. **M2 Projector and indexes:** SQLite memory index, `doctor`, checkpoints, hash chain. Gate: a scripted 30-event run replays exactly; corruption and chain breaks are detected.
4. **M3 Transaction core and playable loop:** ledger, compare-and-swap commit, seeded rolls, packet compiler with stubs, default elision and coverage contract, prove-it citations, separate Resolver and Narrator, scene modes, output budget, agency guard, CLI. Gate: 50 real turns played, every `/correct` logged with cause, and a session the player wanted to continue.
5. **M4 Knowledge and narration quality:** claims, inheritance, knowledge sheets, spin tags, corroboration, absence certificates, perception filter, detail canonization, naming, fingerprints with mood, tension rhythm. Gate: zero leaks over the 50-turn replay; agency, repetition and speaker-recognition metrics met.
6. **M5 Living world:** routines, calendar events, scheduler with complications, faction clocks, rumors, travel vignettes, return diffs, materialization, Showrunner with dramatic irony. Gate: a three-day journey yields an off-screen consequence that cites its cause; a complication fires on its trigger.
7. **M6 Long-run memory:** folding, `recall` with pre-expansion, journal deltas, the unsaid channel, digests, chapters, canon review, anniversaries, corrections. Gate: 1,000-turn synthetic campaign meets recall targets under budget.
8. **M7 Hosted:** Postgres, split-visibility frames, hibernation, client mirror, plans and billing, oracle, time-machine regression. Gate: chaos tests pass including kill switches; cost per turn within 20% of model.

A vertical slice (one handcrafted 50-turn scenario touching every system) doubles as demo and regression anchor. **Scope-cut order if a milestone slips:** Showrunner and dramatic irony, letters and legend cards, anniversaries, sociolects, the unsaid channel, season pass. Nothing in sections 3, 4, 6 or 10.1 is cut.

**Risks**

| Risk | Mitigation |
| --- | --- |
| Haiku narration reads worse than competitors' frontier models | Blind A/B before launch; Legend plan on Sonnet; widen premium routing |
| Output budget makes scenes feel thin | Novelty floor of two sentences; ceilings by scene type; player `/pace` override |
| Resolver JSON brittle | Strict schemas with one repair retry; few event kinds |
| Over-validation makes play rigid | Only invariants block; style checks repair spans; kill switches |
| Retrieval misses | Manifest, oracle, golden set, near-miss log, `/correct` cause log |
| OOC adds a subscription | Compete on memory and agency, which need architecture to copy; the public benchmark |
| Cost estimates wrong by 2x | Turn logging and cost model re-run before pricing |
| Prefix sharing does not work as assumed | Costs revert to per-campaign static writes, about 1% of turn cost; no design change |
| Solo-developer scope | Milestone gates and the scope-cut order |

**Open decisions**

- [ ] Measure OOC's real cost per reply with about $10 of credits (pricing blocker).
- [ ] Blind narration test: Haiku, Haiku + Sonnet narration, Sonnet throughout.
- [ ] Legal read of Anthropic's Commercial Terms before any training on the provider's model output.
- [ ] Confirm cross-request prefix caching behaviour with the provider.
- [ ] Dying-window length and whether allies can stabilize the PC.
- [ ] Whether `/undo` exists outside development at all.

## 17. Deferred ideas

Ideas from the v1 backlog and the v2 review that are not in the design yet, with the reason they wait. Each is revisited at the milestone named.

| Idea | Why it waits | Revisit |
| --- | --- | --- |
| Echoes and the Hall of Legends (shared legend cards across worlds) | Needs moderation and a player base | After launch |
| Businesses and holdings on background clocks | New economy loop; untested fun | After M5 playtests |
| NPC-to-NPC lives (marriages, feuds) off-screen | Cost of simulation versus visible payoff unknown | After M5 |
| Information as currency (brokers buying claims) | Content and balance work | After launch |
| Seed reuse for popular premises | Seeding is a one-time cost; not worth caching yet | At scale |
| World time-lapse replay screen | Reward screen, not core | After hosted launch |
| "What if" sandbox after death | Design tension with permadeath (superseded by C3: heir continuation); needs clear separation | After launch feedback |
| Chapter covers, print-on-demand books | Revenue extras | After launch |
| Streamer and writer program; non-English launches | Distribution, after the product is stable | Growth |
| On-device light-path narration | Small in-browser models not yet good enough | Reassess yearly |
| Learned router (classifier for Sonnet turns) | Needs logged turns to train on | After 10k real turns |
| Fine-tuned narrator | Saves about $1 per 1,000 turns today; legal read first | Six months after launch |
| Suggested actions on mobile | Risk of steering free-text players; test with a small group | After web launch |
| Partial regeneration at seeding beyond keep-or-reroll | Seeding UI polish | After M1 feedback |

## Sources

Earlier versions and the full research trail: [Design v1 (working history)](Design_v1_working_history.md) · [Design v2](Design_v2.md). Vendor benchmark figures are self-reported; storage and compression figures come from local tests on public-domain text and synthetic events.

- Memory research: [LongMemEval](https://arxiv.org/pdf/2410.10813) · [LongMemEval follow-up](https://arxiv.org/pdf/2605.12493) · [MemoryAgentBench](https://arxiv.org/html/2507.05257v1) · [Zep / Graphiti](https://arxiv.org/pdf/2501.13956) · [Generative Agents](https://arxiv.org/pdf/2304.03442) · [Chroma context rot](https://www.trychroma.com/research/context-rot) · [Lost in the Middle](https://arxiv.org/abs/2307.03172) · [Anthropic contextual retrieval](https://www.anthropic.com/news/contextual-retrieval) · [ConStory-Bench](https://arxiv.org/html/2603.05890) · [Memory consolidation study](https://arxiv.org/abs/2605.12978)
- Storage: [SQLite FTS5](https://www.sqlite.org/fts5.html) · [Postgres TOAST](https://www.postgresql.org/docs/current/storage-toast.html) · [zstd](https://facebook.github.io/zstd/) · [Crunchy, Postgres multi-tenancy](https://www.crunchydata.com/blog/designing-your-postgres-database-for-multi-tenancy) · [Cybertec, too many tables](https://cybertec-postgresql.com/en/too-many-tables-are-bad) · [Cloudflare R2 pricing](https://developers.cloudflare.com/r2/pricing/) · [Backblaze B2 pricing](https://www.backblaze.com/cloud-storage/pricing) · [Supabase pricing](https://supabase.com/pricing) · [GitHub repository limits](https://docs.github.com/en/repositories/creating-and-managing-repositories/repository-limits)
- Model usage: [Model pricing](https://platform.claude.com/docs/en/about-claude/pricing) · [Prompt caching](https://platform.claude.com/docs/en/build-with-claude/prompt-caching) · [Batch processing](https://platform.claude.com/docs/en/build-with-claude/batch-processing) · [DeepSeek pricing](https://api-docs.deepseek.com/quick_start/pricing) · [Together pricing](https://www.together.ai/pricing) · [Anthropic Commercial Terms](https://www.anthropic.com/legal/commercial-terms)
- Market: [Wrtn OOC launch release](https://www.businesswire.com/news/home/20260415199414/en/Wrtn-Technologies-Unveils-its-AI-Interactive-Storytelling-Platform-OOC-The-Playable-Anime-in-North-America) · [OOC on the App Store](https://apps.apple.com/us/app/ooc-the-playable-anime/id6761247061) · [OOC on Google Play](https://play.google.com/store/apps/details?id=com.newai.ooc&hl=en_US) · [Sacra on Wrtn](https://sacra.com/c/wrtn/) · [Wrtn Series C](https://www.digitaltoday.co.kr/en/view/96553/wrtn-raises-series-c-100-billion-won-valued-at-1-trillion) · [AI Dungeon plans](https://help.aidungeon.com/faq/membership-plan-overview) · [NovelAI subscription](https://docs.novelai.net/en/subscription) · [Isekai Zero transparency](https://docs.isekaizero.ai/books/transparency/export/html)
