"""Emergent gameplay: goals that come from the simulation, not from a script (docs/systems/24_emergent_gameplay.md).

Each system already runs on its own: trade empties shelves (phase 19), blows leave people hurt (phase 3),
promises fall due (phase 22), roads take time (phase 19), and talk carries what happened (phase 22). This module
reads those states as *needs* (a seller whose stock ran out, a person who is hurt), lets the NPC ask the PC for
help when asked for work, and turns the player's own agreement into a promise with a deadline and a price.
Delivery pays; failure breaks the promise and becomes talk. No errand is authored: whether one exists, what it
asks for, where it can be fulfilled and what it pays all follow from canon at that moment.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EM = json.loads((ROOT / "rules" / "emergence.json").read_text())
ECON = json.loads((ROOT / "rules" / "economy.json").read_text())
WORK_RE = re.compile(EM["work_words"], re.I)
AGREE_RE = re.compile(EM["agree_words"], re.I)
BRING_RE = re.compile(r"^Bring (\d+) ([a-z_]+) to .+ for (\d+) copper\.$")


SETTLEMENT_KINDS = ("city", "town", "village", "waypoint")


def _town_of(state: dict, loc: str | None) -> str | None:
    """The settlement a place belongs to, by the places' own parent links (no region needed)."""
    seen = set()
    while loc and loc not in seen:
        seen.add(loc)
        e = state["entities"].get(loc, {})
        if e.get("kind") in SETTLEMENT_KINDS:
            return loc
        loc = e.get("parent")
    return None


def _forbidden(state: dict, seller: dict, itype: str, t: int) -> bool:
    """Whether a law in force where the seller stands forbids selling the item (the same test the sale itself makes,
    psychology.decide "sell"), so no errand sends the PC to buy what nobody may sell (XS-12)."""
    from .factions import laws
    town = _town_of(state, seller.get("loc"))
    return any(x["id"] == "banned_goods" and itype in x.get("goods", []) for x in laws(state, town, t))


def _sources(state: dict, itype: str, qty: int, exclude: str, t: int | None = None) -> list[str]:
    """NPCs elsewhere or here who could supply the item now: living, selling it, stocked, and free to sell it by law."""
    t = state.get("clock", 0) if t is None else t
    return sorted(e["id"] for e in state["entities"].values()
                  if e.get("type") == "npc" and e["id"] != exclude and e.get("status", "alive") == "alive"
                  and itype in ECON["role_sells"].get(e.get("role"), []) and e.get("inventory", {}).get(itype, 0) >= qty
                  and not _forbidden(state, e, itype, t))


def _runs_short(state: dict, npc_id: str, item: str, t: int) -> bool:
    """Whether this trade is out of an input it uses just now: a seedless draw per person, input and `input_period_days`
    (it runs short in some stretches and not others), never in the first `input_grace_days`, and not again in a stretch in
    which an errand for it was already given (done, or let go)."""
    day = t // 1440
    if day < EM["input_grace_days"]:
        return False
    period = day // EM["input_period_days"]
    h = int.from_bytes(hashlib.sha256(f"input:{npc_id}:{item}:{period}".encode()).digest()[:4], "big") / 2 ** 32
    if h >= EM["input_chance"]:
        return False
    for i in state.get("open_items", {}).values():
        m = BRING_RE.match(i.get("wording", ""))
        if m and m.group(2) == item and i.get("counterparty") == npc_id and i.get("due_t") is not None \
                and (i["due_t"] // 1440 - EM["due_days"]) // EM["input_period_days"] == period:
            return False
    return True


def need_of(state: dict, npc_id: str, t: int | None = None) -> dict | None:
    """The NPC's most pressing need the PC could meet, from canon: {kind, itype, qty, reward, sources}."""
    from .conditions import hp_cap
    npc = state["entities"].get(npc_id, {})
    if npc.get("type") != "npc" or npc.get("status", "alive") != "alive":
        return None
    inv = npc.get("inventory", {})
    cands = []
    cap = hp_cap(npc)                                     # seeded people carry no hp_max: their open wounds say they are hurt (CBT-02)
    if npc.get("hp") is not None and cap and npc["hp"] < cap and inv.get(EM["remedy_item"], 0) == 0:
        cands.append(("remedy", EM["remedy_item"], EM["remedy_qty"]))
    for g in ECON["role_sells"].get(npc.get("role"), []):
        if g in ECON["stock_goods"] and inv.get(g, 0) == 0:
            cands.append(("supply", g, EM["supply_qty"]))
    t_now = state.get("clock", 0) if t is None else t
    for g in EM["inputs"].get(npc.get("role"), []):         # a trade that runs short of what it uses (not what it sells)
        if inv.get(g, 0) == 0 and _runs_short(state, npc_id, g, t_now):
            cands.append(("supply", g, EM["input_qty"]))
    for kind, itype, qty in cands:
        src = _sources(state, itype, qty, npc_id, t)
        if not src:
            continue                                          # nobody could supply it: not an errand, just hardship
        reward = min(inv.get("copper", 0), round(ECON["prices_copper"].get(itype, 1) * qty * (1 + EM["premium"])))
        if reward >= EM["min_reward"]:
            return {"kind": kind, "itype": itype, "qty": qty, "reward": reward, "sources": src}
    return None


def open_errand(state: dict, pc: str, npc_id: str) -> dict | None:
    for i in state["open_items"].values():
        if i["status"] == "open" and i.get("holder") == pc and i.get("counterparty") == npc_id and BRING_RE.match(i["wording"]):
            return i
    return None


def terms(item: dict) -> tuple[int, str, int]:
    m = BRING_RE.match(item["wording"])
    return int(m.group(1)), m.group(2), int(m.group(3))


def willing(w, npc_id: str) -> bool:
    from . import consequence as CQ
    from . import relationships as REL
    return (REL.stage(w.state, npc_id, w.pc) not in EM["refuse_stages"]
            and CQ.decision_part(w.state, w.region, npc_id, w.pc, w.now) >= EM["min_reputation"])


def offer(w, npc_id: str) -> dict | None:
    """What the NPC asks, if anything, when the PC offers to help."""
    if open_errand(w.state, w.pc, npc_id) or not willing(w, npc_id):
        return None
    n = need_of(w.state, npc_id, w.now)
    if not n:
        return None
    return {"npc": npc_id, "kind": n["kind"], "itype": n["itype"], "qty": n["qty"], "reward": n["reward"],
            "due_days": EM["due_days"], "t": w.now}


def accept(w, npc_id: str, said: str, last_offer: dict | None) -> dict | None:
    """The player's agreement to a standing offer from this NPC, still valid and still needed."""
    if not last_offer or last_offer.get("npc") != npc_id or not AGREE_RE.search(said or ""):
        return None
    if w.now - last_offer["t"] > EM["offer_ttl_minutes"] or open_errand(w.state, w.pc, npc_id):
        return None
    n = need_of(w.state, npc_id, w.now)
    if not n or n["itype"] != last_offer["itype"]:
        return None
    return last_offer


def wording(o: dict, npc_name: str) -> str:
    return EM["wording"].format(qty=o["qty"], item=o["itype"], npc=npc_name, reward=o["reward"])


def hook_fact(state: dict, npc_id: str, name: str) -> tuple[str, str] | None:
    n = need_of(state, npc_id)
    if not n:
        return None
    return n["kind"], EM["hooks"][n["kind"]].format(name=name, item=n["itype"].replace("_", " "))
