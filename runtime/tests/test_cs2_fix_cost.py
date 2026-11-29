"""Causal S2 fix (review of be2904d): the unknown-culprit step does not rescan every belief for every crime it has ever
seen. Crimes nobody has reported cost no belief scans; old crimes are not looked at again."""
import pytest

from runtime import watch as W
from runtime.tests import test_p39_watch as T


@pytest.fixture(autouse=True)
def _sure(monkeypatch):
    monkeypatch.setitem(W.WT, "report_base", 5.0)
    monkeypatch.setitem(W.WT, "investigate_daily", 0.0)


def plant_events(g, n):
    victim = T.npcs(g, 1)[0]

    def build(st, t, k):
        evs = []
        base = 1 + max(int(x.split("-")[1]) for x in st["claims"])
        for i in range(n):
            st, e = g._raw(st, "claim", {"id": f"CLM-{base + i:06d}", "statement": f"someone was struck ({i})", "truth": "true",
                                         "sensitivity": "local", "about": victim, "kind": "incident", "deed": "struck",
                                         "ids": {"target": victim}, "origin": {"place": st["entities"][g.pc]["loc"], "t": t}}, t, t, k)
            evs.append(e)
        return st, evs
    T.commit(g, build)


def test_unreported_crimes_cost_no_belief_scans(monkeypatch):
    g = T.game()
    plant_events(g, 40)
    calls = []
    real = W._holds
    monkeypatch.setattr(W, "_holds", lambda state, who, cid: calls.append(cid) or real(state, who, cid))
    g.play("wait 10 minutes")
    assert len(calls) < 40                                           # not one scan of every belief per crime per member
