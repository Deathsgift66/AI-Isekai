"""Causal S2, review finding 4 (2026-11-21): the watch's patrol for an unnamed culprit catches offences in the streets
from its patrol time, however the player splits the wait. Off-screen life runs before the justice step that opens the
case, so one long wait used to simulate the patrol's days with no patrol (one 3-day wait caught nobody where three
1-day waits caught the stallholder twice)."""
import pytest

from runtime import factions as FAC, watch as W
from runtime.tests import test_p39_watch as T
from runtime.tests.test_cs1_d6_reporting import witness_away_from_the_watch
from runtime.tests.test_cs2_unknown_cases import event, unknown


@pytest.fixture(autouse=True)
def _patrol_only(monkeypatch):
    monkeypatch.setitem(W.WT, "report_base", 5.0)                 # the blow is reported at once
    monkeypatch.setitem(W.WT, "investigate_daily", 0.0)
    monkeypatch.setitem(W.UC, "patrol_detect", 1.0)               # the patrol sees every street offence...
    det = dict(W.WT["npc_law"]["detect"], watch_patrol=0.0, witness_here=0.0, witness_trait={}, trade_talk=0.0)
    monkeypatch.setitem(W.WT["npc_law"], "detect", det)           # ...and nothing else does
    monkeypatch.setattr(W, "defies", lambda *a, **k: True)        # the stallholder sells the banned goods every day


def _caught(waits):
    g = T.game()
    here = T.town(g)
    goods = ["bread", "herb", "torch", "rope"]                     # what this town's stallholder sells

    def law(st, t, n):
        fac = sorted(k for k, e in st["entities"].items() if e.get("type") == "faction")[0]
        laws = [dict(FAC.FR["laws"]["guild"], goods=goods, by=fac, from_t=t)]
        st, e = g._raw(st, "faction", {"faction": fac, "step": "law"}, t, t, n,
                       changes=[(here, "laws", "set", st["entities"][here].get("laws"), laws)])
        return st, [e]
    T.commit(g, law)
    event(g, witness_away_from_the_watch(g), T.npcs(g, 1)[0])     # a blow nobody can put a name to: a search, then a patrol
    for w in waits:
        g.play(w)
    (k,) = unknown(g)
    caught = sorted((ev["t_start"], ev["payload"]["entity"]["suspect"]) for ev in g.store.events()
                    if ev["kind"] == "create_entity" and ev["payload"]["entity"].get("law") == "banned_goods")
    return g.state["entities"][k]["patrol_t"], caught, g.state["clock"]


def test_the_patrol_catches_the_same_offences_however_the_wait_is_split():
    one, split = _caught(["wait 3 days"]), _caught(["wait 1 day"] * 3)
    assert one[2] == split[2]
    assert split[1] and all(t >= split[0] for t, _ in split[1]), split   # control: the patrol catches, never before it began
    assert one == split
