"""Causal S2 gate (docs/working/CAUSAL_WORLD_AUDIT_2026-11-20.md, stage S2): CW-009, 015, 016, 017, 026, 027, 028. The
directive's own wording is not in this repository; each test states the reading the audit gives it (section 3)."""
import copy

import pytest

from runtime import consequence as CQ, llm, narration as N, turn, watch as W, world as WORLD
from runtime.tests import test_p39_watch as T
from runtime.tests.test_cs1_d6_reporting import witness_away_from_the_watch
from runtime.tests.test_cs2_unknown_cases import event, unknown
from runtime.tests.test_p01_narration import BRIEF, NOW


@pytest.fixture(autouse=True)
def _rules(monkeypatch):
    monkeypatch.setitem(W.WT, "report_base", 5.0)
    monkeypatch.setitem(W.WT, "investigate_daily", 0.0)


def test_cw009_talk_alone_opens_no_case_and_costs_no_name():
    """CW-009: town talk with nobody's account behind it neither opens a case nor lowers the PC in the eyes of people who
    never met them."""
    g = T.game()
    cid = T.crime(g)

    def talk(st, t, n):
        st, e = g._raw(st, "rumor", {"claim_id": cid, "place": T.town(g), "hops": 0}, t, t, n, vis="public")
        return st, [e]
    T.commit(g, talk)
    g.play("wait 6 hours")
    assert W.cases(g.state, g.pc) == [] and W.evidence(g.state, g.region, T.town(g), g.pc) == 0
    folk = [k for k in T.npcs(g, 10) if not WORLD.recognises(g.state, k, g.pc)]
    assert folk and all(CQ.reputation(g.state, g.region, k, g.pc, g.state["clock"])[0] == 0 for k in folk)


def test_cw015_a_crime_with_no_name_still_becomes_a_case():
    """CW-015: a reported crime whose doer nobody can name is a case for the watch, with no suspect."""
    g = T.game()
    victim, witness = T.npcs(g, 2)
    event(g, witness, victim)
    g.play("wait 30 minutes")
    (k,) = unknown(g)
    assert g.state["entities"][k]["suspect"] is None and g.state["entities"][k]["deed"] == "damage"


def test_cw016_a_victim_who_keeps_quiet_keeps_it_private(monkeypatch):
    """CW-016: what only the victim knows, and keeps to themselves, does not become town talk."""
    monkeypatch.setitem(WORLD.RU["retell"], "victim_shift", -5.0)
    monkeypatch.setitem(W.WT, "report_base", -5.0)
    g = T.game()
    (victim,) = T.npcs(g, 1)
    cid = event(g, victim, victim)
    g.play("wait 2 days")
    assert not any(cid in rows for rows in g.state.get("place_claims", {}).values())


def test_cw017_reports_reach_the_watch_in_person_and_corroboration_earns_a_warrant():
    """CW-017: witnesses report what they saw in person, after the walk to the watch; two accounts earn a warrant."""
    g = T.game()
    first = witness_away_from_the_watch(g)
    second = next(k for k in T.npcs(g, 20) if k != first)
    T.crime(g, witnesses=[first, second])
    g.play("wait 5 minutes")
    assert not [k for k in W.cases(g.state, g.pc) if g.state["entities"][k]["stage"] == "warrant"]
    g.play("wait 15 minutes")
    assert [k for k in W.cases(g.state, g.pc) if g.state["entities"][k]["stage"] == "warrant"]


def test_cw026_identification_comes_only_from_evidence_even_when_it_is_wrong():
    """CW-026: the watch names whom the accounts it holds point at, never whom the truth names; a mistaken eyewitness
    account names an innocent."""
    g = T.game()
    victim, witness, eye, innocent = T.npcs(g, 4)
    cid = event(g, witness, victim)
    g.play("wait 30 minutes")
    (k,) = unknown(g)
    aid = f"CLM-{1 + max(int(x.split('-')[1]) for x in g.state['claims']):06d}"

    def mistaken(st, t, n):
        st, e1 = g._raw(st, "claim", {"id": aid, "statement": "the porter struck someone in the market", "truth": "false",
                                      "sensitivity": "local", "about": innocent, "kind": "attribution", "deed": "damage", "of": cid,
                                      "ids": {"actor": innocent, "target": victim}, "origin": st["claims"][cid]["origin"]}, t, t, n)
        st, e2 = g._raw(st, "learn", {"entity": eye, "claim_id": aid, "route": "witnessed"}, t, t, n, parts=[(eye, "actor")])
        return st, [e1, e2]
    T.commit(g, mistaken)
    g.play("wait 30 minutes")
    assert g.state["entities"][k]["suspect"] == innocent


def test_cw027_an_unsolved_crime_brings_a_patrol_then_a_bounty_announced_first():
    """CW-027: with no name, the watch patrols, then announces a bounty, which takes effect only after it was announced."""
    g = T.game()
    victim, witness = T.npcs(g, 2)
    event(g, witness, victim)
    g.play("wait 30 minutes")
    (k,) = unknown(g)
    g.play("wait a day")
    assert g.state["entities"][k]["stage"] == "patrol" and W.patrol_from(g.state, T.town(g)) is not None
    g.play("wait 2 days")
    signalled = g.state["clock"]
    assert g.state["entities"][k]["stage"] == "bounty_signalled" and not W.bounty_on(g.state, T.town(g), "damage", signalled)
    g.play("wait 2 days")
    assert W.bounty_on(g.state, T.town(g), "damage", g.state["clock"])


def test_cw028_narration_never_writes_who_did_it():
    """CW-028: whatever the narrator says about who did what, no claim, attribution or case comes of it."""
    def loud(req):
        out = N.scripted_narrator(req)
        return out.replace(N.STOP, " Everyone in town knows the porter struck the miller, and the watch is after him.\n" + N.STOP, 1)
    g = turn.Game.create(":memory:", BRIEF, "p39", llm.ScriptedProvider(loud), now_fn=NOW)
    g.play("go to the market")
    before = (copy.deepcopy(g.state["claims"]), W.cases(g.state, None, open_only=False))
    g.play("look around")
    after = (g.state["claims"], W.cases(g.state, None, open_only=False))
    assert not [c for k, c in after[0].items() if k not in before[0] and c.get("kind") in ("attribution", "incident")]
    assert after[1] == before[1]
