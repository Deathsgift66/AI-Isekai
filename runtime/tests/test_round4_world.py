"""Round 4 audit regression tests: world simulation (WLD-01 courtship, WLD-03 apprentices, WLD-07 heir standing, WLD-08 dead partners)."""
import copy

from runtime import calendar as cal, factions as FAC, lifecourse as LIFE, offscreen as OFF
from runtime.tests.test_p40_offscreen import game, run, town


def _adults(g, n=3):
    folk = [k for k in OFF.townsfolk(g.state, g.region, town(g)) if g.state["entities"][k].get("role") != "child"]
    return folk, folk[:n]


def _targets(g, st, who, folk, age_of=None):
    v = OFF._view(st, folk)
    return OFF._eligible("court", who, v, st, g.region, town(g), folk, age_of) if age_of else OFF._eligible("court", who, v, st, g.region, town(g), folk)


def test_courtship_skips_close_kin():
    g = game("wld1")
    folk, (a, b, c) = _adults(g)
    st = copy.deepcopy(g.state)
    for k in (a, b, c):
        st["entities"][k]["partner"] = None
        st["entities"][k]["parents"] = None
        st["entities"][k]["children"] = None
    st["entities"][b]["parents"] = [a, "NPC-X"]                       # a is b's parent
    st["entities"][c]["parents"] = [a, "NPC-X"]                       # c is b's full sibling
    assert b not in _targets(g, st, a, folk) and c not in _targets(g, st, a, folk)
    assert c not in _targets(g, st, b, folk) and b not in _targets(g, st, c, folk)
    st["entities"][b]["parents"] = ["NPC-P"]                          # grandparent: a is c's parent's parent
    st["entities"][c]["parents"] = [b]
    st["entities"][b]["parents"] = [a]
    assert c not in _targets(g, st, a, folk) and a not in _targets(g, st, c, folk)


def test_courtship_needs_adults_within_the_age_gap():
    g = game("wld1b")
    folk, (a, b, c) = _adults(g)
    st = copy.deepcopy(g.state)
    for k in (a, b, c):
        st["entities"][k]["partner"] = None
        st["entities"][k]["parents"] = None
        st["entities"][k]["children"] = None
        for f in ("agenda", "disposition", "former_partner"):     # D5: seeded marital history; this test wants three free adults
            st["entities"][k].pop(f, None)
    ages = {a: 59, b: 18, c: 50}
    got = _targets(g, st, a, folk, lambda x: ages.get(x, 30))
    assert b not in got and c in got                                  # 41 years apart: no; 9 years: yes
    ages[c] = 17
    assert c not in _targets(g, st, b, folk, lambda x: ages.get(x, 30))   # a minor is never courted
    assert _targets(g, st, c, folk, lambda x: ages.get(x, 30)) == []


def _sick_master(g, st, d, master):
    work = st["entities"][master]["routine"]
    home = st["entities"][master].get("home_loc")
    st["entities"][master] |= {"partner": None, "children": None, "routine": {"day": home, "night": home},
                               "illness": {"name": "a failing heart", "remedy": None, "onset": d - 40, "stage": "dying",
                                           "dying_since": d - 1, "treated_until": None, "routine_before": work}}


def test_apprentices_graduate_to_the_masters_trade():
    g = game("wld3")
    folk, _ = _adults(g)
    master = next(k for k in folk if g.state["entities"][k].get("role") == "smith" or OFF._sells(g.state["entities"][k].get("role")))
    appr = next(k for k in folk if k != master)
    d = cal.day(g.state["clock"])
    st = copy.deepcopy(g.state)
    st["entities"][appr] |= {"role": "apprentice", "master": master, "born_day": d - 25 * cal.DAYS_PER_YEAR}
    saved = LIFE.LC["bands"]
    LIFE.LC["bands"] = [dict(b, onset_yearly=0.0) for b in saved]
    try:
        st2, _, _ = run(g, st, d, d + 1)
        assert st2["entities"][appr]["role"] == st["entities"][master]["role"] and not st2["entities"][appr].get("master")
        young = copy.deepcopy(st)                                     # not yet of age: still learning
        young["entities"][appr]["born_day"] = d - 19 * cal.DAYS_PER_YEAR
        st3, _, _ = run(g, young, d, d + 1)
        assert st3["entities"][appr]["role"] == "apprentice"
    finally:
        LIFE.LC["bands"] = saved


def test_a_grown_apprentice_is_freed_when_the_master_dies():
    g = game("wld3b")
    folk, _ = _adults(g)
    master = next(k for k in folk if OFF._sells(g.state["entities"][k].get("role")))
    a1, a2 = [k for k in folk if k != master][:2]
    d = cal.day(g.state["clock"])
    st = copy.deepcopy(g.state)
    for k in folk:
        st["entities"][k]["partner"] = None
    for k in (a1, a2):
        st["entities"][k] |= {"role": "apprentice", "master": master, "born_day": d - 19 * cal.DAYS_PER_YEAR}
    st["entities"][master]["children"] = None
    _sick_master(g, st, d, master)
    saved = LIFE.LC["bands"]
    LIFE.LC["bands"] = [dict(b, death_daily=1.0, recover_daily=0.0, onset_yearly=0.0) for b in saved]
    try:
        st2, _, _ = run(g, st, d, d + 1)
        assert st2["entities"][master]["status"] == "dead"
        roles = {st2["entities"][k]["role"] for k in (a1, a2)}
        assert "apprentice" not in roles                             # one is the heir, the other graduated
        assert any(not st2["entities"][k].get("master") for k in (a1, a2))
    finally:
        LIFE.LC["bands"] = saved


def test_an_heir_carries_faction_standing_at_lineage_weight():
    g = game("f1")
    g._triples, g._checked = [], set()
    fid = next(k for k, e in g.state["entities"].items() if e.get("type") == "faction")
    st, _ = g._raw(g.state, "faction", {"faction": fid, "step": "standing"}, g.state["clock"], g.state["clock"], 1,
                   changes=[(fid, "pc_standing", "set", g.state["entities"][fid].get("pc_standing"), -80)], summary="x")
    props, _ = LIFE.heir_events(st, g.pc, g.seed, st["clock"])
    for p in props:
        st, _ = g._raw(st, p["kind"], p["payload"], st["clock"], st["clock"], 2, parts=[(x["id"], x["role"]) for x in p["participants"]],
                       changes=[(c["entity"], c["path"], c["op"], c["before"], c["after"]) for c in p["changes"]], summary=p["summary"],
                       vis=p["visibility"])
    assert FAC.defaults(st["entities"][fid], g.seed)["pc_standing"] == -80 * LIFE.HEIR_WEIGHT


def test_a_dead_partners_pointer_is_not_a_live_partnership():
    g = game("wld8")
    folk, (a, b, c) = _adults(g)
    st = copy.deepcopy(g.state)
    for k in (a, b, c):
        st["entities"][k]["partner"] = None
        st["entities"][k]["parents"] = None
        st["entities"][k]["children"] = None
    st["entities"][b]["partner"] = a                                  # b names a, who has died; a names b still
    st["entities"][a]["status"] = "dead"
    live = [k for k in folk if k != a]
    assert c in _targets(g, st, b, live) and b in _targets(g, st, c, live)
