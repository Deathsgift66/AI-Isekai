"""Phase 1 C1: a refusal and a slang yes, in their own words, after an offer.

With a live offer, "I'll pass.", "I'd rather not.", "Nah, too steep." got an off-topic remark and "Go on then." was read as a
move ("You know of no such place"). Rules: rules/interpret.json phase1.refusal (a whole-line decline in its other words, never a
bare "No." and never "I'll pass the salt."); rules/interpret.json phase1.figure.dismissals (a bare "go on then" is words, never a move). The accept list itself is NOT widened:
AG-1's oracle (test_ag1_agreements) names the formulas that may bind an offer and slang agreement is not among them. The decline
lets the matter drop; nothing is bought on it, nobody's regard moves, and a later yes does not take the declined offer."""
import pytest

from runtime import interpret as IP
from runtime.tests.p1_util import at, nothing_done, p1_bases, play  # noqa: F401

DECLINES = ["I'll pass.", "I'd rather not.", "Not for me.", "I refuse.", "I decline.", "Nah, too steep.", "Not a chance, mate.",
            "No way, that's daylight robbery.", "Nah, I'm good.", "No, I don't want any.", "I've changed my mind about the ale.",
            "Hard pass.", "No, I won't pay that.", "Sorry, I'll pass."]
NOT_DECLINES = ["No.", "Nope.", "I'll pass the salt.", "I refuse to talk to you.", "No way!", "I'm good.", "I'm good at fighting.", "Pass the salt.",
                "Not for me to say.", "I'll pass out if I don't eat.", "Nah, I'm good at darts.", "I don't want any trouble with you, but I will fight."]
YES = ["Go on then.", "Go on.", "Sound.", "Righto.", "Sold.", "You're on.", "Why not.", "Go for it.", "That'll do.", "Sure thing.", "I'm game.",
       "Fair enough.", "Yes please.", "Aye, alright.", "Alright then."]      # the last three ARE listed assents (aye, alright, yes + please)


@pytest.mark.parametrize("line", DECLINES)
def test_a_decline_in_other_words_buys_nothing_moves_no_regard_and_lets_the_matter_drop(line):
    assert IP.refuses(line), line


@pytest.mark.parametrize("line", DECLINES[:8])
def test_the_offer_lapses_and_a_later_yes_does_not_take_it(line, at):
    g = at("inn", "I want to buy an ale.")
    r = play(g, line)
    assert nothing_done(r) and "transfer" not in r["kinds"] and "relate" not in r["kinds"], (line, r["kinds"], r["rel"])
    y = play(g, "Yes.")
    assert "transfer" not in y["kinds"] and not y["inv"], (line, y["text"])


@pytest.mark.parametrize("line", NOT_DECLINES)
def test_what_is_not_a_decline_is_not_read_as_one(line):
    assert not IP.refuses(line), line


@pytest.mark.parametrize("line", YES)
def test_a_slang_yes_binds_nothing_the_owners_assent_list_is_not_widened(line, at):
    """AG-1 (test_ag1_agreements): only the listed assent formulas may bind an offer; slang agreement is words. What C1 changes is
    that "Go on then." is no longer read as a MOVE ("You know of no such place from here"): it is the player's words."""
    g = at("inn", "I want to buy an ale.")
    r = play(g, line)
    if line.lower().startswith(("go on", "go for it")):
        assert not r["moved"] and "no such place" not in r["text"], (line, r["text"][:90])
    assert "transfer" not in r["kinds"] or line in ("Aye, alright.", "Alright then.", "Yes please."), (line, r["kinds"])


def test_go_on_to_a_place_is_still_a_move(at):
    r = play(at("inn"), "Go on to the market.")
    assert r["moved"]


@pytest.mark.parametrize("line", DECLINES)
def test_the_listener_lets_a_decline_drop(line):
    from runtime import willing as WILL
    assert WILL.repair(line) == ("drop", ""), line
    assert WILL.repair("I'll pass the salt.") is None
