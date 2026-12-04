"""Phase 1 travel: the road as a transient place.

While a journey is open the PC's canonical `loc` stays at the place they set out from; the ACTIVE place is a road scene
built from the journey (survival.road_scene), never written to state. Ordinary deeds are played there. Nothing a road
action does may reach the town left behind: its people, things, storage, shops or services (road_guard, road_where),
and the land decides what can be got from it (fishing needs water; the weather can bar it)."""
import json

import pytest

from runtime import intent as I, mechanics as M, perception as PER, survival as SURV
from runtime.tests.test_p0_journey_authorisation import town_at
from runtime.tests.test_survival_switch import _fast, make, replays  # noqa: F401 - autouse fixture


def on_the_road(seed="p0-1-mid"):
    """test_road_presence.on_the_road, without setting the purse outside the log (so the game replays)."""
    g = make(seed, "realism")
    origin = g.state["entities"][g.pc]["loc"]
    left = sorted(e["id"] for e in g.state["entities"].values() if e.get("type") == "npc" and e.get("loc") == origin
                  and e.get("status", "alive") == "alive")
    name, _dest = town_at(g, 26 * 60)
    g.play(f"I travel to {name}")
    g.play("stages")
    assert left and SURV.on_road(g.state, g.pc) and g.state["entities"][g.pc]["loc"] == origin and replays(g)
    return g, origin, left

ROAD_DEEDS = ["I look around", "I search the area", "forage", "I fish in the stream", "I hunt a rabbit", "I cook a meal",
              "I read my book", "I write a letter", "I practice my sword", "I sharpen my knife", "I carve a stick",
              "I drop my bread", "I dance", "I sing", "I light a fire", "I kick the door", "steal a mug",
              "pick up the mug", "I wait an hour", "make camp"]


def test_the_active_place_on_the_road_is_a_transient_scene_not_the_town():
    g, origin, left = on_the_road()
    w = g.world()
    here = w.here()
    camp = SURV.open_camp(g.state, g.pc)                                       # a real temporary location, opened at the stop
    assert SURV.is_road(here) and here["id"] == camp["id"] != origin and camp["kind"] == SURV.ROADSIDE and camp["status"] == "active"
    assert camp["traveller"] == g.pc and here == SURV.road_scene(g.state, g.pc, g.seed, g.region)
    assert g.state["entities"][g.pc]["loc"] == origin                          # canon: one move, on arrival
    assert w.present() == [] and here["party"] == []
    sites = {e["id"] for e in g.state["entities"].values() if e.get("type") == "loc" and e.get("parent") == g.state["entities"][origin].get("parent")}
    assert not ({p["id"] for p in w.places()} & (sites - {origin}))            # no street or shop of the town left behind


def test_road_deeds_never_reach_the_town_left_behind_and_replay():
    g, origin, left = on_the_road()
    seq0 = g.state["seq"]
    world = {k for k, e in g.state["entities"].items() if k != g.pc and e.get("loc") != g.pc}   # all that is not with the PC
    for line in ROAD_DEEDS:
        g.play(line)
        assert SURV.on_road(g.state, g.pc), line
    mine = [e for e in g.store.events() if e["seq"] > seq0 and any(p["id"] == g.pc for p in e["participants"])]
    assert len(mine) > len(ROAD_DEEDS) // 2
    for e in mine:                                       # the PC's deeds out here: nobody and nothing of the town is in them,
        touched = {p["id"] for p in e["participants"]} | {c["entity"] for c in e["changes"]}
        camp = SURV.open_camp(g.state, g.pc)
        assert not (touched & (world - {camp["id"]})), (e["kind"], e["summary"], touched & world)
        assert e.get("location_id") in (None, *[k for k, x in g.state["entities"].items() if x.get("kind") == SURV.ROADSIDE]), \
            (e["kind"], e.get("location_id"))                  # at the roadside, never the town
        assert set(PER.perceivers(g.state, e)) <= {k for k, x in g.state["entities"].items() if x.get("loc") == e.get("location_id")} - set(left)
    seqs = [e["seq"] for e in mine]                      # nobody left behind holds an observation of any of them
    assert not g.memory.db.execute(f"SELECT 1 FROM observation WHERE seq IN ({','.join('?' * len(seqs))}) AND entity_id != ?",
                                   (*seqs, g.pc)).fetchone()
    assert replays(g)


@pytest.mark.parametrize("line", ["I buy bread", "rent a room", "I store my sword", "I sell my bread", "I work for the smith"])
def test_town_services_are_not_on_the_road(line):
    g, origin, _left = on_the_road()
    seq = g.state["seq"]
    r = g.play(line)
    assert r.kind == "clarify" and "behind you" in r.text and g.state["seq"] == seq


@pytest.mark.parametrize("line", ["I ask the innkeeper about work", "attack the innkeeper", "I give the innkeeper a copper"])
def test_people_left_behind_cannot_be_reached_from_the_road(line):
    g, _origin, _left = on_the_road()
    seq = g.state["seq"]
    r = g.play(line)
    assert r.kind == "clarify" and "Nobody like that is out here" in r.text and g.state["seq"] == seq


def test_a_road_action_that_would_touch_the_town_is_refused_whole():
    g, origin, left = on_the_road()
    pc = g.pc
    npc = left[0]
    bad = [M.ev("damage", {"target": npc}, changes=[(npc, "hp", "set", 5, 4)], participants=[(pc, "actor"), (npc, "target")]),
           M.ev("relate", {}, participants=[(npc, "actor"), (pc, "target")])]
    for prop in bad:
        with pytest.raises(SURV.RoadRefused):
            SURV.road_guard(g.state, pc, prop)
    item = {"id": "ITM-999999", "type": "item", "name": "a knife", "loc": pc}
    g.state["entities"][item["id"]] = item
    with pytest.raises(SURV.RoadRefused):                                      # set down on the road is never left in the town
        SURV.road_guard(g.state, pc, M.ev("alter", {}, changes=[(item["id"], "loc", "set", pc, origin)], participants=[(pc, "actor")]))
    SURV.road_guard(g.state, pc, M.ev("consume", {}, changes=[(pc, "inventory.bread", "set", 2, 1)], participants=[(pc, "actor")]))
    SURV.road_guard(g.state, pc, M.ev("move", {}, changes=[(pc, "loc", "set", origin, "LOC-000002")], participants=[(pc, "actor")]))
    SURV.road_guard(g.state, pc, dict(M.ev("transfer", {}, participants=[(npc, "actor")]), _engine="encounter"))
    del g.state["entities"][item["id"]]
    seen = SURV.road_where(g.state, pc, M.ev("perform", {}, participants=[(pc, "actor")], loc=origin))
    assert seen["location_id"] == SURV.open_camp(g.state, pc)["id"] != origin


def test_fishing_needs_water_and_the_weather_can_bar_gathering(monkeypatch):
    dry = {"water": False, "tags": ["road", "wild"]}
    wet = {"water": True, "tags": ["road", "wild", "water"]}
    monkeypatch.setattr(SURV.cal, "weather", lambda seed, d: {"state": "clear"})
    assert "no water" in SURV.gathering_gap("s", dry, "fish", 0)
    assert SURV.gathering_gap("s", wet, "fish", 0) is None and SURV.gathering_gap("s", dry, "hunt", 0) is None
    assert "no open country" in SURV.gathering_gap("s", {"tags": ["road"]}, "hunt", 0)
    monkeypatch.setattr(SURV.cal, "weather", lambda seed, d: {"state": "blizzard"})
    assert all(SURV.gathering_gap("s", wet, k, 0) for k in ("fish", "hunt", "forage"))
    assert [SURV.gathering(t) for t in ("I fish in the stream", "I set snares", "I forage for berries", '"I fish"', "I sing")] == \
        ["fish", "hunt", "forage", None, None]


def test_fishing_on_a_dry_stretch_is_answered_free_and_a_catch_feeds_the_pc():
    g, _origin, _left = on_the_road()
    here = g.world().here()
    seq = g.state["seq"]
    r = g.play("I fish in the stream")
    if not here["water"]:
        assert r.kind == "clarify" and "no water" in r.text and g.state["seq"] == seq
    else:
        found = [e for e in g.store.events() if e["seq"] > seq and e["kind"] == "discover"]
        assert all(e["visibility"] == "private" for e in found)
        assert bool(found) == ("You catch enough to eat" in r.text)
    assert replays(g)


def test_making_camp_on_the_road_is_a_camp_sleep():
    g, _origin, _left = on_the_road()
    seq = g.state["seq"]
    g.play("I make camp")
    tp = [e for e in g.store.events() if e["seq"] > seq and e["kind"] == "time_pass" and e["payload"]["reason"].startswith("the PC sleeps")]
    assert tp and "camped by the road" in tp[0]["payload"]["reason"] and tp[0]["location_id"] == SURV.open_camp(g.state, g.pc)["id"]


def test_looking_around_on_the_road_describes_the_road():
    g, origin, _left = on_the_road()
    r = g.play("I look around")
    assert "the road to" in r.text and g.state["entities"][origin]["name"] not in r.text.split("\n\n")[1].split(" behind")[0]


@pytest.mark.parametrize("line", ["I practice my sword", "I practice archery", "I practise swordplay"])
def test_skill_practice_is_a_deed_not_words(line):
    sc = I.Scope([], [], {"id": "X", "name": "a road", "kind": "road"})
    assert I.deed_evidence(line, sc).verdict == "deed"
    assert I.deed_evidence("I keep to my practice of rising early", sc).frame == "habit or occupation (practice)"   # the noun stays a habit


@pytest.mark.parametrize("line,word", [("I kick the door", "door"), ("I sit on the bench", "bench"), ("I climb the ladder", "ladder")])
def test_the_towns_built_things_are_not_on_the_road(line, word):
    g, _origin, _left = on_the_road()
    seq = g.state["seq"]
    r = g.play(line)
    assert r.kind == "clarify" and f"no {word} out here" in r.text and g.state["seq"] == seq


def test_reading_on_the_road_is_of_what_the_pc_carries():
    g, _origin, _left = on_the_road()
    r = g.play("I read my book")
    assert r.text == "You have nothing like that with you to read out here."
    g.state["entities"][g.pc].setdefault("inventory", {})["map"] = 1     # a read-only view check: reading changes nothing
    w = g.world()
    assert SURV.road_read(w, "I read my map")[1].startswith("You read map")
    del g.state["entities"][g.pc]["inventory"]["map"]


def test_alone_on_the_road_nobody_watches_a_song_or_a_search():
    g, _origin, _left = on_the_road()
    for line in ("I sing", "I search the area", "I dance"):
        r = g.play(line)
        assert "whoever is listening" not in r.text and "draws a few looks" not in r.text


def test_a_roadside_location_is_closed_when_the_pc_moves_on_and_a_new_one_opens_at_the_next_stop():
    g, origin, _left = on_the_road()
    first = SURV.open_camp(g.state, g.pc)
    g.play("go on")
    if SURV.on_road(g.state, g.pc):
        second = SURV.open_camp(g.state, g.pc)
        assert second and second["id"] != first["id"]
    else:
        assert SURV.open_camp(g.state, g.pc) is None              # arrived: nothing left open
    assert g.state["entities"][first["id"]]["status"] == "closed"  # kept in canon, with whatever was left there
    assert len([e for e in g.state["entities"].values() if e.get("kind") == SURV.ROADSIDE and e.get("status") == "active"]) <= 1
    assert replays(g)


def test_turning_back_home_closes_the_roadside_location():
    g, origin, _left = on_the_road()
    camp = SURV.open_camp(g.state, g.pc)
    for _ in range(6):
        if not SURV.on_road(g.state, g.pc):
            break
        g.play("turn back")
    assert not SURV.on_road(g.state, g.pc) and g.state["entities"][camp["id"]]["status"] == "closed"
    assert SURV.open_camp(g.state, g.pc) is None and replays(g)


def test_what_is_left_at_a_roadside_location_is_seen_there_and_never_in_the_town(monkeypatch):
    g, origin, _left = on_the_road()
    camp = SURV.open_camp(g.state, g.pc)
    g.state["entities"]["ITM-999998"] = {"id": "ITM-999998", "type": "item", "name": "a whittled spoon", "loc": camp["id"]}
    w = g.world()
    assert "a whittled spoon" in SURV.road_look(w, w.here())[1]
    assert g.state["entities"]["ITM-999998"]["loc"] != origin
    del g.state["entities"]["ITM-999998"]


def test_foraging_on_the_road_uses_the_roadside_find_budget_not_the_towns():
    g, origin, _left = on_the_road()
    camp = SURV.open_camp(g.state, g.pc)
    seq = g.state["seq"]
    for _ in range(4):
        g.play("forage")
    found = [e for e in g.store.events() if e["seq"] > seq and e["kind"] == "discover"]
    assert all(e["payload"]["at"] != origin for e in found)
    assert all(e["payload"]["at"] == camp["id"] for e in found)                # the roadside's own budget
    assert replays(g)


def test_goods_dropped_on_the_road_lie_at_the_roadside_and_can_be_picked_up():
    g, origin, _left = on_the_road()
    camp = SURV.open_camp(g.state, g.pc)
    r = g.play("I drop my photograph")
    assert r.kind == "turn" and g.state["entities"]["ITM-000001"].get("loc") == camp["id"] != origin, r.text   # at the camp, never the town
    assert not g.state["entities"][g.pc]["inventory"].get("ITM-000001")
    r = g.play("I pick up the photograph")
    assert g.state["entities"][g.pc]["inventory"].get("ITM-000001") == 1, r.text
    assert replays(g)


def test_the_integrity_snapshot_on_the_road_is_the_roadside_not_the_town(monkeypatch):
    from runtime import integrity as INTEG
    g, origin, left = on_the_road()
    seen, real = [], INTEG.make_view
    monkeypatch.setattr(INTEG, "make_view", lambda *a, **k: seen.append(real(*a, **k)) or seen[-1])
    g.play("I look around")
    view = seen[-1]
    assert view["here"] == SURV.open_camp(g.state, g.pc)["id"] != origin
    assert not {p["id"] for p in view["people"]} & set(left)                    # the townsfolk left behind are not here


@pytest.mark.parametrize("line", ["I carve a wooden fish", "I repair my fishing rod", "I hunt for my lost coin", "I sell fish for a living",
                                  "I fish with the wolves.", "I hunt the bandit"])
def test_a_fish_or_hunt_word_that_is_not_the_deed_is_not_gathering(line):
    assert SURV.gathering(line) is None


@pytest.mark.parametrize("line,kind", [("I go fishing", "fish"), ("I try to fish", "fish"), ("I cast a line", "fish"),
                                       ("I look around and then I fish", "fish"), ("I go hunting for game", "hunt"),
                                       ("I stalk a deer", "hunt"), ("I snare a rabbit", "hunt"), ("I hunt", "hunt"),
                                       ("You fish in the stream.", "fish"), ("You try to hunt a rabbit.", "hunt"),   # out.pc_action,
                                       ("You set snares.", "hunt"), ("You carve a wooden fish.", None)])          # second person
def test_gathering_deeds_are_still_gathering(line, kind):
    assert SURV.gathering(line) == kind
