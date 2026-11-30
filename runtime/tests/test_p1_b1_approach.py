"""Phase 1 B1: a person is not a travel destination.

"I go over to the innkeeper and say hello." answered "You know of no such place from here."; "I walk up to the
innkeeper." did the same or rolled dice. Rule (rules/interpret.json phase1.approach): a motion verb toward someone HERE
is an approach (no dice, no time, nowhere gone); "go to X and say/ask/tell ..." approaches and speaks in the same turn.
A person here is checked before places; a place is still a place; an unknown place is still refused."""
import pytest

from runtime import intent as I
from runtime.tests.p1_util import at, nothing_done, p1_bases, play  # noqa: F401

APPROACH = [("inn", "I walk up to the innkeeper."), ("inn", "I approach the innkeeper."), ("inn", "I walk over to the midwife."),
            ("inn", "I go and stand next to the midwife."), ("inn", "I move closer to the innkeeper."), ("inn", "I sidle up to the innkeeper."),
            ("inn", "I amble over to the innkeeper."), ("market", "I go over to the stallholder."), ("gate", "I walk up to the gate warden."),
            ("gate", "I approach the warden."), ("docks", "I walk down to the ferryman."), ("chapel", "I walk over to the chapel keeper."),
            ("inn", "I step over to the bar."), ("inn", "I saunter up to the bar.")]
COMPOUND = [("inn", "I go over to the innkeeper and say hello.", "innkeeper"), ("inn", "I go to the innkeeper and say good morning.", "innkeeper"),
            ("inn", "I approach the innkeeper and ask what's good to eat.", "innkeeper"), ("inn", "I go over to the midwife and ask how she is.", "midwife"),
            ("inn", 'I turn to the innkeeper and say, "Good morning."', "innkeeper"), ("inn", "Walk over to the innkeeper and ask about rooms.", "innkeeper"),
            ("inn", "I go to the innkeeper and tell her my name is Haru.", "innkeeper"), ("market", "I walk up to the stallholder and ask what he sells.", "stallholder"),
            ("gate", "I go over to the gate warden and ask about the road.", "gate warden"), ("docks", "I go to the ferryman and say good morning.", "ferryman"),
            ("inn", "Go say hi to the innkeeper.", "innkeeper"), ("inn", "I pop over to the innkeeper and say howdy.", "innkeeper")]


@pytest.mark.parametrize("setting,line", APPROACH)
def test_an_approach_goes_nowhere_rolls_nothing_and_is_not_refused(setting, line, at):
    r = play(at(setting), line)
    assert r["kind"] == "turn" and nothing_done(r) and r["clock"] == 0, (line, r["kinds"], r["clock"])
    assert "no such place" not in r["text"] and "comes to" not in r["text"] and not r["pc_said"], r["text"]


@pytest.mark.parametrize("setting,line,who", COMPOUND)
def test_go_to_someone_and_speak_is_said_to_them_in_the_same_turn(setting, line, who, at):
    g = at(setting)
    r = play(g, line)
    assert r["kind"] == "turn" and not r["moved"] and "roll" not in r["kinds"] and "no such place" not in r["text"], (line, r["text"])
    said = [e for e in r["events"] if e["kind"] == "utterance" and e["payload"].get("speaker") == g.pc]
    assert len(said) == 1, r["kinds"]
    listener = g.state["entities"][said[0]["payload"]["listener"]]
    assert listener.get("role") == who, (line, listener.get("role"))
    assert any(e["kind"] == "utterance" and e["payload"].get("speaker") == listener["id"] for e in r["events"])   # and they answer


@pytest.mark.parametrize("setting,line,dest", [("inn", "I go to the market.", "Bostead Market"), ("inn", "I walk to the gate.", "South Gate"),
                                               ("inn", "I head down to the docks.", "Bostead Docks"), ("gate", "I go to the market.", "Bostead Market"),
                                               ("market", "I walk back to the inn.", "The Lantern Hearth")])
def test_a_place_is_still_a_place(setting, line, dest, at):
    g = at(setting)
    r = play(g, line)
    assert r["moved"] and g.state["entities"][g.state["entities"][g.pc]["loc"]]["name"] == dest, (line, r["text"][:80])


@pytest.mark.parametrize("line", ["I go to the vollcano.", "I go over to the blacksmith.", "I walk up to the dragon.", "I go over to the innkeeper's room.",
                                  "I go to the blacksmith and say hello."])
def test_someone_or_somewhere_not_here_is_still_refused(line, at):
    r = play(at("inn"), line)
    assert nothing_done(r) and ("no such place" in r["text"].lower() or r["kind"] == "clarify" or "not here" in r["text"].lower()
                                or "nobody" in r["text"].lower() or "no one" in r["text"].lower()), (line, r["text"])


def test_a_modifier_alone_does_not_name_the_person(at):
    g = at("gate")
    sc = g.scope(g.world())
    assert I.approach_alone("I walk to the gate.", sc) is None
    assert I.approach_alone("I walk up to the gate warden.", sc) is not None and I.approach_alone("I walk up to the warden.", sc) is not None
    assert I.approach_rewrite("I go to the gate and say hello.", sc) == "I go to the gate and say hello."
    g.store.db.close()


def test_the_rewrite_in_both_directions(at):
    g = at("inn")
    sc = g.scope(g.world())
    assert I.approach_rewrite("I go over to the innkeeper and say hello.", sc) == "I say hello to the innkeeper."
    assert I.approach_rewrite("I go to the innkeeper and ask about rooms.", sc) == "I ask the innkeeper about rooms."
    assert I.approach_rewrite("I go to the innkeeper and tell her my name is Haru.", sc) == "I tell the innkeeper my name is Haru."
    for same in ("I go to the market and say hello.", "I go to the innkeeper and buy an ale.", "I go to the innkeeper and punch him.",
                 "Shall I go to the innkeeper and say hello?", "I go to the market.", "I say hello to the innkeeper."):
        assert I.approach_rewrite(same, sc) == same, same
    g.store.db.close()


def test_an_approach_then_a_purchase_still_buys(at):
    g = at("inn")
    play(g, "I walk up to the innkeeper.")
    r = play(g, "I buy an ale.")
    assert "transfer" in r["kinds"] or "copper" in r["text"], r["text"]
