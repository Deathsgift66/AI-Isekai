"""Causal S1, D2 (docs/working/CAUSAL_WORLD_AUDIT_2026-11-20.md): talk of a deed spreads only through tellers. A claim
fills a town only after a living holder there repeats it, leaves a town along the roads only if that town passes it on,
and a claim nobody holds never spreads. A victim who keeps quiet keeps it private."""
import copy

import pytest

from runtime import llm, narration as N, region as R, turn, world as WORLD
from runtime.tests.test_p01_narration import BRIEF, NOW

DAY = 1440


@pytest.fixture(scope="module")
def base():
    g = turn.Game.create(":memory:", BRIEF, "cs1d2", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    return g


def town_of(g, st, eid):
    e = st["entities"][eid]
    return WORLD._settlement(g.region, e.get("loc") or e.get("home_loc"))


def plant(g, st, holders=(), victim=None):
    """A blow by the PC on `victim` in the PC's town, held (witnessed) by `holders`."""
    t = st["clock"]
    here = st["entities"][g.pc]["loc"]
    victim = victim or holders[0]
    st, _ = g._raw(st, "claim", {"id": "CLM-990001", "statement": "someone struck someone", "truth": "true", "sensitivity": "local",
                                 "about": g.pc, "kind": "incident", "deed": "damage", "ids": {"actor": g.pc, "target": victim},
                                 "origin": {"place": here, "t": t}}, t, t, 99, summary="talk")
    for h in holders:
        st, _ = g._raw(st, "learn", {"entity": h, "claim_id": "CLM-990001", "route": "witnessed"}, t, t, 99, parts=[(h, "actor")])
    return st, "CLM-990001"


def townsfolk(g, st, n=2):
    here = town_of(g, st, g.pc)
    return [k for k, e in sorted(st["entities"].items()) if e.get("type") == "npc" and e.get("status", "alive") == "alive"
            and town_of(g, st, k) == here][:n]


def rumor_places(props, cid):
    return {p["payload"]["place"]: p for p in props if p["kind"] == "rumor" and p["payload"]["claim_id"] == cid}


def test_a_claim_nobody_holds_never_spreads(base):
    g = base
    st, cid = plant(g, copy.deepcopy(g.state), holders=(), victim=townsfolk(g, g.state)[0])
    assert rumor_places(WORLD.spread(st, g.region, st["clock"] + 10 * DAY, g.seed), cid) == {}
    assert not [p for p in WORLD.spread(st, g.region, st["clock"] + 10 * DAY, g.seed)
                if p["kind"] == "claim" and p["payload"].get("derived_from") == cid]


def test_a_willing_witness_fills_the_town_after_the_dwell_and_it_travels(base, monkeypatch):
    monkeypatch.setitem(WORLD.RU["retell"], "base", 5.0)
    monkeypatch.setitem(WORLD.RU["retell"], "relay_base", 5.0)
    monkeypatch.setitem(WORLD.RU, "drift_base", -5.0)               # no distortion: the original story arrives
    g = base
    victim, witness = townsfolk(g, g.state)
    st, cid = plant(g, copy.deepcopy(g.state), holders=(witness,), victim=victim)
    home = town_of(g, st, witness)
    dwell = WORLD.WR["rumor"]["in_town_dwell_minutes"]
    assert home not in rumor_places(WORLD.spread(st, g.region, st["clock"] + dwell - 1, g.seed), cid)
    got = rumor_places(WORLD.spread(st, g.region, st["clock"] + 3 * DAY, g.seed), cid)
    assert got[home]["at"] == st["clock"] + dwell and got[home]["payload"]["hops"] == 0
    assert any(nb in got for nb, _ in R.neighbors(g.region, home))     # a town that passes it on sends it down the roads


def test_a_victim_who_keeps_quiet_keeps_it_private(base, monkeypatch):
    monkeypatch.setitem(WORLD.RU["retell"], "victim_shift", -5.0)    # this victim tells nobody
    g = base
    victim = townsfolk(g, g.state)[0]
    st, cid = plant(g, copy.deepcopy(g.state), holders=(victim,), victim=victim)
    assert rumor_places(WORLD.spread(st, g.region, st["clock"] + 10 * DAY, g.seed), cid) == {}
    monkeypatch.setitem(WORLD.RU["retell"], "victim_shift", 5.0)     # the same victim, who talks
    assert town_of(g, st, victim) in rumor_places(WORLD.spread(st, g.region, st["clock"] + 10 * DAY, g.seed), cid)


def test_a_town_that_does_not_pass_it_on_keeps_it(base, monkeypatch):
    monkeypatch.setitem(WORLD.RU["retell"], "base", 5.0)
    monkeypatch.setitem(WORLD.RU["retell"], "relay_base", -5.0)      # nobody carries it out of town
    g = base
    victim, witness = townsfolk(g, g.state)
    st, cid = plant(g, copy.deepcopy(g.state), holders=(witness,), victim=victim)
    assert set(rumor_places(WORLD.spread(st, g.region, st["clock"] + 10 * DAY, g.seed), cid)) == {town_of(g, st, witness)}


def test_the_dead_tell_nothing(base, monkeypatch):
    monkeypatch.setitem(WORLD.RU["retell"], "base", 5.0)
    g = base
    victim, witness = townsfolk(g, g.state)
    st, cid = plant(g, copy.deepcopy(g.state), holders=(witness,), victim=victim)
    st["entities"][witness] = dict(st["entities"][witness], status="dead")
    assert rumor_places(WORLD.spread(st, g.region, st["clock"] + 10 * DAY, g.seed), cid) == {}


def test_an_unheld_crime_stays_untold_through_play():
    """End to end: a crime claim with no holder, waited well past the town dwell, is talk nowhere."""
    g = turn.Game.create(":memory:", BRIEF, "cs1d2b", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    st, t, n = g.state, g.state["clock"], g.store.last_turn() + 1
    g._triples = []
    st, e = g._raw(st, "claim", {"id": "CLM-990001", "statement": "the PC did damage", "truth": "true", "sensitivity": "local",
                                 "about": g.pc, "kind": "incident", "deed": "damage", "origin": {"place": st["entities"][g.pc]["loc"], "t": t}},
                   t, t, n)
    g.store.commit_turn(request_id=None, turn=n, base_seq=g.state["seq"], events=[e], scene_text="Time passes.", segments=[],
                        scene_meta={}, usage=[], response={})
    g.memory.after_commit(g._triples)
    g.state = st
    g.play("wait 2 days")
    assert g.state["clock"] - t > WORLD.WR["rumor"]["in_town_dwell_minutes"]
    assert not any("CLM-990001" in rows for rows in g.state.get("place_claims", {}).values())
