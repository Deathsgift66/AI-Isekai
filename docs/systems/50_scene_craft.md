# Phase 50: scene craft

Status: **Implemented, Tested (offline)**. Presentation only: no event, no projector, seed or store change, no model call.

- **Modules:** `runtime/scenecraft.py` (all logic). Hooks outside it: `turn.py` (4 lines), `narration.py` (4 lines), `play.py` (7 lines), `variety.py` (2 lines); the full list is at the end.
- **Rules:** `rules/scenecraft.json`, a presentation input (`narration.PRESENTATION_INPUTS`, with `runtime/scenecraft.py`), never a replay rule. Each piece has its own `enabled` switch; off restores the behaviour before this phase.
- **Tests:** `test_scenecraft_establishing.py`, `_bridge.py`, `_one_action.py`, `_rhythm.py`, `_look.py`, `_smoke.py`; measurement: `python3 -m benchmarks.scenecraft_measure`.
- **Source of the ideas:** the film-research write-up (AI short-film production practice, ranked ideas 1-8). The practices are film practice, applied here by analogy; none was measured on LLM text before this phase.

## Why

The goal is that playing feels like living in the world. The engine already beats film on consistency (canon, beat lists, validators). What film adds is craft: how a place is introduced, how a session is re-entered, how long a beat is, how lengths vary, how a look stays fixed. Every piece below is chosen by code from canon the engine already holds; none invents a fact and none costs a call.

## What each piece does

### 1. Establishing shot on arrival (film idea 2; `establishing`)

Film practice: open on a wide establishing shot with a few concrete details instead of a generic "beautiful street" ([OpenAI Sora 2 prompting guide](https://developers.openai.com/cookbook/examples/sora/sora2_prompting_guide)).

When the PC moves, `establishing()` composes one arrival line from three slots and replaces the old template sentence in the arrival beat's `plain` (so there is no double "lies before you ... You see the stallholder"); the beat's `fact` carries it ("open with this picture, keeping its three facts: ...") and the beat stays mandatory, so the validators already hold the narrator to it.

- **Light:** `rules/scenecraft.json` `light[class][part]`, where the class (fair/grey/dark) comes from the calendar's weather state and the part from the clock. Indoors it is "outside it is raining" instead of a sky.
- **Detail:** one of the place's own concrete things, from `place.fixtures` (profile features, pinned details, what play has added, changed things).
- **Doing:** the first present person's activity, from the timetable (`place.scheduled` and the role's slot for the hour) and a role table: at the post the routine gives them, at ease in the inn's hours, resting off shift, passing through when their day is elsewhere, resting when bedbound. Nobody present (and the settlement's street line names no one in sight): a stillness line with the weather's sound. Never an invented person.
- **Forms:** first visit `full` (all three), return after a day `mid` (light and doing, no detail), return inside the day `short` (the existing "Back at / familiar now" line stays; only "X is here" becomes what X is doing). After a wait or sleep of six hours or more, `wake` (new light and doing appended to the time-passes beat).
- **Variety:** each slot's wording is recorded in the scene's metadata (`scenecraft.estab`) and a slot is not reused within the last three arrivals while its pool allows (`variety._h` hash order, least recently used when exhausted). Every template pool is larger than the window (a test).

### 2. Cold open (film idea 3; `bridge`) and tagged endings (OpenArt ideas; `ending`)

Film practice: Air Head cut to a voice-over spine and wrote a new line when the edit needed a beat ([fxguide](https://www.fxguide.com/fxfeatured/actually-using-sora/)); OpenArt's guide opens on conflict, ends on a payoff or an unresolved choice ([OpenArt shorts guide](https://openart.ai/blog/ai-shorts-generator-guide/)).

- **Previously.** `previously(game)` is 2-4 lines: where you are (place, hour, weather), `Lately:` the PC's most salient perceived events of the last three days (`chronicle.entries`, ranked by event salience, "You came to" only if nothing else), `Still hanging:` open promises and debts the PC is party to and the clue of an open mystery they hold. The knowledge filter is the chronicle's own (PC-perceived events only) plus `codex.masker` for unmet names; another person's business never appears. Printed by `runtime/play.py` before the prompt on resume, never on a new campaign.
- **Time skips.** A turn that passes more than 2,880 minutes (two days: a season's rest, a long journey, a three-day wait) is recorded as a skip (`scenecraft.skip`); the NEXT scene opens with a bridge of what happened during the skip and what is hanging (prefixed to its first beat's plain and fact). A resume that already printed the recap does not repeat it.
- **Ending type.** Each model-written scene records `scenecraft.end_type`: hook (a hook was shown), last-words, cliffhanger-question, payoff (the scene weighed at pacing's linger level, or closed on someone's small deed), else quiet. Reflex scenes are not tagged.
- **Run rule.** When the last three tagged scenes share a type, the closing kinds that would repeat it are set aside (`variety.end_on(exclude=...)`), and a run of hook scenes closes the hook door for that turn (`after_plan`), unless pacing wants it (after something hard, or a compressed stretch). `scenecraft.end_rule` records when it fired.

### 3. One action, one focus per beat (film idea 1; `one_action`)

Film practice: "one clear camera move and one clear subject action" per shot; shorter units follow instructions better (Sora 2 guide, above).

- **Engine side, before the call.** `lint_beats`: an engine sentence (a beat's `plain` and `fact`) joining two actions by different subjects with an explicit conjunction is split into two sentences. `cap_beats`: past four beats in one call, scenery beats (`change`, `observe`) become optional, oldest first; a speaker's beat and the stop beat never do. Beats are never renumbered or inserted (speech recording maps by beat id).
- **Output side, never a regeneration.** `tidy` (called from `narration._attempt`) splits a model sentence that crams two actions by different subjects at the join and notes an `auto` finding `two_actions`. One subject doing two steps, lists, pronoun subjects, "you can see ..." lists and anything in quotation marks are left alone. The splitter uses closed-class morphology (`prose.IRREGULAR`, determiners, prepositions), not phrase lists.
- **Not done:** splitting one beat into two beat ids, or two renders for a long scene (that would add a call or break speech recording).

### 4. Cut rhythm (film idea 4; `rhythm`)

Film practice: retime so the piece does not drag; vary shot lengths (fxguide).

Pacing and variety track scene type and closings but not scene length, so `cut_rhythm` extends pacing: when the last three model-written scenes sit within 15% of one length, the next word target moves out of that band by a hash-chosen 20-35% of the run's length, inside the pacing band (`floor_words` to the lane ceiling). A weighty moment (mode linger) is only lengthened, an aftermath only shortened, a compressed stretch and the reflex lane are untouched. It edits the pacing target, so the player's `/style` length still multiplies afterwards (`narration.target_for`).

### 5. Style bible and fixed look (film ideas 7 and 8; `style_bible`, `look`)

Film practice: one style direction per piece, repeat exact descriptions for continuity; "unless you describe these details, Sora will make them up" (fxguide; Sora 2 guide).

- **Style bible.** A locked block from a table keyed by the brief's tone (presets plain, grounded, gothic, pastoral, heroic, wry; keywords matched as whole words; default plain): tone words, a banned register list and a rhythm preset. It is a pure function of the tone text and only the table's own words reach the prompt, so it is identical every turn and carries no player text. It sits in the campaign block (`cache: 5m`), not the scene block. The genre field is not in the contract, so only the tone selects the preset.
- **Fixed look.** `look(seed, entity)`: two of hair, eyes, build and a mark per person, chosen from the species' table (when the entity records one; read tolerantly) or the role's or the default, by a hash of seed and entity id alone. A place gets a door-or-sign colour and a finish by kind (not for settlements). Presentation-side derived data: never an event, never stored, so it cannot drift. People: appended to the reference sheet's `visibly:`; places: `Look:` on the scene card.
- **Contradiction check.** A model sentence that names exactly one present person (or is in the third person with one person present) and gives a hair colour next to a hair noun, an eye colour next to "eyes", a build word, or a negated mark that differs from that person's fixed look is dropped in code (an `auto` finding `look_contradiction`); if that would empty the segment it says the beat's plain sentence. Colours and builds are grouped ("fair"/"blond" agree). Words the contract itself supplies (an epithet "with a heavy grey beard") are never judged; quotes and speech are never touched.
- **Existing tools are unchanged:** `place.looks` epithets for unmet same-role strangers ("the smith with a green headscarf") and `continuity` details still stand; the fixed look sits beside them.

### 6. Smoke test (OpenArt "test a short scene against a fixed checklist"; `test_scenecraft_smoke.py`)

Idea 5 (best-of-two generation) was not built. Idea 6 only as: every new template line, light phrase, activity, stillness line, look entry and style preset renders through the scripted narrator and the real validators with no blocking or repair finding.

## Tunables

All in `rules/scenecraft.json`: `establishing` (variety_window, wake_minutes, forms, tables), `bridge` (skip_minutes 2880, window_days, max_events, max_threads, labels), `ending` (max_run 3, free_modes, kinds), `one_action` (max_beats 4, optional_kinds, joins), `rhythm` (window 10, run 3, same_band 0.15, jitter 0.35), `style_bible` (presets), `look` (tables). Each has `enabled`.

## Measured (offline, scripted narrator, 3 seeds x 100 turns, `benchmarks/scenecraft_measure.py`; token counts are `llm.estimate_tokens`, about four characters a token; live tokens unmeasured)

| | all off | all on |
|---|---|---|
| prompt tokens per narration call (static / campaign / scene / user) | 1287 (669 / 272 / 45 / 301) | 1403 (669 / 360 / 50 / 324) |
| ... on arrival calls | 1392 | 1529 |
| arrivals with an establishing line (of 36 move scenes) | 0 | 33 (16 full, 17 mid) + 24 wake scenes |
| repeated first-sentence stems within 3 arrivals | 0.111 | 0.0 |
| template-fallback rate (model-lane scenes) | 0.0 | 0.0 |
| skips bridged | 0 | 3 of 3 |
| ending-type longest run (run rule off / on) | 28 | 7 |
| longest same-length target run, compress excluded | 6 | 4 |
| engine sentences split / beats made optional | 0 | 7 fields / 0 |
| event log identical on vs off | | yes (every piece) |

Per piece: establishing +44 tokens on an arrival call (+23 over all calls); style bible +88 tokens once per campaign block, cached (5m, constant per campaign); look +4 tokens per call on average in the cached scene block; bridge, ending, one_action and rhythm add under one token per call on average. The campaign block stays cached across turns (a test asserts it is byte-identical every turn). 3 of 876 scripted sentences are split by the cram check, all genuine.

## Deliberately not built

- **Best-of-two generation (idea 5):** doubles output tokens on chosen turns; the film ratios do not transfer and the validators already do the selecting. Needs live telemetry first.
- **Splitting a beat into two beat ids or a second render:** adds a call or breaks speech recording by beat id.
- **A semantic contradiction checker beyond hair, eyes, build and marks:** clothing, age and scars by place are not judged.
- **Genre in the style bible, and the player editing it:** the contract carries only the tone; editing at chapter boundaries (the research's `/ooc` idea) is a product decision.
- **Real-time gaps between sessions:** the recap prints on every resume; a "welcome back after N days" variant waits for telemetry on how players reopen.

## Lines touched outside `scenecraft.py`

`runtime/turn.py`: import; `SC.after_plan(...)` after `PACE.plan`; `V.end_on` call became `SC.end_on(self, pace, ...)`; `SC.finish(self, meta)` before commit; `SC.shape(...)` at the end of `contract()`. `runtime/narration.py`: import; two entries in `PRESENTATION_INPUTS`; `SC.style_bible(c.tone)` in `campaign_block`; `SC.tidy` in `_attempt`. `runtime/play.py`: import and the recap block on resume. `runtime/variety.py`: `exclude=()` on `end_on`.

## Section to code to test

| Piece | Code | Test |
|---|---|---|
| Establishing | `scenecraft.establishing`, `wake`, `shape` | `test_scenecraft_establishing.py` |
| Cold open, endings | `bridge_lines`, `previously`, `_skip_lead`, `end_on`, `after_plan`, `finish` | `test_scenecraft_bridge.py` |
| One action | `split_cram`, `lint_beats`, `cap_beats`, `tidy` | `test_scenecraft_one_action.py` |
| Rhythm | `cut_rhythm` | `test_scenecraft_rhythm.py` |
| Style bible, look | `style_bible`, `look`, `place_look`, `check_look` | `test_scenecraft_look.py` |
| Smoke | all tables | `test_scenecraft_smoke.py` |
