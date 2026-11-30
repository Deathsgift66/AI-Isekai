"""Causal S1 fix (review of 67d8eae): a holder reports a claim to the watch once. A witness who told one watch member and
later stands with another does not report the same thing again (no second statement, no second belief)."""
import pytest

from runtime import watch as W
from runtime.tests import test_p39_watch as T
from runtime.tests.test_cs1_d6_reporting import move, witness_away_from_the_watch


@pytest.fixture(autouse=True)
def _sure(monkeypatch):
    monkeypatch.setitem(W.WT, "report_base", 5.0)
    monkeypatch.setitem(W.WT, "investigate_daily", 0.0)


def statements_by(g, w, cid):
    told = [b["holder_id"] for b in g.state["beliefs"] if b["claim_id"] == cid and b["source_kind"] == f"told_by:{w}"]
    testimony = [k for k, c in g.state["claims"].items() if c.get("kind") == "testimony" and c.get("of") == cid and c.get("by") == w]
    return told, testimony


def test_a_witness_reports_once_whichever_member_they_meet(monkeypatch):
    from runtime import place as PL
    monkeypatch.setattr(PL, "scheduled", lambda npc, t, region, state, *a, **k: npc.get("loc"))   # people stay where they are put
    g = T.game("w2")                                               # a town with two watch members
    ms = W.members(g.state, g.region, T.town(g))
    assert len(ms) >= 2
    w = witness_away_from_the_watch(g)
    cid = T.crime(g, witnesses=[w])
    g.play("wait 15 minutes")
    (first,), testimony = statements_by(g, w, cid)
    assert testimony == []
    other = next(m for m in ms if m != first)
    move(g, w, g.state["entities"][other]["loc"])                   # now face to face with another member
    assert W.report_to(g.state, g.region, w, ms, g.state["clock"], g.state["clock"]) == other
    g.play("wait 10 minutes")
    told, testimony = statements_by(g, w, cid)
    assert told == [first] and testimony == []
