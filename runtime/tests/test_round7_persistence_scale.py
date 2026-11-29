"""Round 7 batch R7-P: persistence and scale defects found by the W7 persistence audit (scratchpad w7/PER_findings.md;
root-cause record r7/fixes/R7-P.md). Oracles come from the event log and from full replays, never from the code under
test: what `recall.pc_moves` must return is read from the stored move events; a historic state must equal a replay of
the log up to it; an index must equal a rebuild from canon."""
import json
import random
import shutil
import sqlite3
import time

import pytest

from runtime import chain, index, llm, memory as MEM, narration as N, project, recall as RCL, scale as SCALE, security as SEC, \
    store as ST, turn
from runtime.tests.fixtures import stream
from runtime.tests.test_p01_narration import BRIEF, NOW

MIX = ["look around", "talk to the innkeeper", "wait an hour", "go to the market", "go to the inn", "buy bread", "wait until morning",
       "ask the innkeeper about the town", "go to the forge", "I search the place carefully"]


def provider():
    return llm.ScriptedProvider(N.scripted_narrator)


def play(g, n, tag, start=0):
    for i in range(n):
        g.play(random.Random(f"{tag}:{start + i}").choice(MIX), f"{tag}-{start + i}")


def make(tmp_path, name, turns, seed="r7p"):
    g = turn.Game.create(str(tmp_path / name), BRIEF, seed, provider(), now_fn=NOW)
    play(g, turns, name)
    return g


def close(g):
    g.store.db.close()
    g.memory.db.close()


def rebuilt(g):
    ev = g.store.events()
    fresh = index.open_db()
    index.rebuild(fresh, project.replay(ev), ev)
    return fresh


def log_moves(store, pc):
    """The PC's moves from the event log itself: (seq, destination, t_start) of every move whose moved entity is the PC."""
    return [(e["seq"], e.get("location_id"), e["t_start"]) for e in store.events() if e["kind"] == "move" and e["payload"]["entity"] == pc]


# ---------------------------------------------------------------- PER-04: pc_moves and SQLite's variable limit

N_MOVES = 33_000                                           # past SQLite's default 32,766 variables per statement


def _pinned_limit(*dbs):
    for db in dbs:                                         # the default limit, wherever SQLite was built with a higher one
        db.setlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, min(db.getlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER), 32_766))


def test_pc_moves_past_the_sql_variable_limit():
    """PER-04 (W7 repro PER_15): a PC with more than 32,766 moves. The rows are written directly (a test store and its
    index, as the projector and the index would hold them after that many moves): every row a move derivation reads is
    present (store body, index event, event_entity, move), so the result does not depend on which one is read."""
    pc = "PC-000001"
    s = ST.Store(":memory:")
    ix = index.open_db(":memory:")
    _pinned_limit(s.db, ix)
    s.db.execute("BEGIN")
    s.db.executemany("INSERT INTO event(seq,id,turn,body) VALUES (?,?,?,?)",
                     [(i, f"E{i}", i, json.dumps({"kind": "move", "payload": {"entity": pc, "from": "LOC-000001", "to": "LOC-000002"}}))
                      for i in range(N_MOVES)])
    s.db.execute("COMMIT")
    ix.executemany("INSERT INTO event(seq,kind,loc,t_start) VALUES (?,?,?,?)", [(i, "move", "LOC-000002", i) for i in range(N_MOVES)])
    ix.executemany("INSERT INTO event_entity(seq,entity_id,role) VALUES (?,?,?)", [(i, pc, "actor") for i in range(N_MOVES)])
    ix.executemany("INSERT INTO move VALUES (?,?,?,?,?)", [(i, pc, "LOC-000002", i, "LOC-000001") for i in range(N_MOVES)])

    class W:
        pass
    W.pc = pc

    class Mem:
        db, store = ix, s
    got = RCL.pc_moves(Mem, W)
    assert len(got) == N_MOVES and got[0] == (0, "LOC-000002", 0) and got[-1][0] == N_MOVES - 1


def test_a_turn_plays_with_more_pc_moves_than_sql_variables(tmp_path):
    """PER-04 at the engine: an index holding 33,000 moves of the PC (written directly, before the campaign's own) and the
    variable limit pinned at SQLite's default: a move and a look still commit, and recall sees every move."""
    g = make(tmp_path, "m.db", 6)
    pc = g.pc
    market = next(e["id"] for e in g.state["entities"].values() if e.get("type") == "loc" and "market" in e["name"].lower())
    with g.memory.db:
        g.memory.db.executemany("INSERT INTO move VALUES (?,?,?,?,?)",
                                [(-N_MOVES + i, pc, market, -1, market) for i in range(N_MOVES)])
    _pinned_limit(g.store.db, g.memory.db)
    for text in ("go to the inn", "go to the market", "look around"):
        r = g.play(text, f"many-{text}")
        assert r.kind == "turn", (text, r.kind, r.text)
    assert len(RCL.pc_moves(g.memory, g.world())) == N_MOVES + len(log_moves(g.store, pc))


def test_pc_moves_equals_the_moves_in_the_event_log(tmp_path):
    """The indexed read returns exactly the PC's moves read from the log (adjacent behaviour: the old derivation's
    semantics, ENV-01/RV6-16: a move is the PC's when the PC is the one moved), live and after a rebuild."""
    g = make(tmp_path, "e.db", 30, "eq")
    for i in range(8):
        g.play("go to the market" if i % 2 else "go to the inn", f"eq-move-{i}")
        play(g, 2, "eq-mid", 2 * i)
    want = log_moves(g.store, g.pc)
    assert len(want) >= 3
    assert RCL.pc_moves(g.memory, g.world()) == want
    others = [e for e in g.store.events() if e["kind"] == "move" and e["payload"]["entity"] != g.pc]
    assert not {e["seq"] for e in others} & {m[0] for m in want}            # a witnessed move is not an arrival of the PC's
    fresh = rebuilt(g)

    class Mem:
        db, store = fresh, g.store
    assert RCL.pc_moves(Mem, g.world()) == want


# ---------------------------------------------------------------- PER-06: index rebuild is linear and exact

def test_index_rebuild_walks_with_indexed_atoms(stream500, monkeypatch):
    """PER-06: the walk that derives observations starts from an indexed atom chain (project.replay), not a plain
    empty_state() list whose every lookup scans the history."""
    res, events, final = stream500
    seen = []
    real = project._apply_inplace

    def spy(s, ev):
        seen.append(type(s["atoms"]).__name__)
        return real(s, ev)
    monkeypatch.setattr(project, "_apply_inplace", spy)
    index.rebuild(index.open_db(), final, events)
    assert seen and set(seen) == {"Atoms"}


@pytest.fixture(scope="module")
def long_stream():
    res = stream.campaign("r7p-long")
    events, final = stream.extend(res, 6_000, "r7p-long")
    return res, events, final


def _rebuild_cpu(res, events) -> float:
    st = project.replay(events)
    best = None
    for _ in range(2):                                     # best of two: a shared machine only ever adds time
        db = index.open_db()
        a = time.process_time()
        index.rebuild(db, st, events, res["claims"])
        t = time.process_time() - a
        best = t if best is None else min(best, t)
    return best


def test_index_rebuild_cost_per_event_does_not_grow_with_history(long_stream):
    """PER-06: per-event rebuild cost at 4x the history stays flat (it was 3.4x higher, quadratic: 0.21 vs 0.73 ms/event on
    this stream before the fix; 0.11 vs 0.13 after)."""
    res, events, _ = long_stream
    base = len(res["events"])
    small, large = events[:base + 1_500], events
    per_small = _rebuild_cpu(res, small) / len(small)
    per_large = _rebuild_cpu(res, large) / len(large)
    assert per_large < 2.0 * per_small, (per_small * 1000, per_large * 1000)


def test_incremental_index_equals_a_rebuild_on_a_long_stream(long_stream):
    """The rebuild fix produces the same index as event-by-event maintenance (every table in TABLES, the move table
    included) on a 6,000-event stream; the 30k-event check is in r7/fixes/R7-P.md."""
    res, events, final = long_stream
    base = len(res["events"])
    inc = index.open_db()
    s = project.replay(events[:base])
    index.rebuild(inc, s, events[:base], res["claims"])
    for e in events[base:]:
        s = index.apply_and_index(inc, s, e)
    full = index.open_db()
    index.rebuild(full, final, events, res["claims"])
    a, b = index.checksums(inc), index.checksums(full)
    assert a == b, sorted(t for t in a if a[t] != b[t])
    assert inc.execute("SELECT count(*) FROM move").fetchone()[0] == sum(e["kind"] == "move" for e in events) > 0


# ---------------------------------------------------------------- PER-03 / PER-05: index version and store binding

def test_index_from_a_previous_release_is_rebuilt_on_open(tmp_path, monkeypatch):
    """PER-05 (W7 repro PER_03c): an index written before memory_class and move existed (no rows in them, no version, no
    anchor: what the previous release left on disk) is rebuilt on the first open, not trusted because its seq is current."""
    g = make(tmp_path, "u.db", 40, "upg")
    path = g.store.path
    with g.memory.db as db:
        db.execute("DELETE FROM memory_class")
        db.execute("DELETE FROM move")
        db.execute("DELETE FROM meta WHERE key IN ('ix_version', 'anchor')")
    close(g)
    h = turn.Game.open(path, provider(), now_fn=NOW)
    ev = h.store.events()
    assert h.memory.db.execute("SELECT count(*) FROM memory_class").fetchone()[0] == len(ev)
    assert h.memory.db.execute("SELECT count(*) FROM move").fetchone()[0] == sum(e["kind"] == "move" for e in ev)
    assert index.checksums(h.memory.db) == index.checksums(rebuilt(h))
    assert index.provenance(h.memory.db) == {"ix_version": str(index.IX_VERSION), "anchor": h.store.anchor(h.store.head()[0])}


def test_index_stamped_with_another_derivation_version_is_rebuilt(tmp_path, monkeypatch):
    """PER-05: a version bump (a new table or row builder) rebuilds an index stamped with the old one."""
    g = make(tmp_path, "v.db", 20, "ver")
    path = g.store.path
    close(g)
    calls = []
    real = MEM.rebuild
    monkeypatch.setattr(MEM, "rebuild", lambda db, store: calls.append(1) or real(db, store))
    h = turn.Game.open(path, provider(), now_fn=NOW)
    assert not calls                                         # negative control: a current index is not rebuilt on open
    close(h)
    monkeypatch.setattr(index, "IX_VERSION", index.IX_VERSION + 1)
    h = turn.Game.open(path, provider(), now_fn=NOW)
    assert calls and index.provenance(h.memory.db)["ix_version"] == str(index.IX_VERSION)


def test_index_from_another_timeline_is_rebuilt(tmp_path):
    """PER-03 (W7 repro PER_09): two copies of one campaign diverge; the shorter one's index is put beside the longer
    store (seq <= head, so a seq check alone only patched the tail): its rows from the other timeline must not survive."""
    base = make(tmp_path, "base.db", 30, "fork")
    close(base)
    for n in ("a", "b"):
        for suf in ("", ".index"):
            shutil.copy(str(tmp_path / "base.db") + suf, str(tmp_path / f"{n}.db") + suf)
    a = turn.Game.open(str(tmp_path / "a.db"), provider(), now_fn=NOW)
    play(a, 15, "A")
    b = turn.Game.open(str(tmp_path / "b.db"), provider(), now_fn=NOW)
    play(b, 40, "B")
    assert a.store.head()[0] < b.store.head()[0]
    close(a)
    close(b)
    import os
    for suf in ("", "-wal", "-shm"):
        if os.path.exists(str(tmp_path / "b.db.index") + suf):
            os.remove(str(tmp_path / "b.db.index") + suf)
    shutil.copy(str(tmp_path / "a.db.index"), str(tmp_path / "b.db.index"))
    r = turn.Game.open(str(tmp_path / "b.db"), provider(), now_fn=NOW)
    assert index.checksums(r.memory.db) == index.checksums(rebuilt(r))
    assert index.provenance(r.memory.db)["anchor"] == r.store.anchor(r.store.head()[0])


def test_index_anchor_follows_every_turn_and_reopen_keeps_it(tmp_path, monkeypatch):
    """Adjacent: the anchor is the chain hash of the turn holding the indexed seq after every commit, so a normal reopen
    finds it bound and rebuilds nothing; the provenance keys are not part of the derived checksum."""
    g = make(tmp_path, "k.db", 12, "anc")
    for i in range(4):
        g.play(MIX[i], f"anc-x{i}")
        seq = g.memory.indexed_seq()
        assert seq == g.store.head()[0]
        turn_of_seq = g.store.db.execute("SELECT turn FROM event WHERE seq=?", (seq,)).fetchone()[0]
        want = next(r["hash"] for r in g.store.chain_rows() if r["turn"] == turn_of_seq)    # from the stored chain itself
        assert index.provenance(g.memory.db)["anchor"] == want
    fresh = rebuilt(g)
    assert "anchor" not in index.provenance(fresh) and index.checksums(fresh) == index.checksums(g.memory.db)
    close(g)
    calls = []
    real = MEM.rebuild
    monkeypatch.setattr(MEM, "rebuild", lambda db, store: calls.append(1) or real(db, store))
    turn.Game.open(str(tmp_path / "k.db"), provider(), now_fn=NOW)
    assert not calls


# ---------------------------------------------------------------- PER-01: state_at of an old seq is bounded

def _ladder_game(tmp_path, monkeypatch, turns=150, ladder=8):
    monkeypatch.setitem(SCALE.SC, "checkpoint_every_events", 25)
    monkeypatch.setitem(SCALE.SC, "checkpoint_ladder", ladder)
    return make(tmp_path, "l.db", turns, "ladder")


def _replayed_events(monkeypatch):
    n = []
    real = project.replay

    def spy(events, state=None):
        events = list(events)
        n.append(len(events))
        return real(events, state)
    monkeypatch.setattr(project, "replay", spy)
    return n


def test_state_at_an_old_seq_replays_a_bounded_share_of_history(tmp_path, monkeypatch):
    """PER-01 (W7 repro PER_25): a return visit asks for the state at the PC's last departure. Any past seq is a ladder
    checkpoint plus a short tail, equal to a replay of the log up to it, and reads only the events it needs."""
    g = _ladder_game(tmp_path, monkeypatch)
    ev = g.store.events()
    head = g.store.head()[0]
    kept = [s for (s,) in g.store.db.execute("SELECT seq FROM checkpoint ORDER BY seq")]
    assert len(kept) > SCALE.SC["checkpoints_kept"] and kept[0] < head // 4
    width = -(-(head + 1) // SCALE.SC["checkpoint_ladder"])
    bound = 2 * width + SCALE.SC["checkpoint_every_events"] + 30   # two bands, one cadence and a turn's events
    replayed = _replayed_events(monkeypatch)
    parsed = []
    real_events = ST.Store.events
    monkeypatch.setattr(ST.Store, "events", lambda self, a=0, b=None: parsed.append((a, b)) or real_events(self, a, b))
    for frac in (0.05, 0.3, 0.55, 0.8, 0.95):
        target = int(head * frac)
        replayed.clear()
        parsed.clear()
        got = g.store.state_at(target)
        assert project.records(got) == project.records(project.replay(ev[:target + 1]))
        assert replayed[0] <= bound, (frac, replayed[0], bound)
        assert all(b == target for _, b in parsed), parsed               # never the whole log, then filtered


def test_ladder_without_rungs_is_the_old_retention(tmp_path, monkeypatch):
    """Negative control: with no ladder only the newest checkpoints stay, and an old seq replays from genesis."""
    g = _ladder_game(tmp_path, monkeypatch, turns=90, ladder=0)
    assert g.store.db.execute("SELECT count(*) FROM checkpoint").fetchone()[0] <= SCALE.SC["checkpoints_kept"]
    replayed = _replayed_events(monkeypatch)
    target = g.store.head()[0] // 2
    g.store.state_at(target)
    assert replayed[0] == target + 1


def test_ladder_retention_is_bounded_and_keeps_only_current_rules(tmp_path, monkeypatch):
    """The ladder adds at most `checkpoint_ladder` rungs, all made under the current rules (one from other rules is useless
    to state_at); the newest `checkpoints_kept` stay whatever rules made them (the bridge may need them)."""
    rows = [(s, "old" if s < 400 else "cur") for s in range(2_000, -1, -50)]
    stay = ST.Store._retained(rows, 3, 8, 2_000, "cur")
    assert {2_000, 1_950, 1_900} <= stay and len(stay) <= 3 + 8
    assert all(s >= 400 for s in stay - {2_000, 1_950, 1_900})
    kept = sorted(stay)
    assert max(b - a for a, b in zip(kept, kept[1:])) <= 2 * (2_001 // 8 + 1)
    assert ST.Store._retained(rows, 3, 0, 2_000, "cur") == {2_000, 1_950, 1_900}


def test_ladder_checkpoints_are_trusted_only_when_signed(tmp_path, monkeypatch):
    """The checkpoint MAC rules hold for ladder rungs: with a chain key, a rung whose MAC was stripped is not used for an
    old seq (the state comes from replay and is still right), and the rung is dropped as untrusted."""
    monkeypatch.setenv(SEC.SR["chain_key_env"], "server-secret")
    g = _ladder_game(tmp_path, monkeypatch, turns=120)
    head = g.store.head()[0]
    target = head // 2
    cseq, header_s = g.store.db.execute("SELECT seq, header FROM checkpoint WHERE seq<=? ORDER BY seq DESC LIMIT 1", (target,)).fetchone()
    h = json.loads(header_s)
    h.pop("mac")
    with g.store.tx() as db:
        db.execute("UPDATE checkpoint SET header=? WHERE seq=?", (json.dumps(h), cseq))
    replayed = _replayed_events(monkeypatch)
    got = g.store.state_at(target)
    assert project.records(got) == project.records(project.replay(g.store.events()[:target + 1]))
    assert replayed[0] != target - cseq                     # the stripped rung was not the base
    assert g.store.db.execute("SELECT count(*) FROM checkpoint WHERE seq=?", (cseq,)).fetchone()[0] == 0


# ---------------------------------------------------------------- P3s

def test_abandoned_received_requests_are_pruned(tmp_path):
    """PER-08: a request row left `received` by a process that died is marked failed (abandoned) a day later and goes
    with the failed rows; a recent in-flight row and committed rows are untouched."""
    s = ST.Store(str(tmp_path / "r.db"))
    now = time.time()
    with s.tx() as db:
        db.executemany("INSERT INTO request(request_id, payload_hash, state, base_seq, started_at, response) VALUES (?,?,?,?,?,?)",
                       [("dead", "h", "received", 0, now - 2 * 86400, None), ("live", "h", "received", 0, now - 60, None),
                        ("done", "h", "committed", 0, now - 40 * 86400, "{}"), ("old-dead", "h", "received", 0, now - 40 * 86400, None)])
        s.set_meta("requests_pruned_at", 0, db)
    s.begin_request("new", {"x": 1})
    rows = dict(s.db.execute("SELECT request_id, state FROM request"))
    assert rows["dead"] == "failed" and rows["live"] == "received" and rows["done"] == "committed" and rows["new"] == "received"
    assert "old-dead" not in rows                            # older than the failed-row retention: gone in the same pass
    assert s.db.execute("SELECT reason FROM request WHERE request_id='dead'").fetchone()[0].startswith("abandoned")


def test_every_index_table_is_derived_and_checksummed(tmp_path):
    """PER-10: no dead table in the index (manifest, near_miss, frame_index were never written); every table the DDL
    creates is rebuilt and compared by checksums. An index file that still has the dead tables loses them on open."""
    db = index.open_db()
    names = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'fts%' AND name NOT LIKE 'sqlite_%'")}
    assert names == set(index.TABLES)
    p = str(tmp_path / "old.index")
    raw = sqlite3.connect(p)
    raw.execute("CREATE TABLE manifest(turn INTEGER)")
    raw.commit()
    raw.close()
    assert "manifest" not in {r[0] for r in index.open_db(p).execute("SELECT name FROM sqlite_master")}


def test_copy_never_walks_the_atom_history(monkeypatch):
    """PER-02: `project._copy` forks the atom chain; it no longer builds a throwaway list of every atom first."""
    res = stream.campaign("copy")
    events, final = stream.extend(res, 300, "copy")
    s = project.replay(events)
    walked = []
    real = project.Atoms.__iter__

    def it(self):
        walked.append(1)
        return real(self)
    monkeypatch.setattr(project.Atoms, "__iter__", it)
    out = project._copy(s)
    assert not walked and len(out["atoms"]) == len(s["atoms"])
    monkeypatch.setattr(project.Atoms, "__iter__", real)
    assert project.records(out) == project.records(s)


def test_backup_still_restores_after_the_copy_reduction(tmp_path, monkeypatch):
    """PER-11: the image is written to dest.part before the replay that verifies it (one copy of the database held during
    the replay instead of three); it still verifies, restores and replays to the same state, plain and encrypted, and an
    image that does not verify leaves neither the destination nor the part file."""
    g = make(tmp_path, "b.db", 15, "bak")
    real = ST.Store.verify
    monkeypatch.setattr(ST.Store, "verify", lambda self, *a, **k: dict(real(self, *a, **k), ok=False))
    assert not g.store.backup(str(tmp_path / "bad.db"))["ok"]
    assert not (tmp_path / "bad.db").exists() and not (tmp_path / "bad.db.part").exists()
    monkeypatch.setattr(ST.Store, "verify", real)
    want = chain.state_hash(g.state)
    assert g.store.backup(str(tmp_path / "plain.db"))["ok"]
    r = ST.Store(str(tmp_path / "plain.db"), readonly=True)
    assert r.verify()["state_hash"] == want
    key = bytes(range(32))
    assert g.store.backup(str(tmp_path / "enc.bin"), key=key)["ok"]
    SEC.decrypt_file(str(tmp_path / "enc.bin"), str(tmp_path / "dec.db"), key, g.store.campaign_id())
    assert ST.Store(str(tmp_path / "dec.db"), readonly=True).verify()["state_hash"] == want


# ---------------------------------------------------------------- R7 CPU: one name mask per packet

def test_memory_lines_build_one_name_mask_per_packet(tmp_path, monkeypatch):
    """R7 CPU regression: rendering a packet built a name-masking regex over every person for every line (60k builds in
    2,000 turns). One mask per packet, and the lines are the same as with a mask per line."""
    from runtime import codex
    g = make(tmp_path, "p.db", 40, "mask")
    w = g.world()
    rows = [r for r in g.memory.db.execute("SELECT seq, t_start, kind, summary FROM event WHERE kind IN ('utterance','move','transfer') "
                                           "ORDER BY seq DESC LIMIT 30")]
    assert rows
    built = []
    real = codex.masker
    monkeypatch.setattr(codex, "masker", lambda *a: built.append(1) or real(*a))
    ev = RCL._evidence(g.memory, w, g.pc, [(1.0, s, t, k, sm, 1.0, 1) for s, t, k, sm in rows], 30)
    assert len(built) == 1
    for e in ev:
        body = json.loads(g.store.db.execute("SELECT body FROM event WHERE seq=?", (e.seq,)).fetchone()[0])
        assert e.text == RCL.render_text(w, body["kind"], body.get("summary", ""), body.get("payload", {}), g.pc)
