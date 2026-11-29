# 16 Autonomy

Phase 16 · Status: **Implemented, Tested, Integrated (offline)** · Modules: `autonomy.py`, `project.py` (`schedule_fire`), `turn.world_events` · Rules: `rules/autonomy.json` · Tests: `test_p16_autonomy.py` (7)

## 1. Executive assessment

A world that only moves when the player looks at it feels like a stage set. This phase lets the world go on between the player's actions without breaking the fixed decision that time advances only on player input: when a turn advances the clock, the engine settles what happened in that interval. People follow daily routines, scheduled events fire, and friends and rivals meet and change how they feel about each other. All of it is canon, perceived, remembered and replayed.

## 2. Ideal player experience

Wait in the inn until evening and the smith comes in after work; wait until morning and she has gone back to the forge. Faction plans advance on their own clock whether or not the player is watching. Two old friends who share an evening grow closer; two rivals who keep running into each other grow colder, and the player can later hear about it or see it. Other towns are as the player left them until they arrive, then catch up at once.

## 3. Failure modes and controls

| Failure | Control |
| --- | --- |
| Frozen NPCs | Routine positions by time of day, moved by events |
| Cost of simulating everyone | Level of detail: only the player's settlement is settled each turn; others settle on arrival; at most 40 events per settle |
| Scheduled events firing twice or early | Projector marks rows fired and rejects early or repeat fires |
| Unexplained changes in the scene | Arrivals and departures at the player's location become beats and the scene stops on the newest |
| NPC relationships drifting without cause | Meetings are canon `time_pass` events; relate events cite them; caps per axis |
| Determinism | All choices seeded by campaign, pair and day |

## 4. Decisions

1. **Settle on time advance** rather than ticking a clock: zero cost while the player reads, bounded cost per turn.
2. **Routines are canon data on NPCs** (day and night locations from seeding); phase 19 adds work and income; phase 18 lets habits change them.
3. **Fixed a cross-module defect**: pairs were filtered with a substring test on "PC-", which also matches "NPC-"; now compared by id. The same defect silently skipped a loyalty assertion in phase 15's tests, now corrected.

## 5-8. Components and data

`routine_loc(npc, t)`, `settle(state, region, pc, t0, t1, seed)` returning time-ordered proposals; `Game.world_events` staging them with arrival and departure beats; `schedule_fire` event kind with `changes` carrying effects (faction `clock.filled`). Rules: night parts, meeting chance and axis caps, settle cap.

## 9. Integration

Uses relationships (15), schedules seeded in M1, faction clocks, perception (7): arrivals are observed by the PC. World simulation (19) adds economy and rumor spread to the same settle pass; consequences (22) acts on faction clocks that fill; pacing (4) already stops waits at due promises.

## 10-20. Examples, persistence, performance, cost, security, testing, risks, roadmap, acceptance, status, recommendation

Examples in section 2. Fully replayed. A settle pass scans entities and relationships once (about 1 ms at seed scale). No model calls. Tests: routine positions; routines followed in the PC's settlement; other towns untouched; schedules fire once and advance faction clocks; meetings strengthen friendships; arrivals become beats and stop the scene; replay. Risk: routines are coarse (two positions); NPC goal pursuit off-screen (traveling, working on plans) waits for phases 18-19. Live acceptance: in a 200-turn playtest, players notice NPCs keeping plausible schedules and at least one off-screen change per session that they can trace to a cause. Implemented and tested offline. Adopt.
