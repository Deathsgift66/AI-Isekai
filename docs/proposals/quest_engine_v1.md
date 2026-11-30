# SPEC: story and quest progression engine (D3)

Status: DESIGN ONLY. Base: integrated tip 4df03e8 (SEMANTICS 6). Cites D1, D2, D3, D9, D10b and the R7-I, R7-C, W7 QST/ECO and R6 LIT findings.

## 0. Problem and core choices

Today there is no quest engine (QST §1). There are six separate thread machines. Each one is a string `stage` that `thread_update` sets with no checks. The three seeded anchor threads can only go `open -> missed`. `seed.STAGES` is never used, and `clock` is never written, so the G12 "progressed" guard is dead code (QST-22). Several kinds leave zombie threads behind (QST-04, 06, 14, 23).

Core choices:

1. **One graph per thread, copied into the thread entity when the thread is created.** A thread carries its own small node and edge graph (6-10 nodes) and its role bindings. Replay validates transitions against the copy in the entity, never against `rules/`. Changing the shapes in `rules/quests.json` therefore never changes replay, and `quests.json` stays out of `REPLAY_RULES`.
2. **Generated, never authored.** The shapes are generic archetypes kept in `rules/quests.json`, in the same way `SECRET_SHAPES` and `FACTION_SHAPES` live in `seed.py`. Each shape is instantiated from canon: the seed anchors, `emergence.need_of`, `agenda` kinds, and faction plans. Every role is bound to an entity id that exists. No campaign has a hand-written script.
3. **Progress comes only from canonical events.** An edge fires on a typed event pattern (kind plus payload fields resolved through the role bindings) or on a closed predicate over state. `utterance`, `attempt` prose and narration can never trigger an edge.
4. **A deadline is a turning point, not an expiry.** A time-based edge leads to a node where the world acts: the crisis happens, the thread passes to someone else, or the thread reaches an outcome that has consequences. A thread never reaches a terminal node without an outcome and at least one consequence event.
5. **One new event kind, `quest`, which is strict from its first event.** No change to any existing kind's projection, so no SEMANTICS bump in stages 1-3. Rewards move inside the `quest` resolve event, so the projector itself enforces "exactly once" and "zero-sum".
6. **Players take on work only through R7-I offers** (`offer_kind: "quest"`, accepted by id on a later turn). Accepting creates an ordinary `promise`, so D9 trust (`adaptation`, `affect`, `relationships` on `fulfil` and `break_promise`) works with no new code.
7. **Two tiers.** A one-step errand stays an `open_item` (tier 0, as it is today). A thread with a graph (tier 1) is used only for work with two or more milestones, travel, a third party, or a world clock.

## 1. Data model

A thread entity (`type: "thread"`). Existing fields are kept, and the new fields are set by `create_entity` or by `quest:attach`:

```jsonc
{
  "id": "THR-000123", "type": "thread", "kind": "anchor|errand_chain|agenda|counterplot|faction_work|last_wish|...",
  "arc": "anchor.regret@1",            // shape id and version: provenance only, replay never reads rules
  "scope": "personal|local|regional", "name": "...", "visibility": "...",
  "bind": {"pc": "PC-1", "giver": "NPC-7", "subject": "NPC-9", "other": "NPC-4", "place": "LOC-3",
           "town": "LOC-1", "claim": "CLM-12", "faction": "FAC-2", "item": "ITM-5"},
  "graph": {
    "nodes": {"n0": {"phase": "open"}, "n1": {"phase": "lead", "hint": "h_meet"},
              "t_with": {"phase": "turn"}, "win": {"phase": "close", "outcome": "success", "effects": [...]},
              "repeat": {"phase": "close", "outcome": "alt:repeated", "effects": [...]},
              "fail": {"phase": "close", "outcome": "failed:let_down", "effects": [...]}},
    "edges": [
      {"id": "e1", "from": "n0", "to": "n1", "on": {"kind": "learn", "match": {"entity": "pc", "claim_id": "claim"}}},
      {"id": "e2", "from": "n0", "to": "n1", "when": {"rel": ["subject", "pc", "trust", ">=", 1]}},
      {"id": "w1", "from": "n1", "to": "repeat", "after_t": "deadline", "world": true},
      {"id": "d1", "from": "*", "to": "grave", "when": {"dead": "subject"}, "world": true}
    ]},
  "stage": "n1",                        // current node id; its phase is one of seed.STAGES (open, lead, turn, close)
  "reached": ["e1"],                    // milestones: edge ids taken, append-only
  "clock": 1,                           // len(reached): the G12 field, now live
  "entered_t": 123400, "due_t": 140000, // due_t: earliest time-based edge out of the current node (lets catch-up skip days)
  "terms": {"offer": "OFR-000412-NPC-7", "promise": "OI-88", "payer": "giver", "reward": {"copper": 12}},
  "outcome": null,                      // success | alt:<id> | failed:<id> once terminal
  "origin": {"source": "anchor|need|agenda|plan|death|thread", "ref": "<id>"}, "parent": null
}
```

- **Stages as a graph.** `nodes` and `edges` form a DAG. The wildcard `from: "*"` stands for every node that is not terminal, and is used only for death edges and edges that make a thread unreachable. A node is terminal if and only if its phase is `close`. Re-binding (§5) is the only loop, and its count is capped (`rules/quests.json` `max_rebinds`, 2).
- **Prerequisites** are `when` predicates on an edge, or `requires` on a whole shape (checked when the shape is instantiated). The predicate set is closed and has 14 members, evaluated by `quests.py` against canon:
  - `alive(r)`, `dead(r)`, `at(r, place_or_town)`, `met(pc, r)` (from `names_known`), `knows(r, claim_r)` (an open belief);
  - `has(r, itype_or_item, n)`, `rel(a, b, axis, op, n)`, `item(promise_r, status)`;
  - `stage(thread_r, [..])`, `office(faction_r, town_r)`, `law(town_r, id)`, `standing(faction_r, op, n)`, `member(pc, faction_r)`, `elapsed(days)`.
  
  The combinators are `all`, `any` and `not`. The language has no free text and no regular expressions.
- **Milestones** are the edges taken (`reached`). The journal shows them, and `clock` counts them.
- **Branch conditions.** A node may have several out-edges. They are tested in list order: the first that matches wins, with one transition per thread per triggering event, and at most `max_hops: 3` chained transitions per turn.
- **Failure conditions** are edges to `failed:*` terminals. They are triggered by `break_promise` on `terms.promise`, by a hostile act against the giver (`relate` with an axis below a threshold, or `damage` by the PC), or by the shape's own clocks.
- **Alternatives** are edges to `alt:*` terminals: another hand, the grave, a cold trail, or the plan winning. Every shape must have at least one `success`, one `alt:*` and one `failed:*` terminal (a static check at instantiation).
- **Liveness (static check).** From every non-terminal node, some terminal or rebind node can be reached through edges marked `world: true`, meaning edges that need no action from the PC: a time-based edge or a death edge. A thread therefore always ends with an outcome, and no zombie threads remain.

## 2. Generation (seed, emergence, factions, NPC goals)

All generation is a pure function of `(seed, state)` using `random.Random(f"{seed}:quest:<purpose>:<ids>")`. It never calls the global `random`.

### 2a. Seed anchors: reviving `seed.STAGES`

`seed.py` output does not change, so the golden seed fixtures stay untouched. On the first turn, `quests.attach_anchors(state, seed)` emits one `quest:attach` per seeded anchor thread. For an old campaign it does this at the next turn after the upgrade. Each attach copies a graph whose node phases come from `seed.STAGES = ["open", "lead", "turn", "close"]`, so `STAGES` becomes the phase vocabulary that the journal and the narrator use. Once a thread has a `graph`, `lifecourse._lapse_threads` no longer touches it: G12 keeps only legacy threads without a graph.

| Anchor | Bindings (all from seed canon) | open -> lead | lead -> turn | close outcomes |
|---|---|---|---|---|
| **want** (personal) | `giver` = `major[0]`; `claim` = the giver's seeded secret; `place` = the giver's location | `knows(pc, claim)` or `rel(giver, pc, trust, >=, 2)` | the giver makes a code offer: the want at a price, taken from the giver's `need_of` or seeded secret shape (keep the secret = a `keep_secret` promise; pay = a debt; a deed = a sub-thread). The PC accepts by offer id. | `success` on `fulfil(terms.promise)`; `failed:broken` on `break_promise`. If the giver dies or leaves, a `rebind` hands the want to a new giver: the living NPC in town with the PC's highest trust who can satisfy the same need kind. After `max_rebinds`, `alt:set_aside`, which records a chronicle line and a PC memory claim. Time **never** closes a want. A `world` edge after `want_rekindle_days` (180) without a lead produces a rebind, not an expiry. |
| **regret** (local) | `subject` = `major[1]`, `other` = `major[2]`, `deadline` = the seeded `deadline_t` | `met(pc, subject)` and (`knows(pc, subject secret)` or trust >= 1) | the subject's code offer of help (their `need_of`, or a debt or open_item between `subject` and `other`) is accepted. Fallback when no need exists: "stand with them", which is `at(pc, subject.loc)` at the deadline. | Crisis at `deadline` (`world`): if the PC committed, success on `fulfil` and failure on `break_promise`; if not, `alt:repeated`, where the regret plays out by the secret's shape (the debt defaults: `break_promise` on the subject's own item to `other`, a `relate` loss between subject and other) and an `agenda:mend` follow-up thread spawns. Death of the subject leads to `alt:grave` (a keepsake through the estate, D1). |
| **left_behind** (regional) | `town` = `far`. `kin` is created at attach by `create_entity` in `far` (names.py, purpose `left_behind`), so the person has a persistent identity and history (D10b). `claim` is a news claim about `far` planted by the attach. | `knows(pc, claim)` (overheard through the existing far_talk and news hooks) or `at(pc, far)` | `at(pc, kin.loc)` with `kin` alive, triggered on a `move` event | `success:reunion` if trust >= 1 after the meeting, or if a reunion offer is accepted. `alt:refused` is a deterministic choice by the kin, from traits and relationship. `alt:grave` if `kin` is dead (resolved by the D2 catch-up when `far` is simulated). A `world` edge after `regional_rekindle_days` handles a kin who moves away: a rebind of `kin.loc` plus a news claim, never an expiry. |

When the PC dies, the heir takes over all three anchors through `quest:rebind` (role `pc`), which also fixes QST-02.

### 2b. Emergence hooks (`emergence.need_of`)

A need whose only supplier is in another settlement, or that needs a third party (a remedy from the healer in another town), becomes an `errand_chain` thread offered through R7-I. Its milestones are `transfer(source -> pc, itype)`, then `move` into the giver's town, then `transfer(pc -> giver, itype)`, which triggers `fulfil`. A need with a local supplier stays a tier-0 errand, exactly as today.

### 2c. Faction plans (`factions.py`)

- **Counterplot (world-only).** When a plan step's signal becomes a claim that the PC learns (`learn` with the plan's claim), a `counterplot` thread binds `pc`.
  - `success:exposed` on the `faction` event with step `expose`, which `FAC.expose` already emits.
  - `alt:plan_won` on `plan_done`.
  - `alt:complicit` if the PC joins the faction while the plan is running.
  - Before the PC knows of it, the thread is not a PC thread: it is invisible and does not count toward the cap.
- **Faction work (offered).** It is offered when `standing(faction) >= standing.work` or the PC is a member, and it is derived from the current plan's `needs`:
  - `corner_market`: supply goods to a member;
  - `win_office`: `tell` the faction's public claim to 3 non-members, as `tell` events with that claim id.
  
  The reward is paid by a living member (the office holder, else the highest-ranked member) from that member's own purse. The treasury stays an abstract ledger and is never converted into coin (ECO-11).

### 2d. NPC goals (`agenda` kinds and `psychology.goals`)

The existing agenda kinds map to shapes:

- `feud(a, b)` -> **mediate**: `success` when `rel(a, b, warmth, >=, 0)` after acceptance; `alt:sided` if the PC acts on a hostile axis toward one side; `alt:cooled` at the agenda's `abandon_after_days`; `alt:blood` if either side dies.
- `mend` and `court` -> **carry**: `transfer(pc -> other, token)`.
- `save_for` and `open_stall` -> **purse**: a loan, or supplying goods.

These shapes are offered only when the agenda hook is already perceivable (`opportunity` `agenda` motif).

## 3. Progress detection (code checks it against canon)

- **On a turn.** After `Game.stage` stages the action, `quests.react(staged, events)` runs. It builds a `kind -> [(tid, edge)]` watch table from the active threads, cached until the next `quest` event. For each staged event in `seq` order, it finds the `on` edges whose `match` (payload fields and participants, with role names resolved through `bind`) equals the event, then tests `when` on the state after the event. Each hit becomes a `quest:advance` or `quest:resolve` proposal with `causes: [event seq]`.
- **During the day and off-screen.** `quests.day(cx, d, at)` runs inside `lifecourse.day`, right after `_lapse_threads`. It looks only at threads with `due_t <= end of day` (time edges), and at threads one of whose bound roles changed status today (death and departure edges, read from `cx.v["status"]`). Each time edge fires at its exact `at = entered_t + after`, not at the chunk boundary. A 1-day advance and a 50-day advance therefore produce the same transitions (the QST-18 class). Long absences (D2) cascade in `(at, tid, edge id)` order.
- **Allowed trigger kinds:** `move`, `transfer`, `learn`, `tell` (claim id), `relate`, `fulfil`, `break_promise`, `status_change`, `sentence`, `faction`, `life`, `keepsake`, `discover`, `quest` (a linked thread's resolution).
  - Never `utterance`, `attempt` or `author`.
  - Model prose cannot reach canon (the turn engine rule), so it cannot advance a thread.
- **Reachability check** (dynamic, once a day per active thread). If every path to `success` needs a role who is dead, departed or unbound, then the first `world` alternative edge that applies fires. For example, a mystery whose reachable evidence falls below the threshold resolves as `alt:cold` (the QST-14 class).
- **Authorisation (R7-I ledger).** A `quest` event that touches the PC is authorised by `offer` (with `terms.offer` as the reference) when the thread was accepted, and by `simulation` for world edges. `quest` is added to the `rules/agency.json` ledger table.

## 4. Consequences and rewards

A terminal node's `effects` form a closed, typed list. `quests.consequences` compiles them into existing kinds, each with `causes: [resolve seq]`:

| effect | compiled to | notes |
|---|---|---|
| `relate {a, b, axis, delta}` | `relate` | for the PC and giver, D9 trust also comes from the `fulfil` or `break_promise` on `terms.promise` |
| `news {template, about, sensitivity}` | `claim` + `place_claims` through the rumour path | reputation follows, because `consequence.py` reads beliefs and place claims |
| `standing {faction, delta}` | `faction` (`pc_standing`) | within `FACTION_PATHS` |
| `reward` | inside `quest:resolve` (`pay` changes) | see below |
| `keepsake {item}` | `keepsake` | an existing unique item only |
| `spawn {shape, bind_map}` | a new thread (`create_entity` with graph) | subject to §8 pacing; `parent` is set |
| `world {op}` | `status_change` (departs), `agenda` (mend/feud), `schedule` | a closed list; no law or office changes (those stay with faction plans) |

**Rewards and conservation (W7 ECO).**

- The terms are fixed in the offer: `reward <= reward_share (0.5) x the payer's coin when the offer is made`.
- At resolution, the `quest:resolve` event carries `pay` changes: `payer.inventory.k -= n` and `pc.inventory.k += n`, with `n = min(terms, the payer's current holding)`.
- The projector checks that each inventory key's changes sum to zero, that the payer is `bind[terms.payer]` (or that person's estate holder), and that the thread goes from non-terminal to terminal in this event.
- Any shortfall becomes a `promise` of kind debt (holder `payer`, counterparty `pc`). It then falls under D1: it passes to the estate and is settled before inheritance.
- Nothing is minted. A reward can only be paid once, because a thread can enter a terminal node only once.
- `quest` is added to `INVENTORY_KINDS`. Only new events carry that kind, so old projection is unchanged.

## 5. Failure, alternatives and deaths (D1)

| trigger | result |
|---|---|
| The PC breaks the bound promise, or renounces the work (`journal drop <n>`, an explicit code command) | `break_promise` -> `failed:*` with its effects (D9 trust loss and news) |
| The giver dies **and the work served only the giver** | `alt:giver_dead`. The promise is closed by `quest:release` as `released`, a no-fault close with no trust penalty. If the PC had already reached the success milestone but was unpaid, the reward becomes a debt owed by the estate (D1). |
| The giver dies **and the purpose survives** (family matter, faction work, a want) | `quest:rebind` from giver to heir (lifecourse `_succession` order) or to the faction's office holder. The `terms.promise` counterparty moves with it (the QST-01 fix, D1: obligations pass to the estate or heir, and none is erased). |
| The target or subject dies | the shape's `alt:*` (grave, cold, blood, justice by other hands). If the PC killed them, the shape's `failed:*` or `alt:*` that applies to a PC-caused death (D4 deaths are `status_change` with a cause). |
| The PC dies | `quest:rebind` of role `pc` to the heir for every active thread, and the holder of every PC-held quest promise moves to the heir (QST-02) |
| No path to success remains | the reachability check fires a `world` alternative (§3) |
| A time edge fires | a turning node or an outcome with consequences. `missed` with no effects is never produced for a graph thread |

Existing zombie classes (QST-04, 06, 14, 23) disappear for threads that have a graph. Stage 4 migrates `last_wish`, inheritance, mystery and case onto graphs.

## 6. What the player sees (journal and narrator lines, R7-C)

- **Journal.** `journal` is a code command in `play.py` that calls `quests.journal(state, pc)`. It makes no model call. For each PC thread (active first, then the last 10 closed) it shows:
  - the name and phase (`Open`, `Following a lead`, `At a turning point`, `Closed: <outcome>`);
  - the people involved, with names masked from `names_known` (CTX7-04 single edge);
  - the milestones reached, with dates;
  - visible next steps: the `hint` of each out-edge, but only when every role and claim it names is something the PC knows;
  - a deadline, only if the PC learned it (offer terms or a claim).
  
  Nothing the PC has not perceived is shown.
- **Narrator.** Add a typed `ThreadFact(ref: Ref(entity, tid), phase, line_id, roles: tuple[Ref])` to `context.SceneSnapshot`.
  - A transition this turn goes in as `Executed`, so it may be narrated as having happened.
  - Otherwise, at most one active thread line per scene appears as a `ConfirmedFact`, and only when one of its bound roles is present or its place is here.
  - The text comes from `rules/quests.json` phase templates and is rendered at the single masking edge.
  - This replaces the generic `thread_echo` ("seems preoccupied") with a line specific to the phase.
  - The model never sees an edge's conditions or any unreached node.

## 7. Event kinds, schema and replay

One new kind, `quest`, with `payload.op`:

| op | payload | projector checks (`_h_quest`) |
|---|---|---|
| `attach` | thread, arc, graph, bind, stage, due_t | the thread exists and has no graph; the graph is well-formed (endpoints exist, terminals present, liveness); bound ids exist and bound people are alive; changes set exactly these fields |
| `accept` | thread, offer, promise | the promise exists, is open, and has holder = `bind.pc`; sets `terms` |
| `advance` | thread, edge, from, to | the edge is in the thread's graph; `from == stage`; `to` is not terminal; changes: `stage`, `clock` +1, `reached` add, `entered_t`, `due_t` |
| `resolve` | thread, edge, outcome, payer | as for advance, but `to` is terminal, `outcome` equals the node's outcome, and `pay` changes are zero-sum between `bind[payer]` and the PC |
| `rebind` | thread, role, from, to, reason, items | `to` exists and is alive (or is the heir); `rebinds < max_rebinds`; the holder or counterparty of the listed open_items changes in the side table |
| `release` | thread, item_id | the item is open and is `terms.promise`; status becomes `released` |

- **Schema and registration.** Add `quest` to `event.schema.json` and to the kind enum, `HANDLERS`, `POST_M1_KINDS` and `INVENTORY_KINDS`.
- **Replay.** These are new kinds only, so there is **no SEMANTICS bump**. `rules_version` changes because `project.py` changes (IMPL8 rule). The golden guards and seed fixtures stay unchanged, because attach happens at the first turn and not in `seed.py`.
- **Stage 4 (optional) needs a bump.** It defines `QUEST_SEMANTICS` (the next free number, named constant). For events stamped at or above it, `thread_update` is refused on a thread that has a `graph`, and the QST probe2 permissiveness is closed: promise parties must exist and be alive, and a faction join needs an invitation. The handler branches on `ev["semantics"]`, so old events project unchanged.

## 8. Pacing (R6 LIT-01: hooks on 62-75% of social turns, then 0 for 4,250 wander turns)

The tunables live in `rules/quests.json` `pacing`. These are presentation and generation tunables, not replay.

- **Active cap.** At most `active_cap: 6` PC threads that are not terminal (3 anchors + 3 others). No quest offer is made while the PC is at the cap.
- **One standing offer at a time.** A new quest offer needs at least `offer_gap_days: 2` game days and `offer_gap_scenes: 30` scenes since the last one.
- **Back-off.** A declined or ignored offer doubles both gaps, up to 8x. An acceptance resets them.
- **Hooks share the existing budget.** Quest hooks go through `opportunity.choose` as motif `quest`, with one hook per turn and the existing cooldown counted on offers (LIT-01). The thread echo cooldown is keyed on `(tid, phase)`, so a new phase may echo again.
- **World escalations.** At most `surface_per_day: 1` turning point is surfaced in narration. The rest go to the journal and to news at gossip places.
- **Lull rule** (against wander starvation). If there has been no quest hook for `lull_scenes: 300` and the PC is below the cap, `min_score` for quest candidates drops by `lull_bonus`. The world-driven edges keep moving in any case.
- **World-only threads per town** (counterplots, agenda shapes before the PC binds): at most `factions + 2`.
- **Cost.**
  - Zero model calls.
  - Per turn: O(staged events x watched edges), where watched edges is at most about 40.
  - Per day: only threads with `due_t` reached, or whose roles changed status.
  - Storage (estimate until telemetry exists): about 1.5 KB per thread plus about 6 quest events of about 0.3 KB each. At 1 thread per 3 game days over 3,000 days, that is about 1,000 threads, or about 3.5 MB per campaign.

## 9. Test plan

**Invariants.** They are checked after every turn in the property runs, and the ones marked (unit) also have targeted unit tests.

- **I1 Completable or explicitly failable** (unit): every attached graph passes the static liveness check, and every active thread has a reachable terminal under current canon. Otherwise an alternative must fire that same day.
- **I2 No silent expiry:** every terminal graph thread has an `outcome` and at least one consequence event that cites its resolve. There is zero `missed` on any graph thread.
- **I3 No double reward** (unit): at most one `resolve` per thread, and the projector refuses a second one. Quest pay summed per thread is at most the offer terms.
- **I4 Conservation:** the per-event ledger (`ECO_common.ledger`) is zero-sum over all keys and entities, quest events included, and there are no duplicate `ITM-` keys.
- **I5 No dangling references** (unit):
  - every `bind` id exists at every quest event;
  - every person bound in a non-terminal thread is alive, unless the current node was reached by that person's own death edge;
  - every journal or narrator line has a `Ref` that resolves.
- **I6 No language-driven progress** (unit): narrator text and utterances naming a milestone ("I found your sister", "here is the bread") advance nothing. Only the matching event does.
- **I7 Determinism:** live state equals full replay; save and reopen give the same state; a 1-day off-screen advance equals a 50-day one on the quest surface.
- **I8 Pacing:** the number of active PC threads never exceeds `active_cap`, and the offer intervals respect the gaps and the back-off.
- **I9 Authorisation:** every quest event that touches the PC has exactly one ledger authoriser (`offer` or `simulation`).

**Property tests** (`runtime/tests/test_quests_long.py`, marked slow): 6 drivers x 5 seeds x 10,000 turns, offline.

- **Drivers:**
  - `idle`;
  - `wanderer`;
  - `engaged` (takes every hook and offer and works toward the hints; this closes the LIT evidence gap);
  - `betrayer` (accepts, then breaks);
  - `killer` (attacks givers and subjects, D4);
  - `absentee` (leaves for 20 game years, D2).
- **Reported:** the outcome mix (success, alt, failed) by origin; median days to resolve; the share of threads resolved by the world rather than the PC; the peak and mean active count; offers per 1,000 turns.
- **Gates:** I1-I9 hold; `engaged` reaches at least 1 `success` per anchor kind across the seeds; `idle` gets 0 `success` but 3/3 anchors still closed or rebinding with consequences; zero zombie threads (non-terminal, with every bound person dead).

**Mutation targets.** Each must be killed by a named test:

- drop the terminal check in `_h_quest`;
- drop `from == stage`;
- allow `pay` that is not zero-sum;
- allow a second `resolve`;
- remove the death edge or the reachability check;
- `>=` to `==` on `due_t` (the QST-05 class);
- skip the rebind on giver death (D1);
- let `utterance` be a trigger kind;
- drop the `active_cap` check;
- drop the role-alive check at attach or accept;
- let `_lapse_threads` touch graph threads;
- use the chunk-start state instead of the `at` of the edge (the QST-18 class).

## 10. Staged implementation (each stage ships green on its own)

| Stage | Delivers | Files | Size |
|---|---|---|---|
| **Q1 Core and anchors** | the data model; `quest` kind (attach, advance, resolve, release); predicate evaluator; watch dispatch; day checks; the three anchor shapes; `seed.STAGES` used as phases; `clock` made live; G12 limited to legacy threads | new `runtime/quests.py` (~320 lines); new `rules/quests.json` (~150); `project.py` (`_h_quest` ~70, registries); `schemas/event.schema.json`; `turn.py` (~25: attach on the first turn, `react` after stage); `lifecourse.py` (~8: `quests.day` call, G12 skip); `rules/opportunity.json` (terminal outcomes); `rules/agency.json` (ledger row); `tests/test_quests_core.py` (~250) | M (~850) |
| **Q2 Consequences, D1, surfaces** | effects compiler; conserved rewards and shortfall debt; `rebind` (giver to heir, PC to heir); estate payment; `journal` command; `ThreadFact` in the typed context; phase templates | `quests.py` (+~180); `lifecourse.py` (`_succession`/`heir_events` hooks ~40); `context.py` (+~40); `play.py` (+~20); `turn.py` (narrator contract line ~10); `tests/test_quests_d1.py`, `test_quests_surface.py` (~250) | M (~550) |
| **Q3 Offers and generation** | `offer_kind: "quest"` via R7-I (`speech.accept_offer` branch, `interpret.live_offers`); `accept` op; errand chains from `need_of`; agenda shapes; counterplot and faction work; pacing budget; `quest` hook motif | `quests.py` (+~200); `speech.py` (~30); `interpret.py` (~10); `opportunity.py` (~30); `factions.py` (~30, plan-step claims); `emergence.py` (~10); `rules/quests.json` (+~120); `tests/test_quests_offers.py`, `test_quests_pacing.py` (~300) | M-L (~730) |
| **Q4 Migration and hardening** | `last_wish`, inheritance, mystery (`alt:cold`) and case onto graphs (new instances only); optional `QUEST_SEMANTICS` gate on `thread_update` and promise parties; 10k-turn property suite; mutation run; 30k/120k/190k campaign checks | `lifecourse.py`, `mystery.py`, `watch.py` (instantiation sites, ~60 each); `project.py` (stamp-branched guard ~30); `tests/test_quests_long.py` (~250); mutation harness entries | L (~550) |

Q1 alone already fixes QST-22: the anchors advance on canon, and their deadlines produce outcomes instead of `missed`.

## 11. Risks

1. **Projector growth.** `_h_quest` adds about 70 lines to REPLAY_CODE, and every edit to it changes `rules_version`. Mitigation: graph validation lives in a pure helper with its own tests, and the handler only checks agreement.
2. **Predicate creep.** Pressure to add free-form conditions. The set stays closed at 14. A new predicate is a rules and test change, never a regex.
3. **Turning points fire while the PC is uninvolved.** That is the point (the world responds), but the `alt:repeated` regret can feel punishing. Mitigation: it spawns a `mend` follow-up, and consequences are bounded per shape. This needs playtest telemetry.
4. **Overload versus starvation.** The caps come from the LIT counts, not from playtests, so the numbers are guesses. They live in rules so they can be tuned.
5. **Regional threads depend on simulating `far`.** The kin's fate is resolved only when `far` is caught up (D2). News of a death can lag. That is acceptable and deterministic, but the journal must not claim what the PC cannot know.
6. **Interaction with existing machines.** Mystery, case and last_wish keep their own handlers until Q4. In the meantime, the QST-15 class (a watch arrest closing the PC's own mystery) can still close a linked graph thread wrongly, so Q1 must make `turn.py:1626` skip threads that have a graph.
7. **Offer ambiguity.** Several live offers plus a bare "yes" is already handled by R7-I offer ids, but a quest offer must not displace an errand offer from the same NPC in the same turn. Rule: one offer per NPC per turn, and a quest offer takes precedence over an errand.
8. **Economy balance.** The rewards are conserved, but they come out of NPC purses that trade days refill (ECO-13 margin). Measure errand and quest income per 1,000 turns before tuning `reward_share`.
9. **Shared files.** `turn.py` and `speech.py` edits must stay small and confined to their own functions (the IMPL8 ownership rule).
