"""conv2 F7: a question typed without its question mark is a question, never the PC's assertion.

Before: "did u see who smashed the sluice gate" was staged as a `pc_said` claim the hearer held, and was later retold
about town as hearsay ("the stranger said: 'did u see ...'"). The oracle is the raw claim table and the hearer's
beliefs, never the interpreter's own reading."""
import pytest

from runtime import llm, narration as N, project, security as SEC, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


@pytest.fixture(autouse=True)
def _no_rate_limit(monkeypatch):
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)


def game(seed="f7a"):
    return turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


def told(g):
    return [c["statement"] for c in g.state["claims"].values() if c.get("kind") == "pc_said" and c.get("by") == g.pc]


def held_by_anyone(g):
    return [(n, cid) for cid, c in g.state["claims"].items() if c.get("kind") == "pc_said"
            for n, e in g.state["entities"].items() if e.get("type") == "npc" and project._holds(g.state, n, cid) is not None]


@pytest.mark.parametrize("words", ["did u see who smashed the sluice gate", "so who wrecked the gate at the mill pond",
                                   "Gan, did you hear the bell last night", "where did the porter go",
                                   "how much is a room", "is the north road safe", "Innkeeper, did u see who smashed the sluice gate",
                                   "Friend, so who wrecked the gate at the mill pond", "the sluice. what do you know",
                                   "The sluice gate. Who did it?"])
def test_an_unmarked_question_stages_no_telling(words):
    g = game()
    g.play('talk to the innkeeper')
    g.play(f'"{words}"')
    assert told(g) == [] and held_by_anyone(g) == []


@pytest.mark.parametrize("words", ["I saw a fox by the millpond.", "the bridge is out after the storm",
                                   "My sister Juno blows glass in the capital.", "I keep bees on the hill above the mill"])
def test_plain_assertions_are_still_the_pcs_word(words):
    g = game("f7b")
    g.play('talk to the innkeeper')
    g.play(f'"{words}"')
    assert len(told(g)) == 1
    inn = next(n for n, e in g.state["entities"].items() if e.get("role") == "innkeeper")
    assert any(n == inn for n, _ in held_by_anyone(g))
