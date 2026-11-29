"""Defects a black-box probe of the long-standing systems found on 2026-11-11, each reduced to the player's own line.
Oracle: the event log and the PC's projected state, never the text alone.

Not changed, by decision of the existing acceptance tests: "I offer the stallholder 4 copper." is a gift of 4 copper
(test_ma003_sale_proposals.py requires it); only an offer that names what comes back is a proposal.
"""
import itertools
import time

import pytest

from runtime import llm, narration as N, security as SEC, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


@pytest.fixture
def g(monkeypatch):
    monkeypatch.setattr(time, "time", lambda c=itertools.count(), real=time.time: real() + 30 * next(c))
    g = turn.Game.create(":memory:", BRIEF, "s1", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    e = g.state["entities"]
    market = next(x["name"] for x in e.values() if x.get("type") == "loc" and x.get("kind") == "market" and x.get("parent") == e[e[g.pc]["loc"]]["parent"])
    assert g.play(f"I go to {market}.").kind == "turn"
    return g


def after(g, line):
    pc = g.state["entities"][g.pc]
    seq0, loc, inv, t0 = g.state["seq"], pc["loc"], dict(pc["inventory"]), g.state["clock"]
    r = g.play(line)
    pc = g.state["entities"][g.pc]
    evs = g.store.events(seq0 + 1) if g.state["seq"] > seq0 else []
    return r, {"moved": pc["loc"] != loc, "inv": pc["inventory"] != inv, "minutes": g.state["clock"] - t0, "kinds": [e["kind"] for e in evs]}


@pytest.mark.parametrize("line", ["I leave 5 copper on the stall", "I leave a note for the stallholder", "I leave the stallholder 2 copper"])
def test_leaving_a_thing_is_not_walking_out(g, line):
    r, d = after(g, line)
    assert not d["moved"] and not d["inv"] and "move" not in d["kinds"] and "stay where you are" in r.text


def test_plain_leaving_still_leaves(g):
    _r, d = after(g, "I leave.")
    assert d["moved"] and "move" in d["kinds"]


@pytest.mark.parametrize("line", ["I pay the stallholder all but 1 copper", "I pay the stallholder 3 copper or 4 copper",
                                  "I give the stallholder 5 copper and 5 copper"])
def test_a_sum_that_is_not_one_plain_sum_is_asked_about_never_guessed(g, line):
    r, d = after(g, line)
    assert r.kind == "clarify" and not d["inv"] and "transfer" not in d["kinds"]


@pytest.mark.parametrize("line", ["I buy -3 rope", "I buy 0 rope", "I buy a dozen bread", "I buy all the rope", "I buy several torches"])
def test_a_quantity_the_rules_cannot_take_is_asked_about_never_read_as_one(g, line):
    r, d = after(g, line)
    assert r.kind == "clarify" and not d["inv"] and "transfer" not in d["kinds"]


def test_plain_purchases_and_gifts_are_unchanged(g):
    r, d = after(g, "I buy 2 bread.")
    assert r.kind == "turn" and g.state["entities"][g.pc]["inventory"].get("bread") == 2 and d["kinds"].count("transfer") == 2
    r, d = after(g, "I buy a rope.")
    assert g.state["entities"][g.pc]["inventory"].get("rope") == 1


@pytest.mark.parametrize("line", ["I wait -5 hours", "I wait 0 minutes"])
def test_no_time_passes_for_a_length_that_is_not_one(g, line):
    r, d = after(g, line)
    assert r.kind == "clarify" and d["minutes"] == 0


@pytest.mark.parametrize("line", ["I wait a year", "I wait forever", "I wait two weeks"])
def test_a_very_long_wait_is_the_longest_wait_not_ten_minutes(g, line):
    _r, d = after(g, line)
    assert d["minutes"] == 3 * 1440                                      # the engine's own cap, as "I wait 1000 days" gets


def test_an_ordinary_wait_is_unchanged(g):
    _r, d = after(g, "I wait two hours.")
    assert d["minutes"] == 120


@pytest.mark.parametrize("line", ["I buy the beggar an ale", "I buy an ale for the beggar"])
def test_buying_for_someone_else_is_not_told_as_done(monkeypatch, line):
    monkeypatch.setattr(time, "time", lambda c=itertools.count(), real=time.time: real() + 30 * next(c))
    g = turn.Game.create(":memory:", BRIEF, "demo", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    roles = {p["role"] for p in g.world().present()}
    assert {"innkeeper", "beggar"} <= roles                              # the seller and the one it is "for" are both here
    r, d = after(g, line)
    assert not d["inv"] and "transfer" not in d["kinds"] and "two steps" in r.text
    r, d = after(g, "I buy an ale.")                                     # buying for oneself is as before
    assert d["kinds"].count("transfer") >= 1


def test_a_lone_surrogate_is_dropped_at_intake_and_the_turn_goes_on(g):
    text, flags = SEC.clean_input("I look \ud83d around")
    assert text == "I look around" and "control" in flags
    r, _d = after(g, "I look \ud83d around")
    assert r.kind == "turn"
    assert g.play("\ud83d").kind == "clarify"                            # nothing left of it: "What do you do?"


# --- review of 2c618b8 ---------------------------------------------------------------------------------------------

def test_a_count_of_none_or_less_is_not_one_leg():
    from runtime import things as T
    from runtime.tests.test_things_m1 import new_game
    g = new_game()
    for text in ("I break 0 legs off the table.", "I break -1 legs off the table.", "I break zero legs off the table."):
        assert (T.plan(g.state, g.pc, text) or {}).get("refuse"), text
        assert not (T.deed_reading(g.state, g.pc, text) or {}).get("op"), text
    assert T.plan(g.state, g.pc, "I break a leg off the table.").get("op") == "detach"


def test_a_shelf_bought_out_cannot_be_sold_back_at_a_profit():
    import copy
    import re
    from runtime import psychology as PSY
    from runtime.world import price
    from runtime.tests.test_things_m1 import new_game
    g = new_game()
    st = copy.deepcopy(g.state)
    npc = next(e for e in st["entities"].values() if e.get("type") == "npc" and "bread" in PSY.ECON["role_sells"].get(e.get("role"), []))
    cost = price({"inventory": {"bread": 12}}, "bread") * 12          # what the full shelf cost to buy out
    npc["inventory"] = {**npc.get("inventory", {}), "bread": 0, "copper": 500}
    st["entities"][g.pc]["inventory"] = {**st["entities"][g.pc].get("inventory", {}), "bread": 12}
    d = PSY.decide(g.world(st), npc["id"], "buy", "bread", 12)
    m = re.search(r"will give (\d+) copper", str(d))
    assert m and 1 <= int(m.group(1)) <= cost, d


def test_a_passage_named_by_a_detached_part_is_refused_not_raised(monkeypatch):
    from runtime import effects as FX
    from runtime.tests.test_things_m1 import new_game, CTX, dice, play, carried
    g = new_game()
    dice(monkeypatch, [6, 6])
    play(g, "I break a leg off the table.")
    part = carried(g)[0]
    w = g.world()
    outside = g.state["entities"][g.state["entities"][g.pc]["loc"]].get("parent")
    out = FX.validate(w, [{"fx": "move", "entity": g.pc, "to": outside, "through": part, "cause": "x"}], CTX)
    assert [f.code for f in out.findings] == ["no_way"] and not out.events


# --- wide-input test (2,000 lines) ---------------------------------------------------------------------------------

def test_hour_abbreviations_are_hours_not_ten_minutes():
    from runtime.intent import _duration
    assert _duration("wait 1h") == (60, None) and _duration("wait 2 hrs") == (120, None) and _duration("wait an hr") == (60, None)
    assert _duration("wait day") == (1440, None) and _duration("wait an hour") == (60, None)
    assert _duration("wait") == (10, None) and _duration("wait a hundred years")[0] != 60


def test_a_million_ales_is_asked_about_not_sold_as_one():
    from runtime.tests.test_things_m1 import new_game
    g = new_game()
    seq = g.state["seq"]
    r = g.play("I buy a million ales.")
    assert r.kind == "clarify" and g.state["seq"] == seq, (r.kind, r.text)


def test_a_gift_only_supposed_is_not_a_gift_claim():
    from types import SimpleNamespace as NS
    from runtime import things as T
    seg = lambda t: [NS(source="model", kind="narrate", text=t)]
    kinds = lambda t: [f.kind for f in T.check_claims(seg(t), "You wait.", [])]
    assert kinds("The stallholder would give ten silver to be rid of you.") == []
    assert kinds("The stallholder gives you ten silver.") == ["gift_unsupported"]


def test_a_question_whether_the_listener_will_sell_is_a_purchase_not_the_pcs_offer():
    from runtime import interpret as IP
    for text in ("Do you want to sell me some bread?", "Would you sell me some bread?", "Want to sell me a torch?"):
        assert IP._request_clause(text) == "sell", text
    for text in ("Do you want to buy my bread?", "I want to sell you my bread.", "Will you buy this leg?"):
        assert IP._request_clause(text) == "buy", text
