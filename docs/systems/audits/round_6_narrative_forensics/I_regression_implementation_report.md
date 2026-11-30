# I. Regression and implementation report

Baseline `12960bb`. Final `65b6023`. Evidence layer A throughout: tests, offline runs with the scripted narrator, hand-written probes. No model call was made and no key was used by any batch, the review or this report.

## 1. Process

1. Baseline frozen (`r6/BASELINE.md`): `12960bb`, SEMANTICS 4, 1,029 tests.
2. Eight read-only audits; every finding reproduced by a script or a code trace (132 findings, 30 surviving mutants).
3. Six fix batches in isolated worktrees, with explicit file ownership. Each wrote a failing regression first, then the fix, then adjacent-behaviour tests (at least 2-3 materially different variations), then ran the full suite.
4. Merges onto the integration branch, then one integration pass (INT).
5. Independent review (REVIEW6) by an agent who wrote none of the code, at `87eeaad` against `12960bb`.
6. Review fixes: RF1 and RF2 in parallel worktrees, merged; then RF1b.
7. Sealed held-out evaluation after each milestone.

Rules every batch followed: no phrase-ban lists; `STATIC_SYSTEM` not grown (still 446 words); no new model call, narrator pass or psychological variable; replay inputs untouched unless gated.

## 2. Commits

| Commit | What |
| --- | --- |
| `341807c` | Round 5 review fixes (RV5-01..19), predates Round 6 work, sits inside the range |
| `79fa853` | R6C interpretation |
| `d9c568d`, merge `c80e3a8` | R6E context, visits, world grounding, hooks |
| `0503010`, `2586079`, `13e3d17`, `15afea3`, `6d9212f`, `772c6a9`, `2b2d32e` | F: mutation harness, fixtures and wiring tests, scenario honesty, gaming guards, oracle siblings |
| `879db0e`, merge `d70437d` | R6B willingness, patience, stance |
| `01b6a86`, merge `058d359`, merge `6bd425a` | R6A answers, integrated with R6B, R6C, R6E |
| `49748fb`, merge `130104c` | R6D validators |
| merge `51d1dad` | F merged |
| `7e49b4e` | Round 5 deliverables A-H (documentation) |
| `f3d60ca`, merge `87eeaad` | INT integration (reviewed state) |
| `4cfb178` | RF1 |
| `bf6b6e1`, merge `6489876` | RF2 |
| `dbf4285`, merge `12d5d80`, `65b6023` | RF1b, merged with RF2 |

## 3. Batches and root-cause records

Each fixed finding has a full record (symptom, cause, why tests missed it, fix, tests, adjacent tests, remaining uncertainty, evidence layer) in the batch's fix file. The essentials:

### R6A: NPCs answer from what they know, remember and believe (46 tests, 41 fail on base)

| ID | Cause | Why tests missed it | Fix | Key test |
| --- | --- | --- | --- | --- |
| PIPE-01 (P1) | The plan answered memory and topicless questions by word overlap and never read the `remembers` beside it | No test asked a true premise in other words | Answer content selected by event identity (kind, act, parties, claim) | `test_pipe01_unpaid_loan_is_remembered_by_event` |
| PIPE-02, PIPE-03 read side | No NPC-side state for its own wrongs | The forgive test asserted the act label, not who forgives whom | `portrait.wronged`; forgiveness reads the NPC's wrong | `test_pipe02_forgiving_a_betrayer_is_about_their_wrong` |
| PIPE-04 | NPC's own lines excluded from its recall (Round 5 NPC-02) | NPC-02 tests checked only that the PC was not credited | Own lines kept with attribution | `test_pipe04_the_npc_recalls_its_own_lie` |
| PIPE-07 | 200-event recency window applied before traces | Short fixtures | Held memories added to candidates | (gift at 150 days) |
| HUM-15 | Exact-token matching | Exact-word tests | Stems, "did I tell you" | `test_hum15_stemmed_memory_and_did_i_tell_you` |
| CRED-02, PIPE-13 | Relation words not resolved against kin | No kin in fixtures | Kin fields resolve "her husband" | `test_cred02_widow_answers_about_her_husband` |
| CNV-08, PIPE-05 | 8-line count window; undated old lines | Tests inside 6-8 lines | Time-and-place conversation window | `test_cnv08_first_question_of_a_long_conversation` |
| CNV-09, CNV-10 | Entity-only loop key; one gender-blind referent | Tests used questions on different topics | Key by question kind; 3 referents with pronoun fit | `test_cnv09_*` |
| CNV-24, CNV-25 (P1) | Answers from canon; no belief maintenance | No belief fixtures | Belief first; `witness_alive` retires false beliefs on sight | `test_cnv24_*`, `test_cnv25_*` |
| LIT-04, LIT-05 | Plan text carried unmet names and emotion labels | Rules and data written in different places | Masking; conduct wording | `test_lit04_*` |

### R6B: willingness, patience and one stance (37 tests, 26 fail on base)

HUM-01, HUM-02, HUM-03, HUM-04, HUM-08, HUM-09, HUM-11, HUM-12, PIPE-08, CNV-07, CNV-11 and LIT-06, recorded in D §3. New module `willing.py`, read-side only: no stored state, no draw-order change. LIT-06 is the round's only replay change (section 6). Not done (DESIGN): signed values inside `psychology.decide`; a light psychology for non-major NPCs; a timid NPC yielding under real leverage.

### R6C: interpreting the player as a guess (157 collected tests)

| ID | Cause | Fix |
| --- | --- | --- |
| CNV-04 (P1) | The insult regex was also the stored act; no addressee test | Addressed-insult reading; low-confidence readings stored as statements |
| CNV-02, HUM-10, CRED-06 | Six literal threat phrases | Wider threat reading, veiled threats routed to the secret scorer (later replaced by RF2) |
| CNV-13 | No probe lists for debt or fear secrets | Kinds completed |
| CNV-03 | Loc last-word, speaker name, bare "how much" hijacked topics | Narrower alias rules |
| CRED-04 | "good to see you" classified as farewell | Greeting pattern |
| CRED-07 (P1) | Courtesy gestures rolled dice and granted progress | `gesture` verb: no events, no roll |
| HUM-18 | Paraphrases split | Paraphrase corpus |

Own metrics: threat precision/recall 0.625/0.25 → 1.0/1.0; insult 0.588/1.0 → 1.0/1.0 on its corpora. The review measured fresh threats at 1/10. See section 8.

### R6D: validators judge assertions, not words (42 tests, 41 fail on base)

VAL-01..12 (except 13-17), LIT-02, LIT-07, LIT-14 weight. Claims as predicates with subject, modality and attribution; one amount parser; testimony check on NPC speech; refusal-versus-agreement; rarity-weighted secret matching; drift and mild overlength as notes; code-owned facts fixed in code; repair notes quote the trigger; drop one flagged sentence before regenerating; "last words" ending; talk length by act and moment. Results in G §2. Not done: VAL-13 interiority, VAL-14 will-screen subject model, VAL-15 restatement, VAL-16, VAL-17.

### R6E: context budget, visits, world grounding, hooks (45 tests, 37 fail on base)

PIPE-06 (value-ordered trim), PIPE-05, ENV-01/11/CRED-08 (visits), ENV-05 (news on return), LIT-01 (offered hooks), ENV-04 (indoor/outdoor), ENV-03 (crowd, privacy, darkness), ENV-02 (fixtures), ENV-10, ENV-08 (rest acts), ENV-06 (shortage). Recorded in E §2. Not done: room graph (ENV-12), ENV-09.

### F: test credibility

Mutation-killing wiring tests (37), scenario harness honesty (38), gaming guards with nine negative controls (32), independent-oracle siblings (13), fixture library wired to 11 scenarios. Recorded in H.

## 4. Integration

R6A merged last of the engine batches and absorbed three rulings:
- R6B's gating wins, R6A's content wins. Every R6A dont_know uses `speech._dont_know_reason`.
- R6B's patience was calibrated on 8 lines; fed the full window, an innkeeper left 7 lines into a 17-line replay. R6A kept the 8-line window for patience and flagged recalibration.
- R6C's secret scorer read "what are you afraid of?" as probing a fear secret. Ruling: a fear word alone, or a secret kind the PC owns ("my debt"), does not probe.
Foreign tests changed with one-line comments: three (R6B, R6E, R6C). Suite after the merge: 1,347.

**INT** (`f3d60ca`, 62 tests, 31 fail on the merged head):
- Patience and heat read the whole conversation; recalibrated (neutral 11, surly 2, sociable and warm 17); `leave_reason` added as telemetry.
- VAL-07 remainder: a custom explained in speech is staged only when the shown text carries it.
- "the you" in rendered memory; "you are useless" as an insult; weather nouns; prices in negated or conditional clauses; geography figures; a creditor raises an overdue debt at the start of a sitting.
- Suite: 1,571.

## 5. Independent review (REVIEW6, `87eeaad`)

25 findings: P0 0, P1 1, P2 14 (13 engine, 1 tool), P3 8, DESIGN 2. Regressions against `12960bb`: RV6-02, -03, -07, -12, -16, -22, plus cross-batch RV6-01 and RV6-10. Verdict: **real progress, not closable as is.** Required before any live evaluation: RV6-01, -02/-03, -07, -10, -12, -04/-05 with a held-out threat corpus, -19.

| ID | Class | Problem | Fixed in |
| --- | --- | --- | --- |
| RV6-01 | **P1** | Will screen blocked rest acts: every eat/drink/pray/wash turn made 3 calls and shipped the template | RF2 |
| RV6-02 | P2 Reg | False premises accepted by memory answers | RF1, RF1b |
| RV6-03 | P2 Reg | The PC's own question returned as the memory | RF1 |
| RV6-04 | P2 | Threat framings and threat-then-ask opened secrets | RF1 (sitting gate), RF2 (reader) |
| RV6-05 | P2 | Fresh threats 1/10 | RF2 |
| RV6-06 | P2 | 7/12 fresh non-insults read as insults, 6 stored | RF2 |
| RV6-07 | P2 Reg | "breaks into a smile" blocked as injury | RF2 |
| RV6-08 | P2 | Fresh death claims 2/9; injury recall fell | RF2 |
| RV6-09 | P2 | Testimony checked only present people | RF2 |
| RV6-10 | P2 | Present man described as drowned | RF1 |
| RV6-11 | P3 | A visit retired a true departure | RF2 |
| RV6-12 | P2 Reg | "The steward is the steward" | RF1 |
| RV6-13 | P2 | Gossip framed as betrayal; unseen tell stated as fact | RF1 |
| RV6-14 | P2 | Patience holes | RF1 |
| RV6-15 | P2 | Personal questions shared one loop key | RF1 |
| RV6-16 | P3 Reg | Carried moves dropped | RF1 |
| RV6-17 | P3 | Purchases repaid debts | RF1 |
| RV6-18 | P3 | "You sit quietly and lets the time go by" | RF2 |
| RV6-19 | P2 tool | Word-shuffled text passed `improved()` | RF2 (fluent-noise control still passes) |
| RV6-20 | P3 tool | Stale mutants passed silently | RF2 (exit 2) |
| RV6-21 | P3 latent | Memory answers bypassed secret gates | RF1 |
| RV6-22 | P3 | Perfect tense and body-part subjects escaped the will screen | RF2 (perfect tense); body-part subjects open |
| RV6-23 | DESIGN | Gifts buy secrets | RF1b: decided "gifts do not buy secrets" |
| RV6-24 | P3 | "the gate warden" read as the place | RF1 |
| RV6-25 | DESIGN | Dead or unexercised machinery | RF1 removed `Stance.reasons` and `night_roles`; RF2 replaced phrase lists with meaning classes; about 30 hand weights remain uncalibrated |

## 6. Compatibility and replay

| Check | Result |
| --- | --- |
| SEMANTICS | 4 → 5, **for the LIT-06 apology gating only** (`APOLOGY_SEMANTICS = 5`). Apologies stamped 5 or later soften once per `apology_window_minutes` (1,440); older events take no branch and write no key |
| REPLAY_CODE diff `12960bb..65b6023` | `affect.py` (the gated apology branch) and `project.py` (constants). RF1, RF1b and RF2 touched no replay file |
| REPLAY_RULES diff | One key, `affect.json` `apology_window_minutes`, read only in the gated branch |
| Golden guards | `runtime/tests/golden` unchanged; `test_golden_replay_guard` and the rich-stream guard pass |
| Old campaign at new code | A campaign built at `12960bb` (400 events, 125 turns, apology and insult lines stamped 4) opened at `65b6023`: opened state `3ab062a05eb6821c` = replayed state `3ab062a05eb6821c`, **identical** to its state at the baseline. Played 11 more inputs; replay still matches. Re-run for this report with the review's `replay_check.py` |
| `rules_version` | be3a7cffa857 → f0a3b4eeaeeb, as expected from the bump: checkpoints rebuild on load |
| `presentation_version` | 3d05a25e537e → 0e975c6f062d (speech, narration, recall rule text changed). Presentation is versioned per scene, not replayed |
| Full suite | **1,861 passed** at `65b6023` (5 min 7 s) |

Existing tests changed because they encoded a defect, each with a one-line comment: four in `test_round5_b2_conversation.py` (R6A); `test_p02_speech` and `test_p12_knowledge` secret tests set affection (R6B); `test_p06_emotion` nudge and fear branches (R6B); M20 tests rewritten to the loop breaker's intent (INT); two innkeeper patience tests moved to a stallholder (RF1); `test_pipe03_portrait_reads_what_the_npc_did` to the subtext wording (RF1); two "earned trust" tests now stage a kept promise (RF1b); one JSON-self-comparison line and one `min_lines` argument in `test_round5_eval_tools.py` (F).

## 7. Before and after (scripted narrator, layer A)

From REVIEW6 §5 and RF2. Same inputs at both trees; life runs diverge after the first differing response, so distributions compare, single turns do not.

| Metric | Base `12960bb` | `87eeaad` | Final |
| --- | --- | --- | --- |
| dont_know rate, 3×30 conversations | 42.2% | 6.7% | 6.7% (RF1) |
| dont_know rate, 532-turn ordinary life | 11.6% | 7.0% | 7.0% (RF1) |
| Model calls per turn, ordinary life | 0.78 | **1.16** (RV6-01) | **0.76** (RF2) |
| Turns with 3 calls, ordinary life | 0 | **105** | **0** |
| Model calls per turn, conversations | 1.03 | 1.00 | 1.00 |
| Word target distinct values (conv / life) | 7 / 10 | 11 / 19 | — |
| User-message tokens p95 (conv) | 540 | 580 | — |
| Turns trimmed by budget (conv) | 14 | 0 | — |
| Engine latency p50 / p95, life (ms) | 15.7 / 44.8 | 15.1 / 42.8 | 18.4 / 54 (RF1) |

The latency rise at RF1 is in-process: the sitting-wide threat re-read, a second `witness_alive`, and the deeper memory packet.

## 8. The overfitting lesson

The most important result of the round is not a fix. It is a measurement of how fixes generalise.

1. Each batch wrote rules from examples and tested them on examples written by the same hand. They passed (R6C: threats 1.0/1.0; RF1b dev sets 30/30, 15/15, 9/10).
2. The review wrote fresh probes: threats 1/10, deaths 2/9, insult false positives 7/12. Some fixes matched only their examples.
3. RF2 changed method: word lists replaced by clause structure and argument roles, each split written before the code, a final split run once. Its internal held-out numbers were lower and more honest (threats 8/10 final split).
4. The sealed corpora, written by an agent who saw no test corpora, were lower again: threats 0.29 recall, insults 0.25, real shared events 3/20 strict.
5. Tightening one side moved the other: RF1's stricter premises cut false premises (4/20 → 1/20) and real recognition (11/20 → 3/20) together.

Lessons:
- Evidence a fix generalises comes only from text its authors did not write. Keep the sealed corpora sealed and run them once per milestone.
- Structural checks over engine text generalise (death/injury precision 1.00 and recall 0.73; will boundary recall 0.90). Rules over free player language do not, at any effort tried here.
- The failure is safe: high precision means NPCs miss reactions rather than invent them. That is why the next step is an experiment in which the model reads player text and code verifies its choice (K §6), not more rules.
- Cross-batch defects (RV6-01, -10, -12) were found by played-turn metrics and probes on the merged build, never by per-batch tests. Keep a played-turn metric run (calls per turn, act mix, leave reasons) in every integration.
