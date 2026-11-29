"""Release-survival harness (G8): the frozen corpus of campaigns made by real historical releases, opened by today's
code, and synthetic forward releases of every kind of change (world_genesis_v1.2.md section 20.8; acceptance XC-1 and
XC-2 in outclass_ai_dungeon_v1.md section 10).

The corpus (`benchmarks/release_ladder/`) was written by `benchmarks/release_ladder.py build`: each campaign was played by
that release's own `runtime.play --offline`, and that release's projector recorded the historical digests
(`sha256(project.records(state))` at the end of every turn) and the chain head. Oracles: those recorded digests and heads,
raw SQL rows, and the answers the game gives; never the code under test. The multi-release ladder itself (every later
real release in turn, then today; and backwards) needs one git worktree per release and runs with ISEKAI_HEAVY=1.
"""
import json, os, shutil, sqlite3, subprocess, sys, textwrap
from pathlib import Path
import pytest
from runtime import chain, compat, llm, narration as N, project, security as SEC, turn
from runtime import store as S
from runtime.tests.test_p01_narration import NOW

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "benchmarks"))
import release_ladder as RL                                             # noqa: E402

MANIFEST = json.loads((RL.CORPUS / "manifest.json").read_text())
CAMPAIGNS = MANIFEST["campaigns"]
BY = {f"{c['release']}_{c['policy']}": c for c in CAMPAIGNS}


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)


def thawed(tmp_path, key, name=None):
    p = str(tmp_path / (name or f"{key}.db"))
    return RL.thaw(RL.CORPUS / BY[key]["file"], p)


def game(path, provider=None):
    return turn.Game.open(path, provider or llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


def rows(path, table):
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        return db.execute(f"SELECT * FROM {table} ORDER BY 1, 2").fetchall()
    finally:
        db.close()


# ---------- the corpus ----------

def test_the_corpus_spans_real_releases_and_stays_small():
    commits = {c["commit"] for c in CAMPAIGNS}
    assert len(commits) >= 8 and {"4df03e8", "82866f2", "1dcce21"} <= commits
    assert {c["policy"] for c in CAMPAIGNS} >= {"wanderer", "social", "merchant", "violent", "long"}
    assert {c["semantics"] for c in CAMPAIGNS} >= {None, 4, 5, 6}            # releases from before and after each bump
    size = sum(f.stat().st_size for f in RL.CORPUS.iterdir())
    assert size < 4_000_000, size
    for c in CAMPAIGNS:
        assert (RL.CORPUS / c["file"]).exists() and c["digests"] and c["head_hash"]
        assert c["turns"] >= 10


@pytest.mark.parametrize("key", sorted(BY))
def test_a_frozen_campaign_opens_replays_and_plays_on_under_todays_code(key, tmp_path):
    """XC-1 per campaign: canary ok or bridged; every historical digest reproduced; chain verified; migrated after a
    verified backup; health (checkpoint path and index checksums) clean; play on; backup without checkpoints restores."""
    r = RL.check_one(BY[key], tmp_path, play=3)
    assert r["status"] in ("ok", "bridged") and r["problems"] == [], r
    assert r["historical_digests"] == f"{len(BY[key]['digests'])}/{len(BY[key]['digests'])}"
    assert all(k == "turn" for k in r["played"][:1])


def test_old_checkpoint_digests_are_reproduced_by_todays_projector(tmp_path):
    """Frozen campaigns long enough to hold their release's own checkpoint: the digest in that header (computed by the
    old release) is reproduced, and the migration keeps it as a historical digest."""
    seen = 0
    for key in ("r6_long", "r7_long", "w1_long"):
        p = thawed(tmp_path, key)
        st = S.Store(p, readonly=True)
        dig = compat.digest_check(st)
        assert dig["checked"] >= 1 and dig["differ"] == [] and dig["unreplayable_from"] is None
        seen += dig["checked"]
        st.db.close()
        st = S.Store(p)
        assert st.db.execute("SELECT count(*) FROM history_digest").fetchone()[0] >= 1
        assert compat.check(p)["digests"].split("/")[0] == compat.check(p)["digests"].split("/")[1]
        st.db.close()
    assert seen >= 3


# ---------- synthetic forward releases ----------

def test_a_semantics_bump_reads_old_campaigns_and_the_previous_release_then_refuses_to_write(tmp_path, monkeypatch):
    p = thawed(tmp_path, "w1_merchant")
    want = BY["w1_merchant"]["digests"]
    with monkeypatch.context() as m:                                      # release R+1: SEMANTICS 7, new rules hash
        m.setattr(project, "SEMANTICS", project.SEMANTICS + 1)
        m.setattr(project, "_RV", ["semantics-bump"])
        g = game(p)
        assert g.play("look around", "s7").kind == "turn"
        assert g.store.get_meta("written_by")["semantics"] == project.SEMANTICS
        assert compat.digest_check(g.store, want={int(k): v for k, v in want.items()})["differ"] == []
        g.store.db.close(); g.memory.db.close()
    before = {t: rows(p, t) for t in ("event", "chain_row", "scene", "usage")}
    g = game(p)                                                           # back to release R: read-only, never corrupt
    assert g.store.newer and g.play("go to the market", "s6").kind == "error"
    assert {t: rows(p, t) for t in before} == before
    assert compat.check(p)["status"] == "read-only"


def test_a_new_hashed_rules_release_ignores_old_checkpoints_and_reproduces_the_digests(tmp_path, monkeypatch):
    p = thawed(tmp_path, "r7_long")
    old_rv = json.loads(rows(p, "checkpoint")[0][1])["rules_version"]
    monkeypatch.setattr(project, "_RV", ["new-rules-file"])
    g = game(p)
    assert g.store.compat is None and g.health()["ok"]
    g.play("look around", "nr")
    g.store.put_checkpoint(g.state, 3, 8)
    rvs = {rv for (rv,) in g.store.db.execute("SELECT rules_version FROM history_digest")}
    assert old_rv in rvs and "new-rules-file" in rvs                     # both releases' digests are kept
    assert compat.check(p)["status"] == "ok"


def _step3(monkeypatch, stmts):
    monkeypatch.setattr(S, "MIGRATIONS", {**S.MIGRATIONS, 3: ("synthetic: a new table and a backfill", stmts)})
    monkeypatch.setattr(S, "SCHEMA_VERSION", 3)


STEP3 = ["CREATE TABLE IF NOT EXISTS turn_words(turn INTEGER PRIMARY KEY, words INTEGER)",
         "INSERT OR IGNORE INTO turn_words SELECT turn, json_extract(meta, '$.words') FROM scene"]


@pytest.mark.parametrize("at", [0, 1, 2])
def test_a_schema_step_that_fails_anywhere_leaves_schema_2_and_the_previous_release_writes_on(tmp_path, monkeypatch, at):
    """XC-2 rollback: a failed step 3 leaves the campaign at schema 2 with identical data; the verified backup made
    before it restores; the previous release (schema 2) opens it writable and plays."""
    p = thawed(tmp_path, "g12_social")
    S.Store(p).db.close()                                                 # today: schema 2
    before = {t: rows(p, t) for t in ("event", "chain_row", "scene", "usage", "request", "ledger_digest")}
    _step3(monkeypatch, STEP3)

    def fault(step, i, db):
        if step == 3 and i == at:
            raise sqlite3.OperationalError("injected")
    monkeypatch.setattr(S, "_MIGRATION_FAULT", fault)
    st = S.Store(p)
    assert st.schema_version == 2 and st.migration and not st._has_table("turn_words")
    assert st.get_meta("written_by")["schema_version"] == 2
    assert {t: rows(p, t) for t in before} == before
    st.db.close()
    r = str(tmp_path / "rolled.db")
    assert S.Store.restore(p + ".schema2.bak", r)["ok"]                   # the verified pre-migration backup
    monkeypatch.setattr(S, "SCHEMA_VERSION", 2)
    monkeypatch.setattr(S, "_MIGRATION_FAULT", None)
    g = game(r)
    assert not g.store.newer and g.play("look around", "prev").kind == "turn" and g.health()["ok"]


def test_a_completed_schema_step_is_read_only_for_the_previous_release(tmp_path, monkeypatch):
    p = thawed(tmp_path, "g12_social")
    with monkeypatch.context() as m:
        _step3(m, STEP3)
        g = game(p)
        assert g.store.schema_version == 3 and rows(p, "turn_words")
        g.play("look around", "s3")
        g.store.db.close(); g.memory.db.close()
    g = game(p)                                                           # the release before step 3
    assert g.store.newer and g.play("look around", "s2").kind == "error"
    assert compat.check(p)["status"] == "read-only"


def test_a_release_that_rejects_an_old_event_is_bridged_by_a_checkpoint_and_reported(tmp_path, monkeypatch):
    """A documented `bridged`: the frozen campaign holds its release's checkpoint, which bridges history the new rules
    reject; it plays on and backs up with that checkpoint. A frozen campaign without one is `blocked` and fails the gate."""
    p = thawed(tmp_path, "r7_long")
    cp = rows(p, "checkpoint")[0][0]
    monkeypatch.setattr(project, "_RV", ["rejects-seq-3"])
    real = project._apply_inplace
    monkeypatch.setattr(project, "_apply_inplace", lambda s, ev: (_ for _ in ()).throw(project.ProjectError("now_forbidden", "x"))
                        if ev["seq"] == 3 and ev["turn"] == 0 else real(s, ev))
    c = compat.check(p)
    assert c["status"] == "bridged" and c["failed_seq"] == 3 and c["from_checkpoint"] == cp
    g = game(p)
    assert g.store.compat and g.play("look around", "br").kind == "turn"
    v = g.store.backup(str(tmp_path / "b.bak"))
    assert v["ok"] and v["bridged"] and v["checkpoints_kept"] == 1
    q = thawed(tmp_path, "r7_wanderer")                                   # negative control: nothing bridges it
    assert compat.check(q)["status"] == "blocked" and compat.main([q]) == 1


def test_a_silent_reinterpretation_is_caught_by_the_historical_digests(tmp_path, monkeypatch):
    """Mutation evidence: a release that changes how past `move` events project without a stamp branch replays fine,
    but no longer reproduces the digests the release that wrote them recorded."""
    p = thawed(tmp_path, "r5_wanderer")
    real = project._apply_inplace

    def reinterpret(s, ev):
        s = real(s, ev)
        if ev["kind"] == "move":
            s["moves_tired"] = s.get("moves_tired", 0) + 1               # a quiet rule change: travel now tires
        return s
    monkeypatch.setattr(project, "_apply_inplace", reinterpret)
    st = S.Store(p, readonly=True)
    dig = compat.digest_check(st, want={int(k): v for k, v in BY["r5_wanderer"]["digests"].items()})
    assert dig["differ"]
    st.db.close()
    st = S.Store(p)                                                       # the reinterpreting release writes a checkpoint
    st.put_checkpoint(project.replay(st.events()), 3, 0)
    st.db.close()
    monkeypatch.setattr(project, "_apply_inplace", real)
    assert compat.check(p)["status"] == "blocked"                          # and the honest release catches that one


def test_a_narration_change_keeps_canon_and_history(tmp_path, monkeypatch):
    """A prompt or narrator change: a new presentation version and a different narrator write the new scenes; the old
    scenes, the chain and every historical digest are unchanged; /renarrate of an old scene adds a revision only."""
    p = thawed(tmp_path, "d7_social")
    old_text = rows(p, "scene")
    monkeypatch.setattr(N, "presentation_version", lambda: "pv-next")
    other = llm.ScriptedProvider(lambda req: N.scripted_narrator(req).replace("You ", "You, quietly, ", 1))
    g = game(p, other)
    r = g.play("look around", "pn")
    assert r.kind == "turn"
    assert g.store.scene(g.store.last_turn())["meta"]["presentation_version"] == "pv-next"
    rv = g.play("/renarrate", "rn")
    assert rv.kind in ("command", "turn", "limit")
    assert [x[:3] for x in rows(p, "scene")[:len(old_text)]] == [x[:3] for x in old_text]
    assert compat.digest_check(g.store, want={int(k): v for k, v in BY["d7_social"]["digests"].items()})["differ"] == []
    assert g.store.verify()["ok"]


def test_a_commit_killed_on_an_upgraded_campaign_recovers(tmp_path):
    """XC-2 for commits: the process dies inside a turn's transaction on a migrated old campaign; the reopened campaign
    is at the old head, verifies, and the same request then commits exactly once."""
    p = thawed(tmp_path, "r6_merchant")
    g = game(p)
    head = g.store.head()
    g.store.db.close(); g.memory.db.close()
    code = textwrap.dedent(f"""
        import os, sys
        sys.path.insert(0, {str(ROOT)!r})
        from runtime import chain, llm, narration as N, security as SEC, turn
        from runtime.tests.test_p01_narration import NOW
        SEC.rate_ok = lambda *a, **k: True
        real = chain.turn_hash
        def die(*a, **k):
            real(*a, **k)
            os._exit(5)                                    # inside BEGIN IMMEDIATE, after the event and scene rows
        chain.turn_hash = die
        g = turn.Game.open({p!r}, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
        g.play("go to the market", "killed")
    """)
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert r.returncode == 5, r.stderr
    g = game(p)
    assert g.store.head() == head and g.store.verify()["ok"]
    t = g.store.last_turn()
    assert g.play("go to the market", "killed").kind == "turn" and g.store.last_turn() == t + 1
    assert g.play("go to the market", "killed").replayed and g.store.last_turn() == t + 1


# ---------- the multi-release ladder (heavy: one git worktree per release) ----------

@pytest.mark.skipif(os.environ.get("ISEKAI_HEAVY") != "1", reason="heavy: set ISEKAI_HEAVY=1 (one git worktree per release)")
def test_the_ladder_across_real_releases(tmp_path):
    rels = [r for r in RL.RELEASES if r[0] in ("p30", "r6", "r7", "w1")]
    rep = RL.ladder(rels, tmp_path, play=2)
    for f in rep["forward"]:
        assert all(s["rc"] == 0 for s in f["steps"]) and f["final"] in ("ok", "bridged"), f
    back = {b["release"]: b for b in rep["backward"]}
    assert back["p30"]["rc"] and back["p30"]["wrote_history"] == []          # too old to open it: fails before writing
    assert back["r6"]["refused"] and back["r6"]["wrote_history"] == []       # lower SEMANTICS: read-only (NewerCampaign)
    # Same SEMANTICS, before D7 and before the schema guard: it appends chain-version-1 rows to a D7 campaign. That cannot
    # be fixed in a shipped release; today's verify catches it (never silent), and the schema stamp now guards later rollbacks.
    assert back["r7"]["wrote_history"] and not back["r7"]["verify_today"]
    assert any("authorisation ledger" in p for p in back["r7"]["problems"])
    assert back["w1"]["verify_today"] and back["w1"]["canary_today"] == "ok"   # same chain format: a clean rollback
    for b in rep["backward"]:
        assert b["canary_today"] != "blocked", b
