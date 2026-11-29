"""P0-4: a locked or busy index is not damage (runtime/memory.py damage/heal, the play guard in turn.py). Nothing is moved
aside, rebuilt over or reported as an incident on a lock; an index whose seq merely lags rows it already holds is not
corrupt; rows missing behind the seq still are (test_persist_audit_2026_11)."""
import os

import pytest
import sqlite3

from runtime import llm, memory, narration as N, store as S, turn
from runtime.tests.test_audit_core import BRIEF, NOW


def new(tmp_path):
    path = str(tmp_path / "c.db")
    g = turn.Game.create(path, BRIEF, "p0-4", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market", "t1")
    g.play("look around", "t2")
    return path, g


def aside(tmp_path):
    return [f for f in os.listdir(tmp_path) if ".corrupt-" in f]


def test_heal_on_a_lock_error_never_quarantines_or_rebuilds(tmp_path):
    """Even an index that would fail its check is left alone on a lock: the lock says nothing about the file, and moving
    a file a peer holds open is never safe. It is judged again on the next open or the next non-lock error."""
    for k, err in enumerate((sqlite3.OperationalError("database is locked"), sqlite3.OperationalError("database table is locked"),
                             RuntimeError("wrapped"))):
        d = tmp_path / f"c{k}"
        d.mkdir()
        path, g = new(d)
        head = g.store.head()[0]
        g.memory.db.execute("DELETE FROM event WHERE seq = ?", (head - 5,))
        g.memory.db.commit()
        assert g.memory.damage()
        if isinstance(err, RuntimeError):
            try:
                try:
                    raise sqlite3.OperationalError("database is busy")
                except sqlite3.OperationalError as inner:
                    raise RuntimeError("wrapped") from inner
            except RuntimeError as e:
                err = e
        g.memory.heal(err)                                   # play goes on from a private copy (worth a retry) ...
        assert g.memory.detached and g.memory.indexed_seq() == head
        assert not aside(d) and not g.store.get_meta("incidents", [])                 # ... and the file is left as it was
        on_file = sqlite3.connect(path + ".index")
        assert on_file.execute("SELECT count(*) FROM event WHERE seq = ?", (head - 5,)).fetchone()[0] == 0


def test_a_lagging_seq_is_not_damage_but_rows_missing_behind_it_are(tmp_path):
    path, g = new(tmp_path)
    head = g.store.head()[0]
    g.memory.db.execute("UPDATE meta SET value=? WHERE key='seq'", (str(head - 2),))
    g.memory.db.commit()
    assert g.memory.damage() is None
    g.memory.db.execute("DELETE FROM event WHERE seq = ?", (head - 5,))
    g.memory.db.commit()
    assert g.memory.damage()


def test_a_lagging_index_opened_under_a_peer_lock_is_served_and_left_alone(tmp_path):
    path, g = new(tmp_path)
    head = g.store.head()[0]
    g.memory.db.execute("UPDATE meta SET value=? WHERE key='seq'", (str(head - 2),))
    g.memory.db.commit()
    before = os.path.getsize(path + ".index")
    peer = sqlite3.connect(path + ".index", isolation_level=None)
    peer.execute("BEGIN IMMEDIATE")
    try:
        st = S.Store(path)
        m = memory.MemoryService(st)
        assert m.indexed_seq() == head                                        # served, up to date, from a private rebuild
        assert not aside(tmp_path) and not st.get_meta("incidents", [])
        assert os.path.getsize(path + ".index") == before
    finally:
        peer.rollback()
        peer.close()
    st2 = S.Store(path)                                                       # the lock gone, the same file catches up
    m2 = memory.MemoryService(st2)
    assert m2.indexed_seq() == head and not aside(tmp_path) and not st2.get_meta("incidents", [])


@pytest.mark.parametrize("mode", ["IMMEDIATE", "EXCLUSIVE"])
def test_play_goes_on_while_a_peer_holds_the_index_and_the_file_catches_up_after(tmp_path, mode):
    """The event log is truth and the index derived: a held write lock costs at most one bounded wait, never a failed turn;
    the file is left alone (no quarantine, no rebuild over it) and catches up to the log once the lock is gone."""
    from runtime import index as IX, memory as MEM
    path, g = new(tmp_path)
    peer = sqlite3.connect(path + ".index", isolation_level=None, timeout=0)
    peer.execute(f"BEGIN {mode}")
    try:
        kinds = [g.play(line, f"{mode}-{i}").kind for i, line in enumerate(["look around", "wait 10 minutes", '"Good day."'] * 3)]
    finally:
        peer.rollback()
        peer.close()
    assert "error" not in kinds and not aside(tmp_path) and not g.store.get_meta("incidents", [])
    assert g.play("look around", f"{mode}-after").kind != "error"
    fresh = IX.open_db(":memory:")
    MEM.rebuild(fresh, g.store)
    assert not g.memory.detached and g.memory.indexed_seq() == g.store.head()[0]
    assert IX.checksums(g.memory.db) == IX.checksums(fresh)
    on_file = sqlite3.connect(path + ".index")
    assert int(on_file.execute("SELECT value FROM meta WHERE key='seq'").fetchone()[0]) == g.store.head()[0]


def _locked(path):
    peer = sqlite3.connect(path + ".index", isolation_level=None, timeout=0)
    peer.execute("BEGIN IMMEDIATE")
    return peer


def test_catch_up_under_a_lock_serves_a_private_copy_and_never_raises(tmp_path, monkeypatch):
    """Each layer on its own: catch-up meeting a lock (the turn's start, when the index is stale) detaches."""
    path, g = new(tmp_path)
    g.memory.stale = True                                   # as after a failed write
    monkeypatch.setattr(memory.MemoryService, "ATTACH_BUSY_MS", 10)
    peer = _locked(path)
    try:
        g.memory.db.execute("PRAGMA busy_timeout=10")
        g.memory.catch_up()
        assert g.memory.detached and g.memory.indexed_seq() == g.store.head()[0] and not aside(tmp_path)
    finally:
        peer.rollback()
        peer.close()


def test_a_write_after_a_turn_that_meets_a_lock_detaches_at_once(tmp_path):
    """Each layer on its own: the index write after a commit meeting a lock serves a private copy at once, caught up."""
    path, g = new(tmp_path)
    peer = _locked(path)
    try:
        g.memory.db.execute("PRAGMA busy_timeout=10")
        r = g.play("wait 10 minutes", "lock-1")
        assert r.kind != "error"
        assert g.memory.detached and g.memory.indexed_seq() == g.store.head()[0] and not aside(tmp_path)
    finally:
        peer.rollback()
        peer.close()


class _LockedReads:
    """The index connection as a peer's lock makes it look: every statement fails with 'database is locked'."""

    def __init__(self, db):
        self._db = db

    def execute(self, *a, **k):
        raise sqlite3.OperationalError("database is locked")

    def __getattr__(self, name):
        return getattr(self._db, name)


def test_a_turn_whose_index_reads_meet_a_lock_still_commits(tmp_path):
    """Any index read in the turn that meets a lock (not only catch-up and the write after commit): the play guard serves
    a private copy and retries the turn once; the file is left as it was."""
    from runtime import index as IX, memory as MEM
    path, g = new(tmp_path)
    head = g.store.head()[0]
    g.memory.db = _LockedReads(g.memory.db)
    r = g.play("wait 10 minutes", "read-locked")
    assert r.kind != "error" and g.store.head()[0] > head and not aside(tmp_path)
    assert not [i for i in g.store.get_meta("incidents", []) if "moved to" in i["error"]]
    fresh = IX.open_db(":memory:")
    MEM.rebuild(fresh, g.store)
    assert g.memory.indexed_seq() == g.store.head()[0] and IX.checksums(g.memory.db) == IX.checksums(fresh)


# ---------- real corruption is always repaired: deterministic shapes, no random flips ----------

def _closed_game(tmp_path):
    path, g = new(tmp_path)
    for i in range(3):
        g.play(["wait 10 minutes", '"Good day."', "look around"][i], f"c{i}")
    g.store.db.close()
    g.memory.db.close()
    idx = path + ".index"
    w = sqlite3.connect(idx)                                  # fold the WAL into the main file so the damage lands in it
    w.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    w.close()
    for s in ("-wal", "-shm"):
        if os.path.exists(idx + s):
            os.remove(idx + s)
    return path, idx


def _truncate(idx, path):
    with open(idx, "r+b") as f:
        f.truncate(os.path.getsize(idx) // 2 + 7)


def _zero_pages(idx, path):
    b = bytearray(open(idx, "rb").read())
    for pg in (2, 3, 5):
        b[pg * 4096:(pg + 1) * 4096] = b"\0" * 4096
    open(idx, "wb").write(b)


def _bad_text(idx, path):
    """A summary inside an event row overwritten with bytes that are not UTF-8: passes quick_check, fails when read."""
    b = bytearray(open(idx, "rb").read())
    at = b.find(b"time passes")
    assert at > 0
    b[at:at + 6] = b"\xff\xfe\xff\xfe\xff\xfe"
    open(idx, "wb").write(b)


def _event_row_gone(idx, path):
    d = sqlite3.connect(idx)
    d.execute("DELETE FROM event WHERE seq = (SELECT min(seq) + 3 FROM event)")
    d.commit()
    d.close()


def _header(idx, path):
    b = bytearray(open(idx, "rb").read())
    b[:100] = b"\x00" * 100
    open(idx, "wb").write(b)


@pytest.mark.parametrize("damage", [_truncate, _zero_pages, _bad_text, _event_row_gone, _header])
def test_each_shape_of_real_damage_is_moved_aside_and_rebuilt(tmp_path, damage):
    from runtime import index as IX, memory as MEM
    path, idx = _closed_game(tmp_path)
    damage(idx, path)
    g = turn.Game.open(path, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    kinds = [g.play(x, f"after-{i}").kind for i, x in enumerate(["wait 10 minutes", "look around"])]
    fresh = IX.open_db(":memory:")
    MEM.rebuild(fresh, g.store)
    assert "error" not in kinds
    assert IX.checksums(g.memory.db) == IX.checksums(fresh) and g.memory.indexed_seq() == g.store.head()[0]
    assert aside(tmp_path) or damage is _event_row_gone      # a missing row may be refilled by a rebuild in place
    assert not g.memory.detached


# ---------- a lock held by another OS process, from before the campaign exists or is opened ----------

_LOCKER = """
import os, sqlite3, sys, time
path, mode, ready, stop = sys.argv[1:5]
db = sqlite3.connect(path, isolation_level=None, timeout=30)
db.execute("BEGIN " + mode)
open(ready, "w").write("1")
while not os.path.exists(stop):
    time.sleep(0.02)
db.execute("ROLLBACK")
"""


class _Process:
    def __init__(self, tmp_path, idx, mode):
        import subprocess
        import sys
        import time
        self.ready, self.stop = str(tmp_path / "ready"), str(tmp_path / "stop")
        self.p = subprocess.Popen([sys.executable, "-c", _LOCKER, idx, mode, self.ready, self.stop])
        for _ in range(1500):
            if os.path.exists(self.ready):
                return
            assert self.p.poll() is None, "the locking process died"
            time.sleep(0.02)
        raise AssertionError("the locking process never took the lock")

    def release(self):
        open(self.stop, "w").write("1")
        self.p.wait(30)


@pytest.mark.parametrize("mode", ["IMMEDIATE", "EXCLUSIVE"])
@pytest.mark.parametrize("when", ["before_create", "before_open"])
def test_a_lock_held_by_another_process_from_the_start_never_fails_a_turn(tmp_path, mode, when):
    from runtime import index as IX, memory as MEM
    path = str(tmp_path / "c.db")
    prov = lambda: llm.ScriptedProvider(N.scripted_narrator)  # noqa: E731
    if when == "before_create":                               # the index file is empty and already held
        lock = _Process(tmp_path, path + ".index", mode)
        g = turn.Game.create(path, BRIEF, "p0-4x", prov(), now_fn=NOW)
    else:
        g = turn.Game.create(path, BRIEF, "p0-4x", prov(), now_fn=NOW)
        g.play("look around", "w0")
        g.store.db.close()
        g.memory.db.close()
        lock = _Process(tmp_path, path + ".index", mode)
        g = turn.Game.open(path, prov(), now_fn=NOW)
    try:
        kinds = [g.play(x, f"t{i}").kind for i, x in enumerate(["wait 10 minutes", "look around", '"Good day."', "wait 1 hour"])]
    finally:
        lock.release()
    assert "error" not in kinds and not aside(tmp_path)
    assert not [i for i in g.store.get_meta("incidents", []) if "moved to" in i["error"]]
    assert g.play("wait 10 minutes", "after").kind != "error"
    fresh = IX.open_db(":memory:")
    MEM.rebuild(fresh, g.store)
    assert not g.memory.detached and IX.checksums(g.memory.db) == IX.checksums(fresh)
    on_file = sqlite3.connect(path + ".index")
    assert int(on_file.execute("SELECT value FROM meta WHERE key='seq'").fetchone()[0]) == g.store.head()[0]


def test_a_closed_handle_says_nothing_about_the_file(tmp_path):
    path, g = new(tmp_path)
    g.memory.db.close()
    assert g.memory.damage() is None
    assert g.memory.heal(sqlite3.ProgrammingError("Cannot operate on a closed database.")) is False and not aside(tmp_path)
