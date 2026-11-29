# A. Round 4 audit: executive report

Dates: 2026-11-04 to 2026-11-05. Scope: the whole engine: runtime, rules, tests, harnesses, docs and research.
Pre-audit code: `c938350`.

Each part of the work was handled by a different independent agent:
- **Auditors:** 8, each read-only, each reproducing every finding with a script.
- **Implementers:** 10 batches, each working in an isolated worktree with regression tests that fail first.
- **Reviewer:** 1, who wrote none of the code.

Under the owner's delegation, the engineering lead took the pending owner decisions (register E).

## 1. Overall engineering assessment
The core design holds:
- an event-sourced canon with a pure projector;
- a compare-and-swap commit;
- one SQLite file per campaign;
- a narrator that writes no canon.

The audit found no P0 defect and no corruption of authoritative history.

It did find **66 defects** (7 P1, 33 P2, the rest P3 or design). Most are in the layers around the core:
- model-written and player-written text promoted into the system prompt or canon;
- billing and exactly-once gaps;
- NPC farming loops;
- recall ranking;
- world dynamics that stall over decades;
- a replay-versioning scheme that would have rewritten the past on balance patches.

All defects are fixed or resolved by a recorded decision. Four are deferred with reasons (register B, C).

## 2. Areas audited (24 audits, 16 adversarial profiles)
| Audits | Area | Report |
| --- | --- | --- |
| 01 | Test credibility: 58 mutants, scorer vacuity | `01_test_credibility.md` |
| 02, 16 | Memory, false memories, truth vs belief | intake MEM-*, scratch report |
| 08, 11 | Replay, compatibility, rule evolution, crash recovery (50-point fault matrix) | intake REP-* |
| 09, 14 | Narrator authority, indirect injection, data boundaries | intake SEC-* |
| 07, 19, 21 | World evolution, space and time, time edge cases | intake WLD-* |
| 03, 04, 17, 20 | NPC individuality, dialogue mechanisms, convergence, long-term emotion | intake NPC-* |
| 05, 06, 18, 22 | Narrative exhaustion, agency, exploits, retention | intake AGY-* |
| 10, 12, 13, 15, 23, 24 | Concurrency and tenancy, storage, token economics, observability, modularity, guarantees | intake PRD-*; C; F |

Every profile from the brief was run as a deterministic scenario except two. The Absent Ruler and the companion-abandonment scenario cannot be represented in the current mechanics (risk C-A17).

## 3. Major findings
1. **Text promoted to authority (SEC-01..07).** Narrator `[detail]` lines and `/correct` values reached the system prompt and could contradict canon. Briefs were unbounded. The referee saw raw stored player words. All are now framed as quoted data, allowlisted and capped.
2. **Replay semantics (REP-07 plus the architecture risk).** The rules hash covered file bytes, so every release replayed every campaign. Worse, a tunable change silently rewrote the present state of old campaigns. It is now a hand-bumped SEMANTICS integer plus event-time `semantics` stamps; old events project unchanged, guarded by golden tests.
3. **Exactly-once and billing (REP-01..03, PRD-01..08).**
   - Commands could apply twice.
   - The meter could miss committed turns.
   - Paid calls could go unrecorded.
   - Unpriced models were free.
   - `/renarrate` used the premium model for free.

   All are fixed; the meter now runs inside the commit.
4. **Memory (MEM-01..04).** NPCs could never retrieve the exact fact the player told them (0/64), and affirmed false premises (24/24). Heirs inherited doubtful beliefs as certain. A weaker retelling could overwrite witnessed truth. All are fixed; the last is gated by semantics.
5. **NPC loops (NPC-01..03).** Apology spam and a zero-cost borrow/repay loop farmed close friendship in 3 days, and loans larger than the purse failed turns forever. All are fixed. By decision, trust now grows from lasting affection and hostility eases with time.
6. **World over decades (WLD-01..08).**
   - Courtship ignored age and kinship (an NPC wed his mother).
   - Towns emptied to 0-1 people in 100 years.
   - Apprentices never graduated.
   - Factions froze after year 10.
   - NPCs lived past 110.

   All are fixed or resolved by decision. Measured at 100 years: 12-17 residents with trades filled, ages bounded, factions active.
7. **Agency (AGY-01..04).**
   - An attack hit whoever stood there, not the person named.
   - Lethal verbs skipped confirmation.
   - Clarifications leaked unmet names.
   - Main threads never advanced.

   All are fixed or resolved by decision.
8. **Test credibility.** The long-run scorer could report 100% with knowledge separation broken, and 18 of 58 mutants survived the suite. Fixed: 22 targeted tests, a gated scorer v2 with non-vacuous checks, and a timeout guard.

## 4. Critical defects
There were no P0 defects. The P1 defects (WLD-01, NPC-01, NPC-02, AGY-01, AGY-04 and the brief injection when players write briefs) are all fixed or resolved.

## 5. Long-campaign results (pinned pre-Round-4 build, scorer v1): both targets met (≥98% at 120k, ≥95% at 190k)
| Milestone | Composite | Requests | Turns > 1 s | p50 / p99 | Replay |
| --- | --- | --- | --- | --- | --- |
| 120,000 turns | 100% (26/26 checks) | 0 errors / 139,203 inputs | 0.07% | 26 / 107 ms | identical (10.7 s) |
| 190,000 turns | **100%** (28/28 checks, incl. chain verify) | 0 errors / 220,194 inputs | 0.069% (131 turns) | 36 / 147 ms | identical (16.7 s) |

**Caveat.** Scorer v1 had vacuous checks (finding 8): no_leak never fired, and index_knows had zero samples. These results show integrity, request reliability and latency. They are **not** evidence of recall accuracy or knowledge separation. Re-running under scorer v2 on the current build is recommended item 1 below.

## 6. Unresolved architectural risks (register C)
The highest risks:
- **A1 (shared storage).** Shared network storage would corrupt SQLite: use one owning host per campaign.
- **A4 (billing).** The billing ledger is per campaign, not per account.
- **A5 (memory).** Resident set size is 1.45 GB at 120k and 2.18 GB at 190k turns per hot campaign; the database is 572 MB at 190k.
- **A12 (authorisation).** There is no authorisation layer.
- **A14 (live model).** The live model has never been run.

## 7. Areas lacking evidence
These areas have no live-model evidence yet:
- narration and dialogue quality;
- narrative diversity over long campaigns;
- injection resistance;
- recall accuracy with confidence intervals at 10k / 50k / 120k turns;
- real token cost;
- concurrency, capacity and isolation under load;
- human retention.

## 8. Prioritised recommendations
1. Re-run 120k (then 190k) under scorer v2 on the current build, with negative controls (D-1, D-2). No spend needed.
2. **Approve the live-model evaluation** (P13): injection channels, recall accuracy, narrative diversity and NPC voice blinding, plus cost telemetry. ESTIMATE: a few to low tens of dollars.
3. Build the thin service (decisions P1, P3, P11, P12): single owner per campaign, auth and ownership checks, lease, fleet breaker, account ledger. Then load-test it (L1-L9).
4. Add storage compaction C1/C2 and incremental backups before beta.
5. Long-campaign worker pool with a memory limit (A5); fund moving history out of memory (R-01) before marketing 120k.
6. Content work: more hook kinds, person-held offices, migration (C-A17).

## 9. Verdict
**Not production-ready; ready for a closed live-model playtest** once item 2 is approved.

What each state means:
- **Verified offline:** canon integrity, crash recovery, compatibility across releases, and the bounded economy and world over 100 years.
- **Repaired:** 62 defects with regression tests, plus 13 design decisions implemented.
- **Needs live AI:** prose, dialogue, injection rates, recall accuracy, cost.
- **Needs human playtest:** fun, retention, perceived repetition.
- **Must be fixed before public release:** the service layer, auth, account billing, backups and load tests.
- **Can safely be deferred:**
  - closed-form catch-up for absences over a year;
  - multi-speaker scenes;
  - export formats beyond Markdown and data.
