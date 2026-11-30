# 04 Pacing

Phase 4 · Status: **Implemented, Tested, Integrated (offline)** · Module: `pacing.py` (plus `turn.py`, `opportunity.choose`, `mechanics._wait`) · Rules: `rules/pacing.json` · Tests: `test_p04_pacing.py` (10)

## 1. Executive assessment

Pacing failures in AI roleplay are mostly failures of restraint: every quiet moment gets a twist, every scene is the same length, long waits are narrated minute by minute, and big moments get the same two sentences as buying bread. Pacing here is a presentation authority with no power to create events. It decides how much attention a turn deserves, when time folds into a line, when a moment lingers, whether a hook may surface, and where waiting must stop because something the player is bound to has arrived.

## 2. Ideal player experience

- "I wait until morning" is one or two sentences, unless a promise falls due in the night, in which case the night stops there.
- Arriving somewhere new, a revelation or a fight gets room; ordinary errands stay short; terse players get terse scenes.
- After a fight or a shock the world gives two turns of breathing room before offering anything new.
- A player who chose a quiet pace can spend twenty turns in a tavern conversation without interruption; an eventful pace surfaces more of what already exists, never more danger.
- If the player is already juggling open promises and ignored hooks, nothing new is offered until that load drops.

## 3. Failure modes addressed

| Failure | Control |
| --- | --- |
| Manufactured drama in quiet scenes | Pacing cannot create events; hooks need pacing permission and canon sources (phase 3) |
| Uniform scene length | Word target from lane, novelty, mirror, tension, preference, mode and long-scene streak |
| Narrating dead time | Compress mode for long low-tension stretches (35 words max) |
| Playing through obligations | Waits stop at the first due promise involving the PC |
| Overload | Attention debt (ignored hooks + promises due within a day) blocks new hooks |
| No release after peaks | Breathing room after a peak-tension scene |

## 4. Architectural decisions

1. **Pacing owns the hook gate** (moved from phase 3) and the word target (moved from phase 1), so one module decides attention.
2. **Derived state only.** Rhythm (decayed tension, turns since peak, type runs, long-scene streak, attention debt, turns since hook) is recomputed from scene metadata each turn.
3. **Three player preferences** (quiet, balanced, eventful) set hook spacing, attention capacity and a small length scale. Stored as a player setting (`meta.pace`), not canon, changed by `/pace` at no cost.
4. **Interruptions are canon-driven.** Only open items with due times interrupt in this phase; phases 16 and 19 add scheduled world events through the same `due_interrupt` shape.

Rejected: a fixed tension curve or alternating action and rest scenes, because it forces events to fit a shape instead of letting the world drive.

## 5-7. Components, lifecycle, algorithms

`plan()` runs after staging and before hook selection: scene type from verb or action family; mode is compress when the turn spans at least 120 minutes at low tension and is not a first visit, linger when tension is at least 0.6, a new fact arrived or it is a first visit, else normal. Word target = phase 1 formula (lane base, novelty, mirror, tension where tension is the larger of this turn's and half the carried tension) × preference scale, capped at 35 for compress, × 1.35 for linger, × 0.85 after three over-long scenes, clamped to the lane's ceiling. Hooks are allowed when not reflex, below peak tension, not breathing (fewer than two turns since a peak), enough turns since the last hook for the preference, and attention debt below the preference's cap. The narrator receives the mode note ("summarize the stretch in one or two sentences" or "this moment matters").

`due_interrupt(state, pc, t0, t1)` returns the earliest open item involving the PC due inside the window; `_wait` cuts there and adds a beat naming the promise.

## 8. Data contracts

`PacePlan`: `scene_type, mode, word_target, hook_allowed, breathing, attention_debt, preference`, stored in scene metadata with `scene_type` and `tension`. `rules/pacing.json` holds every threshold.

## 9. Integration

Reads outcome (lane, verb, family, minutes, novelty, tension), scene metadata, open items. Writes nothing to canon. Narration consumes `word_target` and the mode note; opportunity consumes `hook_allowed`. Variety (phase 5) will use scene-type runs to vary emphasis; autonomy and world simulation (16, 19) will add interrupts.

## 10. Examples

Long wait at night: compress, about 30 words. Fight: linger, then two breathing turns. Quiet preference: hooks at most every eight turns. Promise due at noon while waiting until evening: the wait ends at noon.

## 11-14. Persistence, performance, cost, security

No persistence beyond scene metadata and one meta key; deterministic and replay-independent. Pure computation over at most 30 metadata rows per turn. Saves output tokens on compressed turns. No new trust surface.

## 15. Testing

Mode selection; compress and linger lengths; mirror; long-streak shrink; hook budget per preference; no hooks when tense, breathing or indebted; scene types and rhythm; wait interrupted by a due promise; `/pace` free and persistent; pacing in scene metadata. Creativity tests updated to the pacing gate.

## 16. Risks

Rule thresholds are untested against live players; a peak tension estimate comes from coarse outcome tension until phase 6 adds emotional intensity. Residual: tuning.

## 17-18. Roadmap and acceptance

Next: scheduled-event interrupts (16, 19), emotional intensity into tension (6). Live acceptance: blind raters prefer paced scenes over fixed-length scenes at equal cost; players on quiet pace report no unwanted interruptions.

## 19. Deliverable status

All sections implemented and tested offline.

## 20. Recommendation

Adopt. One module now decides attention, and it can only spend attention on things that are already true.
