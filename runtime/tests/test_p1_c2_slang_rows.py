"""Phase 1 C2: slang for looking and for sleeping, as lexicon rows (rules/interpret.json tidy.phrase_map; no code).

"I have a gander at the fire." was said as words and answered with an off-topic remark; "I crash here for the night." asked
"do you mean to do that?". The rows map the slang to the phrase the rules already read ("look at", "sleep here"). A line that
says the same words aloud, or asks someone, is still words."""
import pytest

from runtime import intent as I
from runtime.tests.p1_util import at, nothing_done, p1_bases, play  # noqa: F401

LOOK = ["I have a gander at the fire.", "Have a gander at the fire, mate.", "I take a gander at the settle.", "I have a butcher's at the room.",
        "I have a squint at the window.", "I take a peek at the innkeeper.", "I have a nosy at the bar."]


@pytest.mark.parametrize("line", LOOK)
def test_slang_for_looking_is_a_look(line, at):
    r = play(at("inn"), line)
    assert r["kind"] == "turn" and nothing_done(r) and r["clock"] == 0 and not r["pc_said"] and r["text"].startswith("You look at"), (line, r["text"][:80])


def test_slang_for_sleeping_is_a_sleep(at):
    r = play(at("inn"), "I crash here for the night.")
    assert "time_pass" in r["kinds"] and r["clock"] >= 300 and not r["pc_said"], (r["kinds"], r["clock"])


@pytest.mark.parametrize("line", ['I say "have a gander at the fire".', "Do you want to have a gander at my map?", "Why would I crash here?"])
def test_the_same_words_said_or_asked_are_still_words(line, at):
    r = play(at("inn"), line)
    assert not r["text"].startswith("You look at") and "time_pass" not in r["kinds"], (line, r["text"][:80])
