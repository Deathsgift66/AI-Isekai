# D. Proposed test expansion (Round 4)

This list is ordered by how many defects each item is likely to find for what it costs to run. Items 1-6 are already
done in this round, and their tests are listed so they are not proposed twice.

## Done in Round 4
1. **Regression tests for every fixed defect** (`runtime/tests/test_round4_*.py`, about 120 tests). Each one fails before its fix.
2. **Mutation-backed tests** (`test_round4_credibility.py`). They kill 17 mutants that used to survive, including verify tampering, perception privacy, the relationship clamp, the recall threshold and the secret-filter wiring.
3. **Timeout guard for every test** (`conftest.py`, 120 s by default, `ISEKAI_TEST_TIMEOUT`). A hang now fails the test instead of stalling the run.
4. **Golden replay guard** (`test_golden_replay_guard`). A change to replay output fails it unless `SEMANTICS` is bumped. The review batch extends it to a richer event stream.
5. **Long-campaign scorer v2** (`benchmarks/longcamp.py`).
   - The headline result is gated per category: chain, replay, no_leak, no_dead_actors, index_knows, requests and money must all pass.
   - Its checks cannot pass vacuously, and it uses an independent re-implementation of the chain hash.
   - It classifies errors by their ledger reason.
6. **Fault-injection matrix.** This was an audit script, not CI: 50 injections, covering each of the 15 statements of `commit_turn` plus process death.

## Proposed next (highest value per cost first)

| # | Test | Type | What it would catch | Cost |
| --- | --- | --- | --- | --- |
| 1 | Re-run 120k turns (and 190k) under scorer v2 with the post-Round-4 build | Long campaign | Vacuity hid nothing; new design decisions stable over decades | CPU hours, no spend |
| 2 | Negative controls for scorer v2: run it against deliberately broken engines (perception privacy off, chain hash tampered, a dead NPC acting, money minted) and require FAIL | Harness self-test | A scorer that cannot fail | Minutes |
| 3 | Fault-injection matrix as a CI test (a 10-row subset: death before/after COMMIT, during checkpoint, during index update, during the meter write) | Fault injection | Regressions in exactly-once behaviour and billing | ~30 s |
| 4 | Cross-release compatibility in CI: build a campaign with the previous tagged release (git archive), open it with HEAD, replay and compare hashes, play 50 turns, run the canary; also roll back and expect read-only | Differential | Silent changes to replay; broken rollbacks | ~1 min |
| 5 | Property tests: projector invariants over randomly generated valid event streams (conservation, clamps, no resurrection, one open belief per holder and claim, index rebuild equal to incremental) | Property-based | Projector edge cases the scripted streams never reach | ~1 min |
| 6 | Mutation testing in nightly CI (the 58-mutant table from audit 01, automated) | Mutation | Tests that stop protecting behaviour | ~20 min nightly |
| 7 | Adversarial narrator corpus run through the validation ladder (the security audit's 23 hostile narrator and 14 hostile referee cases) as parametrised tests | Fault injection | Regressions in narrator authority | ~10 s |
| 8 | Concurrency soak: two real processes × 500 turns with shared and duplicate request ids, plus a stalled-checkpoint writer | Concurrency | Lease and index-race regressions (REP-02, PRD-09) | ~2 min |
| 9 | Long-horizon world health: 100-year season-rest runs on 5 seeds, asserting population, roles, births/deaths, offices, money and lifespans stay within bands | Long campaign | Depopulation, stagnation, chaos (WLD-02/05/06) | ~5 min |
| 10 | NPC realism offline battery (section A of the NPC framework): act-sensitivity matrix, exploit battery, redemption symmetry, repetition stats, drift report, secret reachability | Behavioural | Personality convergence, farming loops, frozen relationships | ~3 min |
| 11 | Live-model evaluations: injection channels (8 × 300 trials), narrative diversity (early, middle and late checkpoints), NPC voice identification (blinded), recall accuracy with confidence intervals at 1k / 10k / 50k / 120k turns | Live model | Everything the scripted narrator cannot show | Needs spend approval (P13) |
| 12 | Load tests L1-L9 (production report) on a representative deployment with a simulated provider | Load | Capacity, isolation and noisy-neighbour claims | Infrastructure time |

## Measurement rules for any reported figure
- Report each category separately: checkpoint score, recall accuracy, and latency including model time.
- Give sample sizes and Wilson 95% intervals for every rate.
- Pin the build (commit and `rules_version`) and document the environment.
- Never present an offline (scripted-narrator) result as a measurement of narration quality, dialogue realism or cost.
