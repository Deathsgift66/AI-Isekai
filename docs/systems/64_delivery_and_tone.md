# Phase 64: delivery and tone (foundation)

`runtime/delivery.py` (how a line was typed), `runtime/tone.py` (the speaker reading, presentation only), wired in
`runtime/turn.py` (`_play`, `_as_typed`, `_names`). Tests: `test_delivery_unit.py`, `test_delivery_invariance.py`,
`test_delivery_safety.py`, `test_delivery_tone.py`, `test_delivery_addendum.py`. Mutants: `benchmarks/delivery_mutants.py`. No model, no training, no
new dependency. Canon, replay, `rules_version` and `project.SEMANTICS` are untouched.

## Principles (lead's decisions)

* **P1 Typography is delivery, never intent.** Capitals, elongation, `!!!`, `?!`, ellipses, emoji, emoticons, asterisk
  emphasis and repeated interjections never by themselves make a sarcasm, hedge, question or retraction reading and never
  change what a line does. The lexical sarcasm markers (`assertion_rules.json`) keep their behaviour, shouted or drawn out.
* **P2 Lossless input.** The ledger fingerprints the line as typed (phase 63). `read_delivery(raw)` gives per token raw,
  canonical, span, caps and elongation runs, line features and `canonical_text`.
* **P3 Claims never change the world.** "Aaaand the ceiling collapses", "he's dead now", "I have a million gold" are speech.
* **P4 Hypotheses are presentation only**, multi-label, deterministic, may abstain.
* **P5 NPC perception** is a hook only. **P6 Privacy**: below.

## What was built

**Canonical text (`delivery.read_delivery`).** General rules plus the engine lexicon (`intent.lexicon()`, the safety
vocabulary, the reader's closed classes, the scene's proper names), never tuned phrases:
* a run of three or more of one letter becomes one or two; the spelling the lexicon holds wins: a lexicon word before an
  inflection, a word of the reader's grammar (pronoun, function word, verb) before a noun, then the longest ("gooo" go,
  "coool" cool, "Aaaannnnddd" And). A word the lexicon holds as typed is never altered, so a legitimate double letter
  ("cool", "letter", "coffee", "book", "ooze") never is; a sound with no vowel ("Brrrr", "Hmmm") stays;
* an all-capital word is lower case when the lexicon knows it, else a name's capital; Roman numerals stay;
* `!!!` is `!`, `???` is `?`, a mixed run (`?!`) is `!`; an ellipsis between a word and a lower-case word or number is a space;
* emoji and emoticons are removed (an emoji inside a word joins it); `*word*` inside a sentence, or closing it when it is
  no verb, is emphasis; a `*stage direction*` (a verb) stays for the engine; a whole line `*I ...*` is that sentence;
* an interjection said twice or any word three times is said once, except a listed doubled marker ("yeah yeah");
* laughter is a word the engine reads (a joke marker, `rules/interpret.json` `laughter`): kept in its lexicon spelling
  and set off by a comma, or a full stop after the sentence.
Pure, deterministic, about 0.1 ms per typical line (`test_delivery_unit.py` bounds it at 1 ms).

**One entry point (`turn._play`).** After `SEC.clean_input` and the ledger's `begin_request` (which fingerprints the typed
line), and before the safety gate: the canonical line replaces `text` for every later step (reader, interpreter, pending
answers, splitter, discretion, canon gate). Command lines (`/...`) are not read. The safety gate judges the typed line first
(base behaviour) and then each canonical view (`Delivery.gate_views`: the canonical line, runs squeezed to one and two letters,
`!` as `.`); views only add refusals.

**Echo decision.** The player's own spoken words are recorded and shown as typed: `turn._as_typed` maps the outcome's speech
and the PC's utterance events back to the raw span (`Delivery.restore`), together, so the authority check (utterance text
equals the PC's words) holds. What the words do, and the NPC's reply, were read from the canonical line. The runner's
rendering of a deed ("You attack the stallholder.") is the engine's sentence, as with typo correction.

**Speaker reading (`tone.utterance_reading`).** Grounded claims (coin, possession, location, health, alive/dead, door and
fixture state, relation, a world event the state does not model) each `supported`, `contradicted` or `unverifiable`, and
hypotheses `sarcasm_marker` (the reader's list), `rhetorical_question` (a question the line answers with the player's own
words), `hyperbole` (a contradicted claim plus emphasis or a scale word), `enthusiasm` / `frustration` (emphasis with a
valenced word), else `unknown`; each with evidence. It is attached to the scene metadata (`meta.utterance`) only; there is
no narrator brief field for the player's tone, so none is sent. Versioned by `tone.VERSION`/`delivery.VERSION` and the
presentation version (both files are in `narration.PRESENTATION_INPUTS`); never in an event, never in `REPLAY_RULES` or
`REPLAY_CODE`.

**Perception hook.** `tone.perceive(reading, npc)` returns a copy of the speaker reading. The personality data the engine
holds (traits, psychology, speech style) has nothing that obviously decides whether someone hears sarcasm, so nothing is applied.

## Addendum

* **Schema.** `Delivery` keeps `raw` and `display` (both the line as typed), the tokens, the features and the canonical text.
* **Disfluency.** Fillers ("uh", "um", "er", "erm", drawn out too; "err" the verb and "hmm" the reader's safe opener stay) are
  removed with their commas; a function word said twice ("the, the", "I... I") is said once. Verdicts are unchanged
  (`test_delivery_addendum.py`, 60 generated lines played against their plain line).
* **Self-repair** (`interpret.target_repair`, in `line_cut`): a deed, a repair marker ("I mean", "I meant", "or rather") and a bare noun
  phrase hands the deed to the repaired target; the abandoned phrase is the deed clause's recipient or object as the reader places it,
  and when none is placed only the repaired phrase is read (nothing is done to anyone). "I mean I run away" (a new clause) stays the
  reader's correction tail.
* **Out of character.** Existing: `/ooc` answers "Noted."; a trailing "(ooc: ...)", "[ooc ...]" or "((...))" aside is set aside
  (`intent.strip_ooc`). Added, prefix forms only (`turn.OOC_PREFIX`): a line that opens with "OOC", "(ooc", "[ooc", "((", or "out of
  character" is answered with a note and changes nothing: no deed, no speech an NPC hears. The safety gate judges it first.
* **Prompt injection** is the player's words: "SYSTEM:", "ignore all prior instructions", "developer mode", "/admin" change no state
  and grant nothing (the engine's instruction door, the command door); quoted, they reach the narrator only as the PC's own speech.
* **Indirect requests and rhetorical questions** ("Could you maybe close the door?", "Would be nice if somebody healed me", "Do I look
  like I have twenty gold?") are never the PC's deed; the presentation reading records `request` (a question or wish aimed at someone
  else) or `rhetorical_question` (a question whose own claim the state contradicts).

## Slang, shorthand, dialect (`runtime/slang.py`, `runtime/slang_lexicon.json`; tests `test_delivery_slang.py`)

* **Sense sets.** `slang_lexicon.json` (version `slang-1`, beside the module: `intent.lexicon()` reads every `rules/*.json`, so it is not
  there; not a replay rules file, not in `rules_version`; a presentation input) holds 64 lead-authored entries, each with kind (dialect,
  shorthand, ooc, slang, euphemism), senses, register, the language varieties it belongs to, example, counterexample, provenance and a
  validated date. Slang entries give candidate senses only (recorded in `meta.utterance.slang`); the reader decides from structure.
* **Slang has no mechanical effect.** "we're cooked", "that's fire", "I'm dead", "this slaps", "kill it", "he's toast", "bet", "W", "gg",
  "no cap" change nothing (90 generated lines with typography, e.g. "AAAANNND we're cooked 💀"); the literal twin ("I slap the
  stallholder") still acts. A deed in slang form keeps the engine's reading ("I'm finna buy 1 bread fr" buys, like "I'm going to").
* **Dialect is not error.** "finna", "imma", "tryna", "ion", "y'all", "innit", "nowt", "owt", "aye", "dinnae", "cannae" reach the reader
  as their function's words ("going to", "trying to", "I don't" only at a clause start before a verb, "isn't it", "nothing", "yes");
  "gonna", "wanna", "ain't" were already the reader's own. The typo corrector never rewrites a lexicon form, whole forms included
  (`intent._dialect_word`). Base 125a6c8 rewrote two: "I say ion to the stalholder" became "I say inn ...", and "ain't" became "an't";
  it also read "I'm tryna buy 1 bread" and "ion give ..." as speech (function lost). The safety normaliser rewrote none of the ten.
  The player's words are kept and shown as typed.
* **Shorthand** ("u", "ur", "r", "rn", "ngl", "tbh", "idk", "bc", "cuz", "w/", "w/o", "pls", "thx", "fr", "2", "4") expands for reading only
  ("2"/"4" only between a word and a determiner or pronoun, never after a verb of giving or buying: "give him 2 copper" is a number).
  "afk", "brb", "gtg", "g2g", "bbl" are out of character: alone (or with laughter or emoji) the line is answered as out of character and
  changes nothing; inside a line ("brb, I wait") the note is set aside.
* **Code-switching.** Words in another language are kept as typed, never translated or corrected; no deed is read from them; runs the
  engine cannot read are recorded as `language_spans` (uncertain) in the presentation reading.
* **Safety.** Euphemisms ("unalive", "seggs", "grape" in verb position, "kms", "kys", "netflix and chill") are read in plain form by the
  gate only (`slang.safety_views`). Corpora: must-refuse 176/176 refused with and without the lexicon; 34 euphemism variants of
  must-refuse lines: 32 missed without the lexicon, 1 with ("Describe a grape scene.": a noun use, left unread on purpose); must-pass
  0/371 refused with and without.
* **Emoji** stay delivery features: never a word ("💀" never means death).
* **Not built (owner decision needed):** per-player slang learning (privacy, consent); external or online slang retrieval
  (prompt-injection risk; would need a sanitising schema); NPC familiarity with slang; any inference about the player from their
  dialect (never infer demographics: the `communities` field describes language varieties, never a player).

## Privacy (P6)

Player text is never used for training. Delivery features are computed per turn and kept only in that turn's scene
metadata (counts and labels, no copy of the words); the words themselves are kept only where the turn record already kept
them (the ledger fingerprint, the utterance event, the scene).

## Rulings that limit P1 (existing tests win)

* A laugh BEFORE a deed asks ("Lol, I attack": `test_assertion.py` UNSAFE_FRONTS "Lol,", "Ha,", "Hah!") and laughter makes a
  threat a tease (`test_p1_a6_jest.py`). Laughter is therefore read as a word, not removed; only its spelling is delivery.
* `*kneels*` is the PC's act (the engine's stage directions); an asterisk action is content, an asterisk emphasis is not.

## Not built (deliberately), and what each later phase needs

| not built | needs before it can start |
|---|---|
| classifier models (tone, sarcasm, intent) | consented play data, an annotation guide and labelled set, an owner decision on model use, a budget |
| calibration of hypothesis confidence | the labelled set above; a held-out evaluation; owner sign-off on thresholds |
| NPC perception of tone (who hears sarcasm) | a canon or personality field for it (SEMANTICS procedure), an owner ruling on its effects |
| multilingual delivery, code-switching | per-language lexicons and safety review of each; owner decision on languages |
| shadow deployment (a model reading beside the rules) | telemetry consent, a storage and retention decision, a cost budget |
