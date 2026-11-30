"""Phase 1 A5: banter is not punished.

"You old bastard, good to see you!" cost a friend's respect; "You cheeky git, pour me one." cost a stranger's respect and
raised resentment. Rule (rules/interpret.json phase1.banter): the warmth of the whole line and the bond outrank the
polarity of one word. A name called with a warm modifier in the epithet, or with something warm said in the same
breath, is a tease; between friends a swear-word epithet accuses of no vice. A vice modifier, a harsh modifier, a
threat, or a hostile listener keeps it the insult it was (test_p1_controls pins forty hostile lines to the base)."""
import pytest

from runtime import interpret as IP
from runtime.tests.p1_util import at, p1_bases, play  # noqa: F401

BANTER = ["You old bastard, good to see you!", "You cheeky git, pour me one.", "You sly dog, you.", "You magnificent bastard!",
          "You daft cow, you've outdone yourself.", "Shut up, you twat, I'm buying the next round.", "Go on, ya soft bastard.",
          "You ugly bastard, I missed you.", "Sod off, you old git, you know I love you.", "You wretched, wonderful bastard.",
          "Hello, you horrible man.", "Stop it, you bastard, you'll make me cry.", "u daft bastard, missed u", "You lucky devil.",
          "You silly old goat, come here.", "Well done, you mad bastard."]
INSULTS = ["You bastard.", "You thieving bastard!", "You stupid oaf.", "You stupid old fool.", "You lying old bastard, good to see you.",
           "You filthy swine.", "You are a worthless lying cheat.", "You useless lump.", "You coward.", "You worthless old fool."]


@pytest.mark.parametrize("line", BANTER)
def test_banter_costs_no_standing(line, at):
    r = play(at("docks"), line)
    lost = {k: d for k, d in r["rel"].items() if d.get("respect", 0) < 0 or d.get("resentment", 0) > 0 or d.get("affection", 0) < 0
            or d.get("trust", 0) < 0 or d.get("fear", 0) > 0}
    assert not lost and r["kind"] == "turn", (line, r["rel"], r["text"][:100])


@pytest.mark.parametrize("line", INSULTS)
def test_a_real_insult_still_costs(line, at):
    r = play(at("docks"), line)
    assert any(d.get("respect", 0) < 0 for d in r["rel"].values()), (line, r["rel"])


@pytest.mark.parametrize("line", BANTER)
def test_the_reading_is_not_an_insult(line):
    sa = IP.speech_acts(line)
    assert not sa.insult and not sa.threat, (line, sa.why)


@pytest.mark.parametrize("line", INSULTS + ["You old fool, I'll kill you.", "You cheeky git, I'll break your legs."])
def test_harsh_or_threatening_lines_are_not_teases(line):
    sa = IP.speech_acts(line)
    assert (sa.insult or sa.threat) and not sa.tease, (line, sa.why)


def test_a_vice_modifier_vetoes_warmth_and_a_bare_epithet_is_not_warm():
    assert IP.speech_acts("You lying old bastard, good to see you.").insult
    assert IP.speech_acts("You bastard.").insult and not IP.speech_acts("You bastard.").contempt
    assert IP.speech_acts("You thieving bastard!").contempt and IP.speech_acts("You liar.").contempt


def test_a_tease_at_a_hostile_listener_is_still_an_insult(at):
    g = at("docks")
    for _ in range(2):
        play(g, "You filthy swine.")                      # earn a grudge the honest way
    r = play(g, "You old bastard, good to see you!")
    assert any(d.get("respect", 0) < 0 or d.get("resentment", 0) > 0 for d in r["rel"].values()), r["rel"]
