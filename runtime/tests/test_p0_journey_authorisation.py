"""P0-1: a journey on Realism is held to the same rules as any other move (survival.journey_outcome, mechanics._move).

Setting out, the PC cannot walk out through a door held shut; arriving, the destination must let the PC in
(consistency.entry) at the time the arrival stage ends, as canon stands when that stage is walked: a banishment begun
while the PC camps on the road keeps them out. A refused journey writes nothing and leaves the PC where they were.
Oracles: the event log and projected state; dice forced, offline narrator.
"""
from runtime import referee as RF, region as R, survival as SURV, things as T, watch as W
from runtime.tests import test_p39_watch as P39
from runtime.tests.test_survival_switch import _fast, make  # noqa: F401 - autouse fixture


def town_at(g, minutes):
    home = R.settlement_of(g.region, g.state["entities"][g.pc]["loc"])
    opts = sorted((abs(SURV._path(g.region, home["id"], s["id"])[-1][1] - minutes), s["name"], s["id"]) for s in g.region["settlements"]
                  if s["id"] != home["id"] and SURV._path(g.region, home["id"], s["id"]))
    return opts[0][1], opts[0][2]


def town_of(g):
    return R.settlement_of(g.region, g.state["entities"][g.pc]["loc"])["id"]


def open_case(g):
    P39.crime(g, "damage", witnesses=P39.npcs(g, 2))
    g.play("wait 10 minutes")
    return W.cases(g.state, g.pc)[0]


def banish(g, case, town, days=30):
    st, n, t = g.state, g.store.last_turn() + 1, g.state["clock"]
    g._triples = []
    ev = W.sentence_ev(st, case, "banished", g.pc, town, t, t + int(days * 1440))
    st, e = g._raw(st, ev["kind"], ev["payload"], t, t, n, changes=[tuple(c.values()) for c in ev["changes"]], parts=[(g.pc, "target")])
    g.store.commit_turn(request_id=None, turn=n, base_seq=g.state["seq"], events=[e], scene_text="(staged)", segments=[],
                        scene_meta={}, usage=[], response={})
    g.memory.after_commit(g._triples)
    g.state = st


def pc_moves(g, seq0):
    return [e for e in g.store.events() if e["seq"] > seq0 and e["kind"] == "move" and e["payload"]["entity"] == g.pc]


def test_a_journey_does_not_walk_out_through_a_held_door(monkeypatch):
    g = make("p0-1-door", "realism")
    inn = g.state["entities"][g.pc]["loc"]
    monkeypatch.setattr(RF, "roll", lambda seed, turn_, index=0: [6, 6])
    g.play("I break a leg off the table.")
    g.play("I wedge the table leg under the door.")
    assert T.hold_words(g.state, inn)
    name, _dest = town_at(g, 0)
    seq0 = g.state["seq"]
    g.play(f"I travel to {name}")
    r = g.play("yes")
    assert g.state["entities"][g.pc]["loc"] == inn and not pc_moves(g, seq0) and not SURV.on_road(g.state, g.pc)
    assert "You cannot walk out" in r.text and "wedged shut" in r.text
    assert not [e for e in g.store.events() if e["seq"] > seq0 and e["kind"] == "time_pass"
                and str(e["payload"].get("reason", "")).startswith("the PC is on the road")]
    assert T.hold_words(g.state, inn)                                         # nothing freed the door


def test_a_journey_does_not_enter_a_town_the_pc_is_banished_from():
    g = make("p0-1-ban", "realism")
    name, dest = town_at(g, 0)
    home = town_of(g)
    banish(g, open_case(g), dest)
    seq0 = g.state["seq"]
    g.play(f"I travel to {name}")
    r = g.play("yes")
    assert town_of(g) == home and not pc_moves(g, seq0) and "banished from" in r.text
    # control: the same journey, not banished, arrives
    c = make("p0-1-ban", "realism")
    open_case(c)
    c.play(f"I travel to {name}")
    c.play("yes")
    assert town_of(c) == dest


def test_a_banishment_begun_on_the_road_is_judged_when_the_arrival_stage_is_walked():
    g = make("p0-1-mid", "realism")
    name, dest = town_at(g, 26 * 60)
    case = open_case(g)
    g.play(f"I travel to {name}")
    g.play("stages")
    assert SURV.on_road(g.state, g.pc)
    banish(g, case, dest)
    seq0 = g.state["seq"]
    texts = []
    for _ in range(6):
        texts.append(g.play("go on").text)
        if "cannot go in" in texts[-1]:
            break
    assert town_of(g) != dest and not pc_moves(g, seq0) and "banished from" in texts[-1]
    assert SURV.on_road(g.state, g.pc)                                        # still camped on the road: turn back, or wait it out


def test_the_arrival_is_judged_at_the_time_the_stage_ends_not_when_it_starts():
    """A banishment that runs out while the PC walks does not keep them out: the entry check uses the arrival time."""
    g = make("p0-1-time", "realism")
    name, dest = town_at(g, 0)
    case = open_case(g)
    walk = SURV._path(g.region, town_of(g), dest)[-1][1]
    st, n, t = g.state, g.store.last_turn() + 1, g.state["clock"]
    until = t + max(30, walk // 2)
    g._triples = []
    ev = W.sentence_ev(st, case, "banished", g.pc, dest, t, until)
    st, e = g._raw(st, ev["kind"], ev["payload"], t, t, n, changes=[tuple(c.values()) for c in ev["changes"]], parts=[(g.pc, "target")])
    g.store.commit_turn(request_id=None, turn=n, base_seq=g.state["seq"], events=[e], scene_text="(staged)", segments=[],
                        scene_meta={}, usage=[], response={})
    g.memory.after_commit(g._triples)
    g.state = st
    g.play(f"I travel to {name}")
    g.play("yes")
    assert town_of(g) == dest


def test_turning_back_into_a_town_the_pc_was_banished_from_on_the_road_is_refused():
    g = make("p0-1-back", "realism")
    name, dest = town_at(g, 26 * 60)
    home = town_of(g)
    case = open_case(g)
    g.play(f"I travel to {name}")
    g.play("stages")
    assert SURV.on_road(g.state, g.pc)
    banish(g, case, home)
    seq0 = g.state["seq"]
    r = g.play("turn back")
    assert "cannot go back in" in r.text and "banished from" in r.text, r.text
    assert SURV.on_road(g.state, g.pc) and not [e for e in g.store.events() if e["seq"] > seq0 and e["kind"] == "time_pass"
                                                 and str(e["payload"].get("reason", "")).startswith("the PC is on the road")]


def test_a_town_on_the_way_the_pc_is_banished_from_gives_no_bed_or_barn():
    """Where a day's walk ends at a town the PC may not enter, they camp outside it instead."""
    for seed in ("p0-1-mid", "road47", "p0-1-way"):
        g = make(seed, "realism")
        name, dest = town_at(g, 26 * 60)
        here = town_of(g)
        stops = [s for s, _m, _t in SURV._path(g.region, here, dest)[1:-1]]
        if stops:
            break
    assert stops, "fixture changed: no route with a town on the way"
    case = open_case(g)
    for s in stops:
        banish(g, case, s)
    g.play(f"I travel to {name}")
    r = g.play("yes")
    nights = [e["payload"]["reason"] for e in g.store.events() if e["kind"] == "time_pass" and e["turn"] == g.store.last_turn()
              and str(e["payload"].get("reason", "")).startswith("the PC sleeps")]
    assert nights and not any("at the inn in" in n or "in a barn at" in n for n in nights), nights


def test_turning_back_is_judged_when_the_pc_gets_back():
    """A banishment from home that runs out while the PC walks back does not keep them out."""
    g = make("p0-1-back", "realism")
    name, dest = town_at(g, 26 * 60)
    home = town_of(g)
    case = open_case(g)
    g.play(f"I travel to {name}")
    g.play("stages")
    assert SURV.on_road(g.state, g.pc)
    banish(g, case, home, days=0.05)                                         # 72 minutes: over long before the walk back ends
    r = g.play("turn back")
    assert "cannot go back in" not in r.text and not SURV.on_road(g.state, g.pc), r.text


# ---------- round 2: a ban, a curfew or a hold that begins on the road, played to the end ----------

def _inside(g, town):
    """Is the PC in `town` or any place inside it, by canon?"""
    return town_of(g) == town


def _commit(g, kind, payload, parts=(), changes=()):
    st, n, t = g.state, g.store.last_turn() + 1, g.state["clock"]
    g._triples = []
    st, e = g._raw(st, kind, payload, t, t, n, parts=parts, changes=changes, summary="staged")
    g.store.commit_turn(request_id=None, turn=n, base_seq=g.state["seq"], events=[e], scene_text="(staged)", segments=[],
                        scene_meta={}, usage=[], response={})
    g.memory.after_commit(g._triples)
    g.state = st


def _on_the_road(seed="p0-1-mid"):
    g = make(seed, "realism")
    name, dest = town_at(g, 26 * 60)
    home = town_of(g)
    case = open_case(g)
    g.play(f"I travel to {name}")
    g.play("stages")
    assert SURV.on_road(g.state, g.pc)
    return g, name, dest, home, case


def test_a_ban_met_on_the_road_is_told_at_the_next_stop_refused_at_the_gate_and_the_journey_still_ends():
    g, name, dest, home, case = _on_the_road()
    banish(g, case, dest)
    seq0, said, entered = g.state["seq"], [], False
    for _ in range(8):                                       # every remaining stage, and the gate more than once
        said.append(g.play("go on").text)
        entered |= _inside(g, dest)
    assert not entered and not pc_moves(g, seq0)             # (a) never in the banned town, nor anywhere inside it
    first_stop = next((x for x in said if "Go on, rest here, or turn back?" in x), None)
    if first_stop:                                           # (b) a stop before the gate says so at once
        assert "banished from" in first_stop and "turned away" in first_stop
    gate = [x for x in said if "cannot go in" in x]
    assert gate and all("banished from" in x and "still on the road" in x for x in gate)
    clock = g.state["clock"]
    assert "cannot go in" in g.play("go on").text and g.state["clock"] == clock    # asking again walks nothing, costs nothing
    r = g.play("turn back")                                  # (c) the journey closes: back where it began
    for _ in range(6):
        if not SURV.on_road(g.state, g.pc):
            break
        r = g.play("turn back")
    assert not SURV.on_road(g.state, g.pc) and town_of(g) == home and "cannot" not in r.text


def test_a_ban_met_on_the_road_can_be_waited_out_outside_the_gate():
    g, name, dest, home, case = _on_the_road()
    banish(g, case, dest, days=3)
    for _ in range(8):
        if "cannot go in" in g.play("go on").text:
            break
    assert SURV.on_road(g.state, g.pc) and not _inside(g, dest)
    until = g.state["entities"][g.pc]["banned"][dest]
    for _ in range(12):                                      # camped outside: time passes there, never inside
        if g.state["clock"] > until:
            break
        g.play("wait until morning")
        assert not _inside(g, dest)
    assert g.state["clock"] > until
    for _ in range(4):
        if not SURV.on_road(g.state, g.pc):
            break
        g.play("go on")
    assert _inside(g, dest) and not SURV.on_road(g.state, g.pc)


def test_a_curfew_begun_on_the_road_turns_the_pc_away_at_the_gate_and_the_journey_still_ends():
    from runtime import calendar as cal, factions as FAC
    g, name, dest, home, case = _on_the_road("road47")      # a village: a waypoint keeps no curfew
    assert g.state["entities"][dest]["kind"] != "waypoint"
    fac = next(k for k, e in sorted(g.state["entities"].items()) if e.get("type") == "faction")
    law = dict(FAC.FR["laws"]["watch"], by=fac, from_t=g.state["clock"])
    law["parts"] = sorted({cal.date(m)["part"] for m in range(0, 1440, 30)})      # every hour, so the test does not hang on the clock
    assert law["id"] == "curfew"
    _commit(g, "faction", {"faction": fac, "step": "law"}, changes=[(dest, "laws", "set", g.state["entities"][dest].get("laws"), [law])])
    seq0, said = g.state["seq"], []
    for _ in range(8):
        said.append(g.play("go on").text)
        assert not _inside(g, dest)
    assert not pc_moves(g, seq0) and any("cannot go in" in x and "curfew" in x for x in said)
    for _ in range(6):
        if not SURV.on_road(g.state, g.pc):
            break
        g.play("turn back")
    assert not SURV.on_road(g.state, g.pc) and town_of(g) == home


def test_a_door_held_at_home_while_the_pc_is_on_the_road_keeps_them_out_on_the_way_back(monkeypatch):
    """A hold begun mid-journey: the PC's own door, wedged from inside after they left, does not open to them on return."""
    g = make("p0-1-door", "realism")
    inn = g.state["entities"][g.pc]["loc"]
    name, dest = town_at(g, 26 * 60)
    g.play(f"I travel to {name}")
    g.play("stages")
    assert SURV.on_road(g.state, g.pc)
    monkeypatch.setattr(T, "hold", lambda state, loc: ({"id": "x", "name": "the door", "state": {"held": "fast"}}, None) if loc == inn else None)
    r = g.play("turn back")
    assert "cannot go back in" in r.text and "holds it shut" in r.text and SURV.on_road(g.state, g.pc)
    monkeypatch.undo()
    for _ in range(6):
        if not SURV.on_road(g.state, g.pc):
            break
        g.play("turn back")
    assert not SURV.on_road(g.state, g.pc) and g.state["entities"][g.pc]["loc"] == inn
