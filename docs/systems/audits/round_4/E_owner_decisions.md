# E. Owner decision register (Round 4)

On 2026-11-05 the owner delegated all pending decisions to the engineering lead for this audit: "Make all decisions
and fixes needed while I am gone". Each entry records the question, the options, the decision taken, why, and whether
it is implemented. Every decision can be revisited; each one is a small, reversible change, guarded by tests, or a
documented policy.

Legend:
- **Impl**: implemented in this round.
- **Doc**: a policy recorded here, with no code needed yet.
- **Later**: deferred deliberately, with the reason.

## Game design

| # | Question | Options | Decision | Why | Status |
| --- | --- | --- | --- | --- | --- |
| G1 | NPC traits drift one way (warmth/caution only rise) | (A) leave; (B) slow reversion to the seeded baseline; (C) bidirectional rules; (D) caps | **B + D**: a trait that has not been reinforced for ~180 game days relaxes one step toward its seeded baseline; gifts count once per day for adaptation | Keeps arcs earned by repeated experience but lets people soften or harden back; stops cheap permanent shifts | Impl (round 4 design batch) |
| G2 | The trust ladder rewards debts, not kindness | (A) sustained affection yields trust; (B) slow the ladder; (C) rename | **A**: affection at 3 held for 30 days gives trust +1, capped by the daily budget | Kind players can become trusted friends without a borrow/repay loop | Impl |
| G3 | Time never heals or erodes relationships | (A) harm axes decay after quiet days, trace kept; (B) apology needs a deed; (C) permanent | **A**: resentment and fear ease one step after 60 quiet days (no new offence), down to 0, never below; the trace and memory remain ("forgiven, not forgotten") | Believable long arcs; the record of what happened is untouched | Impl |
| G4 | Secrets almost never reachable (holders rarely alone) | (A) "step aside" verb; (B) count only awake, non-co-resident bystanders; (C) hint | **B + C** | Smallest change that makes the existing secret mechanics reachable | Impl |
| G5 | Multi-speaker scenes | (A) document; (B) bystander beat; (C) crowd speaker | **A** for this release | Needs live-model evaluation of the prose first | Doc |
| G6 | Friends never refuse (no value or fear veto) | (A) accept; (B) value/fear veto term; (C) contradiction flips | **B**: a request that conflicts with the NPC's stated values or fears gets a negative term, so even friends can say no | Individuality and believability | Impl |
| G7 | Towns depopulate; vacated roles never refilled | (A) leave; (B) apprentices/children fill roles; (C) arrivals | **B + C**: an adult apprentice or child takes a vacated trade, and a newcomer arrives when a settlement falls below its seeded adult population (at most one per month) | A world that persists for decades | Impl |
| G8 | "Ends sentences with questions" voice tic contradicts the no-closing-question rule | remove; exempt | **Remove the tic** from the seeded list | Prompt rules and voice cards must not conflict | Impl |
| G9 | Unbounded lifespans | old-age hazard; leave | **Old-age hazard**: illness onset grows with age after 65 | NPCs alive at 100-121 break the world's realism | Impl |
| G10 | Faction politics freeze after the first decade | dues income; leave | **Dues**: each faction gains a small monthly income per living member, under the existing treasury cap; rest between plans raised from 14 to 60 days so dues do not turn into constant market-cornering chatter (measured ~600-700 faction events per decade with 14 days) | Lets rivals act again; bounded by the cap (HR-11 style) | Impl |
| G11 | Long absences beyond 400 days are only partly simulated | closed-form; raise cap; accept | **Accept for this release, documented**: absences over a year catch up the most recent 400 days | A closed-form life simulation is a feature-sized change; rare for normal play | Doc / Later |
| G12 | Seeded main threads (want, regret, left-behind) never advance or lapse | implement lapse; leave | **Implement lapse**: when a thread's deadline passes with no progress it closes as missed, with a news line and a chronicle entry | Removes false agency; small and event-sourced | Impl |
| G13 | Heir inherits criminal record and bans? | inherit; reset | **Keep the earlier default**: open cases close at death and bans do not pass; reputation passes at half weight (lineage) | The heir is a different person; PC death only comes from a confirmed risk, so it is not a cheap reset | Doc |
| G14 | `search` creates money from nothing | cap; remove | **Cap**: a location yields coin at most once per week | Keeps discovery while closing the faucet | Impl |
| G15 | Skills reach expert in ~84 turns | daily practice cap; leave | **Daily practice cap per skill** (rules tunable) | Progression stays meaningful over long play | Impl |
| G16 | Hooks repeat (4-5 keys) | content work; cooldown | **Longer per-key cooldown now**; new hook content is later work | Content needs design and live prose | Impl (cooldown) / Later |

## Product, operations and billing

| # | Question | Decision | Status |
| --- | --- | --- | --- |
| P1 | Hosting topology | **One owning host per campaign** (shard owner, local SSD, log shipping). No shared network storage for SQLite; PostgreSQL only if this fails at scale | Doc (service build) |
| P2 | Retention of diagnostic data | **Refused and rate-limited request rows are deleted after 24 h; failed rows after 30 days (usage rows kept). Full scene metadata is kept for the newest 256 scenes; older metadata is compacted into the campaign file later (C1). Authoritative history is never deleted** | Impl (C3 pruning) / Later (C1) |
| P3 | Billing semantics | **Per account** (service layer); **`/renarrate` counts against the premium allowance and is capped at 10 a day**; turns played while the provider breaker is open are not billed; failed-turn spend stays with the operator | Impl (renarrate) / Doc (rest) |
| P4 | 120k wording and behaviour at the limit | **Play continues past 120,000 turns**; a one-time notice at 110,000 turns offers export; marketing wording follows production report 6.8, without promising recall accuracy | Impl (notice) / Doc |
| P5 | Backup RPO/RTO | **Incremental shipping, RPO ≤ 1 min, RTO ≤ 15 min per campaign** (service build) | Doc |
| P6 | Release policy for rule changes | **Split the version** (SEMANTICS integer + replay-read tunables hash), stamp the writer, and use event-time semantics for changes to how the past projects | Impl (replay batch) |
| P7 | Export | **Data file plus a Markdown story at launch**; EPUB later | Later (before paid launch) |
| P8 | Provider strategy | **One provider with template fallback**; evaluate a second before scaling | Doc |
| P9 | Load tests L1-L9 | **Required before any capacity claim**; run before beta with a simulated provider | Doc |
| P10 | History out of memory (R-01) | **Not now**: chunked history cut the per-turn copy cost. Long campaigns (>50k turns) go to a dedicated worker pool with a memory limit; revisit before marketing 120k | Doc |
| P11 | Stale intents | **Clients send `base_turn`**; the server refuses a stale request unless only off-screen events happened in between | Doc (API) |
| P12 | Encryption and deletion | **Per-campaign keys for backups and exports** before promising deletion from backups | Doc |
| P13 | Live-model evaluation spend | **Not authorised by this delegation**: it spends money. The protocol is ready (security report section 6; agency report) and waits for explicit approval | Blocked on owner |
