"""Plan step 4 (H1-4a): the request ledger. One request id is one submission: its fingerprint covers the payload as typed and
the door it came through; the reader (a model interpreter) and the referee model are invoked at most once per id, whatever
fails or moves in between (I20); a committed id answers with the identical response and receipt and touches nothing (I3, I17).
Offline: scripted narrator, a counting stand-in for the model interpreter."""
from __future__ import annotations

import hashlib
import json

from runtime import interpret as IP, ledger, project, referee as RF, store as ST, turn
from runtime.tests.test_p01_narration import BRIEF, NOW
from runtime.tests.test_turn_atomicity import Flaky, canon, snapshot


SPELL = "I try to cast a spell to summon light"      # a deliberate-lane deed: the referee model and the narrator both run


class Reader:
    """A counting stand-in for the model interpreter: the rule reading, offered as a trusted fixture reading."""
    name = "fixture"

    def __init__(self):
        self.calls: list[str] = []

    def interpret(self, text, cands, scope=None):
        self.calls.append(text)
        it = IP.RuleProvider().interpret(text, cands, scope)
        it.provider = "fixture"
        return it


def new_game(path=":memory:", seed="txn", provider=None, reader=True):
    g = turn.Game.create(str(path), BRIEF, seed, provider or Flaky(), now_fn=NOW)
    if reader:
        g.interpreter = Reader()
    return g


def table_digest(g):
    return g.store.core_digest()


def test_the_fingerprint_covers_the_payload_as_typed():
    g = new_game()
    r = g.play("look around", "r1")
    assert r.kind == "turn"
    before = (snapshot(g), table_digest(g))
    for typed in ("look  around", "look around ", "​look around", "look\naround"):    # cleaned alike, typed differently
        e = g.play(typed, "r1")
        assert (e.kind, e.text) == ("error", "r1 reused with a different payload"), typed
    assert (snapshot(g), table_digest(g)) == before                # rejected with a stable error; nothing changed
    assert g.play("look around", "r1").replayed                    # the original payload still answers


def test_the_fingerprint_covers_the_door():
    g = new_game()
    g.play("/status", "c1")
    before = table_digest(g)
    e = g.play("look around", "c1")                                # same id, another door and payload
    assert e.kind == "error" and "different payload" in e.text
    assert table_digest(g) == before


def test_a_rejected_mismatch_before_commit_changes_nothing_and_the_right_payload_still_runs():
    fl = Flaky("unavailable")
    g = new_game(provider=fl)
    assert g.play(SPELL, "r1").kind == "error"                     # failed: nothing committed
    before = snapshot(g)
    e = g.play("wait", "r1")
    assert e.kind == "error" and "different payload" in e.text
    assert snapshot(g) == before and g.store.invocations("r1")["interpreter"] == 1   # the changed text was not even read
    fl.mode = None
    assert g.play(SPELL, "r1").kind == "turn"


def test_an_id_written_before_the_ledger_is_accepted_under_its_old_fingerprint_once():
    g = new_game()
    g.store.db.execute("INSERT INTO request(request_id, payload_hash, state, base_seq, started_at) VALUES (?,?,?,?,?)",
                       ("old", ST.payload_hash({"text": "look around"}), "failed", 0, 1.0))
    assert g.play("look around", "old").kind == "turn"
    e = g.play("wait", "old")                                      # re-stamped with the full fingerprint: strict from now on
    assert "different payload" in e.text


def test_a_duplicate_of_a_committed_id_returns_the_identical_receipt_and_touches_nothing():
    g = new_game()
    first = g.play("go to the market", "r1")
    assert first.kind == "turn" and first.receipt
    r = first.receipt
    evs = [e for e in g.store.events() if e["turn"] == first.turn]
    assert r["event_ids"] == [e["id"] for e in evs] and r["turn"] == first.turn
    assert r["batch_digest"] == hashlib.sha256("\n".join(project.canonical_json(e) for e in evs).encode()).hexdigest()
    assert r["head_hash"] == g.store.get_meta("head_hash") and r["fingerprint"]
    before = (snapshot(g), table_digest(g), g.store.invocations("r1"))
    for _ in range(3):
        d = g.play("go to the market", "r1")
        assert d.replayed and d.receipt == r and (d.kind, d.text, d.turn) == (first.kind, first.text, first.turn)
    assert (snapshot(g), table_digest(g), g.store.invocations("r1")) == before     # not one table touched
    assert g.store.receipt("r1") == r


def test_a_fresh_id_with_the_same_text_is_independent():
    g = new_game()
    a, b = g.play("wait", "a"), g.play("wait", "b")
    assert a.turn != b.turn and a.receipt["event_ids"] != b.receipt["event_ids"]


def test_the_reader_is_invoked_once_per_id_across_a_narration_failure_and_the_resend():
    fl = Flaky()
    g = new_game(provider=fl)
    ctl = new_game(seed="txn")                                     # the control: never failed
    ctl.play("go to the market", "m")
    g.play("go to the market", "m")
    ctl.play("I try to cast a spell to summon light", "r1")
    fl.mode = "unavailable"
    assert g.play("I try to cast a spell to summon light", "r1").kind == "error"
    assert g.store.invocations("r1") == {"interpreter": 1, "referee": 1}
    fl.mode = None
    ok = g.play("I try to cast a spell to summon light", "r1")
    assert ok.kind == "turn" and g.store.invocations("r1") == {"interpreter": 1, "referee": 1}
    assert g.interpreter.calls.count("I try to cast a spell to summon light") == 1
    assert canon(g) == canon(ctl)                                  # the retry met the same reading and the same dice


def test_the_dice_of_a_retry_are_the_dice_of_the_failed_attempt():
    fl = Flaky()
    g = new_game(provider=fl)
    g.play("go to the market", "m")
    seen = []
    real = RF.roll
    RF.roll = lambda seed, t, *a, **k: (seen.append((seed, t)), real(seed, t, *a, **k))[1]
    try:
        fl.mode = "unavailable"
        g.play("I try to cast a spell to summon light", "r1")
        fl.mode = None
        g.play("I try to cast a spell to summon light", "r1")
    finally:
        RF.roll = real
    assert len(seen) >= 2 and len(set(seen)) == 1                  # one (seed, turn): the failed attempt does not use the slot


def test_a_resend_after_a_head_conflict_reuses_the_recorded_reading(tmp_path):
    g = new_game(tmp_path / "c.db")
    g.play("go to the market", "w")
    peer = turn.Game.open(str(tmp_path / "c.db"), Flaky(), now_fn=NOW)
    done = []

    def fault(stage, game):
        if stage == "resolved" and game is g and not done:
            done.append(peer.play("wait", "peer").kind)            # a peer commits while this turn is staged
    turn._FAULT = fault
    try:
        e = g.play("look around", "r2")
    finally:
        turn._FAULT = None
    assert done == ["turn"] and e.kind == "error" and "world moved" in e.text.lower()
    assert g.store.invocations("r2")["interpreter"] == 1
    ok = g.play("look around", "r2")
    assert ok.kind == "turn" and g.store.invocations("r2")["interpreter"] == 1
    assert g.interpreter.calls.count("look around") == 1


def test_the_healed_retry_reuses_the_recorded_reading(tmp_path):
    import sqlite3
    from runtime import narration as N
    g = new_game(tmp_path / "h.db")
    g.play("go to the market", "w")
    real, state = N.narrate, {"n": 0}

    def boom(*a, **k):
        state["n"] += 1
        if state["n"] == 1:
            raise sqlite3.OperationalError("database is locked")    # a busy index: derived data, served privately and retried once
        return real(*a, **k)
    N.narrate = boom
    try:
        r = g.play(SPELL, "r3")
    finally:
        N.narrate = real
    assert state["n"] == 2 and r.kind == "turn"                    # the whole turn ran twice under one id ...
    assert g.store.invocations("r3")["interpreter"] == 1 and g.interpreter.calls.count(SPELL) == 1   # ... one reading


def test_a_recorded_reading_that_no_longer_grounds_ends_in_a_stable_no_world_change_outcome():
    fl = Flaky("unavailable")
    g = new_game(provider=fl)
    g.play("go to the market", "m")
    assert g.play(SPELL, "r4").kind == "error"
    fl.mode = None
    # the world moved on: what the first reading grounded to is no longer what the same words ground to
    g.store.db.execute("UPDATE request_record SET body=? WHERE request_id='r4' AND kind='grounded'", (json.dumps({"digest": "0" * 64}),))
    before = (canon(g), g.store.last_turn())
    r = g.play(SPELL, "r4")
    assert r.kind == "clarify" and r.text == turn.UNGROUNDED_TEXT
    assert (canon(g), g.store.last_turn()) == before               # no world change
    again = g.play(SPELL, "r4")
    assert again.replayed and again.text == r.text and g.store.invocations("r4")["interpreter"] == 1   # stable, persisted


def test_the_interpretation_record_round_trips_exactly():
    g = new_game()
    w = g.world()
    for line in ("go to the market", "I give the stallholder 2 copper", "\"Good morning,\" I say", "I try to cast a spell to summon light"):
        it = IP.interpret(w, line)
        back = ledger.interpretation_from_json(json.loads(ledger.dumps(ledger.interpretation_to_json(it))))
        assert back == it, line
