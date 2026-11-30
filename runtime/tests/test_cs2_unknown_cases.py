"""Causal S2, item 3: a crime the watch knows of but whose doer nobody can name opens a case with no suspect (one per deed
and town). On a clock fixed when it opened it escalates to a patrol, then a bounty announced as talk before it takes
effect. Only evidence names a suspect; the case then converts to an ordinary one."""
import pytest

from runtime import watch as W, world as WORLD
from runtime.tests import test_p39_watch as T

DAY = 1440


@pytest.fixture(autouse=True)
def _sure(monkeypatch):
    monkeypatch.setitem(W.WT, "report_base", 5.0)
    monkeypatch.setitem(W.WT, "investigate_daily", 0.0)


def event(g, witness, victim):
    """A blow on `victim` that `witness` saw happen without seeing who did it: an event claim only."""
    cid = f"CLM-{1 + max(int(k.split('-')[1]) for k in g.state['claims']):06d}"

    def build(st, t, n):
        here = st["entities"][g.pc]["loc"]
        st, e1 = g._raw(st, "claim", {"id": cid, "statement": "someone was struck in the market", "truth": "true", "sensitivity": "local",
                                      "about": victim, "kind": "incident", "deed": "struck", "ids": {"target": victim},
                                      "origin": {"place": here, "t": t}}, t, t, n)
        st, e2 = g._raw(st, "learn", {"entity": witness, "claim_id": cid, "route": "witnessed"}, t, t, n, parts=[(witness, "actor")])
        return st, [e1, e2]
    T.commit(g, build)
    return cid


def unknown(g):
    return [k for k in W.cases(g.state, None, open_only=False) if g.state["entities"][k].get("suspect") is None]


def test_a_reported_crime_with_no_name_opens_a_case_with_no_suspect_and_escalates():
    g = T.game()
    victim, witness = T.npcs(g, 2)
    cid = event(g, witness, victim)
    assert WORLD.is_event_claim(g.state["claims"][cid]) and cid in W.incident_claims(g.state)
    g.play("wait 30 minutes")
    (k,) = unknown(g)
    case = g.state["entities"][k]
    assert case["deed"] == "damage" and case["town"] == T.town(g) and case["stage"] == "open"
    assert case["patrol_t"] == case["opened_t"] + W.UC["patrol_after_days"] * DAY
    assert W.patrol_from(g.state, T.town(g)) == case["patrol_t"]
    event(g, witness, victim)                                       # a second unnamed blow: the same search
    g.play("wait 30 minutes")
    assert unknown(g) == [k]
    g.play("wait a day")
    assert g.state["entities"][k]["stage"] == "patrol"
    g.play("wait 2 days")
    assert g.state["entities"][k]["stage"] == "bounty_signalled"
    signal = [c for c in g.state["claims"].values() if c.get("kind") == "signal" and c.get("sensitivity") == "public"]
    assert signal and not W.bounty_on(g.state, T.town(g), "damage", g.state["clock"])   # announced, not yet in effect
    g.play("wait 2 days")
    assert g.state["entities"][k]["stage"] == "bounty" and W.bounty_on(g.state, T.town(g), "damage", g.state["clock"])
    assert g.state["entities"][k]["suspect"] is None                 # nobody named on nothing


def test_evidence_and_only_evidence_names_the_suspect():
    g = T.game()
    victim, witness, eye = T.npcs(g, 3)
    cid = event(g, witness, victim)
    g.play("wait 30 minutes")
    (k,) = unknown(g)
    aid = f"CLM-{1 + max(int(x.split('-')[1]) for x in g.state['claims']):06d}"

    def nobody(st, t, n):                                           # the truth exists, but nobody holds it
        st, e = g._raw(st, "claim", {"id": aid, "statement": "a stranger struck someone in the market", "truth": "true",
                                     "sensitivity": "local", "about": g.pc, "kind": "attribution", "deed": "damage", "of": cid,
                                     "ids": {"actor": g.pc, "target": victim}, "origin": g.state["claims"][cid]["origin"]}, t, t, n)
        return st, [e]
    T.commit(g, nobody)
    g.play("wait 30 minutes")
    assert g.state["entities"][k]["suspect"] is None

    def seen(st, t, n):                                             # an eyewitness who saw who did it
        st, e = g._raw(st, "learn", {"entity": eye, "claim_id": aid, "route": "witnessed"}, t, t, n, parts=[(eye, "actor")])
        return st, [e]
    T.commit(g, seen)
    g.play("wait 30 minutes")
    assert g.state["entities"][k]["suspect"] == g.pc                 # converted, not a second case
    assert [x for x in W.cases(g.state, g.pc, open_only=False)] == [k]
