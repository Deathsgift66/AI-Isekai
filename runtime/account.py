"""Account usage ledger (docs/proposals/account_ledger_v1.md).

One SQLite file per account, separate from the per-campaign files, records every request the account makes, in every
campaign, with its classification under the owner's table (2026-11-05): a campaign-turn counter (the 120,000-turn
support commitment) and a billable counter (the monthly AI allowance shared by all campaigns of the account). It also
holds the /renarrate allowance, the Genesis credits, the provider cost of every model call and the reconciliation
hooks. It is operator data, never campaign canon: nothing here is read by replay or projection.

Exactly once across the two stores: `play` reserves the allowance (an `open` ledger row keyed by request_id, with a
hold) before any model call; the campaign commits the turn with its meter row and request row in one transaction
(store.commit_turn); the account then settles the open row from the campaign's committed rows. Settlement is
idempotent: a request's commit is settled by exactly one row (unique index on committed rows) and each campaign usage
row is claimed by exactly one ledger row. `reconcile` finishes whatever a crash left open and bills any committed
campaign request the account never saw.

A request id names one operation of one campaign: retries are recognised only within the campaign that first used the
id, and the same id sent from another campaign of the account is refused before it runs (free, recorded, alerted), so
it can neither inherit that campaign's billing (a free "replay") nor disturb it.

Integration is a wrapper around Game.play, not a change to the turn: `Account.play(game, text, request_id)`.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sqlite3
import time
import uuid
import weakref
from contextlib import contextmanager
from pathlib import Path

from . import llm

AR = json.loads((Path(__file__).resolve().parents[1] / "rules" / "account.json").read_text())

DDL = """
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS campaign(campaign_id TEXT PRIMARY KEY, path TEXT, attached_at REAL NOT NULL, scanned_to REAL NOT NULL,
  deleted_at REAL);
CREATE TABLE IF NOT EXISTS ledger(request_id TEXT NOT NULL, attempt INTEGER NOT NULL, campaign_id TEXT, period TEXT NOT NULL,
  day TEXT NOT NULL, at REAL NOT NULL, started_real REAL NOT NULL, input TEXT NOT NULL, state TEXT NOT NULL, hold TEXT,
  class TEXT, campaign_turn INTEGER NOT NULL DEFAULT 0, billable INTEGER NOT NULL DEFAULT 0, renarrate INTEGER NOT NULL DEFAULT 0,
  assist INTEGER NOT NULL DEFAULT 0, committed INTEGER NOT NULL DEFAULT 0, turn INTEGER, tokens INTEGER NOT NULL DEFAULT 0,
  usd REAL NOT NULL DEFAULT 0, reason TEXT, settled_at REAL, settled_by TEXT, PRIMARY KEY(request_id, attempt));
CREATE UNIQUE INDEX IF NOT EXISTS ledger_once ON ledger(request_id) WHERE committed = 1;
CREATE INDEX IF NOT EXISTS ledger_period ON ledger(period);
CREATE INDEX IF NOT EXISTS ledger_at ON ledger(at);
CREATE INDEX IF NOT EXISTS ledger_day ON ledger(day);
CREATE INDEX IF NOT EXISTS ledger_campaign ON ledger(campaign_id);
CREATE INDEX IF NOT EXISTS ledger_open ON ledger(state) WHERE state = 'open';
CREATE TABLE IF NOT EXISTS usage_claim(campaign_id TEXT NOT NULL, usage_id INTEGER NOT NULL, request_id TEXT NOT NULL,
  attempt INTEGER NOT NULL, PRIMARY KEY(campaign_id, usage_id)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS provider_call(request_id TEXT NOT NULL, attempt INTEGER NOT NULL, n INTEGER NOT NULL, campaign_id TEXT,
  at REAL NOT NULL, day TEXT NOT NULL, model TEXT, purpose TEXT, input_tokens INTEGER, cache_read_tokens INTEGER,
  cache_write_tokens INTEGER, output_tokens INTEGER, cost_usd REAL, est_usd REAL, simulated INTEGER, unpriced INTEGER,
  provider_request_id TEXT, latency_ms INTEGER, outcome TEXT, PRIMARY KEY(request_id, attempt, n));
CREATE INDEX IF NOT EXISTS provider_call_day ON provider_call(day);
CREATE TABLE IF NOT EXISTS genesis(genesis_id TEXT PRIMARY KEY, period TEXT NOT NULL, state TEXT NOT NULL, campaign_id TEXT,
  regenerates TEXT, charged INTEGER NOT NULL DEFAULT 0, started_at REAL NOT NULL, finished_at REAL, reason TEXT,
  attempts INTEGER NOT NULL DEFAULT 0, kept TEXT);
CREATE TABLE IF NOT EXISTS reconciliation(day TEXT PRIMARY KEY, at REAL NOT NULL, report TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS safety_hold(campaign_id TEXT PRIMARY KEY, locked INTEGER NOT NULL DEFAULT 0, cooldown_until REAL,
  seen INTEGER NOT NULL DEFAULT 0, after INTEGER NOT NULL DEFAULT 0, at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS safety_action(id INTEGER PRIMARY KEY, at REAL NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL,
  campaign_id TEXT, reason TEXT, detail TEXT NOT NULL);
CREATE TRIGGER IF NOT EXISTS safety_action_no_update BEFORE UPDATE ON safety_action
  BEGIN SELECT RAISE(ABORT, 'the account safety log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS safety_action_no_delete BEFORE DELETE ON safety_action
  BEGIN SELECT RAISE(ABORT, 'the account safety log is append-only'); END;
"""
LEDGER_KEYS = ("request_id", "attempt", "campaign_id", "period", "day", "at", "input", "state", "hold", "class", "campaign_turn",
               "billable", "renarrate", "assist", "committed", "turn", "tokens", "usd", "reason", "settled_at", "settled_by")
SCENE_CLASSES = ("gameplay_ai", "local_action", "observation")
FOREIGN_ID = "request id of another campaign: "   # reason prefix: an id first used, or first committed, in another campaign


class Unconfigured(Exception):
    """The tier's monthly allowance is not set (an owner TODO in rules/account.json): gameplay fails closed."""


class GenesisRefused(Exception):
    """No Genesis credit is left this month, or another opening is still open."""


def _merge(base: dict, over: dict | None) -> dict:
    out = dict(base)
    for k, v in (over or {}).items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def _epoch(iso: str) -> float:
    return dt.datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()


def command_of(text: str) -> str | None:
    """The command a request names, or None for gameplay input. `/do <action>` is gameplay, as in the turn engine. Read from
    the line the engine will run (security.clean_input: NFKC, invisible characters, tabs), never the raw text, so admission
    and the engine always see the same command (PR 1 review)."""
    from . import review as RV, security as SEC
    t = SEC.clean_input(text or "")[0]
    if not t.startswith("/") or re.match(r"/do\s+\S", t, re.I):
        return None
    if RV.is_review(t):                                  # routed at a word boundary (review._CMD), not at the first space
        return re.match(r"/(\w+)", t).group(1).lower()
    return t[1:].partition(" ")[0].lower()


# ---------- classification (a pure reading of the campaign store) ----------

def _usage(store, request_id: str) -> list[dict]:
    keys = ("id", "turn", "purpose", "outcome", "tokens", "cost_usd")
    q = ("SELECT id, turn, purpose, outcome, coalesce(input_tokens,0)+coalesce(cache_read_tokens,0)+coalesce(cache_write_tokens,0)"
         "+coalesce(output_tokens,0), coalesce(cost_usd,0) FROM usage WHERE request_id=? ORDER BY id")
    return [dict(zip(keys, r)) for r in store.db.execute(q, (request_id,))]


def _acted(store, turn: int, meta: dict, rules: dict) -> bool:
    """The player's action changed the world or advanced time: the turn's authorisation ledger (R7-I, scene meta) holds
    an event authorised by the action itself, not by the world's own simulation. Scenes older than the ledger fall back
    to the events: any change or any span of game time."""
    rows = meta.get("authority")
    if rows is not None:
        return any(r.get("authoriser") in rules["action_authorisers"] for r in rows)
    evs = [json.loads(b) for (b,) in store.db.execute("SELECT body FROM event WHERE turn=?", (turn,))]
    return any(e.get("changes") or e.get("t_end", 0) > e.get("t_start", 0) for e in evs)


def forced(cls: str, reason: str, rules: dict = AR) -> dict:
    """A classification decided without a terminal campaign row (a request abandoned in flight, or rejected as a duplicate)."""
    ct, bill = rules["classes"][cls]
    return {"class": cls, "campaign_turn": ct, "billable": bill, "renarrate": 0, "committed": False, "turn": None, "ai": 0,
            "reason": reason}


def classify(store, request_id: str, command: str | None = None, live_kind: str | None = None, rules: dict = AR) -> dict | None:
    """The owner's classification of one request, read from the campaign store alone (so a live settlement and a
    reconciliation after a crash reach the same answer). None while the campaign still has the request in flight.
    `command` is the command the request named (None for gameplay; unknown for a request the account never saw);
    `live_kind` is the TurnResult kind when the caller saw the answer (it only matters when no request row exists)."""
    ok = set(rules["ai_ok_outcomes"])

    def out(cls, reason, *, committed=False, turn=None, ai=0, renarrate=0):
        ct, bill = rules["classes"][cls]
        return {"class": cls, "campaign_turn": ct, "billable": bill, "renarrate": renarrate, "committed": committed,
                "turn": turn, "ai": ai, "reason": reason}
    row = store.db.execute("SELECT state, reason, response, turn FROM request WHERE request_id=?", (request_id,)).fetchone()
    if row is None:
        if live_kind == "limit":
            return out("rate_limited", "refused by the campaign rate limit before it was registered")
        return out("failed", "never reached the campaign" if live_kind is None else f"ended before the campaign registered it ({live_kind})")
    state, why, response, turn = row
    usage = _usage(store, request_id)
    if state == "received":
        return None
    if state == "failed":
        ai = sum(u["outcome"] in ok for u in usage)
        if why == "refused: ai_required":
            return out("exhausted", "needs AI narration while the monthly allowance is used up; nothing was committed", ai=ai)
        if (why or "").startswith("refused"):
            return out("rate_limited", f"campaign {why}", ai=ai)
        return out("failed", why or "failed", ai=ai)
    resp = json.loads(response) if response else {}
    scene = store.db.execute("SELECT turn, meta FROM scene WHERE request_id=?", (request_id,)).fetchone()
    if scene is not None:                                # a played turn: committed with its meter row
        t = scene[0]
        meta = store._full_meta(t, scene[1]) if hasattr(store, "_full_meta") else json.loads(scene[1])   # compacted rows keep it in the archive
        if (meta.get("review") or {}).get("free"):       # a free reinterpretation (/review, phase 65): a turn of the campaign, never billed
            ai = sum(u["outcome"] in ok for u in usage if u["turn"] == t)
            return out("review_free", f"turn {t} redoes turn {meta['review'].get('superseded_turn')} as a free reinterpretation",
                       committed=True, turn=t, ai=ai)
        ai = sum(u["outcome"] in ok for u in usage if u["turn"] == t)
        if ai:
            return out("gameplay_ai", f"turn {t} narrated with {ai} model call(s)", committed=True, turn=t, ai=ai)
        if _acted(store, t, meta, rules):
            return out("local_action", f"turn {t} with no model call; the action changed the world or advanced time",
                       committed=True, turn=t)
        return out("observation", f"turn {t} with no model call; an observation that changed nothing", committed=True, turn=t)
    ai = sum(u["outcome"] in ok for u in usage)
    kind = resp.get("kind")
    if any(u["purpose"] == "renarrate" and u["outcome"] in ok for u in usage):
        return out("renarrate", f"re-narration of turn {resp.get('turn')}", committed=True, turn=resp.get("turn"), ai=ai, renarrate=1)
    if command == "cancel":
        return out("cancelled", "cancelled by the player; nothing was done", committed=True)
    if kind == "confirm":
        return out("confirm", "confirmation requested; nothing was done yet", committed=True, ai=ai)
    if kind == "clarify":
        return out("clarify", "clarification requested; nothing was done", committed=True, ai=ai)
    if kind == "limit":
        return out("rate_limited", f"{'/' + command if command else 'request'} refused by a campaign limit", committed=True, ai=ai)
    if kind == "error":
        return out("failed", f"{'/' + command if command else 'request'} refused: {resp.get('text', '')[:120]}", committed=True, ai=ai)
    if ai and command in rules["disclose_commands"]:
        return out("ai_command", f"/{command} used a model after the charge was disclosed and accepted", committed=True, ai=ai)
    label = f"/{command}" if command else "command"
    if command == "renarrate":
        return out("free_command", "/renarrate answered without a re-narration", committed=True, ai=ai)
    return out("free_command", f"{label} answered locally", committed=True, ai=ai)


# ---------- provider recorder ----------

class Recorder:
    """Wraps a game's provider and keeps every model call of the current request (its provider request id, tokens and
    cost), independently of what the campaign bills the player. While `blocked`, no call reaches the provider."""

    def __init__(self, inner):
        self.inner = inner
        self.log: list | None = None
        self.blocked = False

    def complete(self, req):
        if self.blocked:
            raise llm.ProviderError("account: the monthly AI allowance is used up", retryable=False)
        try:
            r = self.inner.complete(req)
        except Exception as e:
            if self.log is not None:
                self.log.append((req, None, f"{type(e).__name__}"))
            raise
        if self.log is not None:
            self.log.append((req, r, None))
        return r

    def __getattr__(self, name):
        return getattr(self.inner, name)


# ---------- the account ----------

class Account:
    def __init__(self, path, account_id: str, tier: str, now_fn, rules: dict | None = None):
        self.rules = _merge(AR, rules)
        tier = self.rules["tier_aliases"].get(tier, tier)
        if tier not in self.rules["tiers"]:
            raise ValueError(f"unknown tier {tier!r}")
        self.account_id, self.tier, self.now_fn = account_id, tier, now_fn
        self.path = str(path)
        from . import security as SEC
        created = SEC.ensure_private(self.path)          # the ledger is owner-only (0600), like the campaigns
        self.db = sqlite3.connect(self.path, isolation_level=None, check_same_thread=False, timeout=30)
        if self.path != ":memory:":
            self.db.execute("PRAGMA journal_mode=WAL")
        if created:
            SEC.private_side_files(self.path)
        self.db.execute("PRAGMA busy_timeout=30000")
        self.db.executescript(DDL)
        self._games: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()   # game -> campaign id; never id(game), which Python reuses
        with self.tx() as db:
            have = self._meta("account")
            if have is None:
                db.execute("INSERT INTO meta VALUES ('account', ?)", (json.dumps({"account_id": account_id, "tier": tier}),))
            elif have["account_id"] != account_id:
                raise ValueError(f"{self.path} belongs to account {have['account_id']}")
            elif have.get("tier") != tier:
                db.execute("UPDATE meta SET value=? WHERE key='account'", (json.dumps({"account_id": account_id, "tier": tier}),))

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

    def _meta(self, key, default=None):
        row = self.db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def _set_meta(self, key, value):
        self.db.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", (key, json.dumps(value)))

    # ---------- time ----------

    def _now(self) -> tuple[float, str, str]:
        iso = self.now_fn()
        return _epoch(iso), ("trial" if self.tier_config().get("lifetime") else iso[:7]), iso[:10]

    def _period_at(self, epoch: float) -> tuple[str, str]:
        """(billing period, UTC day) of a moment: the lifetime period for a trial, else its month."""
        iso = dt.datetime.fromtimestamp(epoch, dt.UTC).strftime("%Y-%m-%d")
        return ("trial" if self.tier_config().get("lifetime") else iso[:7]), iso

    @staticmethod
    def _renewal(period: str) -> str:
        if period == "trial":
            return "your subscription starts"
        y, m = int(period[:4]), int(period[5:7])
        nxt = dt.date(y + (m == 12), m % 12 + 1, 1)
        return nxt.strftime("%-d %B %Y")

    # ---------- campaigns ----------

    def attach(self, game) -> str:
        """Register a campaign with this account and record its model calls. Idempotent. The campaign is bound to this
        account (store.bind_account: the account id goes into its head MAC); a campaign bound to another account raises
        ValueError and is not attached."""
        cid = self._games.get(game)
        if cid is None:
            game.store.bind_account(self.account_id)
        if not isinstance(game.provider, Recorder):
            game.provider = Recorder(game.provider)
        if cid is None:
            cid = game.store.get_meta("campaign_id") or game.store.campaign_id()
            with self.tx() as db:
                db.execute("INSERT OR IGNORE INTO campaign(campaign_id, path, attached_at, scanned_to) VALUES (?,?,?,?)",
                           (cid, game.store.path, time.time(), time.time()))
            self._games[game] = cid
        return cid

    # ---------- the safety lock follows the account (phase 49; 2026-11-22) ----------

    def _safety_sync(self, store, campaign_id: str) -> None:
        """Carry a campaign's safety lock or cooldown (safety.state, from that campaign's own record) into the account. Only
        ever raises the account's hold: a hold is cleared by `safety_unlock` alone, never by a campaign file that stops
        showing it (a deleted or rewritten file, a new campaign). Incidents at or below the hold's `after` mark were
        reviewed by an account unlock and do not count again."""
        from . import safety as SAF
        db = getattr(store, "db", None)
        if db is None or not SAF._has(db):
            return
        # The hold is read, merged and written under one write lock (BEGIN IMMEDIATE): a sync that read before another
        # connection persisted a lock or a longer cooldown would otherwise write its stale view over it (PR 1 review).
        with self.tx() as d:
            row = d.execute("SELECT locked, cooldown_until, seen, after FROM safety_hold WHERE campaign_id=?", (campaign_id,)).fetchone()
            locked0, until0, seen0, after = row if row else (0, None, 0, 0)
            seen = db.execute("SELECT coalesce(max(id), 0) FROM safety_incident").fetchone()[0]
            s = SAF.state(store, after=after)
            locked = int(bool(locked0) or bool(s["locked"]))
            until = max([u for u in (until0, s["cooldown_until"]) if u is not None], default=None)
            if row and (locked, until, max(seen, seen0)) == (locked0, until0, seen0):
                return
            if not row and not locked and until is None and not seen:
                return
            d.execute("INSERT INTO safety_hold(campaign_id, locked, cooldown_until, seen, after, at) VALUES (?,?,?,?,?,?) "
                      "ON CONFLICT(campaign_id) DO UPDATE SET locked=excluded.locked, cooldown_until=excluded.cooldown_until, "
                      "seen=max(seen, excluded.seen), at=excluded.at", (campaign_id, locked, until, seen, after, SAF.now_fn()))
            if (locked and not locked0) or (until is not None and until != until0):
                self._safety_action(d, "system", "lock" if locked and not locked0 else "cooldown", campaign_id,
                                    detail={"cooldown_until": until, "incident": seen})

    def _safety_action(self, db, actor: str, action: str, campaign_id=None, reason: str = "", detail: dict | None = None) -> None:
        from . import safety as SAF
        db.execute("INSERT INTO safety_action(at, actor, action, campaign_id, reason, detail) VALUES (?,?,?,?,?,?)",
                   (SAF.now_fn(), str(actor)[:200], action, campaign_id, (reason or "")[:1000], json.dumps(detail or {}, sort_keys=True)))

    def safety_hold(self, now: float | None = None) -> dict:
        """{locked, cooldown_until, reason} for the whole account: locked while any of its campaigns' holds is locked, cooled
        down until the latest cooldown of any of them."""
        from . import safety as SAF
        now = SAF.now_fn() if now is None else now
        locked, until = self.db.execute("SELECT coalesce(max(locked), 0), max(cooldown_until) FROM safety_hold").fetchone()
        if until is not None and until <= now:
            until = None
        return {"locked": bool(locked), "cooldown_until": until, "reason": "locked" if locked else "cooldown" if until else None}

    def safety_unlock(self, actor: str, reason: str) -> None:
        """Operator-side only (no player command reaches it): clears the account's lock and cooldown, recorded with who and
        why. Incidents already seen stay reviewed; a new one locks again. A campaign's own lock is cleared in that campaign
        (safety.unlock), as before."""
        if not actor or not reason:
            raise ValueError("an unlock needs who and why")
        with self.tx() as d:
            d.execute("UPDATE safety_hold SET locked=0, cooldown_until=NULL, after=seen, at=?", (time.time(),))
            self._safety_action(d, actor, "unlock", None, reason)

    def safety_actions(self) -> list[dict]:
        keys = ("id", "at", "actor", "action", "campaign_id", "reason", "detail")
        return [dict(zip(keys, r)) for r in self.db.execute(f"SELECT {', '.join(keys)} FROM safety_action ORDER BY id")]

    def delete_campaign(self, campaign_id: str) -> None:
        """The campaign file may go; its ledger rows stay (legal retention) and no Genesis credit comes back."""
        with self.tx() as db:
            db.execute("INSERT OR IGNORE INTO campaign(campaign_id, path, attached_at, scanned_to) VALUES (?,?,?,?)",
                       (campaign_id, None, time.time(), time.time()))
            db.execute("UPDATE campaign SET deleted_at=coalesce(deleted_at, ?) WHERE campaign_id=?", (time.time(), campaign_id))

    def campaigns(self) -> list[dict]:
        keys = ("campaign_id", "path", "attached_at", "scanned_to", "deleted_at")
        return [dict(zip(keys, r)) for r in self.db.execute(f"SELECT {', '.join(keys)} FROM campaign ORDER BY attached_at")]

    # ---------- allowances ----------

    def tier_config(self) -> dict:
        """The tier as configured: price and monthly turns from rules/pricing.json (one source), Genesis credits, trial
        terms and overrides from rules/account.json (an override wins, so an unset allowance can be stated as null)."""
        base = llm.PRICING["tiers"].get(self.tier, {})
        cfg = {"usd": base.get("usd"), "monthly_ai_turns": base.get("turns")}
        return cfg | self.rules["tiers"][self.tier]

    def allowance(self) -> int | None:
        return self.tier_config().get("monthly_ai_turns")

    def _billed_and_held(self, period: str) -> tuple[int, int]:
        b = self.db.execute("SELECT coalesce(sum(billable),0) FROM ledger WHERE period=?", (period,)).fetchone()[0]
        h = self.db.execute("SELECT count(*) FROM ledger WHERE period=? AND state='open' AND hold='turn'", (period,)).fetchone()[0]
        return b, h

    def _exhausted(self, period: str) -> bool:
        allow = self.allowance()
        if allow is None:
            raise Unconfigured(f"tier {self.tier}: the monthly AI allowance is not configured (rules/account.json)")
        b, h = self._billed_and_held(period)
        return b + h >= allow

    def _renarrate_used(self, day: str) -> int:
        return self.db.execute("SELECT coalesce(sum(renarrate),0) + coalesce(sum(state='open' AND hold='renarrate'),0) "
                               "FROM ledger WHERE day=?", (day,)).fetchone()[0]

    def _rate_refusal(self, at: float, day: str) -> str | None:
        r = self.rules["rate"] | self.tier_config().get("rate", {})
        n, free = self.db.execute("SELECT count(*), coalesce(sum(billable=0),0) FROM ledger WHERE at > ? AND class IS NOT 'rate_limited'",
                                  (at - 60,)).fetchone()
        if n >= r["requests_per_minute"]:
            return f"account rate limit: {r['requests_per_minute']} requests a minute"
        if free >= r["free_per_minute"]:
            return f"account rate limit: {r['free_per_minute']} free operations a minute"
        daily = self.db.execute("SELECT coalesce(sum(billable=0),0) FROM ledger WHERE day=? AND class IS NOT 'rate_limited'",
                                (day,)).fetchone()[0]
        if daily >= r["free_per_day"]:
            return f"account rate limit: {r['free_per_day']} free operations a day"
        return None

    def usage(self, period: str | None = None) -> dict:
        _, cur, day = self._now()
        period = period or cur
        b, h = self._billed_and_held(period)
        allow = self.allowance()
        assist, turns = self.db.execute("SELECT coalesce(sum(assist),0), coalesce(sum(campaign_turn),0) FROM ledger WHERE period=?",
                                        (period,)).fetchone()
        return {"period": period, "allowance": allow, "billable": b, "held": h, "left": None if allow is None else max(0, allow - b - h),
                "campaign_turns": turns, "renarrate_today": self._renarrate_used(day), "assist": assist,
                "assist_budget": None if allow is None else int(allow * self.rules["assist_fraction"])}

    def campaign_turns(self, campaign_id: str) -> int:
        """Lifetime campaign turns (the 120,000-turn support commitment), independent of any month's allowance."""
        return self.db.execute("SELECT coalesce(sum(campaign_turn),0) FROM ledger WHERE campaign_id=?", (campaign_id,)).fetchone()[0]

    # ---------- the request ----------

    def _id_owner(self, request_id: str):
        """The campaign a request id belongs to: the one of its first ledger row (None if the id is new; a Genesis row
        made before its campaign existed has no campaign, and so belongs to none that plays)."""
        row = self.db.execute("SELECT campaign_id FROM ledger WHERE request_id=? ORDER BY attempt LIMIT 1", (request_id,)).fetchone()
        return None if row is None else (row[0] or "")

    def _next_attempt(self, request_id: str) -> int:
        return 1 + (self.db.execute("SELECT max(attempt) FROM ledger WHERE request_id=?", (request_id,)).fetchone()[0] or 0)

    def _record(self, request_id, campaign_id, inp, cls, reason, at, period, day) -> int:
        """A request refused before it reached the campaign: recorded, settled, free."""
        ct, bill = self.rules["classes"][cls]
        a = self._next_attempt(request_id)
        self.db.execute("INSERT INTO ledger(request_id, attempt, campaign_id, period, day, at, started_real, input, state, class,"
                        " campaign_turn, billable, reason, settled_at, settled_by) VALUES (?,?,?,?,?,?,?,?,'settled',?,?,?,?,?,'account')",
                        (request_id, a, campaign_id, period, day, at, time.time(), inp, cls, ct, bill, reason, at))
        return a

    def play(self, game, text: str, request_id: str | None = None, accept_charge: bool = False):
        """Game.play under the account: rate limits, the shared allowance, the /renarrate allowance and disclosure are
        decided before the game runs (and before any model call); the outcome is settled from the campaign's committed
        rows after it. Every request leaves exactly one ledger row per attempt."""
        from .turn import TurnResult
        rid = request_id or str(uuid.uuid4())
        cid = self.attach(game)
        game.account_id = self.account_id                # phase 49: the safety record names the account
        cmd = command_of(text)
        inp = "text" if cmd is None else f"/{cmd}"
        at, period, day = self._now()
        R = self.rules
        disclosed = cmd in R["disclose_commands"]
        metered_cmd = disclosed and accept_charge               # a command that may use a model, its charge accepted
        review = cmd in ("review", "reinterpret")              # phase 65: a reinterpretation plays a turn, so it is held like one
        if cmd is None and not review:                          # the yes (or amount) that answers a question a review asked
            from . import review as RV                          # plays that review: it is the review, credit and all
            review = RV.answers_pending(game.store.get_meta("pending_confirm"), text)
        metered = cmd is None or metered_cmd or review
        # A retry of a request this campaign already committed is answered from its stored response by game.play (which
        # still checks the payload fingerprint) and uses no allowance, so the allowance refusals below do not apply to it.
        replay = game.store.request_state(rid) == "committed"
        block = False
        from . import safety as SAF
        self._safety_sync(game.store, cid)                     # a campaign locked before (or outside) the account locks it now
        with self.tx():
            why = self._rate_refusal(at, day)
            if why:
                self._record(rid, cid, inp, "rate_limited", why, at, period, day)
                return TurnResult("limit", "Too many requests on this account just now; please slow down.")
            sh = self.safety_hold()
            if (sh["locked"] or sh["cooldown_until"]) and cmd not in SAF.SF["locked_commands_allowed"]:
                # Phase 49 across campaigns: a locked or cooled-down account plays nothing in any campaign, a new one included.
                # Refused before the game runs: no event, no model call, free (recorded like any refused request).
                self._record(rid, cid, inp, "rejected", f"account safety {sh['reason']}", at, period, day)
                return TurnResult("safety", SAF.MSG["locked"] if sh["locked"] else SAF.MSG["cooldown"])
            hold = None
            owner = self._id_owner(rid)
            if owner is not None and owner != cid:
                # A request id names one operation of one campaign. Another campaign's id is never this campaign's retry:
                # refused before anything runs (free, recorded), so it can neither inherit nor disturb the other's billing.
                self._record(rid, cid, inp, "rejected", f"{FOREIGN_ID}first used by campaign {owner}; nothing was run",
                             at, period, day)
                self._alert(f"request id reused across campaigns (first used by {owner}, now {cid}); refused", rid)
                return TurnResult("error", "That request id was already used in another of your campaigns, so nothing "
                                           "was done. Please send the action again (a new request id is needed).")
            if self.lapsed() and (metered or cmd == "renarrate" or cmd in R["canon_write_commands"]):
                self._record(rid, cid, inp, "archived", "subscription lapsed: campaigns are archived (read and export only)", at, period, day)
                return TurnResult("limit", "Your subscription has lapsed, so your campaigns are archived: you can read and export "
                                           "them, and resubscribing restores play exactly where you left it.")
            if cmd == "renarrate":
                cap = R["renarrate_per_day"]
                if not replay and self._renarrate_used(day) >= cap:
                    self._record(rid, cid, inp, "rate_limited", f"renarrate daily allowance used ({cap} a day, account-wide)", at, period, day)
                    return TurnResult("limit", f"You can re-narrate at most {cap} scenes a day across your campaigns; it renews tomorrow.")
                if not replay and not R["renarrate_when_exhausted"] and self._exhausted(period):
                    self._record(rid, cid, inp, "exhausted", "monthly AI allowance used; /renarrate is held with it", at, period, day)
                    return TurnResult("limit", self._exhausted_text(period))
                hold = "renarrate"
            elif disclosed and not accept_charge:
                allow = self.allowance()
                left = "none" if allow is None else max(0, allow - sum(self._billed_and_held(period)))
                self._record(rid, cid, inp, "disclosure", f"/{cmd} may use a model: charge disclosed, not yet accepted", at, period, day)
                return TurnResult("confirm", f"/{cmd} needs the AI narrator and uses 1 turn of your monthly allowance ({left} left). "
                                             "Send it again to accept the charge.")
            if metered or cmd in R["canon_write_commands"]:
                if self._exhausted(period) and not replay:
                    # A free reinterpretation (a /review the campaign's own free credit pays for) is never billed, so a spent
                    # monthly allowance does not stop it; review.run refuses only a PAID review with no turns left. The
                    # settled request classifies the same way (`review_free`, billable 0), read from the scene.
                    from . import review as RV
                    if review and RV.free_left(game.store) > 0 and (cmd is None or RV.runs_reinterpretation(game, rid)):
                        pass                                    # not a /review that only answers an ordinary open question
                    elif R["exhaustion_mode"] == "local_only" and not metered_cmd:
                        block = cmd is None or review           # gameplay with no model call; a canon write runs as usual
                    else:
                        self._record(rid, cid, inp, "exhausted", f"monthly AI allowance used ({R['exhaustion_mode']})", at, period, day)
                        return TurnResult("limit", self._exhausted_text(period))
                elif metered:
                    hold = "turn"
            if hold and self.db.execute("SELECT 1 FROM ledger WHERE request_id=? AND campaign_id IS ? AND state='open' "
                                        "AND hold IS NOT NULL", (rid, cid)).fetchone():
                hold = None                                     # a retry of a request already holding its reservation
            attempt = self._next_attempt(rid)
            self.db.execute("INSERT INTO ledger(request_id, attempt, campaign_id, period, day, at, started_real, input, state, hold)"
                            " VALUES (?,?,?,?,?,?,?,?,'open',?)", (rid, attempt, cid, period, day, at, time.time(), inp, hold))
        rec: Recorder = game.provider
        rec.log, calls = [], None
        # The borderline harm check may use its own provider (runtime/play.py hands it the live one): its calls are
        # recorded in the same log, so their provider request ids reach provider_call. It is never blocked: a spent
        # allowance must not switch off a safety check.
        # Always its own recorder, even over the narrator's provider: the narrator's is blocked when the allowance is spent.
        hc = getattr(game, "harm_checker", None)
        if hc is rec:
            hc = rec.inner
        if hc is not None and not isinstance(hc, Recorder):
            game.harm_checker = hc = Recorder(hc)
        hc_rec = hc if isinstance(hc, Recorder) else None
        if hc_rec is not None:
            hc_rec.log = rec.log
        saved = (game._breaker.get("open_until", 0.0), game.interpreter)
        if block:            # the engine's own no-model path (as with an open breaker); only a reflex-lane turn may commit
            rec.blocked, game._breaker["open_until"], game.interpreter, game.require_local = True, float("inf"), None, True
        game.account_admitted = True                        # the account's allowance decided admission (turn._play_line)
        try:
            r = game.play(text, rid)
        except Exception:
            calls = rec.log
            self._settle(game.store, cid, rid, attempt, live_kind=None, calls=calls)
            raise
        finally:
            game.account_admitted = False
            calls = rec.log if calls is None else calls
            rec.log = None
            if hc_rec is not None:
                hc_rec.log = None
            if block:
                rec.blocked, game.require_local = False, False
                game._breaker["open_until"], game.interpreter = saved
            self._safety_sync(game.store, cid)                 # an incident this request recorded holds the whole account
        if self._settle(game.store, cid, rid, attempt, live_kind=r.kind, calls=calls) == "exhausted":
            return TurnResult("limit", self._exhausted_text(period, local=True))   # the engine refused: it needs AI narration
        return r

    def _exhausted_text(self, period: str, local: bool = False) -> str:
        what = "Your free trial's AI turns are used up" if period == "trial" else "This month's AI allowance for your account is used up"
        when = "when your subscription starts" if period == "trial" else f"when the allowance renews on {self._renewal(period)}"
        return (f"{what}, and that needs the AI narrator. Your campaigns are saved exactly as they are, and AI play resumes "
                f"{when}." + (" Local actions (waiting, looking around, checking your things) still work, as do /recap, "
                              "/chronicle and /inspect." if local or self.rules["exhaustion_mode"] == "local_only"
                              else " Reading commands such as /recap, /chronicle and /inspect still work."))

    # ---------- subscription lapse and archival ----------

    def lapsed(self) -> bool:
        return (self._meta("subscription") or {}).get("status") == "lapsed"

    def lapse(self) -> None:
        """The subscription lapsed: campaigns are archived for `archive_months` (read and export; no play)."""
        with self.tx():
            if not self.lapsed():
                self._set_meta("subscription", {"status": "lapsed", "lapsed_at": self._now()[0], "notices": []})

    def resubscribe(self, tier: str | None = None) -> None:
        """Resubscribing within the archive period restores play in every archived campaign, unchanged."""
        with self.tx():
            self._set_meta("subscription", {"status": "active"})
            if tier:
                self.tier = self.rules["tier_aliases"].get(tier, tier)
                self._set_meta("account", {"account_id": self.account_id, "tier": self.tier})

    def archive_status(self) -> dict:
        """While lapsed: when the archive ends, and which deletion notices (90 and 30 days before) are due now. A notice
        is reported once; the export is offered with each notice."""
        sub = self._meta("subscription") or {}
        if sub.get("status") != "lapsed":
            return {"archived": False}
        at = self._now()[0]
        start = dt.datetime.fromtimestamp(sub["lapsed_at"], dt.UTC)
        y, m = divmod(start.month - 1 + self.rules["retention"]["archive_months"], 12)
        end = start.replace(year=start.year + y, month=m + 1, day=min(start.day, 28)).timestamp()
        days_left = (end - at) / 86400
        due = [d for d in self.rules["retention"]["notice_days"] if days_left <= d and d not in sub.get("notices", [])]
        if due:
            with self.tx():
                self._set_meta("subscription", sub | {"notices": sub.get("notices", []) + due})
        return {"archived": True, "archive_ends": dt.datetime.fromtimestamp(end, dt.UTC).strftime("%Y-%m-%d"),
                "days_left": max(0, int(days_left)), "notices_due": due, "offer_export": bool(due), "expired": days_left <= 0}

    # ---------- cost targets ----------

    def cost_report(self, period: str | None = None) -> dict:
        """Provider cost of ordinary gameplay per accepted turn (a committed campaign turn) against the owner's targets;
        Genesis is reported apart. List-price estimates (simulated calls included) until paid calls exist."""
        period = period or self._now()[1]
        turns = self.db.execute("SELECT coalesce(sum(campaign_turn),0) FROM ledger WHERE period=?", (period,)).fetchone()[0]
        # a live call's recorded provider cost (priced per cache TTL) wins; the list-price estimate is for simulated calls
        # and for a live call with no recorded cost (PR 1 review)
        usd = "coalesce(sum(CASE WHEN simulated=0 AND cost_usd > 0 THEN cost_usd ELSE coalesce(est_usd, cost_usd) END),0)"
        play = self.db.execute(f"SELECT {usd} FROM provider_call p WHERE EXISTS (SELECT 1 FROM ledger l WHERE "
                               "l.request_id=p.request_id AND l.attempt=p.attempt AND l.period=? AND l.class != 'genesis')",
                               (period,)).fetchone()[0]       # by attempt: a later month's replay of a request adds no cost
        gen = self.db.execute(f"SELECT {usd} FROM provider_call WHERE request_id IN "
                              "(SELECT genesis_id FROM genesis WHERE period=?)", (period,)).fetchone()[0]
        t = self.rules["cost_targets"]
        per = play / turns if turns else None
        return {"period": period, "accepted_turns": turns, "gameplay_usd": round(play, 6), "usd_per_accepted_turn": per,
                "target": t["blended_usd_per_accepted_turn"], "stretch": t["stretch_usd_per_accepted_turn"],
                "within_target": None if per is None else per <= t["blended_usd_per_accepted_turn"], "genesis_usd": round(gen, 6)}

    # ---------- settlement ----------

    def _claim(self, store, campaign_id, request_id, attempt) -> tuple[int, float, int, list[int]]:
        """Claim the campaign usage rows of this request not yet claimed by another ledger row: (tokens, usd, model calls,
        the claimed usage ids)."""
        ok = set(self.rules["ai_ok_outcomes"])
        tokens, usd, calls, ids = 0, 0.0, 0, []
        for u in _usage(store, request_id):
            cur = self.db.execute("INSERT OR IGNORE INTO usage_claim VALUES (?,?,?,?)", (campaign_id, u["id"], request_id, attempt))
            if cur.rowcount:
                tokens, usd, calls = tokens + u["tokens"], usd + u["cost_usd"], calls + (u["outcome"] in ok)
                ids.append(u["id"])
        return tokens, round(usd, 8), calls, ids

    def _settle(self, store, campaign_id, request_id, attempt, live_kind=None, calls=None, c=None, by="live") -> str | None:
        """Settle one open ledger row from the campaign's committed rows. Idempotent; returns the class, or None if the
        campaign still has the request in flight (left open unless this is the live caller)."""
        row = self.db.execute("SELECT input, state FROM ledger WHERE request_id=? AND attempt=?", (request_id, attempt)).fetchone()
        if row is None or row[1] != "open":
            return None
        cmd = None if row[0] in ("text", "?") else row[0][1:]
        c = c or classify(store, request_id, cmd, live_kind, self.rules)
        at, period, _ = self._now()
        with self.tx() as db:
            if db.execute("SELECT state FROM ledger WHERE request_id=? AND attempt=?", (request_id, attempt)).fetchone()[0] != "open":
                return None                                     # settled meanwhile by another process
            if c is None:
                if by != "live":
                    return None
                c = forced("rejected", "the same request is in flight elsewhere", self.rules)
            owner = other = None
            if c["committed"]:
                owner = db.execute("SELECT attempt FROM ledger WHERE request_id=? AND campaign_id IS ? AND committed=1",
                                   (request_id, campaign_id)).fetchone()
                other = None if owner else db.execute("SELECT campaign_id FROM ledger WHERE request_id=? AND committed=1",
                                                      (request_id,)).fetchone()
            if owner:                                           # the commit is already settled: this attempt is a resend
                ct, bill = self.rules["classes"]["replayed"]
                c = dict(c, **{"class": "replayed", "campaign_turn": ct, "billable": bill, "renarrate": 0, "committed": False,
                               "reason": f"resend of a committed request (settled by attempt {owner[0]})"})
            elif other:
                # This campaign committed its own operation under an id another campaign's commit already settles (a
                # request that bypassed `play`, or one reserved before ids were scoped). It is billed on its own merits;
                # the one-commit-per-id index keeps the other's row, so this row is marked instead (late scan skips it).
                c = dict(c, committed=False, reason=f"{FOREIGN_ID}campaign {other[0]} committed it first; {c['reason']}"[:300])
                self._alert(f"request id committed in two campaigns ({other[0]} and {campaign_id}); billed in both", request_id)
            tokens, usd, claimed_ai, claimed_ids = self._claim(store, campaign_id, request_id, attempt)
            ok = set(self.rules["ai_ok_outcomes"])
            seen = [r for _, r, err in (calls or []) if r is not None and r.stop_reason in ok]
            unrecorded = max(0, len(seen) - claimed_ai)         # model calls the campaign never recorded as usage
            free = c["billable"] == 0 and c["class"] not in ("renarrate", "replayed")
            assist = (claimed_ai + unrecorded) if free else 0
            if unrecorded:
                self._alert(f"unexpected model call(s) in a {c['class']} request ({unrecorded}), not in the campaign's usage",
                            request_id)
            db.execute("UPDATE ledger SET state='settled', hold=NULL, class=?, campaign_turn=?, billable=?, renarrate=?, assist=?,"
                       " committed=?, turn=?, tokens=?, usd=?, reason=?, settled_at=?, settled_by=? WHERE request_id=? AND attempt=?",
                       (c["class"], c["campaign_turn"], c["billable"], c["renarrate"], assist, int(bool(c["committed"])), c["turn"],
                        tokens, usd, c["reason"], at, by, request_id, attempt))
            self._provider_rows(request_id, attempt, campaign_id, calls or [], at)
            if claimed_ids:                                     # paid calls the live log does not hold (reconcile after a crash,
                self._recovered_provider_rows(store, request_id, attempt, campaign_id, claimed_ids, at, calls or [])   # or a retry)
            if assist:
                u = self.usage(period)
                if u["assist_budget"] is not None and u["assist"] > u["assist_budget"]:
                    self._alert(f"assist budget exceeded in {period}: {u['assist']} of {u['assist_budget']}", request_id)
        return c["class"]

    def _provider_rows(self, request_id, attempt, campaign_id, calls, at) -> None:
        day = dt.datetime.fromtimestamp(at, dt.UTC).strftime("%Y-%m-%d")
        for n, (req, r, err) in enumerate(calls):
            u = r.usage if r is not None else llm.Usage()
            model = r.model if r is not None else req.model
            try:
                est = llm.price(model, u)
            except KeyError:
                est = None
            self.db.execute("INSERT OR IGNORE INTO provider_call VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            (request_id, attempt, n, campaign_id, at, day, model, getattr(req, "purpose", None), u.input_tokens, u.cache_read_tokens,
                             u.cache_write_tokens, u.output_tokens, r.cost_usd if r is not None else 0.0, est,
                             int(bool(r is not None and r.simulated)), int(bool(r is not None and r.unpriced)),
                             r.request_id if r is not None else None, r.latency_ms if r is not None else None,
                             r.stop_reason if r is not None else f"error: {err}"))

    def _recovered_provider_rows(self, store, request_id, attempt, campaign_id, usage_ids, at, live=()) -> None:
        """Cost records rebuilt from the campaign's own usage rows the live call log does not hold (all of them when a
        request is settled without its log, after a crash; the earlier attempt's paid calls when a retry's log holds only
        its own), so cost_report and reconcile_provider see what was paid. A usage row matching a live call (same model
        and token counts) is that call and is skipped, so nothing is counted twice. No provider request id survives; a
        row with no recorded cost is marked simulated and reported at its list-price estimate."""
        from collections import Counter
        day = dt.datetime.fromtimestamp(at, dt.UTC).strftime("%Y-%m-%d")
        seen = Counter((r.model, r.usage.input_tokens, r.usage.cache_read_tokens, r.usage.cache_write_tokens,
                        r.usage.output_tokens) for _, r, _ in live if r is not None)
        q = ("SELECT model, purpose, input_tokens, cache_read_tokens, cache_write_tokens, output_tokens, cost_usd, latency_ms, outcome "
             f"FROM usage WHERE id IN ({','.join('?' * len(usage_ids))}) ORDER BY id")
        n = len(live)                                    # after the live rows' own numbers
        for model, purpose, i, r, w, o, cost, lat, outcome in store.db.execute(q, list(usage_ids)):
            sig = (model, i or 0, r or 0, w or 0, o or 0)
            if seen[sig]:
                seen[sig] -= 1
                continue
            try:
                est = llm.price(model, llm.Usage(i or 0, r or 0, w or 0, o or 0))
            except KeyError:
                est = None
            self.db.execute("INSERT OR IGNORE INTO provider_call VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            (request_id, attempt, n, campaign_id, at, day, model, purpose, i, r, w, o, cost or 0.0, est,
                             int(not cost), 0, None, lat, outcome))
            n += 1

    def _alert(self, text: str, request_id: str | None = None) -> None:
        alerts = self._meta("alerts", [])
        alerts.append({"at": time.time(), "request_id": request_id, "text": text[:300]})
        self._set_meta("alerts", alerts[-200:])

    def alerts(self) -> list[dict]:
        return self._meta("alerts", [])

    # ---------- reconciliation ----------

    def reconcile(self, stores: dict, stale_after_s: float | None = None) -> dict:
        """Finish what a crash left open and bill what the account never saw. `stores` maps campaign_id to its open
        campaign Store. Open rows are settled from the campaign's rows; one whose campaign request never committed and is
        older than `stale_after_s` is released (free). Then each campaign's committed requests since the last scan are
        checked: one with no committed ledger row is settled now ("late"). Idempotent."""
        stale = self.rules["settle"]["stale_after_s"] if stale_after_s is None else stale_after_s
        rep = {"settled": 0, "released": 0, "late": 0}
        now_real = time.time()
        for rid, attempt, cid, started, inp in self.db.execute(
                "SELECT request_id, attempt, campaign_id, started_real, input FROM ledger WHERE state='open' ORDER BY at, attempt").fetchall():
            store = stores.get(cid)
            if store is None:
                continue
            cmd = None if inp in ("text", "?") else inp[1:]
            c = classify(store, rid, cmd, None, self.rules)
            req = store.db.execute("SELECT state, started_at FROM request WHERE request_id=?", (rid,)).fetchone()
            if req is None and now_real - started < stale:
                continue                                        # may still be on its way to the campaign
            if c is None:
                if now_real - req[1] < stale:
                    continue                                    # in flight
                c = forced("failed", "abandoned: the campaign never committed it", self.rules)
            cls = self._settle(store, cid, rid, attempt, c=c, by="reconcile")
            if cls:
                rep["settled"] += 1
                rep["released"] += not c["committed"]
        margin = self.rules["settle"]["scan_margin_s"]
        for cid, store in stores.items():
            row = self.db.execute("SELECT scanned_to FROM campaign WHERE campaign_id=?", (cid,)).fetchone()
            if row is None:
                continue
            for rid, started_at in store.db.execute("SELECT request_id, started_at FROM request WHERE state='committed' "
                                                    "AND finished_at >= ? ORDER BY finished_at", (row[0] - margin,)).fetchall():
                if self.db.execute("SELECT 1 FROM ledger WHERE request_id=? AND campaign_id IS ? AND (committed=1 OR state='open' "
                                   "OR (state='settled' AND class IS NOT 'rejected' AND reason LIKE ?))",
                                   (rid, cid, FOREIGN_ID + "%")).fetchone():
                    continue
                at, _, _ = self._now()
                period, day = self._period_at(started_at)       # billed to the month the request started in, not today
                with self.tx():
                    a = self._next_attempt(rid)
                    self.db.execute("INSERT INTO ledger(request_id, attempt, campaign_id, period, day, at, started_real, input, state)"
                                    " VALUES (?,?,?,?,?,?,?,'?','open')", (rid, a, cid, period, day, at, now_real))
                cls = self._settle(store, cid, rid, a, c=classify(store, rid, None, None, self.rules), by="reconcile-late")
                rep["late"] += bool(cls)
            with self.tx() as db:
                db.execute("UPDATE campaign SET scanned_to=max(scanned_to, ?) WHERE campaign_id=?", (now_real, cid))
        return rep

    def reconcile_provider(self, day: str, report: list[dict]) -> dict:
        """Design hook for the daily reconciliation against the provider's usage export (rows with provider_request_id
        and cost_usd). Compares by provider request id; simulated (offline) calls are counted but never matched. The
        result is kept per day (the latest run wins)."""
        ours = [dict(zip(("provider_request_id", "cost_usd", "simulated"), r)) for r in self.db.execute(
            "SELECT provider_request_id, cost_usd, simulated FROM provider_call WHERE day=?", (day,))]
        real = [c for c in ours if not c["simulated"]]
        mine = {c["provider_request_id"]: c["cost_usd"] for c in real if c["provider_request_id"]}
        theirs = {r["provider_request_id"]: r.get("cost_usd", 0.0) for r in report}
        out = {"day": day, "simulated_calls": len(ours) - len(real), "unattributed": sum(1 for c in real if not c["provider_request_id"]),
               "ledger_only": sorted(set(mine) - set(theirs)), "provider_only": sorted(set(theirs) - set(mine)),
               "cost_delta_usd": round(sum(theirs.values()) - sum(mine.values()), 6)}
        out["status"] = "ok" if not (out["ledger_only"] or out["provider_only"] or out["unattributed"] or abs(out["cost_delta_usd"]) > 1e-6) \
            else "mismatch"
        with self.tx() as db:
            db.execute("INSERT OR REPLACE INTO reconciliation VALUES (?,?,?)", (day, time.time(), json.dumps(out)))
        return out

    # ---------- Genesis credits ----------
    # Owner rulings 2026-11-05: a credit is RESERVED when creation is requested, FINALISED on success, RELEASED on failure;
    # the cycle in which Genesis begins pays (no rollover); world generation and the opening (turn 0) are covered by the
    # credit and are neither campaign nor billable turns; at most `max_attempts` generation attempts, keeping valid
    # intermediate outputs, then the credit is released. Every step runs in one account transaction.

    def credits(self) -> int:
        return self.tier_config()["genesis_credits"]

    def credits_left(self, period: str | None = None) -> int:
        period = period or self._now()[1]
        used, held = self.db.execute("SELECT coalesce(sum(charged=1),0), coalesce(sum(state='open' AND charged=0),0) FROM genesis "
                                     "WHERE period=?", (period,)).fetchone()
        return max(0, self.credits() - used - held)

    def genesis(self, genesis_id: str) -> dict | None:
        keys = ("genesis_id", "period", "state", "campaign_id", "regenerates", "charged", "started_at", "finished_at", "reason",
                "attempts", "kept")
        row = self.db.execute(f"SELECT {', '.join(keys)} FROM genesis WHERE genesis_id=?", (genesis_id,)).fetchone()
        if not row:
            return None
        g = dict(zip(keys, row))
        g["kept"] = json.loads(g["kept"]) if g["kept"] else {}
        return g

    def _genesis_row(self, genesis_id, campaign_id, reason, turn=None) -> None:
        """The Genesis request on the account ledger: never a campaign turn, never billable (the credit covers it)."""
        at, period, day = self._now()
        a = self._record(genesis_id, campaign_id, "/genesis", "genesis", reason, at, period, day)
        if turn is not None:
            self.db.execute("UPDATE ledger SET turn=? WHERE request_id=? AND attempt=?", (turn, genesis_id, a))

    def begin_genesis(self, genesis_id: str, regenerates: str | None = None) -> dict:
        """Reserve a credit for a requested campaign creation. Idempotent per genesis_id (a retried request reserves
        nothing new). Refused, and recorded, when no credit is left this cycle, another opening is still open, or the
        subscription has lapsed. Past the cycle's free abandons the credit is charged now (refunded only on a system
        failure)."""
        G = self.rules["genesis"]
        at, period, _ = self._now()
        refused = None
        with self.tx() as db:
            if self.genesis(genesis_id):
                return self.genesis(genesis_id)
            db.execute("UPDATE genesis SET state='abandoned', finished_at=?, reason='expired: never committed' "
                       "WHERE state='open' AND started_at < ?", (at, at - G["open_expires_hours"] * 3600))
            if self.lapsed():
                refused = "the subscription has lapsed"
            elif db.execute("SELECT count(*) FROM genesis WHERE state='open'").fetchone()[0] >= G["max_open"]:
                refused = "another opening is still being made; finish or abandon it first"
            elif self.credits_left(period) <= 0:
                refused = f"no new-campaign credits left this cycle (renews when {self._renewal(period)})" if period == "trial" \
                    else f"no new-campaign credits left this month (renews {self._renewal(period)})"
            if refused:
                self._genesis_row(genesis_id, None, f"genesis refused: {refused}")
            else:
                free = db.execute("SELECT count(*) FROM genesis WHERE period=? AND state='abandoned' AND charged=0", (period,)).fetchone()[0]
                charged = int(free >= self.credits() * G["free_abandons_per_credit"])
                db.execute("INSERT INTO genesis(genesis_id, period, state, regenerates, charged, started_at) VALUES (?,?,'open',?,?,?)",
                           (genesis_id, period, regenerates, charged, at))
        if refused:
            raise GenesisRefused(refused)
        return self.genesis(genesis_id)

    def genesis_attempt(self, genesis_id: str, error: str | None = None, kept: dict | None = None, calls=()) -> dict:
        """Record one generation attempt: its model calls (provider cost, errors), the valid intermediate outputs to keep
        for the next attempt, and its error if it failed. The `max_attempts`-th failure releases the credit; the player
        may then request creation again. A lower-quality substitute world is never produced here."""
        G = self.rules["genesis"]
        at = self._now()[0]
        with self.tx() as db:
            g = self.genesis(genesis_id)
            if g is None or g["state"] != "open" or g["attempts"] >= G["max_attempts"]:
                raise GenesisRefused(f"opening {genesis_id} takes no more attempts")
            n = g["attempts"] + 1
            db.execute("UPDATE genesis SET attempts=?, kept=?, reason=? WHERE genesis_id=?",
                       (n, json.dumps(g["kept"] | (kept or {})), (error or "")[:300] or None, genesis_id))
            self._provider_rows(genesis_id, n, g["campaign_id"], list(calls), at)
            if error and n >= G["max_attempts"]:
                db.execute("UPDATE genesis SET state='failed', charged=0, finished_at=?, reason=? WHERE genesis_id=?",
                           (at, f"model failure after {n} attempts: {error}"[:300], genesis_id))
                self._genesis_row(genesis_id, None, f"genesis failed after {n} attempts; credit released")
        return self.genesis(genesis_id)

    def commit_genesis(self, genesis_id: str, game_or_campaign) -> str:
        """The opening committed (a successful Genesis): the reserved credit is finalised in the cycle the Genesis began.
        The opening scene is the campaign's turn 0. Idempotent."""
        g = self.genesis(genesis_id)
        if g is None or g["state"] in ("failed", "abandoned"):
            raise GenesisRefused(f"opening {genesis_id} is not open")
        cid = game_or_campaign if isinstance(game_or_campaign, str) else self.attach(game_or_campaign)
        with self.tx() as db:
            if db.execute("UPDATE genesis SET state='committed', charged=1, campaign_id=?, finished_at=? WHERE genesis_id=? AND state='open'",
                          (cid, self._now()[0], genesis_id)).rowcount:
                self._genesis_row(genesis_id, cid, "opening committed as turn 0; covered by the Genesis credit", turn=0)
        return self.genesis(genesis_id)["campaign_id"]

    def fail_genesis(self, genesis_id: str, reason: str) -> None:
        """A system-side failure (provider error, validation): the reserved credit is released."""
        with self.tx() as db:
            if db.execute("UPDATE genesis SET state='failed', charged=0, finished_at=?, reason=? WHERE genesis_id=? AND state='open'",
                          (self._now()[0], reason[:300], genesis_id)).rowcount:
                self._genesis_row(genesis_id, None, f"genesis failed ({reason[:120]}); credit released")

    def abandon_genesis(self, genesis_id: str) -> None:
        """The player walked away from a generated opening: free up to the cycle's cap, never refunded past it."""
        with self.tx() as db:
            if db.execute("UPDATE genesis SET state='abandoned', finished_at=?, reason='abandoned by the player' WHERE genesis_id=? "
                          "AND state='open'", (self._now()[0], genesis_id)).rowcount:
                self._genesis_row(genesis_id, None, "opening abandoned by the player")

    # ---------- reading and export ----------

    def rows(self, request_id: str | None = None) -> list[dict]:
        q = f"SELECT {', '.join(LEDGER_KEYS)} FROM ledger" + (" WHERE request_id=?" if request_id else "") + " ORDER BY at, rowid"
        return [dict(zip(LEDGER_KEYS, r)) for r in self.db.execute(q, (request_id,) if request_id else ())]

    def export(self) -> list[dict]:
        """Every ledger row (the player's usage history; no player text is ever stored), deleted campaigns included."""
        return self.rows()

    def provider_calls(self) -> list[dict]:
        keys = ("request_id", "attempt", "n", "campaign_id", "day", "model", "purpose", "input_tokens", "cache_read_tokens",
                "cache_write_tokens", "output_tokens", "cost_usd", "est_usd", "simulated", "unpriced", "provider_request_id",
                "latency_ms", "outcome")
        return [dict(zip(keys, r)) for r in self.db.execute(f"SELECT {', '.join(keys)} FROM provider_call ORDER BY at, request_id, attempt, n")]
