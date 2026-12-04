"""Phase 47: hunger and fatigue in Realism. Stages advance with game time, each food source resets the fed clock once and
costs what it costs, sleep quality depends on where the PC sleeps, exhaustion ends in sleep wherever the PC is, and the
penalties reach the roll inside the modifier clamp. /status says it in words."""
import json
import re
from pathlib import Path

import pytest

from runtime import mechanics as M, prose as P, continuity as CT, survival as SURV
from runtime.tests.test_survival_switch import _fast, make, rec, replays, site  # noqa: F401 - the fixture is autouse

CLAMP = json.loads((Path(__file__).resolve().parents[2] / "rules" / "mechanics.json").read_text())["mod_total_clamp"]


def events_of(g, s0, kind=None):
    return [e for e in g.store.events(s0 + 1) if kind is None or e["kind"] == kind]


def go(g, kind):
    g.play(f"I go to {site(g, kind)['name']}")
    assert g.state["entities"][g.pc]["loc"] == site(g, kind)["id"]


# ---------- hunger ----------

def test_hunger_stages_advance_over_days_and_each_is_told_once():
    g = make("h47", "realism")
    told = []
    for _ in range(9):
        told.append(g.play("I wait 9 hours").text)
    stages = [SURV.stage_of(f, SURV.H["stages"]) for f in (9, 18, 36, 80)]
    assert stages == ["peckish", "peckish", "hungry", "starving"]
    assert rec(g)["fed_stage"] == "starving"
    text = " ".join(told)
    for stage in ("peckish", "hungry", "starving"):
        assert text.count(SURV.SV["texts"]["hunger"][stage]) == 1
    assert replays(g)


def test_a_bought_meal_resets_hunger_once_and_is_charged_once():
    g = make("m47", "realism")
    g.play("I wait 12 hours")
    g.play("I wait 12 hours")
    assert rec(g)["fed_stage"] == "peckish"
    c0, s0 = g.state["entities"][g.pc]["inventory"]["copper"], g.state["seq"]
    g.play("I buy a meal")
    paid = [e for e in events_of(g, s0, "transfer") if e["payload"].get("for") == "meal"]
    assert len(paid) == 1 and g.state["entities"][g.pc]["inventory"]["copper"] == c0 - paid[0]["payload"]["qty"]
    assert rec(g)["fed_stage"] == "well-fed" and rec(g)["fed"] < 1 and rec(g)["meal"] == paid[0]["t_end"]
    s1 = g.state["seq"]
    g.play("I eat the meal")                                    # the one already served: no second charge, no second meal
    assert not [e for e in events_of(g, s1, "transfer") if e["payload"].get("from") == g.pc]
    assert rec(g)["meal"] == paid[0]["t_end"]


def test_carried_bread_is_eaten_through_a_consume_and_nothing_is_free():
    g = make("b47", "realism")
    g.play("I wait 12 hours")
    g.play("I wait 12 hours")
    go(g, "market")
    s0 = g.state["seq"]
    coin = g.state["entities"][g.pc]["inventory"].get("copper", 0)
    g.play("I eat bread")                                       # none carried: never a free meal. Owner direction 2026-12-01 (no
    eaten = events_of(g, s0, "consume")                         # "said or done?"): at a stall it is bought and eaten, paid for
    assert not eaten or g.state["entities"][g.pc]["inventory"].get("copper", 0) < coin
    if eaten:                                                   # the rest of the test starts from a body not yet fed by this test
        g = make("b47", "realism"); g.play("I wait 12 hours"); g.play("I wait 12 hours"); go(g, "market")
    g.play("I buy a loaf of bread")
    assert g.state["entities"][g.pc]["inventory"].get("bread") == 1 and rec(g)["fed_stage"] == "peckish"   # bought is not eaten
    s1 = g.state["seq"]
    g.play("I eat the bread")
    (c,) = [e for e in events_of(g, s1, "consume") if e["payload"]["itype"] == "bread"]
    assert rec(g)["fed_stage"] == "well-fed" and rec(g)["meal"] == c["t_end"] and not g.state["entities"][g.pc]["inventory"].get("bread")
    assert replays(g)


def test_a_people_that_needs_no_food_has_no_fed_clock(monkeypatch):
    monkeypatch.setattr(SURV, "_traits", lambda st, pc: {"deathless_frame"})
    g = make("v47", "realism")
    for _ in range(6):
        g.play("I wait 12 hours")
    assert rec(g)["fed"] == 0.0 and rec(g)["fed_stage"] == "well-fed"
    assert "Ordinary food is nothing to you." in g.play("/status").text


# ---------- fatigue and sleep ----------

def test_fatigue_stages_with_hours_awake_and_a_night_sets_it_right():
    g = make("f47", "realism")
    told = [g.play("I wait 6 hours").text for _ in range(3)]
    assert rec(g)["rest_stage"] == "tired"
    told += [g.play("I wait 5 hours").text for _ in range(3)]
    assert rec(g)["rest_stage"] == "exhausted"
    for stage in ("tired", "exhausted"):
        assert " ".join(told).count(SURV.SV["texts"]["fatigue"][stage]) == 1
    go(g, "inn")
    g.play("I sleep")
    assert rec(g)["rest_stage"] == "rested"


@pytest.mark.parametrize("where,quality", [("market", "poor"), ("inn", "partial")])
def test_where_the_pc_sleeps_decides_how_well(where, quality):
    g = make(f"q47{where}", "realism")
    go(g, where)
    g.play("I wait until evening")                              # by day "I sleep" is a nap; at night it is the night
    s0 = g.state["seq"]
    g.play("I sleep")
    (tp,) = [e for e in events_of(g, s0, "time_pass") if e["payload"]["reason"].startswith("the PC sleeps")]
    assert tp["payload"]["reason"].startswith(f"the PC sleeps: {quality}")
    residual = SURV.F["residual"][quality] + (SURV.F["exposure_extra"] if ", exposed" in tp["payload"]["reason"] else 0)
    before = rec(make(f"q47{where}", "realism"))["rest"]               # a fresh PC: below any residual, so sleep keeps it
    assert rec(g)["rest"] <= max(residual, before) + (g.state["clock"] - tp["t_end"]) / 60 + 0.6
    assert rec(g)["slept"] == tp["t_end"]


def test_ones_own_room_is_full_rest_and_a_hostile_keeper_turns_the_pc_out(monkeypatch):
    from runtime.tests.test_p36_home import rent
    g = make("p36", "realism")                                  # the seed whose innkeeper lets rooms (test_p36_home)
    rent(g)
    h = g.state["entities"][g.pc]["home"]
    assert h and h["status"] == "rented"
    g.play(f"I go to {g.state['entities'][h['loc']]['name']}")
    w = g.world()
    assert SURV.sleep_quality(w.state, g.pc, g.seed, g.region, w.present(), w.now)[0] == "full"
    g2 = make("cold47", "realism")
    w2 = g2.world()
    assert SURV.sleep_quality(w2.state, g2.pc, g2.seed, g2.region, w2.present(), w2.now)[0] == "partial"
    from runtime import relationships as REL
    monkeypatch.setattr(REL, "axes", lambda st, a, b: {"trust": -3})
    q, _exposed, where = SURV.sleep_quality(w2.state, g2.pc, g2.seed, g2.region, w2.present(), w2.now)
    assert q == "poor" and "turned out" in where


def test_exhaustion_ends_in_sleep_where_the_pc_stands_and_staying_awake_is_possible_but_costly():
    g = make("x47", "realism")
    go(g, "market")
    for _ in range(4):
        g.play("I wait 9 hours")                               # 36 hours awake: exhausted, not yet asleep on their feet
    assert rec(g)["rest_stage"] == "exhausted"
    assert SURV.roll_mod(g.state, g.pc)[0] <= -2
    seen_awake_past_limit, forced = False, None
    for _ in range(30):
        s0 = g.state["seq"]
        g.play("I wait 1 hour")
        evs = events_of(g, s0)
        hit = [e for e in evs if e["kind"] == "time_pass" and "against your will" in e["payload"].get("reason", "")]
        if hit:
            forced = (hit[0], evs)
            break
        if SURV.loads_at(rec(g), g.state["clock"])[1] >= SURV.F["forced_after_hours"]:   # the record plus the hours since it
            seen_awake_past_limit = True
    assert forced, "sleep never took the exhausted PC"
    tp, evs = forced
    assert tp["t_end"] - tp["t_start"] == SURV.F["forced_minutes"] and any(p["role"] == "target" for p in tp["participants"])
    robbed = [e for e in evs if e["kind"] == "consume" and e["payload"]["itype"] == "copper"]
    assert robbed or "move along" in g.store.recent_scenes(1)[0]["text"] or "hours later" in g.store.recent_scenes(1)[0]["text"]
    assert rec(g)["rest_stage"] != "exhausted"
    assert seen_awake_past_limit                               # awake past the limit for a while: possible, and costly
    assert replays(g)


# ---------- penalties ----------

def test_penalties_reach_the_roll_with_the_records_code_and_stay_inside_the_clamp():
    g = make("r47", "realism")
    for _ in range(4):
        g.play("I wait 9 hours")
    assert rec(g)["fed_stage"] == "hungry" and rec(g)["rest_stage"] == "exhausted"
    v, code = SURV.roll_mod(g.state, g.pc)
    assert v == SURV.SV["penalty_floor"] == -2 and code
    s0 = g.state["seq"]
    g.play("I try to climb the wall")
    roll = next(e for e in events_of(g, s0, "roll"))
    mine = [m for m in roll["payload"]["mods"] if m["src_code"] == code]
    assert mine and mine[0]["value"] < 0
    assert abs(sum(m["value"] for m in roll["payload"]["mods"])) <= CLAMP
    plain = make("r47")
    assert SURV.roll_mod(plain.state, plain.pc) == (0, None)


def test_the_narrator_gets_the_body_as_a_cue_and_invented_hunger_is_caught():
    g = make("n47", "realism")
    assert SURV.cue(g.state, g.pc) == [] and SURV.allowed_body(g.state, g.pc) == {"hunger": False, "fatigue": False}
    for _ in range(4):
        g.play("I wait 9 hours")
    cue = SURV.cue(g.state, g.pc)
    assert cue and "hungry" in cue[0] and "exhausted" in cue[0]
    c = g.store.get_meta("last_contract")["contract"]
    assert any("Your body now" in x for x in c["context"])
    allowed = SURV.allowed_body(g.state, g.pc)
    segs = [P.Segment("narration", "Your stomach growls and your eyes droop as the rain comes down.", "b1", None, "model")]
    assert not [f for f in CT.check_prose(segs, names={}, present=set(), remembered="", part="morning", weather="rain", inventory={},
                                          body=allowed) if f.kind == "body_unsupported"]
    fresh = make("n47b", "realism")
    found = CT.check_prose(segs, names={}, present=set(), remembered="", part="morning", weather="rain", inventory={},
                           body=SURV.allowed_body(fresh.state, fresh.pc))
    assert [f for f in found if f.kind == "body_unsupported"]
    assert not [f for f in CT.check_prose(segs, names={}, present=set(), remembered="", part="morning", weather="rain", inventory={})
                if f.kind == "body_unsupported"]                 # without survival nothing is judged


# ---------- /status ----------

def test_status_says_it_in_words_never_numbers():
    g = make("s47w", "realism")
    first = g.play("/status").text
    assert "Realism" in first and "Fed; you last ate this" in first and "Rested" in first
    g.play("I wait 9 hours")
    g.play("I wait 9 hours")
    g.play("I wait 9 hours")
    text = g.play("/status").text
    assert "you last ate" in text and "you last slept" in text
    assert re.match(r"Difficulty: Realism\. (Peckish|Hungry); you last ate (yesterday|this|two days ago)", text)
    assert not re.search(r"\d|%|\[|#|/10", text)
    plain = make("s47p")
    assert "not counted" in plain.play("/status").text


# ---------- time survival adds goes through the peoples' clock ----------

def _force_sleep(monkeypatch):
    monkeypatch.setitem(SURV.F, "forced_after_hours", 0)
    monkeypatch.setitem(SURV.F, "forced_chance", dict(SURV.F["forced_chance"], base=1.0, max=1.0, growth=0.0))


def _to_before_rise(g):
    from runtime import calendar as cal
    full = cal.next_full(0)
    rise = full * cal.MIN_PER_DAY + cal.moon(full)["rise"]
    while rise - 120 - g.state["clock"] > 12 * 60:
        g.play("I wait 12 hours")
    mins = rise - 120 - g.state["clock"]
    assert 0 < mins <= 12 * 60 and mins % 60 == 0
    g.play(f"I wait {mins // 60} hours")
    return full, rise


def test_a_wolf_forced_to_sleep_across_the_moonrise_still_changes(monkeypatch):
    g = make("moon47", "realism", species="werewolf")
    full, rise = _to_before_rise(g)
    _force_sleep(monkeypatch)
    g.play("I wait 1 hour")
    assert any("against your will" in e["payload"].get("reason", "") for e in g.store.events() if e["kind"] == "time_pass")
    assert g.state["clock"] > rise
    assert len([e for e in g.store.events() if e["kind"] == "roll" and "full moon" in e["payload"]["check"]]) == 1
    assert f"d{full}" in g.state["prose"][g.pc]["moon"]
    assert replays(g)


def test_an_ordinary_moon_turn_with_no_forced_sleep_rolls_the_moon_once():
    g = make("moon47", "realism", species="werewolf")
    full, rise = _to_before_rise(g)
    g.play("I wait 3 hours")
    assert g.state["clock"] > rise
    assert len([e for e in g.store.events() if e["kind"] == "roll" and "full moon" in e["payload"]["check"]]) == 1
