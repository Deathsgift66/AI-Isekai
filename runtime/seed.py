"""Campaign seeding from a brief and three anchor answers (Implementation Spec ticket 1.7; Design v3 "Seeding").

Input is a structured brief (see `runtime/tests/fixtures/brief_example.yaml`): tone, genre,
protagonist, themes in and out, the three anchors (who you left behind, what you regret, what you
want here), lines and veils. Output is the *seed commit*: a list of events that validates against
`event.schema.json` and replays through `project.py`, plus the side records (region map, culture,
sociolect, claims with reveal conditions) and a spoiler-free summary.

Generation order follows the design: world rules and forbidden list; calendar start; region map,
culture names and sociolect; the starting city with 6-10 locations; 8-12 NPCs (3 major, each
with secrets, reveal conditions and a voice fingerprint); 2 factions with clocks; 3 threads
(personal, local, regional), one derived from each anchor.

Everything here is code. The design has an Opus pass that fills prose (backstory text, flavour)
on top of these records; that pass is a later ticket and plugs in through `author` events, so the
skeleton below is canon either way.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import random
from pathlib import Path

from . import who as WHO
from . import calendar as cal
from . import names as N
from . import project, region as R
from . import safety as SAFE
from . import security as SEC

REQUIRED = ("tone", "protagonist", "anchors")
ANCHORS = ("left_behind", "regret", "want")
_ECON = json.loads((Path(__file__).resolve().parents[1] / "rules" / "economy.json").read_text())
BRIEF_ITYPES = frozenset(_ECON["currency"]) | frozenset(_ECON["itypes"]) | frozenset(_ECON["stock_goods"]) \
    | (frozenset(_ECON["prices_copper"]) - frozenset(_ECON["services"]))      # goods a brief may start the PC with
DEFAULT_CONFIG = {
    "models": {"resolver_default": "sonnet", "resolver_premium": "opus", "narrator_default": "sonnet",
               "narrator_premium": "opus", "voice_default": "haiku", "voice_premium": "sonnet", "intent": "haiku"},
    "budget": {"chapter_block_max": 3000, "delta_recompile": 400, "recall_per_turn": {"resolver": 2, "voice": 1}},
    "inner_voice": "off", "pace": "normal", "lines": [], "veils": [], "premium_turns_per_month": 0,
}
ROLE_BY_SITE = {"inn": "innkeeper", "market": "stallholder", "gate": "gate warden", "temple": "chapel keeper",
                "forge": "smith", "docks": "ferryman", "guildhall": "guild clerk", "manor": "steward",
                "alley": "fence", "well": "water carrier", "bathhouse": "attendant", "graveyard": "sexton",
                "warehouse": "night watchman", "square": "crier"}
VALUES = ["loyalty", "order", "mercy", "profit", "pride", "faith", "freedom", "family", "knowledge", "safety"]
FEARS = ["being found out", "poverty", "the river rising", "losing standing", "dying unremembered", "the guild assessor"]
TICS = ["counts things", "never says thank you", "ends sentences with questions", "quotes scripture slightly wrong",
        "repeats the last word you said", "calls everyone 'friend'", "speaks of themself in the plural", "trails off"]
SECRET_SHAPES = [
    ("{name} once pawned something that was not theirs to pawn", "guilt", "the PC produces the pawn ticket or asks the fence by name"),
    ("{name} is sending coin to someone in {other}", "tender", "the PC follows them on a Market day or reads the ledger"),
    ("{name} saw who left {site} the night of the theft and has said nothing", "fear", "trust with the PC reaches +2 or they are confronted with the cloak"),
    ("{name} reports to {faction} for a monthly purse", "betrayal", "the faction clock fills or the purse is intercepted"),
    ("{name} is not from here and the accent slips when drunk", "shame", "the PC buys three rounds or speaks of the far coast"),
    ("{name} owes {other2} a debt they cannot pay by the deadline", "debt", "the deadline passes or {other2} calls it in publicly"),
]
FACTION_SHAPES = [("the {craft} Guild", "guild", "keep the charter and the tolls", "a sealed charter is forged and sold"),
                  ("the Wardens of {city}", "watch", "quiet streets and a full gaol", "the gaol fills and the Wardens hang someone to show order"),
                  ("the {temple} Chapter", "faith", "the land under the chapel stays the chapel's", "the chapel sells its land to pay a hidden debt"),
                  ("the River Company", "trade", "every barge pays the Company", "the Company's barges stop and the town goes hungry")]
STAGES = ["open", "lead", "turn", "close"]
DEMO = json.loads((Path(__file__).resolve().parents[1] / "rules" / "demography.json").read_text())
MARITAL = ("single", "engaged", "married", "widowed", "divorced", "uninterested")


class SeedError(ValueError):
    pass


def _validate_brief(brief: dict) -> None:
    missing = [k for k in REQUIRED if k not in brief]
    if missing:
        raise SeedError(f"brief missing {missing}")
    if not isinstance(brief["protagonist"], dict) or "name" not in brief["protagonist"]:
        raise SeedError("brief.protagonist needs a name")
    gaps = [a for a in ANCHORS if not str(brief["anchors"].get(a, "")).strip()]
    if gaps:
        raise SeedError(f"anchor questions unanswered: {gaps}")


def sanitize_brief(brief: dict) -> dict:
    """The brief's free text is bound for the system prompt: clean it and cap it (tone 200 chars; lines, themes
    and veils at most 20 items of 40 chars between them; anchors 300 chars)."""
    caps = SEC.SR["brief_caps"]
    b = dict(brief)
    b["tone"] = SEC.clean_field(brief.get("tone", ""), caps["tone"])
    b["lines"] = SEC.clean_items(brief.get("lines", []))
    b["themes_out"] = SEC.clean_items(brief.get("themes_out", []), caps["items"] - len(b["lines"]))
    b["veils"] = SEC.clean_items(brief.get("veils", []))
    b["world_rules"] = SEC.clean_rules(brief.get("world_rules", []), caps["brief_world_rules"])
    pro = brief.get("protagonist")
    if isinstance(pro, dict):
        b["protagonist"] = {**pro, "name": SEC.clean_field(pro.get("name", ""), caps["pc_name"]) or "Traveller",
                            "background": SEC.clean_field(pro.get("background", ""), caps["pc_background"])}
    b["anchors"] = {k: (SEC.clean_field(v, caps["anchor"]) if k in ANCHORS else v) for k, v in brief["anchors"].items()}
    if "title" in brief:
        b["title"] = SEC.clean_field(brief["title"], caps["title"]) or "Untitled campaign"
    if "inventory" in brief:                              # known item types only, whole counts within a cap
        inv = brief["inventory"] if isinstance(brief["inventory"], dict) else {}
        b["inventory"] = {k: min(v, caps["inventory_qty"]) for k, v in inv.items()
                          if k in BRIEF_ITYPES and isinstance(v, int) and not isinstance(v, bool) and v > 0}
    return b


def seed_campaign(brief: dict, seed: str | int, recorded_at: str | None = None) -> dict:
    _validate_brief(brief)
    brief = sanitize_brief(brief)
    rng = random.Random(f"{seed}:seed")
    recorded_at = recorded_at or dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    rv = project.rules_version()
    start_t = int(brief.get("start_t", 480))
    culture_key = brief.get("culture", "harrow")
    cult = N.CULTURES[culture_key] if culture_key in N.CULTURES else N.derive_culture(seed, culture_key)
    book = N.NameBook(cult, seed)

    # 1. world rules and forbidden list
    rules = [f"Tone: {brief['tone']}.", "Magic is rare, costly and mostly rumor.",
             "Nobody here has heard of other worlds; saying so openly gets you watched."] + list(brief.get("world_rules", []))
    forbidden = sorted({*brief.get("themes_out", []), *brief.get("lines", [])})
    veils = sorted(set(brief.get("veils", [])))

    # 2. calendar start
    start = {"t": start_t, "date": cal.fmt(start_t), "weather": cal.weather(seed, cal.day(start_t))}

    # 3. region, names, sociolect
    reg = R.generate(seed, cult, book)
    city = R.starting_city(reg)
    lex = N.sociolect(cult, seed, city["name"])

    # ids and the event list; every entity is created through the projector so the commit is replayable
    state = [project.empty_state()]
    events: list[dict] = []
    counters = {"NPC": 1, "PC": 1, "FAC": 1, "THR": 1, "CLM": 1, "SCH": 1}

    def nid(prefix):
        i = counters[prefix]
        counters[prefix] += 1
        return f"{prefix}-{i:06d}"

    def ev(kind, payload, participants=(), vis="local", summary="", salience=1, dur=0, loc=None, changes=()):
        seq = len(events)
        e = {"id": f"EVT-{seq:06d}", "seq": seq, "turn": 0, "t_start": start_t, "t_end": start_t + dur, "kind": kind,
             "participants": [{"id": i, "role": r} for i, r in participants], "changes": list(changes),
             "salience": salience, "visibility": vis, "summary": (summary or kind)[:160], "rules_version": rv, "semantics": project.SEMANTICS,
             "recorded_at": recorded_at, "payload": payload}
        if loc:
            e["location_id"] = loc
        state[0] = project.apply(state[0], e)
        events.append(e)
        return e

    def create(entity, vis="public", summary=""):
        ev("create_entity", {"entity": entity}, vis=vis, summary=summary or f"{entity['name']} exists")
        return entity["id"]

    # 4. locations: settlements and sites, with defaults elided (Design v3 "Default elision")
    for s in reg["settlements"]:
        create({"id": s["id"], "type": "loc", "name": s["name"], "kind": s["kind"], "parent": s["parent"],
                "terrain": s["terrain"], "population": s["population"], "gossip_rate": s["gossip_rate"], "status": "active"})
        for x in s["sites"]:
            create({"id": x["id"], "type": "loc", "name": x["name"], "kind": x["kind"], "parent": x["parent"],
                    "tags": x["tags"], "hours": x["hours"], "access": x["access"], "status": "active"})
    sites = {x["kind"]: x for x in city["sites"]}
    inn = sites.get("inn") or city["sites"][0]

    # 5. the PC
    pro = brief["protagonist"]
    pc_id = create({"id": nid("PC"), "type": "pc", "name": pro["name"], "pronoun": pro.get("pronoun", "they"),
                    "loc": inn["id"], "hp": 10, "hp_max": 10, "status": "alive",
                    "inventory": dict(brief.get("inventory", {"copper": 20})),
                    "origin": {"background": pro.get("background", ""), "anchors": {a: brief["anchors"][a] for a in ANCHORS}},
                    "goals": [brief["anchors"]["want"]], "pinned": []}, vis="private", summary=f"{pro['name']} arrives")

    # 6. factions with clocks (2)
    shapes = rng.sample(FACTION_SHAPES, 2)
    factions = []
    for shape_name, kind, goal, fill_effect in shapes:
        temple = sites.get("temple", {}).get("name", "Chapel").removeprefix("Chapel of ").removeprefix("the ")
        name = shape_name.format(craft=rng.choice(["Smiths'", "Weavers'", "Coopers'", "Chandlers'"]), city=city["name"], temple=temple)
        home = sites.get({"guild": "guildhall", "watch": "gate", "faith": "temple", "trade": "docks"}[kind], inn)
        fid = create({"id": nid("FAC"), "type": "faction", "name": name, "kind": kind, "home_loc": home["id"], "goal": goal,
                      "clock": {"segments": 6, "filled": rng.randint(0, 2), "on_fill": fill_effect}, "status": "active"})
        factions.append({"id": fid, "name": name, "kind": kind, "home": home["id"], "on_fill": fill_effect})
    # the first clock tick of each faction is scheduled off-screen; the scheduler (M5) fires it
    days = cal.MIN_PER_DAY
    for f in factions:
        due = start_t + days * rng.randint(3, 9)
        ev("schedule", {"id": nid("SCH"), "due_t": due, "effects": [{"faction": f["id"], "clock": 1, "cause": "time"}],
                        "interruptible": True, "visibility": "secret"}, vis="secret", summary=f"{f['name']} clock advances")

    # 7. NPCs: one per city site with a role, 3 major with secrets
    n_npcs = max(8, min(12, len(city["sites"]) + rng.randint(2, 4)))
    npcs, claims = [], []
    site_cycle = city["sites"] * 3
    other_settlements = [s for s in reg["settlements"] if s["id"] != city["id"]]
    for i in range(n_npcs):
        site = site_cycle[i]
        role = ROLE_BY_SITE.get(site["kind"], "local")
        if i >= len(city["sites"]):
            role = rng.choice(["porter", "widow", "apprentice", "drover", "beggar", "scribe", "fiddler", "midwife"])
        full = book.person(city["name"])
        tier = "major" if i < 3 else ("named" if i < 8 else "extra")
        npc = {"id": nid("NPC"), "type": "npc", "name": full, "short": full.split()[0], "pronoun": WHO.fixed_pronoun(role, rng.choice(["she", "he", "they"])),
               "tier": tier, "role": role, "loc": site["id"], "home_loc": site["id"], "status": "alive", "hp": rng.randint(5, 10),
               "routine": {"day": site["id"], "night": inn["id"] if rng.random() < 0.3 else site["id"]},
               "voice": {"fingerprint": {"sentence_len": rng.choice(["short", "medium", "long"]), "tic": rng.choice(TICS),
                                         "whitelist": [rng.choice(lex)["term"]], "sociolect_rate": rng.choice([0.0, 0.3, 0.6])}},
               "faction": factions[i % 2]["id"] if rng.random() < 0.5 else None, "inventory": {"copper": rng.randint(0, 30)}}
        if tier == "major":
            vals = rng.sample(VALUES, 3)
            npc["psychology"] = {"values": vals, "contradiction": f"says {vals[0]} first, acts on {vals[2]}",
                                 "shows_emotion": rng.choice(["never in public", "only to family", "to anyone, loudly"]),
                                 "fears": rng.sample(FEARS, 2), "plan": "", "slant": rng.choice(["neutral", "suspicious", "hopeful", "bitter"])}
            npc["secrets"] = []
            for shape, kind, reveal in rng.sample(SECRET_SHAPES, rng.randint(1, 3)):
                other = rng.choice(other_settlements)["name"] if other_settlements else city["name"]
                stmt = shape.format(name=npc["short"], other=other, site=rng.choice(city["sites"])["name"],
                                    faction=rng.choice(factions)["name"], other2=rng.choice(npcs)["short"] if npcs else "the guild")
                cid = nid("CLM")
                claims.append({"id": cid, "statement": stmt, "truth": "true", "sensitivity": "secret", "about": npc["id"],
                               "kind": kind, "reveal": {"condition": reveal.format(other2=other), "kind": "trigger"}, "derived_from": None})
                npc["secrets"].append({"claim_id": cid, "reveal": reveal.format(other2=other)})
        if npc["faction"] is None:
            del npc["faction"]
        econ = __import__("json").loads((Path(__file__).resolve().parents[1] / "rules" / "economy.json").read_text())
        later = random.Random(f"{seed}:wares:{npc['id']}")    # goods added since: their own stream, so no later draw moves
        for item in econ["role_sells"].get(role, []):
            if item in econ["stock_goods"]:
                npc["inventory"][item] = (rng if item in econ["stock_goods_first_stream"] else later).randint(*econ["stock_range"])
        from .personality import signature, spread
        npc["traits"] = spread(seed, [*npcs, npc])[-1]
        npc["signature"] = signature(npc, seed)
        npcs.append(npc)
    # ties between townsfolk (phase 15): kin, friends and rivals, each a pair of relate events citing the
    # first party's creation event as their reason ("they go back years"). The pairs are drawn before anyone is
    # created, so the households below can respect them; the main stream's draws are the same as ever.
    from .relationships import RL as _RL
    kinds = sorted(_RL["seed_ties"]["kinds"])
    tied, ties = set(), []
    for npc in npcs:
        if npc["id"] in tied or len(npcs) < 2:
            continue
        other = rng.choice([n for n in npcs if n["id"] != npc["id"]])
        kind = rng.choice(kinds)
        ties.append((npc, other, kind))
        tied |= {npc["id"], other["id"]}
    # D5: who is married, engaged, widowed, parted, single or not minded to marry, on a stream of its own
    house = households(npcs, seed, cal.day(start_t), cult, city["name"], [(a["id"], b["id"], k) for a, b, k in ties])
    for npc in npcs:
        npc.update(house["fields"].get(npc["id"], {}))
        create(npc, vis="local" if npc["tier"] != "extra" else "public")
    created = {e["payload"]["entity"]["id"]: state[0]["events"][e["seq"]]["code"] for e in events if e["kind"] == "create_entity"}
    for npc, other, kind in ties:
        for a, b in ((npc, other), (other, npc)):
            for axis, d in _RL["seed_ties"]["kinds"][kind].items():
                ev("relate", {"a": a["id"], "b": b["id"], "axis": axis, "delta": d, "reason_code": created[a["id"]]},
                   participants=[(a["id"], "actor"), (b["id"], "target")], vis="secret", summary=f"{kind} ties")
    for a, b, status in house["couples"]:               # spouses and the betrothed are fond of each other (D5)
        for x, y in ((a, b), (b, a)):
            for axis, d in DEMO["ties"][status].items():
                ev("relate", {"a": x, "b": y, "axis": axis, "delta": d, "reason_code": created[x]},
                   participants=[(x, "actor"), (y, "target")], vis="secret", summary=f"{status} ties")
    for c in claims:      # claims are canon records; holding one needs a route (the learn events below)
        ev("claim", {"id": c["id"], "statement": c["statement"][:400], "truth": c["truth"], "sensitivity": c["sensitivity"],
                     "about": c["about"], "kind": c["kind"], "reveal": c["reveal"]}, vis="secret", summary="a claim exists")
    for npc in npcs[:3]:  # the holder of a secret knows it: a belief with a direct route
        for sec in npc["secrets"]:
            ev("learn", {"entity": npc["id"], "claim_id": sec["claim_id"], "route": "witnessed"},
               participants=[(npc["id"], "actor")], vis="secret", summary=f"{npc['short']} carries a secret", loc=npc["loc"])

    # 8. threads: personal (want), local (regret), regional (left_behind)
    a = brief["anchors"]
    major = npcs[:3]
    far = rng.choice(other_settlements) if other_settlements else city
    threads = [
        {"id": nid("THR"), "type": "thread", "name": "What I want here", "scope": "personal", "anchor": "want", "stage": "open",
         "stakes": a["want"], "participants": [pc_id, major[0]["id"]], "heat": 2, "visibility": "private", "clock": 0,
         "plants": [{"wording": a["want"], "planted_t": start_t, "payoff": "a scene where it is offered and costs something"}]},
        {"id": nid("THR"), "type": "thread", "name": f"The matter of {major[1]['short']}", "scope": "local", "anchor": "regret", "stage": "open",
         "stakes": f"{major[1]['short']} is living out a version of the player's regret: {a['regret']}",
         "participants": [major[1]["id"], major[2]["id"]], "deadline_t": start_t + days * rng.randint(7, 12), "heat": 3,
         "visibility": "local", "clock": 0,
         "plants": [{"wording": a["regret"], "planted_t": start_t, "payoff": f"{major[1]['short']} gets the chance the player did not"}]},
        {"id": nid("THR"), "type": "thread", "name": f"Word from {far['name']}", "scope": "regional", "anchor": "left_behind", "stage": "open",
         "stakes": f"someone in {far['name']} answers to the description of what was left behind: {a['left_behind']}",
         "participants": [factions[0]["id"], factions[1]["id"]], "heat": 1, "visibility": "public", "clock": 0,
         "plants": [{"wording": a["left_behind"], "planted_t": start_t, "payoff": "a letter, a face in a crowd, or a rumor with the wrong name"}]},
    ]
    for t in threads:
        create(t, vis=t["visibility"] if t["visibility"] != "private" else "private")

    # 9. the well-off and those paid to guard them (owner direction 2026-11-22, rules/theft.json `retinues`): a merchant with
    # a bodyguard or two where the town trades, a noble with house guards where it has a manor. Last, on a stream of their
    # own, so every earlier draw, name and id is unchanged. Guards keep their charge's place and hours (`guards`).
    from .personality import signature as _sig, spread as _spread
    from .theft import TH as _TH
    r2 = random.Random(f"{seed}:retinues")
    retinues = []
    for spec in _TH["retinues"]:
        site = next((sites[k] for k in spec["sites"] if k in sites), None)
        if site is None:
            continue
        night = next((sites[k] for k in spec["night_sites"] if k in sites), site)
        lo, hi = spec["copper"]
        head = {"id": nid("NPC"), "type": "npc", "name": (full := book.person(city["name"])), "short": full.split()[0],
                "pronoun": WHO.fixed_pronoun(spec["role"], r2.choice(["she", "he", "they"])), "tier": "named", "role": spec["role"], "loc": site["id"],
                "home_loc": night["id"], "status": "alive", "hp": r2.randint(6, 10), "routine": {"day": site["id"], "night": night["id"]},
                "voice": {"fingerprint": {"sentence_len": r2.choice(["short", "medium", "long"]), "tic": r2.choice(TICS),
                                          "whitelist": [r2.choice(lex)["term"]], "sociolect_rate": r2.choice([0.0, 0.3, 0.6])}},
                "inventory": {"copper": r2.randint(lo, hi)}}
        econ = __import__("json").loads((Path(__file__).resolve().parents[1] / "rules" / "economy.json").read_text())
        later = random.Random(f"{seed}:wares:{head['id']}")       # goods added since: their own stream, so the guards and the next retinue never move
        for item in econ["role_sells"].get(spec["role"], []):        # the merchant's wares, on the same stream
            if item in econ["stock_goods"]:
                head["inventory"][item] = (r2 if item in econ["retinue_wares_first_stream"] else later).randint(*econ["stock_range"])
        party = [head]
        for _ in range(r2.randint(*spec["guards"])):
            g_name = book.person(city["name"])
            party.append({"id": nid("NPC"), "type": "npc", "name": g_name, "short": g_name.split()[0], "pronoun": WHO.fixed_pronoun(spec["guard_role"], r2.choice(["she", "he", "they"])),
                          "tier": "extra", "role": spec["guard_role"], "guards": head["id"], "loc": site["id"], "home_loc": night["id"],
                          "status": "alive", "hp": r2.randint(9, 12), "routine": dict(head["routine"]),
                          "voice": {"fingerprint": {"sentence_len": "short", "tic": r2.choice(TICS), "whitelist": [r2.choice(lex)["term"]],
                                                    "sociolect_rate": 0.0}},
                          "inventory": {"copper": r2.randint(1, 6)}})
        retinues.append(party)
    if retinues:                                         # their own households (D5), on their own stream: nobody earlier moves
        flat = [n for party in retinues for n in party]
        h2 = households(flat, seed, cal.day(start_t), cult, city["name"], [])     # the same ages every other system reads
        for n in flat:
            n.update(h2["fields"].get(n["id"], {}))
            n["traits"] = _spread(seed, [*npcs, n])[-1]
            n["signature"] = _sig(n, seed)
            npcs.append(n)
            create(n, vis="local")

    result = {"seed": str(seed), "rules_version": rv, "brief": brief, "start": start,
              "world": {"rules": rules, "forbidden": forbidden, "veils": veils, "culture": culture_key, "sociolect": lex},
              "region": reg, "claims": claims, "factions": factions, "threads": threads, "npcs": npcs, "pc_id": pc_id,
              "events": events, "name_collisions": book.collisions, "state": state[0]}
    result["summary"] = summary(result)
    return result


def _row(a: int) -> dict:
    return next(r for r in DEMO["status_by_age"] if a <= r["max"])


def _pick(row: dict, x: float, allowed=MARITAL) -> str:
    """The status a uniform draw `x` lands on in an age row's shares, among `allowed` (renormalised)."""
    tot = sum(row[k] for k in allowed)
    for k in allowed:
        x -= row[k] / tot
        if x < 0:
            return k
    return allowed[-1]


def households(npcs: list[dict], seed, day: int, culture, city: str, ties=()) -> dict:
    """D5: the marital make-up of a freshly seeded town, a pure function of the seed on its own stream
    (`{seed}:demography`), so no draw of the main seed stream moves.

    Each adult draws a status from rules/demography.json by age (some roles fix it: a widow is widowed). Married and
    engaged people are then paired among themselves, nearest in age within `max_age_gap`, never kin or rivals of the
    seed ties; one left without a match takes a compatible single, else draws again among the unpaired statuses.
    Returns the fields each person is created with, the couples (a, b, status) and every adult's status:
    * married: `partner` both ways and the `wed_day` they married (in the past);
    * engaged: the elder holds a `court` agenda at stage `engaged`, courting since months ago, with a `wed_day` ahead;
    * widowed / divorced: `former_partner` {name, end: death | parted, day}, a history, not a person in the world;
    * uninterested: `disposition` "uninterested" (no courtship, given or returned)."""
    from .lifecourse import DPY, age as _age, born_day
    rng = random.Random(f"{seed}:demography")
    pr = DEMO["pairing"]
    ages = {n["id"]: _age(n, seed, day) for n in npcs}
    by = {n["id"]: n for n in npcs}
    status, forced = {}, set()
    for n in npcs:
        if ages[n["id"]] < max(DEMO["adult_age"], SAFE.ROMANCE_FLOOR):    # phase 49: no partner, past or present, under 18
            continue
        x = rng.random()                                  # always drawn, so a fixed role never shifts the stream
        fixed = DEMO["role_status"].get(n.get("role") or "")
        status[n["id"]] = fixed or _pick(_row(ages[n["id"]]), x)
        if fixed:
            forced.add(n["id"])
    barred = {frozenset((a, b)) for a, b, kind in ties if kind in ("kin", "rival")}

    def fits(a, b):
        return a != b and abs(ages[a] - ages[b]) <= pr["max_age_gap"] and frozenset((a, b)) not in barred

    couples = []
    for want in ("married", "engaged"):
        pool = sorted((k for k, s in status.items() if s == want), key=lambda k: (ages[k], k))
        while pool:
            a = pool.pop(0)
            cands = [b for b in pool if fits(a, b)]
            if cands:
                b = min(cands, key=lambda b: (abs(ages[a] - ages[b]), b))
                pool.remove(b)
            else:
                singles = [b for b in sorted(status) if status[b] == "single" and b not in forced and fits(a, b)]
                if not singles:
                    status[a] = _pick(_row(ages[a]), rng.random(), ("single", "widowed", "divorced", "uninterested"))
                    continue
                b = min(singles, key=lambda b: (abs(ages[a] - ages[b]), b))
                status[b] = want
            couples.append((a, b, want))
    book = N.NameBook(culture, f"{seed}:demography")
    book.names[city] = {n["name"] for n in npcs}          # a remembered spouse never shares a living neighbour's name
    fields: dict[str, dict] = {}
    for a, b, want in couples:
        if want == "married":
            young = a if ages[a] <= ages[b] else b
            wed = min(day - 30, born_day(by[young], seed) + max(SAFE.ROMANCE_FLOOR, rng.randint(*pr["wed_at_age"])) * DPY + rng.randrange(DPY))
            fields[a] = {"partner": b, "wed_day": wed}
            fields[b] = {"partner": a, "wed_day": wed}
        else:
            elder, other = (a, b) if (ages[a], a) >= (ages[b], b) else (b, a)
            fields[elder] = {"agenda": {"kind": "court", "target": other, "since": day - rng.randint(*pr["engaged_courted_days"]),
                                        "stage": "engaged", "wed_day": day + rng.randint(*pr["engaged_wed_in_days"])}}
    for k in sorted(status):
        s = status[k]
        if s in ("widowed", "divorced"):
            lo, hi = DEMO["former"]["widowed_years_ago" if s == "widowed" else "divorced_years_ago"]
            adult_from = born_day(by[k], seed) + DEMO["adult_age"] * DPY
            when = max(adult_from, day - rng.randint(lo, hi) * DPY - rng.randrange(DPY))
            full = book.person(city)
            name = f"{full.split()[0]} {by[k]['name'].split()[-1]}" if s == "widowed" else full
            fields[k] = {"former_partner": {"name": name, "end": "death" if s == "widowed" else "parted", "day": min(when, day - 1)}}
        elif s == "uninterested":
            fields[k] = {"disposition": "uninterested"}
    return {"fields": fields, "couples": couples, "status": status}


def summary(res: dict) -> str:
    """Spoiler-free: no secrets, no reveal conditions, no clock effects, no plants."""
    reg, city = res["region"], R.starting_city(res["region"])
    lines = [f"# {res['brief'].get('title', 'Untitled campaign')}", "", f"Seed `{res['seed']}`. {res['start']['date']}; "
             f"{res['start']['weather']['state']}, {res['start']['weather']['temp_c']} C.", "",
             f"**Region:** {reg['name']}, {len(reg['settlements'])} settlements joined by {len(reg['routes'])} routes.",
             f"**Starting city:** {city['name']} ({city['terrain']}, pop. {city['population']}) with {len(city['sites'])} places: "
             + ", ".join(x["name"] for x in city["sites"]) + ".", "", "**People you may meet:**"]
    for n in res["npcs"]:
        if n["tier"] != "extra":
            lines.append(f"- {n['name']}, {n['role']} ({n['pronoun']}); {n['voice']['fingerprint']['tic']}")
    lines += ["", "**Powers in town:** " + "; ".join(f"{f['name']} ({f['kind']})" for f in res["factions"]), "",
              "**Threads:** " + "; ".join(f"{t['name']} ({t['scope']})" for t in res["threads"]), "",
              "**Local speech:** " + ", ".join(f"*{w['term']}* ({w['meaning']})" for w in res["world"]["sociolect"][:6]), "",
              "**Rules:** " + " ".join(res["world"]["rules"]),
              ("**Never:** " + ", ".join(res["world"]["forbidden"])) if res["world"]["forbidden"] else ""]
    return "\n".join(lines).rstrip() + "\n"


def _front_matter(rec: dict, body: str = "") -> str:
    import yaml  # optional dependency, only for record files
    return "---\n" + yaml.safe_dump(rec, sort_keys=True, allow_unicode=True) + "---\n" + body


def write_campaign(res: dict, root: Path) -> None:
    """Lay out the Implementation Spec section 0 tree: campaign/, world/, entities/, threads/,
    knowledge/, events/CH-001/. Nothing in `.cache/` is written; index.py (M2) rebuilds it."""
    root = Path(root)
    for d in ("campaign", "world", "entities", "threads", "knowledge", "events/CH-001", "scenes/CH-001"):
        (root / d).mkdir(parents=True, exist_ok=True)
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    cfg["lines"], cfg["veils"] = list(res["world"]["forbidden"]), list(res["world"]["veils"])
    (root / "campaign" / "config.json").write_text(json.dumps(cfg, indent=1) + "\n")
    (root / "campaign" / "manifest.json").write_text(json.dumps(
        {"seed": res["seed"], "rules_version": res["rules_version"], "events": len(res["events"]), "chapter": 1,
         "head_seq": res["events"][-1]["seq"], "pc": res["pc_id"], "start_t": res["start"]["t"]}, indent=1) + "\n")
    b = res["brief"]
    (root / "campaign" / "brief.md").write_text(
        f"# Brief\n\n{b['tone']}\n\n" + "".join(f"**{k.replace('_', ' ')}:** {v}\n\n" for k, v in b["anchors"].items()))
    (root / "campaign" / "summary.md").write_text(res["summary"])
    (root / "world" / "region.md").write_text(R.to_markdown(res["region"]))
    (root / "world" / "region.json").write_text(project.canonical_json(res["region"]) + "\n")
    (root / "world" / "rules.md").write_text("# World rules\n\n" + "".join(f"- {r}\n" for r in res["world"]["rules"])
                                             + "\n# Forbidden\n\n" + "".join(f"- {r}\n" for r in res["world"]["forbidden"]))
    (root / "world" / "sociolect.json").write_text(json.dumps(res["world"]["sociolect"], indent=1) + "\n")
    for eid, ent in res["state"]["entities"].items():
        folder = "threads" if ent["type"] == "thread" else "entities"
        (root / folder / f"{eid}.md").write_text(_front_matter(ent, f"# {ent['name']}\n"))
    (root / "knowledge" / "claims.json").write_text(json.dumps(res["claims"], indent=1) + "\n")
    for e in res["events"]:
        (root / "events" / "CH-001" / f"{e['id']}.json").write_text(project.canonical_json(e) + "\n")


def load_brief(path: Path) -> dict:
    text = Path(path).read_text()
    if str(path).endswith(".json"):
        return json.loads(text)
    import yaml
    return yaml.safe_load(text)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Seed a campaign from a brief.")
    ap.add_argument("brief", type=Path)
    ap.add_argument("--seed", default="0")
    ap.add_argument("--out", type=Path, help="campaign root to write; omit to print the summary only")
    args = ap.parse_args(argv)
    res = seed_campaign(load_brief(args.brief), args.seed)
    if args.out:
        write_campaign(res, args.out)
    print(res["summary"])
    if res["name_collisions"]:
        print(f"name collisions flagged: {len(res['name_collisions'])}")


if __name__ == "__main__":  # pragma: no cover
    main()
