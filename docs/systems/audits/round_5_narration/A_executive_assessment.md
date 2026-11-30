# A. Round 5 audit: executive narrative assessment

Scope: narration, dialogue, NPC behaviour and the sense of place. Not covered: the engine core, which Round 4 audited.
Pre-audit code: `a2397ec`. Reviewed state: `47b66c2` (the five batches and the integration pass), then the review fixes in `341807c`.

**Evidence rule.** Every number in this round comes from code, tests, or an offline run with the scripted narrator (layer A). No live model was called. No human rated any text. Nothing here measures how good the prose is. See H.

Evidence types used below:
- **MECHANICAL**: code or an offline run proves it.
- **MODEL**: needs a live model to confirm.
- **HUMAN**: needs a human reader.

## 1. What was done

| Stage | Result |
| --- | --- |
| Specialist audits | 5 auditors, read-only, each reproducing every finding with a script. **109 findings.** |
| Fixes | 5 batches (B1-B5) in isolated worktrees, then one integration pass (`c55b6b5`). |
| Independent review | 1 reviewer who wrote none of the code. Re-ran the auditors' repros, 75 P1/P2 findings, against old and new code. Found 22 new findings (RV5-01..22). |
| Review fixes | `341807c`, with 23 new tests. |
| Evaluation tools | Built and tested offline (F). Never run against a model. |

Findings by auditor:

| Auditor | Area | Findings |
| --- | --- | --- |
| PRS | Literary narration | 18 |
| DLG | Dialogue | 22 |
| NPC | NPC psychology and memory | 22 |
| WLD5 | Environment and worldbuilding | 20 |
| ARC | Pacing, originality, narrative architecture | 27 |

## 2. Overall narrative architecture

The architecture is sound and the audit did not change it:
- Code decides what happens. Events are the only source of change.
- Code writes a contract: beats, facts, speech plans, a scene card.
- The narrator turns the contract into words. It writes no canon.
- Validators check the words against the contract. Repairs and regeneration are the last resort.

The audit found the weakness at the **seams**, not in the model-facing core:
- The contract fed the narrator thin or wrong material: a place card of name plus tags, a speech plan of "I am the innkeeper at X", memories with inverted viewpoint.
- Validators worked on words, not on claims. They blocked good prose and passed invented facts.
- The prompt carried about 55 directives, 20 of them only in the prompt, 6 in conflict.

So Round 5 mostly moved work out of the prompt into code: better contract data, claim-based validation, a shorter prompt.

## 3. Strengths and weaknesses found

Strengths (MECHANICAL):
- No hidden canon reaches the narrator. Reviewer check of six channels found leaks only where listed in section 5.
- Off-screen life really runs (agendas, courtships, deaths, births) at no model cost and replays. The weakness was presentation.
- Speech content is chosen by code. No unprompted backstory, no quest-pushing.
- Trait vectors, relationship axes and affect all exist as real inputs.

Weaknesses at audit time (MECHANICAL unless noted):

| Area | Weakness |
| --- | --- |
| Player input | "hello", "thanks", "how are you" went to the referee and came back as "You hello. The attempt comes to nothing." (PRS-01, DLG-01) |
| Dialogue | Nine different questions got "I am the innkeeper at X" (DLG-04). Three distinct questions made the NPC walk away (DLG-03). |
| Voice | Voice cards were label-deep. Same input, same line for every NPC (DLG-09). |
| Memory | NPCs remembered chatter, not gifts. Their own lines came back as "you said" (NPC-01, NPC-02). |
| Place | A marsh city and a mountain village read identically (WLD5-02). No season, weekday or festival reached the narrator (WLD5-04). |
| Returns | After 40 days, 5 years or 50 years, "since last visit" was empty (NPC-07, WLD5-07, ARC-03). |
| Validators | 19 of 20 ordinary time/weather sentences blocked (PRS-04). Volition screen blocked 41 of 65 involuntary sentences (PRS-05). 13 of 14 deliberately AI-patterned scenes passed (PRS-07). |
| Prompt | 845 words, 4,945 characters. Context boilerplate in 9,676 of 10,000 turns (ARC-02). |

## 4. Quality of current writing

**Unknown.** The scripted narrator never writes real prose. Offline transcripts show template and contract text only.

What can be said:
- The text the **code** writes (runner lines, templates, speech `say` strings, place card, reference sheet) is now cleaner and more varied. Examples in C.
- What the **model** will write from this richer contract has not been observed. Whether it writes better, worse, or the same prose is open.

## 5. Major design problems that remain

| Problem | Where | Type |
| --- | --- | --- |
| Four P2 findings not fixed: `look at X` is a fixed template (PRS-02); trait expression in plans is thin (NPC-13); non-major NPCs have no psychology (NPC-16); the tic and gesture pools are unchanged (ARC-23). | B | MECHANICAL |
| 24 of 75 P1/P2 findings were only partly fixed at review. The review fixes closed the gaps the reviewer named, but did not re-review them. | B, G | MECHANICAL |
| Partial-credit coverage in claim validators: time and weather claims are caught 5/15 and 5/13 (RV5-10, not fixed). | G | MECHANICAL |
| One grievance can appear up to five times in one request (RV5-15, not fixed). | G | MECHANICAL; effect MODEL |
| Secret detector by question (RV5-13): "are you hiding something?" still finds every holder. | B | DECISION |
| Culture is still one per campaign (WLD5-14). Prices and attitudes do not change after a deed (WLD5-12). | B | DECISION |
| Instructions moved into contract data (about 6 imperative strings, and a shared pool of 18 example lines per NPC voice). They may become catchphrases. | G | MODEL, HUMAN |

## 6. Unimplemented capabilities

- Humour and everyday awkwardness (PRS-17): a design decision, not built.
- NPC-initiated conversation purposes (DLG-21), voice development over time (DLG-19): not built.
- Combat encounter state (PRS-11): wound site and severity reach the narrator, but outcomes are still three canned beats.
- Differentiated cultures per region, festivals beyond a calendar line (WLD5-14).
- Medium-term model of the player's preferred style (ARC-27): a decision.

## 7. High-impact recommendations

In order:
1. **Run the live-model baseline** (F, section 6) on the prepared scenarios, with the same contract at old and new code. It is the only way to learn whether the Round 5 changes help the prose.
2. **Run the blind human rating** (F, `PROTOCOL.md`) on voice separability, relationship legibility and place distinctness. These three are the claims most likely to be wrong.
3. **Close RV5-10 and RV5-15** (time/weather coverage, grievance duplication) before the live run, so the model is not scored on known gaps.
4. **Decide RV5-13, WLD5-12, WLD5-14, ARC-15 and ARC-27** (see B). They set what the writing is allowed to do.
5. **Re-run the reviewer's corpora** after any change to `prose.py`, `speech.py`, `geography.py` or `narration.json`. The regression in RV5-01 (a P1) came from a fix that removed false positives and lost true positives.
6. **Read the Round 6 report** for issues found in Round 5 fixes since this audit.

## 8. What can be verified, and how

| Question | Evidence | Status |
| --- | --- | --- |
| Does old state replay identically? | MECHANICAL | **Yes.** No replay rule or code file changed in Round 5. A 55-turn campaign built at `a2397ec` opened, replayed and played on at the new code (state hash matched). |
| Is the prompt smaller? | MECHANICAL | Yes. 845 to 446 words. Request p50 7,386 to 5,059 characters. |
| Do the validators catch what they should? | MECHANICAL (hand-written corpora) | Measured on 210 sentences in 9 validators. Corpora are small and hand-written. |
| Does the player's natural input reach dialogue? | MECHANICAL | Yes for greetings, thanks, questions, and (after review fixes) interjections. |
| Do places differ? | MECHANICAL | The card now carries landscape, materials, features, season, weekday, footfall. Whether the model uses them well: MODEL. |
| Do NPCs sound different? | MODEL, HUMAN | Not measurable offline. The offline separability measure fell (0.211 to 0.109) mostly because of `dont_know` answers; after the review fix the share fell from 39.1% to 11.7%, and separability was not re-measured. |
| Is the prose good? | MODEL, HUMAN | **Not measured.** |

## 9. What requires actual inference

- Whether voice profiles, `want`, `subtext`, `end_on` and the memory lines produce distinct, restrained speech.
- Whether the shorter prompt keeps rules the model used to follow.
- Whether the place card produces specific description without repetition across revisits.
- Whether the new claim validators block at an acceptable rate on real output.
- Cost and latency per turn with the new context.

## 10. What requires human judgement

- Naturalness, humour, restraint, emotional realism.
- "Can you tell the relationship without the label?" and "which NPC is this?"
- Place distinctness with names stripped.
- Whether closings, gestures and similes feel repeated over a long campaign.
- Whether the example voice lines read as catchphrases.

## 11. Verdict in one paragraph

The mechanical work is mostly done and checked: the contract is richer, the prompt is half the size, places and returns carry real data, and the worst validator regression was found and fixed. The literary result is **unmeasured**. Round 5 raised the odds of better writing; it did not show it. The next step is the live-model run and the human rating, both prepared in F and not yet run.
