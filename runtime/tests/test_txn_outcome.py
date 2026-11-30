"""Plan steps 5/6 (E12 pilot, Option A): the final resolved-outcome boundary on three handlers.

Death -> heir -> estate (turn.pc_fate, lifecourse.heir_events/estate_events), give and buy transfers (mechanics), and make and
alter through effects.compile. For each: (1) every derived event of a real turn is in the one batch `authorise_outcome` sees;
(2) a prohibited derived event injected after the early checks, before final authorisation, is refused with no visible
change; (3) mutating one approved event after approval is rejected by the digest check; (4) the intended lawful transitions
still commit. Plus: the guard runs inside the commit transaction, a bare commit is impossible without the test-only switch, and a
policy refusal is never swallowed by a world step.
"""
from __future__ import annotations

import hashlib
import json

import pytest

from runtime import llm, narration as N, outcome as OUT, project, referee as RF, safety as SAFE, store as ST, turn
from runtime.tests.test_p01_narration import BRIEF, NOW
from runtime.tests.test_things_m1 import SUCCESS, go
from runtime.tests.test_turn_atomicity import snapshot


@pytest.fixture(autouse=True)
def _success(monkeypatch):
    monkeypatch.setattr(RF, "roll", lambda seed, t, index=0: list(SUCCESS))


def new_game(seed="txn-out", brief=BRIEF):
    return turn.Game.create(":memory:", brief, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


class Spy:
    """Records every batch `authorise_outcome` is handed, and what it approved."""

    def __init__(self, monkeypatch):
        self.sealed: list[OUT.StagedOutcome] = []
        self.approvals = []
        real = OUT.authorise_outcome

        def spy(game, staged):
            self.sealed.append(staged)
            a = real(game, staged)
            self.approvals.append(a)
            return a
        monkeypatch.setattr(OUT, "authorise_outcome", spy)

    @property
    def last(self):
        return self.sealed[-1]


def turn_events(g, turn_no):
    return [e for e in g.store.events() if e["turn"] == turn_no]


def assert_batch_is_the_committed_turn(g, spy, r):
    """0 unreviewed derived events: what was committed IS what the final authorisation saw, event for event, byte for byte."""
    sealed = spy.last
    committed = turn_events(g, r.turn)
    assert [e["id"] for e in sealed.events] == [e["id"] for e in committed]
    assert list(sealed.events_json) == [project.canonical_json(e) for e in committed]
    assert r.receipt["batch_digest"] == hashlib.sha256("\n".join(sealed.events_json).encode()).hexdigest()
    assert project.records(project.replay(g.store.events())) == project.records(g.state)      # nothing written outside the staged list
    return sealed


# ---------- the three handlers: real turns ----------

def lethal_game(monkeypatch):
    from runtime.tests.test_p40_offscreen import game as p40_game
    g = p40_game("txn-death")
    stall = next(p for p in g.world().present())
    hp = g.state["entities"][g.pc]["hp"]

    def frail(st, t, n):
        st, e = g._raw(st, "damage", {"entity": g.pc, "amount": hp - 2, "source": "a fever"}, t, t, n, parts=[(g.pc, "target")],
                       changes=[(g.pc, "hp", "inc", hp, 2)])
        return st, [e]
    from runtime.tests.test_p41_lifecourse import commit
    commit(g, frail)
    monkeypatch.setattr(RF, "roll", lambda seed, t, index=0: [1, 1])                                  # the blow fails: the fever does the rest
    monkeypatch.setattr(turn, "CONFIRM_RISKY_DEFAULT", True)
    return g, stall


def test_death_heir_estate_every_derived_event_is_in_the_authorised_batch(monkeypatch):
    g, stall = lethal_game(monkeypatch)
    old, spy = g.pc, Spy(monkeypatch)
    assert g.play(f"I punch {stall['name']}").kind == "confirm"
    r = g.play("yes")
    assert r.kind == "turn" and g.state["entities"][old]["status"] == "dead" and g.pc != old       # (4) the lawful transition commits
    sealed = assert_batch_is_the_committed_turn(g, spy, r)
    kinds = [e["kind"] for e in sealed.events]
    assert "status_change" in kinds and "create_entity" in kinds                                     # the death and the heir
    engine = dict(sealed.engine_by_seq)
    derived = [e for e in sealed.events if e["seq"] in engine]
    assert {"status_change", "create_entity"} <= {e["kind"] for e in derived}                        # derived events carry explicit tags
    assert {engine[e["seq"]] for e in derived} <= {"death", "estate", "bedside"}
    assert all(OUT.engine_lawful(engine[e["seq"]], e, old) for e in derived)                         # and the tag is valid for each
    assert json.loads(sealed.meta_json)["pc_id"] == g.pc                                             # the heir's id commits with the batch


@pytest.mark.parametrize("line", ["I give the stallholder 2 copper.", "I buy a rope."])
def test_give_and_buy_transfers_are_in_the_authorised_batch(monkeypatch, line):
    g = new_game("txn-give")
    go(g, "market")
    spy = Spy(monkeypatch)
    coin = g.state["entities"][g.pc]["inventory"].get("copper", 0)
    r = g.play(line)
    assert r.kind == "turn"
    sealed = assert_batch_is_the_committed_turn(g, spy, r)
    transfers = [e for e in sealed.events if e["kind"] == "transfer"]
    assert transfers and g.state["entities"][g.pc]["inventory"].get("copper", 0) < coin             # (4) coin moved, once
    assert not dict(sealed.engine_by_seq)                                                            # willed by the player, no engine tag


def test_make_and_alter_are_in_the_authorised_batch(monkeypatch):
    g = new_game("txn-make")
    spy = Spy(monkeypatch)
    r = g.play("I break a leg off the old table.")                                                   # alter + create_entity
    assert r.kind == "turn"
    sealed = assert_batch_is_the_committed_turn(g, spy, r)
    assert {"alter", "create_entity"} <= {e["kind"] for e in sealed.events}
    go(g, "market")
    g.play("I buy a rope.")
    r = g.play("I craft a snare from the rope.")                                                     # make
    assert r.kind == "turn"
    sealed = assert_batch_is_the_committed_turn(g, spy, r)
    assert "make" in {e["kind"] for e in sealed.events}


# ---------- (2) a prohibited derived event injected after the early checks ----------

def inject_before_sealing(monkeypatch, build, tag=None):
    """At the seam between the complete staging and the seal, append an event nobody checked."""
    def fault(stage, game):
        if stage != "sealing":
            return
        d = game._draft
        t = game.store.last_turn() + 1
        st, e = build(game, d["state"], t)
        d["events"].append(e)
        d["state"] = st
        if tag:
            game._engine[e["seq"]] = tag
    monkeypatch.setattr(turn, "_FAULT", fault)


def pc_gives_coin(game, st, t):
    npc = next(k for k, e in st["entities"].items() if e.get("type") == "npc" and e.get("loc") == st["entities"][game.pc]["loc"])
    n, m = st["entities"][game.pc]["inventory"].get("copper", 0), st["entities"][npc]["inventory"].get("copper", 0)
    return game._raw(st, "transfer", {"itype": "copper", "qty": 1, "from": game.pc, "to": npc, "for": "nothing"}, t, t, t,
                     parts=[(game.pc, "actor"), (npc, "target")],
                     changes=[(game.pc, "inventory.copper", "inc", n, n - 1), (npc, "inventory.copper", "inc", m, m + 1)])


def snapshot_without_ops(g):
    """The turn snapshot minus the request ledger and the operational meta a refused turn legitimately writes: the safety
    window entry of its line (outside canon) and the failed call's billing tokens."""
    s = snapshot(g)
    s.pop("committed")
    s["meta"] = {k: v for k, v in s["meta"].items() if k not in ("safety_window", "billing")}
    return s


@pytest.mark.parametrize("tag", [None, "death", "estate"], ids=["untagged", "tag_for_the_wrong_kind_of_goods", "tag_estate_pc_goods"])
def test_a_prohibited_derived_event_injected_before_final_authorisation_is_refused_with_no_visible_change(monkeypatch, tag):
    g = new_game("txn-inject")
    g.play("look around", "warm")
    before = snapshot_without_ops(g)
    spy = Spy(monkeypatch)
    inject_before_sealing(monkeypatch, pc_gives_coin, tag)
    r = g.play("look around", "r1")                                                                  # a turn that gives nothing away
    assert r.kind == "error" and "cannot happen" in r.text
    assert spy.sealed and any(e["kind"] == "transfer" for e in spy.sealed[-1].events)               # the final check SAW the injection
    assert not spy.approvals                                                                         # and refused it
    assert snapshot_without_ops(g) == before                                                         # 0 visible state change
    assert g.store.request_state("r1") == "failed"
    assert g.store.db.execute("SELECT reason FROM request WHERE request_id='r1'").fetchone()[0].startswith("outcome:")
    monkeypatch.setattr(turn, "_FAULT", None)
    assert g.play("look around", "r1").kind == "turn"                                                # without the injection: it commits


def test_a_child_harm_injected_before_final_authorisation_is_the_child_harm_refusal(monkeypatch):
    from runtime.tests.test_safety_child_canon import world
    g, cid = world("txn-child")
    g.play("look around", "warm")
    before = snapshot_without_ops(g)

    def hurt(game, st, t):
        hp = st["entities"][cid].get("hp") or 3
        return game._raw(st, "damage", {"entity": cid, "amount": 1, "source": "a test"}, t, t, t, parts=[(game.pc, "actor"), (cid, "target")],
                         changes=[(cid, "hp", "inc", hp, hp - 1)])
    inject_before_sealing(monkeypatch, hurt)
    r = g.play("look around", "r1")
    assert r.kind == "safety" and r.text == SAFE.MSG["child_harm_canon"]
    assert snapshot_without_ops(g) == before and SAFE.list_incidents(g.store)[-1]["door"] == "canon"


def test_an_engine_tag_is_valid_only_for_the_kinds_its_authority_emits():
    pc = "PC-000001"
    inh = {"kind": "transfer", "payload": {"from": pc, "to": "NPC-1", "for": "inheritance"}}
    assert OUT.engine_lawful("death", inh, pc)
    assert not OUT.engine_lawful("death", {"kind": "transfer", "payload": {"from": pc, "to": "NPC-1", "for": "a gift"}}, pc)
    assert not OUT.engine_lawful("death", {"kind": "utterance", "payload": {"speaker": pc}}, pc)
    assert not OUT.engine_lawful("estate", {"kind": "move", "payload": {"entity": pc}}, pc)
    assert not OUT.engine_lawful("nonsense", inh, pc)


# ---------- (3) mutating an approved event after approval ----------

@pytest.mark.parametrize("mutate", ["event", "meta"])
def test_mutating_the_batch_after_approval_is_rejected_by_the_digest_check(monkeypatch, mutate):
    g = new_game("txn-tamper")
    g.play("look around", "warm")
    before = snapshot_without_ops(g)
    state = {}
    real = OUT.authorise_outcome

    def spy(game, staged):
        state["approval"] = real(game, staged)
        return state["approval"]
    monkeypatch.setattr(OUT, "authorise_outcome", spy)

    def fault(stage, game):
        if stage == "authorised":
            if mutate == "event":
                game._draft["events"][0]["salience"] = 9
            else:
                game._draft["meta"]["tampered"] = True
    monkeypatch.setattr(turn, "_FAULT", fault)
    seen = []
    real_commit = ST.Store.commit_turn

    def watching(self, **kw):
        try:
            return real_commit(self, **kw)
        except OUT.ApprovalMismatch as e:
            seen.append(e)
            raise
    monkeypatch.setattr(ST.Store, "commit_turn", watching)
    r = g.play("wait", "r1")
    assert seen and r.kind == "error"                                                                # refused by the digest, nothing else
    assert snapshot_without_ops(g) == before


def test_commit_turn_refuses_a_batch_that_differs_an_approval_for_another_head_or_request():
    g = new_game("txn-seal")
    st = g.state
    t = g.store.last_turn() + 1
    st2, e = g._raw(st, "time_pass", {"reason": "a test"}, st["clock"], st["clock"] + 5, t, parts=[(g.pc, "actor")])
    common = dict(request_id=None, turn=t, base_seq=st["seq"], scene_text="", segments=[], scene_meta={"kind": "correction"}, usage=[], response={})
    head = g.store.get_meta("head_hash")

    def sealed(**kw):
        a = dict(request_id=None, turn=t, base_seq=st["seq"], head_hash=head, events=[e], state=st2, mode="author")
        a.update(kw)
        return OUT.seal(**a)
    ok = OUT.authorise_outcome(g, sealed(mode="turn", default_ctx=("wait", None, set())))
    other = dict(e, summary="changed")
    for bad in (dict(events=[other]), dict(meta_updates={"x": 1}), dict(turn=t + 1)):
        kw = {**common, "events": [e], **bad}
        with pytest.raises((OUT.ApprovalMismatch, ST.Conflict)):
            g.store.commit_turn(approval=ok, **kw)
    stale = OUT.authorise_outcome(g, sealed(head_hash="0" * 64, mode="turn", default_ctx=("wait", None, set())))
    with pytest.raises(ST.Conflict):                                                                 # approved for another head
        g.store.commit_turn(approval=stale, **{**common, "events": [e]})
    assert g.store.head() == (st["seq"], head) or g.store.head()[0] == st["seq"]
    g.store.commit_turn(approval=ok, **{**common, "events": [e]})                                    # the exact batch commits
    assert g.store.head()[0] == e["seq"]


# ---------- (f) the guard inside the transaction, and no bare commit ----------

@pytest.mark.strict_commit
def test_a_bare_commit_without_a_guard_or_an_approval_is_impossible():
    g = new_game("txn-bare")
    t = g.store.last_turn() + 1
    st = g.state
    _, e = g._raw(st, "time_pass", {"reason": "a test"}, st["clock"], st["clock"] + 5, t, parts=[(g.pc, "actor")])
    kw = dict(request_id=None, turn=t, base_seq=st["seq"], events=[e], scene_text="", segments=[], scene_meta={}, usage=[], response={})
    assert ST.UNGUARDED_COMMIT_OK is False
    with pytest.raises(OUT.UnguardedCommit):                                                         # a guard, but no approval
        g.store.commit_turn(**kw)
    g.store.commit_guard = None
    with pytest.raises(OUT.UnguardedCommit):                                                         # neither
        g.store.commit_turn(**kw)
    assert g.store.head()[0] == st["seq"]


def test_the_test_only_switch_is_what_lets_a_bare_store_commit(monkeypatch):
    g = new_game("txn-switch")
    t = g.store.last_turn() + 1
    st = g.state
    _, e = g._raw(st, "time_pass", {"reason": "a test"}, st["clock"], st["clock"] + 5, t, parts=[(g.pc, "actor")])
    g.store.commit_guard = None
    monkeypatch.setattr(ST, "UNGUARDED_COMMIT_OK", True)
    g.store.commit_turn(request_id=None, turn=t, base_seq=st["seq"], events=[e], scene_text="", segments=[], scene_meta={}, usage=[], response={})
    assert g.store.head()[0] == e["seq"]


def test_the_commit_guard_runs_inside_the_transaction_on_the_head_it_applies_to():
    g = new_game("txn-guard")
    t = g.store.last_turn() + 1
    st = g.state
    _, e = g._raw(st, "time_pass", {"reason": "a test"}, st["clock"], st["clock"] + 5, t, parts=[(g.pc, "actor")])
    calls = []

    def guard(events, head=None):
        calls.append((g.store.db.in_transaction, head))
        raise SAFE.CommitRefused(["refused inside the transaction"])
    g.store.commit_guard = guard
    meta0 = g.store.get_meta("pace")
    with pytest.raises(SAFE.CommitRefused):
        g.store.commit_turn(request_id=None, turn=t, base_seq=st["seq"], events=[e], scene_text="", segments=[], scene_meta={}, usage=[],
                            response={}, meta_updates={"pace": "x"})
    assert calls == [(True, (st["seq"], g.store.get_meta("head_hash")))]                             # in the transaction, on the head
    assert g.store.get_meta("pace") == meta0 and g.store.head()[0] == st["seq"]                      # and the refusal rolled back the meta too


def test_the_real_guard_judges_the_head_even_when_the_games_own_state_is_not_it(monkeypatch):
    g = new_game("txn-stale")
    t = g.store.last_turn() + 1
    st = g.state
    _, e = g._raw(st, "time_pass", {"reason": "a test"}, st["clock"], st["clock"] + 5, t, parts=[(g.pc, "actor")])
    head = (st["seq"], g.store.get_meta("head_hash"))
    judged = []
    real = SAFE.commit_problems
    monkeypatch.setattr(SAFE, "commit_problems", lambda game, events: (judged.append(game.state["seq"]), real(game, events))[1])
    g.store.commit_guard([e], head)                                                                  # the game's state IS the head
    g.state = st | {"seq": st["seq"] + 3}                                                            # this game's view ran ahead of the head
    g.store.commit_guard([e], head)
    assert judged == [st["seq"], st["seq"]]                                                          # both judged on the head's own state


# ---------- (g) policy refusals are never swallowed; other failures keep their containment ----------

def test_a_policy_refusal_inside_a_world_step_is_not_swallowed(monkeypatch):
    g = new_game("txn-optional")
    g.play("look around", "warm")
    before = snapshot_without_ops(g)

    def refuses(self, staged, events, *a):
        raise SAFE.CommitRefused(["a step staged what no system may"])
    monkeypatch.setattr(turn.Game, "customs", refuses)
    r = g.play("wait", "r1")
    assert r.kind == "safety"                                                                        # answered as a refused commit, whole
    assert snapshot_without_ops(g) == before


def test_an_ordinary_failure_inside_a_world_step_is_still_contained(monkeypatch):
    g = new_game("txn-optional2")

    def breaks(self, staged, events, *a):
        raise RuntimeError("a bug in an optional step")
    monkeypatch.setattr(turn.Game, "customs", breaks)
    assert g.play("wait", "r1").kind == "turn"                                                       # the step is skipped, the turn stands


# ---------- no handler writes outside the staged list: nothing reaches the store between interpretation and the commit ----------

def writes_between_interpretation_and_commit(g, line):
    """Every write statement the store sees from the end of interpretation to the moment the batch is approved (staging,
    every world step and derived effect, narration, authorisation). Only the ledger's own recorded readings may appear."""
    log, on = [], []

    def trace(sql):
        s = sql.lstrip().upper()
        if on and s.startswith(("INSERT", "UPDATE", "DELETE", "REPLACE")):
            log.append(sql[:90])
    g.store.db.set_trace_callback(trace)

    def fault(stage, game):
        if stage == "interpreted":
            on.append(1)
        elif stage == "authorised":
            on.clear()
    turn._FAULT = fault
    try:
        r = g.play(line)
    finally:
        turn._FAULT = None
        g.store.db.set_trace_callback(None)
    return r, [x for x in log if "request_record" not in x]


@pytest.mark.parametrize("kind", ["death", "give", "buy", "make", "alter"])
def test_the_three_handlers_write_nothing_to_the_store_before_the_commit(monkeypatch, kind):
    if kind == "death":
        g, stall = lethal_game(monkeypatch)
        line = f"I punch {stall['name']}"
        assert g.play(line).kind == "confirm"
        line = "yes"
    else:
        g = new_game("txn-writes")
        if kind != "alter":
            go(g, "market")
        if kind == "make":
            g.play("I buy a rope.")
        line = {"give": "I give the stallholder 2 copper.", "buy": "I buy a rope.", "make": "I craft a snare from the rope.",
                "alter": "I break a leg off the old table."}[kind]
    r, writes = writes_between_interpretation_and_commit(g, line)
    assert r.kind == "turn" and writes == [], writes
