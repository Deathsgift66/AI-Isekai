"""Inspect: look closely at a place, a thing or a person and see what you know and what you can do (DS-20;
docs/systems/37_inspect.md).

A free, read-only view built from the same rules the turn engine uses, so what it says is possible really is:
opening hours and access (phase 20), sellers and prices (phase 19), carry weight (phase 20), your room and stash
(phase 36), injuries that make some actions harder (phase 32), roads and walking times (region), and what you know
of the people involved (the Codex, phase 31). It never reveals what your character could not know: a place may be
"worth searching", never "a clue is here".
"""
from __future__ import annotations

import json
import re

from . import codex as CDX
from . import conditions as CDN
from . import consistency as CON
from . import home as HOME
from . import region as R

_DISCOVER = None


def _discover_tags() -> set:
    global _DISCOVER
    if _DISCOVER is None:
        from .referee import RF
        _DISCOVER = set(RF["discover"]["tags"])
    return _DISCOVER


def _goods_label(k: str, state: dict) -> str:
    return state["entities"][k]["name"] if k.startswith("ITM-") else k.replace("_", " ")


def _injury_notes(state: dict, pc: str) -> list[str]:
    out = []
    for cid, c in sorted(CDN.active(state["entities"][pc]).items()):
        r = CDN.region(c["site"])
        eff = CDN.CD["scar_effects"].get(r) if c["status"] == "scar" else (
            None if c["kind"] == "bruise" and not CDN.CD["bruise_has_effect"] else CDN.CD["site_effects"].get(r))
        if eff:
            what = "your scar" if c["status"] == "scar" else f"your {c['site']} {c['kind']}"
            out.append(f"With {what}, {', '.join(eff['skills'])} will be harder.")
    return out


def place(game, loc_id: str) -> str:
    st, pc = game.state, game.pc
    e = st["entities"][loc_id]
    here = st["entities"][pc]["loc"] == loc_id
    now = st["clock"]
    lines = [e["name"] + (" (you are here)" if here else "")]
    from . import language as LANG
    area = LANG.area_of(game.region, game.seed, loc_id)
    if area != LANG.COMMON:                                 # signs are in the local tongue (phase 42)
        tongue = LANG.tongue_name(game.region, game.seed, area)
        lines.append(f"Signs here are written in {tongue}" + ("." if LANG.rank(st["entities"][pc], area) >= 2 else "; you cannot read them."))
    if e.get("kind") not in R.SETTLEMENT_KINDS:
        from . import difficulty as DIFF
        ok, why = CON.entry(st, pc, e, now, flags=DIFF.flags(game))
        lines.append("Open now." if ok else f"{why[:1].upper() + why[1:]}.")
    from . import place as PL
    fixture = PL.fixture_line(game.seed, game.region, st, loc_id)
    if fixture:                                              # what the story has said is here, for the player and the referee alike (ENV-02)
        lines.append(fixture)
    if here:
        w = game.world()
        people = w.present()
        if people:
            lines.append("Here: " + ", ".join(CDX.label(game, p["id"]) for p in people))
        from .world import price
        econ = json.loads((CDX.ROOT / "rules" / "economy.json").read_text())
        for p in people:
            sells = econ["role_sells"].get(p.get("role"), [])
            stock = [f"{g.replace('_', ' ')} {price(p, g)}c" for g in sells
                     if g not in econ["stock_goods"] or p.get("inventory", {}).get(g, 0) > 0]
            if stock:
                lines.append(f"{CDX.label(game, p['id'])[:1].upper() + CDX.label(game, p['id'])[1:]} sells: {', '.join(stock)}")
        if set(e.get("tags", [])) & _discover_tags():
            lines.append("Somewhere worth searching.")
        h = HOME.home(st, pc)
        if h and h["loc"] == loc_id:
            lines.append("Your room is here" + (". The rent has lapsed." if h["status"] == "lapsed" else "."))
        lines += _injury_notes(st, pc)
        from . import peoples as PEOP                     # what the PC's people senses here (phase 47)
        lines += PEOP.place_lines(game, loc_id)
    else:
        info = CDX.place(game, loc_id)
        if info["last_visit_day"]:
            lines.append(f"Last there: day {info['last_visit_day']}")
        mins = R.travel_minutes(game.region, st["entities"][pc]["loc"], loc_id)
        if mins:
            lines.append(f"About {mins // 60} h {mins % 60:02d} min on foot from here." if mins >= 60 else f"About {mins} minutes' walk from here.")
    try:
        town = R.settlement_of(game.region, loc_id)
    except KeyError:
        town = None
    if here and town:
        ways = [s["name"] for s in town.get("sites", []) if s["id"] != loc_id][:6]
        if ways:
            lines.append("Nearby: " + ", ".join(ways))
        roads = [(st["entities"].get(nb, {}).get("name", nb), r["hours"]["foot"]) for nb, r in R.neighbors(game.region, town["id"])]
        if roads:
            lines.append("Roads: " + ", ".join(f"{n} ({h:g} h)" for n, h in roads[:5]))
    return "\n".join(lines)


def name_for(game, eid: str) -> str:
    """A person or place as the PC knows them: a person's name once met, else their role (codex.label)."""
    e = game.state["entities"].get(eid) or {}
    if e.get("type") == "npc":
        return CDX.label(game, eid)
    return e.get("name") or "someone"


def acquired_lines(game, key: str, have: int, said=frozenset()) -> list[str]:
    """How the PC came by `key`: the live provenance records (provenance.account over the index), each with its day; when the
    PC has it and no record says how, that the available records do not establish how. Never a guess."""
    from . import provenance as PV
    return PV.account(game.store, game.pc, key, _goods_label(key, game.state), lambda i: name_for(game, i), CDX.day,
                      have=have, db=game.memory.db, said=said)


def thing(game, key: str) -> str:
    st, pc = game.state, game.pc
    inv = st["entities"][pc].get("inventory", {})
    label = _goods_label(key, st)
    have = inv.get(key, 0)
    lines = [label[:1].upper() + label[1:]]
    if key.startswith("ITM-") and st["entities"][key].get("keepsake"):
        lines.append("A keepsake from the life you left.")
        live, largs = game.store.live_clause()           # a superseded turn's hand-over never happened (/review)
        rows = game.store.db.execute("SELECT body FROM event WHERE json_extract(body, '$.kind')='transfer' "
                                     "AND json_extract(body, '$.payload.item')=?" + live + " ORDER BY seq", (key, *largs)).fetchall()
        for (body,) in rows:
            ev = json.loads(body)
            p = ev["payload"]
            if p["to"] == pc or p["from"] == pc:            # only moves the PC made or saw
                lines.append(f"Day {CDX.day(ev['t_start'])}: {'you took it back' if p['to'] == pc else 'you put it away'}.")
    keepsake = key.startswith("ITM-") and st["entities"][key].get("keepsake")
    lines += acquired_lines(game, key, have, {"origin"} if keepsake else ())   # how you came by it, from the records only (P4, spec 8.3)
    if key.startswith("ITM-") and not keepsake:           # P0-3: whose it was first, when the records say and it was not the PC's
        from . import provenance as PV
        first, _rec = PV.origin(game.store, key, game.memory.db, st)
        if first and first != pc:
            lines.append(f"It first belonged to {name_for(game, first)}.")
    from . import peoples as PEOP
    lines += PEOP.thing_lines(game, key)                  # a maker's eye (phase 47)
    if have:
        wgt = CON.LAW["weights"].get(key, 1)
        limit = PEOP.carry_limit(st, pc, PEOP.flags_of(game))
        lines.append(f"You carry {have}. Weight {wgt:g} each; your load is {CON.carry_weight(inv):g} of "
                     f"{CON.LAW['carry_limit'] if limit is None else f'{limit:g}'}.")
    else:
        sid = HOME.stash_id(st, pc)
        if sid and st["entities"][sid].get("inventory", {}).get(key):
            lines.append("It is in your stash at home.")
    can = []
    w = game.world()
    if have and w.present():
        can.append("give it to someone here")
    if have and HOME.is_home_here(st, pc):
        can.append("put it away in your room")
    from .world import price
    econ = json.loads((CDX.ROOT / "rules" / "economy.json").read_text())
    for p in w.present():
        if key in econ["role_sells"].get(p.get("role"), []):
            can.append(f"buy more from {CDX.label(game, p['id'])} at {price(p, key)} copper")
    if can:
        lines.append("You could " + "; ".join(can) + ".")
    return "\n".join(lines)


def person(game, eid: str) -> str:
    st, pc = game.state, game.pc
    e = st["entities"][eid]
    text = CDX.render_person(CDX.person(game, eid))
    from .lifecourse import signal
    if signal(e) and e.get("loc") == st["entities"][pc]["loc"]:
        text += f"\nThey look unwell: {signal(e)}."
    if e.get("status", "alive") != "alive":              # nothing to buy from, rent from or ask of the dead (SIM-12)
        return text
    can = []
    if e.get("loc") == st["entities"][pc]["loc"]:
        econ = json.loads((CDX.ROOT / "rules" / "economy.json").read_text())
        if econ["role_sells"].get(e.get("role")):
            can.append("buy from them")
        if (e.get("role") or "") in HOME.HM["landlord_roles"]:
            can.append("ask to rent a room")
        if (e.get("role") or "") in CDN.CD["healer_roles"] and any(c["status"] == "active" for c in CDN.active(st["entities"][pc]).values()):
            can.append("ask them to tend your wound")
        from .progression import teaches
        if teaches(e):
            can.append("ask them to teach you")
        can.append("ask if they need anything")
    else:
        can.append("find them where you last saw them")
    return text + "\nYou could " + "; ".join(can) + "."


def inspect(game, arg: str) -> str:
    a = arg.strip()
    low = a.lower()
    st, pc = game.state, game.pc
    if not a or low in ("here", "around", "this place", "the place", "surroundings"):
        return place(game, st["entities"][pc]["loc"])
    inv = st["entities"][pc].get("inventory", {})
    for k in sorted(inv):
        if inv[k] and (k.replace("_", " ") == low or (k.startswith("ITM-") and (
                "keepsake" in low and st["entities"][k].get("keepsake") or
                any(w in low for w in re.findall(r"[a-z]{4,}", st["entities"][k]["name"].lower()))))):
            return thing(game, k)
    from .intent import goods
    g, _ = goods(low)
    if g:
        return thing(game, g)
    hit = CDX.find(game, a)
    if hit and hit[0] == "person":
        return person(game, hit[1])
    if hit and hit[0] == "place":
        return place(game, hit[1])
    for lid, e in st["entities"].items():
        if e.get("type") == "loc" and low in (e["name"].lower(), e["name"].lower().removeprefix("the ")) and (
                lid in st.get("location_visit", {}) or any(s["id"] == lid for s in game.region.get("settlements", []))):
            return place(game, lid)
    if hit:
        kind, eid = hit
        return CDX.render_faction(CDX.faction(game, eid)) if kind == "faction" else CDX.render_thread(CDX.thread(game, eid))
    return "You see nothing by that name to look at closely."
