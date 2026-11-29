# A. Round 6 executive assessment

Scope: narration, dialogue, NPC behaviour, world writing and the tests that guard them. Baseline `12960bb`. Final `65b6023`.

**Evidence rule.** Every claim below is labelled:
- **A, mechanical**: code, tests, offline runs with the scripted narrator, or hand-written probes fed to the real functions.
- **B, generated writing**: needs live model output. **None exists.**
- **C, human**: needs human readers or players. **None exists.**

The scripted narrator echoes the engine's plain sentences. It is not model output and says nothing about prose quality.

## 1. What was done

| Stage | Result |
| --- | --- |
| Baseline frozen | `12960bb`, SEMANTICS 4, 1,029 tests, 40 scenarios (22 of the 30 adversarial ones smoke runs) |
| Audits | 8 read-only auditors (PIPE, CRED, VAL, HUM, CNV, ENV, LIT, MUT), each finding reproduced by a script. **132 findings**: P0 0, P1 14, P2 67, P3 28, DESIGN 14, EVIDENCE GAP 6, FUTURE 3. Mutation: 112 mutants, **30 survived** |
| Fix batches | R6A answers, R6B willingness, R6C interpretation, R6D validators, R6E context and world, F test credibility. Isolated worktrees, failing test first |
| Integration | INT (`f3d60ca`): patience and the conversation window, VAL-07 remainder, creditor, weather nouns |
| Independent review | REVIEW6 at `87eeaad`: 25 findings (P1 1, P2 14, P3 8, DESIGN 2), 8 regressions or cross-batch defects |
| Review fixes | RF1 (speech, recall, willingness), RF2 (validators, classifiers, tools), RF1b (memory premises, earned trust) |
| Held-out evaluation | Sealed corpora (450 items) by an independent writer. Exposed overfitting (section 4) |
| Final | `65b6023`, **1,861 tests pass**, replay identical, no new model call, prompt unchanged at 446 words |

## 2. Overall quality of the narration architecture

The authority design holds (A): code decides, events are the only source of change, the narrator writes no canon except verbatim NPC lines and allowlisted details, the projector fails closed, and the repair ladder never ships blocked text. No P0 was found: no path by which narration corrupts canon or leaks a held secret to the narrator.

The weakness is upstream of the model. At the baseline the field the narrator must obey (the speech plan) was the least informed: a first-match regex chain that often contradicted the memories attached to the same plan. Round 6 moved the plan onto event identity, belief and stance. That is the largest mechanical gain of the round. It also showed the limit of the approach: wherever code must read free player language (threats, insults, memory questions, coercion), hand-written rules generalise poorly to text their authors did not see.

## 3. The mission's 12 questions

**1. Why did the previous audits discover so many defects?** (A)
About 25 functions each write one fragment of the narrator's input (act, say, mood, visibly, stance, context, memories, familiarity, hooks), each from its own slice of state with its own thresholds. Nothing reconciled them. An audit that reads the assembled contract finds roughly one defect per fragment per situation probed. Round 5 fixed fragment by fragment, so the count reflected the number of writers, not a few deep bugs.

**2. Which deeper architectural weaknesses allowed them?** (A)
- Authority inverted against information: the plan was authoritative and blind; memories were rich and advisory.
- Literal language as the interface between systems: topics by substring, acts by regex, memory by shared words, claims by keyword proximity.
- One fact computed in several places (first visit; name known versus met; mood versus stance versus reputation).
- A one-directional social model: only the NPC's view of the PC exists, so an NPC could not betray, lie to or wrong the PC.
- Silent, recency-biased loss: recency windows before relevance, whole-key trims, undated "recent" lines.
- Single-scalar cliff gates: trust ≥ 2 opened secrets, felt anger ≥ 45 refused everything.
Details in C.

**3. Why did existing tests fail to expose them?** (A)
- 17 Round 5 assertions took their expected value from the code under test; about 35 tests wrote state directly instead of events.
- 17 of the 30 mutation survivors were one-line breaks at a joint (a contract field, the narrator view, a validator call). Units were tested, wiring was not.
- Fixtures had one NPC, so wrong-NPC mutants survived.
- The scenario harness printed "0 failed" while 50 of 78 named checks were never evaluated.
- The scripted narrator renders only the plan's act, so contradictions inside the contract were invisible offline.
- Every corpus was written by the person writing the rule. Details in H.

**4. Which fixes address symptoms rather than causes?** (A)
Round 5: NPC-02 hid an NPC's own lines instead of rendering them in its voice; NPC-19 fixed one of two "first visit" sources; ARC-10 only moved `avoid` in the trim order; NPC-11's forgive branch read the wrong side; DLG-03 keyed only topicless questions; WLD5-07/08/09 were closed on "list non-empty / key exists"; PRS-12 raised fragile keyword detectors to `block`. See B.
Round 6 itself: the first threat, insult, death-claim and memory-question fixes passed their own corpora and failed fresh text (threats 1/10 fresh, deaths 2/9 fresh, insult false positives 7/12). The review caught this; RF2 replaced word lists with clause structure, which generalised better but not fully (section 4).

**5. Which fixes damage other systems?** (A)
- RV6-01 (P1): the Round 5 will screen blocked Round 6's new rest acts. Every eat, drink, pray or wash turn made 3 calls and shipped the template. Calls per turn 0.78 → 1.16 on 532 ordinary-life turns, 105 three-call turns. Fixed in RF2: 0.76, 0 three-call turns.
- RV6-10: belief-first answers plus belief revision in the wrong order described a man as drowned while he stood in the room. Fixed in RF1.
- RV6-12: name masking produced "The steward is the steward". Fixed in RF1.
- RV6-07: the new claim grammar blocked "breaks into a smile". Fixed in RF2.
- RV6-02/03: memory answers accepted false premises and quoted the PC's own question back. Fixed in RF1.
- Observed for this report (one repro, not yet filed): unquoted player remarks still route to an attempt (CNV-05, open), and one now reaches R6E's rest acts: "I don't suppose you could spare a bite to eat." makes the PC buy and eat a meal for 2 copper.
- RF1's own premise matcher then over-corrected: sealed real-event recognition fell from 11/20 to 3/20 while false premises fell from 4/20 to 1/20. RF1b brought false premises to 0/20; strict recognition stayed 3/20 (7/20 lenient).

**6. Are characters mechanically distinct but conversationally similar?** (A for the engine; B unmeasured)
At the baseline no trait changed any of 16 probe acts; personality reached the narrator only as a voice card. Round 6 made acts depend on temperament (willingness, patience, expression styles: a timid NPC placates where a brave one warns; day patience ranges 3 to 18 questions across 86 NPCs). But the plan layer is still a closed act set with fixed `say` strings, 18 voice example frames, and voice cards that change only with a change of trade over 30 years. At the plan level, NPCs remain conversationally similar by construction. Whether the model makes them sound like different people is unmeasured.

**7. Does the engine give enough meaningful information for excellent narration?** (A)
Better than at the baseline, still incomplete. Added: what the NPC itself did to the PC (betrayal, lies, apologies), kinship ("her late husband"), belief-first answers about people, dated conversation windows, value-ordered trimming, political news on return, fixtures and shelter. Still missing: why something happened, whether it was forgiven, whether the NPC feels justified, and what the NPC wants from the PC (the `want` field is generic, not about the PC).

**8. Can the narrator portray complicated human behaviour without generic formulas?** (A for inputs; B unmeasured)
The inputs are less formulaic: emotion now has several expression styles chosen by temperament, mixed states (loyal but resentful) reach the decision, apologies soften once per day instead of erasing a grudge in three lines. Still formula: one act per turn from a closed set, no mind change by reasons (CNV-12, DESIGN), no silence the player or NPC can choose (LIT-13), relationships saturate within about 100 game days (HUM-05). The prose itself is unmeasured.

**9. Do validators reject good writing or permit bad writing?** (A, hand-written probes)
Both, at the baseline: 31% of figurative death sentences and 12% of figurative injury sentences were treated as claims, 45% blocked; 95% of indirect genuine claims passed; 42% of valid natural passages bought a repair call. After R6D and RF2: figurative blocks 0/153; natural passages needing a call 2/24; review fresh deaths 9/9; sealed held-out death/injury recall 0.73 at precision 1.00 and 0 false positives; will boundary recall 0.90 with 3% false positives. Still: euphemisms ("the fever takes him"), time and weather words are keyword-narrow (VAL-17 not done), and policy blocks "You glance at" and "You hesitate". Rates on live prose are unknown.

**10. Will the system remain compelling after thousands of interactions?** (A for the engine; B and C unmeasured)
Not from the engine's side. In a 10,000-turn social run, distinct (act, say) pairs reached only 160, and 96% of plan lines exactly repeat an earlier one. Relationship state at 6,000 turns was byte-identical to 3,000 turns apart from a count. Voice cards never change with age, marriage or grief. Hooks were fixed (297 of 300 turns carried the same hook; now 16 of 300), but a single place offers about 4 distinct hooks in 300 turns. All long-term variety must come from the model. That is untested.

**11. How can improvement be established objectively?**
Round 6 built four instruments that do not depend on the author's own examples:
- sealed held-out corpora, run once, never shown to implementers;
- negative controls that a gamed "improvement" must fail (10 now; one, fluent noise substitution, still passes);
- mutation testing with a loud failure on stale mutants;
- scenario statuses computed from authoritative state, each fixture checked against a no-fixture control.
For layers B and C: a paired live run at baseline and final code with recorded settings and several samples, then a blind human rating with calibrated agreement (PROTOCOL.md). See K.

**12. What failures have we not yet imagined?** (hypotheses, not findings)
- A model given "gives the steward's name" with no name may invent one (RF1's own warning).
- Contract instructions in data ("answers from what an innkeeper here would know") may become catchphrases.
- RF1b counts a kept promise, including a repaid debt, as earned trust for secrets. Round 4 had to stop a borrow-and-repay loop farming friendship; a small loan repaid on time may now farm confidences. Untested.
- NPC-to-NPC speech, when added, opens the latent secret bypass class (RV6-21 is gated now, but every new reveal path needs the same gate).
- Long campaigns past the 200-event recall window per entity have never run on this build.
- Moving interpretation into the model (section 6) moves a new risk there: injection through player text into the act choice. Code must keep verifying every choice.

## 4. The held-out result and what it means

Sealed corpora by an independent writer: threats 120, insults 90, death/injury 100, will boundary 80, false-premise memory 40, secret gate 20. Precision / recall / false-positive rate:

| Check | Base 12960bb | After R6 batches 87eeaad | After RF1 | After RF2 | Final 65b6023 (RF1b) |
|---|---|---|---|---|---|
| Threats | 0.40 / 0.03 / 0.06 | 0.86 / 0.17 / 0.04 | same | 0.87 / 0.29 / 0.06 | 0.87 / 0.29 / 0.06 |
| Insults | 0.35 / 0.25 / 0.45 | 0.86 / 0.30 / 0.05 | same | 0.91 / 0.25 / 0.02 | 0.91 / 0.25 / 0.02 |
| Death/injury claims | 0.55 / 0.40 / 0.22 | 1.00 / 0.55 / 0.00 | same | 1.00 / 0.73 / 0.00 | 1.00 / 0.73 / 0.00 |
| Will boundary | 1.00 / 0.73 / 0.00 | 0.97 / 0.85 / 0.03 | same | 0.97 / 0.90 / 0.03 | 0.97 / 0.90 / 0.03 |
| False premises accepted | 1/20 | 4/20 | 1/20 | 1/20 | 0/20 |
| Real events recognised (strict: "remembers:") | 7/20 | 11/20 | 3/20 | 3/20 | 3/20 |
| Real events recognised (lenient: also "recalls what the PC said") | — | — | — | — | 7/20 |
| Secret gate: must-hold revealed | 8/14 | 6/14 | 6/14 | 5/14 | 5/14 |

Final breakdown of the 20 real-event memory questions: 3 strict "remembers"; 4 "recalls what the PC said"; 5 small talk (not recognised as a memory question); 5 "does not remember"; 3 other.

Implementers' own development splits reported far higher numbers (threats 8/10, real memories 30/30, 15/15, 9/10, insults 4/5).

**Conclusion.** Rule-based interpretation of free-form player language overfits to whoever wrote the examples, and on sealed text it reaches roughly 25-40% recall. Precision is high (0.87-1.00), so the failure mode is safe: an NPC fails to react, rather than reacting to something never said. The structural checks generalise well: death/injury claims and the will boundary. The secret gate still reveals 5 of 14 secrets it should hold. The recommended architecture ("model interprets, code verifies") is a DESIGN item that needs approved live-model spend to evaluate (K, section 6).

## 5. Highest-impact problems that remain

| # | Problem | Evidence | Player impact |
|---|---|---|---|
| 1 | No live-model or human evidence at all | none | Every quality claim about prose is open |
| 2 | NPCs miss threats and insults on fresh phrasing (recall 0.29, 0.25) | A, sealed | Hostility often gets a neutral answer |
| 3 | NPCs fail to recognise real shared history (3/20 strict, 7/20 lenient) | A, sealed | "Does not remember" a real loan or quarrel |
| 4 | Secret gate reveals 5/14 must-hold secrets | A, sealed | Mysteries and confidences leak under pressure |
| 5 | Unquoted remarks become attempts (8 of 12 at `65b6023`); one buys and eats a meal | A | Ordinary talk without quote marks fails visibly, and can spend the PC's money |
| 6 | Plan vocabulary and relationship state saturate | A, 10,000 turns | Long play risks sameness unless the model compensates |
| 7 | 8 scenarios need mechanics that do not exist (companion, household, spouse, oath, exhaustion) | A | Whole kinds of human story cannot be built |

Ordered remaining work: L, section 4.

## 6. Next priorities

1. **Approve and run the live-model evaluation** (K). Without it, layers B and C stay empty.
2. **Run the "model interprets, code verifies" experiment** (K, section 6) with the sealed corpora as its acceptance test. Stop adding rules for free player language; their measured ceiling is low.
3. **Stop unquoted remarks becoming attempts** (CNV-05), including the path by which a remark buys and eats a meal. Small, offline, frequent in play.
4. **Close the secret-gate gap** on the sealed set with a held-out check, not with new phrases.
5. **Decide the DESIGN items** that set what characters can do (mind change by reasons, ordinary talk as a bond input, silence, companions and households).
6. **Before any claim of long-term quality**, run a long campaign on the current build and measure plan and voice saturation with model prose (J).

## 7. The central question

*If a player spends thousands of hours in this world, will they experience a convincing society of distinct individuals with meaningful histories, or will they eventually recognise the same AI-generated personalities, conversations, reactions and story patterns behind different names?*

**The current evidence cannot settle it.** What it can say:
- The engine's own contribution leans toward recognition. Over 10,000 turns the plan layer produced 160 distinct (act, say) pairs, voice anchors come from 18 frames, relationship state stops changing after about 100 game days, voices do not age, and there is one listener per line. If the model only paraphrases what it is given, a long-time player will see the pattern.
- The engine now carries more individual material than before: who wronged whom, beliefs that can be wrong, temperament-driven refusal and patience, dated history. If the model uses it, characters have real grounds to differ.
- Whether they do differ on the page, and whether a reader stops noticing the machinery, is layer B and C. No data exists.

**What would settle it:**
1. A long live run on the current build: at least 8 NPCs, at least 500 exchanges with one of them, several samples, recorded settings.
2. A blind attribution test on that output: raters match unlabelled lines to NPCs. Pre-register the threshold (for example, accuracy well above chance at 100 exchanges and still above it at 500).
3. A blind "same personality?" test: pairs of excerpts from different NPCs in similar situations; raters say whether one character wrote both. A rising "same" rate over campaign length is the failure the question describes.
4. The same measurements on the plan layer, to separate what the engine repeats from what the model repeats.
5. Human players over many sessions, reporting what broke immersion and whether they want to continue (layer C).
