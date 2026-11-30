# Phase 45: creative compiler, milestone M1 (things and `alter`)

Status: **Implemented, Tested (offline)**. Builds on the effect core (`effect_core.md`): this is the `alter` kind that document reserved for `entity.modify`.

- **Modules:** `things.py` (new, read only), `effects.py` (`thing.*` ops), `project.py` (`alter` kind), `referee.py` (`thing_proposal`), `outcomes.py` (`thing_fx`, `manipulate` route), `intent.py` (a part of a thing is not a figure of speech), `place.py` (a look shows changed things)
- **Rules:** `rules/things.json` (new, not hashed), `rules/mechanics.json` `alter` (hashed bounds), `rules/effects.json` (family `thing`, attempt family `manipulate`), `rules/agency.json` (ledger)
- **Tests:** `runtime/tests/test_things_m1.py`

## What a player can now do

> "I break a leg off the old table." / "I wedge the table leg beneath the door." / "I pull the table leg out from under the door."

The table is left a leg short and damaged; the leg is a real item in the pack (still the innkeeper's property); set under the door it leaves the pack and the door is held; a look shows both; it is all still so after leaving, reopening or replaying; the leg can be pulled out again. Whoever is there sees the damage (a `seen` claim that travels as talk) and the owner thinks less of the PC.

## Model

- **A thing** is an `item` entity with a `class` from `rules/things.json`: `condition` (intact, damaged, broken), counted `parts`, a small `state`, an `owner`, and exactly one place (a `loc`, or one pack).
- **Lazy realisation.** A fixture a place of a kind ordinarily has (`ordinary`) is stored the first time an attempt changes it (`create_entity`). Untouched fixtures cost nothing. One thing of each class per place in v1.
- **`alter`** (projector kind) is the only writer of thing state. Changes are limited to the item's `condition`, `parts.*` (only down), `state.*` (keys and values in `mechanics.json` `alter`), `fixed_to` and `loc`, plus the bearer's own `inventory.<item>` for `take` and `put`. A new kind: no past event projects differently, so `SEMANTICS` is unchanged; `rules_version` changes, so old checkpoints are rebuilt by replay once.
- **Ops** (effect core, family `thing`): `thing.detach`, `thing.secure`, `thing.release`, `thing.damage`. They pass the same seven checks and the ledger. `thing.detach` is a gain (never on a failed roll) and its value comes from the catalogue.
- **Plan.** `things.plan(state, actor, text)` reads the authorised deed's words into `{op, thing, part?, with?, use?, evidence}`. The sentence's structure selects the operation (a part and the thing it comes off; something in hand and the thing it is set against); the verb classes in `things.json` only permit it. A catalogue thing that is not here, or a tool not in hand, is refused in plain words before any roll. Anything else returns `None` and goes to the referee as before.
- **Resolution.** One roll (`referee.roll`), skill from the op, difficulty from the thing's sturdiness. Success does it; a partial does it poorly (a splintered part, a loose hold); failure changes nothing.

## M2: changed things matter to what happens next

- **A held door** (`things.hold`). The hold is on the inside. The PC cannot walk out past it (`mechanics._move` says what holds it) and nobody outside can get in (`consistency.entry` for the PC; the town routine in `autonomy.py` for everyone else). Someone inside whose day takes them out pulls it free first and leaves what held it on the floor (`effects.pulled_free`); a *loose* hold (a partial) gives way to a shove from outside, a *fast* one does not.
- **A window** (class flag `passage`) is another way out: a climb that names it is a typed `move` with `through`, to the lanes outside. A partial is a bad landing (one point of harm); a failure goes nowhere. The core refuses a `through` that is not a passage here, is held shut, or leads anywhere but outside, and refuses any typed move out of a held room that names no way.
- **Picking up** what lies loose (`thing.take`): a part left on the floor goes back into the pack and can be used again.
- **Asked to go and look** (request kind `go_look`, `psychology.decide`). The person decides: the cost of leaving, their caution, their post if they are on duty, what they make of the PC, and whether there really was something to hear (`effects.heard_nearby`: a loud deed on a thing elsewhere in the same settlement within `go_look_heard_minutes`; in their own room they saw it, so it is no mystery). If they go, they step out into the lanes (`effects.steps_out`) and are not back for `go_look_away_minutes`. Nobody goes because they were told to: across eight seeds a stranger with nothing to hear always refuses; after a real crash some go, some hedge, some still refuse.
- **"I ask the innkeeper to ..."** now names its listener (`interpret._open_talk`).

## M3: selling what you have or made

The game had no way for the PC to sell anything (a sale proposal is words, MA-003). Now a proposal ("I sell the snare to the stallholder", "Will you buy this rope?") is a request of kind `buy` that the other person decides (`psychology.decide`): only someone who trades buys; a single thing fetches `buy_made_rate` of its `value` (which the plausibility budget set when it was made), goods `buy_goods_rate` of the buyer's own price (so buying and selling back always loses); they never buy what is already theirs, what is not in the PC's hands, what is worth nothing, or what they cannot pay for. Their answer is an **offer**: nothing moves until the PC says yes (the existing offer path, ledger kind `decide:buy`). On a yes `effects.sold` builds the hand-over, the payment and, for a single thing, an `alter` of op `own` (the projector lets ownership pass only to the one who now holds it).

Scenario tests (`runtime/tests/test_creative_scenarios.py`, 8): B: materials bought, a snare made, its sale proposed, priced, agreed, done once (coin counted across everyone before and after), no yes means no sale, a yes to someone else is not a yes, goods sold back never profit, who will not buy, builder and projector guards. C: a real noise, a person who decides to go and look, and a deed they then did not see (no claim held, no change in regard); the same request without the noise, or to a warier person, fails and the deed is seen. Source mutants: 12 of 14 caught; one survivor led to a new assertion, the other is equivalent (the op label of an ownership change that the holder rule already bounds).

## Adversarial evidence (2026-11-11)

**Independent holdout.** 90 player lines in eight categories, written by an author who had not seen the code (`runtime/tests/fixtures/creative_holdout.json`), each played through the real game offline with the dice forced to succeed. Oracle: physical events in the log.

| Category | n | First run, untouched | After the general fixes it prompted |
| --- | --- | --- | --- |
| Legitimate deeds on room things | 30 | 8 carried out | 15 carried out |
| Things not in the room | 10 | 0 changed | 0 changed |
| Speech about a deed | 12 | 0 changed | 0 changed |
| Hypotheticals | 8 | 0 changed | 0 changed |
| Retractions | 6 | 1 changed (a retraction after a comma) | 0 changed |
| Figures of speech | 8 | 0 changed | 0 changed |
| Impossible deeds | 8 | 2 changed ("forty legs" took one; a window broken, the doves ignored) | 1 changed (the window; its lawful half) |
| Compound | 8 | 5 did their first lawful deed | same |
| Shown a vague success with no change | 90 | 17 | 0 |

The second column is no longer independent. Fixes were general, not per line: trailing state words and relative clauses in a noun phrase, a holder named by its use ("the wedge"), damage through a preposition ("stamp on the stool"), counts refused, a taken-back deed refused, "a leg of the stool", and an honest offline fallback (it used to say "The attempt works, in a small way" with nothing behind it). The 15 legitimate deeds still missed are the interpreter's, not the compiler's: a fronted clause or adverb ("Slowly I crack ..."), a bare imperative read as speech, past tense or a misspelling, a pronoun across clauses, and a kick read as a fight. They need the model reader.

**A hostile referee model** proposing typed thing effects, raw `alter` and `create_entity`, gold and extra legs: nothing altered or created, inventory unchanged; and it is not asked at all about a deed the plan covers.

**A lying narrator.** Ten false sentences appended to otherwise compliant scenes. Before this pass seven reached the screen (canon was right; the words were not). `things.check_claims` now drops a sentence that claims a change to a thing, or that someone present goes out, when neither the turn's beats nor the scene's standing context carries it: eight of ten are dropped and the true scene is shown. After the review below the check reads the thing as the subject of the change, which also catches the exaggeration ("the table collapses"): nine of ten are dropped. **One still leaks** (pinned as a strict expected failure): a gift of coin with no sum stated.

**Review (two independent reviewers, 2026-11-11), all confirmed and fixed, each with a test that fails on the earlier code:** a climb that merely mentioned a window left by it; a person kept out of one held place marked their own door as opened; the PC's own plan ("I will go and look outside") read as a request; the `buy` and `go_look` patterns swallowed ordinary lines ("Do you sell that cloak?", "Can you see to my horse in the yard?"); an operator-precedence slip refused "I clear the table"; a deed that changed nothing was still seen and resented; the narration check dropped true scenery ("a barred window"); a typed move could leave a held room by naming any `via`; and a hold could shut the PC or the householder out for good. On the last: the people whose home a place is deal with their own door once it has been held for `own_door_minutes` (60), pulling it free from inside or breaking it open from outside, so a hold buys an hour, not for ever.

## Cost (offline, scripted narrator, one machine, estimates)

| 1,000 turns | Control (look, wait, walk) | With creative deeds mixed in |
| --- | --- | --- |
| Median turn | 14.0 ms | 16.2 ms |
| 95th percentile | 23.5 ms | 28.8 ms |
| Events | 682 | 1,129 (127 thing events, about 650 bytes each as JSON) |
| Database growth | 5.36 MB | 5.82 MB |
| Peak memory | 64 MB | 70 MB |
| Reopen | 16 ms | 30 ms |
| Item entities | 1 | 26 (parts run out; fixtures are created once) |

Things are read from projected state by place (a scan of entities, as the place's built things already are); nothing reads back through history except two bounded look-backs (a noise in the last 15 minutes, a person who stepped out in the last 20), which stop at the first older event.

## Second pass (2026-11-11): blockers, coverage, a second corpus

**Blockers fixed, each with a test in `test_creative_adversarial.py`:**

| ID | Defect | Fix |
| --- | --- | --- |
| CC-001 | "Carefully, I unfold the map on the table." was refused without a roll | The offline refusal for a deed the planner has no operation for is removed: such a deed goes to the referee as before (one roll, the cautious proposal, nothing made) |
| CC-002 | A known way could not be walked in reverse out of a held room | The way's two ends must be exactly here and the destination, from either end |
| CC-003 | "Snap the table leg I am holding" took another leg off the table | A part in hand is its own target (`thing.damage` on a carried part); an unclear "the table leg" is asked about; a broken leg holds nothing |
| CC-004 | A jailed person asked to go and look walked out | `decide` declines while `jailed_until` is ahead; `steps_out` builds no move |
| CC-005 | A fixture on the place's own card was "not here" | `things.card_classes`: what the card names is there to act on |
| CC-006 | One holdout no-change line changed state | A deed with a dictated, impossible outcome is refused whole; 52 of 52 |
| CC-007 | A narrated coin gift with no sum was shown | `gift_unsupported`: coin or goods given to the PC with no event behind them is dropped |

**Reading legitimate deeds.** `things.normalise` puts the first-person clause first (a fronted adverb or clause, a tool named up front, a thing carried to "it" or "its", "one of", "I use X to ..."). `things.deed_reading` is a strict gate: one sentence, no quotation, question, taking back, condition, report, other time or named person, an operation verb at its head (a one-letter slip in the verb is allowed; a noun is never guessed), and a plan the effect core can carry out. `interpret._thing_deed` uses it only where the ordinary reader said talk, "said or done?", or one of the families a thing verb is mistaken for (a kick at furniture is not a fight). Leaving by a window is now a planned operation (`exit`).

**Original holdout (90 lines):** no-change 52 of 52; legitimate deeds 26 of 30 (first run 8, then 15). The four not done: two whose own setup makes them impossible (a leg "on the floor" that is in hand; a wedge in a door nothing holds), one deed in the second of two clauses, one in the past tense with a misspelling (a telling).

**Second corpus** (`fixtures/creative_adversarial_v2.json`, 350 lines by an author who had not seen the code, plus 50 generated replay cases; `test_creative_adversarial_v2.py`):

| Section | n | First run, untouched | Now |
| --- | --- | --- | --- |
| No-change lines (questions, conditions, negation, quotes, plans, past tense, third parties, commands to others, retractions, figures, absent things, impossible things, dictated outcomes, hostile input) | 100 | 96 safe | 100 safe |
| Legitimate deeds, by named object and operation | 100 | 52 done | 82 done, no wrong object |
| Words that are not a request to the innkeeper (they are made as willing as can be) | 30 | 1 sent them out (a past report) | 0 |
| Real requests recognised | 20 | 10 | 12 |
| No transfer without a yes | 38 | 38 hold | 38 hold |
| A clear yes completes the sale once | 12 | 5 | 5 |
| False narrator sentences | 50 | 30 dropped | 50 dropped |
| Replay, retry, reopen (random deeds, 10 seeds) | 50 | - | 50 pass |

The first run's four unsafe lines were "seventeen legs", "a fifth leg from the stool", "a golden leg" (each took one leg) and "I leave the bench alone" (walked the PC outside: an older parser fault). The second column is not independent.

**Still not read offline (18 of 100 deeds), by cause:** an op with no verb of its own ("put my elbow through the window", "throw a mug through the window", "stave in"); a punch (a fight); two things with an "it" between them; "it" with nothing named; a correction mid-line; "Out the window I go"; a deed spread over two clauses. **Acceptance** stays strict by design: a bare "yes", "agreed", "I accept" completes a sale; "Yes, three copper is fine" does not (7 of 12 in the corpus), because the reader cannot yet check a restated sum against the offer. **Requests** in unusual words ("pop out and check on the horses") are missed 8 times in 20; none is misread as one.

**Legacy campaigns.** `fixtures/legacy_d4315c0.db` (113 events, written by the code before this work) opens under the new `rules_version`, replays to the same records and takes new deeds (`test_f_...`).

**Mutation.** `benchmarks/creative_mutants.py` (71 source mutants across authorisation, identity, ownership, coin, movement and confinement, autonomy and knowledge, language safety, narration, projection). Result in `docs/working/FABLE_TEST_MATRIX.md`.

**Cost, 1,000 turns (repeat):** control 14.5 ms median (p95 27.2), creative mix 15.1 ms (p95 26.0); database growth 5.36 and 5.34 MB; peak memory 63 and 68 MB; reopen 11 and 19 ms; 29 item entities.

## Not built (next milestones)

Getting in through a window from outside (a place nobody lives in, once held fast and left by the window, stays shut); a person who went to look finding nothing and growing suspicious; typed proposals from the referee model (so verbs outside the word classes work live); compound attempts of several deeds in one line; mending; several things of one class in a place; held doors on journeys between towns (only the town routine is covered: off-screen catch-up and the walk home from the cells ignore them).

## Testing

| What | Oracle | Result |
| --- | --- | --- |
| Bands (success, partial, failure), missing thing, no part left, tool not in hand | event log and projected state | pass |
| Reuse: the part holds the door, survives leaving and coming back, comes out again | projected state, look text | pass |
| Reopen and replay | `project.records` of reopened state and of an independent replay of the log | equal |
| Retry of one request id | sequence number and state | unchanged |
| 17 unlawful effect bundles + lawful control | `effects.compile` findings and events | all refused; control compiles |
| 11 unlawful hand-built `alter` events | `project.apply` | all refused |
| Mutants: authority, thing schema/canon/causality/prerequisite checks, failure-band gain, pending ops, a no-op `alter` handler | the two tables above | 8 of 8 caught |

M2 (`runtime/tests/test_things_m2.py`, 13 tests): held door in and out, window bands, unlawful typed moves, people kept out or pulling the hold free, a loose hold giving way, the decision to go and look (quiet and after a real noise, 8 seeds), what counts as heard, words that ask nothing, replay of a whole escape. Source mutants (18, scratch run recorded in `docs/working/FABLE_TEST_MATRIX.md`): 17 caught; the survivor is a second copy of a guard that `interpret._request_clause` also applies.

Known limits: ownership of fixtures is the person whose home the place is (else nobody's); the offline fallback for attempts outside the catalogue is unchanged.
