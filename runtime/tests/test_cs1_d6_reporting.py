"""Causal S1, D6 (docs/working/CAUSAL_WORLD_AUDIT_2026-11-20.md): a report reaches the watch in person. Someone standing
with a watch member tells them at once; someone elsewhere in the town needs the walk to the watch house first
(`report_delay_minutes`); someone out of town cannot report to it at all until they are back."""
import pytest

from runtime import watch as W
from runtime.tests import test_p39_watch as T
from runtime.world import _settlement


@pytest.fixture(autouse=True)
def _sure(monkeypatch):
    monkeypatch.setitem(W.WT, "report_base", 5.0)          # every witness means to report
    monkeypatch.setitem(W.WT, "investigate_daily", 0.0)


def told_watch(g, cid):
    ms = W.members(g.state, g.region, T.town(g))
    return [b for b in g.state["beliefs"] if b["claim_id"] == cid and b["holder_id"] in ms and b["valid_to"] is None]


def witness_away_from_the_watch(g):
    ms = W.members(g.state, g.region, T.town(g))
    posts = {g.state["entities"][m]["loc"] for m in ms}
    return next(k for k in T.npcs(g, 20) if g.state["entities"][k]["loc"] not in posts)


def move(g, who, to):
    frm = g.state["entities"][who]["loc"]

    def build(st, t, n):
        st, e = g._raw(st, "move", {"entity": who, "from": frm, "to": to, "mode": "walk"}, t, t + 5, n, parts=[(who, "actor")],
                       changes=[(who, "loc", "set", frm, to)], loc=to)
        return st, [e]
    T.commit(g, build)


def test_a_witness_elsewhere_in_town_reports_after_the_walk_not_at_once():
    g = T.game()
    w = witness_away_from_the_watch(g)
    cid = T.crime(g, witnesses=[w])
    g.play("wait 5 minutes")
    assert told_watch(g, cid) == []                                  # still on the way to the watch house
    g.play("wait 10 minutes")
    (b,) = told_watch(g, cid)
    assert b["source_kind"] == f"told_by:{w}" and b["valid_from"] - g.state["claims"][cid]["origin"]["t"] >= W.WT["report_delay_minutes"]


def test_a_witness_standing_with_the_watch_tells_them_at_once():
    g = T.game()
    m = T.warden(g)
    w = witness_away_from_the_watch(g)
    ms = W.members(g.state, g.region, T.town(g))
    now = g.state["clock"]
    assert W.report_to(g.state, g.region, w, ms, now, now) is None             # elsewhere, and just now: not yet
    assert W.report_to(g.state, g.region, w, ms, now, now + W.WT["report_delay_minutes"]) in ms   # after the walk
    move(g, w, g.state["entities"][m]["loc"])
    assert W.report_to(g.state, g.region, w, ms, g.state["clock"], g.state["clock"]) == m        # face to face: at once


def test_nothing_reaches_the_watch_from_another_town():
    g = T.game()
    w = witness_away_from_the_watch(g)
    here = T.town(g)
    far = next(e["id"] for e in sorted(g.state["entities"].values(), key=lambda e: e["id"]) if e.get("type") == "loc"
               and _settlement(g.region, e["id"]) not in (here, None))
    move(g, w, far)
    cid = T.crime(g)

    def learns_there(st, t, n):                                      # they hear of it where they are: in the far town
        st, e = g._raw(st, "learn", {"entity": w, "claim_id": cid, "route": "told_by"}, t, t, n, parts=[(w, "actor")], loc=far)
        return st, [e]
    T.commit(g, learns_there)
    g.play("wait a day")
    assert g.state["entities"][w]["loc"] == far and told_watch(g, cid) == []
