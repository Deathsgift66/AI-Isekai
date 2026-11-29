"""Classes as data (Genesis G1; world_genesis_v1.2 §5.3; owner ruling 9).

A class specialises progression and never closes a discipline. A row is
`{class_id, name, core[2-3], techniques[ability ids], proficiency, rate_bonus, synergy, budget}`:
* proficiency: the starting practice points the bound class gives each core discipline (a head start, not a cap);
* rate_bonus: extra practice per gain in a core discipline (advancement speed; still inside the per-gain maximum);
* techniques: abilities of core disciplines granted with source `class` (access to class techniques);
* synergy: practice in `to` gains the bonus once `from` reaches `min_rank` (a cross-discipline synergy).
No field forbids anything: `disciplines.check_class_row` refuses any extra key, so no class row can close a discipline.

`generate` is the offline, deterministic generator (a pure function of the seed through
`random.Random(f"{seed}:classes:{scope}")`); `validate_catalogue` is the validator every offer list must pass, whoever
proposed it (a model later). Neither is replay code: what is offered is committed as canon (`origin.catalogue`).
"""
from __future__ import annotations

import json
import random
from pathlib import Path

from . import disciplines as DSC

CL = json.loads((Path(__file__).resolve().parents[1] / "rules" / "classes.json").read_text())
ELIGIBLE = tuple(d for d, r in DSC.DISCIPLINES.items() if r["class_eligible"])


def _tech_weight(a: str) -> int:
    return max([t["discipline"][1] for t in DSC.ABILITIES[a]["prereq"] if "discipline" in t] or [1])


def budget(row: dict) -> int:
    return (row["proficiency"] // 5) * len(row["core"]) + 2 * row["rate_bonus"] + (1 if row["synergy"] else 0) \
        + sum(_tech_weight(a) for a in row["techniques"])


def _eligible_techniques(core: list) -> list:
    """Abilities a class with this core may grant: class-learnable, of a core discipline, with every ability prerequisite
    itself a candidate (a chain is granted whole or not at all)."""
    return sorted(a for a, r in DSC.ABILITIES.items() if r["discipline"] in core and "class" in r["learn"])


def _techniques(rng: random.Random, core: list) -> list:
    pool = _eligible_techniques(core)
    lo, hi = CL["techniques"]
    picked = []
    for a in rng.sample(pool, len(pool)):
        need = [t["ability"] for t in DSC.ABILITIES[a]["prereq"] if "ability" in t]
        add = [x for x in need + [a] if x not in picked]
        if len(picked) + len(add) <= hi:
            picked += add
        if len(picked) >= rng.randint(lo, hi):
            break
    return picked or pool[:1]


def _row(rng: random.Random, primary: str, n: int) -> dict:
    kind = DSC.DISCIPLINES[primary]["kind"]
    others = [d for d in ELIGIBLE if d != primary and DSC.DISCIPLINES[d]["kind"] != kind]
    core = [primary] + rng.sample(others, n - 1)
    non_core = [d for d in ELIGIBLE if d not in core]
    row = {"class_id": "", "name": f"{CL['epithets'][core[1]]} {CL['nouns'][primary]}", "core": core,
           "techniques": _techniques(rng, core), "proficiency": CL["proficiency"], "rate_bonus": CL["rate_bonus"],
           "synergy": {"from": primary, "to": rng.choice(non_core), "min_rank": CL["synergy_min_rank"]}, "budget": 0}
    row["budget"] = budget(row)
    return row


def generate(seed: str, scope: str = "opening", start: int = 1) -> list[dict]:
    """A meaningful, varied offer list: distinct primary disciplines across at least `min_core_kinds` kinds, every row
    inside the budget band. Ids are allocated by code (`CLS-<scope>-<n>`). Deterministic in (seed, scope)."""
    rng = random.Random(f"{seed}:classes:{scope}")
    lo, hi = CL["offer_count"]
    for _ in range(CL["attempts"]):
        n = rng.randint(lo, hi)
        primaries = rng.sample(ELIGIBLE, n)
        rows = [_row(rng, p, rng.randint(*CL["core_size"])) for p in primaries]
        for i, r in enumerate(rows):
            r["class_id"] = f"CLS-{scope}-{start + i}"
        if not validate_catalogue(rows):
            return rows
    raise RuntimeError("class generator found no valid catalogue")


def validate_catalogue(rows: list, existing: list | None = None) -> list:
    """Findings for an offer list (empty: valid). Hard row rules (the projector's), then meaning and variety: the budget
    band, distinct cores, at least `min_core_kinds` primary kinds, unique ids (also against `existing` rows), and that no
    class closes any discipline (owner ruling 9)."""
    f = []
    lo, hi = CL["offer_count"]
    if not existing and not lo <= len(rows) <= hi:
        f.append(f"offer_count:{len(rows)}")
    ids = [r.get("class_id") for r in (existing or []) + rows]
    if len(set(ids)) != len(ids):
        f.append("duplicate_class_id")
    cores = [tuple(sorted(r.get("core") or [])) for r in rows]
    if len(set(cores)) != len(cores):
        f.append("duplicate_core")
    if not existing and len({DSC.DISCIPLINES[r["core"][0]]["kind"] for r in rows if r.get("core")}) < CL["min_core_kinds"]:
        f.append("not_varied")
    blo, bhi = CL["budget_band"]
    for r in rows:
        hard = DSC.check_class_row(r)
        if hard:
            f += [f"{r.get('class_id')}:{x}" for x in hard]
            continue
        if r["budget"] != budget(r):
            f.append(f"{r['class_id']}:budget_stated")
        if not blo <= r["budget"] <= bhi:
            f.append(f"{r['class_id']}:budget_band:{r['budget']}")
        if DSC.closes(r):
            f.append(f"{r['class_id']}:closes")
    return f
