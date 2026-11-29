# 06 Emotional Depth

Phase 6 · Status: **Implemented, Tested, Integrated (offline)** · Modules: `affect.py`, `project.py` (`claim` kind, affect hook), `speech.py`, `turn.py` · Rules: `rules/affect.json` (hashed into `rules_version`) · Tests: `test_p06_emotion.py` (9)

## 1. Executive assessment

Most AI characters either feel nothing between scenes or feel whatever the last prompt implied. Score-based systems swing the other way: anger 85 means shouting, gratitude means obedience. This design keeps emotion causal and separate from behavior. An NPC feels something only about an event it perceived; feelings fade at rates that suit the emotion; several feelings can coexist; what shows depends on the person and the setting; and emotions only *incline* speech and decisions, never dictate them.

## 2. Ideal player experience

- Pay the baker and she is warmer next time, for days, not forever.
- Punch the stallholder and he is afraid and angry; the people who watched are uneasy around you. Pick his pocket unnoticed and he feels nothing, because he never knew.
- Threaten a frightened man and he backs away or tries to calm you, but hands over nothing.
- Someone who keeps their feelings private is composed in the market and blunt at home; when a feeling is overwhelming it shows anyway.
- A death leaves grief that fades over weeks and returns at the place it happened.
- Thousands of scenes later the strongest moments are still remembered as traces.

## 3. Failure modes and controls

| Failure | Control |
| --- | --- |
| Feelings about things the NPC never perceived | Appraisal only for perceivers: named actor, target or witness, or anyone at the location for public and local events; covert acts are private |
| Emotion as a meter that dictates behavior | Tendencies are text nudges into speech plans; act overrides are narrow and never force compliance |
| One mood blotting out the rest | Up to eight episodes per NPC, per emotion and target; conflicted flag when positive and negative are both strong |
| Emotions that never fade, or all fade alike | Per-emotion families and half-lives: fade, persist, wave |
| Narration announcing feelings | Narrator gets only what shows ("visibly: a fear they are trying to hide") and is told to show through behavior |
| Ticking costs | Intensity computed from `i0, t0` at read time; no per-hour processing |

## 4. Architectural decisions

1. **Affect is a projection inside the projector** (`affect.update` after each event), hashed into `rules_version`, so replay reproduces every feeling exactly.
2. **Claims became canon** (`claim` events from seeding) so appraisal can tell whose secret was exposed. The store's world copy of claims is no longer read by the turn engine.
3. **Twelve executable emotions** chosen for events the engine can already produce: gratitude, warmth, relief, pride, anger, resentment, fear, unease, grief, shame, suspicion, contempt. This is the default for the owner decision "first 10-20 states"; the 300-state catalog remains vocabulary for later promotion.
4. **Saturating accumulation**: a new appraisal raises intensity by `(100 − current) × amount / 100`; softening (apology) multiplies down. Avoids the order-dependent max-plus-quarter rule of the v3.8 kernel.
5. **Relationship firewall**: emotions never write relationship axes. Relate events change relationships; emotions colour how they are expressed.

## 5-7. Components and algorithms

`perceivers`, `appraise` (rules per event kind: transfers, damage and witnesses, relate deltas, threats, apologies, thanks, own reveals, exposed secrets, kept and broken promises, deaths, grief reminders), `update` (saturating merge, traces at 60+, prune below 5, cap 8), `intensity` (half-life decay), `felt`, `envelope` (felt top three, shown per display rule and leak threshold 75, tendency of the top emotion at 45+, conflicted flag, sentence-length scale), `tension` (worst negative emotion toward the PC among present NPCs, weighted 0.8).

Speech nudges: anger, resentment or contempt toward the PC turn greetings curt and refuse requests; fear under threat leads to leaving or placating by temperament; gratitude or warmth overrides suspicion for introductions; shame deflects personal topics; grief shortens small talk.

## 8. Data contracts

State: `affect[npc] = [{emotion, target, i0, t0, cause, last_cause, where?}]`, `traces[npc] = [{emotion, target, cause, t, peak}]` (top 20), `claims[id] = {statement, truth, sensitivity, about, kind, reveal, seq}`. Speech plan gains `mood {shown, tendency, conflicted}`; the reference sheet gains `visibly: ...`.

## 9. Integration

Reads events and relationships; writes only its projection. Feeds speech (acts, voice targets), narration (manner), pacing (tension). Phase 13-14 add personality-dependent appraisal weights and regulation; phase 15 relationships read traces as shared history; phase 18 adapts from strong traces.

## 10-14. Examples, persistence, performance, cost, security

Examples in section 2. Fully replayed; golden fixture hash updated for the new projection. Appraisal is a constant-time rule match per perceiver; envelope reads at most eight episodes. No model calls; about 10-30 tokens per present NPC in the scene card. No new input surface.

## 15. Testing

Decay families; gift gratitude; unperceived covert transfer ignored; violence fear, anger and witness unease; mixed feelings flagged and apology softening; display rules (masked in public, leaks when overwhelming); traces and grief waves with reminders; speech nudges without compliance; determinism and episode bounds over a 20-turn mixed run.

## 16. Risks

Appraisal weights are authored, not validated psychology; living with them needs blind character evaluations. Twelve emotions miss nuance (admiration, jealousy, love); promotion from the catalog needs owner selection and tests.

## 17-20. Roadmap, acceptance, status, recommendation

Next: personality-weighted appraisal and regulation (13-14), relationships from traces (15). Live acceptance: blind raters judge NPC reactions plausible and proportionate in at least 85% of sampled emotional moments. Implemented and tested offline. Adopt.
