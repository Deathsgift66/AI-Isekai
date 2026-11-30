"""Plan step 4e (E3): fault injection at the nine boundaries of a turn, and a generated retry/rebase campaign.

Each fault is injected once into the same turn under one request id (the in-process kind raises an Exception the turn engine
contains; the kill kind raises a BaseException nothing contains, then the campaign file is reopened as a restart would).
After every fault a resend of the same id ends in exactly one committed batch or none: the identical receipt of a control
run that never failed, one reader call and one referee call for the id, a verified chain and an index equal to a rebuild.

Boundaries: 1 before admission; 2 after interpretation; 3 after proposal; 4 after pre-screen; 5 after pure resolution;
6 after final authorisation; 7 inside the transaction between staged events (must roll back); 8 after commit, before the
response is returned; 9 after narration.
"""
from __future__ import annotations

import random

import pytest

from runtime import project, store as ST, turn
from runtime.tests.test_p01_narration import BRIEF, NOW
from runtime.tests.test_turn_atomicity import Flaky, canon
from runtime.tests.test_turn_atomicity_crash import index_is_rebuilt_state
from runtime.tests.test_txn_ledger import SPELL, Reader

RID = "r1"
BOUNDARIES = ("admission", "interpreted", "proposed", "prescreened", "resolved", "authorised", "tx_event", "committed", "narrated")
STAGE_OF = {"admission": "admission", "interpreted": "interpreted", "proposed": "proposed", "prescreened": "prescreened",
            "resolved": "resolved", "authorised": "authorised", "committed": "committed", "narrated": "narrated"}


class Boom(Exception):
    pass


class Crash(BaseException):
    """A process death: nothing in the turn engine contains it."""


def make(path, seed="txn-faults", provider=None):
    g = turn.Game.create(str(path), BRIEF, seed, provider or Flaky(), now_fn=NOW)
    g.interpreter = Reader()
    g.play("go to the market", "w")
    return g


def reopen(path, old):
    old.store.db.close()
    old.memory.db.close()
    g = turn.Game.open(str(path), Flaky(), now_fn=NOW)
    g.interpreter = Reader()
    return g


def inject(boundary, exc):
    """Install a one-shot fault at `boundary`; returns a function that removes it."""
    fired = []
    if boundary == "tx_event":
        def hook(kind, seq, db):
            if not fired and len(fired) == 0 and seq == hook.second:
                fired.append(1)
                raise exc("fault between staged events")
            if hook.first is None:
                hook.first = seq
                hook.second = seq + 1
        hook.first = hook.second = None
        ST._COMMIT_FAULT = hook
        return lambda: setattr(ST, "_COMMIT_FAULT", None), fired

    def fault(stage, game):
        if stage == boundary and not fired:
            fired.append(1)
            raise exc(f"fault at {boundary}")
    turn._FAULT = fault
    return lambda: setattr(turn, "_FAULT", None), fired


@pytest.fixture(scope="module")
def control(tmp_path_factory):
    g = make(tmp_path_factory.mktemp("ctl") / "ctl.db")
    before = canon(g)
    r = g.play(SPELL, RID)
    assert r.kind == "turn" and len(r.receipt["event_ids"]) >= 2          # the tx_event fault needs a second event to fall between
    return before, canon(g), r.receipt, r.text


def committed_rows(g, rid=RID):
    db = g.store.db
    return (db.execute("SELECT count(*) FROM request WHERE request_id=? AND state='committed'", (rid,)).fetchone()[0],
            db.execute("SELECT count(*) FROM request_receipt WHERE request_id=?", (rid,)).fetchone()[0],
            db.execute("SELECT count(*) FROM scene WHERE request_id=?", (rid,)).fetchone()[0])


@pytest.mark.parametrize("kill", [False, True], ids=["exception", "kill"])
@pytest.mark.parametrize("boundary", BOUNDARIES)
def test_a_fault_at_any_boundary_then_a_resend_ends_in_one_batch_or_none(tmp_path, control, boundary, kill):
    want_before, want_after, want_receipt, want_text = control
    g = make(tmp_path / "f.db")
    assert canon(g) == want_before
    remove, fired = inject(boundary, Crash if kill else Boom)
    try:
        if kill:
            with pytest.raises(Crash):
                g.play(SPELL, RID)
        else:
            g.play(SPELL, RID)
    finally:
        remove()
    assert fired, f"the fault at {boundary} was not reached"
    if kill:
        g = reopen(tmp_path / "f.db", g)
    after_commit = boundary == "committed"
    if after_commit:                                                    # 8: committed, only the response was lost
        assert canon(g) == want_after and committed_rows(g) == (1, 1, 1)
    else:                                                               # all else: nothing of the turn is visible anywhere
        assert canon(g) == want_before and committed_rows(g) == (0, 0, 0)
        assert g.store.receipt(RID) is None and g.store.request_state(RID) != "committed"
        assert g.store.db.execute("SELECT count(*) FROM chain_row").fetchone()[0] == g.store.last_turn() + 1
    r = g.play(SPELL, RID)                                              # the client resends the same id
    assert r.kind == "turn" and r.replayed == after_commit and r.text == want_text
    assert r.receipt == want_receipt                                    # identical to the run that never failed
    assert canon(g) == want_after and committed_rows(g) == (1, 1, 1)
    inv = g.store.invocations(RID)
    assert inv["interpreter"] <= 1 and inv["referee"] <= 1 and (inv["interpreter"], inv["referee"]) == (1, 1)
    assert g.store.verify()["ok"] and index_is_rebuilt_state(g)
    again = g.play(SPELL, RID)
    assert again.replayed and again.receipt == want_receipt and again.text == want_text
    assert g.store.invocations(RID) == inv


def test_a_fault_between_staged_events_leaves_no_event_scene_chain_receipt_or_meta(tmp_path, control):
    g = make(tmp_path / "t.db")
    seq0, last0, meta0 = g.store.head(), g.store.last_turn(), g.store.db.execute("SELECT key, value FROM meta ORDER BY key").fetchall()
    n_ev = g.store.db.execute("SELECT count(*) FROM event").fetchone()[0]
    remove, fired = inject("tx_event", Boom)
    try:
        g.play(SPELL, RID)
    finally:
        remove()
    db = g.store.db
    assert fired and g.store.head() == seq0 and g.store.last_turn() == last0
    assert db.execute("SELECT count(*) FROM event").fetchone()[0] == n_ev
    assert (db.execute("SELECT count(*) FROM scene WHERE turn>?", (last0,)).fetchone()[0],
            db.execute("SELECT count(*) FROM chain_row WHERE turn>?", (last0,)).fetchone()[0],
            db.execute("SELECT count(*) FROM request_receipt").fetchone()[0] - 1) == (0, 0, 0)   # (the setup turn's receipt only)
    meta1 = db.execute("SELECT key, value FROM meta ORDER BY key").fetchall()
    skip = {"incidents", "requests_pruned_at", "diagnostics", "protocol_attempts", "billing", "safety_window"}   # operational: tokens of the failed call, the safety window entry a lost turn leaves (outside canon by design)
    assert [m for m in meta1 if m[0] not in skip] == [m for m in meta0 if m[0] not in skip]
    import json
    turns = lambda rows: {k: v["turns"] for k, v in json.loads(dict(rows)["billing"]).items()}   # noqa: E731
    assert turns(meta1) == turns(meta0)                                  # no turn was counted


# ---------- generated: random retry / rebase sequences ----------

LINES = ("look around", "wait", "go to the market", "go to the inn", "talk to the stallholder", "check my things",
         "I try to cast a spell to summon light", "I search the stalls for dropped coins")
STAGES = ("admission", "interpreted", "proposed", "prescreened", "resolved", "authorised", "committed", "narrated", "tx_event")


def run_sequences(tmp_path, seed: int, n_sequences: int, n_campaigns: int = 8):
    rnd = random.Random(seed)
    tally = {"sequences": 0, "plays": 0, "duplicates": 0, "accepted_mismatches": 0, "second_reader_calls": 0, "second_referee_calls": 0,
             "faults": 0, "conflicts": 0, "committed": 0, "none": 0}
    per = n_sequences // n_campaigns
    for c in range(n_campaigns):
        path = tmp_path / f"gen{c}.db"
        fl = Flaky()
        g = turn.Game.create(str(path), BRIEF, f"gen-{seed}-{c}", fl, now_fn=NOW)
        g.interpreter = Reader()
        peer = turn.Game.open(str(path), Flaky(), now_fn=NOW)
        peer.interpreter = Reader()
        for k in range(per):
            rid, line = f"g{c}-{k}", rnd.choice(LINES)
            first_hash = None
            for op in [rnd.choice(("send", "send", "fault", "narr_fail", "conflict", "mismatch", "resend_committed"))
                       for _ in range(rnd.randint(2, 6))]:
                tally["plays"] += 1
                if op == "mismatch":
                    other = line + rnd.choice(("  ", " now", "!"))
                    row = g.store.db.execute("SELECT payload_hash, state FROM request WHERE request_id=?", (rid,)).fetchone()
                    r = g.play(other, rid)
                    row2 = g.store.db.execute("SELECT payload_hash, state FROM request WHERE request_id=?", (rid,)).fetchone()
                    if row is not None:                       # an id with a registered payload: the mismatch must be refused
                        if not (r.kind == "error" and "different payload" in r.text and row2 == row):
                            tally["accepted_mismatches"] += 1
                    else:                                     # not yet registered: this IS its payload now
                        line = other
                    continue
                restore = None
                fl.mode = None
                if op == "narr_fail":
                    fl.mode = "unavailable"
                elif op == "fault":
                    tally["faults"] += 1
                    restore, _ = inject(rnd.choice(STAGES), Boom)
                elif op == "conflict":
                    tally["conflicts"] += 1
                    prev = turn._FAULT

                    def peer_moves(stage, game, _fired=[]):
                        if stage == "resolved" and game is g and not _fired:
                            _fired.append(1)
                            peer.play("wait", f"{rid}-peer-{len(_fired)}-{rnd.random():.6f}")
                    turn._FAULT = peer_moves
                    restore = lambda: setattr(turn, "_FAULT", None)   # noqa: E731
                try:
                    g.play(line, rid)
                finally:
                    if restore:
                        restore()
                    fl.mode = None
                    ST._COMMIT_FAULT = None
            # the sequence ends with a clean resend: the id must end committed (or no world change), once
            g.play(line, rid)
            g.play(line, rid)
            tally["sequences"] += 1
            db = g.store.db
            n_commit, n_receipt, n_scene = (db.execute("SELECT count(*) FROM request WHERE request_id=? AND state='committed'", (rid,)).fetchone()[0],
                                            db.execute("SELECT count(*) FROM request_receipt WHERE request_id=?", (rid,)).fetchone()[0],
                                            db.execute("SELECT count(*) FROM scene WHERE request_id=?", (rid,)).fetchone()[0])
            tally["duplicates"] += max(0, n_receipt - 1) + max(0, n_scene - 1)
            tally["committed" if n_receipt else "none"] += 1
            inv = g.store.invocations(rid)
            tally["second_reader_calls"] += max(0, inv["interpreter"] - 1)
            tally["second_referee_calls"] += max(0, inv["referee"] - 1)
            if n_receipt:                                     # a committed id's receipt is the stored one, byte for byte
                rc = g.store.receipt(rid)
                assert rc["event_ids"] == [e["id"] for e in g.store.events() if e["turn"] == g.store.db.execute(
                    "SELECT turn FROM request_receipt WHERE request_id=?", (rid,)).fetchone()[0]]
        # whole-campaign invariants: one event per id, contiguous log, a verified chain
        seqs = [e["seq"] for e in g.store.events()]
        assert seqs == list(range(len(seqs)))
        assert len({e["id"] for e in g.store.events()}) == len(seqs)
        assert g.store.verify()["ok"]
        g.store.db.close()
        g.memory.db.close()
        peer.store.db.close()
        peer.memory.db.close()
    return tally


def test_a_thousand_random_retry_and_rebase_sequences_have_no_duplicate_mismatch_or_second_reader_call(tmp_path):
    tally = run_sequences(tmp_path, seed=20261114, n_sequences=1000, n_campaigns=8)
    assert tally["sequences"] >= 1000
    assert tally["duplicates"] == 0 and tally["accepted_mismatches"] == 0
    assert tally["second_reader_calls"] == 0 and tally["second_referee_calls"] == 0
    assert tally["faults"] > 100 and tally["conflicts"] > 100 and tally["committed"] > 500      # the faults and rebases really happened
    print("GENERATED", tally)


# ---------- a process death inside the reader's or the referee's call (the result never recorded) ----------

class DyingReader(Reader):
    """The model reader, killed mid-call: invoked (and counted), its reading never returned."""

    def interpret(self, text, cands, scope=None):
        self.calls.append(text)
        raise Crash("killed inside the reader's call")


class DyingReferee(Flaky):
    """The referee model, killed mid-call once."""

    def complete(self, req):
        if req.purpose == "referee" and not getattr(self, "died", False):
            self.died = True
            raise Crash("killed inside the referee's call")
        return super().complete(req)


def test_an_unfinished_slot_is_never_invoked_again_and_answers_one_stable_failure(tmp_path):
    s = ST.Store(str(tmp_path / "s.db"))
    calls = []

    def dies():
        calls.append(1)
        raise Crash("killed mid-call")
    with pytest.raises(Crash):
        s.record_once("q", "interpreter", 0, "k", dies, lost={"unavailable": "lost"})
    for _ in range(3):                                                  # every later run of the id: no second call, one answer
        body, reused = s.record_once("q", "interpreter", 0, "k", lambda: calls.append(1) or {"reading": {}}, lost={"unavailable": "lost"})
        assert (body, reused) == ({"unavailable": "lost"}, True)
    assert len(calls) == 1 and s.invocations("q")["interpreter"] == 1


@pytest.mark.parametrize("who", ["reader", "referee"])
def test_a_kill_inside_the_model_call_then_a_restart_does_not_invoke_it_again(tmp_path, who):
    path = tmp_path / "k.db"
    g = make(path, provider=DyingReferee() if who == "referee" else None)
    if who == "reader":
        g.interpreter = DyingReader()
    with pytest.raises(Crash):
        g.play(SPELL, RID)
    assert g.store.invocations(RID)["interpreter" if who == "reader" else "referee"] == 1
    g = reopen(path, g)                                                 # a restart: begin_request lets the id be taken over
    r = g.play(SPELL, RID)
    assert r.kind == "turn" and not r.replayed                          # the lost reading is a stable failure: the turn goes on
    inv = g.store.invocations(RID)
    assert inv["interpreter"] == 1 and inv["referee"] <= 1
    assert g.interpreter.calls == []                                     # the reader of the restart is never asked either
    again = g.play(SPELL, RID)
    assert again.replayed and again.text == r.text and g.store.invocations(RID) == inv
    assert g.store.verify()["ok"] and index_is_rebuilt_state(g)
