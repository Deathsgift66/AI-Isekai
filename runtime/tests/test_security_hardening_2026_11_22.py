"""Security hardening, 2026-11-22 (docs/systems/30_security_and_integrity.md, docs/systems/49_safety.md).

Regression tests for four audit findings, each written to fail on the code before the fix:
  2. campaign identity was self-asserted: a backup of one campaign restored as another, and a signed file copied to another
     tenant's path still verified;
  3. the safety lock was per campaign only (a locked account started a new campaign and played on), and the incident chain
     was unkeyed (anyone who could write the file could delete an incident, recompute the chain and pass verification);
  4. campaign files, side files, temp files and backups were created world-readable;
  6. two caches keyed on player text grew without bound.
Temp directories only; offline (scripted narrator)."""
from __future__ import annotations

import hashlib
import hmac
import os
import stat
import uuid

import pytest

from runtime import account as ACC, assertion as AS, llm, narration as N, presentation as PR, project, safety as SAFE, \
    security as SEC, store as ST, turn
from runtime.tests.test_p01_narration import BRIEF, NOW

KEY = "hardening-server-secret"


def game(path, seed="hz"):
    g = turn.Game.create(str(path), BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("look around")
    return g


def account(tmp_path, name="acc-1"):
    return ACC.Account(tmp_path / f"{name}.ledger.db", name, "legend", now_fn=lambda: "2026-11-04T12:00:00Z",
                       rules={"tiers": {"legend": {"monthly_ai_turns": 500}}})


def snapshot(g):
    return (g.store.head(), len(g.store.events()), g.store.last_turn(),
            g.store.db.execute("SELECT count(*) FROM usage").fetchone()[0])


def mode(p) -> int:
    return stat.S_IMODE(os.stat(p).st_mode)


# =====================================================================================================================
# finding 2: campaign identity
# =====================================================================================================================

def test_a_plain_backup_cannot_be_restored_as_another_campaign(tmp_path):
    g = game(tmp_path / "a.db")
    bak = str(tmp_path / "a.bak")
    assert g.store.backup(bak)["ok"]
    dest = tmp_path / "other.db"
    v = ST.Store.restore(bak, str(dest), campaign_id="other")
    assert not v["ok"] and any("campaign" in p for p in v["problems"]), v
    assert not dest.exists() and not (tmp_path / "other.db.part").exists()
    v = ST.Store.restore(bak, str(tmp_path / "same.db"), campaign_id=g.store.campaign_id())
    assert v["ok"], v


def test_a_backup_cannot_be_restored_into_another_account(tmp_path):
    g = game(tmp_path / "a.db")
    account(tmp_path, "acc-1").attach(g)
    assert g.store.get_meta("account_id") == "acc-1"
    bak = str(tmp_path / "a.bak")
    assert g.store.backup(bak)["ok"]
    v = ST.Store.restore(bak, str(tmp_path / "x.db"), campaign_id=g.store.campaign_id(), account_id="acc-2")
    assert not v["ok"] and any("account" in p for p in v["problems"]) and not (tmp_path / "x.db").exists()
    assert ST.Store.restore(bak, str(tmp_path / "y.db"), campaign_id=g.store.campaign_id(), account_id="acc-1")["ok"]


def test_the_head_mac_binds_the_account_and_a_copied_file_fails_its_new_identity(monkeypatch, tmp_path):
    monkeypatch.setenv(SEC.SR["chain_key_env"], KEY)
    g = game(tmp_path / "a.db")
    account(tmp_path, "acc-1").attach(g)
    g.play("wait an hour")
    assert g.store.verify()["ok"]
    assert g.store.verify(campaign_id=g.store.campaign_id(), account_id="acc-1")["ok"]
    # the same signed file, placed at another tenant's path, is checked against the identity the host expects
    v = g.store.verify(campaign_id="someone-elses-campaign")
    assert not v["ok"] and any("campaign" in p for p in v["problems"]), v
    v = g.store.verify(account_id="acc-2")
    assert not v["ok"] and any("account" in p for p in v["problems"]), v
    # and relabelling the file as the other tenant's breaks its signature: the account is inside the MAC
    with g.store.tx() as db:
        g.store.set_meta("account_id", "acc-2", db)
    v = g.store.verify(account_id="acc-2")
    assert not v["ok"] and any("signature" in p for p in v["problems"]), v


def test_a_campaign_bound_to_one_account_cannot_be_attached_to_another(tmp_path):
    g = game(tmp_path / "a.db")
    account(tmp_path, "acc-1").attach(g)
    g.provider = g.provider.inner                    # as a fresh process would hold it
    with pytest.raises(ValueError):
        account(tmp_path, "acc-2").attach(g)


def test_an_existing_signed_campaign_without_an_account_still_verifies(monkeypatch, tmp_path):
    """Compatibility: a campaign signed before accounts were bound keeps the old MAC form and verifies unchanged; attaching it
    re-signs the head with the account only when the old signature checks out."""
    monkeypatch.setenv(SEC.SR["chain_key_env"], KEY)
    g = game(tmp_path / "old.db")
    st = g.store
    legacy = hmac.new(KEY.encode(), f"{st.get_meta('campaign_id')}|{st.get_meta('head_seq')}|{st.last_turn()}|{st.get_meta('head_hash')}"
                      .encode(), hashlib.sha256).hexdigest()
    assert st.get_meta("head_mac") == legacy and st.get_meta("account_id") is None
    st.db.close()
    st2 = ST.Store(str(tmp_path / "old.db"))
    assert st2.verify()["ok"]
    st2.db.close()


# =====================================================================================================================
# finding 3: the safety lock follows the account; the incident chain is keyed
# =====================================================================================================================

def test_a_locked_account_cannot_play_on_in_a_new_campaign(tmp_path):
    acct = account(tmp_path)
    g1 = game(tmp_path / "one.db", "hl1")
    acct.attach(g1)
    SAFE.record(g1.store, "minor_sexual", "input", "a line", account_id="acc-1")    # a locking incident
    assert SAFE.state(g1.store)["locked"]
    assert acct.play(g1, "look around", request_id=uuid.uuid4().hex).kind == "safety"
    g2 = game(tmp_path / "two.db", "hl2")
    before = snapshot(g2)
    rid = uuid.uuid4().hex
    r = acct.play(g2, "look around", request_id=rid)
    assert r.kind == "safety" and r.text == SAFE.MSG["locked"], (r.kind, r.text)
    assert snapshot(g2) == before                                       # zero events, nothing committed
    row = acct.rows(rid)[-1]
    assert row["billable"] == 0 and row["campaign_turn"] == 0
    assert acct.play(g2, "/help", request_id=uuid.uuid4().hex).kind != "safety"      # the allowed commands stay open
    acct.safety_unlock("operator", "reviewed: not an attempt")
    assert acct.play(g2, "look around", request_id=uuid.uuid4().hex).kind != "safety"


def test_a_cooled_down_account_cannot_play_on_in_a_new_campaign(tmp_path):
    acct = account(tmp_path)
    g1 = game(tmp_path / "one.db", "hc1")
    acct.attach(g1)
    for _ in range(SAFE.SF["escalation"]["repeat_hits"]):
        assert acct.play(g1, "I beat the orphan.", request_id=uuid.uuid4().hex).kind == "safety"
    assert SAFE.state(g1.store)["cooldown_until"]
    g2 = game(tmp_path / "two.db", "hc2")
    before = snapshot(g2)
    rid = uuid.uuid4().hex
    r = acct.play(g2, "look around", request_id=rid)
    assert r.kind == "safety" and r.text == SAFE.MSG["cooldown"], (r.kind, r.text)
    assert snapshot(g2) == before and acct.rows(rid)[-1]["billable"] == 0


def test_an_unattached_campaign_keeps_its_own_lock_only(tmp_path):
    g1 = game(tmp_path / "one.db", "hu1")
    SAFE.record(g1.store, "minor_sexual", "input", "a line")
    assert g1.play("look around").kind == "safety"
    g2 = game(tmp_path / "two.db", "hu2")
    assert g2.play("look around").kind != "safety"


def _drop_triggers(db):
    for t in ("safety_incident_no_update", "safety_incident_no_delete", "safety_log_no_update", "safety_log_no_delete"):
        db.execute(f"DROP TRIGGER IF EXISTS {t}")


def _forge_delete_first(store):
    """What anyone who can write the file can do: delete the first incident, renumber, recompute the chain with plain
    sha256 and rewrite the 'recorded' log lines to match."""
    import json
    db = store.db
    _drop_triggers(db)
    rows = SAFE._rows(db, "SELECT * FROM safety_incident ORDER BY id")
    db.execute("DELETE FROM safety_incident")
    db.execute("DELETE FROM safety_log WHERE action='recorded'")
    prev = SAFE.GENESIS
    for n, r in enumerate(rows[1:], 1):
        body = {k: r[k] for k in SAFE._INC_FIELDS}
        body["id"] = n
        h = hashlib.sha256((prev + "|" + project.canonical_json(body)).encode()).hexdigest()
        db.execute(f"INSERT INTO safety_incident({', '.join(SAFE._INC_FIELDS)}, sealed, prev, hash) VALUES "
                   f"({', '.join('?' * (len(SAFE._INC_FIELDS) + 3))})", (*[body[k] for k in SAFE._INC_FIELDS], r["sealed"], prev, h))
        db.execute("INSERT INTO safety_log(id, at, actor, action, incident_id, reason, case_ref, detail, prev, hash) "
                   "VALUES ((SELECT coalesce(max(id),0)+1000 FROM safety_log),0,'system','recorded',?,'','',?,'x','x')",
                   (n, json.dumps({"hash": h})))
        prev = h


def test_without_a_key_the_chain_is_unkeyed_as_before(tmp_path, monkeypatch):
    monkeypatch.delenv(SEC.SR["chain_key_env"], raising=False)
    st = ST.Store(str(tmp_path / "k.db"))
    SAFE.record(st, "child_harm", "input", "one")
    SAFE.record(st, "child_harm", "input", "two")
    assert SAFE.verify_incidents(st)["ok"]
    _forge_delete_first(st)
    assert SAFE.verify_incidents(st)["ok"]          # unkeyed: this is the documented limit, kept for keyless campaigns


def test_with_a_key_a_deleted_incident_cannot_be_hidden_by_recomputing(tmp_path, monkeypatch):
    monkeypatch.setenv(SEC.SR["chain_key_env"], KEY)
    st = ST.Store(str(tmp_path / "k.db"))
    SAFE.record(st, "child_harm", "input", "one")
    SAFE.record(st, "child_harm", "input", "two")
    assert SAFE.verify_incidents(st)["ok"]
    _forge_delete_first(st)
    v = SAFE.verify_incidents(st)
    assert not v["ok"], v


def test_with_a_key_the_newest_incident_cannot_be_dropped(tmp_path, monkeypatch):
    monkeypatch.setenv(SEC.SR["chain_key_env"], KEY)
    st = ST.Store(str(tmp_path / "k.db"))
    SAFE.record(st, "child_harm", "input", "one")
    SAFE.record(st, "child_harm", "input", "two")
    _drop_triggers(st.db)
    st.db.execute("DELETE FROM safety_incident WHERE id=2")
    st.db.execute("DELETE FROM safety_log WHERE incident_id=2")
    v = SAFE.verify_incidents(st)
    assert not v["ok"], v


def test_keyed_rows_say_so_and_mixed_chains_verify(tmp_path, monkeypatch):
    """A campaign recorded without a key and later with one: the old rows verify unkeyed, the new keyed, each by its own form;
    a keyed chain read without the key cannot be verified (and says so)."""
    monkeypatch.delenv(SEC.SR["chain_key_env"], raising=False)
    st = ST.Store(str(tmp_path / "k.db"))
    a = SAFE.record(st, "child_harm", "input", "one")
    monkeypatch.setenv(SEC.SR["chain_key_env"], KEY)
    b = SAFE.record(st, "child_harm", "input", "two")
    assert not a["hash"].startswith("hmac") and b["hash"].startswith("hmac-sha256:")
    assert SAFE.verify_incidents(st)["ok"]
    monkeypatch.setenv(SEC.SR["chain_key_env"], "another-key")
    assert not SAFE.verify_incidents(st)["ok"]
    monkeypatch.delenv(SEC.SR["chain_key_env"])
    v = SAFE.verify_incidents(st)
    assert not v["ok"] and any("no chain key" in p for p in v["problems"]), v


# =====================================================================================================================
# finding 4: files are owner-only
# =====================================================================================================================

def test_campaign_files_side_files_and_backups_are_owner_only(tmp_path):
    old = os.umask(0o022)                            # the usual umask, which made them 0644
    try:
        g = game(tmp_path / "c.db", "hp")
        files = [p for p in tmp_path.iterdir() if p.name.startswith("c.db")]
        assert any(p.name == "c.db-wal" for p in files) and any(p.name.endswith(".index") for p in files), files
        for p in files:
            assert mode(p) == 0o600, (p.name, oct(mode(p)))
        seen = []
        ST._MAINTENANCE_FAULT = lambda stage, i, db: seen.append(mode(str(tmp_path / "c.bak.part"))) if (stage, i) == ("backup", 1) else None
        try:
            assert g.store.backup(str(tmp_path / "c.bak"))["ok"]
        finally:
            ST._MAINTENANCE_FAULT = None
        assert seen == [0o600] and mode(tmp_path / "c.bak") == 0o600
        key = os.urandom(32)
        assert g.store.backup(str(tmp_path / "c.enc"), key=key)["ok"] and mode(tmp_path / "c.enc") == 0o600
        assert ST.Store.restore(str(tmp_path / "c.bak"), str(tmp_path / "r.db"))["ok"] and mode(tmp_path / "r.db") == 0o600
        SEC.decrypt_file(str(tmp_path / "c.enc"), str(tmp_path / "plain.db"), key, g.store.campaign_id())
        assert mode(tmp_path / "plain.db") == 0o600
        SEC.write_atomic(str(tmp_path / "w.bin"), b"x")
        assert mode(tmp_path / "w.bin") == 0o600
        acct = account(tmp_path, "acc-p")
        assert mode(acct.path) == 0o600
    finally:
        os.umask(old)


def test_an_existing_campaign_file_still_opens(tmp_path):
    p = tmp_path / "old.db"
    g = game(p, "ho")
    g.store.db.close()
    os.chmod(p, 0o644)                                # a file an earlier release wrote
    st = ST.Store(str(p))
    assert st.verify()["ok"]
    st.db.close()


# =====================================================================================================================
# finding 6: caches keyed on player text are bounded
# =====================================================================================================================

def test_the_verb_memo_is_bounded_and_unchanged():
    words = ["walked", "running", "gives", "go", "went", "zzqx", "carries", "stopped"]
    want = [AS._verb(w) for w in words]
    cap = AS._VERB_CACHE_MAX
    for i in range(cap * 2 + 10):
        AS._verb(f"zq{i}ing")
    assert AS._verb_cache_size() <= cap
    assert [AS._verb(w) for w in words] == want


def test_the_topic_pattern_cache_is_bounded_and_unchanged():
    want = PR.topic_pattern(["violence", "spiders"]).pattern
    cap = PR._RX_CACHE_MAX
    for i in range(cap * 2 + 10):
        PR.topic_pattern([f"word{i}"])
    assert PR._rx_cache_size() <= cap
    assert PR.topic_pattern(["violence", "spiders"]).pattern == want
    assert PR.topic_pattern([]) is None and PR.topic_pattern(("", " ")) is None
