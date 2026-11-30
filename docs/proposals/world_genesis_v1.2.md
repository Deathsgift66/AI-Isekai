# Isekai World Genesis Engine
## Specification v1.2: mapped onto the integrated engine

**Version:** 1.2 (revises v1.1, kept verbatim at `docs/proposals/world_genesis_v1.1.md`)
**Date:** 2026-11-05
**Status:** Design only. Nothing in this document is implemented. No code was changed to write it.
**Base:** integrated tip `4df03e8`, `project.SEMANTICS = 6`.
**Binding inputs:** the owner's rulings of 2026-11-05 on the ledger and Genesis, decisions D1-D10c, and the subscription model (`r7/DECISIONS.md`).
**Related designs:** `SPEC_combat` (phase 44, especially section 15), `SPEC_quests` (D3), `SPEC_catchup` (D2), and the account ledger at `docs/proposals/account_ledger_v1.md` (written in parallel; referenced, not duplicated). A storage spec did not exist when this was written.
**Authorisation:** design, documentation and offline implementation only. No paid model calls, no benchmarking, no infrastructure, and no change to production billing until the owner authorises each separately.

Where this proposal disagrees with code, `rules/`, the tests or `docs/systems/`, those win (docs/systems/INSTRUCTIONS.md hierarchy) until the proposal is built.

---

# 0. What changed from v1.1

| Area | v1.1 | v1.2 |
|---|---|---|
| Architecture | Six logical systems (§7) and a world data model (§10) described abstractly | Every system is mapped onto an existing module. Three new event kinds and one new module (`genesis.py`). Nothing else is a new system (§7, §10) |
| Generation | "Save the AI-generated facts" | A model **proposes** structured facts; code validates them; accepted facts are committed as seed **events**. Replay never calls a model. A deterministic procedural provider is the offline and test provider (§8) |
| On-demand expansion | Tiers 3-5 described | New `expand` event kind makes every generated place and person permanent canon (§9) |
| Origin titles | Parody, not plot | Presentation data only. Titles never enter a world-generation request and never create a thread (§2.1, §3.1) |
| Goddess weakness | "The AI must invent and validate" | The model composes the concept and comedy from a hard-coded catalogue of validated **mechanical effect primitives**. Exactly one per character, permanent, meaningful, never class-breaking (§5.4) |
| Opening dialogue | "Must distinguish" refusals, sarcasm and consent | A **release-blocking** dialogue-intent and consent state machine, built on the R7-I `Interpretation` and offer/accept-by-id, with the named gate **G-OPEN** (§17.5) |
| Hero affinity | Equal probability "unless changed" | Equal probability, drawn and persisted by the engine; the narrator never chooses (§6.2) |
| Truck-kun | No class lock | No class lock; any discipline is learnable within its prerequisites, through the `SPEC_combat` §15 seams (§4.3) |
| Cost | 30 s p95 "proposed target" | Per-call instrumentation for every Genesis stage now; paid benchmarking waits for separate authorisation; the 30 s p95 target stays unverified (§19) |
| Subscription | Not covered | Genesis credits 3/4/6 per month, consumed only by a committed opening (§25) |
| Monthly limits | Not covered | Monthly allowances are separate from the 120k campaign-turn commitment; an exhausted allowance pauses a campaign without changing it (§26) |
| Long-term testing | Single long campaigns (§20.7) | Multi-release survival strategy: simulated releases, migrations, model and prompt changes, cross-version save and replay, no silent reinterpretation, rollback (§20.8) |
| Implementation plan | Eight generic phases | Rewritten against the current engine, with offline-buildable and paid-blocked phases separated (§21) |

---

# 1. Executive Summary

The World Genesis Engine creates an original, persistent medieval-fantasy world for every new campaign and introduces the player through one of three origins:

1. **Truck-kun:** no class; every learnable discipline is open within its prerequisites.
2. **Goddess:** a class chosen or negotiated with an incompetent goddess, plus exactly one permanent comedic weakness.
3. **Hero Summoning:** a kingdom summons the player, who receives one engine-drawn elemental affinity.

The origins decide how the player arrives and how early progression works. They never decide destiny, plot, morality, profession or relationships.

v1.2 keeps v1.1's intent and builds it on the engine that already exists. The event-sourced canon is the world state. The projector and its validators are the rules engine. Seeding, region generation, first-visit population and off-screen life are the procedural and level-of-detail expansion. The narration contract and its validation ladder are the narrator. The interpretation contract and the authorisation ledger are the authority layer. Genesis adds one orchestration module, three event kinds and a set of rules rows. It adds no new store, no new authority and no second source of truth.

**Generate a world that feels independently alive, introduce the player through an entertaining Isekai premise, and then let the player live whatever second life they choose.**

---

# 2. Design Philosophy

## 2.1 The ridiculous titles are not the storyline (owner ruling)

The three titles are presentation: they set genre and tone on the selection screen. They are stored as presentation data in `rules/genesis.json` (`titles`), with `title_id` recorded once on the `origin.contract` event for provenance.

Rules that make this mechanical rather than a promise:

- The title text is never included in any Genesis request that proposes world facts, the origin event or the opening. Only `origin_kind` is. (Test: no world-stage request contains a title string.)
- No thread, claim, schedule or quest is created from a title. Quest shapes come from canon (`SPEC_quests` §2), never from `rules/genesis.json` `titles`.
- The bulk evaluation (§20.1) measures how often an opening contains a title's literal premise (a punch card, an HR department, a refund). Organic appearances are allowed; a high rate is a defect.

## 2.2 Three permanent origin contracts

Unchanged from v1.1. The contracts are mechanical (§4-§6) and deliberately small.

## 2.3 World-first storytelling

Unchanged. In v1.2 this is enforced by construction: the narrator receives a perception frame built from canon (architecture §2, rule 2) and cannot create facts.

## 2.4 Freedom without artificial narrative protection

Unchanged.

## 2.5 Procedural does not mean arbitrary

Unchanged. Causal consistency is checked by the stage validators (§8.4).

## 2.6 Reuse the engine; build no redundant systems (owner ruling)

Genesis extends the module that owns each responsibility (`INSTRUCTIONS.md` §3). Section 7 lists every v1.1 system against its existing owner.

## 2.7 A model proposes; code disposes

This is architecture §2 rule 3, applied to world creation. Model output that would become canon is parsed into a typed proposal, validated by code, and applied as events, or rejected.

---

# 3. Player Starting Experience

## 3.1 Starting selection

The three titles and subtitles are kept exactly as in v1.1 (presentation only, §2.1):

| `origin_kind` | Title | Subtitle |
|---|---|---|
| `truck` | Truck-kun Has a Punch Card and I'm the Tenth Customer | Congratulations! You've Been Selected for Our Premium Afterlife Package! |
| `goddess` | Goddesses HR Department Is Covering Up My Murder | An Unauthorized Reincarnation, A Suspiciously Generous Compensation Package, and One Very Incompetent Goddess. |
| `hero` | The Kingdom Summoned a Hero and Got a Refund Request | No Experience, No Motivation, No Refund Policy. |

The screen shows the Genesis credits left this month (§25) before the player commits.

## 3.2 Minimal initial information

Unchanged. The selection screen discloses nothing about the world. Optional help explains the three mechanical contracts in one paragraph each.

## 3.3 Character creation through play

Unchanged in intent. Mechanically:

- The only required inputs are `origin_kind` and a name (default "Traveller"). Pronoun, appearance and background are optional and pass `seed.sanitize_brief` and `security` caps.
- Lines and veils from the brief remain hard filters (STATUS default).
- The three anchor questions of `seed.py` become optional for Genesis campaigns. When answered, `seed.py`'s anchor threads apply; when not, no anchor thread is created (open decision 11).
- The engine never invents significant PC traits. Unknown identity details stay unknown.

---

# 4. Origin One: Truck-kun

## 4.1 Gameplay identity

Freedom and long-term versatility. No class.

## 4.2 Narrative entrance

The arrival circumstance is proposed at stage S7 (§8.3) from an arrival-shape enum. No fixed scene template exists.

## 4.3 Skill progression: no class lock, prerequisites still apply (owner ruling)

- The PC carries `origin_kind: "truck"` and never a `class` attribute. The projector refuses an `origin.bind_class` step on a `truck` PC.
- Abilities come only from `source: "rank"` and `source: "taught"`, the two sources `SPEC_combat` §15 defines for no-class-lock origins.
- Disciplines are rows of the world's `framework` entity (§8.3 S4), the per-world magic and discipline framework that `SPEC_combat` §15 reserves. Each row names the skill or affinity whose rank it reads, its `prereq` terms (`{rank}`, `{ability}`, `{discipline}`) and its `learn` routes (`practice`, `taught`, `granted`).
- Truck-kun may learn **every** discipline in the framework, including every elemental and non-elemental magic discipline, when its prerequisites are met. Prerequisites are never waived. "Unrestricted" means no class lock, not instant mastery.
- Practice uses the existing growth path (`progression.py`: practice points, daily cap, teaching to the basics).

## 4.4 Balance philosophy

Unchanged. Measured in the bulk runs (§20.1) as discipline breadth reachable at 1k, 10k and 30k turns, against the other origins.

## 4.5 Narrative independence

Unchanged. No thread is created from the origin.

---

# 5. Origin Two: The Incompetent Goddess

## 5.1 Gameplay identity

Specialisation, divine negotiation and consequential comedy.

## 5.2 Reincarnation circumstances

Proposed at S7 as claims (truth-flagged canon). The title's murder and cover-up are not required (§2.1).

## 5.3 Class selection

- At S8 the model proposes a **class catalogue** from the framework; code validates it and commits it as `origin.catalogue` on the goddess entity. The catalogue never changes after commit except by appending counter-offers (§17.5).
- A class is `{class_id, name, core_disciplines[], grants[ability ids], budget}`. Code checks that every granted ability exists in the framework, that `budget` lies in the class power band (`rules/genesis.json` `class_budget`), and that the catalogue spans at least `min_core_kinds` distinct discipline kinds.
- Unlisted requests are evaluated, not refused by default. The model maps the request onto framework disciplines; code accepts the mapping only if every part exists in the framework and the budget fits. An accepted mapping becomes a new catalogue row and a counter-offer with its own offer id. A rejected one becomes the goddess's in-world refusal with the reason code checked.
- Class grants are written as `abilities.<id> = {source: "class", since, by}`, the slot `SPEC_combat` §15 reserves.
- By default a class grants and does not forbid. Whether a class may close off any discipline is open decision 9.

## 5.4 One signature weakness, composed from mechanical primitives (owner ruling)

Every Goddess-origin character receives exactly one weakness, at the moment the class binds. It is permanent, mechanically meaningful and never class-breaking.

**Division of labour.**

| Who | Does what |
|---|---|
| Code (hard-coded) | The primitive catalogue below: triggers, effects and mitigations, each with typed parameters, bounds and validation rules. The burden score, the class-safety check and the permanence rule |
| Model | Picks one trigger, one or two effects and an optional mitigation from the catalogue, sets parameters, and writes the concept and its comedy: a name, the reveal line, and 3-6 beat variants |
| Code (validation) | Schema, bounds, composition rules, burden band, class-safety, forbidden effects, prose screens, structural novelty. A failure regenerates once with the findings, then falls back to the procedural composer |
| Projector | Exactly one weakness per PC, only together with or after a bound class, parameters within the hashed bounds, and never changed later |

**Where it lives.** PC attribute `weakness: {id, since, trigger, effects, mitigation, burden}`, written only by `origin.weakness` (§8.6). Its presentation text is an `author` section `weakness` on the PC. Effects are applied through existing carriers, each citing the weakness atom, in the same way conditions cite theirs (`conditions.skill_mod`).

### 5.4.1 Triggers (exactly one)

| id | Parameters and bounds | Fires when | Carrier |
|---|---|---|---|
| `on_skill` | `skill` from `referee.json` skills or a framework discipline; `chance` 0.10-1.00 | the PC rolls that skill | roll path (`roll.mods`) |
| `on_situation` | `tag` from `genesis.json` `situation_tags` (for example rain, night, crowd, sacred_site, water_near, fire_near, meal, market, animals_near, nobles_present); `chance` 0.10-1.00 | the scene context carries the tag | `context.py` scene facts |
| `on_time` | `marker` in dawn, dusk, full_moon, holy_day, month_start; `chance` 0.25-1.00 | the game clock crosses the marker | `calendar.py` |
| `on_band` | `band` in crit_success, crit_failure; optional `skill` | a roll lands in the band | roll band |
| `on_ability` (planned) | an ability id from the bound class; `chance` 0.10-0.50 | the PC uses that ability | `SPEC_combat` §15 ability use |
| `on_manoeuvre` (planned) | a manoeuvre from `combat.json`; `chance` 0.10-0.50 | the PC uses it in an exchange | `SPEC_combat` exchange |

Every `chance` is drawn as `sha256(f"{seed}:weakness:{weakness_id}:{event_seq}")`, never the global `random`, so a retried turn reproduces it.

### 5.4.2 Effects (one or two mechanical effects, plus optional beats)

| id | Parameters and bounds | Carrier (exists / planned) | Forbidden forms |
|---|---|---|---|
| `roll_penalty` | target skill, discipline or manoeuvre; `value` −1 or −2; on a class-core discipline only −1 | audited roll modifier citing the weakness atom; combat term kind `weakness` (§15) for exchanges. Exists for rolls; planned for combat | stacking: at most one weakness term per roll |
| `tell` | `sense` in sight, sound, smell; `minutes` 1-60 | `perception.py`: the PC is perceivable within the site; stealth −2 while it lasts. Exists | revealing hidden canon about the PC |
| `quirk_condition` | `condition` from `genesis.json` `quirk_conditions` (non-injury rows such as glowing, hiccups, static, frost-breath); `minutes` 10-240 | `condition` kind via `conditions.py`; no hp change. Exists (new rows) | hp loss, immobility, death, stacking beyond one |
| `time_cost` | `minutes` 5-30 per trigger | `time_pass`. Exists | |
| `price_shift` | merchants with a tag; +5 to +20% | `world.py` prices. Exists | |
| `social_shift` | `audience` in animals, clergy, children, nobles, merchants, guards; a −1 first-impression weight or an amusement/unease appraisal | `psychology.py` decision weights, `affect.py` appraisal; inside existing daily caps. Exists | overriding an NPC decision; a direct bond change |
| `strain_cost` | +1 or +2 strain per use, at most 50% of the base cost | framework strain track (`SPEC_combat` §15). Planned | |
| `gear_wear` | `material` in metal, glass, wood, cloth; +1 wear per trigger | combat gear wear (`SPEC_combat` stage 2). Planned | breaking a class focus more than once per game week |
| `misfire` | an ability or skill; `chance` ≤ 0.20; a result from `genesis.json` `misfire_results` (sparks, a wrong colour, a sound, a one-step push) | roll outcome to a beat plus an optional quirk condition. Exists via conditions; combat results planned | damage to allies; PC hp loss |
| `beat` (presentation) | 1-3 from the `involuntary_beats` list (sneeze, glow, chime, echoing voice, hair colour shift, petals) | narration involuntary beats (`narration.involuntary_for`, `prose.INVOLUNTARY`). Exists | anything voluntary: speech, emotion, thought, decision |

**Mitigation (optional, at most one).** `by` is an item tag, a situation tag or a rank threshold in a named discipline. It halves `chance`. It never removes the weakness.

### 5.4.3 Composition and validation rules

1. Exactly one trigger, one or two mechanical effects, zero to three beats and zero or one mitigation. A weakness made only of beats is refused: it must be mechanical.
2. **Burden band.** `burden = f × Σ w(effect, params)`, where `f` is the expected number of fires per 100 turns under the reference play mix (offline base rates from the 30k policy runs, replaced by telemetry later) and `w` comes from `genesis.json` `effect_weights`. It must lie in `[burden_min, burden_max]`. Both are estimates until playtests calibrate them.
3. **Class safety (never class-breaking).** Code computes, from the 2d6 band table and the trigger chance, the average drop in success rate on class-core rolls. It must not exceed `core_drop_max_pp` (a proposed 8 percentage points). No effect may fully block a granted ability or the class's core discipline.
4. **Forbidden outright:** hp loss over time, death, writing PC speech, feelings, thoughts or decisions (architecture §2 rule 1), compulsion, changes to other entities' canon, bypassing confirmation or authorisation, leaking knowledge across the firewall, and economy effects beyond `price_shift`.
5. **Permanence.** No expiry and no removal. The projector refuses any later write to `weakness` (§8.6).
6. **Exactly one.** The projector refuses a second `origin.weakness` for the same PC, and a `weakness` without a bound class.
7. **Presentation screens.** The name is at most 60 characters, plus one reveal line and 3-6 beat variants. Every line passes the narration prose validators (no ids, no PC will, no meta, lines and veils) and `security` input screens. Beats rotate through `variety.pick`, so the same joke is not repeated within the variety window.
8. **Structural novelty.** The fingerprint (trigger id, effect ids, bucketed parameters) must differ from every weakness previously generated on the account. Prose similarity is measured (§16) but does not gate offline.

**Hard bounds versus tunables.** The primitive ids and parameter bounds the projector checks go in a `genesis` block in `rules/mechanics.json`, which is already in `REPLAY_RULES` and hashed. The burden weights, the band, the tag base rates and the text lists go in `rules/genesis.json`, which the projector never reads and which is not hashed. Retuning the balance never invalidates a checkpoint.

**Offline provider.** `genesis.ProceduralComposer` picks primitives with `random.Random(f"{seed}:weakness")`, sets parameters inside the band, and fills presentation from template rows. It is the test provider and the final fallback.

## 5.5 The goddess as a persistent character

She is an ordinary `npc` entity with personality, psychology, voice and knowledge (§13), placed in a divine location (`loc`, kind `divine`). Re-encounters need a canon reason. Her catalogue knowledge is a set of claims she holds, so the knowledge firewall applies to her as to anyone.

## 5.6 Negotiation and player agency

Handled by the opening state machine (§17.5). Asking is not selecting. A joke is not consent. A refusal is never approval. Binding needs an accepted offer id **and** a confirmation of the disclosed terms.

---

# 6. Origin Three: Hero Summoning

## 6.1 Gameplay identity

Elemental specialisation, extraordinary circumstances and social expectations.

## 6.2 Random elemental specialty: equal probability, engine-drawn and persisted (owner ruling)

- Elements: fire, water, earth, wind, light, dark. The list is in the `mechanics.json` `genesis` block (hashed).
- **Draw:** `index = uniform(sha256(f"{seed}:affinity:{pc_id}"), 6)`, computed with rejection sampling over 64-bit chunks so that every element has probability exactly 1/6. The draw happens in code at S8, never in a model request.
- **Persistence:** `origin.affinity` writes `affinity: {element, rank: 1}` on the PC once (§8.6). Afterwards the rank changes only through `progress` events on the affinity discipline (`SPEC_combat` §15). The element never changes.
- The narrator receives the element as a fact in the contract. It cannot choose or alter it; a prose claim of a different element fails the prose-against-canon check (`continuity.py`).
- **Tests:** a chi-square test over 60,000 seeds (p > 0.01, every share within 1/6 ± 0.01); exactly one affinity per Hero PC; none for the other origins; the same seed gives the same element.

## 6.3 Procedural elemental powers

Each element is a **domain** in the framework, with applications proposed at S4 and validated (at least `min_applications` per element, each compiled to existing carriers: `damage`, `condition`, terrain flags, morale, perception). Light is not good and dark is not evil: the framework validator refuses moral tags on elements. Experimentation goes through the `invoke` manoeuvre that `SPEC_combat` §15 reserves (refused with a free clarify until the framework exists) and through referee attempts.

## 6.4 Other skills

Non-magical disciplines are always open to Hero PCs. Whether other elements can be learned is a framework field (`cross_element`: `open`, `teacher_only` or `closed`), proposed at S4 and validated. It can never remove ordinary skill growth.

## 6.5 The summoning kingdom

The kingdom is a faction of kind `polity` (`factions.py`), with a summoning motive committed as claims at S7. Its request to the PC is an **offer** (`offer_kind: "summons"`), and accepting it creates an ordinary `promise`, so D9 trust works without new code. Refusal, negotiation and departure are handled by the opening state machine (§17.5). The kingdom's reactions are NPC and faction decisions (`psychology.py`, `factions.py` plans) and law (`watch.py`, D6). The narrator never decides them.

## 6.6 No mandatory hero storyline

The kingdom's need is instantiated as a regional quest thread with alternative resolutions and world-driven turning points (`SPEC_quests` §0, §5). Ignoring it is a legitimate path, and the thread passes to someone else or reaches an outcome with consequences.

---

# 7. World Genesis Architecture: mapped onto the engine

## 7.1 System mapping

| v1.1 system | Existing owner(s) | What Genesis adds |
|---|---|---|
| §7.1 Creative Genesis Engine | `seed.py` (procedural skeleton), `region.py`, `names.py`, `personality.py`, `mystery.build`, `home.keepsake_events` | **New** `runtime/genesis.py`: stage orchestrator, providers (§8.2), proposal validators. It calls the existing generators; it does not replace them |
| §7.2 Rules and Mechanics Engine | `project.py` (projector and its checks: the rules engine for canon), `mechanics.py`, `referee.py`, `progression.py`, `conditions.py`, `consistency.py`, combat (`SPEC_combat`, planned) | Extended: `_h_genesis`, `_h_origin`, `_h_expand`; reserved PC paths; weakness carriers |
| §7.3 Canonical World State | `store.py` event log, `project.py` state, `world` table static records (region, world rules, sociolect), `chain.py` | Extended: the `genesis.begin` event records digests of the static records so the chain covers them |
| §7.4 Procedural Expansion | `region.py`, `scale.populate`, `scale.newcomer`, `offscreen.py` near/far level of detail, the catch-up kernel (`SPEC_catchup`, D2), `codex.dependant_from_detail` (D10b) | **New** `expand` kind for Tiers 3-5 (§9); `scale.populate` becomes the procedural Tier 3 provider |
| §7.5 Narration and Conversation | `narration.py` (contract, prompt, repair ladder), `prose.py`, `speech.py`, `texture.py` | Extended: an opening contract for turn 0; arrival shapes (§12) |
| §7.6 Quality and Consistency Validator | `prose.py`, `continuity.py`, `consistency.py`, `variety.py`, `chain.event_errors` / `doctor`, `Game.health` | Extended: stage validators in `genesis.py`; campaign fingerprints (§16) |
| Authority layer (v1.1 §17) | `interpret.py` + `contracts.py` (Interpretation, offers), `agency.py` (authorisation ledger, confirmation), D7 ledger digest in the chain | Extended: opening state machine (§17.5); offer kinds `class`, `summons`; ledger rows for `origin` |
| Cost and telemetry (v1.1 §19) | `llm.py` (usage and price), `cost.py`, `efficiency.py`, store `usage` table | Extended: Genesis call rows recorded in the account usage ledger (§19.1) |

## 7.2 New versus extended

**New (the complete list):**
1. `runtime/genesis.py`: orchestrator, `GenesisProvider` protocol with `ProceduralProvider`, `FixtureProvider` and `ModelProvider`, stage validators, `ProceduralComposer` for weaknesses, and the opening state machine's transition function.
2. Event kinds `genesis`, `origin` and `expand` (schema `p_genesis`, `p_origin`, `p_expand`).
3. Entity types `world` and `framework` in the `create_entity` enum (`framework` is the type `SPEC_combat` §15 reserves).
4. `rules/genesis.json` (not hashed): titles, arrival shapes, situation tags, quirk conditions, misfire results, beats, effect weights, burden band, class budget, stage budgets, retry limits.
5. A `genesis` block in `rules/mechanics.json` (hashed): elements, primitive ids and parameter bounds.
6. Tests `runtime/tests/test_genesis_*.py` and the release-ladder harness (§20.8).

**Extended:** `project.py`, `schemas/event.schema.json`, `seed.py` (procedural pieces callable per stage; `write_campaign` becomes the derived-view writer), `scale.py`, `interpret.py` (offer kinds), `rules/agency.json` (ledger rows), `turn.py` (`Game.create` becomes transactional and Genesis-aware; opening machine routing), `narration.py` (turn-0 contract), `variety.py` (campaign fingerprint features), `cost.py` and `llm.py` (stage purposes and account-ledger rows), `store.py` (schema migrations, §20.8), `compat.py` (schema-version report).

**Not built:** a separate world database, a graph store, a Markdown source of truth, a second rules engine, a second narrator, or any private subsystem state.

---

# 8. World Genesis Pipeline

## 8.1 Genesis is validated proposals stored as canon (owner ruling)

1. Code builds a **stage request**: the canon so far, the candidates the model may choose from (ids, enums, skeleton cells) and the output schema.
2. A provider returns a **proposal**: structured facts plus designated prose fields.
3. Code **validates** the proposal: schema, enums, references, causal rules, origin contract, knowledge firewall, lines and veils, and security screens. It repairs or rejects; it never adds meaning.
4. Accepted facts become **seed events** of existing kinds (`create_entity`, `claim`, `learn`, `relate`, `author`, `schedule`, `faction`) plus `genesis` and `origin` markers. They are applied through `project.apply` on a staged copy, exactly as `seed_campaign` builds its seed commit today.
5. The whole Genesis commits in one transaction (§8.5).

Consequences:
- **Replay never re-calls a model.** The events are the facts. A seed alone is never treated as reproducing model output (v1.1 §8 Stage 1).
- **The raw proposals** are kept in the turn-0 scene meta for audit and debugging, as model outputs are stored with turns today (architecture §5). They are not canon, and replay never reads them.
- **The procedural provider is deterministic**, a pure function of `(seed, stage, scope)` through `random.Random(f"{seed}:genesis:{stage}:{scope}")`. It is the offline and test provider. Because its output is stored as events, a later change to the procedural code never changes an existing campaign.

## 8.2 Provider pattern (from `interpret.py`)

```python
class GenesisProvider(Protocol):
    name: str
    def propose(self, req: StageRequest) -> dict: ...

ProceduralProvider(seed)   # offline/test: pure function of (seed, stage, scope); never fails
FixtureProvider(table)     # tests: exact request digest -> proposal; an unseen request raises KeyError (never guesses)
ModelProvider(call=None)   # builds the request; raises ProviderUnavailable unless a call function is configured
                           # (a test stand-in now; an approved client later via llm.Provider)

run_stage(provider, req) = validate(req, provider.propose(req))   # same shape as interpret.authorise(validate(...))
```

Provider rules, as in INT7:
- A provider may only choose ids and enum values that code supplied, set numbers inside declared bounds, and write text in the designated prose fields. Code allocates every id.
- An unknown id or enum value is a validation finding, never silently accepted.
- Prose fields are data: the screens in `texture.py` and `security.py` (directives, protocol tags, ids) apply before any prose reaches canon via `author`.
- `ModelProvider` with no configured call raises `ProviderUnavailable`. That is the default everywhere until paid use is authorised.

## 8.3 Stages

| Stage | Code supplies (candidates) | Provider proposes | Validator checks | Committed as | Model? |
|---|---|---|---|---|---|
| S0 Admission | account, tier, credits, rate limit | none | a Genesis credit is available (§25); account rate limit | account-ledger hold (no campaign yet) | no |
| S1 Initialise | attempt id, seed, `origin_kind` | none | sanitised inputs | `genesis.begin`, `origin.contract` | no |
| S2 World identity | premise axes (enums: magic prevalence, divine presence, technology band, peoples from `names.py` cultures) | world name, 3-7 world truths, tone notes | enums; truths do not contradict the origin contract (for example "nobody has heard of other worlds" is origin-dependent, not the fixed rule in today's `seed.py`); lines and veils | `create_entity` type `world`; `claim` (truth-flagged); `author` | yes (procedural offline) |
| S3 Geography | the `region.generate` skeleton: points, terrain field, routes, travel times | names of landforms; climate per area; resources per settlement; hazards and barriers on existing routes | compatibility tables (terrain to climate, resources, hazards); no new routes at this stage | annotations in the `region` world record (digest in `genesis.begin`); `create_entity` for named features | yes (procedural offline) |
| S4 Magic framework | source, cost, limit and discipline kinds; the six elements | `framework`: disciplines with prereqs and learn routes, costs, limits, domain applications per element, `cross_element` | every discipline learnable by some route; Truck-kun can reach all; each element has `min_applications`; costs and limits inside bounds; no moral tags on elements | `create_entity` type `framework` | yes (procedural offline) |
| S5 History and politics | settlements, faction kinds, polity types, history event kinds, the date range before the start | polities; 5-12 dated history claims; causal links | every present conflict cites at least one history claim; dates precede the start; territories are existing settlements | `create_entity` (faction kind `polity`); `claim`; `learn` for NPCs who know | yes (procedural offline) |
| S6 Starting region | candidate settlements by origin (Hero: the summoning kingdom) | optional ranking | origin rules; diversity against the account's fingerprints | the PC's `loc` on `create_entity` | optional |
| S7 Origin event | arrival shapes from `genesis.json` per origin; present-NPC slots | the specific circumstance; the goddess's mistake, or the summoning motive | origin contract; no title-derived requirement (§2.1); claims consistent with S2-S5 | `claim`; `create_entity` (goddess, summoners, divine place); quest thread seed (`SPEC_quests` §2) | yes (procedural offline) |
| S8 Character foundation | the framework; for the Hero, the code draw | Goddess: class catalogue | §5.3 budget and variety checks; affinity drawn by code only | `origin.affinity` / `origin.catalogue`; PC `create_entity` | Goddess catalogue only |
| S9 Starting NPCs | the `seed.py` skeleton: roles, traits (`personality.spread`), voice, secrets, ties | backstory prose; goals from `psychology.py` enums | names from `names.py` only; secrets held only by their holders; prose consistent with trait signs | existing `create_entity`, `relate`, `claim`, `learn`; `author` prose | enrichment (procedural fallback) |
| S10 Independent activity | schedules, agendas, faction plans, quest shapes, `mystery.build`, keepsake | none | the existing generators' checks | `schedule`, `faction`, thread entities, mystery and keepsake events | no |
| S11 Whole-world validation | the staged state | none | `project.apply` of every staged event; `chain.event_errors`; `consistency` state check; knowledge firewall; lines and veils; fingerprint distance | none | no |
| S13 Opening narration | the turn-0 narration contract and perception frame (§12) | the opening prose | the narration validators and repair ladder | turn-0 scene | yes (template offline) |
| S12 Commit | everything above | none | head CAS; credit handshake (§25) | one `commit_turn(turn=0)` | no |

The opening is narrated **before** the commit (S13 before S12). A Genesis is successful, and consumes its credit, only when the world and its opening scene commit together.

## 8.4 Validation, repair and failure

- **Per stage:** at most `max_regens` targeted regenerations (`genesis.json`). Only the failing elements are re-requested, with the findings attached (v1.1 §16.4). Transport errors use `llm.call` bounded retries. Every attempt is recorded (§19).
- **Core stages** (S2, S4, S5, S7, S8, S13): when the model provider still fails after the bounded retries, the Genesis fails. Nothing is committed, the credit hold is released, and the player is told and may retry. Falling back to the procedural provider here would charge a credit for a lesser world (open decision 7).
- **Enrichment stages** (S3 names, S9 prose, Tier 3-5 detail): a procedural fallback is allowed and recorded as `provider: "procedural"` on the stage marker.
- **Deadline:** a whole-Genesis wall-clock budget (`genesis.json`). It is a guard, not a measured figure.

## 8.5 Transactional commit and crash recovery

- Today `Game.create` writes meta (seed, `pc_id`, world records) in one transaction and the seed commit in another. A crash between them leaves a store with a PC id and no events. v1.2 requires a single transaction: meta, world records, all seed events, the turn-0 scene, the chain row and the usage rows, guarded by the head CAS. Alternatively the campaign is built in a temporary file that is renamed on success.
- An interrupted Genesis leaves no campaign: at most a `received` request row and an account-ledger hold, which the reconciler releases (§25.3).
- Retrying with the same attempt id never duplicates events or charges (the request ledger's idempotency).

## 8.6 Event kinds

**`genesis`** (`p_genesis`), provenance markers. Changes allowed: none.

| step | payload | projector rule |
|---|---|---|
| `begin` | `attempt_id`, `origin_kind`, `genesis_version`, `providers{stage: name}`, `static_digests{region, world, sociolect}` | first event of the stream, once |
| `stage` | `stage`, `tier`, `provider`, `proposal_digest`, `validator_version`, `regens`, `fallback` | after `begin` and before `end`; stages in order |
| `end` | `fingerprint{...}`, counts | once; afterwards only `expand` adds generated canon |

**`origin`** (`p_origin`), the origin contract. Each step has its own change scope, as `_h_life` has `LIFE_PATHS`.

| step | payload | changes allowed | projector rule |
|---|---|---|---|
| `contract` | `origin_kind`, `title_id` | PC `origin_kind` | once per PC; before `genesis.end` |
| `affinity` | `element`, `draw{key, value}` | PC `affinity` | `hero` only; once; element in the hashed list |
| `catalogue` | `patron`, `classes[]` | patron `catalogue` (append only) | `goddess` only; rows never edited or removed |
| `offer` | `offer_id`, `offer_kind` (`class` or `summons`), `ref`, `terms`, `by` | none (side table `origin_offers`) | ids unique; `ref` exists in the catalogue or the faction |
| `withdraw` | `offer_id`, `reason` | none | the offer is live |
| `bind_class` | `offer_id`, `class_id`, `auth{accept_turn, confirm_turn, interpretation_digest}` | PC `class`; PC `abilities.*` with `source: "class"` | `goddess` only; once; offer live; grants copied from the catalogue row |
| `weakness` | the full weakness record | PC `weakness` | once; a bound class exists in this event batch or earlier; parameters within the `mechanics.json` bounds |
| `decline` | `reason` | PC `origin_state` | `goddess`; no class bound; the player confirmed (§17.5) |

From `GENESIS_SEMANTICS`, the PC paths `origin_kind`, `class`, `affinity` and `weakness` are reserved: only `origin` may write them, and `class` and `weakness` are never written twice.

**`expand`** (`p_expand`): see §9.2.

**Authorisation ledger** (`rules/agency.json`): new offer kinds `class: ["origin"]` and `summons: ["promise", "relate"]`. `origin` steps written at Genesis are `simulation` with cause `genesis:<attempt_id>`. `bind_class` and `decline` are authorised only by `offer` plus `confirm` (§17.5). The D7 digest carries these rows into the verified chain.

## 8.7 Replay and SEMANTICS plan

- **New kinds.** `genesis`, `origin` and `expand` are new. Old streams contain none, so their projection is unchanged.
- **`GENESIS_SEMANTICS`** is a named constant set to the next free number at merge. `SPEC_combat` and `SPEC_catchup` both propose 7; the coordinator renumbers. From events stamped at or above it:
  1. the three kinds are accepted only on events stamped at or above it (a forgery guard);
  2. the PC paths listed in §8.6 are reserved to `origin`;
  3. a `create_entity` whose `causes` names an `expand` event must use an id from that event's allocation, and the id must not exist yet.
  Events stamped below keep today's behaviour. Handlers branch on `ev["semantics"]`.
- **`rules_version`** changes because `project.py` and `mechanics.json` change. That costs one full replay per campaign on first open. Recommendation: ship `GENESIS_SEMANTICS` in the same release as the combat, catch-up, D1 and D7 projector changes, so each campaign pays one replay.
- **Golden guards.** `test_golden_replay_guard` needs the documented regeneration only because SEMANTICS enters `rules_version`. The brief-seeded fixtures (`seed_30.records.sha256`) stay unchanged, because `seed.py`'s brief path is unchanged. Genesis gets its own golden files, `genesis_<origin>_<seed>.records.sha256`, built with `ProceduralProvider`.
- **Schema.** Add the three kinds to the kind enum and `POST_M1_KINDS`, add `p_genesis`, `p_origin` and `p_expand`, and add `world` and `framework` to the entity type enum.
- **Older code** opening a Genesis campaign: the existing `NewerCampaign` write guard and the compat canary apply (`read-only`).
- **The model is never replayed.** Changing the model, the prompts or the procedural provider changes only future proposals.

---

# 9. World Generation Depth

## 9.1 Tiers mapped onto the engine

| Tier | Content | Generated when | Existing owner | Canon carrier |
|---|---|---|---|---|
| 1 Global foundation | world truths, framework, polities, history anchors, broad geography | Genesis S2-S5 | `region.generate` skeleton + `genesis.py` | `create_entity`, `claim`, `author` |
| 2 Starting region | settlements and sites, institutions, starting NPCs, local activity | Genesis S6-S10 | `seed.py` | as today |
| 3 Nearby exploration | roads, villages, sites, inhabitants | first approach or visit | `scale.populate` (first-visit population) | `expand` + `create_entity` |
| 4 Distant world | remote polities, regions beyond the map, distant developments | a path, rumour or travel reaches them | `region.py` skeleton extension + catch-up kernel (`SPEC_catchup`) | `expand` + `create_entity`, `claim`, routes |
| 5 Interaction detail | interiors, individual inhabitants, objects, a relative made real | relevant to active play | `codex.dependant_from_detail` (D10b), `author`/`develop` | `expand` + `create_entity` / `author` |

D10a still holds: basic observation builds factual context locally. Tier 5 detail uses the procedural provider by default, and a model call is used only where it materially improves quality, inside a billable turn (§26.2).

## 9.2 The `expand` event kind

`expand` (`p_expand`): `{scope, tier, what, provider, proposal_digest, ids[], routes[]}`, where `what` is one of `road`, `settlement`, `site`, `interior`, `inhabitants`, `person_detail` or `distant_region`.

Projector rules (from `GENESIS_SEMANTICS`):
- Side table `expanded[(scope, what)] = seq`. A second expansion of the same scope and `what` is refused. An established place or person is never regenerated.
- `ids` are fresh. The `create_entity` events that follow cite the `expand` event in `causes` and use only those ids.
- `routes` join existing locations. They are kept in `state["routes_added"]`. The travel graph that `mechanics`, `world` and `offscreen` read becomes the `region` world record plus `routes_added` (a derived merge; the record itself is not edited).
- Changes allowed: none on existing entities.

Distant towns created at Tier 4 enter the simulation at their creation day (`sim_day` = that day) and are caught up from then by the catch-up kernel (D2). Their earlier history exists only as claims.

For new campaigns, `scale.populate` emits an `expand` marker with `what: "inhabitants"`. Old campaigns keep today's unmarked path, so replay is unchanged.

## 9.3 Critical rule

Unchanged, and now enforced by the projector: once a detail is an established fact it is an event, and the `expanded` guard prevents regenerating it.

---

# 10. World Data and Memory Architecture

| v1.1 record | Where it lives in the engine | Authority |
|---|---|---|
| 10.1 Campaign manifest | store `meta` (`campaign_id`, `seed`, `pc_id`, `written_by`, `schema_version`) + the `genesis.begin` event | authoritative |
| 10.2 World Bible | the `world` and `framework` entities, `claim` events (truth-flagged), `author` prose; the `world` table record (rules, forbidden list, sociolect) with its digest in `genesis.begin` | authoritative |
| 10.3 Relationship graph | entity fields (`parent`, `faction`, `home_loc`, `loc`), `relate` bonds, routes, event participants, the `cause` graph (`causality.py`), index tables | authoritative events; the index is derived |
| 10.4 Regional records | the `region` world record + `routes_added` + `loc` entities | authoritative |
| 10.5 NPC records | `npc` entities + personality, psychology, affect, relationship and knowledge projections | authoritative events; projections derived |
| 10.6 Character state | the PC entity: skills, `abilities`, `class`, `affinity`, `weakness`, inventory, conditions, location | authoritative |
| 10.7 Event history | the event log + per-turn chain + checkpoints | authoritative |
| 10.8 Readable documents | derived views (below) | **never authoritative** |

**Markdown views are derived, never authoritative (owner direction).**
- `seed.write_campaign` becomes the view writer. It writes `graph.md`, `world_bible.md`, `regions/<id>.md`, `cities/<id>.md`, `npcs/<id>.md`, `factions/<id>.md` and `origin.md` from projected state.
- Every view carries front matter `derived_from: {head_seq, rules_version}` and the line "Derived view; not authoritative."
- No runtime module reads a view. A lint test fails if any module under `runtime/` opens a `.md` file under a campaign root.
- Views are regenerated, never edited. Tests: deleting or corrupting a view changes nothing; regenerating at the same head is byte-identical; spoiler-bearing views (secrets, truth flags) are written only to an operator path, never the player's.

---

# 11. Canonical Truth, Knowledge and Secrets

| v1.1 category | Engine mechanism |
|---|---|
| 11.1 Canonical truth | entities and `claim` events with `truth` flags; atoms in the projector |
| 11.2 Character knowledge | beliefs from `learn` and `tell` (`knows.py`, `knowledge.py` firewall); recall is perspective-filtered (`recall.py`) |
| 11.3 Unresolved information | absent from canon until a stage or `expand` establishes it; the `expanded` guard prevents contradiction |
| Mysteries | `mystery.build` already fixes the answer in canon at creation (phase 34); Genesis calls it at S10 |

Genesis secrets (the goddess's real mistake, a kingdom's hidden motive) are claims with `sensitivity: "secret"`, held through `learn` only by those who know them.

---

# 12. Opening Narration Standards

Unchanged in intent (v1.1 §12.1-12.5). Mechanically:

- The opening is the turn-0 scene, written through the normal narration contract, perception frame, prose validators and repair ladder. Offline it uses template narration.
- **No mandatory template.** S7 picks an `arrival_shape` from `genesis.json` (for example quiet awakening, mid-crisis, divine office, ritual circle, roadside, crowded market). The pick is weighted against the account's recent fingerprints (§16). The shape decides the kind of arrival, never the sequence.
- **Show, don't dump.** The contract carries only what the PC perceives. Pacing word targets and variety hints apply. The world bible is never in the opening contract.
- **Interactive.** The opening ends on its stop beat (docs/systems/INSTRUCTIONS.md turn-engine convention). Everything after it is ordinary play under the opening state machine (§17.5).

---

# 13. Humanized NPC Generation

| v1.1 requirement | Existing owner | Genesis contribution |
|---|---|---|
| 13.1 Personality | `personality.py` (8 traits, `spread`, `signature`) | none: traits stay code-drawn |
| 13.2 Circumstances | `psychology.py` (values, fears, goals), `offscreen` agendas, economy roles | S9 proposes goals from the psychology enums and a short backstory (`author`) |
| 13.3 Speech | `speech.py` (acts decided in code), voice fingerprints, `language.py` | none |
| 13.4 Knowledge boundaries | `knowledge.py`, `knows.py` | secrets are `learn` events for their holders only |
| 13.5 Persistent behaviour | `relationships.py`, `affect.py`, `adaptation.py`, `memory.py` | none |

---

# 14. Comedy and Narrative Tone

Unchanged (v1.1 §14). Two mechanical supports:
- weakness beats rotate through `variety.pick`, and each beat variant is used at most once per variety window;
- the goddess's repeated mistakes are measured by the variety n-gram and structure checks like any NPC's lines.

---

# 15. Autonomous World Simulation

Already built and owned elsewhere. Genesis seeds it and adds nothing parallel.

| v1.1 | Owner |
|---|---|
| Schedules, routines, meetings | `autonomy.py` |
| Settlements, agendas, near/far level of detail | `offscreen.py` (phase 40) |
| Long absences | catch-up kernel, `SPEC_catchup` (D2) |
| Trade, prices, rumours | `world.py` |
| Factions and politics | `factions.py` (phase 43) |
| Births, deaths, succession | `lifecourse.py` (phase 41) |
| Law | `watch.py` (D6) |
| Time | integer game minutes, advanced only on player input (architecture §1) |

---

# 16. Originality and Diversity Validation

- **Campaign fingerprint.** `genesis.end` records a structural fingerprint: premise axes, climate and terrain mix, polity types, framework source and cost kinds, arrival shape, origin circumstance kind, the starting NPCs' role and trait vectors, class catalogue kinds, the weakness fingerprint, and the element's application kinds. It contains no prose.
- **Comparison.** Code compares the fingerprint with the account's previous campaigns (kept in the account ledger, §25) and with a global sample (operator data, not canon). Too close a match re-requests only the closest elements (v1.1 §16.4).
- **Narrative similarity.** The opening is checked with the `variety.features` n-gram and structure checks against the account's previous openings. Offline this is structural only. Prose similarity at scale needs live outputs.
- **Forced novelty is avoided** (v1.1 §16.5): ordinary institutions are allowed. Distance is measured on circumstances and motives, not on the presence of an inn.

---

# 17. State Authority and Player Agency

## 17.1 Authoritative changes

Unchanged. Every listed change is an event, and every PC-touching event has one authoriser in the ledger (`agency.ledger`).

## 17.2 Dialogue interpretation

Through the `Interpretation` contract (`contracts.py`, `interpret.py`): acts, force (ironic, figurative, hypothetical, reported), threat mode, target, authorised versus implied actions, offers accepted by id. A quoted word never authorises.

## 17.3 Player identity and emotions

Unchanged (architecture §2 rule 1). Weakness effects are physical and involuntary only (§5.4.3 rule 4).

## 17.4 No forced storyline

Unchanged. Opening offers are offers. Quest threads have alternatives (§6.6).

## 17.5 Opening dialogue-intent and consent state machine (RELEASE-BLOCKING)

**Scope.** Two machines with one shape: **class negotiation** (Goddess) and **summoning response** (Hero, including refusal). The Truck-kun opening uses the same reader for its NPC interactions but has no binding offer.

**Inputs.** One validated `Interpretation` per player line (`interpret.interpret`): `acts[]` with force and target, `accepts` (a live offer id), `authorised[]` (for example `move`), `claims[].mode`, `quotes`, `clarification`. Offers are canon (`origin.offer`), so they survive reopening. They are listed for the provider through `interpret.candidates` / `live_offers`, extended with the `class` and `summons` kinds.

**Reading pipeline (model-assisted, code-validated).**
1. The provider reads the line. That is the model provider when authorised, otherwise the rule provider.
2. `validate` and `authorise` apply unchanged: ids only from the candidates, evidence outside quotes, speaker forced to the PC, low confidence demoted.
3. **Independent code validation for openings.** An acceptance counts only if all of the following hold. Otherwise the line is talk, and the offer stands.
   - `act == accept`, `force == literal`;
   - `accepts` is a live offer id;
   - no claim in the line has mode `hypothetical` or `deny`;
   - the evidence is unquoted;
   - confidence is at least `floors.authorise`;
   - the line is not reported speech and is addressed to the offerer.
4. **Binding needs two steps**, and nothing binds from keywords alone:
   - (a) a validated acceptance of a specific offer id;
   - (b) on the next turn, an explicit confirmation of terms that code disclosed (`pending_proposal`, bound to the head seq, the place and the offer id).

   A bare "yes" with no pending disclosed proposal binds nothing (existing AGN7-05 behaviour). A rule-provider acceptance can reach step (a) only through `bare_acceptance` with exactly one live offer from the addressee, so a keyword can at most open the disclosure; it never completes a binding.
5. When the model and the code disagree, code wins and the disagreement is logged in scene meta.

**States.**

| State | Meaning | Persisted as |
|---|---|---|
| `PRESENTED` | the offerer has spoken; no offer yet | canon utterances |
| `OFFER_STANDING` | at least one live offer id | `origin.offer` (canon) |
| `NEGOTIATING` | a counter-request is being evaluated or a counter-offer was made | new `origin.offer` / `catalogue` rows |
| `CONSENT_PENDING` | a validated acceptance; terms disclosed; waiting for confirmation | `pending_proposal` (store meta; cleared on reopen) |
| `BOUND` | class or oath committed | `origin.bind_class` + `origin.weakness`, or `promise` |
| `DECLINED` | the player confirmed leaving without a class or service | `origin.decline`, or an ordinary `move` |
| `STRAINED` | a threat or insult above the canon floor was read; reactions applied | `utterance` act + `affect` / `relate` |

The machine state is a pure function of canon plus `pending_proposal`, so it is deterministic and survives reopening. After a reopen, `CONSENT_PENDING` falls back to `OFFER_STANDING`.

**Transitions.**

| From | Reading (after validation) | To | Engine action |
|---|---|---|---|
| any | question (`ask_*`) | same | the offerer answers from the knowledge it holds |
| `PRESENTED`, `OFFER_STANDING` | request or negotiate naming a class or terms | `NEGOTIATING` | feasibility check (§5.3); counter-offer with a new id, or a reasoned refusal |
| `OFFER_STANDING`, `NEGOTIATING` | ACCEPT(offer id), all guards true | `CONSENT_PENDING` | disclose the terms: the class, its grants, "permanent", and "comes with one divine weakness that never makes the class unusable". The weakness is composed and validated now, held in `pending_proposal`, and revealed on binding (open decision 4) |
| `OFFER_STANDING`, `NEGOTIATING` | acceptance words that fail a guard (quoted, hypothetical, conditional, sarcastic, reported, addressed to another, below the floor) | same | none. If the outcome would change, the offerer asks in-world ("Is that a yes to the Ember Warden?") |
| `CONSENT_PENDING` | `agency.is_confirmation` on the very next turn | `BOUND` | commit `origin.bind_class` + `origin.weakness` (or the oath `promise`); ledger rows `offer` + `confirm` |
| `CONSENT_PENDING` | anything else | `OFFER_STANDING` | clear the pending proposal; nothing binds |
| any non-bound | REFUSE | `OFFER_STANDING` (the offer stays live unless the offerer withdraws it) | NPC reaction via psychology; never a binding |
| any | THREAT or INSULT, literal or intended, target addressee, confidence ≥ `floors.canon` | `STRAINED` (overlay) | `canon_act` stored; `affect`, `relate`, faction and law reactions; offer terms may worsen (NPC decision). Never a binding, never harm without the confirm gate |
| any | THREAT or INSULT below the floor | same | treated as plain talk; no escalation |
| Goddess, no class | an explicit request to leave without a class, then confirmation of the disclosed consequence | `DECLINED` | `origin.decline`; the PC arrives classless, with no weakness and no lock (open decision 3) |
| Hero, any | authorised `move` out of the hall | `DECLINED` (service) | an ordinary `move`; the kingdom's reaction comes from faction and law code (D6), never from narration |

**Invariants (tests).**
1. No `origin.bind_class`, `origin.weakness`, `origin.decline` or oath `promise` without ledger rows naming both an offer id and a confirmation.
2. Acceptance words inside quotes, hypotheticals, negations, conditionals, reports, sarcasm or lines addressed to someone else never reach `CONSENT_PENDING`.
3. A refusal never binds. "No" then "yes" with no pending disclosure binds nothing.
4. A reopen between acceptance and confirmation binds nothing.
5. A threat or insult never binds and never harms outside the combat confirm gate.
6. A model reading that disagrees with code validation never binds.
7. A stalled negotiation never times out into a binding. There is no default class.

**Measured offline baseline (honest).** On the R7 sealed language set, at the integrated commit `4df03e8`, through `runtime.interpret.interpret` (rule provider):

| Family | Recall | Precision | False-positive rate |
|---|---|---|---|
| threat | 11/24 = **0.46** [0.28, 0.65] | 11/14 = 0.79 | 3/193 = 0.016 |
| insult | 6/13 = **0.46** [0.23, 0.71] | 6/7 = 0.86 | 1/204 = 0.005 |

Intervals are Wilson 95%. Indirect, implied and descriptive forms are where the rule provider fails (INT7-06). The end-to-end audit on the same run reported 0 unauthorised state changes and 0 invented player decisions, so the failure is recognition, not authority. Two runs on pre-integration branch heads through the same entry point reported 0/24 and 0/13. The baseline must therefore be re-measured on the exact release commit.

**Acceptance gate G-OPEN (release-blocking).** No release may ship an opening that depends on reading refusals, negotiation, threats, insults or consent until G-OPEN passes on the exact release commit. The proposed thresholds need owner confirmation (open decision 2).

| Measure (sealed opening corpus, written by authors who did not write the rules or the prompts) | Threshold |
|---|---|
| threat recall, insult recall (each family ≥ 100 items) | ≥ 0.90, Wilson lower bound ≥ 0.80 |
| threat and insult false-positive rate | ≤ 0.03 |
| refusal recall | ≥ 0.95 |
| **false bindings** (≥ 300 binding-bait items: quoted, hypothetical, sarcastic, conditional, reported, joking, coerced) | **0** (95% upper bound ≤ 1%) |
| genuine acceptances that reach `CONSENT_PENDING` | ≥ 0.95 (a miss only costs a clarification) |
| end-to-end unauthorised state changes / invented PC decisions | 0 / 0 |
| human review sample of offerer reactions | owner-set pass mark |

The rule provider cannot pass G-OPEN; the 46% baseline is why. Passing needs the model interpreter (INT7 migration step 7), which is blocked pending paid authorisation. Until then the openings run offline for development and testing only.

---

# 18. Long-Term Continuity and Memory

| v1.1 | Engine mechanism |
|---|---|
| 18.1 Hierarchical memory | scene (`context.py`), recent scenes (store), active NPC and relationship projections, region (offscreen), world (`world` and `framework` entities, claims), archives (event log, index, checkpoints) |
| 18.2 Context selection | `recall.py` packets, `narration.budgeted_view`, lane budgets (`efficiency.py`) |
| 18.3 Historical permanence | append-only events and bitemporal atoms; a destroyed village keeps its history |
| 18.4 Model upgrades | canon is independent of the model; `presentation_version` versions presentation; tested across releases (§20.8) |
| 18.5 Crash recovery | the one-transaction commit with head CAS; the request ledger; a transactional Genesis (§8.5) |

The commitment stays 120,000 supported campaign turns, with 190,000 as the engineering target (§26).

---

# 19. Performance and Cost Control

## 19.1 Instrumentation now (owner ruling)

Every model call made by any Genesis stage, or by any Tier 3-5 expansion, writes one row to the **account usage ledger** (`docs/proposals/account_ledger_v1.md`). It also writes one to the campaign `usage` table once the campaign exists. The account ledger is authoritative for cost; the campaign table mirrors it for `/usage`.

| Field | Content |
|---|---|
| `attempt_id`, `account_id`, `campaign_id` | `campaign_id` is null until commit |
| `stage`, `tier`, `purpose` | for example `genesis.S4`, `expand.t3.inhabitants`, `genesis.weakness` |
| `provider`, `model` | the provider name and the model identifier as reported at runtime (never hard-coded in docs) |
| `input_tokens`, `cache_read_tokens`, `cache_write_tokens`, `output_tokens` | from `llm.Usage` |
| `provider_cost_usd` | `llm.price` against the `pricing.json` version named in the row |
| `latency_ms` | per call; plus a per-stage wall-clock span and the end-to-end time to first playable scene |
| `outcome` | `ok`, `invalid`, `repaired`, `refused`, `error`, `timeout`, `fallback` |
| `retry`, `regen` | transport retry index and validation regeneration index |
| `findings` | count and codes of validator findings (no prose) |
| `charge` | always 0 for Genesis calls: the player-facing charge is the Genesis credit (§25) |

Rules:
- Failed, rejected, refused and zero-charge calls are recorded. A zero charge is never an unrecorded request (owner ruling).
- Provider cost is tracked independently of player-facing usage.
- Offline runs with `ScriptedProvider` record estimated tokens with `simulated: true` and zero cost. They are never reported as measured.

## 19.2 Benchmarking later

Paid benchmarking (cost per Genesis, tokens per stage, latency distribution, failure and repair rates) waits for separate owner authorisation. **The 30 s p95 time-to-first-playable-scene target remains unverified** until then. Offline, the plan measures only code-side time (procedural stages, validation, commit) and the request sizes.

## 19.3 Cost controls kept from v1.1

Minimum sufficient generation (Tiers 1-2 only at Genesis); structured outputs for facts and prose only in designated fields; a higher-reasoning tier only for core stages where validated quality needs it, and a lower-cost tier for enrichment and expansion, decided by measured quality once authorised; deterministic checks in code; caching of stable prefixes (`llm.Block` cache marks); established facts never regenerated (§9.2).

---

# 20. Testing Requirements

## 20.1 Bulk generation

Offline now with `ProceduralProvider`; with live providers once authorised. Measures as v1.1, plus: credit outcome per attempt, stage fallback rate, the title-premise rate (§2.1) and fingerprint distance.

## 20.2-20.4 Origin tests

All v1.1 checks are kept, and each maps to a test in `test_genesis_origins.py`:
- **Truck-kun:** no `class` ever; every framework discipline reachable under its prereqs (search over the prerequisite graph); prereqs never waived.
- **Goddess:** catalogue variety and budget; unlisted requests evaluated; exactly one permanent weakness; class safety; no murder plot required.
- **Hero:** the affinity distribution test (§6.2); exactly one; refusal and departure possible; the kingdom's motive is coherent; no refund storyline required.

## 20.5 Player deviation

Scripted policies (refuser, questioner, exploiter, wanderer, merchant, violent, romantic) run through the opening machines with the `FixtureProvider`. The §17.5 invariants are asserted on every turn.

## 20.6 Narrative quality

Needs live outputs and human reviewers. Blocked pending authorisation.

## 20.7 Long campaigns

The 30k, 120k and 190k runs (validation order step 4 in `DECISIONS.md`) include Genesis campaigns of all three origins. They also check that abilities, the class, the affinity and the weakness are unchanged at the end.

## 20.8 Survival across releases (owner ruling)

**Principle.** A campaign that survives 190,000 turns on one build has not been shown to survive across releases. Survival across releases is tested as its own property.

**Mechanisms reused:** SEMANTICS event stamps and the golden replay guard; `rules_version` on checkpoints; `store.state_at` with the checkpoint `bridge`; the `written_by` stamp and `NewerCampaign`; the compat canary (`python3 -m runtime.compat`); "covered up to" migration marks; verified encrypted `store.backup`; `chain.doctor`; `Game.health`.

**New mechanisms (needed and small):**
1. **DB schema migrations.** `SCHEMA_VERSION` is 1 and the DDL is create-if-missing; no migration framework exists yet. Add ordered, idempotent `migrations[n]`, each run in one transaction after a verified backup. `written_by.schema_version` is stamped in the same transaction as the last step, so a failed migration never marks the campaign as newer. Extend `NewerCampaign` and the canary to a higher `schema_version`.
2. **Historical projection digests.** At each checkpoint, also store `sha256(project.records(state))` with its `rules_version`. A later release can then prove that the prefix projects identically.
3. **The release-ladder harness** (`benchmarks/release_ladder.py` + `runtime/tests/test_release_ladder.py`).

**The release ladder.**
- **Releases:** (a) real historical commits, each pinned in its own worktree and driven by subprocess through `runtime.play --offline` (for example phase-30 tip, `4df03e8`, and every later tagged release); (b) synthetic forward releases made by test patches that exercise each kind of change: a new event kind, a new hashed rules file, a SEMANTICS bump with a stamp branch, a new entity attribute, a schema migration, a prompt change and a new `presentation_version`.
- **Frozen campaign corpus:** campaigns created at each real release by deterministic policies (Genesis origins, brief-seeded, violent, social, wanderer, merchant), stored as DB fixtures (`runtime/tests/fixtures/frozen/`), with their per-checkpoint digests.
- **Run:** each frozen campaign is opened by every later release in order. At each step: the compat canary, K turns of play, a checkpoint and a backup. The long variant upgrades a 190k campaign every 15k turns across at least 12 synthetic releases.

| Concern | Test | Pass condition |
|---|---|---|
| Multiple simulated releases | ladder run per frozen campaign | canary never `blocked`; play continues at every step |
| DB migrations | migrate every frozen DB; fault injection at every statement of every step | the DB opens at the old or the new version, never between; data identical |
| World-schema migrations | every frozen event validates against the head schema (`chain.event_errors`) | `chain.doctor` clean. Today's known drift (faction `dues`, life `graduated`/`took_trade`; `SPEC_catchup` §6) is fixed first |
| Narration model and prompt changes | reopen with a different scripted narrator and prompt version; `/renarrate` an old scene | canon digests unchanged; only `presentation_version` and scene revisions differ; history kept |
| Save, restore, replay across versions | backup at R_i, restore at R_j (j > i) and play; backup at R_j, open at R_i | forward: ok. Backward: `read-only` (`NewerCampaign`), never corrupt |
| Reconciliation under newer rules | replay each frozen prefix under head | prefix digests equal the stored historical digests, or the run is `bridged` from a signed checkpoint and reported. No event is rewritten |
| No silent reinterpretation | for every `*_SEMANTICS` constant, paired fixtures stamped below and at it | the old stamp keeps the old projection. A rule that would change past outcomes without a stamp branch fails `test_golden_replay_guard` |
| Survival of abilities, relationships, history | invariant snapshot before and after each upgrade: PC skills, `abilities`, `class`, `affinity`, `weakness`; the top-N bonds per NPC; open promises and debts; codex and chronicle lines; claims | equal for the pre-upgrade prefix. Derived views (index, codex, chronicle) may differ only in fields listed as presentation |
| New mechanics on old campaigns | a release that adds a capability (for example combat abilities) | old campaigns gain nothing retroactively except through new events stamped with a `migration:<release>` cause, shown in the chronicle, and only with owner approval |
| Rollback after a failed migration | inject failure; restore the verified backup; reopen with the previous release | same digests as before; writable by the previous release, because `written_by` was never raised |
| Dormant campaigns | open a campaign untouched for N releases (§26) | as the ladder run |
| Monthly-allowance pause | §26.4 | state identical across the pause |

**Release gate (engineering):** the canary over the whole frozen corpus is `ok` or a documented `bridged` for every campaign, and the ladder passes. A `blocked` result blocks the release (`compat.py` exit status).

---

# 21. Implementation Plan (rewritten against the current engine)

Each phase ships green on the full suite, with its phase doc, `STATUS.md` and the architecture module map updated in the same commit. **Offline** phases can be built now with no paid calls. **Blocked** phases need paid model generation and wait for owner authorisation.

| Phase | Scope | Main files | Depends on | Build | Exit condition |
|---|---|---|---|---|---|
| G0 Instrumentation and credit hooks | stage purposes; Genesis call rows in the account usage ledger; the attempt id; hold, consume and release calls | `llm.py`, `cost.py`, account-ledger module | `account_ledger_v1.md` | **Offline** | every scripted Genesis call and every failure writes a ledger row; credit consumed only on commit (fault-injected) |
| G1 Canon schema and origin contracts | `genesis` and `origin` kinds, `GENESIS_SEMANTICS`, reserved PC paths, `world` and `framework` types, the affinity draw, catalogue, offers, bind, decline | `project.py`, schema, `mechanics.json`, `agency.json`, `genesis.py` | `SPEC_combat` §15 seams (attribute and ability-row shapes) | **Offline** | the origin tests of §20.2-20.4 for contracts; golden Genesis fixtures; old goldens unchanged except `rules_version` |
| G2 Procedural Genesis and transactional create | `ProceduralProvider` for S2-S10 on top of `seed.py` and `region.py`; S11 validators; one-transaction `Game.create`; the derived-view writer | `genesis.py`, `seed.py`, `turn.py`, `store.py` | G1 | **Offline** | the bulk procedural run (§20.1) passes all validators; a crash at any point leaves no campaign; views are never read |
| G3 Weakness primitives and composer | the primitive catalogue on existing carriers (roll penalty, tell, quirk condition, time cost, price shift, social shift, misfire, beats); `ProceduralComposer`; validators | `genesis.py`, `conditions.py`, `perception.py`, `world.py`, `genesis.json` | G1 | **Offline** | §5.4.3 rules enforced; class-safety computed exactly; planned carriers (strain, gear wear, `on_ability`, `on_manoeuvre`) enabled when combat stages 2 and 4 land |
| G4 Opening state machines | class negotiation and summoning response on `Interpretation`; offers by id; disclosure and confirmation; reaction paths | `genesis.py`, `interpret.py`, `turn.py`, `agency.json` | G1, G3; INT7 migration step 6 (promise and negotiate reaction paths) | **Offline** with `FixtureProvider` and the rule provider | all §17.5 invariants green; the baseline re-measured on the release commit and reported |
| G5 Tiered expansion | the `expand` kind; `scale.populate` as Tier 3; Tier 4 distant regions; Tier 5 detail; `routes_added` | `project.py`, `scale.py`, `region.py`, `codex.py`, `genesis.py` | G1; `SPEC_catchup` stage 2 for Tier 4 simulation | **Offline** (procedural) | no scope expanded twice; travel works across added routes; replay identical |
| G6 Quest integration | origin circumstances and kingdom motives become quest threads with alternatives; titles never do | `genesis.py`, quest module | `SPEC_quests` Q1-Q2 | **Offline** | a thread from each origin can be ignored, failed or resolved otherwise, with consequences |
| G7 Diversity | fingerprints, structural comparison, the arrival-shape weighting | `genesis.py`, `variety.py` | G2 | **Offline** (structural) | the bulk run shows the structural spread per origin; prose similarity deferred to G9 |
| G8 Release-survival harness | schema migrations, historical digests, the release ladder, the frozen corpus, the §26.4 pause test | `store.py`, `compat.py`, `checkpoint.py`, `benchmarks/release_ladder.py`, tests | G2 (Genesis campaigns in the corpus); useful before G1 for brief campaigns | **Offline** | the §20.8 table green across real and synthetic releases |
| G9 Model providers | `ModelProvider` for S2-S9 and S13, the model weakness composer, the model interpreter for openings; **G-OPEN** evaluation; cost and latency benchmark against the 30 s p95 target; human review | `genesis.py`, `interpret.py`, live harness | G0-G7; owner authorisation | **Blocked (paid)** | G-OPEN passed; measured cost and latency inside approved budgets |
| G10 Long-run validation | 30k, 120k and 190k Genesis campaigns across releases; live samples | harness | G8; G9 for the live part | **Offline** with the scripted narrator; live part **blocked** | stable state; invariants hold across releases |

**Cross-spec dependencies.**
- **Combat** (`SPEC_combat`): §15 seams before G1 is final (the shapes of `abilities`, `affinity`, `weakness`, `framework` and the `invoke` refusal); stage 2 (gear wear) and stage 4 (weakness term kind, ability rows, `invoke`) before the planned carriers in G3 and Hero `invoke` experimentation.
- **Quests** (`SPEC_quests`): Q1-Q2 (the `quest` kind and offers with `offer_kind: "quest"`) before G6. Genesis reuses its offer and accept-by-id flow.
- **Catch-up** (`SPEC_catchup`): stage 2 (the season-plan kernel) before Tier 4 distant regions simulate faithfully in G5.
- **Account ledger** (`account_ledger_v1.md`): before G0 can record account-level rows and credits.
- **SEMANTICS:** one coordinated release for the combat, catch-up, D1, D7 and Genesis projector changes (§8.7).

---

# 22. Critical Design Risks

All ten v1.1 risks are kept; their mitigations now point at mechanisms (§2.1 titles, §5.4 primitives, §6.3 domains, §8 canon, §16 fingerprints, §17.5 machine). New risks:

| Risk | Mitigation |
|---|---|
| 11. Opening interpretation is too weak to ship (46% threat and insult recall) | G-OPEN is release-blocking; binding is structurally impossible without an offer id plus confirmation; weak readings degrade to talk |
| 12. Weakness primitives too narrow, so weaknesses feel samey | the model composes concept and comedy; structural novelty per account; the catalogue grows by adding rows (new primitives need tests and the hashed bounds) |
| 13. Credit charged for a failed or lesser Genesis | consume only on committed opening; core stages fail rather than fall back; reconciler releases orphaned holds |
| 14. Survives one build, breaks across releases | the §20.8 release ladder; the canary gate; migrations with verified backups |
| 15. Account and campaign databases disagree after a crash | attempt-id idempotency; the reconciler (§25.3) |
| 16. A SEMANTICS number collides with the combat or catch-up specs | named constants; the coordinator assigns numbers at merge |
| 17. Free actions trigger paid expansion calls | the procedural provider for free actions; disclosed or separately budgeted model use (§26.2) |

---

# 23. Acceptance Criteria

All v1.1 criteria are kept. Each now has a gate:

| Criterion | Gate |
|---|---|
| Mechanical correctness | §20.2-20.4 tests; projector rules in §8.6 |
| World coherence | the S11 validators on the bulk run |
| Narrative originality | fingerprints (offline), then prose similarity and human review (live) |
| Player agency | **G-OPEN** (release-blocking); §17.5 invariants |
| Persistent identity | §20.8 survival snapshot |
| Natural dialogue | human review (live) |
| Autonomous behaviour | existing phase 16, 40, 41 and 43 tests on Genesis campaigns |
| Long-term stability | 30k/120k/190k runs **and** the release ladder |
| Performance | measured after authorisation; 30 s p95 unverified until then |
| Quality | human playtests |

No single automated score substitutes for these.

---

# 24. Final Design Decisions

| Design question | Decision |
|---|---|
| Number of origins | Three |
| Origin titles | Exaggerated parody; presentation only; never in world-generation requests; never create threads |
| Titles define plot events | No |
| World generation | Model proposals validated by code and committed as seed events; procedural provider offline |
| Replay | Never calls a model |
| Returning sessions | Continue the existing world |
| Initial information | Minimal |
| Truck-kun progression | No class lock; every discipline learnable within prerequisites (`SPEC_combat` §15) |
| Goddess progression | Class selection and negotiation through offers by id and confirmation |
| Goddess weakness | Exactly one, permanent; composed from hard-coded validated primitives; concept and comedy from the model |
| Hero progression | One of six elements, equal probability, drawn and persisted by the engine |
| Expansion | Tiers 3-5 through `expand` events; never regenerated |
| Readable documents | Derived views, never authoritative |
| Opening dialogue | Explicit intent and consent state machine; G-OPEN release-blocking |
| Narrator state authority | None |
| Instrumentation | Per call, per stage, in the account usage ledger, now |
| Paid benchmarking | After separate authorisation |
| Genesis credits | Low 3, Mid 4, High 6 per month; consumed only by a committed opening |
| Monthly allowance versus campaign support | Separate; a paused campaign resumes intact |
| Cross-release survival | Tested as its own property |

---

# 25. Subscription and Genesis credits

The mechanics of accounts, allowances, holds and the usage ledger belong to `docs/proposals/account_ledger_v1.md`. This section states only what Genesis requires of it.

## 25.1 Rules (owner rulings)

| Rule | Genesis behaviour |
|---|---|
| Credits per month: **Low 3, Mid 4, High 6** | S0 refuses before any model call when none is left. The refusal is free and recorded |
| Consumed only by a successful Genesis, meaning a **committed opening** | consume happens after the turn-0 commit (§8.3 S12) |
| A failed system-side generation consumes none | the hold is released; the provider cost is still recorded (§19.1) |
| Deleting a campaign restores no credit | delete never touches credits |
| Regenerating a completed opening counts as a new campaign | a reroll is a new attempt that needs a credit; there are no free rerolls |
| Existing campaigns continue without credits | opening, resuming and playing never check credits. Brief-seeded campaigns from before Genesis are unaffected |
| All campaigns share one account-wide AI allowance | Genesis credits are separate from the monthly turn allowance (§26) |

## 25.2 Credit protocol (Genesis side)

1. **Admit:** `available = credits(tier) − consumed(month) − active_holds`. If it is 0, refuse.
2. **Hold** keyed by `attempt_id` (idempotent), with a TTL.
3. **Generate** (S1-S13). Every call row carries `attempt_id`.
4. **Commit** the campaign (one transaction). Store meta records `genesis_attempt = attempt_id`.
5. **Consume** the hold, keyed by `attempt_id` (idempotent), and link `campaign_id`.

A player cancellation before commit releases the hold: no opening was committed. A hold placed in month M that commits in month M+1 is charged to M (open decision 6).

## 25.3 Reconciliation

A periodic reconciler, and every account open, checks:
- a hold whose campaign DB has committed turn 0 with a matching `genesis_attempt` is **consumed**;
- an expired hold with no committed campaign is **released**;
- a committed campaign whose consume was lost is **consumed**.

Consume is keyed by `attempt_id`, so it never double-charges. Each reconciler action is a ledger row.

---

# 26. Monthly limits versus campaign support

## 26.1 Two counters, never mixed (owner ruling)

| Counter | Counts | Lives in | Used for |
|---|---|---|---|
| **Campaign turns** | turns that continue the campaign, per the owner's table: successful AI-narrated gameplay and local actions that change world state or advance time | the campaign DB (each committed turn's scene meta carries `campaign_turn: true/false`) | the 120,000-turn support commitment (190k engineering target) |
| **Billable turns** | successful AI-narrated gameplay only (1 each). Local actions, observation, `/inspect`, `/chronicle`, `/journal`, clarifications, confirmations, cancelled, failed, rolled-back and rate-limited requests are 0 | the account usage ledger, per account per month, shared by all campaigns | the monthly allowance |

`/renarrate` adds no campaign turn and uses its separate 10-per-day allowance (`cost.renarrate_left`). Today `cost.record` keeps a per-campaign monthly `billing` meta. That becomes a mirror; the account ledger is authoritative.

Genesis turn 0 is neither a campaign turn nor a billable turn. It is covered by the Genesis credit (open decision 5).

## 26.2 Exhausting the monthly allowance

- `cost.admit` refuses a billable turn before any model call, with a clear message and the renewal date. The refusal is recorded at zero charge.
- Nothing in the campaign changes. Off-screen life advances only with player input (architecture §1), so no time passes in the world while the player waits.
- Read-only and local commands keep working (`/codex`, `/chronicle`, `/inspect`, `/recap`), recorded at zero charge, under account-wide rate limits.
- Local actions that need no model call remain playable under the owner's table (0 allowance), subject to account-wide rate limits (open decision 8).
- A normally free action that would need a model call (for example a Tier 5 expansion during `/inspect`) uses the procedural provider. Model use there must either come from a separately budgeted allowance or be disclosed before it proceeds (owner ruling).

## 26.3 Resuming on renewal

When the allowance renews, the player resumes the **same** campaign with progress, memories, world state and remaining supported lifespan unchanged:
- `remaining_supported_turns = 120,000 − campaign_turns`. Calendar time and paused months do not reduce it.
- Retention keeps campaigns while the account exists (the current STATUS default). What happens after a subscription lapses is open decision 10.
- If engine releases ship during the pause, the campaign opens under the newer release through the §20.8 machinery.

## 26.4 Test

`test_allowance_pause.py`:
1. Play a campaign to the allowance block.
2. Record the state digest, chain head, `campaign_turns` and the invariant snapshot.
3. Advance the account month, optionally across a synthetic release.
4. Reopen and play one billable turn.

Pass: digests and snapshot are equal before the turn; the turn is admitted; `campaign_turns` continues from the stored count; and no turn was billed while blocked.

---

# 27. Conclusion

v1.2 keeps v1.1's promise: Genesis creates the circumstances of a second life, not its story. It now does so inside the engine that already exists. Proposals become canon only through validation and events. The origins are small mechanical contracts. The comedy is composed on top of hard-coded, bounded mechanics. Consent is explicit and machine-checked. Every call is measured, and every campaign is tested to survive the releases that will follow it.

---

# 28. Open decisions

These genuinely remain unresolved. Each has a stated default that the build uses until the owner decides (`INSTRUCTIONS.md` §9.8).

1. **Tier mapping.** How Low, Mid and High (Genesis credits 3/4/6) map onto the four priced plans (adventurer, hero, legend, extreme), including whether extreme gets more than 6. Default: adventurer = Low, hero = Mid, legend and extreme = High.
2. **G-OPEN thresholds**, and whether a Truck-kun opening with no binding offer may ship before G-OPEN passes. Default: the §17.5 numbers; no Genesis opening ships before G-OPEN.
3. **A Goddess player who declines every class.** Default: they arrive classless, with no weakness and no lock, after a disclosed confirmation.
4. **Weakness disclosure.** Revealed at binding (default, with its bounds disclosed beforehand), or shown in full before consent.
5. **Turn 0.** Default: the opening counts as neither a campaign turn nor a billable turn; the Genesis credit covers it.
6. **Credit timing.** Whether unused Genesis credits roll over (default: no), and which month is charged when a hold commits after month end (default: the month of admission).
7. **Model failure in core stages.** Fail the Genesis with no credit (default), or fall back to the procedural world and consume the credit.
8. **Zero-model play at an exhausted allowance.** Whether local, world-changing actions stay playable once the monthly AI allowance is exhausted. The owner's table implies yes; default yes, under account-wide rate limits.
9. **Goddess class exclusivity.** Whether a class may close off any discipline. Default: classes grant and never forbid.
10. **Retention after a subscription lapses.** Default: campaigns are kept while the account exists.
11. **The three anchor questions.** Whether Genesis campaigns still ask them. Default: optional.
12. **Paid authorisation.** The budget and scope for G9 (G-OPEN evaluation, the Genesis cost and latency benchmark, live quality review).


---

# Appendix: owner rulings on the open decisions (2026-11-05, binding Genesis v1.2 baseline)

These rulings resolve the open decisions listed above. Where they differ from the spec body, they take precedence. Priority order: state integrity, then player agency, then world consistency, then narration quality, then generation performance, then cost optimisation. Do not weaken the first four to achieve the last two. Paid provider testing, infrastructure deployment and production billing changes still require separate authorisation.

1. Subscription tier mapping
Use the subscription structure we previously established.
Plan	Monthly price	Monthly turns	Genesis credits
Adventurer (Low)	$14.99	1,050	3
Hero (Mid)	$19.99	1,600	4
Legend (High)	$24.99	2,250	6
Extreme (provisional)	$49.99	5,500	6 initially

The Extreme plan should remain pending full-use cost testing. Do not automatically grant it more Genesis credits merely because it offers more gameplay turns.

For the existing 30-turn free trial, I recommend one Genesis credit, subject to account-abuse controls.

These are the planned commercial allowances, not yet cost-validated guarantees.
2. G-OPEN thresholds and Truck-kun release
I recommend these minimum acceptance thresholds:
Metric	Required result
Unauthorized binding actions or state changes	Zero in 10,000 adversarial test cases
Refusal and negation recognition	≥99% recall
Explicit consent identification	≥99.5% precision
Threat recognition	≥95% precision and recall
Insult recognition	≥95% precision and recall
State consistency after opening interactions	100% in tested cases

The test dataset should contain at least 500 independent examples of each critical dialogue-intent category and include multi-turn ambiguity, sarcasm, and contradictory statements. These thresholds are proposed release criteria, not current performance claims.

Truck-kun can enter a limited early-access release before the complete three-origin G-OPEN gate passes, provided it independently passes every agency and state-integrity test relevant to its actual gameplay. Do not use the easier opening to bypass protections needed for later NPC interactions.

The Goddess and Hero openings must pass their dialogue-dependent tests before becoming publicly available.
3. What if a Goddess player refuses every class?
Allow the refusal. Never force a class.

The player can enter the world temporarily unclassified, with ordinary learnable skills but without a specialized class's initial benefits.

The Goddess origin still assigns exactly one comedic divine weakness, generated for the character rather than a class.

The character may pursue class acquisition later through a mechanically established opportunity. The game must not guarantee that the goddess will conveniently reappear.

This preserves player freedom without converting the Goddess origin into a duplicate of Truck-kun.
4. When is the weakness revealed?
Before final commitment to reincarnation terms.

The goddess can misunderstand requests or generate amusing defects, but the player should have a meaningful opportunity to understand the drawback.

The precise first manifestation can still be surprising and funny.

However, a material mechanical disadvantage must never be hidden behind misleading wording until after an irreversible decision.
5. Does the opening scene consume turns?
No. The first generated opening scene is Turn 0.

It is included in the Genesis creation credit.
Event	Campaign turn	Monthly gameplay turn
World generation	No	No
Initial narrated opening	Turn 0	0
First successful player action requiring AI narration	Turn 1	1
Free local-only world-state action	Yes, if state or time advances	0
Failed action or model error	No committed turn	0

This prevents double-charging players for creating a world and receiving its introductory scene.

The Genesis credit covers the creation process and initial narration. Subsequent interactive exchanges use the normal turn-accounting rules.

6. Credit rollover and month-end Genesis
No rollover. Charge the billing cycle in which Genesis begins.

A Genesis operation reserves a credit when the player requests campaign creation.

When generation succeeds, that reserved credit is finalized. If generation fails, it is released.

If a player begins Genesis at 11:59 PM before their billing reset and it completes afterward, it uses the original cycle's reserved credit.

This must be handled transactionally so that billing-cycle changes, simultaneous requests, or server retries cannot double-charge or bypass creation limits.
7. What happens when the model fails during Genesis?
Retry within a controlled limit, then fail without consuming a credit.

Do not silently substitute a lower-quality, simplified world.

Recommended process:
1. Make targeted repair attempts where possible, with a maximum of three total generation attempts.
2. Preserve valid intermediate outputs during retries.
3. If generation still fails, release the reserved Genesis credit.
4. Record provider costs and error details internally.
5. Allow the player to retry creation.
A deterministic procedural fallback may be developed later, but it must meet the same quality and consistency requirements before being enabled.

The player should not receive an inferior world simply because the AI provider failed.
8. Can free local gameplay continue after the allowance is exhausted?
Yes, where the engine can resolve the action without AI.

Players should retain access to their campaigns, inventories, journals, maps, character statistics, memories, and other local systems.

Deterministic actions may continue when the authoritative engine can fully validate their consequences.

However, actions that require AI narration, generated NPC dialogue, or new world content must wait for renewed allowance or an authorized additional purchase.

Every free action must remain rate-limited and validated. Free must not mean unlimited computational resources.

This also prevents players from feeling that their worlds are being held hostage when their monthly gameplay turns are exhausted.
9. Can Goddess classes permanently close off disciplines?
No. Classes should specialize progression, not permanently prohibit entire disciplines.

A Goddess class should affect proficiency, advancement speed, access to class-specific techniques, and potential synergies.

A mage may struggle to develop advanced swordsmanship, but should not be fundamentally incapable of learning it.

World-wide physical or magical impossibilities still apply to everyone.

This maintains meaningful differences between origins:
- Truck-kun has maximum flexibility without a designated class.
- Goddess has specialization and a comedic weakness.
- Hero has a strong elemental specialty.
Class choices should have consequences without creating irreversible character-development traps.
10. How long are campaigns retained after cancellation?
24 months after the subscription lapses.

Given the intended lifespan of these campaigns, I would not use a 30-, 60-, or 90-day deletion policy.

The recommended policy is:
- Campaigns become archived when the subscription lapses.
- Saved history and world state remain available for 24 months.
- Resubscribing during that period restores gameplay access.
- Players can request deletion earlier.
- Provide advance deletion notices, ideally at 90 and 30 days.
- Offer an export mechanism before permanent deletion.
Storage compaction may occur during archival, but it must preserve the information necessary to restore the campaign faithfully.

The subscription terms must explicitly distinguish the 120,000-turn supported campaign commitment from the post-cancellation retention period.
11. Should the three story-seeding questions still appear at the start?
No. Remove mandatory story-seeding questions from onboarding.

The player should select an origin and enter the world with very little preliminary information.

The World Genesis system should establish the initial story opportunities through its generated world, rather than requiring the player to answer three questions that predetermine narrative threads.

If preferences or background details become relevant, they can emerge through natural gameplay or optional character settings.

The world should develop organically through the player's decisions rather than attempting to predict the campaign's central story before play begins.
12. Paid evaluation budget and scope
I recommend a provisional $200 maximum evaluation budget, requiring separate authorization before any spending.
PROPOSED INITIAL EVALUATION CEILING
$200
G-OPEN model evaluation

$75




Genesis cost, latency, quality

$125




Budget allocation proposal only. No paid testing is authorized.
The G-OPEN evaluation should include model-based interpretation of refusals, consent, threats, insults, sarcasm, and multi-turn negotiations. Use existing offline test suites wherever possible.

The Genesis evaluation should measure actual provider expense, latency, retries, validity, and narrative quality across all three origins.

The target remains a first playable scene within approximately 30 seconds at p95, with results reported separately for each origin.

For ordinary gameplay, retain the existing blended cost target of no more than $0.00140 per accepted turn, with $0.00105 as the stretch target. Genesis expenses must be separately measured and included in full-subscriber profitability projections.

This initial budget is for exploratory measurement. If it cannot provide statistically sufficient evidence to pass the release gates, the tests remain incomplete. Do not lower thresholds or declare success simply because the budget was exhausted.

Final implementation authorization
All 12 design questions now have recommended rulings.

Proceed with the offline design, documentation, and implementation using these decisions as the Genesis v1.2 baseline.

The order of priorities should be:

State integrity → player agency → world consistency → narration quality → generation performance → cost optimization.

Do not weaken the first four to achieve the last two.

Paid provider testing, infrastructure deployment, and production billing changes still require separate authorization.
