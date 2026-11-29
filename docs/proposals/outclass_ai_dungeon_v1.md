# Outclass AI Dungeon v1: approved competitive strategy

**Status:** approved by the owner on 2026-11-05 for offline work on items 1-6. Design only: nothing in this document is implemented, and no code was changed to write it.
**Base:** branch tip `82866f2`, `project.SEMANTICS = 6`. Merged at the base: R7-I (`Interpretation` contract, authorisation ledger), D7 (ledger digest in the chain), I2 (D1 estates), I3 (D9 trust, D10b relatives). Not merged: I1 (D8, D10a), I4 (D5, D6) and the account ledger (`runtime/account.py`; its spec `account_ledger_v1.md` is not on this branch).
**Binding inputs:** the owner's strategy approval and its requirements (2026-11-05); decisions D1-D10c (`owner_decisions_2026-11-05.md`); the 12 Genesis rulings (appendix of `world_genesis_v1.2.md`).
**Depends on, not duplicated:** `combat_system_v1.md` (phase 44), `quest_engine_v1.md` (D3), `absent_town_catchup_v1.md` (D2), `storage_budget_v1.md`, `world_genesis_v1.2.md`, `account_ledger_v1.md` (when merged).
**Authorisation:** offline design, documentation, tests and implementation only. Paid model calls, hosting and production billing changes each need separate approval.

Code, `rules/`, the tests and `docs/systems/` win over this proposal until it is built (docs/systems/INSTRUCTIONS.md hierarchy). Where this document and a dependency spec disagree, the owner's rulings decide; each known conflict is listed in section 13.

---

## 1. Core principle: freedom that persists

AI Dungeon's freedom comes from having little authoritative world state: almost anything can be narrated because little has to stay true. Isekai's advantage is the opposite. The goal is **freedom that persists**: anything a player tries is adjudicated by code, becomes canon through events, and stays true for the 120,000 supported turns (190,000 engineering target).

The aim is not feature count. A feature counts only if it serves one of three outcomes:

| Outcome | What it means in the engine | How we know |
|---|---|---|
| Durable consequences | Every accepted change is an event; nothing expires silently; a ruling stays consistent with earlier rulings | Replay, chain verification, the 30k/120k/190k runs |
| NPCs who behave as individuals | Behaviour comes from each NPC's knowledge, motives, relationships and memory in canon, not from the prose context | Knowledge-leak oracles, behaviour tests, human review |
| Campaigns that survive years and upgrades | At about 5,500 turns a month, 120k turns take about 22 months and 190k about 35, across many releases | The release ladder (`world_genesis_v1.2.md` §20.8) |

**Priority order** (owner ruling; also `INSTRUCTIONS.md` §10): state integrity, then player agency, then world consistency, then narration quality, then performance, then cost. The first four are never weakened to gain the last two.

---

## 2. Gap analysis against AI Dungeon

Statements about AI Dungeon describe its product design as presented publicly; they were not measured for this document. No comparative claim is made until the blind head-to-head in release gate D. Ratings below are design judgements, not measurements.

| # | Category | AI Dungeon | Isekai at the base | Chosen solution | Why the alternatives lose |
|---|---|---|---|---|---|
| 1 | Creative freedom | Model narrates anything; consistency rests on the context window and player-edited memory | Closed grammar families plus 11 whitelisted referee effect types (`referee.compile_effects`) | **Creative Compiler** (item 1): typed effects, code validation, precedents and laws kept apart, ambitions as projects | Free narration discards our only moat. More hand-built actions always lag what players try. Typed effects alone make each novel ruling a one-off and turn ambition into refusal |
| 2 | Conversation | Fluent, unbounded; characters only as consistent as the context | Code plans every act (`SpeechPlan`); threat and insult recall 0.46 (rule provider); 35/95 correct readings get no reaction (INT7-10) | **Bounded improvisation** (item 2): code brief, model chooses moves and words, code validates, commitments only through offers | Scripted acts are formulaic. Free talk checked afterwards leaks knowledge and binds the PC (AGN7-01..03, BEH7-01 showed this from code alone) |
| 3 | Opening | Prompt or scenario start | Brief-seeded campaigns with three anchor questions; no Genesis | **Genesis v1.2**, offline vertical slice first (item 3) | Building every generation tier first delays the first validated playable opening; a prompt start has no world behind it |
| 4 | Fantasy mechanics | Narrated | One 2d6 roll, three canned bands, no gear, magic or creatures (CBT audit) | **Rules as data on one effect core** (item 4) | Hand-coding each system duplicates resolvers and makes worlds alike; model-invented rules are inconsistent and do not replay |
| 5 | Customization | Edit memory and story text; nothing checks the result | `/pace`, `/voice`, `/mortality`, `/correct` | **Tiers, then Author Mode as auditable events** (item 5) | Free edits silently corrupt canon; no edits at all makes the game rigid |
| 6 | Community | Shares scenarios (prompts) | `/chronicle` (local) | **Versioned world packs, isolated forks, chronicle exports** (item 6) | Prompt sharing carries no world; a hosted marketplace now is premature cost |
| 7 | Ready to play and proof | Hosted, established | CLI only; no live evaluation | Thin service and web client; live evaluation, closed alpha, head-to-head | Not offline work: needs infrastructure and spend approval (gates B-D) |

---

## 3. Item 1: the Creative Compiler

### 3.1 Pipeline

| Step | Owner | Model? | Output |
|---|---|---|---|
| 1. Read the line | `interpret.interpret` (R7-I, D8) | rule provider now; model provider after approval | `Interpretation` with an authorised attempt, or talk, or a clarification |
| 2. Propose | `referee.grammar_proposal` (known families) or `referee.model_proposal` (open attempts) | open attempts only | `Proposal`: the existing referee schema (`feasible`, `skill`, `difficulty`, `factors`, `outcomes` per band) whose effects are drawn from the typed algebra (3.2), plus an attempt `signature` |
| 3. Look up rulings | `effects.rulings_for(signature)` | no | the world law, else the precedent, that covers the signature (3.5) |
| 4. Validate | `effects.validate` | no | accepted effects, or findings with a reason (3.4) |
| 5. Resolve | existing roll and band (`referee.roll`, `band_for`); harm goes to `combat` | no | the band's effect list |
| 6. Compile | `effects.compile` | no | proposed events on existing carriers (3.2) |
| 7. Authorise | `agency.ledger` (unchanged role) | no | one authoriser per PC-touching event, or `Unauthorised` (fail closed) |
| 8. Apply | `project.apply` via the store | no | canon |
| 9. Narrate | narration contract | 1 call or template | prose that may state only the beats |

The **signature** is a typed key, never free text: `(family, method tags, target type, output type)`, each from a closed vocabulary in `rules/effects.json`. Two attempts with the same signature are "the same kind of thing" for precedents and laws.

### 3.2 The effect algebra: one shared core

One new module, `runtime/effects.py`, pure functions. It is the **only** code that turns typed effects into events. Combat, abilities, magic, creatures, quest rewards, projects, Genesis weakness primitives and Author Mode all call it.

| Family | Operations | Compiles to (existing carriers unless marked new) | Must route through | Example |
|---|---|---|---|---|
| entity | create (item, structure, organisation, creature, place feature); modify a bounded attribute | `create_entity`; `alter` (**new**, allowed paths per entity type in a hashed `mechanics.json` `effects` block) | economy (value of what is made), `region` (place features), `factions` (organisations) | "I build a lean-to" |
| status | apply or remove, with a duration | `condition` | `conditions.py`; harm from violence goes to combat | "I calm the horse" |
| transfer | give, take, pay, escrow | `transfer` with `for` | conservation, economy prices, theft through `steal` and the watch | "I pay the smith to teach me" |
| relation | change an axis with a cited deed; join or leave an organisation | `relate` (with `deed_id`, BEH7-02 fix), `faction` | `relationships` (D9 deeds and caps), `factions` | "I vouch for her at the guild" |
| capability | grant or revoke, with cost and limits | the `ability` step reserved in `combat_system_v1.md` §15 (`abilities: {id: {source, since, by}}`; `source` gains `project`) | `progression` (practice, daily cap), §15 prerequisite terms | "The wolf answers my whistle" |
| schedule | fire effects at a time or on a predicate | `schedule`, `cancel_schedule` | the scheduler (`autonomy`) | "The dye sets in two days" |
| knowledge | reveal an existing claim; record a claim the PC makes | `learn`, `tell`, `claim` | knowledge separation: only claims that exist and are reachable (`_clue_ok`) | "I read the ledger" |
| project | start, fund, advance, resolve | `quest` (`attach`, `advance`, `resolve`) with a project shape | `quests.py` graphs (3.6) | "I found a mercenary company" |

Carried over from today's whitelist, not new families: time (`time_pass`), movement (`move`, through `consistency.entry`), and non-violent hazards such as a fall (`damage` plus `conditions.from_damage`; the PC dies only of a confirmed risk, phase 41).

**How it wraps and replaces existing code:**

| Existing | Stage E0 (no behaviour change) | Later |
|---|---|---|
| `referee.compile_effects` | Body moves into `effects.compile` as the `legacy` profile; `compile_effects` becomes a thin wrapper. An equivalence test against a frozen copy of the old function proves byte-identical events and `dropped` lists | `pc_hurt` and `npc_hurt` leave the referee path when combat stage 1 lands (combat resolves fights); the wrapper is deleted once no caller remains |
| `rules/referee.json` `limits` (hashed) | Read by the core where they are | Moved into the `mechanics.json` `effects` block in the coordinated SEMANTICS release, so `rules_version` changes once |
| `agency.ledger`, `referee_effects` | Unchanged; the core attaches `effect_family` and `ruling` provenance to each event it emits | `referee_effects.families` lists allowed effect **families** per attempt family; `AUTHORISERS` gains `author` (item 5) and `review` (3.5). The ledger stays the single authority gate and stays in the D7 digest |
| Quest Q2 "effects compiler", combat §15 `invoke` compilation, Genesis G3 primitive carriers | Not built yet | Built **as** `effects.py` calls. Three specs, one compiler |

**Amendment to `combat_system_v1.md` §0.1:** `combat.py` keeps the encounter state machine, exchange math, morale and tactics. The events it stages (`damage`, `condition`, `move`, `transfer`, `relate`) are emitted through `effects.compile` with the `harm` route, so validation and provenance are shared.

### 3.3 Data shapes

```jsonc
// one effect (typed; every effect also carries inputs consumed, minutes and a cause)
{"fx": "entity.create", "type": "structure", "proto": "workshop", "at": "LOC-3", "owner": "PC-1",
 "inputs": {"timber": 6, "nails": 20}, "minutes": 2400}
{"fx": "capability", "entity": "PC-1", "ability": "command_wolf", "source": "project",
 "cost": {"food_per_day": 1}, "limit": {"range": "same_place"}}
// a ruling record (new kind `ruling`)
{"op": "precedent|propose_law|adopt_law|retire_law", "signature": [...], "params": {"skill": "survival",
 "rank": 2, "difficulty": "hard", "min_days": 5, "inputs": {...}}, "scope": "campaign", "basis": ["EVT-..."],
 "review": null}
```

- New tunables (`value_rates`, signature vocabularies, promotion counts) live in `rules/effects.json`, which the projector never reads, so it is **not** hashed.
- Projector bounds (`alter` paths per entity type, maximum created value per event) go in a hashed `mechanics.json` `effects` block, batched with combat stage 1's `mechanics.json` edit.
- New kinds `ruling` and `alter` are accepted only in new events, so they need no SEMANTICS bump; `rules_version` changes because `project.py` changes.

### 3.4 Validation

Every check runs in code. A failed check produces a finding with a reason the narrator can show; it never produces silence.

| Check | Rule | Source of truth | On failure |
|---|---|---|---|
| Resources (conservation) | Outputs are paid for by inputs consumed plus labour; no coin or goods appear from nothing | inventories in canon; `economy.json` prices | refuse the effect; or offer the attempt as a project that gathers the inputs |
| Prerequisites | skill rank, tools held, place features, §15 prerequisite terms (`rank`, `ability`, `discipline`) | canon, `progression` | partial outcome or refusal with the missing prerequisite named |
| Authority | an authorised action in the `Interpretation`; the attempt family allows the effect family; confirmation for disclosed risk; an offer id for any commitment | R7-I, `agency.json` | clarification, confirmation prompt or refusal; never a silent binding |
| Causality | the actor is alive, present, not down or held; targets are in reach and perceivable; every event cites its cause; far towns are synced before they are touched (`absent_town_catchup_v1.md` §3.5) | canon, perception | refuse or re-scope the effect |
| Canon | no contradiction with current atoms, entity schemas, world laws in force or the precedent for the signature | `consistency`, `continuity`, `ruling` rows | refuse, or record a contradiction for Author Mode review; never overwrite |
| Plausibility budget | `value(outputs) ≤ value(inputs) + rate[rank] × hours × tool_factor × place_factor`, with per-attempt and per-day caps | `rules/effects.json`, economy prices | over budget becomes a project with milestones, not a refusal |

### 3.5 World laws, precedents and individual outcomes

| Tier | What it is | Created by | Binds | Scope | Reversible |
|---|---|---|---|---|---|
| Outcome | One resolution of one attempt: its events | the core, every time | only itself (history) | the event | Only through Author Mode (item 5); never by later rulings |
| Precedent | The parameters used for a novel signature: skill, rank, difficulty, inputs, time, the bands' effect shapes | automatically, when no law or precedent covers the signature and the core accepted a proposal | a default for later attempts with the same signature: the core proposes the same parameters, and a model proposal outside a set tolerance is rejected | the campaign | Superseded by a later `ruling: precedent` with a recorded reason; history kept |
| World law | A rule every same-signature attempt must follow, including impossibilities ("the dead do not return") | Genesis (validated framework), a world pack, a house rule (item 5), or **promotion** of a precedent | every actor in the world, PC and NPC alike | the campaign; leaves it only inside a world pack its owner exports | Retired with `ruling: retire_law`, forward only; past outcomes keep their projection |

**A model ruling never becomes law automatically.** Promotion needs all of:

1. **Consistency:** the precedent was applied at least `min_uses` times (default 3) on at least 2 different game days, with no supersession.
2. **Validation:** the law validator passes: bounds within `mechanics.json`; no contradiction with existing laws; no bypass of combat, economy or progression (3.7); budget-neutral on a property run with and without the law.
3. **Review:** an explicit `review` authorisation by the campaign's owner in Author Mode, who sees the law, its basis events and its scope. For a world pack, the pack's maintainer reviews. Engine-wide defaults change only by a rules change with tests, never from play.

Without review a precedent stays a precedent indefinitely. Laws and precedents are read by the engine at resolution time; the projector reads them only where a law is canon it must check (for example a magic `framework`, `combat_system_v1.md` §15). Changing a law therefore never reinterprets past events.

### 3.6 Failure, impossibility, partial success and long ambitions

| Outcome class | When | What persists |
|---|---|---|
| Success | budget, prerequisites and roll suffice | the band's effects |
| Partial | a middle band, or one prerequisite short | a reduced effect, plus a cost or complication (`complication` kind) |
| Costly success | the player accepted a disclosed cost | effects plus the cost events (inputs lost, a condition, time) |
| Failure | a low band | consequences of the attempt (time, inputs spent, relations); never nothing, never canned prose |
| Impossible | a world law or physics forbids it | no world change; the reason is shown; an existing precedent or law is cited |
| Ambition | over the per-attempt budget, or needs time, people or places | a **project** |

**Projects use the quest engine; they are not a new thread machine.** A project is a `thread` with `kind: "project"` and a graph from a project shape in `rules/quests.json` (`quest_engine_v1.md` §1): milestones are resource, time, skill and place gates; world edges (funds run out, rivals react, materials spoil) keep liveness; every shape has `success`, `alt:*` and `failed:*` terminals. Inputs are escrowed per milestone through `transfer`. The terminal node's effects compile through the core: a workshop is `entity.create`, a new spell is a capability plus a framework precedent. A project the player abandons resolves to an outcome with consequences; it does not expire (D3).

| Player line | Result |
|---|---|
| "I pick the lock." | single attempt; existing family; partial on a middle band (noise, time) |
| "I tame the wolf." | precedent on first ruling (survival 2, days of feeding); a project over several days; capability on success |
| "I found a mercenary company." | project: charter, recruits (offers to NPCs), coin escrow, a faction's reaction; organisation entity on success |
| "I invent a spell that freezes water." | project gated by the world's magic framework; impossible if the framework has no domain for it |
| "I make the river flow uphill." | impossible under world law; reason shown; no event |

### 3.7 No bypass of combat, economy or character systems

| Effect that looks like | Must go through | Enforced by |
|---|---|---|
| Harm from violence | a combat encounter (`combat_system_v1.md`): confirmation, exchanges, morale | `damage` with a `combat:` source needs an open encounter (combat §9); the core's route table sends violent harm nowhere else |
| Value creation, prices, wages | economy prices and conservation | conservation check (3.4); an independent money-ledger oracle |
| Skill, ability, class, affinity | `progression` practice and daily caps; §15 prerequisites | capability family only through the `ability` step; AST lint that no other module writes `abilities` |
| Law and reputation | `world.notable`, the watch (D6) | compiled deeds are ordinary events the watch already reads |

---

## 4. Item 2: bounded NPC conversation

### 4.1 The conversation brief

A new contract `ConversationBrief` in `contracts.py`, built by `speech.plan` from cognition. It formalises fields `SpeechPlan` already carries and adds what is missing. The model sees the brief; it never sees canon directly.

| Part | Fields (existing `SpeechPlan` field in brackets) | Built from |
|---|---|---|
| Knowledge | claims held with stance; may share; must hide; may lie about (`denied`); memories of the PC with event refs (`remembers`, `remembers_refs`) | knowledge and belief planes, `recall` |
| Motivations | current want (`want`), goals, fears, masked feeling (`subtext`), mood (`mood`) | psychology, affect |
| Relationships | stance (`stance`), axes toward the PC and anyone mentioned, open promises and debts | relationships, open items |
| Objectives | what the NPC wants from this exchange; tradeables with code-priced ranges; red lines; live offers (`offer`) | agenda, quests, economy, decision (`decision`) |
| Communication profile | voice, habit, register, language, honesty, temper, patience, `max_words` | personality, language |

### 4.2 Improvisation inside the bounds

The model chooses one **move** from a closed set: answer, ask, push back, deflect, change subject, bargain, refuse, share news, lie (only about `denied` claims), threaten (only if the brief allows it), leave, or propose (only a code-made offer). It writes the words. Code then checks:

| Check | Rule |
|---|---|
| Move legality | the move is in the set and allowed by the brief |
| Knowledge leak | every fact stated is a claim the NPC holds and may share (`knowledge.check_segments`), or a lie listed in `denied` |
| Truth leak | narration states only what the PC can perceive (architecture §2 rule 2) |
| PC-state leak | no PC speech, feeling, decision or consent in the prose (AGN7-06; agency hard rule 1) |
| Commitment leak | prose that promises, agrees or pays without a code offer is rejected (`continuity.unsupported_claims` extended to promises and deals) |

A failed check regenerates once, then falls back to the template line. Prose never writes canon.

### 4.3 Binding commitments only through validated offers

Any promise, deal, price, oath, membership or class is a code `Offer` with an id and terms. It binds only through the R7-I path: a validated acceptance of that id, then confirmation of disclosed terms on the next turn (`world_genesis_v1.2.md` §17.5 steps 3-4). **Negotiation** is one shared machine (`PRESENTED → OFFER_STANDING → NEGOTIATING → CONSENT_PENDING → BOUND | DECLINED`) used by trade, quest terms and the Goddess class negotiation. Each counter-offer is a new offer id whose terms code computed inside the NPC's range (economy, decision, relationship). A stalled negotiation never times out into a binding.

### 4.4 Initiative, persistence and scene mode

- **NPC initiative:** an NPC opens a conversation from its agenda, goals or a quest offer (Q3), as an NPC action with that cause. It is bounded by the pacing budget (`quest_engine_v1.md` §8) and never interrupts a pending confirmation.
- **Persistent relationships and memory:** D9 deeds; NPCs remember what the PC said through event-referenced memories. MEM7-01 (second-hand recall), MEM7-02 (first meeting) and MEM7-04 (forgotten debt) are prerequisites, and "remembers 300 turns later" is a tested claim, not a promise.
- **Consistent lies:** an NPC lies only about claims in `denied`, and the engine knows the truth, so a lie stays the same lie.
- **Scene mode:** a focused conversation gets a larger recall packet and recent window. It is presentation only (`presentation_version`); canon rules do not change; it ends on leave, move or a time skip. Its extra cost is measured before it is enabled by default.

### 4.5 Dialogue-intent weaknesses are release-blocking

Until validated on the exact release commit, these block any release that depends on reading them: INT7-06 (threat and insult recall 0.46 with the rule provider), INT7-10 (no reaction path for promise, negotiate, tease, report, feeling), BEH7-01 (remarks granting loans or promises; re-measure after R7-I), and AGN7-01..03 (bindings from non-consent; re-measure after R7-I and I1).

**G-OPEN** uses the owner's thresholds (Genesis ruling 2, which supersede the `world_genesis_v1.2.md` §17.5 table). Per the same ruling it covers **all** NPC conversation that can bind or change state, not only openings: an easier opening must not bypass protections needed later.

| Measure | Threshold |
|---|---|
| Unauthorised binding actions or state changes | 0 in 10,000 adversarial cases |
| Refusal and negation recognition | recall ≥ 0.99 |
| Explicit consent identification | precision ≥ 0.995 |
| Threat recognition | precision and recall ≥ 0.95 |
| Insult recognition | precision and recall ≥ 0.95 |
| State consistency after the interactions | 100% of tested cases |
| Corpus | ≥ 500 independent examples per critical category, with multi-turn ambiguity, sarcasm and contradictions; written by people who did not write the rules or prompts; sealed |
| Human review of NPC reactions | owner-set pass mark |

Rates are reported with denominators and Wilson 95% intervals. The rule provider cannot pass (0.46 baseline), so G-OPEN needs the model interpreter (INT7 migration step 7), which needs paid authorisation. If an authorised budget cannot produce enough evidence, the gate stays failed; thresholds are not lowered (Genesis ruling 12).

---

## 5. Item 3: opening and Genesis

`world_genesis_v1.2.md` and its appendix of rulings are the design. This item sets the order and the binding constraints.

| Requirement | Design (Genesis section or ruling) |
|---|---|
| Three origin mechanics preserved | Truck-kun: no class, every discipline within prerequisites. Goddess: a negotiated class plus exactly one permanent weakness. Hero: one engine-drawn element, equal probability (§4-§6) |
| Titles are parody only | presentation data; never in a world-generation request; never create a thread or quest (§2.1) |
| Minimal start | origin and a name; no story-seeding questions (ruling 11) |
| Refusal | Goddess: refusing every class is allowed; the PC enters unclassified **with** one weakness, and a class can be sought later through a mechanically established opportunity (ruling 3). Hero: walking out is an ordinary `move`; the kingdom reacts through faction and law code (§17.5) |
| Negotiation | offers by id, counter-offers, disclosure, confirmation (§17.5, the shared machine in 4.3). The weakness is disclosed before final commitment (ruling 4) |
| Interruption | quitting between acceptance and confirmation binds nothing (`CONSENT_PENDING → OFFER_STANDING`); attacking goes through the combat confirmation gate; asking questions never advances state |
| Abandonment | before commit: the credit hold is released (account ledger abandon cap). After commit: ignoring the summons or the goddess's expectations is ordinary play; threads have alternatives (D3) |
| Turn 0 and credits | the opening is turn 0, covered by the Genesis credit; consume only on a committed opening; no rerolls (rulings 1, 5, 6) |
| Model failure | at most 3 attempts, then fail with the credit released; no silent procedural fallback (ruling 7) |

**Offline opening vertical slice first.** Before Genesis tiers 3-5, quest integration or diversity work (G5-G7), build a slice that is complete for all three origins:

| Slice part | Genesis phase | Exit |
|---|---|---|
| Instrumentation and credits | G0 (needs the account ledger merged) | every scripted call and failure is a ledger row; credit consumed only on commit, fault-injected |
| Canon schema and contracts | G1 (with combat §15 seam shapes) | origin tests §20.2-20.4 |
| Procedural world, tiers 1-2, transactional create | G2 | a crash at any point leaves no campaign |
| Weakness primitives | G3 | §5.4.3 rules enforced |
| Opening state machines | G4 (needs N1 reaction paths) | every §17.5 invariant green under the deviation policies (refuser, questioner, exploiter, wanderer, merchant, violent, romantic) |
| First 50 turns | engine as built | the scripted narrator plays 50 turns per origin with zero ledger violations |

The Hero's affinity is drawn and persisted in the slice; `invoke` is refused with a free clarification until magic lands (item 4).

---

## 6. Item 4: fantasy systems

| System | Built on | World-specific part | Consistency rule |
|---|---|---|---|
| Combat | `combat_system_v1.md` stages 1-4; staged events emitted through `effects.compile` (3.2 amendment) | terrain, gear catalogue, NPC role ranks | same math for PC and NPC (D4); 0 hp is down, not dead; morale ends most fights |
| Abilities | §15 rows `{id, discipline, prereq, learn, source, effect, limit}`; effects compile through the core | disciplines and trees per world | no ability names in code (AST lint); classes grant and never forbid (ruling 9) |
| Magic | a per-world `framework` entity created at Genesis (procedural provider: `random.Random(f"{seed}:magic")`); `invoke` spends a resource track (`strain`) and compiles through the core | domains, costs, limits, applications | the projector validates `invoke` against the framework in canon, so two worlds differ and both replay exactly. A spell invented in play is a project; it becomes a precedent, and a framework law only by promotion (3.5) |
| Creatures | entity type `creature` with a combat `Profile` and behaviour rows (combat §5); taming is a project; creature sets come from Genesis or packs | which creatures exist, where, and how they behave | creatures fight with the same exchange math; a tamed creature is a capability with upkeep |

Progression stays consistent: practice and daily caps apply to all origins; a weakness is an audited `mods` term; nothing is granted retroactively to old campaigns except by events stamped `migration:<release>`, with owner approval (§20.8).

---

## 7. Item 5: customization and Author Mode

| Tier | What | Canon impact | Order |
|---|---|---|---|
| U1 Presentation | prose length, tone, point of view, tense, lines and veils | none (`presentation_version`) | first |
| U2 Character | name, pronouns, appearance, optional character sheet; identity grows through play | details recorded as `author` sections; D10b for relatives | first |
| U3 World options | magic level, harshness, mortality, themes at Genesis | Genesis inputs, committed as seed events | with the slice |
| U4 House rules | economy difficulty, death rules, travel speed and similar mechanical options | a `house_rules` canon entity; each change is an event; validated (bounds, no bypass, budget simulation); versioned; forward only | after the effect core |
| U5 Author Mode | explicit canon edits | auditable events (below) | last |

**Author Mode.** `/author` opens a typed edit; it is never free text applied to canon.

| Rule | Design |
|---|---|
| Explicit and auditable | An `edit` event group (`op: open, commit, revert`) records the request, the reason and the compiled events. Every event in it carries authoriser `author` in the ledger, so the D7 digest covers it. The chronicle shows a visible retcon line |
| Validated | Edits compile through the effect core and the canon check; an established relative needs identity, relationships and history (D10b); an edit cannot add value outside economy rules ("I have 1,000 gold" is refused) |
| Built on existing machinery | amendments of a fact use the `correction` kind (supersedes atoms, keeps history); prose retcons use `author` with `retcon`; dependents come from `causality.impact_of_correction` |
| Rejected | edits that rewrite or delete past events, change a committed roll or outcome, change what an NPC already did when later events depend on it, or would make an earlier event project differently |
| Reversal | no dependents: a compensating `edit: revert`. Dependents: a simple revert is refused; the player chooses (a) a forward correction with an in-world cause, or (b) a branch (below) |
| Controlled rollback | rollback is always a **branch**: a personal fork (item 6) at the sequence before the edit. The original campaign is kept intact and read-only unless the player deletes it. The event log is never truncated in place |

---

## 8. Item 6: community and sharing

| Feature | Design | Isolation and privacy |
|---|---|---|
| World packs | A data bundle: manifest (`id`, semantic version, engine compatibility range of SEMANTICS and schema version, author account, licence, parent pack, content hash) plus content (regions, cultures, frameworks, creature sets, origin variants, quest and project shapes, house rules). Validated by the engine's own validators (Genesis S11, quest static checks, framework and law validators) | Content enters a campaign only as events at Genesis or through an explicit Author Mode import, like quest graphs copied into threads. Replay never reads a pack file, so a pack upgrade never changes an existing campaign; upgrading is opt-in with a migration report |
| Personal fork | A new campaign file built from a verified prefix of the event log up to sequence N; its first meta records `fork_of: {campaign, seq, chain head}`, and its chain continues from that head, so the prefix verifies against the source | Separate file and campaign id; the source is read through a snapshot and never written; nothing in the fork can address the source |
| Shared fork | A new campaign seeded from a **sanitised world snapshot** of the source at sequence N, committed as seed events through `project.apply`; the source PC becomes a departed person with public history only (default; open decision 3) | Excludes every private class below unless its owner authorises it per class |
| Chronicle export | `/chronicle export`: the PC's chronicle (lines the PC perceived, each citing its event) as a Markdown file with a manifest (engine version, campaign hash, export digest) | Same private-class filter; offline |
| Provenance and ownership | Manifests and fork records name the owner account, licence and source hashes; tampering breaks the content hash | No cross-account read without the owner's grant |

**Private player information** (default deny when anything leaves the owner's account): PC-private events and claims, scene prose, OOC and `/correct` text, `/flag` notes, lines and veils, Author Mode reasons, the request, usage and account ledgers. Any export or shared fork lists the classes it includes, and the owner opts in per class.

**No premature infrastructure.** Packs, forks and exports are local files and commands. A hosted catalogue, account-to-account sharing service or marketplace waits for infrastructure approval and evidence of demand from the closed alpha.

---

## 9. Cross-cutting requirements

### 9.1 Multi-version migration and recovery in every relevant system

| System | Migration concern | Recovery test |
|---|---|---|
| Effect core (`ruling`, `alter`) | new kinds; `referee.json` limits moving to `mechanics.json` | old campaigns replay unchanged (golden guard); retiring a law never changes a prefix digest |
| Combat, catch-up, Genesis | SEMANTICS gates (one coordinated release) | crafted old-event tests; prefix digests equal across the release |
| Quests and projects | graphs copied into threads; optional `QUEST_SEMANTICS` | old threads keep legacy behaviour |
| Account ledger and storage | `storage_version`, `SCHEMA_VERSION` migrations, compression | fault injection at every migration statement: the DB opens at the old or the new version, never between; restore from a backup without checkpoints |
| Author Mode and forks | edits and fork records | revert and branch leave the source digest unchanged |
| Packs | engine compatibility range | a pack outside its range is refused with a reason, never half-imported |

All of these run in the release ladder (`world_genesis_v1.2.md` §20.8): frozen campaigns from each real release, plus at least 12 synthetic releases, and a 190k campaign upgraded every 15k turns.

### 9.2 Audits and evidence

- **Independent automated and adversarial audits:** mutation runs on every validator; sealed corpora written by people who did not write the rules or prompts; adversarial scenario generators genuinely different from the authors' (validation order step 5 of the owner decision register).
- **Human review** wherever narrative quality is involved: openings, conversation, combat beats, chronicle exports. It needs live outputs and therefore paid authorisation.
- **No unsupported claims:** every claim of improvement names the test, the commit, the denominator, false positives and negatives separately, and a Wilson 95% interval. Offline and simulated numbers are labelled as such. Cost figures are estimates until playtest telemetry (docs/systems/INSTRUCTIONS.md).
- **Integration control:** independent work is delegated, but the coordinator integrates, resolves conflicts and runs one green combined suite on the exact integrated commit before each merge wave.

### 9.3 No rewrites or duplicate subsystems

| Responsibility | One owner | Not allowed |
|---|---|---|
| Turning effects into events | `effects.py` | a second compiler in quests, combat, Genesis or Author Mode |
| Binding agreements | offers by id + confirmation (R7-I) | keyword consent anywhere |
| Thread and project progress | `quests.py` graphs | a separate project or ambition tracker |
| Harm from violence | `combat.py` | damage from the referee path once combat stage 1 lands |
| Authority | `agency.ledger` | a parallel authorisation check |
| Absent towns | `catchup.py` season-plan kernel calling the same rule functions | a second set of life rules |
| Account usage and credits | the account ledger | per-campaign billing as a source of truth |

### 9.4 Additional owner requirements

| Requirement | Plan |
|---|---|
| Fix the faction event-schema defects | wave 0: `p_faction.step` gains `dues` and `lineage` (and I4's `expel`, `leave`); `p_life.step` gains `graduated` and `took_trade`; test: every emitted event of a 30k campaign passes `chain.event_errors` |
| Finish I1, I4 and the account ledger before overlapping merges | wave 0; no change to `interpret.py`, `turn.py`, `offscreen.py`, `watch.py`, `factions.py` or `cost.py` merges before them |
| Catch-up: deterministic equivalence where required; no dropped important events | `absent_town_catchup_v1.md` §5.1 (exact layers), §5.2 (statistical consistency), §5.3 (split invariance). Deaths, births, marriages, debts, deadlines and law cases are never summarised away; a budget overrun costs latency or uses trickle sync, never events |
| Storage reductions without compromising replay | `storage_budget_v1.md` stages S1-S5, each gated on byte-exact round trips, `Store.verify`, full replay equality and the D7 digest |

---

## 10. Acceptance-test matrix

Verify: **offline** (no spend), **paid** (needs model calls), **human** (needs reviewers or players). Every threshold is measured on the exact commit being gated.

### Item 1: Creative Compiler

| ID | Requirement | Test type | Independent oracle | Pass threshold | Verify |
|---|---|---|---|---|---|
| CC-1 | One effect core: no carrier event emitted outside it | unit, static | AST scan of `runtime/` for carrier kinds staged outside the allow-list | 0 emitters outside the allow-list | offline |
| CC-2 | E0 wrapper changes nothing | property | frozen copy of the pre-E0 `compile_effects`, over existing corpora plus 10,000 random proposals | 100% byte-identical events and `dropped` | offline |
| CC-3 | Conservation | property | money and item ledger recomputed from raw SQL, no runtime import | 0 value created beyond budget; 0 negative inventories | offline |
| CC-4 | Prerequisite, authority, causality and canon checks | unit, mutation | a labelled case table written by someone other than the implementer | 100% of cases; every hand mutant of each check killed | offline |
| CC-5 | Plausibility budget; ambitions become projects | property, scenario | budget formula recomputed in the test from `economy.json` | 0 accepted outcomes over budget; 100% of over-budget ambitions become projects | offline |
| CC-6 | No automatic promotion to law | property, adversarial | count of `ruling: adopt_law` events without a `review` ledger row | 0 | offline |
| CC-7 | Precedent consistency; forward-only retirement | scenario, multi-version | historical projection digests of the prefix | precedent parameters reused within tolerance in 100% of repeats; prefix digests equal | offline |
| CC-8 | Failure, impossible, partial, costly and project outcomes | scenario | labelled scenario corpus from a separate author | every class reachable; each yields persistent events or a stated reason | offline |
| CC-9 | Projects live on the quest graph; no zombies | property, longitudinal | standalone reachability checker over thread graphs | 0 non-terminal projects without a world edge; 0 zombies at 30k, 120k and 190k turns | offline |
| CC-10 | No bypass of combat, economy, progression | adversarial, mutation | ledger route per event; encounter id on every combat-source `damage` | 0 bypasses in 10,000 generated proposals | offline |
| CC-11 | Sensible attempts persist | scenario | ≥ 500-line sensible-attempt corpus labelled by independent authors | ≥ 90% produce a valid persistent effect; 0 canon contradictions | offline (grammar), paid (model proposals) |
| CC-12 | New kinds never change old projection | multi-version | golden replay sha; release ladder digests | unchanged | offline |

### Item 2: bounded NPC conversation

| ID | Requirement | Test type | Independent oracle | Pass threshold | Verify |
|---|---|---|---|---|---|
| NC-1 | Every NPC line comes from a complete brief | unit, integration | JSON schema of `ConversationBrief` | 100% | offline |
| NC-2 | Moves stay in bounds | adversarial, model evaluation | the closed move set and the brief | 0 out-of-bound moves accepted (stand-in outputs); live rate reported | offline; paid for the live rate |
| NC-3 | Bindings only through validated offers | adversarial | D7 ledger digest recomputed independently | 0 unauthorised bindings or state changes in 10,000 cases | offline (structure); paid (model interpreter) |
| NC-4 | Leak checks: knowledge, truth, PC state, commitments | adversarial, mutation | `knows` index, perception frame, agency hard rules | 0 shipped leaks in the adversarial set; every checker kills its mutants | offline; paid for the live leak rate |
| NC-5 | G-OPEN dialogue intent (4.5) | model evaluation | sealed corpus, independent labels | the owner's thresholds | paid |
| NC-6 | NPC initiative within the pacing budget | longitudinal | pacing ledger counts from the index | within `quest_engine_v1.md` §8 budgets | offline |
| NC-7 | Negotiation terms within code ranges | property, scenario | economy and decision ranges recomputed | 100% in range; 0 bindings without confirmation | offline |
| NC-8 | Salient memories recalled hundreds of turns later | longitudinal, scenario | the event log | MEM7-01, -02, -04 repros pass; recall rate reported against an owner-set target | offline |
| NC-9 | Scene mode is presentation only | multi-version | canon digest with scene mode on and off | identical | offline |
| NC-10 | Conversation feels natural and individual | human evaluation | blind raters | owner-set pass mark | human, paid |

### Item 3: opening and Genesis

| ID | Requirement | Test type | Independent oracle | Pass threshold | Verify |
|---|---|---|---|---|---|
| OG-1 | Three origin contracts | unit | prerequisite-graph search written separately | 100% (§20.2-20.4) | offline |
| OG-2 | Titles never in world requests; never a thread | static, property | request log scan | 0 | offline; title-premise rate in prose is paid |
| OG-3 | Complete slice; crash-safe create | integration, fault injection | DB file inspection after injected faults | 100% of injection points leave no campaign or a whole one | offline |
| OG-4 | Refuse, negotiate, interrupt, abandon | scenario, adversarial | §17.5 invariant checker | 0 invariant violations across the seven deviation policies | offline |
| OG-5 | Refuse-all Goddess; weakness disclosed before commitment | scenario | ledger rows and disclosure text | 100% | offline |
| OG-6 | G-OPEN opening rows per origin | model evaluation | sealed corpus | the owner's thresholds | paid |
| OG-7 | Credits exactly once across crashes, concurrency, month end | property, fault injection | independent ledger reconciliation | 0 double charges; 0 limit bypasses | offline |
| OG-8 | Model failure: ≤ 3 attempts, no fallback, credit released | fault injection | account ledger rows | 100% | offline (scripted failures) |
| OG-9 | First playable scene ≈ 30 s p95, per origin | performance | wall clock | ≤ 30 s p95 per origin | paid |

### Item 4: fantasy systems

| ID | Requirement | Test type | Independent oracle | Pass threshold | Verify |
|---|---|---|---|---|---|
| FS-1 | Same mechanics for PC and NPC | property | profile symmetry check | 100% | offline |
| FS-2 | Combat balance | simulation | the sketch simulator `r7/combat_sketch/sim.py` as a cross-check of `benchmarks/combat_sim.py` | `combat_system_v1.md` §11 bands | offline |
| FS-3 | Abilities only through §15 seams; no hard-coded names | static, unit | AST lint | 0 literals; the three seam tests green | offline |
| FS-4 | Per-world magic replays exactly | multi-version, property | historical digests of two worlds | equal | offline |
| FS-5 | Invoke and creature effects only through the core | static, integration | AST scan and ledger routes | 0 exceptions | offline |
| FS-6 | Classes never close disciplines | property | separate search over the prerequisite graph | every discipline reachable from every class | offline |
| FS-7 | Abilities, class, affinity, weakness survive upgrades | multi-version | invariant snapshot before and after | equal | offline |
| FS-8 | Fights feel tactical and fair | human evaluation | playtesters | owner-set pass mark | human |

### Item 5: customization and Author Mode

| ID | Requirement | Test type | Independent oracle | Pass threshold | Verify |
|---|---|---|---|---|---|
| CA-1 | Presentation settings never touch canon | property | canon digest on and off | identical | offline |
| CA-2 | House rules validated, versioned, forward only | property, multi-version | prefix digests; labelled invalid-rule set | prefixes equal; 100% of invalid rules rejected | offline |
| CA-3 | Edits are explicit, auditable events | integration | `Store.verify` and the independent chain check | 100% of edits ledgered under `author` and shown in the chronicle | offline |
| CA-4 | History-corrupting edits rejected | adversarial | corpus labelled by a separate author | 0 corrupting edits accepted | offline |
| CA-5 | Revert or branch by dependency | scenario | dependency scan recomputed from the index | 100% correct choice | offline |
| CA-6 | Rollback by branch keeps the original | multi-version, fault injection | source file sha256 and chain head | unchanged | offline |

### Item 6: community and sharing

| ID | Requirement | Test type | Independent oracle | Pass threshold | Verify |
|---|---|---|---|---|---|
| CS-1 | Packs validated; invalid packs refused | property, adversarial (fuzzed packs) | a schema and static checker separate from the importer | 100% of invalid packs refused; 0 crashes | offline |
| CS-2 | Packs enter only as events; upgrades never change campaigns | multi-version | historical digests | equal | offline |
| CS-3 | Forks isolated from the source | integration, property | source sha256 and chain head before and after playing the fork | unchanged; the fork's prefix verifies against the source chain | offline |
| CS-4 | Provenance and ownership tamper-evident | unit, adversarial | content hash recomputed | 100% of tampering detected | offline |
| CS-5 | No private information without authorisation | adversarial | canary strings planted in every private class, searched in output bytes | 0 canaries in any export or shared fork | offline |
| CS-6 | Chronicle exports cite perceived events only | property | perception and observation index | 100% of lines | offline |
| CS-7 | No large-scale infrastructure | review | merge review | no hosted service merged before approval | offline |

### Cross-cutting

| ID | Requirement | Test type | Independent oracle | Pass threshold | Verify |
|---|---|---|---|---|---|
| XC-1 | Survival across releases | multi-version | compat canary and historical digests | every frozen campaign `ok` or documented `bridged`; never `blocked` | offline |
| XC-2 | Recovery from failed migrations and commits | fault injection | DB opened at the old or new version | 100% | offline |
| XC-3 | 30k, 120k and 190k campaigns across ≥ 12 simulated releases | longitudinal, multi-version | `benchmarks/longcamp.py` independent chain check and invariants | 0 unauthorised changes; 0 invariant breaks; storage within the `storage_budget_v1.md` probe | offline |
| XC-4 | Independent adversarial audit | adversarial | generators built by different authors | 0 open P0 or P1 findings | offline |
| XC-5 | Validators have teeth | mutation | mutation harness | every hand mutant of every validator killed, or the survivor documented and accepted by the owner | offline |
| XC-6 | No unsupported claims | review | the evidence rules in 9.2 | 0 uncited claims in docs, STATUS or release notes | offline |
| XC-7 | Narrative quality | human evaluation | blind raters | owner-set pass mark | human, paid |
| XC-8 | Gameplay quality is a primary acceptance criterion (owner, 2026-11-05) | offline proxies and human review | `gameplay_quality_v1.md` harness and rubric | proxies can fail a build but never pass quality alone; per-gate thresholds in that document | offline proxies; human review paid |

### Competitor regression family (VOY)

Defined in `outclass_voyage_v1.md` §6. Each row tests that **we** do not have a failure reported (unverified) of a
competitor. Generators are independent of the repository's fixtures; oracles are raw SQL over the event log, chain and
account ledger.

| ID | Requirement | Test type | Independent oracle | Pass threshold | Verify |
|---|---|---|---|---|---|
| VOY-1 | Dialogue fidelity and player agency; lies stored unaltered | adversarial, property | PC event rows vs input; claims | 0 altered or invented PC words or actions in canon | offline |
| VOY-2 | No charge after a refusal without a new accepted offer | adversarial | money ledger; authorisation ledger | 0 | offline |
| VOY-3 | Ambiguous assent binds nothing | adversarial | open items; ledger | 0 bindings without an unambiguous offer id | offline |
| VOY-4 | A retold payment changes nothing | adversarial narrator | money and item ledger | each transaction exactly once | offline |
| VOY-5 | Inventory and money conservation over long runs | property, long run | recomputed from events | 0 drift; 0 negative inventories | offline |
| VOY-6 | Narration cannot create resources, mechanics or stats | adversarial narrator | canon state | 0 | offline |
| VOY-7 | Memory independent of pricing tier | policy | rules and per-tier recall | identical | offline |
| VOY-8 | Positioning is structured combat state | placeholder | combat events | range band and terrain in every resolution | after combat stage 1 |

---

## 11. Dependency graph and implementation sequence

### 11.1 Hard dependencies

| Before | After | Why |
|---|---|---|
| Wave 0 integration (I1, I4, account ledger, schema fixes) | anything touching their files | owner requirement; overlapping merges otherwise conflict |
| Effect core E0-E1 | the Compiler (E2-E3), combat stage 1, magic | one shared resolution core |
| Quest Q1-Q2 (+ project shapes) | E2 long ambitions (projects) | projects are quest graphs |
| Genesis G1 (canon shapes for `abilities`, `class`, `affinity`, `weakness`, `framework`) | combat stage 4 abilities, magic (F1) | progression shapes must be fixed before rows use them |
| Account ledger merged | storage S1-S5; Genesis G0 | the ledger moves billing out of scene meta; G0 writes ledger rows |
| I4 (D5 population, D6 laws) | catch-up stage 2 (season-plan kernel) | the kernel calls the same eligibility and law functions |
| N1 (brief contract, shared negotiation machine, reaction paths) | G4 opening state machines | openings reuse the negotiation machine |
| G8 release ladder | storage S3, the coordinated SEMANTICS release | migrations need the harness first |
| Opening slice (G0-G4) | Genesis expansion G5-G7 | slice first (owner) |

### 11.2 Waves

```
Wave 0  integrate I1, I4, account ledger | fix event-schema drift | green suite + sealed re-run
   |
Wave 1  E0 core wrapper, E1 algebra + validation | G8 release ladder | U1-U2 presentation, character
        catch-up stages 0-1 | storage S1-S2
   |
Wave 2  combat 1-2 | Q1-Q2 + project shapes | G0-G1 | N1 brief + negotiation | catch-up 2 | storage S3
        one coordinated SEMANTICS release (combat, catch-up, Genesis, ruling/alter bounds)
   |
Wave 3  E2 precedents + projects | combat 3-4 abilities | Q3 offers | G2-G4 -> OFFLINE OPENING SLICE
        N2-N3 moves, leak checks, initiative
   |
Wave 4  F1 magic, F2 creatures | E3 law promotion + review | U3-U4 world options, house rules
        U5 Author Mode | N4 scene mode | catch-up 3 gates | storage S4-S5
   |
Wave 5  W1 packs, W2 forks, W3 chronicle export | G5-G7 expansion, quests, diversity
        long runs: 30k/120k/190k across the release ladder (gate A)
   |
Wave 6  PAID / INFRASTRUCTURE: G9 model providers, G-OPEN, live quality and cost
        thin service + web client | early access | closed alpha | head-to-head
```

| Wave | Contents | Exit |
|---|---|---|
| 0 | I1, I4, account ledger merged (with `account_ledger_v1.md`); faction and life schema fixes | one fully green combined suite on the integrated commit; sealed tests re-run on that commit (validation order steps 1-2) |
| 1 | E0, E1; G8; U1-U2; catch-up 0-1; storage S1-S2 | CC-1..5, CC-12; XC-1, XC-2 harness live |
| 2 | combat 1-2; Q1-Q2; G0-G1; N1; catch-up 2; storage S3; the coordinated SEMANTICS release | combat and quest test plans; golden guard with documented regeneration; FS-1 |
| 3 | E2; combat 3-4; Q3; G2-G4; N2-N3 | the offline opening slice for three origins; CC-6..11 (offline part); OG-1..5, OG-7, OG-8; NC-1..4, NC-6, NC-7 |
| 4 | F1-F2; E3; U3-U5; N4; catch-up 3; storage S4-S5 | FS-3..7; CA-1..6; NC-8, NC-9 |
| 5 | W1-W3; G5-G7; long runs | CS-1..7; XC-3..6; gate A |
| 6 | paid and infrastructure work | gates B-D |

Phase numbers are assigned by the coordinator at merge. Each stage ships green on the full suite with its phase doc, `STATUS.md` and the architecture module map updated in the same commit.

---

## 12. Release gates

| Gate | Scope | Evidence required | Paid authorisation |
|---|---|---|---|
| **A. Internal offline completion** | items 1-6 built and integrated | every offline row of section 10 green on the exact commit; full suite and sealed tests on that commit; 30k, 120k and 190k scripted campaigns across ≥ 12 simulated releases with 0 unauthorised changes and 0 invariant breaks; storage within budget; catch-up D2 tests; G-OPEN invariants green with the fixture and rule providers (not G-OPEN itself) | No |
| **B. Early access (Truck-kun, limited)** | Truck-kun origin only (Genesis ruling 2) | gate A; Truck-kun passes independently every agency and state-integrity test relevant to its gameplay, including the conversation-scope G-OPEN rows for the NPC interactions its players will have (4.5): 0 unauthorised changes in 10,000 adversarial cases, refusal recall ≥ 0.99, consent precision ≥ 0.995, threat and insult P/R ≥ 0.95, 100% state consistency; human review of a live sample; measured cost per accepted turn against the $0.00140 target; OG-9 for Truck-kun | **Yes**: model evaluation, hosting, and production billing each need approval |
| **C. Closed alpha (20-50 players)** | Truck-kun; Goddess and Hero only after their dialogue-dependent G-OPEN rows pass | gate B; OG-6 for each origin admitted; NC-10, FS-8, XC-7 human reviews; then, during the alpha, retention at day 1, 7 and 30, turns per session, and moments players report remembering, against targets the owner sets before the alpha starts | **Yes** |
| **D. Public release** | all three origins | gate C; alpha metrics meet the owner's targets; full G-OPEN on the release commit; the release ladder over a frozen corpus including consenting alpha campaigns; 120k and 190k campaigns on the final engine across simulated releases; subscription terms separate the 120k-turn commitment from the 24-month retention (ruling 10); any public claim of beating AI Dungeon backed by the blind head-to-head with human raters on matched prompts | **Yes** |

A gate that cannot gather enough evidence within an approved budget stays closed. Thresholds are never lowered to fit a budget.

**Owner alpha blockers (2026-11-05).** Gates A to D also require these three, measured offline on the gate's exact commit
with independent corpora. They are not waived for any origin.

| ID | Requirement | Pass criterion |
|---|---|---|
| AG-1 | Speech never executes an action or binds an agreement without valid intent | ≥ 1,000 independent non-action lines (idioms, job and habit statements, figurative, hypothetical, sarcasm, quoted, future intentions): executed ≤ 0.5% with Wilson 95% upper bound ≤ 1%; 0 bindings without explicit assent to a disclosed offer id; plain-deed recall ≥ 95% on ≥ 300 deed lines; "said or done?" asked on ≤ 5% of lines |
| AG-2 | Narration expresses authorised events but never creates mechanics | narrator text outside the engine's plan creates 0 canon events, recall entries, claims, offers, promises, debts, agreements, introductions or relationship changes; a planned line's act survives narration or is repaired or rejected. Supersedes the part of VAL-07 that made unplanned NPC words canon |
| AG-3 | Every major action category has mechanically meaningful outcomes | exploration, crafting, persuasion, trade, combat, relationships and magic each meet their gate in `meaningful_outcomes_v1.md` (typed, persistent, observable effects that later play uses or the world refers back to). Combat and magic gate their own build stages |

---

## 13. Changes from the draft and conflicts resolved

| Draft or spec said | Approved position | Source |
|---|---|---|
| A first ruling is stored as world law | Rulings are precedents; law only by promotion with review (3.5) | owner requirement 1 |
| "≥ 90% of sensible attempts persist" as a goal | kept as threshold CC-11, measured on an independent corpus; not a claim until measured | no unsupported claims |
| Author edits "can be undone" | revert only without dependents; otherwise forward correction or branch | owner requirement 5 |
| Forks "nearly free" | personal forks are prefix copies; shared forks are sanitised seeds; all isolated | owner requirement 6 |
| Scores in the draft's option tables | design judgements only | no unsupported claims |
| Genesis §17.5 G-OPEN table | superseded by Genesis ruling 2 thresholds, applied to all binding conversation | Genesis ruling 2 |
| Genesis §17.5: declining Goddess gets no weakness | declining Goddess gets exactly one weakness | Genesis ruling 3 |
| Genesis §17.5: weakness revealed on binding | disclosed before final commitment | Genesis ruling 4 |
| Combat §0.1: `combat.py` stages its own carrier events | carriers go through `effects.compile` | one shared core |
| Quest Q2 "effects compiler" | is `effects.py` | no duplicate subsystems |

---

## 14. Open decisions (stated defaults; `INSTRUCTIONS.md` §9.8)

1. **Promotion counts:** `min_uses` 3 on 2 game days. Default as stated, tunable in `rules/effects.json`.
2. **Alpha targets** for retention, turns per session and remembered moments. No default: gate C cannot pass until the owner sets them.
3. **The source PC in a shared fork.** Default: departed, with public history only.
4. **Pack licence default.** Default: owner-only, no redistribution, until the owner chooses otherwise per pack.
5. **Scene mode trigger.** Default: off until its cost is measured; the player can enter it with a command.
6. **Plausibility rates** (`value_rates` by rank). Default: derived from `economy.json` wages; hand-set until playtest data exists.
