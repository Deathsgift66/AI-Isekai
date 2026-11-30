"""W7 audit (persistence, replay, recovery): regression tests for what the audit found and for protections the existing suite did not reach.

The Category B defects first pinned here as xfail(strict=True) (recall.py, index.py, memory.py) were repaired by R7-P; their markers
were removed at integration and the two pins that no longer described the defect were corrected or replaced (see each test).
Repros: scratchpad w7/repro/PER_*.py."""
import json
import random
import sqlite3

import pytest

from runtime import chain, cost as COST, index, llm, memory as MEM, narration as N, project, security as SEC, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


@pytest.fixture(autouse=True)
def _no_limits(monkeypatch):
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)
    monkeypatch.setattr(COST, "admit", lambda *a, **k: None)


MIX = ["look around", "talk to the innkeeper", "wait an hour", "go to the market", "go to the inn", "buy bread", "wait until morning",
       "ask the innkeeper about the town", "go to the forge", "I search the place carefully"]


def provider():
    return llm.ScriptedProvider(N.scripted_narrator)


def play(g, n, tag, start=0):
    for i in range(n):
        g.play(random.Random(f"{tag}:{start + i}").choice(MIX), f"{tag}-{start + i}")


def make(tmp_path, name, turns=90, seed="w7"):
    g = turn.Game.create(str(tmp_path / name), BRIEF, seed, provider(), now_fn=NOW)
    play(g, turns, name)
    return g


def close(g):
    g.store.db.close()
    g.memory.db.close()


def test_reopen_changes_nothing(tmp_path):
    """PER-01: opening a campaign (three times) changes no state, no derived row, no stored row count and no meta key."""
    g = make(tmp_path, "a.db")
    path = g.store.path
    want = (chain.state_hash(g.state), index.checksums(g.memory.db), g.store.head())
    raw = sqlite3.connect(path)
    tables = ("event", "scene", "chain_row", "checkpoint", "perceiver", "request", "usage")
    before = ({t: raw.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in tables}, dict(raw.execute("SELECT key, value FROM meta")))
    close(g)
    for _ in range(3):
        h = turn.Game.open(path, provider(), now_fn=NOW)
        assert (chain.state_hash(h.state), index.checksums(h.memory.db), h.store.head()) == want
        close(h)
    after = ({t: raw.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in tables}, dict(raw.execute("SELECT key, value FROM meta")))
    assert before == after


def test_index_loss_rebuilds_identically_with_perceivers(tmp_path):
    """PER-01: delete the index file; the rebuild equals the live index and the perceiver stamps equal the observation rows."""
    g = make(tmp_path, "b.db")
    path, live = g.store.path, index.checksums(g.memory.db)
    obs = {(s, e, m) for e, s, m in g.memory.db.execute("SELECT entity_id, seq, mode FROM observation")}
    close(g)
    import os
    for suf in ("", "-wal", "-shm"):
        if os.path.exists(path + ".index" + suf):
            os.remove(path + ".index" + suf)
    h = turn.Game.open(path, provider(), now_fn=NOW)
    assert index.checksums(h.memory.db) == live
    assert {(s, e, m) for s, d in h.store.perceivers().items() for e, m in d.items()} == obs and obs


def test_foreign_checkpoint_is_not_trusted(tmp_path):
    """PER-E (mutation M06): a checkpoint taken on another timeline passes every check except agreement with this campaign's chain;
    state_at must ignore it and replay, not serve the other timeline's state."""
    a = make(tmp_path, "ta.db", 60, "same")
    b = make(tmp_path, "tb.db", 60, "same")                 # same seed, different play: a divergent timeline
    assert a.store.head()[1] != b.store.head()[1]
    a.store.put_checkpoint(a.state, 3)
    hdr, body = a.store.db.execute("SELECT header, body FROM checkpoint ORDER BY seq DESC LIMIT 1").fetchone()
    seq = json.loads(hdr)["seq"]
    with b.store.tx() as db:                                # transplant: A's newest checkpoint, as if restored into B
        db.execute("DELETE FROM checkpoint")
        db.execute("INSERT OR REPLACE INTO checkpoint VALUES (?,?,?)", (seq, hdr, body))
    seq_b = b.store.head()[0]
    got = b.store.state_at(min(seq, seq_b))
    assert project.records(got) == project.records(project.replay([e for e in b.store.events() if e["seq"] <= min(seq, seq_b)]))


def test_crash_between_commit_and_index_recovers(tmp_path, monkeypatch):
    """PER-02: the process dies after the turn committed but before the index was updated: reopening repairs the index from canon and
    perceiver stamps, and the next turn commits normally."""
    g = make(tmp_path, "c.db", 40)
    path = g.store.path
    monkeypatch.setattr(MEM.MemoryService, "after_commit", lambda self, triples: (_ for _ in ()).throw(KeyboardInterrupt()))
    with pytest.raises(KeyboardInterrupt):
        g.play("go to the market", "crash-1")
    monkeypatch.undo()
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)
    monkeypatch.setattr(COST, "admit", lambda *a, **k: None)
    close(g)
    h = turn.Game.open(path, provider(), now_fn=NOW)
    ev = h.store.events()
    assert h.memory.indexed_seq() == h.store.head()[0] == ev[-1]["seq"]
    fresh = index.open_db()
    index.rebuild(fresh, project.replay(ev), ev)
    assert index.checksums(fresh) == index.checksums(h.memory.db)
    assert h.play("wait an hour", "crash-2").kind == "turn"
    assert h.store.verify()["ok"]


def test_attempt_events_survive_reload_and_rebuild(tmp_path):
    """PER-01 (R7-M): an `attempt` event, its perceiver stamps and its memory class survive a reopen and a full index rebuild."""
    g = turn.Game.create(str(tmp_path / "d.db"), BRIEF, "w7", provider(), now_fn=NOW)
    for i, t in enumerate(["go to the market", "I steal from the stallholder", "yes", "I attack the stallholder", "yes"]):
        g.play(t, f"at-{i}")
    attempts = [e for e in g.store.events() if e["kind"] == "attempt"]
    assert attempts, "the scenario must reach the attempt kind"
    path, live = g.store.path, index.checksums(g.memory.db)
    close(g)
    h = turn.Game.open(path, provider(), now_fn=NOW)
    assert index.checksums(h.memory.db) == live
    for e in attempts:
        assert h.memory.db.execute("SELECT cls FROM memory_class WHERE seq=?", (e["seq"],)).fetchone()[0].startswith("attempt:")
        assert h.store.perceivers().get(e["seq"])
    fresh = index.open_db()
    ev = h.store.events()
    index.rebuild(fresh, project.replay(ev), ev)
    assert index.checksums(fresh) == live


def test_request_ids_are_idempotent_and_bound_to_their_payload(tmp_path):
    """PER-E (mutation M04): a retry of a committed request answers from the ledger (no second turn); the same id with other words is refused."""
    g = make(tmp_path, "q.db", 20, "dup")
    n = len(g.store.events())
    first = g.play("wait an hour", "dup-x")
    after = len(g.store.events())
    again = g.play("wait an hour", "dup-x")
    assert after > n and len(g.store.events()) == after and again.text == first.text
    other = g.play("wait 3 days", "dup-x")
    assert other.kind == "error" and len(g.store.events()) == after


def test_two_writers_one_wins_and_the_loser_recovers(tmp_path):
    """PER-E: a second connection built on a stale head cannot append; it reloads canon, and both then agree."""
    g = make(tmp_path, "w.db", 30, "two")
    h = turn.Game.open(g.store.path, provider(), now_fn=NOW)
    assert g.play("go to the market", "A-1").kind == "turn"
    h.play("go to the inn", "B-1")                                      # built on a stale head: conflicts, reloads, or is answered after reload
    assert h.play("wait an hour", "B-2").kind == "turn"
    ev = g.store.events()
    assert [e["seq"] for e in ev] == list(range(len(ev))) and g.store.verify()["ok"]
    assert project.records(g.store.state_at()) == project.records(h.store.state_at())


def test_projector_rejects_dangling_and_duplicate_entity_references():
    """PER-E (mutations M20, M21): replay refuses an event that names an entity that does not exist, and a second creation of an id."""
    import copy
    from runtime.tests.test_project import EVENTS, state_at
    from runtime.project import ProjectError
    s = state_at(8)
    mv = copy.deepcopy(EVENTS[8])
    assert mv["participants"], "the probe event must have participants"
    mv["participants"][0]["id"] = "NPC-999999"
    with pytest.raises(ProjectError, match="unknown_entity"):
        project.apply(s, mv)
    first = next(e for e in EVENTS if e["kind"] == "create_entity")
    again = copy.deepcopy(first)
    again["seq"] = s["seq"] + 1
    with pytest.raises(ProjectError, match="duplicate_id"):
        project.apply(s, again)


def test_index_checksums_cover_every_derived_table():
    """PER-E (mutation M22): a derived table left out of index.TABLES is never compared between a live and a rebuilt index."""
    db = index.open_db()
    names = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'fts%' AND name NOT LIKE 'sqlite_%'")}
    unused = {"frame_index", "manifest", "near_miss"}            # created by the DDL, written by nothing (reference-implementation leftovers)
    assert (names - unused) <= set(index.TABLES), sorted(names - unused - set(index.TABLES))


def _rebuilt_equals_live(g):
    ev = g.store.events()
    fresh = index.open_db()
    index.rebuild(fresh, project.replay(ev), ev)
    return index.checksums(fresh) == index.checksums(g.memory.db)


def test_index_ahead_of_a_restored_store_is_rebuilt(tmp_path):
    """PER-E (mutation M13): the store is restored to an older copy while a newer index is left in place: the index (seq > head) is rebuilt."""
    import shutil
    g = make(tmp_path, "r.db", 50, "rest")
    close(g)
    shutil.copy(str(tmp_path / "r.db"), str(tmp_path / "old.db"))      # the backup: the store as it was (no index travels with it)
    g = turn.Game.open(str(tmp_path / "r.db"), provider(), now_fn=NOW)
    play(g, 25, "later")
    close(g)
    shutil.copy(str(tmp_path / "r.db.index"), str(tmp_path / "old.db.index"))   # ...but the newer index stays beside the restored store
    h = turn.Game.open(str(tmp_path / "old.db"), provider(), now_fn=NOW)
    assert h.memory.indexed_seq() == h.store.head()[0]
    assert _rebuilt_equals_live(h)


def test_failed_index_write_marks_stale_and_is_repaired(tmp_path, monkeypatch):
    """PER-E (mutation M14): an index update that fails never fails the turn; the gap is repaired from canon, and survives a restart."""
    g = make(tmp_path, "s.db", 40, "stale")
    real = index.update
    boom = {"n": 0}

    def flaky(*a, **k):
        boom["n"] += 1
        raise sqlite3.OperationalError("disk I/O error")
    monkeypatch.setattr(index, "update", flaky)
    r = g.play("go to the market", "stale-1")
    monkeypatch.setattr(index, "update", real)
    assert r.kind == "turn" and boom["n"] and g.memory.stale
    path = g.store.path
    close(g)                                                            # a restart before any repair: the -1 mark makes open rebuild
    h = turn.Game.open(path, provider(), now_fn=NOW)
    assert h.memory.indexed_seq() == h.store.head()[0] and _rebuilt_equals_live(h)


# ---------------------------------------------------------------- Category B: defects the audit pinned, fixed by R7-P (markers removed)

# PER-04 (pc_moves: one SQL variable per PC move) is fixed by R7-P with a keyed `move` table. The pin that stood here wrote
# only the index rows the old query read (event, event_entity), so it stayed red against the new derivation; it is replaced
# by test_round7_persistence_scale.py::test_pc_moves_past_the_sql_variable_limit and
# ::test_a_turn_plays_with_more_pc_moves_than_sql_variables (33,000 moves, variable limit pinned).


def test_index_from_another_timeline_is_rebuilt(tmp_path):
    base = make(tmp_path, "base.db", 50, "fork")
    close(base)
    import shutil
    for n in ("a", "b"):
        for suf in ("", ".index"):
            shutil.copy(str(tmp_path / "base.db") + suf, str(tmp_path / f"{n}.db") + suf)
    a = turn.Game.open(str(tmp_path / "a.db"), provider(), now_fn=NOW)
    play(a, 20, "A")
    b = turn.Game.open(str(tmp_path / "b.db"), provider(), now_fn=NOW)
    play(b, 60, "B")
    assert a.store.head()[0] < b.store.head()[0]
    close(a)
    close(b)
    import os
    for suf in ("", "-wal", "-shm"):
        if os.path.exists(str(tmp_path / "b.db.index") + suf):
            os.remove(str(tmp_path / "b.db.index") + suf)
    shutil.copy(str(tmp_path / "a.db.index"), str(tmp_path / "b.db.index"))
    r = turn.Game.open(str(tmp_path / "b.db"), provider(), now_fn=NOW)
    ev = r.store.events()
    fresh = index.open_db()
    index.rebuild(fresh, project.replay(ev), ev)
    assert index.checksums(fresh) == index.checksums(r.memory.db)


def test_index_without_memory_class_rows_is_backfilled(tmp_path):
    """PER-05, fixed by R7-P (index.IX_VERSION and the store anchor). An index written by the previous release has no
    memory_class (or move) rows and no derivation stamp; the pin first deleted only the rows and kept the current stamp,
    which is not what an old index looks like, so it is corrected here (integration of W7 PER with R7-P)."""
    g = make(tmp_path, "m.db", 60)
    path = g.store.path
    g.memory.db.execute("DELETE FROM memory_class")           # what an index written by the previous round holds
    g.memory.db.execute("DELETE FROM move")
    g.memory.db.execute(f"DELETE FROM meta WHERE key IN ({','.join('?' * len(index.PROVENANCE))})", index.PROVENANCE)
    g.memory.db.commit()
    close(g)
    h = turn.Game.open(path, provider(), now_fn=NOW)
    ev = h.store.events()
    assert h.memory.db.execute("SELECT count(*) FROM memory_class").fetchone()[0] == len(ev)
    fresh = index.open_db()
    index.rebuild(fresh, project.replay(ev), ev)
    assert index.checksums(fresh) == index.checksums(h.memory.db)


def test_index_rebuild_walks_with_indexed_atoms(stream500, monkeypatch):
    res, events, final = stream500
    seen = []
    real = project._apply_inplace

    def spy(s, ev):
        seen.append(type(s["atoms"]).__name__)
        return real(s, ev)
    monkeypatch.setattr(project, "_apply_inplace", spy)
    index.rebuild(index.open_db(), final, events)
    assert seen and set(seen) == {"Atoms"}
