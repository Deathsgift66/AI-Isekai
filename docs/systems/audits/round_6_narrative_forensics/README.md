# Round 6 audit: narrative forensics, human behaviour and deep integration

Round 6 asked why Round 5 found 109 defects, whether its fixes treated causes or symptoms, and whether the engine can support humanlike characters over thousands of turns. Eight read-only audits found **132 findings** plus **30 surviving mutants**. Fixes landed in six batches, an integration pass, an independent review (25 findings, RV6-01..25) and two review-fix passes (RF1, RF2, then RF1b). A sealed held-out evaluation, written by an agent who saw no test corpora, measured how the fixes generalise.

**All evidence is mechanical (layer A).** No live model has ever run on this engine and no human has rated its text. Generated writing (layer B) and human experience (layer C) are **unmeasured**. Nothing here says the prose is good or bad.

| File | Contents |
| --- | --- |
| [A_executive_assessment.md](A_executive_assessment.md) | The mission's 12 questions answered, the central question, top problems, next priorities |
| [B_round5_fix_verification.md](B_round5_fix_verification.md) | Each important Round 5 fix: root cause or symptom, adjacent behaviour |
| [C_architecture_failure_chains.md](C_architecture_failure_chains.md) | The 12-stage pipeline, the dependency graph, how defects travel |
| [D_human_behavior_npc_individuality.md](D_human_behavior_npc_individuality.md) | Personality, willingness, patience, emotion, relationships, memory, voice |
| [E_world_writing_environment.md](E_world_writing_environment.md) | Places, shelter, crowds, fixtures, returns, ordinary life, shortages |
| [F_dialogue_conversational_intelligence.md](F_dialogue_conversational_intelligence.md) | Pragmatics, threats, insults, memory questions, conversation arcs, beliefs, multi-person |
| [G_literary_stylistic_quality.md](G_literary_stylistic_quality.md) | What the engine hands the narrator: repetition, pacing, restraint, overconstraint |
| [H_test_credibility_mutation.md](H_test_credibility_mutation.md) | Invalid tests, circular oracles, mutation results, scenario honesty, held-out corpora |
| [I_regression_implementation_report.md](I_regression_implementation_report.md) | Every batch, root-cause records, merges, review, RF fixes, compatibility, the overfitting lesson |
| [J_long_term_endurance.md](J_long_term_endurance.md) | 25 to 10,000-turn runs: saturation, voice stability, memory relevance |
| [K_live_model_readiness.md](K_live_model_readiness.md) | Harness, dry-run budget, scenarios, evaluator protocol, approvals, the "model interprets, code verifies" experiment |
| [L_final_quality_verdict.md](L_final_quality_verdict.md) | The 15 areas rated by evidence type; remaining work ordered by player impact |

## Key facts

| Item | Value |
| --- | --- |
| Baseline | `12960bb`, `project.SEMANTICS` 4, `rules_version` be3a7cffa857, `presentation_version` 3d05a25e537e, 1,029 tests |
| Final | `65b6023`, `project.SEMANTICS` 5, `rules_version` f0a3b4eeaeeb, `presentation_version` 0e975c6f062d, **1,861 tests pass** |
| Replay | SEMANTICS 4 to 5 only for the LIT-06 apology gating. A campaign built at the baseline replays to an identical state hash at `65b6023` |
| Prompt | `STATIC_SYSTEM` unchanged at 446 words. No new model call, no new narrator pass |
| Mutation | 30 survivors, all killed. The harness now exits 2 on a stale mutant edit |
| Scenarios | 1 VALIDATED, 2 FAILED, 22 INCONCLUSIVE (24 runs), 7 SMOKE ONLY, 8 BLOCKED (offline run at `65b6023`) |
| Held-out | Rule-based reading of free player text reaches about 25-40% recall at 0.87-1.00 precision on sealed text |

Commit range: `12960bb..65b6023` (28 commits). It also contains the Round 5 review fixes (`341807c`) and the Round 5 deliverables (`7e49b4e`).

Source material (audits, fix records, review, held-out aggregates) lives in the session scratchpad, not in the repository. The items of the sealed held-out corpora were never read by any implementer or by the author of these documents; only their aggregates are used.
