"""Who perceives an event (shared by affect, memory and knowledge; extended in phase 10).

Perceivers are the event's named actor, target and witnesses, plus every NPC at the event's location when the
event is public or local. Private and secret events are perceived only by named actor, target or witness.
`mentioned` participants are talked about, not present, and perceive nothing.
"""
from __future__ import annotations


def perceivers(state: dict, ev: dict, kinds: tuple = ("npc",)) -> dict[str, str]:
    """{entity id: mode} with mode actor | target | witness | present."""
    out = {}
    for p in ev.get("participants", []):
        if p["role"] in ("actor", "target", "witness"):
            out.setdefault(p["id"], p["role"])
    if ev.get("visibility") in ("public", "local") and ev.get("location_id"):
        for eid, e in state["entities"].items():
            if e.get("type") in kinds and e.get("loc") == ev["location_id"]:
                out.setdefault(eid, "present")
    return {i: m for i, m in out.items() if state["entities"].get(i, {}).get("type") in kinds
            and state["entities"][i].get("status", "alive") == "alive"}
