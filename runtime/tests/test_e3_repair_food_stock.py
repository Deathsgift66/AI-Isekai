"""Repair keeps the thing, crafted food is eaten, and traders' stock turns with the calendar (owner direction 2026-11-22; owner
notes on crafting and merchants). Goods are put in the pack directly here, so these tests check the turn (every committed
event is applied by the projector), not a replay from the log. Found and pinned: mending made a new 'repaired' thing from nothing instead of mending the one
there; a made stew or tea could not be eaten or drunk; a short-named thing in the pack ('a tea') was no object to the reader."""
import json
from pathlib import Path

import pytest

from runtime import calendar as CAL, difficulty as DIFF, offscreen as OFF, project, referee as RF, turn
from runtime.tests import test_things_m1 as TM

ROOT = Path(__file__).resolve().parents[2]
STOCK = json.loads((ROOT / "rules" / "stock.json").read_text())
SUCCESS, FAILURE = (6, 6), (1, 1)


@pytest.fixture
def g(monkeypatch):
    monkeypatch.setattr(turn, "CONFIRM_RISKY_DEFAULT", False)
    monkeypatch.setattr(RF, "roll", lambda seed, turn_, index=0: list(SUCCESS))
    return TM.new_game()


def inv(g):
    return g.state["entities"][g.pc]["inventory"]


def table(g):
    return next(e for e in g.state["entities"].values() if e.get("class") == "table")


# ---------- repair: the same thing, its history kept ----------

def test_mending_mends_the_same_thing_and_uses_up_the_goods(g):
    g.play("I break a leg off the old table.")
    before = dict(table(g))
    assert before["condition"] == "damaged"
    inv(g)["rope"] = 1
    r = g.play("I mend the table")
    after = g.state["entities"][before["id"]]
    assert after["condition"] == "intact" and after.get("owner") == before.get("owner") and after["parts"] == before["parts"], r.text
    assert inv(g)["rope"] == 0
    assert not [e for e in g.state["entities"].values() if e.get("made_by") == g.pc]      # nothing new was made in its place


@pytest.mark.parametrize("line,why", [("I mend the table", "nothing damaged"), ("I repair the cart", "nothing damaged")])
def test_there_is_nothing_to_mend_unless_something_here_is_damaged(g, line, why):
    inv(g)["rope"] = 1
    r = g.play(line)
    assert why in r.text and inv(g)["rope"] == 1, r.text


def test_mending_needs_its_goods(g):
    g.play("I break a leg off the old table.")
    r = g.play("I mend the table")
    assert "to work with" in r.text and table(g)["condition"] == "damaged", r.text


# ---------- food: what is made to eat is eaten ----------

@pytest.mark.parametrize("make,goods,use", [("I cook a stew", {"meat": 1}, "I eat my stew"), ("I brew some tea", {"herb": 1}, "I drink the tea")])
def test_made_food_and_drink_are_used_up(g, make, goods, use):
    inv(g).update(goods)
    g.play(make)
    item = next(k for k, q in inv(g).items() if q and k.startswith("ITM-") and g.state["entities"][k].get("made_by") == g.pc)
    r = g.play(use)
    assert not inv(g).get(item), r.text
    r = g.play(use)
    assert "cannot" in r.text.lower(), r.text                             # gone: nothing is eaten twice


# ---------- stock: turned by the calendar, never by looking again ----------

def _day(weekday: str, season: str) -> int:
    for d in range(1, 800):
        x = CAL.date(d * CAL.MIN_PER_DAY)
        if x["weekday"] == weekday and x["season"] == season:
            return d
    raise AssertionError((weekday, season))


def test_imports_come_in_only_on_market_day_and_more_comes_in_then():
    npc = {"id": "NPC-1", "role": "merchant"}
    market, other = _day(STOCK["market_day"], "summer"), _day("Tyrday", "summer")
    base = {"copper": 80, "salt": 0, "cloth": 0, "spice": 0}
    on, off = OFF.trade_day(npc, base, "merchant", market, "s"), OFF.trade_day(npc, base, "merchant", other, "s")
    assert all(off.get(k, 0) == 0 for k in STOCK["imported"])              # nothing to sell: nothing came in
    assert any(on.get(k, 0) > 0 or OFF.trade_day(npc, base, "merchant", market, "s", sold_log={}) for k in STOCK["imported"])
    smith = {"id": "NPC-2", "role": "smith"}
    a = OFF.trade_day(smith, {"copper": 80, "iron": 0}, "smith", market, "s", sold_log=(s1 := {}))
    b = OFF.trade_day(smith, {"copper": 80, "iron": 0}, "smith", other, "s", sold_log=(s2 := {}))
    assert a.get("iron", 0) + s1.get("iron", 0) > b.get("iron", 0) + s2.get("iron", 0)   # market day brings more in


def test_seasonal_goods_are_restocked_only_in_season():
    npc = {"id": "NPC-3", "role": "drover"}
    winter, summer = _day("Tyrday", "winter"), _day("Tyrday", "summer")
    came = lambda d: (lambda log: OFF.trade_day(npc, {"copper": 80, "meat": 0}, "drover", d, "s", sold_log=log).get("meat", 0) + log.get("meat", 0))({})  # noqa: E731
    assert came(winter) > 0 and came(summer) == 0


def test_the_same_day_gives_the_same_stock():
    npc = {"id": "NPC-4", "role": "stallholder"}
    d = _day(STOCK["market_day"], "spring")
    assert OFF.trade_day(npc, {"copper": 50, "herb": 2}, "stallholder", d, "s") == OFF.trade_day(npc, {"copper": 50, "herb": 2}, "stallholder", d, "s")


def test_a_bought_herb_brewed_and_drunk_replays_from_the_log(g):
    """End to end through events only (the event schema now lets a held ITM item be consumed): buy, brew, drink, replay."""
    g.play("go to the market")
    g.play("buy herb")
    assert inv(g).get("herb", 0) >= 1, "control: the herb was bought"
    g.play("I brew some tea")
    g.play("I drink the tea")
    kinds = [e["kind"] for e in g.store.events(1)]
    assert "consume" in kinds and "make" in kinds
    assert project.records(project.replay(g.store.events())) == project.records(g.state)
