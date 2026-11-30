"""Phase 1 B2: a spoken order for goods reaches the terms path.

"Gimme a loaf.", "I'll have a bowl of stew.", "Pour us a pint, mate." were answered with an off-topic remark; "I'll take a
loaf of bread." rolled dice as a deed. Rule (rules/interpret.json phase1.order): an order for goods ONE person here sells
is read for its act as "I want to buy <goods>": the seller names the price and a yes is armed. Nothing is bought without
the yes; the player's words are shown as typed. Unsure (no goods noun, nobody here sells it, a source or a condition, a
question, goods already the player's own) reads as before."""
import pytest

from runtime import intent as I
from runtime.tests.p1_util import at, nothing_done, p1_bases, play  # noqa: F401

ORDERS = [("inn", "I'll have a bowl of stew.", "meal"), ("inn", "I'll have a pint, ta.", "ale"), ("inn", "Lemme have a pint.", "ale"),
          ("inn", "Pour us a pint, mate.", "ale"), ("inn", "Whack me up a hot meal.", "meal"), ("inn", "I'd like a pint of ale, please.", "ale"),
          ("inn", "Give me an ale.", "ale"), ("inn", "Chuck us an ale, mate.", "ale"), ("inn", "Hello, I will have a pint.", "ale"),
          ("market", "I'll take a loaf of bread.", "bread"), ("market", "I will take a loaf of bread.", "bread"), ("market", "A loaf of bread, please.", "bread"), ("market", "Gimme a loaf.", "bread"),
          ("market", "I'll take a bit of rope, ta.", "rope"), ("market", "Lemme have some bread.", "bread"), ("market", "Give me the rope.", "rope")]


@pytest.mark.parametrize("setting,line,item", ORDERS)
def test_an_order_names_the_price_arms_a_yes_and_buys_nothing_yet(setting, line, item, at):
    g = at(setting)
    r = play(g, line)
    assert r["kind"] == "turn" and "transfer" not in r["kinds"] and not r["inv"] and not r["moved"] and "roll" not in r["kinds"], (line, r["kinds"], r["text"])
    assert r["pc_said"] == [line], r["pc_said"]                       # the words are shown as typed
    assert "yes" in r["text"].lower() and "copper" in r["text"], r["text"]
    y = play(g, "Yes.")
    assert "transfer" in y["kinds"] and f"sells 1 {item} for" in y["text"], (line, y["kinds"], y["text"])


def test_without_a_yes_nothing_is_ever_bought(at):
    g = at("inn")
    play(g, "Pour us a pint, mate.")
    r = play(g, "I look around the room.")
    assert "transfer" not in r["kinds"] and not r["inv"]


@pytest.mark.parametrize("setting,line", [("market", "I take a loaf of bread."), ("market", "I pick up a loaf of bread."),
                                          ("market", "I'll take a loaf of bread from the cart."), ("market", "I'll take a loaf of bread if it is fresh."),
                                          ("inn", "I'll take it."), ("inn", "Can I get an ale?"), ("inn", "Give me the rope."),
                                          ("inn", "Give me the ale you promised me."), ("inn", "I'll have to think about it."), ("market", "Pass me the loaf.")])
def test_what_is_not_an_order_for_goods_buys_nothing(setting, line, at):
    g = at(setting)
    r = play(g, line)
    assert "transfer" not in r["kinds"] and not r["inv"], (line, r["text"])


def test_the_reading_in_both_directions(at):
    g = at("market")
    sc = g.scope(g.world())
    assert I.order_to_buy("I'll take a loaf of bread.", sc) == "I want to buy a loaf of bread"
    assert I.order_to_buy("Gimme a loaf, mate.", sc) == "I want to buy a loaf"
    assert I.order_to_buy("Lemme have some bread.", sc) == "I want to buy some bread"
    for same in ("I take a loaf of bread.", "I'll take it.", "I'll take a loaf of bread from the cart.", "Can I have a loaf?", "Gimme a sword.",
                 "I'll have a pint.", "Gimme a loaf and a rope.", 'He said "I\'ll have a loaf".', "Give me my rope.", "I'll have a loaf?", "I'll take the widow's loaf."):
        assert I.order_to_buy(same, sc) == same, same
    g.store.db.close()


def test_the_seller_must_be_here(at):
    g = at("gate")                                    # nobody here sells bread
    sc = g.scope(g.world())
    assert I.order_to_buy("I'll take a loaf of bread.", sc) == "I'll take a loaf of bread."
    r = play(g, "Gimme a loaf.")
    assert "transfer" not in r["kinds"] and not r["inv"]
