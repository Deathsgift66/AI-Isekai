# Effect core: stages E0 and E1 (Creative Compiler foundation)

Phase number: assigned by the coordinator at merge · Status: **Implemented, Tested (offline); typed path not yet called from play**

- **Modules:** `effects.py` (new); `referee.py` (`compile_effects` is a thin wrapper; `resolve_attempt` calls the core)
- **Rules:** `rules/effects.json` (new; not hashed: the projector never reads it)
- **Tests:** `test_effects_e0.py` (CC-2), `test_effects_e1.py` (CC-4, CC-5, CC-12, experience), `test_effects_cc1.py` (CC-1), `test_effects_cc3.py` (CC-3)
- **Spec:** `docs/proposals/outclass_ai_dungeon_v1.md` §3.1-3.7, §10 rows CC-1..CC-5 and CC-12, §13

## 1. Executive assessment

`runtime/effects.py` is the one place that turns effects into proposed events. It has two profiles.

- **`legacy` (E0).** This is the referee's whitelist of eleven effect types. The body of `referee.compile_effects` moved here unchanged, as `compile_legacy`. `compile_effects` now only delegates, and `resolve_attempt` calls the core directly. A frozen copy of the function as it stood at 1dcce21 is the oracle. Over the existing corpora and 10,000 random proposals, the outputs are byte-identical (CC-2).
- **`typed` (E1).** This is the effect algebra of §3.2. Each effect is a dict, `{"fx": op, ..., "cause": ...}`, from a closed vocabulary. Seven checks run in code, in a fixed order. The effects that pass compile to events on existing carriers. Those events then pass the unchanged authorisation ledger.

An effect that fails a check is refused with a `Finding`. The finding carries the check, a stable code and a reason in plain words. Nothing is ever dropped without a reason. An ambition over the plausibility budget becomes a typed `project` effect, with milestones. It is never granted.

**Not built here:**

- signatures, the model ruling path, precedents and world laws (E2, E3);
- the `alter` and `ruling` kinds and the hashed `mechanics.json` `effects` block (the coordinated SEMANTICS release);
- capability grants (the progression `ability` step);
- projects on the quest graph (quest Q1-Q2, E2).

No play path calls the typed profile yet. Its first callers are E2 (open attempts), combat stage 1 (the `harm` route) and quest Q2.

## 2. Ideal player experience

> "I build a lean-to against the stall."

The PC has a length of rope and two hours. The rope is used up, and a lean-to now stands at the market, owned by the PC. It is still there a year later.

> "I build a workshop."

This attempt is refused, with a reason: one attempt cannot make something worth 400 copper. Instead it comes back as a project. The project lists the rope it needs, about 160 hours of work, a skill of practised and at least seven days. Stage E2 turns it into a quest thread.

> "I take the stallholder's last nine loaves."

The answer is "they cannot hand over 9 bread", not a silent nothing.

## 3. The algebra (E1)

| Op | Family | Compiles to | Notes |
|---|---|---|---|
| `time.pass` | time | one leading `time_pass` | at most 240 minutes in one attempt |
| `move` | movement | `move` | PC or a present NPC, within the settlement. The PC enters through `consistency.entry` at the time the attempt's earlier effects end |
| `transfer` | transfer | `transfer` (optional `for`) | between people in reach; conserved; the carry limit applies to the PC |
| `relation` | relation | the turn engine's `_relate` marker | cites its deed and respects the D9 caps when staged |
| `knowledge.reveal` | knowledge | `learn` (witnessed) | only an existing claim that is reachable here (`referee._clue_ok`) and not already held |
| `hazard` | hazard | `damage` | non-violent only (`hazards`). Violent kinds are refused (`route_combat`, §3.7). The PC keeps 1 hp unless the risk was confirmed (phase 41) |
| `entity.create` | entity | `consume` per input, then `create_entity` | a prototype from `protos`, made where the actor stands, owned by them, carrying `value`, `made_by` and `made_day` |
| `entity.modify`, `status.*`, `capability`, `schedule`, `project` | | (none yet) | refused with the `pending` reason in `rules/effects.json` |

The checks run in this order, and the first one that fails refuses the effect:

1. **Schema:** a known op, a cause, typed fields within the bounds.
2. **Canon:** real places, people, goods, axes, claims and prototypes.
3. **Causality:** the actor is alive, not down and present. Targets are in reach. Far towns are not touched, and an entry must be open.
4. **Prerequisite:** skill rank, tools kept rather than used up, the place's tags.
5. **Authority:** an authorised attempt (R7-I) whose family lists this effect family (`attempt_families`). Then `agency.ledger` runs over the compiled events with the turn's roll. A PC-touching event with no authoriser refuses the effect (D7: the ledger stays the single gate).
6. **Conservation:** the source holds what it gives, and the inputs are held.
7. **Budget:** `value(out) ≤ value(in) + rate[rank] × hours × tool × place`, the 40-copper per-attempt cap, the 60-copper per-day cap (read from canon) and the 240-minute attempt length. A project-only prototype always becomes a project. Over budget, the effect becomes a project.

Effects are taken in order against a running view, so two effects cannot spend the same coin. All tunables live in `rules/effects.json`, priced from `rules/economy.json`.

## 9. Integration

- **Referee:** `compile_effects` delegates to `effects.compile_legacy`. `resolve_attempt` calls the core. No event byte changed on any path (CC-2), so no call site had to stop at the wrapper.
- **turn.py and mechanics.py:** neither called `compile_effects`, so neither changed.
- **Replay:** `effects.py` is not in `REPLAY_CODE`, and `effects.json` is not in `REPLAY_RULES`. The typed core emits only existing kinds. No SEMANTICS change, no `rules_version` change, golden files unchanged (CC-12).
- **Consequences decided elsewhere:** peoples (phase 47), survival's road (phase 47) and discretion (phase 48) stage their carriers through core builders at the end of `effects.py` (`spend_time`, `regard`, `relate`, `record_claim`, `learns`, `harm`, `condition`, `pay`, `arrive` with `entry_refused`: a journey's arrival meets `consistency.entry` at its arrival time). These are not attempts (an NPC's own decision, a command, the road the player chose), so they skip `compile`; each builder checks the canon its event needs and fails closed. Event bytes are unchanged.
- **CC-1 ratchet:** every other module that stages a carrier kind is a named legacy emitter in `test_effects_cc1.py` (63 module:function entries). The list may only shrink, as combat, quests, Genesis G3 and Author Mode move onto the core.

## 15. Testing

| Row | Test | Oracle | Result on this branch |
|---|---|---|---|
| CC-1 | `test_cc1_*` | AST scan: `ev` calls and wrappers to a fixpoint, event dict literals, `["kind"]=` assignments, `_relate` markers | 0 emitters outside the core and the legacy list; injected emitters caught; fails at 1dcce21 (`referee.py:compile_effects`) |
| CC-2 | `test_cc2_*` | frozen copy of the function at 1dcce21 | existing corpus: all identical; 10,000 random proposals: 10,000/10,000 identical (Wilson 95% lower bound 0.9996); 4 hand mutants of the core all detected |
| CC-3 | `test_cc3_*` | raw SQLite read in a `-I` interpreter with no `runtime` import | 240 effect turns, 783 events, 20 things made: 0 negatives, 0 stale befores, 0 over budget, 0 over the day cap, 0 coin or goods from nothing. With the budget check removed, the oracle reports value from nothing. With conservation removed, the projector refuses the turn |
| CC-4 | `test_cc4_*` | labelled case table (data), with the projector applying accepted rows | 96 rows; 61 hand mutants across all 7 checks, all killed; the identity mutant survives (control) |
| CC-5 | `test_cc5_budget_property` | the formula recomputed from `economy.json`, `effects.json` and `progression.json` | 3,000 creations: 0 accepted over budget. Every over-budget ambition that passes the other checks became a project, with the labour gate equal to the shortfall |
| CC-12 | `test_cc12_*` and `test_project.py` golden guards | replay sets; existing kinds only | unchanged |
| Experience | `test_experience_refusals_say_what_is_wrong_in_plain_words` | the refusal text | no ids or field names; 48 distinct reasons for 33 codes; names what is missing |

## 16-20. Risks, roadmap, status

- **Risk:** the typed profile has no play caller yet, so its quality in play is unmeasured until E2.
- **Risk:** the CC-1 scan cannot name a kind computed at run time outside a parameter. Such kinds are not reported, and none were found by reading.
- **Risk:** prototypes and values in `protos` are first tunings, not playtested.
- **Roadmap:**
  - E2: signatures, precedents, the model proposal path and projects on the quest graph.
  - E3: law promotion with review.
  - Combat stage 1: the `harm` route through the core.
  - The coordinated SEMANTICS release: `alter`, `ruling` and the hashed bounds.
