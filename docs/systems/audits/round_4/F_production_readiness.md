# F. Production readiness matrix (Round 4, final state)

**Ratings**
- **Validated:** a measured result supports it.
- **Validated with limitations:** a measured result supports it, under the stated conditions.
- **Partially tested.**
- **Untested.**
- **Failing.**

**Evidence:** all offline evidence uses the scripted narrator, so no rating below covers live-model prose, dialogue
quality or real cost.

| Subsystem | Rating | Evidence | Limits / next step |
| --- | --- | --- | --- |
| Canon integrity (event log, projector, replay determinism) | **Validated with limitations** | Golden replay guards on 2 streams; replay identical at every milestone of the 190k run (to 120k: 10.7 s); 50-point fault injection exactly-once; independent reviewer: old campaign → new code identical state hash | Offline only; property tests over random streams are proposed (D-5) |
| Crash recovery and retries | **Validated with limitations** | Fault matrix (every `commit_turn` statement, process death); REP-01/02/03 and review fixes; two real processes × 40 turns, 0 duplicates | Lease for multi-process service not built (PRD-09) |
| Save compatibility across releases | **Validated with limitations** | SEMANTICS split, event-time `semantics` stamps, `written_by` read-only guard, canary `runtime.compat` (read-only); verified old → new and rollback | One full replay per campaign on first open after this round; bridged campaigns lose pre-checkpoint recall |
| Knowledge separation (secrets, perception) | **Validated with limitations** | 0/48 leaks in the memory audit; mutation tests on perception/secret filtering; SEC-01..12 fixed | The v1 long-run leak check was vacuous; v2 is non-vacuous but not yet run long |
| Narrator authority (model cannot write canon) | **Validated with limitations** | Hostile narrator/referee corpus (37 cases) offline; details are quoted data from an allowlist; referee bounded | Live-model attack success unmeasured (protocol ready, needs spend) |
| Memory and recall | **Partially tested** | Exact facts now retrievable (MEM-01); false premises refused (MEM-02); important moments keep a floor; 190k run recalls planted introductions | No recall-accuracy figure with confidence intervals at 10k/50k/120k; harness covers introductions only |
| NPC individuality and relationships | **Partially tested** | Farming loops closed (NPC-01/02); value veto; time-based easing and reversion (G1-G3) | Only 3 traits shape decisions; dialogue realism needs live-model blinded review |
| Dialogue quality | **Untested** | Architecture checks only (loop breaker, name use, voice cards) | Live-model + human evaluation |
| Narrative diversity / exhaustion | **Untested** (mechanisms partially tested) | Hook repetition measured (4-5 keys); cooldown raised; threads now lapse | Live-model longitudinal evaluation |
| World simulation over decades | **Validated with limitations** | 100-year runs: population holds (12-17 at year 100 vs 0-3 before), roles refilled, ages bounded, factions active, money bounded (~1,000) | Catch-up cap of 400 days for long absences (G11); no migration, person-held offices or PC ageing |
| Player agency and consequences | **Partially tested** | Wrong-target attacks, confirmation gaps, unpayable fines fixed; main threads lapse | False agency in hooks remains a content issue |
| Economy and exploits | **Validated with limitations** | Money supply flat over 14-45 game years; search coin and practice capped; loan loops closed | Live-model referee may propose new loops; re-run the optimizer profile after live tests |
| Long-campaign reliability (120k / 190k targets) | **Validated with limitations** at 120k | 120k: composite 100%, 0 request errors in 139,203 inputs, 0.07% of turns > 1 s, p99 107 ms, replay identical; 190k run in progress (see A) | Pinned pre-Round-4 build, scorer v1 (weaker checks); re-run under v2 + current build (D-1) |
| Performance per turn | **Validated with limitations** | Engine p50 26-33 ms, p99 107-140 ms at 120-145k turns | RSS 1.45 GB at 120k (risk A5); checkpoint stalls up to ~1.4 s |
| Storage | **Partially tested** | 3.96 KB/turn offline at 55k (measured); request pruning added | Live ~6-7.5 KB/turn estimated; compaction C1/C2 not built |
| Billing and cost accounting | **Validated with limitations** | Meter exactly-once in commit; failed/unexpected spend billed; renarrate premium counted and capped; unpriced models flagged | Per-account ledger and provider reconciliation not built (A4); costs are estimates |
| Model economics / pricing | **Untested** | Estimates only (production report: $0.00048/turn typical, margins 72-90%) | Needs live telemetry before setting allowances |
| Concurrency, multi-tenancy, auth | **Untested** (no service layer) | Design + load-test plan (L1-L9) | Build the service; run load tests |
| Observability and incident response | **Untested** | Telemetry spec, severities, runbooks, complaint procedure written | Implement with the service |
| Security (input, prompt injection, data boundaries) | **Validated with limitations** | SQL/FTS/path/deserialisation clean; brief, world rules, details, history framed and capped | Live-model injection rates unmeasured |
| Test suite credibility | **Validated with limitations** | 801 tests; 17 previously surviving mutants now killed; timeout guard; scorer v2 gated | Negative controls for scorer v2 and nightly mutation testing proposed (D-2, D-6) |

## Production-readiness verdict
**Not production-ready.** The engine core is a sound, heavily tested foundation for a **closed playtest with a live model**.

Blocking for a public or paid launch:
1. A service layer:
   - one owning host per campaign;
   - authentication and ownership checks;
   - a lease, a fleet-wide circuit breaker and an account ledger.
2. Live-model evaluation (spend approval P13): narration quality, injection resistance, recall accuracy with confidence intervals, real cost.
3. Load tests L1-L9.
4. Incremental backups and a deletion and export policy implementation (P5, P7, P12).
5. Re-running the long campaign under scorer v2 on the current build.
