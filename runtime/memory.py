"""Memory: engine history versus character memory (docs/systems/07_memory.md).

The engine remembers everything: the event log in the store is authoritative, and the SQLite index (phase 2 of
the M-series, `index.py`) is a rebuildable projection that answers "what happened to X" without loading the
campaign. This module keeps that index in step with the live game and adds what characters remember, which
is a different thing: an NPC remembers only events it perceived (`observation` rows), and how strongly
depends on its role in the event, the event's salience, how long ago it was, and whether it left an emotional
trace. Forgetting is a property of the character, never of the record.
"""
from __future__ import annotations

import contextlib
import json
import math
import os
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

from . import index, project
from . import supersede as SUP

MR = json.loads((Path(__file__).resolve().parents[1] / "rules" / "memory.json").read_text())


@contextlib.contextmanager
def _heal_lock(path: str):
    """An exclusive advisory lock beside the index (`<index>.heal`) for the moment it is moved aside and rebuilt, so two
    opens of a damaged index never move each other's fresh file. Best effort: where it cannot be taken, no lock."""
    fd = None
    if path != ":memory:":
        try:
            import fcntl
            fd = os.open(path + ".heal", os.O_CREAT | os.O_RDWR, 0o644)
            fcntl.flock(fd, fcntl.LOCK_EX)
        except (ImportError, OSError):
            if fd is not None:
                os.close(fd)
            fd = None
    try:
        yield
    finally:
        if fd is not None:
            os.close(fd)                                # closing the descriptor releases the lock


@dataclass
class Memory:
    seq: int
    t: int
    kind: str
    summary: str
    mode: str
    strength: float


def strength(mode: str, salience: int, age_minutes: int, traced: bool) -> float:
    tau = MR["salience_tau_days"][max(0, min(5, salience))] * 1440
    w = MR["role_weight"].get(mode, 0.3)
    s = w * math.exp(-max(0, age_minutes) / tau)
    if traced:
        s = max(s, MR["trace_floor"])
    # an important moment (a first meeting, a secret revealed, a death) fades to a floor, never below recall, for the
    # people it happened to; chatter still fades away entirely
    s = max(s, w * MR["salience_floor"].get(str(max(0, min(5, salience))), 0.0))
    return round(s, 4)


def rebuild(db, store) -> str:
    """Rebuild the derived index from the store: "full", or "bridged" when the current rules cannot replay the whole
    history and a checkpoint bridges it (events before it keep their rows but not their observations or text)."""
    events = store.events()
    try:
        state = SUP.replay(events)
    except Exception:
        bridged = store.bridge()
        if not bridged:
            raise
        cseq, _, base, state = bridged                  # before the bridge: the perceivers stamped at commit (MEM7-10)
        index.rebuild(db, state, events, base=(cseq, base), perceivers=store.perceivers(cseq))
        bind(db, store, state["seq"])
        return "bridged"
    index.rebuild(db, state, events)
    bind(db, store, state["seq"])
    stamp_perceivers(store, db)                         # a full replay can fill in stamps a crash or an older release left out
    return "full"


def bind(db, store, seq: int, tx: bool = True) -> None:
    """Stamp the index with the store it was derived from: the chain hash of the turn holding `seq` (PER-03)."""
    anchor = store.anchor(seq)
    if tx:
        with db:
            db.execute("INSERT OR REPLACE INTO meta VALUES ('anchor', ?)", (anchor,))
    else:
        db.execute("INSERT OR REPLACE INTO meta VALUES ('anchor', ?)", (anchor,))


def bound(db, store, seq: int) -> bool:
    """The index at `seq` was derived by this code's derivation (`index.IX_VERSION`) from this store's own history (its
    anchor is the store's chain hash at `seq`). An index written by older code, or copied from a campaign whose history
    diverged (a restore, a swapped file), is not, and is rebuilt (PER-03, PER-05)."""
    have = index.provenance(db)
    return have.get("ix_version") == str(index.IX_VERSION) and have.get("anchor") is not None and have["anchor"] == store.anchor(seq)


def stamp_perceivers(store, db=None, triples=()) -> None:
    """Persist who perceived each event beside the log (store.perceiver), from (before, after, event) triples or, after a
    full rebuild, from the index's own observation rows, so a later bridged rebuild keeps character memory (MEM7-10)."""
    rows = [(ev["seq"], eid, mode) for _, after, ev in triples for eid, mode in sorted(index.perceived(after, ev).items())]
    if db is not None and not triples:
        have = store.db.execute("SELECT max(seq) FROM perceiver").fetchone()[0]
        rows = [(seq, eid, mode) for eid, seq, mode in db.execute(
            "SELECT entity_id, seq, mode FROM observation WHERE seq > ? ORDER BY seq", (-1 if have is None else have,))]
    store.put_perceivers(rows)


class MemoryService:
    """Owns the derived index for a campaign and the character-memory queries over it."""

    def __init__(self, store, path: str | None = None):
        self.store = store
        p = path if path is not None else (":memory:" if store.path == ":memory:" else store.path + ".index")
        self.stale = False
        self.detached = False                            # serving a private in-memory copy while a peer holds the file
        self.path = p
        try:
            self.db = index.open_db(p)
            bad = self.damage() if p != ":memory:" else None     # a cheap integrity check before anything is trusted
            if bad:
                raise sqlite3.DatabaseError(f"index failed its integrity check: {bad}")
            self.catch_up()
        except sqlite3.DatabaseError as e:              # derived data that cannot be read never blocks the campaign:
            self._replace(p, e, force=isinstance(e, sqlite3.DatabaseError) and "integrity check" in str(e))
        except UnicodeDecodeError as e:                 # a damaged schema page: SQLite's own error text is not even UTF-8
            self._replace(p, sqlite3.DatabaseError(f"index failed its integrity check: undecodable schema ({e.reason})"), force=True)

    def _corrupt(self, err: Exception) -> bool:
        """Real corruption only: not-a-database, malformed, or a failed quick_check; never a lock or a busy peer."""
        msg = str(err).lower()
        if "not a database" in msg or "malformed" in msg:
            return True
        if isinstance(err, sqlite3.OperationalError):    # locked, busy, readonly, disk I/O: the file may be fine
            try:
                return self.db.execute("PRAGMA quick_check").fetchone()[0] != "ok"
            except Exception:                           # noqa: BLE001 - cannot tell: leave the file alone
                return False
        return True

    _TRANSIENT = ("locked", "busy", "readonly", "read-only", "disk is full", "database or disk is full", "unable to open",
                  "interrupted", "disk i/o")

    @classmethod
    def transient(cls, err: Exception) -> bool:
        """A lock, a busy peer, a read-only or full disk (the first database error in `err`'s chain): the file may be fine."""
        seen = set()
        while err is not None and id(err) not in seen and not isinstance(err, sqlite3.DatabaseError):
            seen.add(id(err))
            err = err.__cause__ or err.__context__
        return isinstance(err, sqlite3.OperationalError) and any(t in str(err).lower() for t in cls._TRANSIENT)

    def damage(self) -> str | None:
        """Why the index cannot be trusted, or None. quick_check walks the file's structure; `checksums` reads and decodes
        every row (a flipped byte inside a text value passes quick_check and fails only when read); the event table must
        hold exactly one row per event up to its seq (rows deleted behind the seq and anchor are caught here; a deleted
        row in another table is not, short of a full rebuild). A busy or locked file is not damage."""
        try:
            r = self.db.execute("PRAGMA quick_check").fetchone()[0]
            if r != "ok":
                return str(r)[:200]
            index.checksums(self.db)
            have = self.indexed_seq()                    # rows past the seq are a lag (a write the seq does not cover yet),
            n, hi = self.db.execute("SELECT count(*), max(seq) FROM event WHERE seq <= ?", (have,)).fetchone()   # not damage
            if have >= 0 and (n != have + 1 or hi != have):
                return f"event table holds {n} rows for seq {have}"
        except sqlite3.DatabaseError as e:
            if any(t in str(e).lower() for t in self._TRANSIENT) or isinstance(e, sqlite3.ProgrammingError):
                return None                              # a lock, or a closed handle: says nothing about the file
            return f"{type(e).__name__}: {e}"[:200]
        return None

    def heal(self, err: Exception) -> bool:
        """After an index query failed in play: if the index is damaged, move it aside and rebuild it from the event log.
        True if the failed work is worth retrying. A lock or a busy peer is never damage: nothing is moved aside or
        rebuilt on it; play goes on from a private in-memory copy and the file is taken back once it is free."""
        if self.transient(err):
            if self.path == ":memory:" or self.detached:
                return False
            self._serve_private()
            return True
        if self.path == ":memory:":
            bad = None
        else:
            bad = self.damage()
        if not bad:
            return False
        self._replace(self.path, sqlite3.DatabaseError(bad), force=True)
        return True

    def _replace(self, p: str, err: Exception, force: bool = False) -> None:
        corrupt = True if force else self._corrupt(err) if getattr(self, "db", None) is not None else "not a database" in str(err).lower()
        try:
            self.db.close()
        except Exception:                               # noqa: BLE001 - open_db itself may have failed
            pass
        if not corrupt:                                  # a busy index: serve from a private in-memory rebuild, file untouched
            self._serve_private(closed=True)
            return
        with _heal_lock(p):                              # one healer at a time, across threads and processes
            if p != ":memory:":
                try:                                     # a peer may have rebuilt it while this one waited for the lock
                    self.db = index.open_db(p)
                    if self.damage() is None:
                        return self._catch_up()
                except (sqlite3.DatabaseError, UnicodeDecodeError):
                    pass
                try:
                    self.db.close()
                except Exception:                        # noqa: BLE001
                    pass
            aside = f"{p}.corrupt-{int(time.time())}"
            if p != ":memory:":
                for suf in ("", "-wal", "-shm"):
                    if os.path.exists(p + suf):
                        os.replace(p + suf, aside + suf)
            self.db = index.open_db(p)
            rebuild(self.db, self.store)
        try:
            self.store.add_incident(f"index unreadable ({type(err).__name__}: {err}); moved to {os.path.basename(aside)} "
                                    f"and rebuilt from the event log"[:300], where="memory.open")
        except Exception:                               # noqa: BLE001 - the report is best effort
            pass

    def rewind(self, seq: int, state: dict) -> None:
        """Rebuild the index as it stood at `seq` (`state` is the projection there): /review plays the replacement turn against
        the world before the superseded turn, and nothing of that turn may be recalled while it does (docs/systems/65_review.md).
        A lagging index is ordinary: the next catch-up replays the tail from canon, so a review that ends without a commit
        loses nothing. Costs one rebuild of the history up to `seq`."""
        index.rebuild(self.db, state, self.store.events(0, seq))
        bind(self.db, self.store, seq)
        self.stale = False

    def indexed_seq(self) -> int:
        row = self.db.execute("SELECT value FROM meta WHERE key='seq'").fetchone()
        return int(row[0]) if row else -1

    def catch_up(self) -> None:
        if self.detached:                                # the file was held by a peer: take it back if it is free now
            if self._attach():
                return
            self._catch_up()                             # else the private copy follows the log (it cannot be locked)
            self.stale = True                            # and the file is tried again next time
            return
        try:
            self._catch_up()
        except sqlite3.DatabaseError as e:               # an unreadable index never blocks the campaign: rebuild from canon
            if self.transient(e) and self.path != ":memory:":
                return self._serve_private()             # a lock is not damage: play goes on from a private copy
            if not self.heal(e):
                raise

    def _serve_private(self, closed: bool = False) -> None:
        """A peer holds the index file (a lock, a busy writer): serve a private in-memory rebuild from the event log,
        leave the file untouched (never moved aside, never rebuilt over), and take the file back once it is free."""
        if not closed:
            try:
                self.db.close()
            except Exception:                            # noqa: BLE001
                pass
        self.db = index.open_db(":memory:")
        rebuild(self.db, self.store)
        self.detached = self.path != ":memory:"
        self.stale = self.detached

    ATTACH_BUSY_MS = 50

    def _attach(self) -> bool:
        """Reopen the index file after a lock, briefly (a peer still holding it costs one short wait, not a failed turn).
        True when the file is back in use and caught up to the log; damage found in it is healed as on open."""
        private, opened, bad, failed = self.db, None, None, False
        try:
            opened = index.open_db(self.path, busy_ms=self.ATTACH_BUSY_MS)
            self.db = opened
            bad = self.damage()
            if not bad:
                self._catch_up()
                self.db.execute("PRAGMA busy_timeout=5000")
        except sqlite3.Error as e:                       # still held: keep serving the private copy; else it is damage
            if self.transient(e) or isinstance(e, sqlite3.ProgrammingError):
                bad, failed = None, True
            else:
                bad = f"{type(e).__name__}: {e}"[:200]
        if bad or failed:
            if opened is not None:
                try:
                    opened.close()
                except Exception:                        # noqa: BLE001
                    pass
            self.db = private
            if not bad:
                return False
            self._replace(self.path, sqlite3.DatabaseError(f"index failed its integrity check: {bad}"), force=True)
            self.detached = False                        # damage, not a lock: moved aside and rebuilt, as on open
            self.stale = False
            return True
        private.close()
        self.detached = False
        self.stale = False
        return True

    def _catch_up(self) -> None:
        """Bring the index to the store head: rebuild if empty or ahead (a rolled-back write), written by another
        derivation or bound to another timeline (`bound`), else replay the tail. A tail the store cannot project from a
        checkpoint (a bridged campaign whose index lags behind every kept checkpoint) is rebuilt instead."""
        head = self.store.head()[0]
        have = self.indexed_seq()
        ok = have <= head and bound(self.db, self.store, have)           # this derivation, this timeline (PER-03, PER-05)
        if have == head and not self.stale and ok:
            return
        if have < 0 or have > head or self.stale or not ok:
            rebuild(self.db, self.store)
        else:                                            # only the tail: state at `have` comes from a checkpoint
            try:
                state = self.store.state_at(have)
                triples = []
                for e in self.store.events(have + 1):
                    after = project.apply(state, e)
                    triples.append((state, after, e))
                    state = after
            except Exception:                            # noqa: BLE001 - no projection at `have`: rebuild from canon
                rebuild(self.db, self.store)
            else:
                if not self._apply(triples, have):       # someone else moved the index meanwhile: start again from it
                    self.stale = False
                    return self.catch_up()
                stamp_perceivers(self.store, triples=triples)
        self.stale = False

    def _apply(self, triples: list, base: int) -> bool:
        """Apply triples that follow index seq `base`, in one IMMEDIATE transaction that first re-reads the index seq, so
        two writers sharing the index can never interleave or move it backwards. False if the seq is no longer `base`."""
        self.db.execute("BEGIN IMMEDIATE")
        try:
            if self.indexed_seq() != base:
                self.db.rollback()
                return False
            for before, after, ev in triples:
                index.update(self.db, before, after, ev, tx=False)
            if triples:                                  # the new indexed seq is bound to the turn that holds it
                bind(self.db, self.store, triples[-1][2]["seq"], tx=False)
            self.db.commit()
            return True
        except BaseException:
            self.db.rollback()
            raise

    def after_commit(self, triples: list[tuple[dict, dict, dict]]) -> None:
        """Apply (before, after, event) triples of a committed turn. A late call (another writer has indexed past these
        events) is skipped; a gap is repaired from canon. A failure marks the index stale; it is rebuilt from canon on
        the next read, and the turn itself is unaffected."""
        if self.stale:
            self.catch_up()                             # a gap from an earlier failure is repaired before anything new
            return
        if not triples:
            return
        first, last = triples[0][2]["seq"], triples[-1][2]["seq"]
        stamped = False
        try:
            have = self.indexed_seq()
            if have >= last:                            # already indexed (a peer caught up past this turn)
                return stamp_perceivers(self.store, triples=triples)
            if have != first - 1 or not self._apply(triples, have):
                self.catch_up()                         # not contiguous: bring it to the head from canon
            else:                                       # beside the log (MEM7-10), from the rows just built: no second pass
                self.store.put_perceivers([(s, e, m) for e, s, m in self.db.execute(
                    "SELECT entity_id, seq, mode FROM observation WHERE seq BETWEEN ? AND ? ORDER BY seq", (first, last))])
                stamped = True
            if not stamped:
                stamp_perceivers(self.store, triples=triples)
        except Exception as e:                          # derived data must never block play
            if not stamped:
                try:
                    stamp_perceivers(self.store, triples=triples)
                except Exception:                       # noqa: BLE001 - best effort
                    pass
            if self.transient(e) and self.path != ":memory:" and not self.detached:
                try:                                    # a peer holds the file: serve a private copy, the file untouched
                    return self._serve_private()
                except Exception:                       # noqa: BLE001 - fall back to the stale mark below
                    pass
            self.stale = True
            if self.detached:
                return
            try:                                        # make the gap survive a restart: an index at -1 is rebuilt on open
                self.db.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('seq', '-1')")
                self.db.commit()
            except Exception:
                pass

    # ---------- engine memory (complete) ----------

    def history(self, entity: str, limit: int = 50) -> list[dict]:
        rows = self.db.execute(
            "SELECT e.seq, e.t_start, e.kind, e.summary, ee.role FROM event_entity ee JOIN event e ON e.seq = ee.seq "
            "WHERE ee.entity_id=? ORDER BY e.seq DESC LIMIT ?", (entity, limit)).fetchall()
        return [{"seq": r[0], "t": r[1], "kind": r[2], "summary": r[3], "role": r[4]} for r in rows]

    def fact_at(self, subject: str, attr: str, t: int) -> str | None:
        return index.true_at(self.db, subject, attr, t)

    # ---------- character memory (perceived, decaying) ----------

    def memories(self, npc: str, now: int, about: str | None = None, k: int = 5, traces: list[dict] = ()) -> list[Memory]:
        """What `npc` can still recall, strongest first; optionally only events involving `about`."""
        q = ("SELECT o.seq, o.t, e.kind, e.summary, o.mode, o.salience FROM observation o JOIN event e ON e.seq = o.seq "
             "WHERE o.entity_id=?")
        args: list = [npc]
        if about:
            q += " AND o.seq IN (SELECT seq FROM event_entity WHERE entity_id=?)"
            args.append(about)
        traced = {t["cause"] for t in traces}
        out = []
        for seq, t, kind, summary, mode, sal in self.db.execute(q + " ORDER BY o.seq DESC LIMIT 400", args):
            s = strength(mode, sal or 0, now - t, seq in traced)
            if s >= MR["recall_threshold"] and kind not in ("roll", "claim"):
                out.append(Memory(seq, t, kind, summary, mode, s))
        out.sort(key=lambda m: (-m.strength, -m.seq))
        return out[:k]

    def witnessed(self, entity: str, seq: int) -> str | None:
        row = self.db.execute("SELECT mode FROM observation WHERE entity_id=? AND seq=?", (entity, seq)).fetchone()
        return row[0] if row else None
