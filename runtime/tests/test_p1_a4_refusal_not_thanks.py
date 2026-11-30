"""Phase 1 A4: a refusal is not thanks.

"No thanks." raised the listener's affection (+1: the word "thanks" made it the canon act `thanks`) and was answered
"any time". Rule: no / nah / nope before thanks / thank you / ta is a decline: the act `refuse`, a plain statement in
canon (rules/interpret.json phase1.refusal, rules/speech.json player_acts.thanks negation guard). Nobody's regard
moves, nothing is accepted, and the offer it declines is not there for a later yes. Real thanks still thank."""
import pytest

from runtime import interpret as IP
from runtime import speech as SP
from runtime.tests.p1_util import at, nothing_done, p1_bases, play  # noqa: F401

DECLINES = ["No thanks.", "No, thank you.", "No thanks, too dear.", "Nah, thanks.", "No thank you, I've eaten.", "Nope, thanks.",
            "Oh, no thanks.", "no thanks", "No, ta.", "Nah, cheers.", "No thanks, not today."]
THANKS = ["Thank you, innkeeper.", "Thanks, innkeeper.", "I thank the innkeeper.", "Many thanks, innkeeper.", "Cheers, innkeeper.",
          "Thank you kindly, innkeeper."]


@pytest.mark.parametrize("line", DECLINES)
def test_a_decline_moves_no_ones_regard(line, at):
    g = at("inn", "How much for a room for the night?")
    r = play(g, line)
    assert nothing_done(r) and "relate" not in r["kinds"], (line, r["kinds"], r["rel"])
    assert "any time" not in r["text"].lower() and "welcome" not in r["text"].lower(), r["text"]


@pytest.mark.parametrize("line", THANKS)
def test_real_thanks_still_thank(line, at):
    r = play(at("inn"), line)
    assert any(d.get("affection") == 1 for d in r["rel"].values()), (line, r["rel"], r["text"][:100])


@pytest.mark.parametrize("line", DECLINES)
def test_the_reading_is_a_refusal_and_never_thanks(line):
    assert IP.refuses(line), line
    assert SP.classify_conf(line)[0] != "thanks", line


@pytest.mark.parametrize("line", ["Thanks.", "Thank you.", "No thanks to you, I found it myself.", "No, thanks for asking though.",
                                  "Thanks, but no.", "No. Thanks.", "I have no thanks to give.", "Not bad, thanks.", "No one thanks a tax man.",
                                  "I can't thank you enough.", "Know that you have my thanks."])
def test_near_misses_are_not_the_plain_decline(line):
    assert not IP.refuses(line), line


@pytest.mark.parametrize("line", ["Thanks.", "Thank you.", "Not bad, thanks.", "Many thanks.", "I can't thank you enough."])
def test_thanks_without_a_no_are_still_read_as_thanks(line):
    assert SP.classify_conf(line)[0] == "thanks", line


def test_a_declined_offer_is_not_taken_by_a_later_yes(at):
    g = at("inn")
    quote = play(g, "Sell me an ale.")
    assert "copper" in quote["text"] and not quote["inv"]
    no = play(g, "No thanks.")
    assert nothing_done(no) and not no["inv"]
    yes = play(g, "yes")
    assert "transfer" not in yes["kinds"] and not yes["inv"], yes["kinds"]


def test_without_the_decline_the_same_yes_buys(at):
    g = at("inn")
    play(g, "Sell me an ale.")
    yes = play(g, "yes")
    assert "transfer" in yes["kinds"] and yes["inv"], yes["kinds"]


def test_the_interpretation_carries_refuse_and_accepts_nothing(at):
    g = at("inn", "Sell me an ale.")
    it = IP.interpret(g, "No thanks.")
    assert [a.act for a in it.acts] == ["refuse"] and it.accepts is None and not it.authorised
    assert IP.canon_act(it) == "statement"
