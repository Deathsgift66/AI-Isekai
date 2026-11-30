# C. Architecture risk register (Round 4)

These are risks that are not (or are no longer) defects but could cause major problems later. Each entry gives:
- the current mechanism, and how it could fail;
- likelihood and impact;
- when the problem would first appear;
- the preventive action, and the cost of acting now versus later;
- whether an immediate change is justified.

Where a cost is an estimate, it says so.

## A1. Shared storage for SQLite campaign files
**Current mechanism and failure.** One SQLite file per campaign, in WAL mode. Multiple API replicas sharing campaign files on NFS or EFS risk corruption.

**Likelihood / impact.** Medium / High.

**Earliest problem.** The first multi-replica deployment.

**Preventive action.** One owning host per campaign, on local SSD, with log shipping (decision P1). Keep the compare-and-swap commit as the last line of defence.

**Cost now vs later.** Low now; a migration of every campaign later.

**Change justified now?** Yes, as part of the service design.

## A2. Per-process request guard
**Current mechanism and failure.** The in-flight request guard uses the store's open time, so a server that builds a new store per request double-spends model calls on client retries (PRD-09). Canon stays correct.

**Likelihood / impact.** High / Medium.

**Earliest problem.** The first service prototype.

**Preventive action.** A per-campaign lease (owner plus heartbeat), or single-owner routing (A1).

**Cost now vs later.** Small.

**Change justified now?** Yes, with A1.

## A3. Circuit breaker lives on the in-memory `Game` object
**Current mechanism and failure.** With one `Game` per request the breaker never opens, so an outage is paid for per campaign.

**Likelihood / impact.** High / Medium.

**Earliest problem.** The first provider incident.

**Preventive action.** A fleet-wide breaker and token bucket in the service.

**Cost now vs later.** Small.

**Change justified now?** Yes, as part of the service.

## A4. Billing ledger per campaign
**Current mechanism and failure.** The ledger is now exactly-once inside the commit (REP-03, PRD-01/03), but it is still per campaign. N campaigns on one account get N times the allowance, and legal retention conflicts with deleting the campaign file.

**Likelihood / impact.** High / High.

**Earliest problem.** Paid launch.

**Preventive action.** An account ledger kept in the commit unit, plus daily reconciliation against provider usage. Store the provider request id.

**Cost now vs later.** Medium now; refunds and legal exposure later.

**Change justified now?** Before paid launch.

## A5. Full history held in memory
**Current mechanism and failure.** The atoms, events and competitors lists live in memory (R-01). MEASURED at 120,000 turns: 1.45 GB resident set size (RSS) per hot long campaign.

**Likelihood / impact.** Medium / High.

**Earliest problem.** Heavy players after about a year.

**Preventive action.** A worker pool for long campaigns with memory limits now; move history into the store before marketing 120k (decision P10).

**Cost now vs later.** High at any time.

**Change justified now?** Partial: the pool, not the redesign.

## A6. Replay semantics (fixed in this round)
**Former mechanism.** A file-bytes rules hash forced a full replay every release, and a balance patch silently rewrote the past.

**Current mechanism.** A hand-bumped SEMANTICS integer, a hash of only the replay-read rules and code, and an event-time `semantics` stamp. A change to how past events project must branch on the stamp; a golden replay guard enforces this.

**Remaining risk.** A developer bumps SEMANTICS without gating the projector change. The guard catches changes on the fixture streams only; the review batch adds a richer stream.

**Likelihood / impact.** Low / High.

**Earliest problem.** Any projector edit.

**Preventive action.** A review rule (docs/systems/INSTRUCTIONS.md) plus the guard tests.

**Cost now vs later.** Done.

**Change justified now?** n/a.

## A7. Bridged campaigns
**Current mechanism and failure.** History the current rules reject opens from a checkpoint ("bridge"). Recall of events before that checkpoint is lost after an index rebuild.

**Likelihood / impact.** Low now, because event-time semantics makes tightening without gating unnecessary / High per campaign.

**Earliest problem.** A future stricter rule shipped without gating.

**Preventive action.** Run the release canary (`runtime.compat`) on every campaign backup before each release.

**Cost now vs later.** Small.

**Change justified now?** Yes, as a release process.

## A8. Full-image encrypted backups
**Current mechanism and failure.** About 16x storage, GBs of RAM per backup at 120k turns, and a recovery point equal to the backup interval.

**Likelihood / impact.** High / Medium.

**Earliest problem.** 1k campaigns, or campaigns over 50k turns.

**Preventive action.** Incremental row/WAL shipping (decision P5).

**Cost now vs later.** Medium.

**Change justified now?** Design now.

## A9. Synchronous checkpoints and index rebuilds on the request path
**Current mechanism and failure.** Multi-second stalls on long campaigns. MEASURED: max turn 1.4 s at 120k turns, 0.07% of turns over 1 s.

**Likelihood / impact.** Medium / Medium.

**Earliest problem.** Campaigns over 50k turns.

**Preventive action.** Move both to an off-path worker in the service.

**Cost now vs later.** Medium.

**Change justified now?** Later.

## A10. Storage footprint
**Current mechanism and failure.** MEASURED 3.96 KB per turn offline, with prose stored three times (scene text, segments, request response). ESTIMATE 6-7.5 KB per turn live, which gives about 0.8-0.9 GB at 120k turns.

**Likelihood / impact.** High / Medium.

**Earliest problem.** 1k campaigns.

**Preventive action.**
- Prune refused and failed requests (done: P2).
- Slim scene metadata older than 256 scenes (C1).
- Prune request responses after 7 days (C2).

**Cost now vs later.** Low now; a migration later.

**Change justified now?** C1 and C2 before beta.

## A11. Whole-history commands
**Current mechanism and failure.** `/chronicle all`, `/health` and `/verify` scale with history. `/health` and `/verify` have a cooldown; `/chronicle all` does not.

**Likelihood / impact.** Medium / Medium.

**Earliest problem.** Public beta.

**Preventive action.** A cooldown or pagination for `/chronicle all`, plus account quotas.

**Cost now vs later.** Trivial.

**Change justified now?** Yes, small.

## A12. No authorisation layer
**Current mechanism and failure.** `Game.open(path)` opens any file the process can read, so one account could reach another's campaign.

**Likelihood / impact.** Medium / High.

**Earliest problem.** The service build.

**Preventive action.** Server-generated campaign ids plus an ownership check before `safe_campaign_path`.

**Cost now vs later.** Low.

**Change justified now?** Yes, as part of the service design.

## A13. Fleet-wide chain key
**Current mechanism and failure.** One chain key for the whole fleet, with no key id, so the key cannot be rotated.

**Likelihood / impact.** Low / High.

**Earliest problem.** Any key incident.

**Preventive action.** Put a key id in the MAC and support rotation.

**Cost now vs later.** Low.

**Change justified now?** Before production data exists.

## A14. Live model untested
**Current mechanism and failure.** All quality, injection-resistance and cost figures come from the scripted narrator. Prose quality, dialogue realism, narrative diversity and real cost are unknown.

**Likelihood / impact.** Certain / High.

**Earliest problem.** Beta.

**Preventive action.** The live-model evaluation protocols (security report section 6; agency and NPC frameworks), which need spend approval (P13).

**Cost now vs later.** A few to low tens of dollars (ESTIMATE).

**Change justified now?** Yes, once approved.

## A15. Long-absence catch-up cap
**Current mechanism and failure.** A town away for more than 400 days only simulates its last 400 days (WLD-04).

**Likelihood / impact.** Low / Medium.

**Earliest problem.** Players with very long absences.

**Preventive action.** A closed-form yearly lifecourse step for the skipped period.

**Cost now vs later.** Medium.

**Change justified now?** Later (decision G11).

## A16. Single-PC, turn-driven architecture
**Current mechanism and failure.** The architecture assumes one player character and time that only the player advances. Multiplayer or real-time modes would mean a core rewrite.

**Likelihood / impact.** Low / High.

**Earliest problem.** If those modes are ever planned.

**Preventive action.** None now; this would be over-engineering.

**Cost now vs later.** High at any time.

**Change justified now?** No.

## A17. Offices belong to factions, not persons; the PC does not age; no migration
**Current mechanism and failure.** Some long-horizon fantasies (the Absent Ruler, dynasties driven by time) cannot be expressed.

**Likelihood / impact.** Medium / Medium.

**Earliest problem.** Content expansion.

**Preventive action.** Add person-held offices, PC ageing and NPC migration as event kinds (each is a SEMANTICS bump).

**Cost now vs later.** Medium.

**Change justified now?** Later.

## A18. Scorer credibility
**Current mechanism and failure.** The v1 long-run scorer had vacuous checks, which have been fixed: v2 is gated and non-vacuous. The 190k run still uses v1 for continuity.

**Likelihood / impact.** n/a.

**Earliest problem.** Interpretation of the 120k/190k results.

**Preventive action.** Re-run 120k under scorer v2 before quoting the results externally.

**Cost now vs later.** CPU hours.

**Change justified now?** Yes, after this round.
