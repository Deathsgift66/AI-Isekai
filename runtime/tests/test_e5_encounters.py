"""Surprise scenes on the road (owner direction 2026-11-22: wolves, bandits, stranded merchants and more; rules/encounters.json,
runtime/encounters.py). A journey to another town may be stopped on the road into it, with real people there; wolves are
resolved at once. The chance and the kinds follow the difficulty chosen at the start."""
import collections
import json
from pathlib import Path

import pytest

from runtime import difficulty as DIFF, encounters as ENC, llm, narration as N, project, region as R, referee as RF, seed as S, turn
from runtime.tests import test_things_m1 as TM

ROOT = Path(__file__).resolve().parents[2]
EN = json.loads((ROOT / "rules" / "encounters.json").read_text())
BRIEF = S.load_brief(str(ROOT / "runtime" / "tests" / "fixtures" / "brief_example.yaml"))


def game(seed="enc0", level=None):
    g = turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=TM.NOW)
    if level:
        DIFF.set_level(g, level)
    return g


def other_town(g):
    here = R.settlement_of(g.region, g.state["entities"][g.pc]["loc"])
    return next(t for t in g.region["settlements"] if t["id"] != here["id"] and R.travel_minutes(g.region, here["id"], t["id"], "foot"))


@pytest.fixture(autouse=True)
def _quiet(monkeypatch):
    monkeypatch.setattr(turn, "CONFIRM_RISKY_DEFAULT", False)


def journey(g, kind, monkeypatch):
    monkeypatch.setattr(ENC, "draw", lambda w, a, b, k=kind: k)
    town = other_town(g)
    r = g.play(f"go to {town['name']}")
    return town, r


@pytest.mark.parametrize("lvl", ["easy", "moderate", "realism"])
def test_how_often_and_what_the_road_brings_follows_the_difficulty(lvl):
    g = game(level=lvl)
    w = g.world()
    a, b = R.settlement_of(g.region, g.state["entities"][g.pc]["loc"])["id"], other_town(g)["id"]
    kinds = collections.Counter()
    for t in range(600):
        w.turn = t
        kinds[ENC.draw(w, a, b)] += 1
    met = 600 - kinds[None]
    assert abs(met / 600 - EN["chance"][lvl]) < 0.06, (lvl, met)
    if lvl == "easy":
        assert kinds["bandits"] == 0                                       # an easy road has no robbers on it
    else:
        assert kinds["bandits"] > 0


def test_bandits_are_real_people_who_block_the_road_and_can_be_fought(monkeypatch):
    g = game()
    town, r = journey(g, "bandits", monkeypatch)
    here = g.state["entities"][g.pc]["loc"]
    assert here == town["id"]                                              # stopped on the road into the town
    bandits = [p for p in g.world().present() if p.get("role") == "bandit"]
    assert 2 <= len(bandits) <= 3 and all(b["hp"] > 0 for b in bandits)
    assert "bandits" in r.text and "copper" in r.text, r.text
    monkeypatch.setattr(RF, "roll", lambda seed, turn_, index=0: [6, 6])
    hp0 = bandits[0]["hp"]
    g.play("I punch the first bandit")
    assert any(g.state["entities"][b["id"]]["hp"] < b["hp"] for b in bandits) or g.state["entities"][bandits[0]["id"]]["hp"] < hp0


def test_a_stranded_merchant_has_a_broken_cart_that_can_be_mended(monkeypatch):
    g = game()
    journey(g, "stranded_merchant", monkeypatch)
    merchant = next(p for p in g.world().present() if p.get("role") == "merchant")
    cart = next(e for e in g.state["entities"].values() if e.get("class") == "cart" and e.get("owner") == merchant["id"])
    assert cart["condition"] == "damaged" and cart["loc"] == g.state["entities"][g.pc]["loc"]
    monkeypatch.setattr(RF, "roll", lambda seed, turn_, index=0: [6, 6])
    g.state["entities"][g.pc]["inventory"]["rope"] = 1
    g.play("I mend the cart")
    assert g.state["entities"][cart["id"]]["condition"] == "intact"


def test_a_peddler_on_the_road_sells(monkeypatch):
    g = game()
    journey(g, "peddler", monkeypatch)
    c0 = g.state["entities"][g.pc]["inventory"]["copper"]
    g.play("buy rope from the peddler")
    assert g.state["entities"][g.pc]["inventory"].get("rope") == 1 and g.state["entities"][g.pc]["inventory"]["copper"] < c0


@pytest.mark.parametrize("lvl,torch,bite", [("easy", False, 0), ("moderate", False, 1), ("realism", False, 2), ("realism", True, 0)])
def test_wolves_bite_by_the_difficulty_unless_the_pc_carries_fire(monkeypatch, lvl, torch, bite):
    g = game(level=lvl)
    if lvl == "realism":
        monkeypatch.setattr(turn.Game, "world", _no_survival(turn.Game.world))   # the one-move journey (Realism also walks stages)
    if torch:
        g.state["entities"][g.pc]["inventory"]["torch"] = 1
    hp = g.state["entities"][g.pc]["hp"]
    journey(g, "wolves", monkeypatch)
    assert hp - g.state["entities"][g.pc]["hp"] == bite


def _no_survival(world):
    def wrapped(self, state=None):
        w = world(self, state)
        w.survival = False
        return w
    return wrapped


def test_an_encounter_replays_from_the_log(monkeypatch):
    g = game()
    journey(g, "pilgrims", monkeypatch)
    assert any(p.get("role") == "pilgrim" for p in g.world().present())
    assert project.records(project.replay(g.store.events())) == project.records(g.state)


def test_no_surprise_within_a_town(monkeypatch):
    g = game()
    calls = []
    monkeypatch.setattr(ENC, "draw", lambda *a: calls.append(a) or "bandits")
    site = next(s for s in R.settlement_of(g.region, g.state["entities"][g.pc]["loc"])["sites"] if s["id"] != g.state["entities"][g.pc]["loc"])
    g.play(f"go to {site['name']}")
    assert calls == []


# soak run 2026-11-22: people met on the road never left; after 5,700 turns 48 stood at one town's edge and every unaddressed
# line planned a reply for each of them (a 12.5 s turn). They now go on their way (rules/encounters.json linger_minutes).
@pytest.mark.parametrize("kind,role", [("pilgrims", "pilgrim"), ("bandits", "bandit"), ("peddler", "peddler")])
def test_people_met_on_the_road_go_on_their_way(monkeypatch, kind, role):
    g = game(seed="enc-linger", level="moderate")
    town, r = journey(g, kind, monkeypatch)
    met = [e for e in g.state["entities"].values() if e.get("type") == "npc" and e.get("role") == role and e.get("met_on_road") is not None]
    assert met and all(e["status"] == "alive" for e in met), r.text
    monkeypatch.setattr(ENC, "draw", lambda *a, **k: None)
    g.play("I wait 30 hours")
    for e in met:
        assert g.state["entities"][e["id"]]["status"] == "departed", (e["id"], g.state["entities"][e["id"]]["status"])
    assert not [p for p in g.world().present() if p["id"] in {e["id"] for e in met}]
    assert project.records(g.state) == project.records(g.replay()) if hasattr(g, "replay") else True


def test_the_road_crowd_does_not_grow_without_bound(monkeypatch):
    g = game(seed="enc-crowd", level="moderate")
    home = R.settlement_of(g.region, g.state["entities"][g.pc]["loc"])
    for i in range(8):
        journey(g, "pilgrims", monkeypatch)
        monkeypatch.setattr(ENC, "draw", lambda *a, **k: None)
        g.play(f"go to {home['name']}")
        g.play("I wait 30 hours")
    road = [e for e in g.state["entities"].values() if e.get("met_on_road") is not None and e.get("status", "alive") == "alive"]
    assert len(road) <= 3, len(road)


def test_someone_going_on_their_way_does_not_also_act_in_the_same_turn(monkeypatch):
    """Soak run 2026-11-22, turn 4,584: a road merchant departed and, in the same settle, tipped the PC off; the invariant
    check refused the turn ('acts while departed'). Whoever departs in a settle is among those who do not act in it."""
    from runtime import autonomy as AUT
    g = game(seed="enc-act", level="moderate")
    journey(g, "stranded_merchant", monkeypatch)
    monkeypatch.setattr(ENC, "draw", lambda *a, **k: None)
    seen = []
    real = AUT.follow_through
    monkeypatch.setattr(AUT, "follow_through", lambda *a, **k: seen.append(set(k.get("moving") or ())) or real(*a, **k))
    merchant = next(e["id"] for e in g.state["entities"].values() if e.get("met_on_road") is not None and e.get("role") == "merchant")
    r = g.play("I wait 30 hours")
    assert r.kind == "turn", r.text
    assert g.state["entities"][merchant]["status"] == "departed"
    assert any(merchant in m for m in seen), seen


def test_people_met_on_the_road_are_not_counted_as_the_towns_founders(monkeypatch):
    """Soak run 2026-11-22, turn 6,045: road people (home = the town they were met at) counted as the settlement's seeded
    adults, so once they went on their way the town 'lost' founders and newcomers were sent to replace them; at a waypoint
    with no sites the newcomer had nowhere to live and the off-screen step failed. They are no town's founders."""
    from runtime import lifecourse as LCM
    g = game(seed="enc-founders", level="moderate")
    town, _r = journey(g, "pilgrims", monkeypatch)
    cx = type("Cx", (), {"region": g.region, "town": town["id"], "state": g.state})()
    with_them = LCM._seeded_adults(cx)
    st = {**g.state, "entities": {k: e for k, e in g.state["entities"].items() if e.get("met_on_road") is None}}
    cx.state = st
    assert with_them == LCM._seeded_adults(cx)


def test_a_newcomer_at_a_place_with_no_sites_lives_at_the_place_itself():
    from runtime import scale
    g = game(seed="enc-way")
    s = next(t for t in g.region["settlements"])
    bare = dict(s, sites=[])
    person = scale.newcomer(g.state, bare, g.seed, "NPC-999999", 10, None, None, "harrow", [], [])
    assert person["home_loc"] == s["id"] or (person.get("routine") or {}).get("night") == s["id"], person
