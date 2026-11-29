"""Causal S2 fix (review of be2904d): the watch's clocks come from history, not from when the player stops. A report is
dated when it reached the watch; a case against an unknown culprit opens when the watch learned of the crime, and its
patrol and bounty follow from that; a report's route reads where the holder learned it, never where people stand now."""
import pytest

from runtime import watch as W
from runtime.tests import test_p39_watch as T
from runtime.tests.test_cs1_d6_reporting import move, witness_away_from_the_watch
from runtime.tests.test_cs2_unknown_cases import event, unknown


@pytest.fixture(autouse=True)
def _sure(monkeypatch):
    monkeypatch.setitem(W.WT, "report_base", 5.0)
    monkeypatch.setitem(W.WT, "investigate_daily", 0.0)


def run(waits):
    g = T.game()
    victim = T.npcs(g, 1)[0]
    witness = witness_away_from_the_watch(g)
    cid = event(g, witness, victim)
    for w in waits:
        g.play(w)
    ms = W.members(g.state, g.region, T.town(g))
    told = sorted((b["holder_id"], b["source_kind"], b["valid_from"]) for b in g.state["beliefs"] if b["claim_id"] == cid and b["holder_id"] in ms)
    (k,) = unknown(g)
    case = {x: g.state["entities"][k].get(x) for x in ("stage", "opened_t", "patrol_t", "signal_t", "bounty_t")}
    return g.state["clock"], told, case


def test_one_long_wait_and_many_short_ones_keep_the_same_clocks():
    long_ = run(["wait 3 days", "wait 2 days"])                    # a wait is at most three days
    short = run(["wait 2 hours"] * 60)
    assert long_[0] == short[0]
    assert long_[1] == short[1] and long_[1]                         # the same report, by the same person, at the same time
    assert long_[2] == short[2] and long_[2]["stage"] == "bounty_signalled"


def test_a_report_is_dated_when_it_reached_the_watch():
    g = T.game()
    victim = T.npcs(g, 1)[0]
    witness = witness_away_from_the_watch(g)
    cid = event(g, witness, victim)
    t0 = g.state["clock"]
    g.play("wait 3 hours")
    ms = W.members(g.state, g.region, T.town(g))
    (b,) = [b for b in g.state["beliefs"] if b["claim_id"] == cid and b["holder_id"] in ms]
    assert b["valid_from"] == t0 + W.WT["report_delay_minutes"]       # not the end of the three hours
    (k,) = unknown(g)
    assert g.state["entities"][k]["opened_t"] == b["valid_from"]


def test_where_people_stand_now_does_not_make_a_report_immediate():
    g = T.game()
    m = T.warden(g)
    w = witness_away_from_the_watch(g)
    learned = g.state["entities"][w]["loc"]
    ms = W.members(g.state, g.region, T.town(g))
    move(g, w, g.state["entities"][m]["loc"])                       # they walk up to the watchman afterwards
    now = g.state["clock"]
    assert W.report_route(g.state, g.region, w, ms, now, now, learned) is None          # still the walk from where they learned it
    assert W.report_route(g.state, g.region, w, ms, now, now + W.WT["report_delay_minutes"], learned)[1] == \
        now + W.WT["report_delay_minutes"]
