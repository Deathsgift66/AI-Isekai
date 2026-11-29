"""Causal S1, D4 (docs/working/CAUSAL_WORLD_AUDIT_2026-11-20.md): the watch never reads a mystery's hidden truth. Whom it
suspects comes only from the clues its members hold, so a lead that points the wrong way is pursued like any other."""
import pytest

from runtime import mystery as MYS, watch as W
from runtime.tests import test_p39_watch as T
from runtime.world import _settlement


@pytest.fixture(autouse=True)
def _sure(monkeypatch):
    monkeypatch.setitem(W.WT, "report_base", 5.0)
    monkeypatch.setitem(W.WT, "investigate_daily", 1.0)      # the watch works the case every day


def test_the_watch_follows_the_clue_it_holds_not_the_hidden_truth():
    g = T.game()
    tid = next(t for t in MYS.open_mysteries(g.state)
               if W.members(g.state, g.region, _settlement(g.region, g.state["entities"][t].get("site") or "")))
    town = _settlement(g.region, g.state["entities"][tid]["site"])
    ms = W.members(g.state, g.region, town)
    cl = MYS.clues(g.state, tid)
    culprit = g.state["claims"][cl["truth"]]["about"]
    herring = next(k for k, e in sorted(g.state["entities"].items()) if e.get("type") == "npc" and k != culprit and k not in ms
                   and e.get("status", "alive") == "alive" and _settlement(g.region, e.get("loc") or "") == town
                   and k not in [g.state["claims"][c]["about"] for c in cl.values()])

    def build(st, t, n):                                       # the theft is reported, and a mistaken witness points at `herring`
        cid = f"CLM-{1 + max(int(k.split('-')[1]) for k in st['claims']):06d}"
        evs = []
        st, e = g._raw(st, "learn", {"entity": ms[0], "claim_id": cl["announce"], "route": "told_by"}, t, t, n, parts=[(ms[0], "actor")])
        evs.append(e)
        st, e = g._raw(st, "claim", {"id": cid, "statement": f"{st['entities'][herring]['name']} was seen at the scene", "truth": "false",
                                     "sensitivity": "local", "about": herring, "kind": "clue", "reveal": {"mystery": tid, "role": "witness"}},
                       t, t, n)
        evs.append(e)
        st, e = g._raw(st, "learn", {"entity": ms[0], "claim_id": cid, "route": "told_by"}, t, t, n, parts=[(ms[0], "actor")])
        evs.append(e)
        return st, evs
    T.commit(g, build)
    assert MYS.clues(g.state, tid)["witness"] != cl["witness"]   # the watch's witness lead is the mistaken one
    g.play("wait a day")
    against = {g.state["entities"][k]["suspect"] for k in W.cases(g.state, None, open_only=False)}
    assert herring in against                                  # pursued on the lead the watch holds
    held = {g.state["claims"][c]["about"] for r, c in MYS.clues(g.state, tid).items()
            if r in MYS.MY["weights"] and any(W._holds(g.state, m, c) for m in ms)}
    assert culprit in held or culprit not in against           # the culprit only on a clue held against them
