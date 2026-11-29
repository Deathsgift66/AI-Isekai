"""Phase 1 A2: the typo corrector never rewrites slang or profanity into a different word, and never flips polarity.

"I shank Bernar." was corrected to "I thank Bernar." (affection +1); "Shit, that's cold!" became "sit" and passed time;
"Hellfire" became "help fire". Rules (rules/interpret.json phase1.corrector): a word of slang, an oath or profanity is a
word; a known word is never "corrected" inside a split; a correction never changes the first letter, and makes a verb
of speech or gesture only from that verb's own letters; the PC's own bare words are said and shown as typed."""
import json
from pathlib import Path

import pytest

from runtime import intent as I
from runtime.contracts import IR
from runtime.tests.p1_util import at, nothing_done, p1_bases, play  # noqa: F401

REG = IR["phase1"]["corrector"]["words"]


def test_every_register_word_is_left_as_typed_in_any_frame():
    """Property: for every word in the register table, in four frames, the corrector returns the line unchanged."""
    bad = []
    for w in REG:
        for frame in ("I {} the innkeeper.", "{}, that's cold!", "{} off, I'm not buying.", "You {} old thing, give me the rope."):
            line = frame.format(w)
            if I.fix_typos(line) != line:
                bad.append((line, I.fix_typos(line)))
    assert not bad, bad[:10]


@pytest.mark.parametrize("line", ["I shank Bernar.", "Shit, that's cold!", "Shit off, I'm not buying.", "Crap, I forgot my pack.",
                                  "I whack the table.", "Hellfire and damnation!", "Shit. I'm a disaster.", "Bollocks to that, I wait here.",
                                  "I thonk the innkeeper.", "I tank the innkeeper.", "Blimey, look at the rope."])
def test_slang_and_near_words_are_never_rewritten(line):
    assert I.fix_typos(line) == line


@pytest.mark.parametrize("typed,fixed", [("I giv the innkeeper two coper", "I give the innkeeper two copper"), ("chek my invnetory", "check my inventory"),
                                         ("I goe to the vollcano", "I go to the vollcano"), ("I serch the crate", "I search the crate"),
                                         ("I atack the rat", "I attack the rat"), ("i break a leg off the tabel", "i break a leg off the table"),
                                         ("I thnak the innkeeper", "I thank the innkeeper"), ("I greeet the innkeeper", "I greet the innkeeper")])
def test_real_slips_of_the_pen_are_still_corrected(typed, fixed):
    assert I.fix_typos(typed) == fixed


def test_a_correction_never_changes_the_first_letter():
    for line in ["I shank the innkeeper.", "I dearch the crate.", "I kive the innkeeper 2 copper.", "I xearch the crate"]:
        out = I.fix_typos(line)
        for a, b in zip(line.split(), out.split()):
            assert a[0].lower() == b[0].lower(), (line, out)


def test_a_courtesy_verb_is_made_only_from_its_own_letters():
    assert I.fix_typos("I thnak the innkeeper") == "I thank the innkeeper"       # transposed
    assert I.fix_typos("I thamk the innkeeper") == "I thamk the innkeeper"       # a substitution is not enough
    assert I.fix_typos("I bwo to the innkeeper") == "I bow to the innkeeper"
    assert I.fix_typos("I bok to the innkeeper") == "I bok to the innkeeper"


def test_register_word_inflections_and_near_misses():
    assert I.register_word("shanks") and I.register_word("whacked") and I.register_word("Bollocks")
    assert I.register_word("shank") and I.register_word("blimey")
    assert not I.register_word("serch") and not I.register_word("tabel") and not I.register_word("goe")


@pytest.mark.parametrize("line", ["Shit, that's cold!", "Shit off, I'm not buying.", "Crap, I forgot my pack.", "Hellfire and damnation!",
                                  "Shit. I'm a disaster.", "Bugger, I dropped it.", "Whack, that hurt."])
def test_an_oath_passes_no_time_and_is_said_as_typed(line, at):
    r = play(at("inn"), line)
    assert nothing_done(r), (line, r["kinds"], r["clock"], r["rel"])
    assert r["pc_said"] and r["pc_said"][0].strip('"') == line, r["pc_said"]


def test_shank_is_not_thanks(at):
    g = at("inn")
    r = play(g, "I shank the innkeeper.")
    assert not r["rel"] and "thank" not in r["text"].lower(), (r["rel"], r["text"])


def test_a_typo_of_a_courtesy_still_thanks(at):
    r = play(at("inn"), "I thnak the innkeeper")
    assert any(d.get("affection") == 1 for d in r["rel"].values()), r["rel"]


def test_bare_words_with_a_slip_are_shown_as_typed(at):
    g = at("inn")
    r = play(g, "Teh rope lookd fine to me, innkeper.")
    assert r["pc_said"] and "Teh rope lookd fine" in r["pc_said"][0], r["pc_said"]


def test_a_place_that_does_not_exist_is_still_refused_with_the_verb_corrected(at):
    r = play(at("market"), "i goe to the vollcano.")
    assert nothing_done(r) and "no such place" in r["text"].lower(), r["text"]


def test_the_register_table_is_not_a_vocabulary_source():
    src = json.loads((Path(__file__).resolve().parents[2] / "rules" / "lexicon.json").read_text())["sources"]
    assert next(s for s in src if s["file"] == "interpret.json")["except"] == ["tidy", "phase1"]
    assert not I.known_word("shank") and not I.known_word("hellfire")
