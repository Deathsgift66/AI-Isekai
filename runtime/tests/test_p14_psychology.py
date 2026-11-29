"""Phase 14 (Psychology) acceptance tests: goals from canon, buying with consent and stock, loans that create
debts and their repayment, promises to keep quiet, decisions moved by relationship and feeling but not
dictated by them, reasons stated plainly."""
import copy

from runtime import llm, narration as N, personality as PER, psychology as PSY, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


def game():
    g = turn.Game.create(":memory:", BRIEF, "p14", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    return g


def stall(g):
    return next(e for e in g.state["entities"].values() if e.get("role") == "stallholder")


def test_goals_from_canon():
    g = game()
    s = stall(g)
    kinds = {x["kind"] for x in PSY.goals(s, g.state)}
    assert {"livelihood", "safety"} <= kinds
    major = next(e for e in g.state["entities"].values() if e.get("tier") == "major")
    assert "keep_secret" in {x["kind"] for x in PSY.goals(major, g.state)}


def test_buying_moves_coin_and_goods_and_respects_stock_and_purse():
    g = game()
    s = stall(g)
    stock = s["inventory"]["bread"]
    coin = g.state["entities"][g.pc]["inventory"]["copper"]
    g.play("buy two bread")
    pc = g.state["entities"][g.pc]
    assert pc["inventory"]["bread"] == 2 and pc["inventory"]["copper"] == coin - 4
    assert g.state["entities"][s["id"]]["inventory"]["bread"] == stock - 2
    poor = copy.deepcopy(g.state)
    poor["entities"][g.pc]["inventory"]["copper"] = 0
    d = PSY.decide(g.world(poor), s["id"], "sell", "bread", 1)
    assert d.choice == "decline" and not d.events
    # W7-R2 (ECO false assurance): the test is named for stock but never ran out of it. A rich buyer asking for more than the
    # shelf holds is refused; asking for exactly what is there is sold (kills ECO M07; see also test_w7_economy.py).
    rich = copy.deepcopy(g.state)
    rich["entities"][g.pc]["inventory"]["copper"] = 500
    rich["entities"][s["id"]]["inventory"]["bread"] = 2
    assert PSY.decide(g.world(rich), s["id"], "sell", "bread", 3).choice == "decline"
    assert PSY.decide(g.world(rich), s["id"], "sell", "bread", 2).choice != "decline"


def test_loans_create_debts_and_repayment_fulfils_them():
    g = game()
    s = stall(g)
    st = copy.deepcopy(g.state)
    st["entities"][s["id"]]["inventory"]["copper"] = 40
    st["relationships"][f"{s['id']}|{g.pc}"] = {"affection": 2, "trust": 2, "respect": 1, "fear": 0, "resentment": 0,
                                                "reasons": {}, "first_seq": 0, "last_seq": 0, "count": 1}
    d = PSY.decide(g.world(st), s["id"], "lend", None, 5)
    assert d.choice == "accept" and any("_debt" in e for e in d.events)
    g.state = st
    g.play("talk to the stallholder")
    g.play('"Could you lend me 5 copper?"')
    g.play("yes")  # R7 AGN7-01/03: a request in talk only states terms; the PC's explicit yes on the next turn commits
    debts = [i for i in g.state["open_items"].values() if i["wording"].startswith("Repay")]
    assert debts and debts[0]["holder"] == g.pc and debts[0]["due_t"] > g.state["clock"]
    g.play("give 5 copper to the stallholder")
    assert g.state["open_items"][debts[0]["id"]]["status"] == "fulfilled"


def test_feelings_move_decisions():
    g = game()
    s = stall(g)
    base = copy.deepcopy(g.state)
    base["entities"][s["id"]]["inventory"]["copper"] = 40
    warm = copy.deepcopy(base)
    warm["relationships"][f"{s['id']}|{g.pc}"] = {"affection": 3, "trust": 3, "respect": 2, "fear": 0, "resentment": 0,
                                                  "reasons": {}, "first_seq": 0, "last_seq": 0, "count": 1}
    cold = copy.deepcopy(base)
    cold["affect"] = {s["id"]: [{"emotion": "anger", "target": g.pc, "i0": 90, "t0": cold["clock"], "cause": 1}]}
    cold["relationships"][f"{s['id']}|{g.pc}"] = {"affection": 0, "trust": -2, "respect": 0, "fear": 0, "resentment": 2,
                                                  "reasons": {}, "first_seq": 0, "last_seq": 0, "count": 1}
    a = PSY.decide(g.world(warm), s["id"], "lend", None, 5)
    b = PSY.decide(g.world(cold), s["id"], "lend", None, 5)
    assert a.score > b.score and a.choice != "decline" and b.choice == "decline"
    assert "because they" in b.say and "cost" not in b.say


def test_keep_secret_creates_an_npc_promise():
    g = game()
    s = stall(g)
    st = copy.deepcopy(g.state)
    st["entities"][s["id"]]["traits"] = dict.fromkeys(PER.NAMES, 0) | {"honesty": 2, "warmth": 2}
    st["relationships"][f"{s['id']}|{g.pc}"] = {"affection": 1, "trust": 1, "respect": 0, "fear": 0, "resentment": 0,
                                                "reasons": {}, "first_seq": 0, "last_seq": 0, "count": 1}
    g.state = st
    g.play("talk to the stallholder")
    g.play('"Keep this between us, please."')
    assert any(i["holder"] == s["id"] for i in g.state["open_items"].values())
