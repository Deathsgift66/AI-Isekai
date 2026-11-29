"""conv2 F10: a memory the PC told is attributed to "you", never to the PC's own name.

Before: a hearsay answer whose teller is the PC named them by their real name (`_known_name` masks only NPCs). When the
PC had given the listener another name, or none, the line carried a name the listener never learned; the narration
validator rejected it (name_not_known) and the whole turn failed ("The narrator could not write that scene"). The
oracle is the turn result kind, the PC's real name against the rendered text, and the raw claim the PC told."""
import pytest

from runtime import llm, narration as N, project, security as SEC, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


@pytest.fixture(autouse=True)
def _no_rate_limit(monkeypatch):
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)


@pytest.mark.parametrize("seed", ["cv1", "cv2", "cv3"])
@pytest.mark.parametrize("ask", ['I ask {n}, "Is the north road safe?"', '"{n}, is the north road safe?"'])
def test_what_the_pc_said_comes_back_as_yours_and_the_turn_stands(seed, ask):
    g = turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    inn = next(i for i, e in g.state["entities"].items() if e.get("role") == "innkeeper")
    n = g.state["entities"][inn]["short"]
    real = g.state["entities"][g.pc]["name"].split()[0]
    g.play(f'"{n}, my name is Wren. I came in on the north road."')
    assert any(project._holds(g.state, inn, cid) is not None for cid, c in g.state["claims"].items() if "north road" in c["statement"])
    g.play("I wait for three hours.")
    seq0 = g.state["seq"]
    r = g.play(ask.format(n=n))
    assert r.kind == "turn" and g.state["seq"] > seq0
    body = r.text.split("\n\n", 1)[-1]
    assert real not in body.replace("Wren", "")
