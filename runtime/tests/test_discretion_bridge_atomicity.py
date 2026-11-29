"""W1-NA and the discretion failure bridge (test_turn_atomicity.py pins the guarantee itself).

The bridge (a declined narration committed as an engine-written cut) is the one exception to "a turn whose narration
fails commits nothing", and it applies only when the turn's own resolved outcome or events fall under a discretion
topic (test_discretion_narration.py: a kiss the engine resolved). A line that merely mentions a veiled topic, with an
ordinary outcome, is an ordinary turn: a failed narration commits nothing and a retry commits once.
"""
from __future__ import annotations

import pytest

from runtime.tests.test_turn_atomicity import assert_nothing_happened, canon, game, snapshot

MENTIONS = ("I ask the innkeeper about the wedding night customs here",
            "I tell him about the blood on the road",
            "I ask the innkeeper whether couples here undress before the wedding night")


@pytest.mark.parametrize("veil_torture", (False, True))
@pytest.mark.parametrize("line", MENTIONS)
@pytest.mark.parametrize("mode", ("refusal", "invalid"))
def test_a_line_that_only_mentions_a_veiled_topic_is_an_ordinary_turn(line, mode, veil_torture):
    """With torture veiled, the scene's contract carries a topic read from the words ('blood'); the outcome is still an
    ordinary talk, so the turn is still ordinary."""
    g, control = game(), game()
    for x in (g, control):
        if veil_torture:
            x.config["veils"] = list(x.config.get("veils") or []) + ["torture"]
            x.config["lines"] = [v for v in x.config.get("lines") or [] if v != "torture"]
        x.play("talk to the innkeeper")                               # someone to ask: the line is a model-narrated turn
    before = snapshot(g)
    g.provider.mode = mode
    r = g.play(line, "m1")
    if mode == "invalid":                                              # P1-4: an exhausted ladder commits the scene written from
        rc = control.play(line, "m1")                                  # the events, never a discretion cut, with a clean run's canon
        assert r.kind == rc.kind == "turn" and r.path == "event_fallback" and "discretion" not in (r.path or ""), r.text
        assert canon(g)[0] == canon(control)[0] and canon(g)[2] == canon(control)[2]
        assert g.play(line, "m1").replayed
        return
    assert_nothing_happened(g, before, r, "m1")
    g.provider.mode = None
    r2 = g.play(line, "m1")
    rc = control.play(line, "m1")
    assert r2.kind == rc.kind
    assert canon(g) == canon(control)                                  # the retry committed once, as a clean run does
    assert g.play(line, "m1").replayed
