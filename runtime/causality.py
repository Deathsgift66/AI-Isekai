"""Causality: why things happened and what followed from them (docs/systems/11_causality.md).

Every event can name its causes: later events of one action follow from its first event; NPC replies follow
from what the player said; relationship changes cite the event behind them; knowledge cites its source;
corrections cite what they correct. The index keeps these as a cause graph. `why` walks back to the roots,
`effects` walks forward, `reasons` lets an NPC name what actually turned them against (or toward) the player,
and `impact_of_correction` lists what depended on a corrected fact.
"""
from __future__ import annotations


def why(db, seq: int, depth: int = 6) -> list[dict]:
    """Ancestors of an event, nearest first: [{seq, via, kind, summary, depth}]."""
    out, frontier, seen = [], [(seq, 0)], {seq}
    while frontier:
        s, d = frontier.pop(0)
        if d >= depth:
            continue
        for c, via in db.execute("SELECT cause, via FROM cause WHERE effect=? ORDER BY cause", (s,)):
            if c in seen:
                continue
            seen.add(c)
            row = db.execute("SELECT kind, summary FROM event WHERE seq=?", (c,)).fetchone()
            out.append({"seq": c, "via": via, "kind": row[0] if row else None, "summary": row[1] if row else "", "depth": d + 1})
            frontier.append((c, d + 1))
    return out


def effects(db, seq: int, depth: int = 6) -> list[int]:
    out, frontier, seen = [], [(seq, 0)], {seq}
    while frontier:
        s, d = frontier.pop(0)
        if d >= depth:
            continue
        for (e,) in db.execute("SELECT effect FROM cause WHERE cause=? ORDER BY effect", (s,)):
            if e not in seen:
                seen.add(e)
                out.append(e)
                frontier.append((e, d + 1))
    return out


def reasons(state: dict, db, npc: str, pc: str, axes=("trust", "resentment", "respect", "affection", "fear"), k: int = 2) -> list[str]:
    """The events an NPC would cite for how it feels about the PC: the top contributing reasons per axis,
    traced from each relate event to the event that caused it."""
    rel = state["relationships"].get(f"{npc}|{pc}")
    if not rel:
        return []
    out = []
    for axis in axes:
        for _w, seq, _code in rel.get("reasons", {}).get(axis, [])[:k]:
            root = why(db, seq, 2)
            src = next((r for r in root if r["kind"] not in ("roll", "relate")), None)
            if src and src["summary"] and src["summary"] not in out:
                out.append(src["summary"])
    return out[:k]


def impact_of_correction(db, corrected_seq: int) -> list[int]:
    """Events that followed (directly or through a chain) from an event whose fact was corrected."""
    return effects(db, corrected_seq)
