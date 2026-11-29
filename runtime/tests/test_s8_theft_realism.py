"""Realistic theft (owner direction 2026-11-21; rules/theft.json, runtime/theft.py). A lift is bounded by what its victim carries
today, by station, never by an allowance on the thief: a beggar has nothing worth taking, a labourer a few coppers, a trader
the day's float, gentry a fuller purse. The lift's difficulty is the station's, one step harder once the victim is on guard
that day, and the player is told all of it before they commit."""
import copy
import json
from pathlib import Path

import pytest

from runtime import effects as FX, referee as RF, theft as TF, turn
from runtime.tests import test_things_m1 as TM

TH = json.loads((Path(__file__).resolve().parents[2] / "rules" / "theft.json").read_text())


@pytest.fixture
def g(monkeypatch):
    monkeypatch.setattr(RF, "roll", lambda seed, turn_, index=0: list(TM.SUCCESS))
    game = TM.new_game()
    game.play("go to the market")
    return game


def mark(g):
    return next(p for p in g.world().present() if p.get("role") == "stallholder")


def as_role(g, role, copper):
    """The stallholder's world, with the stallholder made someone else of the given station and purse."""
    w = g.world(copy.deepcopy(g.state))
    npc = next(p for p in w.present() if p.get("role") == "stallholder")
    npc["role"], npc["inventory"]["copper"] = role, copper
    return w, npc


@pytest.mark.parametrize("role", ["beggar", "porter", "stallholder", "steward"])
def test_what_someone_carries_comes_from_their_station(g, role):
    lo, hi = TH["stations"][TH["roles"][role]]["purse"]
    seen = set()
    for day in range(30):
        w, npc = as_role(g, role, 500)
        w.state["clock"] += day * 1440
        seen.add(TF.carried(w, npc))
    assert seen <= set(range(lo, hi + 1)) and len(seen) > 1, (role, seen)       # varies by day, never beyond the station
    w, npc = as_role(g, role, 0)
    assert TF.carried(w, npc) == 0                                          # never more than they own


def test_a_beggar_has_nothing_worth_lifting_and_a_trader_more(g):
    w, beggar = as_role(g, "beggar", 30)
    assert TF.carried(w, beggar) <= 1                                       # whatever they own, they carry next to nothing
    w2, trader = as_role(g, "stallholder", 300)
    assert TF.carried(w2, trader) >= TH["stations"]["trade"]["purse"][0]


def test_a_successful_lift_takes_what_they_carry_and_a_second_finds_the_purse_empty(g, monkeypatch):
    monkeypatch.setattr(turn, "CONFIRM_RISKY_DEFAULT", False)
    npc = mark(g)
    g.state["entities"][npc["id"]]["inventory"]["copper"] = 300
    purse = TF.carried(g.world(), g.state["entities"][npc["id"]])
    c0 = g.state["entities"][g.pc]["inventory"]["copper"]
    g.play("I pickpocket the stallholder")
    assert g.state["entities"][g.pc]["inventory"]["copper"] - c0 == purse > 0
    assert TF.carried(g.world(), g.state["entities"][npc["id"]]) == 0      # what was on them is gone; the rest is at home
    c1 = g.state["entities"][g.pc]["inventory"]["copper"]
    r = g.play("I pickpocket the stallholder")
    assert g.state["entities"][g.pc]["inventory"]["copper"] == c1, r.text  # nothing left on them today


def test_no_daily_allowance_bounds_a_lift_only_the_purse_does(g, monkeypatch):
    monkeypatch.setattr(FX, "day_gains", lambda *a: 10_000)                # far past any day's allowance
    w, npc = as_role(g, "steward", 500)
    have = TF.carried(w, npc)
    ok, dropped = FX.compile_legacy(w, [{"type": "give_pc", "npc": npc["id"], "itype": "copper", "qty": have, "covert": True}], npc["id"], trusted=True)
    assert any(e["kind"] == "transfer" for e in ok) and not dropped
    _ok, dropped = FX.compile_legacy(w, [{"type": "give_pc", "npc": npc["id"], "itype": "copper", "qty": have + 1, "covert": True}], npc["id"], trusted=True)
    assert dropped and "does not carry" in dropped[0]


def test_difficulty_follows_station_and_rises_once_they_are_on_guard(g, monkeypatch):
    monkeypatch.setattr(turn, "CONFIRM_RISKY_DEFAULT", False)
    for role, want in (("beggar", "easy"), ("porter", "standard"), ("stallholder", "hard"), ("steward", "extreme"), ("gate warden", "hard")):
        w, npc = as_role(g, role, 50)
        assert TF.difficulty(w, npc) == want, role
        assert RF.grammar_proposal(w, "I pickpocket them", npc, "steal")["difficulty"] == want
    npc = mark(g)
    g.state["entities"][npc["id"]]["inventory"]["copper"] = 300
    g.play("I pickpocket the stallholder")
    assert TF.difficulty(g.world(), g.state["entities"][npc["id"]]) == "extreme"   # on guard after a lift today
    g.play("I wait until tomorrow")
    assert TF.difficulty(g.world(), g.state["entities"][npc["id"]]) == "hard"      # a new day


def test_the_question_before_a_lift_says_who_they_are_and_how_hard_it_is(g, monkeypatch):
    monkeypatch.setattr(turn, "CONFIRM_RISKY_DEFAULT", True)
    r = g.play("I pickpocket the stallholder")
    assert r.kind == "confirm"
    assert TH["stations"]["trade"]["tell"] in r.text and TH["levels"]["hard"] in r.text and "see your face" in r.text


def test_the_typed_path_bounds_a_lift_by_the_purse_not_the_day(g, monkeypatch):
    monkeypatch.setattr(FX, "day_gains", lambda *a: 10_000)
    w, npc = as_role(g, "steward", 500)
    have = TF.carried(w, npc)
    cx = FX._Cx(w, {"family": "steal", "band": "success", "target": npc["id"]})
    fx = {"fx": "transfer", "from": npc["id"], "to": w.pc, "itype": "copper", "qty": have}
    assert FX._gain_cap(0, fx, cx) is None
    assert FX._gain_cap(0, dict(fx, qty=have + 1), cx).code == "not_carried"


# ---------- the difficulty the player chose shapes theft (rules/theft.json `by_difficulty`) ----------

from runtime import difficulty as DIFF  # noqa: E402

FAILURE = (1, 1)


def at_level(g, lvl):
    DIFF.set_level(g, lvl)
    return g


def test_easy_lifts_are_a_step_easier_and_purses_fuller(g):
    at_level(g, "easy")
    w, npc = as_role(g, "stallholder", 500)
    assert w.level == "easy" and TF.difficulty(w, npc) == "standard"           # hard by station, one step easier
    lo, hi = TH["stations"]["trade"]["purse"]
    seen = set()
    for day in range(40):
        w2, n2 = as_role(g, "stallholder", 500)
        w2.state["clock"] += day * 1440
        seen.add(TF.carried(w2, n2))
    assert max(seen) > hi and max(seen) <= min(TH["most_carried"], round(hi * TH["by_difficulty"]["easy"]["purse_scale"]))


@pytest.mark.parametrize("lvl,days", [("easy", 0), ("moderate", 1), ("realism", 3)])
def test_how_long_a_victim_stays_on_guard_follows_the_difficulty(g, monkeypatch, lvl, days):
    monkeypatch.setattr(turn, "CONFIRM_RISKY_DEFAULT", False)
    at_level(g, lvl)
    npc = mark(g)["id"]
    g.state["entities"][npc]["inventory"]["copper"] = 300
    base = TF.difficulty(g.world(), g.state["entities"][npc])
    g.play("I pickpocket the stallholder")
    for day in range(4):
        on_guard = TF.difficulty(g.world(), g.state["entities"][npc]) != base
        assert on_guard == (day < days), (lvl, day)
        g.play("I wait until tomorrow")
        if g.world().here()["id"] != g.state["entities"][npc].get("loc"):
            g.play("go to the market")


@pytest.mark.parametrize("lvl,reported", [("easy", False), ("moderate", True), ("realism", True)])
def test_a_caught_hand_reaches_the_watch_unless_the_game_is_easy(g, monkeypatch, lvl, reported):
    monkeypatch.setattr(turn, "CONFIRM_RISKY_DEFAULT", False)
    monkeypatch.setattr(RF, "roll", lambda seed, turn_, index=0: list(FAILURE))
    at_level(g, lvl)
    npc = mark(g)["id"]
    r = g.play("I pickpocket the stallholder")
    caught = [c for c in g.state["claims"].values() if c.get("deed") in ("robbed", "theft") and (c.get("ids") or {}).get("target") == npc]
    assert bool(caught) == reported, (lvl, r.text)
    assert g.state["relationships"][f"{npc}|{g.pc}"]["trust"] < 0              # the victim knows, at any difficulty


@pytest.mark.parametrize("lvl,says", [("easy", "shoo you off"), ("moderate", "tell the watch"), ("realism", "tell the watch")])
def test_the_question_says_what_failure_costs_at_this_difficulty(g, monkeypatch, lvl, says):
    monkeypatch.setattr(turn, "CONFIRM_RISKY_DEFAULT", True)
    at_level(g, lvl)
    r = g.play("I pickpocket the stallholder")
    assert r.kind == "confirm" and says in r.text, r.text
