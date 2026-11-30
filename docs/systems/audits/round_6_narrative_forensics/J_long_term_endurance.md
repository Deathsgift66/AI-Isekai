# J. Long-term narrative endurance

What can be shown about repetition, voice stability, memory relevance and narrative exhaustion over long play, using only the engine. Evidence layer A: offline runs with the scripted narrator, which echoes the engine's plain sentences. **No statement here is about model prose over time (layer B) or about a player's patience (layer C).**

Sources: LIT Audit 32-35 (runs at `12960bb`), HUM Audit 11 long run, R6D word-target run, R6E hook run, REVIEW6.

## 1. What was run

| Run | Size | Build |
| --- | --- | --- |
| Social play at a hub inn (78% talk, 27 natural questions), seed lit32 | 25 / 100 / 500 / 1,000 / 5,000 / 10,000 turns | `12960bb` |
| Wander play across the region | 25 to 5,000 turns (10,000 not run) | `12960bb` |
| One innkeeper, daily rotation, rest days | 10 to about 7,000 turns (10,000 not reached; stopped to free the machine) | `12960bb` |
| 30 simulated years (3 × 10-year jumps plus play), 11 NPCs | — | `12960bb` |
| 202 NPCs over 20 seeds, voice diversity | — | `12960bb` |
| Word targets, 1,000-turn social window | 767 talk turns | before and after R6D |
| Hooks, 300 turns at one place | — | before and after R6E |

The 10,000-turn social window ran in about 55 minutes under low priority; engine speed is not the limit. **No checkpoint of a long campaign exists on the current build.** The pinned 120,000 and 190,000-turn runs are on a pre-Round-4 build and were not touched. Scenario TG (long-history narration) is BLOCKED for that reason.

## 2. Formula collapse in the engine's own material (social windows, `12960bb`)

| Window | model-lane turns | talk plan lines | exact repeats | cumulative distinct (act, say) | content-free acts | turns carrying a hook | talk turns at target 29 |
|---|---|---|---|---|---|---|---|
| 25 | 84% | 19 | 21% | 9 | 63% | 64% | 93% |
| 100 | 84% | 82 | 50% | 26 | 68% | 75% | 96% |
| 500 | 89% | 412 | 72% | 51 | 72% | 69% | 99% |
| 1,000 | 91% | 842 | 81% | 64 | 69% | 68% | 99% |
| 5,000 | 90% | 4,093 | 94% | 109 | 71% | 64% | 100% |
| 10,000 | 91% | 8,229 | 96% | 160 | 70% | 62% | 100% |

Wander windows (25 to 5,000): cumulative distinct (act, say) 5 / 8 / 27 / 41 / 73.

Changed by Round 6 (not re-run at full length at the final build):
- **Hooks** (LIT-01): the same hook rode 297 of 300 turns; after R6E 16 of 300, no key twice within 90 scenes. At one place only about 4 distinct hooks exist in 300 turns, so a long stay in one place is short of hooks.
- **Word targets** (LIT-02): one target (29) on 99.2% of talk turns; after R6D 7 targets, the modal one on 31.7%.
- **dont_know** and patience change the act mix (F §4), which will add (act, say) variety, unmeasured at 10,000 turns.

Unchanged: the `say` strings are fixed per act and branch. The plan layer supplies about 160 distinct things to say in 10,000 turns. Everything beyond that must come from the model.

## 3. Relationships over time

One innkeeper, real offline play (HUM-05): affection and trust reach their caps by about day 120 (3,000 turns). The state at 6,000 turns is byte-identical to 3,000 apart from a count. In the 10,000-turn social run, 9 NPCs with 241 to 4,560 exchanges each stayed at "acquaintance", because the game clock reached only day 31 and ordinary talk is not a bond input (PIPE-16, DESIGN). Nothing records shared routines, private jokes or recurring topics (HUM-06). Open.

## 4. Voice stability

- Over 30 simulated years no NPC lost its character, and none grew: a voice card changed only when the NPC changed trade (LIT-11). Age, marriage, bereavement and success are not inputs.
- Across 202 NPCs, the only voice anchor is one of 18 example frames with a trade word substituted (LIT-10).
- Emotion changes word caps and sentence-length targets, not register or vocabulary (CNV Audit 18).
Whether a model keeps a voice recognisable over hundreds of exchanges with one person, or drifts toward a house style, is the core open question (layer B).

## 5. Memory relevance over time

| Situation | Baseline | Final |
| --- | --- | --- |
| A gift remembered after 100+ days of chatter | Lost at 150 days (recency window first) | Recalled (held memories join candidates) |
| An NPC's own lie or apology | Never recalled | Recalled with attribution |
| Old lines presented as the current conversation | Lines from 3 years ago in `recent` | Dated window; old lines excluded |
| Narrator memories under budget pressure | Cut first at 700 tokens | Top memories kept at 600/450/350/250 |
| A disclosure ("I lost my brother to the fever") | Salience 1, fades in about a week | Unchanged (HUM-14 open); "do you remember my brother?" still fails after 30 days |
| A friend quietly paying the PC's debt | Act and motive survive only in claim text and the chronicle | Unchanged (LIT-12 open) |
| Recall beyond 200 events per entity | Never exercised on a long campaign | Not exercised |

## 6. Fatigue and overload (Audit 35)

Risk on the engine side is under-delivery, not overload: talk targets of 21-81 words, median shipped scripted scene 17 words, ceilings reached only for ruins and deaths. NPCs present: mean 3.4-3.8 at the hub. No artificial urgency (tension 0 on all non-combat turns), no unresolved-thread accumulation. Clarification questions: none with unique roles; 30-40% of role-addressed talk after 10 years of NPC churn (role names collide).

## 7. What would establish long-term quality

1. Build a long checkpoint on the current build (offline, free): at least 30,000 turns, mixed play, so recall beyond the 200-event window and relationship saturation can be measured at layer A.
2. Re-run the social and wander windows at `65b6023` to measure the act-mix change.
3. Live, after approval (K): one NPC for 500+ exchanges and eight NPCs for 100 each, several samples. Measure repeated n-grams per speaker, frame recycling, and blind attribution of lines to NPCs at 100 and 500 exchanges.
4. Separate what the plan repeats from what the model repeats by scoring both streams.

Until then: **long-term variety is untested**, and the engine's own contribution saturates early.
