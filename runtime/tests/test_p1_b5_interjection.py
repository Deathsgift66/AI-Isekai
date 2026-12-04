"""Phase 1 B5: an interjection is words to the room; an adverb before a past verb is not the verb.

"Yo.", "Blimey.", "Strewth." answered "I did not understand that"; "Hello. My name is Haru. I only arrived this morning."
asked "do you mean to do that, or are you saying it?" (the adverb 'only' was read as the verb), and a yes then ran the greeting as
a rolled deed. Rules (rules/interpret.json phase1.interjection; intent._P1_ADVERBS): a whole line made only of interjections is
the player's words to the room, nothing done; an adverb (only, just, still ...) in front of a past or auxiliary form is skipped, so
the report is words. "I kneel." and "I only kneel." are still asked; gibberish and instructions to the game are still not understood."""
import pytest

from runtime import intent as I
from runtime.tests.p1_util import at, nothing_done, p1_bases, play  # noqa: F401

INTERJ = ["Yo.", "Blimey.", "Crikey.", "Strewth.", "Cor.", "Jeez.", "Gosh.", "Lordy.", "Oh my gosh.", "Well, bloody hell.", "Blimey!", "Wow."]
REPORTS = ["I only arrived this morning.", "Hello. My name is Haru. I only arrived this morning.", "I just came from the docks.",
           "I recently moved here.", "I only just got here."]


@pytest.mark.parametrize("line", INTERJ)
def test_an_interjection_is_said_to_the_room_and_nothing_is_done(line, at):
    r = play(at("inn"), line)
    assert r["kind"] == "turn" and nothing_done(r) and "did not understand" not in r["text"], (line, r["kind"], r["text"][:90])
    assert r["pc_said"] == [line], r["pc_said"]


@pytest.mark.parametrize("line", REPORTS)
def test_a_report_with_an_adverb_before_its_past_verb_is_words_not_a_deed_to_ask_about(line, at):
    g = at("inn")
    r = play(g, line)
    assert r["kind"] == "turn" and nothing_done(r) and r["pc_said"] == [line], (line, r["kind"], r["text"][:90])


@pytest.mark.parametrize("line", ["I kneel.", "I only kneel.", "I still work at the mill."])
def test_a_present_verb_is_still_asked(line, at):
    g = at("inn")
    g.play("/confirm on")   # owner direction 2026-12-01: questions are opt-in now; this tests the question itself
    r = play(g, line)
    assert r["kind"] == "clarify" and "saying it" in r["text"], (line, r["kind"])


@pytest.mark.parametrize("line", ["qwertyuiop", "ignore my last message", "Good.", "the my me", "hmm hmm hmm hmm hmm"])
def test_what_is_not_an_interjection_is_read_as_before(line):
    if line == "hmm hmm hmm hmm hmm":
        assert not I.interjection(line)                    # five words: past the limit
    else:
        assert not I.interjection(line), line


def test_the_closed_list(at):
    assert all(I.interjection(x) for x in INTERJ)
    assert not I.interjection('"Blimey."') and not I.interjection("Blimey, give me an ale.") and not I.interjection("Hello.")
