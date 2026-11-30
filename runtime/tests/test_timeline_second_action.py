"""Timeline step B5 (docs/working/TURN_TIMELINE_PLAN_2026-11-20.md): a second action of the turn is read against the
turn's timeline after the first (`timeline.state_after`): the journey closed or still open at the end of the first action
and the PC where it left them. survival.after_first, its hand-built view, is gone.

Owner condition 4, equivalence: "A and then B" in one turn and A, then B, as two turns give equivalent outcomes for the PC
(where they are, the road, the body's clocks, hit points, pack, and the PC's own events), for a journey's arrival or a walk
home followed by a sleep or a wait, and for staying put (in town or on an open road) followed by a sleep.

Documented exclusions, where the split itself adds decisions or events:
- other people's movements: the world's life runs once per turn, so the split turn has its own (NPC moves are not compared);
- a forage as the second action: it is an attempt with its own roll, never chained behind a first action; the compound
  turn leaves it "Not yet done", and sent alone afterwards it gives what the split gives (compared below);
- a journey named as the second action, and any move on an open road: asked or refused, never walked unasked
  (test_survival_road.py, test_survival_triage_b.py).
"""
from __future__ import annotations

import pytest

from runtime import survival as SURV, timeline as TL
from runtime.tests.test_survival_road import FAR_SEED, _staged_from_the_inn, journey, stock_up
from runtime.tests.test_survival_switch import _fast, make, rec, replays, site  # noqa: F401 - autouse fixture


def _pc_events(g, s0):
    out = []
    for e in g.store.events(s0 + 1):
        p = e.get("payload") or {}
        if e["kind"] == "move" and p.get("entity") != g.pc:
            continue                                   # other people's comings and goings: per-turn world life (excluded)
        if e["kind"] not in ("time_pass", "consume", "discover", "move", "damage", "heal", "transfer"):
            continue
        if e["kind"] != "move" and not any(x["id"] == g.pc for x in e.get("participants", [])):
            continue
        out.append((e["kind"], e["t_start"], e["t_end"], p.get("reason") or p.get("itype") or p.get("to"), p.get("qty"), p.get("amount")))
    return out


def outcome(g, s0):
    """What the PC's turn(s) came to: comparable between a compound turn and the same actions split."""
    ent, r = g.state["entities"][g.pc], rec(g)
    fed, rest = SURV.loads_at(r, g.state["clock"], g.state, g.pc)
    return {"loc": ent["loc"], "hp": ent.get("hp"), "inventory": ent.get("inventory"), "conditions": ent.get("conditions"),
            "clock": g.state["clock"], "on_road": SURV.on_road(g.state, g.pc),
            "loads": (round(fed, 2), round(rest, 2)),
            "stages": (SURV.stage_of(fed, SURV.H["stages"]), SURV.stage_of(rest, SURV.F["stages"])),
            "record": {k: r.get(k) for k in ("meal", "slept", "harm", "collapses", "journey")},
            "events": _pc_events(g, s0)}


def _walk_home():
    g = make(FAR_SEED, "realism")
    inn = _staged_from_the_inn(g)                       # one day walked from the inn, the journey open
    return g, f"I travel to {inn['name']}"              # turning back: a day walked home, no move


def _last_stage():
    g = make(FAR_SEED, "realism")
    stock_up(g, 4)
    name, _dest, _q, _r = journey(g, "stages")
    for _ in range(8):                                 # on to the stage that arrives
        j = SURV.journey(rec(g))
        if j["total"] - j["done"] <= SURV.RD["stage_hours"] * 60 + SURV.RD["stretch_minutes"]:
            break
        g.play("go on")
    assert SURV.on_road(g.state, g.pc)
    return g, f"I travel to {name}"                     # the arrival move ends the journey


def _on_the_road():
    g = make(FAR_SEED, "realism")
    _staged_from_the_inn(g)
    return g, "I check my inventory"                    # stay put on the open road


def _in_town():
    g = make(FAR_SEED, "realism")
    g.play(f"I go to {site(g, 'inn')['name']}")
    return g, "I check my inventory"                    # stay put at the inn


CASES = {
    "walk_home_then_sleep": (_walk_home, "I sleep 8 hours."),
    "walk_home_then_wait": (_walk_home, "I wait 3 hours."),
    "arrive_then_sleep": (_last_stage, "I sleep 8 hours."),
    "arrive_then_wait": (_last_stage, "I wait 3 hours."),
    "stay_on_the_road_then_sleep": (_on_the_road, "I sleep 8 hours."),
    "stay_in_town_then_sleep": (_in_town, "I sleep 8 hours."),
}


@pytest.mark.parametrize("case", sorted(CASES))
def test_a_then_b_in_one_turn_equals_a_and_b_in_two(case):
    setup, b = CASES[case]
    (g1, a), (g2, a2) = setup(), setup()
    assert a == a2 and outcome(g1, 0) == outcome(g2, 0)        # the two campaigns start the same
    s1, s2 = g1.state["seq"], g2.state["seq"]
    r = g1.play(f"{a} and then {b}")
    assert "Not yet done" not in r.text, r.text
    g2.play(a)
    g2.play(b)
    one, two = outcome(g1, s1), outcome(g2, s2)
    assert one == two
    assert any(k == "time_pass" for k, *_ in one["events"])
    assert replays(g1) and replays(g2)


def test_the_sleep_after_an_arrival_is_the_towns_and_the_one_on_the_road_a_camp():
    """The cases above are the ones where the second action's view matters: a sleep after the journey closed is not a camp,
    one on a road still open is."""
    for setup, camp in ((_walk_home, False), (_last_stage, False), (_on_the_road, True)):
        g, a = setup()
        s0 = g.state["seq"]
        g.play(f"{a} and then I sleep 8 hours.")
        sleeps = [e["payload"]["reason"] for e in g.store.events(s0 + 1)
                  if e["kind"] == "time_pass" and e["payload"]["reason"].startswith("the PC sleeps")]
        assert sleeps and (SURV.ROAD_CAMP in sleeps[-1]) is camp, (setup.__name__, sleeps)
        assert SURV.on_road(g.state, g.pc) is camp


@pytest.mark.parametrize("setup", [_walk_home, _last_stage])
def test_a_forage_after_an_arrival_waits_for_its_own_turn_then_equals_the_split(setup):
    """Exclusion (condition 4): a forage is its own attempt and never chained. The compound turn leaves it undone and charges
    nothing for it; sent alone it then gives exactly what the split turns give."""
    (g1, a), (g2, _a) = setup(), setup()
    s1, s2 = g1.state["seq"], g2.state["seq"]
    r = g1.play(f"{a} and then I forage for food.")
    assert "Not yet done" in r.text
    g2.play(a)
    assert outcome(g1, s1) == outcome(g2, s2)
    g1.play("I forage for food.")
    g2.play("I forage for food.")
    assert outcome(g1, s1) == outcome(g2, s2) and replays(g1)


# ---------- the view itself ----------

def _plan(journey_after):
    return type("Out", (), {"survival_plan": {"journey_after": journey_after, "book": []}})()


def test_state_after_reads_the_journey_the_timeline_ends_with():
    g = make(FAR_SEED, "realism")
    _staged_from_the_inn(g)
    st, j = g.state, rec(g)["journey"]
    tl_none = TL.build(st, st, [], g.pc, None, region=g.region)
    assert TL.state_after(tl_none, st) is st                          # nothing closed or moved on: canon as staged
    closed = TL.build(st, st, [], g.pc, _plan("").survival_plan, region=g.region)
    view = TL.state_after(closed, st)
    assert not closed.open_at_end and not SURV.on_road(view, g.pc) and SURV.on_road(st, g.pc)
    assert view["entities"] is st["entities"] and SURV.record(view, g.pc) == {k: v for k, v in rec(g).items() if k != "journey"}
    on = j.split("|")
    on[3] = str(int(on[3]) + 60)
    further = "|".join(on)
    going = TL.build(st, st, [], g.pc, _plan(further).survival_plan, region=g.region)
    assert going.open_at_end and SURV.record(TL.state_after(going, st), g.pc)["journey"] == further
    assert SURV.record(st, g.pc)["journey"] == j                        # read-only: the staged state is untouched
    for tl in (tl_none, closed, going):
        assert tl.loc_at(tl.t1) == st["entities"][g.pc]["loc"]


def test_survival_keeps_no_hand_built_second_action_view():
    assert not hasattr(SURV, "after_first")
    assert not hasattr(SURV, "open_sky_spans") and not hasattr(SURV, "sheltered_spans")


# ---------- the first action's booked costs come before the second action (review) ----------

def _two_days_home():
    """Two stages out from the inn with one loaf left, then turning back: two days walked home, a night out, a toll paid
    and the last loaf eaten on the way (the plan's bookings)."""
    g = make(FAR_SEED, "realism")
    inn = _staged_from_the_inn(g)
    g.play("go on")
    assert SURV.on_road(g.state, g.pc) and g.state["entities"][g.pc]["inventory"].get("bread") == 1
    return g, f"I travel to {inn['name']}"


@pytest.mark.parametrize("b", ["I give the bread to the innkeeper.", "I give 12 copper to the innkeeper."])
def test_a_gift_after_the_walk_home_sees_the_pack_after_the_road_took_its_due(b):
    """The walk home books the last loaf eaten overnight and a toll; a gift sent behind it in the same turn is read after
    them, so it can neither give away the eaten loaf (the meal then refused, unnarrated) nor the coin the toll took."""
    (g1, a), (g2, _a) = _two_days_home(), _two_days_home()
    s1, s2 = g1.state["seq"], g2.state["seq"]
    g1.play(f"{a} and then {b}")
    g2.play(a)
    g2.play(b)
    one, two = outcome(g1, s1), outcome(g2, s2)
    ate = [x for x in one["events"] if x[0] == "consume" and x[3] == "bread"]
    toll = [x for x in one["events"] if x[0] == "consume" and x[3] == "copper"]
    assert len(ate) == 1 and len(toll) == 1, one["events"]
    assert not any(x[0] == "transfer" for x in one["events"]), one["events"]
    assert one == two
    assert replays(g1)
    eats = [e for e in g1.store.events(s1 + 1) if e["kind"] == "consume" and e["payload"].get("itype") == "bread"]
    assert len(eats) == 1                                  # booked once, never charged again by survival
