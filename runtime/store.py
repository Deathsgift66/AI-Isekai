"""Authoritative campaign store (00_architecture.md section 1).

One SQLite database per campaign holds the canonical event log, committed scenes, the per-turn hash chain,
the request ledger, the usage ledger and static world records (region map, claims, sociolect, config).
Everything else (projection, index) is derived and rebuilt from here.

A turn commits in one `BEGIN IMMEDIATE` transaction: events, scene, chain row, usage rows, the billing meter and
the request row move to `committed` together (so do a /correct, a /renarrate and their request rows), guarded by a compare-and-swap on the head sequence. A crash before COMMIT
leaves nothing but a `received` request row; a crash after COMMIT is recovered by returning the stored
result for the same request id.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from . import chain, project
from . import security as _SEC
from . import supersede as SUP
from .ledger import text_bytes

SCHEMA_VERSION = 2                                   # the newest step of MIGRATIONS (world_genesis_v1.2.md section 20.8)
DDL = """
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS world(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS event(seq INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE, turn INTEGER NOT NULL, body TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS event_turn ON event(turn);
CREATE INDEX IF NOT EXISTS event_utt ON event(json_extract(body, '$.payload.speaker'), json_extract(body, '$.payload.listener'))
  WHERE json_extract(body, '$.kind') = 'utterance';
CREATE TABLE IF NOT EXISTS scene(turn INTEGER PRIMARY KEY, request_id TEXT, text TEXT NOT NULL, segments TEXT NOT NULL,
  meta TEXT NOT NULL, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS scene_revision(turn INTEGER, rev INTEGER, text TEXT NOT NULL, segments TEXT NOT NULL, meta TEXT NOT NULL,
  created_at REAL NOT NULL, PRIMARY KEY(turn, rev));
CREATE TABLE IF NOT EXISTS scene_hook(key TEXT, turn INTEGER, PRIMARY KEY(key, turn)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS perceiver(seq INTEGER, entity_id TEXT, mode TEXT NOT NULL, PRIMARY KEY(seq, entity_id)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS checkpoint(seq INTEGER PRIMARY KEY, header TEXT NOT NULL, body BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS chain_row(turn INTEGER PRIMARY KEY, prev TEXT NOT NULL, hash TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS ledger_digest(turn INTEGER PRIMARY KEY, digest TEXT NOT NULL, n INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS request(request_id TEXT PRIMARY KEY, payload_hash TEXT NOT NULL, state TEXT NOT NULL,
  base_seq INTEGER, turn INTEGER, response TEXT, reason TEXT, started_at REAL NOT NULL, finished_at REAL);
CREATE INDEX IF NOT EXISTS request_started ON request(started_at);
CREATE TABLE IF NOT EXISTS request_record(request_id TEXT NOT NULL, kind TEXT NOT NULL, ord INTEGER NOT NULL, key TEXT NOT NULL,
  body TEXT, calls INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL, PRIMARY KEY(request_id, kind, ord)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS request_receipt(request_id TEXT PRIMARY KEY, turn INTEGER NOT NULL, first_seq INTEGER NOT NULL,
  n_events INTEGER NOT NULL, batch_digest TEXT NOT NULL, head_hash TEXT NOT NULL, created_at REAL NOT NULL) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS usage(id INTEGER PRIMARY KEY AUTOINCREMENT, turn INTEGER, request_id TEXT, purpose TEXT NOT NULL,
  model TEXT NOT NULL, input_tokens INTEGER, cache_read_tokens INTEGER, cache_write_tokens INTEGER, output_tokens INTEGER,
  cost_usd REAL, latency_ms INTEGER, outcome TEXT);
"""
ABANDON_AFTER_S = 120

# Schema migrations (G8, section 20.8 item 1). Step n takes a campaign from schema n-1 to n. Each step is a list of SQL
# statements run in ONE transaction, after a verified backup of the campaign, and `written_by.schema_version` is stamped in
# that same transaction: a failed or interrupted step leaves the campaign at n-1, never between. Steps are idempotent (a
# release without the stamp check may lower the stamp; the step then runs again harmlessly). Tables a step adds are not in
# DDL, so a campaign that has not migrated does not have them, and readers check (`_has_table`).
MIGRATIONS: dict[int, tuple[str, list[str]]] = {
    2: ("storage v2: meta archive (C1), compacted responses (C2), historical projection digests", [
        "CREATE TABLE IF NOT EXISTS meta_archive(block INTEGER PRIMARY KEY, first_turn INTEGER NOT NULL, last_turn INTEGER NOT NULL,"
        " n INTEGER NOT NULL, sha256 TEXT NOT NULL, body BLOB NOT NULL)",
        "CREATE TABLE IF NOT EXISTS history_digest(seq INTEGER PRIMARY KEY, turn INTEGER, state_hash TEXT NOT NULL,"
        " rules_version TEXT, semantics INTEGER)",
        # the digests the earlier release already computed: each surviving checkpoint's header hashes its state
        "INSERT OR IGNORE INTO history_digest SELECT seq, json_extract(header, '$.last_turn'), json_extract(header, '$.state_hash'),"
        " json_extract(header, '$.rules_version'), (SELECT json_extract(value, '$.semantics') FROM meta WHERE key='written_by')"
        " FROM checkpoint WHERE json_extract(header, '$.state_hash') IS NOT NULL",
    ]),
}
_MIGRATION_FAULT = None          # test hook: called (step, statement index, db) before each statement and before the stamp
_MAINTENANCE_FAULT = None        # test hook: called (stage, index, db) inside compactions and backups
UNGUARDED_COMMIT_OK = False      # TEST-ONLY switch: set True (runtime/tests/conftest.py) to let a bare Store commit with no guard or approval
_COMMIT_FAULT = None             # test hook: called ("event", seq, db) after each event row of a commit, inside its transaction

# Storage maintenance (storage_budget_v1.md stages S1 and S2). It touches presentation, diagnostic and derived data only:
# nothing here is hashed into the chain, read by replay or used by verification, and every compaction is checked to
# round-trip before it is committed. Not canon tunables (nothing replays them), so they live beside the code.
STORAGE = {
    "keep_meta_scenes": 256,         # C1 (R1, owner P2): the newest 256 scenes keep their full meta (widest reader: 200)
    "meta_archive_block": 1000,      # older full meta moves to meta_archive in blocks of 1,000 scenes
    "meta_archive_level": 19,
    # every key a reader uses beyond the recent windows (section 2.3): D7 evidence, hooks (codex), final_findings
    # (continuity.audit), kind (corrections filter), and the small summary keys reports read
    "meta_keys_kept": ("authority", "hooks", "final_findings", "kind", "lane", "path", "model", "cost_usd",
                       "presentation_version", "verb", "words", "scene_type"),
    "keep_response_turns": 256,      # C2 (R2): committed responses older than this many turns are rebuilt from the scene
    "compact_at_checkpoint": True,
    "blocks_per_checkpoint": 1,      # bounded work per checkpoint; an operator's maintain() catches up in one go
    "responses_per_checkpoint": 2000,
}
_RESPONSE_KEYS = ("kind", "text", "turn", "lane", "path", "cost_usd", "findings")    # TurnResult.to_dict order


class MigrationError(Exception):
    """A schema migration could not run (its backup did not verify, or a step failed). The campaign is unchanged."""


class CompatibilityError(Exception):
    """Stored history cannot be projected by this code and no checkpoint bridges it. The data is left untouched."""


class IncompleteCampaign(CompatibilityError):
    """The file holds no finished campaign: creation was interrupted before the seed turn was written (an older release
    wrote the campaign's meta and its seed in two steps), or the file is not a campaign at all. Nothing was played."""


class Conflict(Exception):
    """The campaign head moved since the turn started (another writer committed)."""


class DuplicateRequest(Exception):
    """Same request id reused with a different payload, or still in flight."""


class NewerCampaign(Exception):
    """The campaign was last written by code with a higher replay SEMANTICS than this code (a rollback). It opens and
    can be read, but this code may not append to it, since its projector would derive the new turns under older rules."""


def payload_hash(obj) -> str:
    return hashlib.sha256(text_bytes(project.canonical_json(obj))).hexdigest()   # total over any text, lone surrogates included


class Store:
    def __init__(self, path: str | Path = ":memory:", readonly: bool = False, force_write: bool = False):
        """`readonly` opens without any write (the release canary). Otherwise the open stamps `written_by` and backfills
        derived side tables. A campaign last written by a higher SEMANTICS opens, but commits raise NewerCampaign unless
        `force_write` (an operator's deliberate choice after a rollback)."""
        self.path = str(path)
        self.readonly = readonly
        if readonly and self.path != ":memory:":      # a read-only URI: no file is created, no table or pragma is written
            self.db = sqlite3.connect(f"{Path(self.path).resolve().as_uri()}?mode=ro", uri=True, isolation_level=None,
                                      check_same_thread=False)
            self.db.execute("PRAGMA busy_timeout=5000")
            self.db.execute("SELECT 1 FROM meta LIMIT 1")      # not a campaign (or unreadable): raises here
        else:
            created = _SEC.ensure_private(self.path)  # a new campaign file is owner-only (0600), and so are its WAL and SHM
            self.db = sqlite3.connect(self.path, isolation_level=None, check_same_thread=False)
            self.db.execute("PRAGMA journal_mode=WAL" if self.path != ":memory:" else "PRAGMA journal_mode=MEMORY")
            self.db.execute("PRAGMA synchronous=NORMAL")
            self.db.execute("PRAGMA busy_timeout=5000")
            self.db.executescript(DDL)
            if created:
                _SEC.private_side_files(self.path)
        self._commits = 0
        self._recent: dict = {}
        self.hiding: list[dict] = []                 # /review in flight: a supersession not yet committed, already out of sight
        self.opened_at = time.time()
        self.compat: dict | None = None              # set when state_at had to bridge history from an older checkpoint
        self.force_write = force_write
        self.commit_guard = None                     # phase 49: an invariant every commit is held to (set by the game), or None
        self.newer: dict | None = None               # set when a newer release wrote this campaign last
        self.schema_version = (self.get_meta("written_by") or {}).get("schema_version", 1)   # of the database, not the code
        self.migration: dict | None = None           # set when an open had to leave the campaign at an older schema
        self._archive_memo: tuple | None = None
        self.drift: dict | None = None               # set when this code's rules project recorded history differently
        self.chain_alert: str | None = None          # set when the stored history no longer matches its hash chain
        if not readonly:
            self._migrate()
            self._stamp_writer()
            self._backfill_hooks()
            self._check_history()

    @staticmethod
    def _newer_than_code(wb: dict | None) -> bool:
        return bool(wb) and (wb.get("semantics", 0) > project.SEMANTICS or wb.get("schema_version", 1) > SCHEMA_VERSION)

    def _stamp_writer(self) -> None:
        """Record which code writes this campaign: {semantics, schema_version} (the database's schema, which is the
        code's once the migrations ran). Never lowered: an older release that opens a campaign a newer one wrote (a higher
        SEMANTICS or a higher schema) leaves the stamp and refuses to commit (see NewerCampaign)."""
        mine = {"semantics": project.SEMANTICS, "schema_version": self.schema_version}
        have = self.get_meta("written_by")
        if self._newer_than_code(have):
            self.newer = have
            return
        if have == mine:                                 # the usual open: no write lock taken
            return
        with self.tx() as db:
            have = self.get_meta("written_by")
            if self._newer_than_code(have):
                self.newer = have
            elif have != mine:
                self.set_meta("written_by", mine, db)

    def _recorded_rules(self) -> str | None:
        """The rules_version the campaign was last written under: the newest history digest, else the newest checkpoint."""
        if self._has_table("history_digest"):
            row = self.db.execute("SELECT rules_version FROM history_digest ORDER BY seq DESC LIMIT 1").fetchone()
            if row and row[0]:
                return row[0]
        for (h,) in self.db.execute("SELECT header FROM checkpoint ORDER BY seq DESC"):
            rv = (self._header(h) or {}).get("rules_version")
            if rv:
                return rv
        return None

    def _check_history(self) -> None:
        """On open, notice what would otherwise change silently: stored history that no longer matches its hash chain (a
        checkpoint hides that from play), and rules edited since the campaign was last written so that recorded states now
        project differently (a replay under new numbers rewrites the world). Both are recorded as incidents once and kept
        on the store for the game to show; neither blocks opening (the event log stays the truth, nothing is rewritten)."""
        try:
            self.chain_alert = self.chain_check()
            alert = self.get_meta("chain_alert")
            if self.chain_alert and alert != self.chain_alert:
                self.add_incident(f"history no longer matches its hash chain: {self.chain_alert}", "store.open")
            if self.chain_alert != alert:
                with self.tx() as db:
                    self.set_meta("chain_alert", self.chain_alert, db)
            if self.newer:
                return
            rv = project.rules_version()
            known = self.get_meta("rules_drift")
            if isinstance(known, dict) and known.get("rules_version") == rv:        # checked under these rules already
                self.drift = known if known.get("differ") else None
                return
            last = self._recorded_rules()
            if last is None or last == rv or self.get_meta("head_seq", -1) < 0:
                return
            from . import compat                           # replay once under the new rules and compare the recorded digests
            rep = compat.digest_check(self)
            rec = {"rules_version": rv, "was": last, "checked": rep["checked"], "differ": len(rep["differ"]),
                   "first_seq": rep["differ"][0] if rep["differ"] else None}
            self.drift = rec if rec["differ"] else None
            with self.tx() as db:
                self.set_meta("rules_drift", rec, db)
            if rec["differ"]:
                self.add_incident(f"rules changed since this world was written: {rec['differ']} of {rec['checked']} recorded "
                                  f"states now project differently (first at event {rec['first_seq']})", "store.open")
        except Exception:                                  # noqa: BLE001 - a check must never stop a campaign opening
            pass

    @property
    def notices(self) -> list[str]:
        """One-line notices for the player: what this open found that the game cannot fix by itself."""
        out = []
        if self.drift:
            out.append(f"This world was written under different rules; {self.drift['differ']} recorded state(s) now project "
                       f"differently (first at event {self.drift['first_seq']}).")
        if self.chain_alert:
            out.append(f"This world's history no longer matches its record ({self.chain_alert}); play can continue, "
                       f"but it has been changed outside the game.")
        return out

    def _has_table(self, name: str) -> bool:
        return self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None

    def _migrate(self) -> None:
        """Bring the database to SCHEMA_VERSION, one step at a time (G8). A campaign with history is first backed up to
        `<db>.schema<n>.bak`, verified, and only then migrated; if the backup does not verify, the campaign is left at its
        schema (it still opens and plays: nothing at schema n-1 needs a later step) and `self.migration` says why. A
        campaign a newer release wrote is never migrated (it is read-only here)."""
        wb = self.get_meta("written_by")
        if self._newer_than_code(wb) or self.schema_version >= SCHEMA_VERSION:
            return
        has_history = self.get_meta("head_seq", -1) >= 0
        if has_history and self.path != ":memory:":
            bak = f"{self.path}.schema{self.schema_version}.bak"
            try:
                v = self.backup(bak)
            except Exception as e:                       # noqa: BLE001 - reported; the campaign stays as it is
                v = {"ok": False, "problems": [f"{type(e).__name__}: {e}"]}
            if not v.get("ok"):
                self.migration = {"from": self.schema_version, "to": SCHEMA_VERSION, "error": "backup did not verify",
                                  "problems": v.get("problems", [])[:5]}
                return
        for n in range(self.schema_version + 1, SCHEMA_VERSION + 1):
            try:
                self._migration_step(n)
            except sqlite3.Error as e:                   # rolled back: the campaign opens at the last complete step
                self.migration = {"from": self.schema_version, "to": SCHEMA_VERSION, "error": f"step {n}: {e}"[:300]}
                return

    def _migration_step(self, n: int) -> None:
        """One step in one transaction; the schema stamp is its last write."""
        _, stmts = MIGRATIONS[n]
        with self.tx() as db:
            for i, sql in enumerate(stmts):
                if _MIGRATION_FAULT:
                    _MIGRATION_FAULT(n, i, db)
                db.execute(sql)
            if _MIGRATION_FAULT:
                _MIGRATION_FAULT(n, len(stmts), db)
            have = self.get_meta("written_by") or {}
            self.set_meta("written_by", {"semantics": have.get("semantics", project.SEMANTICS), "schema_version": n}, db)
        self.schema_version = n

    def _check_writer(self) -> None:
        if self.newer and not self.force_write:
            raise NewerCampaign(f"this campaign was last written with replay semantics {self.newer.get('semantics')} and "
                                f"schema {self.newer.get('schema_version', 1)}, newer than this code's {project.SEMANTICS} and "
                                f"{SCHEMA_VERSION}: it is open read-only. Upgrade, or reopen with force_write=True to append "
                                f"under the older rules.")

    def _backfill_hooks(self) -> None:
        """Hook rows for scenes after the `scene_hook_covered` mark: turns committed by a release without the hook table
        (an old campaign, or a rollback) are indexed when a release with it opens the campaign again."""
        covered = self.get_meta("scene_hook_covered", -1)
        last = self.db.execute("SELECT max(turn) FROM scene").fetchone()[0]
        if last is None or last <= covered:
            return
        with self.tx() as db:
            db.execute("INSERT OR IGNORE INTO scene_hook SELECT json_extract(h.value, '$.key'), s.turn "
                       "FROM scene s, json_each(s.meta, '$.hooks') h WHERE s.turn > ? AND json_extract(h.value, '$.key') IS NOT NULL",
                       (covered,))
            self.set_meta("scene_hook_covered", last, db)

    def add_incident(self, error: str, where: str = "", request_id: str | None = None, keep: int = 200) -> None:
        """Keep an operator-facing incident (meta `incidents`, newest last)."""
        with self.tx() as db:
            inc = self.get_meta("incidents", [])
            inc.append({"at": time.time(), "request_id": request_id, "error": error[:300], "where": where})
            self.set_meta("incidents", inc[-keep:], db)

    # ---------- transactions ----------

    @contextmanager
    def tx(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield self.db
            self.db.execute("COMMIT")
        except BaseException:
            try:
                self.db.execute("ROLLBACK")
            except sqlite3.OperationalError:
                pass
            raise

    # ---------- meta and world records ----------

    _CORE_META = ("head_seq", "head_hash", "pc_id", "campaign_id")

    def get_meta(self, key, default=None):
        """A meta row. An unreadable row (invalid JSON, a wrong shape) is the default for presentation and diagnostic keys;
        for the keys the chain and the campaign's identity rest on it is a clear CompatibilityError, not a traceback."""
        row = self.db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        if not row:
            return default
        try:
            v = json.loads(row[0])
        except (ValueError, TypeError):
            if key in self._CORE_META:
                raise CompatibilityError(f"campaign metadata '{key}' is unreadable; the event log is intact but this "
                                         f"record needs repair. Nothing was changed.") from None
            return default
        if key == "written_by" and not isinstance(v, dict):
            return default
        return v

    def set_meta(self, key, value, db=None):
        (db or self.db).execute("INSERT OR REPLACE INTO meta VALUES (?,?)", (key, json.dumps(value)))

    def get_world(self, key, default=None):
        row = self.db.execute("SELECT value FROM world WHERE key=?", (key,)).fetchone()
        if not row:
            return default
        try:
            v = json.loads(row[0])
        except (ValueError, TypeError):
            if key == "region":
                raise CompatibilityError("campaign record 'region' is unreadable; the event log is intact. Nothing was changed.") from None
            return default
        if key in ("brief", "config", "world") and not isinstance(v, dict):
            return default
        return v

    def set_world(self, key, value, db=None):
        (db or self.db).execute("INSERT OR REPLACE INTO world VALUES (?,?)", (key, project.canonical_json(value)))

    # ---------- backup (phase 28) ----------

    def backup(self, dest: str, key: bytes | None = None, checkpoints: str = "needed") -> dict:
        """An online, consistent copy of the campaign (SQLite backup API), verified before it is trusted. With
        `key` (32 bytes) the copy is AES-256-GCM encrypted in memory and bound to this campaign's id: no plaintext
        copy ever touches disk. `dest` is written atomically, and only if the copy verifies. Memory (PER-11): the
        image is written to `dest.part` before the replay that verifies it, so only the copy under verification is held
        while the campaign replays (it was three copies at once).

        Checkpoints are derived (a replay rebuilds them), so by default (R5, storage S1) the image keeps only those the
        restored campaign needs to open: none when its history replays under the current rules; when it does not (a
        bridged campaign), the checkpoint `bridge` uses. The first try drops them all; if that image does not verify and
        the campaign had checkpoints, the second keeps the bridging one. `checkpoints="all"` keeps every one. Every other
        table must be identical in the image (`core_digest`), or nothing is written."""
        from . import security as SEC
        cid = self.campaign_id()
        tries = ["all"] if checkpoints == "all" else ["none", "bridge"]
        v = {"ok": False, "problems": ["no image"]}
        for attempt in tries:
            img = Store(":memory:")
            try:
                self.db.backup(img.db)
                img.schema_version = (img.get_meta("written_by") or {}).get("schema_version", 1)
                had = img.db.execute("SELECT count(*) FROM checkpoint").fetchone()[0]
                core = img.core_digest()
                if attempt != "all":
                    b = img.bridge() if attempt == "bridge" else None
                    if attempt == "bridge" and not b:    # nothing bridges: the campaign could not open from any image
                        break
                    keep = [b[0]] if b else []
                    with img.tx() as db:
                        db.execute("DELETE FROM checkpoint WHERE seq != ?" if keep else "DELETE FROM checkpoint", keep)
                img.db.execute("VACUUM")                 # the image carries no free pages
                if _MAINTENANCE_FAULT:
                    _MAINTENANCE_FAULT("backup", 0, img.db)
                if img.core_digest() != core:            # only derived checkpoints may differ
                    raise RuntimeError("backup image lost data while dropping checkpoints")
                kept = img.db.execute("SELECT count(*) FROM checkpoint").fetchone()[0]
                data = bytearray(img.db.serialize())
            finally:
                img.db.close()
            data[18:20] = b"\x01\x01"                          # header write/read version: rollback journal, not WAL
            out = SEC.encrypt_bytes(data, key, cid) if key else data          # (a WAL-mode image cannot be opened from memory)
            del data
            v = self._write_verified(dest, out, key, cid, core)
            del out
            v.update(checkpoints_kept=kept, checkpoints_dropped=had - kept)
            if v["ok"] or not had or attempt == "all":
                break
        return v

    def _write_verified(self, dest: str, out: bytes, key, cid: str, core: dict | None = None) -> dict:
        """Write `out` to `dest.part`, prove those bytes restore (decrypt, verify the chain, MAC and replay, and when
        `core` is given, every table but the checkpoints equal to it), then rename it to `dest`. Nothing is left behind
        when the proof fails."""
        from . import security as SEC
        part = f"{dest}.part"
        with _SEC.open_private(part) as f:                  # the bytes that will become `dest` (ciphertext when keyed), owner-only
            f.write(out)
            f.flush()
            os.fsync(f.fileno())
        v = {"ok": False}
        try:
            check = Store(":memory:")
            try:
                check.db.deserialize(SEC.decrypt_bytes(out, key, cid) if key else out)   # prove the written bytes restore
                if _MAINTENANCE_FAULT:
                    _MAINTENANCE_FAULT("backup", 1, check.db)
                v = check.verify(allow_bridge=True)       # a bridged campaign backs up: chain and MAC checked, replay via its checkpoint
                if core is not None and check.core_digest() != core:
                    v = dict(v, ok=False, problems=v["problems"] + ["backup image differs from the campaign"])
                v["bytes"] = len(out)
            finally:
                check.db.close()
        finally:
            if v["ok"]:
                os.replace(part, dest)
            elif os.path.exists(part):                  # an image that does not verify (or a failure) leaves nothing behind
                os.remove(part)
        return v

    @staticmethod
    def restore(src: str, dest: str, key: bytes | None = None, campaign_id: str = "", account_id: str = "") -> dict:
        """Restore a backup image to `dest` (a path that must not exist yet): decrypt it, prove it verifies, then write it
        atomically. A backup without checkpoints opens by replay and writes new ones as it plays.

        Identity (2026-11-22): `campaign_id` names the campaign being restored. The image's own campaign id must equal it
        (an encrypted image is also bound to it by its AEAD), and when `account_id` is given an image bound to an account must
        be bound to that one; otherwise nothing is written. With no `campaign_id` (an operator's bare restore) the check is
        skipped, as before."""
        from . import security as SEC
        if os.path.exists(dest):
            raise FileExistsError(dest)
        raw = Path(src).read_bytes()
        data = SEC.decrypt_bytes(raw, key, campaign_id) if key else raw
        check = Store(":memory:")
        try:
            check.db.deserialize(data)
            v = check.verify(allow_bridge=True, campaign_id=campaign_id or None, account_id=account_id or None)
        finally:
            check.db.close()
        if v["ok"]:
            part = f"{dest}.part"
            with SEC.open_private(part) as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            os.replace(part, dest)
        return v

    def core_digest(self) -> dict[str, str]:
        """sha256 per table of every row, checkpoints excluded (derived): what a backup, a migration or a compaction must
        keep. Compactions change `scene.meta` and `request.response` by design and are checked by their own round trips."""
        out = {}
        for (t,) in self.db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' "
                                    "AND name != 'checkpoint' ORDER BY name").fetchall():
            h = hashlib.sha256()
            ncol = len(self.db.execute(f"SELECT * FROM {t} LIMIT 0").description)
            for row in self.db.execute(f"SELECT * FROM {t} ORDER BY {', '.join(str(i + 1) for i in range(min(ncol, 2)))}"):
                h.update(repr(row).encode())
                h.update(b"\n")
            out[t] = h.hexdigest()
        return out

    def campaign_id(self) -> str:
        cid = self.get_meta("campaign_id")
        if cid is None:
            import uuid
            cid = uuid.uuid4().hex
            with self.tx() as db:
                self.set_meta("campaign_id", cid, db)
        return cid

    def account_id(self) -> str | None:
        """The account this campaign is bound to (meta `account_id`, set by `bind_account`), or None for an unbound one."""
        return self.get_meta("account_id")

    def bind_account(self, account_id: str) -> bool:
        """Bind this campaign to an account (2026-11-22): the account id is then inside the head MAC, and `verify` and
        `restore` can check it. Idempotent for the same account; a campaign bound to another account raises ValueError.
        An existing signed head is re-signed with the account only when its old signature checks out under the configured
        key: with no key, or a signature that does not verify, the campaign is left unbound (the MAC keeps its old form and
        `verify` reports what it finds), so binding can never launder a tampered head. True when the campaign is bound."""
        if self.readonly or not account_id:
            return False
        have = self.get_meta("account_id")
        if have is not None:
            if have != account_id:
                raise ValueError(f"campaign {self.get_meta('campaign_id')} belongs to account {have}")
            return True
        key = _SEC.chain_key()
        with self.tx() as db:
            have = self.get_meta("account_id")
            if have is not None:
                if have != account_id:
                    raise ValueError(f"campaign {self.get_meta('campaign_id')} belongs to account {have}")
                return True
            mac = self.get_meta("head_mac")
            if mac is not None:
                if not key:
                    return False
                cid, hh, hs = self.get_meta("campaign_id", ""), self.get_meta("head_hash", ""), self.get_meta("head_seq", -1)
                last = (db.execute("SELECT max(turn) FROM chain_row").fetchone()[0])
                last = -1 if last is None else last
                if not __import__("hmac").compare_digest(str(mac), _SEC.head_mac(cid, hh, hs, last, key)):
                    return False
                self.set_meta("head_mac", _SEC.head_mac(cid, hh, hs, last, key, account_id), db)
            if self.get_meta("campaign_id") is None:
                import uuid
                self.set_meta("campaign_id", uuid.uuid4().hex, db)
            self.set_meta("account_id", account_id, db)
        return True

    def head_anchor(self) -> dict:
        """What a host stores outside the database after each turn; `verify(anchor)` then also detects a
        rollback to an older, self-consistent copy (which a MAC alone cannot)."""
        return {"turn": self.last_turn(), "seq": self.head()[0], "mac": self.get_meta("head_mac")}

    # ---------- checkpoints (phase 27) ----------

    def put_checkpoint(self, state: dict, keep: int = 3, ladder: int = 0) -> dict:
        """Store a compressed snapshot of a committed state. The newest `keep` stay; of the older ones, made under the
        current rules, a sparse `ladder` stays too (see `_retained`); the rest are dropped."""
        from . import checkpoint as CP
        n, last = self.db.execute("SELECT count(*), max(turn) FROM chain_row").fetchone()
        head = (n, last, self.db.execute("SELECT hash FROM chain_row WHERE turn=?", (last,)).fetchone()[0]) if n else None
        header, comp = CP.encode(state, [], level=3, head=head)         # the head row, not the whole chain
        from . import security as SEC
        key = SEC.chain_key()
        if key:                                          # the server key vouches for the contents (see _trusted)
            header["mac"] = SEC.checkpoint_mac(self.campaign_id(), header, key)
        with self.tx() as db:
            if state["seq"] != self.get_meta("head_seq", -1):
                raise Conflict(f"checkpoint at seq {state['seq']} is not the committed head")
            db.execute("INSERT OR REPLACE INTO checkpoint VALUES (?,?,?)", (state["seq"], json.dumps(header), comp))
            if self._has_table("history_digest"):        # G8: the digest outlives the checkpoint (pruned below, or left out of a backup)
                db.execute("INSERT OR REPLACE INTO history_digest VALUES (?,?,?,?,?)",
                           (state["seq"], header.get("last_turn"), header["state_hash"], header.get("rules_version"), project.SEMANTICS))
            rows = [(cseq, (self._header(h) or {}).get("rules_version")) for cseq, h in db.execute("SELECT seq, header FROM checkpoint ORDER BY seq DESC")]
            stay = self._retained(rows, keep, ladder, state["seq"], header.get("rules_version"))
            db.executemany("DELETE FROM checkpoint WHERE seq=?", [(cseq,) for cseq, _ in rows if cseq not in stay])
        if STORAGE["compact_at_checkpoint"]:             # S1/S2 at checkpoint time, bounded, each in its own transaction
            try:
                self.maintain(blocks=STORAGE["blocks_per_checkpoint"], responses=STORAGE["responses_per_checkpoint"])
            except Exception as e:                       # noqa: BLE001 - presentation data only; the next checkpoint retries
                try:
                    self.add_incident(f"storage maintenance: {type(e).__name__}: {e}", "put_checkpoint")
                except Exception:                        # noqa: BLE001
                    pass
        return header

    @staticmethod
    def _retained(rows: list[tuple[int, str]], keep: int, ladder: int, head: int, rv: str) -> set[int]:
        """Which checkpoints stay: the newest `keep` (whatever rules made them: the bridge may need them), plus a ladder of
        at most `ladder` older ones made under the current rules `rv`: history is cut into `ladder` equal bands and the
        oldest checkpoint of each band stays. Any past seq then has a usable checkpoint at most about two bands
        (2/ladder of the history) below it, so `state_at` of an old seq (a return visit) replays a bounded share of
        history instead of all of it from genesis (PER-01). Rows are (seq, rules_version), newest first."""
        stay = {cseq for cseq, _ in rows[:keep]}
        if ladder > 0:
            width = max(1, (head + 1 + ladder - 1) // ladder)
            band: dict[int, int] = {}
            for cseq, crv in rows[keep:]:
                if crv == rv:
                    band[cseq // width] = cseq if cseq // width not in band else min(band[cseq // width], cseq)
            stay |= set(band.values())
        return stay

    def _trusted(self, header: dict) -> bool:
        """A checkpoint's contents are trusted only if the server key signed them, when a key is configured (an unsigned
        one, from before the key or with its MAC stripped, is rebuilt from history). With no key: as before."""
        from . import security as SEC
        return SEC.checkpoint_trusted(self.get_meta("campaign_id"), header, SEC.chain_key())

    def _reseal(self, untrusted: list[int], state: dict, target: int) -> None:
        """After checkpoints failed authentication: drop them and, when the rebuilt state is the head, store a freshly
        signed checkpoint, so the expensive replay happens once and not on every open. Best effort (a read-only open
        just replays)."""
        if not untrusted or self.readonly:
            return
        try:
            with self.tx() as db:
                db.executemany("DELETE FROM checkpoint WHERE seq=?", [(s,) for s in untrusted])
            if target == self.head()[0] and state.get("seq") == target:
                from . import scale as SCALE
                self.put_checkpoint(state, SCALE.SC["checkpoints_kept"], SCALE.SC.get("checkpoint_ladder", 0))
        except Exception:                                # noqa: BLE001 - the state is already correct; this only saves time
            pass

    # ---------- storage maintenance (storage_budget_v1.md stages S1 and S2) ----------

    def maintain(self, blocks: int | None = None, responses: int | None = None, now: float | None = None) -> dict:
        """Compact what is older than the recent windows: committed responses (C2), then scene meta into the block
        archive (C1), then the request retention. `blocks` / `responses` bound the work (None: everything due). Only a
        writable campaign at schema 2 or later is compacted, so an older release never meets data it cannot read
        without first meeting the schema stamp (NewerCampaign)."""
        if self.readonly or self.newer or self.schema_version < 2:
            return {"skipped": "read-only" if self.readonly or self.newer else f"schema {self.schema_version}"}
        out = {"responses": self.compact_responses(limit=responses), "blocks": self.compact_meta(limit=blocks)}
        with self.tx() as db:                            # request pruning: refused and failed rows (P2); see _prune_requests
            self._prune_requests(db, time.time() if now is None else now)
        return out

    # C2 (R2): a committed response is the scene again plus a few fields, so an old one keeps only what the scene cannot
    # give back. The request row (id, payload hash, state, turn) stays, so a late retry is still recognised and answered.

    def _response_base(self, turn: int, text: str, meta: dict) -> dict:
        """The TurnResult a played turn returned, as far as its scene can rebuild it."""
        return {"kind": "turn", "text": text, "turn": turn, "lane": meta.get("lane"), "path": meta.get("path"),
                "cost_usd": round(meta.get("cost_usd") or 0.0, 8),
                "findings": [f for f in meta.get("findings", []) if not (isinstance(f, dict) and f.get("severity") == "auto")]}

    @staticmethod
    def _apply_compact(c: dict, base: dict) -> dict:
        out = dict(base, text=base["text"] + c.get("ts", ""))
        out.update(c.get("o", {}))
        for k in c.get("x", []):
            out.pop(k, None)
        return out

    def _compact_one(self, turn: int, resp_text: str, scene_text: str, meta: dict) -> str | None:
        """The compacted form of one stored response, or None to keep it whole. Kept only if it expands back to the
        stored bytes exactly and is smaller."""
        try:
            orig = json.loads(resp_text)
        except (TypeError, ValueError):
            return None
        if not isinstance(orig, dict) or "c2" in orig:
            return None
        base = self._response_base(turn, scene_text, meta)
        c: dict = {"c2": 1, "turn": turn}
        t = orig.get("text")
        if isinstance(t, str) and t != scene_text and t.startswith(scene_text):
            c["ts"] = t[len(scene_text):]                # a notice appended to the scene (TURN_NOTICE)
        grown = dict(base, text=scene_text + c.get("ts", ""))
        o = {k: v for k, v in orig.items() if k not in grown or json.dumps(grown[k]) != json.dumps(v)}   # key order counts
        x = [k for k in grown if k not in orig]
        if o:
            c["o"] = o
        if x:
            c["x"] = x
        out = json.dumps(c)
        if json.dumps(self._apply_compact(c, base)) != resp_text or len(out) >= len(resp_text):
            return None
        return out

    def _expand_response(self, resp):
        """A stored response as it was committed (a compacted one is rebuilt from its scene and full meta)."""
        if not (isinstance(resp, dict) and resp.get("c2")):
            return resp
        row = self.db.execute("SELECT text, meta FROM scene WHERE turn=?", (resp["turn"],)).fetchone()
        return self._apply_compact(resp, self._response_base(resp["turn"], row[0], self._full_meta(resp["turn"], row[1])))

    def compact_responses(self, keep: int | None = None, limit: int | None = None) -> int:
        """C2: compact the committed responses of played turns older than `keep` turns, in one transaction."""
        keep = STORAGE["keep_response_turns"] if keep is None else keep
        upto = self.last_turn() - keep
        n = 0
        with self.tx() as db:
            mark = self.get_meta("responses_compacted_upto", -1)
            if upto <= mark:
                return 0
            rows = db.execute("SELECT s.turn, s.text, s.meta, r.request_id, r.response FROM scene s JOIN request r ON r.request_id = s.request_id "
                              "WHERE s.turn > ? AND s.turn <= ? AND r.state = 'committed' AND r.turn = s.turn AND r.response IS NOT NULL "
                              "ORDER BY s.turn" + (" LIMIT ?" if limit else ""), (mark, upto, limit) if limit else (mark, upto)).fetchall()
            for i, (t, text, meta, rid, resp) in enumerate(rows):
                if _MAINTENANCE_FAULT:
                    _MAINTENANCE_FAULT("c2", i, db)
                c = self._compact_one(t, resp, text, self._full_meta(t, meta))
                if c is not None:
                    db.execute("UPDATE request SET response=? WHERE request_id=?", (c, rid))
                    n += 1
            self.set_meta("responses_compacted_upto", rows[-1][0] if limit and len(rows) == limit else upto, db)
        return n

    # C1 (R1): full meta for the newest scenes; older scenes keep a slim row (the keys any reader uses at any age) and
    # their full meta moves, byte for byte, into zstd blocks. `scene`, `recent_scenes` and late retries read it back, so
    # every reader sees the meta it saw before.

    def _archived_upto(self) -> int:
        return self.get_meta("meta_archived_upto", -1)

    def _archive_rows(self, turn: int) -> dict[int, str] | None:
        """{turn: original meta text} of the archive block holding `turn` (the last block read is kept)."""
        m = self._archive_memo
        if m and m[0] <= turn <= m[1]:
            return m[2]
        if not self._has_table("meta_archive"):
            return None
        row = self.db.execute("SELECT first_turn, last_turn, sha256, body FROM meta_archive WHERE first_turn <= ? AND last_turn >= ?",
                              (turn, turn)).fetchone()
        if not row:
            return None
        import zstandard
        raw = zstandard.ZstdDecompressor().decompress(row[3])
        if hashlib.sha256(raw).hexdigest() != row[2]:
            raise ValueError(f"meta archive block {row[0]}-{row[1]} is corrupt")
        rows = {t: m for t, m in json.loads(raw)}
        self._archive_memo = (row[0], row[1], rows)
        return rows

    def _full_meta(self, turn: int, meta_text: str) -> dict:
        if turn <= self._archived_upto():
            rows = self._archive_rows(turn)
            if rows is not None and turn in rows:
                return json.loads(rows[turn])
        return json.loads(meta_text)

    @staticmethod
    def _slim(meta_text: str) -> str:
        d = json.loads(meta_text)
        return project.canonical_json({k: d[k] for k in STORAGE["meta_keys_kept"] if k in d})

    def compact_meta(self, keep: int | None = None, block: int | None = None, limit: int | None = None) -> int:
        """C1: archive whole blocks of scenes older than the newest `keep`, one transaction per block. Returns blocks done."""
        import zstandard
        keep = STORAGE["keep_meta_scenes"] if keep is None else keep
        size = STORAGE["meta_archive_block"] if block is None else block
        done = 0
        while limit is None or done < limit:
            last = self.db.execute("SELECT max(turn) FROM scene").fetchone()[0]
            upto = self.get_meta("meta_archived_upto", -1)
            lo, hi = upto + 1, upto + size
            if last is None or hi > last - keep:
                break
            with self.tx() as db:
                if self.get_meta("meta_archived_upto", -1) != upto:    # a peer archived it meanwhile
                    continue
                rows = db.execute("SELECT turn, meta FROM scene WHERE turn BETWEEN ? AND ? ORDER BY turn", (lo, hi)).fetchall()
                raw = json.dumps([list(r) for r in rows], separators=(",", ":"), ensure_ascii=False).encode()
                comp = zstandard.ZstdCompressor(level=STORAGE["meta_archive_level"]).compress(raw)
                if zstandard.ZstdDecompressor().decompress(comp) != raw or json.loads(raw) != [list(r) for r in rows]:
                    raise ValueError("meta archive round trip failed")     # nothing is changed
                db.execute("INSERT INTO meta_archive VALUES (?,?,?,?,?,?)",
                           (lo, lo, hi, len(rows), hashlib.sha256(raw).hexdigest(), comp))
                for i, (t, m) in enumerate(rows):
                    if _MAINTENANCE_FAULT:
                        _MAINTENANCE_FAULT("c1", i, db)
                    db.execute("UPDATE scene SET meta=? WHERE turn=?", (self._slim(m), t))
                self.set_meta("meta_archived_upto", hi, db)
            self._archive_memo = None
            self._recent = {}
            done += 1
        return done

    def verify_archive(self) -> list[str]:
        """Each archive block decompresses to its hash, holds the scenes it claims, and agrees with the slim rows on every
        kept key (so the D7 `authority` rows the chain covers are the archived ones)."""
        if not self._has_table("meta_archive"):
            return []
        import zstandard
        problems = []
        for first, last, n, sha, body in self.db.execute("SELECT first_turn, last_turn, n, sha256, body FROM meta_archive ORDER BY first_turn").fetchall():
            try:
                raw = zstandard.ZstdDecompressor().decompress(body)
            except zstandard.ZstdError:
                problems.append(f"meta archive {first}-{last} unreadable")
                continue
            if hashlib.sha256(raw).hexdigest() != sha:
                problems.append(f"meta archive {first}-{last} corrupt")
                continue
            rows = json.loads(raw)
            slim = dict(self.db.execute("SELECT turn, meta FROM scene WHERE turn BETWEEN ? AND ?", (first, last)).fetchall())
            if len(rows) != n or {t for t, _ in rows} != set(slim):
                problems.append(f"meta archive {first}-{last} does not match its scenes")
                continue
            if any(json.loads(self._slim(m)) != json.loads(slim[t]) for t, m in rows):
                problems.append(f"meta archive {first}-{last} disagrees with the slim scene rows")
        return problems

    def checkpoint_seq(self) -> int:
        row = self.db.execute("SELECT max(seq) FROM checkpoint").fetchone()
        return row[0] if row and row[0] is not None else -1

    def state_at(self, seq: int | None = None) -> dict:
        """The projected state at `seq` (default: head): the newest valid checkpoint at or before it, made under the
        current rules and agreeing with the stored chain, plus a replay of the events after it. Anything doubtful
        falls back to a full replay, so a bad checkpoint can cost time but never correctness."""
        from . import checkpoint as CP
        target = self.head()[0] if seq is None else seq
        rv = project.rules_version()
        untrusted = []                                   # checkpoints the server key does not vouch for: rebuilt, then dropped
        for cseq, header_s in self.db.execute("SELECT seq, header FROM checkpoint WHERE seq<=? ORDER BY seq DESC", (target,)).fetchall():
            header = self._header(header_s)
            if header is None:
                continue
            if header.get("rules_version") != rv or header.get("seq") != cseq \
                    or self._chain_hash(header.get("last_turn")) != header.get("chain_head"):
                continue
            if not self._trusted(header):
                untrusted.append(cseq)
                continue
            row = self.db.execute("SELECT body FROM checkpoint WHERE seq=?", (cseq,)).fetchone()   # only the one used is read
            try:
                state = CP.decode(header, row[0])
            except (ValueError, TypeError):              # unreadable, or pruned by a peer since the header was read
                continue
            tail = self.events(cseq + 1, target)
            if state.get("seq") != cseq or (tail and tail[0]["seq"] != cseq + 1):
                continue                                 # a row that disagrees with its own state is not trusted
            try:
                state = SUP.replay(tail, state)
            except project.ProjectError as e:
                if e.reason == "supersede_base":         # the checkpoint sits inside a superseded batch (/review): an older one
                    continue
                break                                    # a tail these rules reject: full replay, then the bridge
            except Exception:                            # noqa: BLE001 - a tail these rules reject: full replay, then the bridge
                break
            self._reseal(untrusted, state, target)
            return state
        try:
            state = SUP.replay(self.events(0, target))
            self._reseal(untrusted, state, target)
            return state
        except Exception as e:                       # history the current rules no longer accept: see below
            failure = e
        bridged = self.bridge(target)
        if bridged:
            cseq, rules, _, state = bridged
            self.compat = {"from_checkpoint": cseq, "checkpoint_rules": rules,
                           "failed_seq": getattr(failure, "seq", None), "failed_kind": getattr(failure, "event_kind", None),
                           "reason": str(failure)[:200]}
            return state
        err = CompatibilityError(f"history does not replay under the current rules at seq {getattr(failure, 'seq', '?')} "
                                 f"({getattr(failure, 'event_kind', '?')}): {failure}; no usable checkpoint. Nothing was changed.")
        err.seq, err.event_kind = getattr(failure, "seq", None), getattr(failure, "event_kind", None)
        raise err from failure

    def bridge(self, target: int | None = None):
        """Compatibility fallback for history the current rules no longer replay: the newest checkpoint that agrees with
        the chain, whatever rules made it, is the state as it was played, and play continues from it. Returns
        (checkpoint seq, its rules_version, its state, the state at `target`), or None if no checkpoint bridges."""
        from . import checkpoint as CP
        target = self.head()[0] if target is None else target
        for cseq, header_s in self.db.execute("SELECT seq, header FROM checkpoint WHERE seq<=? ORDER BY seq DESC", (target,)).fetchall():
            header = self._header(header_s)
            if header is None or self._chain_hash(header.get("last_turn")) != header.get("chain_head") or header.get("seq") != cseq \
                    or not self._trusted(header):        # the bridge trusts a checkpoint's state outright: it must be signed
                continue
            try:
                base = CP.decode(header, self.db.execute("SELECT body FROM checkpoint WHERE seq=?", (cseq,)).fetchone()[0])
                if base.get("seq") != cseq:
                    continue
                return cseq, header.get("rules_version"), base, SUP.replay(self.events(cseq + 1, target), base)
            except Exception:
                continue
        return None

    def anchor(self, seq: int) -> str | None:
        """The chain hash of the turn that holds event `seq` (GENESIS before any event; None if there is no such event): it
        pins the whole history up to that turn, so derived data stamped with it (the index) is known to come from this
        timeline and not from a copy that diverged (PER-03)."""
        if seq < 0:
            return chain.GENESIS
        row = self.db.execute("SELECT c.hash FROM event e JOIN chain_row c ON c.turn = e.turn WHERE e.seq = ?", (seq,)).fetchone()
        return row[0] if row else None

    def head(self) -> tuple[int, str]:
        return self.get_meta("head_seq", -1), self.get_meta("head_hash", chain.GENESIS)

    def last_turn(self) -> int:
        row = self.db.execute("SELECT max(turn) FROM chain_row").fetchone()
        return -1 if row[0] is None else row[0]

    # ---------- perceivers (Round 7, MEM7-10) ----------

    def put_perceivers(self, rows: list[tuple[int, str, str]]) -> None:
        """Stamp who perceived committed events, (seq, entity id, mode), as worked out from the state just after each one.
        The index derives character memory from these when it cannot replay history (a bridged rebuild), so what people
        saw before a rules change is never lost. Derived data kept beside the log: written once, never trusted over a
        replay, best effort (a read-only open writes nothing)."""
        if self.readonly or not rows:
            return
        try:
            with self.tx() as db:
                db.executemany("INSERT OR IGNORE INTO perceiver VALUES (?,?,?)", rows)
        except sqlite3.Error:
            pass

    def perceivers(self, upto: int | None = None) -> dict[int, dict[str, str]]:
        """seq -> {entity id: mode} for every stamped event at or before `upto` (default: all)."""
        out: dict[int, dict[str, str]] = {}
        q = "SELECT seq, entity_id, mode FROM perceiver" + (" WHERE seq<=?" if upto is not None else "")
        for seq, eid, mode in self.db.execute(q, (upto,) if upto is not None else ()):
            out.setdefault(seq, {})[eid] = mode
        return out

    # ---------- superseded turns (/review, docs/systems/65_review.md) ----------

    def superseded(self) -> list[dict]:
        """Every superseded batch, {turn, first, last, marker, by}: the committed ones (meta `superseded`, written in the commit
        of the turn that superseded them) and the one a review in flight is replacing (`hiding`). Their events and scene stay in
        the log and the chain (the audit record); the reads that build a scene, a conversation or a debt never see them."""
        return list(self.get_meta("superseded", []) or []) + list(self.hiding)

    def live_clause(self, col: str = "seq") -> tuple[str, list]:
        """(" AND NOT (col BETWEEN ? AND ?) ...", args) leaving out every superseded seq and its marker."""
        rows = self.superseded()
        return "".join(f" AND NOT ({col} BETWEEN ? AND ?)" for _ in rows), [x for r in rows for x in (r["first"], r["marker"])]

    def live_seq(self, seq) -> bool:
        return not any(r["first"] <= seq <= r["marker"] for r in self.superseded())

    def hidden_turns(self) -> set[int]:
        return {r["turn"] for r in self.superseded()}

    # ---------- reads ----------

    def events(self, from_seq: int = 0, to_seq: int | None = None) -> list[dict]:
        """Events from `from_seq` to `to_seq` (inclusive; default: the head), in order. Only those rows are read and parsed
        (state_at of an old seq used to parse the whole log and then drop the tail, PER-01)."""
        if to_seq is None:
            return [json.loads(b) for (b,) in self.db.execute("SELECT body FROM event WHERE seq>=? ORDER BY seq", (from_seq,))]
        return [json.loads(b) for (b,) in self.db.execute("SELECT body FROM event WHERE seq>=? AND seq<=? ORDER BY seq", (from_seq, to_seq))]

    @staticmethod
    def _header(header_s) -> dict | None:
        """A checkpoint header as a dict, or None when it is not readable JSON or not an object (such a checkpoint is
        skipped, as one with a bad body is)."""
        try:
            h = json.loads(header_s)
        except (ValueError, TypeError):
            return None
        return h if isinstance(h, dict) else None

    def _chain_hash(self, turn) -> str | None:
        row = self.db.execute("SELECT hash FROM chain_row WHERE turn=?", (turn,)).fetchone() if isinstance(turn, int) else None
        return row[0] if row else None

    def scene(self, turn: int) -> dict | None:
        row = self.db.execute("SELECT turn, request_id, text, segments, meta FROM scene WHERE turn=?", (turn,)).fetchone()
        if not row:
            return None
        return {"turn": row[0], "request_id": row[1], "text": row[2], "segments": json.loads(row[3]), "meta": self._full_meta(row[0], row[4])}

    def recent_scenes(self, n: int) -> list[dict]:
        """Last `n` scenes, oldest first. A committed scene never changes (revisions live apart), so each is parsed once
        and kept; another connection's commit (`data_version`) clears the memo in case history was replaced."""
        dv = self.db.execute("PRAGMA data_version").fetchone()[0]
        if dv != self._recent.get("dv"):
            self._recent = {"dv": dv, "scenes": {}}
        memo = self._recent["scenes"]
        hidden = sorted(self.hidden_turns())             # a superseded scene is out of the scene record (/review)
        turns = [t for (t,) in self.db.execute("SELECT turn FROM scene WHERE coalesce(json_extract(meta, '$.kind'), '') != 'correction' "
                                               + "".join(" AND turn != ?" for _ in hidden) + " ORDER BY turn DESC LIMIT ?", (*hidden, n))]
        missing = [t for t in turns if t not in memo]
        if missing:
            q = ",".join("?" * len(missing))
            for r in self.db.execute(f"SELECT turn, request_id, text, segments, meta FROM scene WHERE turn IN ({q})", missing):
                memo[r[0]] = {"turn": r[0], "request_id": r[1], "text": r[2], "segments": json.loads(r[3]), "meta": self._full_meta(r[0], r[4])}
            for t in missing:                              # presentation reads show the latest re-narration; `scene` stays as hashed
                rv = self.db.execute("SELECT text, segments FROM scene_revision WHERE turn=? ORDER BY rev DESC LIMIT 1", (t,)).fetchone()
                if rv and t in memo:
                    memo[t]["text"], memo[t]["segments"] = rv[0], json.loads(rv[1])
        if len(memo) > 256:                                # keep the newest only, and never the scenes being returned (soak run
            keep = set(turns)                              # 2026-11-22: /usage asks for 200 and lost the oldest 72 to this trim)
            for t in sorted(memo)[:-128]:
                if t not in keep:
                    del memo[t]
        return [dict(memo[t], meta=dict(memo[t]["meta"])) for t in reversed(turns)]

    def utterances(self, a: str, b: str | None = None, n: int = 6) -> list[dict]:
        """Last `n` utterances spoken by `a` (to `b` if given), or between a and b in both directions when
        `b` is given, oldest first."""
        # one indexed lookup per direction (an OR across both defeats the partial index and scans every event)
        live, args = self.live_clause()                  # words of a superseded turn were never said (/review)
        base = ("SELECT seq, body FROM event WHERE json_extract(body, '$.kind') = 'utterance' "
                "AND json_extract(body, '$.payload.speaker')=?")
        if b is None:
            rows = self.db.execute(base + live + " ORDER BY seq DESC LIMIT ?", (a, *args, n)).fetchall()
        else:
            q = base + " AND json_extract(body, '$.payload.listener')=?" + live + " ORDER BY seq DESC LIMIT ?"
            rows = sorted(self.db.execute(q, (a, b, *args, n)).fetchall() + self.db.execute(q, (b, a, *args, n)).fetchall(), reverse=True)[:n]
        rows = [(body,) for _, body in rows]
        out = []
        for (body,) in reversed(rows):
            e = json.loads(body)
            out.append(dict(e["payload"], seq=e["seq"], t=e["t_start"], loc=e.get("location_id")))
        return out

    def authority_rows(self) -> dict[int, list]:
        """Each turn's stored authorisation rows (scene meta `authority`), the input of the D7 ledger digest."""
        out = {}
        for t, a in self.db.execute("SELECT turn, json_extract(meta, '$.authority') FROM scene"):
            out[t] = json.loads(a) if a else []
        return out

    def chain_rows(self) -> list[dict]:
        return [{"turn": t, "prev": p, "hash": h} for t, p, h in self.db.execute("SELECT turn, prev, hash FROM chain_row ORDER BY turn")]

    def scenes_text(self) -> dict[int, str]:
        return dict(self.db.execute("SELECT turn, text FROM scene"))

    def usage_rows(self, turn: int | None = None) -> list[dict]:
        q = "SELECT turn, request_id, purpose, model, input_tokens, cache_read_tokens, cache_write_tokens, output_tokens, cost_usd, latency_ms, outcome FROM usage"
        rows = self.db.execute(q + (" WHERE turn=?" if turn is not None else ""), (() if turn is None else (turn,))).fetchall()
        keys = ("turn", "request_id", "purpose", "model", "input_tokens", "cache_read_tokens", "cache_write_tokens",
                "output_tokens", "cost_usd", "latency_ms", "outcome")
        return [dict(zip(keys, r)) for r in rows]

    # ---------- request ledger ----------

    def begin_request(self, request_id: str, payload: dict, legacy: dict | None = None) -> dict | None:
        """Returns the stored response if this request already committed; registers it as `received` otherwise.

        `payload` is the request's fingerprint: the original payload as typed plus the door (and command) it came through.
        A duplicate of a committed id with the same fingerprint writes nothing at all. Raises DuplicateRequest if the id
        was used for a different payload (stable text, nothing changed), or is in flight and not abandoned. `legacy` is the
        fingerprint an earlier release stored (the cleaned text alone): a row written before this ledger existed, with no
        recorded reading or receipt, is accepted under it once and re-stamped with the full fingerprint."""
        ph = payload_hash(payload)
        row = self.db.execute("SELECT payload_hash, state, response, started_at FROM request WHERE request_id=?", (request_id,)).fetchone()
        if row and row[0] == ph and row[1] == "committed":      # a duplicate of a committed id: answered, nothing touched
            return self._expand_response(json.loads(row[2]))     # a compacted one (C2) is rebuilt from its scene
        now = time.time()
        with self.tx() as db:
            self._prune_requests(db, now)
            row = db.execute("SELECT payload_hash, state, response, started_at FROM request WHERE request_id=?", (request_id,)).fetchone()
            if row:
                if row[0] != ph:
                    pre_ledger = legacy is not None and row[0] == payload_hash(legacy) and not db.execute(
                        "SELECT 1 FROM request_record WHERE request_id=? UNION ALL SELECT 1 FROM request_receipt WHERE request_id=?",
                        (request_id, request_id)).fetchone()
                    if not pre_ledger:
                        raise DuplicateRequest(f"{request_id} reused with a different payload")
                    db.execute("UPDATE request SET payload_hash=? WHERE request_id=?", (ph, request_id))
                if row[1] == "committed":
                    return self._expand_response(json.loads(row[2]))     # a compacted one (C2) is rebuilt from its scene
                # In flight only if it started while this store was open (this process, or a live peer). One begun before
                # we opened belongs to a process that may have died (a restart): taking it over is safe, because the
                # commit is a compare-and-swap on the head and a committed request is never re-run or failed.
                if row[1] == "received" and now - row[3] < ABANDON_AFTER_S and row[3] >= self.opened_at:
                    raise DuplicateRequest(f"{request_id} is in flight")
                db.execute("UPDATE request SET state='received', started_at=?, reason=NULL WHERE request_id=?", (now, request_id))
            else:
                db.execute("INSERT INTO request(request_id, payload_hash, state, base_seq, started_at) VALUES (?,?,?,?,?)",
                           (request_id, ph, "received", self.head()[0], now))
        return None

    # ---------- recorded readings and receipts (the operational ledger; never world state) ----------

    def record_once(self, request_id: str, kind: str, ordinal: int, key: str, produce, count: bool = True, lost=None):
        """The ledger's insert-once record of one nondeterministic input of a request (`interpreter`, `referee`) or a
        grounding digest. Returns (body, reused). The first run claims the slot (its call is counted before it is made, so a
        crash mid-call still counts), calls `produce()` outside any transaction and records the result; every later run of
        the id finds it and reuses it. If another writer recorded first, theirs is returned and ours discarded. A slot
        asked again with a different `key` raises ledger.RecordMismatch. A counted slot already invoked whose result was
        never recorded (the process died, or the call raised, mid-call) is indeterminate: it is never invoked again; `lost`,
        the caller's stable failure body, is recorded in its place and every later run reuses it."""
        from . import ledger
        row = self.db.execute("SELECT key, body FROM request_record WHERE request_id=? AND kind=? AND ord=?", (request_id, kind, ordinal)).fetchone()
        if row and row[1] is not None:
            if row[0] != key:
                raise ledger.RecordMismatch(f"{request_id} {kind}#{ordinal}")
            return json.loads(row[1]), True
        with self.tx() as db:
            db.execute("INSERT OR IGNORE INTO request_record(request_id, kind, ord, key, body, calls, created_at) VALUES (?,?,?,?,NULL,0,?)",
                       (request_id, kind, ordinal, key, time.time()))
            body, calls = db.execute("SELECT body, calls FROM request_record WHERE request_id=? AND kind=? AND ord=?",
                                     (request_id, kind, ordinal)).fetchone()
            if body is not None:                         # a peer recorded since the read above
                return json.loads(body), True
            if count and calls:                          # invoked before, its result lost: at most once, so never again
                if lost is None:
                    raise ledger.Indeterminate(f"{request_id} {kind}#{ordinal}")
                db.execute("UPDATE request_record SET body=? WHERE request_id=? AND kind=? AND ord=?",
                           (ledger.dumps(lost), request_id, kind, ordinal))
                return lost, True
            if count:
                db.execute("UPDATE request_record SET calls = calls + 1 WHERE request_id=? AND kind=? AND ord=?", (request_id, kind, ordinal))
        body = produce()
        text = ledger.dumps(body)
        with self.tx() as db:
            won = db.execute("UPDATE request_record SET body=? WHERE request_id=? AND kind=? AND ord=? AND body IS NULL",
                             (text, request_id, kind, ordinal)).rowcount
            if not won:                                  # a peer recorded first: its reading stands
                text = db.execute("SELECT body FROM request_record WHERE request_id=? AND kind=? AND ord=?", (request_id, kind, ordinal)).fetchone()[0]
                return json.loads(text), True
        return body, False                               # the live value (a referee's responses are objects, not JSON)

    def invocations(self, request_id: str) -> dict[str, int]:
        """How many times the external reader and the referee model were actually invoked for this request id."""
        out = {"interpreter": 0, "referee": 0}
        for kind, n in self.db.execute("SELECT kind, sum(calls) FROM request_record WHERE request_id=? GROUP BY kind", (request_id,)):
            if kind in out:
                out[kind] = n or 0
        return out

    def receipt(self, request_id: str) -> dict | None:
        """The committed receipt of a request: its fingerprint, turn, the ids of the events it committed and their digest.
        Written in the commit's own transaction; the same for every duplicate."""
        r = self.db.execute("SELECT rr.turn, rr.first_seq, rr.n_events, rr.batch_digest, rr.head_hash, q.payload_hash FROM request_receipt rr "
                            "JOIN request q ON q.request_id = rr.request_id WHERE rr.request_id=?", (request_id,)).fetchone()
        if r is None:
            return None
        ids = [x[0] for x in self.db.execute("SELECT id FROM event WHERE seq >= ? AND seq < ? ORDER BY seq", (r[1], r[1] + r[2]))]
        return {"request_id": request_id, "turn": r[0], "event_ids": ids, "batch_digest": r[3], "head_hash": r[4], "fingerprint": r[5]}

    def _prune_requests(self, db, now: float) -> None:
        """Retention (P2): refused and rate-limited request rows go after 24 h, other failed rows after 30 days. A row still
        `received` a day after it started belongs to a process that died before committing (a crash; a live request is
        retaken or answered within ABANDON_AFTER_S): it is marked failed (`abandoned`), so it leaves the stuck count and
        goes with the other failed rows (PER-08). Committed requests and usage rows are never deleted. Runs at most once
        an hour, inside begin_request's transaction."""
        if now - self.get_meta("requests_pruned_at", 0) < 3600:
            return
        db.execute("UPDATE request SET state='failed', reason='abandoned: never committed', finished_at=? "
                   "WHERE state='received' AND started_at < ?", (now, now - 86400))
        db.execute("DELETE FROM request WHERE state='failed' AND reason LIKE 'refused%' AND started_at < ?", (now - 86400,))
        db.execute("DELETE FROM request WHERE state='failed' AND started_at < ?", (now - 30 * 86400,))
        db.execute("DELETE FROM request_record WHERE request_id NOT IN (SELECT request_id FROM request)")
        self.set_meta("requests_pruned_at", now, db)

    def fail_request(self, request_id: str, reason: str, response: dict | None = None, db=None):
        """Record a request that ended without a committed turn (free of charge to the player). With `db` the row joins
        the caller's transaction (a failed narration records its paid calls with it, W1-NA)."""
        if db is None:
            with self.tx() as db:
                return type(self).fail_request(self, request_id, reason, response, db)     # the class's own method: an instance wrapper (a test's spy) is called once, by the caller
        db.execute("UPDATE request SET state='failed', reason=?, response=?, finished_at=? WHERE request_id=? AND state != 'committed'",
                   (reason, None if response is None else json.dumps(response), time.time(), request_id))

    def finish_free(self, request_id: str, response: dict, db=None):
        """A request answered without a turn (OOC command, clarification). Stored so retries are idempotent. With `db`
        the caller's transaction also holds the command's own write, so a resend can never apply it twice."""
        if db is not None:
            return self._finish(db, request_id, response)
        with self.tx() as db:
            self._finish(db, request_id, response)

    def request_state(self, request_id: str) -> str | None:
        row = self.db.execute("SELECT state FROM request WHERE request_id=?", (request_id,)).fetchone()
        return row[0] if row else None

    # ---------- commit ----------

    def _finish(self, db, request_id: str | None, response: dict, turn: int | None = None) -> None:
        if request_id:
            db.execute("UPDATE request SET state='committed', turn=coalesce(?, turn), response=?, finished_at=? WHERE request_id=?",
                       (turn, json.dumps(response), time.time(), request_id))

    def _meter(self, meter: dict | None, usage: list[dict], turn: bool) -> None:
        if meter is not None:                            # inside the caller's transaction: counted exactly once with its write
            from . import cost as COST                   # a free /review commits a turn that uses no turn of the plan ("turn": False)
            COST.record(self, meter["now"], meter.get("lane", ""), meter.get("premium", False), usage,
                        turn=turn and meter.get("turn", True), db=self.db)

    def commit_turn(self, *, request_id: str | None, turn: int, base_seq: int, events: list[dict], scene_text: str,
                    segments: list, scene_meta: dict, usage: list[dict], response: dict, meta_updates: dict | None = None,
                    meter: dict | None = None, answers: str | None = None, world_updates: dict | None = None,
                    approval=None) -> dict:
        """Atomically append one turn. Raises Conflict if the head moved from `base_seq`. `meta_updates` are written in the
        same transaction (the re-narration contract, a PC switch, a spent confirmation), so a crash can never split them
        from the turn they belong to. `meter` ({now, lane, premium}) counts the turn in the billing ledger in the same
        transaction. `answers` is a command request this commit settles (a /correct): it is marked committed with
        `response` here, while the scene carries no request id (it is not a played turn).

        The final boundary (plan step 6): `approval` is what `outcome.authorise_outcome` returned for the complete batch. The
        digest of exactly what is written here is recomputed and a batch that differs is refused (ApprovalMismatch, I19). The
        commit guard runs INSIDE the transaction, on the head the batch applies to. A commit with no guard installed or no
        approval is refused (UnguardedCommit) unless `UNGUARDED_COMMIT_OK`, the named test-only switch, is set."""
        self._check_writer()
        from . import outcome as OUT
        if not UNGUARDED_COMMIT_OK:
            if self.commit_guard is None:
                raise OUT.UnguardedCommit("no commit guard is installed on this store")
            if approval is None:
                raise OUT.UnguardedCommit("the batch carries no final approval (outcome.authorise_outcome)")
        bodies = [project.canonical_json(e) for e in events]
        if approval is not None:
            if (approval.request_id, approval.turn, approval.base_seq) != (request_id, turn, base_seq) \
                    or approval.policy_version != OUT.POLICY_VERSION \
                    or approval.digest != OUT.digest_of_commit(request_id, turn, base_seq, bodies, meta_updates, world_updates, answers, approval.verdict):
                raise OUT.ApprovalMismatch("the batch differs from the one that was approved")
        with self.tx() as db:
            for k, v in (meta_updates or {}).items():
                self.set_meta(k, v, db)
            for k, v in (world_updates or {}).items():       # a campaign's creation: its records and its seed turn, or neither
                self.set_world(k, v, db)
            head_seq = self.get_meta("head_seq", -1)
            if head_seq != base_seq:
                raise Conflict(f"head is {head_seq}, turn was built on {base_seq}")
            # A request commits at most once. A retry that took over a request still running elsewhere (a new connection's
            # `opened_at` is later than its start) can rebuild on the head the original just committed: the head check
            # alone would accept it and play the same action twice (PR 1 review). Caught here, inside the transaction.
            for rid in {request_id, answers} - {None}:
                if db.execute("SELECT 1 FROM request WHERE request_id=? AND state='committed'", (rid,)).fetchone():
                    raise Conflict(f"request {rid} already committed")
            last = db.execute("SELECT max(turn) FROM scene").fetchone()[0]
            if last is not None and turn != last + 1:
                raise Conflict(f"turn {turn} does not follow committed turn {last}")
            if events and events[0]["seq"] != head_seq + 1:
                raise Conflict(f"first event seq {events[0]['seq']} does not follow head {head_seq}")
            for i, e in enumerate(events):
                if e["seq"] != head_seq + 1 + i:
                    raise Conflict(f"event seq {e['seq']} is not contiguous (expected {head_seq + 1 + i})")
                if e["turn"] != turn:
                    raise Conflict(f"event {e['seq']} belongs to turn {e['turn']}, not {turn}")
            prev = self.get_meta("head_hash", chain.GENESIS)
            if approval is not None and approval.head_hash != prev:
                raise Conflict("the approval was given for another head")
            if self.commit_guard is not None and events:      # phase 49, now inside the transaction: on the head this batch applies to
                self.commit_guard(events, (head_seq, prev))
            for i, e in enumerate(events):
                db.execute("INSERT INTO event(seq, id, turn, body) VALUES (?,?,?,?)", (e["seq"], e["id"], turn, bodies[i]))
                if _COMMIT_FAULT:                          # test hook: between two staged events, inside the transaction
                    _COMMIT_FAULT("event", e["seq"], db)
            db.execute("INSERT INTO scene VALUES (?,?,?,?,?,?)", (turn, request_id, scene_text, json.dumps(segments),
                                                                  project.canonical_json(scene_meta), time.time()))
            db.executemany("INSERT OR IGNORE INTO scene_hook VALUES (?,?)",
                           [(h["key"], turn) for h in scene_meta.get("hooks", []) if h.get("key")])
            # D7: from the first turn written by this code, the digest of the turn's authorisation rows is part of the hash.
            # `ledger_chain_from` records that turn; earlier turns stay chain version 1 and verify as they were written.
            if self.get_meta("ledger_chain_from") is None:
                self.set_meta("ledger_chain_from", turn, db)
            rows = json.loads(project.canonical_json(scene_meta.get("authority") or []))     # exactly what a later read sees
            led = chain.ledger_digest(turn, rows)
            db.execute("INSERT INTO ledger_digest VALUES (?,?,?)", (turn, led, len(rows)))
            h = chain.turn_hash(prev, events, scene_text, led)
            db.execute("INSERT INTO chain_row VALUES (?,?,?)", (turn, prev, h))
            if request_id or answers:                    # the receipt: which events this request committed, and their digest
                db.execute("INSERT OR REPLACE INTO request_receipt VALUES (?,?,?,?,?,?,?)",
                           (request_id or answers, turn, head_seq + 1, len(events), hashlib.sha256(text_bytes("\n".join(bodies))).hexdigest(), h, time.time()))
            for u in usage:
                db.execute("INSERT INTO usage(turn, request_id, purpose, model, input_tokens, cache_read_tokens, cache_write_tokens,"
                           " output_tokens, cost_usd, latency_ms, outcome) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                           (turn, request_id, u["purpose"], u["model"], u["input_tokens"], u["cache_read_tokens"], u["cache_write_tokens"],
                            u["output_tokens"], u["cost_usd"], u["latency_ms"], u.get("outcome", "ok")))
            new_head = events[-1]["seq"] if events else head_seq
            self.set_meta("head_seq", new_head, db)
            self.set_meta("head_hash", h, db)
            from . import security as SEC
            key = SEC.chain_key()
            if key:                                      # tamper evidence: only the server key can re-sign a rewritten chain
                cid = self.get_meta("campaign_id")
                if cid is None:
                    import uuid
                    cid = uuid.uuid4().hex
                    self.set_meta("campaign_id", cid, db)
                self.set_meta("head_mac", SEC.head_mac(cid, h, new_head, turn, key, self.get_meta("account_id")), db)
            if self.get_meta("scene_hook_covered", -1) == turn - 1:     # hook rows are complete up to here
                self.set_meta("scene_hook_covered", turn, db)
            self._meter(meter, usage, True)
            self._finish(db, request_id, response, turn)
            self._finish(db, answers, response)
        self._commits += 1
        return {"turn": turn, "hash": h, "head_seq": new_head}

    def add_revision(self, turn: int, text: str, segments: list, meta: dict, usage: list[dict], request_id: str | None = None,
                     response: dict | None = None, meter: dict | None = None, meta_updates: dict | None = None) -> int:
        """A re-narration of a committed scene. The original stays in `scene` and in the hash chain. The request it answers
        and its tokens in the billing ledger are written in the same transaction (exactly once)."""
        self._check_writer()
        with self.tx() as db:
            if request_id:                               # a takeover may have run and committed this request meanwhile:
                row = db.execute("SELECT state FROM request WHERE request_id=?", (request_id,)).fetchone()
                if row and row[0] == "committed":        # its revision, bill and answer stand (the turn's head CAS, here)
                    raise Conflict(f"request {request_id} already committed")
            rev = 1 + (db.execute("SELECT max(rev) FROM scene_revision WHERE turn=?", (turn,)).fetchone()[0] or 0)
            db.execute("INSERT INTO scene_revision VALUES (?,?,?,?,?,?)", (turn, rev, text, json.dumps(segments),
                                                                          project.canonical_json(meta), time.time()))
            for u in usage:
                db.execute("INSERT INTO usage(turn, request_id, purpose, model, input_tokens, cache_read_tokens, cache_write_tokens,"
                           " output_tokens, cost_usd, latency_ms, outcome) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                           (turn, request_id, "renarrate", u["model"], u["input_tokens"], u["cache_read_tokens"], u["cache_write_tokens"],
                            u["output_tokens"], u["cost_usd"], u["latency_ms"], u.get("outcome", "ok")))
            for k, v in (meta_updates or {}).items():
                self.set_meta(k, v, db)
            self._meter(meter, usage, False)
            self._finish(db, request_id, response or {})
        self._commits += 1
        self._recent.get("scenes", {}).pop(turn, None)      # the memoised presentation of this scene is stale
        return rev

    def record_usage_only(self, request_id: str, usage: list[dict], meter: dict | None = None, db=None):
        """Usage of a request that did not commit (still a real cost to the operator); with `meter` its tokens are counted
        in the billing ledger in the same transaction. With `db` the rows join the caller's transaction."""
        if db is None:
            with self.tx() as db:
                return self.record_usage_only(request_id, usage, meter, db)
        for u in usage:
            db.execute("INSERT INTO usage(turn, request_id, purpose, model, input_tokens, cache_read_tokens, cache_write_tokens,"
                       " output_tokens, cost_usd, latency_ms, outcome) VALUES (NULL,?,?,?,?,?,?,?,?,?,?)",
                       (request_id, u["purpose"], u["model"], u["input_tokens"], u["cache_read_tokens"], u["cache_write_tokens"],
                        u["output_tokens"], u["cost_usd"], u["latency_ms"], u.get("outcome", "uncommitted")))
        self._meter(meter, usage, False)

    # ---------- verification ----------

    def _walk_chain(self, events: list[dict], rows: list[dict], scenes: dict) -> list[str]:
        """Recompute the hash chain from stored events and scenes: the problems found (the first mismatch ends the walk)."""
        problems = []
        prev = chain.GENESIS
        by_turn: dict[int, list] = {}
        for e in events:
            by_turn.setdefault(e["turn"], []).append(e)
        lfrom = self.get_meta("ledger_chain_from")
        ledgers = self.authority_rows() if lfrom is not None else {}
        stored = {t: (d, n) for t, d, n in self.db.execute("SELECT turn, digest, n FROM ledger_digest")} \
            if self._has_table("ledger_digest") else {}     # a pre-D7 campaign opened read-only has no such table (G8)
        bad_ledger = []
        for r in rows:
            t = r["turn"]
            led = None
            if lfrom is not None and t >= lfrom:             # chain version 2 (D7): the turn's hash covers its authorisation rows
                got = ledgers.get(t, [])
                led = chain.ledger_digest(t, got)
                have = stored.get(t)
                if have is None or have[0] != led:
                    bad_ledger.append((t, "erased" if not got and (have is None or have[1]) else "altered or mismatched"))
            h = chain.turn_hash(prev, by_turn.get(t, []), scenes.get(t, ""), led)
            if r["prev"] != prev or r["hash"] != h:
                if not (bad_ledger and bad_ledger[-1][0] == t):
                    problems.append(f"chain mismatch at turn {t}")
                    break
                if r["prev"] != prev or not stored.get(t) or r["hash"] != chain.turn_hash(prev, by_turn.get(t, []), scenes.get(t, ""), stored[t][0]):
                    problems.append(f"chain mismatch at turn {t}")      # events or text changed too, not only the ledger
                    break
                prev = r["hash"]                             # a ledger fault: keep walking so every damaged ledger is counted
                continue
            prev = h
        if bad_ledger:
            problems.append(f"authorisation ledger {bad_ledger[0][1]} at {len(bad_ledger)} turn(s), first {[t for t, _ in bad_ledger[:5]]}")
        return problems

    def chain_check(self) -> str | None:
        """The first chain problem in the stored history, or None. Cheap enough to run on every open (hashing only, no
        projection): a rewritten old event or scene is then surfaced at once, not masked by a checkpoint."""
        try:
            problems = self._walk_chain(self.events(), self.chain_rows(), self.scenes_text())
        except Exception as e:                           # noqa: BLE001 - unreadable rows are damage too, never a crash on open
            return f"history unreadable: {type(e).__name__}: {str(e)[:120]}"
        return problems[0] if problems else None

    def verify(self, anchor: dict | None = None, allow_bridge: bool = False, campaign_id: str | None = None,
               account_id: str | None = None) -> dict:
        """Recompute the chain from stored events and scenes; replay events through the projector. With `allow_bridge`,
        history the current rules reject but a checkpoint bridges is reported as `bridged` instead of a problem.

        `campaign_id` / `account_id`: the identity the host expects at this path (2026-11-22). The file's own ids are inside
        its head MAC, so a signed file copied to another tenant's path verifies only as what it is, and this names the
        mismatch. An unbound campaign (no account) is checked on its campaign id alone."""
        events = self.events()
        rows = self.chain_rows()
        scenes = self.scenes_text()
        problems = self._walk_chain(events, rows, scenes)
        if campaign_id is not None and self.get_meta("campaign_id") != campaign_id:
            problems.append(f"campaign id {self.get_meta('campaign_id')!r} is not the expected campaign {campaign_id!r}: "
                            "this file belongs to another campaign")
        if account_id is not None and self.get_meta("account_id") not in (None, account_id):
            problems.append(f"campaign is bound to another account, not the expected account {account_id!r}")
        by_turn: dict[int, list] = {}
        for e in events:
            by_turn.setdefault(e["turn"], []).append(e)
        if self.drift:
            problems.append(self.notices[0])
        problems += self.verify_archive()                # C1: the archived meta agrees with the slim rows (D7 rows included)
        from . import security as SEC
        key = SEC.chain_key()
        if not key and SEC.SR.get("require_chain_key"):
            problems.append("no chain key configured: history cannot be authenticated")
        last = rows[-1]["turn"] if rows else -1
        if key and (rows or events or self.get_meta("head_mac")):
            mac = self.get_meta("head_mac")
            want = SEC.head_mac(self.get_meta("campaign_id", ""), self.get_meta("head_hash", ""), self.get_meta("head_seq", -1), last, key,
                                self.get_meta("account_id"))
            if mac is None:
                problems.append("head is not signed")
            elif not __import__("hmac").compare_digest(mac, want):
                problems.append("head signature invalid: history was changed outside the game")
        if not key and self.get_meta("head_mac"):
            problems.append("signed head cannot be verified: no chain key configured")
        if key:                                          # a snapshot is trusted on load only if signed: say which are not
            for cseq, header_s in self.db.execute("SELECT seq, header FROM checkpoint ORDER BY seq"):
                header = self._header(header_s)
                if header is None:
                    problems.append(f"checkpoint at seq {cseq} has an unreadable header: it is skipped and rebuilt from history")
                elif header.get("mac") is None:
                    problems.append(f"checkpoint at seq {cseq} is not signed: it is not trusted and is rebuilt from history")
                elif header.get("seq") != cseq or not self._trusted(header):
                    problems.append(f"checkpoint at seq {cseq} failed authentication: it was changed outside the game")
        if anchor:
            if last < anchor["turn"]:
                problems.append("history is older than the last anchored turn: rolled back")
            elif last == anchor["turn"] and anchor.get("mac") and anchor["mac"] != self.get_meta("head_mac"):
                problems.append("head differs from the anchored head")
        missing = (set(by_turn) | set(scenes)) - {r["turn"] for r in rows}
        if missing:
            problems.append(f"turns without a chain row: {sorted(missing)[:5]}")
        if self.get_meta("head_hash") not in (None, chain.GENESIS) and not rows:
            problems.append("head hash set but no chain rows")
        if rows and self.get_meta("head_hash") != rows[-1]["hash"]:
            problems.append("head hash differs from last chain row")
        last_seq = events[-1]["seq"] if events else -1
        if self.get_meta("head_seq", -1) != last_seq:
            problems.append(f"head seq {self.get_meta('head_seq', -1)} differs from the last event {last_seq}")
        last_scene = max(scenes) if scenes else -1
        if last != last_scene:
            problems.append(f"last chain row is turn {last}, last scene is turn {last_scene}")
        bridged = False
        try:
            state = SUP.replay(events)
        except Exception as ex:
            b = self.bridge() if allow_bridge else None
            if b:
                state, bridged = b[3], True
            else:
                problems.append(f"replay: {type(ex).__name__} {ex}")
                state = None
        return {"ok": not problems, "problems": problems, "events": len(events), "turns": len(rows), "bridged": bridged,
                "state_hash": chain.state_hash(state) if state else None}
