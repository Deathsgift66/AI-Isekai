# SPEC_catchup: deterministic, scalable catch-up for absent towns (decision D2)

Status: design and measurement only. No tracked file was changed. Code read at `4df03e8` (Round 7 integrated, SEMANTICS 6).
Measurements ran on a scratch export of that commit (`scratchpad/r7s/`), under `nice -n 19`, offline, with no model calls.
Every figure is labelled **measured** (with its script) or **estimated**.

Decision quoted: **D2.** "The 400-day catch-up cap is rejected as a permanent solution. Use a deterministic, scalable
catch-up: births, deaths, marriages, economics and deadlines all progress during an absence. A 20-year absence
represents 20 years."

Related findings: SIM-07 (G11 cap), XS-08 and XS-16 (ordering), SIM-18 (dropped spans), PER-13 (seq order versus time
order), SIM-04 and SIM-16 (split dependence).

---

## 1. Summary

1. **The cap goes.** Far towns are caught up by a **season-plan kernel**. This is a next-event (skip-ahead) simulation
   of the same daily rules. Every daily hazard (onset, recovery, decline, death, birth, an agenda choice, a courtship
   step) is a Bernoulli trial. The kernel draws the day of the next success from one keyed uniform with the geometric
   inverse CDF. It does not roll every day. The law of what happens is the same as the daily loop's; only the cost
   differs.
2. **Exact layers stay exact.** Calendar-driven work runs on its real due days only, through the same code: faction
   cadence, dues, refills, disputes, thread deadlines, jail releases. Trade keeps its exact daily rule in a tight loop.
   Only texture is summarised: agenda progress counters, faction signals heard by nobody, and minor news.
3. **Fate is sealed per plan.** A plan is computed once, from the town's state at its anchor: the start of a season,
   or the day the town became far. It is stored on the town and emitted lazily up to each sync point. One long sync
   then equals many short ones, which keeps the phase-40 split invariant.
4. **Causal order (XS-08).** Every obligation has an owner domain. Before the PC's own domain emits an event dated `t`
   that reads or changes a person of a far town, that town is synced to `t`. Processes that act only on a far town's
   own people move into that town's catch-up. The rule that results: no off-screen event of a town is ever appended
   with a date earlier than an event already recorded about its people.
5. **Bounded cost.** The budget is ≤ 25 ms CPU and ≤ 40 events per town-year for a 12-person town, all-in (estimated
   from the prototype and measured apply costs). That is linear in years and people, and independent of turn count.
   Today's uncapped daily simulation costs about 0.38 s and 115-155 events per town-year (measured).

---

## 2. Measurements (the current cost, to set the budget)

Scripts: `scratchpad/r7s/catchup_cost.py`, `apply_cost.py`, `prof_adv.py`, `catchup_at_scale.py`, `kernel_proto.py`.
Outputs: `scratchpad/r7s/run/catchup_long.jsonl`, `run/proto_400.json`, `run/proto_400_bias.json`, `run/scale30k.jsonl`.

### 2.1 Today's daily kernel, uncapped (`offscreen.advance` called directly), home town of 12 people (measured)

| Span | Seeds | Generate (CPU) | Apply via `Game.apply_offscreen` | Events | Event JSON |
|---|---|---|---|---|---|
| 30 days | 1 | 0.02 s | 0.15 s | 160 | 85 KB |
| 400 days (today's cap) | 1 | 0.14 s | 0.36 s | 381 | 190 KB |
| 5 years | 5 | 0.55-0.71 s | 1.0-1.6 s | 949-1,219 | 0.43-0.56 MB |
| 20 years | 5 | 2.42-2.86 s | 3.7-6.4 s | 2,270-3,086 | 1.08-1.40 MB |

**Per town-year (20-year runs):**
- generation: 0.12-0.14 s, which is 0.33-0.39 ms per simulated day;
- apply: 0.18-0.32 s, which is 1.9-2.2 ms per event;
- volume: 114-154 events, 54-70 KB.

The 400-day cap therefore costs about 0.5 s per return. An uncapped 20-year return costs **about 7.5 s CPU** before
the index and commit.

**Where generation time goes** (cProfile, 20 years, `prof_adv.py`):

| Part | Share |
|---|---|
| `lifecourse.day` | 52% |
| `trade_day` | 12% |
| `factions.day` | 10% |
| agendas and the rest | 26% |

About 300k keyed SHA-256 rolls are made: one per person, process and day.

**Where events come from** (20 years, 5 seeds):

| Kind | Count | Notes |
|---|---|---|
| `learn` | 728-1,586 | members learning faction signals |
| `faction` | 816-876 | |
| `claim` | 349-364 | |
| `agenda` | 114-194 | |
| `relate` | 50-99 | |
| `life` | 30-59 | |
| `economy` | 6-11 | |

**Faction signals and their learns are about 80% of the volume.**

**Apply cost is mostly per-event state copying** (`apply_cost.py`, same 3,010 and 3,086 events):

| Path | Cost per event |
|---|---|
| `Game.apply_offscreen` (one `project.apply`, so one `_copy`, per event) | 1.9-2.2 ms |
| one private copy plus in-place application (`project.replay(events, staged)`) | 0.11-0.14 ms |

The in-place path is **15-17x cheaper** and gives identical records (`same_records: true`). The index update still
needs per-event deltas (section 7, stage 0).

**At scale** (copy of a 30,000-turn campaign built on the current code; `catchup_at_scale.py`; see section 2.4).

### 2.2 What a 20-year absence should produce: the daily kernel as the reference (measured, 5 seeds, uncapped)

| Metric over 20 years | min-max | mean |
|---|---|---|
| births | 1-10 | 5.6 |
| deaths | 1-6 | 2.8 |
| weddings (court complete) | 6-11 | 8.0 |
| newcomers | 0-6 | 2.4 |
| illness onsets | 8-16 | 13.2 |
| living at the end (from 11-12) | 13-22 | 17.0 |

Today a 20-year absence gives 0 births and 0 deaths, against 3 and 4 at home (SIM-07). That is the defect D2 rejects.

### 2.3 Prototype of the skip-ahead method (measured, `kernel_proto.py`, 400 replicas x 20 years x 12 people)

The prototype implements the illness, death and birth rules of `rules/lifecourse.json` twice: as the engine's daily
loop, and as next-event skip-ahead. Segments are cut at birthdays, season starts and the person's own state changes.
The prototype is self-contained: it is not the engine.

| | daily | skip-ahead |
|---|---|---|
| CPU per person-year | 0.747 ms | **0.010 ms (74x less)** |
| deaths, mean (sd) | 3.292 (1.521) | 3.348 (1.547), z = 0.52 |
| onsets | 12.80 | 12.87, z = 0.23 |
| recoveries | 9.46 | 9.47, z = 0.03 |
| alive at 20 years | 8.71 | 8.65, z = -0.51 |
| age at death, two-sample KS | | D = 0.036 (1% critical value 0.063) |

**Power check:** with the skip-ahead recovery rate deliberately set to 0.85x, the same test fails. Deaths z = 3.40,
recoveries z = -3.55, KS D = 0.074, above 0.063 (`proto_400_bias.json`). So the test detects a 15% rate error at 400
replicas.

### 2.4 Catch-up at 30k turns (measured on a copy of `run/lc30k.db`, current code; Appendix A)

**Generation does not depend on history.** A 20-year advance of the home town costs 2.74 s on the 30k-turn state,
against 2.42-2.86 s on a fresh campaign.

**Apply does depend on it, through per-event copying:**

| Path | Fresh campaign | 30k-turn state |
|---|---|---|
| `_raw` | 1.9-2.2 ms per event | 2.8 ms per event |
| in place | 0.11-0.14 ms per event | 0.15 ms per event |

**Committed `/rest season` turns** (a 90-day near-town catch-up, index and commit included) cost 0.18-0.57 s.

**Game time.** The longcamp mix advances about 0.074 days per turn (day 2,221 at 30k turns), so:
- 120k turns are about 25 game years;
- 190k turns are about 39 game years (estimated, linear).

So 20-year absences are within reach of the contractual campaign length.

---

## 3. Design

### 3.1 Domains and tiers

- **Near:** the PC's settlement. Unchanged: today's daily `advance` every turn (fine texture, PC interaction).
- **Far:** a peopled settlement the PC is not in. It is caught up only by the season-plan kernel (3.3), whenever
  it is synced (3.5).
- **Dormant:** never peopled. Unchanged (`scale.populate` on first arrival, with ages pinned to today: SIM-11).

What the kernel must keep, and how faithfully:

| Class | State | Required faithfulness |
|---|---|---|
| A (canon that players and systems read) | alive or dead, ages, illness stage at return, births and children, partners and widowhood, successions, roles, master and apprentice, newcomers, trader coin and stock, improvements, stall openings, faction treasury, influence, offices and laws, thread and dispute stages, D1 estates | exact in law (same distribution as the daily kernel), checked statistically (section 5) |
| B (texture) | agenda progress counters, NPC-NPC relationship increments that do not change an outcome, faction signals and member learns for plans that never touch the PC, news below the salience bar | summarised; the net state equals the daily kernel's in law |

### 3.2 Layers of the season-plan kernel (`runtime/catchup.py`, new; reads the same rules files)

| Layer | Processes | Method | Cost driver |
|---|---|---|---|
| L1 calendar | faction weekly choice (`act_every_days`), step durations, monthly dues, refill (weekly and monthly), newcomer roll (monthly), dispute settling, thread lapses (G12 deadlines), jail releases, bars and laws `from_t` | run the existing functions (`factions.day`, `lifecourse._refill`, `_disputes`, `_lapse_threads`) on their **due days only**; the cadence is a pure function of the calendar | due days (about 64 per faction-year) |
| L2 hazards | onset; recovery (with healer and remedy multipliers); bedridden at `bedridden_after`; dying at `decline_days`; death roll (L5 room); births (couple alive, well, fertile, room); grown and graduated on birthdays; agenda choice (`choose_daily`), kind and target by trait weights among the options eligible that day; court, feud and mend steps (`daily`), reciprocity; abandon at `abandon_after_days` | next-event skip-ahead over a priority queue: draw `k = 1 + floor(ln U / ln(1-p))`; the hazard is constant on a segment, and segments end at birthdays, season starts and any state change of the person or of a coupled person (partner, target, healer present, L5 month); after a change, redraw from the change day (memoryless, so exact in law) | events, plus people x segments |
| L3 ledger | `trade_day` per seller and item; coin thresholds for `save_for` and `open_stall` completion; succession moves coin and stock | the exact daily rule in a tight loop with no proposals per day; it is day-local, so splits do not change it | sellers x items x days |
| L4 texture | agenda `progress` events, faction signal learns, low-salience news | not emitted. Instead: start and complete or abandon for each agenda; one `relate` per relationship step that the projector must see (court, feud and mend steps are kept, because the projector's recovery window and `count` make a net delta inexact); per-season coalesced `faction` events for treasury, influence and plan; individual `office` and `law` events; signals and learns kept **only** for plans whose effect targets the PC (warn, shun, bar, invite: nothing harmful arrives unforeshadowed); at most `news_per_season` (rules) news claims per town-season, the most salient first | |

**Intra-day order.** It is the daily loop's: trade, agendas, lifecourse (deaths), births, disputes, lapses, refill,
factions. The queue key is `(day, layer_rank, stable entity key)`, so ties resolve as they do today.

**Keyed draws.** Each draw is keyed `_rand(seed, process, entity..., anchor_day, segment_start_day, n)`. A sync day is
never a key, which is what makes the result independent of the split points.

### 3.3 Plans: sealed, stored, emitted lazily

- **Anchors.** A plan for town `s` is generated:
  - at each season start (`d % 90 == 0`; the calendar has 4 x 90 days) while `s` is far;
  - on the day `s` becomes far (the PC leaves; the departure turn's last event is the anchor).
- **Generation.** The kernel runs L1 to L4 from the town state at the anchor up to the season end. The result is a list
  of plan items `(day, rank, kind, people, params)`, plus the per-trader coin path that L3 needs for completion checks.
  L3 can instead be recomputed at emission, because it is split-invariant.
- **Storage.** The `advance` event that crosses an anchor also sets the town's `catchup` field to
  `{kernel, anchor_day, season, items_remaining, digest}`. Estimated size: about 10 items x 150 B, under 2 KB per
  stored plan. Today's projector already applies any change on an `advance` event. Section 6 narrows it to `sim_day`
  and `catchup` from SEMANTICS 7.
- **Emission.** A sync to day `D` turns the items dated at or before `D` into proposals:
  - Each proposal's `before` value is taken from the current state, so it is validated against what is now canon,
    including remote touches since the anchor.
  - If an item's precondition fails (the person is dead, the partner is already matched, someone was jailed by a
    touch), the item is dropped. That person's remaining items are then re-planned from that day, with a key that
    includes the day.
  - Child ids, claim ids and newcomer ids are allocated at emission, in order.
- **Arrival.** When the PC arrives (the town becomes near), items up to the arrival day are emitted and the rest are
  discarded. Nothing discarded was ever observed. From then on the daily kernel runs.
- **Why store the plan instead of recomputing it.** Recomputing needs the town state at the anchor, which means
  `store.state_at(anchor_seq)`. That costs 0.04-0.43 s at 12k turns (R7-P), and after a `rules_version` change it is a
  replay from genesis: estimated about 17 s at 190k turns (PER). A stored plan is about 2 KB and always available.
  The fallback (option B in section 8) is to recompute from `state_at`.

### 3.4 Statistical faithfulness by construction

- L1 and L3 run the same code on the same days, so they are identical, not just equal in law.
- L2 has piecewise-constant daily hazards, redrawn at every change point. This is the discrete-time next-event method:
  the joint law of every L2 event time equals the daily loop's. Coupling goes through the queue:
  - a death widows a partner and ends a couple's birth process;
  - a healer's death changes everyone's recovery rate from that day;
  - a wedding closes other courtships at their next step, as `_partnered` does today;
  - the L5 month cap rejects an event, and the person's trial resumes the next day.
- L4 changes only texture. Its net effects on class A state are produced through the same functions
  (`relate` steps, faction field values).

### 3.5 Sync and causal order (XS-08, XS-16)

**Owner domain of each time-driven obligation:**

| Obligation | Owner | Processed in |
|---|---|---|
| PC promises, debts and errands (`open_items`, `due_t`) | PC domain; touch set = the counterparty's settlement (D1: if the counterparty is dead, the estate or heir and their settlement) | `consequences`, in due-time order |
| PC tenancy (`paid_until`) | PC domain; touch set = the landlord's settlement | `home_life` |
| Watch cases against the PC, arrests across towns (SIM-03) | PC domain; touch set = the suspect's and the watch's settlements | `justice` |
| Faction standing with the PC, schedule fires on far factions' clocks | PC domain; touch set = the faction's home | `faction_standing`, `autonomy.settle` (schedules) |
| Conditions (injury healing) of far-town NPCs | far town | moved into the town's catch-up (L1, due day of the heal) |
| Rumour arrival as place talk (`rumor` events) | the place, which reads no person | unchanged (no person is touched) |
| `learn` by a far-town resident of news or witnessed talk | far town | the witness list is filtered to the living at sync; learns land in the town's catch-up |
| Thread deadlines (G12), inheritance disputes, last wishes | the anchor town of the thread | L1 of that town |
| Faction plans, dues, offices, laws, bars | the faction's home town | L1 |
| D3 quest milestones and deadlines (future) | the quest's anchor; touch set = its participants' settlements | L1 or PC domain, by owner |
| D1 NPC estates and debts between NPCs (future) | the debtor's town; touch set adds the creditor's | L1 |

**Algorithm for a turn's window `(t0, t1]`** (extends `Game.world_events` and `consequences`):

```
due = sorted(PC-domain items with due time in (t0, t1], key=(due_t, rank, id))
for item in due:
    for s in item.touch_set(staged):              # pure, from canon
        if s != near and sim_day(s) < day(item.due_t):
            staged = sync(staged, s, day(item.due_t))   # emits s's events dated <= item.due_t
    staged = resolve(item, staged)                # reads the synced state; D1 estate, the dead do not witness
staged = sync(staged, near, day(t1))              # today's offscreen()
```

**Second action in a newly entered town (XS-16).** `second_action` calls `sync(entered, day(t_action))` before
resolving.

**Off-screen dates.** Events of day `d` are dated `d * 1440`, as today. A sync to `day(t)` emits only dates at or
before `t`, and later syncs only dates after `sim_day * 1440`. So every settlement's off-screen events are appended in
non-decreasing date order. No town event is ever appended with a date earlier than a PC-domain event already recorded
about that town's people.

**Enforcement** (a new check in `consistency.check_state`, running on every commit; fail-closed in tests):
- for each event E of this turn touching an entity `x` whose settlement `s` is not near, `sim_day(s) >= day(E.t_start)`
  at the moment E was applied (`_raw` records it);
- no event names `x` as actor, witness or learner after `x`'s recorded death time.

In production a late sync drops the draft and records an incident (`world-step:late-sync`). The log oracle (5.4)
must see zero incidents.

**Split invariance.** Plans are sealed at anchors that do not depend on when syncs happen, and emission is lazy. So
`sync(s, a); sync(s, b)` equals `sync(s, b)` for any `a < b`. This is the property test of 5.3, extended from the
daily kernel (90 days today) to the plan kernel (decades).

### 3.6 Replay and dates

- **Events keep their true dates.** `t_start` is the simulated day; `seq` is commit order. The projector already takes
  `clock = max(clock, t_end)`, and atoms are bitemporal, so replay is unchanged and authoritative by `seq` (PER-13).
- **Consumers that order by time** must sort by `(t_start, seq)`. These are the chronicle, recency in recall, "while
  you were away" and `codex` timelines. A test pins it (5.6).
- **Coarse summary events** are dated at the true date of the last change they include. The per-span `economy`
  summary is dated at the sync day, as today. A coalesced `faction` event is dated at the season end, or the sync
  day if earlier.
- **Nothing in the kernel is replayed.** Proposals become ordinary events. `catchup.py` and `rules/catchup.json` stay
  out of `REPLAY_CODE` and `REPLAY_RULES`, just as `offscreen.py` is today.
- **Auditing.** The `advance` payload records `kernel` (for example `season-v1`) and `anchor_day`, so an auditor can
  regenerate a stored plan with the named kernel and compare its digest.

### 3.7 Cost bound

Per far town and year of absence: L1 is about 64 due days per faction plus 64 refill checks, and L2 is about 30 to 60
events plus one segment per birthday per person. L3 is sellers x items x 360 tight iterations.

**Estimated:**
- L2 per the prototype is 0.01 ms per person-year: about 0.15 ms per 12-person town-year.
- L3 is about 3-15 ms per town-year. This is the measured `trade_day` share of 12%, about 15 ms per year today; a tight
  loop should cut it to about 3 ms.
- L1 is about 1-2 ms.
- Emission is about 25-35 events per town-year.

**Applied with the batched in-place path** (stage 0): 0.11-0.14 ms per event measured, plus the index update
(Appendix A). That is about 5 ms per town-year.

**Budget** (enforced by test 5.5):

| | Target | Hard limit |
|---|---|---|
| CPU per town-year, generation and apply, excluding the index | 25 ms | 50 ms |
| Events per town-year | | 40 |
| CPU per person-year, generation | | 2 ms |

At the hard limit:
- a 20-year absence from a 12-person town is at most about 1 s;
- a 100-year absence is at most about 5 s, once.

None of it depends on the turn count: the kernel reads only the town's people, its factions and the anchored
threads.

**Optional trickle** (stage 4). After the turn has committed, sync the stalest far town by at most one season, while
the turn's engine time is under budget. Splits do not matter, so this changes no outcome. It turns every return into
O(1) and keeps all towns current for the XS-08 syncs. Estimated storage: about 30 events per town-year, which is
small next to about 1.4 events per turn.

---

## 4. Interaction with the other decisions

- **D1 (estates).**
  - A death in a plan emits the full estate procedure, through the same `_death` / `_succession` path as near towns:
    debts settled from estate assets before inheritance.
  - The XS-03 / XS-04 PC-debt case resolves through the PC-domain sync: at `due_t` the creditor's town is synced; if
    the creditor died earlier, the obligation already passed to the estate, so the default is recorded against the
    estate or heir, witnessed only by the living.
- **D3 (quests).** Thread milestones and deadlines get an owner domain (3.5). They progress during absences at their
  true dates. A thread whose prerequisites were met off-screen advances; nothing simply expires without its failure or
  alternative-resolution branch running.
- **D5 (marriage).**
  - The seeded mix (married, single, widowed, divorced, engaged, not interested) enters L2 as per-person states.
  - The courtship hazard uses whatever compatibility function D5 lands. The kernel calls the same eligibility and
    weight functions (`offscreen._eligible`), so a D5 change cannot drift between near and far.
  - The consistency suite (5.2) includes weddings, divorces and the partnered share.
- **D6 (laws).** Laws apply to NPCs in far towns:
  - violations are an L2 hazard per person per law;
  - detection and enforcement are L1 on the watch's cadence;
  - consequences go through the same functions.
  - Texture-level violations that nobody detects are not emitted.

---

## 5. Verification and test plan

### 5.1 Exactness of the method (fast; unit)

`test_catchup_kernel_law.py`:
1. **Analytic equality.** For each band and multiplier set, compute two things:
   - the probability that an illness episode ends in death, and the distribution of its length, from the daily chain
     (a small transition matrix: days ill x stage, raised to the power of the horizon);
   - the same from the skip-ahead formulas.
   They must agree to 1e-9. The same holds for the yearly onset probability and for a court's completion within
   `abandon_after_days` (16 states of mutual affection).
2. **Split keys.** A sync day is never part of any draw key (static check over `catchup.py` draw sites, plus a
   property test).

### 5.2 Statistical consistency with lived time (the D2 acceptance test)

`test_catchup_consistency.py`:
- **Reference:** today's daily kernel, kept as `offscreen.advance_daily`, called uncapped.
- **Candidate:** the plan kernel.
- **Inputs:** the same seeded town (brief_example, plus a populated far village and a city), run for N = 1, 5 and 20
  years.

| Metric (per town at N years) | Test | Tolerance |
|---|---|---|
| deaths, births, weddings, newcomers, successions, illness onsets, graduations | Welch z on means, one per metric | abs(z) < 3.3 (two-sided alpha about 0.001, Bonferroni across about 12 metrics) **and** abs(mean difference) <= max(10% of the reference mean, 0.25 of the reference sd) |
| alive, children, partnered share, mean age | Welch z | same |
| age at death, age distribution of the living, trader coin at the end | two-sample KS | D < c(0.001) x sqrt((n+m)/(nm)) |
| faction treasury, offices held, laws in force | z / chi-square | same alpha |
| improvements per trader, stalls opened | z | same |

- **Seeds:** 40 per arm in CI (the slow mark; estimated about 4 min: the reference costs 2.6 s per 20-year seed,
  measured), and 400 in a nightly job. The prototype shows that 400 replicas detect a 15% rate error (2.3).
- **Deterministic:** fixed seed lists, so a pass or a fail is reproducible, not flaky.
- **Teeth (mutation):** biased kernels must fail the CI slice. The mutants are recovery x0.85, birth x1.2,
  `court.daily` x0.8, a dropped L5 cap, and a healer factor ignored.

### 5.3 Split invariance and determinism

- **One sync equals many syncs.** For random split points, including mid-season and touch syncs, at 1, 5 and 20 years:
  `view` equality on every class A field, and identical event lists apart from `seq` and `turn`. This replaces the
  90-day-only `test_one_long_advance_equals_many_short_ones` coverage gap (SIM false assurance 2).
- **Hash-seed independence.** The same proposals under `PYTHONHASHSEED` 0, 1 and random.

### 5.4 Causal order (XS-08, XS-16)

- **Log oracle** over every catch-up test and the longcamp probes:
  - per entity, events in `seq` order have non-decreasing `t_start`;
  - nobody acts, witnesses, learns or relates as `a` after their own death time;
  - each settlement's off-screen kinds are date-monotone.
- **The XS_08 repro as a test.** The lender dies during the absence, before the debt falls due. The default is
  recorded against the estate or heir (D1), with no witness or resentment from the dead, and zero back-dated events.
- **The XS_16 repro.** "go to X and then give Y" never reaches someone the catch-up records as dead.
- **Mutations:**
  - remove the sync before `consequences`: the oracle fails;
  - remove the late-sync check: the strict test fails.

### 5.5 Cost bound

- `test_catchup_cost_is_bounded_per_year`: for a 20-year sync of the example town, events per town-year are at most 40,
  and CPU per town-year is at most 50 ms x a CI factor (3).
- `test_catchup_cost_is_independent_of_history`: the same sync on the seed state and on a synthetic 30k-event history
  (the `stream500` fixture extended, or a stored fixture) has a CPU ratio of at most 1.5.

### 5.6 D2 itself, and replay

- **A 20-year absence lives 20 years.** Across the 40 CI seeds, the sum of births is above 0 and the sum of deaths is
  above 0. Ages advance by exactly 20 years. `sim_day` equals the return day.
  - Replaces `test_a_long_absence_is_caught_up_for_at_most_the_cap_and_a_short_one_in_full`, which pins G11.
  - Removes `max_catchup_days`.
- **Replay:** `records(replay(events)) == records(live)` after a 20-year return; the checkpoint path equals the live
  state; `test_golden_replay_guard` passes with SEMANTICS 7.
- **Ordering consumers:** the chronicle and "while you were away" list back-dated catch-up events in time order.
- **Longcamp:** an `absence` probe (one 20-year far absence per 30k turns), plus the log oracle as a gated category.

---

## 6. SEMANTICS and compatibility plan

- **What must change in the projector.** Nothing, for correctness. Back-dated events already replay, and the stored
  plan rides on an `advance` change the handler already accepts.
- **SEMANTICS 7 (CATCHUP_SEMANTICS), recommended,** to keep "the projector is narrow" (phase 40, decision 2). For events
  stamped 7 or later:
  - `_h_advance` accepts changes only to the town's `sim_day` and `catchup`;
  - the town's `catchup` must be set by the event that crosses its anchor.

  Events stamped below 7 keep today's permissive path. `test_golden_replay_guard` will fail until the bump, as
  intended. Editing `project.py` changes `rules_version`: one full replay per campaign on first open. **Bundle this
  with the D1 and D7 projector changes** so campaigns pay it once.
- **Schema** (`runtime/schemas/event.schema.json`; not in `REPLAY_CODE`):
  - `p_advance` gains optional `kernel` (string) and `anchor_day` (integer);
  - `p_life.step` gains `graduated` and `took_trade`;
  - `p_faction.step` gains `dues` and `lineage`.

  **The last two fix existing drift.** On the 17k-turn scratch campaign, 70 `faction` events with step `dues` fail
  `chain.event_errors`, so `chain.doctor` reports schema problems on any real campaign. `graduated` and `took_trade`
  fail the same way whenever an apprentice graduates. The kernel emits all four.
- **Rules:** new `rules/catchup.json`, not hashed: `kernel_version`, `season_days: 90`, `news_per_season`,
  `trickle_ms`, `max_absence_years_per_turn` (a safety valve: 200; beyond it the remainder is synced on the next turn,
  which is still split-invariant). `max_catchup_days` is removed from `agendas.json`.
- **Older code** opening a campaign with SEMANTICS 7 events: the existing `NewerCampaign` write guard and compatibility
  canary apply (`bridged`, at the first such event).

---

## 7. Staged implementation

| Stage | Content | Behaviour change | Exit gate |
|---|---|---|---|
| 0 | (a) Batched apply for off-screen proposals: one private copy, in-place application, per-event deltas for `index.update` instead of full before and after states (measured 15-17x on apply). (b) Schema drift fixes (`dues`, `lineage`, `graduated`, `took_trade`). (c) Keep the daily kernel as `advance_daily` and add the metrics module for 5.2. | none (same events) | the records-equality test; the index after a batched catch-up equals a rebuild |
| 1 | Causal sync (3.5) with today's daily kernel: owner domains, `Game.sync`, sync before PC-domain touches, far-town conditions and learns moved into the town's catch-up, the `check_state` causal check, and the XS-08 / XS-16 tests. The cap stays. | new events only; no replay impact | 5.4 green; XS_08 and XS_16 repros pass |
| 2 | The season-plan kernel for far towns (L1 to L4, stored plans, lazy emission, arrival discard), behind `rules/catchup.json` `kernel: "season-v1"`; SEMANTICS 7; cap removed | far-town catch-up becomes years-faithful | 5.1, 5.2 (CI slice), 5.3, 5.5 and 5.6 green; mutation teeth |
| 3 | Gates: the nightly 400-seed consistency job, the longcamp absence probe and log oracle, a cost probe at 120k and 190k turns (validation step 4 of the owner's order) | none | nightly green; probes within budget |
| 4 (optional) | (a) Trickle sync. (b) Near-town lifecourse on the same plans, so fate does not depend on where the PC is: the daily loop executes plan items plus PC interventions, and a remedy re-plans that person from that day, keyed by the day | near-town realisations change for future days only | 5.2 and 5.3 with near-town segments |

---

## 8. Risks and options

| Risk | Effect | Mitigation |
|---|---|---|
| Kernel drift: a rule change lands in the daily loop but not in the kernel | far towns diverge from near towns | the kernel calls the same functions (`_eligible`, `onset_yearly`, `band`, `trade_day`, `factions` steps); 5.2 runs in CI whenever `lifecourse.json`, `agendas.json`, `factions.json`, `economy.json` or the modules change |
| Coupled processes handled at the wrong instant (L5 cap, healer presence, remedy use, partner illness) | small bias | redraw at every coupling change (3.4); a 5.2 metric per coupling; mutation teeth |
| Fate depends on presence: the near town runs the daily kernel, far towns the plan kernel | a town's unobserved future can differ with where the PC is | both are exact in law, so there is no bias; stage 4(b) unifies them. Document until then |
| Stored plans go stale after a remote touch | a planned step contradicts a newer fact | re-validate every item at emission; re-plan the touched person; class A remote touches are rare (deadlines, heirs) |
| A very long absence or a huge town | latency of seconds | the hard budget (50 ms per town-year); the `max_absence_years_per_turn` valve; trickle (stage 4) |
| Texture summarised | fewer "the smith got his oven" lines after long absences | top-k news per season; "while you were away" built from class A diffs, as today |
| `seq` order is not time order (PER-13) | wrong order in timelines | `(t_start, seq)` sort and its test (5.6) |
| Statistical test thresholds | a false alarm after a legitimate rule change | fixed seed lists, so results are deterministic; Bonferroni alpha; a failing metric names the process to inspect |
| Option B (no stored plan: regenerate from `state_at(anchor_seq)`) | no plan field and no SEMANTICS 7 for it; 0.04-0.43 s per mid-season resume at 12k turns; a full replay after a rules change | keep as a fallback if the owners prefer computing to storing |
| Option C (accept that the result depends on the split) | simplest | rejected: it contradicts the phase-40 split invariant and the lifecourse sealed-fate rule, and SIM-04 shows the owners treat split dependence as a defect |

---

## Appendix A. Catch-up at 30k turns (measured; `scratchpad/r7s/run/scale30k.jsonl`)

The campaign is a fresh `benchmarks/longcamp.py` run on `4df03e8`. It reached 30,000 turns in about 36 min under
`nice -n 19`. All six regular probes passed the gate. The extra "done" row FAILs only `no_leak:surfaces_nonempty`,
which is an empty final window. The ungated `recall:intro` check fails from 20k turns.

The measurements below ran on a `VACUUM INTO` copy, with no commit except the rest turns.

**Campaign state:**

| Item | Value |
|---|---|
| open | 0.47 s CPU |
| head seq | 44,304 |
| atoms | 75,361 |
| game day | 2,221 |

**Catch-up of the home town:**

| Span | Events | Generate | Apply via `_raw` | In place |
|---|---|---|---|---|
| 400 days (today's cap) | 106 | 0.119 s | 0.143 s (1.35 ms per event) | 0.008 s |
| 20 years (uncapped, daily kernel) | 1,862 | 2.742 s | 5.261 s (2.83 ms per event) | 0.274 s (0.147 ms per event) |

The town after 6 game years has fewer agenda events than a fresh one (the SIM-06 stagnation), so it has fewer
events per year.

**Committed turns:**

| Turn | CPU |
|---|---|
| `/rest season` x3 (near-town 90-day catch-up, index and commit included) | 0.18 s, 0.26 s, 0.57 s |

**Budget derived:**
- **Today's uncapped daily kernel** costs about 0.14 s to generate plus 0.26 s to apply per town-year at 30k turns.
- **The plan kernel's hard limit** is 50 ms per town-year all-in (the index excluded), with a target of 25 ms. That is
  at least 8x below today's uncapped cost. Most of the saving comes from emitting about 30 instead of about 100-150
  events per town-year and from the in-place apply; the rest from the skip-ahead hazards (74x on the lifecourse
  share in the prototype).
