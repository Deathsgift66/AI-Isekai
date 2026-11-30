"""Procedural region map (Implementation Spec ticket 1.6; Design v3 travel and Location records).

A region is a root record with settlements placed on a plane; each settlement holds sites
(inn, market, gate, ...). Routes join settlements into a connected weighted graph carrying the
fields the mechanics engine needs: distance, terrain, modes, hours per mode, danger, toll.
Every location except the region itself has a `parent`.

Everything is a pure function of `(seed, culture)`; the Narrator only ever sees the Markdown.
"""
from __future__ import annotations

import math
import random

from . import names as N

TERRAIN = {
    # km/h on foot, km/h by cart (0 = no cart route), base danger 0-3
    "plains": {"foot": 4.5, "cart": 6.0, "danger": 0},
    "hills": {"foot": 3.5, "cart": 4.0, "danger": 1},
    "forest": {"foot": 3.0, "cart": 3.0, "danger": 2},
    "marsh": {"foot": 2.0, "cart": 0.0, "danger": 2},
    "mountain": {"foot": 2.0, "cart": 0.0, "danger": 3},
}
SETTLEMENT_KINDS = ["city", "town", "village", "waypoint"]
# Site pool: (kind, tags, hours, access). The starting city always gets the first three.
SITE_POOL = [
    ("inn", ["lodging", "food", "gossip"], "always", "public"),
    ("market", ["trade", "crowd"], "day", "public"),
    ("gate", ["watch", "toll"], "always", "public"),
    ("temple", ["faith", "quiet"], "day", "public"),
    ("forge", ["craft", "noise"], "day", "public"),
    ("docks", ["trade", "boats"], "day", "public"),
    ("guildhall", ["faction", "records"], "day", "members"),
    ("manor", ["power", "guards"], "day", "invited"),
    ("alley", ["shadow", "crime"], "night", "public"),
    ("well", ["water", "gossip"], "always", "public"),
    ("bathhouse", ["talk", "steam"], "day", "paid"),
    ("graveyard", ["quiet", "memory"], "always", "public"),
    ("warehouse", ["goods", "locks"], "night", "locked"),
    ("square", ["crowd", "announcements"], "always", "public"),
]
INN_ADJ = ["Lantern", "Crooked", "Quiet", "Red", "Broken", "Golden", "Salt", "Old", "Hollow", "Grey"]
INN_NOUN = ["Inn", "Seal", "Bell", "Goat", "Anchor", "Crown", "Oak", "Wheel", "Lamp", "Hearth"]


def _dist(a, b) -> float:
    return math.hypot(a["x"] - b["x"], a["y"] - b["y"])


def _place_points(rng: random.Random, n: int, size: float, min_gap: float) -> list[dict]:
    pts: list[dict] = []
    while len(pts) < n:
        p = {"x": round(rng.uniform(0, size), 1), "y": round(rng.uniform(0, size), 1)}
        if all(_dist(p, q) >= min_gap for q in pts):
            pts.append(p)
        else:
            min_gap *= 0.97  # relax if the plane is crowded
    return pts


def _terrain_field(rng: random.Random, size: float) -> list[dict]:
    centres = []
    for t in rng.sample(sorted(TERRAIN), len(TERRAIN)):
        centres.append({"x": rng.uniform(0, size), "y": rng.uniform(0, size), "terrain": t,
                        "weight": rng.uniform(0.7, 1.4)})
    return centres


def _terrain_at(field: list[dict], x: float, y: float) -> str:
    return min(field, key=lambda c: math.hypot(c["x"] - x, c["y"] - y) / c["weight"])["terrain"]


def _mst_plus(rng: random.Random, pts: list[dict], extra: int) -> list[tuple[int, int]]:
    """Prim's spanning tree over Euclidean distance, then `extra` short non-tree edges."""
    n = len(pts)
    in_tree, edges = {0}, []
    while len(in_tree) < n:
        best = min(((_dist(pts[i], pts[j]), i, j) for i in in_tree for j in range(n) if j not in in_tree))
        edges.append((best[1], best[2]))
        in_tree.add(best[2])
    have = {frozenset(e) for e in edges}
    cands = sorted(((_dist(pts[i], pts[j]), i, j) for i in range(n) for j in range(i + 1, n)
                    if frozenset((i, j)) not in have))
    for _, i, j in cands[:extra]:
        edges.append((i, j))
    return edges


def generate(seed: str | int, culture: str | dict = "harrow", book: N.NameBook | None = None,
             n_settlements: int | None = None, start_sites: tuple[int, int] = (6, 10), first_loc: int = 1) -> dict:
    """Build a region. `first_loc` is the first LOC counter so seeding can interleave other ids."""
    rng = random.Random(f"{seed}:region")
    book = book or N.NameBook(culture, seed)
    cult = N.culture(culture)
    size = 90.0
    n = n_settlements or rng.randint(6, 9)
    pts = _place_points(rng, n, size, min_gap=16.0)
    field = _terrain_field(rng, size)
    kinds = ["city", "town", "town"] + ["village"] * max(1, n - 5) + ["waypoint"] * 2
    kinds = kinds[:n]
    counter = [first_loc]

    def loc_id():
        i = counter[0]
        counter[0] += 1
        return f"LOC-{i:06d}"

    region_id = f"REG-{first_loc:06d}"
    region = {"id": region_id, "name": f"The {book.place()} Reach", "seed": str(seed), "culture": cult.get("label", culture if isinstance(culture, str) else "custom"),
              "settlements": [], "routes": []}
    for p, kind in zip(pts, kinds):
        terrain = _terrain_at(field, p["x"], p["y"])
        s = {"id": loc_id(), "type": "loc", "kind": kind, "name": book.place(), "parent": region_id,
             "x": p["x"], "y": p["y"], "terrain": terrain, "gossip_rate": {"city": 0.6, "town": 0.4, "village": 0.25, "waypoint": 0.1}[kind],
             "population": {"city": rng.randint(4000, 12000), "town": rng.randint(600, 2500),
                            "village": rng.randint(60, 400), "waypoint": rng.randint(0, 12)}[kind],
             "sites": []}
        if kind == "waypoint":
            s["name"] = rng.choice(["Shrine of", "Crossroads at", "Ruin of", "Ford of"]) + " " + s["name"]
        n_sites = {"city": rng.randint(*start_sites), "town": rng.randint(3, 5), "village": rng.randint(1, 3), "waypoint": rng.randint(0, 1)}[kind]
        pool = SITE_POOL[:3] + rng.sample(SITE_POOL[3:], len(SITE_POOL) - 3) if kind == "city" else rng.sample(SITE_POOL, len(SITE_POOL))
        if terrain != "plains":
            pool = [x for x in pool if x[0] != "docks"] + [x for x in pool if x[0] == "docks"]
        for site_kind, tags, hours, access in pool[:n_sites]:
            s["sites"].append({"id": loc_id(), "type": "loc", "kind": site_kind, "name": site_name(rng, book, site_kind, s["name"]),
                               "parent": s["id"], "tags": list(tags), "hours": hours, "access": access})
        region["settlements"].append(s)
    for i, j in _mst_plus(rng, pts, extra=max(1, n // 3)):
        a, b = region["settlements"][i], region["settlements"][j]
        km = round(_dist(a, b) * rng.uniform(1.05, 1.35), 1)  # roads wander
        terrain = _terrain_at(field, (a["x"] + b["x"]) / 2, (a["y"] + b["y"]) / 2)
        spec = TERRAIN[terrain]
        modes = {"foot": round(km / spec["foot"], 1)}
        if spec["cart"] and "waypoint" not in (a["kind"], b["kind"]):
            modes["cart"] = round(km / spec["cart"], 1)
        danger = min(3, spec["danger"] + (1 if "village" in (a["kind"], b["kind"]) or "waypoint" in (a["kind"], b["kind"]) else 0))
        toll = 2 if "city" in (a["kind"], b["kind"]) and "cart" in modes else 0
        region["routes"].append({"a": a["id"], "b": b["id"], "km": km, "terrain": terrain, "modes": modes,
                                 "hours": modes, "danger": danger, "toll_copper": toll, "vignettes": []})
    region["next_loc"] = counter[0]
    return region


def site_name(rng: random.Random, book: N.NameBook, kind: str, settlement: str) -> str:
    if kind == "inn":
        return f"The {rng.choice(INN_ADJ)} {rng.choice(INN_NOUN)}"
    if kind in ("forge", "warehouse", "manor"):
        return f"{N.given_name(book._rng, book.culture)}'s {kind.capitalize()}"
    if kind == "temple":
        return f"Chapel of {rng.choice(book.culture['sacred'])}"
    if kind == "gate":
        return f"{rng.choice(['North', 'South', 'East', 'West', 'River'])} Gate"
    return f"{settlement} {kind.capitalize()}"


# ---------- queries ----------

def locations(region: dict) -> list[dict]:
    out = []
    for s in region["settlements"]:
        out.append(s)
        out.extend(s["sites"])
    return out


def parent_of(region: dict, loc_id: str) -> str | None:
    for l in locations(region):
        if l["id"] == loc_id:
            return l["parent"]
    raise KeyError(loc_id)


def settlement_of(region: dict, loc_id: str) -> dict:
    """The settlement that contains `loc_id` (itself, if it is one)."""
    for s in region["settlements"]:
        if s["id"] == loc_id or any(x["id"] == loc_id for x in s["sites"]):
            return s
    raise KeyError(loc_id)


def neighbors(region: dict, loc_id: str) -> list[tuple[str, dict]]:
    sid = settlement_of(region, loc_id)["id"]
    out = []
    for r in region["routes"]:
        if r["a"] == sid:
            out.append((r["b"], r))
        elif r["b"] == sid:
            out.append((r["a"], r))
    return out


def is_connected(region: dict) -> bool:
    ids = [s["id"] for s in region["settlements"]]
    seen, stack = set(), [ids[0]]
    while stack:
        x = stack.pop()
        if x in seen:
            continue
        seen.add(x)
        stack.extend(nb for nb, _ in neighbors(region, x))
    return seen == set(ids)


def travel_minutes(region: dict, a: str, b: str, mode: str = "foot") -> int | None:
    """Shortest travel time in game minutes between two settlements (Dijkstra), or None."""
    sa, sb = settlement_of(region, a)["id"], settlement_of(region, b)["id"]
    best = {sa: 0}
    frontier = [(0, sa)]
    while frontier:
        frontier.sort()
        d, x = frontier.pop(0)
        if x == sb:
            return int(round(d * 60))
        if d > best.get(x, math.inf):
            continue
        for nb, r in neighbors(region, x):
            if mode not in r["hours"]:
                continue
            nd = d + r["hours"][mode]
            if nd < best.get(nb, math.inf):
                best[nb] = nd
                frontier.append((nd, nb))
    return None


def starting_city(region: dict) -> dict:
    return next(s for s in region["settlements"] if s["kind"] == "city")


def to_markdown(region: dict) -> str:
    lines = [f"# {region['name']}", ""]
    for s in region["settlements"]:
        lines.append(f"## {s['name']} ({s['kind']}, {s['terrain']}, pop. {s['population']}) `{s['id']}`")
        for x in s["sites"]:
            lines.append(f"- {x['name']} ({x['kind']}; {x['hours']}, {x['access']}) `{x['id']}`")
        lines.append("")
    lines.append("## Routes")
    by_id = {s["id"]: s["name"] for s in region["settlements"]}
    for r in region["routes"]:
        modes = ", ".join(f"{m} {h}h" for m, h in r["hours"].items())
        toll = f", toll {r['toll_copper']}c" if r["toll_copper"] else ""
        lines.append(f"- {by_id[r['a']]} to {by_id[r['b']]}: {r['km']} km {r['terrain']}; {modes}; danger {r['danger']}{toll}")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":  # pragma: no cover
    print(to_markdown(generate("demo")))
