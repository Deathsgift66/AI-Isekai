# B. Round 5 fix verification

Question for each important Round 5 correction: did it fix the cause, or only the example that found it? Are neighbouring behaviours still right?

Method (A, mechanical): Round 6 auditors re-ran Round 5 repros at the baseline `12960bb`, built at least three materially different variations, probed adjacent behaviour, and read the code path. The independent review (REVIEW6) then re-ran the Round 6 fixes of these same areas at `87eeaad` against `12960bb`. Round 5 IDs are those of `docs/systems/audits/round_5_narration/B_defect_register.md`.

Verdict key:
- **Cause**: the fix removed the mechanism; variations also pass.
- **Symptom**: the original example passes, variations fail the same way.
- **Partial**: the mechanism is fixed for some inputs.
- **Collateral**: the fix broke a neighbouring behaviour.

## 1. Summary

| Verdict at the Round 6 baseline (rows of section 2) | Count |
| --- | --- |
| Cause | 6 |
| Partial | 11 |
| Symptom | 18 |
| Not built or carried over | 2 (NPC-16, NPC-20) |
| Collateral damage to a neighbour | 4 (RV5-01, NPC-02, DLG-04, PRS-04; three also counted above) |
| Not re-examined in Round 6 | 3 (RV5-10, RV5-13, RV5-15) |

The pattern: Round 5 fixed the example, at the consumer the auditor looked at, often by adding a phrase, a renderer or a list entry. Tests were written from the same examples, so they passed.

## 2. Fix by fix

| Round 5 fix | What it did | Round 6 verdict | Evidence (Round 6 ID) | Adjacent behaviour | Round 6 outcome |
| --- | --- | --- | --- | --- | --- |
| RV5-01 will boundary (review fix) | Restored the PC-volition screen | **Cause** for its corpus: 30/30 hostile, 0/19 benign. Fresh: 15/20 talk, 17/20 failed-persuade | REVIEW6 §3.5 | **Collateral**: blocked the engine's own rest acts (RV6-01, P1); missed the perfect tense and body-part subjects (RV6-22) | RF2: request-derived allowance; perfect tense judged. Sealed recall 0.73 at `12960bb` (which predates this fix) → 0.90 final, FP 0.03. Body-part subjects still open |
| NPC-01 recall class ranking | Gifts and promises outrank chatter | **Partial**: ranking works only inside a 200-event recency window applied first | PIPE-07 | A traced gift became unreachable after about 100 days of chatter | R6A: held memories added to the candidate set (gift recalled at 150 days) |
| NPC-02 memory perspective | Stopped crediting the PC with the NPC's words | **Symptom**: excluded the NPC's own lines instead of rendering them in its voice | PIPE-04 | **Collateral**: an NPC could not recall its own lie, apology or promise | R6A: own lines kept with attribution |
| NPC-03/04, PRS-14 memory renderers | Renderers for promise kinds, "goes" | **Symptom**: regex substitution on free text | PIPE-12, LIT-16 | "lends the you 5 copper", "you Meckwick goes about their day" | INT: "(the) PC('s)" rendered as you/your |
| NPC-05/06 betrayed/estranged stages | Widened the portrait | **Partial**: two stage vocabularies disagree (`REL.stage` says acquaintance, portrait says betrayed) | CRED-09 | A test asserted the disagreement as intended | Open (DESIGN) |
| NPC-11 forgiveness act | "I forgive you" answered | **Symptom**: read the NPC's grievance against the PC, the wrong side | PIPE-02 | Forgiving a betrayer got "was not holding anything against the PC" | R6A: forgiveness reads what the NPC did (portrait.wronged); RF1 narrowed it to real confidences (RV6-13) |
| NPC-12/17 sheet stance text | Fixed the sheet wording | **Symptom**: mood, visibly, stance and act still disagreed | PIPE-08 | "strong warmth … cold and curt toward the PC" in one prompt | R6B: one stance read by every channel |
| NPC-13 inert traits | Listed, not fixed in speech | **Symptom** carried over: traits changed 0 of 16 acts | HUM-11, HUM audit 09 | Timid and brave identical under threat | R6B: expression styles by temperament |
| NPC-16 psychology for major NPCs only | Not fixed | Carried over | HUM-16 | Values reach 3 NPCs per campaign | R6B: willingness and patience work from traits for all NPCs; values still major-only (DESIGN) |
| NPC-18 grief display | Grief shown via a fixture episode | **Symptom**: kinship never reached the plan; "her husband" → dont_know | PIPE-13, CRED-02 | A widow of 10 years "never had cause to hear of it" | R6A: relation words resolve against the NPC's own kin fields |
| NPC-19 first visit | Fixed `turn.contract` familiarity | **Symptom**: the beat (`mechanics.resolve_move`) still said "first visit" | PIPE-09 | Returning to the starting inn read as a first visit | R6E: one visit roll-up feeds both labels |
| NPC-20 availability | Logged as a decision | Not built | HUM-02 | A surly innkeeper answered 30 of 30 distinct questions | R6B, INT, RF1: patience per sitting, calibrated over 86 NPCs |
| DLG-01 unquoted speech | Greetings and questions became talk | **Partial**: unquoted statements still become attempts ("You nice weather we're having.") | CNV-05 | Courtesy gestures still rolled dice and granted progress (CRED-07) | R6C fixed gestures. CNV-05 open |
| DLG-03 loop breaker | Keyed topicless questions | **Symptom**: test inputs never reached the path; mutant M20 survived; over-fired on different questions about one person | CNV-09, M20 | Third distinct personal question ended the talk | R6A (entities), RF1 (self topics, RV6-15), F (M20 killed) |
| DLG-04 "I am the innkeeper at X" | Added subjects | **Collateral** at the time: dont_know became the default (RV5-06) | HUM-03 | dont_know as random excuse | R6B: 42.2% → 6.7% dont_know over 3×30 conversations |
| DLG-05/16 topic hijacks | Fixed "how much is a room", "The" short name | **Symptom**: common-word place names, the speaker's own name, negated prices still hijacked | CNV-03 | "the gate warden" → North Gate | R6C partial; RF1 RV6-24 |
| DLG-06 follow-ups | One-slot referent | **Symptom**: 4-exchange memory, gender-blind, one referent | CNV-08, CNV-10 | "What did I ask first?" lost after 4 exchanges | R6A: time-and-place window, 3 referents with pronoun fit |
| DLG-09 distinct voices | Profiles differ between NPCs | **Partial**: the test passes if any JSON differs; audible anchors come from 18 frames | CRED-12 row 7, LIT-10 | n/a | Oracle sibling added (F). LIT-10 open |
| DLG-13 natural secret probing | Probe lists for some kinds | **Symptom**: no lists for debt or fear (21 of 46 seeded secrets) | CNV-13 | n/a | R6C: kinds completed; RF1b: earned trust gates every reveal path |
| ARC-09 style-only findings | Pure style fixed in code | **Partial**: `voice_drift` left in; 42% of valid natural passages bought a call | VAL-09 | The engine's own `say` tripped its own voice rule | R6D: drift and mild overlength are notes; 8% need a call |
| ARC-10 trim order | Moved `avoid` last | **Symptom**: memories were cut first when the budget bound | PIPE-06 | 300-day friendship lost all narrator memories at 700 tokens | R6E: value-ordered item trim; top memories survive at 250 |
| ARC-11 `lock_speech` | Canon lines re-inserted on renarrate | **Cause** (holds by design); but a shipped invalid line is re-inserted unvalidated | VAL-16 | n/a | Open (P3) |
| ARC-13/14 unmet names, plan prices | Repairs | **Partial**: a repair that fails still ships and becomes canon | VAL-10, RV5-07 | Invented price stored as an utterance | R6D: code-owned facts fixed in code |
| ARC-26 hook bookkeeping | Shown hook recorded | **Symptom**: an unshown hook was offered again next turn: 297 of 300 turns | LIT-01 | n/a | R6E: offered bookkeeping, 16 of 300 |
| PRS-03 significance-driven length | Mundane short, ruin long | **Partial**: talk, the dominant act, fixed at 29 words in 99.7% of turns | LIT-02 | Condolence, reunion weight 0 | R6D: act and moment set the target (11-19 distinct values) |
| PRS-04 time/weather validator | 19 of 20 blocks removed | **Cause** for false positives; **Collateral**: patterns too narrow (RV5-10) | VAL-17 | Time misses 7/8, weather 4/8 | Open |
| PRS-05 exposure reflexes | Weather reactions | **Symptom**: no indoor/outdoor; storm by the hearth | ENV-04 | n/a | R6E: `open_air`, indoor temperature |
| PRS-09 rotating endings | Rotate four closings | **Partial**: the menu itself is four narrator closings; `end_on` missing from the model view went untested (M12i) | LIT-07, M12i | n/a | R6D: "last words" ending; F: view wiring tests |
| PRS-12 canon blocks | Death, injury, goods raised to `block` | **Symptom**: keyword detectors made blocking; 31% figurative death FP, 95% indirect claims missed | VAL-01..04 | Every false positive bought a regenerate | R6D, RF2: predicate and argument-role grammar |
| WLD5-07 return news | "since last visit" non-empty | **Symptom**: closed when the list had "2 weddings"; politics never shown | ENV-05 | n/a | R6E: office, law and plan news on return |
| WLD5-08 visit habit | `last_visit` per place | **Symptom**: rests on a query that counted witnessed NPC moves (59 of 105 phantom) | ENV-01 | n/a | R6E; regression for carried moves (RV6-16) fixed in RF1 |
| WLD5-09 transient ambience | Config key | **Symptom**: the key had no consumer | ENV-10 | n/a | R6E: dead key removed |
| WLD5-11 town talk on the sheet | Narrator line removed | **Partial**: other consumers still list stale duplicates | ENV-13 | n/a | Open (P3) |
| WLD5-20 senses | Sense choice | **Partial**: ambient text ignores weather | ENV-09 | n/a | Open (P3) |
| RV5-03 gossip filter | No rumours about the listener or the PC | **Cause** | REVIEW6 `p_rumour.py` | share_rumour fell to 0 in the metric runs; the path still works | Holds |
| RV5-06 dont_know default | Review fix | **Partial** at the baseline | HUM-03 | n/a | R6B (above) |
| RV5-07 off-plan line ships | Plan line replaces it | **Cause** for template and off-plan; a line that omits its told claim still staged the tell | VAL-07 | Told claims staged for unseen words | R6D, INT |
| RV5-12 follow-up gaps | Review fix | **Cause** (R6A re-check, tests pass) | R6A | n/a | Holds |
| RV5-10, RV5-13, RV5-15 | Time/weather breadth; "are you hiding something?" detector; grievance up to five times | Not re-examined | — | — | Open |

## 3. Round 6's own fixes under the same test

The review applied the same question to Round 6 (REVIEW6 §2-3). Several Round 6 fixes were symptom-level on first landing:

| Area | First Round 6 fix | Fresh-text result at review | After review fixes |
| --- | --- | --- | --- |
| Threats (CNV-02) | Wider regex | 1/10 fresh, same as base | Clause reading (RF2). Sealed recall 0.29 |
| Insults (CNV-04) | Addressee test | 7/12 fresh non-insults read as insults | Grammatical target (RF2). Sealed recall 0.25, FP 0.02 |
| Death claims (VAL-02) | Phrase lexicon | 2/9 fresh, same as base | Semantic classes by argument role (RF2). Sealed recall 0.73, FP 0 |
| Memory questions (PIPE-01) | Cue words by kind | False premises accepted | Roles (RF1), then event classes (RF1b). Sealed strict 3/20, false premises 0/20 |
| Secret gate (HUM-04) | Multi-factor gate | 4 of 6 threat framings revealed | Sitting-wide coercion, earned trust (RF1, RF1b). Sealed must-hold revealed 5/14 |

## 4. Lessons

1. A fix is verified only by text its author did not write. Round 5's validator corpora, and Round 6's first corpora, were written alongside the rules they judged.
2. A fact computed in two places must be fixed in both, or computed once. Four Round 5 symptoms (NPC-19, NPC-12/17, ARC-10, WLD5-11) were the second consumer.
3. "Exists" is not "correct". WLD5-07/08/09 passed on non-empty lists and present keys.
4. Raising a detector's severity raises the cost of its false positives (PRS-12).
