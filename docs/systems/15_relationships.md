# 15 Relationships

Phase 15 · Status: **Implemented, Tested, Integrated (offline)** · Modules: `relationships.py`, `turn.bond`, `seed.py` (ties), `speech.py`, `narration.py` · Rules: `rules/relationships.json` · Tests: `test_p15_relationships.py` (7), plus projector tests for clamp and recovery cap

## 1. Executive assessment

The projector already held five directed axes per pair (affection, trust, respect, fear, resentment), clamped to ±3, with a recovery cap so one apology cannot erase a betrayal, and the top reasons per axis. But only referee outcomes moved them, so ordinary life (gifts, kept promises, threats, apologies) left relationships untouched, and NPCs had no ties to each other. This phase makes ordinary events build and damage relationships under rules with daily caps, derives stages and loyalty, summarises shared history, and seeds a social web among townsfolk.

## 2. Ideal player experience

Small kindnesses add up, one day at a time; spamming coins does not buy a friend. Repaying a loan earns trust; breaking a promise costs more than keeping one earns. A threat leaves fear and lost respect that an apology only partly repairs. Friends greet you warmly and by name if they know it; a woman will not betray her brother's secret however much she likes you. The narrator knows who considers you a friend and who is wary.

## 3. Failure modes and controls

| Failure | Control |
| --- | --- |
| Static relationships | Bond rules on gifts, promises kept and broken, threats, apologies, thanks |
| Farming goodwill | One positive change per axis per pair per game day |
| Emotion silently rewriting relationships | Only events write axes; emotions remain separate (phase 6) |
| Trades mistaken for gifts | A transfer is a gift only when nothing came back to the PC that turn |
| Isolated NPCs | Seeded kin, friend and rival ties, mutual, with reasons |
| Secrets betrayed between friends | Loyalty (mean of affection and trust) at 2 protects the subject's secrets |

## 4. Decisions

1. **Bonds are events with causes** (`relate` citing the triggering event), so every change is explainable (phase 11) and replays.
2. **Stages are derived** from axes and interaction count by ordered rules: enemy, rival, close friend, friend, wary, acquaintance, stranger.
3. **Shared history is a query, not a record**: co-occurrence of two entities in indexed events.

## 5-8. Components and data

`bond_triggers`, `capped`, `axes`, `stage`, `loyalty`, `shared_history`, `history_line`. Reference sheet shows "to the PC: friend". Speech plans carry `stance`; friendly greetings; loyalty refusal. Seed emits mutual tie `relate` events.

## 9. Integration

Feeds psychology decisions (14), speech (2), narration (1), causality (11), affect grief (6 needs affection between NPCs, now seeded). Autonomy (16) and social intelligence (17) use NPC-NPC ties; consequences (22) adds reputation as a group-level relationship.

## 10-20. Examples, persistence, performance, cost, security, testing, risks, roadmap, acceptance, status, recommendation

Examples in section 2. Bonds replay exactly. Cap check scans the relate log (bounded by phase 27's windowing later). No model calls; stance adds a few tokens. Tests: daily-capped gifts, trades not gifts, threats and apologies, loan repayment trust, stages and history, seeded ties and loyalty, replay. Risk: rule set covers a handful of event types; social events from phase 17 extend it. Live acceptance: relationship arcs over a 500-turn playtest judged believable by blind raters. Implemented and tested offline. Adopt.

## Round 4 design decisions (G2, G3)

`relationships.time_bonds` proposes slow changes from time alone, through the same capped `relate` path as other bonds and reading only the recent `relate_log` window. G2: affection at 3 held for `affection_trust.hold_days` (30) with no trust gain in that period gives trust +1, up to `trust_up_to` (2), so steady kindness makes a trusted friend without a borrow/repay loop. G3: resentment or fear untouched (no rise and no earlier easing) for `quiet_ease_days` (60) eases one step toward 0, never below; the reasons and memories of the offence stay. Tunables in `rules/relationships.json`.
