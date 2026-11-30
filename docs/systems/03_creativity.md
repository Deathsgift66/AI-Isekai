# 03 Creativity

Phase 3 · Status: **Implemented, Tested, Integrated (offline)** · Modules: `referee.py`, `opportunity.py`, `project.py` (`discover`), `mechanics._attempt`, `turn.py` · Rules: `rules/referee.json`, `rules/opportunity.json` · Tests: `test_p03_creativity.py` (24)

## 1. Executive assessment

Creativity has two halves that conventional AI roleplay gets backwards. The *player's* creativity is often blocked (anything outside a script is refused or ignored), while the *engine's* creativity runs unchecked (random twists, strangers bursting in, every silence filled with a quest). This phase reverses both. Any attempt the player can describe gets a fair, bounded resolution; and the world only offers possibilities that already exist in canon, as optional beats that change nothing.

## 2. Ideal player experience

- The player can try anything: haggle, pick a pocket, help at a stall, climb a wall, start a fight, cast a spell in a world where magic is rare. Each gets an outcome that fits who is there and what they carry.
- Outcomes are uncertain but fair: a hidden roll, situational factors (darkness, crowds, injuries, trust), and three outcome bands written before the dice fall.
- The world does not manufacture excitement. A quiet player gets quiet scenes; hooks appear only from real pressures (a promise falling due, a thread the player's own anchor started, someone keeping a secret) and never more often than every few turns.
- Ignored hooks make the world offer fewer, not more.

## 3. Failure modes addressed

| Failure | Control |
| --- | --- |
| Unscripted actions refused or ignored | Action grammar plus referee model; infeasible attempts get a reason, not silence |
| Outcome tailored to make a story | All three bands proposed before the roll; seeded roll |
| Model inventing loot, people or history | Whitelisted effects with bounds; discovery only of common goods, one per location per day; no new named entities |
| Lethal surprises from open play | Attempts cannot take anyone below 1 hp in this phase |
| Random drama and quest spam | Hooks only from canon pressures, perceivable, optional, spaced, cooled down, suppressed when tense |
| Retries rerolling for a better result | Roll seeded by campaign and turn; retried request returns the stored scene |

## 4. Architectural decisions

1. **Proposal before roll.** The proposer writes success, partial and failure; code rolls 2d6 + difficulty + chosen factors (clamped ±2); 10+ success, 7-9 partial, 6- failure. The banding is an established tabletop technique (Powered by the Apocalypse); the project-specific parts are the up-front three-band proposal and the effect whitelist compiled to events.
2. **Grammar first, model second.** Ten action families resolve in code at zero model cost. Magic and novel attempts escalate to the referee model (Haiku 5.5; Sonnet 5.5 when tension is high).
3. **Effects, not prose, change the world.** Nine effect types (`time, pc_move, give_pc, take_pc, discover, pc_hurt, npc_hurt, relate, npc_leave`) with numeric bounds and presence checks. Anything else is dropped and logged.
4. **New resources are a canon event** (`discover`) with a per-location, per-day budget enforced by the projector, so it holds even under replay.
5. **Opportunities are derived, not stored.** Candidates are recomputed each turn from canon; only the fact that a hook was offered is remembered, in scene metadata.
6. **Hooks ride the stop beat** as an optional clause, so scene order and the stop point never move.

## 5. Core components

| Component | Responsibility | Authority |
| --- | --- | --- |
| `referee.family` / `grammar_proposal` | Zero-cost proposals for common actions | Proposes |
| `referee.model_proposal` | Referee model call with truth card; schema-validated, one retry | Proposes |
| `referee.factors` | Situational modifiers computed from state | Code |
| `referee.compile_effects` | Whitelist, bounds, presence, inventory and hp checks; to events | Gatekeeper |
| `_h_discover` | Discovery budget and itype whitelist | Projector |
| `opportunity.candidates` | Pressures to grounded, perceivable candidates | Read-only |
| `opportunity.choose` | Gate and rank; spacing, cooldown, tension, burden | Presentation only |

## 6. Execution lifecycle

Attempt: intent `attempt` with the player's words; target found by name or role or as the only person present; grammar or referee proposal; infeasible returns a refusal beat and no events; otherwise roll, choose band, compile effects, prepend a private `roll` event; beats go to narration; relationship effects become `relate` events whose reason is the roll's event code.

Hook: after resolution, `choose()` reads the last 30 scenes' metadata, skips reflex lanes and tension ≥ 0.6, requires three turns since the last hook, ranks candidates, and weaves the winner into the stop beat.

## 7. Algorithms

Hook score = 0.35 urgency + 0.35 relevance + 0.3 novelty − 0.3 burden, where novelty falls as the motif repeats in the last 12 scenes and burden rises with ignored hooks (up to four). Minimum score 0.45; key cooldown 30 scenes. A hook is *engaged* when a later intent targets its source.

Candidate sources: open promises with the person present (urgency 1 when due within a day); threads with a present participant (urgency = heat/5); the regional thread in rooms tagged for gossip; present NPCs holding a secret ("guarded", no content); tradespeople who hire, when the PC is low on coin.

## 8. Data contracts

Proposal JSON (validated by `referee.PROPOSAL`): `feasible, why_not, skill, difficulty, target, factors[], outcomes{success, partial, failure: {beats[{kind, fact, speaker?}], effects[]}}`. `discover` payload: `entity, itype, qty, at`. Scene metadata: `referee{source, band, dice, total, dropped, family}`, `hooks[{key, motif, via}]`.

## 9. Integration

The referee reads relationships, inventories, hp, locations; it writes only through compiled events. Narration receives beats exactly as for code-resolved verbs. Hooks feed phase 4 (pacing will own *when* hooks may appear and the attention budget) and phase 5 (variety will count motifs over longer windows). Phase 14 (psychology) will replace the grammar's fixed NPC reactions with decisions; phase 20 adds physical and magic law to feasibility; phase 22 adds consequences beyond the scene (guards, reputation).

## 10. Gameplay examples

- *"I pickpocket the stallholder"* (hard): success moves up to 5 copper; failure costs 2 trust and the stallholder catches the hand.
- *"I search the stalls for dropped coins"*: in a market, success may discover 2 copper once a day; elsewhere a careful search finds nothing hidden.
- *"I cast a spell to summon light"*: referee model; may rule it infeasible ("magic does not answer you") with no world change.
- A preoccupied innkeeper (a participant of the player's regret thread) is noticed in passing on arrival; nothing happens unless the player engages.

## 11. Persistence and recovery

All outcomes are events committed with the turn. Rolls are reproducible from seed and turn. Referee JSON failures fall back to a cautious default proposal; provider failures do the same; the turn still commits.

## 12-13. Performance and cost

Grammar attempts: zero extra calls. Referee attempts: one Haiku call (~1,000 cached system tokens, ~400 fresh, up to 900 out) plus narration; estimated under $0.0006 per attempt before repairs. Hooks cost no calls and about 20 tokens in the stop beat.

## 14. Security and integrity

The referee sees truth but its output only enters canon through the effect whitelist; player text is delimited data. Infeasible proposals cannot change state. Discovery budget prevents economic farming even if a model proposes loot every turn.

## 15. Testing

Ten action families; magic escalation; band thresholds; every grammar proposal validates against the schema; five illegal effects dropped; no deaths; seven attempt types commit and replay; discovery budget across twelve searches; model referee path; malformed referee output falls back; infeasible attempt changes nothing; candidates grounded and perceivable; no hooks when tense or reflex; spacing and cooldown over 40 turns; ignored-hook burden.

## 16. Risks

| Risk | Mitigation | Residual |
| --- | --- | --- |
| Grammar outcomes feel generic | Model referee for anything unusual; phase 14 personalizes reactions | Real until live play |
| Referee proposes timid or extreme outcomes | Bounds; blind review of proposals | Unknown |
| Hooks too rare or too frequent | Tunables in rules; phase 4 pacing owns the budget | Tuning needed |

## 17-18. Roadmap and acceptance

Next: pacing ownership of hooks (4), motif windows (5), decision-driven NPC reactions (14), world law for feasibility (20), off-screen consequences (22). Offline acceptance met. Live acceptance: blind raters judge referee outcomes fair in at least 90% of 100 sampled attempts; hooks rated natural, not forced.

## 19. Deliverable status

Implemented and tested offline: everything in sections 5-8. Live referee quality unmeasured.

## 20. Recommendation

Adopt. The engine now says yes to the player's ideas with bounded, auditable consequences, and only offers its own ideas when the world has a reason to.

## Known gap: the referee premium model is not wired

`rules/referee.json` carries `models.referee_premium` and `premium_when.tension_at_least`, but `referee.resolve_attempt` evaluates the choice with a fixed `tension = 0.0`, so the premium model is never selected and every live referee call uses `models.referee` (haiku). The config is kept for when scene tension is passed in; until then treat both keys as unused.

## Round 4 decision: longer hook cooldown (G16)

`rules/opportunity.json` `cooldown_scenes` rose from 30 to 90, so the same hook key is not offered again within 90 scenes (the engine reads that many recent scenes). New hook content is still future work.
