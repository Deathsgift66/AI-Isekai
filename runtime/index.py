"""SQLite index over canon (Implementation Spec section 1; tickets 2.1-2.3).

The index is derived state: `rebuild(db, state, events)` builds every table from a projected state
and its event list, and `update(db, before, after, ev)` applies one event incrementally. Both use
the same row builders, so a rebuild equals the incremental result (checked by `checksums`).

Deviations from the section 1 DDL, both forced by SQLite: `fts` stores its columns instead of being
contentless (a contentless table cannot return `entity_id`), and `fts_names` uses `detail='none'`
so fuzzy lookups are OR-queries over trigrams (`find_names`), not phrase queries.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from pathlib import Path

from . import project
from . import provenance as PROV
from . import supersede as SUP

DDL = """
CREATE TABLE IF NOT EXISTS atom(code TEXT PRIMARY KEY, kind TEXT NOT NULL, subject TEXT NOT NULL, attr TEXT, value TEXT,
  valid_from INTEGER NOT NULL, valid_to INTEGER, rec_from INTEGER NOT NULL, rec_to INTEGER, event_seq INTEGER NOT NULL,
  salience INTEGER DEFAULT 0, zoom INTEGER DEFAULT 1, usage REAL DEFAULT 0, supersedes TEXT, anchor TEXT);
CREATE INDEX IF NOT EXISTS atom_open ON atom(subject, attr) WHERE valid_to IS NULL AND rec_to IS NULL;
CREATE INDEX IF NOT EXISTS atom_time ON atom(subject, valid_from);
CREATE TABLE IF NOT EXISTS competitor(code TEXT, other TEXT, PRIMARY KEY(code, other));
CREATE TABLE IF NOT EXISTS entity(id TEXT PRIMARY KEY, type TEXT, name TEXT, short TEXT, pronoun TEXT, tier TEXT, status TEXT,
  home_loc TEXT, loc TEXT, faction TEXT, isolated INTEGER DEFAULT 0, salience REAL DEFAULT 0, mood TEXT, mood_t INTEGER,
  rev INTEGER, card_cache TEXT);
CREATE TABLE IF NOT EXISTS alias(alias_norm TEXT, entity_id TEXT, scope_loc TEXT, valid_from INTEGER, valid_to INTEGER,
  PRIMARY KEY(alias_norm, entity_id, valid_from));
CREATE TABLE IF NOT EXISTS descriptor(entity_id TEXT, tag TEXT, PRIMARY KEY(entity_id, tag));
CREATE TABLE IF NOT EXISTS edge(src TEXT, type TEXT, dst TEXT, weight REAL, valid_from INTEGER, valid_to INTEGER, rec_from INTEGER,
  rec_to INTEGER, event_seq INTEGER, visibility TEXT, code TEXT, PRIMARY KEY(src, type, dst, valid_from)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS edge_rev ON edge(dst, type, src) WHERE valid_to IS NULL;
CREATE TABLE IF NOT EXISTS relationship(a TEXT, b TEXT, affection INTEGER, trust INTEGER, respect INTEGER, fear INTEGER,
  resentment INTEGER, reasons TEXT, first_seq INTEGER, last_seq INTEGER, count INTEGER, PRIMARY KEY(a, b));
CREATE TABLE IF NOT EXISTS claim(id TEXT PRIMARY KEY, statement TEXT, truth TEXT, sensitivity TEXT, about TEXT, derived_from TEXT);
CREATE TABLE IF NOT EXISTS belief(holder_id TEXT, claim_id TEXT, stance TEXT, slant TEXT, confidence REAL, source_kind TEXT,
  source_event INTEGER, valid_from INTEGER, valid_to INTEGER, code TEXT, PRIMARY KEY(holder_id, claim_id, valid_from));
CREATE INDEX IF NOT EXISTS belief_lookup ON belief(holder_id, claim_id);
CREATE TABLE IF NOT EXISTS group_claim(group_id TEXT, claim_id TEXT, valid_from INTEGER, valid_to INTEGER, PRIMARY KEY(group_id, claim_id, valid_from));
CREATE INDEX IF NOT EXISTS group_claim_lookup ON group_claim(claim_id, group_id);
CREATE TABLE IF NOT EXISTS place_claim(loc_id TEXT, claim_id TEXT, variant_id TEXT, arrived_t INTEGER, PRIMARY KEY(loc_id, claim_id));
CREATE INDEX IF NOT EXISTS place_claim_lookup ON place_claim(claim_id, loc_id);
CREATE TABLE IF NOT EXISTS membership(entity_id TEXT, group_id TEXT, valid_from INTEGER, valid_to INTEGER, PRIMARY KEY(entity_id, group_id, valid_from));
CREATE TABLE IF NOT EXISTS event(seq INTEGER PRIMARY KEY, id TEXT, turn INTEGER, t_start INTEGER, t_end INTEGER, kind TEXT, loc TEXT,
  salience INTEGER, summary TEXT, rules_version TEXT, chapter INTEGER, code TEXT);
CREATE TABLE IF NOT EXISTS event_entity(entity_id TEXT, seq INTEGER, role TEXT, PRIMARY KEY(entity_id, seq)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS thread_event(thread_id TEXT, seq INTEGER, PRIMARY KEY(thread_id, seq));
CREATE TABLE IF NOT EXISTS open_item(id TEXT PRIMARY KEY, kind TEXT, holder TEXT, counterparty TEXT, due_t INTEGER, trigger TEXT,
  status TEXT, wording TEXT, event_seq INTEGER, code TEXT);
CREATE TABLE IF NOT EXISTS schedule(id TEXT PRIMARY KEY, due_t INTEGER, prereq TEXT, cancel_if TEXT, effects TEXT, interruptible INTEGER,
  visibility TEXT, status TEXT);
CREATE TABLE IF NOT EXISTS location_visit(loc_id TEXT PRIMARY KEY, last_seq INTEGER, last_t INTEGER);
DROP TABLE IF EXISTS manifest;
DROP TABLE IF EXISTS near_miss;
DROP TABLE IF EXISTS frame_index;
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS cause(effect INTEGER, cause INTEGER, via TEXT, PRIMARY KEY(effect, cause, via)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS cause_rev ON cause(cause);
CREATE TABLE IF NOT EXISTS observation(entity_id TEXT, seq INTEGER, t INTEGER, mode TEXT, salience INTEGER, PRIMARY KEY(entity_id, seq))
  WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS observation_seq ON observation(seq);
CREATE INDEX IF NOT EXISTS event_salient ON event(salience, seq) WHERE salience >= 3;
CREATE TABLE IF NOT EXISTS memory_class(seq INTEGER PRIMARY KEY, cls TEXT NOT NULL, sal INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS memory_class_cls ON memory_class(cls, seq);
CREATE TABLE IF NOT EXISTS move(seq INTEGER PRIMARY KEY, entity TEXT NOT NULL, loc TEXT, t INTEGER, src TEXT);
CREATE INDEX IF NOT EXISTS move_entity ON move(entity, seq);
CREATE TABLE IF NOT EXISTS provenance(seq INTEGER, event_id TEXT, key TEXT, holder TEXT, frm TEXT, method TEXT, kind TEXT, qty INTEGER,
  t INTEGER, cites INTEGER, loc TEXT, actor TEXT, PRIMARY KEY(seq, key, holder)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS provenance_holder ON provenance(holder, key, seq);
CREATE INDEX IF NOT EXISTS provenance_key ON provenance(key, seq);
CREATE INDEX IF NOT EXISTS provenance_cites ON provenance(cites);
CREATE INDEX IF NOT EXISTS provenance_frm ON provenance(frm, seq);
CREATE INDEX IF NOT EXISTS event_kind ON event(kind, seq);
CREATE INDEX IF NOT EXISTS event_entity_seq ON event_entity(seq, entity_id);
CREATE VIRTUAL TABLE IF NOT EXISTS fts USING fts5(entity_id UNINDEXED, names, aliases, title, body, tokenize="unicode61 tokenchars '-_§'");
CREATE VIRTUAL TABLE IF NOT EXISTS fts_events USING fts5(seq UNINDEXED, body, tokenize="unicode61 tokenchars '-_'");
CREATE VIRTUAL TABLE IF NOT EXISTS fts_names USING fts5(entity_id UNINDEXED, names, tokenize='trigram', detail='none');
"""
TABLES = ["atom", "competitor", "entity", "alias", "descriptor", "edge", "relationship", "claim", "belief", "group_claim",
          "place_claim", "membership", "event", "event_entity", "thread_event", "open_item", "schedule", "location_visit", "meta", "observation", "cause", "memory_class", "move",
          "provenance"]
# What a rebuild derives, as a version stamped in the index (meta `ix_version`): bump it whenever the DDL or a row builder
# changes, so an index written by older code (a table it never filled, rows built another way) is rebuilt on open instead
# of trusted (PER-05). 2: memory_class (Round 7) and move (PER-04) are filled for every event. 3: provenance (P2).
IX_VERSION = 5                                           # 4: provenance rows carry the place and the actor (P0-3); 5: fts body notes in one sorted order
# Meta keys that say which derivation and which store an index belongs to (`ix_version`, and `anchor`: the chain hash of
# the turn holding the indexed seq, memory.MemoryService). Provenance, not derived rows: `checksums` leaves them out, so a
# live index and a rebuild that has no store to bind to still compare equal.
PROVENANCE = ("ix_version", "anchor")
ENTITY_ID = re.compile(r"^[A-Z]+-[0-9]{6}$")
ENTITY_COLS = ("type", "name", "short", "pronoun", "tier", "status", "home_loc", "loc", "faction", "isolated", "mood", "mood_t")


def open_db(path: str | Path = ":memory:", busy_ms: int = 5000) -> sqlite3.Connection:
    from . import security as SEC
    created = SEC.ensure_private(str(path))              # a new index file is owner-only (0600), like its campaign
    db = sqlite3.connect(str(path))
    db.execute(f"PRAGMA busy_timeout={int(busy_ms)}")    # a peer's short write lock is waited out, not an error
    db.execute("PRAGMA journal_mode=MEMORY") if path == ":memory:" else db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA synchronous=NORMAL")              # derived and rebuildable: WAL+NORMAL is crash-consistent
    try:
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='provenance'").fetchone() and \
                "loc" not in {r[1] for r in db.execute("PRAGMA table_info(provenance)")}:
            db.execute("DROP TABLE provenance")           # an index from before P0-3: its IX_VERSION makes it rebuild on open,
    except (sqlite3.DatabaseError, UnicodeDecodeError):   # so the table is made again with the place and the actor columns.
        pass                                              # A damaged file is healed by the game's index check, not here
    db.executescript(DDL)
    if created:
        SEC.private_side_files(str(path))
    return db


# ---------- row builders (shared by rebuild and update) ----------

def _j(v) -> str | None:
    return None if v is None else project.canonical_json(v)


def _entity_row(e: dict) -> tuple:
    short = e.get("short") or e["name"].split()[0]
    return (e["id"], e.get("type"), e["name"], short, e.get("pronoun"), e.get("tier"), e.get("status"), e.get("home_loc"),
            e.get("loc"), e.get("faction"), int(bool(e.get("isolated", 0))), e.get("mood"), e.get("mood_t"))


def _aliases(e: dict) -> list[tuple]:
    out = {e["name"].lower(), (e.get("short") or e["name"].split()[0]).lower(), e["id"]}
    out |= {a.lower() for a in e.get("aliases", [])}
    return [(a, e["id"], e.get("loc"), 0, None) for a in sorted(out)]


def _descriptors(e: dict) -> list[tuple]:
    tags = set(e.get("tags", [])) | set(e.get("descriptors", []))
    for k in ("role", "kind"):
        if e.get(k):
            tags.add(str(e[k]))
    return [(e["id"], t) for t in sorted(tags)]


def _fts_rows(e: dict, prose: dict) -> tuple[tuple, tuple]:
    aliases = " ".join(a for a, *_ in _aliases(e))
    body = " ".join(str(prose[k]) for k in sorted(prose, key=str)) + " " + " ".join(t for _, t in _descriptors(e))   # one order
    # whatever order the notes were made in: the incremental index and a rebuild must hold the same text (found cycling games)
    return (e["id"], e["name"], aliases, e.get("role", "") or "", body.strip()), (e["id"], e["name"] + " " + aliases)


def _postings(ev: dict) -> list[tuple]:
    roles: dict[str, str] = {}
    for p in ev["participants"]:
        roles.setdefault(p["id"], p["role"])
    for c in ev["changes"]:
        roles.setdefault(c["entity"], "changed")
    if ev["kind"] == "create_entity":
        roles.setdefault(ev["payload"]["entity"]["id"], "created")
    for v in _strings(ev.get("payload", {})):
        if ENTITY_ID.match(v):
            roles.setdefault(v, "mentioned")
    return [(eid, ev["seq"], role) for eid, role in sorted(roles.items())]


def _strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _strings(v)


# ---------- writers ----------

def _put_entity(db, state, eid: str) -> None:
    e = state["entities"][eid]
    for t in ("entity", "alias", "descriptor", "fts", "fts_names"):
        db.execute(f"DELETE FROM {t} WHERE {'id' if t == 'entity' else 'entity_id'}=?", (eid,))
    db.execute("INSERT INTO entity(id,type,name,short,pronoun,tier,status,home_loc,loc,faction,isolated,mood,mood_t) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
               _entity_row(e))
    db.executemany("INSERT INTO alias VALUES (?,?,?,?,?)", _aliases(e))
    db.executemany("INSERT INTO descriptor VALUES (?,?)", _descriptors(e))
    f, n = _fts_rows(e, state["prose"].get(eid, {}))
    db.execute("INSERT INTO fts(entity_id,names,aliases,title,body) VALUES (?,?,?,?,?)", f)
    db.execute("INSERT INTO fts_names(entity_id,names) VALUES (?,?)", n)
    if e.get("faction"):
        db.execute("INSERT OR IGNORE INTO membership VALUES (?,?,?,?)", (eid, e["faction"], 0, None))
    db.execute("DELETE FROM membership WHERE entity_id=? AND group_id<>?", (eid, e.get("faction") or ""))


def _put_atom(db, a: dict) -> None:
    db.execute("INSERT OR REPLACE INTO atom(code,kind,subject,attr,value,valid_from,valid_to,rec_from,rec_to,event_seq,salience,supersedes,anchor) "
               "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
               (a["code"], a["kind"], a["subject"], a["attr"], a["value"], a["valid_from"], a["valid_to"], a["rec_from"], a["rec_to"],
                a["event_seq"], a["salience"], a["supersedes"], a["anchor"]))
    if a["kind"] == "edge":
        axis, dst = a["attr"].split(":", 1)
        db.execute("INSERT OR REPLACE INTO edge VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                   (a["subject"], axis, dst, float(json.loads(a["value"])), a["valid_from"], a["valid_to"], a["rec_from"], a["rec_to"],
                    a["event_seq"], None, a["code"]))


def _put_relationship(db, state, key: str) -> None:
    a, b = key.split("|")
    r = state["relationships"][key]
    db.execute("INSERT OR REPLACE INTO relationship VALUES (?,?,?,?,?,?,?,?,?,?,?)",
               (a, b, r["affection"], r["trust"], r["respect"], r["fear"], r["resentment"], _j(r["reasons"]), r["first_seq"], r["last_seq"], r["count"]))


def _put_beliefs(db, state, holder: str) -> None:
    db.execute("DELETE FROM belief WHERE holder_id=?", (holder,))
    # A claim that reaches a holder twice in one minute closes the first belief at its own start (valid_from == valid_to, a
    # zero-length row that is never held at any time) and opens the next with the same key: the later row wins, so a rebuild
    # and an incremental update agree and the unique key never wedges catch_up. project.apply keeps both rows in canon.
    db.executemany("INSERT OR REPLACE INTO belief VALUES (?,?,?,?,?,?,?,?,?,?)",
                   [(b["holder_id"], b["claim_id"], b["stance"], b["slant"], b["confidence"], b["source_kind"], b["source_event"],
                     b["valid_from"], b["valid_to"], b["code"]) for b in state["beliefs"] if b["holder_id"] == holder])


def _put_open_item(db, item: dict) -> None:
    db.execute("INSERT OR REPLACE INTO open_item VALUES (?,?,?,?,?,?,?,?,?,?)",
               (item["id"], item["kind"], item["holder"], item["counterparty"], item["due_t"], item["trigger"], item["status"],
                item["wording"], item["event_seq"], item["code"]))


def _put_schedule(db, row: dict) -> None:
    db.execute("INSERT OR REPLACE INTO schedule VALUES (?,?,?,?,?,?,?,?)",
               (row["id"], row["due_t"], row["prereq"], row["cancel_if"], _j(row["effects"]), int(row["interruptible"]), row["visibility"], row["status"]))


MR = json.loads((Path(__file__).resolve().parents[1] / "rules" / "memory.json").read_text())


def memory_class(ev: dict) -> str:
    """The typed class of an event for character memory, read from its own record (kind, act, purpose, who acted), never
    from neighbouring events (MEM7-05, MEM7-09): an utterance by its act, a hand-over by what it was for (a gift, a loan,
    a repayment, a payment, a covert taking, or a taking by the receiver), an attempt by its verb, anything else by kind."""
    k, p = ev["kind"], ev.get("payload", {})
    if k == "utterance":
        return f"utterance:{p.get('act') or 'statement'}"
    if k == "transfer":
        if p.get("covert"):
            return "transfer:covert"
        why = p.get("for")
        if why in ("loan", "debt", "gift"):
            return f"transfer:{why}"
        if why:
            return "transfer:pay"
        actor = next((x["id"] for x in ev.get("participants", []) if x["role"] == "actor"), None)
        return "transfer:give" if actor in (None, p.get("from")) else "transfer:take"
    if k == "attempt":
        return f"attempt:{p.get('verb') or 'act'}"
    return k


def class_salience(ev: dict, cls: str | None = None) -> int:
    """How much the moment weighs for memory: the event's own salience, raised to its class's (rules/memory.json
    class_salience: an insult, a gift, a loan, a blow is not chatter whatever salience its call site gave it, MEM7-03)."""
    return max(int(ev.get("salience", 0) or 0), int(MR["class_salience"].get(cls or memory_class(ev), 0)))


def _put_event(db, state, ev: dict) -> None:
    row = state["events"][ev["seq"]]
    if row["kind"] in SUP.VOID_KINDS:               # a superseded event or its marker (/review): the seq is held, nothing else
        db.execute("INSERT OR REPLACE INTO event VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                   (row["seq"], row["id"], row["turn"], row["t_start"], row["t_end"], row["kind"], row["loc"], row["salience"], row["summary"],
                    row["rules_version"], row["chapter"], row["code"]))
        return
    cls = memory_class(ev)
    db.execute("INSERT OR REPLACE INTO memory_class VALUES (?,?,?)", (ev["seq"], cls, class_salience(ev, cls)))
    if ev["kind"] == "move":                             # who was moved, keyed for recall.pc_moves (PER-04): no event body is parsed
        p = ev["payload"]
        db.execute("INSERT OR REPLACE INTO move VALUES (?,?,?,?,?)", (ev["seq"], p["entity"], row["loc"], row["t_start"], p.get("from")))
    db.execute("INSERT OR REPLACE INTO event VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
               (row["seq"], row["id"], row["turn"], row["t_start"], row["t_end"], row["kind"], row["loc"], row["salience"], row["summary"],
                row["rules_version"], row["chapter"], row["code"]))
    posts = _postings(ev)
    db.executemany("INSERT OR REPLACE INTO event_entity VALUES (?,?,?)", posts)
    db.executemany("INSERT OR REPLACE INTO thread_event VALUES (?,?)",
                   [(eid, ev["seq"]) for eid, _, _ in posts if project._entity_type(state, eid) == "thread"])


def event_text(state, ev: dict) -> str:
    """Searchable text of an event: its summary, spoken words, and names of those involved."""
    p = ev.get("payload", {})
    names = [state["entities"].get(x["id"], {}).get("name", "") for x in ev.get("participants", [])]
    parts = [ev.get("summary", ""), p.get("text", "") if ev["kind"] == "utterance" else "", " ".join(n for n in names if n)]
    return " ".join(x for x in parts if x).strip()


def _code_seq(state, code: str | None) -> int | None:
    if not code:
        return None
    a = project.find_atom(state, code)
    return a["event_seq"] if a else None


def _put_causes(db, state, ev: dict) -> None:
    """Cause edges (phase 11): explicit `causes` codes, relationship reasons, knowledge sources, the roll behind a
    complication, the target of a correction."""
    p = ev.get("payload", {})
    rows = [(_code_seq(state, c), "causes") for c in ev.get("causes", [])]
    rows += [(_code_seq(state, p.get("reason_code")), "reason"), (p.get("source_event"), "source"),
             (_code_seq(state, p.get("source_roll_code")), "roll"), (_code_seq(state, p.get("target_code")), "corrects")]
    db.executemany("INSERT OR IGNORE INTO cause VALUES (?,?,?)",
                   [(ev["seq"], c, via) for c, via in rows if isinstance(c, int) and c != ev["seq"]])


def _put_provenance(db, state, ev: dict) -> None:
    """How a holder came by a thing (provenance.rows, P2): one row per event, thing and receiver."""
    db.executemany(f"INSERT OR REPLACE INTO provenance({','.join(PROV.COLS)}) VALUES ({','.join('?' * len(PROV.COLS))})",
                   PROV.rows(state, ev))


def _put_event_text(db, state, ev: dict) -> None:
    if ev["kind"] in ("roll", "claim"):
        return
    # keyed by rowid = seq: a delete by the UNINDEXED seq column scanned the whole table (6 ms an event at 21k events)
    db.execute("DELETE FROM fts_events WHERE rowid=?", (ev["seq"],))
    db.execute("INSERT INTO fts_events(rowid, seq, body) VALUES (?,?,?)", (ev["seq"], ev["seq"], event_text(state, ev)))


def perceived(state, ev: dict) -> dict[str, str]:
    """{entity id: mode} of everyone who perceived `ev`, from the state just after it (people and the PC)."""
    from .perception import perceivers
    return perceivers(state, ev, ("npc", "pc"))


def _put_observations(db, state, ev: dict, seen: dict[str, str] | None = None) -> None:
    """Who perceived this event (phase 7), from the state just after it, or from the perceivers stamped at commit
    (`seen`, store.perceivers) when that state is not available (a bridged rebuild, MEM7-10): rebuildable, never
    authoritative."""
    seen = perceived(state, ev) if seen is None else seen
    rows = [(eid, ev["seq"], ev["t_start"], mode, ev.get("salience", 0)) for eid, mode in sorted(seen.items())]
    db.executemany("INSERT OR REPLACE INTO observation VALUES (?,?,?,?,?)", rows)


def _put_rumor(db, state, ev: dict) -> None:
    """Place-layer rows for knows(): a rumor arriving at a settlement reaches residents of every site in it."""
    if ev["kind"] != "rumor":
        return
    p = ev["payload"]
    places = [p["place"]] + [eid for eid, e in state["entities"].items() if e.get("type") == "loc" and e.get("parent") == p["place"]]
    db.executemany("INSERT OR IGNORE INTO place_claim VALUES (?,?,?,?)", [(pl, p["claim_id"], p["claim_id"], ev["t_start"]) for pl in places])


def put_claims(db, claims: list[dict]) -> None:
    db.executemany("INSERT OR REPLACE INTO claim VALUES (?,?,?,?,?,?)",
                   [(c["id"], c["statement"], c["truth"], c["sensitivity"], c.get("about"), c.get("derived_from")) for c in claims])


# ---------- build ----------

def rebuild(db: sqlite3.Connection, state: dict, events: list[dict], claims: list[dict] = (), base: tuple[int, dict] | None = None,
            perceivers: dict[int, dict[str, str]] | None = None) -> None:
    """Drop every derived row and rebuild from `state` (the projection of `events`). With `base` (seq, state) the
    per-event rows that need the state at each event start from that state, for history the current rules cannot replay
    from the beginning (store.bridge). Events before the bridge keep their character memory (MEM7-10): their observations
    come from the perceivers stamped at commit (`perceivers`, seq -> {entity: mode}, store.perceivers), and their text,
    causes and rumour reach from the bridge state (names, atoms and the map, which those rows read, only grow)."""
    with db:
        for t in TABLES + ["fts", "fts_names", "fts_events"]:
            db.execute(f"DELETE FROM {t}")
        for eid in state["entities"]:
            _put_entity(db, state, eid)
        for a in state["atoms"]:
            _put_atom(db, a)
        db.executemany("INSERT OR IGNORE INTO competitor VALUES (?,?)", state["competitors"])
        for key in state["relationships"]:
            _put_relationship(db, state, key)
        for holder in {b["holder_id"] for b in state["beliefs"]}:
            _put_beliefs(db, state, holder)
        for item in state["open_items"].values():
            _put_open_item(db, item)
        for row in state["schedule"].values():
            _put_schedule(db, row)
        db.executemany("INSERT OR REPLACE INTO location_visit VALUES (?,?,?)",
                       [(k, v["last_seq"], v["last_t"]) for k, v in state["location_visit"].items()])
        for ev in events:
            _put_event(db, state, ev)
        put_claims(db, list(claims) or [dict(v, id=k) for k, v in state.get("claims", {}).items()])
        # observations need the state at each event. project.replay([]) holds the atoms as an indexed Atoms chain: from a
        # plain empty_state() list every atom lookup scanned the history, so a rebuild was quadratic (PER-06)
        replayed = project.replay([]) if base is None else project.replay([], base[1])
        fold = SUP.Fold(events)                      # a superseded batch (/review) leaves no rows but its void event rows
        for ev in events:
            if SUP.void_seq(state, ev["seq"]):
                if base is None or ev["seq"] > base[0]:
                    replayed = fold.step(replayed, ev)
                continue
            if base is not None and ev["seq"] <= base[0]:
                if perceivers and ev["seq"] in perceivers:
                    _put_observations(db, replayed, ev, perceivers[ev["seq"]])
                _put_event_text(db, replayed, ev)
                _put_causes(db, replayed, ev)
                _put_provenance(db, replayed, ev)
                _put_rumor(db, replayed, ev)
                continue
            replayed = fold.step(replayed, ev)
            _put_observations(db, replayed, ev)
            _put_event_text(db, replayed, ev)
            _put_causes(db, replayed, ev)
            _put_provenance(db, replayed, ev)
            _put_rumor(db, replayed, ev)
        db.execute("INSERT OR REPLACE INTO meta VALUES ('seq', ?)", (str(state["seq"]),))
        db.execute("INSERT OR REPLACE INTO meta VALUES ('ix_version', ?)", (str(IX_VERSION),))


def provenance(db: sqlite3.Connection) -> dict[str, str]:
    """{ix_version, anchor} as stored in the index meta (absent keys left out)."""
    q = ",".join("?" * len(PROVENANCE))
    return dict(db.execute(f"SELECT key, value FROM meta WHERE key IN ({q})", PROVENANCE).fetchall())


def update(db: sqlite3.Connection, before: dict, after: dict, ev: dict, tx: bool = True) -> None:
    """Apply the delta of one event. `after` must be `project.apply(before, ev)`. With tx=False the caller holds the
    transaction (one commit for a whole turn)."""
    if tx:
        with db:
            _update(db, before, after, ev)
    else:
        _update(db, before, after, ev)


def _update(db: sqlite3.Connection, before: dict, after: dict, ev: dict) -> None:
    seq = ev["seq"]
    if SUP.void_seq(after, seq):                     # a superseded event or its marker: only its void row (as rebuild writes)
        _put_event(db, after, ev)
        db.execute("INSERT OR REPLACE INTO meta VALUES ('seq', ?)", (str(seq),))
        return
    if True:
        touched = {p["id"] for p in ev["participants"]} | {c["entity"] for c in ev["changes"]}
        if ev["kind"] == "create_entity":
            touched.add(ev["payload"]["entity"]["id"])
        if ev["kind"] in ("author", "develop"):
            touched.add(ev["payload"]["entity"])
        # atoms: new rows, plus rows this event closed (rec_to == seq) or that a correction touched
        old, new = before["atoms"], after["atoms"]
        if isinstance(new, project.Atoms):              # new atoms plus the positions this event replaced
            # history order matters: a superseded row and its replacement can share a key, and the replacement wins
            changed = [new[i] for i in sorted(new.touched) if i < len(old)] + new[len(old):]
        else:
            changed = [a for i, a in enumerate(new) if i >= len(old) or a is not old[i]]   # shared atoms are untouched
        for a in changed:
            if a["event_seq"] == seq or a["rec_to"] == seq:
                _put_atom(db, a)
                if a["subject"] in after["entities"]:
                    touched.add(a["subject"])
        db.executemany("INSERT OR IGNORE INTO competitor VALUES (?,?)", after["competitors"][len(before["competitors"]):])
        for eid in touched:
            if eid in after["entities"]:
                _put_entity(db, after, eid)
        for key, r in after["relationships"].items():
            if r["last_seq"] == seq:
                _put_relationship(db, after, key)
        for holder in {b["holder_id"] for b in after["beliefs"] if b["source_event"] == seq or b["valid_to"] == ev["t_start"]}:
            _put_beliefs(db, after, holder)
        for item in after["open_items"].values():
            if item["event_seq"] == seq or item != before["open_items"].get(item["id"]):
                _put_open_item(db, item)
        for row in after["schedule"].values():
            if row != before["schedule"].get(row["id"]):
                _put_schedule(db, row)
        for k, v in after["location_visit"].items():
            if v["last_seq"] == seq:
                db.execute("INSERT OR REPLACE INTO location_visit VALUES (?,?,?)", (k, v["last_seq"], v["last_t"]))
        _put_event(db, after, ev)
        _put_observations(db, after, ev)
        _put_event_text(db, after, ev)
        _put_causes(db, after, ev)
        _put_provenance(db, after, ev)
        if ev["kind"] == "claim":
            put_claims(db, [dict(after["claims"][ev["payload"]["id"]], id=ev["payload"]["id"])])
        _put_rumor(db, after, ev)
        db.execute("INSERT OR REPLACE INTO meta VALUES ('seq', ?)", (str(seq),))


def apply_and_index(db: sqlite3.Connection, state: dict, ev: dict) -> dict:
    after = project.apply(state, ev)
    update(db, state, after, ev)
    return after


# ---------- verification and queries ----------

def checksums(db: sqlite3.Connection) -> dict[str, str]:
    """Order-independent sha256 per table: the acceptance check for rebuild == incremental."""
    out = {}
    for t in TABLES + ["fts", "fts_names", "fts_events"]:
        cols = {"fts": "entity_id,names,aliases,title,body", "fts_names": "entity_id,names", "fts_events": "seq,body"}.get(t, "*")
        where = f" WHERE key NOT IN ({','.join('?' * len(PROVENANCE))})" if t == "meta" else ""
        rows = sorted(project.canonical_json(list(r)) for r in db.execute(f"SELECT {cols} FROM {t}{where}", PROVENANCE if where else ()))
        out[t] = hashlib.sha256("\n".join(rows).encode()).hexdigest()[:16]
    return out


def true_at(db: sqlite3.Connection, subject: str, attr: str, t: int) -> str | None:
    """Code of the atom true at game time t under the current record (corrections skipped)."""
    row = db.execute(
        "SELECT a.code FROM atom a WHERE a.subject=? AND a.attr=? AND a.valid_from<=? AND (a.valid_to IS NULL OR a.valid_to>?) "
        "AND NOT EXISTS (SELECT 1 FROM atom c WHERE c.supersedes=a.code AND c.kind='correction') "
        "ORDER BY a.rec_from DESC LIMIT 1", (subject, attr, t, t)).fetchone()
    return row[0] if row else None


def search(db: sqlite3.Connection, query: str, limit: int = 10) -> list[tuple[str, float]]:
    """Full-text search over entity names, aliases, titles and prose; ids like NPC-000014 are one token."""
    q = " ".join(f'"{tok}"' for tok in query.split())
    return db.execute("SELECT entity_id, bm25(fts, 0, 10, 8, 4, 1) AS r FROM fts WHERE fts MATCH ? ORDER BY r LIMIT ?", (q, limit)).fetchall()


def _trigrams(s: str) -> set[str]:
    s = s.lower()
    return {s[i:i + 3] for i in range(len(s) - 2)}


def find_names(db: sqlite3.Connection, text: str, limit: int = 5) -> list[tuple[str, str, int]]:
    """Fuzzy name lookup: candidates share a trigram with the text or one of its single deletions
    (so `Elra` reaches `Elara`), ranked by edit distance to the closest word of the stored name."""
    from .names import levenshtein
    variants = {text} | {text[:i] + text[i + 1:] for i in range(len(text))}
    grams = set().union(*(_trigrams(v) for v in variants if len(v) >= 3))
    if not grams:
        return []
    q = " OR ".join(f'"{g}"' for g in sorted(grams) if '"' not in g)
    rows = db.execute("SELECT entity_id, names FROM fts_names WHERE fts_names MATCH ?", (q,)).fetchall()
    scored = []
    for eid, names in rows:
        d = min(levenshtein(text.lower(), w, cap=3) for w in names.lower().split())
        scored.append((eid, names.split(" ")[0], d))
    scored.sort(key=lambda x: (x[2], x[0]))
    return scored[:limit]
