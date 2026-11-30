# B. Round 5 defect register

109 findings from five audits, plus the 22 findings (RV5-01..22) the independent review added.
Root causes, repro scripts and evidence for each audit finding are in the auditors' reports (session scratchpad, `r5/<PRS|DLG|NPC|WLD5|ARC>_findings.md`). They are not copied here.

All statuses are **mechanical**: a test, a repro script, or a hand-written corpus run offline with the scripted narrator. No live model and no human rating is behind any "Fixed" below. "Fixed" means the defect no longer reproduces. It does not mean the prose is better.

## How statuses were set

- **Status at review** for the 75 P1/P2 findings is copied from the reviewer's verification table (`REVIEW.md`, section 2). The reviewer re-ran each auditor repro against the code before and after Round 5.
- P3 and design findings are not in that table. They are marked "Fixed (P3, not re-run)" when a Round 5 test names them, and "Not verified" when none does. I did not re-run them. Three P3 rows (DLG-15, ARC-12, ARC-16) were called partial fixes in the review's own RV5 findings, so they show "Partly fixed".
- **After review fixes** says what commit `341807c` changed. Where it closed a gap the reviewer named, the cell says "not re-reviewed": the review fixes were measured on the reviewer's corpora (see G), but the reviewer did not re-run every original repro afterwards.
- Commit codes: B1 `a073ea7`, B2 `f240a1c`, B3 `547065d`, B4 `c40c1c1`, B5 `2cf50f1`, INT `c55b6b5`, RVF `341807c`. Tests are in `runtime/tests/`. "Cited" means the test file names the finding ID.
- Where Round 6 has since found issues in a Round 5 fix, see Round 6.

Status legend: **Fixed** / **Partly fixed** / **Not fixed** / **Regressed** (then fixed) / **Decision** (a product call, not a defect) / **Not verified**.

## Totals

P1/P2 findings, at review (75):

| Status at review | Count |
| --- | --- |
| Fixed | 46 (4 of these came with a new defect, marked "new defect found") |
| Partly fixed | 24 |
| Not fixed | 4 (PRS-02, NPC-13, NPC-16, ARC-23) |
| Regressed | 1 (PRS-05, through RV5-01, a P1) |

The review's total line says 3 of the 46 came with a new defect. Its table marks 4 rows (DLG-07, NPC-07, WLD5-07, ARC-03). I follow the table.

Of the 16 P1 findings at review: 9 fixed (one with a new defect), 7 partly fixed, 0 not fixed. PRS-05 is a P2.

After the review fixes: PRS-05 and the four "new defect found" rows are fixed. Rows marked "gap closed" were closed by the review fixes and not re-reviewed. Open at the end of Round 5: the 4 not-fixed rows, the rows still marked partly fixed, and the review items in the second table.

Severity of the 109 audit findings:

| Severity | Count |
| --- | --- |
| P1 | 16 |
| P2 (including P2/design) | 59 |
| P3 | 27 |
| design or decision | 7 |

## Audit findings

| ID | Sev | Area | Status at review | After review fixes | Commit / test |
| --- | --- | --- | --- | --- | --- |
| PRS-01 | P1 | Runner text: bare speech | Partly fixed | Gap closed by RV5-08 (not re-reviewed) | B1; test_round5_b1; RVF |
| PRS-02 | P2 | Reflex lane: look and examine are templates | Not fixed | Not fixed | none |
| PRS-03 | P2 | Length ignores significance | Fixed | Fixed (side effect RV5-19, open) | B5; test_round5_b5 |
| PRS-04 | P2 | Time and weather screen too lexical | Fixed | Fixed; recall low (RV5-10, open) | B5; test_round5_b5 |
| PRS-05 | P2 | Will-boundary screen blocks involuntary prose | Regressed | Regressed, then fixed (RV5-01) | B5; RVF; test_round5_review_fixes |
| PRS-06 | P3 | Substring leak and stock-phrase checks | Fixed (P3, not re-run) | Fixed | B5; test_round5_b5 |
| PRS-07 | P2 | AI-pattern defence is 19 substrings | Fixed | Fixed (advisory detectors) | B5; analysis.py; test_round5_eval_tools |
| PRS-08 | P2 | Showing vs explaining unguarded | Partly fixed | Partly fixed (4/9 caught) | B5; test_round5_b5 |
| PRS-09 | P2 | Same closer every time | Fixed | Fixed | B5; test_round5_b5 |
| PRS-10 | P3 | Sense hint is a 3-way rotation | Fixed (P3, not re-run) | Fixed | B5, INT; test_round5_b5 |
| PRS-11 | P2 | Combat has no encounter state | Partly fixed | Partly fixed | B5; test_round5_b5 |
| PRS-12 | P2 | Narrator can invent combat facts | Partly fixed | Partly fixed | B5; test_round5_b5 |
| PRS-13 | P3 | Template text mechanical or wrong | Fixed (P3, not re-run) | Fixed | B1; test_round5_b1 |
| PRS-14 | P3 | Raw event summaries as memories | Fixed (P3, not re-run) | Fixed | B3, B5; test_round5_b5 |
| PRS-15 | P3 | First tail is brief markdown | Fixed (P3, not re-run) | Fixed | B5; test_round5_b5 |
| PRS-16 | P2 | PC speech rendered as two lines | Fixed | Fixed | B1; test_round5_b1 |
| PRS-17 | design | Humour has no machinery | Decision | Decision (not built) | none |
| PRS-18 | P3 | Dash cap counts NPC speech | Fixed (P3, not re-run) | Fixed | B5; test_round5_b5 |
| DLG-01 | P1 | Unquoted dialogue goes to the referee | Partly fixed | Gap closed by RV5-08 (not re-reviewed) | B1; test_round5_b1; RVF |
| DLG-02 | P2 | Greet, thank and ask verbs are not acts | Partly fixed | Gap closed by RV5-08 (not re-reviewed) | B1; test_round5_b1; RVF |
| DLG-03 | P1 | Topicless questions share a loop key | Fixed | Fixed | B2; test_round5_b2 |
| DLG-04 | P1 | Subject coverage hole | Partly fixed | Gaps closed by RV5-03, RV5-06 (not re-reviewed) | B2; test_round5_b2; RVF |
| DLG-05 | P2 | Price asks answer the wrong item | Fixed | Fixed (turn path) | B1; test_round5_b1 |
| DLG-06 | P1 | Follow-ups not resolved | Partly fixed | Gap closed by RV5-12 (not re-reviewed) | B2; test_round5_b2; RVF |
| DLG-07 | P2 | Unquoted turns missing from history | Fixed, new defect found | Fixed; RV5-05 then fixed | B1; RVF; test_round5_review_fixes |
| DLG-08 | P2 | "Ask about X" with no listener | Fixed | Fixed | B1; test_round5_b1 |
| DLG-09 | P1 | Voice has no register content | Fixed | Fixed (effect MODEL, HUMAN) | B2; test_round5_b2 |
| DLG-10 | P2 | Tic always on | Fixed | Fixed (28% of plans) | B2; test_round5_b2 |
| DLG-11 | P1 | Motives and values barely reach speech | Partly fixed | Partly fixed (`contradiction`, `plan` unread) | B2; test_round5_b2 |
| DLG-12 | P2 | `guarded` is a constant | Fixed | Fixed | B2; test_round5_b2 |
| DLG-13 | P2 | Secrets need near-verbatim wording | Partly fixed | Gap closed by RV5-04 (not re-reviewed) | B2; test_round5_b2; RVF |
| DLG-14 | P2 | Masking masks words, not behaviour | Fixed | Fixed | B2; test_round5_b2 |
| DLG-15 | P3 | "a anger" grammar | Partly fixed | Fixed in plans (B2) and sheet (RV5-16) | B2; RVF |
| DLG-16 | P3 | Name "The Esstead" matches "the" | Fixed (P3, not re-run) | Fixed | B1, B2; test_round5_b1, test_round5_b2 |
| DLG-17 | P3 | Grammar artifacts in `say` | Fixed (P3, not re-run) | Fixed | B2; test_round5_b2 |
| DLG-18 | design | Offline line variety is low | Decision | Not addressed (offline only) | none |
| DLG-19 | design | Voice is static for life | Decision | Not addressed | none |
| DLG-20 | design | Name-giving is automatic | Decision | Not addressed | none |
| DLG-21 | design | Conversation is purely reactive | Decision | Not addressed | none |
| DLG-22 | P2 | NPC memory lines low quality or leaking | Fixed | Fixed | B2; test_round5_b2 |
| NPC-01 | P1 | Memory is chatter, not gifts | Fixed | Fixed | B3; test_round5_b3 |
| NPC-02 | P1 | Memory perspective inverted | Fixed | Fixed | B3; test_round5_b3 |
| NPC-03 | P2 | Mechanical summaries as memories | Fixed | Fixed | B3 |
| NPC-04 | P3 | "you goes" | Not verified | Not verified (no test names it) | B3 (recall rendering) |
| NPC-05 | P1 | Stage is a label, not behaviour | Partly fixed | Partly fixed (greeting only) | B3; test_round5_b3 |
| NPC-06 | P2 | Betrayal has no stage | Fixed | Fixed | B3 |
| NPC-07 | P1 | Off-screen life never reaches a return | Fixed, new defect found | Fixed; RV5-02 then fixed | B3; RVF; test_round5_b3 |
| NPC-08 | P1 | Player cannot ask about NPC life | Partly fixed | Gaps closed by RV5-03, RV5-06 (not re-reviewed) | B2; test_round5_b2; RVF |
| NPC-09 | P2 | Role invisible after meeting | Fixed | Fixed | B4 (reference sheet) |
| NPC-10 | P2 | NPC-NPC ties never voiced | Partly fixed | Partly fixed | none cited |
| NPC-11 | P2 | No condolence or forgiveness acts | Fixed | Fixed | B2; test_round5_b2 |
| NPC-12 | P2 | Sub-threshold feelings change nothing | Partly fixed | Partly fixed (threats still `statement`) | B3 |
| NPC-13 | P2 | Trait expression thin | Not fixed | Not fixed | none |
| NPC-14 | P2 | Tic injected into every plan | Partly fixed | Partly fixed (no de-dup within a town) | B2; test_round5_b2 |
| NPC-15 | P2 | `guarded` always true for majors | Fixed | Fixed | B2; test_round5_b2 |
| NPC-16 | P2 | Non-major NPCs lack psychology | Not fixed | Not fixed (decision pending) | none |
| NPC-17 | P2 | Raw tags reach the narrator | Partly fixed | Gap closed by RV5-16 (not re-reviewed) | B3; RVF |
| NPC-18 | P2 | Grief never reaches speech | Fixed | Fixed | B2; test_round5_b2 |
| NPC-19 | P3 | Start place never visited | Not verified | Fixed per commit text; not re-run | B3 |
| NPC-20 | P2 | No NPC availability or activity | Partly fixed | Partly fixed (no busy act) | B4 (role timetables) |
| NPC-21 | P3 | Memory has no subjective valence | Not verified | Not addressed | none |
| NPC-22 | P3 | No willingness-to-forgive model | Decision | Decision (not built) | none |
| WLD5-01 | P1 | No descriptive substrate per place | Fixed | Fixed | B4; test_round5_b4 |
| WLD5-02 | P1 | Marsh city reads like mountain village | Fixed | Fixed | B4; test_round5_b4 |
| WLD5-03 | P2 | Arrival scene is empty | Fixed | Fixed (night bug RV5-18 then fixed) | B4; RVF |
| WLD5-04 | P1 | No season, weekday or festival | Fixed | Fixed | B4; test_round5_b4 |
| WLD5-05 | P3 | Weather is global | Not verified | Partly addressed (local temperature on card) | B4 |
| WLD5-06 | P2 | No geography guard | Partly fixed | Gap closed by RV5-09 (not re-reviewed) | B4; RVF; test_round5_review_fixes |
| WLD5-07 | P2 | `since_last_visit` empty | Fixed, new defect found | Fixed; RV5-02 then fixed | B3; RVF; test_round5_b3 |
| WLD5-08 | P2 | Place revisits: two buckets | Fixed | Fixed | B3 (visit-habit line) |
| WLD5-09 | P3 | Fixtures and transient states mixed | Fixed (P3, not re-run) | Fixed | B4; test_round5_b4 |
| WLD5-10 | P2 | Texture packs live-only | Fixed | Fixed | B4; test_round5_b4 |
| WLD5-11 | P2 | Town-talk line is global and never ages | Fixed | Fixed | B3, B4; test_round5_b4 |
| WLD5-12 | P2 | Reputation has no visible consequence | Partly fixed | Partly fixed; prices unchanged (DECISION) | B4; test_round5_b4 |
| WLD5-13 | P2 | PC appearance invisible | Fixed | Fixed | B4; test_round5_b4 |
| WLD5-14 | P2/design | Culture is shallow | Partly fixed | Partly fixed; one culture (DECISION) | B4 |
| WLD5-15 | P3 | Journeys carry no landscape | Fixed (P3, not re-run) | Fixed | B4; test_round5_b4 |
| WLD5-16 | P3 | Unmet NPCs share epithets | Fixed (P3, not re-run) | Fixed | B4; test_round5_b4 |
| WLD5-17 | P2 | Routines are two-state | Fixed | Fixed | B4; test_round5_b4 |
| WLD5-18 | P2 | Crowds not modelled | Fixed | Fixed (footfall line) | B4; test_round5_b4 |
| WLD5-19 | P3 | Living-settlement loop wastes the sim | Fixed (P3, not re-run) | Fixed | B4; 7403573; test_round5_tradeless |
| WLD5-20 | P3 | Sense hint ignores place | Fixed (P3, not re-run) | Fixed | B4, INT; test_round5_b4 |
| ARC-01 | P2 | Dead threads keep producing hooks | Fixed | Fixed | B4; test_round5_b4 |
| ARC-02 | P1 | Context is boilerplate | Fixed | Fixed | B4, B5; test_round5_b5 |
| ARC-03 | P2 | `since_last_visit` never fires | Fixed, new defect found | Fixed; RV5-02 then fixed | B3; RVF; test_round5_b3 |
| ARC-04 | P2 | First tail is seed markdown | Fixed | Fixed | B5; test_round5_b5 |
| ARC-05 | P2 | Opener fingerprint counts runner text | Fixed | Fixed | B5; test_round5_b5 |
| ARC-06 | P3 | 4-grams cut alphabetically | Fixed (P3, not re-run) | Fixed | B5; test_round5_b5 |
| ARC-07 | P2 | Repetition control fights identity | Partly fixed | Partly fixed (short-value details still worn) | B5, INT; test_round5_b5, test_round5_integration |
| ARC-08 | P2 | Contract text fills the avoid list | Fixed | Fixed | B5; test_round5_b5 |
| ARC-09 | P2 | Repair ladder spends calls | Fixed | Fixed (side effect RV5-07 then fixed) | B5; RVF; test_round5_b5 |
| ARC-10 | P3 | Avoid cut when budget binds | Fixed (P3, not re-run) | Fixed (trimmed on 81 turns to 0) | B5 |
| ARC-11 | P2 | `/renarrate` re-sends the same request | Fixed | Fixed | B5; test_round5_b5 |
| ARC-12 | P3 | `presentation_version` misses inputs | Partly fixed | Gap closed by RV5-14 (not re-reviewed) | B5; RVF; test_round5_b5 |
| ARC-13 | P2 | Unmet names only prompt-guarded | Partly fixed | Gaps closed by RV5-02, RV5-03 (not re-reviewed) | B5; RVF; test_round5_b5 |
| ARC-14 | P2 | Speech-plan conformity unchecked | Partly fixed | Gap closed by RV5-07 (not re-reviewed) | B2, B5; RVF |
| ARC-15 | decision | Narration creates state | Decision | Decision | none |
| ARC-16 | P3 | Contract wording hits the leak list | Partly fixed | Gap closed by RV5-16 (not re-reviewed) | B5; test_round5_b5 |
| ARC-17 | P2 | Memory duplicated and contradictory | Fixed | Fixed | B5; test_round5_b5 |
| ARC-18 | P3 | Unexplained or duplicated fields | Fixed (P3, not re-run) | Fixed | B5; test_round5_b5 |
| ARC-19 | P2 | Hook repertoire exhausted | Partly fixed | Gap closed by RV5-02 (not re-reviewed) | B4; RVF; test_round5_b4 |
| ARC-20 | P2 | Pacing knobs inert or crude | Fixed | Fixed | B5 |
| ARC-21 | P3 | Sense hint degenerate | Fixed (P3, not re-run) | Fixed | B5, INT |
| ARC-22 | P2 | Closing control weak | Fixed | Fixed | B5; test_round5_b5 |
| ARC-23 | P2 | Quirk pool tiny | Not fixed | Not fixed (replay-hashed file; mitigated by 28% tic rate) | none |
| ARC-24 | design/P2 | STATIC_SYSTEM overgrown | Fixed | Fixed (845 to 446 words) | B5; test_round5_b5 |
| ARC-25 | P3 | Dialogue sameness not tracked | Fixed (P3, not re-run) | Fixed (measured in analysis.py) | B2; analysis.py |
| ARC-26 | P3 | Unused hook counts as offered | Fixed (P3, not re-run) | Fixed | B5; test_round5_b5 |
| ARC-27 | decision | Adaptive direction is per-turn only | Decision | Decision (not built) | none |

## Review findings (RV5-01..22)

Found by the independent review of `47b66c2`. Evidence type: MECHANICAL for all; effect on live prose is MODEL where noted. "Regression" means the behaviour was better at `a2397ec`.
The "Status" column is from commit `341807c`'s message and test file `test_round5_review_fixes.py`. Corpus numbers are from the reviewer's hand-written corpora.

| ID | Sev | Title | Regression? | Status | Commit / test |
| --- | --- | --- | --- | --- | --- |
| RV5-01 | **P1** | Will-boundary (player agency) screen weakened: hostile blocked 2/30 | Yes | Fixed: hostile blocked 30/30, benign 0/19; PRS-05 sweep 0/65 blocked | RVF; test_round5_review_fixes |
| RV5-02 | P2 | `since_last_visit` and the news hook name people the PC has never met | New | Fixed: unmet people rendered by epithet | RVF; test_round5_review_fixes |
| RV5-03 | P2 | Rumours about the PC, or about the speaker, told again and again | New | Fixed: such claims skipped; unmet names masked in `say` | RVF; test_round5_review_fixes |
| RV5-04 | P2 | Any mention of "secret" made a trusted NPC reveal their own | Yes | Fixed: a probe gets a guarded answer; a reveal needs trust and a matching topic | RVF; test_round5_review_fixes |
| RV5-05 | P2 | Unquoted turns stored in canon as literal command text | New (from DLG-07 fix) | Fixed: the spoken content is stored, not the frame | RVF; test_round5_review_fixes |
| RV5-06 | P2 | "Don't know" became the default answer (8.6% to 39.1% of acts) | Yes | Fixed: 11.7% on the reviewer's 1,000-turn run (baseline 8.6%) | RVF; test_round5_review_fixes |
| RV5-07 | P2 | A line that breaks its plan still shipped and became canon | Partial fix of ARC-14 | Fixed: the plan's line replaces it before it is shown or recorded | RVF; test_round5_review_fixes |
| RV5-08 | P2 | Bare interjections ("Morning!", "cheers") gave "You morning." plus a roll | Partial fix of PRS-01, DLG-01 | Fixed: interjections are speech | RVF; test_round5_review_fixes |
| RV5-09 | P2 | Geography claim check leaky and noisy: 8/15 caught, 6/12 false flags | New | Fixed: 15/15 caught, 0/12 flagged | RVF; test_round5_review_fixes |
| RV5-10 | P3 | Time and weather patterns too narrow (5/15 time, 5/13 weather caught) | Yes (deliberate trade, overshot) | Not fixed | none |
| RV5-11 | P3 | Plan conformity misread "a copper"; two validators overlap | New | Partly fixed: "a copper" is one copper; validators not merged | RVF |
| RV5-12 | P3 | Recap shadowed by `ask_memory`; role referents limited to same town | Partial fix of DLG-06 | Partly fixed: recap now outranks `ask_memory`; cross-town referent not stated as fixed | RVF |
| RV5-13 | design/P3 | "Are you hiding something?" is a perfect secret detector | Changed form of NPC-15 | Decision pending | none |
| RV5-14 | P3 | `presentation_version` misses inputs | Partial fix of ARC-12 | Fixed: hashes the inputs the review named | RVF; test_round5_review_fixes |
| RV5-15 | P3 | One grievance up to five times in one request | New (integration) | Not fixed | none |
| RV5-16 | P3 | Raw affect grammar and "the PC" reach the reference sheet | Partial fix of DLG-15, ARC-16 | Partly fixed: "an anger" fixed; the standing phrases in the scene block are not stated as fixed | RVF |
| RV5-17 | P3 | Card shows local temperature; exposure used the global one | New (integration) | Fixed: exposure uses the local temperature | RVF |
| RV5-18 | P3 | Street line ignored the hour for settlements not yet peopled | New | Fixed: street line keeps rest hours | RVF |
| RV5-19 | P3 | Familiar in-town walks grew from 34 to 57 words | Yes | Not fixed | none |
| RV5-20 | P3 | Turn latency up 29-37%; move p95 doubled (28 to 54 ms) | Expected cost | Not fixed (within budget; snapshot idea for 100k-turn campaigns) | none |
| RV5-21 | P3 (doc) | The B5 rule map says "enforced in code" for rules that are only logged | n/a | Not fixed in the rule map | none |
| RV5-22 | design | Prompt instructions migrated into the contract data | n/a | Decision; needs MODEL and HUMAN evidence | none |

Reading RV5-11, -12 and -16: the commit message lists them as fixed without detail. I mark "partly fixed" where the review described two sub-problems and the commit names only one. This is a conservative reading; the sub-problem may also have been fixed.

## Decisions and deferred items

| Item | Question | State |
| --- | --- | --- |
| PRS-17 | Humour as a trait or as model improvisation | Open |
| DLG-19, DLG-20, DLG-21 | Voice development, automatic name-giving, NPC-initiated purposes | Open |
| NPC-16, NPC-22 | Psychology for non-major NPCs; a forgiveness model | Open |
| RV5-13 | Let traits drive bristling refusals from people with nothing to hide, and non-tells from honest holders | Open |
| WLD5-12 | Prices and attitude after a deed | Open |
| WLD5-14 | More than one culture per campaign | Open |
| ARC-15 | Narration creating authoritative state (conflicts with the rule that narration changes none) | Open |
| ARC-27 | Medium-term model of the player's preferred style | Open |
| ARC-23 | Tic and gesture pools: needs a replay-gated change to `personality.json` | Deferred |
