"""conv2 F4: "What did I confess to you?" is a question about what the PC told the listener.

Before: no telling verb other than tell/say/mention was recognised, so the question fell through to role small talk
("you'd want someone other than the innkeeper for that") although the listener held the PC's words. The oracle is the
raw claim table (what the listener holds from the PC) and the committed speech plan."""
import json

import pytest

from runtime import llm, narration as N, project, security as SEC, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


@pytest.fixture(autouse=True)
def _no_rate_limit(monkeypatch):
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)


def game(seed):
    g = turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    E = g.state["entities"]
    inn = next(i for i, e in E.items() if e.get("role") == "innkeeper")
    other = next(p["id"] for p in g.world().present() if p["id"] != inn)
    return g, inn, other


def ask(g, who, q):
    r = g.play(f'I ask {g.state["entities"][who]["short"]}, "{q}"')
    m = g.store.recent_scenes(1)[0]["meta"]
    m = m if isinstance(m, dict) else json.loads(m)
    return r, next((b["speech"] for b in m["contract"]["beats"] if b.get("speech") and b["speech"].get("speaker") == who), {})


def held_from_pc(g, npc):
    return [c["statement"] for cid, c in g.state["claims"].items()
            if c.get("kind") == "pc_said" and c.get("by") == g.pc and project._holds(g.state, npc, cid) is not None]


@pytest.mark.parametrize("seed", ["cv1", "cv2", "cv3", "cv4"])
@pytest.mark.parametrize("q", ["What did I confess to you?", "What did I admit to you?", "Do you remember what I confessed?"])
def test_the_listener_recalls_what_the_pc_confided(seed, q):
    g, inn, _ = game(seed)
    g.play(f'I say to {g.state["entities"][inn]["short"]}, "Between us: I woke up by the millpond with no memory."')
    assert any("millpond" in s for s in held_from_pc(g, inn))          # stored, held by the hearer (raw state)
    g.play("I wait for three hours.")
    r, p = ask(g, inn, q)
    assert p.get("act") == "answer" and "millpond" in p.get("say", "")
    assert "millpond" in r.text.split("\n\n", 1)[-1].lower()


@pytest.mark.parametrize("seed", ["cv1", "cv2"])
def test_nothing_confided_nothing_invented(seed):
    g, inn, other = game(seed)
    r, p = ask(g, inn, "What did I confess to you?")
    assert held_from_pc(g, inn) == [] and p.get("act") == "dont_know"
    g.play(f'I say to {g.state["entities"][inn]["short"]}, "Between us: I woke up by the millpond."')
    r, p = ask(g, other, "What did I confess to you?")               # a bystander the PC did not tell
    assert held_from_pc(g, other) == [] and p.get("act") == "dont_know" and "millpond" not in p.get("say", "")


@pytest.mark.parametrize("seed", ["cv1", "cv2", "cv3"])
def test_the_confidence_is_found_among_other_tellings_long_after(seed):
    g, inn, _ = game(seed)
    n = g.state["entities"][inn]["short"]
    g.play(f'I say to {n}, "Between us: I woke up by the millpond with no memory."')
    for line in ("I keep bees on the hill above the mill.", "My sister's name is Juno.", "I am leaving for the coast at dawn.",
                 "The bridge to the east is out after the storm."):
        g.play("I wait for three hours.")
        g.play(f'I say to {n}, "{line}"')
    for _ in range(3):
        g.play("I wait for three hours.")
        g.play(f'I ask {n}, "Is the north road safe?"')
    for q in ("What did I confess to you?", "What did I own up to?", "Can you recall what I admitted?"):
        r, p = ask(g, inn, q)
        assert p.get("act") == "answer" and "millpond" in p.get("say", ""), q


@pytest.mark.parametrize("seed", ["cv1", "cv3"])
def test_the_confidence_wins_over_the_latest_thing_said(seed):
    g, inn, _ = game(seed)
    n = g.state["entities"][inn]["short"]
    g.play(f'"{n}, between us: I owe the moneylender twenty silver."')
    g.play("I wait for an hour.")
    g.play(f'"{n}, if the bread gets any harder we can build walls with it."')
    g.play("I wait for three hours.")
    r, p = ask(g, inn, "What did I confess to you?")
    assert p.get("act") == "answer" and "moneylender" in p.get("say", "")
