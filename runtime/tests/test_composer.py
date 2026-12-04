"""Event composer, slice 1 (runtime/composer.py, rules/composer.json): offline, deterministic road events grown from canon.
Determinism and replay, grounding (nothing composed without a real, unforbidden source), variety over long seeded runs, the
quiet curve, and the flag-off road staying exactly the encounter table."""
import copy
import json
from pathlib import Path

import pytest

from runtime import composer as C, consequence as CQ, emergence as EM, encounters as ENC, llm, narration as N, project, region as R, seed as S, turn
from runtime.tests import test_things_m1 as TM

ROOT = Path(__file__).resolve().parents[2]
BRIEF = S.load_brief(str(ROOT / "runtime" / "tests" / "fixtures" / "brief_example.yaml"))
REP = C.CFG["repetition"]
HIST = C.CFG["history"]


REAL_CHANCE = json.loads((ROOT / "rules" / "encounters.json").read_text())["chance"]


@pytest.fixture(autouse=True)
def _quiet(monkeypatch):
    monkeypatch.setattr(turn, "CONFIRM_RISKY_DEFAULT", False)
    monkeypatch.setitem(ENC.EN, "chance", dict(REAL_CHANCE))       # conftest zeroes it for suites that are not about the road


def world(seed, visit=2):
    """A game that has walked to `visit` other towns (towns people only once the PC arrives), back where it started."""
    g = turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=TM.NOW)
    with pytest.MonkeyPatch.context() as mp:
        mp.setitem(ENC.EN, "chance", {k: 0.0 for k in REAL_CHANCE})    # setting up the world is not a road under test
        return _walked(g, visit)


def _walked(g, visit):
    home = R.settlement_of(g.region, g.state["entities"][g.pc]["loc"])
    others = [t for t in g.region["settlements"] if t["id"] != home["id"] and R.travel_minutes(g.region, home["id"], t["id"], "foot")][:visit]
    for t in others:
        g.play(f"go to {t['name']}")
        g.play(f"go to {home['name']}")
    return g, home["id"], [t["id"] for t in others]


def rumour(state, pc, town, cid="CLM-900001", text="the stranger put out the lamps at the inn"):
    state["claims"][cid] = {"id": cid, "about": pc, "statement": text, "truth": "false"}
    state.setdefault("place_claims", {}).setdefault(town, {})[cid] = {"arrived": 0, "hops": 0}


def sim(g, routes, n, rumours=True):
    """Compose n journeys offline on a copy of canon; people made are entered (and sent on their way) as the log would."""
    w = g.world()
    w.state = copy.deepcopy(g.state)
    if rumours:
        for i, (_a, b) in enumerate(routes):
            rumour(w.state, w.pc, b, f"CLM-9{i:05d}", f"the stranger did something in town number {i}")
    out = []
    w.composed_meta = []                                   # scene metadata: the one trace a plan that makes nobody (wolves) leaves
    for t in range(n):
        w.turn = t + 10
        a, b = routes[t % len(routes)]
        plan = C.compose(w, a, b)
        if plan is None:
            out.append((w.turn, None, None, None))
            continue
        events, fact = C.scene(w, plan["type"], a, b, 60)
        w.composed_meta.append(C.meta_row(plan, w.turn))
        for e in events:
            ent = (e.get("payload") or {}).get("entity")
            if e["kind"] == "create_entity":
                w.state["entities"][ent["id"]] = ent | {"status": "departed"}
        out.append((w.turn, plan, json.dumps(events, sort_keys=True), fact))
    return out


def routes_of(home, others):
    return [(home, o) for o in others] + [(o, home) for o in others]


# ---------- determinism and replay ----------

def test_same_inputs_give_identical_events():
    g, home, others = world("cmp-det")
    r = routes_of(home, others)
    one, two = sim(g, r, 120), sim(g, r, 120)
    assert one == two and any(p for _t, p, _e, _f in one)


def test_a_composed_journey_replays_from_the_log(monkeypatch):
    monkeypatch.setitem(C.CFG, "enabled", True)
    g, home, others = world("cmp-replay", visit=1)
    town = next(t for t in g.region["settlements"] if t["id"] == others[0])
    base = next(t for t in g.region["settlements"] if t["id"] == home)
    for _ in range(40):
        g.play(f"go to {town['name']}")
        g.play(f"go to {base['name']}")
    marked = [e for e in g.state["entities"].values() if isinstance(e.get("composed"), dict)]
    assert marked and all(e["composed"]["source"] == "seeded" and e.get("met_on_road") is not None for e in marked)
    assert project.records(project.replay(g.store.events())) == project.records(g.state)


# ---------- grounding ----------

def test_grounded_plans_have_real_ingredients_and_sources():
    g, home, others = world("cmp-ground")
    ing = C.ingredients(g.world(), home, others[0])
    assert ing["needs"], "the fixture town should have people short of something"
    for n in ing["needs"]:
        assert n["npc"] in g.state["entities"]
        assert n["need"]["sources"] and all(s in g.state["entities"] and g.state["entities"][s]["status"] == "alive" for s in n["need"]["sources"])
    rows = sim(g, routes_of(home, others), 200)
    kinds = {p["type"] for _t, p, _e, _f in rows if p}
    assert {"stranded", "want_meets_pc", "rumour_made_flesh"} <= kinds
    for _t, p, _e, fact in rows:
        if p and p["type"] == "rumour_made_flesh":
            assert p["ing"]["claim"] in fact
        if p and p["type"] == "want_meets_pc":
            assert p["ing"]["npc"] in g.state["entities"] and p["ing"]["item"] in fact


def test_an_unsourced_want_never_composes():
    g, home, others = world("cmp-nosrc")
    for e in g.state["entities"].values():
        if e.get("type") == "npc":
            for k in list(e.get("inventory", {})):
                if k != "copper":
                    e["inventory"][k] = 0                      # nobody anywhere has anything to sell
    assert C.ingredients(g.world(), home, others[0])["needs"] == []
    rows = sim(g, routes_of(home, others), 200)
    kinds = {p["type"] for _t, p, _e, _f in rows if p}
    assert kinds and not kinds & {"stranded", "want_meets_pc"}


def test_forbidden_goods_are_never_fetched():
    g, home, others = world("cmp-law")
    goods = sorted({n["need"]["itype"] for t in others + [home] for n in C.ingredients(g.world(), home, t)["needs"]})
    assert goods
    for t in [home] + others:                                  # every town bans every good anyone could want
        g.state["entities"][t]["laws"] = [{"id": "banned_goods", "goods": goods, "from_t": 0}]
    for t in others + [home]:
        assert [n for n in C.ingredients(g.world(), home, t)["needs"] if n["need"]["itype"] in goods] == []
    rows = sim(g, routes_of(home, others), 200)
    assert not {p["type"] for _t, p, _e, _f in rows if p} & {"stranded", "want_meets_pc"}


def test_composed_people_are_new_ids_at_the_town_and_marked():
    g, home, others = world("cmp-ids")
    w = g.world()
    plan = next(p for _t, p, _e, _f in sim(g, routes_of(home, others), 200) if p and p["type"] == "stranded")
    w.turn = 77
    events, _fact = C.scene(w, "stranded", home, others[0], 60)
    for e in events:
        ent = e["payload"]["entity"]
        assert ent["id"] not in g.state["entities"] and ent["loc"] == others[0] and ent["composed"]["plan"] == "stranded" and e["_engine"] == "encounter"
    assert plan["key"].startswith("stranded:")


# ---------- variety ----------

@pytest.mark.parametrize("seed", ["cmp-var0", "cmp-var1", "cmp-var2"])
def test_variety_caps_cooldowns_and_spread(seed):
    g, home, others = world(seed)
    rows = [(t, p) for t, p, _e, _f in sim(g, routes_of(home, others), 400) if p]
    assert len(rows) >= 40
    types = [p["type"] for _t, p in rows]
    for i in range(len(types)):
        win = types[i:i + REP["window_events"]]
        assert all(win.count(x) <= REP["plan_cap"] for x in set(win)), win           # no plan type crowds a window
    last = {}
    for t, p in rows:
        assert p["key"] not in last or t - last[p["key"]] >= HIST["cooldown_turns"], (p["key"], t)   # no same key inside its cooldown
        last[p["key"]] = t
    assert len(set(types)) >= 7 and len({p["key"] for _t, p in rows}) >= 15


# ---------- quiet ----------

def test_quiet_curve_is_zero_at_peak_or_interrupt_and_rises_then_falls_with_distance():
    peak = json.loads((ROOT / "rules" / "pacing.json").read_text())["peak_tension"]
    for since in (0, 1, 3, 50):
        assert C.quiet_p(since, peak, False) == 0.0 and C.quiet_p(since, 0.0, True) == 0.0
    assert C.quiet_p(1, 0.0, False) > C.quiet_p(4, 0.0, False) > C.quiet_p(C.CFG["quiet"]["ramp_scenes"], 0.0, False) == 0.0


def test_the_chance_of_an_event_drops_right_after_one_and_not_at_peak(monkeypatch):
    g, home, others = world("cmp-quiet")
    w = g.world()
    w.state = copy.deepcopy(g.state)
    turns = range(10, 410)

    def hits(since, tension=0.0, due=False):
        monkeypatch.setattr(C, "since_last", lambda *_a, **_k: since)
        monkeypatch.setattr(C, "tension_now", lambda _w: tension)
        monkeypatch.setattr(C, "interrupt_pending", lambda _w: due)
        out = set()
        for t in turns:
            w.turn = t
            if C.compose(w, home, others[0]):
                out.add(t)
        return out
    rested, fresh = hits(99), hits(1)
    assert len(fresh) < len(rested) and fresh <= rested                      # same rolls, a lower chance
    assert hits(1, tension=0.9) == rested and hits(1, due=True) == rested    # at peak or with something due: no extra quiet


# ---------- the flag ----------

def test_flag_off_the_road_is_the_encounter_table_exactly(monkeypatch):
    assert C.CFG["enabled"] is False
    g, home, others = world("cmp-off", visit=1)
    town = next(t for t in g.region["settlements"] if t["id"] == others[0])
    base = next(t for t in g.region["settlements"] if t["id"] == home)
    calls = []
    real_draw = ENC.draw
    monkeypatch.setattr(ENC, "draw", lambda *a: calls.append(a) or real_draw(*a))
    for name in ("pick", "compose", "scene"):
        monkeypatch.setattr(C, name, lambda *a, **k: pytest.fail("composer used with the flag off"))
    for _ in range(12):
        g.play(f"go to {town['name']}")
        g.play(f"go to {base['name']}")
    assert calls
    assert not any(isinstance(e.get("composed"), dict) for e in g.state["entities"].values())
