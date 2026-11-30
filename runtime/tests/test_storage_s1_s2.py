"""Storage stages S1 and S2 (docs/proposals/storage_budget_v1.md section 7) and the schema migration that carries them.

S1: R5 backups without derived checkpoints (keeping the one a bridged campaign needs), R2/C2 compaction of old committed
responses (a late retry is rebuilt from the scene), request pruning. S2: R1/C1 scene meta older than the newest scenes
slimmed to the kept keys, the full rows archived byte for byte; the D7 ledger digest still verifies.

Oracles are raw SQL reads of the authoritative tables and the answers the game gave at the time, never the compaction
code itself. Every reduction has a round-trip test and a crash-in-the-middle test (an exception and a killed process).
"""
import json, os, shutil, sqlite3, subprocess, sys, textwrap
import pytest
from runtime import account as ACC, codex as CDX, compat, continuity as CT, efficiency as EFF, llm, narration as N, project
from runtime import scale as SCALE, security as SEC, turn
from runtime import store as S
from runtime.tests.test_p01_narration import BRIEF, NOW

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MIX = ["look around", "go to the market", '"What news?"', "wait an hour", "buy bread", "talk to the stallholder",
       "go to the inn", "ask the innkeeper about the rumours", "I search the place carefully", "/codex", "wait until morning"]
SMALL = {"keep_meta_scenes": 20, "meta_archive_block": 25, "keep_response_turns": 20}
AUTH = ("event", "chain_row", "ledger_digest", "usage", "world", "perceiver", "scene_hook", "scene_revision")


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)


@pytest.fixture(scope="module")
def base(tmp_path_factory):
    """A 130-turn campaign with checkpoints, written once per module; each test works on a copy. Returns (path, the
    answers the game gave per request id)."""
    d = tmp_path_factory.mktemp("s12")
    path = str(d / "base.db")
    old = dict(SCALE.SC)
    SCALE.SC.update(checkpoint_every_events=60, checkpoint_fraction=10**9)
    SEC_rate = SEC.rate_ok
    SEC.rate_ok = lambda *a, **k: True
    try:
        g = turn.Game.create(path, BRIEF, "s12", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
        answers = {}
        for i in range(140):
            answers[f"r{i}"] = g.play(MIX[i % len(MIX)], f"r{i}").to_dict()
        g.store.db.close()
        g.memory.db.close()
    finally:
        SCALE.SC.clear()
        SCALE.SC.update(old)
        SEC.rate_ok = SEC_rate
    return path, answers


def copy(base, tmp_path, name="c.db"):
    dst = str(tmp_path / name)
    shutil.copy(base[0], dst)
    return dst


def rows(path, table):
    """The table's rows straight from SQLite (the oracle)."""
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        return db.execute(f"SELECT * FROM {table} ORDER BY 1, 2").fetchall()
    finally:
        db.close()


def open_game(path):
    return turn.Game.open(path, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


# ---------- the schema migration that carries S1/S2 ----------

def _as_schema_1(path):
    """The database as a schema-1 release left it: no v2 tables, written_by at schema 1."""
    db = sqlite3.connect(path)
    db.execute("DROP TABLE IF EXISTS meta_archive")
    db.execute("DROP TABLE IF EXISTS history_digest")
    db.execute("UPDATE meta SET value=? WHERE key='written_by'", (json.dumps({"semantics": project.SEMANTICS, "schema_version": 1}),))
    db.commit()
    db.close()


def test_a_new_campaign_is_created_at_the_current_schema(tmp_path):
    g = turn.Game.create(str(tmp_path / "n.db"), BRIEF, "n", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    assert g.store.get_meta("written_by") == {"semantics": project.SEMANTICS, "schema_version": S.SCHEMA_VERSION}
    assert g.store._has_table("meta_archive") and g.store._has_table("history_digest")
    assert not os.path.exists(str(tmp_path / "n.db") + ".schema1.bak")       # nothing to back up before the first turn


def test_a_schema_1_campaign_migrates_after_a_verified_backup_and_keeps_every_row(base, tmp_path):
    path = copy(base, tmp_path)
    _as_schema_1(path)
    before = {t: rows(path, t) for t in AUTH + ("scene", "request")}
    st = S.Store(path)
    assert st.schema_version == 2 and st.migration is None
    assert st.get_meta("written_by")["schema_version"] == 2
    assert {t: rows(path, t) for t in AUTH + ("scene", "request")} == before
    bak = path + ".schema1.bak"
    assert os.path.exists(bak)                                            # the verified pre-migration image
    v = S.Store.restore(bak, str(tmp_path / "rolled_back.db"))
    assert v["ok"] and rows(str(tmp_path / "rolled_back.db"), "event") == before["event"]
    # the old checkpoints' digests became historical digests, and today's code reproduces them
    assert st.db.execute("SELECT count(*) FROM history_digest").fetchone()[0] >= 1
    assert compat.digest_check(st)["differ"] == []


@pytest.mark.parametrize("at", [0, 1, 2, 3])
def test_a_migration_that_fails_at_any_statement_leaves_the_old_schema(base, tmp_path, monkeypatch, at):
    """XC-2: fault injection at every statement of step 2 (3 statements and the stamp): the campaign opens at schema 1,
    with every row as it was; a later open migrates."""
    path = copy(base, tmp_path)
    _as_schema_1(path)
    before = {t: rows(path, t) for t in AUTH + ("scene", "request", "checkpoint")}

    def fault(step, i, db):
        if step == 2 and i == at:
            raise sqlite3.OperationalError("disk I/O error (injected)")
    monkeypatch.setattr(S, "_MIGRATION_FAULT", fault)
    st = S.Store(path)
    assert st.schema_version == 1 and st.migration and "step 2" in st.migration["error"]
    assert st.get_meta("written_by")["schema_version"] == 1
    assert not st._has_table("meta_archive") and not st._has_table("history_digest")     # never between
    assert {t: rows(path, t) for t in before} == before
    g = turn.Game(st, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)            # it still opens and plays
    assert g.play("look around", "after-fault").kind == "turn" and g.health()["ok"]
    st.db.close(); g.memory.db.close()
    monkeypatch.setattr(S, "_MIGRATION_FAULT", None)
    st2 = S.Store(path)
    assert st2.schema_version == 2 and st2._has_table("meta_archive")


@pytest.mark.parametrize("at", [0, 2, 3])
def test_a_process_killed_inside_the_migration_reopens_at_the_old_or_new_schema(base, tmp_path, at):
    path = copy(base, tmp_path)
    _as_schema_1(path)
    before = rows(path, "event")
    code = textwrap.dedent(f"""
        import os, sys
        sys.path.insert(0, {ROOT!r})
        from runtime import store as S
        def fault(step, i, db):
            if i == {at}:
                os._exit(7)
        S._MIGRATION_FAULT = fault
        S.Store({path!r})
    """)
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert r.returncode == 7, r.stderr
    st = S.Store(path, readonly=True)
    v2 = st._has_table("meta_archive")
    assert (st.get_meta("written_by")["schema_version"] == 2) == v2 == st._has_table("history_digest")   # never between
    assert rows(path, "event") == before
    st.db.close()
    assert S.Store(path).schema_version == 2


def test_a_campaign_a_newer_schema_wrote_is_read_only_and_never_compacted(base, tmp_path, monkeypatch):
    path = copy(base, tmp_path)
    S.Store(path).db.close()                                             # at schema 2
    monkeypatch.setattr(S, "SCHEMA_VERSION", 1)                          # an older release of this code
    g = open_game(path)
    assert g.store.newer and g.play("go to the market", "older").kind == "error"
    assert g.store.get_meta("written_by")["schema_version"] == 2          # the stamp is never lowered
    monkeypatch.setattr(S, "STORAGE", dict(S.STORAGE, **SMALL))
    assert "skipped" in g.store.maintain()
    assert compat.check(path)["status"] == "read-only"


# ---------- S1: R5, backups without derived checkpoints ----------

def test_a_backup_leaves_out_checkpoints_and_restores_every_row(base, tmp_path):
    path = copy(base, tmp_path)
    g = open_game(path)
    assert g.store.db.execute("SELECT count(*) FROM checkpoint").fetchone()[0] >= 2
    head = project.records(g.state)
    v = g.store.backup(str(tmp_path / "b.bak"))
    assert v["ok"] and v["checkpoints_kept"] == 0 and v["checkpoints_dropped"] >= 2
    full = g.store.backup(str(tmp_path / "full.bak"), checkpoints="all")   # negative control: the old image
    assert full["ok"] and full["checkpoints_kept"] >= 2 and full["bytes"] > v["bytes"]
    r = str(tmp_path / "r.db")
    assert S.Store.restore(str(tmp_path / "b.bak"), r)["ok"]
    for t in AUTH + ("scene", "request", "meta"):                         # nothing but checkpoints is left out
        assert rows(r, t) == rows(path, t), t
    assert rows(r, "checkpoint") == []
    g2 = open_game(r)                                                     # opens by replay, plays on
    assert project.records(g2.state) == head
    assert g2.play("look around", "after-restore").kind == "turn" and g2.health()["ok"]


def test_an_encrypted_backup_without_checkpoints_round_trips(base, tmp_path):
    path = copy(base, tmp_path)
    st = S.Store(path)
    key = b"k" * 32
    v = st.backup(str(tmp_path / "e.bak"), key=key)
    assert v["ok"] and open(str(tmp_path / "e.bak"), "rb").read().startswith(b"ISEKAI-ENC1")
    r = str(tmp_path / "re.db")
    assert S.Store.restore(str(tmp_path / "e.bak"), r, key=key, campaign_id=st.campaign_id())["ok"]
    assert rows(r, "event") == rows(path, "event") and rows(r, "usage") == rows(path, "usage")


def _bridged(path, monkeypatch):
    """A later release that rejects an early event: only a checkpoint bridges the history."""
    monkeypatch.setattr(project, "_RV", ["bbbbbbbbbbbb"])
    real = project._apply_inplace
    monkeypatch.setattr(project, "_apply_inplace", lambda s, ev: (_ for _ in ()).throw(project.ProjectError("now_forbidden", "x"))
                        if ev["seq"] == 3 else real(s, ev))


def test_a_bridged_campaign_backs_up_with_the_checkpoint_that_bridges_it(base, tmp_path, monkeypatch):
    path = copy(base, tmp_path)
    _bridged(path, monkeypatch)
    g = open_game(path)
    assert g.store.compat                                                # bridged
    newest_old = g.store.compat["from_checkpoint"]
    v = g.store.backup(str(tmp_path / "b.bak"))
    assert v["ok"] and v["checkpoints_kept"] == 1 and v["bridged"]
    r = str(tmp_path / "r.db")
    assert S.Store.restore(str(tmp_path / "b.bak"), r)["ok"]
    assert [x[0] for x in rows(r, "checkpoint")] == [newest_old]
    g2 = open_game(r)
    assert project.records(g2.state) == project.records(g.state)
    # play on under the new rules until the old-rules checkpoint is pruned: the bridge is now a current-rules one
    monkeypatch.setitem(SCALE.SC, "checkpoint_every_events", 20)
    monkeypatch.setitem(SCALE.SC, "checkpoints_kept", 1)
    monkeypatch.setitem(SCALE.SC, "checkpoint_ladder", 0)
    for i in range(12):
        g2.play(MIX[i % len(MIX)], f"b{i}")
    assert newest_old not in [x[0] for x in rows(r, "checkpoint")]
    v2 = g2.store.backup(str(tmp_path / "b2.bak"))
    assert v2["ok"] and v2["checkpoints_kept"] == 1
    r2 = str(tmp_path / "r2.db")
    assert S.Store.restore(str(tmp_path / "b2.bak"), r2)["ok"]
    assert project.records(open_game(r2).state) == project.records(g2.state)


@pytest.mark.parametrize("stage", [0, 1])
def test_a_backup_that_fails_midway_leaves_the_campaign_and_the_previous_backup_alone(base, tmp_path, monkeypatch, stage):
    path = copy(base, tmp_path)
    st = S.Store(path)
    dest = str(tmp_path / "b.bak")
    assert st.backup(dest)["ok"]
    good = open(dest, "rb").read()
    before = {t: rows(path, t) for t in AUTH + ("scene", "request", "checkpoint", "meta")}

    def fault(where, i, db):
        if where == "backup" and i == stage:
            raise OSError("disk full (injected)")
    monkeypatch.setattr(S, "_MAINTENANCE_FAULT", fault)
    with pytest.raises(OSError):
        st.backup(dest)
    assert open(dest, "rb").read() == good and not os.path.exists(dest + ".part")
    assert {t: rows(path, t) for t in before} == before


def test_a_backup_that_would_lose_a_usage_row_is_refused(base, tmp_path, monkeypatch):
    """Mutation evidence for the image guard: drop one billing row from the image while checkpoints are removed."""
    path = copy(base, tmp_path)
    st = S.Store(path)

    def lose(where, i, db):
        if where == "backup" and i == 0:
            db.execute("DELETE FROM usage WHERE id=(SELECT max(id) FROM usage)")
    monkeypatch.setattr(S, "_MAINTENANCE_FAULT", lose)
    with pytest.raises(RuntimeError, match="lost data"):
        st.backup(str(tmp_path / "b.bak"))
    assert not os.path.exists(str(tmp_path / "b.bak"))


# ---------- S1: R2 (C2), compacted responses ----------

def _maintained(base, tmp_path, monkeypatch):
    path = copy(base, tmp_path)
    monkeypatch.setattr(S, "STORAGE", dict(S.STORAGE, **SMALL))
    return path


def test_a_late_retry_of_a_compacted_request_gets_the_same_answer_and_no_new_turn(base, tmp_path, monkeypatch):
    path = _maintained(base, tmp_path, monkeypatch)
    stored = dict(rows(path, "request") and [(r[0], r[5]) for r in rows(path, "request")])
    g = open_game(path)
    out = g.store.maintain()
    assert out["responses"] >= 80
    compacted = [rid for rid, resp in g.store.db.execute("SELECT request_id, response FROM request") if resp and '"c2"' in resp]
    for rid, resp in g.store.db.execute("SELECT request_id, response FROM request").fetchall():
        if rid in compacted:                                             # byte-exact against the stored original
            assert json.dumps(g.store._expand_response(json.loads(resp))) == stored[rid]
            assert len(resp) < len(stored[rid])
    head, last = g.store.head(), g.store.last_turn()
    for rid in compacted[:30]:
        i = int(rid[1:])
        r = g.play(MIX[i % len(MIX)], rid)
        want = base[1][rid]
        assert r.replayed and {k: getattr(r, k) for k in ("kind", "text", "turn", "lane", "path", "findings")} == \
            {k: want[k] for k in ("kind", "text", "turn", "lane", "path", "findings")} and round(r.cost_usd, 8) == want["cost_usd"]
    assert g.store.head() == head and g.store.last_turn() == last


def test_a_response_with_a_notice_after_the_scene_round_trips(base, tmp_path, monkeypatch):
    path = _maintained(base, tmp_path, monkeypatch)
    monkeypatch.setattr(turn, "TURN_NOTICE_AT", 0)
    g = open_game(path)
    r = g.play("look around", "notice")
    assert turn.TURN_NOTICE in r.text
    for i in range(25):
        g.play(MIX[i % len(MIX)], f"n{i}")
    raw = g.store.db.execute("SELECT response FROM request WHERE request_id='notice'").fetchone()[0]
    g.store.maintain()
    c = json.loads(g.store.db.execute("SELECT response FROM request WHERE request_id='notice'").fetchone()[0])
    assert c.get("c2") and c.get("ts") and json.dumps(g.store._expand_response(c)) == raw
    assert g.play("look around", "notice").text == r.text


def test_a_response_the_scene_cannot_rebuild_exactly_is_kept_whole(base, tmp_path, monkeypatch):
    path = _maintained(base, tmp_path, monkeypatch)
    st = S.Store(path)
    t, text, meta = st.db.execute("SELECT turn, text, meta FROM scene WHERE turn=5").fetchone()
    odd = json.dumps({"text": text, "kind": "turn", "turn": t, "lane": None, "path": None, "cost_usd": 0.0, "findings": []})
    assert st._compact_one(t, odd, text, json.loads(meta)) is None      # key order the expansion cannot reproduce


def test_c2_interrupted_by_an_error_changes_nothing(base, tmp_path, monkeypatch):
    path = _maintained(base, tmp_path, monkeypatch)
    before = rows(path, "request")
    st = S.Store(path)

    def fault(where, i, db):
        if where == "c2" and i == 10:
            raise sqlite3.OperationalError("injected")
    monkeypatch.setattr(S, "_MAINTENANCE_FAULT", fault)
    with pytest.raises(sqlite3.OperationalError):
        st.compact_responses()
    assert rows(path, "request") == before and st.get_meta("responses_compacted_upto") is None


# ---------- S2: R1 (C1), slim meta and the block archive ----------

def _readers(g):
    """Everything that reads scene meta, as the game answers it."""
    st = g.store
    last = st.last_turn()
    threads = [tid for tid, e in sorted(g.state["entities"].items()) if e.get("type") == "thread"]
    rids = [r for (r,) in st.db.execute("SELECT request_id FROM request ORDER BY request_id")]
    return {"scenes": [st.scene(t) for t in range(last + 1)],
            "recent": {n: st.recent_scenes(n) for n in (1, 5, 50, 200, 400)},
            "audit": CT.audit(st), "hints": {tid: CDX._thread_hints(g, tid) for tid in threads},
            "classify": {r: ACC.classify(st, r) for r in rids}, "authority": st.authority_rows(),
            "efficiency": {k: v for k, v in EFF.report(st).items() if k not in ("generated_at",)}}


def test_c1_keeps_every_reader_answer_and_the_d7_ledger_verifies(base, tmp_path, monkeypatch):
    path = _maintained(base, tmp_path, monkeypatch)
    g = open_game(path)
    before = _readers(g)
    assert any(sc["meta"].get("hooks") for sc in before["scenes"])     # the hook path is not vacuous
    assert sum(bool(a) for a in before["authority"].values()) > 50
    chain = rows(path, "chain_row"), rows(path, "ledger_digest"), rows(path, "event"), rows(path, "usage")
    size = sum(len(m) for (m,) in g.store.db.execute("SELECT meta FROM scene"))
    out = g.store.maintain()
    assert out["blocks"] >= 4 and g.store.get_meta("meta_archived_upto") >= 99
    slim = sum(len(m) for (m,) in g.store.db.execute("SELECT meta FROM scene"))
    assert slim < size * 0.6
    g.store._recent = {}
    assert _readers(g) == before
    assert (rows(path, "chain_row"), rows(path, "ledger_digest"), rows(path, "event"), rows(path, "usage")) == chain
    v = g.store.verify()
    assert v["ok"], v["problems"]
    assert g.health()["ok"]


def test_the_slim_rows_keep_exactly_the_kept_keys(base, tmp_path, monkeypatch):
    path = _maintained(base, tmp_path, monkeypatch)
    g = open_game(path)
    g.store.maintain()
    for t, m in g.store.db.execute("SELECT turn, meta FROM scene WHERE turn <= ?", (g.store.get_meta("meta_archived_upto"),)):
        assert set(json.loads(m)) <= set(S.STORAGE["meta_keys_kept"]) and "authority" in json.loads(m) or t == 0


def test_an_edited_authority_row_still_fails_verification_after_c1(base, tmp_path, monkeypatch):
    """The D7 check stays live on slim rows, and the archive check catches a slim row changed apart from its archive."""
    path = _maintained(base, tmp_path, monkeypatch)
    g = open_game(path)
    g.store.maintain()
    t = next(t for t, m in g.store.db.execute("SELECT turn, meta FROM scene WHERE turn BETWEEN 2 AND 90")
             if json.loads(m).get("authority"))
    m = json.loads(g.store.db.execute("SELECT meta FROM scene WHERE turn=?", (t,)).fetchone()[0])
    m["authority"] = []
    g.store.db.execute("UPDATE scene SET meta=? WHERE turn=?", (project.canonical_json(m), t))
    probs = g.store.verify()["problems"]
    assert any("authorisation ledger" in p for p in probs) and any("disagrees" in p for p in probs)


def test_a_corrupt_archive_block_is_reported(base, tmp_path, monkeypatch):
    path = _maintained(base, tmp_path, monkeypatch)
    g = open_game(path)
    g.store.maintain()
    body = bytearray(g.store.db.execute("SELECT body FROM meta_archive ORDER BY block LIMIT 1").fetchone()[0])
    body[len(body) // 2] ^= 0xFF
    g.store.db.execute("UPDATE meta_archive SET body=? WHERE block=0", (bytes(body),))
    assert any("meta archive" in p for p in g.store.verify()["problems"])


def test_c1_interrupted_by_an_error_changes_nothing(base, tmp_path, monkeypatch):
    path = _maintained(base, tmp_path, monkeypatch)
    before = rows(path, "scene")
    st = S.Store(path)

    def fault(where, i, db):
        if where == "c1" and i == 7:
            raise sqlite3.OperationalError("injected")
    monkeypatch.setattr(S, "_MAINTENANCE_FAULT", fault)
    with pytest.raises(sqlite3.OperationalError):
        st.compact_meta()
    assert rows(path, "scene") == before and rows(path, "meta_archive") == [] and st.get_meta("meta_archived_upto") is None


@pytest.mark.parametrize("stage", ["c1", "c2"])
def test_a_process_killed_inside_a_compaction_loses_nothing(base, tmp_path, stage):
    path = copy(base, tmp_path)
    before = {t: rows(path, t) for t in AUTH + ("scene", "request")}
    code = textwrap.dedent(f"""
        import os, sys
        sys.path.insert(0, {ROOT!r})
        from runtime import store as S
        S.STORAGE.update({SMALL!r})
        def fault(where, i, db):
            if where == {stage!r} and i == 5:
                os._exit(9)
        S._MAINTENANCE_FAULT = fault
        S.Store({path!r}).maintain()
    """)
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert r.returncode == 9, r.stderr
    after = {t: rows(path, t) for t in before}
    if stage == "c1":                                                    # C2 ran and committed before C1 was killed
        assert after["scene"] == before["scene"] and rows(path, "meta_archive") == []
    else:
        assert after["request"] == before["request"]
    assert {t: after[t] for t in AUTH} == {t: before[t] for t in AUTH}
    st = S.Store(path)
    assert st.verify()["ok"]
    st.db.close()


def test_the_maintenance_at_checkpoint_time_is_bounded(base, tmp_path, monkeypatch):
    path = _maintained(base, tmp_path, monkeypatch)
    g = open_game(path)
    g.store.put_checkpoint(g.state, 3, 8)                                 # one block per checkpoint
    assert g.store.db.execute("SELECT count(*) FROM meta_archive").fetchone()[0] == 1
    assert g.store.maintain()["blocks"] >= 3                              # an operator's run catches up


def test_every_recent_scenes_window_fits_the_full_meta_window():
    """Static window test (S2): every runtime reader of recent scene meta asks for at most keep_meta_scenes scenes, so
    no recent-window reader ever needs the archive (it would still be correct, only slower)."""
    import ast, importlib
    keep = S.STORAGE["keep_meta_scenes"]
    speed = json.load(open(os.path.join(ROOT, "rules", "speed.json")))

    def value(node, mod):                       # literal ints and rules lookups X.Y["key"] / X["key"]; nothing is executed
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.Name):
            if node.id == "window":             # efficiency.report(store, window=None): the rules default
                return vars(mod)["EF"]["report_window_turns"]
            return speed if node.id == "SP_" else vars(mod)[node.id]
        if isinstance(node, ast.Attribute):
            return getattr(value(node.value, mod), node.attr)
        if isinstance(node, ast.Subscript):
            return value(node.value, mod)[value(node.slice, mod)]
        raise AssertionError(f"unrecognised window expression {ast.unparse(node)}")
    found = []
    rt = os.path.join(ROOT, "runtime")
    for fn in sorted(os.listdir(rt)):
        if not fn.endswith(".py"):
            continue
        mod = None
        for node in ast.walk(ast.parse(open(os.path.join(rt, fn)).read())):
            if isinstance(node, ast.Call) and getattr(node.func, "attr", None) == "recent_scenes" and node.args:
                mod = mod or importlib.import_module(f"runtime.{fn[:-3]}")
                found.append((fn, ast.unparse(node.args[0]), value(node.args[0], mod)))
    assert len(found) >= 10
    for fn, expr, n in found:
        assert isinstance(n, int) and n <= keep, (fn, expr, n)
