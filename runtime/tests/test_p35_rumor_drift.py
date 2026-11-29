"""Phase 35 (Rumours that drift) acceptance tests."""
import copy

from runtime import consequence as CQ, llm, narration as N, project, turn
from runtime import world as WORLD
from runtime.tests.test_p01_narration import BRIEF, NOW


def game(seed="p35"):
    g = turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    return g


def plant(g, st, deed="damage"):
    """Talk about the PC born in the city at the current time, with structured parts."""
    t = st["clock"]
    here = st["entities"][g.pc]["loc"]
    parts = {"actor": st["entities"][g.pc]["name"], "target": "Mira", "place": st["entities"][here]["name"]}
    st, _ = g._raw(st, "claim", {"id": "CLM-990001", "statement": f"{parts['actor']} struck Mira at {parts['place']}", "truth": "true",
                                 "sensitivity": "local", "about": g.pc, "kind": "incident", "deed": deed, "parts": parts,
                                 "origin": {"place": here, "t": t}}, t, t, 99, summary="talk")
    return st, "CLM-990001"


def test_drift_chance_grows_with_distance_and_gossip_and_falls_with_honesty():
    seed = "x"
    plain = {"id": "NPC-000900", "traits": {"sociability": 0, "honesty": 0, "caution": 0}}
    gossip = {"id": "NPC-000901", "traits": {"sociability": 2, "honesty": -2, "caution": 0}}
    honest = {"id": "NPC-000902", "traits": {"sociability": 0, "honesty": 2, "caution": 2}}
    assert WORLD.drift_chance(1, plain, seed) < WORLD.drift_chance(2, plain, seed)
    assert WORLD.drift_chance(1, honest, seed) < WORLD.drift_chance(1, plain, seed) < WORLD.drift_chance(1, gossip, seed)


def test_a_retelling_far_away_becomes_a_derived_false_claim(monkeypatch):
    monkeypatch.setitem(WORLD.RU, "drift_base", 1.0)
    monkeypatch.setitem(WORLD.RU, "drift_max", 1.0)        # every retelling drifts (drift_base 1.0 was capped at drift_max)
    monkeypatch.setitem(WORLD.RU["retell"], "base", 5.0)   # causal S1 (D2): talk travels only through a holder who tells it
    g = game()
    st, cid = plant(g, copy.deepcopy(g.state))
    here = WORLD._settlement(g.region, st["entities"][g.pc]["loc"])
    teller = next(k for k, e in sorted(st["entities"].items()) if e.get("type") == "npc" and e.get("status", "alive") == "alive"
                  and WORLD._settlement(g.region, e.get("loc") or "") == here)
    st, _ = g._raw(st, "learn", {"entity": teller, "claim_id": cid, "route": "witnessed"}, st["clock"], st["clock"], 99, parts=[(teller, "actor")])
    later = st["clock"] + 5 * 1440
    props = WORLD.spread(st, g.region, later, g.seed)
    claims = [p for p in props if p["kind"] == "claim"]
    assert claims, "talk that travelled at least one road should drift with drift_base 1.0"
    d = claims[0]["payload"]
    assert d["truth"] == "false" and d["derived_from"] == cid and d["credibility"] < 1 and d["statement"] != st["claims"][cid]["statement"]
    rumor_places = {p["payload"]["place"] for p in props if p["kind"] == "rumor" and p["payload"]["claim_id"] == cid}
    assert d["origin"]["place"] not in rumor_places                    # that town hears only the distorted version
    for p in sorted(props, key=lambda x: x["at"]):                     # the projector accepts the whole batch
        st, _ = g._raw(st, p["kind"], p["payload"], p["at"], p["at"], 99, summary=p["summary"], vis=p["visibility"])
    again = WORLD.spread(st, g.region, later + 1440, g.seed)
    assert not [p for p in again if p["kind"] == "claim" and p["payload"]["derived_from"] == cid
                and p["payload"]["origin"]["place"] == d["origin"]["place"]]   # never re-drifted


def test_drift_is_deterministic_and_never_at_the_source(monkeypatch):
    monkeypatch.setitem(WORLD.RU, "drift_base", 1.0)
    g = game()
    st, cid = plant(g, copy.deepcopy(g.state))
    home = WORLD._settlement(g.region, st["claims"][cid]["origin"]["place"])
    a = WORLD.drifted(st, g.region, cid, home, 0, st["clock"], g.seed, 999)
    assert a is None
    far = next(s["id"] for s in g.region["settlements"] if s["id"] != home)
    assert WORLD.drifted(st, g.region, cid, far, 1, st["clock"], g.seed, 999) == WORLD.drifted(st, g.region, cid, far, 1, st["clock"], g.seed, 999)


def test_retold_talk_weighs_less_in_reputation():
    g = game()
    st, cid = plant(g, copy.deepcopy(g.state))
    npc = next(e for e in st["entities"].values() if e.get("type") == "npc" and e.get("home_loc"))
    st.setdefault("names_known", {}).setdefault(npc["id"], []).append(g.pc)   # causal S1 (D1): they know who the PC is
    town = WORLD._settlement(g.region, npc["loc"])
    t = st["clock"]
    near = copy.deepcopy(st)
    near, _ = g._raw(near, "rumor", {"claim_id": cid, "place": town, "hops": 0}, t, t, 99, vis="public")
    far = copy.deepcopy(st)
    far, _ = g._raw(far, "rumor", {"claim_id": cid, "place": town, "hops": 2}, t, t, 99, vis="public")
    assert CQ.reputation(far, g.region, npc["id"], g.pc, t)[0] > CQ.reputation(near, g.region, npc["id"], g.pc, t)[0]


def test_talk_is_labelled_unconfirmed():
    g = game()
    st, cid = plant(g, copy.deepcopy(g.state))
    town = WORLD._settlement(g.region, st["entities"][g.pc]["loc"])
    t = st["clock"]
    st, _ = g._raw(st, "rumor", {"claim_id": cid, "place": town, "hops": 0}, t, t, 99, vis="public")
    g.state = st
    assert "(unconfirmed)" in g.play("/standing").text
    assert project.records(g.state)
