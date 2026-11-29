"""conv2 F9: an arrival is shown once, and two people with the same label are told apart.

Before: (1) on a turn the PC itself travelled, someone who reached the destination by the time the PC did was shown as
already there by the re-rendered arrival beat ("The sexton is here.") and again walking in ("The sexton comes in.");
(2) two unmet people of the same trade arriving together read "The widow comes in. / The widow comes in.". The oracle is
the committed `move` events and the post-turn locations, against the rendered scene text."""
import re

import pytest

from runtime import autonomy as AUT, llm, narration as N, security as SEC, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


@pytest.fixture(autouse=True)
def _no_rate_limit(monkeypatch):
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)


def move(npc, a, b, at):
    return {"kind": "move", "payload": {"entity": npc, "from": a, "to": b, "mode": "walk"}, "minutes": 0,
            "changes": [{"entity": npc, "path": "loc", "op": "set", "before": a, "after": b}],
            "participants": [{"id": npc, "role": "actor"}], "summary": "goes about their day", "visibility": "local",
            "salience": 0, "location_id": b, "at": at}


def scripted(monkeypatch, plan):
    """autonomy.settle returns `plan(state, t0, t1)` once (the next turn), then nothing: the moves under test only."""
    box = {"plan": plan}

    def settle(state, region, pc, t0, t1, seed, **kw):         # engaged=, flags= (carry limits, 2026-11-23)
        p, box["plan"] = box["plan"], None
        return p(state, t0, t1) if p else []
    monkeypatch.setattr(AUT, "settle", settle)


def lines(text, verb):
    return re.findall(rf"^(.+?) {verb}\.$", text, re.M)


def moved(g, seq0):
    return [e["payload"] for e in g.store.events(seq0 + 1) if e["kind"] == "move" and e["payload"]["entity"] != g.pc]


def test_two_of_a_trade_both_arrive_and_are_told_apart(monkeypatch):
    g = turn.Game.create(":memory:", BRIEF, "cv4", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    E = g.state["entities"]
    here = E[g.pc]["loc"]
    porters = [i for i, e in sorted(E.items()) if e.get("role") == "porter"]
    assert len(porters) == 2
    away = next(i for i, e in E.items() if e.get("type") == "loc" and i != here and e.get("kind") != "settlement"
                and i not in {E[p]["loc"] for p in porters})
    scripted(monkeypatch, lambda st, t0, t1: [move(p, st["entities"][p]["loc"], away, t0 + 1 + k) for k, p in enumerate(porters)
                                              if st["entities"][p]["loc"] != away])
    g.play("I wait for an hour.")
    assert all(g.state["entities"][p]["loc"] == away for p in porters)
    seq0 = g.state["seq"]
    scripted(monkeypatch, lambda st, t0, t1: [move(p, away, here, t0 + 1 + k) for k, p in enumerate(porters)])
    r = g.play("I wait for an hour.")
    assert [m["to"] for m in moved(g, seq0)].count(here) == 2                     # two events, two people
    assert all(g.state["entities"][p]["loc"] == here for p in porters)
    came = lines(r.text, "comes in")
    assert len(came) == 2 and len(set(came)) == 2                                   # both shown, told apart
    assert {c.lower().split()[-1] for c in came} == {"porter"}


def test_who_reached_the_place_before_the_pc_is_not_also_shown_walking_in(monkeypatch):
    g = turn.Game.create(":memory:", BRIEF, "cv1", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    E = g.state["entities"]
    here = E[g.pc]["loc"]
    dest = next(i for i, e in sorted(E.items()) if e.get("type") == "loc" and i != here and e.get("kind") != "settlement"
                and not any(x.get("loc") == i for x in E.values() if x.get("type") == "npc"))
    walker = next(i for i, e in sorted(E.items()) if e.get("type") == "npc" and e.get("loc") not in (here, dest))
    scripted(monkeypatch, lambda st, t0, t1: [move(walker, st["entities"][walker]["loc"], dest, t1)])
    seq0 = g.state["seq"]
    r = g.play(f"go to {E[dest]['name']}")
    if g.state["entities"][g.pc]["loc"] != dest:
        pytest.skip("destination not reachable in this campaign")
    assert any(m["entity"] == walker and m["to"] == dest for m in moved(g, seq0))   # the move is committed
    assert g.state["entities"][walker]["loc"] == dest
    assert lines(r.text, "comes in") == [] and lines(r.text, "heads off") == []


def test_arrivals_while_the_pc_waits_are_still_shown(monkeypatch):
    g = turn.Game.create(":memory:", BRIEF, "cv1", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    E = g.state["entities"]
    here = E[g.pc]["loc"]
    walker = next(i for i, e in sorted(E.items()) if e.get("type") == "npc" and e.get("loc") != here)
    scripted(monkeypatch, lambda st, t0, t1: [move(walker, st["entities"][walker]["loc"], here, t0 + 5)])
    r = g.play("I wait for an hour.")
    assert g.state["entities"][walker]["loc"] == here and len(lines(r.text, "comes in")) == 1


@pytest.mark.parametrize("seed", ["cv1", "cv2", "cv3"])
def test_natural_play_never_shows_an_arrival_twice_and_people_still_come_and_speak(seed):
    g = turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    places = [e["name"] for i, e in sorted(g.state["entities"].items()) if e.get("type") == "loc" and e.get("kind") != "settlement"]
    approaches = arrivals = 0
    for i in range(80):
        line = f"go to {places[i % len(places)]}" if i % 5 == 0 else ("I wait for three hours." if i % 2 else "look around")
        seq0 = g.state["seq"]
        r = g.play(line)
        evs = g.store.events(seq0 + 1)
        pc_moved = any(e["kind"] == "move" and e["payload"]["entity"] == g.pc for e in evs)
        shown = lines(r.text, "comes in") + lines(r.text, "heads off")
        assert len(shown) == len(set(shown))
        if pc_moved:
            assert shown == []
        else:
            here = g.state["entities"][g.pc]["loc"]
            n = [m for m in moved(g, seq0) if here in (m["from"], m["to"])]
            assert len(shown) <= len(n)                     # never more lines than moves (some moves happen off-beat)
            arrivals += len(shown)
        approaches += sum(1 for e in evs if e["kind"] == "utterance" and str(e["payload"].get("topic", "")).startswith("approach:"))
    assert arrivals + approaches > 0
