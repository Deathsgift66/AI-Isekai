"""Phase 1 B4: going told is going.

"Off to the market, then.", "I'll wander over to the market.", "Back to the inn.", "I'm heading back to the inn.", "Let's
hit the market.", "Gonna go check out the chapel.", "I stroll over to the docks." were said as words and answered "the market
is a short walk". Rule (rules/interpret.json phase1.going): a line that says where the PC goes and names exactly one place known
from here is read as "I go to <place>". A time, a doubt, a condition, a negation, a question, a second act, a person here or a
place that is not one place known from here stays words, as before."""
import pytest

from runtime import intent as I
from runtime.tests.p1_util import at, p1_bases, play  # noqa: F401

GOING = [("inn", "Off to the market, then.", "Bostead Market"), ("inn", "I'll visit the market.", "Bostead Market"),
         ("inn", "I'll wander over to the market.", "Bostead Market"), ("inn", "I stroll over to the docks.", "Bostead Docks"),
         ("inn", "Right, I'm off to the market.", "Bostead Market"), ("inn", "Let's hit the market.", "Bostead Market"),
         ("inn", "Gonna go check out the chapel.", "Chapel of the Quiet Saint"), ("inn", "Off to the docks I pop.", "Bostead Docks"),
         ("inn", "I shuffle over to the gate.", "South Gate"), ("inn", "I'm heading to the market.", "Bostead Market"),
         ("market", "back to the inn", "The Lantern Hearth"), ("market", "Back to the inn.", "The Lantern Hearth"),
         ("docks", "I'm heading back to the inn.", "The Lantern Hearth"), ("gate", "I will visit the market.", "Bostead Market")]


@pytest.mark.parametrize("setting,line,dest", GOING)
def test_going_told_is_going(setting, line, dest, at):
    g = at(setting)
    r = play(g, line)
    assert r["moved"] and g.state["entities"][g.state["entities"][g.pc]["loc"]]["name"] == dest, (line, r["text"][:90])
    assert not r["pc_said"], r["pc_said"]


@pytest.mark.parametrize("setting,line", [("inn", "I'll go to the market tomorrow."), ("inn", "I might go to the market."), ("inn", "I'm heading to the market later."),
                                          ("inn", "Off to the volcano."), ("inn", "Maybe I'll visit the market."), ("inn", "I won't go to the market."),
                                          ("inn", "I'm off to the market if it stops raining."), ("inn", "I'll visit the market when I'm rested."),
                                          ("inn", "Are you off to the market?"), ("inn", "I'm off to the market to buy bread."),
                                          ("inn", "Off you go to the market."), ("inn", "I'll visit the innkeeper."), ("inn", "I stroll the market."),
                                          ("inn", "I'm going to the market and then the docks."), ("inn", "I'll go home."), ("inn", "I'm heading nowhere."),
                                          ("inn", "Back to work."), ("inn", "Off with you.")])
def test_a_time_a_doubt_a_question_or_a_second_act_stays_words(setting, line, at):
    g = at(setting)
    r = play(g, line)
    assert not r["moved"], (line, r["text"][:90])


def test_the_rewrite_and_what_it_leaves_alone(at):
    g = at("inn")
    sc = g.scope(g.world())
    assert I.going_told("Off to the market, then.", sc) == "I go to the market."
    assert I.going_told("I stroll over to the docks.", sc) == "I go to the docks."
    for same in ("I'll go to the market tomorrow.", "Off to the market to buy bread.", "I'll go to the market.", "I go to the market.",
                 'He said "off to the market".', "Back to the inn?", "I'll visit the innkeeper.", "Off to Narnia.", "I'm off to the market for bread."):
        assert I.going_told(same, sc) == same, same
    g.store.db.close()


def test_a_person_who_shares_a_word_with_a_place_is_not_a_destination(at):
    g = at("inn")
    sc = g.scope(g.world())
    assert I.going_told("I'll visit the market.", sc) == "I go to the market."
    sc.present = list(sc.present) + [{"id": "NPC-X", "type": "npc", "name": "Market Mara", "short": "Mara", "role": "weaver"}]
    assert I.going_told("I'll visit Market Mara.", sc) == "I'll visit Market Mara."
    g.store.db.close()


def test_a_person_here_is_the_approach_rules(at):
    g = at("inn")
    r = play(g, "I'll walk over to the innkeeper.")
    assert not r["moved"]
