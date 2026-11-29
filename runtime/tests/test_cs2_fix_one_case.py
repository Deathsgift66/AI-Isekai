"""Causal S2 fix (review of be2904d): one case per event claim, ever. Once a case for a crime has been named by evidence
(or has closed), the same crime never opens another."""
import pytest

from runtime import watch as W
from runtime.tests import test_p39_watch as T
from runtime.tests.test_cs2_unknown_cases import event, unknown


@pytest.fixture(autouse=True)
def _sure(monkeypatch):
    monkeypatch.setitem(W.WT, "report_base", 5.0)
    monkeypatch.setitem(W.WT, "investigate_daily", 0.0)


def threads(g):
    return sorted(k for k, e in g.state["entities"].items() if e.get("type") == "thread" and e.get("kind") == "case")


def test_a_crime_whose_case_was_named_opens_no_new_case_turn_after_turn():
    """The probe from the review: the unnamed blow's case is named through other evidence, then every turn the same blow
    opened a new case that closed at once as "identified"."""
    g = T.game()
    victim, witness, eye = T.npcs(g, 3)
    event(g, witness, victim)
    T.crime(g, witnesses=[eye])                                    # another blow, seen: the watch can name the PC for that
    g.play("wait 30 minutes")
    before = threads(g)
    assert before
    for _ in range(3):
        g.play("wait 30 minutes")
    assert threads(g) == before


def test_evidence_for_another_crime_does_not_name_an_unnamed_one():
    """The review's other probe: a PC evidenced for blow 1 absorbed the unnamed blow 2 (no patrol, no bounty)."""
    g = T.game()
    victim, witness, eye = T.npcs(g, 3)
    event(g, witness, victim)
    T.crime(g, witnesses=[eye])
    g.play("wait 30 minutes")
    (k,) = unknown(g)
    g.play("wait a day")
    assert g.state["entities"][k]["suspect"] is None and g.state["entities"][k]["stage"] == "patrol"
