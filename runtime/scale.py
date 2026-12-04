"""Scalability: the world and the campaign grow without the game slowing or thinning (docs/systems/27_scalability.md).

Two concerns live here. First, people: the seed peoples only the starting city, so every other settlement was
empty. `populate` builds, deterministically from the campaign seed and the settlement, the people of a
settlement the first time the player arrives (one per site, by the site's trade, plus a few extras). They are
created by ordinary `create_entity` events, so they are canon from then on and replay exactly. Second, history:
the store keeps compressed checkpoints so opening a campaign replays only the tail (see `store.py`).
"""
from __future__ import annotations

import json
import random
from pathlib import Path

from . import who as WHO
from . import names as NM
from .seed import ROLE_BY_SITE, TICS

ROOT = Path(__file__).resolve().parents[1]
SC = json.loads((ROOT / "rules" / "scale.json").read_text())
ECON = json.loads((ROOT / "rules" / "economy.json").read_text())


def peopled(state: dict, settlement: dict) -> bool:
    sites = {s["id"] for s in settlement.get("sites", [])} | {settlement["id"]}
    # a relative someone mentioned (kin_of) may live there before the town itself has been peopled
    return any(e.get("type") == "npc" and e.get("home_loc") in sites and not e.get("kin_of") for e in state["entities"].values())


def populate(state: dict, settlement: dict, seed, culture_key: str = "harrow") -> list[dict]:
    """New NPC entities for an unpeopled settlement, a pure function of (seed, settlement, existing ids)."""
    if not SC["populate_on_first_visit"] or peopled(state, settlement) or not settlement.get("sites"):
        return []
    rng = random.Random(f"{seed}:populate:{settlement['id']}")
    cult = NM.CULTURES[culture_key] if culture_key in NM.CULTURES else NM.derive_culture(seed, culture_key)
    book = NM.NameBook(cult, f"{seed}:{settlement['id']}")
    lex = NM.sociolect(cult, seed, settlement["name"])
    n = 1 + max([int(k.split("-")[1]) for k in state["entities"] if k.startswith("NPC-")] or [0])
    sites = list(settlement["sites"])
    plan = [(s, ROLE_BY_SITE.get(s["kind"], "local")) for s in sites]
    plan += [(rng.choice(sites), rng.choice(SC["extra_roles"])) for _ in range(SC["extra_people"].get(settlement.get("kind"), 0))]
    out = []
    from .personality import spread
    from .lifecourse import born_day
    from . import calendar as cal
    today = cal.day(state.get("clock", 0))
    for site, role in plan:
        full = book.person(settlement["name"])
        npc = {"id": f"NPC-{n:06d}", "type": "npc", "name": full, "short": full.split()[0], "pronoun": WHO.fixed_pronoun(role, rng.choice(["she", "he", "they"])),
               "tier": "extra", "role": role, "loc": site["id"], "home_loc": site["id"], "status": "alive", "hp": rng.randint(5, 10),
               "routine": {"day": site["id"], "night": site["id"]},
               "voice": {"fingerprint": {"sentence_len": rng.choice(["short", "medium", "long"]), "tic": rng.choice(TICS),
                                         "whitelist": [rng.choice(lex)["term"]] if lex else [], "sociolect_rate": rng.choice([0.0, 0.3, 0.6])}},
               "inventory": {"copper": rng.randint(0, 30)}}
        for item in ECON["role_sells"].get(role, []):
            if item in ECON["stock_goods"]:
                npc["inventory"][item] = rng.randint(*ECON["stock_range"])
        npc["hp_max"] = npc["hp"]
        # their ages are the role's band on the day they are first met, not on the campaign's first day (SIM-11): the same
        # seeded age a day-0 arrival gives, counted back from today (lifecourse derives it from the epoch otherwise)
        npc["born_day"] = today + born_day(npc, seed)
        npc["traits"] = spread(f"{seed}:{settlement['id']}", [*out, npc])[-1]
        out.append(npc)
        n += 1
    # D5 (I4 deferred item 1): a town peopled on first arrival has its married, betrothed, widowed, divorced and
    # uninterested as a seeded town does, drawn on the town's own demography stream (no other draw moves)
    from .seed import households
    house = households(out, f"{seed}:{settlement['id']}", today, cult, settlement["name"])
    for npc in out:
        npc.update(house["fields"].get(npc["id"], {}))
    return out


def newcomer(state: dict, settlement: dict, seed, nid: str, d: int, trade: str | None, site: str | None, culture_key: str,
             folk: list[dict], factions: list[str]) -> dict:
    """One person who comes to a settlement to live (G7): a pure function of (seed, settlement, id, day). They take a
    vacated trade when there is one, and may join a faction of the town."""
    from . import calendar as cal
    from .lifecourse import LC
    from .personality import spread
    cfg = LC["refill"]
    rng = random.Random(f"{seed}:newcomer:{nid}")
    cult = NM.CULTURES[culture_key] if culture_key in NM.CULTURES else NM.derive_culture(seed, culture_key)
    full = NM.NameBook(cult, f"{seed}:newcomer:{nid}").person(settlement["name"])
    lex = NM.sociolect(cult, seed, settlement["name"])
    role = trade or rng.choice(cfg["newcomer_roles"])
    site = site or (rng.choice(settlement["sites"])["id"] if settlement["sites"] else settlement["id"])   # a waypoint has no sites
    years = rng.randint(*cfg["newcomer_age"])
    npc = {"id": nid, "type": "npc", "name": full, "short": full.split()[0], "pronoun": WHO.fixed_pronoun(role, rng.choice(["she", "he", "they"])),
           "tier": "extra", "role": role, "loc": site, "home_loc": site, "status": "alive", "hp": rng.randint(5, 10),
           "routine": {"day": site, "night": site}, "arrived_day": d,
           "born_day": d - years * cal.DAYS_PER_YEAR - rng.randrange(cal.DAYS_PER_YEAR),
           "voice": {"fingerprint": {"sentence_len": rng.choice(["short", "medium", "long"]), "tic": rng.choice(TICS),
                                     "whitelist": [rng.choice(lex)["term"]] if lex else [], "sociolect_rate": rng.choice([0.0, 0.3, 0.6])}},
           "inventory": {"copper": rng.randint(10, 30)}}
    if factions and rng.random() < cfg["newcomer_faction_chance"]:
        npc["faction"] = rng.choice(factions)
    for item in ECON["role_sells"].get(role, []):
        if item in ECON["stock_goods"]:
            npc["inventory"][item] = rng.randint(*ECON["stock_range"])
    npc["hp_max"] = npc["hp"]
    npc["traits"] = spread(f"{seed}:{settlement['id']}", [*folk, npc])[-1]
    return npc
