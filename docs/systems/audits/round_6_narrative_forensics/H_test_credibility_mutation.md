# H. Test credibility and mutation results

Sources: CRED audit (Audits 01, 03, 39), MUT audit (Audit 02), fix batch F, RF2 (RV6-19, RV6-20), REVIEW6 §7, sealed held-out aggregates, an offline scenario run at `65b6023`. Evidence layer A throughout.

**A passing suite is not evidence of narrative quality.** 1,861 tests pass at `65b6023`. They show that the engine does what its code says, on the inputs the tests use.

## 1. What was wrong with the tests (baseline)

| ID | Class | Problem | Fix |
| --- | --- | --- | --- |
| CRED-01 | P1 (test) | 40 scenarios printed "0 failed", exit 0. Of 78 named checks only 28 could fail; `narration_wrote_no_events` (33 slots) was never evaluated; preconditions were a hand-set flag | F: preconditions, interaction and contract checks run on authoritative state; unknown check names fail loudly; exit 1 on any FAILED |
| CRED-03 | P2 | A valid fixture gave byte-identical scripted prose to the no-fixture run | F: contracts saved per turn; each fixture run checked against a no-fixture control |
| CRED-12 | P2 | At least 17 Round 5 assertions took the expected value from the code under test or from state the test wrote; about 35 direct writes to state skipped `project.apply` | F: 13 independent-oracle siblings (counts and stages from `project.replay(store.events())`, rule files read as JSON) |
| CRED-10, 11 | P2 (tool) | `analysis.py` rewarded removing description, accents, padding, refusals, synonym swaps | F, RF2: guards and 10 negative controls (G §4) |
| CRED-13 | P3 | Voice separability flagged 3 clearly different voices at 5 lines | Minimum 10 lines |

## 2. Mutation testing

Harness: `benchmarks/narration_eval/mutation/mutate.py`, mutants applied to a copy of the tree, never the worktree. Crash kills were discarded and redone.

**Result at the baseline: 112 mutants, 82 killed, 30 survived.**

Why the 30 survived:

| Class | Meaning | Examples |
| --- | --- | --- |
| WIRE (about 17) | The unit is tested; the call site is not | `_validate` stops calling `check_structure`, `check_leaks`, `check_plans`, `SP.check_lines`, `invented_names`, `V.check`; `speech_history` empty; `end_on` or `since_last_visit` missing from the model view |
| FX | The fixture never reaches the path | One-NPC scenes cannot tell `present[0]` from the addressed NPC (M08b, M08d); M20 loop key: test questions never repeated act and topic |
| WA | Assertion too weak | Negative assertions over a list that is empty at baseline (M03g) |
| NT | No test | Voice profile dropped from the narrator view (M01c) |
| Latent | Path unreachable in seeded campaigns | NPC secret in recall (M05e), salience ordering (M03c), return diff (M17b) |

**Final: all 30 killed.** F ported the candidate tests into `test_round6_f_wiring.py` (multi-NPC scenes, expectations from the event log) and built three synthetic fixtures for the latent paths. Seven "weak kills" now die on a direct assertion too.

Stale edits (RV6-20): at review, 5 of the 30 survivor mutants no longer applied to the changed code (`EDIT-FAILED: 0 matches`) and the harness did not fail. The review ported them; all 5 were killed. RF2 made the harness check every edit before running: **a stale spec now exits 2** with a list of stale mutants (`--check` does only that). The 5 are ported in the spec; RF2-area catalogue mutants were ported and killed. Ten catalogue mutants outside any spec are still stale (M03e, M05a, M07a, M12d, X05, X06, X07, X13, X15, X41) and should be ported before the next full mutation run.

Two honest limits remain: M08a and M08c (plan built for the wrong NPC) die first on the fail-closed invariant at game level; and the full-suite stage of the 30 survivors was not re-run (each dies on the new file alone, which is sufficient).

## 3. Did the new tests fail before their fix?

Every batch checked its regression tests against a base tree.

| Batch | Tests | Fail on base | Base used |
| --- | --- | --- | --- |
| R6A | 46 | 41 (5 neighbour guards pass) | `341807c` |
| R6B | 37 | 26 (11 neighbours and controls) | base plus new rule keys so it imports |
| R6D | 42 | 41 (1 neighbour) | `341807c` |
| R6E | 45 | 37 (8 adjacent guards) | base commit |
| INT | 62 | 31 (31 neighbours and controls) | merged `51d1dad` |
| RF1 | 70 | 54 (53 on behaviour, 1 on a new helper) | `87eeaad` |

The review re-ran six "fails on base" tests at `12960bb`: five failed on a real assertion; one failed on a missing attribute, not on behaviour. **5/5 behavioural tests genuine.**

## 4. Scenario harness honesty

Each status is computed by `checks.classify` from assertions on authoritative state and the event log. A scenario about prose quality can never be VALIDATED offline.

| Status | Before (CRED, `12960bb`) | After batch F (its own run, before INT) | Latest (`65b6023`, runs) | Latest (scenarios) |
| --- | --- | --- | --- | --- |
| VALIDATED | 2 | 1 | 1 | 1 (TF) |
| FAILED | 5 | 3 | 2 | 2 (S24, S30) |
| INCONCLUSIVE | 8 | 21 | 24 | 22 |
| SMOKE ONLY | 17 | 7 | 7 | 7 |
| BLOCKED | 8 | 8 | 8 | 8 |

"Latest" is `python3 -m benchmarks.narration_eval.run_offline --all` run at `65b6023` for this report: 42 runs over 40 scenarios (TH has three runs), exit code 1. It matches REVIEW6's run at `87eeaad` line for line. S26 moved from FAILED to INCONCLUSIVE after INT's "you are useless" fix.

- VALIDATED fell from 2 to 1 on purpose: S16 had been VALIDATED on prices alone, though nothing makes its merchant wealthy.
- FAILED means the engine does not produce the intended condition: S24 (no errand is ever offered, so nothing can be refused), S30 (the stallholder never answers in the abandoned-hometown run).
- INCONCLUSIVE means every mechanical condition holds and the rest needs a model or a person.
- SMOKE ONLY (S08, S09, S10, S17, S19, S20, S28) proves only that the run does not crash. S28 (group argument) has no recorded stake between its two NPCs and must not be claimed as coverage.
- BLOCKED names the missing mechanic: S07 exhaustion, S12 companion, S13 PC spouse or household, S18 oath that vetoes a request, S21 dying companion, S29 household scene, TG long-history campaign, TJ before/after protocol over two operator campaigns.

Fixtures built from real events (F): widow (recent and N years), old friends, former friends after betrayal, secret holder, conflicting accounts, community reputation, unpaid loan, friend who repaid a debt, false-death rumour. Every relationship change names a real earlier cause (LIT-15). Smoke, failed and blocked runs are excluded from every rate.

## 5. Independent oracles

Kept as models: tests that count `move` events from the store, that build segments against canon events, that read felt affect after a real `give` turn. New siblings take counts and stages from a replay of the stored events and constants from the rule files. Remaining weakness: about 30 willingness and patience weights are hand-set, and their tests assert the current calibration.

## 6. Held-out corpora: the strongest new instrument

Written by an independent agent who saw no test corpora; sealed; never shown to implementers; run once per milestone. Sizes: threats 120, insults 90, death/injury 100, will boundary 80, false-premise memory 40, secret gate 20. The table is in A §4.

What it showed that nothing else did:
- Every batch's own corpora overstated generalisation (threats 8/10 own split against 0.29 sealed recall; memories 30/30 own against 3/20 sealed).
- RF2's discipline (write each split before the code, run the last split once) gave the most honest internal numbers; its "FINAL split" (threats 8/10) was still above sealed recall.
- Structural checks generalise (death/injury precision 1.00, recall 0.73; will boundary recall 0.90); interpretation of free player language does not (25-40% recall).

## 7. New coverage

Round 6 test files and collected test counts at `65b6023`:

| File | Tests |
| --- | --- |
| `test_round6_a_answers.py` | 49 |
| `test_round6_b_willingness.py` | 37 |
| `test_round6_c_interpretation.py` | 157 |
| `test_round6_d_validators.py` | 42 |
| `test_round6_e_context_world.py` | 45 |
| `test_round6_f_wiring.py` | 37 |
| `test_round6_f_harness.py` | 38 |
| `test_round6_f_gaming.py` | 32 |
| `test_round6_f_oracles.py` | 13 |
| `test_round6_integration.py` | 62 |
| `test_round6_rf1.py` | 103 |
| `test_round6_rf2.py` | 187 |
| **Total** | **802** |

Suite: 1,029 at the baseline, 1,571 at review (`87eeaad`), **1,861 passed at `65b6023`** (5 min 7 s).

## 8. What tests still cannot do

- See generated prose. Offline, the template is the default and the scripted narrator echoes plain sentences.
- Judge a long campaign: no checkpoint beyond a 10,000-turn offline run exists on this build.
- Catch a cross-batch collision unless a played-turn metric is watched (RV6-01 was found by calls per turn, not by any unit test).
