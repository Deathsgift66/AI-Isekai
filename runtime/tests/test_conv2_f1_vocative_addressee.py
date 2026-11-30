"""conv2 F1 (A5-01, A2-08): a vocative inside the quoted words names the listener.

Before: '"Res, I saw a fox."' with the innkeeper and the beggar Res present went to the room (the innkeeper answered
"Res Thanton is right here."), and a partner always won over an explicit name. The oracle is the committed utterance
event's listener and the hearer's raw beliefs, not the parser."""
import pytest

from runtime import llm, narration as N, project, security as SEC, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


@pytest.fixture(autouse=True)
def _no_rate_limit(monkeypatch):
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)


def game(seed="cv1"):
    g = turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    E = g.state["entities"]
    inn = next(i for i, e in E.items() if e.get("role") == "innkeeper")
    other = next(p["id"] for p in g.world().present() if p["id"] != inn)
    return g, inn, other


def short(g, eid):
    e = g.state["entities"][eid]
    return e.get("short") or e["name"].split()[0]


def listeners(g, seq0):
    return [e["payload"]["listener"] for e in g.store.events(seq0 + 1) if e["kind"] == "utterance" and e["payload"]["speaker"] == g.pc]


def say(g, line):
    seq0 = g.state["seq"]
    r = g.play(line)
    return r, listeners(g, seq0)


@pytest.mark.parametrize("seed", ["cv1", "cv2", "cv3", "cv4"])
@pytest.mark.parametrize("form", ["{n}, I saw a fox by the millpond.", "I saw a fox by the millpond, {n}.",
                                  "Oh, {n}, have you seen my scarf anywhere?", "Have you seen my scarf anywhere, {n}?",
                                  "{n}! My brother works the ferry at the quay."])
def test_the_named_person_hears_it_never_yet_introduced(seed, form):
    g, inn, other = game(seed)
    r, lis = say(g, '"' + form.format(n=short(g, other)) + '"')
    assert r.kind == "turn" and lis == [other]


@pytest.mark.parametrize("seed", ["cv1", "cv3"])
def test_an_explicit_name_beats_the_conversation_partner(seed):
    g, inn, other = game(seed)
    say(g, "talk to the innkeeper")
    r, lis = say(g, f'"{short(g, other)}, my sister is called Juno."')
    assert lis == [other]
    held = [cid for cid, c in g.state["claims"].items() if c.get("kind") == "pc_said" and "Juno" in c["statement"]]
    assert held and project._holds(g.state, other, held[0]) is not None and project._holds(g.state, inn, held[0]) is None
    r, lis = say(g, '"And the bread here is good."')          # the talk now goes on with the person addressed
    assert lis == [other]


@pytest.mark.parametrize("line", ['"I saw {n}, the {r}, by the well today."', '"Well, I saw a fox by the millpond."',
                                  '"Thanks, love."'])
def test_a_mention_or_interjection_is_not_an_address(line):
    g, inn, other = game("cv1")
    say(g, "talk to the innkeeper")
    r, lis = say(g, line.format(n=short(g, other), r=g.state["entities"][other]["role"]))
    assert r.kind == "turn" and lis == [inn]


def test_plain_lines_and_ask_frames_still_route_without_asking():
    g, inn, other = game("cv2")
    r, lis = say(g, f'I ask {short(g, inn)}, "What is your name?"')
    assert r.kind == "turn" and lis == [inn]
    r, lis = say(g, '"Is the north road safe?"')               # the partner, as before
    assert r.kind == "turn" and lis == [inn]
    r, lis = say(g, f'I say to the {g.state["entities"][other]["role"]}, "Good day."')
    assert r.kind == "turn" and lis == [other]
