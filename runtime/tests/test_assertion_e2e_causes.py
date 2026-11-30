"""Causes found by the end-to-end harness (test_assertion_e2e.py) after the base-test-wins commits, each pinned on the played line.
1. A place named in full followed by a decoration of the journey is no question; an infinitive of purpose after it is asked as base (soak lines).
2. A blow with a non-person tail after "plus" / "and" acts; two people named in one blow still ask.
3. A search or a craft whose object carries a complement that is no thing of the scene ("a grave for my pride", "a hole in his argument",
   "a bridge to him") finds and makes nothing; a literal complement ("a spoon for my daughter") still crafts."""
import pytest

from runtime import turn as TURN
from runtime.tests.p1_util import at, play, p1_bases  # noqa: F401  (fixtures)


@pytest.fixture()
def game(at, monkeypatch):
    monkeypatch.setattr(TURN, "CONFIRM_RISKY_DEFAULT", False)
    return at


@pytest.mark.parametrize("tail", ["gladly", "for charity", "as he watches", "with care", "for the road", ", since he looks ready", ", because she is waiting",
                                  "and a smile", "plus a nod"])
def test_a_named_place_with_a_decoration_is_gone_to(game, tail):
    rec = play(game("inn"), f"I go to Bostead Market {tail}.".replace(" ,", ","))
    assert rec["moved"] and "move" in rec["kinds"], rec["text"]


@pytest.mark.parametrize("tail", ["to see what's there", "to see the sights"])
def test_an_infinitive_of_purpose_after_a_place_is_asked_as_base(game, tail):
    rec = play(game("inn"), f"I go to Bostead Market {tail}.")
    assert rec["kind"] == "clarify" and not rec["moved"]


@pytest.mark.parametrize("tail", ["plus a smile", "plus a little cambion", "plus more authority", "and a little cambion", "with a smile"])
def test_a_blow_with_a_non_person_tail_acts(game, tail):
    rec = play(game("docks"), f"I attack the ferryman {tail}")
    assert rec["kind"] != "clarify" and {"attempt", "roll", "damage"} & set(rec["kinds"]), rec["text"]


@pytest.mark.parametrize("line", ["I attack the stallholder and the widow", "I attack the stallholder plus Sirn Bawick"])
def test_a_blow_at_two_people_still_asks(game, line):
    rec = play(game("market"), line)
    assert rec["kind"] == "clarify" and not rec["hp"]


@pytest.mark.parametrize("line", ["I search a grave for my pride.", "I forage a grave for my pride.", "I carve a hole in his argument.", "I dig a bridge to him.",
                                  "I search the bench for my pride."])
def test_a_figurative_complement_finds_and_makes_nothing(game, line):
    rec = play(game("inn"), line)
    bad = set(rec["kinds"]) & {"learn", "discover", "make", "create_entity", "relate", "transfer", "damage", "move"}
    assert not bad and not rec["moved"] and rec["inv_now"] == {"copper": 20, "ITM-000001": 1}, (bad, rec["inv_now"])


def test_a_literal_complement_still_crafts(game):
    rec = play(game("market"), "I carve a spoon for my daughter.")
    assert {"make", "create_entity"} <= set(rec["kinds"])
