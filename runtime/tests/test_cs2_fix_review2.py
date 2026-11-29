"""Causal S2, second review (2026-11-21): a crime joins a search only if it was still running when the watch learned of
it; a report a bounty brought forward is dated from the bounty; a case is never named back in time through a recognition
made later. Each failed before the fix (probes in the review)."""
import pytest

from runtime import watch as W
from runtime.tests import test_p39_watch as T
from runtime.tests.test_cs1_d6_reporting import witness_away_from_the_watch
from runtime.tests.test_cs2_unknown_cases import event, unknown


@pytest.fixture(autouse=True)
def _sure(monkeypatch):
    monkeypatch.setitem(W.WT, "report_base", 5.0)
    monkeypatch.setitem(W.WT, "investigate_daily", 0.0)


def _attribution(g, cid, holder, route):
    """An account that the PC did crime `cid`, held by `holder`."""
    aid = f"CLM-{1 + max(int(x.split('-')[1]) for x in g.state['claims']):06d}"

    def build(st, t, n):
        st, e1 = g._raw(st, "claim", {"id": aid, "statement": "a stranger struck someone", "truth": "true", "sensitivity": "private",
                                      "about": g.pc, "kind": "attribution", "deed": "damage", "of": cid,
                                      "ids": {"actor": g.pc}, "origin": g.state["claims"][cid]["origin"]}, t, t, n)
        st, e2 = g._raw(st, "learn", {"entity": holder, "claim_id": aid, "route": route}, t, t, n, parts=[(holder, "actor")])
        return st, [e1, e2]
    T.commit(g, build)
    return aid


def test_a_crime_learned_after_a_search_lapsed_in_the_same_wait_opens_its_own_case(monkeypatch):
    def run(waits):
        monkeypatch.setitem(W.UC, "lapse_days", 30)
        g = T.game()
        victim = T.npcs(g, 1)[0]
        wa = witness_away_from_the_watch(g)
        event(g, wa, victim)
        g.play("wait 30 minutes")
        (k1,) = unknown(g)
        tp = g.state["clock"]
        monkeypatch.setitem(W.UC, "lapse_days", (tp + 3 - g.state["entities"][k1]["opened_t"]) / 1440)   # lapses in 3 minutes
        event(g, wa, victim)                                   # a second unnamed blow, reported 10 minutes from now
        for w in waits:
            g.play(w)
        ents = g.state["entities"]
        return sorted((ents[k]["stage"], ents[k].get("incident"), ents[k]["opened_t"] - tp) for k in unknown(g))
    one, split = run(["wait 30 minutes"]), run(["wait 5 minutes", "wait 25 minutes"])
    assert one == split
    assert [x for x in one if x[0] == "open"], one          # the second crime has its own case, whatever the split


def test_a_report_a_bounty_brought_forward_is_dated_from_the_bounty(monkeypatch):
    monkeypatch.setitem(W.WT, "report_base", -1.0)            # nobody comes forward unprompted...
    monkeypatch.setitem(W.UC, "bounty_report_bonus", 5.0)    # ...everyone once the bounty is in effect
    g = T.game()
    m = W.members(g.state, g.region, T.town(g))[0]
    victim, eye = T.npcs(g, 2)
    cid = event(g, m, victim)                                  # a watchman saw the blow, not who struck
    aid = _attribution(g, cid, eye, "witnessed")
    g.play("wait 30 minutes")
    (k,) = unknown(g)
    for w in ("wait 3 days", "wait 3 days"):
        g.play(w)
    e = g.state["entities"][k]
    reports = [ev["t_start"] for ev in g.store.events() if ev["kind"] == "tell" and ev["payload"].get("claim_id") == aid]
    assert reports and min(reports) >= e["bounty_t"], (reports, e["bounty_t"])
    assert e.get("suspect") == g.pc and e["named_t"] >= e["bounty_t"]
    steps = [ev["t_start"] for ev in g.store.events() if ev["kind"] == "thread_update" and ev["payload"].get("thread") == k]
    assert steps == sorted(steps), steps                     # no step is dated before one already committed


def test_an_old_account_that_starts_to_count_on_a_meeting_names_no_one_back_in_time():
    g = T.game()
    victim, witness = T.npcs(g, 2)
    cid = event(g, witness, victim)
    g.play("wait 30 minutes")
    (k,) = unknown(g)
    m = W.members(g.state, g.region, T.town(g))[0]
    _attribution(g, cid, m, "overheard")                       # hearsay about a stranger: it names nobody
    for w in ("wait 3 days", "wait 3 days"):
        g.play(w)
    assert g.state["entities"][k].get("suspect") is None

    def meet(st, t, n):
        st, e = g._raw(st, "utterance", {"speaker": g.pc, "listener": m, "act": "greet", "topic": "", "text": "I am the traveller.",
                                         "introduce": True}, t, t, n, parts=[(g.pc, "actor"), (m, "target")])
        return st, [e]
    T.commit(g, meet)
    met = g.state["clock"]
    g.play("wait 30 minutes")
    e = g.state["entities"][k]
    assert e.get("suspect") == g.pc and e["named_t"] >= met, (e.get("named_t"), met)
    steps = [ev["t_start"] for ev in g.store.events() if ev["kind"] == "thread_update" and ev["payload"].get("thread") == k]
    assert steps == sorted(steps), steps
