"""Epistemic inheritance (Implementation Spec section 8; ticket 2.4), ported from reference_impl/knows.py
onto the section 1 index tables.

`knows(db, npc, claim, t)` answers by layers, first match wins: a personal belief row (layer 1),
group knowledge through membership (layer 2), a rumor that has arrived in the town the NPC lives in or is
in now (layer 3, unless the NPC is isolated), else unknown (layer 4). `corroborate()` is the section 8.2
confidence formula over independent routes.

Round 7 (MEM7-11): the place layer is one rule for every system. `place_layer(state, npc)` is the same rule read
from canon state (reputation, the portrait, memory answers), so the index query and the state reading can never
disagree about whether talk reached someone.
"""
from __future__ import annotations

import sqlite3
from typing import NamedTuple

KNOWS_SQL = """
WITH personal AS (
  SELECT 1 AS layer, stance, slant, claim_id AS variant, confidence FROM belief
  WHERE holder_id=:npc AND claim_id=:claim AND valid_from<=:t AND (valid_to IS NULL OR valid_to>:t)
), grp AS (
  SELECT 2 AS layer, 'believes' AS stance, 'neutral' AS slant, gc.claim_id AS variant, 0.7 AS confidence
  FROM group_claim gc JOIN membership m ON m.group_id=gc.group_id
  WHERE m.entity_id=:npc AND gc.claim_id=:claim AND gc.valid_from<=:t AND (gc.valid_to IS NULL OR gc.valid_to>:t)
    AND m.valid_from<=:t AND (m.valid_to IS NULL OR m.valid_to>:t)
), place AS (
  SELECT 3 AS layer, 'heard' AS stance, 'neutral' AS slant, pc.variant_id AS variant, 0.4 AS confidence
  FROM place_claim pc JOIN entity e ON (e.home_loc=pc.loc_id OR e.loc=pc.loc_id)
  WHERE e.id=:npc AND e.isolated=0 AND pc.claim_id=:claim AND pc.arrived_t<=:t
)
SELECT layer, stance, slant, variant, confidence FROM (
  SELECT * FROM personal UNION ALL SELECT * FROM grp UNION ALL SELECT * FROM place
) ORDER BY layer, variant LIMIT 1;
"""
ROUTE_WEIGHT = {"witnessed": 0.9, "told_trusted": 0.6, "told": 0.35, "read": 0.6, "overheard": 0.35, "inferred": 0.5}


class Knowledge(NamedTuple):
    layer: int
    stance: str
    slant: str | None
    variant: str | None
    confidence: float | None


UNKNOWN = Knowledge(4, "unknown", None, None, None)


def knows(db: sqlite3.Connection, npc: str, claim: str, t: int) -> Knowledge:
    row = db.execute(KNOWS_SQL, {"npc": npc, "claim": claim, "t": t}).fetchone()
    return Knowledge(*row) if row else UNKNOWN


_HELD: list = []                                         # [(beliefs list, its length, {holder: [belief, ...]})], newest first


def held(state: dict, holder: str) -> list[dict]:
    """Every belief row of `holder` (open and closed), in log order: the rows a scan of state["beliefs"] filtered by
    holder gives. A state's belief list is never changed once projected (project.apply copies it), so the grouping is
    built once per list and kept for the few states a turn reads (soak 2026-11-25: readers scanned every belief in the
    campaign once per person per call)."""
    bl = state.get("beliefs") or []
    for got in _HELD:
        if got[0] is bl and got[1] == len(bl):
            return got[2].get(holder, [])
    idx: dict[str, list] = {}
    for b in bl:
        idx.setdefault(b["holder_id"], []).append(b)
    _HELD.insert(0, (bl, len(bl), idx))
    del _HELD[4:]
    return idx.get(holder, [])


def town_of(state: dict, loc: str | None) -> str | None:
    """The settlement a place belongs to: a site's parent, or the place itself (as index._put_rumor spreads talk)."""
    e = state["entities"].get(loc or "")
    if not e:
        return None
    return e.get("parent") if e.get("parent") in state["entities"] else loc


def place_layer(state: dict, npc: str) -> dict[str, dict]:
    """Talk that has reached `npc` through the place layer of knows(): claim id -> {arrived, hops, town}, for every
    claim that has arrived in the town the person lives in or is in now, unless they are isolated (layer 3)."""
    e = state["entities"].get(npc) or {}
    if not e or e.get("isolated"):
        return {}
    out: dict[str, dict] = {}
    rows = state.get("place_claims", {})
    for loc in (e.get("home_loc"), e.get("loc")):
        for town in dict.fromkeys(x for x in (loc, town_of(state, loc)) if x):
            for cid, row in rows.get(town, {}).items():
                if cid not in out or row["arrived"] < out[cid]["arrived"]:
                    out[cid] = dict(row, town=town)
    return out


def corroborate(routes: list[tuple[str, int]]) -> float:
    """confidence = 1 - prod(1 - w_i) over independent routes; `routes` are (kind, hops).
    Rumor weight is 0.2 * 0.7**hops. Two independent rumors give 0.36; one witness gives 0.9."""
    p = 1.0
    for kind, hops in routes:
        w = 0.2 * 0.7 ** hops if kind == "rumor" else ROUTE_WEIGHT[kind]
        p *= 1 - w
    return round(1 - p, 4)


def leads(db: sqlite3.Connection, claim: str, t: int, pc: str, limit: int = 5) -> list[tuple[str, int, int]]:
    """Section 8.4 "who would know": entities with layer <= 3, ranked by layer then trust toward the PC.
    Returns (entity_id, layer, trust). Travel reachability joins in once the scheduler (M5) exists."""
    out = []
    for (eid,) in db.execute("SELECT id FROM entity WHERE type IN ('npc','pc') AND id<>?", (pc,)):
        k = knows(db, eid, claim, t)
        if k.layer <= 3:
            trust = db.execute("SELECT trust FROM relationship WHERE a=? AND b=?", (eid, pc)).fetchone()
            out.append((eid, k.layer, trust[0] if trust else 0))
    out.sort(key=lambda x: (x[1], -x[2], x[0]))
    return out[:limit]
