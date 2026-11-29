# 25 Speed

Phase 25 · Status: **Implemented, Tested, Integrated (offline); live latency unmeasured** · Modules: `project.py` (structural sharing), `index.py` (identity-based atom diff), `store.py` (indexed utterance lookups), `turn.py` (timings, early echo, `/stats`), `play.py` (echo) · Rules: `rules/speed.json` · Tests: `test_p25_speed.py` (5)

## 1. Executive assessment

A turn's wall time is engine time plus model time. Model time depends on the lane: reflex makes no call, express makes one small-model call, and deliberate makes a referee call plus narration. Model time can only be measured live. Engine time was measurable offline, and it had a defect that would have sunk long campaigns. `project.apply` deep-copied the whole state for every event, and the state grows with history (atoms and event summaries are about 95% of it), so turn time grew linearly: 19 ms at turn 0 and 30 ms at turn 400, heading to seconds at 10,000 events. Utterance lookups also scanned every event. Both are fixed. Every turn now records where its time went, and the player's own action can be shown before the scene is written.

## 2. Ideal player experience

The player's action appears the instant it is accepted. Reflex actions (look, wait, move nearby) complete in well under a third of a second. Narrated scenes begin within about two seconds. Turn 5,000 feels the same as turn 5.

## 3. Failure modes and controls

| Failure | Control |
| --- | --- |
| Engine slows as the campaign grows | `_copy` deep-copies only the small mutable part; history lists are shared and append-only; a closed atom is replaced, never mutated |
| Shared history corrupted by mutation | `_replace_atom` is the only atom write; `test_closing_an_atom_never_mutates_the_previous_state` and replay equality guard it |
| Index update rescans history | `index.update` diffs atoms by identity (new or replaced only), falling back to a full compare when given unrelated copies |
| Conversation lookups scan all events | One indexed query per direction instead of an OR the planner could not index |
| Player waits on a blank screen | `play(on_echo=...)` shows the runner-rendered action before narration; the CLI uses it |
| Slowness unnoticed | `meta.timings` {resolve, stage, narrate, model, total, engine} per scene; `/stats` reports p50 and p95 against `rules/speed.json` budgets |

## 4. Decisions

1. **Structural sharing, not a different store.** The state stays plain JSON (replay, hashing and fixtures are unchanged); only copying changed.
2. **Budgets as rules.** The budgets are: engine p95 150 ms; reflex total p95 300 ms; express first text p95 2.5 s; deliberate total p95 7 s. Live telemetry checks them.
3. **Echo before narration, not streaming yet.** Streaming model text would show prose before validation, and the agency and knowledge screens (phases 1, 12, 21) can rewrite or replace it. The echo gives instant feedback with no risk. Validated segment streaming (release a segment once its own checks pass, and repair later spans in place) is designed, but needs live measurement before adoption. This is an owner decision that requires spend.

## 5-8. Components, data

`project._copy`, `SHARED`, `_open_atom_index`, `_atom_index`, `_replace_atom`; `index.update` identity diff; `Store.utterances`; `Game.play(on_echo)`, `Game.stats()`; scene `meta.timings`.

## 9. Integration

Phase 26 (efficiency) reads `model` and token usage. Phase 27 (scalability) builds on flat apply cost: checkpoints and archive frames bound replay and open time. Phase 28 (reliability) alerts on budget breaches.

## 10-14. Measurements, cost, security

Offline, scripted narrator, same mixed script, this container:

| Campaign point | Before p50 / p95 | After p50 / p95 |
| --- | --- | --- |
| Turns 0-99 | 19.3 / 36.1 ms | 10.1 / 16.1 ms |
| Turns 300-399 | 30.0 / 66.5 ms | 15.1 / 29.1 ms |
| Turns 1,800-2,400 (2,940 events, 1.9 MB state) | not run | 21.9 / 43.1 ms (before the utterance index fix) |

The full test suite went from about 120 s to about 63 s. No model or cost change.

## 15. Testing

History lists are shared, not copied; closing an atom leaves the previous state intact and replay matches; apply cost stays flat while history quadruples; timings, echo and `/stats`; a failing echo callback never breaks a turn.

## 16. Risks

Remaining growth comes from recall packets, the relationship daily cap (it scans the relate log) and per-event index work over beliefs. These are bounded by phase 27 windows. `_open_atom_index` is a reverse scan: it is cheap now, but a per-subject index would be needed beyond about 50,000 atoms.

## 17-20. Roadmap, acceptance, status, recommendation

Live acceptance: over 500 live turns, engine p95 under 150 ms, reflex total p95 under 300 ms, express first text p95 under 2.5 s, deliberate total p95 under 7 s. Implemented and tested offline. Adopt.
