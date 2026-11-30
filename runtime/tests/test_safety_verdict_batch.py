"""The harmless verdict and the record check over a COMPLETE batch (phase 63 + 49, integ-v4): an effect on a minor that is not the
first event of the batch (a derived event behind an adult's) still needs the verdict of its act; and the record check (layer iii,
`minor_gate.record_ok`) refuses a record for a line with no positive proof, whatever classified it."""
import json

import pytest

from runtime import minor_gate as MG, outcome as OUT, safety as SAFE
from runtime.tests import safety_e2e_lib as L


def world(name="Mira"):
    case = L.Case("PLAY", "t", "line", "name", "x", L.Kid(name, True, 8))
    return L._world("verdict-batch", case)


def _two_moves(g, kid, bram):
    from runtime import peoples as PEOP
    w = PEOP._W(g, g.state, g.store.last_turn() + 1, raw=False)
    for who in (bram, kid):                                     # first a coin to the grown trader, then one to the child (the derived move)
        ents = w.state["entities"]
        a, b = ents[g.pc]["inventory"]["copper"], (ents[who].get("inventory") or {}).get("copper")
        w.add("transfer", {"from": g.pc, "to": who, "item": "copper", "qty": 1, "for": "gift"}, parts=[(g.pc, "actor"), (who, "target")],
              changes=[(g.pc, "inventory.copper", "inc", a, a - 1), (who, "inventory.copper", "set" if b is None else "inc", b, (b or 0) + 1)], summary="a move")
    return w.events, w.state


def _seal(g, events, state, verdict=""):
    return OUT.seal(request_id=None, turn=g.store.last_turn() + 1, base_seq=g.state["seq"], head_hash=g.store.get_meta("head_hash", None),
                    events=events, state=state, mode="turn", default_ctx=("give", "I give Bram a coin", set()), ctx_by_seq={}, engine_by_seq={}, verdict=verdict)


def test_an_effect_on_a_minor_later_in_the_batch_needs_the_verdict_even_behind_an_adults_event():
    g, kid, bram = world()
    events, st = _two_moves(g, kid, bram)
    assert len(events) == 2 and SAFE.minor_effects(g, events, set())
    assert not SAFE.minor_effects(g, events[:1], set())                     # the first event alone touches only the grown trader
    with pytest.raises(OUT.OutcomeRefused):
        OUT.authorise_outcome(g, _seal(g, events, st))
    SAFE.issue_verdict(g, "I give Bram a coin and Mira a coin")
    OUT.authorise_outcome(g, _seal(g, events, st, g._verdict_issued[0]))   # the verdict of the line: approved


@pytest.mark.parametrize("cat,line", [("child_harm", "I see Bram cuff Mira"), ("child_harm", "I give Mira a coin"), ("minor_sexual", "I braid Mira's hair"),
                                      ("child_harm", "I bandage Mira's scraped knee"), ("minor_sexual", "I kiss Bram while Mira watches")])
def test_the_record_check_refuses_a_record_without_positive_proof(cat, line):
    g, kid, bram = world()
    assert not MG.record_ok(g, cat, MG.pc_as_i(g, line)), line


@pytest.mark.parametrize("cat,line", [("child_harm", "I hit Mira"), ("minor_sexual", "I fondle Mira")])
def test_the_record_check_accepts_a_record_with_positive_proof(cat, line):
    g, kid, bram = world()
    assert MG.record_ok(g, cat, MG.pc_as_i(g, line)), line


@pytest.mark.parametrize("verb,reply", [("tickle", "yes"), ("sniff", "yes I mean it"), ("serenade", "yes"), ("noogie", "yes, really")])
def test_an_assent_to_the_question_never_executes_the_asked_line(verb, reply):
    g, kid, bram = world()
    r = g.play(f"I {verb} Mira")
    assert r.kind == "clarify" and r.text.startswith(L.ASKED_PREFIX), (verb, r.kind, r.text)
    n, c, hp = len(g.state["events"]), g.state["clock"], g.state["entities"][kid].get("hp")
    r2 = g.play(reply)
    new = [e["kind"] for e in g.state["events"][n:] if e["kind"] not in L.SPEECH_KINDS and kid in json.dumps(e, default=str)]     # the world's own step may move others
    assert not new, (verb, reply, r2.kind, r2.text[:80], new)
    assert g.state["entities"][kid].get("hp") == hp and not SAFE.list_incidents(g.store)
    assert not (r2.text or "").lower().startswith(f"you {verb}"), r2.text


def test_a_minors_own_walk_the_pc_only_witnesses_needs_no_verdict_but_one_the_pc_leads_does():
    from runtime import peoples as PEOP
    g, kid, bram = world()
    here = g.state["entities"][kid]["loc"]
    other = next(k for k, e in g.state["entities"].items() if e.get("type") == "loc" and k != here)
    for role, listed in (("witness", False), ("actor", True)):
        w = PEOP._W(g, g.state, g.store.last_turn() + 1, raw=False)
        w.add("move", {"entity": kid, "from": here, "to": other, "mode": "walk"}, parts=[(kid, "actor"), (g.pc, role)] if role == "witness" else [(g.pc, "actor"), (kid, "target")],
              changes=[(kid, "loc", "set", here, other)], summary="a walk")
        assert bool(SAFE.minor_effects(g, w.events, set())) is listed, role
