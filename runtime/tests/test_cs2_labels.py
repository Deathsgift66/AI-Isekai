"""Causal S2, item 2: epistemic labels (factual, alleged, mistaken, speculative) are derived from truth, route and
confidence when talk is read, never stored. /standing marks talk about the PC as the PC reads it (unconfirmed, or untrue
when it is not what they did); a speaker passes talk on as they hold it (seen, heard, or only suspected)."""
import copy

import pytest

from runtime import consequence as CQ, llm, narration as N, speech as SP, turn, world as WORLD
from runtime.tests.test_p01_narration import BRIEF, NOW


def test_labels_are_derived_from_truth_route_and_confidence():
    true, false = {"truth": "true"}, {"truth": "false"}
    assert CQ.label(true, "witnessed", 1.0) == "factual"
    assert CQ.label(true, "told_by:NPC-000001", 0.8) == "alleged"
    assert CQ.label(true, "rumor") == "alleged"
    assert CQ.label(true, "inferred", 0.6) == "speculative"
    assert CQ.label(true, "told_by:NPC-000001", 0.3) == "speculative"
    assert CQ.label(false, "witnessed", 1.0) == "factual"                  # the holder cannot tell it is false
    assert CQ.label(false, "rumor", knows_truth=True) == "mistaken"         # the one it is about can


@pytest.fixture(scope="module")
def g():
    g = turn.Game.create(":memory:", BRIEF, "cs2lbl", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    return g


def plant(g, st, cid, truth, holder=None, route="witnessed", confidence=None, rumor=True, about=None):
    t = st["clock"]
    here = st["entities"][g.pc]["loc"]
    st, _ = g._raw(st, "claim", {"id": cid, "statement": f"talk {cid}", "truth": truth, "sensitivity": "local", "about": about or g.pc,
                                 "kind": "incident", "deed": "damage", "origin": {"place": here, "t": t}}, t, t, 99)
    if holder:
        p = {"entity": holder, "claim_id": cid, "route": route} | ({"confidence": confidence} if confidence is not None else {})
        st, _ = g._raw(st, "learn", p, t, t, 99, parts=[(holder, "actor")])
    if rumor:
        st, _ = g._raw(st, "rumor", {"claim_id": cid, "place": WORLD._settlement(g.region, here), "hops": 0}, t, t, 99, vis="public")
    return st


def test_standing_marks_untrue_talk_about_the_pc(g):
    st = plant(g, copy.deepcopy(g.state), "CLM-990001", "true")
    st = plant(g, st, "CLM-990002", "false")
    lines = CQ.talk_here(st, g.region, g.pc, st["entities"][g.pc]["loc"], 5)
    assert "talk CLM-990001 (unconfirmed)" in lines and "talk CLM-990002 (untrue)" in lines


@pytest.mark.parametrize("route,confidence,lead", [("witnessed", None, "tells what they saw themself"),
                                                   ("told_by", None, "passes on what they have heard"),
                                                   ("inferred", 0.6, "passes on a suspicion")])
def test_a_speaker_passes_talk_on_as_they_hold_it(g, route, confidence, lead):
    st = copy.deepcopy(g.state)
    here = st["entities"][g.pc]["loc"]
    npc = next(k for k, e in sorted(st["entities"].items()) if e.get("type") == "npc" and e.get("loc") == here)
    other = next(k for k, e in sorted(st["entities"].items()) if e.get("type") == "npc" and k != npc)
    st = plant(g, st, "CLM-990003", "true", holder=npc, route=route, confidence=confidence, rumor=False, about=other)
    import random
    act, say, claims = SP._subject_answer(g.world(st), st["entities"][npc], "rumour", "any news?", [], {}, False,
                                          random.Random("x"), "", "")
    assert act == "share_rumour" and claims == ["CLM-990003"] and say.startswith(lead + ":")
