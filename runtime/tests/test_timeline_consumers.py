"""Timeline step B1/B2 (docs/working/TURN_TIMELINE_PLAN_2026-11-20.md): the peoples clock reads the turn's timeline
(runtime/timeline.py) for where the PC was at a moonrise and for the sun's exposure, and survival's collapse asks the same
journey answer. End to end, through real play, for the two classes the step-A helpers got wrong:

class 1, WALK HOME: a walk home closes the journey with a day on the road and no move; the time after it (a wait at the
  inn) was still 'the road' to peoples: sunlit for a vampire indoors, a moonrise there touched nobody in town.
class 2, FIRST STAGE UNDER A ROOF: a first stage ending in a barn on the way, the journey not yet saved: the barn night
  read as the inn the PC set out from, whose people witnessed a moonrise or rescued a collapse there.
"""
from __future__ import annotations

from runtime import calendar as cal, peoples as PEOP, survival as SURV
from runtime.tests.test_peoples_traits import _lose_the_night, _moon_witnesses
from runtime.tests.test_survival_road import (FAR_SEED, _staged_from_the_inn, _starving_at_the_floor_with_bread, journey,
                                              stock_up)
from runtime.tests.test_survival_switch import _fast, make, rec, replays, site  # noqa: F401 - autouse fixture

FULL = cal.next_full(0)
RISE = FULL * cal.MIN_PER_DAY + cal.moon(FULL)["rise"]


def _passes(g, s0):
    return [(e["t_start"], e["t_end"], e["payload"]["reason"]) for e in g.store.events(s0 + 1)
            if e["kind"] == "time_pass" and any(p["id"] == g.pc for p in e.get("participants", []))]


def _sun(g, s0):
    return [e for e in g.store.events(s0 + 1) if e["kind"] == "damage" and e["payload"].get("source") == "sunlight"]


def _fed_at_the_inn(g, days):
    """A meal at the inn every day for `days` days (no hunger harm), two loaves bought, back at the inn."""
    inn = site(g, "inn")
    for _ in range(days):
        g.play(f"I go to {inn['name']}")
        g.play("I buy a meal")
        g.play("wait 1 day")
    stock_up(g, 2)
    g.play(f"I go to {inn['name']}")
    return inn


# ---------- class 1: walk home, then wait ----------

def test_a_vampire_who_walks_home_by_night_then_waits_into_the_day_at_the_inn_takes_no_sun():
    g = make("clear4", "realism", species="vampire")
    inn = _staged_from_the_inn(g)
    g.play("wait until evening")
    s0 = g.state["seq"]
    g.play(f"I travel to {inn['name']} and then I wait 8 hours")
    assert not SURV.on_road(g.state, g.pc) and g.state["entities"][g.pc]["loc"] == inn["id"]
    (w0, w1, walk), (a, b, wait) = _passes(g, s0)
    assert walk.startswith(SURV.ROAD_WALK) and wait == "the PC waits" and w1 == a
    day = [t for t in range(a, b, 5) if cal.date(t)["part"] in PEOP.PE["day_parts"]["day"]]
    assert len(day) * 5 >= 3 * 60 and cal.weather(g.seed, cal.day(b))["state"] == "clear"     # hours of clear daylight
    assert not [t for t in range(w0, w1, 5) if cal.date(t)["part"] in PEOP.PE["day_parts"]["day"]]   # walked by night
    assert not _sun(g, s0), "the wait at the inn was read as the open road"
    assert replays(g)


def test_a_werewolf_who_walks_home_then_waits_across_the_moonrise_changes_in_town(monkeypatch):
    g = make("moon47", "realism", species="werewolf")
    inn = _fed_at_the_inn(g, FULL - 2)
    g.play("wait until evening")
    journey(g, "stages")
    g.play("wait 17 hours")
    assert SURV.on_road(g.state, g.pc) and cal.day(g.state["clock"]) == FULL
    _lose_the_night(monkeypatch, 0.1)
    s0 = g.state["seq"]
    g.play(f"I travel to {inn['name']} and then I wait 6 hours")
    monkeypatch.undo()
    (w0, w1, walk), (a, b, wait) = _passes(g, s0)
    assert walk.startswith(SURV.ROAD_WALK) and wait == "the PC waits" and w1 <= RISE < b      # home before the rise
    people = set(PEOP._present(g.state, inn["id"]))
    assert people and g.state["entities"][g.pc]["loc"] == inn["id"]
    assert "(fright)" in g.state["prose"][g.pc]["moon"]                                        # the wolf ran the town
    late = [e["payload"] for e in g.store.events(s0 + 1) if e["kind"] == "move" and e["t_end"] > RISE
            and e["payload"]["entity"] != g.pc]                  # off-screen life after the rise, staged at the turn's end
    at_rise = (people - {p["entity"] for p in late if p["to"] == inn["id"]}) | {p["entity"] for p in late if p["from"] == inn["id"]}
    assert _moon_witnesses(g, s0, RISE) == at_rise                                             # who was there AT the rise
    assert replays(g)


# ---------- class 2: the first stage ends under a roof ----------

def test_a_moonrise_in_a_first_stage_barn_night_touches_no_one_at_the_inn_left_behind(monkeypatch):
    g = make(FAR_SEED, "realism", species="werewolf")
    inn = _fed_at_the_inn(g, FULL - 1)
    g.play("wait until evening")
    g.play("wait 5 hours")
    people = set(PEOP._present(g.state, inn["id"]))
    assert people and g.state["entities"][g.pc]["loc"] == inn["id"]
    _lose_the_night(monkeypatch, 0.1)
    s0 = g.state["seq"]
    journey(g, "stages")
    monkeypatch.undo()
    assert SURV.on_road(g.state, g.pc)
    barn = [(a, b) for a, b, reason in _passes(g, s0) if SURV._roofed(reason) and "in a barn at" in reason]
    assert barn and any(a <= RISE < b for a, b in barn), _passes(g, s0)                      # the rise falls in the barn
    moon = g.state["prose"][g.pc]["moon"]
    assert f"d{FULL}" in moon and "(fright)" not in moon and "far from people" in moon, moon
    assert not _moon_witnesses(g, s0, RISE)
    assert not [e for e in g.store.events(s0 + 1) if e["kind"] in ("relate", "claim", "learn") and e["t_start"] == RISE]
    assert replays(g)


def test_a_collapse_after_a_first_stage_barn_night_is_not_rescued_from_the_place_left_behind():
    g = _starving_at_the_floor_with_bread()
    s0 = g.state["seq"]
    journey(g, "stages")
    assert SURV.on_road(g.state, g.pc) and rec(g)["collapses"] == 1
    assert any(SURV._roofed(r) for _a, _b, r in _passes(g, s0))                             # the first night: a roof
    (fall,) = [e for e in g.store.events(s0 + 1) if e["kind"] == "time_pass"
               and e["payload"]["reason"] == "the PC lies collapsed from hunger"]
    assert [p["id"] for p in fall["participants"]] == [g.pc], fall["participants"]
    assert not [e for e in g.store.events(s0 + 1) if e["kind"] == "promise"]                 # no debt to anyone back there
    assert replays(g)


# ---------- B4: survival's own step asks the turn's journey, not the saved start-of-turn record ----------

def _forced_reasons(g, s0):
    return [e["payload"]["reason"] for e in g.store.events(s0 + 1)
            if e["kind"] == "time_pass" and "against your will" in e["payload"]["reason"]]


def test_a_forced_sleep_right_after_walking_home_is_the_inns_not_the_roads(monkeypatch):
    """Class 1 in survival: exhaustion takes the PC at the inn they walked home to in the same turn. The saved record was
    still the open journey, so the sleep read as the road: poor, 'by the road', exposed."""
    from runtime.tests.test_survival_needs import _force_sleep
    g = make(FAR_SEED, "realism", species="vampire")
    inn = _staged_from_the_inn(g)
    _force_sleep(monkeypatch)
    s0 = g.state["seq"]
    r = g.play(f"I travel to {inn['name']} and then I wait 1 hour")
    assert not SURV.on_road(g.state, g.pc) and g.state["entities"][g.pc]["loc"] == inn["id"]
    assert _forced_reasons(g, s0) == [SURV.sleep_reason("partial", False, "against your will")], _forced_reasons(g, s0)
    assert "fall asleep where you sat" in r.text and "by the road" not in r.text, r.text
    assert replays(g)


def test_an_innkeeper_offers_a_meal_to_a_traveller_who_walked_home_hungry():
    """Class 1: back at the inn in the same turn, turned hungry on the walk home; the keeper there sees it (the saved
    record still said the road, so nobody did)."""
    g = make(FAR_SEED, "realism")
    inn = site(g, "inn")
    g.play(f"I go to {inn['name']}")
    journey(g, "stages")                                      # no bread: peckish after the first stage
    assert SURV.on_road(g.state, g.pc) and rec(g)["fed_stage"] == "peckish"
    keeper = [e for e in g.state["entities"].values() if e.get("type") == "npc" and e.get("loc") == inn["id"]
              and e.get("role") == SURV.SV["keeper_role"]]
    assert keeper
    r = g.play(f"I travel to {inn['name']}")
    assert "You are back at" in r.text and not SURV.on_road(g.state, g.pc) and rec(g)["fed_stage"] == "hungry"
    assert g.state["entities"][g.pc]["loc"] == inn["id"]
    assert "The innkeeper sees the look of you" in r.text, r.text
    assert replays(g)


def test_the_inn_left_behind_makes_no_offer_to_a_traveller_hungry_on_the_first_stage():
    """Class 2: the first stage turned the PC hungry out on the road; the keeper of the inn they set out from, a day
    behind, said what a meal costs (the saved record was not yet the journey)."""
    g = make(FAR_SEED, "realism")
    inn = site(g, "inn")
    g.play(f"I go to {inn['name']}")
    g.play("wait 12 hours")
    assert rec(g)["fed_stage"] == "peckish"
    _name, _dest, _q, r = journey(g, "stages")
    assert SURV.on_road(g.state, g.pc) and rec(g)["fed_stage"] == "hungry"
    assert "The innkeeper sees the look of you" not in r.text, r.text
    assert replays(g)
