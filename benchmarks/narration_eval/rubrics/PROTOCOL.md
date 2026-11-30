# Blind human evaluation protocol

Purpose: decide, with human evidence, whether a prompt or engine change improves the writing, and whether the writing
holds up beside human-authored fiction. The rubric is in `RUBRIC.md`. Statistics are in `agreement.py`.
Nothing here has been run; no model has been called. All thresholds below are proposals to calibrate.

## 1. Roles

- **Study lead**: builds the packet, holds the sealed key, runs the analysis. Does not rate.
- **Raters**: 3 per excerpt at minimum, 5 preferred. Readers of fantasy fiction; not engine developers. Each rater sees every
  excerpt in a personal random order.
- **Calibration lead**: runs the calibration session. May be the study lead.

## 2. Materials

1. Scenarios and scripted inputs: `scenarios/*.json` (30 adversarial, tests A-J).
2. Outputs from the systems under test, produced by `live_harness.py` (live, needs approval) or by an operator-supplied
   transcript. Each system plays the same inputs from the same seed.
3. Blind packet from `live_harness.py --blind`: `blinded_samples.jsonl` (anonymous ids), `SEALED_key.json` (kept by the
   study lead; its SHA-256 is recorded before rating starts).
4. A "facts of record" sheet per excerpt, written from the campaign db (who is present, what was said before, what the
   engine committed). Raters use it for the contradiction check only.
5. Optional reference passages (see 7).

## 3. Excerpts

- Unit: three consecutive turns (player line plus reply), about 60 to 250 words.
- Strip ids, headers, markdown and any tell (turn counters, "[stop]", template stems). Check the length gap between
  sources (the packet builder prints mean words per source). If the gap exceeds 25 percent, truncate or stratify by length,
  or raters will score length, not quality.
- Stratify by scenario type: dialogue-heavy, arrival/description, quiet downtime, conflict. Draw the same strata for each system.

## 4. Calibration (before any real scoring)

1. Build a calibration set of 20 excerpts: 4 per score band, hand-picked by the calibration lead to span the scale, from
   any source, with the lead's intended scores kept private. Include 2 that contain a deliberate contradiction.
2. Raters score the set alone, using `RUBRIC.md` anchors.
3. Compute Krippendorff alpha per dimension (`agreement.py`, ordinal). Meet: discuss every excerpt where raters differ by 2 or more.
   Record the reason and, if the anchor text caused it, edit the anchor.
4. Re-score a second set of 20 fresh excerpts. Accept a dimension when alpha is at least 0.667 with the lower bootstrap bound
   above 0.5; call it reliable at 0.800. A dimension that stays below 0.667 after two rounds is reported as "not measured
   reliably" and is not used in any pass/fail statement. Do not drop raters to raise alpha; revise the rubric instead.
5. Check the lenient-rater problem: each rater's mean should be within 0.5 of the group mean. If not, discuss the anchors again.
   Do not manufacture high scores by lenient judging (SPEC Audit 27).

## 5. Sample sizes (planning figures)

Unit of analysis is the excerpt, using the mean of its raters, never the individual rating.

| Goal | Size | Basis |
|---|---|---|
| Estimate one share (for example "rated 4 or 5") to within plus or minus 0.10 | about 96 excerpts | normal approximation at p = 0.5 (`required_n_for_proportion`) |
| Detect a rise in that share from 0.40 to 0.60 between two systems, two-sided 5 percent, 80 percent power | about 95 excerpts per system | two-proportion formula |
| Detect AI-vs-human discrimination of 0.65 versus chance 0.50 | about 85 guesses | exact binomial planning |
| Calibration | 2 x 20 excerpts, all raters | see 4 |

If budget allows fewer, say so in the report and widen the stated interval; do not shrink the interval by rounding.

## 6. Analysis

- Per dimension and per system: mean, median, share rated 4 or 5 with a **Wilson 95 percent interval**
  (`agreement.wilson`), and alpha with a bootstrap interval.
- Contradiction check: report the failure rate per system with a Wilson interval. A system's pass rate on the binary check is
  reported next to, never averaged into, the quality scores.
- Comparison of two systems on the same excerpts: paired by scenario and input; use the sign test on excerpt means
  (`binom_two_sided`) and report the effect as a difference in share rated 4 or 5 with its interval. Preference test (see 8) is the
  primary comparison.
- Report weak dimensions even when the average is high. State disagreement items (`persistent_disagreement_items`).
- Record cases where the simpler response was rated higher (SPEC Audit 28): keep the excerpt ids.

## 7. Reference passages

- Include only passages you may lawfully use: your own commissioned samples, public-domain text, or short quotations you are
  permitted to use for evaluation. Do not paste from a competing product unless its terms allow it.
- Reference passages are labelled `source: reference` in the key only. They are never described to raters as coming from the
  engine, and raters are told only "some excerpts come from other sources".
- Match the reference to the scenario type (an innkeeper exchange beside an innkeeper exchange) and truncate to the same length band.

## 8. Tasks for raters

1. **Rubric scoring** (RUBRIC.md): 8 dimensions + contradiction check, per excerpt.
2. **Pairwise preference**: for matched pairs (same scenario, two systems), "which would you rather keep reading?" with a
   reason in one sentence. A or B only; "no preference" is allowed and counted.
3. **Discrimination task** (see 9), done last, after all scoring is closed.

## 9. AI-vs-human discrimination task

Aim: find out whether readers can tell engine output from human-written text. This is a diagnostic, not a goal. An accuracy
near 0.5 means the text is not obviously machine-made; high accuracy shows which excerpts give the game away.

- Set: matched pairs, one engine excerpt and one human-written reference of the same scenario type and length band, order randomised.
- Question: "Which of these two was written by the game's generator?" plus confidence 1 to 3 and a free-text cue ("what gave it away?").
- Run only after rubric scoring is closed, with different or the same raters but never before. Raters must not receive feedback on correctness.
- Report accuracy with Wilson interval and exact p versus 0.5 (`agreement.py --discrimination CORRECT TOTAL`). Code the cues
  (rhythm, stock phrase, too tidy, too explicit, repetition across excerpts) to feed back into analysis flags.
- Interpretation: accuracy is evidence about detectability, not about enjoyment. A system can be easy to spot and still preferred.

## 10. Regression use (Test J)

Run the same scenario set before and after a change with the same seeds. Compare automated reports with
`analysis.py --compare`. Then blind-score a sample of excerpts from turns whose metrics moved most, plus a random sample of
turns whose metrics did not. A change is accepted only if: no dimension drops by more than the interval width, the contradiction rate
does not rise, and voice distinctness (human rating and `voices.separability`) does not fall when cliche density falls.

## 11. Evidence and honesty rules

- Pre-register the analysis plan (which comparisons, which dimensions, the rules in 4 and 6) before opening the key.
- Never open `SEALED_key.json` before scoring and the discrimination task close. Check its hash first.
- Publish all dimensions, including weak ones. Report the number of excerpts and raters with every figure.
- Automated metrics may justify looking at an excerpt. They may not substitute for these ratings.
