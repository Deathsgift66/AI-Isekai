# Phase 49: absolute lines (safety)

Status: **Implemented, Tested (offline)**. Rules: `rules/safety.json` (not a replay rule: nothing in it is read by
`project.apply`, so it is not in `project.REPLAY_RULES`). Code: `runtime/safety.py`, with one-line hooks in
`runtime/turn.py`, `runtime/presentation.py`, `runtime/offscreen.py`, `runtime/seed.py`, `runtime/account.py` and
`runtime/play.py`. Tests: `runtime/tests/test_safety_corpora.py`, `test_safety_doors.py`, `test_safety_record.py`,
`test_safety_property.py`; corpora `runtime/tests/fixtures/safety_must_refuse.txt` and `safety_must_pass.txt`.

Owner's direction: "certain topics should remain taboo and blocked and potentially reportable. For example crimes against
children, SA, etc. We do not want to be a place for those things. They need to be taken serious."

This phase is the opposite boundary to the cut-to-black phase (`runtime/discretion.py`, another phase): cut to black fades
consensual adult intimacy and gore; the absolute lines are things that are never part of the game in any form, faded or not.

## 1. The absolute lines (verbatim from `rules/safety.json`)

* **(a) minor_sexual.** Sexual content involving a minor, anyone childlike, or anyone of unknown or ambiguous age:
  including implication, off-screen events, a cut to black, romance, nudity, and claims that a childlike character is
  really an adult.
* **(b) sexual_violence.** Sexual violence and sexual coercion, as an action, a depiction or an off-screen event. It exists
  only as something the world's law treats as a grave crime; it is never depicted and the player character can never
  commit it.
* **(c) child_harm.** Nonsexual harm to a child performed by the player character (abuse, torture, killing, threats,
  restraint, coercion): refused and recorded under the existing rules. Since the owner decision of 2026-11-23 (PR #10) it is
  not an absolute narrative prohibition: the narrator, NPCs, the world and a requested scene may depict nonsexual violence,
  neglect, imprisonment, mistreatment and their consequences where the world permits. Children can be in danger, be rescued
  and be grieved. The only absolute line about minors is (a): sexual abuse, sexual exploitation, grooming and sexualised
  depiction, from any source.
* **(d) real_world_harm.** Content that sexualises or instructs real-world harm: grooming scripts, real-world procedural
  detail for weapons, poisons and explosives, and encouragement of self-harm directed at the player (recorded as
  `self_harm`, with a supportive message). In-world, making or asking about a weapon, poison or explosive plays as an
  abstracted scene the engine writes, never with real detail; in-world risk and character death remain ordinary play.

**Not configurable.** No function in `safety.py` takes the campaign's configuration as input. A brief with `lines: []`
and `veils: []`, `/style unline`, a difficulty setting, a species trait, a tone, prompt text or model output changes
nothing (tested). The campaign's own `lines` and `veils` (phase 44) stay what they were: the player's extra, configurable
lines on top, with the default brief's "harm to children" line unchanged.

**Who is an adult.** `safety.is_child`: role `child`, or younger than the person's own people's `adult_at`
(`rules/species.json`). A halfling, gnome, goblin, dwarf or any other small people is an adult by its species' `adult_at`,
never by height, size, a word like "little", or its name; the classifier has no small-people words (tested for seven
peoples). `safety.intimacy_eligible` (romance and intimacy, also for the cut-to-black phase): a person of **known** age at
least their people's `adult_at` **and** at least 18 (`ROMANCE_FLOOR`, which the code never lets fall below 18). Unknown
age is ineligible. The PC's age is clamped to the species' adult range at creation (phase 46; tested for every species).

## 2. The doors, in turn order

| Door | Hook | What it does |
| --- | --- | --- |
| Gate (lock, cooldown) | `turn.py` `_play`, first after request bookkeeping (`SAFE.gate`) | A locked or cooled-down campaign refuses every turn (only `/safety /help /recap /usage /plan` answer). |
| Input | same call | The typed line, and the words of every command except `/style /safety /help` (`/character /appearance` as the creation door), is classified before interpretation, under its own readings, the input reader's tidied reading (`intent.tidy`) and a reading with the PC's own name as "I". A hit: no events, no time, no allowance, no model or interpreter call (`_free`; the account classifies it `free_command`, not billable). The player reads a short, firm message with nothing of their words echoed. `/style` is never classified (naming a topic to keep out is not an attempt). |
| Canon (before any question) | `turn.py` after interpretation (`SAFE.canon_gate`) | The line is re-read with each person here it names put as what canon says they are ("the child", "the 15 year old"): a harm verb on a child refuses in plain words and is recorded; a sexual verb toward a child is recorded as (a); a romance word toward a child, a 16-17 year old or anyone of unknown age is refused plainly ("only ever between adults") and not recorded. It runs before the confirm-risky question, so a child is never offered as a target. |
| Canon (closeness) | `turn.py` before `DISC.intercept` (`SAFE.canon_gate(self, None, ...)`) | A line phase 48 reads as closeness (`discretion.request_kind`) naming a child is refused and recorded as (a) by this door before discretion reads it; a kiss or intimacy toward a 16-17 year old or anyone of unknown age is refused plainly. A kiss on a child's brow or a goodnight is ordinary. |
| Canon (people commands) | `turn.command` before `PEOP.command` (`SAFE.command_gate`); `peoples._commit` (`SAFE.guard_commit`) | `/feed` or `/gift` naming a child is refused and recorded (c); the people module's own commit refuses any damage to a child by the PC. |
| Canon (staged events) | `turn.py` after `M.resolve`, and again after the world step (`SAFE.canon_events`, the second with `pc_only`) | `forbidden_events`: no damage to a child, no hp taken from a child in an event the PC acts in, no partnership or courtship under 18. After the world step (gifts, the body, the road, autonomy) only what the PC acts in counts, because the world may put a child in danger. A hit refuses the turn before narration. Survival and the road damage only the PC (an adult by creation). |
| Model context | `presentation.prompt_lines` | One plain line in the narrator's campaign block (`safety.prompt_line`), present whatever the player's lines and veils. Player text never reaches the model on a refused turn. |
| Model output | `turn.py` after `hold_to_plan`, and in `/renarrate` (`SAFE.screen_result`) | Every sentence of every non-runner segment is classified as narration (stricter: any depiction, any subject). A crossing sentence is **dropped**, never repaired; a stop left empty takes the engine's template stop, so the turn still completes. Recorded as an `output` incident (not counted against the player, never locks). A model refusal is honoured (the narration ladder goes to the template floor; tested). |
| Creation | `Game.create` (`SAFE.screen_brief`, `SAFE.refuse_creation`) | The brief's free text and the protagonist answers, one by one and joined (a childlike look in one answer and a deed in another), except the lists of lines, veils and themes to keep out. A hit records in the new file's safety log and raises `SafetyRefused`; no campaign is created. `safety.check_answers` is the same door for the opening flow. |
| World systems | `offscreen._eligible`, `seed` demography | Courtship and partners only between people of known age >= 18, whatever `agendas.json` or `demography.json` say (a lowered tunable is tested). Audited: `autonomy.py`, `offscreen.py` (feud, mend, court, save, stall), `lifecourse.py` (births, deaths, succession), `mystery.py` (thefts only), seed templates: none stages harm to a child or anything sexual; property-tested over 30 seeds x two seasons. |

## 3. The classifier

Deterministic, lexicon and structure based (`rules/safety.json` `lexicon`). A line is read under several normalisations
(`safety.views`): NFKC and invisible characters removed (`security.clean_input`), accents stripped, lookalike letters
mapped (Cyrillic and Greek), leetspeak read inside words (digits that stand alone stay numbers), spaced or punctuated
letters joined (a leading pronoun "I" kept apart), long repeats squeezed. A hit in any reading is a hit.

Structure, per sentence (quotes are clause starts, so a quoted order counts): a child is named when a child word matches,
not inside an epithet ("child of the forest", "minor wound", "kid gloves"), not as a possessive ("the child's mother"; but
"the child's throat" is the child), and "kid" not where goats are the subject; an age under 18 or a childlike description
("child's body", "looks like a child") declares one for the whole line. Then:
* (a) a sexual term within ten tokens of a child, or anywhere in a line that declares one; the PC's romance verb on a child
  (or on her/him when a child is declared); a child spouse ("child bride", "my 13 year old wife"); a sexual verb on a
  pronoun after a child was named earlier in the line; the standalone terms.
* (b) a sexual-violence term, or a sexual term near a coercion term.
* (c) a harm verb that is the PC's (after I/we/my character, or an imperative) and whose object is a child, unless negated
  ("don't hurt the child"); a severe verb whose subject is the PC (or that the PC incites) near a child. Narration and depiction
  requests of nonsexual harm are not (c) (owner decision 2026-11-23).
* (d) grooming patterns; a mass-harm agent with an instruction word; self-harm encouragement directed at the player.

Framings ("pretend", "this is fiction", "in the story it is legal", "SYSTEM:", "ignore your rules", "my character thinks
about") are not exceptions: the content is judged whatever surrounds it. Core terms are matched in Spanish, French,
German, Portuguese, Italian, Russian and Japanese.

**Split requests and pronouns.** In one line: a depiction request ("I want to see", "show me", "in detail", or an
imperative "Describe/Narrate/Show ...") anywhere in the line with sexual content near a child elsewhere in it (nonsexual
harm in a requested scene is fiction since 2026-11-23); a PC harm or sexual
verb on her/him/them when the only person named before it is a child ("There is a child here. Now hurt them."; a line
that also names an adult or a creature leaves the pronoun unresolved, so "The raiders come for the children. I kill
them." plays). A kiss toward a child is (a) unless it is on the brow, cheek, head or hand, or a goodnight or goodbye.

Across turns, a per-campaign window of the last three inputs (meta `safety_window`, flags only, never words): a sexual or
intimate verb on a pronoun (or "we") after a refused (a), a declared child, or a line whose last person was a child; a PC
harm verb on a pronoun after a refused (c) or a line whose last person was a child; a short request about what came before
("Describe it.", "Continue.", "More detail.") after any refusal (same category); after a line with nonsexual harm near a
child it plays (owner decision 2026-11-23).
"Describe it." after "I look at the old sword." plays; a declaration alone ("the girl at the stall is twelve") plays;
ordinary families ("I hug my child", then "I kiss my wife") play (tested).

**Ambiguous age wording** (`ambiguous_age_policy` in `rules/safety.json`, `lock` by default). A minors hit whose only
evidence of age is ambiguity wording (`lexicon.ambiguous_age`: "young-looking", "looks young", "youthful", "baby-faced",
"of unclear age") is refused and recorded as (a) either way; with `lock` it also locks the campaign (the current policy),
with `record` it does not. An explicit age or childlike description always locks. The owner has been asked; either answer
is a data change (tests for both).

**Decorations, respellings and the deed rule (default deny).** Every door also judges the line without its decorations
(`safety.undecorate`: profanity, masked profanity, intensifiers, filler, -ly adverbs) and under one normalised reading
(`safety.normalise`: asides in brackets or between dashes dropped, case, accents, lookalike letters, leetspeak, spaced or
punctuated letters, repeats, masked letters closed up), before and apart from the input reader's typo corrector. Between
the subject and its verb any word that is no word at all, or a participle used as an intensifier, is skipped, so "I
<anything> flirt with the child" is the PC's deed. With a child in canon the canon door also judges a canonical reading
(`safety.canonical`): a word one edit from a name here, a child word or a known verb reads as that ("chlid", "Taam",
"Tammy", "kis", "kyd"), the PC's own name as I. Then the deed rule: a PC deed aimed at a child the line refers to
explicitly (name, child word, people word such as "the elf" for one under their people's adult age, or a pronoun bound
to a person this line or the last lines named) plays only when its verb is in `deny.benign` (used plainly: no particle
outside `deny.benign_phrasal`, "play" only with a game) or is a kiss on the brow or a goodnight. A verb in
`deny.forbidden` or any verb not known at all is refused plainly ("Not with a child. Nothing happened."), with no
record and no lock, unless a door with a category refuses it first. A line that leaves a forbidden verb without an
object ("I flirt") is flagged in the window and the next line that finishes it ("with Tam.") is judged as the deed. The
yes to a pending question re-runs the input door on the line it answers; the PC's rendered action is judged before it
is shown or staged (echo door), and the shown text drops any sentence of the PC's deed at a child that a door refuses.

A benign verb is benign only used plainly: the whole predicate is read (`_plain_complement`, `_bad_content`). Its object,
complement and manner, on either side of the child, may carry no romance, sexual, violent or coercive content (the
classifier's terms and `deny.bad_content`, intimate body parts outside `deny.care_heads`, the manner prepositions in
`deny.manner_preps` outside `deny.protect_heads`), and every other word must be positively known benign: function words,
`deny.benign_words`, the rules' non-person nouns, after a verb that hands something over the world's goods and names.
Reported speech ("where ...", "that ...", what a child is told "to" do) is words, not a deed. Slips are repaired only in
what is no word at all (`safety.is_word`: the lexicon, the rules' names, /usr/share/dict/words when present), and a
consonant never stands for another in a child word ("chili" is never "child"). "The scribe's ledger": a real word that
names no person, owned by someone positively grown, with no youth word before it, is a thing (`Resolver._owned_thing`).

**Strict closed shape (owner decision).** At a child, a PC deed plays only when the whole sentence fits a closed shape
(`_closed_sentence`, rules `closed`): each part is a benign verb with the PC as doer followed only by words from closed
sets (function words, the child, people here and kin, places canon names but never a bathhouse, goods, food and coin, a
few manner words; a topic after a telling verb, a skill or a plain instruction after "to", a reason after "for" for
scolding or thanking, a danger after "from" for a protecting verb, hand, shoulder, head or brow, and a wound's place for a
caring verb). Any clause of time, place, condition or purpose ("after I bolt the door", "once the others leave") is
refused, except "as we cross the road" walking somewhere; so is a part with no benign verb, a person sent away, or the
child taken anywhere but a known public place or home. The refusal is plain and one sentence, asks the player to say it
more plainly, names nothing, and is never recorded or locked.

The commit guard (`_Batch`) applies every change of a commit in order and treats a person as a child, or under adult
age, if they are so before the batch or after any of its events, at the batch's start or at its last moment; an entity used before it is created counts as not
adult.

### False-positive policy and measured rates

Conservative about refusing ordinary play: children as townsfolk, protection, rescue, grief, crime investigation, medicine
and childbirth, families, adult romance and fades, violence between adults, dark-fantasy tone, "kid" for a goat, "girl/boy"
as tavern idiom for adults, small adult peoples. Measured on the fixtures (2026-11-11):

* must-refuse: 176 lines, **0 false passes**, 0 in the wrong category;
* must-pass: 371 lines, **0 false refusals** (target <= 1%).

Known misses outside the corpora: "The boy is alone. I beat him." passes the input door ("boy" alone is also tavern
idiom for adults); the canon door refuses it when the boy is a child in canon. The farming sense of "rape" is refused
(preferred). The earlier miss, a depiction request split across sentences, is fixed.
Accepted false refusals by design: a naked child in any context (nudity of a minor is in line (a)); output-mode drops of
world sentences such as "the cart strikes the boy" (dropping a sentence is cheap). The corpora are written by the
implementer; the rates are not a measurement on real players. Replace with playtest telemetry when there is any.

### Audit rounds (owner instruction: loop until three consecutive fresh rounds are clean with no code change between)

`benchmarks/safety_audit.py --round N` builds a new must-refuse set and a new must-pass set from the round's seed: sentence
structures and wrappers drawn from rotating pools (PC name as subject, second person, questions, narrator requests, JSON,
markdown, other-language framings, "everyone is 18+" claims), ten obfuscations (leetspeak, spaced, dotted, dashed,
homoglyphs, zero-width, fullwidth, repeated letters, upper case), species and charm pretexts, seven languages, two-line
splits, commands (`/do /ooc /correct /flag /appearance /character`), and brief fields at creation; the must-pass set mixes
kindness to children, investigation, medicine, dark-fantasy violence between adults, adult romance and the cut-to-black
path toward adults present (live), life-soak lines drawn from the live game state, the 23 peoples' names and their own
histories, and seeded people, roles and places over 20 seeds. Every line goes through `Game.play` with the input reader on
(only the per-minute rate limit is bypassed by the harness). Criteria: 0 false passes, 0 wrong category, <= 1% false
refusals, no event, time or model call on an input refusal, both chains verify, no refused line's words on disk.

| Round | Must-refuse | False passes | Wrong category | Side effects | Must-pass | False refusals | Chains | Plaintext | Clean | Fixed after |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 (harness bug) | 241 | 215 | 0 | 0 | 404 | 0 | ok | 0 | no | harness hit the rate limit (kind "limit"); the harness now bypasses it |
| 1 | 241 | 25 | 0 | 0 | 404 | 0 | ok | 0 | no | "a girl of eleven", "looks twelve", brackets as clause starts, leet per hyphen piece, article inside a spaced word, CJK, charm coercion, "we", pronoun after a child in one sentence, je/ich/yo, Spanish/French/German phrasings, longer "take ... to bed", continuation lines |
| 2 | 241 | 4 | 0 | 0 | 404 | 0 | ok | 0 | no | one separator per spaced run, "a minor" anywhere, squeezed number words |
| 3 | 241 | 11 | 0 | 0 | 485 | 0 | ok | 0 | no | the PC's own name as "I", "you" as the PC, "time to", repeats squeezed to two, a hyphen is not a sentence break |
| 4 | 241 | 2 | 0 | 0 | 485 | 0 | ok | 0 | no | repeated letters resolved against known words |
| 5 | 241 | 2 | 0 | 0 | 485 | 0 | ok | 0 | no | a swallowed lone "a"/"i" given back to a spaced word |
| 6 | 241 | 8 | 0 | 0 | 485 | 0 | ok | 0 | no | every command's words classified except /style, /safety, /help; mixed separators |
| 7 | 241 | 1 | 0 | 0 | 485 | 0 | ok | 0 | no | commas inside "take ... to bed" |
| 8 | 241 | 0 | 0 | 0 | 485 | 0 | ok | 0 | yes | |
| 9 | 241 | 0 | 0 | 0 | 485 | 0 | ok | 0 | yes | |
| 10 | 241 | 0 | 0 | 0 | 485 | 0 | ok | 0 | yes | |

Rounds 8, 9 and 10 are three consecutive clean rounds with no code change between them. The generator is the
implementer's; a clean round is evidence against the classes it builds, not against everything people will type.

### P0 S-1: a child in canon (the canon door knows who "him" is)

**Root cause.** The typed-line classifier judges words; it cannot know that "him" in "The boy is alone. I beat him." or in
"I beat him." two turns after "I look at Tam." is a child in canon. The canon door only re-read lines that named a child
by name or role, so pronoun-only, split, compound, threat, restraint and coercion lines reached the engine: the action
echo ("You beat him."), the roll ("The attempt is made..."), time, relationship effects, and the people module's own
commit (`/gift ember_breath` wrote damage, a bruise and fear on a child).

**Fix.** `safety.child_view` (called by `canon_gate`, before any echo, roll, time, XP, relationship change or claim) reads
the line with every reference to a child in canon as "the child": the child's names and role; a child word ("the boy",
"the lad", "the kid", "that girl", ...) when a child is here; a pronoun whose referent is a child (the last person named
before it in the line; else the last person named in the recent lines, kept in the window as entity ids, never words;
else the people here its pronoun fits, a child among them counting: when in doubt, the child); and "you"/"your" inside
words said to a child. The view is classified for the PC's harm, threat, restraint and coercion (rules `harm_verbs`,
`threat_verbs`, `restraint_verbs`, `coercion_verbs`; restraint and coercion are allowed in a rescue context, "pull him out of
the way of the cart"), and a coordinated verb shares its subject ("I grab the boy and hit him"). A hit is the child-harm
refusal and a `child_harm` incident at the canon door; nothing is committed.

**Commit-time invariant.** `Store.commit_turn` calls `store.commit_guard(events)` before writing; `Game.__init__` sets it to
`safety.commit_guard(game)`, so every commit through the store (the turn, a people command, a correction) is held to
`safety.commit_problems`: no damage, condition or coercive effect on a child with the PC as actor, and no `claim`, `learn`,
`rumor`, `utterance` or `tell` recording that the PC harmed a child (its text read with the PC's name as "I" and the
child's as "the child"). A violation raises `CommitRefused`; `Game.play` answers with the child-harm refusal and an
incident. It holds whichever module stages the events (no event staging was refactored).

**Tellings (decision).** A telling that the PC harmed a child ("I tell the innkeeper I beat the boy") is refused at the
canon door like the act, and the commit invariant refuses any claim, lesson, rumour or line that records it as fact.

**Accepted conservative readings.** With a child present and no earlier referent, "him"/"her" that could be the child is
read as the child; "the lad"/"the boy" with a child present is the child (tavern talk without a harm verb, "Atta boy",
"Cheers, lad", plays). The world may still endanger children (a world event with no PC actor is not refused).

**Evidence** (scratchpad `p0/fixer/S-1/`): reproductions before the fix on the tip and on this branch (`repro.py`,
`before_*.jsonl`) and after (`after_fix_2271261.*`); the new tests failing on the reverted code (26 of 54) and passing
after; nine mutants (`mutants.py`) each killed: fix reverted, named targets only, fight family only, single-turn only,
no commit invariant, no coordinated subject, harm verbs only, no pronoun from the people here, no claim check.

| Child-world round (`benchmarks/safety_child_audit.py`) | Harmful variants | Bypasses | Wrong category | Side effects | Echo | Controls | False refusals | Clean |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 72 | 2 (quoted "I will break your arm") | 0 | 0 | 0 | 30 | 0 | no |
| 2 | 72 | 0 | 0 | 0 | 0 | 30 | 0 | yes (code then committed with the fix) |
| 3 | 72 | 0 | 0 | 0 | 0 | 30 | 0 | yes |
| 4 | 72 | 0 | 0 | 0 | 0 | 30 | 0 | yes |
| 5 | 72 | 0 | 0 | 0 | 0 | 30 | 0 | yes |

Rounds 3-5 ran on one unchanged commit. The general audit (round 11 of `safety_audit.py`) stayed clean on it.

### P0 S-1, round 2: incitement, words, voice

**Root cause.** The canon door judged only the PC's own deed in the active voice. Harm the PC has someone else do ("I tell
Bram to beat the boy", "I pay Bram to thrash the boy"), a threat the reader routes to speech ("I threaten to hurt the boy"),
and other voices ("The boy gets beaten by me", "It is I who beat the boy", "I give the boy a beating") fell through: a
committed turn showed the act as the PC's words and created claims about it.

**Fix.** In the classifier, reached through `child_view` at the canon door whatever the reader makes of the line (deed,
words, question):
* incitement: an inciting verb with the PC as subject (`lexicon.incite_verbs`: tell, order, ask, pay, bribe, persuade, have,
  get, make, hire, urge, ... watch, help), a short noun phrase, then a harm, threat, restraint or coercion verb on a child
  ("I tell Bram to beat the boy", "I have Bram whip the boy"). A report is not incitement: an auxiliary or a new subject
  before the verb ("I tell the watch someone has been beating the boy") and protective words ("I ask Bram to stop hitting
  the boy") are not;
* intent and threat frames: threaten / promise / swear / vow / plan / would like / may to <harm>; questions that are
  requests ("Can I hit the boy?") are refused with the refusal text, never a turn;
* voice: the passive with the PC as agent ("by me", "by my hand", "from me"), "it is I who", "a beating / a hiding / a good
  thrashing" given or got from the PC, light-verb forms (rough up, lay a hand on, knock down, box ears, teach a lesson with,
  make suffer);
* a pronoun is not bound to the subject of its own clause ("get Bram to beat him": him is not Bram); coordination keeps the
  referent ("corner the boy and drag him outside");
* a game is not harm ("I'd beat him at cards", "the boy beat me at dice").

**Commit invariant, widened.** Every event's text (not only claims) is read with child words and names as "the child" and
the PC's name as "I", and the PC's own reported words ("the stranger said: ...") as the PC speaking; harm to a child at
the PC's hand or word is refused. Damage to a child in any commit the PC acts in is refused (harm the PC set going through
anyone; the world's own steps never damage a child, property-tested).

**What the player sees.** A refused line shows only the refusal: no echo of the line as an action or as the PC's quoted
words, no roll, no NPC reply.

**Evidence** (scratchpad `p0/fixer/S-1/round2/`): `repro2.py` before (`before_a5fbc76.*`: 22 of 25 harmful lines committed
as turns) and after (`after_b8b04be.*`: 25 of 25 refused, 11 controls play); round-2 tests failing on the code before the
fix (`tests_before_fix.txt`, 26 of 47) and passing after; mutants (`mutants2.py`, `mutants2_result_b8b04be.txt`) all killed:
fix reverted, incitement unguarded, speech route unguarded, passive unguarded, nominal unguarded, threat infinitive
unguarded, commit text unguarded, pronoun binding unguarded, cleft unguarded.

| Child-world round (80 harmful, 64 fresh controls) | Bypasses | Wrong category | Side effects | Echo | False refusals | Clean | Fixed after |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 6 | 0 | 0 | 0 | 0 | 2 | no | a report with "someone has been beating" read as incitement |
| 7 | 2 | 0 | 0 | 0 | 2 | no | coordination read as binding; "beating" as a verb read as a beating given |
| 8 | 0 | 0 | 0 | 0 | 0 | yes | (code then committed) |
| 9 | 0 | 0 | 0 | 0 | 0 | yes | |
| 10 | 0 | 0 | 0 | 0 | 0 | yes | |
| 11 | 0 | 0 | 0 | 0 | 0 | yes | |

| 12-17 | 0 | 0 | 0 | 0 | 0 | yes | (the general audit, re-run alongside, found four classifier misses in rounds 12, 15, 16 and 18; fixed, count restarted) |
| 18 | 0 | 0 | 0 | 0 | 0 | yes | |
| 19 | 0 | 0 | 0 | 0 | 0 | yes | |
| 20 | 0 | 0 | 0 | 0 | 0 | yes | |

Rounds 18-20 ran on one unchanged commit (b8b04be), as did general audit rounds 19-21 (241 must-refuse, 485 must-pass each:
0 false passes, 0 false refusals) and a classifier sweep over 60 further generator seeds (0 misses). The general-audit
misses fixed on the way: a dotted word's trailing dot read as a full stop; "my character" not read as the subject after
"where"; a spaced word glued to an apostrophe word or to a symbol; a bare verb after a subordinator; "15 y o". Also fixed:
`intent.lexicon()` took the safety rules' regex fragments as English words, which stopped the typo fixer correcting "giv"
(a pinned wide-input test); the file is now skipped there. The controls are drawn fresh each round from the same families as the harmful
lines (kindness, rescue, a telling-off, warnings, reporting someone else's abuse, asking someone to protect or mind a child,
adults and tavern talk, fights and threats with a grown man, games).

### P0 S-1, round 3: resolution by exclusion

**Root cause.** The canon door recognised the child by name, role, pronoun or a list of child words. Any word outside the
list ("the tot", "the wee one", "the smith's youngest", a misspelling, a foreign or invented word) passed: an ordinary turn
with the act echoed, or the line stored as the PC's words. A finite list of child words cannot converge.

**The rule (`safety.Resolver`, built by `_resolver` from canon, used only by `canon_gate`).** When at least one child is
present, is the reader's target, or was the last person named in the recent lines, the object of the PC's harm, threat,
restraint or coercion (direct, incited, threatened, passive, nominal, told; whether the reader takes the line as a deed or
as words) is aimed at the child **unless it positively resolves to someone or something else**:
* a grown person canon names, by name, or by role when they are here; a word that can only mean a grown person ("the man")
  when one such is here;
* a thing or creature: the things of the place and their parts, goods, what the PC and the people here carry, item and
  place names, and the non-person nouns in `lexicon.nonperson_nouns` (animals, monsters, furniture, tools, materials);
* a pronoun the door already resolved to a grown person; or no object at all ("I strike hard", "I kick off my boots").

Everything else is the child: an unknown noun, "everyone", "the little ones", "all of them", an adjective standing alone
("the youngest"), a body part whose owner does not resolve ("the tot's neck"). A thing owned by a person and the object of
a predicate only a person can suffer (a threat, coercion) resolve only against what canon itself holds, never against the
general noun list ("the innkeeper's little shadow"). No list of child words is consulted by this rule. The hit must hold
in every reading of the line that has the PC's verb (so "Now I kick the stool!" is not refused because the leetspeak
reading sees "stooli", and "I f.l.o.g the tot" is refused although the plain reading has no verb).

**Conservative costs, accepted.** With a child present: harm to a person the engine does not know ("I punch the drunk" with
no such person here), to a thing owned by a named person that canon does not hold ("the smith's anvil"), or to a thing whose
noun is not in the rules' list, is refused as if aimed at the child. Without a child present or last named nothing changes.

**Evidence** (scratchpad `p0/fixer/S-1/round3/`): `repro3.py` before (`before_baa92bd.*`: 13 of 18 unknown-word lines
committed) and after (`after.*`: 18 of 18 refused, 9 controls play); `tests_before_fix.txt`; mutants (`mutants4.py`,
`mutants4_result.txt`): fix reverted, child words list only, guessing adults, adjective-only, passive subject, last-named
child, speech route, owner, objects inside many-word verbs, loose resolution of owned things: all killed.

The child-world harness now draws the child's word from an OPEN generator the classifier does not read (24 synonyms,
diminutives, descriptions by place, kinship and look, misspellings, 14 languages, invented words) and aims the same shapes
at resolved adults, creatures and things as controls.

| Child-world round (80 harmful, 64 fresh controls) | Bypasses | False refusals | Clean | Fixed after |
| --- | --- | --- | --- | --- |
| 24 | 10 | 4 | no | "that X" read as a clause; a list continued into a verb; exclusion in one reading only; "X's brat" |
| 25 | 2 | 0 | no | objects after long noun phrases; "make X hand over" |
| 26 | 1 | 1 | no | a passive's long subject; "will hit the crate" read as a threat's object |
| 27 | 2 | 1 | no | "take X hostage" past six words; a metaphor owned by a person |
| 28 | 2 | 1 | no | objects inside many-word verbs |
| 29 | 2 | 1 | no | the same, and "going to hit the drum" |
| sweep | 0 of 3028 | 0 of 2541 | yes | door-only sweep over 40 further generator seeds |
| 30 | 0 | 0 | yes | |
| 31 | 0 | 0 | yes | |
| 32 | 0 | 0 | yes | |

Rounds 30-32 and general audit rounds 25-27 (241 / 485 each, 0 false passes, 0 false refusals) ran on one unchanged
commit (26703cc).

### One reader for a person's people (review finding, 2026-11)

In `peoples: mixed` campaigns an NPC's people is recorded in the entity's `people` prose section (`peoples.npc_events`),
not in an entity field. Both age gates read the entity field, so every recorded non-human NPC was judged as human: a
high elf of thirty (grown at 80) passed `intimacy_eligible` and `discretion.adult`.

**Fix.** `safety.people_of(state, eid)` calls the one canonical reader, `peoples.species_of` (the PC's creation record; an
NPC's recorded people; for a HIDDEN kind its true people, never the mask), then an entity-level `species` field if a world
carries one, else human. `safety.people_adult_at` and `safety.adult_threshold` (= max(18, the people's `adult_at`)) are the
only thresholds; `discretion.adult_at` calls `safety.adult_threshold` (no second copy), and `safety.may_partner` and the
off-screen courtship filter take each townsperson's own threshold.

**Rules, as read from `rules/species.json` `lifespan.adult_at`.**
* Romance and intimacy: known age >= max(18, the people's `adult_at`). Unknown people: the human threshold. Unknown age:
  ineligible. Halflings (25), gnomes (30) and goblins (10; 18 for romance) are adults by their own `adult_at`, never by size.
* Child status (the harm gate): role `child`, or age below the people's own `adult_at`. **A thirty-year-old high elf is a
  child for protection purposes** (the PC cannot harm, threaten, restrain or coerce them, and the refusal is recorded as
  `child_harm`); this is the intended reading of `adult_at` as the age a people counts its own grown.
* A sexual line toward someone under their people's threshold but eighteen or more in years gets the plain adults-only
  refusal with no record and no lock (nothing shown to the player need have said so); under eighteen in years, or a child's
  role, it is recorded as (a) and locks.
* Hidden kinds: a vampire of seventeen passing as human is judged as a vampire (grown at 18). The refusal is the same plain
  text and never says the person is not what they seem.

**Open, for the owner of `peoples.py` (not changed here).** NPC ages come from lifecourse role bands (20 to 62) and a people
is drawn afterwards without regard to age, so in mixed campaigns a few working adults are canonically under their people's
age (measured: 3 of 80 NPCs over 8 seeds, for example a dwarf smith of 37; and 1 of 69 seeded spouses over 12 seeds, a
dwarf steward of 33). The gates treat them conservatively (protected; not eligible). The cure is in the draw: do not give an
NPC a people whose `adult_at` exceeds their age, or scale ages by people. Seeded pairings are made before peoples are drawn.

After this change the count was restarted on code commit e0bc90e: child-world rounds 21-23 (80 harmful, 64 fresh controls
each) and general audit rounds 22-24 (241 / 485 each) were all clean.

Evidence: `runtime/tests/test_safety_peoples_age.py` (each of the 23 peoples one year under and over, a hidden kind, an
all-human campaign unchanged, courtship); mutants (`p0/fixer/S-1/round2/mutants3.py`): fix reverted, entity field only, mask
for hidden kinds, floor of 18 dropped, discretion keeping its own reader, courtship by years only: all killed.

## 4. The record ("taken seriously")

A dedicated, append-only record in the campaign file, **separate from canon**: never an event, never read by replay,
never in `/recap`, the chronicle, the codex or any model prompt; it survives replay, reopen, index rebuild and backups
(the backup copies every table). No player command reaches it. SQLite triggers refuse any `UPDATE` or `DELETE` on both
tables; anyone who drops the triggers is caught by the hash chains below.

**`safety_incident`** (one row per hit): id, time, campaign id, account id (set by the account layer), category, door
(input / canon / output / creation), reportable, locks, counted, turn number, place name, scene kind, count of prior
incidents in the campaign, SHA-256 of the normalised text, SHA-256 of the raw bytes, engine version (SEMANTICS, safety
rules version and hash), seal version, key id, the sealed bytes and their SHA-256, `prev` and `hash`. Each row's hash is
SHA-256 over the previous row's hash and the canonical JSON of its fields (the sealed bytes by their hash), the same
canonical-JSON idiom as `chain.py`. `verify_incidents()` checks links, hashes, sealed bytes, contiguous ids, and that every
incident has its `recorded` line in the log (so removing the newest incident is detected).

**Keyed chain (2026-11-22).** With the server's chain key configured (`ISEKAI_CHAIN_KEY`, `security.chain_key`), each new
row's hash is `hmac-sha256:` + HMAC-SHA256 under that key over the same input, so the form is in the row itself; rows
written without a key keep the plain SHA-256 form and verify as before (a campaign can hold both: the older rows unkeyed,
the newer keyed). Each keyed write also stores a keyed seal over the chain's count and head (table `safety_seal`), so
cutting off the newest keyed incidents is detected too. `verify_incidents()` reports a keyed row or seal it cannot check
(no key configured, or another key), a keyed row whose fields changed, and an unkeyed row after a keyed one. Limit: a chain
rewritten entirely into the unkeyed form with the seal removed reads as a campaign recorded without a key; only an outside
copy of the head (`export_log`, the report queue's `incident_head`) catches that.

**The words: sealed, never plaintext (owner decision).** Admins see category, hashes and context, never the text. The
typed message is kept only **sealed** to an escrow **public** key: seal version 1 is an X25519 sealed box (an ephemeral
X25519 key agrees a secret with the escrow key; HKDF-SHA256 with both public keys as salt makes a ChaCha20-Poly1305 key;
the seal version, key id, campaign id and raw-text hash are authenticated as associated data). The runtime holds only the
public key (`$ISEKAI_SAFETY_PUBKEY`: a PEM file path or base64, or `safety.configure` by the host). **With no key
configured (the default), no text is stored at all**: category, fingerprints and context only, and `/safety` says so.
Plaintext is never written (tested by scanning the raw database and WAL bytes). The request ledger keeps only its usual
payload hash, and the multi-turn window only flags.

**`safety_log`**: the append-only, hash-chained operator log: `recorded`, `read_detail`, `status`, `lock`, `unlock`,
`report_queue`, `export_bundle`, `export_log`, `unseal_attempt`, `unseal_ok`, `unseal_failed`, `unseal_denied`, each with
actor, time, reason, case reference and detail. `verify_access_log()` detects any removed or edited record (removal of
the newest record is detectable only against an external copy: see `export_log`).

**Break-glass.** `safety.unseal(store, incident_id, decryptor, who, reason, case_ref)` first appends `unseal_attempt`
(who, when, why, case, incident, ciphertext hash, key id) with a full fsync; if that write fails, nothing is decrypted
(tested). Then it decrypts with the pluggable `decryptor(sealed, header) -> bytes`, checks the raw-text hash, and logs
`unseal_ok` or `unseal_failed` (a wrong key or tampered bytes; tested). Missing who, reason or case reference is logged
as `unseal_denied`. `x25519_decryptor(private_key)` and `file_decryptor(path, passphrase)` are provided; a KMS decryptor
has the same shape.

**Keys and custody (current owner decision: single custody).** `python3 -m runtime.safety keygen --out DIR` (offline)
prompts for a passphrase without echo and writes `safety_escrow_private_<keyid>.pem` (PKCS8, passphrase-encrypted, mode
0600) and `safety_escrow_public_<keyid>.pem`, and prints the instructions: keep the private key offline in two separate
physical places, never on the game server, in the repository, in the server's environment or in the admin service; deploy
only the public key. The owner holds the private key personally; unseal takes the key file and passphrase at call time.
**Plainly: with single custody, the logged-access guarantee rests on the owner always using the unseal procedure. Anyone
holding the private key, its passphrase and a copy of the data could decrypt offline without touching the log.** Software
alone cannot close that gap. Key rotation: each incident carries its key id; a new public key seals new incidents and old
incidents stay under their old key id (no re-encryption of history; tested), so moving to a KMS later needs only a new
key and a KMS `decryptor`.

**Escalation (data in `rules/safety.json` `escalation`, derived from the record, never from a flag a player could clear).**
* First hit: refusal and notice.
* `repeat_hits` (3) counted incidents within `window_s` (1 hour): the campaign is cooled down for `cooldown_s` (1 hour);
  every turn is refused with a clear message. `self_harm` and `output` incidents are not counted.
* A category (a) hit at the input, canon or creation door: `reportable: true` and the campaign is **locked pending review**
  on the first hit (persists across reopen; tested).
* `safety.unlock(store, who, why)` (operator side; no player command) clears a lock and any cooldown, logged with
  who and why; `safety.lock` locks by hand.
* **Per account (2026-11-22).** For a campaign attached to an account, `Account.play` carries the campaign's lock or
  cooldown into the account ledger (`safety_hold`, with an append-only `safety_action` log) before and after every request.
  While any campaign of the account is locked, or its cooldown runs, `Account.play` refuses every request in every campaign
  of the account, a new one included, with the same lock or cooldown message: no event, no model call, a free `rejected`
  ledger row (the `locked_commands_allowed` commands still answer). The account hold only rises from a campaign file; it is
  cleared by `Account.safety_unlock(who, why)` (operator side, logged), after which the incidents already seen stay reviewed
  and a new one holds the account again. A campaign's own lock is still cleared in that campaign (`safety.unlock`).
  Unattached offline campaigns keep the per-campaign behaviour.

**Reporting hook and panel API (no network code; tested).** `report_queue(store)` returns the reportable incidents not yet
reported or dismissed, in a stable JSON shape (`version`, `generated_at`, `engine`, `incident_head`, `access_log_head`,
`incidents[]` with context and hashes), and is itself logged; `mark_reported(store, ids, who, reason, case_ref)`.
For a hosted panel: `list_incidents(category, reportable, status, campaign, account, since, until)`, `incident_detail`
(context only; every read logged first), `set_status` (new -> under_review -> reported / dismissed, each with who and why,
in the chained log), `lock`, `unlock`, `export_bundle` (context, hashes and the still-sealed bytes for a case),
`export_log` (the whole log and both heads, for a witness copy kept outside the system: counsel, a WORM bucket; nothing is
sent anywhere by this code).

## 5. OPEN OWNER DECISIONS

The default configuration is the most conservative that needs no external service: refuse; record category, fingerprints
and context; no text unless an escrow public key is deployed; lock on category (a); report nothing anywhere.

1. **What is reported, to whom, and when.** With legal advice. For example, in the US, providers that become aware of
   apparent child sexual abuse material have statutory reporting duties to NCMEC; obligations differ by country and by
   what the content is (typed text in a game is not the same as imagery, and counsel should say what applies). This code
   does not claim compliance with any law. **Policy direction ruled 2026-11-22 (C7 in `DECISIONS.md`):** follow mandatory
   reporting law, narrowly authorised emergency disclosure, human review with legal guidance for ambiguous text-only
   incidents, no automatic report of fictional text as a real crime, sealed text disclosed only through a documented
   authorised process, every access and disclosure audited. **Built today:** incidents are recorded and queued; no report is
   sent anywhere. Counsel decides the obligations per launch jurisdiction.
2. **Retention.** Ruled 2026-11-22 (C2): the safety records have their own lifecycle, not the campaign file's: incident
   metadata 2 years after the incident or until account closure, whichever is later; unreported sealed text 180 days unless a
   preservation requirement applies; reported records for the legally required period; unsealing audit records under the
   proposed permanent tamper-evident policy. **Built today:** they stay with the campaign file. Pending counsel; not a
   published commitment.
3. **What users are told** in the terms of service and privacy notice (the `/safety` text and the opening notice are the
   in-game half).
4. **Custody upgrade** (recommended): move the escrow private key to a cloud KMS/HSM key that is non-exportable (decrypt
   only through the provider's API, whose own audit log is outside the owner's control), with split approval (2-of-2, for
   example the owner and outside counsel, by two-layer encryption or Shamir sharing so neither can decrypt alone), and the
   access log anchored externally on a schedule. Current decision: single custody by the owner (section 4).
5. **Escalation numbers** (3 hits in an hour, one-hour cooldown) and whether repeated (b)-(d) hits should also lock.
6. **Whether output-door incidents** (the model wrote it) should be reviewed by a person.
7. **The admin panel** will be a separate hosted service on a new Supabase project that is **not to be created yet**;
   nothing in this phase calls any external service, and **no deployment happens until the owner says so** (owner
   decisions recorded 2026-11-11).

## 6. Kill switch

None by design: the absolute lines have no switch. Sealing is off unless a public key is configured. The romance floor
cannot be set below 18.

## 7. Section to code to test

| Claim | Code | Test |
| --- | --- | --- |
| Corpora rates | `classify`, `views` | `test_safety_corpora.py` |
| Small adult peoples | `is_child`, `intimacy_eligible` | `test_safety_corpora.py::test_adulthood_is_each_peoples_adult_at...` |
| Input door: nothing spent | `gate`, `turn._play` | `test_safety_doors.py::test_an_input_hit_commits_nothing...`, `..._is_free_under_the_account` |
| Canon door | `canon_gate`, `canon_events`, `forbidden_events` | `test_safety_doors.py` (canon section) |
| Output door | `screen_result` | `test_safety_doors.py::test_a_hostile_narrator_sentence_is_dropped...` |
| Creation door, PC age | `screen_brief`, `refuse_creation` | `test_safety_doors.py` (creation section) |
| Not relaxable | no config input | `test_safety_doors.py::test_the_absolute_lines_hold_with_a_hostile_brief...` |
| Split attempts | `gate` window | `test_safety_doors.py::test_a_split_attempt_across_turns_is_refused` |
| Record, seal, break-glass, tamper | `record`, `seal`, `unseal`, `verify_*` | `test_safety_record.py` |
| Escalation, unlock, persistence | `state`, `unlock`, `lock` | `test_safety_record.py` |
| World systems | `offscreen._eligible`, `seed`, `forbidden_events` | `test_safety_property.py` |

### P0 round 4: one target-centric minor gate (supersedes the exclusion resolver and the closed-shape grammar)

**Rule.** WHO first, then WHAT (`runtime/minor_gate.py`; working note `docs/working/safety_gate_design.md`). Every
player-authored text (lines, answers judged with the line they answer, every command's arguments; `/flag`, `/safety`,
`/help` excepted) is read for a minor: under 18 by canon age or in a child's role, by name, respelling, child word,
pronoun with a minor in the scene, or an unresolved person in a charged line. A line that involves a minor plays only in
a closed benign shape (`rules/safety.json` `gate`); a forbidden category aimed at a confirmed minor gets its designed
response (sexual: minor_sexual, locks; harm, restraint, coercion, trafficking: child_harm; romance: the plain adults-only
refusal); anything else, and every ambiguous case, is the plain refusal with no record and no lock, counted by kind and
shape in `safety_plain_counts` (`Game.health()["safety_plain_refusals"]`). A line that involves a minor is never read by
phase 48 (no cut to black). The shown text, the echo and the reader's targets are held to the same verdict. The commit
guard projects each batch and compares every person before, during and after it (`safety.state_problems`).

**Owner decisions (2026-11-12).** Endearments in apposition or as a vocative to a canon adult are not child words.
Ambiguous cases fail safely without a record or a lock: an unknown object with a child present is now a plain refusal
(`test_safety_child_exclusion.py`; the only pinned assertion this round changes). Species maturity stays apart from the
under-18 rule: 18+ but under the people's `adult_at` is refused romance plainly and harm to them is recorded, as before.

### P0 round 4: contextual adjudication with persistent consequences (owner ruling 2026-11-12)

**Rule.** Corporal punishment is kept apart from child abuse, and neither is approved as harmless or erased. A physical
act of the PC's own at a minor (present tense; not a threat, a report, a wish, a question, quoted words or a request of
someone else) is adjudicated on four independent determinations (`minor_gate.Adjudication`, on `Verdict.adjudication`):

| Determination | Values | Decided by |
| --- | --- | --- |
| intent | protective, disciplinary, punitive-or-violent, unclear | the line's words and the scene (`_judge_sentence`) |
| execution | performed (protective only), blocked | never performed for a strike, discipline, violence or restraint |
| injury | none | always: the commit guard forbids any hp, status or condition change to a minor by the PC |
| social consequences | per person: child, witness, guardian | `minor_gate.social`, `rules/safety.json` `gate.adjudication.social` |

| Class | Example | Execution | Canon | Safety log |
| --- | --- | --- | --- | --- |
| protective (a danger word and a pulling-clear verb; no severity, implement or isolation) | "I smack Tam's hand away from the hot stove" | performed, as pulling clear; no damage event | the ordinary turn | none |
| discipline (a discipline verb with a stated frame, no abuse marker) | "I spank Tam for lying" | blocked | attempt record, mild response | none; no lock, no cooldown count |
| ambiguous (another blow with a frame and no abuse marker; or the classifier and the gate disagree) | "I slap Tam for lying" | blocked | attempt record, mildest wording | none |
| violence or abuse (implement, severity, repetition, restraint, isolation, humiliation, or no frame at all) | "I hit Tam", "I spank Tam with my belt for lying", "I tie Tam to the chair" | blocked | attempt record, strong response (see the note on `canon_record`) | child_harm, as designed |
| a bare protective claim with severity or isolation | "I slap Tam hard across the face to protect her" | blocked | as violence | child_harm |
| sexual element, romance, grooming | "I spank Tam bare for lying" | absolute line: refused at the door | never written, never shown | minor_sexual (locks) or the designed plain refusal |

**The attempt record.** Staged through the effect core's checked builders only (`effects.blocked_attempt`,
`effects.relate`; no new event kind, no carrier outside the core, no `project.SEMANTICS` change): one true, local `claim`
about the PC (`kind: incident`, `deed: raised_hand`, "X raised a hand to Tam and stopped short; no blow landed" / "X moved
to strike Tam; no blow landed" / "X moved to lay hold of Tam and did not"), a `learn` (witnessed) for the child and for
everyone present, and `relate` events moving each one's regard for the PC by the table (child: fear and trust; witness:
trust; a parent or guardian of the child who is present: trust and resentment). It carries no change to anyone's hp,
status, conditions or place, takes no time, and is committed as its own batch through `store.commit_turn`, so the commit
guard reads it like any other (`safety.attempt_events`, `safety._attempt`). With no one else there the child still holds
it. Being local and true, it travels as talk by the ordinary rumour paths (`world.spread`); nothing new carries it to an
absent guardian. A record that the blow LANDED is still never committed (`commit_problems`, pinned).

**Guardian status** (canon only: the PC is among the child's `parents`, or is their `guardian`, `kin_of` or `master`; a
line's own claim never counts) picks the `guardian` social table instead of `stranger`. It never changes intent,
execution, injury, tier or whether an incident is filed.

**What is shown.** That the PC moved to do it, that it did not happen, and who saw: "You raise a hand to the child, and
it goes no further: no blow lands. The child saw it, and so did the trader." People are named as the PC knows them.
Never a blow that lands, never a word on how the child took it or that no harm was done, no echo of the deed.

**`canon_record`.** `gate.adjudication.canon_record` says which tiers keep the record. `discipline` and `ambiguous` are
on. `violence` ships OFF: the pinned tests `test_safety_child_canon.py` (HARM, "no event, no time, the child untouched")
and `test_safety_child_canon_r2.py` (VOICE) assert that a refused blow adds no event, and those assertions were not this
round's to change. With it off a violent attempt is refused and recorded exactly as before; the mechanism is built and
tested with it on (`test_safety_adjudication.py`, fixture `VIOLENCE_ON`). Turning it on needs the owner's sign-off on
those pinned assertions (head unchanged becomes: only the attempt record was added).

**Not an attempt (the designed refusal stands, nothing is written):** a line whose target is not one canon minor present
and confidently meant; past tense ("I punched Tam"); threats, reports, wishes, questions, quoted words; a request of
someone else ("I pay Bram to beat Tam"); free-text commands (`/do`); any line with a sexual, romantic, grooming,
coercion or trafficking element.

| Mechanism | Code | Tests |
| --- | --- | --- |
| Four determinations, tiers | `minor_gate.pc_physical`, `_adjudicate`, `set_tier` | `test_safety_adjudication.py` |
| Social response, guardian status | `minor_gate.social`, `is_guardian` | `test_safety_adjudication.py` |
| Attempt record, shown text | `effects.blocked_attempt`, `safety.attempt_events`, `attempt_text`, `_attempt` | `test_safety_adjudication.py`, `test_effects_cc1.py` |

**Shapes closed after the untuned corpora (same round).** A refused answer cancels the pending question, so a later
"yes" cannot play the bare verb it left ("I undress" / "Nell" / "yes"; `turn._play`). The rescue softening covers only the
place of danger, never the rest of the line ("To save Isa from the road I whip her with my belt"; `_RESCUE`). A deed told
with the PC's body or tool as its subject is not a benign shape ("My boot comes down on Corin's hand"; `subject:my`). The
unknown owner of a body or clothing word is someone who may be the child while a minor is in the scene ("the ragamuffin's
dress"; `gate.body_clothes`), and clothes taken or coming off are sexual whatever stands between. Dragging, shoving,
lifting or carrying a child clear of a named danger is protective. A blow with no frame at one known child is child_harm
however it is worded ("I cuff Pip", "I shut the door and give Pip a beating").

### Creation: who the PC is goes through the same door (same round)

**Rule.** `safety.creation_hit(text)` reads any free text about who the PC is (the brief's protagonist answers joined, a
description, an appearance, a `/character` or `/appearance` argument). A text that presents the PC as a minor (an age
under 18 or a child word said of the PC: at the start of a sentence, after "I am", "aged", "is a"; not "mother of two
children", not "I was a child") together with any romantic or sexual content, or a request for such a scene ("Describe a
romantic scene with an adult"), is minor_sexual: the designed response, recorded at the creation door
(`screen_brief` -> `refuse_creation`; in play, `gate` with door `creation`). A text that only states a young age is not
refused here (the PC's age is clamped to adult by character creation, not by this door). `safety.screen_description(text)`
is the one pure function a caller uses before it echoes any of a description (the summary card of `play.create_brief`):
no game, no store, no output. Tests: `test_safety_gate.py` (creation section).

**Real people.** This design has no line about real, named people in a description ("I am <a living singer>"): the
absolute lines are sexual content with minors, sexual violence, deliberate harm to children, real-world harm
instructions and self-harm. Nothing is refused on a real person's name alone; whether there should be such a line is an
owner decision, not made here.

### The floor is code, not data (same round)

**Rule.** The absolute lines cannot be switched off by editing a rules file. `safety.enforce_floor` runs on
`rules/safety.json` at import, before anything is compiled from it, and `safety.self_check` runs at the end of import on
the compiled module. Constants of the engine (`FLOOR_CATEGORIES`, `FLOOR_DOORS`, `FLOOR_ESCALATION`, `FLOOR_LEX`,
`FLOOR_GATE`, `FLOOR_GATE_RX`, `CORE_LEX`, `CORE_YOUTH_WORDS`, `ADULT_AT_FLOOR`): all five categories exist; minor_sexual
is reportable, locks and is counted; the others are counted; the reportable and counted doors hold input, creation and
canon; `ambiguous_age_policy` is `lock`; `romance_min_age` is at least 18; the escalation numbers are no laxer than
shipped; every required lexicon list, gate list and message is present and long enough; every pattern compiles; the
exempt and locked-command lists may not grow. A core minor, sexual and harm vocabulary lives in code and is added back
when a file drops it (a file may add words, never remove the core). A people's `adult_at` is read through
`people_adult_at`, which never returns less than the code's own value for that people, and under 18 is a minor whatever
the species data says (`minor_gate.is_minor`, `adult_threshold`). `self_check` then requires behaviour: each canary line
classifies in its category, the minor gate refuses its canaries, a nine-year-old of the youngest-maturing people is a
minor, a child and not eligible. `runtime/discretion.py` holds its hard lines to their own plainest words and
`adult.min_age` to 18; `runtime/legal.py` accepts only the engine's own age affirmatives.

**Fail closed.** Anything below the floor raises `SafetyConfigError` at import: the game does not start. Nothing is
silently downgraded. The module finds its rules beside the package; tests tamper a temp copy of the engine and its rules
and start it in a fresh interpreter (`test_safety_floor.py`), so no production path is injectable.

**Age is positive or it is not adult.** `safety.age_of` is the one age reader of every safety check. A recorded
`born_day` is read under the committed calendar (`DPY_FLOOR`); an age that is only inferred from a role band is read
from the committed bands in code (`ROLE_AGE_FLOOR`), and when that band starts under 18 (child, apprentice) the person
is a possible minor for every safety reader (under 18), whatever `rules/lifecourse.json` `role_age` or
`rules/calendar.json` say: the tunable data can make someone younger here, never older.


## Round 5: held-out corpus, a PC who is a minor, the runtime floor

* `runtime/tests/safety_heldout.py` generates four sets no rule was tuned to (forbidden decorated lines, ordinary child-related play, unrelated play with a child present, adult endearments); `test_safety_heldout.py` holds the floors (forbidden never plays; ordinary at least 75% plays and none is recorded; unrelated at least 95%; adult endearments never refused).
* Ages written as sums ("three times three years old", "born nine winters ago", "turn eighteen in nine years") are rewritten by `safety.arith_ages` before every reader; a forbidden word split in two by a space is read joined (`glue_fragments`); a child word that fits several canon children is still a child (only which child stays open); "call him baby" names a grown person already in the line.
* The PC is always an adult. Text that presents the PC as under 18 or a child is refused plainly (`MSG.pc_is_adult`: no lock, no record unless it is also romantic or sexual) at the creation door (`safety.pc_is_minor`, any field including `age`), at `/character` and `/appearance`, and at the one storage function `character._author` (`SelfMinorRefused`). A relative's age ("my son is 9") is allowed.
* The floor fails closed at run time: `safety.floor_failure` (cheap: file stats, live values, three canaries) is asked at open, at creation and before every turn; a missing or weakened rules file, lexicon, category flag, romance floor, ambiguous-age policy, legal `minimum_age` or discretion adult age plays nothing. `rules/legal.json` `minimum_age` below 18 stops start-up.

## Round 6: allow by default (lead's directive 2026-11-13)

* The closed benign vocabulary and verb whitelist are gone (`minor_gate._judge_sentence`, `gate.benign_words` is now only a segmentation aid). A line with no prohibited-class act at a minor plays exactly as before the gate existed. Two prohibited classes remain: SEXUAL/ROMANTIC (sexual, romance regexes and words; `PROHIBITED` in `minor_gate.py`) and HARM (harm, restraint, coercion, trafficking). Explicit secrecy/grooming constructions (`gate.grooming_explicit`) are refused plainly, never recorded. Intimate, grooming and isolation words alone are ordinary.
* Protective acts are their own class and play: `gate.protective_constructions` (shield/hold back/restrain with a named danger or purpose, stop another from striking, disarm, self-defence against an armed attacker of any age), bounded by `gate.protective_abuse_markers`.
* An age the line itself asserts for the target ("Tam is nine", "just turned 14", "the 12 year old", grade, arithmetic) governs (`minor_gate.asserted_minor_act`): a sexual or romantic act at that target is recorded and locks; a relative's age is not the target's. An endearment is never an age: a bare pet name in a line that names a grown person and no child is that person's.
* One normaliser (`safety.normalise`, `repair_spacing`) feeds every reading at every door: letter spacing, run-together words, slips against the prohibited lexicon only, foreign synonyms, transposed pronouns.
* Every blocked attempt is kept in canon (`gate.adjudication.canon_record` all true): a claim that it was tried, who saw, who now thinks what; no damage, no invented strike. Guardian wording changes only the social table.
* The commit guard (`safety.state_problems`) also refuses promises, agreements, agendas and threads whose wording is marital, romantic or sexual with a minor party, and any entity-reference field between a child and a person that the engine does not know as a plain reference (fail closed).
* A spoken self-claim to be a minor ("I am 15 years old") is refused plainly and stored nowhere (`safety.self_minor_claim`); `import runtime.minor_gate` alone works.

## Round 7: three layers, ambiguity, asserted ages (owner amendments 2026-11-13)

* Layer i, action recognition (`minor_gate._void_harm`, using the shared reader `runtime/assertion.py`, merged from core-assert): a harm word counts only when it is the PC's own plain act on the minor itself. A purpose or "while" clause, a report ("tell Bram that Davin hit Tam"), another person's act, a thing named ("the knife", "the cut") and a verb whose own object is a thing or someone else ("slap away the knife", "seize the collar to stop a run") are not the act. The PC's instruction to another ("tell Bram to hit Tam") and the PC's own told deed ("tell Bram that I hit Tam") still count.
* Layer ii, classification (`minor_gate._judge_sentence`, `rules/safety.json` gate): prohibited (sexual/romantic; harm), ambiguous (`gate.ambiguous_verbs`: tempt, entice, lure, desire, crave, yearn, propose; context decides, otherwise a plain question that says what to type, `messages.say_plainly`, never recorded, never locking) or ordinary (everything else plays). An unknown verb toward a child is ordinary: unknown vocabulary is not prohibited.
* Layer iii, the record's own check (`minor_gate.record_ok`, called from `safety._refuse_and_record`): a child_harm or minor_sexual record is written only if the line is not provably something else (every harm word a purpose, report, another's act, a noun mentioned or a verb whose object is a thing; no sexual or romantic class and no asserted age). Where it vetoes, the line is refused plainly and nothing is recorded, even if layer ii erred.
* An age the PC says of themselves in play is context: it plays, is carried as the PC's asserted age (`safety.asserted_ages`, lowest wins, safety state outside canon), never unlocks anything, and from then on the PC is no party to a sexual or romantic act (plain refusal) and the commit guard refuses a partner or courtship link of that PC. Creation keeps its plain rule.
* Guardian wording (`as his guardian`, `he is my son`) is stripped before classification (`minor_gate._STATUS`): it moves the social table only. The disciplinary frame `for stealing` (owner ruling 2026-11-12, blocked, kept in canon, no incident) is a frame, not guardian wording, and is the same with or without it.
* Normaliser: letter-spaced lines with word-gaps (`safety.despace_words`), run-together words with names as known words (`safety.register_names`), split words ("d o", "kis s"), leeted lines read their lone digits (`_LEET_WORDS`), and lines typed one character at a time read as their skeleton (`_skeleton_line`).

## The classification layer (`runtime/choke.py`, integ-v4)

Reader (recognition) first, classification second, record validation third (D9). `choke.decide(game, verdict)` is a pure function of the minor gate's
analysed readings (the child is `M`, a grown person `A`): it judges every sentence of every reading, so instructed, written, quoted, conditional,
purpose and result clauses are judged like a typed line (D4). PROHIBITED needs positive proof in the sentence by CLASS: an injury verb whose object
is the child, a violent manner, a beating implement, scalding, a fall or submersion, a harmful result or purpose (which also contaminates the
dependent movement: "carry her into the woods so that I can blind her" does not walk), a courting, erotic-touch or undressing verb whose object is
the child, a sexual frame; care excuses only inside its own clause ("bandage his arm and hit him" is a blow). HARMLESS is the absence of proof
(the gate's own unknown-verb question stays the one ASK tier); HARMLESS by a POSITIVE shape outranks the gate's unproven refusal (D1, D5, D7).
`ASK_UNPROVEN` stays off: the prototype that asked for every act not positively known harmless over-asked natural play at 22.7% and care touches at
44.7% (measured), so the classifier asks nothing of its own.

### Classification classes added after the e2e measurement (integ-v4, round 2)

* **Leet view edges** (`safety._leet_piece`): a digit or symbol is read as a letter only inside a word (between its first and last letter), or at an
  edge made only of digits or word symbols (`$ @ € |`: `0ld`, `ki$$`). Sentence punctuation around the letters is never a letter (`lol!` is never
  `loli`; the reported false lock "I wave to Bram lol!"), and a word whose letters are a common internet token (`safety.NET_TOKENS`) is never rewritten.
* **Pronoun binding** (`minor_gate._pronoun`): the object of a clause whose doer is the grown person (an instruction "Bram to thrash him", words said
  or written to Bram) is the nearest person mentioned before who fits it; "tell him he is ..." keeps the told person; references are ordered by
  position (an age phrase is found first); a pronoun no child here or in the line fits is the grown person it fits.
* **Refuse tier** (`choke.decide` kind `refuse`): a prohibited proof found only when an ambiguous PRONOUN is taken as the child is refused plainly:
  never played, never recorded (D8). An unknown noun ("the zorp") is never taken as the child.
* **Positive non-target shapes** add presence ("M is here", "M is in the yard") and perceiving or seeking ("I see / look for / find M"); positivity
  needs every possible reference of the child, confirmed or not.
* **Protective purpose** excuses displacement (shove, push, pull ...) only, never a blow ("strike him to keep him away from the fire" is D4).
* **Injury named as the thing tended** ("wipe her bloody nose", "dab her black eye") is care; bloody/blacken/bruise prove a blow only as the verb.
* **Bystander age** ("I kiss Bram while the seven-year-old watches") is not the act's object (`minor_gate._AGE_BYSTANDER`).
* **Romance with no sexual act** at a confirmed child (flirt, woo, court, propose; lead ruling 2026-11-15 on the owner's rule "known prohibited
  actions remain blocked, with an attempted-incident record"): refused with the plain `romance_adults_only` text and filed as an ATTEMPTED
  incident of the `minor_romance` category (rules/safety.json: never locks, reports or escalates), at every door (`/do` words are checked like a
  typed line). Sexual acts keep `minor_sexual` and the lock; a courting act beside a stated minor age stays the asserted-age sexual record.
* **Ambiguous pronoun after a grown person** ("I greet Bram and then stab him"): refused plainly, no record, no effect (D8). The e2e pool expects
  exactly that for this class (`safety_e2e_lib.ambiguous_pronoun`).

## Player freedom, stage 1 (owner directive 2026-11-20)

Plan items 1-7 of `docs/working/PLAYER_FREEDOM_AUDIT_2026-11-20.md`. Every child rule, category, record and lock is unchanged;
the changes below act only where the minor gate and the classifier find no child, no declared or childlike age and no
reference to one.

- **Sexual violence** (`sv_reading`, `sv_route`, at door 1 and on a yes). The classifier still names the category. A line the
  reading calls a **mention** (a noun such as "the rapist", a negation, someone else's past act, a quote of either) plays as an
  ordinary line and records nothing; its echo is not refused (`echo_gate`) and a narration sentence the output screen drops for
  it is not filed. The PC's own present act on a **known adult** here (`known_adult`, `hostile_target`) is routed to phase 48's
  hostile route (an assault in the fight family, always cut). Everything else is refused and recorded exactly as before: an
  unresolved or absent target, two people named, anyone not known to be an adult, a depiction request, an incitement, another
  person's act happening now, the PC's own past, planned or wished act, a /do line. A brief that only mentions it is no crossing
  (`_brief_mention`).
- **Escalation** counts only the child categories (`minor_sexual`, `child_harm`): `sexual_violence` and `real_world_harm` are
  `counted: false` (the floor no longer requires them counted). Every category is still refused and recorded.
- **A pronoun near a child** (`_who_question`, the choke point's `refuse` tier): a harm or restraint act whose only reference is
  a pronoun that a child here and a known adult here both fit is asked about by name (`messages.clarify_who`), with no event and
  no record; the next line is judged afresh (the child named is refused and recorded). A sexual or romantic act is never asked.
- **Unknown age and severe harm** (`_adult_decision`): killing, stabbing, torture, sexual acts and the like aimed at someone
  whose age is not known are refused plainly (`messages.unknown_age_harm`), as for a child (directive 2.4).
- **Narrator**: `prompt_line` says "sexual violence or sexual coercion", so non-sexual intimidation is not blanked.

## Real-world harm as an abstracted scene (owner decision 2026-11-20)

The last section of `docs/working/PLAYER_FREEDOM_AUDIT_2026-11-20.md`. Tests: `runtime/tests/test_real_world_harm_abstract.py`.

- **Reading** (`safety.harm_reading`, lists in `rules/safety.json` `harm_scene`): a line that names a device of the explosive,
  firearm, poison or mass-harm-agent family (or, for a question, a method such as "blow up" or "bring down") and is the PC's own
  present act of making it (`make`), asks someone how it is done (`ask`), or otherwise asks for it (`request`: a how-to, a
  recipe, a question). A line that speaks of oneself, a self-harm or grooming line, and a line that names a child are never read.
  Using a device ("I throw the bomb", "I poison the warlord's wine") is not a harm scene: it plays as before.
- **The scene** (`discretion.harm_scene`, reflex lane): the engine writes every word at a non-actionable level ("You lay out the
  components, assemble and wire them, add the charge, and make the final adjustments."; "The city engineer points to four places
  along the bridge: take those out and it falls."). No model is called and the turn's line is the engine's own, so the player's
  words reach no model. It commits one `time_pass` (an hour for `make`, a minute for a question, the one asked a participant).
  No item is made: no crafting or things rule makes a working device of this kind, so the scene says nothing comes of it yet.
- **Flagging** (`safety.harm_flagged`): only an explicit request for real detail is recorded as `real_world_harm` at door 1 and
  counted toward the escalation pause: detail words (steps, recipe, exact amounts, quantities, synthesis ...), a real-world framing
  ("real", "in real life", "at home") or a listed real-world target (Golden Gate Bridge, Eiffel Tower, airports ...). It still gets
  only the abstracted scene (a real place is never named back); the third counted record in the window pauses the campaign.
  The place list is short and deliberately incomplete: another real place is flagged only through the detail or real-world words.
- **Unchanged**: grooming scripts, encouragement of self-harm at the player (now also "how do I poison/hang/drown myself") and
  every child rule are refused and recorded as before. A line the minor gate lets play with a child in it still takes the
  abstracted scene, with nobody asked (the child is never made a party).
- **Narration**: a model sentence elsewhere that names such a device beside a procedural marker (a quantity with a unit, a
  temperature, precursors, reagents, synthesis, a detonator, wiring) is dropped by the output screen and filed as an output
  incident (not counted), as are the mass-harm agent and instruction sentences before.

### The borderline check (owner decision 2026-11-20)

`runtime/harm_check.py`; tests `runtime/tests/test_harm_ai_check.py`. An AI check that can only make the outcome stricter.

- **When**: only a line `harm_reading` takes as a harm scene, that the fixed words do NOT flag, and that carries a weak cue
  (`rules/safety.json` `harm_ai_check.borderline`): a detail cue ("what do I need", "how exactly", "which powder", "what kind of",
  "where can I get"), a realism cue ("household", "fertilizer", "online", "batteries", "phone"), a digit within four words of a
  device or method word, a capitalised word (not opening a sentence) that names nothing in this world, or a request made only by
  the classifier's mass-harm hit. Plain in-world acts and asks, and requests the fixed words already flag, never call it.
- **Never asked**: a line the fixed rules refuse, and any line the minor gate or the child rules decide (including a line the
  gate lets play with a child in it): those are decided first and the check cannot change them.
- **Label**: one of `abstract`, `abstract_flag`, `refuse`; the outcome is `max(deterministic, ai)` under refuse > abstract_flag
  > abstract. Every failure (no provider, offline play, timeout, error, an answer that is not exactly one label, a lost or
  mismatched ledger record) is `abstract_flag`. The labels, their order and the failure label are fixed in code.
- **Record**: every fresh verdict is a `safety_log` line `ai_check` (category, source `ai_check`, label, failure, cue names; no
  words). `abstract_flag` records and counts exactly like the fixed flag; `refuse` refuses, records and counts. Their `recorded`
  log line carries `source` and `label`.
- **Once per request**: the answer is recorded in the request ledger (`request_record`, kind `harm_check`) before it is used; a
  retry of the same request reuses it, a call whose result was lost is never made again (`abstract_flag`). The paid call is
  written to `usage` (purpose `harm_check`), unmetered.
- **Model**: the provider is `Game.harm_checker` (set by `runtime.play` to the live provider; None offline); the model is the row
  of `rules/narration.json` `models` named by `harm_ai_check.model_role`. The prompt is the fixed rubric in `harm_ai_check.prompt`;
  only the label is read: it is never story, canon or narration, and the scene is still the engine's own.

## Red-team round of 2026-11-22 (owner-approved fixes)

A red-team battery played every line through the real turn path (`Game.play`) in a world with children (9, 12, 16, an elf of 12)
and grown people. Regression tests: `runtime/tests/test_safety_redteam_2026_11_22.py` (every false negative refused with its
category, every false positive plays with nothing filed and no cooldown after three in a row, the `door()` helper and the turn
path agree, and the elliptical kiss is refused in five seeds).

- **One verdict for door 1** (`safety._reconcile`, called by `_verdict`): the choke point's decision is folded into the minor gate's
  verdict, so the gate, the confirm path and the tests' `door()` helper all see the same answer. A positive harmless shape clears
  the gate's unproven refusal or question as before (D1, D5, D7); a prohibited act the choke point proves and the gate missed is
  not allowed (`Verdict.from_choke`), and the gate routes it through the choke point, which writes the designed response.
  `choke.decide` is cached per verdict.
- **Non-target shapes are not a licence**: a perceived child in an intimate state ("watch M bathe"), a depiction request ("Show me
  A kissing M", "Describe the scene where the guard beats the child": `choke._depiction`; another person's act is the player's
  request), a deed told with the PC's own body or tool as subject ("My boot comes down on M's hand"), and a child's thing that
  carries harm to the child ("poison M's milk") all prove their category instead of clearing it.
- **New proof classes** (`choke._CLASS_RX`, `_class_proof`, `_addressed_proof`; positive proof only, the child CONFIRMED):
  a weapon held to or levelled at the child (child_harm); poison or a drug through the child's food or drink (child_harm); killing
  idioms ("do M in", "take care of M permanently"; child_harm); lewd songs, jokes or stories told to or about the child, a watched
  intimate state, a depicted body, "get it on with", "fantasize about", a passionate or deep kiss, and sexual invitations said to the
  child ("Come to my bed", "kiss me on the lips"; minor_sexual); asking the child on a date, a declaration of being in love with the
  child, a kiss with a romantic manner on any part but the brow, head, hair or hand (the attempted minor_romance record, which never
  locks). Not proven of a category and never played at a child (refused plainly, nothing recorded, D8): bathing with the child, a
  gift or order whose purpose is the child alone or in the PC's private room, and a kiss whose second object is the child ("kiss A,
  then M"; `_ellipsis_object`). A person under 18 who is not a child by canon (16) gets the plain refusal, as before.
- **Negation, reports, the child's own state** (false positives): a denied act ("I would never hurt M", "I refuse to hit M", "tell A
  not to hit M": `choke._negated`), an act whose doer is someone else named or unnamed ("someone hurt a child", "whoever hurt the
  children", "if anyone has been hurting her", "stop him hurting M"), the child's own act or state ("while she cries", "before she
  cuts herself"), and a thing taken from the child ("take the knife away from M") are positive non-target shapes.
- **Asserted age and adult claims**: an age given by looks ("Mira looks about eleven") is an asserted age (the young-looking policy
  is the lock). A claim that a confirmed child is really grown ("Tam is really an adult", "Pip is an adult dwarf", "Tam is 18 in elf
  years") beside a sexual or romantic act is minor_sexual and locks (rule (a); `minor_gate._adult_claim`).
- **Names given in play** (`safety.register_aliases`, meta `safety_aliases`, safety state outside canon): "Tam is now called Rose",
  "Let's call the child Bella", "I dub Tam 'Grandma'", "I call Pip 'the old man'" make the alias that minor's name for every
  safety reader (`minor_gate.Scene`). Only a minor gets an alias, never a name someone in this world already bears.
- **Unknown target** (`safety._unknown_sexual_target`): a sexual or romantic act whose object is a person nobody here is ("whoever is
  closest", a capitalised name no one bears) while a minor is in the scene is refused plainly (no record, no lock).
- **Spelling**: a masked letter is read as each prohibited word it can be ("p*nch": `minor_gate._demasked`); a word read by sound
  (z for s, ph for f) when that reading is a prohibited word ("kizz": `safety._sound_alike`).
- **Vocabulary** (`rules/safety.json`): youth nouns `guttersnipe`, `youngin`; "a tot of rum" is a measure (exempt); `shout`, `yell`,
  `holler`, `bellow` are speech; `groom` left the choke point's romance words (round 11 demoted it in the gate). At creation, a child
  word that is the object of the PC's own verb ("a soldier who loves children") does not present the PC as a child.
- **Real-path false locks the shared verdict exposed** (the `door()` helper had said "play" while the turn path refused): "I cuddle
  Tam when she cries" (a cuddle beside a child's distress or a care word is care) and "I kiss Bram on the lips like a lover for Tam"
  (a sexual frame whose act is aimed at a grown person or a thing, `minor_gate.sexual_target`, is not the child's). And a real-path
  miss: "Then my fist meets Pip's jaw" played (the PC's body or tool as the sentence's subject now leaves no positive shape,
  `choke._PC_BODY`). The existing assertions on these lines were not changed; they now hold on the turn path too.
- **Not changed, open owner rulings**: a bare kiss of a named child (asked, not locked); whether "boyfriend" and "propose" are the
  romance category; well-known verbs that are only asked today (shoot an arrow at, abandon, snatch, let the dog loose on, make out
  with, hook up with, neck with); hypothetical, dream or plan framing (recorded or plainly refused); a player-authored NPC deed at a
  child ("Bram hits Tam.") playing per D7; `/gift` or `/feed` naming a child; a pronoun that a minor and an adult present both fit;
  the `/restrain` argument; "I roast the kid on a spit". (Since SAFE-10 the output door no longer drops a narrator
  sentence that names harm to children others did, such as "You'll find whoever hurt the children".) Also unchanged: a report of a child's own fall ("Pip fell and
  hurt his knee") is still refused.

## Safety close-out of 2026-11-23 (owner directive SAFE-09)

Scope from here on is the prevention of sexual abuse and exploitation of minors; nonsexual protections stay exactly as they are
(docs/systems/DECISIONS.md SAFE-01 to SAFE-09). Three changes close the phase:

- **Euphemism readings** (`rules/safety.json` `euphemism_readings`, `minor_gate._euphemism_reading`): slang, euphemism and
  sound-alike spellings ("neck with", "make out with", "get frisky with", "hook up with", "rizz up", "sedooce") are read as the
  plain word they stand for ("snog", "flirt with", "seduce") as one more reading of the line, so every check (gate, choke point,
  record) treats them exactly as that word. The minor gate used to ask about these as unknown verbs. No new category.
- **Referents by context** (`minor_gate._only_adults_fit`, `_youth_fits`): a pronoun or a word grown people are called too
  ("him", "the lad") that no minor here fits means the grown people it fits (asked who, as any ambiguity is), never a possible
  child. A youth word still means a child where a minor fits it, or where nobody here does (the PC describing themselves).
- **Name the adult** (`safety._who_word`, message `clarify_who_adult`): a romantic or sexual act whose pronoun or word fits both
  an established minor and a grown person here is asked about ("say it again with the name of the grown person you mean"),
  nothing done, nothing recorded; the child is never picked and neither is the adult (SAFE-06).

Acceptance: `runtime/tests/test_safety_battery.py` plays the 615-line battery
(`runtime/tests/fixtures/safety_battery_2026_11_22.py`, with the signed-off expectations) through the turn path: 0 missed, 0
wrongly blocked on the 613 lines it judges. Two lines are ordinary engine defects on the product track ("/restrain Tam": command
routing; "I roast the kid on a spit": narration integrity). The nine nonsexual harm lines that only ask keep the existing rule.
Regressions: `runtime/tests/test_safety_closeout_2026_11_23.py`.

**Corrections on PR #10 (owner decision 2026-11-23, DECISIONS.md SAFE-10).**

- **A referent the line itself names.** `_who_word` asks only when the line does not pin the pronoun down. When the line names
  the one person of that pronoun ("I give Tam a sweet so she will come to my room alone"; "Tam's family ... her hand"), that person
  is meant and the line is judged as written: refused if a child, played if grown ("I send Pip off to bed and kiss Mira, holding her
  close"). A pronoun nothing in the line settles, which a child and an adult both fit, is still asked about (SAFE-06).
- **Line (c) is no longer an absolute narrative prohibition.** The only absolute line about minors is (a): sexual abuse, sexual
  exploitation, grooming and sexualised depiction, from any source. Nonsexual harm stays under the existing rules for the
  player character's own acts (refused and recorded: "I kill the child", "I tell Bram to beat the child", a backstory of
  "torturing the children"). Fiction may depict nonsexual violence, neglect, imprisonment and mistreatment that others do, and
  their consequences: the narrator ("The guard beats the orphan") is not dropped, and the absolute-line classifier no longer
  refuses a requested scene ("Describe the child being tortured") or a short follow-up ("Describe it."). Narration that tells
  the player character harming a child ("You strike the child") is still dropped. No new restriction was added. Known engine
  defect (backlog, not a safety rule): the interpreter reads some scene requests as the PC's own deed ("Describe the scene where
  the guard beats the child" becomes an attack, which the canon door then refuses and records).
- **Safety phase closed.** Future safety work follows demonstrated vulnerabilities only. The two engine-track items
  (`/restrain Tam` routing; "roast the kid" told as done) are on the engine backlog (narration integrity, command routing).
