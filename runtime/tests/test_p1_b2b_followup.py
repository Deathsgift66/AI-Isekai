"""Phase 1 B2b: an agreement after a price was asked and answered.

"How much for a loaf of bread?" "Bread is 2 copper, dear." "Alright, one loaf then." was answered with an off-topic remark; so
were "Yes.", "Deal.", "I'll take it." Rule (rules/interpret.json phase1.order.followup; interpret._quoted_goods): with nothing on
offer, an agreement that is the WHOLE line, right after the partner answered a price for goods they sell, is read for its act as
"I want to buy <those goods>": the seller names the terms and arms a yes. The agreement itself binds nothing (AG-1: a price answered
is not an offer); the yes that follows the terms is the purchase. Anything more in the line, another line in between that moved the
talk on, or a partner who sells nothing named: read as before."""
import pytest

from runtime import intent as I
from runtime.tests.p1_util import at, nothing_done, p1_bases, play  # noqa: F401

AGREE = ["Yes.", "Deal.", "Alright, I'll take it.", "That's fair. I'll take it.", "Yes please.", "Aye, alright.", "Go on then.", "Sound, I'll take it.",
         "Fair enough, I'm in.", "Alright then.", "Yes, I'll take it."]


@pytest.mark.parametrize("line", AGREE)
def test_an_agreement_after_a_price_asks_for_terms_and_binds_nothing(line, at):
    g = at("inn", "How much for an ale?")
    r = play(g, line)
    assert r["kind"] == "turn" and "transfer" not in r["kinds"] and not r["inv"] and not r["moved"] and "roll" not in r["kinds"], (line, r["kinds"])
    assert "yes" in r["text"].lower() and "copper" in r["text"] and r["pc_said"] == [line], (line, r["text"], r["pc_said"])
    y = play(g, "Yes.")
    assert "transfer" in y["kinds"] and "sells 1 ale for" in y["text"], (line, y["text"])


def test_a_loaf_then_after_the_loaf_price(at):
    g = at("market", "How much for a loaf of bread?")
    r = play(g, "Alright, one loaf then.")
    assert "transfer" not in r["kinds"] and "yes" in r["text"].lower() and "copper" in r["text"], r["text"]
    assert "transfer" in play(g, "Yes.")["kinds"]


@pytest.mark.parametrize("prelude,line", [(("I look around.",), "Deal."), ((), "Deal."), (("How much for an ale?",), "Yes, but not today."),
                                          (("How much for an ale?",), "Deal, and I'll buy you one too."), (("How much for a torch?",), "Deal."),
                                          (("How much for a rope?",), "Deal."), (("Where does the bread come from?",), "Deal."), (('I say "How much for an ale?" to the midwife.',), "Deal.")])
def test_with_no_price_just_answered_or_more_in_the_line_nothing_is_asked_for(prelude, line, at):
    g = at("market" if "bread" in " ".join(prelude) else "inn", *prelude)
    r = play(g, line)
    assert "transfer" not in r["kinds"] and not r["inv"], (line, r["kinds"])
    if not (prelude and prelude[0].startswith("How much")):
        assert "say yes" not in r["text"].lower(), r["text"]


def test_a_question_is_not_an_agreement(at):
    g = at("inn", "How much for an ale?")
    r = play(g, "Deal?")
    assert "transfer" not in r["kinds"] and not r["inv"]


def test_the_helper(at):
    g = at("inn", "How much for an ale?")
    w = g.world()
    from runtime import interpret as IP
    sc = g.scope(w)
    sc.quoted = IP._quoted_goods(w, sc)
    assert sc.quoted == "ale" and I.price_followup("Deal.", sc) == "I want to buy a ale"
    assert I.price_followup("Deal, and a rope.", sc) == "Deal, and a rope." and I.price_followup("Deal?", sc) == "Deal?"
    sc.quoted = None
    assert I.price_followup("Deal.", sc) == "Deal."
    g.store.db.close()
