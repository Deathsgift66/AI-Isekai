# G. Round 5 fix implementation and regression report

Baseline: `a2397ec`. Reviewed state: `47b66c2` (identical tree to the later merge `12960bb`). Review fixes: `341807c`.
Evidence: MECHANICAL throughout. Every metric is from the scripted narrator or hand-written corpora. None is evidence about live prose.
Where Round 6 has since found issues in the Round 5 fixes, see Round 6.

## 1. Process

1. Five read-only auditors, 109 findings (B lists each one).
2. Five implementation batches in isolated worktrees, each with regression tests.
3. One integration pass for interactions between the batches.
4. One independent review: re-ran 58 auditor repro scripts at old and new code, 210 hand-written sentences across 9 validators, a 1,000-turn offline campaign at both roots, 42 offline scenario runs, and a replay check. Found 22 new findings.
5. One review-fix commit.

The reviewer wrote none of the code. The reviewer's verdict on `47b66c2` was **conditional pass**: do not run the paid live evaluation or ship until RV5-01 (P1) is fixed, and fix RV5-02..08 in the same pass. All of those are fixed in `341807c`; the reviewer has not re-verified the fixes beyond the corpus numbers below.

## 2. Batches

| Batch | Commit | Scope | Rules and code touched (main files) | Tests |
| --- | --- | --- | --- | --- |
| B1 | `a073ea7` | Player words: unquoted greetings, questions and thanks become talk; command frame stripped; history recorded; PC speech as one line; natural inventory | `intent.py`, `mechanics.py`, `prose.py`, `turn.py` | `test_round5_b1_player_words.py` (13) |
| B2 | `f240a1c` | Conversation: subjects, voice profiles, wants, masking, condolence and forgiveness acts, plan conformity | `speech.py`, `voice.py`, `rules/speech.json` (+444 lines) | `test_round5_b2_conversation.py` (24); 3 older test files adjusted |
| B3 | `547065d` | Memory and returns: recall perspective and ranking, behaviour descriptor, `since_last_visit`, per-person reputation | `recall.py`, `portrait.py`, `lifecourse.py`, `relationships.py`, `rules/recall.json`, `rules/narration.json` | `test_round5_b3_memory_returns.py` (12) |
| B4 | `c40c1c1` | World: derived place profile, today line, street scene, geography claims, role timetables, live hooks, terminal thread stages | `place.py` (+451), `geography.py`, `opportunity.py`, `rules/place.json`, `rules/opportunity.json` | `test_round5_b4_world.py` (27) |
| B5 | `2cf50f1` | Narrator: context per moment, one memory list, claim-based validation, consolidated prompt, cheaper revision, significance-driven length | `narration.py`, `prose.py`, `continuity.py`, `variety.py`, `pacing.py`, `turn.py`, `rules/narration.json` (+468) | `test_round5_b5_narrator.py` (40); 5 older test files adjusted |
| Eval tools | (Section F) | Scenarios, analysis, live harness (dry run only), rubrics | `benchmarks/narration_eval/` | `test_round5_eval_tools.py` (25) |
| Follow-up | `7403573` | An innkeeper (services, no stock goods) no longer counts as tradeless and abandons the inn for a stall (WLD5-19 loop) | `offscreen.py` | `test_round5_tradeless.py` (2) |
| INT | `c55b6b5` | Integration (section 3) | `narration.py`, `speech.py`, `place.py`, `turn.py` | `test_round5_integration.py` (9) |
| RVF | `341807c` | Review fixes (section 4) | 18 files, +1,139 / -168 | `test_round5_review_fixes.py` (23) |

Test counts are `def test_` functions per file, counted by grep. Parametrised tests expand beyond this. At `47b66c2` the reviewer ran the full suite: **1,029 passed**. I did not re-run the full suite for this report.

## 3. Integration issues (`c55b6b5`)

Found when the five batches were merged. All MECHANICAL.

| Issue | Effect | Fix |
| --- | --- | --- |
| Recall's new cumulative "history" line has no event and no date | Crashed the narrator's memory rewrite on every NPC memory question (recall, codex, chronicle and false-premise tests) | Rendered in the narrator's viewpoint ("you") |
| Timetable hold sent someone already at the player's place back to their routine each minute | NPC flickered in and out. Added a footfall stop beat every turn, so closings never varied and a missing-beat block bought a regeneration. | Someone the timetable already put at the player's place stays; only real departures wait |
| `presentation_version` re-hashed every input on every scene | Cost | Cached per input file stat. An edited input still changes the version. |
| Speech plan greeting used the name the PC had not given | Knowledge leak risk | Greeting and stance use the portrait stage, never an ungiven name |
| Voice tic words counted as `repeated_line` | Validator fought the voice | Tic words exempt; the tic rides on the plan as a code-only field not sent to the narrator |
| Two sense choosers (`narration.choose_sense` and `place.pick_sense`) | Duplicate logic | Old chooser and its rules removed |

## 4. Review findings and their fixes

22 findings; full list in B. Summary:

| Finding | Sev | What was wrong | Fix in `341807c` | Measured after |
| --- | --- | --- | --- | --- |
| RV5-01 | **P1** | Volition screen judged only the first verb of a "you" clause; open classes held volitional verbs ("go", "slam", "step", "spit"); `hurt` opened on any partial/failure band or any HP below max. Hostile sentences newly passing: "You shudder and decide to leave." "You slam your fist on the counter." "You go to the door and leave." | Every verb of a clause judged, coordinated ones included. Volitional verbs pass only in involuntary frames ("you go down", "you lose your footing"). Choice markers, purpose infinitives and refused acts block. `hurt` opens only from this turn's `damage` or damage condition on the PC. | Hostile blocked **2/30 to 30/30**; benign 0/19; PRS-05 sweep 0/65 blocked |
| RV5-02 | P2 | Return lines and news hook named unmet people | Epithets for unmet people | Test updated (unmet names in returns) |
| RV5-03 | P2 | Gossip about the PC or the speaker, repeated | Such claims skipped; unmet names masked | Test updated (news fixture was self-gossip) |
| RV5-04 | P2 | "secret" opened a reveal | Reveal needs trust plus a matching topic | 6 of 6 reveals at review, now guarded |
| RV5-05 | P2 | Command frame stored as the PC's words | Spoken content stored | - |
| RV5-06 | P2 | `dont_know` 39.1% of acts | Self, work, reputation, ruler, weather questions answered from state | **39.1% to 11.7%** (baseline 8.6%), 1,000-turn run |
| RV5-07 | P2 | Off-plan line shipped and became canon | Replaced by the plan's line before shown or recorded; tells staged only if the shown text carried them | - |
| RV5-08 | P2 | Interjections gave "You morning." | Treated as speech | - |
| RV5-09 | P2 | Geography check leaky and noisy | Negation scoped to noun phrase; reports, likenesses, goods exempt; waves, salt, streams, ponds added | **8/15 to 15/15** caught; false flags **6/12 to 0/12** |
| RV5-14 | P3 | `presentation_version` missed inputs | Hashes the named inputs | - |
| RV5-11, 12, 16, 17, 18 | P3 | "a copper"; recap shadowed; "a anger"; local temperature; street line hour | Each fixed as the commit text states (see B for partial readings) | - |
| RV5-10, 13, 15, 19, 20, 21, 22 | P3 / design | Not changed | Open (B) | - |

Three existing tests encoded the defects and were updated: a partial band without a blow, unmet names in returns, and a news fixture that was self-gossip.

## 5. Before / after metrics

All scripted narrator. `a2397ec` is the baseline; "R5" is `47b66c2`; "after RVF" is `341807c` where the reviewer re-measured.

### Prompt and request

| Metric | `a2397ec` | R5 |
| --- | --- | --- |
| STATIC_SYSTEM chars / words | 4,945 / 845 | **2,676 / 446** |
| Request chars per model turn, p50 (p95) | 7,386 (7,920) | **5,059 (5,600)** |
| User message chars, p50 | 2,018 | 1,796 |
| Scene block chars, p50 (p95) | 218 (271) | 383 (729) |
| Context lines JSON chars, p50 | 475 | **61** |
| Model calls per turn (scripted) | 0.91 | 0.66 |
| Turns where `avoid` was trimmed by the budget | 81 | 0 |

The request is 32% smaller. The prompt is about half the size. About 6 new instruction strings ride in the contract (RV5-22).

### Engine

| Metric | `a2397ec` | R5 |
| --- | --- | --- |
| Engine ms p50 / p95 | 10.9 / 24.7 | 14.1 / 33.8 |
| Move turn p95 ms | 28 | 54 |
| 1,000 turns, wall time | 15.9 s | 19.8 s |

Turn latency is up 29-37%. Within budget (RV5-20).

### Content

| Metric | `a2397ec` | R5 | After RVF |
| --- | --- | --- | --- |
| `since_last_visit` non-empty, of returns | 0 / 429 | 13 / 34 | not re-measured |
| Hooks offered (kinds) | 25 (4) | 34 (6) | not re-measured |
| NPC `dont_know` share | 8.6% | 39.1% | **11.7%** |
| Will boundary: hostile blocked / benign wrongly blocked | 17/30, 7/19 | 2/30, 0/19 | **30/30, 0/19** |
| Geography: hostile caught / benign flagged | absent | 8/15, 6/12 | **15/15, 0/12** |
| Time claims caught / false positives | 11/15, 7/15 | 5/15, 0/15 | not re-measured |
| Weather claims caught / false positives | 7/13, 8/12 | 5/13, 0/12 | not re-measured |
| Voice separability, 1,000-turn campaign | 0.211 | 0.109 | not re-measured |
| Identical-turn text share, pooled | 0.825 | 0.638 | not re-measured |

Analysis metrics for repetition and voice are in C and D. The hedging figure (0 to 26.5 per 1,000 words) is an artifact of an offline closer line.

## 6. Compatibility and replay

All MECHANICAL, from the reviewer.
- **Replay: unchanged in Round 5.** No `REPLAY_RULES` file and no `REPLAY_CODE` file changed. `project.py` and `adaptation.py` changed only in a Round 4 commit, gated by `SEMANTICS = 4`.
- **Seeds:** seed `rv5seed` on the example brief gives identical events and identical state minus events (`b16d9a1cc8dc518f`). Only the per-event `rules_version` stamp differs, which is the Round 4 semantics bump. No new draws in `seed.py`, `region.py` or `names.py`; the new features use their own streams.
- **Old campaign:** a 55-turn campaign (191 events) built at `a2397ec` opened at the new code with live state equal to full replay (`d418cf2802724e9a`). Eight more turns, including a return, `since_last_visit` on old data and talk, ran and replay still matched (206 events).
- **After `341807c`:** the commit changes no file in `project.REPLAY_RULES` or `project.REPLAY_CODE` (checked by diff against `12960bb`), so the rules identifier is unchanged. I did not repeat the 55-turn campaign check on it.
- **Prompt:** a rule moved out of the prompt may no longer be followed by the model. Unmeasured (MODEL).
- **`presentation_version`:** now hashes more inputs (RV5-14), so existing scenes' version will change once.

## 7. Unexpected side effects

| Effect | Where |
| --- | --- |
| Fixing validator false positives removed true positives: will boundary 17/30 to 2/30; time and weather catch rates fell | RV5-01 (fixed), RV5-10 (open) |
| New features leaked knowledge: names of unmet people in returns, news, rumours | RV5-02, RV5-03 (fixed) |
| A better "ask" parser produced a default non-answer in 39% of acts | RV5-06 (fixed) |
| A better secret detector fired on the word "secret" | RV5-04 (fixed) |
| Storing unquoted turns stored the command frame | RV5-05 (fixed) |
| Significance-driven length lengthened ordinary walks 34 to 57 words | RV5-19 (open) |
| Several channels now carry the same grievance | RV5-15 (open) |
| Offline voice separability fell 0.211 to 0.109 | Mostly RV5-06; not re-measured |

The common cause in four of these: a fix targeted the audited case and changed neighbouring behaviour. The review's hostile-and-benign corpora caught them. Keep running them.

## 8. Unresolved questions

1. Does the model follow the shorter prompt? Does it read the contract-borne instructions? (MODEL)
2. Do the voice profiles make NPCs recognisable, or make them catchphrase-bound? (MODEL, HUMAN)
3. Do the new claim validators block at an acceptable rate on live output, and do they let the same invented facts through? (MODEL)
4. Do the gap fixes in `341807c` hold on the other repros? (Reviewer's re-run needed.)
5. Decisions in B: RV5-13, WLD5-12, WLD5-14, ARC-15, ARC-27, NPC-16.
6. Round 6 findings against these fixes: see Round 6.
