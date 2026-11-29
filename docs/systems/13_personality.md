# 13 Personality

Phase 13 · Status: **Implemented, Tested, Integrated (offline)** · Modules: `personality.py`, `seed.py`, `affect.py`, `speech.py`, `referee.py`, `variety.py` · Rules: `rules/personality.json` (hashed into `rules_version`) · Tests: `test_p13_personality.py` (7)

## 1. Executive assessment

Before this phase most NPCs differed only in a sentence-length class and a tic. Personality has to show in how a person feels, talks, decides and resists, consistently for thousands of scenes. This phase gives every NPC a compact eight-trait profile and routes it into the systems that already shape behavior, instead of adding a new engine that prompts the model with adjectives.

## 2. Ideal player experience

The blunt smith says no; the slippery fence slides away from the question. A quick-tempered drover is angrier at the same insult than an even-tempered scribe. A careful gate warden is harder to fool and a kindly midwife easier to persuade. Two innkeepers in different towns do not feel interchangeable, and each person has one small habit the player comes to recognise.

## 3. Failure modes and controls

| Failure | Control |
| --- | --- |
| Interchangeable NPCs | Eight traits per NPC; townsfolk spread to a minimum pairwise distance of 3 |
| Personality only in adjectives | Traits scale appraisal, word caps, sentence length, act choice and referee factors |
| Drifting characters | Traits are canon on the entity (set at seeding); derived deterministically for older campaigns |
| Signature habits flagged as repetition | Signature words exempt from worn-phrase detection |
| Trait determinism making behavior predictable | Traits incline; emotions, relationships, goals (14) and seeded variation still vary outcomes |

## 4. Decisions

1. **Eight traits, not 50.** Warmth, assertiveness, honesty, caution, curiosity, temper, pride, sociability cover the behavior the engine can currently express; the 50-trait catalog remains vocabulary for later promotion.
2. **Priors from role and outlook**, then seeded variation, so a fence leans slippery without every fence being identical.
3. **Effects are multiplicative and small** (about ±20-50% at the extremes), keeping situation more important than temperament.
4. **Hashed into `rules_version`** because personality changes canon emotion values.

## 5-8. Components and data

`derive`, `traits`, `signature`, `describe`, `appraisal_scale`, `sentence_shift`, `distance`, `spread`. Entities gain `traits` and `signature`. Speech voice cards gain "manner" and an occasional signature habit; word caps scale with sociability; strong assertiveness turns deflection into refusal. Referee factors gain `stubborn_target`, `kindly_target`, and caution-based `wary_target`.

## 9. Integration

Feeds affect (6), speech (2), referee (3), variety (5). Psychology (14) adds goals and decisions weighted by traits; social intelligence (17) uses honesty for deception; adaptability (18) may shift traits slowly through events only.

## 10-20. Examples, persistence, performance, cost, security, testing, risks, roadmap, acceptance, status, recommendation

Examples in section 2. Traits replay exactly. Constant-time lookups. Adds about 8-15 tokens to a voice card. Tests: stored, in range and stable; distinct townsfolk; temper scales anger; voice and caps follow sociability; blunt refusal; referee factors; signature exemption. Risk: authored trait effects are not validated psychology; blind distinctiveness evaluation is required (can raters tell five NPCs apart from transcripts alone). Live acceptance: at least 80% correct speaker identification from unlabeled lines among five NPCs. Implemented and tested offline. Adopt.

## Round 4 design decisions (G8)

The seeded voice tic "ends sentences with questions" contradicts the no-closing-question rule. Seeding is unchanged (it would change the golden records); the tic is listed in `rules/speech.json` `retired_tics` and `speech.voice_card` leaves it out of the voice card, so no NPC is told to use it. Other tics are unaffected.
