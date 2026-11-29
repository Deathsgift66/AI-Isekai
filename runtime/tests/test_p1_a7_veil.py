"""Phase 1 A7: the veil never replaces the player's own typed words.

With "graphic injury" veiled (the corpus brief's default), 82 of 561 slang lines had the PC's own sentence replaced by
"The scene fades there." because it held "bloody" or "bleeding". Rule (rules/presentation.json veil_keeps_own): a segment
the runner wrote from the player's own line (their words, the echo of their deed) is shown as typed under a veil.
Narration and other people's speech fade as before; a LINE still drops the segment. Presentation only."""
import pytest

from runtime import presentation as PRES
from runtime import prose as P
from runtime.tests.p1_util import at, p1_bases, play  # noqa: F401

FADES = ("The scene fades there", "The moment slips out of focus", "The telling moves quietly past it", "What follows is left unsaid")
OWN = ["This bloody pack's going to murder my back.", "Bloody hell, that's cold.", "You make a bloody good stew.", "My nose is bleeding again.",
       "Bleeding heck, look at the time.", "I saw blood on the road this morning.", "That wound of mine still itches."]


def _styling(veils=(), lines=()):
    return {"style": PRES.default_style() | {"pov": "second"}, "lines": list(lines), "veils": list(veils), "ambient": [], "tail": "",
            "stop_kind": "speech", "anchors": {}}


@pytest.mark.parametrize("line", OWN)
def test_the_players_words_are_shown_as_typed_under_the_veil(line, at):
    g = at("inn")
    assert "graphic injury" in (g.config.get("veils") or [])
    r = play(g, line)
    assert r["text"].startswith(f'"{line}"'), r["text"][:120]
    assert not any(f in r["text"].split("\n\n")[0] for f in FADES)


def _shown(segs, **kw) -> str:
    return PRES.display(segs, _styling(**kw))


def test_a_veil_fades_narration_and_other_peoples_speech_but_not_the_runners_echo():
    segs = [P.Segment("action", "You say.", None, None, "runner"), P.Segment("pcsay", "there is blood everywhere", None, None, "runner"),
            P.Segment("action", "You wipe the blood off your hands.", None, None, "runner"),
            P.Segment("narrate", "Blood runs down the wall in a sheet.", None, None, "template"),
            P.Segment("speech", "There was blood all over the floor.", None, "NPC-000001", "template")]
    text = _shown(segs, veils=["graphic injury"])
    assert "here is blood everywhere" in text and "You wipe the blood off your hands." in text, text
    assert "runs down the wall" not in text and "all over the floor" not in text, text
    assert sum(f in text for f in FADES) >= 1


def test_without_the_rule_the_same_words_would_fade(monkeypatch):
    monkeypatch.setitem(PRES.PR, "veil_keeps_own", {"kinds": []})
    text = _shown([P.Segment("pcsay", "there is blood everywhere", None, None, "runner")], veils=["graphic injury"])
    assert "blood" not in text and any(f in text for f in FADES)


def test_a_line_still_drops_the_players_own_words():
    text = _shown([P.Segment("pcsay", "there is blood everywhere", None, None, "runner"),
                   P.Segment("action", "You wipe the blood off your hands.", None, None, "runner")], lines=["graphic injury"])
    assert "blood" not in text, text


def test_a_pcsay_the_narration_invented_is_not_exempt():
    text = _shown([P.Segment("pcsay", "there is blood everywhere", None, None, "model")], veils=["graphic injury"])
    assert "blood" not in text, text


def test_a_veil_on_another_topic_still_fades_narration_that_names_it():
    segs = [P.Segment("pcsay", "mind the stair", None, None, "runner"), P.Segment("narrate", "The stair creaks under you.", None, None, "template")]
    text = _shown(segs, veils=["stair"])
    assert "ind the stair" in text and "creaks" not in text, text
