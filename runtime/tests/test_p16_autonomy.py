"""Phase 16 (Autonomy) acceptance tests: routines, scheduled events, level of detail, off-screen meetings,
arrivals in the player's scene, replay."""
import copy

from runtime import autonomy as AUT, llm, narration as N, project, region as R, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


def game():
    return turn.Game.create(":memory:", BRIEF, "p16", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


def test_routine_location_by_time_of_day():
    npc = {"routine": {"day": "LOC-A", "night": "LOC-B"}}
    assert AUT.routine_loc(npc, 600) == "LOC-A" and AUT.routine_loc(npc, 1320) == "LOC-B"


def test_npcs_follow_routines_in_the_players_settlement():
    g = game()
    st = copy.deepcopy(g.state)
    here = R.settlement_of(g.region, st["entities"][g.pc]["loc"])
    sites = [x["id"] for x in here["sites"]]
    mover = next(e for e in st["entities"].values() if e.get("type") == "npc" and e.get("loc") in sites)
    mover["routine"] = {"day": sites[0], "night": sites[1]}
    g.state = st
    g.play("wait until night")
    assert g.state["entities"][mover["id"]]["loc"] == sites[1]
    g.play("wait until morning")
    assert g.state["entities"][mover["id"]]["loc"] == sites[0]


def test_level_of_detail_leaves_other_towns_alone():
    g = game()
    st = copy.deepcopy(g.state)
    far = next(s for s in g.region["settlements"] if s["id"] != R.settlement_of(g.region, st["entities"][g.pc]["loc"])["id"])
    npc = next(e for e in st["entities"].values() if e.get("type") == "npc")
    npc["loc"], npc["routine"] = far["id"], {"day": far["id"], "night": far["sites"][0]["id"] if far["sites"] else far["id"]}
    props = AUT.settle(st, g.region, g.pc, st["clock"], st["clock"] + 900, g.seed)
    assert not [p for p in props if p.get("payload", {}).get("entity") == npc["id"]]


def test_scheduled_events_fire_once_and_advance_faction_clocks():
    g = game()
    due = min(r["due_t"] for r in g.state["schedule"].values())
    fac = next(e for e in g.state["entities"].values() if e.get("type") == "faction")
    before = {e["id"]: e["clock"]["filled"] for e in g.state["entities"].values() if e.get("type") == "faction"}
    while g.state["clock"] < due:
        g.play("wait 3 days")
    fired = [r for r in g.state["schedule"].values() if r["status"] == "fired"]
    assert fired
    after = {e["id"]: e["clock"]["filled"] for e in g.state["entities"].values() if e.get("type") == "faction"}
    assert any(after[k] > before[k] for k in after)
    assert len([e for e in g.store.events() if e["kind"] == "schedule_fire"]) == len(fired)


def test_offscreen_meetings_change_npc_relationships(monkeypatch):
    g = game()
    st = copy.deepcopy(g.state)
    npcs = [e["id"] for e in st["entities"].values() if e.get("type") == "npc"]
    a, b = npcs[0], npcs[1]
    for x, y in ((a, b), (b, a)):
        st["relationships"].setdefault(f"{x}|{y}", {"affection": 0, "trust": 0, "respect": 0, "fear": 0, "resentment": 0,
                                                     "reasons": {}, "first_seq": 0, "last_seq": 0, "count": 1})
        st["relationships"][f"{x}|{y}"]["resentment"] = 0
    loc = st["entities"][g.pc]["loc"]
    for x in (a, b):
        st["entities"][x]["loc"] = loc
        st["entities"][x].pop("routine", None)
    st["relationships"][f"{a}|{b}"]["affection"] = 1
    st["relationships"][f"{b}|{a}"]["affection"] = 1
    g.state = st
    monkeypatch.setitem(AUT.AU["meeting"], "chance", 1.0)
    g.play("wait until evening")
    assert g.state["relationships"][f"{a}|{b}"]["affection"] == 2
    assert any(e["kind"] == "time_pass" and e["summary"].startswith("two townsfolk") for e in g.store.events())


def test_arrivals_become_beats_and_the_scene_stops_there():
    g = game()
    st = copy.deepcopy(g.state)
    loc = st["entities"][g.pc]["loc"]
    here = R.settlement_of(g.region, loc)
    other = next(x["id"] for x in here["sites"] if x["id"] != loc)
    npc = next(e for e in st["entities"].values() if e.get("type") == "npc")
    npc["loc"], npc["routine"] = other, {"day": other, "night": loc}
    g.state = st
    g.play("wait until night")
    sc = g.store.recent_scenes(1)[0]
    assert g.state["entities"][npc["id"]]["loc"] == loc
    assert sc["meta"]["contract"]["stop"] != "b1" and sc["segments"][-1]["kind"] == "stop"


def test_world_life_replays():
    g = game()
    for t in ["go to the market", "wait until night", "wait until morning", "wait 2 days"]:
        g.play(t)
    assert project.records(project.replay(g.store.events())) == project.records(g.state)
