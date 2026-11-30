# K. Live-model evaluation readiness

**No live model has ever run on this engine. No key was set or read for this report.** Everything below is ready for an authorised run; nothing in it is a result of one.

## 1. The harness

`benchmarks/narration_eval/live_harness.py`:

| Mode | Command | Network |
| --- | --- | --- |
| Dry run (default) | `python3 -m benchmarks.narration_eval.live_harness --dry-run --out DIR [--scenarios S01,TA] [--samples N]` | None. Plays the scenarios with the scripted narrator, records every request the engine would send, prices them from `rules/pricing.json` |
| Live | `python3 -m benchmarks.narration_eval.live_harness --live --i-have-approval --max-usd X --out DIR` | Yes, only if all three conditions hold |
| Blind packet | `python3 -m benchmarks.narration_eval.live_harness --blind a.jsonl b.jsonl [--reference ref.jsonl] --out DIR` | None |

Safeguards (tested offline):
- A live run needs `--live`, `--i-have-approval` **and** the key variable present. Missing any one: refusal, exit code 2, before a campaign opens. The key's value is never read, printed or logged.
- A live run first re-runs the dry-run estimate and refuses if it exceeds `--max-usd` (default 5).
- The network-capable provider is created in one place, only after authorisation is checked twice.
- Blinding: excerpts of 3 turns get shuffled anonymous ids; engine ids are scrubbed; the id-to-source key goes to `SEALED_key.json`, whose SHA-256 is printed so it can be recorded before rating starts. The packet builder reports mean words per source, because a length gap lets raters guess the source.

Scenario statuses gate what is worth scoring (H §4): 22 INCONCLUSIVE scenarios (24 runs) plus TF are drivable with every mechanical precondition met.

## 2. Budget forecast from the dry run

Run for this report at `65b6023`: `python3 -m benchmarks.narration_eval.live_harness --dry-run` over all drivable scenarios, no network.

| Item | Value |
| --- | --- |
| Scenarios driven | 32 (the 8 BLOCKED cannot run) |
| Requests per sample | 294 (narration 280, referee 12, repair 2) |
| Input tokens per request | p50 1,175, p90 1,290, max 1,419; total 343,280 |
| Cached static prefix | p50 789 tokens |
| Output tokens | 38,623 in total, assumed at 0.6 × `max_tokens` (not measured) |
| **Estimate, one sample** | **$0.0435** at the express-lane price; **$0.0543** with the harness's ×1.25 margin |
| If every request were priced at the deliberate-lane rate | about $0.72 per sample (recomputed from the same rows; approximate cache accounting) |

The scripted run routed every request to the express lane. A live run routes some turns to the deliberate lane, which costs about 20 times more per input token, so the true figure lies between the two lines. Caveats from the harness: real context grows with real prose, so real input is larger; repair and regenerate calls are not modelled (the margin covers them); prices are list prices cached in `rules/pricing.json` on 2026-10-06 and must be re-verified before approval.

Proposed phases, priced from the dry run's per-request average (estimates, not measurements):

| Phase | Requests (with ×1.25 margin) | Express-lane price | All deliberate-lane price |
| --- | --- | --- | --- |
| 1. Paired baseline and final: 32 scenarios × 5 samples × 2 builds (`12960bb`, `65b6023`) | about 3,675 | about $0.54 | about $9 |
| 2. Endurance: one NPC for 500 exchanges plus 8 NPCs for 100 each, 3 samples | about 4,875 (a floor: context grows) | about $0.72 | about $12 |
| 3. "Model interprets, code verifies" on the 450 sealed items, 3 samples | about 1,690 | about $0.25 | about $4 |
| **Total** | about 10,240 | **about $1.50** | **about $25** |

Recommendation: approve per phase with a `--max-usd` cap of about twice the upper estimate for that phase, and stop if a phase's measured cost exceeds its estimate by more than 50%.

Human evaluation is not priced here. It needs rater time: two calibration sets of 20 excerpts, then about 95 excerpts per system to detect a rise from 40% to 60% in the share rated 4 or 5, with 3 to 5 raters each.

## 3. Scenario selection

| Use | Scenarios | Why |
| --- | --- | --- |
| Score (phase 1) | S02 widow, S03 angry blacksmith, S04 childhood friend, S06 charming liar, S11 elderly scholar, S14 betrayed friend, S15 terrified witness, S22 returning hero, S23 unrecognised hero (fixtures from real events, contract differs from a no-fixture control) | Grief, debt, shared history, secrets, betrayal, belief versus canon, reputation |
| Score (phase 1) | S01, S05, S16, S25, S27, TA, TB, TC, TD, TE, TH (3 runs), TI | Ordinary life, long conversation, place, emotion, diversity, extended play |
| Control | TF (VALIDATED: robustness to odd input) | Must stay clean |
| Run, do not score | S08, S09, S10, S17, S19, S20, S28 (SMOKE ONLY) | No precondition; prose would mean nothing about the intent |
| Exclude | S24, S30 (FAILED: the engine does not produce the condition) | Fix the engine first |
| Cannot run | S07, S12, S13, S18, S21, S29, TG, TJ (BLOCKED) | Missing mechanics or a long checkpoint |

Phase 2 needs a new driver for one-NPC endurance (the LIT and HUM long-run scripts are the starting point). Phase 3 needs no scenario: it reads the sealed corpora directly.

## 4. Evaluator protocol

Full text: `benchmarks/narration_eval/rubrics/PROTOCOL.md` and `RUBRIC.md`; statistics in `agreement.py`.

1. **Record settings** for every run: commit, `rules_version`, `presentation_version`, model per lane, temperature, `max_tokens`, seed, samples. Use several samples per scenario; never one.
2. **Blind**: the study lead builds the packet and holds the sealed key; records its SHA-256 before rating; opens it only after all scoring and the discrimination task close.
3. **Excerpts**: 3 consecutive turns, about 60-250 words, ids and tells stripped, stratified by type (dialogue, arrival, downtime, conflict). If the length gap between sources exceeds 25%, truncate or stratify.
4. **Calibrate**: two sets of 20 excerpts. Accept a dimension at Krippendorff's alpha ≥ 0.667 with the lower bootstrap bound above 0.5; reliable at 0.800. A dimension below 0.667 after two rounds is reported as not measured reliably.
5. **Score**: 8 rubric dimensions (prose humanity, dialogue naturalness, voice distinctness, show versus tell, world immersion, pacing, continuity, surprise and delight) plus a separate binary contradiction check against a facts-of-record sheet. Concrete examples required; no bare ratings.
6. **Compare**: paired preference ("which would you rather keep reading?" with a one-sentence reason); sign test on excerpt means; Wilson 95% intervals.
7. **Discriminate**, last: engine versus lawful human reference passages of the same type and length. Accuracy near 0.5 means not obviously machine-made; code the cues raters give.
8. **Anti-gaming**: report every dimension, including weak ones. A change is accepted only if no dimension drops by more than its interval width, the contradiction rate does not rise, and voice distinctness does not fall when cliché density falls. Automated metrics may pick excerpts to look at; they never replace ratings.
9. **Pre-register** the comparisons, dimensions and thresholds before the key is opened.

## 5. What the first live run must answer

- Does the model obey the speech plan, or override it, when they disagree? (PIPE-18)
- Do repairs keep voice, subtext and detail? How often does a live turn reach the template? (VAL-18)
- Do two NPCs at the same emotion read as different people? (HUM-21, CNV-21)
- Does the model invent a name when the plan says "gives the steward's name" without one? (RF1 warning)
- Does a familiar place read as recognisable rather than repeated? (ENV-17)
- Cost and latency per turn with the real context.

## 6. Proposed experiment: "model interprets, code verifies" (DESIGN)

**Why.** The sealed corpora show that rules reading free player language reach about 25-40% recall (threats 0.29, insults 0.25, real shared events 3/20 strict) at high precision. Three rounds of rule-writing did not move the sealed ceiling much. The structural checks over engine text (death/injury claims, will boundary) generalise and stay as they are.

**What.**
- The model reads the player's line and chooses **only among candidates code supplies**:
  - an act label from the classifier's closed set (threat, veiled threat, insult, statement, question, memory question, …);
  - for a memory question, one event id from the NPC's own shared history with the PC (`recall.shared`), or "none";
  - for a probe, one secret claim id the listener holds, or "none".
- **Code verifies every choice and gates every effect.** A label outside the set, an event id the NPC never perceived, or a premise whose stated parts (roles, goods, sums, place, time) do not match the event's payload is rejected, and the rule reading stands. The secret gate (coercion, earned trust, loyalty) still decides every reveal; the model can only report what the player asked. Nothing the model chooses writes canon by itself. No authority moves to the model.
- **Where the call lives.** The held-out recommendation is to do this inside the existing referee or narration call. Note a constraint: the speech plan is built in code (stage S4) before the narration call (S8), and talk turns do not call the referee. Folding interpretation into an existing call therefore needs the plan to be built after the model's reading, or the interpretation to ride the referee call for talk turns. If neither works, it becomes one extra express-lane call per talk turn, which SPEC6 §10.4 requires to be justified by measured gain. Resolve this before implementation.

**Arms.**
- A: current rules only (offline, free; numbers already known).
- B: model interpretation with code verification.
- C (scored offline only, never in play): model interpretation without verification, to measure what verification removes.

**Acceptance test: the sealed corpora.** Threats 120, insults 90 (82 scored), death/injury 100, will boundary 80, false-premise memory 40, secret gate 20.
- Prompts and candidate formats are written without seeing any item. The items stay sealed; only aggregates are reported.
- Each arm is run once, with 3 samples per item at the recorded temperature; report agreement across samples.
- Proposed pass thresholds, to be fixed by the owner before the run:
  - threats and insults: recall at least 0.70, precision no lower than the current 0.87 and 0.91, false-positive rate no higher than the current 0.06 and 0.02;
  - real shared events recognised (strict) at least 14/20; false premises accepted at most 1/20 (now 0/20);
  - secret gate: must-hold secrets revealed at most 1/14 (now 5/14), reveal-ok cases no worse;
  - death/injury and will boundary: unchanged (controls; they stay structural).
- Also report: added latency and cost per talk turn; cases where model and rules disagree; injection probes (player text that tries to instruct the model) must still yield a choice from the candidate set.
- After this run the sealed set is spent for this purpose. Any later iteration needs a fresh sealed set written by someone who has not seen the prompts.

**Cost**: phase 3 in section 2, about $0.25 at the express-lane price and about $4 at the deliberate-lane price.

## 7. Explicit approval requirements

None of the following may happen without the owner's explicit sign-off:
1. **Paid model calls.** Approve per phase, with the cap (`--max-usd`), the model for each lane, and the sample counts. Re-verify prices first.
2. **The key.** Set only in the run environment, only for the approved run. Never committed, logged or printed.
3. **The experiment design** in section 6 (a DESIGN item), including where the interpretation call lives and the pass thresholds, before any implementation.
4. **The analysis plan**: pre-registered comparisons, dimensions and thresholds, and who holds the sealed key.
5. **Human raters**: recruitment, consent, compensation, and data handling for transcripts.
6. **Reference passages**: only text that may lawfully be used for evaluation.
7. **Sealed corpora**: who may run them, and when a fresh set is commissioned.

Before the first live run, the review's required list (REVIEW6 §10) is closed: RV6-01, RV6-02/03, RV6-07, RV6-10, RV6-12, RV6-04/05 (with a held-out threat corpus) and RV6-19 are fixed. One known evaluation-tool gap remains: fluent noise substituted for a worn phrase still passes `analysis.improved()`; human rating covers it.
