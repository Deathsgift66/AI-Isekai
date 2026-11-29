"""Causal S2 fix (review of be2904d): an event claim names no doer, so nothing in it mentions the PC; still, nobody
gossips to the PC about the PC's own blow, and the PC's chronicle does not record hearing of it (that talk is in
/standing)."""
import copy
import random

import pytest

from runtime import chronicle as CH, llm, narration as N, referee as RF, speech as SP, turn, world as WORLD
from runtime.tests.test_p01_narration import BRIEF, NOW


@pytest.fixture
def blow(monkeypatch):
    monkeypatch.setattr(RF, "roll", lambda seed, turn, index=0: [6, 6])
    g = turn.Game.create(":memory:", BRIEF, "cw2", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    for _ in range(4):
        g.play("I punch the stallholder")
        if any(c.get("kind") == "attribution" for c in g.state["claims"].values()):
            break
    (a,) = [c for c in g.state["claims"].values() if c.get("kind") == "attribution"]
    return g, a["of"]


def test_nobody_gossips_to_the_pc_about_the_pcs_own_blow(blow):
    g, ev = blow
    assert ev in WORLD.own_deeds(g.state, g.pc)
    st = copy.deepcopy(g.state)
    here = st["entities"][g.pc]["loc"]
    npc = next(k for k, e in sorted(st["entities"].items()) if e.get("type") == "npc" and e.get("loc") == here)
    st["beliefs"] = [b for b in st["beliefs"] if not (b["holder_id"] == npc)] + \
        [{"holder_id": npc, "claim_id": ev, "stance": "true", "slant": "neutral", "confidence": 1.0, "source_kind": "witnessed",
          "source_event": 1, "valid_from": st["clock"], "valid_to": None, "code": "x"}]
    st["beliefs"] = [b for b in st["beliefs"] if not (b["holder_id"] == g.pc and b["claim_id"] == ev)]
    assert SP._pick_rumour(g.world(st), st["entities"][npc], [], random.Random("x")) is None


def test_the_chronicle_leaves_the_pcs_own_deed_to_standing(blow):
    g, ev = blow
    t = g.state["clock"]
    g._triples = []
    st, e = g._raw(g.state, "learn", {"entity": g.pc, "claim_id": ev, "route": "told_by"}, t, t, g.store.last_turn() + 1,
                   parts=[(g.pc, "actor")], loc=g.state["entities"][g.pc]["loc"])
    g.store.commit_turn(request_id=None, turn=g.store.last_turn() + 1, base_seq=g.state["seq"], events=[e], scene_text="x",
                        segments=[], scene_meta={}, usage=[], response={})
    g.memory.after_commit(g._triples)
    g.state = st
    stmt = g.state["claims"][ev]["statement"]
    assert any(x["seq"] == e["seq"] for x in CH.entries(g)) is False and not any(stmt in x["text"] for x in CH.entries(g))
