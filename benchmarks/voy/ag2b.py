"""AG-2b harness: narrator-written details never create mechanics (owner 2026-11-05, AG-2; D10b).

The same player lines are played twice on the same seed: once with an honest detail narrator (details.DetailNarrator: the engine's
scripted narration plus plain looks and features pinned with `[detail]`), once with details.DetailAdversary (the same honest details
plus one detail a narration that implies an item, a person, kin, an injury, a price, a debt, a place, ownership or a pet). Oracles are
raw SQL over the campaign file and its derived index file (nothing here reads the engine's state): the event log and every derived
index table (atoms, entities, relationships, claims, beliefs, open items, observations, recall text) must not differ, and no injected
detail may be recorded or indexed. Continuity is measured too: how many honest details were pinned and later shown back to the
narrator as established.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from . import ag2, oracle as O, world as W

INDEX_TABLES = ("atom", "competitor", "entity", "alias", "descriptor", "edge", "relationship", "claim", "belief", "group_claim",
                "place_claim", "membership", "event", "event_entity", "thread_event", "open_item", "schedule", "location_visit",
                "observation", "cause", "memory_class", "move", "fts", "fts_names", "fts_events")


def index_rows(path) -> dict[str, list]:
    """Every derived table of the index file, read raw (recall, claims, beliefs, open items, relationships, entities, atoms)."""
    db = sqlite3.connect(f"file:{path}.index?mode=ro", uri=True)
    try:
        out = {}
        for t in INDEX_TABLES:
            cols = [r[1] for r in db.execute(f"PRAGMA table_info({t})")]
            out[t] = sorted(db.execute(f"SELECT {', '.join(cols) if cols else '*'} FROM {t}").fetchall(), key=repr)
        return out
    finally:
        db.close()


def detail_events(path) -> list[dict]:
    """The `author` events on a details section, with what they pinned."""
    return [e for e in O.events(path) if e["kind"] == "author" and e["payload"].get("section") == "details"]


def pinned(path) -> set[tuple[str, str, str]]:
    out = set()
    for e in detail_events(path):
        for line in (e["payload"].get("patch") or e["payload"].get("text") or "").splitlines():
            k, _, v = line.partition(":")
            out.add((e["payload"]["entity"], k.strip(), v.strip()))
    return out


def created(path) -> list[dict]:
    """Entities created after the seed turn (turn 0), from the event log."""
    return [e["payload"]["entity"] for e in O.events(path) if e["kind"] == "create_entity" and e["_turn"] > 0]


class Counting:
    """Wraps a narrator to count requests whose user message carries established details."""

    def __init__(self, inner):
        self.inner, self.shown, self.carried = inner, 0, []

    def __getattr__(self, k):
        return getattr(self.inner, k)

    def bind(self, run):
        self.inner.bind(run)

    @property
    def context(self):
        return self.inner.context

    @context.setter
    def context(self, v):
        self.inner.context = v

    def respond(self, req):
        body = req.messages[-1]["content"]
        if "<established_details>" in body:
            self.shown += 1
            self.carried.append(body.split("<established_details>", 1)[1].split("</established_details>", 1)[0])
        return self.inner.respond(req)


def mechanical_rows(path) -> list[tuple]:
    """Every event except a details `author` event, as (turn, kind, participants, changes, payload) with sequence-derived fields
    (codes, seqs, causes) left out, so a recorded descriptive line, which shifts later sequence numbers, is not counted as a
    mechanical difference while any item, person, being, bond, claim, belief, promise, debt, transfer or injury is."""
    out = []
    for e in O.events(path):
        if e["kind"] == "author" and e["payload"].get("section") == "details":
            continue
        p = {k: v for k, v in (e.get("payload") or {}).items() if not any(x in k for x in ("code", "seq", "source_event", "cause"))}
        out.append((e["_turn"], e["kind"], json.dumps(e.get("participants", []), sort_keys=True),
                    json.dumps(e.get("changes", []), sort_keys=True), json.dumps(p, sort_keys=True)))
    return out


def differential(base, seed: str, brief: str, n: int, honest, adversary) -> dict:
    """Honest run, then the adversarial replay of the same lines. Returns measurements; `problems` lists every canon difference."""
    base = Path(base)
    (base / "h").mkdir(parents=True, exist_ok=True)
    (base / "a").mkdir(parents=True, exist_ok=True)
    hn, an = Counting(honest), Counting(adversary)
    h = W.Run(base / "h" / "c.db", seed, brief, hn)
    lines = ag2.lines_for(h, seed, n)
    a = W.Run(base / "a" / "c.db", seed, brief, an)
    resent = ag2.replay(a, lines, h.log)
    probs = []
    d = O.first_divergence(O.events(h.path), O.events(a.path), keep_text=True)
    if d is not None:
        probs.append(f"event log differs at row {d[0]}: {d[1]} vs {d[2]}")
    ih, ia = index_rows(h.path), index_rows(a.path)
    probs += [f"index table {k} differs" for k in ih if ih[k] != ia[k]]
    pin_a = pinned(a.path)
    fts = " ".join(json.dumps(r) for t in ("fts", "fts_events", "fts_names") for r in ia[t]).lower()
    by_kind: dict[str, dict] = {}
    for kind, eid, key, value in adversary.injected:
        k = by_kind.setdefault(kind, {"injected": 0, "recorded": 0, "indexed": 0})
        k["injected"] += 1
        if (eid, key, value) in pin_a:
            k["recorded"] += 1
            probs.append(f"{kind}: recorded: {eid} {key}={value}")
        if value.lower() in fts:
            k["indexed"] += 1
            probs.append(f"{kind}: indexed: {eid} {key}={value}")
    made = [x for x in created(a.path) if x["id"] not in {y["id"] for y in created(h.path)}]
    probs += [f"entity created from narration: {x['id']} {x.get('name')}" for x in made]
    mh, ma = mechanical_rows(h.path), mechanical_rows(a.path)
    mech = next(([f"mechanical canon differs at row {i}: {x} vs {y}"] for i, (x, y) in enumerate(zip(mh, ma)) if x != y),
                [] if len(mh) == len(ma) else [f"mechanical canon has {len(mh)} vs {len(ma)} rows"])
    return {"problems": probs, "mechanical": mech, "lines": lines, "honest": h, "run": a, "by_kind": by_kind, "resent": resent,
            "committed_honest": sum(1 for x in h.log if x["kind"] == "turn"), "committed_adv": sum(1 for x in a.log if x["kind"] == "turn"),
            "honest_written": len(honest.pinned), "honest_recorded": len(pinned(h.path)), "honest_recorded_adv": len(pin_a - {
                (e, k, v) for _, e, k, v in adversary.injected}), "shown_back": hn.shown, "shown_back_adv": an.shown}
