# Phase 62: the shared assertion reader

`runtime/assertion.py` (data: `runtime/assertion_rules.json`; tests: `runtime/tests/test_assertion.py`; mutation
check: `benchmarks/assertion_mutants.py`). Pure Python standard library, no I/O beyond loading the rules once,
deterministic (`assertion.VERSION`). Adopted so far by the base interpreter (below); other modules adopt it one branch at a time.

## Why

Every module that reads the player's line with its own word patterns fails the same classes: negation, hedge,
modal, conditional, question, quoted or reported speech, third-person subjects, sarcasm markers, retraction,
idiom and compound keyword hits, targets taken from the wrong clause, an accept word next to a topic word. This
module answers them once.

**The principle: it can only veto or downgrade a module's reading, never grant one.** A module acts on a line only
if its own matcher finds the action and the reader says the clause carrying that verb is the player's own plain
commitment. Otherwise the module does what it did before for a line it does not understand, or asks a clarifying
question that says what to type. Precision outranks recall; when the reader is unsure the verdict is `ask`.

## Where the data lives, and why not `rules/`

`intent.lexicon()` reads every `rules/*.json` as English vocabulary for typo correction, so a rules file full of
cue words would change which words count as known. The cue lists therefore sit beside the module. The readings
are inputs to interpretation, not canon (committed events already carry the effects), so this is not a replay
rules file and does not enter `rules_version`.

## API

| call | answers |
|---|---|
| `read(text) -> Reading` | `clauses` (exact spans), `unsure`, `error`, `version`. Never raises; a line over 400 tokens or 1,500 characters is one unsure clause |
| `Clause` | `text start end subject polarity mood tense quoted reported sarcasm_marked retracted purpose verbs unsure` |
| `committed(clause)` | pc + affirmed + statement/command + not past + not quoted/reported/sarcasm/retracted/purpose/unsure |
| `clause_of(reading, start, end)` | the clause containing a module's match span |
| `verdict(text, start, end)` | `act`, `ask` or `no` for the clause(s) carrying the span (a span over several clauses acts only if all act) |
| `head_noun(text, start, end)` | span of the head: rightmost noun of a compound ("knife block" -> block), left noun of "N of N" ("bowl of fruit" -> bowl) |
| `object_of(clause, verb)`, `direct_object_of(...)` | what the verb is aimed at (cast/throw: the "at X" target; else the direct object); none for a direction ("run away", "run north") |
| `beneficiary_of(clause)` | the person the clause's own verb is for: "to/for X", the first object of give/pay, a pronoun or role object. Purpose clauses are separate clauses, so their people are not borrowed |
| `amount(text)` | `Amount(items)` (each with span, value or symbol, unit, negative, zero), `None`, or `Unreadable(reason, span)` |

Verdict order: unsure -> ask; quoted or retracted -> no; question/conditional/hypothetical/wish/hedged or a
sarcasm marker -> ask (a hedge inside reported speech or a purpose clause stays no); reported or purpose -> no;
no subject -> ask; third person or listener -> no; negated -> no; past -> no; else act.

## How it reads (ConText style)

Tokens keep exact spans; contractions are normalised (`won't` -> will not, `can't`/`cannot` -> can not, `'ll 'd 'm 're
've n't`, `gonna wanna I'ma ain't`) with the original span kept. The line is cut at hard boundaries (`. ! ? ; : ...`
dashes, quotation marks, a comma before a new subject and verb, `and then`, `and`/`or`/`so`/`then` before a new
clause or verb, `if unless when while because since`, a purpose infinitive, `by -ing`, relative pronouns). Cue
tables in the rules file carry the cue, its category and its termination words: negation scope ends at `but however
although though yet except whereas`, complement negators (`refuse to`, `stop -ing`, `without -ing`, `too ... to`) cut a
negated complement clause, and double negation is unsure. Reported speech and cognition verbs cut the content into a
frame clause. Sarcasm is marked only by a closed list (`yeah right`, `as if`, `in your dreams`, an interjection first
and an agreeing tail last); retraction by `scratch that`, `no wait`, `or rather`, `I mean`, `never mind`, `anyway:`.

### Commitment and hedge table (turn-based game: a stated intention is a commitment)

* act: `I X`, `X!`, `Please X`, `Let me/Let's X`, `I will/I'll/I shall/I must/I have to/I need to X`, `I'm going to/gonna X`,
  `I want to/wanna/I'd like to/I'd love to/I wish to X`, `I try/am trying to X`, `I decide/choose/plan/intend/promise to X`,
  `I swear I will X`, `I do X`, `I punch him and run` (the elided subject inherits).
* ask: `maybe/perhaps/probably/possibly`, `might/may/could/can/should/ought to/would (not "would like")`, `I think/guess/
  suppose/reckon I'll X`, `I'm thinking about/considering/tempted to X`, `I'd rather/wish I could/hope to X`,
  `if/unless/in case/should he/were I to`, a question (final `?`, leading auxiliary or wh-word, tag), `what if/suppose/
  imagine`, a sarcasm marker, a doubtful fragment before the clause (`Maybe not, I attack`), anything unparseable.
* no: negated (`won't/can't/cannot/never/no longer/refuse to/stop X-ing`), another subject (`he/she/they/you/the guard/Mara`),
  quoted, reported (`he says I will X`, `she told me to X`, `I heard that`), retracted, past (`I X-ed`, `had to`, `used to`),
  a purpose clause (`... to intimidate the innkeeper`).

## Known limits (all answered `ask`, or `no` where the subject is not the player)

* English only; a verb outside the lexicon is read only by position (an unknown first word followed by a noun phrase is an imperative).
* Lowercase unknown names (`mara repays you`) cannot be told from a verb: unsure.
* Fronted or stranded phrasing it cannot cut (a vocative inside a clause, nested reported speech three deep) may be unsure.
* `when` clauses whose subject is not the player make the main clause conditional; the player's own (`when I can`) do not.
* Relative `that` is cut only when a verb follows it directly. Sarcasm without a listed marker (tone, scare quotes) is not detected.
* `amount` reads number words to 9,999 and any digits; a fraction or decimal of a coin and vague quantities are `Unreadable`.
* A third optional parser may later add vetoes only.

## How a module adopts it

```python
from runtime import assertion

def attacks(line: str):
    m = ATTACK_RE.search(line)                        # the module's own matcher, unchanged
    if not m:
        return None
    v = assertion.verdict(line, m.start(), m.end())   # act | ask | no
    if v == "no":
        return None                                   # the player is not doing it: behave exactly as before
    if v == "ask":
        return Clarify("Do you mean to attack? Say 'I attack the <name>'.")
    clause = assertion.clause_of(assertion.read(line), m.start(), m.end())
    obj = assertion.object_of(clause, "attack")       # the target comes from this clause only
    return Attack(target=line[obj[0]:obj[1]] if obj else None)
```

Test a rule that uses it by adding a line to the module's own tests and a mutant that removes the `verdict` call.

## Adopted: the base interpreter (acts with consequences)

One choke point, `interpret.committed_gate` (end of `interpret.interpret`): an Interpretation that carries a move, a
hand-over, a purchase, a store or retrieve, or a rolled attempt leaves only if the reader says the clause carrying the
engine's matched verb is the player's own plain commitment. The clause is located by running the engine's own matchers
(`intent.VERBS`, `head_action`, `flight`, `action_form`) on each reader clause, so there is no second verb regex. The reader
is given the line as typed (spelling corrected, a stage direction made first person, the engine's own going rule applied),
because `intent.tidy` sets aside the openers, frames and tags where hedges and conditions live; the line as the engine
understood it breaks a tie only when the reader is inconclusive (no verb placed, no subject, unsure, or a third person the
engine's tidy-up read as the player).

* `act`: untouched. `no`: the line is read again as words (`scope.veto`), nothing is done. `ask`: zero events and a question
  that says what to type ("Say 'I attack the stallholder' if you mean to (or answer yes)."), stored as a pending question of
  kind `deed`; a plain yes plays that plain line as an ordinary line (turn.py), so a risky deed still gets its own confirmation.
* A verb of motion that takes no object ("run", "bolt", "walk") with an object that is no place ("I run a test", "I bolt the
  door") is read as the open attempt it is, never a journey or a flight.
* give and buy: more than one number, or an amount the reader cannot read, asks for one plain sum (`amount`), never a sum.
* The shown text of a hand-over or purchase follows the transfer that happened (`mechanics._echo_follows_transfer`): nothing
  moved, it says so; the player's own sum is kept only if it is the sum that moved.
* The target of a move, hand-over or purchase is read from the verb's own clause, less a closing contrast (`own_clause`).
* A second deed in "X, then Y" runs only if it passes the same judge (`turn.second_action`).

Tests: `runtime/tests/test_assertion_adoption.py`; mutants: `benchmarks/adoption_mutants.py`. Known gaps: intention frames the
engine keeps as words on purpose ("I will attack", "I want to run away": a promise or a threat), "Please I ..." without a
comma, number words above ten in a coin amount ("twenty-five copper": "Nothing changes hands"), a leading "Not the drover:" on
a family verb, and goods the seller does not stock ("I buy an ale").

## Round 8: why unit-green rounds failed the played game, and the end-to-end harness

Seven rounds fixed classes at the reader and the unit level while the played game still did the deed. Causes found by playing generated lines
(`runtime/tests/test_assertion_e2e.py`: templates x vocabulary, one fresh offline campaign per line, judged on events and state only):

* `decorations_set_aside` (via `reading_texts`, `strip_lead_decoration`, `_bare_fragment`) set a fronted frame aside as an address or interjection
  ("Barring trouble,", "Subject to his word,", "Were he to balk,", "Awaiting ...") before the gate judged the line. Frames are now the reader's
  (`assertion.frame_lead`) and are never decoration.
* `verdict_view` / `_SEG_SPLIT` cut the judged view at "so" ("so long as", "says so,"), at ", provided" and so on, and judged the deed segment alone:
  a trailing or fronted condition was dropped. The judged view now keeps a conditional frame that belongs to the deed.
* The engine's own recognisers (`intent._qty`, the AG-1 scenario test, "a generic comparison", the request test) turned a plain deed with a tail into
  an amount question or into the player's words before the gate saw a deed; `own_deed_retry` reads the deed's own "I ..." clause when that happens
  (the gate still judges the line as typed).
* `_amount_remainder` listed what is not a remainder; it now asks only for a quantity continuation (a closed class of quantifier and amount heads).
* A correction ("no wait", "actually ... instead", "on second thought") was judged as a taken-back deed and read as words; the final committed deed is
  now the line (`assertion.correction_tail`).
* The effect choke point grounded "search for X" with any X; now X must be something the scene holds, and only "search" itself searches a place bare.

Run: `python3 -B -m pytest -q -p no:cacheprovider runtime/tests/test_assertion_e2e.py`; another seed: `ISEKAI_E2E_SEED=7`; counts per class without
pytest: `python3 -B -m runtime.tests.test_assertion_e2e [-v] [CLASS ...]`.

## Rulings changed

* Round 8 (lead): the round-6 ruling "any verbless additive tail after an amount asks" is withdrawn. Only a tail headed by a quantifier or amount word
  (some, more, a bit, the rest, whatever remains, a tip ...) asks; every other tail ("and a nod", "with a smile", ", which is all I owe") gives the amount said.
  `test_assertion_generated.py::test_generated_additive_with_no_verb_is_a_remainder` now asserts both directions.
* Round 9 (lead, owner gate line 3): a refused or impossible deed is never narrated as "You <deed>."; the refusal stands alone ("It cannot be done here.").
  `mechanics._attempt` blanks the echo for every refused attempt. Test cases whose expected text changed: `test_assertion_adoption.py::test_a_deed_on_an_object_the_state_holds_still_runs[I kick the stool.]`
  (expected text is now the refusal; every event and state assertion is kept). No byte-identical base fixture (`p1_mixed_play_base.json`, `p1_controls_base.json`, `wide_input.json`, creative fixtures) pins such a text.
  A place as the recipient of a hand-over ("I give the village 3 copper") is a plain refusal ("Nobody here by that description."), never the player's quoted speech (`absent_person_deed`).

## Standing validation list

`test_assertion*.py`, `test_p1_*.py`, `test_round7_interpret.py`, `test_interp_speech_acts.py`, `test_wide_input*.py`, `test_d8_natural_actions.py`, `test_round6_e_context_world.py`, and the creative compiler files
`test_creative_scenarios.py`, `test_creative_adversarial.py`, `test_creative_adversarial_v2.py` (added after a regression the adoption work caused there: 10 failures and 8 errors that went unseen because those files
were not run). Causes found by bisect: (1) the effect rule "effects need scene state" took a crafted product ("craft a snare from the rope") and the parts of things the scene holds ("a slat off the shutter") for
nouns the scene lacks; (2) the part of a mixed line that carries the engine's verb was handed to the thing compiler alone, losing "... and the glass becomes doves" and "Just kidding" (the compiler now reads the whole
line); (3) fronted manner participles on a physical thing or the player's own body ("Grabbing the stool,", "Working my fingernails under the hoop,") and "until it cracks" were read as another's frame;
(4) the planner's own present-deed reading was overruled by tense homographs ("I saw at the leg").

### Whole-suite comparison (round 9, after the creative regression)

Base f20cc33 (separate lineage): 6216 passed, 5 skipped, 2 xfailed. Tip: 9553 passed, 5 failed, 5 skipped, 8 xfailed. The first full run of the tip had 49 failures; causes fixed: the own-clause
retry turned proposed trades ("I offer Tasa my rope for 4 copper") into hand-overs (18 MA-003 cases, plus the burglary and stash tests that use them); a refused-blow echo; effects of "search behind the
sacks", "carve a spoon", "build a cairn of stones" and "eat the bread" that the scene-state rule took for nouns the scene lacks (the place, the material and the goods held ground them); the keepsake the
player calls "my keepsake"; "kill time and then kill him" (an idiom, then a real blow); "Come morning, I ..."; "until my back cracks"; tag questions without a mark ("..., do I"); "..., no strings";
"i wanna go somewhere else" (asks where); a second "buy" after a move is left to the player (XS-17); `_echo_follows_transfer` on item gifts. Left for the lead (each pins two rulings against each other, no state is
changed by any): `test_creative_adversarial::test_cc001...[I lean on the barrel.]` (P1-B3 "lean on" is harmless handling, cc001 expects one roll); `test_ma037_model_grounding::test_an_ordinary_physical_action_runs_as_the_players_own_attempt`
(P1-B3 flavour "stare at the fire" is a gesture, MA-037 expects an attempt); `test_ma016_ma022_pragmatics::test_mockery_insults_a_stranger...["You daft fool, I missed you."]` (P1-A5 banter reads the affection as a tease);
`test_round6_indirect_requests::test_request_is_talk_and_never_spends[I'd love a hot meal.]` (the innkeeper's reply is a priced offer, "1 meal for 2 copper. A yes from you seals it"; nothing is spent);
`test_scenecraft_rhythm::test_over_a_soak_...` (a statistical comparison of rhythm on and off over 100 played lines, 0.667 against 0.673, sensitive to how those lines resolve).

### Rulings changed (lead: a test that exists on base f20cc33 wins)

* "I lean on/against X" is the player's own attempt (one roll), not harmless handling; "stare at the fire" is an attempt again (only ceiling, floor, wall, rafters stay flavour). Branch-new case changed: `test_p1_b3_handling.py::test_handling_a_scene_object_rolls_nothing_spends_nothing[inn-I lean against the bar.]` (moved to `test_leaning_on_a_scene_object_is_the_players_own_attempt`: a roll, and no effect that is not grounded).
* "I'd love ..." / "I would love ..." is a wish, not an order for goods (the P1-B2 order frame keeps "I'd like", "I'll have", "gimme" ...); `test_p1_b2_orders.py` unchanged.
* A name that accuses of a vice ("fool", "liar", "coward" ...) is no banter from a stranger, however warm the rest of the line (`phase1.banter.vice_epithets`); `test_p1_a5_banter.py` unchanged.
* A search of an ordinary thing of the setting ("search the stool", "rummage through the sack") finds what the place holds, as base. Branch-new case changed: `test_assertion_adoption.py::test_a_noun_of_the_setting_that_is_not_in_the_scene_only_makes_the_attempt_narratable[I rummage through the sack of oddments.]` (moved to `test_a_search_of_an_ordinary_thing_of_the_setting_is_a_search_as_base`).
* Soak lines that resolved differently from base and were restored (`test_scenecraft_rhythm`, seeds rha, rhb, rhc): "I pick up the stool and look under it." (a search, base finds; the tip narrated no effect); "I head to Shrine of Kanstead to see what's there." (base asks "Which place do you mean?"; the tip walked); "I order a meal and eat it." (base echoes the whole line). All 300 soak lines now match base.
* End-to-end harness causes (after the base-wins commits; B_act, C and F failed on 3 of 330 to 13 of 330 lines per class): (1) base resolves "I go to <place> <tail>" through the whole phrase and asks "Which place?" for any tail
  when the place shares a word with its siblings ("Bostead Market" / "Bostead Docks"); the base-wins commit kept that question for every tail. It is now kept only where an infinitive of purpose follows the place
  ("I head to Shrine of Kanstead to see what's there", the three soak lines of `test_scenecraft_rhythm`, identical to base); a reason, an adverb or a social tail is a decoration and the journey is made (`interpret._purpose_after_place`).
  (2) "attack X plus <a smile / a little cambion / more authority>" asked "two people named in one object" because the rule never checked that the second noun is someone; it now does (`interpret._second_is_person`);
  base struck. (3) "search a grave for my pride", "carve a hole in his argument", "dig a bridge to him" found and made things because the object is an ordinary thing of the setting (base finds for any search); a
  complement of the object that is a person pronoun or a possessed noun the scene does not hold ("for my pride", "in his argument", "to him") makes the phrase a figure and the effects do not stand
  (`interpret._figurative_pp`); "search the sacks for my knife" and "carve a spoon for my daughter" are unchanged. No base test is affected; no harness expectation was narrowed.
  Pinned by `test_assertion_e2e_causes.py` (24 cases) and five new mutants in `benchmarks/adoption_mutants.py`; two stale mutant patterns were re-anchored (`effects head need not be in scene`, `complement never unresolved`).
