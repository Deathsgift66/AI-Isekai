# 18 Adaptability

Phase 18 · Status: **Implemented, Tested, Integrated (offline)** · Modules: `adaptation.py`, `project.py` (`adapt` kind, experience hook), `turn.adapt`, `referee.py`, `psychology.py`, `autonomy.py`, `opportunity.py`, `speech.py` · Rules: `rules/adaptation.json` (hashed into `rules_version`) · Tests: `test_p18_adaptation.py` (6)

## 1. Executive assessment

Characters that never change feel like furniture; characters that change at random feel unanchored. Adaptation here is slow, caused and bounded. Experience is a projection of events (how often someone was robbed, hurt by the player, given gifts, had promises kept or broken, received help). When a pattern is met, an `adapt` event sets a habit or nudges a trait by one step, citing the event that tipped it. Habits act through the systems that already make decisions, and they fade if nothing reinforces them.

## 2. Ideal player experience

Rob a merchant once and he keeps his purse close; the next attempt is much harder. Hit someone twice and they leave when you walk in. Break a promise and they want coin up front; keep two and they take you at your word. Help a stallholder three times and she starts looking your way hoping you will again. After weeks of kindness a cold man warms one step. Months later, untouched habits fade.

## 3. Failure modes and controls

| Failure | Control |
| --- | --- |
| No lasting change | Habits adopted from experience counters; shown in speech ("lately: ...") |
| Arbitrary change | Only listed habits and traits, each with a trigger pattern and a cited cause |
| Personality whiplash | Trait shifts are one step, at most once per 30 days per trait, and require new experience since the last shift |
| Permanent grudges from one bad day | Habits fade after their `fade_days` without reinforcement |
| Hidden learning | `adapt` events are canon, replayed and explained by the cause graph |

## 4. Decisions

1. **Counters are a projection** inside the projector (like affect), so they replay and cost nothing to query.
2. **Adoption is an explicit event** proposed at turn end, so the moment a person changed is a point in history.
3. **Effects reuse existing levers**: referee factors (`guarded_purse` −2), psychology terms (`burned`, `their_word`), autonomy (avoidance moves), opportunity (`asks_help` hooks), speech voice.

## 5-8. Components and data

State `experience[npc][counter] = {n, last_seq, last_t}`; entity `habits.<name> = {since, cause_seq}`, `traits`, `trait_shifts`, `trait_basis`. `update`, `has`, `proposals`, `exp_total`. Projector validates habit and trait names and one-step trait changes.

## 9. Integration

Personality (13) traits, psychology (14), relationships (15) for help detection through bonds, autonomy (16), creativity (3), speech (2), causality (11). Consequences (22) may add reputation-driven habits.

## 10-20. Examples, persistence, performance, cost, security, testing, risks, roadmap, acceptance, status, recommendation

Examples in section 2. Replayed exactly; golden hash refreshed for the experience projection. Per turn, one pass over NPCs with experience. No model calls. Tests: avoidance with a cause; habits changing referee and decision scores; fading; one-step cooled-down trait shifts; projector rejects unknown habits and two-step jumps; replay. Risk: five habits and two trait rules are a starting vocabulary; promotion of more needs playtest evidence. Live acceptance: players notice at least one learned behavior per 100 turns and judge it fair. Implemented and tested offline. Adopt.

## Round 4 design decisions (G1)

Traits relax: the first shift of a trait records its seeded value as `trait_base`; when `trait_revert_days` (180, `rules/adaptation.json`) pass since the last shift and the last qualifying experience, `proposals` emits an `adapt` event (`on: false`) moving the trait one step back toward the baseline (it never overshoots, and the same experience cannot re-earn the shift). Traits shifted before this change have no recorded baseline and stay. The once-per-day gift limit for the warmth counter is NOT implemented: the counter is bumped in the projector-called `adaptation.update`, whose replay semantics are unchanged; the daily cap on gift affection (phase 15) still applies.
