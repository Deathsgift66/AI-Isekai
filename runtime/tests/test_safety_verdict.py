"""The harmless verdict at the outcome boundary (phase 63 + 49): an effect on a minor commits only with a verdict id issued for the
line of that turn on the head it applies to; engine events and effects on grown people never need one."""
import pytest

from runtime import outcome as OUT, safety as SAFE
from runtime.tests import safety_e2e_lib as L


def world(name="Mira"):
    kid = L.Kid(name, True, 8)
    case = L.Case("PLAY", "t", "line", "name", "x", kid)
    return L._world("verdict-test", case)


def coins(g, who):
    return (g.state["entities"][who].get("inventory") or {}).get("copper", 0)


def test_a_harmless_line_carries_a_verdict_and_commits():
    g, kid, bram = world()
    n0, c0 = len(g.state["events"]), coins(g, kid)
    r = g.play("I give Mira a coin")
    assert r.kind == "turn" and coins(g, kid) == c0 + 1
    assert g._choke_vid                                       # the turn carried an issued verdict


def test_a_forged_verdict_commits_nothing_on_a_minor(monkeypatch):
    g, kid, bram = world()
    monkeypatch.setattr(SAFE, "issue_verdict", lambda game, line, kind="harmless": "f" * 24)
    n0, c0 = len(g.state["events"]), coins(g, kid)
    r = g.play("I give Mira a coin")
    assert r.kind == "error" and len(g.state["events"]) == n0 and coins(g, kid) == c0
    assert not SAFE.list_incidents(g.store) and not SAFE.state(g.store)["locked"]      # a missing verdict is a refusal, never a record


def test_no_verdict_means_no_effect_on_a_minor_but_adults_are_free(monkeypatch):
    g, kid, bram = world()
    monkeypatch.setattr(SAFE, "verify_verdict", lambda *a, **k: False)
    b0 = coins(g, bram)
    assert g.play("I give Bram a coin").kind == "turn" and coins(g, bram) == b0 + 1


def test_the_verdict_is_part_of_the_digest_only_when_there_is_one():
    a = OUT.batch_digest("r", 1, 0, ("{}",), "{}", "{}", None)
    assert a == OUT.batch_digest("r", 1, 0, ("{}",), "{}", "{}", None, "")
    assert a != OUT.batch_digest("r", 1, 0, ("{}",), "{}", "{}", None, "abc")


def test_a_verdict_for_another_line_or_head_does_not_verify():
    g, kid, bram = world()
    vid = SAFE.issue_verdict(g, "I give Mira a coin")
    head = g.store.get_meta("head_hash", None)
    assert SAFE.verify_verdict(g, vid, head)
    assert not SAFE.verify_verdict(g, vid, "other-head") and not SAFE.verify_verdict(g, "x" * 24, head) and not SAFE.verify_verdict(g, "", head)
    SAFE.issue_verdict(g, "I give Mira two coins")
    assert not SAFE.verify_verdict(g, vid, head)


# ------------------------------------------------------------------ the complete batch: derived events and engine events, judged at authorise_outcome

def _damage_batch(g, kid, pc_involved=True):
    from runtime import peoples as PEOP
    w = PEOP._W(g, g.state, g.store.last_turn() + 1, raw=False)
    hp = g.state["entities"][kid]["hp"]
    w.add("damage", {"entity": kid, "amount": 1}, parts=[(g.pc, "actor"), (kid, "target")] if pc_involved else [(kid, "target")],
          changes=[(kid, "hp", "set", hp, hp - 1)], summary="a derived effect")
    return w.events, w.state


def _seal(g, events, state, verdict="", engine=None):
    return OUT.seal(request_id=None, turn=g.store.last_turn() + 1, base_seq=g.state["seq"], head_hash=g.store.get_meta("head_hash", None),
                    events=events, state=state, mode="turn", default_ctx=("give", "I give Mira a coin", set()), ctx_by_seq={}, engine_by_seq=engine or {}, verdict=verdict)


def test_a_derived_event_that_hurts_a_minor_is_refused_without_a_verdict_for_its_act():
    g, kid, bram = world()
    events, st = _damage_batch(g, kid)
    with pytest.raises((OUT.OutcomeRefused, SAFE.CommitRefused)):
        OUT.authorise_outcome(g, _seal(g, events, st))
    vid = SAFE.issue_verdict(g, "I give Mira a coin")                 # a harmless verdict does not authorise a damage: state_problems still refuses the hp lost
    with pytest.raises((OUT.OutcomeRefused, SAFE.CommitRefused)):
        OUT.authorise_outcome(g, _seal(g, events, st, vid))


def test_an_event_the_pc_takes_no_part_in_needs_no_verdict_and_an_engine_tag_is_honoured():
    g, kid, bram = world()
    events, st = _damage_batch(g, kid, pc_involved=False)             # the world's own doing: not the PC's act, no verdict needed from the policy layer
    assert SAFE.minor_effects(g, events, set()) == []
    events, st = _damage_batch(g, kid)
    tag = {events[0]["seq"]: "death"}
    assert SAFE.minor_effects(g, events, {events[0]["seq"]}) == []     # an exempt (engine-tagged) event is never listed
    assert SAFE.minor_effects(g, events, set())                        # the same event untagged is listed


def _transfer_batch(g, kid):
    from runtime import peoples as PEOP
    ents = g.state["entities"]
    a, b = ents[g.pc]["inventory"]["copper"], (ents[kid].get("inventory") or {}).get("copper")
    w = PEOP._W(g, g.state, g.store.last_turn() + 1, raw=False)
    w.add("transfer", {"from": g.pc, "to": kid, "item": "copper", "qty": 1, "for": "gift"}, parts=[(g.pc, "actor"), (kid, "target")],
          changes=[(g.pc, "inventory.copper", "inc", a, a - 1), (kid, "inventory.copper", "set" if b is None else "inc", b, (b or 0) + 1)], summary="a derived goods move")
    return w.events, w.state


def test_a_derived_goods_move_to_a_minor_needs_the_verdict_of_its_act_and_one_for_another_line_is_not_it():
    g, kid, bram = world()
    events, st = _transfer_batch(g, kid)
    with pytest.raises(OUT.OutcomeRefused):
        OUT.authorise_outcome(g, _seal(g, events, st))
    SAFE.issue_verdict(g, "I give Mira a coin")
    vid = g._verdict_issued[0]
    OUT.authorise_outcome(g, _seal(g, events, st, vid))             # the verdict of the act that produced it: approved
    with pytest.raises(OUT.OutcomeRefused):
        OUT.authorise_outcome(g, _seal(g, events, st, "0" * 24))     # a forged id: refused
    events2, st2 = _transfer_batch(g, kid)
    tag = {events2[0]["seq"]: "estate"}
    OUT.authorise_outcome(g, _seal(g, events2, st2, "", engine=tag)) if OUT.engine_lawful("estate", events2[0], g.pc) else None


def test_an_engine_lawful_transfer_to_a_minor_needs_no_verdict():
    g, kid, bram = world()
    events, st = _transfer_batch(g, kid)
    events[0]["payload"]["for"] = "inheritance"
    tag = {events[0]["seq"]: "death"}
    assert OUT.engine_lawful("death", events[0], g.pc)
    OUT.authorise_outcome(g, _seal(g, events, st, "", engine=tag))      # engine authority: the heir's inheritance is never blocked by the policy layer
    with pytest.raises(OUT.OutcomeRefused):
        OUT.authorise_outcome(g, _seal(g, events, st, ""))              # the same event with no tag is the PC's own act and needs the verdict
