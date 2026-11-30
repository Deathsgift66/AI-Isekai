# 07 Memory

Phase 7 · Status: **Implemented, Tested, Integrated (offline)** · Modules: `memory.py`, `perception.py`, `index.py` (observations), `store.py`, `project.py`, `chain.py`, `checkpoint.py` · Rules: `rules/memory.json` · Tests: `test_p07_memory.py` (6), plus M2 and phase 1 store tests

## 1. Executive assessment

Memory has two meanings that AI roleplay usually conflates: what the *world* remembers and what a *character* remembers. The world must forget nothing, never rewrite silently, and answer questions about any moment without loading the campaign. Characters must remember only what they perceived, more strongly what mattered to them, and fade on the rest. Before this phase the M2 index existed but the game never used it; now it is maintained live from every commit, and it records who perceived each event, which is the basis of character memory.

## 2. Ideal player experience

The smith remembers the day you paid her debt a season later because it mattered to her; the fiddler who happened to be in the room forgot within days. A merchant you robbed unnoticed has no memory of you at all. The world itself can still say exactly who held the seal on any day and who was in the room when it changed hands, thousands of turns later.

## 3. Planes and where each lives

| Plane | Authoritative home | Derived views |
| --- | --- | --- |
| Events | `store.event` (canonical JSON, per-turn hash chain) | `index.event`, `event_entity` |
| World facts | Entity attributes written only by `changes` | Bitemporal atoms, `index.atom`, `true_at` |
| Observations | Derived from events by the perception rule | `index.observation (entity, seq, t, mode, salience)` |
| Testimony | `utterance` events (verbatim) | `talk` log, store utterance index |
| Beliefs | `belief` rows from `learn`/`tell` | `index.belief`, `knows()` |
| Character memory | Not stored: computed from observations, salience, age and traces | `MemoryService.memories` |
| Emotional traces | `traces` projection (phase 6) | memory floor |
| Relationships | `relate` events | `relationship`, `edge` |
| Obligations | `promise`, `complication`, `schedule` events | `open_item`, `schedule` |
| Causal links | `causes` and `reason_code` fields | phase 11 |
| Scenes | `store.scene` (text, segments, metadata) | fingerprints, pacing rhythm |
| Corrections | `correction` events superseding atoms | `true_at` skips corrected rows |

## 4. Decisions

1. **The index is a live projection in its own file** (`campaign.db.index`), caught up on open (tail replay, or full rebuild if empty, ahead or stale) and updated per committed event. Any failure marks it stale and it is rebuilt from canon; play never blocks on derived data.
2. **Perception is one shared rule** (`perception.py`), hashed into `rules_version` because emotions in canon depend on it.
3. **Character memory is computed, not stored**: `strength = role_weight × exp(−age / τ(salience))`, floored at 0.7 when the event left an emotional trace; recall threshold 0.25. τ ranges from 2 days (salience 0) to effectively forever (salience 5). This separates memory availability from recall ability, as the standard requires.
4. **Damage now names its actor**, so emotion and memory attribute violence correctly (a defect found while building this phase).

## 5-8. Components, lifecycle, data

`MemoryService(store)`: `catch_up`, `after_commit(triples)`, `history(entity)`, `fact_at(subject, attr, t)`, `memories(npc, now, about, k, traces)`, `witnessed(entity, seq)`. The turn engine records `(before, after, event)` triples while staging and recording speech, and hands them to `after_commit` once the turn commits. `observation` rows: `(entity_id, seq, t, mode ∈ actor|target|witness|present, salience)`.

## 9. Integration

Recall (phase 8) builds evidence packets from `history`, `memories` and atoms; continuity (9) checks prose claims against `fact_at`; knowledge separation (12) combines observations with beliefs; relationships (15) read shared history from observations; scalability (27) adds checkpoints and archive frames to the catch-up path.

## 10-11. Examples, persistence and recovery

Gift to the stallholder: target-mode observation, strength stays above 0.9 for weeks at salience 1 because target weight is 1.0 and τ is 7 days; a bystander at salience 1 drops below the threshold within about five days. Index catch-up and stale rebuild are tested; the store remains the only authority.

## 12-14. Performance, cost, security

Per committed event: a handful of indexed inserts. Memory queries read at most 400 observation rows per NPC. No model calls. The index file is derived and can be deleted safely; isolation and encryption are phase 30.

## 15. Testing

Live index equals a rebuild after mixed turns (including speech, violence and searches); covert theft leaves no observation; absent NPCs observe nothing; strength curves and trace floor; old gift reachable after 300 more turns and point-in-time fact lookup; reopen catch-up and stale rebuild; damage events carry an actor.

## 16. Risks

Open-time catch-up replays the whole log until phase 27 adds checkpoint-based catch-up. Strength parameters are authored. Observation rows grow with NPC density (bounded by people present per event).

## 17-20. Roadmap, acceptance, status, recommendation

Next: recall packets (8), checkpoint catch-up (27). Live acceptance: in a 10,000-turn soak, every event remains retrievable by entity and time with p95 under 20 ms. Implemented and tested offline. Adopt.
