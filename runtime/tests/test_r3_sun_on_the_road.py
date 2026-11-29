"""R3-4: where the PC really is, for everything that asks about the sky. On a staged Realism journey canon keeps the PC's
`loc` at the inn they set out from and the walking is `time_pass`; the sun, the cold, the moon and water read the road,
not the inn (runtime/timeline.py's open_sky_at, which peoples._sunlit_minutes reads; peoples.Ctx.on_road)."""


def sunlit(g, s0, s1, ev, plan=None, a=None, b=None):
    """The sun the peoples clock charges over [a, b) (default: the turn) of the turn s0 -> s1 with events `ev`."""
    tl = TL.build(s0, s1, ev, g.pc, plan, region=g.region)
    return PEOP._sunlit_minutes(g, tl, s0["clock"] if a is None else a, s1["clock"] if b is None else b)
import pytest

from runtime import calendar as cal, difficulty as D, peoples as PEOP, project, survival as SURV, timeline as TL
from runtime.tests.test_survival_road import three_day_town
from runtime.tests.test_survival_switch import _fast, make  # noqa: F401 - autouse fixture


def staged(seed, **pro):
    g = make(seed, "realism", **pro)
    name, _dest = three_day_town(g)
    hp0, seq0 = g.state["entities"][g.pc]["hp"], g.state["seq"]
    g.play(f"I travel to {name}")
    g.play("stages")
    assert SURV.on_road(g.state, g.pc)
    return g, hp0, seq0


def sun(g, seq0):
    return [e for e in g.store.events() if e["seq"] > seq0 and e["kind"] == "damage" and e["payload"].get("source") == "sunlight"]


def test_a_clear_days_walk_burns_a_vampire_and_never_kills():
    assert cal.weather("clear0", 0)["state"] == "clear"
    g, hp0, seq0 = staged("clear0", species="vampire")
    burns = sun(g, seq0)
    assert burns and g.state["entities"][g.pc]["hp"] == hp0 - sum(e["payload"]["amount"] for e in burns) >= 1
    assert all(e["payload"]["amount"] <= PEOP.PE["sun"]["max_per_turn"] for e in burns)
    for _ in range(6):                                        # day after day on the road: worn down, never dead
        if not SURV.on_road(g.state, g.pc):
            break
        g.play("go on")
    assert g.state["entities"][g.pc]["hp"] >= 1 and g.state["entities"][g.pc].get("status", "alive") == "alive"


@pytest.mark.parametrize("seed,state", [("clear2", "overcast"), ("clear3", "rain"), ("clear8", "fog")])
def test_under_a_covered_sky_the_road_does_not_burn(seed, state):
    assert cal.weather(seed, 0)["state"] == state
    g, hp0, seq0 = staged(seed, species="vampire")
    assert not [e for e in sun(g, seq0) if cal.weather(seed, cal.day(e["t_start"]))["state"] in PEOP.PE["weather"]["covered"]]
    day0 = [e for e in sun(g, seq0) if cal.day(e["t_start"]) == 0]
    assert not day0


def test_someone_with_no_such_burden_walks_the_same_day_unburned():
    g, hp0, seq0 = staged("clear0")
    assert not sun(g, seq0)


def test_with_weaknesses_off_the_road_does_not_burn(monkeypatch):
    flags = dict(D.DF["levels"]["realism"]["flags"], weaknesses=False)
    monkeypatch.setitem(D.DF["levels"]["realism"], "flags", flags)
    g, hp0, seq0 = staged("clear0", species="vampire")
    assert not sun(g, seq0) and g.state["entities"][g.pc]["hp"] == hp0


def test_a_night_camped_on_the_road_does_not_burn_and_a_day_camped_there_does():
    g, hp0, seq0 = staged("clear0", species="vampire")
    for _ in range(6):                                        # to the next deep night, then on to full day
        if cal.date(g.state["clock"])["part"] in PEOP.PE["day_parts"]["night"]:
            break
        g.play("wait 2 hours")
    seq1, t1 = g.state["seq"], g.state["clock"]
    night_left = 0
    while cal.date(t1 + night_left + 30)["part"] in PEOP.PE["day_parts"]["night"] and night_left < 600:
        night_left += 30
    if night_left >= 60:
        g.play(f"wait {night_left // 60} hours")
        assert not sun(g, seq1)                               # camped under the night sky: no sun
    while cal.date(g.state["clock"])["part"] not in PEOP.PE["day_parts"]["day"]:
        g.play("wait 1 hour")
    seq2 = g.state["seq"]
    if cal.weather("clear0", cal.day(g.state["clock"]))["state"] == "clear":
        g.play("wait 1 hour")
        g.play("wait 1 hour")
        assert sun(g, seq2)                                   # camped by the road by day: `loc` says the inn, the sky says otherwise


def test_one_view_of_where_the_pc_is_for_every_condition():
    g, hp0, seq0 = staged("clear0", species="vampire")
    st = g.state
    inn = st["entities"][g.pc]["loc"]
    cx = PEOP.Ctx(st, g.pc, flags=D.flags(g), region=g.region, seed=g.seed, now=st["clock"], loc=inn)
    assert cx.on_road() and cx.outdoors() and cx.kind() == "road"
    assert PEOP.holds("far_from_people", cx) and not PEOP.holds("indoors", cx) and not PEOP.holds("market", cx)
    assert not PEOP.holds("water", cx) and not PEOP.holds("hostile_present", cx)
    home = make("clear0", "realism", species="vampire")       # control: at the inn, not on the road
    cy = PEOP.Ctx(home.state, home.pc, flags=D.flags(home), region=home.region, seed=home.seed, now=home.state["clock"], loc=inn)
    assert not cy.on_road() and not cy.outdoors() and cy.kind() != "road"
    # a turn begun and ended at the inn has no open sky; one begun and ended on the road is the sky's, a zero-length turn
    # included (C: was survival.open_sky_spans, [] and [(t, t)])
    assert not TL.build(home.state, home.state, [], home.pc, region=home.region).open_sky_at(home.state["clock"])
    assert TL.build(st, st, [], g.pc, region=g.region).open_sky_at(st["clock"])


# ---- a roof on the way is not the open sky (timeline.open_sky) ----

def _pass(pc, a, b, reason):
    return {"kind": "time_pass", "t_start": a, "t_end": b, "payload": {"reason": reason}, "participants": [{"id": pc, "role": "actor"}]}


def _resumed_night_at_an_inn(monkeypatch, seed="clear0"):
    """A resumed journey in one turn: walks 20:00-06:00, a bed at an inn on the way until 16:00 (day 1), turn ends there."""
    g = make(seed, "realism", species="vampire")
    monkeypatch.setattr(SURV, "on_road", lambda state, pc: True)
    d1 = cal.MIN_PER_DAY
    s0, s1 = dict(g.state, clock=20 * 60), dict(g.state, clock=d1 + 16 * 60)
    ev = [_pass(g.pc, 20 * 60, d1 + 6 * 60, f"{SURV.ROAD_WALK} to Somewhere, day 1"),
          _pass(g.pc, d1 + 6 * 60, d1 + 16 * 60, "the PC sleeps: full rest, at the inn in Somewhere")]
    return g, s0, s1, ev


def test_a_bed_at_an_inn_on_the_way_is_not_the_open_sky(monkeypatch):
    assert cal.weather("clear0", 1)["state"] == "clear"
    g, s0, s1, ev = _resumed_night_at_an_inn(monkeypatch)
    d1 = cal.MIN_PER_DAY
    spans = TL.build(s0, s1, ev, g.pc, region=g.region).open_sky(s0["clock"], s1["clock"])
    assert spans and all(not (a < d1 + 16 * 60 and b > d1 + 6 * 60) for a, b in spans), spans      # nothing overlaps the sleep
    assert sunlit(g, s0, s1, ev) == 0


def test_time_on_the_road_the_events_do_not_account_for_is_still_the_open_sky(monkeypatch):
    g, s0, s1, ev = _resumed_night_at_an_inn(monkeypatch)
    d1 = cal.MIN_PER_DAY
    s1 = dict(s1, clock=d1 + 18 * 60)                         # two hours more on the road after the bed, no event for them
    spans = TL.build(s0, s1, ev, g.pc, region=g.region).open_sky(s0["clock"], s1["clock"])
    assert (d1 + 16 * 60, d1 + 18 * 60) in spans
    assert sunlit(g, s0, s1, ev) > 0


def test_a_day_walked_in_the_sun_still_burns(monkeypatch):
    g, s0, s1, _ = _resumed_night_at_an_inn(monkeypatch)
    d1 = cal.MIN_PER_DAY
    s0, s1 = dict(s0, clock=d1 + 6 * 60), dict(s1, clock=d1 + 18 * 60)
    ev = [_pass(g.pc, d1 + 6 * 60, d1 + 18 * 60, f"{SURV.ROAD_WALK} to Somewhere, day 2")]
    assert sunlit(g, s0, s1, ev) > 300


# ---- the first turn of a journey: the roof on the way is indoors, not the departure place's sky ----

def _first_turn_from_the_market(monkeypatch):
    """Journey's first turn: the record is not yet saved (not on the road), departing the open market; walks 20:00-06:00, a bed
    at an inn until 16:00 (day 1), the turn ends there."""
    g = make("clear0", "realism", species="vampire")
    market = next(s for s in g.region["settlements"][0]["sites"] if s["kind"] == "market")["id"]
    d1 = cal.MIN_PER_DAY
    ents = dict(g.state["entities"], **{g.pc: dict(g.state["entities"][g.pc], loc=market)})
    s0, s1 = dict(g.state, clock=20 * 60, entities=ents), dict(g.state, clock=d1 + 16 * 60, entities=ents)
    ev = [_pass(g.pc, 20 * 60, d1 + 6 * 60, f"{SURV.ROAD_WALK} to Somewhere, day 1"),
          _pass(g.pc, d1 + 6 * 60, d1 + 16 * 60, "the PC sleeps: full rest, at the inn in Somewhere")]
    return g, market, s0, s1, ev


def test_first_turn_inn_sleep_is_not_sunlit_from_an_outdoor_departure(monkeypatch):
    assert cal.weather("clear0", 1)["state"] == "clear"
    g, market, s0, s1, ev = _first_turn_from_the_market(monkeypatch)
    assert not SURV.on_road(s1, g.pc)
    n = sunlit(g, s0, s1, ev)
    assert n == 0, n


def test_first_turn_day_walked_in_the_sun_still_burns(monkeypatch):
    g, market, s0, s1, _ = _first_turn_from_the_market(monkeypatch)
    d1 = cal.MIN_PER_DAY
    s0, s1 = dict(s0, clock=d1 + 6 * 60), dict(s1, clock=d1 + 18 * 60)
    ev = [_pass(g.pc, d1 + 6 * 60, d1 + 18 * 60, f"{SURV.ROAD_WALK} to Somewhere, day 2")]
    assert sunlit(g, s0, s1, ev) > 300


def test_a_camp_or_rough_sleep_in_daylight_is_not_sheltered():
    """Only a sleep under a roof (own room, common-room floor, an inn or a barn on the way) is indoors: a camp by the road,
    sleeping rough or a forced sleep by the road stays under the sky, so a vampire there still burns (review)."""
    g = make("clear0", "realism", species="vampire")
    s0, s1 = dict(g.state, clock=480), dict(g.state, clock=960)

    def sheltered(reason):
        """The turn's spans asleep under a roof, as the timeline has them (C: was survival.sheltered_spans)."""
        ev = [{"kind": "time_pass", "t_start": 480, "t_end": 960, "participants": [{"id": g.pc, "role": "actor"}],
               "payload": {"reason": reason}}]
        tl = TL.build(s0, s1, ev, g.pc, region=g.region)
        return [(a, b) for a, b, kind in tl.segments() if kind == "sleep_roofed"]
    for reason in (SURV.sleep_reason("poor", False, SURV.ROAD_CAMP), SURV.sleep_reason("poor", True, "sleeping rough"),
                   SURV.sleep_reason("poor", False, "against your will"), SURV.sleep_reason("poor", False, "by the road")):
        assert sheltered(reason) == [], reason
    for reason in (SURV.sleep_reason("full", False, "in your own room"), SURV.sleep_reason("partial", False, "on the common-room floor"),
                   SURV.sleep_reason("full", False, "at the inn in Relford"), SURV.sleep_reason("partial", False, "in a barn at Oakby")):
        assert sheltered(reason) == [(480, 960)], reason


# ---- a journey the turn finishes: the saved record is the START of the turn's view, an arrival ends it ----

def _arrival_turn(monkeypatch, to_kind, t_arrive, road=()):
    """A vampire on a saved Realism journey (clear day 0) whose turn ends the journey with a move at `t_arrive` to a site of
    `to_kind`, then goes on through to 60 minutes later (the compound 'travel there, then wait an hour'). Returns what
    `_sunlit_minutes` counts: the sun the clock charges. (survival clears the saved record only after the peoples step; the
    action's plan says the journey closes.)"""
    from runtime.tests.test_survival_switch import make as make_realism
    assert cal.weather("clear0", 0)["state"] == "clear"
    g = make_realism("clear0", "realism", species="vampire")
    monkeypatch.setattr(SURV, "on_road", lambda state, pc: True)
    inn = g.state["entities"][g.pc]["loc"]
    site = next(s for s in g.region["settlements"][0]["sites"] if s["kind"] == to_kind)["id"]
    mv = {"kind": "move", "t_start": t_arrive - 20, "t_end": t_arrive, "payload": {"entity": g.pc, "from": inn, "to": site}}
    walks = [_pass(g.pc, a, b, f"{SURV.ROAD_WALK} to Somewhere, day 1") for a, b in road]
    arrives = {"journey_after": "", "book": []}             # the plan of a turn that arrives: the journey closes with its last leg
    return lambda t0, t1: sunlit(g, dict(g.state, clock=t0), dict(g.state, clock=t1), [*walks, mv], arrives)


def test_the_wait_after_arriving_at_an_open_place_is_under_the_sky_though_the_record_is_still_saved(monkeypatch):
    sunlit = _arrival_turn(monkeypatch, "market", 9 * 60 + 20)
    assert sunlit(9 * 60, 9 * 60 + 20 + 60) == 20 + 60        # the short walk, then the hour waited at the open market


def test_the_wait_after_arriving_indoors_is_not_sunlit(monkeypatch):
    sunlit = _arrival_turn(monkeypatch, "inn", 9 * 60 + 20)
    assert sunlit(9 * 60, 9 * 60 + 20 + 60) == 0              # arrived under a roof: nothing after (the walk is judged where it ends)


def test_the_time_on_the_road_before_the_arrival_is_still_the_sky(monkeypatch):
    sunlit = _arrival_turn(monkeypatch, "inn", 12 * 60, road=[(9 * 60, 12 * 60 - 20)])    # the road's own span: a day's walking
    assert sunlit(9 * 60, 12 * 60 + 60)== 3 * 60 - 20    # the road before the last leg; the leg and the hour after end under a roof


# ---- a forced sleep on the road is the open sky: only a sleep under a roof is sheltered (timeline.open_sky) ----

def _road_sleep(monkeypatch, reason, a=8 * 60, b=14 * 60):
    """A vampire on an open journey that set out from an inn, asleep on the road 08:00-14:00 of a clear day 0, the whole turn."""
    assert cal.weather("clear0", 0)["state"] == "clear"
    g = make("clear0", "realism", species="vampire")
    inn = g.state["entities"][g.pc]["loc"]
    assert g.state["entities"][inn]["kind"] == SURV.SV["lodging_kind"]
    monkeypatch.setattr(SURV, "on_road", lambda state, pc: True)
    s0, s1 = dict(g.state, clock=a), dict(g.state, clock=b)
    ev = [_pass(g.pc, a, b, reason)]
    return sunlit(g, s0, s1, ev)


def test_a_forced_sleep_on_the_road_by_day_is_under_the_sky(monkeypatch):
    assert _road_sleep(monkeypatch, SURV.sleep_reason("poor", False, "against your will")) == 6 * 60
    assert _road_sleep(monkeypatch, SURV.sleep_reason("poor", True, "against your will")) == 6 * 60


@pytest.mark.parametrize("where", ["in your own room", "on the common-room floor", "at the inn in Relford", "in a barn at Oakby"])
def test_a_sleep_under_a_roof_on_the_way_is_still_not_sunlit(monkeypatch, where):
    assert _road_sleep(monkeypatch, SURV.sleep_reason("partial", False, where)) == 0


def test_exhaustion_on_the_road_by_day_still_burns_a_vampire(monkeypatch):
    """End to end: the journey set out from an inn; on a clear morning on the road exhaustion drops the PC asleep for hours
    (survival's forced sleep, checked by peoples.tail): the sun burns them through it."""
    from runtime.tests.test_survival_needs import _force_sleep
    g, hp0, seq0 = staged("clear0", species="vampire")
    assert g.state["entities"][g.state["entities"][g.pc]["loc"]]["kind"] == SURV.SV["lodging_kind"]
    day = PEOP.PE["day_parts"]["day"]
    for _ in range(30):
        t = g.state["clock"]
        if cal.date(t)["part"] in day and cal.date(t + 400)["part"] in day and cal.weather("clear0", cal.day(t))["state"] == "clear":
            break
        g.play("wait 1 hour")
    assert SURV.on_road(g.state, g.pc)
    seq1 = g.state["seq"]
    _force_sleep(monkeypatch)
    g.play("wait 10 minutes")
    slept = [e for e in g.store.events(seq1 + 1) if e["kind"] == "time_pass" and "against your will" in e["payload"]["reason"]]
    assert slept and SURV.on_road(g.state, g.pc)
    assert [e for e in sun(g, seq1) if e["t_start"] >= slept[0]["t_end"]], "a day asleep on the open road did not burn"


def test_a_burn_in_a_forced_sleep_on_the_road_is_a_wound_like_any_other(monkeypatch):
    """The burn the peoples tail adds over survival's forced sleep (after the conditions step ran) becomes its condition
    as the main pass's damage does: an active wound with a healing time, so it heals, mends and slows like the rest. The
    damage of the main pass still makes exactly one condition each (no double wound)."""
    from runtime.tests.test_survival_needs import _force_sleep
    g, hp0, seq0 = staged("clear0", species="vampire")
    day = PEOP.PE["day_parts"]["day"]
    for _ in range(30):
        t = g.state["clock"]
        if cal.date(t)["part"] in day and cal.date(t + 400)["part"] in day and cal.weather("clear0", cal.day(t))["state"] == "clear":
            break
        g.play("wait 1 hour")
    seq1 = g.state["seq"]
    _force_sleep(monkeypatch)
    g.play("wait 10 minutes")
    ev = g.store.events(seq1 + 1)
    slept = [e for e in ev if e["kind"] == "time_pass" and "against your will" in e["payload"]["reason"]]
    assert slept
    burns = sun(g, seq1)
    late = [e for e in burns if e["t_start"] >= slept[0]["t_end"]]
    assert late, "a day asleep on the open road did not burn"
    made = [e for e in ev if e["kind"] == "condition" and e["payload"]["why"] == "damage"]
    conds = g.state["entities"][g.pc]["conditions"]
    for b in burns:                                          # the tail's burn and the main pass's alike: one condition each
        assert [e["payload"]["cid"] for e in made].count(f"c{b['seq']}") == 1, (b, made)
    for b in late:
        c = conds[f"c{b['seq']}"]
        assert c["status"] == "active" and c["heals_t"] > b["t_start"] and c["since"] == b["t_start"]
    assert len(made) == len({e["payload"]["cid"] for e in made})
    assert project.records(project.replay(g.store.events())) == project.records(g.state)


def _clear_day_on_the_road():
    g, hp0, seq0 = staged("clear0", species="vampire")
    day = PEOP.PE["day_parts"]["day"]
    for _ in range(30):
        t = g.state["clock"]
        if cal.date(t)["part"] in day and cal.date(t + 400)["part"] in day and cal.weather("clear0", cal.day(t))["state"] == "clear":
            break
        g.play("wait 1 hour")
    assert SURV.on_road(g.state, g.pc)
    return g


def test_the_sun_cap_is_the_turns_not_each_clock_pass(monkeypatch):
    """A sunlit wait and the forced sleep survival adds after it are two passes of the peoples clock in ONE turn (step,
    then tail): together they never burn past the per-turn cap."""
    from runtime.tests.test_survival_needs import _force_sleep
    g = _clear_day_on_the_road()
    seq1 = g.state["seq"]
    _force_sleep(monkeypatch)
    g.play("wait 10 minutes")
    turn = g.store.events(seq1 + 1)
    slept = [e for e in turn if e["kind"] == "time_pass" and "against your will" in e["payload"]["reason"]]
    burns = sun(g, seq1)
    assert slept and {e["turn"] for e in burns} == {slept[0]["turn"]}
    assert [e for e in burns if e["t_start"] < slept[0]["t_end"]], "the step's own pass did not burn"
    assert sum(e["payload"]["amount"] for e in burns) <= PEOP.PE["sun"]["max_per_turn"], burns


def test_one_long_sunlit_pass_still_reaches_the_cap():
    g = _clear_day_on_the_road()
    seq1 = g.state["seq"]
    g.play("wait 2 hours")
    burns = sun(g, seq1)
    assert sum(e["payload"]["amount"] for e in burns) == PEOP.PE["sun"]["max_per_turn"], burns


# ---- turned out by the keeper: the sleep is against the wall outside, though `loc` stays the inn ----

def test_a_sleep_turned_out_by_the_keeper_is_under_the_sky(monkeypatch):
    """Realism: an innkeeper who distrusts the PC turns them out (survival.sleep_quality), and `loc` stays the inn; the
    sleep 08:00-14:00 of a clear day is against the wall outside, so a vampire there is in the sun (review)."""
    from runtime import relationships as REL
    assert cal.weather("clear0", 0)["state"] == "clear"
    g = make("clear0", "realism", species="vampire")
    inn = g.state["entities"][g.pc]["loc"]
    assert g.state["entities"][inn]["kind"] == SURV.SV["lodging_kind"] and not SURV.on_road(g.state, g.pc)
    keeper = {"id": "npc_keeper", "role": SURV.SV["keeper_role"]}
    monkeypatch.setattr(REL, "axes", lambda state, a, b: {"trust": -1})
    s0, s1 = dict(g.state, clock=8 * 60), dict(g.state, clock=14 * 60)
    reason = SURV.sleep_reason(*SURV.sleep_quality(s0, g.pc, g.seed, g.region, [keeper], s0["clock"]))
    assert "against the wall outside" in reason, reason
    ev = [_pass(g.pc, 8 * 60, 14 * 60, reason)]
    tl = TL.build(s0, s1, ev, g.pc, region=g.region)
    assert tl.segments() == [(8 * 60, 14 * 60, "sleep_open")]
    assert tl.open_sky(8 * 60, 14 * 60) == [(8 * 60, 14 * 60)]
    assert sunlit(g, s0, s1, ev) == 6 * 60
    # the common-room floor, with the keeper's leave, is still under the inn's roof
    monkeypatch.setattr(REL, "axes", lambda state, a, b: {"trust": 0})
    floor = SURV.sleep_reason(*SURV.sleep_quality(s0, g.pc, g.seed, g.region, [keeper], s0["clock"]))
    assert sunlit(g, s0, s1, [_pass(g.pc, 8 * 60, 14 * 60, floor)]) == 0
