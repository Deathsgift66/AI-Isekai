"""Place profiles: what a place is like, derived and never stored (WLD5-01..06, 10, 12, 13, 15, 16, 17, 18, 20).

Canon holds a place's name, kind, tags, terrain and population, and little else. This module derives the rest at read
time as a pure function of `(seed, place id)` and the region, with its own stream `random.Random(f"{seed}:place:{id}")`.
Nothing here is written to an entity, nothing draws from `region.generate`, and replay never reads it, so existing
campaigns get profiles retroactively and the golden replay guards are untouched. The catalogues in `rules/place.json`
are frozen per catalogue version (see its note).

* `profile()`: landscape (water, walls, materials, wealth, condition), two stable features, signature sense and the
  footfall of the place by part of day.
* `today()`: weekday, season, festival, market day and footfall now.
* `card_lines()`: the compact lines that join the scene context.
* `ambient_lines()`: offline background colour for any front end (no model call).
* `scheduled()`: the role timetable the off-screen routine follows.
* `street_line()`: what a settlement's lanes show when nobody is in reach.
* `refine_refs()`: age, standing and distinguishing looks for the reference sheet.
"""
from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path

from . import calendar as cal
from . import region as R

ROOT = Path(__file__).resolve().parents[1]
PLC = json.loads((ROOT / "rules" / "place.json").read_text())
SETTLEMENTS = ("city", "town", "village", "waypoint")
SENSES = ["sound", "smell", "touch", "sight"]


def _stream(seed, place_id: str) -> random.Random:
    """The place's own stream. Draw order in this module is append-only: never reorder draws."""
    return random.Random(f"{seed}:place:{place_id}")


def _h(*parts) -> float:
    return int.from_bytes(hashlib.sha256(":".join(map(str, parts)).encode()).digest()[:4], "big") / 2**32


def _weighted(rng: random.Random, weights: dict) -> str:
    keys = sorted(k for k, w in weights.items() if w > 0)
    total = sum(weights[k] for k in keys)
    pick = rng.random() * total
    for k in keys:
        if pick < weights[k]:
            return k
        pick -= weights[k]
    return keys[-1]


def _find(region: dict, place_id: str) -> tuple[dict, dict]:
    sett = R.settlement_of(region, place_id)
    loc = sett if sett["id"] == place_id else next(x for x in sett["sites"] if x["id"] == place_id)
    return loc, sett


def known(region: dict, place_id: str) -> bool:
    """Whether the place belongs to the region's map (a house the PC bought, for one, does not)."""
    try:
        R.settlement_of(region, place_id)
        return True
    except KeyError:
        return False


# ---------- landscape and profile ----------

def _draw_root(seed, region: dict, sett: dict) -> dict:
    """Landscape and the settlement's own features: one fixed sequence of draws on the settlement's stream."""
    rng = _stream(seed, sett["id"])
    terr = PLC["terrain"][sett["terrain"]]
    kinds = {x["kind"] for x in sett["sites"]}
    river_named = any(x["name"].endswith("River Gate") for x in sett["sites"]) or sett["name"].startswith("Ford of")
    weights = dict(terr["water"])
    if "docks" in kinds or river_named:
        weights["none"] = 0
    primary = _weighted(rng, weights)
    estuary = rng.random() < 0.3
    walled = rng.random() < PLC["walls_chance"][sett["kind"]]
    wealth = _weighted(rng, dict(zip(PLC["wealth"]["levels"], PLC["wealth"]["weights"][sett["kind"]])))
    condition = _weighted(rng, dict(zip(PLC["condition"]["levels"], PLC["condition"]["weights"])))
    material = rng.choice(terr["materials"])
    scenery = rng.choice(terr["scenery"])
    feats = rng.sample(PLC["settlement_features"][sett["terrain"]], 2)
    water = [] if primary == "none" else [primary]
    if primary == "coast" and estuary:
        water.append("river")
    if river_named and "river" not in water:
        water.append("river")
    return {"water": water, "walls": walled or "gate" in kinds, "wealth": wealth, "condition": condition, "material": material,
            "scenery": scenery, "features": feats}


def size_word(pop: int) -> str:
    return next(w for hi, w in PLC["size_words"] if pop <= hi)


def landscape_for(seed, region: dict, place_id: str) -> dict:
    """What the narrator may be held to: the water this settlement has, and the world's place names (not claims)."""
    if not known(region, place_id):
        return {}
    _, sett = _find(region, place_id)
    land = _draw_root(seed, region, sett)
    names = sorted({x["name"] for x in R.locations(region) if x.get("name")} | {region.get("name", "")})
    return {"water": land["water"], "walls": land["walls"], "names": names}


def profile(seed, region: dict, place_id: str) -> dict:
    loc, sett = _find(region, place_id)
    root = loc["id"] == sett["id"]
    land = _draw_root(seed, region, sett)
    if root:
        feats = land["features"]
    else:
        pool = PLC["site_features"].get(loc["kind"], PLC["site_features"]["default"])
        if isinstance(pool, dict):                                   # docks differ by the water they stand on
            pool = pool[(land["water"] or ["river"])[0]]
        feats = _stream(seed, loc["id"]).sample(pool, min(2, len(pool)))
    sig = PLC["signature_sense"].get("root:" + sett["terrain"] if root else loc["kind"], "sight")
    foot = {part: footfall(loc, sett, part) for part in PLC["timetable"]["parts"]}
    return {"id": loc["id"], "name": loc["name"], "kind": loc["kind"], "root": root, "settlement": sett["name"], "settlement_kind": sett["kind"],
            "terrain": sett["terrain"], "population": sett["population"], "landscape": land, "features": feats, "signature_sense": sig,
            "footfall": foot}


# ---------- footfall and today ----------

def footfall(loc: dict, sett: dict, part: str, *, market_day: bool = False, festival: bool = False, weather: str = "clear") -> int:
    """0..4 (empty..packed) from the size of the settlement, the kind of place, the hour, the weekday, a festival and the weather."""
    ff = PLC["footfall"]
    root = loc["id"] == sett["id"]
    if root:
        score = ff["root_base"][sett["kind"]]
    else:
        score = ff["site_base"].get(loc["kind"], 1) + ff["size_bonus"][sett["kind"]]
    score += ff["part_delta"][part]
    if not root and loc["kind"] in ff["night_kinds"] and part in ("evening", "night", "deep night"):
        score += ff["night_bonus"]
    if market_day and (root or set(loc.get("tags", [])) & set(ff["market_day_tags"])):
        score += ff["market_day_bonus"]
    if festival and (root or loc["kind"] in ("market", "square", "temple")):
        score += ff["festival_bonus"]
    if weather in ff["bad_weather"]:
        score += ff["bad_weather_delta"]
    return max(0, min(len(ff["levels"]) - 1, round(score)))


def festival_on(seed, sett: dict, t: int) -> dict | None:
    d = cal.date(t)
    for f in PLC["festivals"]:
        if f["month"] == d["month_name"] and f["dom"] == d["dom"]:
            return f
    rng = random.Random(f"{seed}:place:{sett['id']}:fair")
    fair = rng.randrange(cal.DAYS_PER_YEAR)
    if cal.day(t) % cal.DAYS_PER_YEAR == fair:
        lf = PLC["local_fair"]
        return {"name": rng.choice(lf["names"]), "text": lf["text"]}
    return None


def open_air(region: dict, place_id: str) -> bool:
    """Whether the place is out in the weather (a street, square, market, gate, quay, graveyard, a settlement's own lanes)
    and not under a roof (ENV-04). A place outside the map, such as a house the PC bought, is indoors."""
    if not known(region, place_id):
        return False
    loc, _ = _find(region, place_id)
    return loc["kind"] in PLC["open_air_kinds"]


def unlit(region: dict, place_id: str) -> bool:
    """Dark at night: open to the night sky, or an indoor kind nobody lights (ENV-03). A lit inn is not dark."""
    if not known(region, place_id):
        return False
    loc, _ = _find(region, place_id)
    return loc["kind"] in PLC["open_air_kinds"] or loc["kind"] in PLC["indoor"]["dark_kinds"]


def crowded(seed, region: dict, place_id: str, t: int, weather_state: str = "clear") -> bool:
    """The place is as busy as the card says 'busy' or 'packed': the one crowd the rules and the prose share (ENV-03)."""
    if not known(region, place_id):
        return False
    return today(seed, region, place_id, t, weather_state)["footfall"] >= PLC["crowd_level"]


def local_temp(seed, region: dict, place_id: str, weather: dict) -> int:
    """The day's temperature adjusted for the settlement's terrain and height; indoors it is mild, little moved by the
    weather outside (ENV-04). The sky state stays the global one."""
    if not known(region, place_id):
        return weather["temp_c"]
    _, sett = _find(region, place_id)
    out = weather["temp_c"] + PLC["terrain"][sett["terrain"]]["temp_offset"]
    if open_air(region, place_id):
        return out
    cfg = PLC["indoor"]
    return round(cfg["temp_c"] + (out - cfg["temp_c"]) * cfg["blend"])


def today(seed, region: dict, place_id: str, t: int, weather_state: str = "clear") -> dict:
    loc, sett = _find(region, place_id)
    d = cal.date(t)
    market = d["weekday"] == PLC["market_weekday"]
    fest = festival_on(seed, sett, t)
    root = loc["id"] == sett["id"]
    lvl = footfall(loc, sett, d["part"], market_day=market, festival=bool(fest), weather=weather_state)
    ff = PLC["footfall"]
    return {"weekday": d["weekday"], "dom": d["dom"], "month": d["month_name"], "season": d["season"], "market_day": market, "festival": fest,
            "footfall": lvl, "footfall_text": ff["describe"]["root" if root else "site"][lvl],
            "note": PLC["season_notes"][sett["terrain"]][d["season"]]}


def today_line(seed, region: dict, place_id: str, t: int, weather_state: str = "clear") -> str:
    x = today(seed, region, place_id, t, weather_state)
    bits = [f"{x['weekday']}, {x['dom']} {x['month']} ({x['season']})"]
    if x["market_day"]:
        bits.append("market day")
    if x["festival"]:
        bits.append(f"{x['festival']['name']}: {x['festival']['text']}")
    bits.append(f"people here: {x['footfall_text']}")
    return "Today: " + "; ".join(bits) + f". Around town: {x['note']}."


# ---------- the card ----------

def place_line(seed, region: dict, place_id: str) -> str:
    p = profile(seed, region, place_id)
    land = p["landscape"]
    water = PLC["water_phrase"][(land["water"] or ["none"])[0]] + (", and a river meets it" if len(land["water"]) > 1 else "")
    base = (f"{p['terrain']} {p['settlement_kind']} of {size_word(p['population'])}, {land['condition']} buildings of {land['material']}, "
            f"{land['wealth']} by the look of it" + (", walled" if land["walls"] else ""))
    if p["root"]:
        return f"Place: {p['name']} is a {base}; {water}; {land['scenery']}. Known by {p['features'][0]} and {p['features'][1]}."
    return f"Place: {p['name']}: {'; '.join(p['features'])}. ({p['settlement']} is a {base}.)"


def card_lines(seed, region: dict, state: dict, place_id: str, t: int, weather_state: str, pc: str | None = None) -> list[str]:
    if not known(region, place_id):
        return []
    out = [place_line(seed, region, place_id), today_line(seed, region, place_id, t, weather_state)]
    if pc:
        v = visible_pc(state, pc)
        if v:
            out.append(v)
    return out


def fixtures(seed, region: dict, state: dict, place_id: str) -> list[str]:
    """What the place has that anyone in it can use or point at: its profile features and the details the narrator has
    pinned (a well, a cellar, a back door). One list for the narrator's card, the referee's truth card and /inspect, so
    an object the story introduced and an object the player names are judged against the same facts (ENV-02). An
    atmospheric detail is a fixture to see and name, never an item to take."""
    from . import continuity as CT
    out: list[str] = []
    if known(region, place_id):
        out += list(profile(seed, region, place_id)["features"])
    out += [f"{k}: {v}" for k, v in sorted(CT.details(state, place_id).items())]
    return out + discovered(state, place_id)


def discovered(state: dict, place_id: str) -> list[str]:
    """What play has added to the place (batch AG3): the features a player character has found here (a hiding spot, a
    cache, a way through), and things someone built or mended here that stay where they were made. Hidden things are
    listed only once someone playing knows them; a built thing is there for anyone to see."""
    from .effects import known_features
    pcs = sorted(e["id"] for e in state["entities"].values() if e.get("type") == "pc" and e.get("status", "alive") == "alive")
    seen, out = set(), []
    for pc in pcs:
        for cid, c in known_features(state, pc, place_id):
            if cid not in seen:
                seen.add(cid)
                out.append(c["statement"].split(": ", 1)[-1])
    out += [f"{e['name']}, " + ("your own work" if e["made_by"] in pcs else f"made by {state['entities'].get(e['made_by'], {}).get('name', 'someone')}") for e in
            sorted((x for x in state["entities"].values() if x.get("type") == "item" and x.get("loc") == place_id and x.get("made_by")),
                   key=lambda x: x["id"])]
    from . import things as T                        # things a deed has changed (creative compiler M1): there for anyone to see
    out += [d for d in (T.describe(state, e) for e in T.at(state, place_id)) if d]
    return out


def fixture_line(seed, region: dict, state: dict, place_id: str) -> str:
    fx = fixtures(seed, region, state, place_id)
    return ("Fixtures: " + "; ".join(fx) + ". (to see and use where they make sense; none of them is something you can carry off)") if fx else ""


def fixture_gap(seed, region: dict, state: dict, place_id: str, text: str) -> str | None:
    """A reason the attempt cannot work when the player names a fixture (well, cellar, roof, ladder ...) the place does
    not have: neither listed on its card or pinned by the story, nor ordinary for this kind of place (ENV-02). None when
    nothing is named, the place is off the map, or every named fixture is there."""
    import re
    if not known(region, place_id):
        return None
    low = text.lower()
    named = [n for n in PLC["fixture_nouns"] if re.search(rf"\b(?:the|a|an|that|this)\s+(?:[a-z]+\s+)?{n}s?\b", low)]
    if not named:
        return None
    loc, _ = _find(region, place_id)
    ordinary = set(PLC["ordinary_fixtures"].get("settlement" if loc["kind"] in SETTLEMENTS else loc["kind"], []))
    have = " ".join(fixtures(seed, region, state, place_id)).lower()
    for n in named:
        if n not in ordinary and not re.search(rf"\b{n}s?\b", have):
            return f"there is no {n} here"
    return None


# ---------- ambient (offline) ----------

def ambient_lines(seed, region: dict, state: dict, place_id: str, t: int, weather_state: str = "clear") -> list[str]:
    """Up to two background lines, deterministic for (seed, place, day, part): signature sense first. No model call."""
    from . import consistency as CON
    if not known(region, place_id):
        return []
    loc, sett = _find(region, place_id)
    p = profile(seed, region, place_id)
    ent = state["entities"].get(place_id, {}) | {"id": place_id, "kind": loc["kind"], "hours": loc.get("hours", "always")}
    d = cal.date(t)
    if p["root"]:
        pool = PLC["ambient_root"][sett["terrain"]]
    elif not CON.open_now(ent, t):
        pool = PLC["ambient_closed"]
    else:
        pool = PLC["ambient"].get(loc["kind"], PLC["ambient"]["default"])
        if "sound" not in pool:                                       # docks: by the water they stand on
            pool = pool[(p["landscape"]["water"] or ["river"])[0]]
    order = [p["signature_sense"]] + sorted((s for s in pool if s != p["signature_sense"]), key=lambda s: _h(seed, place_id, cal.day(t), d["part"], s))
    n = 1 if p["footfall"][d["part"]] == 0 and not p["root"] else 2
    return [pool[s] for s in order if s in pool][:n]


def pick_sense(profile_: dict, weather_state: str, part: str, used: list[str], silent_scenes: int = 0) -> str:
    """The sense hint: relevant to the place, the weather and the hour; rotation by recent use is the tie-breaker (WLD5-20)."""
    cfg = PLC["sense"]
    rel = {s: 0 for s in SENSES}
    rel[profile_["signature_sense"]] += cfg["signature_bonus"]
    for s in cfg["weather"].get(weather_state, []):
        rel[s] += 1
    for s in cfg["part"].get(part, []):
        rel[s] += 1
    count = {s: used.count(s) for s in SENSES}
    count["sight"] += silent_scenes                                    # sight has no word list: a scene using none of the others leans on it
    low = min(count.values())
    fresh = [s for s in SENSES if count[s] <= low + cfg["overuse_slack"]]
    return min(fresh, key=lambda s: (-rel[s], count[s], SENSES.index(s)))


# ---------- the roles' timetable (WLD5-17) ----------

BEDBOUND = ("bedridden", "dying")


def bedbound(npc: dict) -> bool:
    """Too ill to be up: the bedridden and the dying keep to their bed (lifecourse L1). They neither walk the timetable
    nor keep a stall."""
    return (npc.get("illness") or {}).get("stage") in BEDBOUND


def scheduled(npc: dict, t: int, region: dict, state: dict, hold: str | None = None, law: bool = True) -> str | None:
    """Where an NPC's day takes them at `t`: the routine's day and night places, shaped by the role's timetable.
    At work, at the inn in the evening, resting off-shift (off the street if their post stays open), at the market on
    market day. Falls back to the plain routine when the settlement lacks the place. Nobody walks off from the player
    mid-scene: with `hold` (the player's place) the timetable's departures wait until the player has moved on."""
    from . import autonomy as AU
    base = AU.routine_loc(npc, t)
    r = npc.get("routine")
    tt = PLC["timetable"]
    if not r or not tt["enabled"] or not base:
        return base
    if bedbound(npc):
        return base                                              # the sickbed (lifecourse pins it as the routine) is no timetable (SIM-01)
    shaped = _shaped(npc, t, region, state, base, r)
    if law:                                                      # D6: a curfew sends the law-abiding indoors (watch.py)
        from .watch import curfew_place
        shaped = curfew_place(npc, t, region, state, shaped)
    if hold and npc.get("loc") == hold and shaped not in (base, hold):
        return base                                              # a departure waits; staying where the timetable put them is no departure
    return shaped


def _shaped(npc: dict, t: int, region: dict, state: dict, base: str, r: dict) -> str:
    from . import consistency as CON
    tt = PLC["timetable"]
    d = cal.date(t)
    part = d["part"]
    slots = tt["roles"].get(npc.get("role") or "", tt["default"])
    slot = slots.get(part, "post")
    post = r.get("day") or base
    try:
        sett = R.settlement_of(region, post)
    except KeyError:
        return base
    sites = {x["kind"]: x["id"] for x in reversed(sett["sites"])}
    if base != post:                                             # the routine itself sends them elsewhere at this hour: that stands
        return base
    if d["weekday"] == PLC["market_weekday"] and npc.get("role") in tt["market_day_roles"] and part in ("morning", "midday", "afternoon") \
            and "market" in sites and _h("mkt", npc["id"], d["day"]) < tt["market_chance"]:
        return sites["market"]
    if slot == "post":
        return post
    if slot == "inn":
        if "inn" in sites and sites["inn"] != post and _h("inn", npc["id"], d["day"]) < tt["inn_chance"]:
            return sites["inn"]
        return post
    # rest: a night place of their own if the routine has one; else home is above the shop if the post shuts, else out in the lanes
    night = r.get("night")
    if night and night != post:
        return night
    site = state["entities"].get(post)
    if site and site.get("kind") not in SETTLEMENTS and CON.open_now(site, t):
        return sett["id"]
    return post


# ---------- the street (WLD5-03) ----------

def street_line(state: dict, region: dict, loc: dict, t: int) -> str | None:
    """For a settlement's own lanes: named roles at work in sight or earshot, instead of 'nobody of note'. None for a
    site, or a settlement with no residents."""
    from . import consistency as CON
    if loc.get("kind") not in SETTLEMENTS:
        return None
    try:
        sett = R.settlement_of(region, loc["id"])
    except KeyError:
        return None
    site_ids = {x["id"] for x in sett["sites"]}
    residents = [e for e in state["entities"].values() if e.get("type") == "npc" and e.get("status", "alive") == "alive"
                 and (e.get("home_loc") in site_ids or e.get("home_loc") == sett["id"])]
    cfg = PLC["street"]
    seen: dict[str, str] = {}
    if residents:
        for e in sorted(residents, key=lambda e: e["id"]):
            site = state["entities"].get(e.get("loc"))
            if e.get("loc") in site_ids and site and CON.open_now(site, t) and (e.get("role") or "someone") not in seen:
                seen[e.get("role") or "someone"] = site["name"]
    elif sett["sites"]:                                          # not yet peopled: its people come with the first arrival, one per site
        from .seed import ROLE_BY_SITE
        tt, part = PLC["timetable"], cal.date(t)["part"]
        for x in sett["sites"]:
            role = ROLE_BY_SITE.get(x["kind"], "local")
            if tt["enabled"] and tt["roles"].get(role, tt["default"]).get(part, "post") == "rest":
                continue                                         # off shift at this hour (RV5-18)
            if CON.open_now(x, t) and ROLE_BY_SITE.get(x["kind"], "local") not in seen:
                seen[ROLE_BY_SITE.get(x["kind"], "local")] = x["name"]
    elif not residents:
        return None
    shown = [f"the {role} {cfg['at_work'].get(role, cfg['at_work']['default']).format(site=name)}" for role, name in list(seen.items())[:cfg["max_roles"]]]
    return f"{cfg['intro']}: {'; '.join(shown)}" if shown else cfg["quiet"]


# ---------- people ----------

def age_look(npc: dict, seed, now: int) -> tuple[str, str]:
    """(how age shows, an adjective for telling two people apart) from the lifecourse age band."""
    from . import lifecourse as LC
    a = LC.age(npc, seed, cal.day(now))
    _, long, short = next(b for b in PLC["age_bands"] if a <= b[0])
    return long, short


def standing_phrase(state: dict, region: dict, npc_id: str, pc: str, now: int) -> str:
    """How the NPC treats the PC given what they have heard (read side only; prices and decisions are not touched)."""
    from . import consequence as CQ
    score, _ = CQ.reputation(state, region, npc_id, pc, now)
    for lo, hi, phrase in PLC["standing"]["bands"]:
        if lo <= score <= hi and (score <= -0.3 or score >= 0.3):
            return phrase
    return ""


def look_of(seed, npc_id: str) -> str:
    return PLC["looks"][int(_h(seed, "look", npc_id) * len(PLC["looks"]))]


def refine_refs(refs: list[dict], *, seed, region: dict, state: dict, pc: str, now: int, needed: set[str]) -> tuple[list[dict], list[str]]:
    """Age and standing into each person's manner, distinguishing epithets for unmet people of one role, and at most
    a few identical anonymous people on the sheet. Returns (refs, context lines for the ones left out)."""
    out = []
    for r in refs:
        e = state["entities"].get(r["id"], {})
        long, short = age_look(e, seed, now) if e else ("", "")
        bits = [r.get("manner", "")] if r.get("manner") else []
        if long:
            bits.append(long)
        stand = standing_phrase(state, region, r["id"], pc, now) if e else ""
        if stand:
            bits.append(stand)
        out.append(dict(r, manner=", ".join(bits), _adj=short))
    groups: dict[str, list[dict]] = {}
    for r in out:
        if not r.get("known"):
            groups.setdefault(r["epithet"], []).append(r)
    dropped: list[str] = []
    cap = PLC["collapse"]["max_same_epithet"]
    for epithet, grp in groups.items():
        if len(grp) < 2:
            continue
        adjs = [g["_adj"] for g in grp]
        used_looks: set[str] = set()
        for g in grp:
            noun = epithet.removeprefix("the ")
            if g["_adj"] and adjs.count(g["_adj"]) == 1:
                g["epithet"] = f"the {g['_adj']} {noun}"
            else:
                look = look_of(seed, g["id"])
                k = 0
                while look in used_looks and k < len(PLC["looks"]):
                    look = PLC["looks"][(PLC["looks"].index(look) + 1) % len(PLC["looks"])]
                    k += 1
                used_looks.add(look)
                g["epithet"] = f"{epithet} {look}"
        extra = [g for g in grp[cap:] if g["id"] not in needed]
        for g in extra:
            out.remove(g)
        if extra:
            dropped.append(f"{len(extra)} more unnamed {epithet.removeprefix('the ')}s are about, none of them close")
    for r in out:
        r.pop("_adj", None)
    return out, dropped


# ---------- the PC as strangers see them (WLD5-13) ----------

def visible_pc(state: dict, pc: str) -> str:
    from . import continuity as CT
    from .world import ECON
    e = state["entities"].get(pc, {})
    inv = e.get("inventory", {})
    coin = sum(inv.get(k, 0) * v for k, v in ECON["currency"].items())
    cfg = PLC["visible_pc"]
    wealth = next(w for hi, w in cfg["wealth_bands"] if coin <= hi)
    carried = [phrase for item, phrase in cfg["carried"].items() if inv.get(item, 0) > 0]
    look = []
    if cfg["show_details"]:
        look = [f"{k} {v}" for k, v in sorted(CT.details(state, pc).items()) if k in CT.CR["pc_detail_keys"]]
    from .character import stranger_view                  # the PC's people (phase 46); None without a creation record
    people = stranger_view(state, pc)
    bits = ([people] if people else []) + [wealth] + ([f"carrying {', '.join(carried)}"] if carried else []) + look
    return "Strangers see the PC: " + "; ".join(bits)


# ---------- journeys (WLD5-15) ----------

def journey_line(seed, region: dict, prev_loc: str, here_loc: str) -> str | None:
    """The road just walked, from the route's terrain, danger and a stable vignette. None unless the two settlements differ."""
    try:
        a, b = R.settlement_of(region, prev_loc), R.settlement_of(region, here_loc)
    except KeyError:
        return None
    if a["id"] == b["id"]:
        return None
    route = next((r for r in region["routes"] if {r["a"], r["b"]} == {a["id"], b["id"]}), None)
    if not route:
        return None
    jc = PLC["journey"]
    pool = route.get("vignettes") or jc["vignettes"][route["terrain"]]
    vig = pool[int(_h(seed, "route", *sorted((a["id"], b["id"]))) * len(pool))]
    hours = route["hours"].get("foot")
    return (f"The road from {a['name']}: {route['km']} km, {jc['terrain'][route['terrain']]}, "
            + (f"about {hours:g} hours on foot; " if hours else "") + f"{jc['danger'][min(3, route['danger'])]}; on the way, {vig}.")
