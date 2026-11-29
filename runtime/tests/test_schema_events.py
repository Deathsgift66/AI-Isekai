"""Schema drift guard: every event the engine really emits must validate against event.schema.json.

Reported defect: a real 30k-turn campaign carried about 70 `faction` events with step `dues`, and `lineage`, `graduated`
and `took_trade` steps, that the schema's step enums did not list, so `chain.doctor` flagged real campaigns.
Validation is read-only (chain.event_errors); it never touches replay, which the last test pins."""
import copy

from runtime import calendar as cal, chain, factions as FAC, lifecourse as LIFE, offscreen as OFF, project
from runtime.tests.test_p40_offscreen import game, town
from runtime.tests.test_round4_design_world import _folk, healthy  # noqa: F401  (fixture)

DPY = cal.DAYS_PER_YEAR


def bad(events):
    return [(e["id"], e["kind"], e["payload"].get("step"), [x.message[:60] for x in chain.event_errors(e)])
            for e in events if chain.event_errors(e)]


def commit_span(g, st, d0, d1):
    props, _ = OFF.advance(st, g.region, town(g), d0, d1, g.seed)
    g._triples = []
    return g.apply_offscreen(st, [], props, 99)


def steps(evs, kind):
    return {e["payload"]["step"] for e in evs if e["kind"] == kind}


def test_faction_dues_events_validate(monkeypatch):
    monkeypatch.setitem(FAC.FR, "act_every_days", 10 ** 6)
    g = game("sch1")
    st = copy.deepcopy(g.state)
    d = cal.day(st["clock"])
    st, evs = commit_span(g, st, d, d + 100)
    assert "dues" in steps(evs, "faction")
    assert bad(evs) == []


def test_graduated_and_took_trade_events_validate(healthy):
    g = game("sch2")
    st = copy.deepcopy(g.state)
    folk = _folk(g, st)
    inn = next(k for k in folk if st["entities"][k].get("role") == "innkeeper")
    appr = [k for k in folk if k != inn and st["entities"][k].get("role") not in ("innkeeper", "child")]
    d = cal.day(st["clock"])
    st["entities"][inn] |= {"status": "dead", "partner": None, "children": None}
    st["entities"][appr[0]] |= {"role": "apprentice", "master": None, "partner": None, "born_day": d - 19 * DPY}
    st["entities"][appr[1]] |= {"role": "apprentice", "master": appr[2], "born_day": d - 30 * DPY}
    st, evs = commit_span(g, st, d, d + 14)
    got = steps(evs, "life")
    assert {"took_trade", "graduated"} <= got, got
    assert bad(evs) == []


def test_lineage_events_validate():
    g = game("sch3")
    st = copy.deepcopy(g.state)
    for f in FAC.homed(st, g.region, town(g)):
        st["entities"][f]["pc_standing"] = 40
    props, _ = LIFE.heir_events(st, g.pc, g.seed, st["clock"])
    g._triples = []
    _, evs = g._apply_world(st, [], props, 99)
    assert "lineage" in steps(evs, "faction")
    assert bad(evs) == []


def test_every_event_of_a_long_campaign_validates():
    """1,500 turns with a season's rest every 60 turns: factions, lifecourse and off-screen life all fire."""
    g = game("sch4")
    inn = next(e for e in g.state["entities"].values() if e.get("role") == "innkeeper")
    g.play(f"go to {g.state['entities'][inn['home_loc']]['name']}")
    for i in range(1500):
        if i % 60 == 59:
            g.play("/rest season")
            g.play("yes")
        else:
            g.play("look around" if i % 2 else "wait for an hour")
    evs = g.store.events()
    assert len(evs) > 1500
    seen = {(e["kind"], e["payload"].get("step")) for e in evs if e["kind"] in ("faction", "life")}
    assert ("faction", "dues") in seen and any(k == "life" for k, _ in seen), seen
    assert bad(evs) == []
    assert chain.doctor(evs, chain.build(evs, None))["problems"] == []


def test_validation_does_not_change_replay():
    g = game("sch5")
    d = cal.day(g.state["clock"])
    commit_span(g, copy.deepcopy(g.state), d, d + 60)
    evs = g.store.events()
    before = (project.records(project.replay(evs)), chain.state_hash(project.replay(evs)))
    bad(evs)
    chain.doctor(evs, chain.build(evs, None))
    assert (project.records(project.replay(evs)), chain.state_hash(project.replay(evs))) == before
