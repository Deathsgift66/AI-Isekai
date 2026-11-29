# H. Round 5 final literary quality verdict

## The verdict in three lines

1. **Literary quality is unmeasured.** No live model produced any text in this round, and no human rated any. Every figure comes from code, tests, or the scripted narrator (layer A).
2. **The mechanical groundwork improved and was independently checked.** The contract is richer, the prompt is about half the size, and the worst validator regression was found by a reviewer and fixed.
3. **No area is rated above "not rated".** The specification forbids an exceptional rating without model-output or human-evaluation evidence. None exists, so none is given. Where a rating would only be a guess, this report says so.

Where Round 6 has since found issues in these fixes, see Round 6.

## How to read the table

- **Mechanical state** is what code and offline runs show: better, worse, or the same than `a2397ec`, as measured.
- **Literary rating** is what a reader of live prose would say. For every area it is **Not rated**.
- **Confidence** in the mechanical state: high means a test or the reviewer's repro shows it; medium means a small hand-written corpus; low means inferred.

## Verdicts

### 1. Narration

| | |
| --- | --- |
| Literary rating | **Not rated** |
| Mechanical state | Improved. The prompt went from 845 to 446 words. Context is chosen per moment (context lines p50 475 to 61 characters). Closings and senses are steered by code. Length follows significance. The will-boundary screen is back to 30/30 hostile blocked, 0/19 benign (RV5-01). |
| Evidence | MECHANICAL. Reviewer corpora (hand-written, small); 1,000-turn scripted run. |
| Known gaps | `look at X` and `examine` are fixed templates (PRS-02, not fixed). Time and weather claim validators catch only 5/15 and 5/13 (RV5-10). Combat is still three canned outcomes. Familiar walks got longer, 34 to 57 words (RV5-19). |
| Unknown | Whether the shorter prompt and the instructions now in the contract produce better, worse or the same prose. Whether validators block good live output. |
| Needed | Live baseline (F, section 6) at old and new code on the same scenarios; blind human read. |

### 2. Speech

| | |
| --- | --- |
| Literary rating | **Not rated** |
| Mechanical state | Improved in structure. Natural greetings, thanks and questions reach the dialogue machinery. Subjects, follow-ups and recap resolve. Answers come from NPC state, not a fixed "I am the innkeeper". `dont_know` share: 8.6% to 39.1% (regression), then 11.7% after the review fix. |
| Evidence | MECHANICAL. Tests and the reviewer's 1,000-turn run. |
| Known gaps | NPC-initiated purposes, misunderstanding and humour do not exist (DLG-21, PRS-17). A direct plan call still names the wrong good (DLG-05, turn path fixed). Speech-plan conformity: 7/11 caught, 3/8 false flags at review (RV5-11 partly addressed). |
| Unknown | Whether a model, given a one-clause `say` and a word cap, writes natural speech or interview-style replies. |
| Needed | 50 talk turns by 5 NPCs, blind-rated for "chatbot-ness". |

### 3. NPC individuality

| | |
| --- | --- |
| Literary rating | **Not rated** |
| Mechanical state | Changed, direction unconfirmed. A structured voice profile (register, trade words, stance, example) replaces an adjective list. Tic in 28% of plans. But plan content is still identical across traits (NPC-13), 80% of the cast have no psychology (NPC-16), and the tic and gesture pools are unchanged (ARC-23). |
| Evidence | MECHANICAL. Offline voice separability 0.211 to 0.109 on the 1,000-turn run, mostly from the `dont_know` default; not re-measured after the fix. Voice cards are not rendered offline. |
| Known risk | A pool of 18 example lines shared by the whole cast may become catchphrases (RV5-22). |
| Unknown | Whether people can tell NPCs apart. This is the single most important unmeasured claim in the round. |
| Needed | Blind matching test: 8 NPCs by 6 identical situations, names removed. |

### 4. Emotional realism

| | |
| --- | --- |
| Literary rating | **Not rated** |
| Mechanical state | Improved. Grief is reachable in speech and narration. Masked anger keeps the polite act with the leak in `subtext`. Condolence and forgiveness are acts. "a anger" is fixed. `guarded` is a state, not a constant. |
| Evidence | MECHANICAL. Tests. |
| Known gaps | Hook texts still explain emotion; interiority check catches 4 of 9 (PRS-08). Memory has no subjective valence (NPC-21). One grievance can appear five times in one request (RV5-15, open), which could make a model over-explain. |
| Unknown | Restraint: whether a model avoids naming emotion and avoids repeating a betrayal verbatim. |
| Needed | Test E (grief, betrayal, forgiveness over 90 days), rated for restraint and variation. |

### 5. Character relationships

| | |
| --- | --- |
| Literary rating | **Not rated** |
| Mechanical state | Improved. New read-side stages (estranged, betrayed, family, partner, customer, fond) and a code-written behaviour descriptor. Gifts outrank chatter in memory. NPCs no longer remember their own lines as "you said". Reputation is per person with decay. |
| Evidence | MECHANICAL. Tests; reviewer repros. |
| Known gaps | Only the greeting varies by stage; 2 to 3 of 7 probe acts differ across stages (NPC-05). Threats are still `statement` (NPC-12). NPC-NPC ties have only an opinion branch (NPC-10). |
| Unknown | Whether a reader can tell the relationship without the label. |
| Needed | Same NPC at 6 stages by 5 PC lines, rated "can you tell?". |

### 6. World immersion

| | |
| --- | --- |
| Literary rating | **Not rated** |
| Mechanical state | Much improved. At audit the place card was name plus tags. Now: landscape, materials, features, season, weekday, festival, footfall, a street scene, hour-keyed ambient lines, visit habit, and what strangers see of the PC. `since_last_visit` non-empty on 13 of 34 returns, from 0 of 429. Geography claims: 15/15 caught, 0/12 false flags on the reviewer's corpus. |
| Evidence | MECHANICAL. Place facts are code-derived and tested; corpora are hand-written. |
| Known gaps | Still one culture per campaign (WLD5-14, decision). Prices and attitudes do not change after a deed (WLD5-12, decision). Weather is one spell per seed with a local temperature on the card. |
| Unknown | Whether the model turns the facts into distinct, stable, non-repeating scenes. |
| Needed | 20 first-visit and 20 revisit scenes per place kind; names-stripped town identification. |

### 7. Narrative pacing

| | |
| --- | --- |
| Literary rating | **Not rated** |
| Mechanical state | Improved. Significance weight sets length (new city and ruin 62 to 103 words). Linger is salience-weighted. Aftermath mode, routine shrink. Dead threads end their hooks. Hook kinds 4 to 6. |
| Evidence | MECHANICAL. 1,000-turn scripted run. |
| Known gaps | Familiar walks lengthened (RV5-19, open). Adaptive direction stays per-turn (ARC-27, decision). |
| Unknown | How the pacing reads over a session. |
| Needed | Human read of the 10 pacing scenarios from the spec, current against old targets. |

### 8. Originality

| | |
| --- | --- |
| Literary rating | **Not rated** |
| Mechanical state | Mixed. Template duplication fell offline (identical-turn share 0.825 to 0.638). Repeated 4-gram share barely moved (0.895 to 0.881). Tic and gesture pools are unchanged (ARC-23, not fixed); the 18-line example pool is new (RV5-22). |
| Evidence | MECHANICAL, scripted narrator. The offline narrator writes template text, so these numbers say little about model originality. |
| Unknown | Whether the model's prose is original or formulaic. The detectors exist (C) but have only seen hand-made samples. |
| Needed | Run the detectors on at least 500 live scenes and calibrate thresholds; human read for formula repeats. |

### 9. Long-term narrative endurance

| | |
| --- | --- |
| Literary rating | **Not rated** |
| Mechanical state | Improved in engine terms. The avoid list is no longer cut (trimmed on 81 turns before, 0 after). The town-talk context line that appeared in 9,676 of 10,000 turns is now gated per moment. The settlement loop no longer burns the simulation (WLD5-19). A 1,000-turn scripted run completes in 19.8 s. Replay is unchanged. |
| Evidence | MECHANICAL. Scripted 1,000-turn runs; a 55-turn replay check. |
| Known gaps | No voice development over time (DLG-19). Latency up 29-37% (RV5-20, within budget). No live long-run data exists. |
| Unknown | Everything about repetition and drift at 1k, 10k and 30k turns with a live narrator. |
| Needed | The longitudinal plan (F, section 7). |

### 10. Overall player-facing writing quality

| | |
| --- | --- |
| Literary rating | **Not rated** |
| What can be said | The text that code writes is cleaner (no "You hello.", no "a anger", no "you goes"), and the material given to the model is more specific. A reviewer checked these claims against old and new code. |
| What cannot be said | That the writing a player sees is better. It has not been seen. |

## Summary table

| # | Area | Mechanical state vs baseline | Literary rating |
| --- | --- | --- | --- |
| 1 | Narration | Improved | Not rated |
| 2 | Speech | Improved in structure | Not rated |
| 3 | NPC individuality | Changed, direction unconfirmed | Not rated |
| 4 | Emotional realism | Improved | Not rated |
| 5 | Character relationships | Improved | Not rated |
| 6 | World immersion | Much improved | Not rated |
| 7 | Narrative pacing | Improved | Not rated |
| 8 | Originality | Mixed | Not rated |
| 9 | Long-term endurance | Improved in engine terms | Not rated |
| 10 | Overall | Better inputs; output unseen | Not rated |

## What is ready for the live-model and human evaluations

Built and tested offline (F; `benchmarks/narration_eval/`, `test_round5_eval_tools.py`, 25 tests):
- Scenarios S01-S30 and test campaigns TA-TJ, 42 offline runs with variants, none crashing. Only 8 of 30 adversarial scenarios have their preconditions in the seeded world; the other 22 are smoke runs until fixtures are built.
- Eight-dimension rubric with a contradiction check, anchored 1-5. Not yet calibrated with raters.
- Blind comparison procedure and blinding code. Agreement statistics reproduce a published example.
- `analysis.py` with repetition, voice-separability, rhythm and AI-pattern detectors. Thresholds uncalibrated.
- A live harness whose default is a dry run. A real run needs `--live`, `--i-have-approval` and a key in the environment, and it refuses otherwise.
- Old and new code at known commits, so the same scenarios can be played against both.

Not ready, and should be done first:
1. **Set owner decisions** that change what the model may do: RV5-13, WLD5-12, WLD5-14.
2. **Close RV5-10 and RV5-15**, so the first live scores are not dominated by known gaps. RV5-19 too, if length is under test.
3. **Re-verify the review fixes.** `341807c` was measured on the reviewer's corpora only. A second independent run of the original repros would confirm the "gap closed" rows in B.
4. **Build fixtures** for the 22 smoke-only scenarios (a spouse, a betrayal event, a noble, a companion, a long absence).
5. **Calibrate raters** on the rubric before the blind comparison.
6. **Read the Round 6 report** for later findings against the Round 5 fixes.

Cost and approval: the live run is paid and has not been authorised. Nothing in this folder has called a model.

## Honest summary

Round 5 started from audits that found the model was handed thin material and the validators judged words, not claims. It fixed most of what could be fixed by machine, and an independent reviewer caught a real regression in a hard player-agency guarantee before it shipped. What the player reads is still produced by a model, and that has not been looked at. Until it is, every claim of "better writing" is a hypothesis.
