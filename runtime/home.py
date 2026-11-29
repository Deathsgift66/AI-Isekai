"""A home of one's own: a rented room, a stash, keepsakes that matter (docs/systems/36_home.md).

The PC can rent a room from an innkeeper for the week, paying through the economy (phase 19); rent falls due and,
unpaid past a grace period, the tenancy lapses and the landlord tells people. The room holds a stash, a real
container entity: what is stored there is not carried, and it can be burgled while the PC is away. A burglary is a
small mystery (phase 34) with a fixed thief and a witness; solving it brings the item back. Every PC starts with one
keepsake from the life they left; people may notice it and ask.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HM = json.loads((ROOT / "rules" / "home.json").read_text())
STORE_RE = re.compile(HM["store_words"], re.I)
RETRIEVE_RE = re.compile(HM["retrieve_words"], re.I)
RENT_RE = re.compile(HM["rent_words"], re.I)


def home(state: dict, pc: str) -> dict | None:
    return state["entities"][pc].get("home")


def stash_id(state: dict, pc: str) -> str | None:
    return next((k for k, e in sorted(state["entities"].items()) if e.get("type") == "item" and e.get("stash_of") == pc), None)


def keepsakes(state: dict, pc: str) -> list[str]:
    """The PC's keepsakes, including those that came down to them from the PC before (phase 41), while they hold them."""
    from .lifecourse import lineage
    line = lineage(state, pc)
    inv = state["entities"][pc].get("inventory", {})
    return sorted(k for k, e in state["entities"].items() if e.get("type") == "item" and e.get("keepsake")
                  and (e.get("owner") == pc or (e.get("owner") in line and inv.get(k))))


def is_home_here(state: dict, pc: str) -> bool:
    h = home(state, pc)
    return bool(h and h["status"] == "rented" and state["entities"][pc]["loc"] == h["loc"])


def keepsake_events(state: dict, pc: str, seed, recorded_at: str) -> list[dict]:
    """At creation: one keepsake from the life the PC left (create the item, then it enters their pack)."""
    import random

    from . import project
    rng = random.Random(f"{seed}:keepsake")
    desc = rng.choice(HM["keepsakes"])
    n = 1 + max([int(k.split("-")[1]) for k in state["entities"] if k.startswith("ITM-")] or [0])
    iid = f"ITM-{n:06d}"
    t, seq, out, st = state["clock"], state["seq"], [], state

    def add(kind, payload, changes=(), parts=()):
        nonlocal st, seq
        seq += 1
        e = {"id": f"EVT-{seq:06d}", "seq": seq, "turn": 0, "t_start": t, "t_end": t, "kind": kind,
             "participants": [{"id": i, "role": r} for i, r in parts],
             "changes": [dict(zip(("entity", "path", "op", "before", "after"), c)) for c in changes], "visibility": "private",
             **project.stamp(), "recorded_at": recorded_at, "summary": "a keepsake", "salience": 1, "payload": payload}
        st = project.apply(st, e)
        out.append(e)
    add("create_entity", {"entity": {"id": iid, "type": "item", "name": desc, "keepsake": True, "owner": pc}})
    have = st["entities"][pc].get("inventory", {}).get(iid)
    add("keepsake", {"entity": pc, "item": iid}, changes=[(pc, f"inventory.{iid}", "inc", have, (have or 0) + 1)], parts=[(pc, "actor")])
    return out


def what(key: str) -> dict:
    """Transfer payload field for a key: item entities by id, goods by type."""
    return {"item": key} if key.startswith("ITM-") else {"itype": key}


def item_in_text(state: dict, pc: str, text: str, holder: str) -> str | None:
    """An item the PC names (a good, or a keepsake by 'keepsake' or a word of its name) that `holder` has."""
    from .intent import goods
    low = text.lower()
    inv = state["entities"][holder].get("inventory", {})
    for iid in keepsakes(state, pc):
        words = [w for w in re.findall(r"[a-z]{4,}", state["entities"][iid]["name"].lower()) if w not in ("with", "that", "will")]
        if inv.get(iid) and ("keepsake" in low or any(w in low for w in words)):
            return iid
    g, _ = goods(low)
    return g if g and inv.get(g) else None
