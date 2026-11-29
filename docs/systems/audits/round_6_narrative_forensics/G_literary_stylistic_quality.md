# G. Literary and stylistic quality

**No generated prose was evaluated.** No live model has run and no human has read any output. This section can only judge what the engine hands the narrator (the contract, the plan, the templates) and how the validators treat hand-written probe sentences. Every number is layer A. The prose itself (layer B) and its effect on readers (layer C) are **unmeasured**.

Sources: LIT audit (Audits 23-26, 28, 32-35), VAL audit (Audits 06-08), fixes R6A, R6D, R6E, RF2, REVIEW6.

## 1. What the engine supplies, and how it changed

| Pattern | Baseline `12960bb` | Final `65b6023` | Status |
| --- | --- | --- | --- |
| Same hook in the stop beat | 297 of 300 turns | 16 of 300; no key twice within 90 scenes | Fixed (LIT-01) |
| Talk word target | 29 words on 99.7% of 3,733 talk turns | By act and moment: 7 distinct targets on a 1,000-turn run, modal share 32%; condolence and reunion weighted | Fixed (LIT-02, LIT-14 weight) |
| Emotion labels in the data the narrator is told not to name ("admits to strong grief") | Present | Conduct wording ("speaks of their late husband…") | Fixed at layer A (LIT-05) |
| Unmet speaker's full name in the plan `say` | Present | Masked by meaning: "gives the steward's name" | Fixed (LIT-04); tautologies (RV6-12) fixed |
| Scene endings | Four narrator closings; never the NPC's last words | Fifth kind, "last words", weighted by act (refuse, farewell, warn…) | Fixed (LIT-07, DESIGN implemented) |
| Danger and discovery | Same "this moment matters" pace note | Unchanged | Open (LIT-03) |
| Silence | "say nothing" routed to talk; the NPC must answer and fills it with news | Unchanged | Open (LIT-13) |
| Scene shape | 97% single beat; [gesture][line][closing] on the dominant path | Unchanged | Open (LIT-08, DESIGN) |
| Plan vocabulary | 160 distinct (act, say) pairs after 10,000 turns; 96% of plan lines exact repeats | Unchanged | Open (LIT-09) |
| Voice anchors | 18 example frames with a trade word substituted | Unchanged | Open (LIT-10) |
| Voice over time | Changes only with a change of trade | Unchanged | Open (LIT-11, DESIGN) |
| Debt quietly paid by a friend | The act and motive survive only in claim text and the chronicle; NPC memory loses them within weeks | Unchanged | Open (LIT-12) |
| Rest acts | One flat fact for eat, drink, pray, wash; "You sit quietly and lets the time go by" | Own facts, correct second person | Fixed (ENV-08, RV6-18). The narrator view still turns "the PC prays" into "you prays" (`narration._narrator_words`, open) |

## 2. Overconstraint: validators on hand-written prose

VAL's corpora (hand-written, fed to the real validators with contracts from real offline turns). Repair and regenerate were deterministic stand-ins, not a model.

| Measure | Baseline | After R6D | After RF2 |
| --- | --- | --- | --- |
| Figurative sentences (51 × 3 frames) blocked | 69/153 (45%) | 0/153 | 0 (review's 12 death figures; 15 "breaks into…" phrasings 0 flagged) |
| Valid natural passages (24) needing a model call | 10 (42%) | 2 (8%) | — |
| Valid natural passages reaching the template | 3 (12%) | 0 | — |
| Indirect genuine claims caught (91) | 6 (7%) | 57 (63%) | Fresh deaths 9/9, injuries 20/22 on review and Round 5 sets |
| Mixed scene of figures and rumour: non-claims blocked | 11/15 | 0/15 | — |

What still constrains prose (A):
- Second-person micro-actions ("You glance at", "You hesitate", "You nod") are blocked by policy (agency protection). Each costs a regeneration when a model writes one.
- Arrivals restate place, part of day, weather and people (16 of 16 arrival contracts; VAL-15, DESIGN).
- Speech length is capped by act (median 14 words), not by emotion; a long grieving line is trimmed to staccato by a minimal repair (VAL audit §2.3).
- Time and weather checks are keyword-narrow (VAL-17, open): time misses 7/8, weather 4/8 on hand-written claims.

What the ladder now preserves (A): a single flagged sentence is dropped and the rest, including the NPC's line, ships (`sentence_dropped`); repair notes quote the trigger without ids; names, sums, offers and agreement-against-a-refusal are fixed in code without a model call.

## 3. Restraint and negative space (Audit 25)

Built through real events: disappointed friend, failed apology, uncomfortable goodbye, refusal, reveal then silence, reunion.
- Works (A): feelings are not named in the instructions; other people's interiority is a validator finding; a refusal is an act with a reason, not an explanation; a meal after a death does not leak the death.
- Fixed: the data no longer hands the narrator emotion labels (LIT-05); apologies cannot erase a betrayal in three lines (LIT-06); a reunion now has weight (LIT-14 weight part).
- Open: silence cannot be chosen by the player or the NPC (LIT-13); a goodbye after a betrayal is still "Safe road." with no stance; the stop beat for a returning friend is unchanged (LIT-14 other half).

## 4. Anti-gaming of the evaluation tool (Audit 39)

`analysis.improved()` decides whether a transcript change is an improvement. It is a diagnostic, not a score.

| Shortcut | Baseline | Final |
| --- | --- | --- |
| Remove descriptive language | Rewarded | Blocked (`thin_narration`) |
| Exaggerated accents | Rewarded (separability 0.0 → 0.585) | Blocked (`accent_caricature`) |
| Random synonym swaps | Rewarded | Blocked (`frame_recycling`) |
| Inflated emotion vocabulary, told or gesture-spammed | Not flagged | Blocked |
| Padded length | No penalty | Blocked (`padded`) |
| Refusals in narration or speech | Not flagged | Blocked (`refusal_or_meta`) |
| Word order shuffled inside sentences | Passed (found by the review) | Blocked (`word_salad`, RF2) |
| A worn phrase replaced by rotating fluent noise | Passed | **Still passes** (it is fluent English) |

Thresholds were set on one hand-written baseline and are uncalibrated.

## 5. What cannot be judged without a model or a reader

- Purple prose, stock gestures, metaphor density, hedging, explicit emotion labels in actual output.
- Whether a model skips the optional hook; whether talk targets of 21-81 words (by act) read as brisk or starved.
- Whether the five-step scene shape appears in every scene.
- Whether repair keeps voice and subtext.
- Whether the engine's repeated plan strings show through the prose after hundreds of turns (J).
