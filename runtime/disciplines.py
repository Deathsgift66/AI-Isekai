"""Disciplines and abilities (Genesis G1; world_genesis_v1.2 §4.3, combat_system_v1 §15).

The 12 referee skills are disciplines one-to-one: a skill discipline's points and rank ARE the skill's (`skills.<id>`,
`progression.rank_of`), so every existing skill check is unchanged. Magic disciplines (the six elements) keep their
points in the PC attribute `disciplines.<id>`, on the same thresholds. An ability belongs to one discipline and has
prerequisites (`{rank: [skill, n]}`, `{ability: id}`, `{discipline: [id, n]}`) and learn routes. Every ability a
character has carries an explicit source: `rank` (computed: its prerequisites are met and practice unlocks it; never
stored), or `taught`, `class`, `affinity` (stored in `abilities.<id>` by an event).

This module is read by the projector (project.REPLAY_CODE; its data, rules/disciplines.json, is in REPLAY_RULES). It is
pure: no clock, no global random, no I/O after import.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DC = json.loads((ROOT / "rules" / "disciplines.json").read_text())
_PG = json.loads((ROOT / "rules" / "progression.json").read_text())
DISCIPLINES: dict = DC["disciplines"]
ABILITIES: dict = DC["abilities"]
ELEMENTS: tuple = tuple(DC["elements"])
SOURCES: tuple = tuple(DC["sources"])
KINDS: tuple = tuple(DC["kinds"])
CONTRACTS: dict = DC["origin_contracts"]
ORIGIN_KINDS: tuple = tuple(CONTRACTS)
CLASS_BOUNDS: dict = DC["class_bounds"]
THRESHOLDS: list = _PG["thresholds"]
SKILL_DISCIPLINES: tuple = tuple(d for d, r in DISCIPLINES.items() if "skill" in r["reads"])
STORED_SOURCES = ("taught", "class", "affinity")
CLASS_ROW_KEYS = {"class_id", "name", "core", "techniques", "proficiency", "rate_bonus", "synergy", "budget"}


def is_skill(d: str) -> bool:
    return "skill" in DISCIPLINES.get(d, {}).get("reads", {})


def points(pc: dict, d: str) -> int:
    """A discipline's practice points: the skill's for a skill discipline, else `disciplines.<id>`."""
    if is_skill(d):
        return (pc.get("skills") or {}).get(d, 0)
    return (pc.get("disciplines") or {}).get(d, 0)


def rank_from(pts: int) -> int:
    return max(i for i, t in enumerate(THRESHOLDS) if pts >= t)


def rank(pc: dict, d: str) -> int:
    return rank_from(points(pc, d))


def stored(pc: dict, ability: str) -> dict | None:
    return (pc.get("abilities") or {}).get(ability)


def unmet(pc: dict, terms: list) -> list:
    """The prerequisite terms `pc` does not meet (empty: all met). Unknown terms are unmet, never waived."""
    out = []
    for t in terms:
        if "rank" in t:
            s, n = t["rank"]
            ok = s in SKILL_DISCIPLINES and rank(pc, s) >= n
        elif "discipline" in t:
            d, n = t["discipline"]
            ok = d in DISCIPLINES and rank(pc, d) >= n
        elif "ability" in t:
            ok = source(pc, t["ability"]) is not None
        else:
            ok = False
        if not ok:
            out.append(t)
    return out


def source(pc: dict, ability: str, _seen: frozenset = frozenset()) -> str | None:
    """Where `pc`'s hold on `ability` comes from: the stored source, or `rank` when practice unlocks it and every
    prerequisite is met, else None (not held)."""
    row = ABILITIES.get(ability)
    if row is None:
        return None
    s = stored(pc, ability)
    if s:
        return s["source"]
    if ability in _seen or "practice" not in row["learn"]:
        return None
    return "rank" if not _unmet_seen(pc, row["prereq"], _seen | {ability}) else None


def _unmet_seen(pc, terms, seen):
    out = []
    for t in terms:
        if "ability" in t:
            if source(pc, t["ability"], seen) is None:
                out.append(t)
        else:
            out += unmet(pc, [t])
    return out


def known(pc: dict) -> dict:
    """Every ability `pc` holds, with its explicit source."""
    return {a: s for a in sorted(ABILITIES) if (s := source(pc, a))}


def can_open(pc: dict, d: str, route: str) -> bool:
    """May `route` give the first points of discipline `d` to `pc`: the route opens it and every prerequisite is met."""
    row = DISCIPLINES.get(d)
    return bool(row) and route in row["open_by"] and not unmet(pc, row["prereq"])


def may_learn_ability(pc: dict, ability: str, route: str) -> list:
    """Why `pc` may not gain `ability` by `route` (empty: it may). Prerequisites are never waived."""
    row = ABILITIES.get(ability)
    if row is None:
        return ["unknown_ability"]
    why = []
    if route not in row["learn"]:
        why.append(f"route_{route}")
    if stored(pc, ability):
        why.append("already_held")
    why += [f"prereq:{json.dumps(t, sort_keys=True)}" for t in unmet(pc, row["prereq"])]
    return why


def draw_index(key: str, n: int) -> int:
    """An exactly uniform index in [0, n) from `key`: 64-bit chunks of a sha256 stream, rejection-sampled so every value
    has probability exactly 1/n. The engine's own purpose stream; never the global random, never a model."""
    limit = (1 << 64) - ((1 << 64) % n)
    i = 0
    while True:
        block = hashlib.sha256(f"{key}#{i}".encode()).digest()
        for j in range(0, 32, 8):
            v = int.from_bytes(block[j:j + 8], "big")
            if v < limit:
                return v % n
        i += 1


def affinity_key(seed: str, pc_id: str) -> str:
    return f"{seed}:affinity:{pc_id}"


def affinity_abilities(element: str) -> list:
    """The abilities an affinity grants at its start rank: those of the element's discipline whose learn routes include
    `affinity` and whose prerequisites the start points meet."""
    pc = {"disciplines": {element: DC["affinity_start_points"]}}
    return [a for a, r in sorted(ABILITIES.items()) if r["discipline"] == element and "affinity" in r["learn"]
            and not unmet(pc, [t for t in r["prereq"] if "ability" not in t])]


def closes(row: dict) -> set:
    """The disciplines a class row would close off. Always empty by construction: a class row has no field that forbids
    anything (owner ruling 9: a class specialises progression and never prohibits a discipline). A row carrying any
    key outside CLASS_ROW_KEYS is refused by `check_class_row`, so no prohibiting field can be smuggled in."""
    return {d for d in DISCIPLINES if d in (row.get("forbids") or []) or d in (row.get("closes") or [])}


def check_class_row(row: dict) -> list:
    """Hard structural rules for one class row (the projector's check; the balance and variety rules are classes.py)."""
    f = []
    if set(row) != CLASS_ROW_KEYS:
        f.append(f"keys:{sorted(set(row) ^ CLASS_ROW_KEYS)}")
        return f
    lo, hi = CLASS_BOUNDS["core"]
    core = row["core"]
    if not isinstance(core, list) or not lo <= len(core) <= hi or len(set(core)) != len(core):
        f.append("core_size")
    elif any(d not in DISCIPLINES or not DISCIPLINES[d]["class_eligible"] for d in core):
        f.append("core_discipline")
    lo, hi = CLASS_BOUNDS["techniques"]
    tech = row["techniques"]
    if not isinstance(tech, list) or not lo <= len(tech) <= hi or len(set(tech)) != len(tech):
        f.append("technique_count")
    else:
        for a in tech:
            r = ABILITIES.get(a)
            if r is None or "class" not in r["learn"] or r["discipline"] not in core:
                f.append(f"technique:{a}")
            elif any(t["ability"] not in tech for t in r["prereq"] if "ability" in t):
                f.append(f"technique_chain:{a}")
    for k in ("proficiency", "rate_bonus"):
        lo, hi = CLASS_BOUNDS[k]
        if not isinstance(row[k], int) or isinstance(row[k], bool) or not lo <= row[k] <= hi:
            f.append(k)
    syn = row["synergy"]
    if syn is not None:
        lo, hi = CLASS_BOUNDS["synergy_min_rank"]
        if not isinstance(syn, dict) or set(syn) != {"from", "to", "min_rank"} or syn["from"] not in core \
                or syn["to"] not in DISCIPLINES or syn["to"] in core or not isinstance(syn["min_rank"], int) \
                or not lo <= syn["min_rank"] <= hi:
            f.append("synergy")
    if not isinstance(row["name"], str) or not 1 <= len(row["name"]) <= 60:
        f.append("name")
    if not isinstance(row["class_id"], str) or not row["class_id"].startswith("CLS-"):
        f.append("class_id")
    if not isinstance(row["budget"], int) or isinstance(row["budget"], bool) or row["budget"] < 0:
        f.append("budget")
    return f


def reachable(origin_kind: str) -> tuple[set, set]:
    """The disciplines and abilities a character of `origin_kind` can reach from nothing, by the routes its contract
    allows, assuming a teacher exists for `taught` (a search over the prerequisite graph; prerequisites never waived).
    Ranks are raised to the top threshold once a discipline is open (practice has no ceiling below expert)."""
    routes = {"practice", "taught"} | ({"affinity"} if CONTRACTS[origin_kind]["affinity"] else set())
    top = THRESHOLDS[-1]
    pc = {"skills": {}, "disciplines": {}, "abilities": {}}
    discs, abil = set(), set()
    changed = True
    while changed:
        changed = False
        for d, row in DISCIPLINES.items():
            if d not in discs and any(r in routes for r in row["open_by"]) and not unmet(pc, row["prereq"]):
                discs.add(d)
                (pc["skills"] if is_skill(d) else pc["disciplines"])[d] = top
                changed = True
        for a, row in ABILITIES.items():
            if a not in abil and any(r in routes for r in row["learn"] if r in ("practice", "taught")) \
                    and not unmet(pc, row["prereq"]):
                abil.add(a)
                pc["abilities"][a] = {"source": "taught"}
                changed = True
    return discs, abil
