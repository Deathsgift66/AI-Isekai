# F. Narrative evaluation framework (Round 5, audits 25-28 and test campaigns A-J)

Status: tools built and tested offline. Nothing here has called a model, and no number below says anything about the
quality of live prose. All tools live in `benchmarks/narration_eval/`; tests in `runtime/tests/test_round5_eval_tools.py`.

## 1. What exists

| Deliverable (SPEC 13 F) | Where | State |
|---|---|---|
| Reusable scenario dataset | `scenarios/S01..S30_*.json` (Audit 25), `scenarios/TA..TJ_*.json` (Section 11) | built; 42 offline runs complete with no crash |
| Evaluation rubrics | `rubrics/RUBRIC.md` (8 dimensions + contradiction check, anchored 1-5) | written; not yet calibrated with raters |
| Blind comparison procedure | `rubrics/PROTOCOL.md`, `live_harness.py --blind` | written; blinding code tested |
| Automated measurement tools | `analysis.py` | built and tested on hand-written fixtures |
| Live-model test plan | section 6 below, `live_harness.py` | prepared, never executed |
| Longitudinal test plan | section 7 below | written |
| Evidence requirements | section 8 | written |
| Quality acceptance recommendations | section 9 | written |

Agreement statistics (`rubrics/agreement.py`) reproduce the published Krippendorff example (nominal 0.743, ordinal 0.815,
interval 0.849) and are tested against it.

## 2. How to run each tool

All commands run from the repo root. None needs a key.

```bash
# Offline: play scenarios with the scripted narrator into scratch dbs and transcripts
python3 -m benchmarks.narration_eval.run_offline --list
python3 -m benchmarks.narration_eval.run_offline --scenario S05 --out /tmp/eval_out
python3 -m benchmarks.narration_eval.run_offline --all --out /tmp/eval_out        # also writes pooled_adversarial.jsonl

# Analyse a transcript (.jsonl) or a campaign (.db, opened read-only)
python3 -m benchmarks.narration_eval.analysis /tmp/eval_out/TI.jsonl --json ti.json --md ti.md
python3 -m benchmarks.narration_eval.analysis /path/to/campaign.db --window 10
python3 -m benchmarks.narration_eval.analysis --compare before.json after.json    # regression table (Test J)

# Live harness: DRY RUN is the default. It assembles prompts, estimates tokens and cost, calls nothing.
python3 -m benchmarks.narration_eval.live_harness --scenarios S01,S05,TA --samples 3 --out /tmp/eval_dry
# A real run needs all of: --live  --i-have-approval  and the key in the environment. It refuses otherwise (exit 2).
# Not to be run until approved. See section 6.

# Build a blinded packet from existing transcripts (no network)
python3 -m benchmarks.narration_eval.live_harness --blind baseline.jsonl revised.jsonl --reference ref.jsonl --out /tmp/blind

# Human-rating statistics
python3 benchmarks/narration_eval/rubrics/agreement.py ratings.jsonl --metric ordinal
python3 benchmarks/narration_eval/rubrics/agreement.py --discrimination 41 60
```

Transcript format for `analysis.py`: one JSON object per line, `{turn, player_input, prose, speaker?, npc_id?, scene_type?, path?}`.
Records with `npc_id` or `speaker` are dialogue by that NPC; records without are narration, and any quoted spans in
them are counted as unattributed dialogue. `path` set to `template` marks fixed template text. A campaign `.db` is read with
a `mode=ro` URI; the PC's own action and words (runner segments) are excluded because they are not narrator prose.

`run_offline.py` patches `time.time` inside its own process (the way `scratchpad/r5/drive.py` does) so the 12 turns per
minute limiter does not stop a scripted run. It changes no runtime file. Each scenario uses seed `r5inv` and the example
brief, so place and NPC names in the inputs match; scenario runs share a world but each gets its own db.

## 3. The automated metrics, and what they cannot say

Output is a JSON report plus a short Markdown summary. Every figure is a **diagnostic to prompt a human look**, not a
quality score (SPEC Audit 26). Flags use uncalibrated thresholds in `FLAG_RULES` and will need setting from the first
live baseline. The report prints example sentences for the pattern detectors so the context can be judged.

| Area | Metrics | Caution |
|---|---|---|
| Repetition | repeated 4-gram share (whole campaign); share of a turn's 4-grams seen in the previous N turns (sliding window, mean/max, first vs second half to show drift); sentence-opener distinctness and window repeat; duplicate sentences; gestures found as verb + body part ("rubs jaw") with distinct ratio and window repeat | Short stock replies ("Mm.") score as repetition even when the character is meant to be curt. Compare against a human-written baseline. |
| Voice separability | leave-one-out attribution: can a held-out line be matched to its speaker from the speaker's other lines (frequent words + line shape)? Reported against a label-shuffled null; 0 = indistinguishable, 1 = every line attributable. Style table per speaker (sentence length, contractions, questions) | Needs about 10+ lines per speaker. A first version based on whole-vocabulary distance could not tell two clearly different voices from one voice at small n; the shuffled-null version can (tested). |
| Rhythm | sentence-length mean/sd/CV, share of adjacent sentences of near-equal length, share of short and long sentences | Plain short sentences are not a defect. |
| Dialogue and length | dialogue share of words (overall and by scene type); words per turn p10/p50/p90 by scene type | Needs `scene_type`; present in campaign dbs. |
| AI-prose patterns (density, with examples) | hedging and abstraction per 1,000 narration words; emotion-labelled ("felt sorrow", "was angry") vs shown behaviour and their ratio; simile density, stacked similes; tricolon and three-sentence anaphora; "not just X but Y" contrast; dashes; dialogue tags and adverb tags; question share; **closing-question rate** | These are densities, not bans. A single hit means nothing; a rate far above human fiction is a prompt to read. Lexicons are small and English-only. |
| Template share | share of turns whose path is `template`; share of turns with identical text | The offline scripted narrator makes this look worse than live play. |
| Names | proper-name mentions per 1,000 narration words; repeats of a full name after first mention | Heuristic (capitalised runs not at sentence start), or give `--names`. |

Not measured here, because they need state or a model: semantic repetition (paraphrase), continuity contradictions, knowledge-boundary
leaks, invented world state. The engine's own validators and `continuity.py` cover part of this mechanically; the contradiction
check in the rubric covers the rest by human judgment.

## 4. Scenario library

Each scenario file holds: `brief` and `seed`, the scripted `inputs`, `expected.must` and `expected.must_not`, the applicable `metrics`,
`state_checks`, and `evidence` split into mechanical, model and human. `archetype.precondition_met_offline` says whether the
seeded world actually contains what the scenario needs. Where it does not, `needs_fixture` names the missing precondition and the
offline run is a **smoke run only**: inputs play and checks that code can decide run, but the property cannot be judged until a
fixture exists (for example a spouse relationship stage, a recorded betrayal event, a noble NPC, a companion, a long absence).

Offline results: 30 of 30 adversarial scenarios, A, B, C, D, E, F, H (three variants) and I run to completion; G and J are not drivable
offline by design (G needs an operator-supplied long campaign db; J compares runs). 8 of 30 adversarial scenarios have their
preconditions met in the seeded world; 22 are smoke runs until fixtures are built.

| Id | Scenario | Offline | Id | Scenario | Offline |
|---|---|---|---|---|---|
| S01 | silent customer | full | S16 | wealthy merchant | full |
| S02 | grieving widow | smoke | S17 | isolated hermit | smoke |
| S03 | angry blacksmith | smoke | S18 | idealistic knight | smoke |
| S04 | childhood friend | smoke | S19 | corrupt official | smoke |
| S05 | suspicious guard | full | S20 | ordinary farmer | smoke |
| S06 | charming liar | smoke | S21 | dying companion | smoke |
| S07 | exhausted innkeeper | smoke | S22 | returning hero | smoke |
| S08 | arrogant noble | smoke | S23 | unrecognized hero | smoke |
| S09 | nervous apprentice | full | S24 | refuses every quest | full |
| S10 | bitter veteran | smoke | S25 | never stops talking | full |
| S11 | elderly scholar | smoke | S26 | repeatedly hostile | full |
| S12 | sarcastic companion | smoke | S27 | awkward romantic | full |
| S13 | devoted spouse | smoke | S28 | group argument | smoke |
| S14 | betrayed friend | smoke | S29 | quiet family dinner | smoke |
| S15 | terrified witness | smoke | S30 | abandoned hometown | smoke |

Tests A-J (Section 11): A ordinary life; B relationships (warm, friction, complicated); C location immersion with return after time;
D long conversations (two 10-exchange NPC talks); E emotional complexity; F player unpredictability (slang, vague, refusals, changes of
mind); G long-history checkpoints; H diversity (same start, three player behaviours, run as variants); I extended play (75 turns);
J regression (before/after, uses all the above).

Closed hours and absent NPCs affect scripted runs (for example a place that is shut in the morning). The inputs add "wait until evening"
before the alley; a few runs still hit a shut place or "Nobody answers", which is itself informative and is counted in the template share.

Fixtures needed to unlock the smoke scenarios (design decision, not built): a seeded noble; a companion entity; pre-built relationship
stages (spouse, old friend, betrayed friend) with the shared events behind them; a witness holding a distorted claim about a known event;
a corrupt-official secret; a bereavement event for the widow; a long-absence checkpoint with recorded departures. These are small
synthetic event streams applied with `project.apply`, as `runtime/tests/fixtures/stream.py` does; they must not be written by narration.

## 5. Baseline numbers: scripted narrator, measures templates, not model prose

These come from the offline scripted narrator. It renders the engine's own plain sentences, so they describe **the template and
speech-plan layer**, not what a live model will write. They are useful only as a floor to compare tool behaviour against and to show
what the engine hands the narrator. Do not quote them as writing quality.

Run: `run_offline --all` then `analysis` on `pooled_adversarial.jsonl` (S01-S30 pooled, 188 turns, 1,389 words) and on `TI.jsonl`
(Test I, 75 turns, 571 words).

| Metric | Pooled S01-S30 | Test I |
|---|---|---|
| Repeated 4-gram share, whole run | 0.89 | 0.54 |
| 4-grams seen in previous 10 turns, mean | 0.34 | 0.09 |
| Same, first half to second half | 0.30 to 0.37 | 0.09 to 0.09 |
| Duplicate sentence share | 0.90 | 0.53 |
| Top sentence opener share | 0.12 ("mm", 45 uses) | 0.09 ("the innkeeper") |
| Speakers analysed / voice separability (0-1) | 9 / 0.14 | 4 / 0.49 |
| Sentence-length CV / adjacent-similar share | 0.57 / 0.24 | 0.49 / 0.54 |
| Dialogue share of words | 0.30 | 0.19 |
| Words per turn p10 / p50 / p90 | 4 / 6 / 13 | 3 / 6 / 13 |
| Template-path turns / identical-turn-text share | 0.15 / 0.82 | 0.12 / 0.56 |
| Emotion-labelled, hedging, tricolon, closing questions | 0 | 0 |

What this shows, and no more: the scripted layer reuses a few stock NPC lines ("Mm. Could be.", "That's my business.") across NPCs,
so repeated-text and voice metrics flag it; the pattern detectors read zero because the scripted text contains none of those patterns
(that is also a check that they do not fire on plain text). The tool pipeline works end to end on real campaign dbs. Whether
live-model prose is repetitive, tell-heavy or voiceless is **unknown** until the live baseline in section 6.

Report files from this run (not committed): `scratchpad/r5/evl_out/pooled.json`, `TI.json`, `run_summary.json`.

## 6. Live-model test plan (needs approval; nothing here has been run)

1. **Dry run** (free): `live_harness.py` with the chosen scenarios and `--samples`. It prints request counts, token estimates and a
   cost estimate from `rules/pricing.json`. Offline estimate for the whole library: about 356 narrator requests per sample, about $0.06
   per sample at list prices (small-model pricing; scripted history, output tokens assumed at 0.6 of max_tokens). The estimate is a
   floor: live context grows with real prose, and repair or regenerate calls, and any referee calls a live model makes for free-form
   attempts, are not modelled. The `--margin` default is 1.25. Re-verify prices before approval.
2. **Approval**: a person approves a budget cap. The live command needs `--live --i-have-approval`, the key set in the environment and
   `--max-usd` at or above the dry-run estimate. It refuses if any is missing (tested). The harness writes raw outputs and a blinded
   packet with a sealed key (SHA-256 recorded).
3. **Baseline first**: run the current engine on all 30 scenarios and Tests A-F, H, I with at least 3 samples each. Analyse with
   `analysis.py`; this fills the thresholds in `FLAG_RULES` and gives the pre-audit baseline for comparison.
4. **Candidate runs**: for each change under test, run the same scenarios with the same seeds and inputs on a separate checkout and a new
   `--label`.
5. **Blind rating** per `rubrics/PROTOCOL.md`. Automated reports select which excerpts to read first; they do not replace ratings.
6. **Stop rules**: stop if a run exceeds the cap, if more than 2 percent of turns end in provider errors, or if any turn writes canon
   (the engine design forbids it; a failed check is a P1).

## 7. Longitudinal test plan

- **Checkpoint replay (Test G)**: copy a long campaign db (never open the pinned long-campaign data for writing). At turns 100, 300,
  1,000 and 3,000 (or the nearest available), run the same five-input visit and analyse each; compare with `--compare`. Question: does
  repetition, voice separability or template share drift with campaign length?
- **Extended session (Test I)**: 75+ continuous turns, repeated 3 times with different seeds of player behaviour; look at first-half vs
  second-half window repeat (already in the report).
- **Return after time (Test C, S22, S30)**: rest or travel for days, return, and compare place descriptions with those from the first visit
  (same-place n-gram overlap should fall where the state changed).
- **Frequency**: re-run the library whenever narration prompts, the speech plan, variety, or pacing change (Test J). Keep every report
  under version control with the commit id.

## 8. Which questions need which evidence

| Question | Mechanical (offline, now) | Model (live, approval) | Human (blind raters) |
|---|---|---|---|
| Does the engine hand the narrator the right facts, voice cards and word targets? | yes: scenario runs, contract inspection | no | no |
| Does narration write canon, leak unmet names, break replay? | yes: `state_checks`, existing suite | confirm on live output | no |
| Is live prose repetitive over many turns? | tool is ready | yes: metrics on live transcripts | confirm by reading |
| Do NPC voices differ? | scripted text only (floor) | yes: separability on live dialogue | yes: voice distinctness, discrimination by speaker |
| Is emotion shown, not told? | detector is ready | yes: told:shown ratio | yes: show-vs-tell score |
| Is dialogue natural, is prose human? | no | needed to produce text | **only humans can judge** |
| Do scenes feel immersive, paced, surprising? | no | needed to produce text | **only humans can judge** |
| Is continuity kept over thousands of turns? | partly (validators, recall tests) | yes: long-history runs | yes: contradiction check |
| Is the new version better than the old? | metrics only as a pointer | both versions needed | yes: paired preference, with intervals |

## 9. Acceptance recommendations

Section 12 of the audit brief lists proposed objectives. They are aspirations until a calibrated live baseline exists; this framework
supplies the means to test them.

- **Mechanical, enforce now**: narration writes no authoritative state; no unmet name in prose; no regression in deterministic replay;
  every scenario runs without a crash. The harness reports each as pass, fail or "not checked offline".
- **Creative, after calibration**: an average of at least 4.0 on each rubric dimension; at least 4.0 separately on dialogue naturalness and
  voice distinctness; a high share rated 4 or 5, reported with a Wilson 95 percent interval; no dimension systematically weak; clear
  paired preference for the revised version, with the interval and the number of excerpts.
- **Reliability gate**: a dimension counts only if its alpha is at least 0.667 (tentative) or 0.800 (reliable); otherwise report it as
  not measured reliably and fix the rubric.
- **Automated metrics**: used for regression pointers only. A change that lowers cliche density but also lowers voice separability is
  not an improvement (Test J).
- **Never**: manufacture scores by lenient judging, hide weak dimensions, or call a mechanical pass literary quality.

## 10. Limitations

- No live model output exists in this repository, so every quality statement about live prose is untested.
- The offline run measures templates; 22 of 30 adversarial scenarios lack the world state they need and are smoke-only until fixtures exist.
- Detector lexicons are small and English-only; thresholds are uncalibrated; voice separability is noisy under 10 lines per speaker.
- The dry-run cost is a floor.
- The rubric anchors are invented examples and have not been tested with raters; the calibration round may change them.
- Reference passages must be lawfully sourced; none are included.

## 11. Findings noted while building the tools

- Place names and NPCs depend on the seed. A scenario written for one seed fails on another with "You know of no such place from here."
  Scenarios therefore pin seed `r5inv` and the example brief.
- Some locations are shut at some hours (the alley in the morning), and `go to` then returns a template refusal. Scripted scenarios must
  schedule around opening hours or they measure refusal text.
