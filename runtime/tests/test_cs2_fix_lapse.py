"""Causal S2 fix (review of be2904d): a search for an unnamed culprit does not run forever. `lapse_days` after it opened,
if nobody has been named, it lapses with a closing step: the patrol and the bounty end."""
import pytest

from runtime import watch as W
from runtime.tests import test_p39_watch as T
from runtime.tests.test_cs2_unknown_cases import event

DAY = 1440


@pytest.fixture(autouse=True)
def _rules(monkeypatch):
    monkeypatch.setitem(W.WT, "report_base", 5.0)
    monkeypatch.setitem(W.WT, "investigate_daily", 0.0)
    monkeypatch.setitem(W.UC, "lapse_days", 6)


def test_an_unnamed_search_lapses_and_its_patrol_and_bounty_end():
    g = T.game()
    victim, witness = T.npcs(g, 2)
    event(g, witness, victim)
    g.play("wait 30 minutes")
    (k,) = [x for x, e in g.state["entities"].items() if e.get("kind") == "case" and e.get("suspect") is None]
    opened = g.state["entities"][k]["opened_t"]
    for w in ("wait 3 days", "wait 2 days"):
        g.play(w)
    assert W.bounty_on(g.state, T.town(g), "damage", g.state["clock"])
    g.play("wait 2 days")
    e = g.state["entities"][k]
    assert e["stage"] == "lapsed" and e["closed_t"] == opened + 6 * DAY and e["suspect"] is None
    assert not W.bounty_on(g.state, T.town(g), "damage", g.state["clock"])
    assert not W.patrolling(g.state, T.town(g), g.state["clock"]) and W.patrol_windows(g.state, T.town(g)) == []
