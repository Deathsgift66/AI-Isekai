"""Persistence and reliability audit, November 2026: the index heals itself, creation is atomic, a rules edit is noticed,
unreadable metadata never hides an intact event log, and the CLI refuses a missing campaign file."""
import os
import sqlite3
import random

import pytest

from runtime import index as IX, llm, narration as N, project, turn
from runtime.tests.test_p01_narration import BRIEF, NOW

LINES = ["look around", "go to the market", "talk to the stallholder", "wait an hour", "look around", "rest",
         "go to the tavern", "examine the door", "wait", "listen"]


def prov():
    return llm.ScriptedProvider(N.scripted_narrator)


def new_game(path, seed="pa", turns=12):
    g = turn.Game.create(str(path), BRIEF, seed, prov(), now_fn=NOW)
    for i in range(turns):
        g.play(LINES[i % len(LINES)], f"w-{i}")
    return g


def close(g):
    for d in (g.memory.db, g.store.db):
        try:
            d.close()
        except Exception:
            pass


def fresh_checksums(g):
    db = IX.open_db(":memory:")
    IX.rebuild(db, project.replay(g.store.events()), g.store.events())
    return IX.checksums(db)


def play_n(g, n, tag):
    return [g.play(LINES[i % len(LINES)], f"{tag}-{i}").kind for i in range(n)]


def flip(path, seed):
    b = bytearray(open(path, "rb").read())
    rng = random.Random(seed)
    for _ in range(40):
        b[rng.randrange(4096, len(b))] ^= 0xFF
    open(path, "wb").write(b)


def damage_tables(path):
    """Corrupt the middle of every table's root page (never page 1, the schema): whatever the layout, any read of any
    table hits damage. Random flips landed on pages play reads only for some layouts, and the layout varies with the
    process's hash seed, so the test passed or failed by chance."""
    d = sqlite3.connect(path)
    size = d.execute("PRAGMA page_size").fetchone()[0]
    roots = [r for (r,) in d.execute("SELECT rootpage FROM sqlite_master WHERE type='table' AND rootpage > 1")]
    d.close()
    b = bytearray(open(path, "rb").read())
    for r in roots:
        mid = (r - 1) * size + size // 2
        for i in range(mid, mid + 32):
            b[i] ^= 0xFF
    open(path, "wb").write(b)


def truncate(path, seed):
    n = os.path.getsize(path)
    with open(path, "r+b") as f:
        f.truncate(n // 2 + 7)


def zero_pages(path, seed):
    b = bytearray(open(path, "rb").read())
    for pg in (2, 3, 5):
        if (pg + 1) * 4096 <= len(b):
            b[pg * 4096:(pg + 1) * 4096] = b"\0" * 4096
    open(path, "wb").write(b)


@pytest.mark.parametrize("how,seed", [(flip, 1), (flip, 2), (flip, 3), (flip, 4), (flip, 5), (truncate, 0), (zero_pages, 0)])
def test_a_damaged_index_heals_after_at_most_one_failed_turn(tmp_path, how, seed):
    p = tmp_path / "c.db"
    close(new_game(p))
    how(str(p) + ".index", seed)
    for s in ("-wal", "-shm"):
        if os.path.exists(str(p) + ".index" + s):
            os.remove(str(p) + ".index" + s)
    g = turn.Game.open(str(p), prov(), now_fn=NOW)
    kinds = play_n(g, 25, "h")
    assert kinds.count("error") <= 1, kinds
    assert IX.checksums(g.memory.db) == fresh_checksums(g)
    close(g)
    g2 = turn.Game.open(str(p), prov(), now_fn=NOW)                       # and it stays healed across a reopen
    assert play_n(g2, 10, "h2").count("error") == 0
    assert IX.checksums(g2.memory.db) == fresh_checksums(g2)


def test_an_index_damaged_while_the_game_is_open_heals_inside_the_failing_turn(tmp_path):
    p = tmp_path / "live.db"
    g = new_game(p)
    g.memory.db.close()
    # the damage must land on pages play reads, or no turn fails and nothing heals. Random flips (seeds 3, 7, then 14)
    # did so only for some layouts, and the layout varies with the hash seed, so every table's root page is damaged.
    damage_tables(str(p) + ".index")
    for s in ("-wal", "-shm"):
        if os.path.exists(str(p) + ".index" + s):
            os.remove(str(p) + ".index" + s)
    g.memory.db = IX.open_db(str(p) + ".index")                 # as if the file went bad under a running game
    kinds = play_n(g, 15, "live")
    assert kinds.count("error") == 0, kinds                    # healed and retried within the failing turn itself
    assert IX.checksums(g.memory.db) == fresh_checksums(g)
    assert any("index" in i["error"] for i in g.store.get_meta("incidents", []))


def test_index_rows_deleted_behind_the_seq_are_noticed_on_open(tmp_path):
    p = tmp_path / "rows.db"
    close(new_game(p))
    d = sqlite3.connect(str(p) + ".index")
    d.execute("DELETE FROM event WHERE seq % 3 = 0")
    d.commit()
    d.close()
    g = turn.Game.open(str(p), prov(), now_fn=NOW)
    assert IX.checksums(g.memory.db) == fresh_checksums(g)


# ---------- item 2: creation is atomic ----------

def test_a_kill_during_creation_leaves_a_file_that_can_be_created_again(tmp_path, monkeypatch):
    from runtime import chain, store as ST
    p = tmp_path / "half.db"

    def boom(*a, **k):
        raise KeyboardInterrupt("killed inside the creation transaction")
    monkeypatch.setattr(chain, "turn_hash", boom)
    with pytest.raises(KeyboardInterrupt):
        turn.Game.create(str(p), BRIEF, "h", prov(), now_fn=NOW)
    monkeypatch.undo()
    s = ST.Store(str(p))
    assert s.get_meta("pc_id") is None and s.head()[0] == -1 and s.db.execute("SELECT count(*) FROM world").fetchone()[0] == 0
    s.db.close()
    g = turn.Game.create(str(p), BRIEF, "h", prov(), now_fn=NOW)             # no FileExistsError
    assert g.play("look around").kind == "turn"


def make_legacy_half_created(p):
    """What the older two-step create left behind after a kill: the meta and world rows, no events."""
    from runtime import store as ST
    s = ST.Store(str(p))
    with s.tx() as db:
        s.set_meta("schema_version", 1, db)
        s.set_meta("campaign_id", "x", db)
        s.set_meta("seed", "h", db)
        s.set_meta("pc_id", "PC-000001", db)
        s.set_world("region", {}, db)
    s.db.close()


def test_a_half_created_legacy_file_is_named_clearly_and_replaced_by_create(tmp_path):
    from runtime import store as ST
    p = tmp_path / "legacy_half.db"
    make_legacy_half_created(p)
    with pytest.raises(ST.IncompleteCampaign):
        turn.Game.open(str(p), prov(), now_fn=NOW)
    g = turn.Game.create(str(p), BRIEF, "h", prov(), now_fn=NOW)
    assert g.play("look around").kind == "turn"
    with pytest.raises(FileExistsError):                                      # a real campaign is still never overwritten
        turn.Game.create(str(p), BRIEF, "h", prov(), now_fn=NOW)


def test_the_cli_names_a_half_created_file_instead_of_a_traceback(tmp_path, capsys):
    from runtime import play
    p = tmp_path / "legacy_half.db"
    make_legacy_half_created(p)
    assert play.main(["--db", str(p), "--offline"]) == 1
    assert "no finished campaign" in capsys.readouterr().err


# ---------- item 5: the CLI refuses a missing file, creating nothing ----------

def test_the_cli_refuses_a_missing_db_and_creates_nothing(tmp_path, capsys):
    from runtime import play
    p = tmp_path / "typo.db"
    assert play.main(["--db", str(p), "--offline"]) == 2
    assert "does not exist" in capsys.readouterr().err
    assert os.listdir(tmp_path) == []


def test_the_cli_names_a_directory_path(tmp_path, capsys):
    from runtime import play
    assert play.main(["--db", str(tmp_path), "--offline"]) == 2
    assert "directory" in capsys.readouterr().err


# ---------- item 4: unreadable metadata ----------

def _sql(p, stmt, *args):
    d = sqlite3.connect(str(p))
    d.execute(stmt, args)
    d.commit()
    d.close()


@pytest.mark.parametrize("header", ["not json{", "[1, 2]", "null", "{}", '{"rules_version": "x"}', ""])
def test_a_checkpoint_with_an_unreadable_header_is_skipped_not_fatal(tmp_path, header):
    p = tmp_path / "ck.db"
    g = new_game(p)
    g.store.put_checkpoint(g.state, 3)
    want = project.records(g.state)
    close(g)
    _sql(p, "UPDATE checkpoint SET header=?", header)
    g2 = turn.Game.open(str(p), prov(), now_fn=NOW)
    assert project.records(g2.state) == want
    assert g2.play("look around").kind == "turn"
    assert isinstance(g2.store.verify()["problems"], list)
    g2.play("/health")


@pytest.mark.parametrize("key,value", [("written_by", "not json{"), ("written_by", "[1]"), ("written_by", "7")])
def test_garbage_in_written_by_is_restamped(tmp_path, key, value):
    p = tmp_path / "wb.db"
    close(new_game(p))
    _sql(p, "UPDATE meta SET value=? WHERE key=?", value, key)
    g = turn.Game.open(str(p), prov(), now_fn=NOW)
    assert g.play("look around").kind == "turn" and g.store.get_meta("written_by")["semantics"] == project.SEMANTICS


@pytest.mark.parametrize("value", ["not json{", "[1]", "null", "3"])
def test_garbage_in_world_config_falls_back_to_defaults(tmp_path, value):
    p = tmp_path / "wc.db"
    close(new_game(p))
    _sql(p, "UPDATE world SET value=? WHERE key='config'", value)
    g = turn.Game.open(str(p), prov(), now_fn=NOW)
    assert g.config == {} and g.play("look around").kind == "turn"


def test_unreadable_identity_metadata_is_a_clear_error(tmp_path):
    from runtime import store as ST
    p = tmp_path / "pc.db"
    close(new_game(p))
    _sql(p, "UPDATE meta SET value='not json{' WHERE key='pc_id'")
    with pytest.raises(ST.CompatibilityError, match="pc_id"):
        turn.Game.open(str(p), prov(), now_fn=NOW)


# ---------- item 3: a rules edit is noticed ----------

def test_a_rules_edit_that_reprojects_recorded_history_is_reported(tmp_path, monkeypatch):
    p = tmp_path / "rules.db"
    g = new_game(p, turns=30)
    g.store.put_checkpoint(g.state, 3)
    before = project.records(g.state)
    close(g)
    g0 = turn.Game.open(str(p), prov(), now_fn=NOW)                       # same rules: nothing to report
    assert g0.store.notices == [] and g0.store.drift is None and "rules changed" not in str(g0.store.get_meta("incidents", []))
    close(g0)
    monkeypatch.setattr(project, "_RV", ["tweaked00000"])                  # what editing a REPLAY_RULES file does ...
    monkeypatch.setitem(project.MECH["relationship"], "clamp", 0)         # ... to the numbers replay reads
    g1 = turn.Game.open(str(p), prov(), now_fn=NOW)
    assert project.records(g1.state) != before                           # the world does project differently now
    assert g1.store.drift and g1.store.notices and "different rules" in g1.store.notices[0]
    assert any("rules changed" in i["error"] for i in g1.store.get_meta("incidents", []))
    assert "different rules" in g1.play("/verify").text
    assert g1.store.verify()["ok"] is False
    assert g1.play("look around").kind == "turn"                         # not blocked
    close(g1)
    g2 = turn.Game.open(str(p), prov(), now_fn=NOW)                       # the notice persists, the incident is not repeated
    assert g2.store.notices and sum("rules changed" in i["error"] for i in g2.store.get_meta("incidents", [])) == 1
    close(g2)


# ---------- item 6: a broken chain is surfaced on open ----------

def test_an_edited_old_event_is_surfaced_on_open(tmp_path):
    import json
    p = tmp_path / "tamper.db"
    g = new_game(p, turns=12)
    g.store.put_checkpoint(g.state, 3)                                    # a checkpoint used to mask the edit from play
    close(g)
    d = sqlite3.connect(str(p))
    seq, body = d.execute("SELECT seq, body FROM event WHERE turn=3 ORDER BY seq LIMIT 1").fetchone()
    e = json.loads(body)
    e["summary"] = "edited " + str(e.get("summary"))
    d.execute("UPDATE event SET body=? WHERE seq=?", (project.canonical_json(e), seq))
    d.commit()
    d.close()
    g2 = turn.Game.open(str(p), prov(), now_fn=NOW)
    assert g2.store.chain_alert and "chain mismatch" in g2.store.chain_alert
    assert g2.store.notices and any("chain mismatch at turn 3" in i["error"] for i in g2.store.get_meta("incidents", []))
    assert "chain mismatch" in g2.play("/verify").text


# ---------- trying to break it ----------

def test_disk_full_at_commit_changes_nothing_and_play_resumes(tmp_path, monkeypatch):
    from runtime import store as ST
    g = new_game(tmp_path / "full.db", turns=6)
    before, last = project.records(g.state), g.store.last_turn()
    real = ST.Store.commit_turn
    monkeypatch.setattr(ST.Store, "commit_turn", lambda self, **k: (_ for _ in ()).throw(sqlite3.OperationalError("database or disk is full")))
    r = g.play("wait an hour", "full-1")
    assert r.kind == "error" and project.records(g.state) == before and g.store.last_turn() == last
    monkeypatch.setattr(ST.Store, "commit_turn", real)
    assert g.play("wait an hour", "full-1").kind == "turn" and g.store.last_turn() == last + 1
    assert g.store.verify()["ok"]


def test_disk_full_at_checkpoint_and_in_the_index_never_loses_the_turn(tmp_path, monkeypatch):
    from runtime import scale, store as ST
    g = new_game(tmp_path / "ckfull.db", turns=4)
    monkeypatch.setattr(ST.Store, "put_checkpoint", lambda self, *a, **k: (_ for _ in ()).throw(sqlite3.OperationalError("database or disk is full")))
    monkeypatch.setitem(scale.SC, "checkpoint_every_events", 1)
    monkeypatch.setattr(g.memory, "_apply", lambda *a, **k: (_ for _ in ()).throw(sqlite3.OperationalError("database or disk is full")))
    last = g.store.last_turn()
    r = g.play("wait an hour", "ckfull-1")
    assert r.kind == "turn" and g.store.last_turn() == last + 1
    monkeypatch.undo()
    assert g.play("look around", "ckfull-2").kind == "turn"          # the stale index is repaired from canon on the next turn
    assert IX.checksums(g.memory.db) == fresh_checksums(g) and g.store.verify()["ok"]


def test_a_kill_during_index_rebuild_leaves_nothing_half_built(tmp_path, monkeypatch):
    p = tmp_path / "rb.db"
    close(new_game(p))
    os.remove(str(p) + ".index")
    calls = {"n": 0}
    real = IX._put_event

    def killed(*a, **k):
        calls["n"] += 1
        if calls["n"] == 20:
            raise KeyboardInterrupt("killed mid rebuild")
        return real(*a, **k)
    monkeypatch.setattr(IX, "_put_event", killed)
    with pytest.raises(KeyboardInterrupt):
        turn.Game.open(str(p), prov(), now_fn=NOW)
    monkeypatch.undo()
    g = turn.Game.open(str(p), prov(), now_fn=NOW)
    assert IX.checksums(g.memory.db) == fresh_checksums(g) and play_n(g, 5, "rb").count("error") == 0


def test_two_campaigns_sharing_one_index_file_each_rebuild_their_own(tmp_path):
    from runtime import memory
    a = new_game(tmp_path / "a.db", seed="A", turns=6)
    b = new_game(tmp_path / "b.db", seed="B", turns=8)
    shared = str(tmp_path / "a.db.index")
    close(a)
    mb = memory.MemoryService(b.store, shared)
    db = IX.open_db(":memory:")
    IX.rebuild(db, project.replay(b.store.events()), b.store.events())
    assert IX.checksums(mb.db) == IX.checksums(db)
    mb.db.close()
    a2 = turn.Game.open(str(tmp_path / "a.db"), prov(), now_fn=NOW)          # and A takes it back, rebuilt as A's
    assert IX.checksums(a2.memory.db) == fresh_checksums(a2)


def test_concurrent_opens_of_a_damaged_index_all_end_correct(tmp_path):
    import threading
    p = tmp_path / "conc.db"
    close(new_game(p))
    flip(str(p) + ".index", 3)
    for s in ("-wal", "-shm"):
        if os.path.exists(str(p) + ".index" + s):
            os.remove(str(p) + ".index" + s)
    out, errs = [], []

    def opener():
        try:
            g = turn.Game.open(str(p), prov(), now_fn=NOW)
            out.append((IX.checksums(g.memory.db), fresh_checksums(g)))      # on this thread: the index connection is its own
        except Exception as e:                                           # noqa: BLE001
            errs.append(e)
    ts = [threading.Thread(target=opener) for _ in range(3)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert not errs, errs
    assert len(out) == 3 and all(a == b for a, b in out)


def test_a_clock_that_runs_backwards_between_turns_does_not_stop_play(tmp_path, monkeypatch):
    import time
    g = new_game(tmp_path / "clk.db", turns=3)
    t = [time.time() + 10_000]

    def back():
        t[0] -= 5
        return t[0]
    monkeypatch.setattr(time, "time", back)
    kinds = [g.play(LINES[i % len(LINES)], f"clk-{i}").kind for i in range(12)]
    assert kinds.count("error") == 0, kinds
    assert g.store.verify()["ok"]


def test_a_provider_that_answers_after_a_takeover_cannot_duplicate_the_turn(tmp_path, monkeypatch):
    import time
    p = tmp_path / "late.db"
    seen = {"calls": 0, "inner": None}

    def slow(req):
        seen["calls"] += 1
        if seen["calls"] == 1 and seen["inner"] is None:
            seen["inner"] = "run"
            real = time.time
            monkeypatch.setattr(time, "time", lambda: real() + 600)      # the first request looks abandoned ...
            try:
                g2 = turn.Game.open(str(p), llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
                seen["second"] = g2.play("talk to the stallholder", "late-1").kind          # ... and a retry takes it over
            finally:
                monkeypatch.setattr(time, "time", real)
        return N.scripted_narrator(req)
    g1 = turn.Game.create(str(p), BRIEF, "late", llm.ScriptedProvider(slow), now_fn=NOW)
    g1.play("go to the market", "late-0")
    seen["calls"] = 0
    r = g1.play("talk to the stallholder", "late-1")
    n_turns = g1.store.db.execute("SELECT count(*) FROM scene WHERE request_id='late-1'").fetchone()[0]
    assert "second" in seen, "the provider was never called: the test would prove nothing"
    assert n_turns <= 1
    ev = g1.store.events()
    assert len({e["id"] for e in ev}) == len(ev) and [e["seq"] for e in ev] == list(range(len(ev)))
    assert g1.store.verify()["ok"] and r.kind in ("turn", "error")


def test_a_read_only_store_fails_the_turn_cleanly_and_recovers(tmp_path):
    g = new_game(tmp_path / "ro.db", turns=5)
    before, last = project.records(g.state), g.store.last_turn()
    g.store.db.execute("PRAGMA query_only=1")                     # what a read-only file looks like to every write
    r = g.play("wait an hour", "ro-1")
    assert r.kind == "error" and project.records(g.state) == before and g.store.last_turn() == last
    g.store.db.execute("PRAGMA query_only=0")
    assert g.play("wait an hour", "ro-1").kind == "turn" and g.store.last_turn() == last + 1
    g.memory.db.execute("PRAGMA query_only=1")                   # a read-only index never fails a committed turn
    assert g.play("look around", "ro-2").kind == "turn"
    g.memory.db.execute("PRAGMA query_only=0")
    assert g.play("rest", "ro-3").kind == "turn"
    assert IX.checksums(g.memory.db) == fresh_checksums(g) and g.store.verify()["ok"]
