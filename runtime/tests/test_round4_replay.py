"""Round-4 replay, compatibility and crash-recovery regressions (audit findings REP-01..REP-09)."""
import json, os, shutil, sqlite3
import pytest
from runtime import compat, cost as COST, index, llm, memory, narration as N, project, scale as SCALE, security as SEC, turn
from runtime import store as S
from runtime.tests.test_p01_narration import BRIEF, NOW


class Death(BaseException):
    pass


class Paid:
    def __init__(self):
        self.inner, self.calls = llm.ScriptedProvider(N.scripted_narrator), 0

    def complete(self, req):
        self.calls += 1
        r = self.inner.complete(req)
        r.cost_usd = 0.01
        return r


def new(tmp_path, provider=None, name="c.db"):
    return str(tmp_path / name), turn.Game.create(str(tmp_path / name), BRIEF, "r4", provider or Paid(), now_fn=NOW)


def reopen(path, provider=None):
    return turn.Game.open(path, provider or Paid(), now_fn=NOW)


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)


# D1: a command that commits (/correct) is applied once per request id
def test_correct_is_applied_once_when_the_answer_is_lost(tmp_path, monkeypatch):
    from runtime import continuity as CT
    path, g = new(tmp_path, llm.ScriptedProvider(N.scripted_narrator))
    loc = g.state["entities"][g.pc]["loc"]
    g.provider.script = lambda req: N.scripted_narrator(req).replace(N.STOP, f"[detail {loc}] door=red\n" + N.STOP)
    g.play("I search the room", "w1")
    cmd = f"/correct {g.state['entities'][loc]['name']} door is green"
    monkeypatch.setattr(g.store, "finish_free", lambda *a, **k: (_ for _ in ()).throw(Death()))
    with pytest.raises(Death):
        g.play(cmd, "C1")
    g2 = reopen(path)
    g2.play(cmd, "C1")
    n = g2.store.db.execute("select count(*) from scene where json_extract(meta,'$.kind')='correction'").fetchone()[0]
    assert n == 1


# D2: a late after_commit never moves the shared index backwards
def test_a_late_index_update_from_a_stalled_writer_does_not_corrupt_the_index(tmp_path):
    path, g = new(tmp_path)
    g.play("look around", "w0")
    a, b = reopen(path), reopen(path)
    a.store.checkpoint_seq = lambda: -10**9
    real_cp = a.store.put_checkpoint

    def stall(state, keep=3):
        b.play("go to the inn", "b1")
        try:
            return real_cp(state, keep)
        except S.Conflict:
            pass
    a.store.put_checkpoint = stall
    a.play("go to the market", "a1")
    b.play("wait an hour", "b2")
    h = reopen(path).health()
    assert h["ok"], h["problems"]


# D3a: a committed turn is counted by the billing meter exactly once, even if the process dies right after the commit
def test_meter_counts_a_turn_committed_just_before_a_crash(tmp_path, monkeypatch):
    path, g = new(tmp_path)
    g.play("go to the market", "w")
    real = COST.record
    monkeypatch.setattr(COST, "record", lambda *a, **k: (_ for _ in ()).throw(Death()))
    with pytest.raises(Death):
        g.play("talk to the stallholder", "P1")
    monkeypatch.setattr(COST, "record", real)
    g2 = reopen(path)
    g2.play("talk to the stallholder", "P1")
    played = g2.store.db.execute("select count(*) from scene where request_id is not null").fetchone()[0]
    assert COST.ledger(g2.store, NOW())["turns"] == played


# D3b: two writers never lose each other's meter updates
def test_meter_update_is_not_lost_between_two_writers(tmp_path):
    path, g = new(tmp_path)
    g.play("go to the market", "w")
    a, b = reopen(path), reopen(path)
    # The peer commits from inside a.play, at the first read of the billing meter once a's commit has started: if that
    # read sat outside the write transaction the peer's count would be lost; inside it the peer is locked out.
    b.store.db.execute("PRAGMA busy_timeout=0")          # a peer blocked by a's write lock fails fast instead of waiting
    real_get, st = a.store.get_meta, {"armed": False, "fired": False}

    def get_meta(key, default=None):
        v = real_get(key, default)
        if key == "billing" and st["armed"]:
            st["armed"], st["fired"] = False, True
            try:
                b.play("go to the inn", "B1")
            except Exception:                            # noqa: BLE001 - locked out by a's transaction
                pass
        return v
    a.store.get_meta = get_meta
    real_commit = a.store.commit_turn

    def commit(**kw):
        st["armed"] = True
        return real_commit(**kw)
    a.store.commit_turn = commit
    a.play("talk to the stallholder", "A1")
    assert st["fired"]                                   # the interleaving really happened inside a.play
    fresh = reopen(path)
    played = fresh.store.db.execute("select count(*) from scene where request_id is not null").fetchone()[0]
    assert COST.ledger(fresh.store, NOW())["turns"] == played


# D3c: model calls paid for a turn that then fails unexpectedly are recorded
def test_paid_calls_are_recorded_when_the_commit_fails_unexpectedly(tmp_path, monkeypatch):
    p = Paid()
    path, g = new(tmp_path, p)
    g.play("go to the market", "w")
    c0, u0 = p.calls, g.store.db.execute("select count(*) from usage").fetchone()[0]
    monkeypatch.setattr(g.store, "commit_turn", lambda **kw: (_ for _ in ()).throw(sqlite3.OperationalError("database is locked")))
    assert g.play("talk to the stallholder", "L1").kind == "error"
    assert g.store.db.execute("select count(*) from usage").fetchone()[0] - u0 == p.calls - c0 > 0


# D4: a current-rules checkpoint whose tail no longer replays falls through to the bridge (and the canary reports)
def test_a_tail_the_current_rules_reject_is_bridged_not_a_crash(tmp_path, monkeypatch):
    path, g = new(tmp_path)
    monkeypatch.setitem(SCALE.SC, "checkpoint_fraction", 10**9)
    for i, t in enumerate(["look around", "go to the market", "wait an hour", "go to the inn"] * 3):
        g.play(t, f"w{i}")
    g.store.put_checkpoint(g.state)
    cp_seq = g.state["seq"]
    for i, t in enumerate(["go to the market", "wait an hour"]):
        g.play(t, f"x{i}")
    g.store.put_checkpoint(g.state)
    g.store.db.close()
    rv = project.rules_version()
    real = project._apply_inplace
    tail_seq = cp_seq + 1                       # a later release: same rules hash on the older checkpoint, rejects one tail event

    def strict(s, ev):
        if ev["seq"] == tail_seq:
            raise project.ProjectError("now_forbidden", "x")
        return real(s, ev)
    monkeypatch.setattr(project, "_apply_inplace", strict)
    st = S.Store(path)                           # make the newest checkpoint look like another release's
    st.db.execute("update checkpoint set header=json_set(header,'$.rules_version','0123456789ab') where seq=(select max(seq) from checkpoint)")
    st.db.close()
    g2 = reopen(path)                            # must bridge from the newest checkpoint, not raise ProjectError
    assert g2.store.compat and g2.store.compat["failed_seq"] == tail_seq
    assert compat.check(path)["status"] == "bridged"


def test_a_checkpoint_row_that_disagrees_with_its_state_is_skipped(tmp_path):
    path, g = new(tmp_path)
    for i, t in enumerate(["look around", "go to the market", "wait an hour"]):
        g.play(t, f"w{i}")
    g.store.put_checkpoint(g.state)
    s = g.state["seq"]
    g.store.db.execute("update checkpoint set seq=? where seq=?", (s - 2, s))
    g.store.db.close()
    g2 = reopen(path)                            # falls back to a replay instead of seq_gap
    assert g2.state["seq"] == s


# D5: hook rows of turns committed by an older release (rollback) are backfilled when the newer release returns
def test_scene_hooks_written_without_the_hook_table_are_backfilled(tmp_path):
    path, g = new(tmp_path)
    g.play("look around", "w")
    t = g.store.last_turn()
    meta = dict(g.store.scene(t)["meta"], hooks=[{"key": "thread:THR-000001", "motif": "thread_echo", "via": None}])
    g.store.db.execute("update scene set meta=? where turn=?", (json.dumps(meta), t))   # what an older release committed:
    g.store.db.execute("update meta set value=? where key='scene_hook_covered'", (json.dumps(t - 1),))   # it never moves the mark
    g.store.db.close()
    st = S.Store(path)
    assert st.db.execute("select count(*) from scene_hook where turn=?", (t,)).fetchone()[0] == 1


# D6: an unreadable derived index never blocks opening the campaign
def test_a_corrupt_index_file_is_rebuilt(tmp_path):
    path, g = new(tmp_path)
    g.play("look around", "w")
    g.memory.db.close()
    g.store.db.close()
    for suf in ("-wal", "-shm"):
        if os.path.exists(path + ".index" + suf):
            os.remove(path + ".index" + suf)
    open(path + ".index", "wb").write(b"garbage" * 200)
    g2 = reopen(path)
    assert g2.health()["ok"]


# D7: every module replay executes is part of rules_version (and rules files replay never reads are not)
def test_rules_version_covers_codes_py():
    assert "codes.py" in project.REPLAY_CODE
    assert not {"watch.json", "codex.json", "economy.json", "factions.json"} & set(project.REPLAY_RULES)


# D8: a bridged campaign whose index lags behind every kept checkpoint still opens
def test_bridged_campaign_with_a_lagging_index_opens(tmp_path, monkeypatch):
    monkeypatch.setitem(SCALE.SC, "checkpoint_every_events", 30)
    monkeypatch.setitem(SCALE.SC, "checkpoint_fraction", 10**9)
    path, g = new(tmp_path)
    ins = ["look around", "go to the market", "wait an hour", "go to the inn", "wait 2 days", "go to the square"]
    for i in range(10):
        g.play(ins[i % 6], f"a{i}")
    g.memory.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    shutil.copy(path + ".index", path + ".old")
    for i in range(10, 20):
        g.play(ins[i % 6], f"a{i}")
    g.store.db.close(); g.memory.db.close()
    monkeypatch.setattr(project, "_RV", ["bbbbbbbbbbbb"])
    real = project._apply_inplace
    monkeypatch.setattr(project, "_apply_inplace", lambda s, ev: (_ for _ in ()).throw(project.ProjectError("now_forbidden", "x"))
                        if ev["seq"] == 3 else real(s, ev))
    gb = reopen(path)
    for i in range(40):
        gb.play(ins[i % 6], f"b{i}")
    gb.store.db.close(); gb.memory.db.close()
    for suf in ("-wal", "-shm"):
        if os.path.exists(path + ".index" + suf):
            os.remove(path + ".index" + suf)
    shutil.copy(path + ".old", path + ".index")
    assert reopen(path).memory.indexed_seq() == gb.state["seq"]     # was CompatibilityError: the lagging index is rebuilt


# REP-01: /renarrate is exactly-once: one revision, one paid call, one meter entry per request id
def test_renarrate_is_applied_once_when_the_answer_is_lost(tmp_path, monkeypatch):
    path, g = new(tmp_path)
    g.play("go to the market", "w1")
    monkeypatch.setattr(g.store, "finish_free", lambda *a, **k: (_ for _ in ()).throw(Death()))
    with pytest.raises(Death):
        g.play("/renarrate", "R1")
    tokens = COST.ledger(S.Store(path), NOW())["tokens"]
    p2 = Paid()
    g2 = reopen(path, p2)
    r = g2.play("/renarrate", "R1")
    assert r.replayed and p2.calls == 0
    assert g2.store.db.execute("select count(*) from scene_revision").fetchone()[0] == 1
    assert COST.ledger(g2.store, NOW())["tokens"] == tokens


# REP-02: an index update for events the index has already passed is skipped, not written over newer rows
def test_after_commit_skips_events_the_index_has_passed(tmp_path):
    path, g = new(tmp_path)
    g.play("look around", "w0")
    ev = g.store.events(g.state["seq"])[0]
    late = [(g.store.state_at(ev["seq"] - 1), g.state, ev)]
    g.play("go to the market", "w1")
    head = g.memory.indexed_seq()
    g.memory.after_commit(late)
    assert g.memory.indexed_seq() == head and g.health()["ok"]


# REP-06: the corrupt index is kept aside and reported
def test_a_corrupt_index_is_moved_aside_and_reported(tmp_path):
    path, g = new(tmp_path)
    g.play("look around", "w")
    g.memory.db.close()
    g.store.db.close()
    for suf in ("-wal", "-shm"):
        if os.path.exists(path + ".index" + suf):
            os.remove(path + ".index" + suf)
    open(path + ".index", "wb").write(b"garbage" * 200)
    g2 = reopen(path)
    assert [f for f in os.listdir(tmp_path) if ".index.corrupt-" in f]
    assert "index unreadable" in g2.store.get_meta("incidents")[-1]["error"]


# REP-09: verify compares the head with the event log and the chain with the scenes
def test_verify_checks_head_seq_and_last_scene(tmp_path):
    path, g = new(tmp_path)
    g.play("look around", "w")
    assert g.store.verify()["ok"]
    head = g.store.get_meta("head_seq")
    g.store.set_meta("head_seq", head + 5)
    assert any("head seq" in p for p in g.store.verify()["problems"])
    g.store.set_meta("head_seq", head)
    g.store.db.execute("insert into scene values (?,?,?,?,?,?)", (g.store.last_turn() + 1, None, "", "[]", "{}", 0))
    assert any("last scene" in p for p in g.store.verify()["problems"])


# Version split: a campaign last written by a higher SEMANTICS opens read-only unless forced
def test_a_newer_campaign_opens_but_refuses_to_commit(tmp_path):
    path, g = new(tmp_path)
    g.play("look around", "w")
    assert g.store.get_meta("written_by") == {"semantics": project.SEMANTICS, "schema_version": S.SCHEMA_VERSION}
    g.store.set_meta("written_by", {"semantics": project.SEMANTICS + 1, "schema_version": S.SCHEMA_VERSION})
    g.store.db.close()
    g2 = reopen(path)
    assert g2.play("/recap", "c1").kind == "command"                 # reads work
    head = g2.store.head()
    assert g2.play("go to the market", "m1").kind == "error" and g2.store.head() == head
    with pytest.raises(S.NewerCampaign):
        g2.store.add_revision(0, "x", [], {}, [])
    assert g2.store.get_meta("written_by")["semantics"] == project.SEMANTICS + 1     # the stamp is never lowered
    assert compat.check(path)["status"] == "read-only"
    g3 = turn.Game.open(path, Paid(), now_fn=NOW, force_write=True)
    assert g3.play("go to the market", "m2").kind == "turn"


def test_the_canary_writes_nothing(tmp_path):
    path, g = new(tmp_path)
    g.play("look around", "w")
    g.store.db.execute("delete from meta where key in ('written_by', 'scene_hook_covered')")
    g.store.db.close()
    compat.check(path)
    st = S.Store(path, readonly=True)
    assert st.get_meta("written_by") is None and st.get_meta("scene_hook_covered") is None


# MEM-03: a weaker retelling no longer erases a witnessed truth, for events recorded under the new SEMANTICS only
def _open_beliefs(g, stamped):
    from runtime.tests.test_audit_core import claim
    st = claim(g, g.state, "CLM-770001")
    st = claim(g, st, "CLM-770002", derived_from="CLM-770001", truth="false")
    pc, t, out = g.pc, st["clock"], []
    for p in ({"entity": pc, "claim_id": "CLM-770001", "route": "witnessed"},
              {"entity": pc, "claim_id": "CLM-770002", "route": "told_by", "confidence": 0.5},
              {"entity": pc, "claim_id": "CLM-770001", "route": "told_by"}):
        _, e = g._raw(st, "learn", p, t, t, 99, parts=[(pc, "actor")])
        if not stamped:
            del e["semantics"]                                      # as recorded before the version split
        st = project.apply(st, e)
        out.append({b["claim_id"] for b in st["beliefs"] if b["holder_id"] == pc and b["valid_to"] is None})
    return out


def test_a_weaker_retelling_keeps_the_witnessed_truth_under_the_new_semantics():
    g = turn.Game.create(":memory:", BRIEF, "mem03", Paid(), now_fn=NOW)
    g._triples = []
    _, retold, again = _open_beliefs(g, stamped=True)
    assert retold == {"CLM-770001", "CLM-770002"}                   # the truth the PC saw is not erased by hearsay
    assert again == {"CLM-770001"}                                  # a confident account still supersedes (MEM-08)
    _, retold, again = _open_beliefs(g, stamped=False)              # events recorded before the fix replay as played
    assert retold == {"CLM-770002"} and again == {"CLM-770001"}
