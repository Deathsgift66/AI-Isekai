"""Release canary: can this code open these campaigns? Read-only.

    python3 -m runtime.compat CAMPAIGN.db [...]

For each campaign it opens the state exactly as the game does (checkpoint, tail, bridge), replays the whole
history under the current projector and reports one of:
- `ok`: the history replays; nothing to do.
- `bridged`: an older event is rejected by the current rules, but a checkpoint (the state as played) bridges it,
  so the campaign opens and plays on; a rebuilt index keeps events before the checkpoint without their recall.
- `blocked`: opening fails (no checkpoint bridges it, or anything else raises); the campaign would not open. Do not
  ship until the rule is relaxed for old events or a bridging checkpoint is written with the previous release.
  A history that replays but no longer projects to the digests an earlier release recorded (silent reinterpretation,
  section 20.8) is `blocked` too, and so is a schema migration that fails on a copy of the campaign.
- `read-only`: a release with a higher replay SEMANTICS or a higher database schema wrote it last (`written_by`);
  it opens but this code refuses to commit to it (store.NewerCampaign).

Each line also gives the database `schema` (and `migrates` when this code would migrate it on open, tried on an
in-memory copy) and `digests`: how many stored historical projection digests (history_digest rows and checkpoint
headers, each `sha256(project.records(state))` as the release that wrote it computed it) the current code reproduces.
Exit status 1 if any campaign is blocked.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import sys

from . import index, memory, project
from . import supersede as SUP
from . import store as ST
from .store import Store


def stored_digests(store: Store) -> dict[int, str]:
    """seq -> state digest an earlier write recorded: the history_digest table (G8) and every checkpoint header."""
    out = {}
    for seq, header in store.db.execute("SELECT seq, header FROM checkpoint"):
        h = Store._header(header)
        if h and h.get("state_hash") and h.get("seq") == seq:
            out[seq] = h["state_hash"]
    if store._has_table("history_digest"):
        out.update({seq: d for seq, d in store.db.execute("SELECT seq, state_hash FROM history_digest")})
    return out


def digest_check(store: Store, events: list[dict] | None = None, want: dict[int, str] | None = None) -> dict:
    """Replay the history under the current code and compare the prefix at every stored digest. Returns
    {checked, equal, differ: [seq...], unreplayable_from: seq or None}."""
    events = store.events() if events is None else events
    want = stored_digests(store) if want is None else want
    by_seq = {e["seq"]: i for i, e in enumerate(events)}
    rep = {"checked": 0, "equal": 0, "differ": [], "unreplayable_from": None}
    if any(e.get("kind") == SUP.SUPERSEDED_KIND for e in events):
        # one fold over the whole stream: a `/review` marker needs the state from before its superseded turn, which a
        # replay restarted at each stored digest would have dropped (the check would stop there, and drift go unseen)
        s, fold = project._copy(project.empty_state()), SUP.Fold(events)
        for ev in events:
            try:
                s = fold.step(s, ev)
            except Exception:                        # noqa: BLE001 - the bridged case: the report names it
                rep["unreplayable_from"] = ev.get("seq")
                break
            if ev["seq"] in want:
                rep["checked"] += 1
                if hashlib.sha256(project.records(s)).hexdigest() == want[ev["seq"]]:
                    rep["equal"] += 1
                else:
                    rep["differ"].append(ev["seq"])
        return rep
    state, at = None, 0
    for seq in sorted(s for s in want if s in by_seq):
        upto = by_seq[seq] + 1
        try:
            state = SUP.replay(events[at:upto], state)
        except Exception as e:                       # noqa: BLE001 - the bridged case: the report names it
            rep["unreplayable_from"] = getattr(e, "seq", seq)
            break
        at = upto
        rep["checked"] += 1
        if hashlib.sha256(project.records(state)).hexdigest() == want[seq]:
            rep["equal"] += 1
        else:
            rep["differ"].append(seq)
    return rep


def migration_dry_run(path: str) -> dict:
    """Run this code's schema migrations on an in-memory copy (the file is not touched): {from, to, ok, error}."""
    src = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    img = Store(":memory:")
    try:
        src.backup(img.db)
        img.schema_version = (img.get_meta("written_by") or {}).get("schema_version", 1)
        start = img.schema_version
        before = {t: d for t, d in img.core_digest().items() if t != "meta"}
        try:
            for n in range(start + 1, ST.SCHEMA_VERSION + 1):
                img._migration_step(n)
        except Exception as e:                       # noqa: BLE001
            return {"from": start, "to": ST.SCHEMA_VERSION, "ok": False, "error": f"{type(e).__name__}: {str(e)[:160]}"}
        after = img.core_digest()
        lost = sorted(t for t in before if after.get(t) != before[t] and t != "history_digest")
        return {"from": start, "to": img.schema_version, "ok": not lost, **({"error": f"migration changed {lost}"} if lost else {})}
    finally:
        img.db.close()
        src.close()


def check(path: str, digests: bool = True) -> dict:
    try:
        store = Store(path, readonly=True)           # a read-only URI: a missing or unreadable file is reported, never created
    except Exception as e:                           # noqa: BLE001
        return {"db": path, "status": "blocked", "events": 0, "reason": f"{type(e).__name__}: {str(e)[:200]}"}
    try:
        events = store.events()
        wb = store.get_meta("written_by") or {}
        schema = wb.get("schema_version", 1)
        base = {"db": path, "events": len(events), "schema": schema}
        try:                                         # exactly what opening the campaign does: checkpoint, tail, bridge
            store.state_at()
        except Exception as e:                       # noqa: BLE001 - any failure here means the campaign would not open
            return {**base, "status": "blocked", "failed_seq": getattr(e, "seq", None),
                    "failed_kind": getattr(e, "event_kind", None), "reason": f"{type(e).__name__}: {str(e)[:200]}"}
        if Store._newer_than_code(wb):
            return {**base, "status": "read-only", "written_by": wb}
        if schema < ST.SCHEMA_VERSION:
            mig = migration_dry_run(path)
            base["migrates"] = f"{mig['from']}->{mig['to']}" if mig["ok"] else f"fails: {mig.get('error')}"
            if not mig["ok"]:
                return {**base, "status": "blocked", "reason": f"schema migration fails: {mig.get('error')}"}
        dig = digest_check(store, events) if digests else None
        if dig is not None:
            base["digests"] = f"{dig['equal']}/{dig['checked']}"
            if dig["differ"]:                        # the history replays but projects differently: silent reinterpretation
                return {**base, "status": "blocked", "digests_differ": dig["differ"][:10],
                        "reason": "history projects differently from the digests an earlier release recorded"}
        try:
            SUP.replay(events)
            return {**base, "status": "ok"}
        except Exception as e:                       # noqa: BLE001 - the report names it
            failure = {"failed_seq": getattr(e, "seq", None), "failed_kind": getattr(e, "event_kind", None), "reason": str(e)[:200]}
        info = {**base, "status": "bridged", **failure, **(store.compat or {})}
        try:                                         # the campaign must also be able to rebuild its index (a lost or
            memory.rebuild(index.open_db(), store)   # database-only backup); events before the checkpoint lose recall
            return info | {"index": "rebuilds from checkpoint"}
        except Exception as e:                       # noqa: BLE001
            return info | {"status": "blocked", "index": f"cannot rebuild: {str(e)[:120]}"}
    finally:
        store.db.close()


def main(argv: list[str]) -> int:
    blocked = False
    for path in argv:
        r = check(path)
        blocked |= r["status"] == "blocked"
        print(" ".join(f"{k}={v}" for k, v in r.items()))
    return 1 if blocked else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
