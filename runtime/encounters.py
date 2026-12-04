"""Surprise scenes on the road (owner direction 2026-11-22; rules/encounters.json). A journey to another town made in one move
may be stopped on the road into that town by a scene drawn from the seed, the turn and the route: bandits who demand a toll,
a merchant stranded by a broken cart, a hurt traveller, a peddler, pilgrims, or wolves. The people are created as real
NPCs at the town's own place (its outskirts), so everything the game already does with people applies: talk, trade, help,
pay, fight, flee. Wolves are resolved at once, by the difficulty and whether the PC carries fire. The chance and the
kinds of scene follow the difficulty chosen at the start. Pure: returns the events and the beat; `mechanics._move` uses them."""
from __future__ import annotations

import json
import random
from pathlib import Path

from . import who as WHO

EN = json.loads((Path(__file__).resolve().parents[1] / "rules" / "encounters.json").read_text())


def _lvl(w) -> str:
    lvl = getattr(w, "level", None)
    return lvl if lvl in EN["chance"] else "unset"


def draw(w, origin: str, town: str) -> str | None:
    """The kind of scene that stops this journey, or None. Deterministic: the seed, the turn and the route."""
    rng = random.Random(f"{w.seed}:encounter:{w.turn}:{origin}:{town}")
    lvl = _lvl(w)
    if rng.random() >= EN["chance"][lvl]:
        return None
    terrain = (w.ent(town) or {}).get("terrain")
    kinds = [(k, s["weight"]) for k, s in sorted(EN["kinds"].items())
             if lvl in s["levels"] and (not s.get("terrain") or terrain in s["terrain"])]
    if not kinds:
        return None
    total = sum(wt for _k, wt in kinds)
    x = rng.random() * total
    for k, wt in kinds:
        x -= wt
        if x < 0:
            return k
    return kinds[-1][0]


def _person(w, rng, ids, role: str, spec: dict, town: str, at: int) -> dict:
    from . import names as NM
    from .personality import signature, spread
    nid = ids()
    key = getattr(w, "culture", None) or "harrow"
    cult = NM.CULTURES[key] if key in NM.CULTURES else NM.derive_culture(w.seed, key)
    name = NM.NameBook(cult, f"{w.seed}:encounter:{nid}").person((w.ent(town) or {}).get("name", "road")).split()[0]   # the world's own names
    n = {"id": nid, "type": "npc", "name": name, "short": name, "pronoun": WHO.fixed_pronoun(role, rng.choice(["she", "he", "they"])), "tier": "extra",
         "role": role, "loc": town, "home_loc": town, "status": "alive", "hp": rng.randint(*spec["hp"]),
         "routine": {"day": town, "night": town}, "met_on_road": at,
         "voice": {"fingerprint": {"sentence_len": rng.choice(["short", "medium"]), "tic": "", "whitelist": [], "sociolect_rate": 0.0}},
         "inventory": {"copper": rng.randint(*spec["copper"])}}
    if spec.get("wares"):
        econ = json.loads((Path(__file__).resolve().parents[1] / "rules" / "economy.json").read_text())
        for item in EN["wares"].get(role, []):
            n["inventory"][item] = rng.randint(*econ["stock_range"])
    n["traits"] = spread(w.seed, [n])[-1]
    n["signature"] = signature(n, w.seed)
    return n


def scene(w, kind: str, origin: str, town: str, minutes: int) -> tuple[list[dict], str]:
    """(events, the beat's fact) for a scene of `kind` met on the road into `town`, the PC arriving there `minutes` from now."""
    from . import effects as FX
    spec = EN["kinds"][kind]
    rng = random.Random(f"{w.seed}:encounter-people:{w.turn}:{origin}:{town}")
    at = w.now + minutes
    town_name = (w.ent(town) or {}).get("name", "the town")
    nxt = [1 + max([int(k.split("-")[1]) for k in w.state["entities"] if k.startswith("NPC-")] or [0])]

    def ids():
        nxt[0] += 1
        return f"NPC-{nxt[0] - 1:06d}"
    events: list[dict] = []
    if kind == "wolves":
        inv = w.ent(w.pc).get("inventory") or {}
        bite = spec["bite"][_lvl(w)]
        if (inv.get(spec["fire_good"]) or 0) > 0:
            return events, spec["fact_fire"].format(town=town_name)
        e = FX.road_bite(w.state, w.pc, bite, "a wolf's bite", town, "wolves on the road")   # the road's wolves wound, they do not kill
        if e is None:
            return events, spec["fact_safe"].format(town=town_name)
        events.append(e | {"_engine": "encounter"})
        return events, spec["fact_bite"].format(town=town_name)
    p = spec["people"]
    party = [_person(w, rng, ids, p["role"], p, town, at) for _ in range(rng.randint(*p["count"]))]
    for n in party:
        events.append(FX.met_on_road(w.state, n, f"met on the road: {n['role']}") | {"_engine": "encounter"})
    fact = spec["fact"].format(town=town_name, n=len(party), demand=demand(w) if kind == "bandits" else "")
    if spec.get("cart"):
        from . import things as T
        nid = 1 + max([int(k.split("-")[1]) for k in w.state["entities"] if k.startswith("ITM-")] or [0])
        c = T.CLASSES["cart"]
        cart = {"id": f"ITM-{nid:06d}", "type": "item", "name": "a merchant's cart", "kind": "fixture", "class": "cart", "loc": town,
                "condition": "damaged", "parts": {pt: s["count"] for pt, s in sorted(c["parts"].items())}, "value": c["value"],
                "owner": party[0]["id"]}
        events.append(FX.met_on_road(w.state, cart, "a cart broken down on the road") | {"_engine": "encounter"})
    return events, fact


def moves_on_at(npc: dict) -> int | None:
    """When someone met on the road goes on their way (rules/encounters.json `linger_minutes` by role); None for anyone else.
    Without it every journey's travellers, pilgrims and bandits stayed at the town's edge for ever (soak run 2026-11-22:
    48 people at one spot after 5,700 turns)."""
    at = npc.get("met_on_road")
    if at is None:
        return None
    return int(at) + int(EN["linger_minutes"].get(npc.get("role") or "", EN["linger_minutes"]["default"]))


def demand(w) -> int:
    """What bandits ask: a share of the purse the PC is carrying, never more than the most, at least 1."""
    b = EN["kinds"]["bandits"]
    coin = (w.ent(w.pc).get("inventory") or {}).get("copper", 0) or 0
    return max(1, min(b["demand_most"], int(coin * b["demand_share"])))
