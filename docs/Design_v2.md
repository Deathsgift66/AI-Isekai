# Persistent Isekai: Design v2

> **Status: superseded by `Design_v3.md`.** Kept for history only. Where the two differ, v3 wins; where v3 and the code differ, the code, `rules/` and `runtime/schemas/` win. See the documentation hierarchy in `README.md`.

Nov 1, 2026 · @Jon

This is the consolidated design: every decision and adopted change from the working document (v1) merged into one place, with superseded text removed. Part 17 reviews each section for further gains.

## 1. Vision, principles and fixed decisions

A turn-based, words-only isekai story game in which one persistent world remembers everything the player has done, characters behave like distinct people, and choices carry real consequences, sold at a flat price far below credit-based competitors. The world lives as an append-only event log; models see only a small, verified slice of it each turn.

**Goals**

- A campaign of 1,000+ turns keeps continuity: promises, debts, deaths, inventory and what each character knows stay correct without the player policing them.
- Every state change traces to an event, can be replayed, and is reversed only by an explicit correction.
- Per-turn tokens stay bounded however long the campaign runs.
- NPC speech reads as written by a person: distinct voices, natural reference, no stock phrasing.
- The player always decides for their own character.

**Principles**

1. **Code owns truth; models own prose.** Models propose; deterministic code decides what is canon.
2. **Events are the only source of change.** Records, indexes and summaries are rebuildable projections.
3. **One home per fact,** addressed by a stable code.
4. **Recall by relevance, prove by citation.** Nothing about the past reaches the player without a fact behind it.
5. **Pay for detail only when used.** Facts are shown at the smallest useful size and expanded on demand.
6. **Fail closed.** A turn that cannot validate is not saved and not shown as saved.
7. **Every turn changes something:** state, information, a relationship or tension.
8. **Build the smallest loop first** and play it before scaling.

**Fixed decisions**

| Question | Decision |
| --- | --- |
| Model roles | Separate Resolver (sees truth) and Narrator / NPC voice (sees only what the PC can perceive), from the start |
| Dice | Hidden; outcomes appear only in prose |
| Death | Permadeath, with mandatory warning before lethal scenes; no undo across a death |
| Interface | Words only; no status screen, no stat numbers in prose |
| World time | Advances only on player input; never in real time |
| World creation | Seeded from a short player brief plus follow-up questions |
| Language | Python runner first; data, schemas and tests language-neutral for a later TypeScript port |
| Hosting | Local single-player first; hosted multi-account service as v2 (section 13) |

**Non-goals for launch:** multiplayer, real-time play, scene images, a user-generated catalogue, a self-trained model.

## 2. Market position, OOC and pricing

Compete with OOC on a flat price, memory that holds, and a narrator that never plays the player's character. Do not compete on images, a creator catalogue or ad spend.

**OOC at a glance.** *OOC: The Playable Anime* is the North American edition of Wrtn Technologies' Korean app Crack. It is a chat and interactive-novel hybrid with AI scene images, visible stats, user-created stories and a four-layer text memory with an editable Saved Memories tab. It has no subscription and no ads; players buy credits (iOS about $1.39 per 1,000) and better models cost more per reply. It routes between OpenAI, Anthropic and Google models. Wrtn raised about $72M in August 2026. Published revenue figures disagree by about 10x.

**What players complain about.** From OOC store reviews: credits burn fast, run out mid-story and expire; the free allowance is too small; memory is inconsistent. Across the category: ads in chat, silent model downgrades, training on player stories by default, sycophantic NPCs, repetitive phrasing, and narrators that speak or act for the player.

**Our answer**

| Their weakness | Our feature | Section |
| --- | --- | --- |
| Credits run out mid-story | Never cut mid-scene; unused turns roll over | 12 |
| Paying to fix the AI's mistakes | Memory guarantee: confirmed memory errors are refunded | 12 |
| Forgetting and contradictions | Ledger-Lens: cited facts, nightly recall self-test | 6 |
| Narrator plays your character | Agency guard enforced by code and API stop sequences | 10 |
| Same voice and phrases everywhere | Style fingerprints, naming ladder, stock-phrase caps | 10 |
| Ads, silent downgrades, default training | No ads; Standard/Premium mark on each scene; opt-in training only | 12 |

**Price comparison.** At 1,000 turns a month, OOC is estimated at $30–330 (from the Korean app's published per-reply credit costs, not confirmed for OOC). Buying about $10 of OOC credits and measuring real cost per reply is a launch blocker for final pricing.

**Plans**

| Plan | Price | Allowance | Models | Est. worst-case model cost |
| --- | --- | --- | --- | --- |
| Free | $0 | 20 turns a day, 1 active campaign | Haiku throughout | \~$0.90 a month |
| Adventurer | $5.99 web / $7.99 in-app | 60 turns a day fair use, 100 premium turns a month, 2 campaigns | Haiku-first, Sonnet on premium turns | \~$3.50 |
| Legend | $9.99 web / $12.99 in-app | 1,000 turns a month, all with Sonnet NPC voice and narration, 5 campaigns | Sonnet voice and narration, Haiku Resolver | \~$5.30 |
| Extra turns | $1.99 per 100 | Any paid plan | Plan's model mix | \~$0.53 |

Prices assume about 5% fees on the web and 30% in app stores; sell on the web first. All model costs come from section 14 and should be re-run with playtest data before launch.

**Distribution.** Roleplay communities rather than ad spend; shareable artefacts (epitaphs, chapter recaps, exported books); referral rewards paid in turns.

## 3. Architecture and turn pipeline

One runner process per active campaign owns its state in memory and calls models only for judgement and prose. A turn is a transaction: nothing is shown as final until it commits.

**Components**

| Component | Kind | Job |
| --- | --- | --- |
| Runner | Code | Orchestrates the turn, holds the campaign lease and in-memory projection |
| Store | Git (local) or Postgres + R2 (hosted) | Event log, records, archives |
| Intent parser | Rules first, Haiku fallback | Free text → `{verb, targets, method, speech, ooc}` |
| Router | Code | Picks scene mode and model per turn |
| Packet compiler | Code | Builds the Ledger-Lens packet (section 6) |
| Resolver | Model, sees truth | Proposes checks and consequences; calls `roll` and `recall` |
| Mechanics engine | Code | Rolls, costs, bounds, travel, combat for minor foes |
| Scheduler | Code | Fires due events in game-time order |
| Validator | Code, sampled model review | Invariants, citations, agency, style checks |
| Narrator / NPC voice | Model, sees only perception | Writes the scene or the NPC's line |
| Committer | Code | Stages, validates, compare-and-swap commit, delivery |

**Scene modes.** The router chooses one when a scene opens; most turns never touch the full pipeline.

| Mode | When | Calls | Est. $/turn |
| --- | --- | --- | --- |
| Light | Travel, list-price shopping, waiting | Code + short narration (or reused travel vignette) | \~$0.0003 |
| Conversation | PC and one NPC talking, no check | One NPC-voice call over a cached scene | $0.0002 Haiku / $0.003 Sonnet |
| Skirmish | Minor foes | Code resolves, short narration | $0.0002 / $0.0026 |
| Full | Groups, named foes, hidden stakes | Resolver + Narrator | $0.0012 / $0.0084 |
| Hard | Lethal, secret reveals, thread climaxes | Full pipeline on Sonnet | \~$0.021 |

Conversation mode exits to Full for one turn on persuasion, deception or intimidation, a request for a guarded secret, a physical action, or a third character arriving.

**Full-mode turn**

1. **Intake:** request ID and base revision; duplicate IDs return the stored scene.
2. **Parse intent;** ask one clarifying question only if a misreading would matter. Risky or lethal attempts show a one-tap *You will attempt…* confirmation.
3. **Fire due scheduled events;** an interrupt shortens the action.
4. **Compile the packet** (section 6.4).
5. **Resolve:** the Resolver commits to checks, difficulty and modifier sources, then calls `roll`; code rolls and returns only the band; the Resolver writes that band's outcome with cited facts. It may call `recall` up to twice.
6. **Mechanics** apply costs and bounds; an illegal action becomes a failed attempt.
7. **Validate state:** invariants, citations, replay of the staged events.
8. **Perception filter** strips everything the PC cannot know.
9. **Narrate** in tagged segments ending at the `stop_at` beat (enforced by API stop sequence).
10. **Validate prose:** agency, assertions against outcome, naming and style checks; repair the offending span or regenerate once.
11. **Commit** in a worktree or transaction, then compare-and-swap the campaign head; a moved head aborts with nothing written.
12. **Deliver:** prose streams marked pending and turns final on commit.

**Reliability rules.** Rolls are seeded from campaign, request and check index, so retries reproduce them. A response cut off by `max_tokens` is resumed or trimmed and never charged. The ledger maps request IDs to committed scenes, so a crash between commit and delivery replays the stored scene.

## 4. Canon: event log, time, atoms and data model

The event log is canonical for every mechanical fact. Records are projections that replay must reproduce exactly; anything replay cannot produce is a bug.

**Data classes**

| Class | Examples | Changed by | Rebuildable |
| --- | --- | --- | --- |
| Mechanical state | Location, HP, coin, owners, statuses, relationship axes, beliefs | Typed event `changes` | Yes, exactly |
| Authored prose | Backstory, voice, descriptions | `author` / `develop` events (patches when under half changes) | Yes |
| Derived views | Indexes, ledgers, presence, digests | Projector and indexer | Yes (digests regenerated) |

**Atoms and codes.** Every fact, edge, belief, claim, event and open item is an atom with a code: four base32 characters from a per-campaign counter plus a Luhn mod-32 check character (`§k3f9q`). Changed facts get new codes that point at the ones they supersede, so past and present are each citable. Single-valued attributes record their competitors for one-lookup contradiction checks. Full specification in section 6.2.

**Bitemporal time.** Every atom has `valid_from`/`valid_to` in game minutes and `rec_from`/`rec_to` in event sequence. Game time is integer minutes since the campaign epoch, rendered through `calendar.json`; the model never computes dates. Every action has a duration set by the mechanics engine.

**Event contract.** A closed set of event kinds (`move, transfer, consume, damage, heal, learn, tell, relate, promise, fulfil, break_promise, create_entity, author, develop, status_change, thread_update, schedule, cancel_schedule, roll, time_pass, correction`), each with a schema, a projector and tests. Each change is `{entity, path, op, before, after}`; the projector applies it only if `before` matches, so stale or replayed writes fail loudly. Every event records `rules_version` (hash of mechanics, economy and projector code) and `recorded_at`, so replay uses the rules each event was resolved under.

**Core records**

| Record | Key fields |
| --- | --- |
| Player | Location, time, resources, inventory, conditions, abilities, reputation, origin profile, pinned memories, goals |
| NPC | Tier (major / named / extra), status, location, routine, faction, goals with current step, relationship axes, voice card with style fingerprint and whitelist, psychology, secrets with reveal conditions |
| Location | Parent, exits, access, hours, place memory (events here) |
| Item | Owner, condition, provenance chain, tags |
| Thread | Status, stakes, participants, deadline, clock, heat, visibility |
| Claim | Statement, truth, sensitivity, distorted variants |
| Open item | Promise, debt, deadline, plant; holder, counterparty, due, exact wording |

**Relationships have five axes:** affection, trust, respect, fear and resentment, each −3 to +3 and changed only by events with reasons. Recovery per event is capped below the size of the original drop, so one apology does not erase a betrayal. Each axis keeps the events that contributed most, so NPCs can name their reasons.

**NPC psychology** (major NPCs): ranked values, contradictions, how emotion shows or is suppressed and before whom, behaviour by social role, fears, active plan, and 1–3 secrets with reveal conditions.

**Folding.** At chapter close, repeated low-salience events between the same parties fold into one counted atom ("bought bread ×14, days 3–90, 42 copper"). Originals stay archived.

**Tiers of NPC.** Majors get full profiles and routines; named NPCs get profiles; extras are one-line rows promoted when named twice, given a relationship or obligation, or joining a thread. Promotion builds the profile from every scene the extra appeared in.

## 5. Knowledge: claims, beliefs, inheritance and rumors

Knowledge is stored as **claims** with world truth kept separate from who believes them. This lets the engine represent lies, rumors, secrets and dramatic irony without a model tracking them in its head.

**Claims.** A claim has a statement, its truth (true, false, partial), sensitivity (public, local, private, secret), the atoms it is about, and distorted variants that arise as it spreads.

**Routes of learning.** A character gains a claim only through an event naming the route: witnessed, told by, read, overheard, inferred from held claims, or rumor (with hop count). `knows` requires truth and a direct route; anything secondhand caps at `believes`; inferences start at `suspects`.

**Epistemic inheritance.** `knows(npc, claim, t)` is answered by layers; the first match wins.

| Layer | Source | Stance |
| --- | --- | --- |
| 1 Personal | Witnessed, told, read, inferred; explicit exceptions ("away at sea", "refuses to believe it") | As recorded |
| 2 Household and faction | Shared under the group's policy, after its delay | `believes` |
| 3 Place | Public and local claims that reached the NPC's city by `t` (one arrival row per city per claim) | `heard`, with that city's variant |
| 4 None |  | Unknown |

Overrides run both ways: a witness beats a rumor, a personal `doubts` beats group belief, and NPCs flagged `isolated` skip the place layer. At scene start the compiler materializes a **knowledge sheet** for each participant over the scene's topics and caches it. In an illustrative campaign (400 NPCs, 3,000 claims) this needs about 9,000 rows instead of about 254,000, and a rumor reaching a city updates one row.

**Rumor propagation.** On time advance, public and local claims spread along routes at no more than travel speed plus dwell time, at each city's gossip rate. Each hop may attach a distorted variant (partial or false) linked by `derived_from`, so several versions of a story coexist. Secret claims never spread by gossip; they move only by explicit `tell` events or a faction leak roll, and the leak chance rises with the number of holders.

**Player knowledge.** The PC's claims and read lore form `player/known`, which drives the journal and the perception filter. NPC dialogue may assert anything the NPC holds, including falsehoods.

**Players can start rumors.** A deliberate rumor is a claim the PC seeds in a place; it spreads and distorts by the same rules and can return in unexpected forms.

## 6. Memory and recall: Ledger-Lens

Ledger-Lens sits between canon and the model. Every fact is addressable by code, shown at the smallest useful size, expandable on demand, and nothing about the past reaches the player unless it cites a fact the model was shown. Research behind this: irrelevant context lowers accuracy (one distractor drops accuracy below baseline across 18 models; focused 300-token inputs beat a 113k-token history), and structured, timestamped memory beats summary memory on knowledge updates and temporal questions.

### 6.1 Guarantees

| # | Guarantee | Mechanism |
| --- | --- | --- |
| G1 Complete | Every binding fact is in the packet; every other fact is at most one `recall` away | Coverage contract, zoom levels |
| G2 Grounded | No ungrounded history reaches the player | Prove-it citations, absence certificates |
| G3 Lean | Per-turn new input is about the size of what changed | Stubs, journal deltas, adaptive salience |
| G4 Light | Storage grows with what is unique; one past turn costs about one turn's bytes to fetch | Inheritance, folding, seekable frames, client mirror |

### 6.2 Atoms and codes

Codes (`§k3f9q`) carry a check character that catches typos and inventions before lookup. A cited code is valid only if it was shown in this turn's packet or returned by `recall` this turn. Supersession chains keep past facts citable; competitor lists make contradiction checks one lookup.

### 6.3 Zoom levels

| Level | Built by | Example | Tokens |
| --- | --- | --- | --- |
| L0 gist | Chapter digest | `ch3: fire at the forge; seal discovered` | 8–10 per chapter |
| L1 stub | Code template | `§k3f9q d212 PC rescued apprentice of NPC14` | \~12 |
| L2 card | Code template | Status, location, relationship axes, 3–5 lines | \~90 |
| L3 full | Stored text | The scene as shown, or the full record | 300–700 |

L0–L2 are built by code from atom fields, so they are free and cannot drift from canon.

### 6.4 Packet compiler

1. **Resolve references:** names through the alias table (scoped current city, region, global), pronouns through the focus stack, descriptions through the descriptor index; time phrases to game-time ranges (calendar, seasons, anchor events).
2. **Coverage contract:** per participant, identity card, relationship axes, open items, last meeting and knowledge sheet; for the location, state and occupants; for the PC, state, pinned memories and goals. Every slot is filled or marked `none` before sending.
3. **Bounded expansion:** whitelisted edge types at depth 1, depth 2 only via events or threads, fan-out capped at 8, hubs restricted to edges back into the seed set. (Measured: depth 2 at 0.14 ms median on 1M edges, depth 4 at 309 ms.)
4. **History:** postings for each seed entity: open-item and high-salience events, the last three interactions with the PC, events inside any resolved time range, plus one callback candidate per session.
5. **Text fill:** FTS5 over names, aliases and descriptions (weighted 10/8/4/1, IDs as single tokens); vectors deferred until misses justify them.
6. **Score, floor, stop:** relevance, salience, thread heat, unresolved, mention and recency terms; items below the floor are dropped and the budget is never padded.
7. **Render:** stubs by default, cards for the top few, **speculative pre-expansion** for items this campaign usually recalls in this kind of scene.
8. **Order:** binding facts first, scene and input last; history in between, grouped `NOW` and `PAST` with game dates.
9. **Journal deltas:** within a scene, only `Δ`, `+` and `−` lines against the cached base; recompile at scene change or past \~400 delta tokens.

The manifest of what was packed is kept as 8-byte rows for the open chapter and recomputed on demand afterwards, since compilation is deterministic.

### 6.5 Recall tool

`recall(codes[], level)` returns L2 or L3 from memory, the hot database or an archive range read. Resolver: 2 calls per turn; NPC voice in conversation: 1. Exact quotes and numbers require recalling the source atom first. Calls are logged to tune pre-expansion and salience.

### 6.6 Grounding

- **Prove-it citations:** every historical statement in proposals and assertions carries a code; uncited claims are matched or stripped as `not established`.
- **Absence certificates:** proven negatives (never met, never visited, never told) generated when input or a proposal presupposes shared history; scoped "since arrival"; seeded backstory is pre-canon at sequence 0; the player owns claims about the PC's life before arrival. The NPC reacts to a false memory as a person would.

### 6.7 Accuracy safeguards

| Gap | Safeguard |
| --- | --- |
| Narration invents details | **Detail canonization:** the Narrator lists up to 8 new concrete details per scene about persistent entities; they are checked against existing facts and committed. Incidental description is not canonized |
| Indirect references | Focus stack and descriptor index |
| Resolver involves an unloaded entity | Two-pass: fetch, validate, one revision |
| Past mistaken for present | `NOW` / `PAST` grouping; superseded digest lines dropped |
| Importance misjudged early | Retroactive salience when later events cite, pay off or correct an earlier one |
| Archived history unsearchable | Full entity-to-event postings kept forever (\~0.94 bytes per link, measured) |

### 6.8 Self-tuning

- **Recall oracle:** nightly, 20 questions per active campaign generated from its canon across age buckets, run through the live compiler and Haiku. Output: a recall curve by age, target 98% in every bucket. Retrieval misses tune that campaign; model misses are logged globally. About $0.003 per campaign per night (estimate).
- **Adaptive salience:** unused packed atoms decay 10% per appearance, citations and recalls add 1, crossing thresholds moves zoom level. Pinned items, open items, participants' beliefs and the mandatory set never fade; 5% of faded atoms are shown each scene so returning topics recover.
- **Pinned memories:** the player pins up to 10 things the world must never forget.

### 6.9 Worked example

Turn 812, conversation with Elara. The player says she still owes them for the apprentice. The stub `§k3f9q` is in the cached ledger; the NPC voice recalls it at L3 for the exact terms, replies citing it, and the validator confirms the code was recalled this turn. New input about 150 tokens over a 9,000-token cached prefix, output about 140: about $0.0003 on Haiku. The same accuracy without Ledger-Lens needed about 2,000 more tokens of history.

## 7. Memory lifecycle, corrections and chapters

Nothing is deleted from the log; what changes over time is how much of it is rendered. Summaries are caches built from evidence, never from earlier summaries.

**Salience.** Each event gets 0–5 at commit: code sets a floor by kind (deaths, promises, betrayals, first meetings, ability changes start at 4; purchases and small talk at 0–1), and the Resolver may raise it by one with a reason. Later events can raise it retroactively (section 6.7).

**Digests.** Session recap (rolling, \~300 words), chapter summary (\~600), campaign recap (\~800) and each NPC's memory section are regenerated from events and the projection for their range. Every sentence cites event codes, citations are checked after generation, and a correction touching a covered event marks the digest stale. Chapter summaries and NPC impressions run on the Batch API.

**NPC impressions.** When an NPC's summed salience since its last update passes a threshold, a short list of impressions ("thinks the PC is hiding something") is regenerated, each citing events and stored as claims with the NPC as holder.

**Chapters.** A chapter closes on player command, a major thread resolution, or every 150 turns. Closing folds low-salience repeats, writes digests, runs the plant review, shows the player a **canon review** (new facts canonized this chapter, any of which can be flagged before sealing), writes a checkpoint, and seals the chapter's archive (section 13).

**Corrections, retcons and branches**

| Operation | When | Mechanism |
| --- | --- | --- |
| Correction | A record disagrees with what happened | `correction` event; projector reapplies; dependency scan of later events |
| Retcon | Player wants a past fact changed | `author` event at current sequence with `retcon: true`; affected scenes listed |
| Renarrate | Player wants different prose for the same outcome | New prose, no state change; allowed under permadeath |
| Branch | Development only | New branch from a chosen commit; blocked across a death in play |

The dependency scan lists every later event that read or changed the corrected atom, using postings and manifests; contradictions go to the player for a decision. Where it fits, a fixed continuity error is voiced in the world ("you misremember; it was the eastern gate").

**Integrity at session start.** `doctor` verifies the head's replay hash against the latest checkpoint and later events, delivers any committed-but-undelivered scene, checks index generations, and reports unsynced commits.

## 8. Mechanics and isekai rules

Mechanics stay light: one hidden roll, explicit resources, hard ability limits. Their job is to make costs real and stop the model granting whatever the player wants.

**Resolution.** 2d6 + modifier against a ladder (easy 6, standard 8, hard 10, extreme 12; trivial actions do not roll). Two or more over is success, within one is success at a cost, two or more under is failure. Modifiers come only from listed sources (skill, ability, item tag, claim-based leverage, condition), each capped at ±2, total ±4. The Resolver commits to difficulty and sources before calling `roll`.

**Hidden dice, fair warnings.** Numbers never appear in prose. Danger is signalled in the world instead: omens, an NPC's warning, the look of a lock, the PC's own sense of risk. A lethal scene must be signalled before it begins.

**Permadeath.** At 0 HP the PC is dying; a further failure in a lethal scene or no aid within the dying window kills them. The Resolver may kill the PC only in a scene already flagged lethal. Death ends the branch: an epilogue is written, the campaign becomes read-only and can be exported, and undo cannot cross it. Serious failures short of death leave **scars and lasting injuries** that persist as canonized details.

**Resources**

| Resource | Notes |
| --- | --- |
| HP | 0 = dying |
| Stamina (0–10) | Exertion; recovers with rest and sleep |
| Ability charges | Per ability |
| Coin | Item-type stacks; economy table with regional and scarcity modifiers |
| Reputation (−3 to +3 per faction) | Drives prices, access, default NPC stance |

**Abilities** declare cost, cooldown, range, targets, scaling and a `cannot` list of hard limits. Growth comes only through `develop` events tied to use, training or milestones, with a per-chapter cap, which stops a cheat skill quietly doing more each session.

**Travel** follows a weighted route graph (distance, terrain, mode, hours, danger, tolls). Long journeys check encounters per danger segment and run the scheduler at each leg so deadlines can interrupt. Each route keeps a few **travel vignettes** generated once and reused with variable slots, so routine travel costs almost nothing.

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
| Calendar events | Code | Festivals, market days, taxes and moon phases generate scheduled events |
| Scheduled events | Code | Fire when due, with prerequisites, cancel conditions and an interruptible flag |
| Faction clocks | Code + batch | 1–3 clocks per faction (4–8 segments); ticks roll on interval; outcomes become canon |
| Showrunner pass | Batch, \~$0.05 per chapter | At chapter close: reviews threads, plants, clocks and pacing; advances distant factions; leaves suggestions for the next chapter |
| Materialization | Model, once per visit | On return after a long absence: a bounded list of local changes, each citing a cause or marked low-impact drift |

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
| Playing past the decision | Last segment must be the `stop_at` beat; a stop marker is sent as an API stop sequence; `max_tokens` from scene length target |
| NPCs taking over | One meaningful action per NPC per turn; fights one exchange per turn |
| Skipping time | Nothing outside the resolved time window |

Narration comes back as tagged segments (`narration`, `npc_speech` with speaker, `pc_action` with the intent it echoes, `consequence`) that the runner renders into prose. A regex screen catches untagged slips ("you say", "you agree", "you decide", "you feel"). A run-on scene is truncated to its last valid beat at no cost. Target: fewer than 1 in 200 shown scenes with a violation. Players control `/pace`, `/renarrate` and `/ooc that was my character`.

### 10.2 Dialogue quality

- **Natural speech:** answer the question first; one-word and broken replies are fine; no default closing question, moral or cliffhanger; long speeches only with a reason.
- **Dialogue acts and loops:** each reply is tagged (answer, deflect, refuse, joke, reveal, threaten, negotiate, decide, small talk). Three of the same act on one topic with no new fact forces a change: decide, refuse outright, leave or reveal.
- **No echoing:** a reply sharing more than 40% of the player's content words is rejected.
- **Repetition by speaker,** in four kinds: wording, structure, meaning, gesture. Wording and gesture are checked by code every turn; structure and meaning by sampled review.
- **Whitelist habits:** catchphrases and tics on a voice card are exempt, so characters keep their voice.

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

**Style fingerprints.** Each voice card and the narration voice carry a numeric profile: sentence length, contraction rate, question rate, formality, name use, swearing, favourite openers. Code measures every reply against it; a reply far outside is repaired. This replaces most model drift checks and powers the speaker-recognition metric.

**Exemplars.** Two or three cached exemplar scenes written to the target standard teach more than rules. The API offers no repetition penalty, so code does the enforcing. Expected effect: narration and dialogue output 10–20% shorter with no loss of content.

## 11. Narrative direction and seeding

Story quality comes from tracked structures the Resolver reads, not from asking a model to be interesting. None of them forces outcomes; the player's intent always wins.

**Thread heat.** Each thread has heat 0–5 that rises with clock ticks, nearing deadlines and player attention, and decays when ignored. The Resolver sees the top three and may surface at most one unprompted hook per scene.

**Foreshadowing ledger.** Deliberate plants are recorded with status (planted, reinforced, paid, abandoned); payoffs cite them; the Showrunner flags plants left too long.

**Scene mix.** The last 20 scenes by type (action, social, exploration, downtime, travel, revelation); a soft nudge when one type dominates or quiet scenes vanish.

**NPC agency.** Each major NPC pursues 1–3 goals and may refuse, lie, bargain, leave or act first. Lies are `tell` events of claims marked false in the private layer.

**Mysteries use the three-clue rule.** The solution is authored first; every conclusion gets at least three clue claims placed in different locations or characters, so mysteries stay solvable.

**Player goals.** "I want" statements in plain words ("find my sister") become personal threads with stakes.

**Anti-patterns flagged:** success rate over 80% in the last 30 checks; five action scenes in a row; a relationship only ever rising; plants unreinforced past 100 turns; a new entity solving a crisis the turn it appears.

**Seeding.** The player describes the game they want in a few sentences (tone, genre, protagonist, themes in and out) and sets lines and veils. Follow-up questions fill only gaps that change the world. Generation order: world rules and forbidden list; calendar; procedural region map and culture name generators (code); one region and starting city with 6–10 locations; 8–12 NPCs (3 major, each with secrets and reveal conditions); 2 factions with clocks; 3 threads (personal, local, regional). The player sees a spoiler-free summary and can reroll parts (keep the city, reroll the factions). The brief stays in the cached prefix so later generation stays on-theme. Seeding runs on Opus; it happens once.

## 12. Player experience and fairness

The interface is plain text in, scene out, with commands that never consume game time and mostly run on the player's device.

**Commands**

| Command | Effect | Runs |
| --- | --- | --- |
| `/journal`, `/who`, `/map`, `/rumors`, `/threads`, `/recap` | What the PC knows, from the local mirror | Device |
| `/status` | Condition in words ("lightly wounded, tired, about a day's wages") | Device |
| `/pin` | Pin a memory the world must never forget (up to 10) | Server, no model |
| `/pace`, `/renarrate`, `/ooc that was my character` | Agency and pacing controls (section 10) | Server |
| `/correct` | Flag a continuity error; confirmed errors are refunded | Server |
| `/xcard` | Re-narrate the last scene without the content; state untouched | Server |
| `/wait`, `/chapter`, `/news` | Pass time, close a chapter, read the town crier | Server |

Quoted text is the PC's speech, delivered verbatim; unquoted text is action. Risky or lethal attempts get a one-tap confirmation.

**Fairness promises**

- **Never cut mid-scene:** when daily turns run out, the scene finishes on up to 10 grace turns and ends at a natural rest point.
- **Turns roll over** for up to one month's allowance.
- **Memory guarantee:** a confirmed memory error refunds the turn (monthly cap) and becomes a test case.
- **No ads, no training on player campaigns without opt-in, and a Standard or Premium mark on each scene,** with model changes in a public changelog.
- **Your story as a book:** export any campaign as EPUB or PDF.
- **Stable content policy:** lines and veils set at seeding; mature themes within app-store rules and provider policies, behind age verification on the web.

**Retention without loot boxes.** Letters between sessions from NPCs who have reason to write, built only from canon (batch Haiku, about $0.0005 each, stop after two unanswered). Session recaps on return. Optional 15-minute session arcs ending on a decision. Free read-aloud through the browser's built-in speech. When a PC dies, an opt-in moderated legend card that friends can import as a rumor, grave or song in their own worlds.

## 13. Storage: local, hosted, archives and lifecycle

The database holds only what active players need; everything else is archived per turn, compressed and encrypted, so database size tracks concurrent players, not total history.

**Layers**

| Layer | Contents | Local | Hosted | Authoritative |
| --- | --- | --- | --- | --- |
| Canon | Events, scenes, authored prose | Git: open chapter file per event; closed chapter as frames | Postgres (open chapter) + R2 frames | Yes |
| State | Current projection | Records in git + SQLite | Postgres, shared tables keyed by campaign | Derived |
| Indexes | Atoms, aliases, postings, edges, beliefs, FTS | `.cache/memory.db`, gitignored | Postgres, hot and warm only | No |
| Digests | Recaps, summaries, impressions | Git, with `covers` and `stale` | Postgres | No |
| Mirror | PC-visible view | — | Player's device | No |

**Seekable turn frames.** Each closed turn (scene plus events in column order) is one zstd frame with a shared dictionary, encrypted with the campaign's key (AES-GCM, sequence as nonce). An index of 10 bytes per turn (offset, length, checksum) stays hot. One archived turn is one range read of about 900 bytes.

| Layout (measured on public-domain novels) | Bytes per scene stored | Bytes to fetch one scene |
| --- | --- | --- |
| One blob per chapter | 858 | \~86,000 |
| **One frame per turn, shared dictionary** | **913** | **\~900** |
| Frames of 8, no dictionary | 1,081 | \~8,600 |

**What each turn costs to keep.** Scene about 805–1,070 bytes compressed (2.0x alone, 2.5x with dictionary, 3.3x in chapter context), events about 57 bytes each in column order (versus 516 raw), postings under 1 byte per link. A sealed turn is about 1.3 KB against about 6 KB naive. Manifests are recomputed, model transcripts kept 7 days only, prose edits stored as diffs.

**Hosted backend.** One shared Postgres (campaign ID leading every key, hash-partitioned) for hot data; Cloudflare R2 for frames with a second copy on Backblaze B2. Schema- or database-per-account was rejected (catalog bloat at tens of thousands); per-campaign SQLite (Turso, Durable Objects) is the alternative if migrations across many databases become acceptable. S3 Infrequent Access is avoided for small objects (128 KB minimum billing).

**Lifecycle**

1. **Active:** open chapter in Postgres, one row per turn (Postgres does not compress rows under \~2 KB, so per-event rows would stay uncompressed).
2. **Chapter close:** write frames, verify checksums by reading back, write warm index (digest, salience ≥ 3 event rows, all postings, keywords), then delete hot rows; idempotent.
3. **Dormant at 30 days:** hibernate the whole campaign to R2, leaving a \~1 KB row; rehydrate in seconds on login.
4. **180 days:** R2 Infrequent Access.
5. **Death:** read-only and hibernated at once; still readable and exportable.
6. **Account deletion:** delete the campaign key; every copy, including backups, becomes unreadable at once.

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
| Sonnet NPC voice and narration, Haiku Resolver | $0.0053 | $5.31 | Legend |
| Original design (Opus Resolver, no cache) | $0.12 | $120 | Rejected |

**Levers, in order of effect**

1. **Scene modes** (section 3): most turns never run the full pipeline.
2. **Cache layout with four breakpoints:** static rules, chapter block (capped 3,000 tokens), scene block, per-turn delta. Nothing volatile above a breakpoint; the cache refreshes on each read and lasts 5 minutes, 1 hour for long scenes.
3. **Roll as a tool:** one outcome band instead of three, halving Resolver output.
4. **Ledger-Lens stubs and journal deltas:** history 3–4x smaller; per-turn input about the size of what changed.
5. **Compact rendering:** cards as short lines with codes (about 90 tokens against about 300 as indented JSON, estimated).
6. **Shorter output:** naming ladder, stock-phrase caps, no recaps (10–20% fewer output tokens, which cost 5x input).
7. **Batch everything non-blocking:** digests, impressions, letters, town crier, Showrunner, oracle, evals.
8. **Rules-first intent parsing** and travel vignettes.

**Latency.** Session lease keeps state in memory (retrieval under 50 ms); cache pre-warmed while the player reads; prose streams marked pending; commit in one transaction. Targets: first words of narration about 1 second after the model starts; Resolver about half its three-band time.

**Own model.** Training from scratch is not viable (about $100–130k compute for one small run, still behind free open models). Fine-tuning an open 8–14B model for light and conversation turns is feasible later (compute $1–3k) but saves only about $1 per 1,000 turns against Haiku today. Revisit about six months after launch with opt-in player data, after a legal read of Anthropic's terms on training with its models' output.

**Measure first.** Log per turn: scene mode, model, cached and uncached input, output, time to first token, cache hit rate, recall calls. Re-run the cost model before fixing prices.

## 15. Testing and evaluation

Three layers: deterministic invariants on every turn, scripted scenarios in CI with models stubbed, and model-graded and human evaluations before prompt or model changes.

**Invariants (blocking, every turn).** Schema validity; referenced IDs exist; replay reproduces the staged records; every `before` matched; item conservation; bounds; movement follows routes or abilities; dead or departed characters do not act; every belief has a route; due events fired or deferred with reason; digest sentences cite events; every cited code was shown or recalled this turn; coverage contract filled; agency rules met; scene ends at `stop_at`.

**Horizons**

| Horizon | Checks | When |
| --- | --- | --- |
| 10 turns | Intent, agency, speech rules, mechanics | Every turn-affecting change |
| 100 turns | Continuity, personality, relationship and thread transitions | Each merge |
| 1,000 turns | Distant recall, open promises, scene variety, loop rate | Nightly, release candidates |
| 10,000 turns | Memory growth, cost, storage, compaction | Major architecture changes |

Long horizons use persona bots (violent wanderer, romancer, explorer, rules-lawyer, trickster, gaslighter who asserts false history) on the Batch API.

**Metrics**

| Metric | Target |
| --- | --- |
| Oracle recall, every age bucket | ≥ 98% |
| Pinned and binding items packed | 100% |
| Ungrounded history reaching the player | 0 |
| Agency violations in shown scenes | < 1 in 200 |
| Speaker recognition (blind, one line) | ≥ 85% |
| Unjustified repetition | ≤ 3% of turns |
| Loop rate | ≤ 2% of scenes |
| Knowledge leakage | 0 critical |
| Emotional credibility (reviewers) | ≥ 85% |
| Bytes per archive recall / per client turn | ≤ 2 KB each |

**Scenarios.** A promise from turn 10 honoured at 1,000; two NPCs with the same name; an NPC who moves cities; a false rumor acted on; a crash between commit and delivery; a duplicate request; a stale concurrent turn; a journey crossing a deadline; a dead NPC referenced; a correction affecting later turns; a formal NPC whose register must not spread; grief expressed without exposition; a romance that declines without punishment; the same question asked three times; two witnesses who disagree; a player claiming a meeting that never happened.

**Golden set and chaos.** 50–100 real turns labelled with the atoms they needed, grown automatically from `/correct` retrieval misses and oracle failures. Chaos tests kill the process mid-commit, drop the network and expire the cache, and check no turn is lost or doubled. Every prompt version passes the golden set and agency tests before rollout.

## 16. Build plan, risks and open decisions

**Milestones** (each ends in a gate that must pass before the next):

1. **M0 Fun test:** the developer plays Resolver by hand for a few sessions with a model narrating. Gate: the loop is worth building.
2. **M1 Schemas and seed:** atoms, codes, event kinds, calendar, seeding from a brief. Gate: replay from zero reproduces every record.
3. **M2 Projector and indexes:** SQLite memory index, `doctor`, checkpoints. Gate: a scripted 30-event run replays exactly; corruption is detected.
4. **M3 Transaction core and playable loop:** ledger, compare-and-swap commit, seeded rolls, packet compiler with stubs and coverage contract, prove-it citations, separate Resolver and Narrator, scene modes, agency guard, CLI. Gate: 50 real turns played, every `/correct` logged with cause, and a session the player wanted to continue.
5. **M4 Knowledge and narration quality:** claims, inheritance, knowledge sheets, absence certificates, perception filter, detail canonization, naming, style fingerprints. Gate: zero leaks over the 50-turn replay; agency and repetition metrics met.
6. **M5 Living world:** routines, calendar, scheduler, faction clocks, rumors, travel, materialization, Showrunner. Gate: a three-day journey yields an off-screen consequence that cites its cause.
7. **M6 Long-run memory:** folding, `recall` with pre-expansion, journal deltas, digests, chapters, canon review, corrections. Gate: 1,000-turn synthetic campaign meets recall targets under budget.
8. **M7 Hosted:** Postgres, encrypted frames, hibernation, client mirror, plans and billing, oracle. Gate: chaos tests pass; cost per turn within 20% of model.

A vertical slice (one handcrafted 50-turn scenario touching every system) doubles as demo and regression anchor. A scope-cut list is agreed in advance: if a milestone slips, the Showrunner, letters and echoes go first.

**Risks**

| Risk | Mitigation |
| --- | --- |
| Haiku narration reads worse than competitors' frontier models | Blind A/B before launch; Legend plan on Sonnet; widen premium routing |
| Resolver JSON brittle | Strict schemas with one repair retry; few event kinds |
| Over-validation makes play rigid | Only invariants block; style checks repair spans |
| Retrieval misses | Manifest, oracle, golden set, `/correct` cause log |
| OOC adds a subscription | Compete on memory and agency, which need architecture to copy |
| Cost estimates wrong by 2x | Turn logging and cost model re-run before pricing |
| Solo-developer scope | Milestone gates and the scope-cut list |

**Open decisions**

- [ ] Measure OOC's real cost per reply with about $10 of credits (pricing blocker).
- [ ] Blind narration test: Haiku, Haiku + Sonnet narration, Sonnet throughout.
- [ ] Legal read of Anthropic's Commercial Terms before any training on the provider's model output.
- [ ] Dying-window length and whether allies can stabilize the PC.
- [ ] Whether `/undo` exists outside development at all.

## 17. Section review: next-level ideas

This pass looked for gains not already covered anywhere in this design or in v1's backlog. Each idea is tagged by what it improves: **R** recall, **D** data, **T** tokens, **H** human detail. Most reuse indexes the engine already keeps, so they are code, not model calls.

**Eight to adopt first:** novelty-proportional length (3), sensory anchors (4), spin tags (5), the unsaid channel (6), the complication ledger (8), return diffs (9), mood-modulated fingerprints (10), and split-visibility frames (13).

| § | Idea | What makes it different | Gains | Cost |
| --- | --- | --- | --- | --- |
| 1 | **Zero-recap principle.** If the player restates a fact the world already holds, log it as a near-miss and raise that atom's salience | Turns the player's own reminders into a recall-failure signal no one else measures | R | Code |
| 1 | **Tamper-evident story.** Each committed turn extends a hash chain; the player can see the world was never silently rewritten | A trust promise competitors cannot make; corrections stay visible by design | R, trust | Code |
| 2 | **Publish the memory test.** Release a reproducible 300-turn recall benchmark for AI story apps and report everyone's score, ours included | Owning the yardstick makes memory the category's deciding feature | Market | Time |
| 2 | **Season pass.** One price for a finite season (e.g., 300 turns plus book export), no subscription | Reaches players who refuse subscriptions, with bounded model cost | Market | None |
| 3 | **Novelty-proportional length.** Output budget scales with what the turn actually changed: state changes, new facts, new entities. A quiet beat gets two sentences; a revelation gets room | Pacing that feels human, and the largest remaining cut to output tokens, which cost 5x input | T, H | Code |
| 3 | **Input-length mirroring.** Reply length and density follow the player's own style; terse players get terse scenes | People match each other's register; saves tokens for players who want speed | T, H | Code |
| 4 | **Sensory anchors.** Each high-salience event stores one concrete sensory detail from its scene (burnt honey, a cracked bell). Callbacks use the anchor: "it smells like that night" | Memory surfaces the way human memory does, through the senses, for about 20 bytes per event | H, R | \~20 B per event |
| 4 | **Default elision.** Cards render only fields that differ from per-type defaults cached once (alive, unhurt, at home) | Most fields on most cards are defaults; they stop costing tokens | T | Code |
| 5 | **Spin tags.** Each character's memory of an event carries a one-byte slant (self-serving, fearful, bitter, romanticised). Canon stays exact; the NPC retells it their way | Subjective memory without storing alternate histories; two witnesses disagree naturally | H, D | 1 B per belief |
| 5 | **"Who would know?" leads.** When the player wonders about something, the inheritance index finds reachable characters who hold the claim and offers them as leads | Investigation gameplay driven entirely by the knowledge index, zero tokens | R, H | Code |
| 5 | **Corroboration.** Belief strengthens when a claim arrives from independent sources and weakens with each hop from a single source | Rumors behave like rumors: repeated hearsay convinces, one source does not | H | Code |
| 6 | **The unsaid channel.** The NPC voice may return a private note of what the character thought and did not say; it is stored as a private claim and can surface later ("I wanted to tell you that night") | Subtext gets memory; reveals pay off things the player sensed but never saw stated | H, R | \~30 tokens when used |
| 6 | **Cache keep-alive.** If the player is still active near the 5-minute cache expiry, send a minimal request to refresh it: about $0.0009 on Sonnet against $0.0225 to rewrite a 9k scene block | Uses the cache's free-refresh rule as a cost tool | T | Code |
| 7 | **Anniversaries.** On in-game anniversaries of high-salience events, affected characters may mark them: a closed shop, a toast, a sharp mood | The calendar becomes a memory trigger; history feels lived in | H | Code |
| 7 | **Habit residue.** A significant event can leave a lasting habit on an NPC ("keeps a bucket of water by the forge since the fire"), stored as a fact and shown in later scenes | Characters change in small, visible ways because of what happened | H | Code + 1 fact |
| 8 | **Complication ledger.** A success at a cost creates a deferred complication with a trigger (returning to a place, meeting a person, a date) instead of an immediate penalty | Consequences come back later, the way stories work, using the scheduler that already exists | H, R | Code |
| 8 | **NPCs learn your tricks.** Using the same trick on the same character again raises its difficulty, counted from postings | Memory drives challenge; a repeated bluff stops working | H, R | Code |
| 9 | **Return diffs.** On every return to a place, the packet gets a short "since you left" list computed from events there since the PC's last visit | Places visibly change between visits for about 40 tokens, with no model call to work it out | H, T | Code |
| 9 | **Persistent weather and season** as small state used by vignettes and scenes | Continuity of atmosphere across scenes; stops random weather changes | H | Code |
| 10 | **Mood-modulated fingerprints.** Each NPC has a short-term mood (anger, fear, warmth) that decays over game hours and shifts their fingerprint targets: shorter sentences when angry, more questions when anxious | Emotion shows in how a character speaks, and code can check it | H | Code |
| 10 | **Tension rhythm.** Narration sentence-length targets follow scene tension: long and loose when calm, short when danger rises | Prose rhythm that tracks the moment, measured not hoped for | H | Code |
| 10 | **Sociolects.** Seeding generates 10–20 words of slang, greetings, oaths and idioms per culture or city; residents use them at set rates | Places sound different; worldbuilding lives in speech | H | Seeding only |
| 10 | **Sense rotation.** Code tracks which senses narration uses and nudges toward the neglected ones (smell, touch, temperature) | Breaks the sight-only habit of model prose | H | Code |
| 11 | **Anchor questions at seeding.** Three personal questions (who you left behind, what you regret, what you want here) become hooks and threads | Personal stakes from turn one, written by the player | H | Seeding only |
| 11 | **Dramatic irony scheduler.** The Showrunner finds claims the player knows and a character does not, or the reverse, and plans scenes that use the gap | A storytelling device built directly on the knowledge index | H | Batch |
| 12 | **Loose-threads card.** When the player leaves, a short list of open promises, threats and debts from open items | Memory as the reason to come back, forward-looking where recaps look back | R, H | Code |
| 13 | **Split-visibility frames.** Each archived turn is two frames: public (scene) and private (events and secrets). The client reads public frames straight from storage with short-lived signed URLs; private frames never leave the server | History reading bypasses the server entirely while secrets stay server-side | D | Code |
| 13 | **Frame-delta sync.** The client mirror and the archive use byte-identical frames, so a turn is stored and synced once and never re-encoded | One encoding for storage, sync and recall | D | Code |
| 14 | **Prefix sharing across campaigns.** The static rules block is identical for every campaign on a model, so it is written to cache once and read by every active campaign within its lifetime | The most expensive cache write is shared by everyone online | T | Code |
| 15 | **Time-machine regression.** Re-run consented real campaigns' turns through new prompts or models offline and diff decisions and citations | A regression corpus of real play, not synthetic scripts | R | Batch |
| 15 | **Human-likeness panel.** Reviewers sort a blind mix of human-written and generated NPC lines; target: no better than chance | A direct measure of the humanization goal | H | Reviewer time |
| 16 | **Graceful-degradation switches.** Each subsystem (inheritance, oracle, recall tool, style checks) has a kill switch with a defined fallback | A failing feature degrades play instead of stopping it | Reliability | Code |

**Caveats.** Prefix sharing depends on the provider caching identical prefixes across requests from the same account; confirm before relying on it. Split-visibility frames need the frame index split in two and signed URLs that expire within minutes. Gains here are design estimates; each should earn its place through the metrics in section 15.

## Sources

Working history and full research trail: [Persistent Isekai: Expanded Design (v1)](Design_v1_working_history.md). Vendor benchmark figures are self-reported; storage and compression figures come from local tests on public-domain text and synthetic events.

- Memory research: [LongMemEval](https://arxiv.org/pdf/2410.10813) · [LongMemEval follow-up](https://arxiv.org/pdf/2605.12493) · [MemoryAgentBench](https://arxiv.org/html/2507.05257v1) · [Zep / Graphiti](https://arxiv.org/pdf/2501.13956) · [Generative Agents](https://arxiv.org/pdf/2304.03442) · [Chroma context rot](https://www.trychroma.com/research/context-rot) · [Lost in the Middle](https://arxiv.org/abs/2307.03172) · [Anthropic contextual retrieval](https://www.anthropic.com/news/contextual-retrieval) · [ConStory-Bench](https://arxiv.org/html/2603.05890) · [Memory consolidation study](https://arxiv.org/abs/2605.12978)
- Storage: [SQLite FTS5](https://www.sqlite.org/fts5.html) · [Postgres TOAST](https://www.postgresql.org/docs/current/storage-toast.html) · [zstd](https://facebook.github.io/zstd/) · [Crunchy, Postgres multi-tenancy](https://www.crunchydata.com/blog/designing-your-postgres-database-for-multi-tenancy) · [Cybertec, too many tables](https://cybertec-postgresql.com/en/too-many-tables-are-bad) · [Cloudflare R2 pricing](https://developers.cloudflare.com/r2/pricing/) · [Backblaze B2 pricing](https://www.backblaze.com/cloud-storage/pricing) · [Supabase pricing](https://supabase.com/pricing) · [GitHub repository limits](https://docs.github.com/en/repositories/creating-and-managing-repositories/repository-limits)
- Model usage: [Model pricing](https://platform.claude.com/docs/en/about-claude/pricing) · [Prompt caching](https://platform.claude.com/docs/en/build-with-claude/prompt-caching) · [Batch processing](https://platform.claude.com/docs/en/build-with-claude/batch-processing) · [DeepSeek pricing](https://api-docs.deepseek.com/quick_start/pricing) · [Together pricing](https://www.together.ai/pricing) · [Anthropic Commercial Terms](https://www.anthropic.com/legal/commercial-terms)
- Market: [Wrtn OOC launch release](https://www.businesswire.com/news/home/20260415199414/en/Wrtn-Technologies-Unveils-its-AI-Interactive-Storytelling-Platform-OOC-The-Playable-Anime-in-North-America) · [OOC on the App Store](https://apps.apple.com/us/app/ooc-the-playable-anime/id6761247061) · [OOC on Google Play](https://play.google.com/store/apps/details?id=com.newai.ooc&hl=en_US) · [Sacra on Wrtn](https://sacra.com/c/wrtn/) · [Wrtn Series C](https://www.digitaltoday.co.kr/en/view/96553/wrtn-raises-series-c-100-billion-won-valued-at-1-trillion) · [AI Dungeon plans](https://help.aidungeon.com/faq/membership-plan-overview) · [NovelAI subscription](https://docs.novelai.net/en/subscription) · [Isekai Zero transparency](https://docs.isekaizero.ai/books/transparency/export/html)
