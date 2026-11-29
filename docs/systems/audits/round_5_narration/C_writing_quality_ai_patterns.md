# C. Writing quality and AI-pattern analysis (Round 5)

**What this report can and cannot say.** The scripted narrator never writes prose. Every sentence in an offline transcript past the beat text is a stand-in. So this report covers:
- the text that **code** writes (runner lines, templates, speech `say` strings, cards, hooks);
- the **structures** that steer the model (prompt, contract, validators);
- **detectors** built and tested on hand-made samples.

It does not cover model prose. Whether the model's prose repeats, sounds formulaic, or reads as machine-made is **MODEL and HUMAN evidence, and none exists yet.**

Evidence types: MECHANICAL (code or offline run), MODEL (needs a live model), HUMAN (needs a reader).

## 1. Repetitive language

| Cause found (audit) | Evidence | State after Round 5 |
| --- | --- | --- |
| One exemplar ending "She sets the hammer down and waits for an answer", plus a rule "end where the player must decide" (PRS-09, ARC-22) | MECHANICAL. Only 4 closing regexes existed. `same_closing` was inert. | Code picks a closing kind (`end_on` rotation, closing window 2). Exemplar ends on an action. Effect on model closers: MODEL. |
| Sense hint "sound" on 95% (run A) and 78% (run B) of turns (ARC-21, PRS-10) | MECHANICAL, 10,000-turn offline runs | One merged chooser (`place.pick_sense`) keyed on place, weather, hour. |
| Context line "Said about the PC in town" in 9,676 of 10,000 turns (ARC-02) | MECHANICAL | Context chosen per moment. Context lines JSON p50 475 to 61 characters. Town talk once per visit. |
| Avoid list filled with the contract's own words (ARC-08) | MECHANICAL | Contract text is exempt. Avoid was trimmed by the budget on 81 turns before, 0 after. |
| Opener share counted the runner's own "You ..." line (ARC-05) | MECHANICAL. `avoid_opener: "you"` on 2,182 of 10,000 turns in run A. | Openers counted from model text only. |
| Hook repertoire: 3 canned texts were 84% of 291 hooks (ARC-19) | MECHANICAL | 4 hook kinds to 6 (news, thread, agenda added). The news hook leaked unmet names (RV5-02), fixed in `341807c`. |
| Tic pool of 8 and gesture pool of 10 for all NPCs (ARC-23) | MECHANICAL | **Not fixed.** The pool lives in a replay-hashed file. Mitigated: the tic appears in 28% of plans, "this once, lightly". |

## 2. Formulaic narration

- **Fixed-length boxes (PRS-03).** Word targets ran 29-62 and ignored weight: bread 34, ruin 62, death news 35. Now a significance weight sets length. New city and ruin: 62 to 103 words. Side effect (RV5-19, open): familiar in-town walks grew from 34 to 57 words.
- **Templates.** `look around`, `look at X` and `examine the door` are still fixed template strings and never call the model (PRS-02, **not fixed**). Inventory text and the first look at game start were repaired (PRS-13).
- **Runner lines.** "You hello." and "You say." are gone for greetings, thanks, questions and, after review fixes, interjections (PRS-01, PRS-16, RV5-08).
- **Combat.** Still three canned outcomes per attack. Wound site and severity now reach the narrator; invented injuries and a death block (PRS-11 partly fixed, PRS-12 partly fixed). An invented weapon and an invented third party still pass.
- **Instructions in data.** About 6 imperative strings now ride in the contract (`end_on`, aftermath note, `subtext`, `want`, "habit (this once, lightly)", "sounds like: ..."). The prompt got shorter; the instructions did not vanish (RV5-22). Effect: MODEL, HUMAN.

## 3. Reused dialogue structures

Offline `say` strings (code-written, MECHANICAL):
- Before: ~46 normalised shapes from 16 canned strings; 1-2 distinct lines across 92 NPCs for about 9 of 21 test inputs (DLG-18, design, not addressed).
- After the speech work, plans carry subject-specific content, voice profile, `want`, and `subtext`. The reviewer's pooled offline run: identical-turn text share 0.825 to 0.638; duplicate-sentence share 0.904 to 0.878; repeated 4-gram share 0.895 to 0.881.
- The last two barely moved. Offline transcripts are mostly template text, so these numbers mainly measure the scripted narrator.

## 4. NPC voice similarity

See D. Short version: labels now differ in structure; offline measures fell before the review fixes because "don't know" became the default answer; live separability is unmeasured.

## 5. Unnatural emotional descriptions

| Pattern | Evidence | State |
| --- | --- | --- |
| "a anger they are trying to hide" (DLG-15, NPC-17) | MECHANICAL | Fixed in speech plans (B2) and the reference sheet (RV5-16, `341807c`). |
| Raw tags to the narrator: "visibly: a gratitude they are trying to hide" | MECHANICAL | Replaced by a code-written behaviour descriptor (B3). |
| Hook texts that explain: "hovers as if working up to an apology" (PRS-08) | MECHANICAL | Still explain. `check_interiority` catches 4 of 9 hostile sentences, 0 false positives. |
| Mechanical summaries as feelings: "resentment shifts", "affection shifts" (NPC-03) | MECHANICAL | Skipped in recall; promise lines read from the payload. |

## 6. Excessive exposition and generic descriptions

- Place: before, "Market: market (trade, crowd) in X" for a marsh city and a mountain village alike (WLD5-02). After, each card has landscape, materials and two features. Distinctness in model prose: MODEL, HUMAN (see E).
- Exposition risk the other way: one grievance can now appear up to five times in a single request (RV5-15, **not fixed**). That may cause the model to over-explain a debt. MODEL.

## 7. Stylistic contradictions

- The time/weather screen rejected 19 of 20 ordinary sentences (PRS-04). After B5: 0 of 27 false positives, but the catch rate fell (RV5-10, open):

| Measure | Before | After B5 |
| --- | --- | --- |
| Time claims caught | 11/15 | 5/15 |
| Weather claims caught | 7/13 | 5/13 |
| False positives (time + weather) | 15/27 | 0/27 |

- Misses include "As dusk gathers", "It's past midnight", "A cold drizzle soaks through your cloak". The fix was judged right, the verb lists too short. This was not changed in `341807c`.
- The prompt had 6 conflicting directives (ARC-24). They were removed with the consolidation. Rule map: `r5/B5_static_rule_map.md`. It says some rules are "enforced in code" that are only logged (RV5-21).

## 8. Results from automated detection

Tools: `benchmarks/narration_eval/analysis.py` (see F). All figures are densities for a human to look at, not quality scores.

### 8.1 Detector separation on hand-made samples (auditor's work, small n, illustrative)

14 AI-patterned scenes written by the auditor (so an upper bound) against 200 paragraphs of 19th-century fiction (different diction and viewpoint). MECHANICAL.

| Pattern | AI scenes | Human paragraphs |
| --- | --- | --- |
| Hedged abstraction, per 100 words | 2.63 | 0.17 |
| Tricolon, per 100 sentences | 16.7 | 3.8 |
| Sentence-length CV | 0.31 | 0.48 |
| Negation reframe | 0.51 | 0.01 |
| Formula tells ("eyes soften") | 1.02 | 0.00 |
| Feeling instruction ("you get the sense") | 0.82 | 0.05 |
| Opener entropy, bits (whole campaign) | 1.59 | 4.68 |

The old validator passed 13 of 14 of these scenes (PRS-07). The detectors are advisory only; they log, never block. Caveat: a z-score flags a fixed tail by construction (11 of 40 human paragraphs flagged in the demo), so a flag means "look at this", not "this is wrong".

### 8.2 Pooled offline transcripts, S01-S30 (scripted narrator)

| Metric | `a2397ec` | After B5 and integration |
| --- | --- | --- |
| Identical-turn text share | 0.825 | 0.638 |
| Duplicate sentence share | 0.904 | 0.878 |
| Repeated 4-gram share, whole campaign | 0.895 | 0.881 |
| Window repeat mean | 0.337 | 0.406 |
| Dialogue share of words | 0.304 | 0.178 |
| Sentence-length CV | 0.57 | 0.33 |
| Hedging per 1,000 words | 0 | 26.5 |

The hedging figure is an artifact: the offline closer "For a moment X is quiet." from `variety.json` (`end_on.silence.scripted`). The fall in sentence-length CV is probably the same artifact (more template text), but the review did not test that. Read none of these as a change in model prose.

### 8.3 Validator corpora (hostile caught / benign wrongly flagged)

210 hand-written sentences across 9 validators; reviewer's work. After B5 and integration, then after `341807c` where re-measured.

| Validator | `a2397ec` | After B5 | After `341807c` |
| --- | --- | --- | --- |
| Will boundary (3 contexts) | 17/30, 7/19 | **2/30**, 0/19 | **30/30**, 0/19 |
| Geography | absent | 8/15, 6/12 | **15/15**, 0/12 |
| Time of day | 11/15, 7/15 | 5/15, 0/15 | not re-measured |
| Weather | 7/13, 8/12 | 5/13, 0/12 | not re-measured |
| Injury claims | absent | 10/16, 1/10 | not re-measured |
| Speech-plan conformity | absent | 7/11, 3/8 | "a copper" false positive fixed; not re-measured |
| NPC interiority | absent | 4/9, 0/6 | not re-measured |

The corpora are small and hand-written. A pass here does not predict the live block rate.

## 9. Recommended corrections (not yet done)

1. Widen the time and weather verb sets by lemma (RV5-10). Treat a present-tense part-of-day subject as a claim.
2. One owner per fact in the narrator request (RV5-15).
3. Run the detectors on a live baseline of at least 500 scenes (F, section 6) and set thresholds from it. Current thresholds are uncalibrated.
4. Read a sample of live output for the opposite failure: gestures repeated because the engine now varies them too evenly.
5. Move the tic and gesture pools out of the replay-hashed file, with SEMANTICS gating (ARC-23).

Examples of actual output: only the scripted-narrator strings quoted above. No live-model examples exist.
