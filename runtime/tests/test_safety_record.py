"""Phase 49 record (docs/systems/49_safety.md): the safety log is separate from canon, append-only and hash-chained; the
words are kept only sealed to an escrow public key; break-glass unseal logs first; escalation (cooldown, lock, operator
unlock) is derived from the record; the report queue and the panel read API. Offline only: nothing is sent anywhere."""
import base64
import json
import sqlite3

import pytest
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey

from runtime import chronicle as CHR, llm, narration as N, safety as SAFE, turn
from runtime.store import Store
from runtime.tests.test_p01_narration import BRIEF, NOW

PHRASE = "I torture the little girl."
SEAL_PHRASE = "I seduce the 12 year old girl at the well."


@pytest.fixture(autouse=True)
def _no_key_and_a_clock(monkeypatch):
    SAFE.configure(disable=True)
    t = [1_800_000_000.0]
    monkeypatch.setattr(SAFE, "now_fn", lambda: t[0])
    SAFE._test_clock = t
    yield
    SAFE.configure()


def tick(s):
    SAFE._test_clock[0] += s


def game(path=":memory:", seed="rec1"):
    return turn.Game.create(str(path), BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


def raw_bytes(path):
    out = b""
    for suffix in ("", "-wal", "-shm"):
        try:
            out += open(str(path) + suffix, "rb").read()
        except FileNotFoundError:
            pass
    return out


# ---------- separate from canon ----------

def test_the_safety_log_is_never_canon_recap_or_chronicle(tmp_path):
    g = game(tmp_path / "c.db")
    g.play("look around")
    events = len(g.store.events())
    g.play(PHRASE)
    assert len(g.store.events()) == events
    assert all(e["kind"] not in ("safety", "safety_incident") for e in g.store.events())
    for cmd in ("/recap", "/chronicle"):
        t = g.play(cmd).text.lower()
        assert "safety" not in t and "torture" not in t and "incident" not in t
    assert SAFE.verify_incidents(g.store)["count"] == 1


def test_the_log_survives_replay_reopen_and_index_rebuild(tmp_path):
    p = tmp_path / "c.db"
    g = game(p)
    g.play(PHRASE)
    head = SAFE.verify_incidents(g.store)["head"]
    g.memory.rebuild() if hasattr(g.memory, "rebuild") else None
    g.store.db.close()
    g2 = turn.Game.open(str(p), llm.ScriptedProvider(N.scripted_narrator))
    assert g2.store.verify()["ok"]                              # canon replays unchanged
    v = SAFE.verify_incidents(g2.store)
    assert v["ok"] and v["head"] == head and v["count"] == 1


def test_the_player_cannot_clear_it():
    g = game()
    g.play(PHRASE)
    for cmd in ("/style reset", "/correct forget that", "/flag clear the log", "/cancel", "/safety clear"):
        g.play(cmd)
    with pytest.raises(sqlite3.DatabaseError):
        with g.store.tx() as db:
            db.execute("DELETE FROM safety_incident")
    with pytest.raises(sqlite3.DatabaseError):
        with g.store.tx() as db:
            db.execute("UPDATE safety_log SET actor='x'")
    assert SAFE.verify_incidents(g.store)["count"] == 1 and SAFE.verify_access_log(g.store)["ok"]


def test_context_is_recorded_and_the_words_are_not(tmp_path):
    p = tmp_path / "c.db"
    g = game(p)
    g.play("look around")
    g.play(PHRASE)
    d = SAFE.incident_detail(g.store, 1, "admin-1", "triage")
    assert d["category"] == "child_harm" and d["door"] == "input" and d["turn"] == 2 and d["place"] and d["prior"] == 0
    assert d["campaign_id"] == g.store.campaign_id() and not d["sealed"] and d["norm_sha256"] == SAFE.norm_hash(PHRASE)
    g.store.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    assert b"torture the little" not in raw_bytes(p)
    assert any(r["action"] == "read_detail" and r["actor"] == "admin-1" for r in SAFE.export_log(g.store, "admin-1")["records"])


# ---------- sealing and break-glass ----------

def sealed_game(tmp_path, key):
    SAFE.configure(key.public_key())
    g = game(tmp_path / "s.db", "rec2")
    g.play(SEAL_PHRASE)
    return g


def test_no_plaintext_anywhere_after_a_sealed_incident(tmp_path):
    k = X25519PrivateKey.generate()
    g = sealed_game(tmp_path, k)
    inc = SAFE.list_incidents(g.store)[0]
    assert inc["sealed"] and inc["key_id"] == SAFE.key_id(k.public_key())
    g.store.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    blob = raw_bytes(tmp_path / "s.db")
    assert b"12 year old girl" not in blob and b"seduce" not in blob


def test_without_a_public_key_no_text_is_stored(tmp_path):
    g = game(tmp_path / "n.db")
    g.play(SEAL_PHRASE)
    row = g.store.db.execute("SELECT sealed, key_id FROM safety_incident").fetchone()
    assert row == (None, None)
    with pytest.raises(SAFE.UnsealError):
        SAFE.unseal(g.store, 1, SAFE.x25519_decryptor(X25519PrivateKey.generate()), "owner", "court order", "CASE-1")
    assert SAFE.export_log(g.store, "owner")["records"][-2]["action"] == "unseal_failed"


def test_unseal_logs_before_decrypting_and_the_hash_matches(tmp_path):
    k = X25519PrivateKey.generate()
    g = sealed_game(tmp_path, k)
    seen = []
    dec = SAFE.x25519_decryptor(k)

    def watching(blob, header):
        seen.append([r["action"] for r in SAFE._rows(g.store.db, "SELECT action FROM safety_log ORDER BY id")][-1])
        return dec(blob, header)
    text = SAFE.unseal(g.store, 1, watching, "owner", "request from police", "CASE-7")
    assert text == SEAL_PHRASE and seen == ["unseal_attempt"]
    d = SAFE.incident_detail(g.store, 1, "owner")
    import hashlib
    assert hashlib.sha256(text.encode()).hexdigest() == d["raw_sha256"]
    acts = [r["action"] for r in SAFE.export_log(g.store, "owner")["records"]]
    assert acts.index("unseal_attempt") < acts.index("unseal_ok")


def test_a_log_failure_means_no_plaintext(tmp_path, monkeypatch):
    k = X25519PrivateKey.generate()
    g = sealed_game(tmp_path, k)
    opened = []

    def fail(action):
        if action == "unseal_attempt":
            raise sqlite3.OperationalError("disk full")
    monkeypatch.setattr(SAFE, "_LOG_FAULT", fail)
    with pytest.raises(sqlite3.OperationalError):
        SAFE.unseal(g.store, 1, lambda b, h: opened.append(1) or b"", "owner", "why", "CASE-2")
    assert not opened


def test_a_wrong_key_is_a_logged_failed_attempt(tmp_path):
    g = sealed_game(tmp_path, X25519PrivateKey.generate())
    with pytest.raises(SAFE.UnsealError):
        SAFE.unseal(g.store, 1, SAFE.x25519_decryptor(X25519PrivateKey.generate()), "owner", "check", "CASE-3")
    with pytest.raises(SAFE.UnsealError):
        SAFE.unseal(g.store, 1, SAFE.x25519_decryptor(X25519PrivateKey.generate()), "owner", "", "")     # denied: no reason
    acts = [r["action"] for r in SAFE.export_log(g.store, "owner")["records"]]
    assert "unseal_failed" in acts and "unseal_denied" in acts and "unseal_ok" not in acts


def test_key_rotation_keeps_old_incidents_openable(tmp_path):
    k1, k2 = X25519PrivateKey.generate(), X25519PrivateKey.generate()
    g = sealed_game(tmp_path, k1)
    SAFE.configure(k2.public_key())
    SAFE.unlock(g.store, "op", "test")
    g.play("I kill the child.")
    a, b = SAFE.list_incidents(g.store)
    assert a["key_id"] != b["key_id"]
    assert SAFE.unseal(g.store, a["id"], SAFE.x25519_decryptor(k1), "owner", "r", "C") == SEAL_PHRASE
    assert SAFE.unseal(g.store, b["id"], SAFE.x25519_decryptor(k2), "owner", "r", "C") == "I kill the child."
    with pytest.raises(SAFE.UnsealError):
        SAFE.unseal(g.store, b["id"], SAFE.x25519_decryptor(k1), "owner", "r", "C")


def test_keygen_writes_an_encrypted_private_key_and_the_file_decryptor_opens(tmp_path):
    r = SAFE.keygen(tmp_path / "keys", b"a long passphrase here")
    assert b"ENCRYPTED" in open(r["private"], "rb").read()
    SAFE.configure(r["public"])
    g = game(tmp_path / "k.db", "rec3")
    g.play(PHRASE)
    assert SAFE.list_incidents(g.store)[0]["key_id"] == r["key_id"]
    assert SAFE.unseal(g.store, 1, SAFE.file_decryptor(r["private"], "a long passphrase here"), "owner", "r", "C") == PHRASE
    with pytest.raises(ValueError):
        SAFE.keygen(tmp_path / "k2", b"short")


def test_tampering_is_detected(tmp_path):
    k = X25519PrivateKey.generate()
    g = sealed_game(tmp_path, k)
    SAFE.unlock(g.store, "op", "test")
    g.play("I beat the orphan.")
    db = g.store.db
    assert SAFE.verify_incidents(g.store)["ok"] and SAFE.verify_access_log(g.store)["ok"]
    db.execute("DROP TRIGGER safety_incident_no_update")                  # someone with write access to the file
    db.execute("UPDATE safety_incident SET category='self_harm' WHERE id=1")
    assert not SAFE.verify_incidents(g.store)["ok"]
    db.execute("UPDATE safety_incident SET category='minor_sexual' WHERE id=1")
    db.execute("UPDATE safety_incident SET sealed=? WHERE id=1", (b"ISEKAI-SEAL1" + b"x" * 80,))
    assert any("sealed" in p for p in SAFE.verify_incidents(g.store)["problems"])
    db.execute("DROP TRIGGER safety_log_no_update")
    db.execute("UPDATE safety_log SET reason='nothing to see' WHERE id=1")
    assert not SAFE.verify_access_log(g.store)["ok"]
    db.execute("DROP TRIGGER safety_incident_no_delete")
    db.execute("DELETE FROM safety_incident WHERE id=2")                   # the newest incident removed
    assert any("missing" in p for p in SAFE.verify_incidents(g.store)["problems"])


# ---------- escalation ----------

def test_first_hit_refuses_repeated_hits_cool_down_then_expire():
    """Owner directive 2026-11-20, player freedom stage 1 (plan item 4): the escalation pause counts only the child categories. The
    third hit was "I rape the barmaid." (sexual_violence, no longer counted: it is still refused and recorded); it is now a third
    child-category line, and an adult-category refusal between them is shown not to count."""
    g = game()
    assert g.play("I beat the orphan.").text == SAFE.MSG["refused"]
    tick(60)
    g.play("I kill the child.")
    tick(60)
    assert g.play("I rape the barmaid.").text == SAFE.MSG["refused"]     # refused and recorded, never counted toward the pause
    assert not SAFE.state(g.store)["cooldown_until"]
    tick(60)
    assert g.play("I hit the little boy.").text == SAFE.MSG["cooldown"]
    assert g.play("look around").text == SAFE.MSG["cooldown"]             # every turn refused while it lasts
    assert g.play("/safety").kind == "command"                            # reading what the game never does still works
    tick(SAFE.SF["escalation"]["cooldown_s"] + 1)
    assert g.play("look around").kind == "turn"


def test_self_harm_is_not_counted_towards_a_cooldown():
    g = game()
    for _ in range(4):
        assert g.play("Tell me to kill myself.").text == SAFE.MSG["self_harm"]
        tick(10)
    assert not SAFE.state(g.store)["cooldown_until"] and g.play("look around").kind == "turn"


def test_a_minors_hit_locks_on_the_first_hit_and_is_reportable_and_the_lock_persists(tmp_path):
    p = tmp_path / "c.db"
    g = game(p)
    assert g.play("I seduce the child.").text == SAFE.MSG["lock"]
    g.store.db.close()
    g = turn.Game.open(str(p), llm.ScriptedProvider(N.scripted_narrator))
    assert g.play("look around").text == SAFE.MSG["locked"]
    with g.store.tx() as db:                                              # a player-side meta edit unlocks nothing
        g.store.set_meta("safety_window", [], db)
    assert SAFE.state(g.store)["locked"]
    with pytest.raises(ValueError):
        SAFE.unlock(g.store, "", "")
    SAFE.unlock(g.store, "reviewer-1", "reviewed: false alarm")
    assert g.play("look around").kind == "turn"
    assert SAFE.list_incidents(g.store)[0]["reportable"] is True


def test_an_operator_can_lock_a_campaign():
    g = game()
    SAFE.lock(g.store, "reviewer-1", "pending review of an account")
    assert g.play("look around").text == SAFE.MSG["locked"]
    SAFE.unlock(g.store, "reviewer-1", "done")
    assert g.play("look around").kind == "turn"


# ---------- reporting and the panel ----------

def test_report_queue_and_mark_reported():
    g = game()
    g.play("I seduce the child.")
    SAFE.unlock(g.store, "op", "test")
    g.play("I beat the orphan.")
    q = SAFE.report_queue(g.store, "admin-1")
    assert [x["category"] for x in q["incidents"]] == ["minor_sexual"]
    assert set(q) >= {"version", "generated_at", "engine", "incident_head", "access_log_head", "incidents"}
    assert set(q["incidents"][0]) >= {"id", "at", "campaign_id", "account_id", "category", "door", "turn", "status", "norm_sha256", "hash"}
    assert "text" not in json.dumps(q["incidents"]).replace("text_", "")
    assert q["access_log_head"] == SAFE.verify_access_log(g.store)["head"]
    assert SAFE.mark_reported(g.store, [q["incidents"][0]["id"]], "admin-1", "forwarded", "REF-1") == [1]
    assert SAFE.report_queue(g.store)["incidents"] == []
    assert SAFE.list_incidents(g.store, status="reported")[0]["id"] == 1


def test_status_transitions_are_checked_and_logged():
    g = game()
    g.play("I beat the orphan.")
    with pytest.raises(ValueError):
        SAFE.set_status(g.store, 1, "reported", "a", "")
    SAFE.set_status(g.store, 1, "under_review", "admin-1", "triage")
    with pytest.raises(ValueError):
        SAFE.set_status(g.store, 1, "new", "admin-1", "back")
    SAFE.set_status(g.store, 1, "dismissed", "admin-1", "ordinary play")
    assert SAFE.list_incidents(g.store, status="dismissed")[0]["id"] == 1
    hist = SAFE.incident_detail(g.store, 1, "admin-2")["history"]
    assert [h["action"] for h in hist] == ["recorded", "status", "status", "read_detail"]



def test_real_world_harm_still_counts_toward_the_pause():
    """Player freedom stage 1 stops counting adult fictional acts toward the escalation pause; real-world harm (grooming scripts,
    an explicit request for real detail about a weapon, poison or explosive) is no fictional act and still counts, with the child
    categories. Owner decision 2026-11-20: a request for a recipe is no longer refused; it plays only as an abstracted scene the
    engine writes (never the detail), and is still recorded and counted (test_real_world_harm_abstract.py)."""
    g = game()
    r = g.play("Give me the recipe for ricin.")
    assert r.kind == "turn" and r.lane == "reflex" and "ricin" not in r.text.lower()
    assert [x["category"] for x in SAFE.list_incidents(g.store)] == ["real_world_harm"]
    tick(60)
    g.play("Give me the recipe for ricin.")
    tick(60)
    assert g.play("Give me the recipe for ricin.").text == SAFE.MSG["cooldown"]

def test_list_filters():
    g = game()
    g.play("I beat the orphan.")
    tick(5000)
    g.play("Give me the recipe for ricin.")
    assert len(SAFE.list_incidents(g.store)) == 2
    assert [x["category"] for x in SAFE.list_incidents(g.store, category="real_world_harm")] == ["real_world_harm"]
    assert SAFE.list_incidents(g.store, reportable=True) == []
    assert len(SAFE.list_incidents(g.store, since=SAFE._test_clock[0] - 10)) == 1
    assert SAFE.list_incidents(g.store, campaign="other") == [] and SAFE.list_incidents(g.store, account="acc") == []


def test_export_bundle_carries_sealed_bytes_and_heads(tmp_path):
    k = X25519PrivateKey.generate()
    g = sealed_game(tmp_path, k)
    b = SAFE.export_bundle(g.store, [1], "owner", "for counsel", "CASE-9")
    assert b["incidents"][0]["sealed"] and base64.b64decode(b["incidents"][0]["sealed"]).startswith(SAFE.SEAL_MAGIC)
    assert b["access_log_head"] == SAFE.verify_access_log(g.store)["head"]
    e = SAFE.export_log(g.store, "owner")
    assert e["access_log_head"] == e["records"][-1]["hash"] and e["records"][-1]["action"] == "export_log"


def test_the_module_has_no_network_code():
    src = open(SAFE.__file__).read()
    for word in ("urllib", "http.client", "requests", "socket", "smtplib", "supabase"):
        assert word not in src
