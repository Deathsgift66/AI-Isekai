# B. Defect register (Round 4)

Root causes, reproductions and evidence are in `00_findings_intake.md`; the reproduction scripts are in the session
scratchpad (`round4/<area>/`).

## How defects were handled
Every defect followed the same steps:
1. It was reproduced by an independent auditor.
2. It was fixed by a separate implementer in an isolated worktree.
3. It was given a regression test that fails before the fix (the "Test" column).
4. It was merged only with the full suite passing.

The most consequential fixes were then checked by an independent reviewer who did not write them (section "Review").

## Compatibility
Unless a row says otherwise, a fix only changes new behaviour.
- **Replay.** Existing campaigns replay identically. Old events carry no `semantics` stamp and keep their old projection; the reviewer verified this on a campaign built with the pre-fix code (identical state hash).
- **First open.** The rules identifier changed (SEMANTICS split), so each existing campaign does one full replay on first open.

Status legend: **Fixed** · **Decision** (resolved by an owner decision; see E) · **Open** (deferred; see C).

| Id | Sev | Subsystem | Status | Test | Notes |
| --- | --- | --- | --- | --- | --- |
| SEC-01 | P2 | knowledge screen | Fixed | test_round4_security.py | Whole detail segment screened |
| SEC-02 | P2 | details / `/correct` | Fixed | test_round4_security.py | Details moved to the user message as quoted data; reserved keys (allowlist follow-up in review batch) |
| SEC-03 | P2 | narration | Fixed | test_round4_security.py | Shipped findings recorded on every path |
| SEC-04 | P2 | continuity | Fixed | test_round4_security.py | `status_contradiction`, `unearned_goods` |
| SEC-05 | P2 | referee | Fixed | test_round4_security.py | Beats cannot claim un-made changes |
| SEC-06 | P2 | referee prompt | Fixed | test_round4_security.py | `<history>` framing + quoted-words rule |
| SEC-07 | P2 | brief | Fixed | test_round4_security.py | Cleaned and capped at seed and render; world_rules/protagonist follow-up in review batch |
| SEC-08 | P3 | referee effects | Fixed | test_round4_security.py | |
| SEC-09 | P3 | referee effects | Fixed | test_round4_security.py | |
| SEC-10 | P3 | texture | Fixed | test_round4_security.py | Secret-list screening not available to texture (residual) |
| SEC-11 | P3 | codex dependants | Fixed | test_round4_security.py | |
| SEC-12 / PRD-05 | P3 | world cache | Fixed | test_round4_security.py | LRU, no region retained |
| MEM-01 | P2 | recall | Fixed | test_round4_memory_prod.py | Keyword hits outrank mere involvement |
| MEM-02 | P2 | speech | Fixed | test_round4_memory_prod.py | False premises get `dont_know` |
| MEM-03 | P2 | projector beliefs | Fixed (SEMANTICS 2) | test_round4_replay.py | Applies only to events stamped `semantics >= 2`; old events unchanged |
| MEM-04 | P2 | heirs | Fixed | test_round4_memory_prod.py | Inherited confidence capped at 0.6 |
| MEM-05 | P3 | recall dates | Fixed | test_round4_memory_prod.py | |
| MEM-06 | P3 | speech | Fixed | test_round4_memory_prod.py | |
| MEM-07 | P3 | `/correct` | Fixed | test_round4_security.py | Echo = stored value |
| MEM-08 | P3 | watch | Fixed | test_round4_memory_prod.py | Exposure claim derives from the report |
| PRD-01 | P2 | billing | Fixed | test_round4_memory_prod.py | Generic-error spend recorded |
| PRD-02 | P2 | backup | Fixed | test_round4_memory_prod.py | Bridged campaigns can be backed up |
| PRD-03 / REP-03b | P2 | billing | Fixed | test_round4_memory_prod.py, test_round4_replay.py | |
| PRD-04 | P3 | texture billing | Fixed | test_round4_memory_prod.py | |
| PRD-06 | P2 | `/renarrate` billing | Fixed (decision P3) | test_round4_final.py | Premium counted; 10/day cap |
| PRD-07 | P3 | request ledger | Fixed | test_round4_memory_prod.py, test_round4_final.py | Rate check before insert; refused rows pruned after 24 h |
| PRD-08 | P2 | pricing | Fixed | test_round4_memory_prod.py | Unpriced model billed at the dearest listed price + incident |
| PRD-09 | design | request lease | Open | — | Needs the service layer (single owner per campaign, decision P1) |
| PRD-DOC | P3 | docs | Fixed | — | |
| REP-01 | P2 | `/correct`, `/renarrate` | Fixed | test_round4_replay.py | Exactly once |
| REP-02 | P2 | index | Fixed | test_round4_replay.py | |
| REP-03a | P2 | billing meter | Fixed | test_round4_replay.py | Meter updated inside the commit |
| REP-04 | P2 | recovery / canary | Fixed | test_round4_replay.py | |
| REP-05 | P3 | scene hooks | Fixed | test_round4_replay.py | Coverage mark replaces one-time flag |
| REP-06 | P2 | index | Fixed | test_round4_replay.py | Lock-vs-corruption refinement in review batch |
| REP-07 | P3 | replay version | Fixed | test_round4_replay.py, test_project.py | SEMANTICS + replay-read hash |
| REP-08 | P3 | bridge | Fixed | test_round4_replay.py | |
| REP-09 | P3 | verify | Fixed | test_round4_replay.py | |
| WLD-01 | P1 | courtship | Fixed | test_round4_world.py | Adults, age gap ≤ 15, no close kin |
| WLD-02 | P2 | population | Decision G7 | test_round4_design_world.py | Role refill + newcomers |
| WLD-03 | P2 | apprentices | Fixed | test_round4_world.py | Graduate at 22 or on the master's death |
| WLD-04 | P2 | catch-up cap | Decision G11 | — | Accepted for this release, documented |
| WLD-05 | P2 | factions | Decision G10 | test_round4_design_world.py | Dues income |
| WLD-06 | P3 | lifespans | Decision G9 | test_round4_design_world.py | Old-age hazard |
| WLD-07 | P3 | heir standing | Fixed | test_round4_world.py | |
| WLD-08 | P3 | partners | Fixed | test_round4_world.py | |
| NPC-01 | P1 | apology | Fixed | test_round4_npc.py | |
| NPC-02 | P1 | debt repayment | Fixed | test_round4_npc.py | |
| NPC-03 | P2 | loans | Fixed | test_round4_npc.py | |
| NPC-04 | P2 | speech classify | Fixed | test_round4_npc.py | |
| NPC-05 | P2 | loop breaker | Fixed | test_round4_npc.py | |
| NPC-06 | P2 | decline reasons | Fixed | test_round4_npc.py | |
| NPC-07 | P3 | name overuse | Fixed | test_round4_npc.py | |
| NPC-08 | P3 | manner detection | Fixed | test_round4_npc.py | |
| NPC-09 | P3 | grief traces | Fixed (SEMANTICS 3) | test_round4_final.py | Gated by event stamp |
| AGY-01 | P1 | attack target | Fixed | test_round4_agency.py | |
| AGY-02 | P2 | confirmation | Fixed | test_round4_agency.py, test_round4_final.py | Idioms excluded |
| AGY-03 | P2 | clarification | Fixed | test_round4_agency.py | |
| AGY-04 | P1 | main threads | Decision G12 | test_round4_design_world.py | Missed-deadline lapse |
| AGY-05 | P2 | heir record | Decision G13 | — | Kept: heir is a different person |
| AGY-06 | P2 | paying fines | Fixed | test_round4_agency.py | |
| AGY-07 | P3 | search coin | Decision G14 | test_round4_design_world.py | |
| AGY-08 | P3 | practice | Decision G15 | test_round4_design_world.py | |
| AGY-09 | P2 | hooks | Decision G16 | test_round4_design_world.py | Cooldown now; new content later |
| AGY-10 | P3 | grammar, confirm cancel | Fixed | test_round4_agency.py | |
| CRED-UNIQUE | P2 | index beliefs | Fixed | test_round4_credibility.py | Same claim twice in a minute broke rebuilds |
| `/flag` | P3 | exactly-once | Fixed | test_round4_final.py | |

## Review
The independent reviewer re-checked the merged fixes at commit `62bd1b2` and found seven issues (R4-REV-1..7: renarrate
billing on failure, lock misread as corruption, unbounded world_rules/protagonist fields, detail-key denylist, canary
creating files, read-only documentation, and two weak tests). They are fixed in the review batch, recorded in
`F_production_readiness.md` once merged. Verdict on compatibility: **compatible** (old campaign → new code: identical
state hash; rollback to the previous release: opens read-only).
