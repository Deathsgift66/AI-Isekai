"""Where stories are kept: a local file, or an online (or self-hosted) database that every device can reach.

The engine always plays on a local SQLite working copy (runtime/store.py); an online store keeps the authoritative copy:
pulled when a story opens, pushed after every turn and on exit. A version number on every push catches a story changed on
another device since it was opened (StorageConflict), so one copy never silently overwrites the other. Every backend has
the same four calls (get, put, list, init), so play is identical whichever one is used.

    (no --storage)                       local files, as before
    postgres://user:pass@host:5432/db    PostgreSQL: Supabase, Neon, a local server (needs `pip install psycopg[binary]`)
    libsql://my-db.turso.io              Turso / libSQL over HTTPS (token: TURSO_AUTH_TOKEN); http://localhost:8080 for sqld
    s3://bucket/prefix                   S3-compatible storage: AWS, Supabase Storage, Cloudflare R2, MinIO (needs boto3;
                                         AWS_ENDPOINT_URL for non-AWS, plus the usual AWS_* credentials)

Secrets come only from the URL or environment variables and are never written into a story.

    python3 -m runtime.storage init  <url>      create the table or check the bucket
    python3 -m runtime.storage check <url>      connect and report
    python3 -m runtime.storage list  <url>      the stories kept there
"""
from __future__ import annotations

import argparse
import base64
import contextlib
import hashlib
import ipaddress
import json
import os
import re
import sqlite3
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import zstandard

TABLE = "isekai_saves"
NAME_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")
CACHE = Path(os.environ.get("AI_ISEKAI_HOME") or Path.home() / ".ai-isekai") / "cache"


class StorageError(Exception):
    """The store could not be reached or used; the message says what to fix."""


class StorageConflict(StorageError):
    """The story was saved from somewhere else since this copy was opened."""


def check_name(name: str) -> str:
    if not NAME_RE.fullmatch(name or ""):
        raise StorageError("story names use letters, digits, - and _ only (at most 64)")
    return name


# ---------- backends: get(name) -> (data, version) | None; put(name, data, expect) -> version; list(); init() ----------

class MemoryBackend:
    """For tests and as the reference behaviour of every backend."""

    def __init__(self):
        self.rows: dict[str, tuple[bytes, int]] = {}

    def init(self):
        pass

    def get(self, name):
        return self.rows.get(name)

    def put(self, name, data, expect):
        have = self.rows.get(name)
        if (have[1] if have else None) != expect:
            raise StorageConflict(f"story {name} was saved elsewhere since it was opened")
        v = (expect or 0) + 1
        self.rows[name] = (bytes(data), v)
        return v

    def list(self):
        return sorted(self.rows)


class PostgresBackend:
    def __init__(self, url: str):
        try:
            import psycopg
        except ImportError as e:
            raise StorageError("PostgreSQL needs the psycopg package: pip install 'psycopg[binary]'") from e
        self._pg, self.url = psycopg, url

    def _conn(self):
        try:
            return self._pg.connect(self.url, autocommit=True, connect_timeout=15)
        except self._pg.Error as e:
            raise StorageError(f"cannot connect to PostgreSQL: {_scrub(str(e), self.url)}") from None

    @contextlib.contextmanager
    def _db(self):
        """A connection whose statement failures (a dropped connection mid-save, a server error) are StorageErrors too, so
        callers reach their save-recovery paths; a StorageConflict raised inside passes through unchanged."""
        try:
            with self._conn() as c:
                yield c
        except self._pg.Error as e:
            raise StorageError(f"PostgreSQL error: {_scrub(str(e), self.url)}") from None

    def init(self):
        with self._db() as c:
            c.execute(f"CREATE TABLE IF NOT EXISTS {TABLE} (name text PRIMARY KEY, data bytea NOT NULL, "
                      "version integer NOT NULL, updated_at timestamptz NOT NULL DEFAULT now())")

    def get(self, name):
        with self._db() as c:
            row = c.execute(f"SELECT data, version FROM {TABLE} WHERE name=%s", (name,)).fetchone()
        return (bytes(row[0]), row[1]) if row else None

    def put(self, name, data, expect):
        with self._db() as c:
            if expect is None:
                cur = c.execute(f"INSERT INTO {TABLE}(name, data, version) VALUES (%s, %s, 1) ON CONFLICT (name) DO NOTHING",
                                (name, data))
            else:
                cur = c.execute(f"UPDATE {TABLE} SET data=%s, version=version+1, updated_at=now() WHERE name=%s AND version=%s",
                                (data, name, expect))
        if cur.rowcount != 1:
            raise StorageConflict(f"story {name} was saved elsewhere since it was opened")
        return (expect or 0) + 1

    def list(self):
        with self._db() as c:
            return [r[0] for r in c.execute(f"SELECT name FROM {TABLE} ORDER BY name")]


class _RefuseRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):                  # None: the 3xx is raised as an HTTPError, never followed
        return None


_NO_REDIRECTS = urllib.request.build_opener(_RefuseRedirect)


def _loopback(host: str) -> bool:
    if host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


class LibsqlBackend:
    """Turso / libSQL through its HTTP pipeline API (no extra package)."""

    def __init__(self, url: str):
        self.base = re.sub(r"^libsql://", "https://", url.rstrip("/"), flags=re.I)
        self.token = os.environ.get("TURSO_AUTH_TOKEN") or os.environ.get("LIBSQL_AUTH_TOKEN")
        host = urllib.parse.urlsplit(self.base).hostname or ""
        if self.token and self.base.lower().startswith("http://") and not _loopback(host):
            raise StorageError(f"refusing to send the libSQL token over plain http:// to {host}; "
                               "use libsql:// or https:// (http:// is for a server on this machine)")

    @staticmethod
    def _arg(v):
        if isinstance(v, (bytes, bytearray)):
            return {"type": "blob", "base64": base64.b64encode(bytes(v)).decode()}
        if isinstance(v, int):
            return {"type": "integer", "value": str(v)}
        return {"type": "text", "value": str(v)}

    def _post(self, body: dict) -> dict:
        req = urllib.request.Request(self.base + "/v2/pipeline", data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json",
                                              **({"Authorization": f"Bearer {self.token}"} if self.token else {})})
        try:
            with _NO_REDIRECTS.open(req, timeout=30) as r:          # a redirect would carry the token elsewhere
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            raise StorageError(f"libSQL refused the request ({e.code}); check the URL and TURSO_AUTH_TOKEN") from e
        except (urllib.error.URLError, TimeoutError) as e:
            raise StorageError(f"cannot reach libSQL at {describe(self.base)}: {e}") from e

    def _run(self, sql: str, *args) -> dict:
        out = self._post({"requests": [{"type": "execute", "stmt": {"sql": sql, "args": [self._arg(a) for a in args]}},
                                       {"type": "close"}]})
        res = (out.get("results") or [{}])[0]
        if res.get("type") != "ok":
            raise StorageError(f"libSQL error: {(res.get('error') or {}).get('message', res)}")
        return res["response"]["result"]

    @staticmethod
    def _val(cell):
        if cell.get("type") == "blob":
            return base64.b64decode(cell["base64"])
        if cell.get("type") == "integer":
            return int(cell["value"])
        return cell.get("value")

    def init(self):
        self._run(f"CREATE TABLE IF NOT EXISTS {TABLE} (name TEXT PRIMARY KEY, data BLOB NOT NULL, version INTEGER NOT NULL, "
                  "updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)")

    def get(self, name):
        rows = self._run(f"SELECT data, version FROM {TABLE} WHERE name=?", name)["rows"]
        return (self._val(rows[0][0]), self._val(rows[0][1])) if rows else None

    def put(self, name, data, expect):
        if expect is None:
            r = self._run(f"INSERT OR IGNORE INTO {TABLE}(name, data, version) VALUES (?, ?, 1)", name, data)
        else:
            r = self._run(f"UPDATE {TABLE} SET data=?, version=version+1, updated_at=CURRENT_TIMESTAMP WHERE name=? AND version=?",
                          data, name, expect)
        if r.get("affected_row_count") != 1:
            raise StorageConflict(f"story {name} was saved elsewhere since it was opened")
        return (expect or 0) + 1

    def list(self):
        return [self._val(r[0]) for r in self._run(f"SELECT name FROM {TABLE} ORDER BY name")["rows"]]


class S3Backend:
    def __init__(self, url: str):
        try:
            import boto3
            from botocore.exceptions import BotoCoreError, ClientError
        except ImportError as e:
            raise StorageError("S3 storage needs the boto3 package: pip install boto3") from e
        m = re.match(r"s3://([^/]+)/?(.*)", url)
        if not m:
            raise StorageError("S3 locations look like s3://bucket/prefix")
        self.bucket, self.prefix = m.group(1), m.group(2).strip("/")
        self.s3, self._errs = boto3.client("s3"), (BotoCoreError, ClientError)

    def _key(self, name):
        return f"{self.prefix}/{name}.isekai" if self.prefix else f"{name}.isekai"

    def _call(self, fn, **kw):
        try:
            return fn(Bucket=self.bucket, **kw)
        except self._errs as e:
            code = getattr(e, "response", {}).get("Error", {}).get("Code")
            if code in ("404", "NoSuchKey", "NotFound"):
                return None
            if code in ("PreconditionFailed", "412", "ConditionalRequestConflict", "409"):
                raise StorageConflict(f"story {kw.get('Key', '')} was saved elsewhere at the same moment") from e
            raise StorageError(f"S3 error: {e}") from e

    def init(self):
        self._call(self.s3.head_bucket)

    def _version(self, name):
        h = self._call(self.s3.head_object, Key=self._key(name))
        return int(h["Metadata"].get("version", "0")) if h else None

    def get(self, name):
        o = self._call(self.s3.get_object, Key=self._key(name))
        return (o["Body"].read(), int(o["Metadata"].get("version", "0"))) if o else None

    def put(self, name, data, expect):
        h = self._call(self.s3.head_object, Key=self._key(name))
        if (int(h["Metadata"].get("version", "0")) if h else None) != expect:
            raise StorageConflict(f"story {name} was saved elsewhere since it was opened")
        v = (expect or 0) + 1
        # the write is conditional on the object just read (If-Match its ETag; If-None-Match for a new story), so two devices
        # saving at once cannot both succeed: the loser gets 412 and a StorageConflict
        cond = {"IfMatch": h["ETag"]} if h else {"IfNoneMatch": "*"}
        self._call(self.s3.put_object, Key=self._key(name), Body=data, Metadata={"version": str(v)}, **cond)
        return v

    def list(self):
        out, kw = [], {"Prefix": f"{self.prefix}/" if self.prefix else ""}
        while True:
            page = self._call(self.s3.list_objects_v2, **kw) or {}
            out += [Path(o["Key"]).name[:-len(".isekai")] for o in page.get("Contents", []) if o["Key"].endswith(".isekai")]
            if not page.get("IsTruncated"):
                return sorted(out)
            kw["ContinuationToken"] = page["NextContinuationToken"]


def backend(url: str):
    """The backend for a storage URL."""
    low = url.lower()
    if low.startswith(("postgres://", "postgresql://")):
        return PostgresBackend(url)
    if low.startswith(("libsql://", "http://", "https://")):
        return LibsqlBackend(url)
    if low.startswith("s3://"):
        return S3Backend(url)
    raise StorageError(f"unknown storage {describe(url)!r}: use postgres://, libsql://, http(s):// (sqld) or s3://")


_SECRET_PARAM = re.compile(r"([?&](?:password|passwd|pwd|pass|sslpassword|token|auth_?token|access_?token|secret|"
                           r"api_?key|key)=)[^&#]*", re.I)


def describe(url: str) -> str:
    """The URL with any password hidden, for messages: the user-info password and secret query parameters."""
    return _SECRET_PARAM.sub(r"\1***", re.sub(r"(//[^:/@]*):[^@]*@", r"\1:***@", url))


def _scrub(text: str, url: str) -> str:
    """A driver's message with the URL's password taken out, wherever the driver repeated it."""
    try:
        pw = urllib.parse.urlsplit(url).password
    except ValueError:
        pw = None
    for secret in {pw, urllib.parse.unquote(pw)} if pw else ():
        text = text.replace(secret, "***")
    return text.replace(url, describe(url))


# ---------- a story's local working copy and its online copy ----------

def snapshot(db: sqlite3.Connection) -> bytes:
    """A consistent copy of a live campaign database, compressed."""
    with tempfile.TemporaryDirectory() as d:
        tmp = sqlite3.connect(os.path.join(d, "s.db"))
        db.backup(tmp)
        tmp.close()
        return zstandard.ZstdCompressor(level=10).compress(Path(d, "s.db").read_bytes())


def unpack(data: bytes, name: str = "story") -> bytes:
    """The saved database inside an online copy, or StorageError when it is damaged or is not a saved story."""
    try:
        raw = zstandard.ZstdDecompressor().decompress(data, max_output_size=2 ** 31)
    except zstandard.ZstdError as e:
        raise StorageError(f"the online copy of {name} is damaged and was not loaded; your local copy is unchanged") from e
    if not raw.startswith(b"SQLite format 3\x00"):
        raise StorageError(f"the online copy of {name} is not a saved story and was not loaded; your local copy is unchanged")
    if sqlite3.sqlite_version_info < (3, 54, 0) and re.search(rb"(?i)using\s+fts[345]", raw):
        raise StorageError(f"the online copy of {name} holds a full-text table a saved story never has, and this SQLite "
                           f"({sqlite3.sqlite_version}) is older than 3.54.0, which fixed FTS5 flaws; it was not loaded")   # notices: SQLite
    return raw


class Synced:
    """One story kept in an online store, played on a local working copy at `path`.

    The local copy's sidecar (`<path>.sync`) records the online version it matches and whether it holds turns not yet
    pushed (a push that failed offline); those are pushed first on the next open, so no turn is lost."""

    def __init__(self, url: str, name: str, cache: Path | None = None, remote=None):
        self.url, self.name = url, check_name(name)
        self.remote = remote or backend(url)
        self.remote.init()                               # the table is made on first use: nothing to set up by hand
        d = Path(cache or CACHE) / hashlib.sha256(describe(url).encode()).hexdigest()[:16]
        d.mkdir(parents=True, exist_ok=True)
        self.path = d / f"{self.name}.db"
        self._side = d / f"{self.name}.sync"
        side = json.loads(self._side.read_text()) if self._side.exists() else {}
        self.version, self.pending = side.get("version"), side.get("pending", False)

    def _mark(self):
        self._side.write_text(json.dumps({"version": self.version, "pending": self.pending}))

    def exists(self) -> bool:
        return self.remote.get(self.name) is not None

    def pull(self) -> bool:
        """Bring the online copy down (unless the local copy is current or holds unpushed turns). False: none online."""
        if self.pending and self.path.exists():
            self.push()                                  # an earlier push failed: the local turns go up first
            return True
        got = self.remote.get(self.name)
        if got is None:
            return False
        data, v = got
        if v != self.version or not self.path.exists():
            raw = unpack(data, self.name)                 # checked before anything local is touched: a bad copy never replaces a good one
            tmp = self.path.with_name(self.path.name + ".incoming")
            tmp.write_bytes(raw)
            os.chmod(tmp, 0o600)
            for p in (Path(f"{self.path}-wal"), Path(f"{self.path}-shm")):
                p.unlink(missing_ok=True)
            os.replace(tmp, self.path)                    # one atomic step: the old copy or the new, never neither
            self.version = v
            self._mark()
        return True

    def fresh(self):
        """A new story: no working copy left from an earlier one of the same name."""
        if self.remote.get(self.name) is not None:
            raise StorageError(f"a story named {self.name} already exists in {describe(self.url)}")
        if self.pending and self.path.exists():           # its only copy: turns kept here that never reached the store
            raise StorageError(f"a story named {self.name} has turns on this computer that were never saved online: "
                               "resume it to send them, or pick another name")
        for p in (self.path, Path(f"{self.path}-wal"), Path(f"{self.path}-shm"), self._side):
            p.unlink(missing_ok=True)
        self.version, self.pending = None, False

    def push(self, db: sqlite3.Connection | None = None):
        """Save the working copy online. A connection that is open on it gives a consistent copy mid-session. On a network
        error the turns stay marked pending, are kept locally and go up on the next save or open."""
        own = db is None
        db = db or sqlite3.connect(self.path)
        try:
            data = snapshot(db)
        finally:
            if own:
                db.close()
        self.pending = True
        self._mark()
        try:
            self.version = self.remote.put(self.name, data, self.version)
        except StorageConflict:                          # the online copy is newer: it wins, this copy is never pushed
            self.pending, self.version = False, None     # over it, and the next open brings the newer one down
            self._mark()
            raise
        self.pending = False
        self._mark()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Set up or check where stories are kept.")
    ap.add_argument("action", choices=["init", "check", "list"])
    ap.add_argument("url")
    a = ap.parse_args(argv)
    try:
        b = backend(a.url)
        if a.action == "init":
            b.init()
            print(f"Ready: {describe(a.url)}")
        names = b.list()
        if a.action == "check":
            print(f"Connected to {describe(a.url)}: {len(names)} stories.")
        elif a.action == "list":
            print("\n".join(names) or "No stories yet.")
    except StorageError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
