"""Economy steps 2 and 3 (owner direction 2026-11-22; rules/recipes.json, runtime/recipes.py): a craft needs real goods the
maker holds, named recipes say exactly which, a forge needs a workshop, and the difficulty chosen at the start shapes how
hard crafting is. Found while building it and pinned here: the craft router made a stew, a pouch or nails from nothing
whenever the maker held none of the listed goods, and a recipe's product the setting's word list did not know ('tea') was
made into nothing at all."""
import json
from pathlib import Path

import pytest

from runtime import difficulty as DIFF, referee as RF, turn
from runtime.tests import test_things_m1 as TM
from runtime.world import price

ROOT = Path(__file__).resolve().parents[2]
RC = json.loads((ROOT / "rules" / "recipes.json").read_text())
ECON = json.loads((ROOT / "rules" / "economy.json").read_text())
PS = json.loads((ROOT / "rules" / "psychology.json").read_text())
SUCCESS, FAILURE = (6, 6), (1, 1)


@pytest.fixture
def g(monkeypatch):
    monkeypatch.setattr(turn, "CONFIRM_RISKY_DEFAULT", False)
    monkeypatch.setattr(RF, "roll", lambda seed, turn_, index=0: list(SUCCESS))
    return TM.new_game()


def inv(g):
    return g.state["entities"][g.pc]["inventory"]


def made(g):
    return [e for e in g.state["entities"].values() if e.get("type") == "item" and e.get("made_by") == g.pc]


def events_of(g, seq0):
    return [e["kind"] for e in g.store.events(seq0 + 1)]


@pytest.mark.parametrize("line,lacking", [("I cook a stew", "meat"), ("I sew a pouch", "leather"), ("I brew a tea", "herb"),
                                          ("I sew a cloak", "cloth")])
def test_nothing_is_made_from_nothing_and_the_player_is_told_what_is_missing(g, line, lacking):
    seq0 = g.state["seq"]
    r = g.play(line)
    assert lacking in r.text and "cannot be done" in r.text.lower(), r.text
    assert "roll" not in events_of(g, seq0) and not made(g)                  # refused before any roll; nothing made


@pytest.mark.parametrize("line,needs", [("I cook a stew", {"meat": 1}), ("I sew a pouch", {"leather": 1}), ("I brew some tea", {"herb": 1}),
                                        ("I sew a shirt", {"cloth": 2}), ("I cook some salted meat", {"meat": 1, "salt": 1})])
def test_a_recipe_uses_up_exactly_what_it_needs(g, line, needs):
    inv(g).update({k: q + 1 for k, q in needs.items()})                     # one spare of each, so the exact use is visible
    r = g.play(line)
    assert all(inv(g).get(k) == 1 for k in needs), (r.text, inv(g))
    assert len(made(g)) == 1 and made(g)[0]["quality"] == "fine", r.text


def test_a_forge_needs_a_workshop_unless_the_game_is_easy(g):
    inv(g)["iron"] = 2
    r = g.play("I forge nails")
    assert "workshop" in r.text and inv(g)["iron"] == 2 and not made(g), r.text
    DIFF.set_level(g, "easy")
    r = g.play("I forge nails")
    assert inv(g)["iron"] == 1 and len(made(g)) == 1, r.text


def test_easy_needs_less_and_keeps_the_goods_on_a_failure(g, monkeypatch):
    DIFF.set_level(g, "easy")
    inv(g)["cloth"] = 1
    g.play("I sew a shirt")                                                  # two cloth halved, rounded up: one
    assert inv(g)["cloth"] == 0 and len(made(g)) == 1
    inv(g)["cloth"] = 1
    monkeypatch.setattr(RF, "roll", lambda seed, turn_, index=0: list(FAILURE))
    g.play("I sew a shirt")
    assert inv(g)["cloth"] == 1 and len(made(g)) == 1                       # the time is lost, the cloth is not


def test_on_moderate_a_failure_wastes_the_goods(g, monkeypatch):
    inv(g)["herb"] = 1
    monkeypatch.setattr(RF, "roll", lambda seed, turn_, index=0: list(FAILURE))
    g.play("I brew some tea")
    assert inv(g)["herb"] == 0 and made(g)[0]["quality"] == "botched"


def test_the_smith_sells_the_iron_a_forge_needs():
    assert "iron" in ECON["role_sells"]["smith"] and "iron" in ECON["stock_goods"] and ECON["prices_copper"]["iron"] > 0


def test_no_recipe_turns_bought_goods_into_more_coin_than_they_cost():
    """The loop gate: a fine piece made from goods bought at their price sells for less than the goods cost (psychology.json
    buy_made_rate of the piece's worth, which the recipe caps). Only labour adds value, bounded by the day's making budget."""
    for r in RC["recipes"]:
        if not r["needs"]:
            continue
        cost = sum(ECON["prices_copper"][k] * q for k, q in r["needs"].items())
        assert int(r["value_max"] * PS["buy_made_rate"]) < cost, (r["names"][0], r["value_max"], cost)
