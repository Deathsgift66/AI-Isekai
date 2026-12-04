"""Event projector (Implementation Spec section 2).

`apply(state, ev)` is a pure function: it returns a new state and never mutates its input.
`changes` are the only writes to entity attributes; the per-kind handlers check that the
payload agrees with those changes and maintain the side tables (beliefs, relationships,
open items, schedule, prose, visits). Every write emits atom rows with codes from
`codes.encode(atom_counter)`.

State is plain JSON so `records(state)` is a byte-stable dump for replay comparison.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
from pathlib import Path

from . import codes
from . import disciplines as DSC
from . import weakness as WK

ROOT = Path(__file__).resolve().parents[1]
RULES = ROOT / "rules"
MECH = json.loads((RULES / "mechanics.json").read_text())
REF = json.loads((RULES / "referee.json").read_text())
PROG = json.loads((RULES / "progression.json").read_text())
COND = json.loads((RULES / "conditions.json").read_text())
REF = json.loads((RULES / "referee.json").read_text())
_MISSING = object()


class ProjectError(Exception):
    """An event cannot be applied. `reason` is a short machine-readable tag."""

    def __init__(self, reason: str, detail: str = ""):
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason = reason


class StaleWrite(ProjectError):
    def __init__(self, detail: str):
        super().__init__("stale_write", detail)


# A chapter is this many turns; the develop cap counts per chapter derived from the event's turn (state["chapter"]
# is never written, which keeps the fixtures stable).
CHAPTER_TURNS = 100


def canonical_json(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=_json_default)


# Replay semantics (00_architecture.md, "Replay versions"). SEMANTICS is bumped by hand whenever the projector's output
# for an existing event stream changes on purpose; the golden-replay guard (test_project.py) fails until it is. New
# events are stamped with it (`semantics`), so a handler can keep the old behaviour for events recorded before a fix:
#   1  the version split (events before it carry no stamp; absent counts as 0)
#   2  a belief supersedes an open belief of its claim family only if at least as confident or first-hand (MEM-03)
#   3  an NPC keeps at most TRACES_PER_PAIR emotional traces per (emotion, target), the strongest (NPC-09)
#   4  experience (adaptation.py): a payment (a transfer with a `for` purpose) is not a gift, and help is recognised
#      by the action's labor roll (the relate's `causes`), not only by the event just before the relate
#   5  an apology softens a listener's anger and resentment toward the speaker at most once per
#      affect.json `apology_window_minutes`; a new offence opens the window again (LIT-06)
#   6  the projector is a backstop for goods and coin (ECO-03): only kinds that move goods may change an inventory
#      (INVENTORY_KINDS), `discover` and `keepsake` only their own key, an `economy` event never gives a trader a unique
#      item nor raises a holding past mechanics.json `economy_bounds`, and a unique item (an ITM- key) is held by one
#      entity at most, one of it
SEMANTICS = 6
BELIEF_CONFIDENCE_SEMANTICS = 2
TRACE_PAIR_SEMANTICS = 3
EXPERIENCE_SEMANTICS = 4
APOLOGY_SEMANTICS = 5
BACKSTOP_SEMANTICS = 6
# The kinds that may change an inventory (BACKSTOP_SEMANTICS): goods change hands, are used up, found, given as a
# keepsake, traded off-screen, or made for a last wish. Nothing else (a skill learned, a death, a promise) moves coin.
INVENTORY_KINDS = frozenset({"transfer", "consume", "discover", "keepsake", "economy", "life", "make", "alter"})   # make: new kind (AG3); alter: picking a thing up or setting it down
TRACES_PER_PAIR = 2
# What replay reads: these rules files (at import) and these modules (while applying events). Nothing else is hashed,
# so a change to a system replay never consults (codex, watch, economy, ...) does not invalidate every checkpoint.
REPLAY_RULES = ("mechanics.json", "referee.json", "progression.json", "conditions.json", "affect.json", "personality.json",
                "adaptation.json", "disciplines.json")
REPLAY_CODE = ("project.py", "codes.py", "affect.py", "perception.py", "personality.py", "adaptation.py", "disciplines.py",
               "weakness.py", "supersede.py")                    # supersede.py: the projection of turn_superseded (/review)
_RV: list = []


def rules_version() -> str:
    """The replay identifier: SEMANTICS plus a hash of what replay reads (REPLAY_RULES, REPLAY_CODE). A checkpoint is
    trusted only under the identifier that made it. Computed once per process."""
    if _RV:
        return _RV[0]
    h = hashlib.sha256(f"semantics:{SEMANTICS}".encode())
    for p in [RULES / n for n in REPLAY_RULES] + [Path(__file__).with_name(n) for n in REPLAY_CODE]:
        h.update(p.name.encode() + b"\0" + p.read_bytes())
    _RV.append(h.hexdigest()[:12])
    return _RV[0]


def stamp() -> dict:
    """The version fields every newly recorded event carries."""
    return {"rules_version": rules_version(), "semantics": SEMANTICS}


def empty_state() -> dict:
    return {"seq": -1, "clock": 0, "chapter": 1, "atom_counter": 0, "entities": {}, "atoms": [],
            "competitors": [], "beliefs": [], "relationships": {}, "relate_log": [], "open_items": {},
            "schedule": {}, "location_visit": {}, "events": [], "prose": {}, "develop_counts": {}, "jobs": []}


def records(state: dict) -> bytes:
    return canonical_json(state).encode()


# ---------- attribute paths ----------

def read(state: dict, entity: str, path: str):
    node = state["entities"].get(entity)
    if node is None:
        raise ProjectError("unknown_entity", entity)
    for part in path.split("."):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node


def _write(state: dict, entity: str, path: str, value) -> None:
    node = state["entities"][entity]
    parts = path.split(".")
    for part in parts[:-1]:
        node = node.setdefault(part, {})
        if not isinstance(node, dict):
            raise ProjectError("bad_path", f"{entity}.{path}")
    if value is None:
        node.pop(parts[-1], None)
    else:
        node[parts[-1]] = value


# ---------- atoms ----------

def _alloc(state: dict) -> str:
    code = codes.encode(state["atom_counter"])
    state["atom_counter"] += 1
    return code


class Chain:
    """An append-only history list that states share (atoms, events, competitor pairs). Items live in frozen chunks
    plus a short private tail, so a copy for the next event costs O(chunk) instead of O(history); replacing an item
    copies only its chunk. JSON, equality and iteration see a plain list. Items are never mutated in place."""
    __slots__ = ("_chunks", "_tail")
    SIZE = 2048

    def __init__(self, items=()):
        items = list(items)
        k = len(items) - len(items) % self.SIZE
        self._chunks = tuple(items[i:i + self.SIZE] for i in range(0, k, self.SIZE))
        self._tail = items[k:]

    def _share(self, out):
        out._chunks, out._tail = self._chunks, list(self._tail)
        return out

    def fork(self):
        return self._share(object.__new__(type(self)))

    def __len__(self):
        return len(self._chunks) * self.SIZE + len(self._tail)

    def _at(self, i: int):
        n = len(self)
        if i < 0:
            i += n
        if not 0 <= i < n:
            raise IndexError("history index out of range")
        return divmod(i, self.SIZE)

    def __getitem__(self, i):
        if isinstance(i, slice):
            return [self[j] for j in range(*i.indices(len(self)))]
        c, o = self._at(i)
        return self._chunks[c][o] if c < len(self._chunks) else self._tail[o]

    def __setitem__(self, i, value):
        c, o = self._at(i)
        if c < len(self._chunks):                        # a frozen chunk may be shared: replace a copy of it
            chunk = list(self._chunks[c])
            chunk[o] = value
            self._chunks = self._chunks[:c] + (chunk,) + self._chunks[c + 1:]
        else:
            self._tail[o] = value

    def append(self, value):
        self._tail.append(value)
        if len(self._tail) == self.SIZE:
            self._chunks += (self._tail,)
            self._tail = []

    def __iadd__(self, values):
        for v in values:
            self.append(v)
        return self

    def __iter__(self):
        for c in self._chunks:
            yield from c
        yield from self._tail

    def __reversed__(self):
        yield from reversed(self._tail)
        for c in reversed(self._chunks):
            yield from reversed(c)

    def __eq__(self, other):
        return isinstance(other, (list, Chain)) and len(self) == len(other) and all(a == b for a, b in zip(self, other))

    def __repr__(self):
        return f"{type(self).__name__}({list(self)!r})"

    def __reduce__(self):
        return (type(self), (list(self),))


def _json_default(o):
    if isinstance(o, Chain):
        return list(o)
    raise TypeError(f"{type(o).__name__} is not JSON serialisable")


class Atoms(Chain):
    """The atom history with lookup tables that live beside it, never inside canon (records and JSON see a plain list).
    `open` maps (subject, attr) to the newest open atom's position, `by_code` maps a code to its position, `corrected`
    holds codes replaced by a correction and `touched` the positions replaced while applying the current event. Every
    lookup is checked against the list itself and falls back to a scan, so a stale table can slow a query, never
    change its answer."""
    __slots__ = ("open", "by_code", "corrected", "touched", "multi")

    @classmethod
    def build(cls, items) -> "Atoms":
        out = cls(items)
        out.open, out.by_code, out.corrected, out.touched, out.multi = {}, {}, set(), set(), set()
        for i, a in enumerate(out):
            out.by_code[a["code"]] = i
            if a["kind"] == "event":
                out.multi.add((a["subject"], a["attr"]))
            elif a["valid_to"] is None and a["rec_to"] is None:
                out.open[(a["subject"], a["attr"])] = i
            if a["kind"] == "correction" and a["supersedes"]:
                out.corrected.add(a["supersedes"])
        return out

    def fork(self) -> "Atoms":
        out = self._share(object.__new__(Atoms))
        out.open, out.by_code, out.corrected, out.touched, out.multi = dict(self.open), self.by_code, set(self.corrected), set(), self.multi
        return out                         # by_code and multi only gain entries, and every use is verified or scans: shared

    def __reduce__(self):
        return (Atoms.build, (list(self),))


def _is_open(a: dict, subject: str, attr: str | None) -> bool:
    return a["subject"] == subject and a["attr"] == attr and a["valid_to"] is None and a["rec_to"] is None


def _note_append(atoms, a: dict, single: bool = True) -> None:
    if isinstance(atoms, Atoms):
        i = len(atoms) - 1
        atoms.by_code[a["code"]] = i
        if not single:                                  # several open atoms per key (one per event): lookups scan
            atoms.multi.add((a["subject"], a["attr"]))
        elif a["valid_to"] is None and a["rec_to"] is None:
            atoms.open[(a["subject"], a["attr"])] = i
        if a["kind"] == "correction" and a["supersedes"]:
            atoms.corrected.add(a["supersedes"])


def _open_atom(state: dict, subject: str, attr: str | None):
    i = _open_atom_index(state, subject, attr)
    return state["atoms"][i] if i is not None else None


def _open_atom_index(state: dict, subject: str, attr: str | None) -> int | None:
    atoms = state["atoms"]
    if isinstance(atoms, Atoms) and (subject, attr) not in atoms.multi:
        if (subject, attr) not in atoms.open:
            return None                                 # no atom for this key has been open since the table was built
        i = atoms.open[(subject, attr)]
        if i < len(atoms) and _is_open(atoms[i], subject, attr):
            return i
    for i in range(len(atoms) - 1, -1, -1):
        a = atoms[i]
        if a["subject"] == subject and a["attr"] == attr and a["valid_to"] is None and a["rec_to"] is None:
            return i
    return None


def find_atom(state: dict, code: str):
    i = _atom_index(state, code)
    return state["atoms"][i] if i is not None else None


def _atom_index(state: dict, code: str) -> int | None:
    atoms = state["atoms"]
    if isinstance(atoms, Atoms):
        i = atoms.by_code.get(code)
        return i if i is not None and i < len(atoms) and atoms[i]["code"] == code else None
    for i, a in enumerate(atoms):
        if a["code"] == code:
            return i
    return None


def _replace_atom(state: dict, i: int, **fields) -> dict:
    """Atoms are shared between successive states (see `_copy`), so a change is a new dict, never a mutation."""
    new = dict(state["atoms"][i], **fields)
    state["atoms"][i] = new
    if isinstance(state["atoms"], Atoms):
        state["atoms"].touched.add(i)
    return new


def _emit(state: dict, ev: dict, kind: str, subject: str, attr: str | None, value, single=True, supersedes=None) -> str:
    code = _alloc(state)
    if single and supersedes is None:
        i = _open_atom_index(state, subject, attr)
        if i is not None:
            supersedes = _replace_atom(state, i, valid_to=ev["t_start"], rec_to=ev["seq"])["code"]
    if supersedes is not None:
        state["competitors"] += [[code, supersedes], [supersedes, code]]
    state["atoms"].append({"code": code, "kind": kind, "subject": subject, "attr": attr,
                           "value": canonical_json(value), "valid_from": ev["t_start"], "valid_to": None,
                           "rec_from": ev["seq"], "rec_to": None, "event_seq": ev["seq"],
                           "salience": ev.get("salience", 0), "supersedes": supersedes, "anchor": ev.get("anchor")})
    _note_append(state["atoms"], state["atoms"][-1], single)
    return code


def true_at(state: dict, subject: str, attr: str, t: int):
    """Code of the atom believed true at game time t by the current record, else None.

    Rows closed by a later write keep their valid interval; rows replaced by a correction are skipped."""
    for a in reversed(state["atoms"]):
        if (a["subject"] == subject and a["attr"] == attr and not _corrected(state, a["code"])
                and a["valid_from"] <= t and (a["valid_to"] is None or t < a["valid_to"])):
            return a["code"]
    return None


def _corrected(state: dict, code: str) -> bool:
    if isinstance(state["atoms"], Atoms):
        return code in state["atoms"].corrected
    return any(a["supersedes"] == code and a["kind"] == "correction" for a in state["atoms"])


# ---------- helpers ----------

def _change(ev: dict, entity: str, path: str):
    for c in ev["changes"]:
        if c["entity"] == entity and c["path"] == path:
            return c
    return None


def _require_change(ev: dict, entity: str, path: str, before=_MISSING, after=_MISSING, delta=None):
    c = _change(ev, entity, path)
    if c is None:
        raise ProjectError("payload_change_mismatch", f"{ev['kind']} needs a change on {entity}.{path}")
    if before is not _MISSING and c["before"] != before:
        raise ProjectError("payload_change_mismatch", f"{entity}.{path} before {c['before']!r} != payload {before!r}")
    if after is not _MISSING and c["after"] != after:
        raise ProjectError("payload_change_mismatch", f"{entity}.{path} after {c['after']!r} != payload {after!r}")
    if delta is not None and (c["after"] or 0) - (c["before"] or 0) != delta:
        raise ProjectError("payload_change_mismatch", f"{entity}.{path} delta != {delta}")
    return c


def _leaves(obj, prefix=""):
    for k in sorted(obj):
        path = f"{prefix}{k}"
        if isinstance(obj[k], dict) and obj[k]:
            yield from _leaves(obj[k], path + ".")
        else:
            yield path, obj[k]


def _num(v):
    return 0 if v is None else v


def _entity_type(state: dict, eid: str):
    e = state["entities"].get(eid)
    return e.get("type") if e else None


def _holds(state: dict, holder: str, claim_id: str):
    for b in reversed(state["beliefs"]):                # at most one open belief per (holder, claim); recent ones first
        if b["holder_id"] == holder and b["claim_id"] == claim_id and b["valid_to"] is None:
            return b
    return None


def _add_belief(state: dict, ev: dict, holder: str, claim_id: str, stance: str, source_kind: str,
                confidence: float, slant: str = "neutral") -> str:
    claims = state.get("claims", {})

    def root(k):                                        # a story and its retellings share the root claim
        seen = set()
        while claims.get(k, {}).get("derived_from") and k not in seen:
            seen.add(k)
            k = claims[k]["derived_from"]
        return k
    fam = root(claim_id)
    # Events recorded since BELIEF_CONFIDENCE_SEMANTICS: a weaker second-hand retelling no longer erases what the holder
    # saw or was more sure of; older events replay as they were played (the newer version always won).
    weigh = ev.get("semantics", 0) >= BELIEF_CONFIDENCE_SEMANTICS and source_kind not in ("witnessed", "inferred")
    for i, b in enumerate(state["beliefs"]):            # the truth (or a newer retelling) supersedes the family's other versions
        if b["holder_id"] == holder and b["valid_to"] is None and b["claim_id"] != claim_id and root(b["claim_id"]) == fam:
            if weigh and round(confidence, 3) < b["confidence"]:
                continue
            state["beliefs"][i] = dict(b, valid_to=ev["t_start"])
    old = _holds(state, holder, claim_id)
    if old is not None:                                 # beliefs are shared between states: replace, never mutate
        i = next(i for i in range(len(state["beliefs"]) - 1, -1, -1) if state["beliefs"][i] is old)
        state["beliefs"][i] = dict(old, valid_to=ev["t_start"])
    code = _emit(state, ev, "belief", holder, f"belief:{claim_id}", {"stance": stance, "confidence": confidence})
    state["beliefs"].append({"holder_id": holder, "claim_id": claim_id, "stance": stance, "slant": slant,
                             "confidence": round(confidence, 3), "source_kind": source_kind,
                             "source_event": ev["seq"], "valid_from": ev["t_start"], "valid_to": None, "code": code})
    return code


def _rel(state: dict, a: str, b: str) -> dict:
    key = f"{a}|{b}"
    if key not in state["relationships"]:
        state["relationships"][key] = {**{ax: 0 for ax in MECH["relationship"]["axes"]},
                                       "reasons": {}, "first_seq": None, "last_seq": None, "count": 0}
    return state["relationships"][key]


# ---------- per-kind handlers ----------

def _scope(ev, ok):
    """Every change on an event of an older kind must be one the kind is allowed to make."""
    for c in ev["changes"]:
        if not ok(c):
            raise ProjectError("change_scope", f"{ev['kind']} may not change {c['entity']}.{c['path']}")


def _h_move(state, ev):
    p = ev["payload"]
    _scope(ev, lambda c: c["entity"] == p["entity"] and c["path"] == "loc")
    _require_change(ev, p["entity"], "loc", before=p["from"], after=p["to"])
    if p["to"] not in state["entities"]:
        raise ProjectError("unknown_entity", p["to"])
    if _entity_type(state, p["entity"]) == "pc":
        state["location_visit"][p["to"]] = {"last_seq": ev["seq"], "last_t": ev["t_end"]}


def _h_transfer(state, ev):
    p = ev["payload"]
    key = p.get("item") or p["itype"]
    path = f"inventory.{key}"
    _scope(ev, lambda c: c["entity"] in (p["from"], p["to"]) and c["path"].startswith("inventory."))
    _require_change(ev, p["from"], path, delta=-p["qty"])
    _require_change(ev, p["to"], path, delta=p["qty"])
    total = sum(_num(c["after"]) - _num(c["before"]) for c in ev["changes"] if c["path"] == path)
    if total != 0:
        raise ProjectError("conservation", f"{path} sums to {total}")
    if p.get("covert") and _entity_type(state, p["from"]) == "npc" and _entity_type(state, p["to"]) == "pc":
        # unnoticed taking from a person (phase 22): open until it surfaces as a claim
        state.setdefault("covert", {})[str(ev["seq"])] = {"from": p["from"], "to": p["to"], "qty": p["qty"],
                                                          "itype": key, "t": ev["t_start"], "loc": ev.get("location_id")}


def _h_consume(state, ev):
    p = ev["payload"]
    _scope(ev, lambda c: c["entity"] == p["entity"] and c["path"].startswith("inventory."))
    _require_change(ev, p["entity"], f"inventory.{p['itype']}", delta=-p["qty"])


def _h_damage(state, ev):
    p = ev["payload"]
    _scope(ev, lambda c: c["entity"] == p["entity"] and c["path"] == "hp")
    _require_change(ev, p["entity"], "hp", delta=-p["amount"])


def _h_heal(state, ev):
    p = ev["payload"]
    _scope(ev, lambda c: c["entity"] == p["entity"] and c["path"] == "hp")
    _require_change(ev, p["entity"], "hp", delta=p["amount"])
    hp_max = read(state, p["entity"], "hp_max")
    if hp_max is not None and read(state, p["entity"], "hp") > hp_max:
        raise ProjectError("invariant", f"{p['entity']} hp above hp_max")


def _claims_known(state) -> bool:
    """The claim table is checked once it exists: the golden fixture stream (M1 era) learns claims it never declares."""
    return bool(state.get("claims"))


def _h_learn(state, ev):
    p = ev["payload"]
    if p["entity"] not in state["entities"]:
        raise ProjectError("unknown_entity", p["entity"])
    if _claims_known(state) and p["claim_id"] not in state["claims"]:
        raise ProjectError("unknown_claim", p["claim_id"])
    for c in p.get("inferred_from", []):
        a = find_atom(state, c)
        if a is None or a["subject"] != p["entity"] or a["kind"] != "belief" or a["rec_to"] is not None:
            raise ProjectError("inference_not_held", f"{p['entity']} does not hold {c}")
    _add_belief(state, ev, p["entity"], p["claim_id"], "true", p["route"], p.get("confidence", 1.0))


def _h_tell(state, ev):
    p = ev["payload"]
    for who in (p["speaker"], p["listener"]):
        if who not in state["entities"]:
            raise ProjectError("unknown_entity", who)
    if _claims_known(state) and p["claim_id"] not in state["claims"]:
        raise ProjectError("unknown_claim", p["claim_id"])
    if _entity_type(state, p["speaker"]) != "pc" and _holds(state, p["speaker"], p["claim_id"]) is None:
        raise ProjectError("claim_not_held", f"{p['speaker']} does not hold {p['claim_id']}")
    trust = _rel(state, p["listener"], p["speaker"])["trust"] if f"{p['listener']}|{p['speaker']}" in state["relationships"] else 0
    confidence = max(0.1, min(1.0, 0.5 + 0.15 * trust))
    slant = read(state, p["listener"], "psychology.slant") or "neutral"
    _add_belief(state, ev, p["listener"], p["claim_id"], p["stance_asserted"], f"told_by:{p['speaker']}", confidence, slant)


def _h_relate(state, ev):
    p = ev["payload"]
    rm = MECH["relationship"]
    for eid in (p["a"], p["b"]):
        if eid not in state["entities"]:
            raise ProjectError("unknown_entity", eid)
    delta = p["delta"]
    if delta > 0:
        floor, negs = ev["seq"] - rm["recovery_window_events"], []
        for r in reversed(state["relate_log"]):         # appended in seq order: only the recent window matters
            if r["seq"] <= floor:
                break
            if r["a"] == p["a"] and r["b"] == p["b"] and r["axis"] == p["axis"] and r["delta"] < 0:
                negs.append(-r["delta"])
        if negs:
            delta = min(delta, max(1, max(negs) // 2))
    r = _rel(state, p["a"], p["b"])
    new = max(-rm["clamp"], min(rm["clamp"], r[p["axis"]] + delta))
    applied = new - r[p["axis"]]
    r[p["axis"]] = new
    r["count"] += 1
    r["first_seq"] = ev["seq"] if r["first_seq"] is None else r["first_seq"]
    r["last_seq"] = ev["seq"]
    reasons = r["reasons"].setdefault(p["axis"], [])
    reasons.append([abs(p["delta"]), ev["seq"], p["reason_code"]])
    reasons.sort(key=lambda x: (-x[0], -x[1]))
    del reasons[rm["reasons_kept"]:]
    state["relate_log"].append({"seq": ev["seq"], "a": p["a"], "b": p["b"], "axis": p["axis"], "delta": applied})
    _emit(state, ev, "edge", p["a"], f"{p['axis']}:{p['b']}", new)


def _h_promise(state, ev):
    p = ev["payload"]
    if p["id"] in state["open_items"]:
        raise ProjectError("duplicate_id", p["id"])
    code = _emit(state, ev, "open_item", p["id"], "status", "open")
    state["open_items"][p["id"]] = {"id": p["id"], "kind": "promise", "holder": p["holder"], "counterparty": p["counterparty"],
                                    "due_t": p.get("due_t"), "trigger": p.get("trigger"), "status": "open",
                                    "wording": p["wording"], "event_seq": ev["seq"], "code": code}


def _close_item(state, ev, status):
    item = state["open_items"].get(ev["payload"]["item_id"])
    if item is None:
        raise ProjectError("unknown_open_item", ev["payload"]["item_id"])
    if item["status"] != "open":
        raise ProjectError("open_item_closed", f"{item['id']} is {item['status']}")
    item["status"] = status
    item["code"] = _emit(state, ev, "open_item", item["id"], "status", status)


def _h_fulfil(state, ev):
    _close_item(state, ev, "fulfilled")


def _h_break_promise(state, ev):
    _close_item(state, ev, "broken")


# Debts after death (owner decision D1). An obligation that a death ends is closed by an `estate_close` event that says
# how the estate settled it, never by `break_promise`: the dead broke nothing, and the heir owes nothing in person. Both
# kinds are new (accepted only in new events), so no past event projects differently and SEMANTICS is unchanged.
ESTATE_STATUS = {"settled": "settled_by_estate",       # the dead's debt, paid in full from the estate
                 "unpaid": "unpaid_by_estate",         # the estate ran short: the rest is void, recorded as unpaid
                 "passed": "passed_to_heir",           # a debt owed to the dead: the debtor now owes the executor (new item)
                 "void": "void_by_death",              # an errand either party can no longer see through
                 "unfulfillable": "unfulfillable",     # any other promise death makes impossible
                 "unclaimed": "unclaimed_by_estate"}   # owed to the dead, and nobody at all is left to collect it


def _dead(state, eid) -> bool:
    return state["entities"].get(eid, {}).get("status") == "dead"


def _h_estate_close(state, ev):
    """D1: one open promise of a dead party ends as a fact of their estate. Settled or unpaid only on the dead's own
    debts; passed only for a debt owed to the dead, to a new open item of the same debtor owed to a living executor."""
    p = ev["payload"]
    _scope(ev, lambda c: False)
    item = state["open_items"].get(p["item_id"])
    if item is None:
        raise ProjectError("unknown_open_item", p["item_id"])
    side = "holder" if item.get("holder") == p["dead"] else "counterparty" if item.get("counterparty") == p["dead"] else None
    if side is None or not _dead(state, p["dead"]):
        raise ProjectError("not_the_estate", f"{p['item_id']} {p['dead']}")
    out, paid, unpaid = p["outcome"], p.get("paid", 0), p.get("unpaid", 0)
    if paid < 0 or unpaid < 0:
        raise ProjectError("bad_estate", "negative amount")
    if out in ("settled", "unpaid") and (side != "holder" or (out == "settled") != (unpaid == 0)):
        raise ProjectError("bad_estate", f"{out} on the {side} side, unpaid {unpaid}")
    if out in ("passed", "unclaimed") and side != "counterparty":
        raise ProjectError("bad_estate", f"{out} on the {side} side")
    if out == "passed":
        new = state["open_items"].get(p.get("new_item"))     # made for this, by the event just before: never an old debt
        if not new or new["status"] != "open" or new["holder"] != item["holder"] or new["counterparty"] != p.get("to") \
                or new.get("event_seq") != ev["seq"] - 1 or p.get("to") == p["dead"] or _dead(state, p.get("to")):
            raise ProjectError("bad_estate", f"{p['item_id']} passed to {p.get('new_item')}")
    _close_item(state, ev, ESTATE_STATUS[out])
    state["open_items"][p["item_id"]]["estate"] = {k: p[k] for k in ("dead", "paid", "unpaid", "to", "new_item") if k in p}


def _h_estate(state, ev):
    """D1: the account of a dead person's estate, written once their obligations are closed: what was paid, what went
    unpaid, what passed to the executor, and which items and fines it closed. It changes only the dead's `estate`."""
    p = ev["payload"]
    if not _dead(state, p["dead"]):
        raise ProjectError("not_the_estate", p["dead"])
    _scope(ev, lambda c: c["entity"] == p["dead"] and c["path"] == "estate")
    c = _require_change(ev, p["dead"], "estate")
    if c["after"] != {k: v for k, v in p.items() if k != "dead"}:
        raise ProjectError("payload_change_mismatch", f"{p['dead']}.estate")
    for oid in p.get("items", []):
        i = state["open_items"].get(oid)
        if not i or i["status"] not in ESTATE_STATUS.values() or (i.get("estate") or {}).get("dead") != p["dead"]:
            raise ProjectError("bad_estate", f"{oid} is not closed by this estate")
    for case in p.get("fines", []):
        e = state["entities"].get(case, {})
        if e.get("kind") != "case" or e.get("suspect") != p["dead"] or e.get("stage") not in ("fined", "dropped"):
            raise ProjectError("bad_estate", f"{case} is not a closed fine of {p['dead']}")


def _h_create_entity(state, ev):
    pass  # handled before generic checks in apply()


def _h_author(state, ev, develop=False):
    p = ev["payload"]
    if p["entity"] not in state["entities"]:
        raise ProjectError("unknown_entity", p["entity"])
    sections = state["prose"].setdefault(p["entity"], {})
    existing = sections.get(p["section"])
    if "text" in p:
        if existing is not None and not p.get("retcon"):
            raise ProjectError("overwrite_without_retcon", f"{p['entity']}.{p['section']}")
        sections[p["section"]] = p["text"]
    else:
        sections[p["section"]] = (existing + "\n" if existing else "") + p["patch"]
    if develop and p["section"].startswith("ability"):
        key = f"{p['entity']}|{1 + (ev['turn'] - 1) // CHAPTER_TURNS}"
        n = state["develop_counts"].get(key, 0) + 1
        if n > MECH["develop_cap_per_chapter"]:
            raise ProjectError("develop_cap", key)
        state["develop_counts"][key] = n
    _emit(state, ev, "fact", p["entity"], f"prose.{p['section']}", hashlib.sha256(sections[p["section"]].encode()).hexdigest()[:12])


def _h_develop(state, ev):
    _h_author(state, ev, develop=True)


def _h_status_change(state, ev):
    p = ev["payload"]
    _require_change(ev, p["entity"], "status", before=p["from"], after=p["to"])
    if p["from"] in ("dead", "departed") and p["to"] == "alive":
        raise ProjectError("bad_status", f"{p['entity']} cannot return from {p['from']}")
    if p["to"] == "dead":                               # a taking from the dead can never surface (phase 22)
        for k in [k for k, c in state.get("covert", {}).items() if c["from"] == p["entity"]]:
            del state["covert"][k]


def _h_thread_update(state, ev):
    p = ev["payload"]
    if _entity_type(state, p["thread"]) != "thread":
        raise ProjectError("not_a_thread", p["thread"])
    _require_change(ev, p["thread"], "stage", after=p["stage"])


def _h_schedule(state, ev):
    p = ev["payload"]
    if p["id"] in state["schedule"]:
        raise ProjectError("duplicate_id", p["id"])
    if p["due_t"] < ev["t_start"]:
        raise ProjectError("schedule_in_past", p["id"])
    state["schedule"][p["id"]] = {"id": p["id"], "due_t": p["due_t"], "prereq": p.get("prereq"), "cancel_if": p.get("cancel_if"),
                                  "effects": p["effects"], "interruptible": bool(p.get("interruptible", True)),
                                  "visibility": p.get("visibility", ev["visibility"]), "status": "pending"}


def _h_cancel_schedule(state, ev):
    row = state["schedule"].get(ev["payload"]["id"])
    if row is None or row["status"] != "pending":
        raise ProjectError("schedule_not_pending", ev["payload"]["id"])
    row["status"] = "cancelled"


def _h_roll(state, ev):
    for m in ev["payload"]["mods"]:
        if find_atom(state, m["src_code"]) is None:
            raise ProjectError("unknown_code", m["src_code"])


def _h_time_pass(state, ev):
    _scope(ev, lambda c: False)
    if ev["t_end"] <= ev["t_start"]:
        raise ProjectError("time_pass_empty", ev["id"])


def _h_correction(state, ev):
    p = ev["payload"]
    ti = _atom_index(state, p["target_code"])
    if ti is None:
        raise ProjectError("unknown_code", p["target_code"])
    target = state["atoms"][ti]
    if _corrected(state, target["code"]):
        raise ProjectError("already_corrected", p["target_code"])
    current = json.loads(target["value"]) if p["field"] == "value" else target[p["field"]]
    if current != p["from"]:
        raise StaleWrite(f"{p['target_code']}.{p['field']} is {current!r}, not {p['from']!r}")
    target = _replace_atom(state, ti, rec_to=ev["seq"])
    code = _alloc(state)
    new = {**target, "code": code, "kind": "correction", "rec_from": ev["seq"], "rec_to": None,
           "event_seq": ev["seq"], "supersedes": target["code"]}
    if p["field"] == "value":
        new["value"] = canonical_json(p["to"])
        if target["kind"] in ("fact", "correction") and target["subject"] in state["entities"] and target["valid_to"] is None:
            _write(state, target["subject"], target["attr"], p["to"])
    else:
        new[p["field"]] = p["to"]
    state["atoms"].append(new)
    _note_append(state["atoms"], new)
    state["competitors"] += [[code, target["code"]], [target["code"], code]]
    state["jobs"].append({"kind": "dependency_scan", "code": code, "seq": ev["seq"]})


def _h_complication(state, ev):
    p = ev["payload"]
    if find_atom(state, p["source_roll_code"]) is None:
        raise ProjectError("unknown_code", p["source_roll_code"])
    if p["id"] in state["open_items"] or p["schedule_id"] in state["schedule"]:
        raise ProjectError("duplicate_id", p["id"])
    code = _emit(state, ev, "open_item", p["id"], "status", "open")
    state["open_items"][p["id"]] = {"id": p["id"], "kind": "complication", "holder": None, "counterparty": None,
                                    "due_t": p["due_t"], "trigger": p["trigger"], "status": "open",
                                    "wording": p["sketch"], "event_seq": ev["seq"], "code": code}
    state["schedule"][p["schedule_id"]] = {"id": p["schedule_id"], "due_t": p["due_t"], "prereq": None, "cancel_if": None,
                                           "effects": [{"open_item": p["id"]}], "interruptible": True,
                                           "visibility": "secret", "status": "pending"}


TALK_KEEP = 12


def _h_utterance(state, ev):
    """What was said, verbatim, is canon (phase 2). Side tables, created lazily so older campaigns replay
    unchanged: `talk` keeps the last few acts per pair for loop detection; `names_known` records who has
    learned whose name by introduction."""
    p = ev["payload"]
    for eid in (p["speaker"], p["listener"]):
        if eid not in state["entities"]:
            raise ProjectError("unknown_entity", eid)
    if state["entities"][p["speaker"]].get("status") in ("dead", "departed"):
        raise ProjectError("dead_act", p["speaker"])
    for c in p.get("claims", []):
        if _entity_type(state, p["speaker"]) != "pc" and _holds(state, p["speaker"], c) is None:
            raise ProjectError("claim_not_held", f"{p['speaker']} does not hold {c}")
    key = "|".join(sorted((p["speaker"], p["listener"])))
    log = state.setdefault("talk", {}).setdefault(key, [])
    log.append({"seq": ev["seq"], "t": ev["t_start"], "speaker": p["speaker"], "act": p["act"],
                "topic": p.get("topic", ""), "claims": p.get("claims", [])})
    del log[:-TALK_KEEP]
    if p.get("introduce"):
        known = state.setdefault("names_known", {}).setdefault(p["listener"], [])
        if p["speaker"] not in known:
            known.append(p["speaker"])
            known.sort()


def _h_claim(state, ev):
    """A claim enters the world's vocabulary of things that can be known (phase 6). Truth of the claim is a
    property of the record; nobody holds it until a learn or tell event gives them a route."""
    p = ev["payload"]
    claims = state.setdefault("claims", {})
    if p["id"] in claims:
        raise ProjectError("duplicate_id", p["id"])
    if p.get("about") and p["about"] not in state["entities"]:
        raise ProjectError("unknown_entity", p["about"])
    claims[p["id"]] = {k: v for k, v in p.items() if k != "id"} | {"seq": ev["seq"]}
    if p.get("source_seq") is not None:
        if str(p["source_seq"]) not in state.get("covert", {}):
            raise ProjectError("not_covert", str(p["source_seq"]))
        del state["covert"][str(p["source_seq"])]


def _h_schedule_fire(state, ev):
    """A scheduled world event happens (phase 16). Its effects arrive as `changes` on this event; the row is
    marked fired so it can never fire twice."""
    row = state["schedule"].get(ev["payload"]["id"])
    if row is None or row["status"] != "pending":
        raise ProjectError("schedule_not_pending", ev["payload"]["id"])
    if row["due_t"] > ev["t_start"]:
        raise ProjectError("schedule_not_due", ev["payload"]["id"])
    row["status"] = "fired"


def _h_adapt(state, ev):
    """A habit adopted or dropped, or a trait nudged (phase 18). Only names in rules/adaptation.json; the
    change itself arrives through `changes` on the NPC."""
    from .adaptation import AD
    p = ev["payload"]
    if _entity_type(state, p["entity"]) != "npc":
        raise ProjectError("not_an_npc", p["entity"])
    if p.get("habit"):
        if p["habit"] not in AD["habits"]:
            raise ProjectError("unknown_habit", p["habit"])
        _require_change(ev, p["entity"], f"habits.{p['habit']}")
    elif p.get("trait"):
        if p["trait"] not in AD["traits"]:
            raise ProjectError("unknown_trait", p["trait"])
        c = _require_change(ev, p["entity"], f"traits.{p['trait']}")
        if abs((c["after"] or 0) - (c["before"] or 0)) > 1:
            raise ProjectError("trait_step", p["trait"])
    else:
        raise ProjectError("adapt_empty", ev["id"])


def _h_economy(state, ev):
    """Daily production and consumption of a trader (phase 19): changes only to the trader's stock and coin, never
    negative (the generic inventory check). From BACKSTOP_SEMANTICS also bounded: no unique item (ITM-) is gained, and
    no holding is raised past mechanics.json `economy_bounds` (copper, or any one good); a fall is always allowed."""
    p = ev["payload"]
    if _entity_type(state, p["entity"]) != "npc":
        raise ProjectError("not_an_npc", p["entity"])
    for c in ev["changes"]:
        if c["entity"] != p["entity"] or not c["path"].startswith("inventory."):
            raise ProjectError("economy_scope", c["path"])
    if ev.get("semantics", 0) >= BACKSTOP_SEMANTICS:
        bound = MECH["economy_bounds"]
        for c in ev["changes"]:
            key, before, after = c["path"][len("inventory."):], _num(c["before"]), _num(c["after"])
            if after <= before:
                continue
            if key.startswith("ITM-"):
                raise ProjectError("economy_bounds", f"{p['entity']} gains unique item {key}")
            if after > bound["copper" if key == "copper" else "goods"]:
                raise ProjectError("economy_bounds", f"{p['entity']}.{c['path']} raised to {after}")


def _h_progress(state, ev):
    """The PC grows in a skill (phase 23): only checked skills, bounded steps, and the practice clock moves with it."""
    p = ev["payload"]
    if _entity_type(state, p["entity"]) != "pc":
        raise ProjectError("not_the_pc", p["entity"])
    if p["skill"] not in REF["skills"]:
        raise ProjectError("unknown_skill", p["skill"])
    if p["delta"] > max(PROG["max_delta"], PROG["teach"]["gain"]):
        raise ProjectError("progress_too_large", str(p["delta"]))
    _require_change(ev, p["entity"], f"skills.{p['skill']}", delta=p["delta"])
    c = _require_change(ev, p["entity"], f"practiced_at.{p['skill']}")
    if not isinstance(c["after"], int) or c["after"] > ev["t_end"] or (c["before"] is not None and c["after"] < c["before"]):
        raise ProjectError("practice_clock", f"{c['before']!r} -> {c['after']!r}")


def _h_condition(state, ev):
    """An injury and its course (phase 32): only known kinds and sites; the change must state what the payload says."""
    p = ev["payload"]
    if _entity_type(state, p["entity"]) not in ("pc", "npc"):
        raise ProjectError("not_a_person", p["entity"])
    if p["kind"] not in {s["name"] for s in COND["severity"]} or p["site"] not in COND["sites"]:
        raise ProjectError("unknown_condition", f"{p['kind']} / {p['site']}")
    c = _require_change(ev, p["entity"], f"conditions.{p['cid']}")
    after = c["after"]
    if not isinstance(after, dict) or any(after.get(k) != p[k] for k in ("status", "kind", "site")):
        raise ProjectError("payload_change_mismatch", f"conditions.{p['cid']}")
    if p["status"] == "active" and not isinstance(after.get("heals_t"), int):
        raise ProjectError("payload_change_mismatch", "an active condition needs heals_t")


def _h_tenancy(state, ev):
    """The PC's lodging (phase 36): a real place, a real landlord, and a change that says the same."""
    p = ev["payload"]
    if _entity_type(state, p["entity"]) != "pc" or _entity_type(state, p["loc"]) != "loc" or _entity_type(state, p["landlord"]) != "npc":
        raise ProjectError("bad_tenancy", f"{p['entity']} {p['loc']} {p['landlord']}")
    pred = state["entities"][p["entity"]].get("heir_of")      # succession (phase 41): the room passes from the dead PC
    _scope(ev, lambda c: (c["entity"] == p["entity"] and c["path"] == "home") or
          (c["path"] == "stash_of" and _entity_type(state, c["entity"]) == "item") or
          (c["entity"] == pred and c["path"] == "home" and c["after"] is None and _entity_type(state, pred) == "pc"
           and state["entities"][pred].get("status") == "dead"))
    c = _require_change(ev, p["entity"], "home")
    if not isinstance(c["after"], dict) or any(c["after"].get(k) != p[k] for k in ("loc", "landlord", "status", "paid_until", "rent")):
        raise ProjectError("payload_change_mismatch", "home")


def _h_keepsake(state, ev):
    """A keepsake enters its owner's pack once: it must be an existing keepsake item owned by that PC."""
    p = ev["payload"]
    item = state["entities"].get(p["item"], {})
    if _entity_type(state, p["entity"]) != "pc" or item.get("type") != "item" or not item.get("keepsake") or item.get("owner") != p["entity"]:
        raise ProjectError("not_a_keepsake", p["item"])
    if ev.get("semantics", 0) >= BACKSTOP_SEMANTICS:       # the keepsake itself, and nothing else (ECO-03)
        _scope(ev, lambda c: c["entity"] == p["entity"] and c["path"] == f"inventory.{p['item']}")
    _require_change(ev, p["entity"], f"inventory.{p['item']}", before=None, after=1)


def _h_make(state, ev):
    """A thing someone made enters their own pack once (batch AG3): an existing item they made and own, held by nobody
    yet, and nothing else changes. A new kind, accepted only in events recorded with it: no past event projects
    differently, so SEMANTICS is unchanged."""
    p = ev["payload"]
    item = state["entities"].get(p["item"], {})
    if _entity_type(state, p["entity"]) not in ("pc", "npc") or item.get("type") != "item" or item.get("made_by") != p["entity"] \
            or item.get("owner") != p["entity"]:
        raise ProjectError("not_made_by", p["item"])
    _scope(ev, lambda c: c["entity"] == p["entity"] and c["path"] == f"inventory.{p['item']}")
    _require_change(ev, p["entity"], f"inventory.{p['item']}", before=None, after=1)


def _h_alter(state, ev):
    """A thing (an item entity) is changed by someone's deed (creative compiler M1): its condition, a count of its parts,
    a small state, what it is fixed to, where it is (picked up: `take`; set down where the bearer stands: `put`), or whose
    it is (`own`: only to the one who holds it). The
    only writes are on that item, within mechanics.json `alter`, plus the bearer's own holding of it for take and put. A
    thing is always in exactly one place: a location, or one pack. A new kind, accepted only in events recorded with it:
    no past event projects differently, so SEMANTICS is unchanged."""
    p = ev["payload"]
    A = MECH["alter"]
    ents = state["entities"]
    item, op, by = ents.get(p["item"]) or {}, p["op"], p["by"]
    if item.get("type") != "item" or _entity_type(state, by) not in ("pc", "npc"):
        raise ProjectError("not_a_thing", p["item"])
    if not ev["changes"]:
        raise ProjectError("payload_change_mismatch", "alter changes nothing")
    held, moved = f"inventory.{p['item']}", None
    for c in ev["changes"]:
        path, before, after = c["path"], c["before"], c["after"]
        if c["entity"] == by and path == held:
            ok = op in ("take", "put") and (before, after) == ((None, 1) if op == "take" else (1, None))
        elif c["entity"] != p["item"]:
            ok = False
        elif path == "owner":                         # it becomes the property of whoever now holds it (a sale)
            ok = op == "own" and after == by and (ents[by].get("inventory") or {}).get(p["item"]) == 1
        elif path == "condition":
            ok = after in A["conditions"]
        elif path.startswith("parts.") and re.fullmatch(r"[a-z_]{1,20}", path[6:]):
            ok = type(after) is int and type(before) is int and 0 <= after < before <= A["parts_max"]
        elif path.startswith("state.") and path[6:] in A["state"]:
            ok = after is None or after in A["state"][path[6:]]
        elif path == "fixed_to":
            ok = after is None or (ents.get(after, {}).get("type") == "item" and after != p["item"])
        elif path == "loc":
            ok = op in ("take", "put") and (after is None) == (op == "take")
            moved = (before, after)
        else:
            ok = False
        if not ok:
            raise ProjectError("change_scope", f"alter ({op}) may not set {c['entity']}.{c['path']} to {after!r}")
    if op in ("take", "put"):
        here = ents[by].get("loc")
        places = {here} | {k for k, e in ents.items() if e.get("kind") == "roadside" and e.get("traveller") == by
                           and e.get("status") == "active"}   # on a journey, the open roadside camp (survival.open_camp) is where they stand
        if moved is None or _change(ev, by, held) is None or moved[0 if op == "take" else 1] not in places or here is None:
            raise ProjectError("payload_change_mismatch", f"alter {op} moves the thing between the place and the bearer's pack")
        if op == "take" and item.get("fixed_to"):
            raise ProjectError("invariant", f"{p['item']} is fixed in place")
    fixed = item.get("fixed_to")
    if fixed and (item.get("loc") is None or ents.get(fixed, {}).get("loc") != item.get("loc")):
        raise ProjectError("invariant", f"{p['item']} is fixed to something that is not there")


def _h_sentence(state, ev):
    """A case closes (phase 39): only on a real case thread about this entity, and banishment or jail must say until when."""
    p = ev["payload"]
    case = state["entities"].get(p["case"], {})
    if case.get("type") != "thread" or case.get("kind") != "case" or case.get("suspect") != p["entity"]:
        raise ProjectError("not_a_case", p["case"])
    _require_change(ev, p["case"], "stage", after=p["step"])
    if p["step"] == "jailed" and _entity_type(state, p["entity"]) == "npc":
        if not isinstance(p.get("until"), int):
            raise ProjectError("bad_sentence", "jail needs an end")
        _require_change(ev, p["entity"], "jailed_until", after=p["until"])
    if p["step"] == "banished":
        _require_change(ev, p["entity"], f"banned.{p['town']}", after=p.get("until"))
        if not isinstance(p.get("until"), int) or p["until"] <= ev["t_start"]:
            raise ProjectError("bad_sentence", "banishment needs a future end")


AGENDA_PATHS = {"agenda", "agenda_log", "improvements", "role", "routine", "partner", "born_day"}


def _h_agenda(state, ev):
    """A step in someone's own plans (phase 40): only their agenda fields change, plus the partner of a courtship that
    ends in a match; a role change only when a stall is opened."""
    p = ev["payload"]
    if _entity_type(state, p["entity"]) != "npc":
        raise ProjectError("not_an_npc", p["entity"])
    _require_change(ev, p["entity"], "agenda")
    for c in ev["changes"]:
        if c["path"] == "life_month" and _entity_type(state, c["entity"]) == "loc" and p["agenda"] == "court":
            continue                                    # a wedding counts toward the month's major events (phase 41)
        if c["path"] not in AGENDA_PATHS:
            raise ProjectError("agenda_scope", c["path"])
        if c["entity"] != p["entity"] and not (c["path"] == "partner" and c["entity"] == p.get("target") and c["after"] == p["entity"]):
            raise ProjectError("agenda_scope", c["entity"])
        if c["path"] == "role" and not (p["agenda"] == "open_stall" and p["step"] == "complete"):
            raise ProjectError("agenda_scope", "role")
        if c["path"] == "born_day" and c["entity"] != p["entity"]:      # a pin of the actor's own birth day, with a role change (review fix)
            raise ProjectError("agenda_scope", "born_day")


LIFE_PATHS = {"illness", "routine", "role", "master", "partner", "widow_of", "children", "born_day"}


def _h_life(state, ev):
    """A step in someone's life (phase 41): their own health, routine and family fields; a birth also updates the other
    parent, a death the widowed partner; the settlement's monthly count of major events; a last wish's keepsake."""
    p = ev["payload"]
    if _entity_type(state, p["entity"]) != "npc":
        raise ProjectError("not_an_npc", p["entity"])
    for c in ev["changes"]:
        if c["path"] == "life_month" and _entity_type(state, c["entity"]) == "loc":
            continue
        if p["step"] == "wish" and c["entity"] == p["entity"] and c["path"].startswith("inventory.ITM-"):
            continue
        if c["path"] not in LIFE_PATHS:
            raise ProjectError("life_scope", c["path"])
        if c["entity"] != p["entity"] and not (p["step"] in ("birth", "death") and c["path"] in ("children", "partner", "widow_of")):
            raise ProjectError("life_scope", c["entity"])
    if p["step"] in ("birth", "death"):
        for c in ev["changes"]:
            if c["path"] in ("children", "partner", "widow_of") and c["entity"] != p["entity"] \
                    and _entity_type(state, c["entity"]) != "npc":
                raise ProjectError("life_scope", f"{c['entity']} is not an npc")
    for c in ev["changes"]:
        if c["path"] == "children":
            kids = c["after"] if isinstance(c["after"], list) else []
            for k in kids:
                if _entity_type(state, k) != "npc":
                    raise ProjectError("life_scope", f"child {k} is not an npc")
    if p["step"] == "death" and read(state, p["entity"], "status") != "dead":
        raise ProjectError("not_dead", p["entity"])


def _h_succession(state, ev):
    """The dead person's place passes to a partner, a grown child or an apprentice (phase 41)."""
    p = ev["payload"]
    dead, heir = state["entities"].get(p["dead"], {}), state["entities"].get(p["heir"], {})
    if dead.get("status") != "dead" or heir.get("type") != "npc" or heir.get("status", "alive") != "alive":
        raise ProjectError("bad_succession", f"{p['dead']} -> {p['heir']}")
    ok = {"partner": dead.get("partner") == p["heir"] or heir.get("widow_of") == p["dead"],
          "child": p["heir"] in (dead.get("children") or []),
          "apprentice": heir.get("master") == p["dead"]}
    if not ok.get(p["basis"]):
        raise ProjectError("bad_succession", p["basis"])
    hc = _change(ev, p["heir"], "heir_of")              # changes are already applied: judge by what the event replaced
    cur = hc["before"] if hc else heir.get("heir_of")
    if cur is not None and cur != p["dead"]:
        raise ProjectError("bad_succession", f"{p['heir']} already heir of {cur}")
    if any(k != p["heir"] and e.get("heir_of") == p["dead"] for k, e in state["entities"].items()):
        raise ProjectError("bad_succession", f"{p['dead']} already has an heir")
    for c in ev["changes"]:
        if c["entity"] != p["heir"] or c["path"] not in ("role", "routine", "heir_of", "born_day"):
            raise ProjectError("succession_scope", c["path"])
    _require_change(ev, p["heir"], "heir_of", after=p["dead"])


FACTION_PATHS = {"treasury", "plan", "influence", "pc_standing", "invited_pc", "last_done"}


def _h_faction(state, ev):
    """A faction acts on its own state (phase 43); a town's offices and laws change only by a vote or a law step;
    the PC is touched only by being barred from the faction's hall or by joining it."""
    p = ev["payload"]
    if _entity_type(state, p["faction"]) != "faction":
        raise ProjectError("not_a_faction", p["faction"])
    home = state["entities"][p["faction"]].get("home_loc")
    for c in ev["changes"]:
        e = c["entity"]
        if e == p["faction"] and c["path"] in FACTION_PATHS:
            continue
        if _entity_type(state, e) == "loc" and ((c["path"] == "offices" and p["step"] == "office") or (c["path"] == "laws" and p["step"] == "law")):
            continue
        if _entity_type(state, e) == "pc" and ((p["step"] == "bar" and c["path"] == f"barred.{home}") or
                                                (p["step"] in ("join", "expel", "leave") and c["path"] in ("faction", "faction_rank"))):
            continue
        raise ProjectError("faction_scope", f"{e}.{c['path']}")
    if p["step"] in ("expel", "leave"):               # D6 / QST-10, QST-11 (steps new in events from rules after 4df03e8; no
        out = [c for c in ev["changes"] if c["path"] == "faction"]      # past event uses them, so no SEMANTICS bump)
        if not out or any(c["before"] != p["faction"] or c["after"] is not None for c in out):
            raise ProjectError("payload_change_mismatch", "a member leaves, or is put out of, only the faction named")
    if p["step"] == "law":
        ents = [c["entity"] for c in ev["changes"] if c["path"] == "laws"]
        if not ents:
            raise ProjectError("payload_change_mismatch", "a law step needs a laws change")
        c = _require_change(ev, ents[0], "laws")
        new = (c["after"] or [])[len(c["before"] or []):]
        if not new or any(x.get("from_t") != ev["t_start"] for x in new):
            raise ProjectError("law_time", "a law is in force from the event that passes it")


LANGUAGE_PATHS = ("languages.", "words.", "heard.", "practice_day.", "customs_graced")


def _h_language(state, ev):
    """The PC's grasp of a tongue and of local ways (phase 42): only those fields, and points only ever grow."""
    p = ev["payload"]
    if _entity_type(state, p["entity"]) != "pc":
        raise ProjectError("not_a_pc", p["entity"])
    for c in ev["changes"]:
        if c["entity"] != p["entity"] or not c["path"].startswith(LANGUAGE_PATHS):
            raise ProjectError("language_scope", c["path"])
        if c["path"].startswith("languages.") and (c["after"] or 0) < (c["before"] or 0):
            raise ProjectError("language_backwards", c["path"])


def _h_advance(state, ev):
    """A settlement's off-screen life has been simulated up to a day (phase 40)."""
    p = ev["payload"]
    town = state["entities"].get(p["town"], {})
    if town.get("type") != "loc":
        raise ProjectError("not_a_location", p["town"])
    if p.get("from_day") is not None and p["to_day"] <= p["from_day"]:
        raise ProjectError("advance_backwards", f"{p.get('from_day')} -> {p['to_day']}")
    _require_change(ev, p["town"], "sim_day", before=p.get("from_day"), after=p["to_day"])


def _h_rumor(state, ev):
    """A claim arrives as talk in a settlement (phase 19): the place layer of knows()."""
    p = ev["payload"]
    if p["claim_id"] not in state.get("claims", {}):
        raise ProjectError("unknown_claim", p["claim_id"])
    if _entity_type(state, p["place"]) != "loc":
        raise ProjectError("not_a_location", p["place"])
    towns = state.setdefault("place_claims", {})
    places = towns[p["place"]] = dict(towns.get(p["place"], {}))   # the inner table is shared between states: copy it
    if p["claim_id"] in places:
        raise ProjectError("duplicate_rumor", p["claim_id"])
    places[p["claim_id"]] = {"arrived": ev["t_start"], "hops": p["hops"]}


def _h_attempt(state, ev):
    """A harmful or taking attempt on someone (Round 7, MEM7-07): the act itself, whatever its roll, with its target as a
    participant, so the person it was done to perceives and remembers it even when it failed. It changes nothing: what the
    attempt achieved (a transfer, a blow) is its own event. A new kind, accepted only in events recorded with it."""
    p = ev["payload"]
    _scope(ev, lambda c: False)
    if _entity_type(state, p["target"]) not in ("npc", "pc"):
        raise ProjectError("unknown_entity", p["target"])
    if not any(x["id"] == p["target"] and x["role"] == "target" for x in ev["participants"]):
        raise ProjectError("attempt_target", f"{p['target']} is not the attempt's target participant")


def _h_discover(state, ev):
    """New resources entering the world (phase 3). Bounded by a per-location, per-day budget from
    rules/referee.json so open-ended searching cannot farm the economy."""
    p = ev["payload"]
    if _entity_type(state, p["at"]) != "loc":
        raise ProjectError("not_a_location", p["at"])
    cfg = REF["discover"]
    if p["itype"] not in cfg["itypes"]:
        raise ProjectError("not_discoverable", p["itype"])
    if ev.get("semantics", 0) >= BACKSTOP_SEMANTICS:       # what is found, and nothing on the side (ECO-03)
        _scope(ev, lambda c: c["entity"] == p["entity"] and c["path"] == f"inventory.{p['itype']}")
    _require_change(ev, p["entity"], f"inventory.{p['itype']}", delta=p["qty"])
    day = ev["t_start"] // 1440
    key = f"{p['at']}|{day}"
    used = state.setdefault("discoveries", {}).get(key, 0)
    if used >= cfg["per_location_per_day"]:
        raise ProjectError("discover_budget", key)
    state["discoveries"][key] = used + 1


# ---------- Genesis G1: origins, classes, affinities, weaknesses and abilities ----------
# Three kinds, all new and accepted only in new events: old streams contain none, so no past event projects differently
# and SEMANTICS is unchanged. Their projector checks read disciplines.py and weakness.py (REPLAY_CODE) and
# rules/disciplines.json (REPLAY_RULES). Every rule below is a state-integrity rule the owner's Genesis rulings require:
# the origin contract decides which sources a PC's abilities may have; an affinity is the engine's draw, never chosen; a
# class binds only from a live offer after a disclosure on an earlier turn, and the weakness written is exactly the one
# disclosed (ruling 4); exactly one weakness per Goddess PC, class or no class (ruling 3), never changed; a later class
# needs an opportunity established by canon (ruling 3); no class row can close a discipline (ruling 9).
# The reserved paths are gated on state, not on a stamp: they apply only once a G1 event has created `state["origins"]`,
# which no old stream does, so old campaigns replay byte-identically.
ORIGIN_RESERVED = {"origin_kind": ("origin",), "class": ("origin",), "affinity": ("origin",), "weakness": ("origin",),
                   "origin_state": ("origin",), "abilities": ("origin", "ability"), "disciplines": ("origin", "ability"),
                   "weakness_log": ("weakness",)}


def _origin_reserved(s: dict, ev: dict) -> None:
    for c in ev["changes"]:
        root = c["path"].split(".")[0]
        if root in ORIGIN_RESERVED and ev["kind"] not in ORIGIN_RESERVED[root]:
            raise ProjectError("reserved_path", f"{ev['kind']} may not change {c['entity']}.{c['path']}")
    if ev["kind"] == "create_entity" and set(ev["payload"]["entity"]) & set(ORIGIN_RESERVED):
        raise ProjectError("reserved_path", f"create_entity may not set {sorted(set(ev['payload']['entity']) & set(ORIGIN_RESERVED))}")


def _pre(state, ev, eid) -> dict:
    """The entity as it was before this event's changes (handlers run after the changes are written)."""
    e = copy.deepcopy(state["entities"].get(eid) or {})
    for c in reversed(ev["changes"]):
        if c["entity"] != eid:
            continue
        node, parts = e, c["path"].split(".")
        for part in parts[:-1]:
            node = node.setdefault(part, {})
        if c["before"] is None:
            node.pop(parts[-1], None)
        else:
            node[parts[-1]] = c["before"]
    return e


def _pc_origin(state, eid, need=True):
    if _entity_type(state, eid) != "pc":
        raise ProjectError("not_the_pc", eid)
    row = state.setdefault("origins", {}).get(eid)
    if need and row is None:
        raise ProjectError("no_origin", eid)
    return row


def _exact_changes(ev, expected: dict) -> None:
    """The event's changes are exactly `expected` {(entity, path): (before, after)}: nothing missing, nothing extra."""
    got = {(c["entity"], c["path"]): (c["before"], c["after"]) for c in ev["changes"]}
    if len(got) != len(ev["changes"]) or got != expected:
        extra = sorted(set(got) ^ set(expected)) or sorted(k for k in got if got[k] != expected.get(k))
        raise ProjectError("payload_change_mismatch", f"{ev['kind']}.{ev['payload'].get('step')}: {extra[:4]}")


def _technique_changes(pc_id, pc, techniques, t, by, source):
    return {(pc_id, f"abilities.{a}"): (None, {"source": source, "since": t, "by": by})
            for a in techniques if not DSC.stored(pc, a)}


def _offer_live(row, oid, ev):
    o = row["offers"].get(oid)
    if o is None or o["status"] != "live":
        raise ProjectError("offer_not_live", str(oid))
    if o.get("opportunity") and row["opportunities"].get(o["opportunity"], {}).get("status") != "live":
        raise ProjectError("offer_not_live", f"{oid}: its opportunity has lapsed")
    return o


def _h_origin(state, ev):
    p, t = ev["payload"], ev["t_start"]
    pc_id, step = p["entity"], p["step"]
    pc = _pre(state, ev, pc_id)
    if step == "contract":
        if _pc_origin(state, pc_id, need=False) is not None or pc.get("origin_kind") is not None:
            raise ProjectError("origin_twice", pc_id)
        if p["origin_kind"] not in DSC.ORIGIN_KINDS:
            raise ProjectError("unknown_origin", str(p["origin_kind"]))
        _exact_changes(ev, {(pc_id, "origin_kind"): (None, p["origin_kind"])})
        state["origins"][pc_id] = {"kind": p["origin_kind"], "title_id": p.get("title_id"), "catalogue": [], "offers": {},
                                   "disclosures": {}, "opportunities": {}, "state": "open", "patron": p.get("patron")}
        return
    row = _pc_origin(state, pc_id)
    contract = DSC.CONTRACTS[row["kind"]]
    if step == "affinity":
        if not contract["affinity"] or pc.get("affinity") is not None:
            raise ProjectError("origin_contract", f"{row['kind']} affinity")
        key, idx = p["draw"]["key"], p["draw"]["index"]
        # The narrator never chooses: the element must be the engine's draw from the stated key, and the key must name
        # this PC (a draw for someone else cannot be reused).
        if not key.endswith(f":affinity:{pc_id}") or idx != DSC.draw_index(key, len(DSC.ELEMENTS)) or p["element"] != DSC.ELEMENTS[idx]:
            raise ProjectError("affinity_draw", f"{p['element']} is not the draw of {key}")
        e = p["element"]
        exp = {(pc_id, "affinity"): (None, {"element": e, "since": t}),
               (pc_id, f"disciplines.{e}"): (None, DSC.DC["affinity_start_points"])}
        exp |= _technique_changes(pc_id, pc, DSC.affinity_abilities(e), t, "affinity", "affinity")
        _exact_changes(ev, exp)
        return
    if step in ("catalogue", "offer", "withdraw", "disclose", "bind_class", "decline", "opportunity") and not contract["class"]:
        raise ProjectError("origin_contract", f"{row['kind']} has no class")       # Truck-kun never; Hero never
    if step == "catalogue":
        _scope(ev, lambda c: False)
        opp = p.get("opportunity")
        if row["state"] != "open" and (not opp or row["opportunities"].get(opp, {}).get("status") != "live"):
            raise ProjectError("no_opportunity", "a later catalogue needs a live opportunity")
        have = {r["class_id"] for r in row["catalogue"]}
        for r in p["classes"]:
            bad = DSC.check_class_row(r)
            if bad or DSC.closes(r) or r["class_id"] in have:
                raise ProjectError("bad_class_row", f"{r.get('class_id')}: {bad or 'duplicate'}")
            have.add(r["class_id"])
        row["catalogue"] = row["catalogue"] + [dict(r, opportunity=opp) for r in p["classes"]]   # append only
        return
    if step == "opportunity":
        _scope(ev, lambda c: False)
        if row["state"] != "declined" or pc.get("class") is not None:
            raise ProjectError("no_opportunity", "only an unclassed character gains a class opportunity")
        causes = ev.get("causes") or []
        if not causes or any((a := find_atom(state, code)) is None or a["kind"] != "event" for code in causes):
            raise ProjectError("no_opportunity", "an opportunity must cite the canon events that established it")
        if p["source"] not in state["entities"] or p["opportunity_id"] in row["opportunities"]:
            raise ProjectError("no_opportunity", p["opportunity_id"])
        row["opportunities"][p["opportunity_id"]] = {"source": p["source"], "seq": ev["seq"], "status": "live"}
        return
    if step == "offer":
        _scope(ev, lambda c: False)
        oid, opp = p["offer_id"], p.get("opportunity")
        if oid in row["offers"] or pc.get("class") is not None:
            raise ProjectError("bad_offer", oid)
        if row["state"] != "open" and (not opp or row["opportunities"].get(opp, {}).get("status") != "live"):
            raise ProjectError("no_opportunity", f"{oid}: after the opening, only an established opportunity offers a class")
        if p["offer_kind"] == "class":
            cr = next((r for r in row["catalogue"] if r["class_id"] == p.get("class_id")), None)
            if cr is None or cr.get("opportunity") != opp:
                raise ProjectError("bad_offer", f"{oid}: {p.get('class_id')} is not in the catalogue")
        elif p["offer_kind"] != "decline" or opp:
            raise ProjectError("bad_offer", f"{oid}: {p['offer_kind']}")
        row["offers"][oid] = {"offer_kind": p["offer_kind"], "class_id": p.get("class_id"), "opportunity": opp,
                              "status": "live", "seq": ev["seq"]}
        return
    if step == "withdraw":
        _scope(ev, lambda c: False)
        _offer_live(row, p["offer_id"], ev)
        row["offers"][p["offer_id"]] = dict(row["offers"][p["offer_id"]], status="withdrawn")
        return
    if step == "disclose":
        _scope(ev, lambda c: False)
        o = _offer_live(row, p["offer_id"], ev)
        if pc.get("class") is not None:
            raise ProjectError("bad_disclosure", "already classed")
        wk = p["weakness"]
        if contract["weakness"] and pc.get("weakness") is None:
            core = next(r["core"] for r in row["catalogue"] if r["class_id"] == o["class_id"]) if o["offer_kind"] == "class" else []
            bad = WK.check_bounds(wk) if isinstance(wk, dict) else ["missing"]
            if bad or wk["core"] != core or wk["class_id"] != o["class_id"] \
                    or wk["applies_to"] != ("class" if o["offer_kind"] == "class" else "character"):
                raise ProjectError("bad_weakness", f"{bad or 'class context'}")
            if p["terms"] != WK.mechanics_text(wk):              # ruling 4: the mechanical terms, exactly, before binding
                raise ProjectError("bad_disclosure", "the disclosed terms are not the weakness's mechanics")
        elif wk is not None or p.get("terms") is not None:
            raise ProjectError("bad_weakness", "this character has, or may have, no new weakness")
        for d in row["disclosures"].values():
            if d["status"] == "live":
                d["status"] = "lapsed"                       # a new disclosure supersedes the old one
        row["disclosures"] = {**row["disclosures"], p["disclosure_id"]: {
            "offer_id": p["offer_id"], "weakness": wk, "seq": ev["seq"], "turn": ev["turn"], "status": "live"}}
        return
    if step in ("bind_class", "decline"):
        o = _offer_live(row, p["offer_id"], ev)
        d = row["disclosures"].get(p["disclosure_id"])
        if d is None or d["status"] != "live" or d["offer_id"] != p["offer_id"]:
            raise ProjectError("not_disclosed", p["disclosure_id"])
        if ev["turn"] != d["turn"] + 1 or p["auth"]["confirm_turn"] != ev["turn"] or p["auth"]["accept_turn"] != d["turn"]:
            raise ProjectError("not_confirmed", "binding needs a confirmation on the turn after the disclosure")
        if pc.get("class") is not None or (step == "decline" and row["state"] != "open"):
            raise ProjectError("bad_binding", step)
        exp = {}
        if d["weakness"] is not None:
            if pc.get("weakness") is not None:
                raise ProjectError("weakness_twice", pc_id)
            exp[(pc_id, "weakness")] = (None, d["weakness"])
        elif contract["weakness"] and pc.get("weakness") is None:
            raise ProjectError("weakness_missing", pc_id)       # ruling 3: exactly one, class or no class
        if step == "decline":
            if o["offer_kind"] != "decline":
                raise ProjectError("bad_binding", "decline needs the decline offer")
            exp[(pc_id, "origin_state")] = (None, "unclassed")
            _exact_changes(ev, exp)
            row["state"] = "declined"
        else:
            if o["offer_kind"] != "class" or o["class_id"] != p["class_id"]:
                raise ProjectError("bad_binding", "bind needs a class offer")
            cr = next(r for r in row["catalogue"] if r["class_id"] == p["class_id"])
            rec = {k: cr[k] for k in ("class_id", "name", "core", "techniques", "proficiency", "rate_bonus", "synergy")}
            exp[(pc_id, "class")] = (None, dict(rec, since=t, offer_id=p["offer_id"]))
            exp |= _technique_changes(pc_id, pc, cr["techniques"], t, cr["class_id"], "class")
            for dd in cr["core"]:                       # proficiency: a head start in each core discipline, never a cap
                path = f"skills.{dd}" if DSC.is_skill(dd) else f"disciplines.{dd}"
                cur = DSC.points(pc, dd)
                if cur < cr["proficiency"]:
                    exp[(pc_id, path)] = ((pc.get(path.split(".")[0]) or {}).get(dd), cr["proficiency"])
            _exact_changes(ev, exp)
            row["state"] = "bound"
        row["offers"] = {k: (dict(v, status="taken") if k == p["offer_id"] else dict(v, status="closed") if v["status"] == "live" else v)
                         for k, v in row["offers"].items()}
        row["disclosures"] = {k: (dict(v, status="used") if k == p["disclosure_id"] else v) for k, v in row["disclosures"].items()}
        if step == "bind_class":                      # a class taken uses up the opportunity that offered it
            row["opportunities"] = {k: dict(v, status="used") if v["status"] == "live" else v for k, v in row["opportunities"].items()}
        return
    raise ProjectError("unknown_step", f"origin.{step}")


def _teacher_holds(state, teacher_id, discipline=None, ability=None) -> bool:
    tch = state["entities"].get(teacher_id) or {}
    role = PROG["teach"]["role_skills"].get((tch.get("role") or "").lower())
    if ability is not None:
        return DSC.source(tch, ability) is not None or role == DSC.ABILITIES[ability]["discipline"]
    aff = (tch.get("affinity") or {}).get("element")
    return aff == discipline or role == discipline or DSC.rank(tch, discipline) >= PROG["teach"]["teacher_rank"]


def _h_ability(state, ev):
    """Learning on top of the 12 skills (G1): an ability taught by someone who holds it, with every prerequisite met;
    practice in a discipline that is not a skill (the elements), with the skills' bounds, clock and daily cap."""
    p, t = ev["payload"], ev["t_start"]
    pc_id = p["entity"]
    if _entity_type(state, pc_id) != "pc":
        raise ProjectError("not_the_pc", pc_id)
    state.setdefault("origins", {})
    pc = _pre(state, ev, pc_id)
    teacher = p.get("teacher")
    if teacher is not None and (teacher == pc_id or not any(x["id"] == teacher for x in ev["participants"])):
        raise ProjectError("bad_teacher", str(teacher))
    if p["step"] == "grant":
        a = p["ability"]
        if p["source"] != "taught" or teacher is None:
            raise ProjectError("ability_source", f"{a}: only instruction grants through this step")
        why = DSC.may_learn_ability(pc, a, "taught")
        if why:
            raise ProjectError("ability_prereq", f"{a}: {why}")            # prerequisites are never waived
        if not _teacher_holds(state, teacher, ability=a):
            raise ProjectError("bad_teacher", f"{teacher} does not hold {a}")
        _exact_changes(ev, {(pc_id, f"abilities.{a}"): (None, {"source": "taught", "since": t, "by": teacher})})
        return
    if p["step"] != "practice":
        raise ProjectError("unknown_step", f"ability.{p['step']}")
    d, delta, src = p["discipline"], p["delta"], p["source"]
    if d not in DSC.DISCIPLINES or DSC.is_skill(d):
        raise ProjectError("unknown_discipline", f"{d} (a skill grows through `progress`)")
    if src not in ("practice", "taught") or not isinstance(delta, int) or not 1 <= delta <= max(PROG["max_delta"], PROG["teach"]["gain"]):
        raise ProjectError("progress_too_large", f"{src} {delta}")
    c = _require_change(ev, pc_id, f"disciplines.{d}", delta=delta)
    before = c["before"] or 0
    if before == 0 and not DSC.can_open(pc, d, src):
        raise ProjectError("ability_prereq", f"{d} cannot be opened by {src}")
    if src == "taught":
        if teacher is None or not _teacher_holds(state, teacher, discipline=d) or DSC.rank_from(before) >= PROG["teach"]["below_rank"]:
            raise ProjectError("bad_teacher", f"{teacher} on {d}")
    elif teacher is not None:
        raise ProjectError("bad_teacher", "practice has no teacher")
    clock = _require_change(ev, pc_id, f"practiced_at.{d}")
    if not isinstance(clock["after"], int) or clock["after"] > ev["t_end"] or (clock["before"] is not None and clock["after"] < clock["before"]):
        raise ProjectError("practice_clock", f"{clock['before']!r} -> {clock['after']!r}")
    allowed = {f"disciplines.{d}", f"practiced_at.{d}"}
    if src == "practice":
        today = _require_change(ev, pc_id, f"practice_today.{d}")
        prev = today["before"] if isinstance(today["before"], list) and today["before"][0] == t // 1440 else [t // 1440, 0]
        if today["after"] != [t // 1440, prev[1] + 1] or today["after"][1] > PROG["daily_practice_cap"]:
            raise ProjectError("practice_cap", f"{d}: {today['after']!r}")
        allowed.add(f"practice_today.{d}")
    _scope(ev, lambda c: c["entity"] == pc_id and c["path"] in allowed)


def _h_weakness(state, ev):
    """A weakness manifesting (G1): the PC's own, unchanged weakness; inside its frequency cap; the beat and the line
    rotate so the same joke never fires twice running; the stated draw is under the stated chance."""
    p, t = ev["payload"], ev["t_start"]
    pc_id = p["entity"]
    if p["step"] != "fire":
        raise ProjectError("unknown_step", f"weakness.{p['step']}")
    rec = (state["entities"].get(pc_id) or {}).get("weakness")
    if rec is None or rec["id"] != p["weakness_id"]:
        raise ProjectError("no_weakness", pc_id)
    if not isinstance(p["draw"], int) or not 0 <= p["draw"] < rec["trigger"]["chance_pm"]:
        raise ProjectError("weakness_draw", str(p["draw"]))
    c = _require_change(ev, pc_id, "weakness_log")
    if not WK.cap_allows(rec, c["before"], t):
        raise ProjectError("weakness_cap", f"{pc_id} at {t}")
    after = WK.log_after(rec, c["before"], t)
    if c["after"] != after or p["beat"] != after["beat"] or p["variant"] != after["variant"]:
        raise ProjectError("payload_change_mismatch", "weakness_log")
    _scope(ev, lambda c: c["entity"] == pc_id and c["path"] == "weakness_log")


HANDLERS = {
    "move": _h_move, "transfer": _h_transfer, "consume": _h_consume, "damage": _h_damage, "heal": _h_heal,
    "learn": _h_learn, "tell": _h_tell, "relate": _h_relate, "promise": _h_promise, "fulfil": _h_fulfil,
    "break_promise": _h_break_promise, "create_entity": _h_create_entity, "author": _h_author, "develop": _h_develop,
    "status_change": _h_status_change, "thread_update": _h_thread_update, "schedule": _h_schedule,
    "cancel_schedule": _h_cancel_schedule, "roll": _h_roll, "time_pass": _h_time_pass, "correction": _h_correction,
    "complication": _h_complication, "utterance": _h_utterance, "discover": _h_discover, "claim": _h_claim, "schedule_fire": _h_schedule_fire, "adapt": _h_adapt, "economy": _h_economy, "rumor": _h_rumor,
    "progress": _h_progress, "condition": _h_condition, "tenancy": _h_tenancy, "keepsake": _h_keepsake,
    "sentence": _h_sentence, "agenda": _h_agenda, "advance": _h_advance, "life": _h_life, "succession": _h_succession, "language": _h_language, "faction": _h_faction,
    "attempt": _h_attempt, "estate_close": _h_estate_close, "estate": _h_estate,
    "origin": _h_origin, "ability": _h_ability, "weakness": _h_weakness, "make": _h_make, "alter": _h_alter,
}
POST_M1_KINDS = {"utterance", "discover", "claim", "schedule_fire", "adapt", "economy", "rumor", "progress", "condition", "tenancy", "keepsake", "sentence", "agenda", "advance", "life", "succession", "language", "faction", "attempt",
                 "estate_close", "estate", "origin", "ability", "weakness", "make", "alter"}   # kinds added after the M1 fixtures; covered by phase tests


# ---------- generic change application ----------

def _apply_change(state, ev, c):
    current = read(state, c["entity"], c["path"])
    if current != c["before"]:
        raise StaleWrite(f"{c['entity']}.{c['path']} is {current!r}, event says {c['before']!r}")
    op, before, after = c["op"], c["before"], c["after"]
    if op == "inc":
        if not isinstance(after, int) or not isinstance(before, (int, type(None))):
            raise ProjectError("bad_op", f"inc on non-integer {c['entity']}.{c['path']}")
    elif op == "add":
        b = before or []
        if not isinstance(after, list) or len(after) <= len(b) or any(x not in after for x in b):
            raise ProjectError("bad_op", f"add on {c['entity']}.{c['path']}")
    elif op == "remove":
        b = before or []
        if not isinstance(after, list) or len(after) >= len(b) or any(x not in b for x in after):
            raise ProjectError("bad_op", f"remove on {c['entity']}.{c['path']}")
    if c["path"] == "hp" and isinstance(after, int) and after < MECH["hp_floor"]:
        raise ProjectError("invariant", f"{c['entity']} hp below floor")
    if c["path"].startswith("inventory.") and isinstance(after, int) and after < 0:
        raise ProjectError("invariant", f"{c['entity']}.{c['path']} negative")
    _write(state, c["entity"], c["path"], after)
    _emit(state, ev, "fact", c["entity"], c["path"], after)


SHARED = ("atoms", "events", "competitors", "beliefs", "relate_log", "jobs")   # lists that grow with the campaign: items are
                                                     # appended or replaced, never mutated, so they are copied shallowly
SHALLOW = ("claims", "place_claims")                 # dicts whose values are added or replaced, never mutated in place
CHAINED = ("events", "competitors")                  # the large shared lists held as Chains (atoms are an Atoms chain)
COW = ("entities", "talk", "relationships", "affect", "traces", "experience")   # tables keyed by person (or pair): grow with
                                                     # the world, and an event touches a few rows; copied row by row on touch


class _Cow(dict):
    """A table of a private state whose rows are shared with the state it was copied from until replay code first
    reads one by key (`[]`, `get`, `setdefault`): that row is then deep-copied (a JSON round trip, as `_copy` always
    did) and the copy is this state's own. Replay code walks `.items()`/`.values()` only to read. So an event costs
    the rows it touches, not the size of the world (soak 2026-11-25: a full copy of every person per event, about 30
    times a turn, was most of the per-turn cost growing with the campaign). `_settle` turns it back into a plain dict."""
    __slots__ = ("_own",)

    def __init__(self, src=()):
        super().__init__(src)
        self._own = set()

    def _take(self, k):
        if k not in self._own and dict.__contains__(self, k):
            dict.__setitem__(self, k, json.loads(json.dumps(dict.__getitem__(self, k))))
            self._own.add(k)

    def __getitem__(self, k):
        self._take(k)
        return dict.__getitem__(self, k)

    def get(self, k, default=None):
        return self[k] if dict.__contains__(self, k) else default

    def setdefault(self, k, default=None):
        if dict.__contains__(self, k):
            return self[k]
        self[k] = default
        return default

    def __setitem__(self, k, v):
        self._own.add(k)
        dict.__setitem__(self, k, v)


def _settle(s: dict) -> dict:
    """The state after replay as plain dicts: the rows an event wrote are normalised (the JSON round trip `_copy` gave
    every row before), the rows it did not touch stay shared with the state before. Mutates and returns `s`."""
    for k in COW:
        v = s.get(k)
        if isinstance(v, _Cow):
            plain = dict(v)
            for r in v._own:
                if r in plain:
                    plain[r] = json.loads(json.dumps(plain[r]))
            s[k] = plain
    return s


def _fork(s: dict) -> dict:
    """`_copy` of a state that replay goes on mutating in place (a snapshot mid-fold, supersede.Fold): the live state's
    tables become copy-on-touch too (a table replay code made with `setdefault` is a plain dict), so neither side
    writes a row the other still holds."""
    for k in COW:
        if k in s and not isinstance(s[k], _Cow):
            s[k] = _Cow(s[k])
    return _copy(s)


def _copy(state: dict) -> dict:
    """A private state for one event: the small mutable part is deep-copied (a JSON round trip), the per-person tables
    are copied row by row on first touch (`_Cow`), the append-only history lists are copied shallowly and their items
    shared, so the cost of `apply` does not grow with the campaign. Shared items are never mutated: a closed atom is
    replaced (`_replace_atom`), events and competitor pairs are only appended."""
    small = json.loads(json.dumps({k: v for k, v in state.items() if k not in SHARED and k not in SHALLOW and k not in COW}))
    out = {}
    for k, v in state.items():                           # the keys in the order a full round trip kept them
        if k in COW:
            if isinstance(v, _Cow):                      # a copy taken mid-replay: the rows the source owned are shared now
                v._own.clear()
            out[k] = _Cow(v)
        elif k in small:
            out[k] = small[k]
    for k in SHARED:
        if k in state and k != "atoms":                  # atoms: forked below, never copied as a throwaway list first (PER-02)
            v = state[k]
            if k in CHAINED:                                 # O(chunk), not O(history)
                out[k] = v.fork() if isinstance(v, Chain) else Chain(v)
            else:
                out[k] = list(v)
    if "atoms" in state:                                # lookup tables travel with the list (built once after a load)
        out["atoms"] = state["atoms"].fork() if isinstance(state["atoms"], Atoms) else Atoms.build(state["atoms"])
    for k in SHALLOW:
        if k in state:
            out[k] = dict(state[k])
    return out


def _goods_backstop(s: dict, ev: dict) -> None:
    """ECO-03, for events recorded from BACKSTOP_SEMANTICS: an inventory changes only on a kind that moves goods, and
    every unique item an event gives someone (a change raising an ITM- key, or a new entity created holding one) is then
    held by exactly that one entity, one of it. The projector refuses a runtime defect that mints or duplicates."""
    gained = set()
    for c in ev["changes"]:
        if not c["path"].startswith("inventory."):
            continue
        if ev["kind"] not in INVENTORY_KINDS:
            raise ProjectError("change_scope", f"{ev['kind']} may not change {c['entity']}.{c['path']}")
        key = c["path"][len("inventory."):]
        if key.startswith("ITM-") and _num(c["after"]) > _num(c["before"]):
            gained.add(key)
    if ev["kind"] == "create_entity":
        gained |= {k for k, v in (ev["payload"]["entity"].get("inventory") or {}).items() if k.startswith("ITM-") and v}
    for key in sorted(gained):
        held = {eid: e["inventory"][key] for eid, e in s["entities"].items() if (e.get("inventory") or {}).get(key)}
        if len(held) != 1 or any(v != 1 for v in held.values()):
            raise ProjectError("unique_item", f"{key} held by {sorted(held)}")


def apply(state: dict, ev: dict) -> dict:
    """Return the state after `ev`. Raises ProjectError (or StaleWrite) and leaves `state` untouched."""
    return _settle(_apply_inplace(_copy(state), ev))


def _apply_inplace(s: dict, ev: dict) -> dict:
    """Mutates and returns `s`. On error `s` may be half-written; callers own a private copy."""
    if ev["seq"] != s["seq"] + 1:
        raise ProjectError("seq_gap", f"expected {s['seq'] + 1}, got {ev['seq']}")
    if ev["t_end"] < ev["t_start"]:
        raise ProjectError("time_reversed", ev["id"])
    s["seq"] = ev["seq"]
    if ev["kind"] == "create_entity":
        ent = ev["payload"]["entity"]
        if ent["id"] in s["entities"]:
            raise ProjectError("duplicate_id", ent["id"])
        s["entities"][ent["id"]] = copy.deepcopy(ent)
        for path, value in _leaves(ent):
            if path != "id":
                _emit(s, ev, "fact", ent["id"], path, value)
    for p in ev["participants"]:
        if p["id"] not in s["entities"]:
            raise ProjectError("unknown_entity", p["id"])
    if "origins" in s:                                   # Genesis G1 reserved paths; absent in every pre-G1 stream
        _origin_reserved(s, ev)
    for c in ev["changes"]:
        _apply_change(s, ev, c)
    try:
        HANDLERS[ev["kind"]](s, ev)
    except (KeyError, TypeError, IndexError, StopIteration, AttributeError) as exc:
        raise ProjectError("malformed_event", f"{ev.get('kind')}: {type(exc).__name__} {exc}") from exc
    if ev.get("semantics", 0) >= BACKSTOP_SEMANTICS:
        _goods_backstop(s, ev)
    code = _emit(s, ev, "event", ev["id"], None, ev.get("summary", ""), single=False)
    s["events"].append({"seq": ev["seq"], "id": ev["id"], "turn": ev["turn"], "t_start": ev["t_start"], "t_end": ev["t_end"],
                        "kind": ev["kind"], "loc": ev.get("location_id"), "salience": ev.get("salience", 0),
                        "summary": ev.get("summary", ""), "rules_version": ev["rules_version"], "chapter": s["chapter"], "code": code})
    s["clock"] = max(s["clock"], ev["t_end"])
    from . import adaptation, affect
    affect.update(s, ev)
    adaptation.update(s, ev)
    return s


def replay(events, state: dict | None = None) -> dict:
    """Apply `events` in order on a private copy of `state`; `state` is never mutated."""
    s = _copy(empty_state() if state is None else state)    # always with shared chains and lookup tables
    for ev in events:
        try:
            s = _apply_inplace(s, ev)
        except Exception as e:                       # name the event, for compatibility reports
            e.seq, e.event_kind = ev.get("seq"), ev.get("kind")
            raise
    return _settle(s)


def load_jsonl(path) -> list[dict]:
    return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]
