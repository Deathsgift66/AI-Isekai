# 11 Causality

Phase 11 · Status: **Implemented, Tested, Integrated (offline)** · Modules: `causality.py`, `index.py` (`cause` table), `turn.py` (causes on events, `process_jobs`), `speech.py` · Tests: `test_p11_causality.py` (5)

## 1. Executive assessment

Consequences already persist, because every change is an event. What was missing is *why*: the engine could not say which action led to a relationship turning, so NPCs could hold a grudge but not name its reason, and a corrected fact could not tell what had followed from it. This phase records causes on events, keeps a cause graph in the index, and uses it for believable reasons in speech and for correction impact.

## 2. Ideal player experience

The stallholder you hit three times will not help you, and if it comes up he says why, naming what you actually did rather than a generic grudge. Your words and their replies are linked, so later recall can bring back the exchange, not just a line. When a fact is corrected, the engine knows which later events rested on it.

## 3. Failure modes and controls

| Failure | Control |
| --- | --- |
| Unexplained hostility or warmth | Relationship reason codes traced through the graph to the originating event |
| Consequences detached from actions | Later events of an action cite the first; NPC replies cite the player's line |
| Corrections silently orphaning history | `dependency_scan` jobs now produce `correction_impacts` listing dependent events |
| Cause graph drift | Graph is derived and checksummed with the rest of the index |

## 4. Decisions

1. **Causes are recorded at staging time**, using codes allocated by the projector, so they are canon and replay.
2. **The graph is derived** from `causes`, `reason_code`, `source_event`, `source_roll_code` and `target_code`; no separate store.
3. **Reasons render from the NPC's own relationship ledger** (top contributing events per axis), so an NPC never cites something that did not change its feelings.

## 5-8. Components and data

`cause(effect, cause, via)` with reverse index; `why(db, seq, depth)`, `effects(db, seq, depth)`, `reasons(state, db, npc, pc)`, `impact_of_correction(db, seq)`. `World.reasons`; speech plans for negative moods add "their reason is real: ..." to `say`. Meta `correction_impacts`.

## 9. Integration

Feeds speech (2) and recall (8); consequences (22) will propagate effects through the same graph; adaptability (18) learns from causes; autonomy (16) records world-caused events with their schedule as cause.

## 10-14. Examples, persistence, performance, cost, security

Punch: roll → damage → relate, all citing the roll. Greeting: the NPC's reply cites the player's line. Graph walks are breadth-first with depth 6 over indexed edges. No model calls; a reason adds about 15 tokens to a speech plan when relevant.

## 15. Testing

Effects cite the first event; reply caused by the player's line (both directions); NPC names a real reason under resentment; correction impact recorded; cause graph equals rebuild.

## 16-20. Risks, roadmap, acceptance, status, recommendation

Off-screen causes (schedules, faction moves) arrive with phases 16 and 19. Live acceptance: blind raters judge NPC stated reasons accurate in at least 95% of sampled grudges. Implemented and tested offline. Adopt.
