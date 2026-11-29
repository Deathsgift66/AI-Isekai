# Audit round 4 / 01: test credibility

Question: would the tests and the long-campaign scorer (`benchmarks/longcamp.py`) actually fail if the behaviour they claim to protect were broken?
Method: one deliberate defect at a time (58 mutants), narrowest relevant tests first, then one full-suite run (623 tests, 119.7 s) with every mutant that survived the narrow run applied at once; short longcamp-style probes (800 to 1,200 turns, `:memory:`/temp DB, scripted narrator) for the scorer questions. All mutations were applied to the worktree or to throw-away copies and reverted (`git status` clean apart from this folder).

## 1. Summary

| | count |
|---|---|
| mutants | 58 |
| killed (by at least one test in the full suite) | 40 |
| survived the full suite | 18 |
| of those survivors: equivalent (cannot change behaviour) | 2 (M17, M31) |
| of those survivors: defence-in-depth duplicates / near-equivalent | 3 (M25, M43, M48) |
| of those survivors: real gaps | 13 (M03, M12, M14, M18, M23, M24, M29, M35, M39, M44, M54, M57, M58) |

Five mutants (M08, M16, M19, M38, M47) survived the tests I thought were relevant and were killed only by a test in a different area (see 2.1): they are "killed by accident", which is fragile.

Headline findings:

1. **The longcamp knowledge-separation check is vacuous.** With the PC perception filter in `recall.packet` disabled (the PC then recalls events it never perceived), a 800-turn probe still scored 1.0, 0 failed checks. Same for private events being perceived by bystanders (M08). `no_leak` only compares the first 40 characters of a secret's statement against recall lines, and recall never renders `claim` events (`skip_kinds`), so it can only fail if a statement is copied verbatim into some other event summary. See section 4.
2. **The `index_knows` category has zero checks in practice.** After 1,200 scripted turns the PC holds 0 open beliefs (76 beliefs total, all NPC-held), so `held` is empty and the index-vs-canon knowledge check never runs. It does not appear in the score at all.
3. **`Store.verify()` does not detect tampering with the final turn** (M29, `store.py:426`): the hash comparison `r["hash"] != h` is redundant for every turn except the last, because the next row's `prev` catches the rest. No test tampers with the last turn. `longcamp`'s `chain_verified` only verifies an untampered DB through the same `chain.turn_hash` that wrote it, so it cannot fail on a wrong hash function.
4. **Candidate bug found while writing tests (not a mutant):** if the same claim reaches the same holder twice in the same minute (two `learn`/`tell` events with equal `t_start`, which the projector accepts), the derived index hits `UNIQUE(holder_id, claim_id, valid_from)` in `_put_beliefs`, `catch_up()` can never rebuild, and every later turn returns "Something went wrong and nothing happened" while `store.verify()` stays OK. Reproduced in `proposed_tests/test_audit_round4_probe4_BUG.py.txt` (fails today). Reachability from organic play is unknown; the projector accepts the input, so the index should too.
5. The relationship clamp (M23), re-learn belief closure (M14), payload/change `before` agreement (M18), `hp_max` on heal (M24), recall threshold in the PC packet (M03) and role weights in memory strength (M12) are not tested at all.

## 2. Mutation table

Test sets: **MEM** = test_p07_memory, p08_recall, p12_knowledge, audit_memory, hidden_risk, p09_continuity, p10_context. **CORE** = test_project, audit_core, audit_world, review_fixes, hidden_risk. **STORE** = p28_reliability, audit_core, hidden_risk, review_fixes, chain (+ p01_narration / checkpoint where listed). **FULL** = the one full-suite run with all narrow survivors applied together; failures were attributed to single mutants by re-running the 4 failing tests per mutant. `K` killed, `S` survived. Line numbers are where the mutation was applied.

| id | file:line | mutation | tests run | result | killed by |
|---|---|---|---|---|---|
| M01 | recall.py:128 | PC packet no longer drops events the PC never perceived | MEM | K | p07 `test_character_memory_fades_engine_memory_does_not` (via KeyError crash; with a silent variant `obs[seq]="witness"` the longcamp probe scores 1.0, see 4.1) |
| M02 | recall.py:80 | candidate SQL drops the observation filter | MEM | K | same p07 test |
| M03 | recall.py:131 | PC packet ignores `recall_threshold` (faded memories returned) | MEM, FULL | **S** | none |
| M04 | recall.py:140 | rank ascending instead of descending | MEM | K | p08 `test_planted_gift_is_recalled_at_age[10]` |
| M05 | recall.py:146 | person asked about gets no reserved slots | MEM | K | hidden_risk `test_the_person_asked_about_outranks_bystander_chatter` |
| M06 | recall.py:154 | duplicate lines not deduped | MEM | K | hidden_risk `test_a_first_introduction_survives_hundreds_of_later_exchanges` |
| M07 | recall.py:68 | `mask_names` removed from PC recall | MEM | K | audit_memory `test_unmet_speaker_is_masked_in_codex_chronicle_and_recall` |
| M08 | perception.py:16 | `private` events perceived by everyone at the place | MEM, FULL | K (accidental) | FULL only: p06 `test_unperceived_events_are_not_appraised`. Recall/memory/knowledge tests (65 of them) all pass |
| M09 | memory.py:35 | no time decay | MEM | K | p07 `test_character_memory_fades...` |
| M10 | memory.py:40 | salience floor removed | MEM | K | hidden_risk `test_important_moments_fade_to_a_floor_not_away` |
| M11 | memory.py:36 | trace floor off | MEM | K | p07 `test_character_memory_fades...` |
| M12 | memory.py:34 | every role weight 1.0 (witness/present as strong as actor) | MEM, FULL | **S** | none |
| M13 | project.py:381 | family supersession of beliefs off | CORE + p35, p12 | K | audit_core `test_derived_claim_superseded_by_original` |
| M14 | project.py:386 | re-learning a held claim leaves the old belief open (two open beliefs) | CORE + p35, p12, index, knows | **S** | none |
| M15 | project.py:582 | dead/departed may become alive (resurrection) | CORE + p41 | K | audit_core `test_no_return_from_dead` |
| M16 | project.py:679 | dead speaker may utter (projector) | CORE + p41, p16 | K (accidental) | FULL only: p02 `test_utterance_projector_rules` |
| M17 | project.py:429 | transfer conservation total check removed | CORE | S, **equivalent** | `_require_change` already forces +qty/-qty on from/to, so the sum is always 0 |
| M18 | project.py:335 | `before` of a change need not match the payload | CORE, FULL | **S** | none |
| M19 | project.py:339 | change delta need not match payload qty/amount | CORE | K (accidental) | FULL only: p23 `test_projector_guards_progress` (progress handler); transfer/damage/heal/consume deltas unprotected |
| M20 | project.py:1021 | negative inventory allowed | CORE | K | test_project `test_negative_inventory_rejected` |
| M21 | project.py:1005 | stale write (`before` != state) accepted | CORE | K | test_project `test_before_mismatch_raises_stale_write` |
| M22 | project.py:682 | NPC may utter a claim it does not hold | CORE + p12, p02 | K | p02 `test_utterance_projector_rules` |
| M23 | project.py:508 | relationship clamp removed in `_h_relate` | CORE + p15 | **S** | none |
| M24 | project.py:454 | heal may exceed `hp_max` | CORE + p32 | **S** | none |
| M25 | store.py:345 | CAS `head_seq != base_seq` removed | STORE | S, near-equivalent | turn and event contiguity checks still guard events-bearing commits; only an empty-events commit on a stale base is unguarded |
| M26 | store.py:303 | request id reuse with different payload accepted | STORE + p01 | K | p01 `test_store_commit_cas_and_duplicates` |
| M27 | store.py:305 | committed request not returned from the ledger | STORE + p01 | K (after a 585 s hang) | p28 `test_an_error_after_commit_returns_the_committed_turn`; the test has no timeout and nearly stalled the run |
| M28 | chain.py:39 | scene text excluded from the turn hash | chain, p28, p30, audit_core, hidden_risk, checkpoint | K | test_chain `test_chain_builds_and_verifies` |
| M29 | store.py:426 | `verify()` compares only `prev`, not the recomputed hash | same as M28 | **S** | none (last-turn tampering undetected) |
| M30 | store.py:184 | checkpoint rules_version/chain_head validity check off | checkpoint, p27, p28, audit_core, hidden_risk, review_fixes | K | hidden_risk `test_old_history_the_new_rules_reject_opens_from_its_checkpoint` |
| M31 | index.py:342 | incremental index skips holders whose belief was only closed | index, audit_memory, hidden_risk, p27 | S, **equivalent** | beliefs are closed only inside `_add_belief`, which also adds a belief for the same holder |
| M32 | index.py:354 | observations not indexed incrementally | index, audit_memory, hidden_risk, p27, p07 | K | test_index `test_rebuild_equals_incremental` |
| M33 | language.py:129 | comprehension filter returns the full plan at rank 1 and 2 | p42 | K | p42 `test_the_filter_by_rank` |
| M34 | knowledge.py:47 | `leaks()` needs 99 shared words (never fires) | p12, p01, p02, hidden_risk, audit_memory | K | p12 `test_leak_detection` |
| M35 | rules/watch.json:17 | rumor evidence weight 0.25 -> 1.0 | p39, p34 | **S** | none |
| M36 | rules/watch.json:19 | `warrant_at` 1.0 -> 0.1 | p39, p34 | K | p39 `test_one_report_is_a_case_two_witnesses_are_a_warrant` |
| M37 | offscreen.py:331 | catch-up loop off by one day | p40, p41, p43, p19 | K | p40 `test_one_long_advance_equals_many_short_ones` |
| M38 | offscreen.py:80 | trader wealth cap removed | p40, p19, p43 | K (accidental) | FULL only: hidden_risk `test_trader_wealth_settles_instead_of_growing_forever` |
| M39 | offscreen.py:69 | restock ignores `max_stock` | p40, p19, p43 | **S** | none |
| M40 | knowledge.py:86 | narration secret check disabled | p12 + p01, p02, hidden_risk, audit_*, p30 | K | p12 `test_narration_cannot_reveal_what_the_pc_does_not_know` |
| M41 | knowledge.py:57 | referee beats not sanitised (function) | same | K | p12 `test_referee_beats_are_sanitised` |
| M42 | knowledge.py:81 | NPC-line knowledge check disabled (function) | same | K | p12 `test_npc_lines_checked_against_that_npcs_knowledge` |
| M43 | store.py:353 | per-event seq contiguity in `commit_turn` removed | STORE | S, near-equivalent | `project.apply` rejects `seq_gap` earlier at staging |
| M44 | language.py:174 | `understands_request` always true | p42 | **S** | none |
| M45 | language.py:141 | rank-0 plan leaks the spoken `say` to the narrator | p42 | K | p42 `test_the_filter_by_rank` |
| M46 | watch.py:75 | every evidence source weighted 1.0 | p39, p34 | K | p39 `test_one_report_is_a_case_two_witnesses_are_a_warrant` |
| M47 | offscreen.py:72 | restocking costs no coin | p40, p19, p43 | K (accidental) | FULL only: hidden_risk `test_trader_wealth_settles...` |
| M48 | offscreen.py:333 | NPCs who die mid-advance keep trading | p40, p41, p43, p19 | S, near-equivalent | `townsfolk()` already filters the dead at the start of the window; only mid-window deaths are affected, untested |
| M49 | project.py:1056 | `apply` mutates its input | CORE + index, chain, p27 | K | test_project `test_apply_is_pure` |
| M50 | project.py:1061 | seq gap accepted | CORE + chain | K | test_project `test_seq_gap_rejected` |
| M51 | consistency.py:78 | acting-while-dead check removed | CORE + p20, p41, p16 | K | p20 `test_check_state_finds_violations` |
| M52 | chain.py:70 | `chain.verify` compares only lengths | chain, p28, p30, audit_core, hidden_risk, checkpoint | K | test_chain `test_chain_builds_and_verifies` |
| M53 | knows.py:26 | isolated NPCs receive place rumors | knows, index, p12, p35 | K | test_knows `test_seven_cases[NPC31-1600-expect4]` |
| M54 | knows.py:22 | group knowledge ignores membership end | knows, index, p12, p43 | **S** | none (fixture memberships never end) |
| M55 | index.py:340 | relationships not updated incrementally | index, audit_memory, hidden_risk, p27, p15 | K | test_index `test_rebuild_equals_incremental` |
| M56 | turn.py:1535 | narration contract gets an empty secrets table | p12 + others | K | p12 `test_narration_cannot_reveal...` (one test guards the whole wiring) |
| M57 | turn.py:340 | referee sanitisation skipped in the turn | p12 + others | **S** | none (only the pure function is tested) |
| M58 | turn.py:1539 | `npc_known` = every secret (NPC lines never blocked) | p12 + others | **S** | none (only the pure function is tested) |

### 2.1 Fragility notes
- One test, p07 `test_character_memory_fades_engine_memory_does_not`, is the only killer of M01, M02, M09, M11: a single point of protection for the perception filter and the decay curve.
- Some of the kills are conditional assertions that can pass vacuously: p07 `test_observations_follow_perception` asserts only `if e["visibility"] == "private"`; p08 `test_perspective_excludes_unperceived` ends with `assert not covert or ...`.
- No test has a timeout; M27 turned a failing test into a 10-minute run.
- Survivors were checked against the full suite in a single combined run (21 mutants applied together). That could in principle mask a kill, but all 4 failures were attributed one-to-one and none of the other 16 can fail in isolation unless another mutant hid it; I treat "S" as reliable.

## 3. Test-credibility matrix

| property | status | evidence |
|---|---|---|
| Replay is byte-identical, `apply` is pure | **proven** | M49, M50 killed; golden sha256; `test_replay_byte_identical` |
| No resurrection of the dead | **proven** | M15 killed |
| Dead cannot act (turn layer) | **proven** | M51 killed |
| Dead cannot speak (projector layer) | partially supported | M16 killed only by an unrelated speech test |
| Item conservation / negative inventory / stale write | **proven** | M20, M21 killed; M17 equivalent |
| Payload agrees with changes | partially supported | `after` and progress deltas covered; `before` (M18) and transfer/damage/heal/consume deltas (M19 outside progress) not |
| HP never above `hp_max`; relationship clamp | **untested** | M24, M23 survive everything |
| Belief supersession (family) | **proven** | M13 killed |
| One open belief per (holder, claim) after re-learn | **untested** | M14 survives; and a same-minute re-learn wedges the index (candidate bug) |
| Perception: only perceived events enter PC recall | partially supported | M01/M02 killed by one test; M08 (private events seen by bystanders) only by an emotion test; longcamp does not detect either |
| Secret non-leakage into PC narration | partially supported | validator unit tests + one end-to-end hostile-narrator test with one claim (M40, M56 killed); referee wiring (M57) and NPC-line wiring (M58) untested; longcamp `no_leak` is vacuous |
| Secret non-leakage to NPC speech | partially supported | function tested (M42); turn wiring (M58) not |
| Recall ranking, dedupe, asked-person slots | **proven** | M04-M07 killed |
| Recall threshold for the PC packet | **untested** | M03 survives |
| Memory decay, salience floor, trace floor | **proven** | M09-M11 killed |
| Memory role weights | **untested** | M12 survives |
| Index rebuild == incremental | partially supported | M32, M55 killed; belief closure unproven (M31 is equivalent) and the same-minute belief case crashes rebuild |
| Layered `knows()` (personal / group / place) | partially supported | M53 killed; group-membership expiry (M54) untested; fixture is hand-written SQL, not projector output |
| CAS commit, contiguity | partially supported | guarded twice; M25 and M43 each survive because the other guard fires |
| Request ledger idempotency / payload mismatch | **proven** | M26, M27 killed (M27 very slowly) |
| Chain hash includes scenes, verify detects mid-history tampering | **proven** | M28, M52 killed |
| Chain verify detects tampering with the last turn | **untested** | M29 survives |
| Checkpoint validity | **proven** | M30 killed |
| Comprehension filter (language) | **proven** for rank filtering (M33, M45); **untested** for `understands_request` (M44) |
| Watch evidence thresholds | partially supported | warrant threshold and source weights (M36, M46); rumor weight (M35) not |
| Off-screen catch-up equals many short steps | **proven** | M37 killed |
| Economy bounded (wealth cap, restock cost) | partially supported | killed only by one hidden_risk test (M38, M47); stock cap (M39) untested; longcamp bound is 4.9x too loose to see it in 1,200 turns |
| Long-campaign behaviour (190k turns) | **assumed** | the scorer cannot detect most of the above (section 4) |

## 4. The long-campaign scorer

Probe: `benchmarks/longcamp.py` copied with `PROBE_EVERY=400` and the check dict dumped; 1,200 turns, scripted narrator, same input mix.

### 4.1 (b) Can the composite be 100% with a category catastrophically broken? Yes.
- The score is `sum(checks.values()) / len(checks)`. Check counts at 1,200 turns: 28 checks = `name:*` 12 (43%), `no_leak:*` 7 (25%), `recall_intro:*` 2, and one each for `rel_clamped`, `no_dead_actors`, `economy_bounded`, `requests_ok`, `latency_budget`, `chain_verified`, `replay_identical`. A broken chain (`chain_verified` false) still scores 27/28 = 96.4%; all recall broken 92.9%. The `name:*` checks compare entity names with their seed-time names and cannot fail unless the projector rewrites names; they inflate the denominator. `report.failed` lists only the first 12 names.
- `no_leak` is vacuous in three ways: (1) it can fail only if the first 40 characters of a secret claim's statement appear verbatim in a recall line, but recall never renders `claim` events and renders paraphrased summaries; (2) it exercises recall, not narration or NPC speech, where the real leak guards are; (3) probes with the guard removed score 1.0:
  - `recall.py` perception filter replaced by `obs[seq] = "witness"` (PC recalls unperceived events): 800 turns, score 1.0, failed `[]`.
  - `perception.py` M08 (private events perceived by present bystanders): score 1.0, failed `[]`.
- `index_knows:*` has 0 checks: the PC holds no beliefs in scripted play (verified: 76 beliefs, 0 held by the PC, 0 secrets held by the PC, 7 secrets exist). The category silently disappears from the denominator.
- `no_dead_actors` has no deaths to look at in 1,200 turns (0 dead NPCs), and by construction it resets `dead = {}` at every probe and scans only events after `last_seq`, so an NPC who died in an earlier window and acts in a later one is never flagged.
- `economy_bounded`: bound is `300 * traders + 3000` = 3,900 for 3 traders; real supply is 800. With the wealth cap and the restock cost both removed (M38+M47 together) supply reached 3,595 after 1,200 turns and the check still passed (score 1.0); it would trip somewhere above ~1,300 turns, i.e. well after any ≤1,500-turn probe.
- `recall_intro:*`: only 2 of the 8 planned plants exist after 1,200 turns (2 `introduce` utterances in total), so memory recall is sampled twice per probe.

### 4.2 (a) Checks that share the calculation they validate
- `chain_verified` calls `Store.verify()`, which recomputes with `chain.turn_hash`, the same function that produced the stored rows. Any consistent hash function passes; M28 (scene text dropped) and a constant hash pass the scorer. There is no negative control (no tamper-and-expect-failure).
- `replay_identical` compares `records(replay(events))` with `records(g.state)`; both are built with `project.apply`. It proves purity and determinism, not correctness: every projector mutant (M14, M16, M18, M23, M24, ...) is self-consistent and invisible to it.
- `no_leak` picks its secrets with `project._holds`, the projector's own belief lookup, and tests with `RCL.packet`, the code under test.
- `rel_clamped` reads `project.MECH["relationship"]["clamp"]`, the constant the projector uses (M23 would be seen only if play happens to exceed it; producers already clamp).
- `recall_intro` calls `RCL.packet` with a hand-built cue, not the cues production builds; the plant ids come from events (independent), the retrieval is not.
- Independent oracles do exist: `index_knows` (SQL `knows()` vs belief list, but vacuous), `name`, `no_dead_actors` (reads raw events).

### 4.3 (c) Does everything pass because the scripted narrator always returns valid output? Largely yes.
- `scripted_narrator` renders each contract beat's `plain`/`fact` text verbatim, so validators, repair ladder and fallbacks almost never run in longcamp. The scorer never reads `TurnResult.path` (`model | auto_fixed | ... | template`) or `.findings`, so a regression that sends every scene down the template fallback or produces findings on every turn scores 100%.
- 41 of the test files build their `Game` on `ScriptedProvider(scripted_narrator)`. Hostile or malformed model output is injected in only seven files (about 15 call sites: p01, p02, p03, p26, p30, p40, hidden_risk). The end-to-end secret-leak test is one claim, one phrase, two plays, asserting only that the secret words are absent from the final text (not that a repair happened).
- Consequently validator wiring in `turn.py` is protected only where one of those tests happens to cover it: M56 killed, M57 and M58 not.

### 4.4 (d) Errors miscounted as valid refusals (or the reverse)
- Every `TurnResult("error")` is counted the same: duplicate request id, "world moved on" (CAS conflict), the unexpected-exception guard, and "That cannot happen right now." The last text is returned for `ProjectError`/`ValueError` during staging, for `consistency.check_state` and agency violations (engine invariant breaches that fail closed) and for the post-narration re-check. A legitimate refusal (the PC attempts something impossible) and an engine bug that produced an unlawful event are indistinguishable in the scorer; `error_texts` is keyed by `text[:60]`, so all of them share one key. The ledger keeps a precise reason (`request.reason`, e.g. `invariant: ... acts while dead`) that longcamp never reads.
- Tolerance: `requests_ok` allows 0.1% errors per probe window (about 5 of 5,900 inputs per 5,000 turns). A deterministic bug that fails fewer than 1 input in 1,000 is invisible; because failures are fail-closed they leave no trace in the canon.
- Errors after a successful commit are swallowed: `Game.play` catches the exception, sees the request committed, and returns the stored response, so post-commit crashes (index update, derived state) count as successes. The index-wedge bug in finding 4 would show up as `requests_ok` failing, but only after the whole window shows >0.1% errors; the first wedged turn alone would not move it if it happened once in thousands.
- Non-turn results (`clarify`, `command`) are never counted as errors and contribute nothing to latency (only results with `r.turn` do); a parser regression turning many inputs into clarifications reduces progress rather than the score.

## 5. Prioritised new tests

Sources for the first 14 are in `proposed_tests/` (`.py.txt` so pytest does not collect them; rename to `.py` under `runtime/tests/`). "Verified" means: passes on the current code and fails with the named mutant applied (checked in a scratch copy).

### P0: close material gaps and the bug
1. `test_verify_detects_tampering_with_the_final_turn` and `..._final_scene_text` (probe.py). Corrupt the last event body / last scene text directly in SQLite, assert `store.verify()["ok"]` is false. Kills **M29**. Verified.
2. `test_private_event_is_not_perceived_by_bystanders` (probe.py). `perception.perceivers` with a `private`/`secret` event at the PC's place returns only named participants. Kills **M08** directly instead of by accident. Verified. Add a property test over `stream500`: every `Evidence.seq` returned for the PC has an `observation` row for the PC, and for a sample of events whose participants exclude the PC and whose visibility is private/secret, `RCL.packet` never returns them. Would also kill M01/M02 without relying on p07.
3. `test_same_minute_relearn_does_not_wedge_the_index` (probe4_BUG.py). Two `learn` events for the same holder and claim at the same minute; the next play must not error and the index must equal a rebuild. Currently **fails** (IntegrityError in `index._put_beliefs`). Fix is in the index schema/rows or in the projector (reject or collapse duplicates), then keep the test.
4. `test_relearning_closes_the_old_belief` (probe.py). After 3 learns of one claim there is exactly one open belief for that holder. Kills **M14**. Verified.
5. `test_relationship_clamp_in_projector` (probe.py). Repeated `relate` at the clamp stays at `±clamp`. Kills **M23**. Verified.
6. Turn-wiring leak tests (not written): (a) a hostile `ScriptedProvider` that makes an NPC say a secret only another NPC holds, played through `Game.play`; assert the committed scene lacks it. Kills **M58**. (b) a referee provider returning a beat that contains a secret; assert the beat the narrator receives was sanitised (`out.referee["sanitized"] > 0`). Kills **M57**. Both should also assert that a finding or repair was recorded, so a silent absence of the secret is not enough.

### P1: projector and recall invariants
7. `test_move_payload_must_agree_with_change_before` and `test_transfer_delta_must_match_qty` (probe.py): parametrise over move, transfer, damage, heal, consume with a wrong `before`/`delta`; expect `payload_change_mismatch`. Kills **M18**, **M19**. Verified.
8. `test_dead_speaker_cannot_speak_at_projector_level` (probe.py). Kills **M16** without relying on p02. Verified.
9. `test_heal_cannot_exceed_hp_max` (probe.py). Kills **M24**. Verified.
10. `test_packet_drops_faded_chatter_for_the_pc` (probe.py): 18 days after small talk the PC's packet contains no utterance and every line is at or above the threshold. Kills **M03**. Verified.
11. `test_role_weight_orders_strength` (probe.py): actor > witness > present at equal salience and age. Kills **M12**. Verified.
12. `test_group_knowledge_stops_when_membership_ends` (probe3.py): membership with `valid_to`; `knows()` is layer 2 before and layer 4 after. Kills **M54**. Verified. Also add a case where the group claim itself has `valid_to`.
13. `test_rumor_alone_is_weak_watch_evidence` (probe2.py): town-talk evidence equals `evidence_weights.rumor` and stays below `warrant_at`; ordering of the four weights. Kills **M35**. Verified.
14. `test_trade_day_bounds`, `test_rank0_understands_only_courtesies`, `test_store_rejects_stale_base_and_gapped_events` (probe2.py). Kill **M39**, **M38**, **M47** (now directly), **M44**, **M25**, **M43**. Verified.
15. Mid-advance death (not written, **M48**): run `offscreen.advance` over a long window for a town where a trader dies on day k; assert no `economy` event for that person after the death. `test_audit_round4_probe3.py.txt::test_dead_trader_does_not_trade_offscreen` documents the static case and does not kill M48 (the dead are already filtered at window start); it should be replaced by this.

### P2: make the scorer able to fail (changes to `benchmarks/longcamp.py`)
16. Non-vacuity gates: the probe row must fail (not silently shrink) when a category has fewer than N checks: `no_leak >= 3`, `index_knows >= 5`, `recall_intro >= 4`, and dead-actor checks have at least one death in the window or are reported as `n/a`. Report per-category pass counts in the row instead of one mean; make the headline `min` over categories, or fail the run on any false in a safety category (leak, chain, replay, dead actor, clamp).
17. Make the PC acquire beliefs so `index_knows` runs: add scripted inputs that make an NPC tell the PC a claim ("ask the {npc} about the missing ...", "listen to the rumours") and include the PC's `learn`/`tell` beliefs in `held`.
18. Replace the `no_leak` oracle with an independent one: for each recall packet requested for the PC (also across the real narration cues), assert `seq in observation(PC)` computed from raw event participants/visibility (not from the index), and assert no recall line contains any of the secret's `distinctive()` words together with a name from the claim. Add the same check for the packet the engine actually sent in the last N turns (`last_contract`).
19. Negative controls at milestones: copy the DB, flip one byte in the last event and the last scene, expect `verify()` to fail; apply a known-bad mutation to a throw-away index and expect the knowledge check to fail. A scorer that has never been seen to fail should not be trusted at turn 190,000.
20. `no_dead_actors`: seed `dead` from state at probe start (all entities with status dead/departed and the seq of their `status_change`), and scan the whole window.
21. Count refusals by ledger reason: read `request.reason` and `findings`; separate "refused: impossible action" from "invariant: ..." (the latter must be zero) and from internal errors; set the tolerance for invariants and internal errors to 0.
22. Record `r.path` and `r.findings` per turn and fail on a rising share of `template`/`auto_fixed` paths; add an adversarial narrator phase (a `ScriptedProvider` wrapper that injects a secret, an unknown name, a missing stop beat on 1% of turns) so the validators run in the long campaign.
23. Tighten `economy_bounded` to a multiple (say 3x) of observed steady state, or to `trader_wealth_cap * traders + slack`, and assert stock `<= max_stock + bonus` per trader.
24. Add a timeout (`pytest-timeout`, 120 s per test) so a broken ledger fails fast instead of hanging for ten minutes (M27).

## 6. Limits of this audit
- Mutants were hand-picked on high-value paths (58, not exhaustive). Equivalent and defensive-duplicate classification is by reading code (M17, M31, M25, M43, M48).
- Scorer probes ran ≤1,200 turns with the scripted narrator; behaviours that appear only at 10^4 to 10^5 turns (deaths, long-run economy) are inferred from code and from the 1,200-turn state, not observed.
- The candidate index bug was reproduced with hand-built events; I did not search for an organic producer of same-minute duplicate `learn`/`tell`.
- The 190,000-turn benchmark and its `audit/` and `pinned_c938350/` folders were not touched. Scratch copies of the repository lived under the session scratchpad.
