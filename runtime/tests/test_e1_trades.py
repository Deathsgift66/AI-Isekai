"""Economy step 1 (owner direction 2026-11-22; docs/working/ECONOMY_CRAFTING_PLAN_2026-11-22.md): every trade that would sell
sells something, the merchant keeps wares, the new goods are read in a player's line, and no good can be bought and sold
back at a profit (the loop test every later economy step is gated on)."""
import json
from pathlib import Path

import pytest

from runtime import intent as I, llm, narration as N, psychology as PSY, seed as S, turn
from runtime.tests import test_things_m1 as TM
from runtime.world import price

ROOT = Path(__file__).resolve().parents[2]
ECON = json.loads((ROOT / "rules" / "economy.json").read_text())
PS = json.loads((ROOT / "rules" / "psychology.json").read_text())
BRIEF = S.load_brief(str(ROOT / "runtime" / "tests" / "fixtures" / "brief_example.yaml"))
NEW = {"chapel keeper": ["candle"], "drover": ["meat", "leather"], "midwife": ["remedy"], "merchant": ["cloth", "salt", "spice", "flour"]}   # flour: GP-01 (2026-11-23)


def test_every_new_trade_sells_priced_stock_goods():
    for role, goods in NEW.items():
        assert ECON["role_sells"][role] == goods
        for good in goods:
            assert good in ECON["stock_goods"] and good in ECON["itypes"] and ECON["prices_copper"][good] > 0


@pytest.mark.parametrize("line,want", [("buy 3 candles", ("candle", 3)), ("buy some remedies", ("remedy", 1)),
                                       ("buy 2 salt", ("salt", 2)), ("buy leather", ("leather", 1)),
                                       ("I hide behind the stall", (None, 1))])         # 'hide' stays a verb
def test_the_new_goods_are_read_in_a_line(line, want):
    assert I.goods(line) == want


def test_seeded_sellers_hold_their_wares_and_the_merchant_trades():
    out = S.seed_campaign(BRIEF, "p0")
    ents = out["state"]["entities"].values()
    for role, goods in NEW.items():
        for n in (e for e in ents if e.get("role") == role):
            assert all(lo <= n["inventory"].get(g, 0) <= hi for g in goods for lo, hi in [ECON["stock_range"]]), (role, n["inventory"])


def test_buying_from_the_merchant_moves_goods_and_coin(monkeypatch):
    monkeypatch.setattr(turn, "CONFIRM_RISKY_DEFAULT", False)
    g = turn.Game.create(":memory:", BRIEF, "p0", llm.ScriptedProvider(N.scripted_narrator), now_fn=TM.NOW)
    m = next(e for e in g.state["entities"].values() if e.get("role") == "merchant")
    g.play(f"I go to {g.state['entities'][m['loc']]['name']}")
    c0, s0 = g.state["entities"][g.pc]["inventory"]["copper"], g.state["entities"][m["id"]]["inventory"]["salt"]
    g.play("buy 2 salt from the merchant")
    inv = g.state["entities"][g.pc]["inventory"]
    assert inv.get("salt") == 2 and inv["copper"] < c0 and g.state["entities"][m["id"]]["inventory"]["salt"] == s0 - 2


def test_no_good_can_be_bought_and_sold_back_at_a_profit():
    """Every seller of every stock good, at every stock level it can hold: what an honest trader pays for one is less than
    what anyone sells one for (psychology.json buy_goods_rate on the buyer's own price), and a fence pays less still."""
    from runtime.theft import TH
    for role, goods in ECON["role_sells"].items():
        for good in goods:
            if good not in ECON["stock_goods"]:
                continue
            for stock in range(0, 30):
                seller = {"role": role, "inventory": {good: stock}}
                sell_price = price(seller, good)
                buyback = int(price({"role": role, "inventory": {good: stock + 1}}, good) * PS["buy_goods_rate"])
                assert buyback < sell_price, (role, good, stock, sell_price, buyback)
                assert int(ECON["prices_copper"][good] * TH["fence"]["rate"]) < sell_price
