"""Adaptability: people change because of what happens to them (docs/systems/18_adaptability.md).

Experience is a projection: every event updates per-NPC counters (robbed, hurt by the PC, gifts received,
promises the PC kept or broke, help received). When a counter pattern is met, the turn engine emits an `adapt`
event that sets a habit (or nudges a trait by one step, at most once a month per trait), citing the event that
tipped it. Habits change behavior through the systems that already decide it: harder to rob, avoids the
player, wants coin up front, takes the player at their word, comes to rely on the player's help. Habits fade
when nothing reinforces them. Change is slow, explained and bounded.
"""
from __future__ import annotations

import json
from pathlib import Path

AD = json.loads((Path(__file__).resolve().parents[1] / "rules" / "adaptation.json").read_text())


def _bump(state, npc, key, seq, t):
    x = state.setdefault("experience", {}).setdefault(npc, {})
    c = x.setdefault(key, {"n": 0, "last_seq": None, "last_t": None})
    c["n"] += 1
    c["last_seq"], c["last_t"] = seq, t


def update(state: dict, ev: dict) -> None:
    """Called by project.apply after each event."""
    k, p = ev["kind"], ev.get("payload", {})
    ents = state["entities"]
    actor = next((x["id"] for x in ev.get("participants", []) if x["role"] == "actor"), None)
    pcs = [i for i, e in ents.items() if e.get("type") == "pc"]
    pc = next((i for i in pcs if ents[i].get("status", "alive") == "alive"), pcs[0] if pcs else None)   # the living PC (an heir)
    npc = lambda i: ents.get(i, {}).get("type") == "npc"  # noqa: E731
    from .project import EXPERIENCE_SEMANTICS
    fixed = ev.get("semantics", 0) >= EXPERIENCE_SEMANTICS     # events recorded before the fix replay as they were played
    if k == "transfer":
        frm, to = p.get("from"), p.get("to")
        if npc(frm) and actor != frm and ev.get("visibility") != "private":
            _bump(state, frm, "robbed", ev["seq"], ev["t_start"])
        paid = fixed and bool(p.get("for"))                       # a payment for goods or a service is not a gift
        if npc(to) and frm == pc and ev.get("visibility") != "private" and not paid:
            _bump(state, to, "gifts_from_pc", ev["seq"], ev["t_start"])
    elif k == "damage" and npc(p.get("entity")) and actor == pc:
        _bump(state, p["entity"], "hurt_by_pc", ev["seq"], ev["t_start"])
    elif k in ("fulfil", "break_promise"):
        item = state["open_items"].get(p.get("item_id"), {})
        if item.get("holder") == pc and npc(item.get("counterparty")):
            _bump(state, item["counterparty"], "pc_kept_promise" if k == "fulfil" else "pc_broke_promise", ev["seq"], ev["t_start"])
    elif k == "relate" and p.get("axis") == "affection" and p.get("delta", 0) > 0 and p.get("b") == pc and npc(p.get("a")):
        from .project import find_atom
        codes = [p.get("reason_code", "")] + (list(ev.get("causes") or []) if fixed else [])   # the action's roll is its cause
        for code in codes:
            a = find_atom(state, code)
            cause = state["events"][a["event_seq"]] if a and a["event_seq"] < len(state["events"]) else None
            if cause and cause["kind"] == "roll" and cause.get("summary", "").startswith("labor"):
                _bump(state, p["a"], "helped_by_pc", ev["seq"], ev["t_start"])
                break


def has(npc: dict, habit: str) -> bool:
    return bool(npc.get("habits", {}).get(habit))


def proposals(state: dict, now: int) -> list[dict]:
    """Habits to adopt or let fade, and trait nudges, as proposed `adapt` events (mechanics.ev shape)."""
    from . import mechanics as M
    out = []
    for npc_id, exp in sorted(state.get("experience", {}).items()):
        npc = state["entities"].get(npc_id)
        if not npc or npc.get("status", "alive") != "alive":
            continue
        habits = npc.get("habits", {})
        for name, rule in AD["habits"].items():
            met = all(exp.get(k, {}).get("n", 0) >= v for k, v in rule["when"].items())
            last = max((exp.get(k, {}).get("last_t") or 0) for k in rule["when"])
            cause = max((exp.get(k, {}).get("last_seq") or -1) for k in rule["when"])
            if met and not habits.get(name) and now - last < rule["fade_days"] * 1440:
                out.append(M.ev("adapt", {"entity": npc_id, "habit": name, "on": True},
                                changes=[(npc_id, f"habits.{name}", "set", None, {"since": now, "cause_seq": cause})],
                                participants=[(npc_id, "actor")], summary=f"{npc['name']} {rule['says']}", visibility="private", salience=2)
                           | {"_cause_seq": cause})
            elif habits.get(name) and now - last >= rule["fade_days"] * 1440:
                out.append(M.ev("adapt", {"entity": npc_id, "habit": name, "on": False},
                                changes=[(npc_id, f"habits.{name}", "set", habits[name], None)],
                                participants=[(npc_id, "actor")], summary=f"{npc['name']} lets an old habit go", visibility="private"))
        traits = npc.get("traits")
        if not traits:
            continue
        for t, rule in AD["traits"].items():
            base = npc.get("trait_base", {}).get(t)            # the seeded value, recorded when the trait first shifted
            if base is not None and traits[t] != base:
                shifted = npc.get("trait_shifts", {}).get(t) or 0
                fresh = max([shifted] + [exp.get(k, {}).get("last_t") or 0 for k in rule["when"]])
                if now - fresh >= AD["trait_revert_days"] * 1440:    # nothing reinforced it: one step back toward the baseline
                    new = traits[t] + (1 if base > traits[t] else -1)
                    out.append(M.ev("adapt", {"entity": npc_id, "trait": t, "on": False},
                                    changes=[(npc_id, f"traits.{t}", "set", traits[t], new), (npc_id, f"trait_shifts.{t}", "set", npc.get("trait_shifts", {}).get(t), now)],
                                    participants=[(npc_id, "actor")], summary=f"{npc['name']} has eased back toward their old ways", visibility="private", salience=1))
                    continue
            if not any(exp.get(k, {}).get("n", 0) >= v for k, v in rule["when"].items()):
                continue
            shifted = npc.get("trait_shifts", {}).get(t)
            if shifted is not None and now - shifted < AD["trait_cooldown_days"] * 1440:
                continue
            new = max(-2, min(2, traits[t] + rule["delta"]))
            if new == traits[t] or (shifted is not None and exp_total(exp, rule) <= npc.get("trait_basis", {}).get(t, 0)):
                continue
            cause = max((exp.get(k, {}).get("last_seq") or -1) for k in rule["when"])
            out.append(M.ev("adapt", {"entity": npc_id, "trait": t, "on": True},
                            changes=[(npc_id, f"traits.{t}", "set", traits[t], new),
                                     (npc_id, f"trait_shifts.{t}", "set", shifted, now),
                                     *([(npc_id, f"trait_base.{t}", "set", None, traits[t])] if npc.get("trait_base", {}).get(t) is None else []),
                                     (npc_id, f"trait_basis.{t}", "set", npc.get("trait_basis", {}).get(t), exp_total(exp, rule))],
                            participants=[(npc_id, "actor")], summary=f"{npc['name']} has grown more {t}", visibility="private", salience=2)
                       | {"_cause_seq": cause})
    return out


def exp_total(exp: dict, rule: dict) -> int:
    return sum(exp.get(k, {}).get("n", 0) for k in rule["when"])
