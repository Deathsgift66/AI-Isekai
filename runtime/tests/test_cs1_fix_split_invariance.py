"""Causal S1 fix (review of 67d8eae): talk and reports must not depend on how the player splits their time. The same
campaign run as one long wait and as many short waits ends with the story in the same towns and the same reports. Here a
witness is a traveller leaving town on the day of the crime: the story is told where they learned it, whenever the player
next looks."""
import copy

import pytest

from runtime import region as R, watch as W, world as WORLD
from runtime.tests import test_p39_watch as T


@pytest.fixture(autouse=True)
def _rules(monkeypatch):
    monkeypatch.setitem(W.WT, "report_base", 5.0)
    monkeypatch.setitem(W.WT, "investigate_daily", 0.0)
    monkeypatch.setitem(WORLD.RU["retell"], "base", 5.0)            # the traveller tells it
    monkeypatch.setitem(WORLD.RU["retell"], "victim_shift", -5.0)   # the victim keeps quiet


def campaign():
    g = T.game("w2")
    town = T.town(g)
    nb = sorted(R.neighbors(g.region, town), key=lambda x: x[1]["hours"]["foot"])[0][0]
    home = next(s["id"] for s in R.settlement_of(g.region, nb)["sites"]) if R.settlement_of(g.region, nb).get("sites") else nb
    victim, traveller = T.npcs(g, 2)
    st = copy.deepcopy(g.state)                                     # setup: a traveller from the next town, free to go home now
    st["entities"][traveller] = dict(st["entities"][traveller], home_loc=home, jailed_until=st["clock"])
    g.state = st
    cid = T.crime(g, witnesses=[victim, traveller])
    T.go_to(g, next(m for m in W.members(g.state, g.region, town)))  # the player walks off; the traveller sets out
    return g, cid, victim, traveller, town, nb


def outcome(g, cid):
    towns = sorted((t, rows[cid]["arrived"], rows[cid]["hops"]) for t, rows in g.state.get("place_claims", {}).items() if cid in rows)
    ms = {k for k, e in g.state["entities"].items() if W.is_watch(e)}
    reports = sorted({b["source_kind"] for b in g.state["beliefs"] if b["claim_id"] == cid and b["holder_id"] in ms} |
                     {"statement:" + c["by"] for c in g.state["claims"].values() if c.get("kind") == "testimony" and c.get("of") == cid})
    return towns, reports


@pytest.mark.parametrize("report", [5.0, -5.0])                     # with the watch told, and with nobody reporting
def test_one_long_wait_and_many_short_ones_end_the_same(report, monkeypatch):
    monkeypatch.setitem(W.WT, "report_base", report)
    long_g, cid, *_ = campaign()
    long_g.play("wait 3 days")
    short_g, cid2, *_ = campaign()
    assert cid2 == cid
    for _ in range(36):
        short_g.play("wait 2 hours")
    assert short_g.state["clock"] == long_g.state["clock"]
    assert outcome(long_g, cid) == outcome(short_g, cid)
    towns, _ = outcome(long_g, cid)
    assert towns                                                    # the story did travel


def unnamed_campaign():
    """A blow nobody can put a name to, seen by the traveller (leaving town) and a townsperson: an unknown-culprit case."""
    from runtime.tests.test_cs2_unknown_cases import event
    g = T.game("w2")
    town = T.town(g)
    nb = sorted(R.neighbors(g.region, town), key=lambda x: x[1]["hours"]["foot"])[0][0]
    home = next(s["id"] for s in R.settlement_of(g.region, nb)["sites"]) if R.settlement_of(g.region, nb).get("sites") else nb
    victim, traveller = T.npcs(g, 2)
    st = copy.deepcopy(g.state)
    st["entities"][traveller] = dict(st["entities"][traveller], home_loc=home, jailed_until=st["clock"])
    g.state = st
    cid = event(g, traveller, victim)
    T.go_to(g, next(m for m in W.members(g.state, g.region, town)))
    return g, cid


def watch_outcome(g, cid):
    """Who reported the crime, when, and the unknown case's whole clock and stage, and whether its bounty is on."""
    ms = {k for k, e in g.state["entities"].items() if W.is_watch(e)}
    told = sorted((b["holder_id"], b["source_kind"], b["valid_from"]) for b in g.state["beliefs"] if b["claim_id"] == cid and b["holder_id"] in ms)
    cases = sorted((e.get("deed"), e.get("town"), e.get("stage"), e.get("opened_t"), e.get("patrol_t"), e.get("signal_t"),
                    e.get("bounty_t"), e.get("suspect")) for e in g.state["entities"].values() if e.get("kind") == "case")
    bounty = W.bounty_on(g.state, T.town(g), "damage", g.state["clock"])
    return told, cases, bounty


def test_report_timing_and_the_unknown_case_do_not_depend_on_how_time_is_split():
    long_g, cid = unnamed_campaign()
    long_g.play("wait 3 days")
    long_g.play("wait 3 days")
    short_g, cid2 = unnamed_campaign()
    assert cid2 == cid
    for _ in range(72):
        short_g.play("wait 2 hours")
    assert short_g.state["clock"] == long_g.state["clock"]
    a, b = watch_outcome(long_g, cid), watch_outcome(short_g, cid)
    assert a == b
    told, cases, bounty = a
    assert told and cases and bounty                                 # reported, a case, and a bounty in effect by the end
