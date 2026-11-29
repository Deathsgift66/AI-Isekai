"""Causal S2, item 1: an event is split from its attribution. A witnessed crime becomes an event claim (kind incident,
about the victim, no doer) held by all who saw it, and an attribution claim (kind attribution, `of` the event, `by` a
holder, about the doer, truth from canon), never `derived_from` (that would supersede the event). Knowing what happened
is not knowing who did it."""
import copy

import pytest

from runtime import consequence as CQ, llm, narration as N, referee as RF, turn, watch as W, world as WORLD
from runtime.tests.test_p01_narration import BRIEF, NOW


@pytest.fixture
def blow(monkeypatch):
    monkeypatch.setattr(RF, "roll", lambda seed, turn, index=0: [6, 6])
    g = turn.Game.create(":memory:", BRIEF, "cw2", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    for _ in range(4):
        g.play("I punch the stallholder")
        if any(c.get("kind") == "attribution" or (c.get("deed") == "damage" and c.get("about") == g.pc) for c in g.state["claims"].values()):
            break
    return g


def holders(g, cid):
    return {b["holder_id"] for b in g.state["beliefs"] if b["claim_id"] == cid and b["valid_to"] is None}


def test_a_witnessed_blow_is_an_event_and_an_attribution(blow):
    g = blow
    (aid, a), = [(k, c) for k, c in g.state["claims"].items() if c.get("kind") == "attribution"]
    ev = g.state["claims"][a["of"]]
    victim = a["ids"]["target"]
    assert ev["kind"] == "incident" and ev["about"] == victim and ev["ids"] == {"target": victim} and WORLD.is_event_claim(ev)
    assert WORLD.event_deed(ev) == "damage" and g.state["entities"][g.pc]["name"] not in ev["statement"]
    assert "actor" not in ev["ids"] and not ev.get("derived_from") and not a.get("derived_from")
    assert a["about"] == g.pc and a["deed"] == "damage" and a["truth"] == "true" and a["ids"]["actor"] == g.pc
    assert a["by"] in holders(g, a["of"]) and holders(g, aid) <= holders(g, a["of"])
    assert a.get("event") == ev.get("event") is not None


def test_knowing_the_event_is_not_knowing_who(blow):
    g = blow
    (a,) = [c for c in g.state["claims"].values() if c.get("kind") == "attribution"]
    st = copy.deepcopy(g.state)
    town = WORLD._settlement(g.region, st["entities"][g.pc]["loc"])
    other = next(k for k, e in sorted(st["entities"].items()) if e.get("type") == "npc" and k not in holders(g, a["of"])
                 and not W.is_watch(e) and WORLD._settlement(g.region, e.get("home_loc") or "") == town)
    st.setdefault("names_known", {}).setdefault(other, []).append(g.pc)    # they even know the PC
    t = st["clock"]
    st, _ = g._raw(st, "learn", {"entity": other, "claim_id": a["of"], "route": "told_by"}, t, t, 99, parts=[(other, "actor")])
    assert CQ.reputation(st, g.region, other, g.pc, t)[0] == 0              # heard that the stallholder was struck, not by whom
    ms = W.members(st, g.region, town)
    st, _ = g._raw(st, "learn", {"entity": ms[0], "claim_id": a["of"], "route": "told_by"}, t, t, 99, parts=[(ms[0], "actor")])
    assert a["of"] not in W.crime_claims(st)                                 # the event alone names no one


def test_a_suspected_covert_theft_is_a_loss_and_the_victims_attribution(monkeypatch):
    monkeypatch.setattr(RF, "roll", lambda seed, turn, index=0: [6, 6])
    for seed in ("p22a", "p22b", "p22c", "p22d", "p22e", "p22g", "p22h"):
        g = turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
        g.play("go to the market")
        s = next(e for e in g.state["entities"].values() if e.get("role") == "stallholder")
        from runtime.tests.test_p22_consequences import _introduce
        _introduce(g, s["id"])
        g.play("I pickpocket the stallholder")
        seq = int(next(iter(g.state["covert"])))
        g.play("wait 4 hours")
        (c,) = [c for c in g.state["claims"].values() if c.get("source_seq") == seq]
        if c["about"] != g.pc:
            continue
        loss = g.state["claims"][c["of"]]
        assert c["kind"] == "attribution" and c["by"] == s["id"] and loss["deed"] == "loss" and loss["about"] == s["id"]
        assert WORLD.event_deed(loss) == "theft" and s["id"] in holders(g, c["of"])
        return
    pytest.fail("no seed suspected the PC")
