"""Acquisition provenance (P2, docs/working/PROVENANCE_AUDIT_AND_PLAN_2026-11-20.md): how a holder came by a thing.

Pure reads over the live event log. Nothing here writes canon and the projector never reads what this reads: a transfer's
optional `method` (event.schema.json, a closed enum) is set by every emitter and read only here, so replay and
`rules_version` are untouched. An event recorded before `method` existed reads "unknown"; nothing is ever guessed.

What counts as coming by a thing, one record per (event, thing, holder):
- `transfer`: to the receiver, by the event's `method` (or "unknown");
- `discover`: a find ("find");
- `create_entity` of an item with `made_by`: the maker's work ("craft"; `make` only puts it in their pack);
- `keepsake`: a thing left to the PC by a friend ("inheritance", the item's story says so) or the one carried from the life
  before ("origin").

Moves that put away, return or carry a thing (`stash`, `recovery`, `loan_return`, an `alter` take or put) are custody, not
acquisition: they stay in an item's chain of custody but never replace how its holder came by it.

The rows are built by `rows` from an event and the state just after it, and the index (`index.py`, table `provenance`)
stores exactly those rows, so a long campaign is answered from the index and a short one, or a test, from the log.
Superseded turns (/review) leave no rows: the index skips void events and every query also applies `store.live_clause`.
"""
from __future__ import annotations

from typing import NamedTuple

from . import project
from . import supersede as SUP

UNKNOWN = "unknown"
CUSTODY = frozenset({"stash", "recovery", "loan_return", "pick_up", "put_down"})   # carried, put away or given back
COLS = ("seq", "event_id", "key", "holder", "frm", "method", "kind", "qty", "t", "cites", "loc", "actor")   # loc, actor: P0-3


class Record(NamedTuple):
    """One acquisition (or custody move): the event, how, from whom (or where), when; then what, how many, and the other
    leg of the same sale (`deal`, an event id) when there is one."""
    event_id: str
    seq: int
    method: str
    frm: str | None
    t: int
    holder: str
    key: str
    qty: int
    kind: str
    deal: str | None = None
    loc: str | None = None           # P0-3: where it happened: the event's own place, else where its actor (or the holder) stood then
    actor: str | None = None         # P0-3: who did it (the event's participant in the actor role), when the event names one
    causes: tuple = ()               # P0-3: the ids of the events this one cites as its causes, oldest first


# ---------- the row builder (shared by the index's rebuild and update, and the log path here) ----------

def _cited_transfer(state: dict, ev: dict) -> int | None:
    """The seq of the last transfer this event cites: the other leg of a sale cites its first leg last (turn.stage)."""
    out = None
    for code in ev.get("causes") or ():
        a = project.find_atom(state, code)
        seq = a["event_seq"] if a else None
        if isinstance(seq, int) and 0 <= seq < len(state["events"]) and state["events"][seq]["kind"] == "transfer":
            out = seq
    return out


def rows(state: dict, ev: dict) -> list[tuple]:
    """The provenance rows of one event (COLS order), from the event and the state just after it. P0-3: each row ends with
    where it happened and who did it: the event's own place, else where its actor (else the receiver) stood in canon just
    after it (a hand-over moves no one), and the event's participant in the actor role. The index (rebuild and update) and
    the log path (`_live_rows`) both pass the state just after the event, so the two read alike."""
    actor = next((q.get("id") for q in ev.get("participants") or () if q.get("role") == "actor"), None)
    ents = state["entities"]
    out = []
    for r in _rows(state, ev):
        loc = _place(ev.get("loc")) or _place((ents.get(actor or "") or {}).get("loc")) or _place((ents.get(r[3] or "") or {}).get("loc"))
        out.append(r + (loc, actor))
    return out


def _rows(state: dict, ev: dict) -> list[tuple]:
    k, p, seq, t = ev["kind"], ev.get("payload") or {}, ev["seq"], ev["t_start"]
    ents = state["entities"]
    if k == "transfer":
        key = p.get("item") or p.get("itype")
        return [(seq, ev["id"], key, p["to"], p["from"], p.get("method") or UNKNOWN, k, p["qty"], t, _cited_transfer(state, ev))]
    if k == "discover":
        return [(seq, ev["id"], p["itype"], p["entity"], p.get("at"), "find", k, p["qty"], t, None)]
    if k == "create_entity":
        e = p.get("entity") or {}
        if e.get("type") == "item" and e.get("made_by"):
            return [(seq, ev["id"], e["id"], e["made_by"], None, "craft", k, 1, t, None)]
        return []
    if k == "keepsake":
        story = str((ents.get(p["item"]) or {}).get("story") or "")
        return [(seq, ev["id"], p["item"], p["entity"], None, "inheritance" if story.startswith("left to you by") else "origin", k, 1, t, None)]
    if k == "alter" and p.get("op") in ("take", "put"):
        loc = next((c for c in ev.get("changes", ()) if c["entity"] == p["item"] and c["path"] == "loc"), None)
        if p["op"] == "take":
            return [(seq, ev["id"], p["item"], p["by"], loc["before"] if loc else None, "pick_up", k, 1, t, None)]
        if loc and loc["after"]:
            return [(seq, ev["id"], p["item"], loc["after"], p["by"], "put_down", k, 1, t, None)]
    return []


# ---------- reads ----------

def _live_rows(source) -> list[tuple]:
    """Every provenance row of the live history of `source` (a store or a list of events), from the log."""
    events = source.events() if hasattr(source, "events") else list(source)
    live = getattr(source, "live_seq", None)
    fold, out = SUP.Fold(events), []
    final = project.replay([])                          # an indexed atom chain: code lookups stay cheap (index.rebuild)
    for ev in events:
        final = fold.step(final, ev)
    fold, state = SUP.Fold(events), project.replay([])
    for ev in events:                                   # each row from the state just after its event, as index.rebuild builds it
        state = fold.step(state, ev)
        if SUP.void_seq(final, ev["seq"]) or (live is not None and not live(ev["seq"])):
            continue
        out += rows(state, ev)
    return out


def _index_rows(db, source, where: str, args: tuple) -> list[tuple]:
    clause, extra = source.live_clause("seq") if hasattr(source, "live_clause") else ("", [])
    return [tuple(r) for r in db.execute(f"SELECT {','.join(COLS)} FROM provenance WHERE {where}{clause} ORDER BY seq", (*args, *extra))]


def _records(rs: list[tuple], partners, detail=None) -> list[Record]:
    out = []
    for seq, eid, key, holder, frm, method, kind, qty, t, cites, loc, actor in rs:
        causes = detail(seq) if detail else ()
        out.append(Record(eid, seq, method, frm, t, holder, key, qty, kind, partners(seq, holder, frm, cites), loc, actor, causes))
    return out


# ---------- P0-3: the events a record rests on (its causes), derived on read ----------

def _place(x):
    """A place id, or None: an event's `loc` or a position that names a person or a thing is no place."""
    return x if isinstance(x, str) and x.startswith("LOC-") else None


def _detail_log(events: list[dict]):
    """seq -> the ids of the events it cites as causes (its `causes` codes, by their atoms), oldest first."""
    by_seq = {e["seq"]: e for e in events}
    state = None

    def detail(seq):
        nonlocal state
        codes = (by_seq.get(seq) or {}).get("causes") or ()
        if not codes:
            return ()
        if state is None:
            state, fold = project.replay([]), SUP.Fold(events)
            for ev in events:
                state = fold.step(state, ev)
        seqs = sorted({a["event_seq"] for a in (project.find_atom(state, c) for c in codes) if a and isinstance(a.get("event_seq"), int)})
        return tuple(by_seq[x]["id"] for x in seqs if x in by_seq and x != seq)
    return detail


def _detail_index(db, source):
    """The same from the index's cause table."""
    def detail(seq):
        cs = db.execute("SELECT DISTINCT e.id, c.cause FROM cause c JOIN event e ON e.seq = c.cause WHERE c.effect=? AND c.cause<>? ORDER BY c.cause",
                        (seq, seq)).fetchall()
        return tuple(x[0] for x in cs)
    return detail


def _partner_fn(db, source, every: list[tuple] | None):
    """The other leg of a sale: a transfer between the same two the other way, citing this one or cited by it."""
    def from_rows(seq, holder, frm, cites):
        for r in every:
            if r[6] == "transfer" and r[3] == frm and r[4] == holder and (r[0] == cites or r[9] == seq):
                return r[1]
        return None

    def from_index(seq, holder, frm, cites):
        rs = _index_rows(db, source, "kind='transfer' AND holder=? AND frm=? AND (seq=? OR cites=?)", (frm, holder, cites if cites is not None else -1, seq))
        return rs[0][1] if rs else None
    return from_rows if db is None else from_index


def acquisition(source, holder: str, key: str, db=None) -> list[Record]:
    """How `holder` came by `key` (an ITM- item id or a goods type), oldest first, over live events only: every record that
    brought it to them, custody moves left out (a stash and back, a recovery). With `db` (an index connection) the indexed
    rows are read; else the log of `source` (a store or a list of events). Empty when the records do not say."""
    if db is not None:
        rs = _index_rows(db, source, "holder=? AND key=?", (holder, key))
        part, det = _partner_fn(db, source, None), _detail_index(db, source)
    else:
        every = _live_rows(source)
        rs = [r for r in every if r[3] == holder and r[2] == key]
        part, det = _partner_fn(None, source, every), _detail_log(_events(source))
    return [r for r in _records(rs, part, det) if r.method not in CUSTODY]


def how_acquired(source, holder: str, key: str, db=None) -> str:
    """The method of the latest live acquisition of `key` by `holder`, or "unknown" when the records do not establish one."""
    acq = acquisition(source, holder, key, db)
    return acq[-1].method if acq else UNKNOWN


def custody(source, iid: str, db=None) -> list[Record]:
    """The full chain of custody of one ITM- item, oldest first: made, kept, found, every hand it passed through, every
    time it was put away, set down or taken up. Each record's `holder` is where it went and `frm` where it came from."""
    if db is not None:
        rs = _index_rows(db, source, "key=?", (iid,))
        part, det = _partner_fn(db, source, None), _detail_index(db, source)
    else:
        every = _live_rows(source)
        rs = [r for r in every if r[2] == iid]
        part, det = _partner_fn(None, source, every), _detail_log(_events(source))
    return _records(rs, part, det)


def _events(source) -> list[dict]:
    return source.events() if hasattr(source, "events") else list(source)


def origin(source, iid: str, db=None, state: dict | None = None) -> tuple[str | None, Record | None]:
    """P0-3: the original owner of one ITM- item and the record that makes them so: the first live record of its chain of
    custody (`custody`). Its giver when that record is a hand-over (the one who held it before it passed on), else its
    holder (the maker, the one who found it or brought it from the old life). With no record at all, the item's own
    `made_by` or `owner` in `state` when it names one; else (None, None): never a guess."""
    chain = custody(source, iid, db)
    if chain:
        first = chain[0]
        who = first.frm if first.kind == "transfer" and first.frm else first.holder
        return who, first
    e = ((state or {}).get("entities") or {}).get(iid) or {}
    return (e.get("made_by") or e.get("owner")), None


# ---------- said to the holder (P4: /inspect, and an NPC who took part, answer "how did I get it?") ----------

# How the holder came by it, said to them: {n} is "it" or "2 bread", {frm} who (or where) it came from. Every method the
# schema allows that brings a thing to its holder has a phrase; a method without one is told as unknown, never guessed.
SAY = {"purchase": "you bought {n} from {frm}", "sale": "{frm} paid you {n} for what you sold", "gift": "{frm} gave you {n}",
       "loan": "{frm} lent you {n}", "theft": "you stole {n} from {frm}", "find": "you found {n}{at}", "craft": "you made {n}",
       "wage": "{frm} paid you {n} for your work", "rent": "{frm} paid you {n} in rent", "fine": "{frm} paid you {n} as a fine",
       "care": "{frm} paid you {n} for your care", "repayment": "{frm} paid you back {n}", "bribe": "{frm} slipped you {n} as a bribe",
       "inheritance": "{n} was left to you", "origin": "you brought {n} with you from the life you left"}
NOT_ESTABLISHED = "You have {label}, but the available records do not establish how you first acquired it."


def say(r: Record, label: str, name) -> str:
    """One record as a sentence to its holder (no day): what the record says, and only that. `name(id)` names a person or
    place as the holder knows them."""
    n = "it" if r.key.startswith("ITM-") else f"{r.qty} {label}"
    frm = name(r.frm) if r.frm else "someone"
    where = f" at {name(r.loc)}" if r.loc and r.loc != r.frm else ""   # P0-3: where it happened, when the records place it
    if r.method not in SAY:                               # unknown, or a method with no phrase: never a guess
        return f"{n} came to you from {frm}{where}; the records do not say how" if r.frm else f"{n} came to you{where}; the records do not say how"
    return SAY[r.method].format(n=n, frm=frm, at=f" at {frm}" if r.frm else "") + ("" if r.method in ("find", "origin", "inheritance") else where)


def account(source, holder: str, key: str, label: str, name, day, have: int = 0, db=None, keep: int = 3, said=frozenset()) -> list[str]:
    """How `holder` came by `key`, one line per live acquisition (the latest `keep`, oldest first, each with its day), from
    `acquisition` only. When they have it and no record says how, the one honest line (spec 8.3): the available records do
    not establish how they first acquired it. Methods in `said` are already told by the caller (a keepsake's origin)."""
    acq = acquisition(source, holder, key, db)
    shown = [r for r in acq if r.method not in said]
    out = []
    if len(shown) > keep:
        out.append(f"Earlier records: {len(shown) - keep} more.")
    for r in shown[-keep:]:
        s = say(r, label, name)
        out.append(f"Day {day(r.t)}: {s[:1].upper() + s[1:]}.")
    if have and (not acq or acq[0].method == UNKNOWN):
        the = label if label.lower().startswith(("the ", "a ", "an ")) else f"the {label}"
        out.append(NOT_ESTABLISHED.format(label=the))
    return out
