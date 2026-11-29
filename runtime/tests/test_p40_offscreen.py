"""Phase 40 (Off-screen life) acceptance tests: agendas, level of detail with exact catch-up, news, texture packs."""
import copy

import pytest

from runtime import llm, narration as N, offscreen as OFF, project, texture as TEX, turn
from runtime import calendar as cal
from runtime.tests.test_p01_narration import BRIEF, NOW
from runtime.world import _settlement


def game(seed="p40"):
    g = turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    return g


def town(g):
    return _settlement(g.region, g.state["entities"][g.pc]["loc"])


def run(g, st, d0, d1, town_id=None):
    """Advance a town over (d0, d1] on a state, as the engine does, and return the new state."""
    props, news = OFF.advance(st, g.region, town_id or town(g), d0, d1, g.seed)
    g._triples = []
    st, _ = g.apply_offscreen(st, [], props, 99)
    return st, props, news


def view(st, g, town_id):
    """What off-screen life decides: stock and coin, agendas, improvements, roles, partners, feelings."""
    folk = OFF.townsfolk(st, g.region, town_id)
    ents = st["entities"]
    rel = {k: (r.get("affection"), r.get("resentment")) for k, r in st["relationships"].items()
           if k.split("|")[0] in folk and k.split("|")[1] in folk}
    return {k: ({i: q for i, q in (ents[k].get("inventory") or {}).items()}, ents[k].get("agenda"), ents[k].get("agenda_log"),
                ents[k].get("improvements"), ents[k].get("role"), ents[k].get("partner"), ents[k].get("routine")) for k in folk}, rel


def at_day(st, d):
    st = copy.deepcopy(st)
    st["clock"] = max(st["clock"], d * cal.MIN_PER_DAY)
    return st


@pytest.mark.parametrize("seed", ["p40a", "p40b", "p40c", "p40d"])
def test_one_long_advance_equals_many_short_ones(seed):
    g = game(seed)
    here = town(g)
    d0 = cal.day(g.state["clock"])
    whole, props, _ = run(g, g.state, d0, d0 + 90)
    assert any(p.get("kind") == "agenda" for p in props)
    st = g.state
    for a, b in ((d0, d0 + 1), (d0 + 1, d0 + 13), (d0 + 13, d0 + 14), (d0 + 14, d0 + 55), (d0 + 55, d0 + 90)):
        st, _, _ = run(g, st, a, b)
    assert view(whole, g, here) == view(st, g, here)


def test_agendas_are_deterministic_and_change_the_world():
    g = game()
    here = town(g)
    d0 = cal.day(g.state["clock"])
    a, props, news = run(g, g.state, d0, d0 + 180)
    b, props2, news2 = run(g, g.state, d0, d0 + 180)
    assert props == props2 and news == news2
    steps = [p["payload"] for p in props if p.get("kind") == "agenda"]
    # D5: this town is seeded with its couples and its only free adults are 16+ years apart, so six months bring no
    # courtship (the old wedding wave did); courtship over time is covered by test_d5_demographics
    assert {s["step"] for s in steps} >= {"start", "complete"}
    assert {s["agenda"] for s in steps} >= {"save_for"}
    done = [s for s in steps if s["step"] == "complete"]
    ents = a["entities"]
    for s in done:
        if s["agenda"] == "save_for":
            assert ents[s["entity"]]["improvements"]
    for p in props:                                       # a match sets both partners (later deaths may widow them)
        if p.get("kind") == "agenda" and p["payload"]["agenda"] == "court" and p["payload"]["step"] == "complete":
            got = {(c["entity"], c["after"]) for c in p["changes"] if c["path"] == "partner"}
            assert got == {(p["payload"]["entity"], p["payload"]["target"]), (p["payload"]["target"], p["payload"]["entity"])}
    folk_or_factions = set(OFF.townsfolk(a, g.region, here)) | {k for k, e in a["entities"].items() if e.get("type") in ("faction", "npc")}
    assert news and all(n["kind"] == "news" and n["about"] in folk_or_factions for n in news)     # people, and factions (phase 43)


def test_an_improvement_raises_what_a_trader_can_stock():
    npc = {"id": "NPC-000001", "improvements": []}
    big = dict(npc, improvements=["a covered stall"])
    inv = {"copper": 500, "bread": 14}
    plain = OFF.trade_day(npc, inv, "stallholder", 5, "s")
    better = OFF.trade_day(big, inv, "stallholder", 5, "s")
    assert better["bread"] >= plain["bread"] and better["bread"] <= 14 + OFF.AG["improvement_stock_bonus"]


def test_opening_a_stall_makes_a_trader():
    g = game()
    here = town(g)
    folk = OFF.townsfolk(g.state, g.region, here)
    porter = next(k for k in folk if not OFF._sells(g.state["entities"][k].get("role")) and g.state["entities"][k].get("role") not in OFF.WATCH_ROLES)
    st = copy.deepcopy(g.state)
    st["entities"][porter]["inventory"]["copper"] = 25
    st["entities"][porter]["agenda"] = {"kind": "open_stall", "since": cal.day(st["clock"]), "cost": 20}
    st, props, news = run(g, st, cal.day(st["clock"]), cal.day(st["clock"]) + 1)
    e = st["entities"][porter]
    assert e["role"] == "stallholder" and e["routine"]["day"] == OFF._market(g.region, here) and e.get("agenda") is None
    assert any(n["deed"] == "open_stall" for n in news)


def test_the_projector_keeps_agendas_to_their_own_fields():
    g = game()
    st = g.state
    a, b = OFF.townsfolk(st, g.region, town(g))[:2]
    t = st["clock"]
    with pytest.raises(project.ProjectError):
        g._raw(st, "agenda", {"entity": a, "agenda": "court", "step": "progress"}, t, t, 99,
               changes=[(a, "agenda", "set", None, {"kind": "court"}), (b, "role", "set", st["entities"][b]["role"], "smith")])
    with pytest.raises(project.ProjectError):
        g._raw(st, "agenda", {"entity": a, "agenda": "save_for", "step": "complete"}, t, t, 99,
               changes=[(a, "agenda", "set", None, None), (a, "role", "set", st["entities"][a]["role"], "smith")])
    with pytest.raises(project.ProjectError):
        g._raw(st, "advance", {"town": town(g), "from_day": 5, "to_day": 5}, t, t, 99, changes=[(town(g), "sim_day", "set", 5, 5)])


def test_a_town_catches_up_when_the_pc_returns():
    g = game("p40e")
    home = town(g)
    far = next(s for s in g.region["settlements"] if s["id"] != home)
    left = g.state["entities"][home]["sim_day"]
    g.play(f"go to {far['name']}")
    # D2 stage 1: a town left behind is caught up only as far as something touched it (here the watch's business there on
    # the travel turn), never past the turn's own end; before D2 it could not be caught up while away at all (XS-08)
    assert left <= g.state["entities"][home]["sim_day"] <= cal.day(g.state["clock"])
    for _ in range(4):
        g.play("wait until morning")
    turn_start = g.state["clock"]
    g.play(f"go to {g.state['entities'][home]['name']}")
    assert g.state["entities"][home]["sim_day"] == cal.day(g.state["clock"])            # no gap on arrival
    caught = [e for e in g.store.events() if e["kind"] in ("agenda", "economy") and e["seq"] > 0 and e["t_start"] < turn_start
              and e["turn"] == g.store.last_turn()]
    assert caught, "the days away are simulated at their true times"
    assert project.records(project.replay(g.store.events())) == project.records(g.state)


def test_news_from_peoples_lives_becomes_talk():
    g = game("p40f")
    for _ in range(12):
        g.play("wait until morning")
    news = [c for c in g.state["claims"].values() if c.get("kind") == "news" and c.get("deed") in OFF.AG["statements"]]
    assert news
    here = town(g)
    talk = g.state.get("place_claims", {}).get(here, {})
    assert any(k for k, c in g.state["claims"].items() if c in news and k in talk)
    assert project.records(project.replay(g.store.events())) == project.records(g.state)


def test_newsworthiness_prefers_novelty():
    st = {"claims": {"CLM-000001": {"kind": "news", "about": "NPC-000001", "deed": "save_for", "origin": {"t": 0}}}}
    assert not OFF.newsworthy(st, "save_for", "NPC-000001", None, 1440)              # the same news again so soon
    assert OFF.newsworthy(st, "save_for", "NPC-000001", None, 40 * 1440)
    assert OFF.newsworthy(st, "court", "NPC-000002", "NPC-000003", 0)
    assert not OFF.newsworthy({"claims": {}}, "save_for", "NPC-000002", None, 0, pending=[("save_for", "NPC-000002", None, 0, {})])


def test_off_screen_life_makes_no_model_calls():
    g = game()
    calls = len(g.provider.calls)
    g.play("wait 3 days")
    assert len(g.provider.calls) - calls <= 1                           # at most the one narration of the turn


class Live(llm.ScriptedProvider):
    live = True


def test_texture_packs_are_screened_flavour_never_canon():
    good = '{"smells": ["Bread from an oven somewhere."], "sounds": ["A cart creaks past.", "You decide to leave."], ' \
           '"overheard": ["\\"Did you hear about Zanthor?\\"", "\\"Busy day at the market.\\""]}'
    script = lambda req: good if req.purpose == "texture" else N.scripted_narrator(req)  # noqa: E731
    assert TEX.prepare(turn.Game.create(":memory:", BRIEF, "p40t", llm.ScriptedProvider(script), now_fn=NOW)) == []   # offline: none
    g = turn.Game.create(":memory:", BRIEF, "p40t", Live(script), now_fn=NOW)
    seq = g.state["seq"]
    lines = TEX.prepare(g)
    assert "Bread from an oven somewhere." in lines and "A cart creaks past." in lines
    assert not any("decide" in x or "Zanthor" in x for x in lines)          # PC agency and invented names are dropped
    assert g.state["seq"] == seq                                            # nothing canon was written
    assert TEX.lines_for(g.store, town(g)) == lines
    g.provider = Live(lambda req: (_ for _ in ()).throw(AssertionError("a cached pack is reused")) if req.purpose == "texture"
                      else N.scripted_narrator(req))
    assert TEX.prepare(g) == lines
    g.play("I juggle")                                                     # a narrated turn
    sent = [c for c in g.provider.calls if c.purpose == "narration"]
    assert sent and "Bread from an oven somewhere." in sent[-1].messages[0]["content"]


def test_a_courtship_ends_if_either_is_matched_elsewhere():
    """A courts B while B courts C, all at full affection: B is matched once, never twice (review fix)."""
    g = game("p40g")
    here = town(g)
    a, b, c = OFF.townsfolk(g.state, g.region, here)[:3]
    st = copy.deepcopy(g.state)
    d = cal.day(st["clock"])
    for x, y in ((a, b), (b, a), (b, c), (c, b)):
        project._rel(st, x, y)["affection"] = 3
    st["entities"][a]["agenda"] = {"kind": "court", "target": b, "since": d}
    st["entities"][b]["agenda"] = {"kind": "court", "target": c, "since": d}
    for k in (a, b, c):
        st["entities"][k].pop("partner", None)
    import runtime.offscreen as O
    saved = O.AG["kinds"]["court"]["daily"]
    O.AG["kinds"]["court"]["daily"] = 1.0
    try:
        st2, _, _ = run(g, st, d, d + 3)
    finally:
        O.AG["kinds"]["court"]["daily"] = saved
    p = {k: st2["entities"][k].get("partner") for k in (a, b, c)}
    assert all(p[p[k]] == k for k in p if p[k])                          # every match is mutual
