"""Phase 47: the road as a hardship in Realism, and what hunger does when it is ignored.

A journey between settlements is walked by day-stages: each night a camp (an inn where the day ends at a town that has one),
food from the pack (or foraged), the weather and the odd road event, all as ordinary events. Preparation shows on arrival;
the player can go by stages, stop, go on or turn back, and every stage replays. Starving ends in a collapse and a rescue
that costs coin and leaves a real debt, never in death."""
import re

import pytest

from runtime import mechanics as M, project, region as R, survival as SURV
from runtime.tests.test_survival_switch import _fast, make, nearest_town, rec, replays, site  # noqa: F401 - autouse fixture

FAR_SEED = "road47"


def three_day_town(g):
    home = R.settlement_of(g.region, g.state["entities"][g.pc]["loc"])
    opts = sorted((abs(SURV._path(g.region, home["id"], s["id"])[-1][1] - 26 * 60), s["name"], s["id"])
                  for s in g.region["settlements"] if s["id"] != home["id"] and SURV._path(g.region, home["id"], s["id"]))
    return opts[0][1], opts[0][2]


def journey(g, answer="yes"):
    name, dest = three_day_town(g)
    q = g.play(f"I travel to {name}")
    assert q.kind == "confirm" and "Go straight through?" in q.text
    r = g.play(answer)
    return name, dest, q, r


def stock_up(g, loaves, torches=1):
    g.play(f"I go to {site(g, 'market')['name']}")
    for _ in range(loaves):
        g.play("I buy a loaf of bread")
    for _ in range(torches):
        g.play("I buy a torch")


def test_a_prepared_and_an_unprepared_traveller_arrive_in_different_states():
    prep, bare = make(FAR_SEED, "realism"), make(FAR_SEED, "realism")
    stock_up(prep, 4)
    stock_up(bare, 0, 0)
    name, dest, q1, r1 = journey(prep)
    _, _, q2, r2 = journey(bare)
    assert "you carry food for 4 days" in q1.text and "you carry no food" in q2.text
    for g, r in ((prep, r1), (bare, r2)):
        assert g.state["entities"][g.pc]["loc"] == dest and rec(g).get("journey") is None
        assert re.search(r"(\w+) days? of walking", r.text) and replays(g)
    eaten = lambda g: [e for e in g.store.events() if e["kind"] == "consume" and e["payload"]["itype"] == "bread" and e["turn"] == g.store.last_turn()]
    assert eaten(prep) and prep.state["entities"][prep.pc]["inventory"].get("bread", 0) < 4
    stages = [n for n, _ in SURV.H["stages"]]
    assert stages.index(rec(prep)["fed_stage"]) <= stages.index(rec(bare)["fed_stage"])
    assert rec(prep)["fed"] < rec(bare)["fed"] or len(eaten(prep)) > len(eaten(bare))
    move = [e for e in prep.store.events() if e["kind"] == "move" and e["payload"]["entity"] == prep.pc][-1]
    assert move["payload"]["to"] == dest and move["t_end"] == prep.state["clock"] or move["t_end"] <= prep.state["clock"]
    nights = [e for e in prep.store.events() if e["kind"] == "time_pass" and e["payload"]["reason"].startswith("the PC sleeps")
              and e["turn"] == prep.store.last_turn()]
    assert nights                                                             # a three-day road has nights out


def test_the_question_is_asked_once_and_anything_else_stays():
    g = make(FAR_SEED, "realism")
    name, dest = three_day_town(g)
    here = g.state["entities"][g.pc]["loc"]
    assert g.play(f"I travel to {name}").kind == "confirm"
    g.play("I look around.")
    assert g.state["entities"][g.pc]["loc"] == here and rec(g).get("journey") is None
    within = site(g, "market")["name"]
    assert g.play(f"I go to {within}").kind == "turn"                          # a walk across town asks nothing


def test_by_stages_each_day_ends_with_a_choice_and_every_stage_replays():
    g = make(FAR_SEED, "realism")
    stock_up(g, 3)
    name, dest, _q, r = journey(g, "stages")
    assert "Go on, rest here, or turn back?" in r.text and SURV.on_road(g.state, g.pc) and replays(g)
    origin = g.state["entities"][g.pc]["loc"]
    assert g.world().present() == []                                           # nobody from town is on the road
    assert g.play("I ask the innkeeper about work").kind == "clarify"          # the road answers instead, free
    seen = 0
    while SURV.on_road(g.state, g.pc) and seen < 6:
        seen += 1
        r = g.play("go on")
        assert replays(g)
    assert g.state["entities"][g.pc]["loc"] == dest and not SURV.on_road(g.state, g.pc) and origin != dest and seen >= 1


@pytest.mark.parametrize("line", ["I continue to rest here.", "I go on sleeping.", "I return to sleep."])
def test_a_rest_line_on_the_road_is_not_read_as_a_road_choice(line):
    """'go on'/'continue'/'return' followed by rest or sleep is not 'travel on' or 'turn back' (PR #6 review)."""
    g = make(FAR_SEED, "realism")
    stock_up(g, 3)
    journey(g, "stages")
    j0, loc0 = dict(SURV.journey(rec(g))), g.state["entities"][g.pc]["loc"]
    g.play(line)
    j1 = SURV.journey(rec(g))
    assert SURV.on_road(g.state, g.pc) and g.state["entities"][g.pc]["loc"] == loc0
    assert j1 and j1["done"] == j0["done"] and replays(g)


def test_turning_back_walks_home_and_closes_the_journey():
    g = make(FAR_SEED, "realism")
    here = g.state["entities"][g.pc]["loc"]
    name, dest, _q, r = journey(g, "stages")
    j = SURV.journey(rec(g))
    assert j and j["done"] > 0
    t0 = g.state["clock"]
    r = g.play("turn back")
    assert "You turn back" in r.text and not SURV.on_road(g.state, g.pc) and g.state["entities"][g.pc]["loc"] == here
    assert g.state["clock"] - t0 >= j["done"] and replays(g)


def test_camping_on_the_road_is_rough_sleep_and_eating_from_the_pack_works():
    g = make(FAR_SEED, "realism")
    stock_up(g, 2, 0)
    journey(g, "stages")
    s0 = g.state["seq"]
    g.play("I sleep")
    tp = [e for e in g.store.events(s0 + 1) if e["kind"] == "time_pass" and e["payload"]["reason"].startswith("the PC sleeps")]
    assert tp and tp[0]["payload"]["reason"].startswith("the PC sleeps: poor") and "camped by the road" in tp[0]["payload"]["reason"]
    have = g.state["entities"][g.pc]["inventory"].get("bread", 0)
    if have:
        g.play("I eat the bread")
        assert g.state["entities"][g.pc]["inventory"].get("bread", 0) == have - 1


def test_starving_ends_in_collapse_and_a_rescue_with_a_real_debt_never_a_death():
    g = make("starve47", "realism")
    someone = next(e for e in g.world().present() if e.get("role") != "innkeeper")
    coin = g.state["entities"][g.pc]["inventory"]["copper"]
    g.play(f"I give {coin - 2} copper to the {someone['role']}")
    assert g.state["entities"][g.pc]["inventory"]["copper"] == 2
    collapses, hp_seen = 0, []
    for _ in range(12):
        g.play("I wait 3 days")
        hp_seen.append(g.state["entities"][g.pc]["hp"])
        if rec(g)["collapses"]:
            break
    assert rec(g)["collapses"] == 1 and min(hp_seen) >= 1
    assert g.state["entities"][g.pc].get("status", "alive") == "alive"
    debts = [o for o in g.state["open_items"].values() if o.get("holder") == g.pc and o.get("wording", "").startswith("Repay")]
    cost = SURV.SV["collapse"]["cost_copper"]
    assert debts and M.debt_owed(debts[-1]) == cost - 2
    assert g.state["entities"][g.pc]["inventory"].get("copper", 0) == 0
    assert rec(g)["fed_stage"] in ("well-fed", "peckish")
    assert "You collapse from hunger" in g.store.recent_scenes(1)[0]["text"]
    for _ in range(14):                                                       # ignored again and again: still never a death
        g.play("I wait 3 days")
    assert rec(g)["collapses"] >= 2 and g.state["entities"][g.pc].get("status", "alive") == "alive" and g.state["entities"][g.pc]["hp"] >= 1
    assert replays(g)


def test_food_mends_what_hunger_took():
    g = make("mend47", "realism")
    for _ in range(3):
        g.play("I wait 3 days")
    hp_low = g.state["entities"][g.pc]["hp"]
    assert rec(g)["harm"] >= 1 and hp_low < g.state["entities"][g.pc]["hp_max"]
    g.play("I buy a meal")
    assert rec(g)["harm"] == 0 and g.state["entities"][g.pc]["hp"] > hp_low
    assert any(e["kind"] == "heal" and e["payload"].get("source") == "fed again" for e in g.store.events())
    assert project.records(project.replay(g.store.events())) == project.records(g.state)


def test_a_journey_named_as_the_second_action_is_asked_not_walked():
    """'I look around and then travel to X' in Realism: the journey is not walked unasked, nothing is charged, and the
    player is told it waits for their answer; sending it alone asks the usual question."""
    g = make(FAR_SEED, "realism")
    name, dest = three_day_town(g)
    here, clock = g.state["entities"][g.pc]["loc"], g.state["clock"]
    r = g.play(f"I look around and then travel to {name}")
    assert g.state["entities"][g.pc]["loc"] == here and rec(g).get("journey") is None
    assert not [e for e in g.store.events() if e["kind"] == "move" and e["payload"]["entity"] == g.pc and e["payload"]["to"] == dest]
    assert g.state["clock"] - clock < 60                                      # no days of road
    assert "Not yet done" in r.text and name in r.text
    q = g.play(f"I travel to {name}")
    assert q.kind == "confirm" and "Go straight through?" in q.text
    assert replays(g)


def test_exhaustion_forcing_sleep_on_the_road_is_a_camp_not_a_bed():
    """Open journey, exhaustion drops the PC asleep: the road's rest quality applies ("poor", camped by the road, weather
    exposure possible), not the sheltered "partial" of the inn the stored departure location names."""
    g = make(FAR_SEED, "realism")
    stock_up(g, 4)
    g.play(f"I go to {site(g, 'inn')['name']}")                              # set out from an inn: the stored departure place
    assert g.state["entities"][g.state["entities"][g.pc]["loc"]]["kind"] == SURV.SV["lodging_kind"]
    journey(g, "stages")
    assert SURV.on_road(g.state, g.pc)
    s0 = g.state["seq"]
    forced = []
    for _ in range(60):
        g.play("I wait 1 hour")
        forced = [e for e in g.store.events(s0 + 1) if e["kind"] == "time_pass" and "against your will" in e["payload"]["reason"]]
        if forced or not SURV.on_road(g.state, g.pc):
            break
    assert forced, "exhaustion never forced sleep on the road"
    r = forced[0]["payload"]["reason"]
    assert r.startswith("the PC sleeps: poor") and "partial" not in r, r
    assert rec(g)["rest"] >= SURV.F["residual"]["poor"] - 1e-6 and replays(g)


def test_a_journey_named_as_the_second_action_on_an_open_road_is_asked_not_walked():
    """'I wait an hour and then travel to X' with the journey already open: the second clause is not walked as a stage
    behind the first (its survival plan was dropped, so the record fell behind the clock); it waits to be sent alone."""
    g = make(FAR_SEED, "realism")
    stock_up(g, 3)
    name, dest, _q, _r = journey(g, "stages")
    assert SURV.on_road(g.state, g.pc)
    j0, loc0, seq0 = dict(SURV.journey(rec(g))), g.state["entities"][g.pc]["loc"], g.state["seq"]
    clock0, store0 = g.state["clock"], g.store.last_turn()
    r = g.play(f"I wait an hour and then travel to {name}")
    assert "Not yet done" in r.text and name in r.text
    assert g.state["entities"][g.pc]["loc"] == loc0 and SURV.on_road(g.state, g.pc)
    assert not [e for e in g.store.events(seq0 + 1) if e["kind"] == "move" and e["payload"]["entity"] == g.pc]
    assert g.state["clock"] - clock0 < 2 * 60                                  # the hour only, not another day's walk
    assert SURV.journey(rec(g))["done"] == j0["done"] and replays(g)


def test_dinner_in_a_camp_is_counted_from_when_it_was_eaten_not_from_the_end_of_the_sleep():
    g = make(FAR_SEED, "realism")
    stock_up(g, 3, 0)
    s0 = g.state["seq"]
    journey(g, "stages")
    ev = [e for e in g.store.events(s0 + 1)]
    camp = [e for e in ev if e["kind"] == "time_pass" and e["payload"]["reason"].startswith("the PC sleeps")]
    meal = [e for e in ev if e["kind"] == "consume" and e["payload"].get("itype") == "bread"]
    assert camp and meal, "the first stage should end in a camp where the PC ate"
    after = (camp[-1]["t_end"] - meal[-1]["t_end"]) / 60
    assert after > 0
    r = rec(g)
    assert r["meal"] == meal[-1]["t_end"] and g.state["clock"] == camp[-1]["t_end"]
    assert r["fed"] == pytest.approx(after * SURV.H["rate"]["sleep"], abs=0.01) and r["fed"] > 0
    assert replays(g)


def test_bread_lost_on_the_road_is_not_a_meal(monkeypatch):
    """A loaf that slips out of the pack is a `consume` event too; it must not reset hunger or the last-meal time."""
    g = make(FAR_SEED, "realism")
    stock_up(g, 1, 0)
    monkeypatch.setattr(SURV, "_road_event", lambda seed, key, terrain, weather: {"id": "lost_item"} if key.endswith(":1:0") else None)
    s0 = g.state["seq"]
    journey(g, "stages")
    evs = list(g.store.events(s0 + 1))
    lost = [e for e in evs if e["kind"] == "consume" and e["payload"]["itype"] == "bread" and "lost" in e["summary"]]
    assert lost, "the forced road event did not lose the bread"
    _segs, meals = SURV.pieces(evs, g.pc)
    assert lost[0]["t_end"] not in meals
    assert replays(g)


def test_go_on_after_an_interrupted_return_keeps_walking_home(monkeypatch):
    """Turned back and stopped on the way home (exhaustion): "go on" continues the return, never the outbound road."""
    g = make(FAR_SEED, "realism")
    here = g.state["entities"][g.pc]["loc"]
    name, dest, _q, _r = journey(g, "stages")
    g.play("go on")
    real = SURV.stage_of
    monkeypatch.setattr(SURV, "stage_of", lambda v, st: "exhausted" if st is SURV.F["stages"] else real(v, st))
    r = g.play("turn back")
    monkeypatch.setattr(SURV, "stage_of", real)
    j = SURV.journey(rec(g))
    assert j and "turn back" in r.text and SURV.on_road(g.state, g.pc), "the return was not interrupted"
    r = g.play("go on")
    j2 = SURV.journey(rec(g))
    assert j2 is None and g.state["entities"][g.pc]["loc"] == here and "back at" in r.text
    assert replays(g)


def _open_sky_days(g):
    from runtime import peoples as PEOP, difficulty as D
    x = next(x for f in PEOP.SPECIES["wingfolk"]["traits"]["burdens"] if f["id"] == "roof_sick" for x in f["fx"] if x["kind"] == "need")
    return PEOP.need_days(g.state, g.pc, x, D.flags(g))


def test_a_winged_traveller_on_an_open_journey_is_under_the_open_sky():
    """While a journey is open canon keeps loc at the place they set out from (an inn); the road is open sky (review)."""
    from runtime.tests.test_survival_switch import make as mk
    g = mk(FAR_SEED, "realism", species="wingfolk")
    stock_up(g, 6)
    inn = site(g, "inn")
    assert inn is not None
    g.play(f"I go to {inn['name']}")
    g.play("wait 1 day")                                                       # a day roofed over: roof-sick starts to bite
    name, dest, q, r = journey(g, "stages")
    assert SURV.on_road(g.state, g.pc) and g.state["entities"][g.pc]["loc"] == inn["id"]
    assert _open_sky_days(g) == 0
    for _ in range(3):
        if not SURV.on_road(g.state, g.pc):
            break
        assert _open_sky_days(g) == 0
        g.play("go on")
    assert replays(g)


def test_a_vampire_walking_the_road_by_day_is_burned_by_the_sun_though_loc_is_the_inn():
    """The sun-exposure clock judges the place the PC is at; on an open journey that is the road, not the inn they left."""
    from runtime.tests.test_survival_switch import make as mk
    g = mk(FAR_SEED, "realism", species="vampire")
    stock_up(g, 6)
    inn = site(g, "inn")
    g.play(f"I go to {inn['name']}")
    journey(g, "stages")
    assert SURV.on_road(g.state, g.pc) and g.state["entities"][g.pc]["loc"] == inn["id"]
    t0 = g.state["clock"]
    turn0 = g.store.last_turn()
    g.play("go on")
    assert SURV.on_road(g.state, g.pc)                                         # still walking: no move event this turn
    assert g.state["clock"] - t0 > 12 * 60                                     # a long day of walking, much of it by daylight
    assert any(e["kind"] == "damage" and e["payload"].get("source") == "sunlight"
               for e in g.store.events() if e["turn"] > turn0)
    assert replays(g)


def _forage_events(g, seq0):
    return [e for e in g.store.events(seq0 + 1) if "the PC forages" in str(e.get("summary", "")) or "the PC forages" in str(e.get("payload", {}))]


def test_foraging_on_the_open_road_finds_and_eats_though_the_inn_was_in_a_city(monkeypatch):
    """`loc` stays the town the journey left from; the PC is on the land, so a good forage there feeds them."""
    from runtime import referee as RF
    from runtime.tests.test_things_m1 import SUCCESS
    g = make(FAR_SEED, "realism")
    journey(g, "stages")
    assert SURV.on_road(g.state, g.pc) and not SURV.journey(rec(g)) is None
    monkeypatch.setattr(RF, "roll", lambda seed, turn_, index=0: list(SUCCESS))
    seq0 = g.state["seq"]
    assert g.play("I forage").kind == "turn"
    assert _forage_events(g, seq0), "a successful forage on the road found and ate nothing"


def test_foraging_in_a_town_still_finds_nothing(monkeypatch):
    from runtime import referee as RF
    from runtime.tests.test_things_m1 import SUCCESS
    g = make(FAR_SEED, "realism")
    assert not SURV.on_road(g.state, g.pc) and not SURV._rural(g, g.state)
    monkeypatch.setattr(RF, "roll", lambda seed, turn_, index=0: list(SUCCESS))
    seq0 = g.state["seq"]
    g.play("I forage")
    assert not _forage_events(g, seq0)


def _walk_and_turn_back(g):
    """Set out from an inn, walk one stage, camp, turn back, and walk home; the journey is closed at the end."""
    stock_up(g, 8)
    inn = site(g, "inn")
    g.play(f"I go to {inn['name']}")
    g.play("wait 1 day")                                                       # a day roofed over
    journey(g, "stages")
    assert SURV.on_road(g.state, g.pc)
    r = g.play("turn back")
    for _ in range(8):
        if not SURV.on_road(g.state, g.pc):
            break
        r = g.play("go on")
    assert not SURV.on_road(g.state, g.pc) and g.state["entities"][g.pc]["loc"] == inn["id"]
    return inn


def test_a_winged_traveller_who_walked_the_road_and_came_home_was_under_the_open_sky():
    """Review (Codex): once the journey closes `_since` fell back to the pre-departure visits and counted the whole trip as
    indoors. The days walked and camped on the road under the open sky still meet the need."""
    from runtime.tests.test_survival_switch import make as mk
    g = mk(FAR_SEED, "realism", species="wingfolk")
    _walk_and_turn_back(g)
    spent = [e for e in g.store.events() if str(e.get("summary", "")).startswith("on the road, day")]
    assert spent, "the trip walked no stage"
    assert _open_sky_days(g) == 0, "a trip under the open sky counted as time under a roof"
    assert replays(g)


def test_a_winged_traveller_is_roof_sick_again_after_days_indoors_following_the_road():
    """The other way: the road meets the need up to the day it ended; days roofed over after arriving still lapse it."""
    from runtime.tests.test_survival_switch import make as mk
    g = mk(FAR_SEED, "realism", species="wingfolk")
    _walk_and_turn_back(g)
    g.play("wait 4 days")
    assert _open_sky_days(g) > 0
    assert replays(g)


def _hunger_run(chunks):
    g = make("starve47", "realism")
    for c in chunks:
        g.play(c)
    return g


def test_one_long_wait_across_the_starving_line_harms_as_the_same_time_in_short_turns_does():
    """Load 60 (hungry), then three days: the load crosses 72 twelve hours in, so ~60 hours are spent starving and two
    harm ticks are due, as when the same interval is waited in 12-hour turns (review)."""
    lead = ["I wait 2 days", "I wait 12 hours"]
    long_ = _hunger_run(lead + ["I wait 3 days"])
    short = _hunger_run(lead + ["I wait 12 hours"] * 6)
    assert rec(long_)["fed"] == rec(short)["fed"] == 132.0 and long_.state["clock"] == short.state["clock"]
    assert rec(short)["harm"] == 2 and rec(long_)["harm"] == rec(short)["harm"]
    hp = lambda g: g.state["entities"][g.pc]["hp"]
    assert hp(long_) == hp(short) < long_.state["entities"][long_.pc]["hp_max"]
    assert rec(long_)["harm_t"] == 8400 - 12 * 60 and replays(long_)      # two ticks spent; the 12 starving hours after them carry on


def test_a_wait_that_ends_just_inside_starving_costs_nothing_yet():
    g = _hunger_run(["I wait 2 days", "I wait 12 hours", "I wait 14 hours"])      # load 74: two hours starving
    assert rec(g)["fed_stage"] == "starving" and rec(g)["harm"] == 0
    assert g.state["entities"][g.pc]["hp"] == g.state["entities"][g.pc]["hp_max"]


def test_starving_harm_does_not_depend_on_how_the_waits_are_split():
    """Review: once starving, a turn that ends between daily ticks kept none of its spare starving time (harm_t was
    reset to the turn's end), so two 47-hour waits did less harm than the same 94 hours in 24-hour waits."""
    lead = ["I wait 2 days", "I wait 12 hours", "I wait 14 hours"]          # starving, two hours in
    long_ = _hunger_run(lead + ["I wait 47 hours"] * 2)                       # 2 + 94 = 96 hours starving: four ticks
    short = _hunger_run(lead + ["I wait 22 hours"] + ["I wait 24 hours"] * 3)  # the same hours ending on each tick
    assert long_.state["clock"] == short.state["clock"]
    assert rec(short)["harm"] == 4 and rec(long_)["harm"] == 4
    hp = lambda g: g.state["entities"][g.pc]["hp"]
    assert hp(long_) == hp(short) and replays(long_)


def _staged_from_the_inn(g):
    """Wait a day at the inn, then set out by stages: one day walked, the journey open."""
    stock_up(g, 3)
    inn = site(g, "inn")
    g.play(f"I go to {inn['name']}")
    g.play("wait 1 day")
    journey(g, "stages")
    assert SURV.on_road(g.state, g.pc)
    return inn


def _sleeps(g, s0):
    return [e["payload"]["reason"] for e in g.store.events(s0 + 1)
            if e["kind"] == "time_pass" and e["payload"]["reason"].startswith("the PC sleeps")]


def test_a_sleep_after_walking_home_in_the_same_turn_is_the_inns_not_a_camp():
    """Review: the second action was read while the saved journey record was still open (`step` applies the first action's
    empty `journey_after` later), so a traveller back at the inn they set out from slept 'camped by the road' (poor rest)."""
    g = make(FAR_SEED, "realism")
    inn = _staged_from_the_inn(g)
    s0 = g.state["seq"]
    r = g.play(f"I travel to {inn['name']} and then I sleep 8 hours.")
    assert "You are back at" in r.text and not SURV.on_road(g.state, g.pc) and g.state["entities"][g.pc]["loc"] == inn["id"]
    sleeps = _sleeps(g, s0)
    assert sleeps and "camped by the road" not in sleeps[-1] and "camped by the road" not in r.text
    assert sleeps[-1].startswith("the PC sleeps: partial") and "on the common-room floor" in sleeps[-1]
    assert rec(g)["rest"] == SURV.F["residual"]["partial"] and replays(g)


def test_a_second_action_sleep_while_still_on_the_road_stays_a_camp():
    g = make(FAR_SEED, "realism")
    _staged_from_the_inn(g)
    s0 = g.state["seq"]
    r = g.play("I check my inventory and then I sleep 8 hours.")
    assert SURV.on_road(g.state, g.pc)
    sleeps = _sleeps(g, s0)
    assert sleeps and sleeps[-1].startswith("the PC sleeps: poor") and "camped by the road" in sleeps[-1], r.text


def _awake_to_rest_30():
    g = make("s47", "realism")
    for line in ("I wait 12 hours, staying awake on watch.",) * 2 + ("I wait 6 hours, staying awake on watch.",):
        g.play(line)
    assert rec(g)["rest"] == 30.0
    return g


def _forced(g, s0):
    return [e for e in g.store.events(s0 + 1) if e["kind"] == "time_pass" and "against your will" in e["payload"].get("reason", "")]


def test_a_nap_does_not_shield_the_long_watch_after_it_from_sleep():
    """Review: any sleep in a turn exempted the whole turn from forced sleep, so a one-hour nap before a 24-hour watch ended
    at rest 52 with no check at all. Exhaustion is judged over the time awake after the turn's last sleep."""
    g = _awake_to_rest_30()
    s0 = g.state["seq"]
    r = g.play("I nap 1 hour and then I wait 24 hours staying awake")
    assert _forced(g, s0) and "Exhaustion wins" in r.text, r.text
    assert replays(g)


def test_a_nap_then_a_short_watch_is_not_forced_asleep():
    g = _awake_to_rest_30()
    s0 = g.state["seq"]
    g.play("I nap 1 hour and then I wait 2 hours staying awake")
    assert not _forced(g, s0) and rec(g)["rest"] < SURV.F["forced_after_hours"]


def test_a_turn_that_ends_asleep_is_not_forced_asleep_on_top(monkeypatch):
    g = _awake_to_rest_30()
    monkeypatch.setitem(SURV.F, "forced_after_hours", 0)          # sleep would take the PC at once if they were awake
    monkeypatch.setitem(SURV.F, "forced_chance", dict(SURV.F["forced_chance"], base=1.0, max=1.0, growth=0.0))
    s0 = g.state["seq"]
    g.play("I wait 2 hours staying awake and then I nap 1 hour")
    assert not _forced(g, s0)


def _starving_at_the_floor_with_bread():
    """Bread in the pack, then starved until hp 2 (the next tick is the collapse) and 23 hours into that day."""
    g = make(FAR_SEED, "realism")
    stock_up(g, 2, 0)
    pc = lambda: g.state["entities"][g.pc]
    while not (rec(g)["fed_stage"] == "starving" and pc()["hp"] == SURV.SV["collapse"]["at_hp"] + 1):
        g.play("I wait 24 hours")
    left = 23 * 60 - (g.state["clock"] - rec(g)["harm_t"])
    if left > 0:
        g.play(f"I wait {left} minutes")
    assert g.state["clock"] - rec(g)["harm_t"] == 23 * 60 and pc()["inventory"].get("bread", 0) >= 1
    return g


def test_starving_time_before_the_journeys_meal_still_ends_in_collapse():
    """Review: the stage's bread reset hunger inside `advance`, and `step` only looked at the fed stage at the end, so a
    collapse that fell due an hour into the day's walk, hours before the meal, never came."""
    g = _starving_at_the_floor_with_bread()
    s0 = g.state["seq"]
    journey(g, "stages")
    evs = g.store.events(s0 + 1)
    assert any(e["kind"] == "consume" and e["payload"].get("itype") == "bread" for e in evs)    # fed on the road
    assert rec(g)["collapses"] == 1, rec(g)
    assert any(e["kind"] == "time_pass" and e["payload"].get("reason") == "the PC lies collapsed from hunger" for e in evs)
    assert g.state["entities"][g.pc]["hp"] >= 1 and g.state["entities"][g.pc].get("status", "alive") == "alive"
    assert replays(g)


def test_a_journey_with_no_starving_time_before_its_meal_does_no_harm():
    g = make(FAR_SEED, "realism")
    stock_up(g, 2, 0)
    g.play("I wait 2 days")                                      # hungry, not starving: the day's walk and the bread come first
    s0 = g.state["seq"]
    journey(g, "stages")
    evs = g.store.events(s0 + 1)
    assert any(e["kind"] == "consume" and e["payload"].get("itype") == "bread" for e in evs)
    assert not [e for e in evs if (e.get("payload") or {}).get("source") in ("hunger", "fed again")]
    assert rec(g)["harm"] == 0 and rec(g)["collapses"] == 0
    assert g.state["entities"][g.pc]["hp"] == g.state["entities"][g.pc]["hp_max"]


def _starving_and_wounded(monkeypatch, days=None):
    """starve47 on Realism, starving two hours in, then hurt by a failed climb (a wound, not a bruise; `days` to heal)."""
    from runtime import conditions as CDN, referee as RF, turn as TURN
    g = _hunger_run(["I wait 2 days", "I wait 12 hours", "I wait 14 hours"])
    sev = CDN.SEVERITIES["wound"] if days is None else dict(CDN.SEVERITIES["wound"], days=days)
    with monkeypatch.context() as m:
        m.setattr(CDN, "severity_for", lambda amount, hp_after, hp_max: sev)
        m.setattr(RF, "roll", lambda seed, t, index=0: [1, 1])
        m.setattr(TURN, "CONFIRM_RISKY_DEFAULT", False)
        g.play("I climb the wall")
    conds = [(cid, c) for cid, c in g.state["entities"][g.pc].get("conditions", {}).items() if c.get("status") == "active"]
    assert conds and rec(g)["fed_stage"] == "starving", (conds, rec(g))
    return g, conds[0][0]


def test_each_starving_day_slows_a_wound_however_the_wait_is_split(monkeypatch):
    """Review: _harm slowed each wound by one day per call, not per tick, so one long wait owed less healing delay
    than the same days waited one at a time (docs/systems/47_survival.md: a day slower to heal for each day starving)."""
    long_, cid = _starving_and_wounded(monkeypatch)
    short, cid2 = _starving_and_wounded(monkeypatch)
    long_.play("I wait 3 days")
    for _ in range(3):
        short.play("I wait 1 day")
    assert long_.state["clock"] == short.state["clock"]
    assert rec(long_)["harm"] == rec(short)["harm"] >= 2
    c, c2 = long_.state["entities"][long_.pc]["conditions"][cid], short.state["entities"][short.pc]["conditions"][cid2]
    assert c.get("heals_t") == c2.get("heals_t") and c.get("status") == c2.get("status"), (c, c2)


def test_a_wound_a_starving_tick_reaches_first_does_not_heal_in_one_long_wait(monkeypatch):
    """Reviewer: the conditions step healed a wound due inside a long wait before survival staged the starving tick that
    falls before it, so 48 hours in one wait healed a wound due in 36 that two 24-hour waits kept (a day later per tick)."""
    long_, cid = _starving_and_wounded(monkeypatch, days=1.5)
    split, cid2 = _starving_and_wounded(monkeypatch, days=1.5)
    c0 = long_.state["entities"][long_.pc]["conditions"][cid]
    tick = rec(long_)["harm_t"] + 24 * 60
    assert long_.state["clock"] < tick < c0["heals_t"] < tick + 24 * 60       # a tick falls before it, the next after it
    long_.play("I wait 48 hours")
    for _ in range(2):
        split.play("I wait 24 hours")
    assert long_.state["clock"] == split.state["clock"] > c0["heals_t"]
    c, c2 = long_.state["entities"][long_.pc]["conditions"][cid], split.state["entities"][split.pc]["conditions"][cid2]
    assert c2["status"] == "active" and c["status"] == "active", (c, c2)
    assert c["heals_t"] == c2["heals_t"] == c0["heals_t"] + 2 * 24 * 60
    hp = lambda g: g.state["entities"][g.pc]["hp"]
    assert hp(long_) == hp(split) and rec(long_)["harm"] == rec(split)["harm"] == 2 and replays(long_)


def test_a_wound_due_before_the_first_starving_tick_still_heals_on_time(monkeypatch):
    """The guard: a wound due before the turn's first starving tick heals at its own time, in one wait as in split ones."""
    long_, cid = _starving_and_wounded(monkeypatch, days=0.5)
    split, cid2 = _starving_and_wounded(monkeypatch, days=0.5)
    c0 = long_.state["entities"][long_.pc]["conditions"][cid]
    assert c0["heals_t"] < rec(long_)["harm_t"] + 24 * 60
    long_.play("I wait 48 hours")
    split.play("I wait 12 hours")
    split.play("I wait 36 hours")
    assert long_.state["clock"] == split.state["clock"]
    c, c2 = long_.state["entities"][long_.pc]["conditions"][cid], split.state["entities"][split.pc]["conditions"][cid2]
    assert c["status"] == c2["status"] == "healed" and c["heals_t"] == c2["heals_t"] == c0["heals_t"], (c, c2)
    assert replays(long_)


def test_a_forced_sleep_that_crosses_into_starving_starts_the_harm_clock_at_the_crossing(monkeypatch):
    """Review: the forced sleep advanced its own clock and copied back only the loads, so when hunger crossed into
    starving during the sleep the harm clock started at waking and the starving hours of the sleep were lost."""
    g = _hunger_run(["I wait 2 days", "I wait 12 hours", "I wait 10 hours", "I wait 30 minutes"])
    monkeypatch.setitem(SURV.F, "forced_after_hours", 0)
    monkeypatch.setitem(SURV.F, "forced_chance", dict(SURV.F["forced_chance"], base=1.0, max=1.0, growth=0.0))
    t0 = g.state["clock"]
    r0 = rec(g)                                                               # the record is as of its own `at`
    f1 = r0["fed"] + SURV.H["rate"]["awake"] * (t0 + 60 - r0["at"]) / 60      # the load when the forced sleep begins
    assert r0["fed_stage"] != "starving" and f1 < 72, (r0, f1)
    g.play("I wait 1 hour")
    r = rec(g)
    assert r["fed_stage"] == "starving" and r["slept"] > t0 + 60, r          # the forced sleep happened and crossed the line
    rate = SURV.H["rate"]["sleep"]
    crossing = t0 + 60 + round((72 - f1) / rate * 60)
    assert crossing < r["slept"]                                              # the crossing falls inside the forced sleep
    assert r["harm_t"] == crossing, (r["harm_t"], crossing, r["at"])


def test_a_wound_due_during_a_forced_sleep_heals_in_that_turn(monkeypatch):
    """Review: the conditions step resolves due wounds before survival adds a forced sleep, so a wound whose time
    came during the sleep woke still active (HP not back) until another turn ran. Deadlines crossed in the added hours
    now heal in the same turn."""
    from runtime import conditions as CDN, referee as RF, turn as TURN
    g = make("heal47", "realism")
    with monkeypatch.context() as m:
        m.setattr(CDN, "severity_for", lambda amount, hp_after, hp_max: CDN.SEVERITIES["bruise"])
        m.setattr(RF, "roll", lambda seed, t, index=0: [1, 1])
        m.setattr(TURN, "CONFIRM_RISKY_DEFAULT", False)
        g.play("I climb the wall")
    (cid, c), = [(k, v) for k, v in g.state["entities"][g.pc]["conditions"].items() if v.get("status") == "active"]
    hp0 = g.state["entities"][g.pc]["hp"]
    while c["heals_t"] - g.state["clock"] > 3 * 60:                            # walk the clock to two hours before it heals
        step = min(12 * 60, c["heals_t"] - g.state["clock"] - 3 * 60)
        g.play(f"I wait {max(1, step // 60)} hours")
        c = g.state["entities"][g.pc]["conditions"][cid]
    assert c["status"] == "active" and rec(g)["fed_stage"] != "starving"
    monkeypatch.setitem(SURV.F, "forced_after_hours", 0)
    monkeypatch.setitem(SURV.F, "forced_chance", dict(SURV.F["forced_chance"], base=1.0, max=1.0, growth=0.0))
    g.play("I wait 1 hour")                                                    # the deadline falls inside the forced sleep
    assert g.state["clock"] >= c["heals_t"] and rec(g)["slept"] == g.state["clock"]
    c2 = g.state["entities"][g.pc]["conditions"][cid]
    assert c2["status"] != "active", c2
    assert g.state["entities"][g.pc]["hp"] > hp0
    assert replays(g)


def test_a_wound_due_in_a_forced_sleep_heals_before_a_later_starving_tick_slows_it(monkeypatch):
    """Review: a starving tick later in a forced sleep slowed every wound by a day, even one whose time to heal had
    come earlier in that sleep, and the heal check after it found nothing due. A tick slows only what is still unhealed
    at the tick."""
    import copy
    from runtime import conditions as CDN, referee as RF, turn as TURN
    g = _hunger_run(["I wait 2 days", "I wait 12 hours", "I wait 14 hours"])     # starving, two hours in
    with monkeypatch.context() as m:
        m.setattr(CDN, "severity_for", lambda amount, hp_after, hp_max: CDN.SEVERITIES["bruise"])
        m.setattr(RF, "roll", lambda seed, t, index=0: [1, 1])
        m.setattr(TURN, "CONFIRM_RISKY_DEFAULT", False)
        g.play("I climb the wall")
    (cid, c), = [(k, v) for k, v in g.state["entities"][g.pc]["conditions"].items() if v.get("status") == "active"]
    now, every = g.state["clock"], SURV.H["harm_every_hours"] * 60
    st = copy.deepcopy(g.state)                                   # the wound falls due 3h on; the next starving tick 5h on
    st["entities"][g.pc]["conditions"][cid]["heals_t"] = now + 180
    r = SURV.record(st, g.pc)
    r["harm_t"] = now + 300 - every
    st["prose"][g.pc][SURV.SECTION] = SURV.record_text(r)
    g.state = st
    harm0 = r.get("harm", 0)
    monkeypatch.setitem(SURV.F, "forced_after_hours", 0)
    monkeypatch.setitem(SURV.F, "forced_chance", dict(SURV.F["forced_chance"], base=1.0, max=1.0, growth=0.0))
    g.play("I wait 1 hour")
    assert g.state["clock"] >= now + 300 and rec(g)["harm"] > harm0      # the sleep ran past the tick, which was charged
    assert g.state["entities"][g.pc]["conditions"][cid]["status"] != "active", g.state["entities"][g.pc]["conditions"][cid]



def test_a_starving_tick_before_a_wound_was_taken_does_not_slow_it():
    """Review: a turn that ran through starving ticks and then took a wound (a long journey's late stage) slowed the
    new wound by every tick of the turn, though they fell before it existed; split into turns, it was not. A tick slows
    only a wound it found. Checked where the harm stages it (survival._harm) and where the conditions step reads it
    (timeline.wound_deadline)."""
    import copy
    from runtime import timeline as TL
    g = _hunger_run(["I wait 2 days", "I wait 12 hours", "I wait 14 hours"])
    every, delay = SURV.H["harm_every_hours"] * 60, SURV.H["heal_delay_hours"] * 60
    now = g.state["clock"]
    st = copy.deepcopy(g.state)                                  # two ticks fell this turn: now - 2d + 1d and now
    old = {"kind": "bruise", "site": "right arm", "status": "active", "since": now - 2 * every, "heals_t": now + 600, "amount": 1, "treated": False}
    new = dict(old, site="right leg", since=now - every // 2, heals_t=now + 600)          # taken after the first tick
    st["entities"][g.pc]["conditions"] = {"cOld": old, "cNew": new}
    r = dict(SURV.record(st, g.pc), harm_t=now - 2 * every)
    staged, _ = SURV._harm(g, st, [], 99, r, now, 2)
    cs = staged["entities"][g.pc]["conditions"]
    assert cs["cOld"]["heals_t"] == now + 600 + 2 * delay           # both ticks found it
    assert cs["cNew"]["heals_t"] == now + 600 + delay               # only the second tick did
    tl = TL.Timeline(pc=g.pc, t0=now - 2 * every, t1=now, entries=(), open_at_start=False, open_at_end=False, start_loc=None,
                     _ticks=(now - every, now), _wounds=(("cOld", now + 600, old["since"]), ("cNew", now + 600, new["since"])))
    assert tl.wound_deadline("cOld") == now + 600 + 2 * delay and tl.wound_deadline("cNew") == now + 600 + delay


def test_food_that_goes_into_a_craft_is_not_a_meal():
    """Review: bread used as a crafting ingredient (effects: "1 bread go into the work") was read as eaten, and reset the
    hunger clock. A thing used up in the work is not a meal; a loaf eaten still is."""
    used = {"kind": "consume", "t_start": 100, "t_end": 110, "payload": {"entity": "PC-1", "itype": "bread", "qty": 1},
            "summary": "1 bread" + SURV.INTO_WORK}
    eaten = dict(used, t_start=200, t_end=210, summary="the PC eats bread")
    assert SURV.pieces([used], "PC-1")[1] == []
    assert SURV.pieces([eaten], "PC-1")[1] == [210]


def test_the_crafting_consume_summary_is_the_one_survival_reads():
    """The marker survival reads is the summary effects writes for an ingredient (kept together by this test)."""
    import inspect
    from runtime import effects as FX
    assert 'f"{q} {itype} go into the work"' in inspect.getsource(FX) and SURV.INTO_WORK == " go into the work"


def test_a_wound_healing_in_the_turn_gives_back_the_room_for_later_ticks():
    """Review: the starving ticks a turn charges were capped by the hit points the PC began it with, so a wound that
    healed early in a long wait (and gave hit points back) did not count, the later ticks were not foreseen, and a second
    wound they should have slowed healed in the same turn. Read in time order, the heal comes first and the ticks go on."""
    import copy
    g = _hunger_run(["I wait 2 days", "I wait 12 hours", "I wait 14 hours"])     # starving, two hours in
    now, day = g.state["clock"], SURV.H["harm_every_hours"] * 60
    st = copy.deepcopy(g.state)
    e = st["entities"][g.pc]
    e["hp"], e["hp_max"] = 3, max(e.get("hp_max") or 0, 8)
    base = {"kind": "bruise", "status": "active", "since": now - 10, "treated": False}
    e["conditions"] = {"cA": dict(base, site="right arm", heals_t=now + 720, amount=3),
                       "cB": dict(base, site="right leg", heals_t=now + 2000, amount=1)}
    r = dict(SURV.record(st, g.pc), harm_t=now, harm=0)
    st["prose"][g.pc][SURV.SECTION] = SURV.record_text(r)
    g.state = st
    g.play("I wait 3 days")                                       # ticks at +1d, +2d, +3d; A heals at +12h first
    cs = g.state["entities"][g.pc]["conditions"]
    assert cs["cA"]["status"] != "active" and rec(g)["harm"] == 3, (cs, rec(g))
    assert cs["cB"]["status"] == "active" and cs["cB"]["heals_t"] == now + 2000 + 3 * SURV.H["heal_delay_hours"] * 60, cs["cB"]


def test_a_wound_healing_in_a_forced_sleep_before_a_starving_tick_spares_the_collapse(monkeypatch):
    """Review: a forced sleep that crossed a wound's healing time and then a starving tick budgeted the tick against the
    hit points from before the heal, so at 2 HP it collapsed the PC (twelve more hours, a rescue paid) though the wound gave
    3 HP back two hours before the tick. Read in time order: the heal first, then the tick takes one, no collapse."""
    import copy
    g = _hunger_run(["I wait 2 days", "I wait 12 hours", "I wait 14 hours"])     # starving, two hours in
    now, every = g.state["clock"], SURV.H["harm_every_hours"] * 60
    st = copy.deepcopy(g.state)
    e = st["entities"][g.pc]
    e["hp"], e["hp_max"] = 2, max(e.get("hp_max") or 0, 8)
    e["conditions"] = {"cA": {"kind": "bruise", "site": "right arm", "status": "active", "since": now - 10, "treated": False,
                              "heals_t": now + 180, "amount": 3}}
    r = dict(SURV.record(st, g.pc), harm_t=now + 300 - every, harm=0)
    st["prose"][g.pc][SURV.SECTION] = SURV.record_text(r)
    g.state = st
    collapses0 = r.get("collapses", 0)
    monkeypatch.setitem(SURV.F, "forced_after_hours", 0)
    monkeypatch.setitem(SURV.F, "forced_chance", dict(SURV.F["forced_chance"], base=1.0, max=1.0, growth=0.0))
    g.play("I wait 1 hour")                                       # the forced sleep runs past the heal (+3h) and the tick (+5h)
    assert g.state["clock"] >= now + 300, g.state["clock"] - now
    assert rec(g)["collapses"] == collapses0, rec(g)
    assert g.state["entities"][g.pc]["conditions"]["cA"]["status"] != "active"
    assert g.state["entities"][g.pc]["hp"] == 4 and rec(g)["harm"] == 1, (g.state["entities"][g.pc]["hp"], rec(g))
