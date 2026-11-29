# 05 Variety

Phase 5 · Status: **Implemented, Tested, Integrated (offline)** · Module: `variety.py` (plus narration, turn, mechanics templates) · Rules: `rules/variety.json` · Tests: `test_p05_variety.py` (7)

## 1. Executive assessment

Long campaigns die of sameness: the same "rain ticks on the slates", the same shrug from the same innkeeper, every scene ending on someone waiting. Phase 1 already caps stock phrases inside a scene; this phase adds memory across scenes. Each committed scene stores a compact fingerprint; before the next scene the narrator gets a short avoid list drawn from recent fingerprints, and the same patterns are checked afterwards. Variety is presentation only: it never removes a fact, never changes a decision, and lets familiar places stay familiar.

## 2. Ideal player experience

A phrase the engine coined becomes worn after three of the last fifty scenes and stops appearing. A character who shrugged twice in twenty scenes finds another way to show indifference. Scenes stop ending on the same note three times running. The zero-cost reflex lane rotates its wording, so checking inventory or returning to the inn does not print the same sentence every time.

## 3. Failure modes and controls

| Failure | Control |
| --- | --- |
| Coined phrases recycled | Distinctive 4-grams (at least two content words) counted over 50 scenes; worn at 3; up to 8 in the avoid list |
| Signature gestures overused | Gesture lexicon per speaker over 20 scenes; cap 2 |
| Same closing beat | Closing type of the last 3 scenes; avoid when identical |
| Same paragraph opener | Opener classes over 5 scenes; avoid when over half |
| Template monotony | Seeded rotation among variants, skipping stems used in the last 5 scenes |
| Variety damaging quality | Only repair-severity findings; mandatory beats, facts and plans are untouched; familiarity allowed |

## 4. Decisions

1. **Fingerprints, not transcripts.** Scenes store openers, closing type, gestures by speaker and up to 80 4-grams; windows read metadata only, so cost stays flat as campaigns grow.
2. **Attribution by beat speaker,** so "She nods" in narration counts against the right character.
3. **Short avoid list in the uncached delta,** never a style lecture; repetition is enforced by code after generation.
4. **Motif-level variety for hooks stays in phase 3** (motif window), and scene-type rhythm in phase 4; this module covers wording and gesture.

## 5-8. Components, lifecycle, algorithms, data

`features(segs, text, beat_speakers)` at commit; `hints(recent_meta, speakers)` before narration; `check(segs, hints, beat_speakers)` in validation; `pick(options, key, recent_plains)` for templates. Scene metadata gains `fp {openers, closing, gestures, ngrams}`; the contract model view gains `avoid {avoid_phrases, avoid_gestures, avoid_closing, avoid_opener}`. All thresholds and template variants are in `rules/variety.json`.

## 9. Integration

Reads scene metadata (history plane). Writes metadata only. Narration and validators consume hints; mechanics templates consume `pick`. Phase 13 (personality) will add character-specific gesture whitelists so signature habits are exempt, as Design v3 requires for catchphrases.

## 10-14. Examples, persistence, performance, cost, security

A worn phrase in three recent scenes appears in the avoid list and is flagged if used again. Fingerprints are deterministic and recomputed from stored segments if needed. Window computation reads at most 50 metadata rows. Adds about 30-80 tokens to the uncached delta; no extra calls; repairs bounded by phase 1's ladder.

## 15. Testing

Feature extraction; worn phrase to hint to finding; gesture cap per speaker, not others; closing and opener streaks; template rotation; reflex wording varies over a session; fingerprints stored and mandatory beats kept.

## 16. Risks

Lexical fingerprints miss structural sameness (same scene shapes with new words); semantic repetition needs sampled model review, planned with phase 26's offline evaluation. Gesture lexicon is English-only and finite.

## 17-20. Roadmap, acceptance, status, recommendation

Next: personality whitelists (13), sampled structural review (26). Live acceptance: in a 1,000-scene run, no distinctive 4-gram appears in more than 3 of any 50 consecutive scenes; blind raters do not flag repetition more than the baseline. Implemented and tested offline. Adopt.
