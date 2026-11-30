"""Lasting conditions: injuries that heal over days, can be treated, and may scar (docs/systems/32_conditions.md).

Any damage, to the PC or anyone else, becomes a condition with a severity, a body site and a recovery time. While
active, a wound makes the skills that site serves harder (an audited roll modifier citing the condition's atom);
when its time comes it heals, the hit points it cost come back, and a grave wound leaves a permanent scar. A
healer can tend a wound, halving what remains. Every step is a validated `condition` event, so a limp acquired in
month one is still there, and still explained, in month six.
"""
from __future__ import annotations

import json
from pathlib import Path

CD = json.loads((Path(__file__).resolve().parents[1] / "rules" / "conditions.json").read_text())
SEVERITIES = {s["name"]: s for s in CD["severity"]}


def region(site: str) -> str:
    return site.split()[-1]


def severity_for(amount: int, hp_after: int | None, hp_max: int | None) -> dict | None:
    best = None
    for s in CD["severity"]:
        if amount >= s["min_amount"]:
            best = s
    if best and hp_max and hp_after is not None and hp_after / hp_max < CD["grave_if_hp_ratio_below"]:
        best = SEVERITIES["grave wound"]
    return best


def from_damage(state: dict, ev: dict, seed, flags=None) -> dict | None:
    """The condition a damage event leaves: (entity, cid, condition dict). A PC's people may step the severity (phase 47,
    peoples.shift_severity: what dealt it and the PC's traits); the condition then names the traits that did."""
    from .world import _rand
    p = ev["payload"]
    e = state["entities"].get(p["entity"], {})
    hp_max = e.get("hp_max") or ((e.get("hp") or 0) + p["amount"])
    sev = severity_for(p["amount"], e.get("hp"), hp_max)
    if not sev:
        return None
    from . import peoples as PEOP
    sev, shifted = PEOP.shift_severity(state, ev, sev, flags)
    sites = CD["sites"]
    site = sites[int(_rand(seed, "wound_site", ev["seq"]) * len(sites)) % len(sites)]
    from .progression import rank_of
    days = sev["days"] * max(0.4, 1 - CD["endure_rank_days_factor"] * rank_of(e, "endure"))   # hardened bodies mend faster
    return {"entity": p["entity"], "cid": f"c{ev['seq']}",
            "condition": {"kind": sev["name"], "site": site, "status": "active", "since": ev["t_start"],
                          "heals_t": ev["t_start"] + int(days * 1440), "amount": p["amount"], "treated": False,
                          **({"shifted": shifted} if shifted else {})}}


def active(entity: dict) -> dict[str, dict]:
    return {k: c for k, c in (entity.get("conditions") or {}).items() if c.get("status") in ("active", "scar")}


def skill_mod(state: dict, eid: str, skill: str) -> tuple[int, str | None, str]:
    """Roll modifier from conditions for a skill: (value, source condition id, short label)."""
    total, src, why = 0, None, ""
    for cid, c in sorted(active(state["entities"].get(eid, {})).items()):
        r = region(c["site"])
        if c["status"] == "scar":
            eff = CD["scar_effects"].get(r)
        elif c["kind"] == "bruise" and not CD["bruise_has_effect"]:
            eff = None
        else:
            eff = CD["site_effects"].get(r)
        if eff and skill in eff["skills"]:
            m = eff["mod"] + (CD["grave_extra_mod"] if c["kind"] == "grave wound" and c["status"] == "active" else 0)
            if m < total:
                total, src, why = m, cid, f"{c['kind'] if c['status'] == 'active' else 'scar'} ({c['site']})"
    return max(-2, total), src, why


def hp_cap(entity: dict) -> int | None:
    """The hit points a person has when whole: `hp_max` where canon records it, else what they have now plus what their
    open wounds cost (the fallback `from_damage` and the heal step use). Seeded townsfolk carry no `hp_max`, so this is
    how a hurt one reads as hurt (CBT-02)."""
    if entity.get("hp") is None:
        return entity.get("hp_max")
    return entity.get("hp_max") or entity["hp"] + sum(c.get("amount", 0) for c in (entity.get("conditions") or {}).values()
                                                     if c.get("status") == "active")


def due(state: dict, t1: int) -> list[tuple[str, str, dict]]:
    """Conditions whose healing time has come. Only the living heal: a wound on the dead stays as it was (SIM-10, CBT-01)."""
    out = []
    for eid, e in sorted(state["entities"].items()):
        if e.get("status", "alive") != "alive":
            continue
        for cid, c in sorted((e.get("conditions") or {}).items()):
            if c.get("status") == "active" and c["heals_t"] <= t1:
                out.append((eid, cid, c))
    return out


def treated(c: dict, now: int) -> dict | None:
    if c.get("status") != "active" or c.get("treated"):
        return None
    left = max(0, c["heals_t"] - now)
    return dict(c, heals_t=now + int(left * CD["treated_factor"]), treated=True)


def rested(c: dict, now: int) -> dict | None:
    """Rest and gentle practice shorten what remains, once a day."""
    if c.get("status") != "active" or c.get("rested_day") == now // 1440:
        return None
    left = max(0, c["heals_t"] - now)
    return dict(c, heals_t=now + int(left * CD["rest_factor"]), rested_day=now // 1440)


def describe(entity: dict, now: int, second_person: bool = True) -> list[str]:
    out = []
    for cid, c in sorted(active(entity).items()):
        if c["status"] == "scar":
            out.append(f"{'You have' if second_person else 'Has'} {CD['scars'].get(region(c['site']), 'a scar')}")
        else:
            days = max(0, -(-(c["heals_t"] - now) // 1440))
            out.append(f"{'Your' if second_person else 'A'} {c['site']}: {c['kind']}{', tended' if c.get('treated') else ''}"
                       f" (about {days} day{'s' if days != 1 else ''} to heal)")
    return out
