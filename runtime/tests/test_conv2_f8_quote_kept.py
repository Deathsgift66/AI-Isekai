"""conv2 F8: the PC's own quoted words come back as said.

Before: `_the_pc` replaced the listener's label for the PC (their name, once learned) everywhere in a memory brief,
inside the PC's quoted words too, so 'My name is <name>.' came back as "the stranger said: 'My name is you.'". The
oracle is the raw claim's statement (the words as said) against the rendered line."""
import re

import pytest

from runtime import llm, narration as N, security as SEC, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


@pytest.fixture(autouse=True)
def _no_rate_limit(monkeypatch):
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)


@pytest.mark.parametrize("seed", ["cv1", "cv2", "cv3"])
@pytest.mark.parametrize("q", ["Do you remember what I told you yesterday?", "What did I tell you?"])
def test_a_quoted_self_introduction_is_recalled_verbatim(seed, q):
    g = turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    pc = g.state["entities"][g.pc]
    me = pc.get("short") or pc["name"].split()[0]
    inn = next(i for i, e in g.state["entities"].items() if e.get("role") == "innkeeper")
    n = g.state["entities"][inn]["short"]
    g.play(f'I ask {n}, "What is your name?"')
    g.play(f'I say to {n}, "My name is {me}."')
    st = [c["statement"] for c in g.state["claims"].values() if c.get("kind") == "pc_said"]
    assert any(f"My name is {me}." in s for s in st)                    # raw state: the words as said
    g.play("I wait for three hours.")
    body = g.play(f'I ask {n}, "{q}"').text.split("\n\n", 1)[-1]
    # conv3 phase 3 reports the PC's words back ("You told me your name is Wren"): the oracle is the name kept, not swapped
    assert re.search(rf"\b(?:[Mm]y|[Yy]our) name is {re.escape(me)}\b", body) and not re.search(r"name is (?:you|me)\b", body), body
