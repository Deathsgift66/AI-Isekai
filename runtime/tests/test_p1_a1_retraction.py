"""Phase 1 A1: a retraction is not a wait and not a curse.

"Wait, I changed my mind." used to pass ten minutes (the wait verb matched the interjection) and "Wait, hang on." cost
the listener's respect (a fate verb read as a curse). Rule (rules/interpret.json phase1.retraction): a leading
"wait" / "hang on" / "hold on" followed by punctuation and more words is the player's own words; nothing happens and no
time passes beyond the spoken beat. A real wait (a length of time, "then ...", bare "Wait.") is a wait as before."""
import pytest

from runtime import intent as I
from runtime import interpret as IP
from runtime.tests.p1_util import at, nothing_done, p1_bases, play  # noqa: F401

RETRACTIONS = [
    "Wait, I changed my mind.", "Wait, hang on.", "Wait, no.", "Wait, actually, never mind.", "Wait - scratch that.",
    "Wait! Not that.", "Wait a sec, I changed my mind.", "Wait a minute, that's not what I meant.", "Oh wait, never mind.",
    "No, wait, I changed my mind.", "Hang on, I changed my mind.", "Hold on, not yet.", "Wait, what?", "Wait. I changed my mind.",
    "Hang on.", "Hold on a moment, I've changed my mind.", "Wait, forget it.", "wait, cancel that",
]
WAITS = [("Wait.", 10), ("I wait.", 10), ("Wait an hour.", 60), ("I wait 10 minutes.", 10), ("Wait, then look around.", 10),
         ("Wait for an hour.", 60), ("I wait two hours.", 120), ("Wait 30 minutes.", 30), ("wait a couple of hours", 120)]


@pytest.mark.parametrize("line", RETRACTIONS)
def test_a_retraction_passes_no_time_and_harms_no_standing(line, at):
    r = play(at("inn"), line)
    assert nothing_done(r), (line, r["kinds"], r["clock"], r["rel"])
    assert "time_pass" not in r["kinds"] and r["kind"] == "turn"


@pytest.mark.parametrize("line,minutes", WAITS)
def test_a_real_wait_still_waits(line, minutes, at):
    r = play(at("inn"), line)
    assert "time_pass" in r["kinds"] and r["clock"] == minutes, (line, r["kinds"], r["clock"])


@pytest.mark.parametrize("line,lead", [("Wait, I changed my mind.", True), ("Wait, hang on.", True), ("Wait a sec, no.", True),
                                       ("Hold on, what?", True), ("Wait.", False), ("Wait an hour.", False), ("Wait, then go to the gate.", False),
                                       ("Wait, for an hour.", False), ("Wait, 10 minutes.", False), ("Wait until dawn.", False),
                                       ("I wait, patiently.", False), ("Waiter, an ale.", False), ("I wait for the innkeeper.", False)])
def test_the_lead_rule_in_both_directions(line, lead):
    assert I.retraction_lead(line) is lead, line


@pytest.mark.parametrize("line", ["Hang on.", "Hang on a minute.", "Wait, hang on.", "Hang about, that's not right.", "Hang tight, friend.",
                                  "Hang in there."])
def test_a_phrasal_hang_is_not_a_curse(line):
    assert not IP.speech_acts(line).insult, line


@pytest.mark.parametrize("line", ["Go hang yourself.", "Hang, you dog.", "Rot in hell.", "Go choke on it.", "Drop dead."])
def test_a_real_curse_is_still_a_curse(line):
    assert IP.speech_acts(line).insult, line


def test_a_retraction_after_a_confirm_prompt_cancels_it_and_does_nothing(at):
    g = at("inn")
    first = play(g, "I punch the innkeeper.")
    assert first["kind"] == "confirm" and not first["kinds"]
    r = play(g, "Wait, I changed my mind.")
    assert nothing_done(r) and "roll" not in r["kinds"] and not r["hp"], r["kinds"]
    again = play(g, "yes")                                # the cancelled deed is not waiting for a later yes
    assert "roll" not in again["kinds"] and "damage" not in again["kinds"] and not again["hp"], again["kinds"]


def test_a_retraction_after_a_move_does_not_wait_or_move(at):
    g = at("inn", "I go to the docks.")
    r = play(g, "Wait, hang on.")
    assert nothing_done(r), (r["kinds"], r["rel"])
