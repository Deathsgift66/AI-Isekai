"""Phase 47: the peoples in play (docs/systems/47_peoples_in_play.md).

One interpreter for the typed `fx` every feature and burden carries in rules/species.json (vocabulary: rules/peoples.json
`fx_kinds`), applied at the hook points the engine already has: the referee's roll (inside mechanics.mod_total_clamp), a
wound's severity, first impressions, journey time, the carrying limit, the practice cooldown, darkness, entry to a home,
and the PC's own speech. Plus the clock-driven burdens (sunlight, thirst, the full moon), the once-a-day gifts as typed
commands, and NPCs who belong to a people.

Authority: code decides, from canon and the rules, at the moment an event is generated; the event carries the result (a
roll's mods with the source atom's code, a condition's severity, a relate delta, a move's minutes, an `author` record), so
replay never reads this module or rules/species.json. Nothing here runs for a PC without a creation record or a campaign
whose NPCs have no people: those play exactly as before. The campaign's difficulty (runtime/difficulty.py) decides whether
burdens apply (`weaknesses`), whether anyone judges the PC by their people (`prejudice`) and how often a gift may be used
(`power_cap`).
"""
from __future__ import annotations

import json
import random
import re
from pathlib import Path

from . import calendar as cal
from . import difficulty as D

_RULES = Path(__file__).resolve().parents[1] / "rules"
SP = json.loads((_RULES / "species.json").read_text())
SPECIES = SP["species"]
PE = json.loads((_RULES / "peoples.json").read_text())
NPC = PE["npc"]
HIDDEN = set(NPC["hidden"])
CODES = NPC["hidden_codes"]
UNCODE = {v: k for k, v in CODES.items()}
TOPICS = {k: re.compile(v, re.I) for k, v in PE["topics"].items()}
MATERIAL = {k: re.compile(v, re.I) for k, v in PE["materials"].items() if not k.startswith("_") and isinstance(v, str)}
PLACES = PE["places"]
AUD = PE["audiences"]

# the fx kinds this interpreter applies; an id is mechanical when its fx list is non-empty and every kind is here
IMPLEMENTED = {"grant", "roll_mod", "sense", "knows", "time_factor", "severity_shift", "first_impression", "reception_floor",
               "carry_factor", "travel_factor", "cooldown_factor", "daily", "need", "exposure", "forced", "reveal",
               "invite_required", "cannot", "oath", "law", "immune", "night_mending", "ageless"}


def fx_of(species: str, fid: str) -> list:
    for f in SPECIES.get(species, {}).get("traits", {}).get("features", []) + SPECIES.get(species, {}).get("traits", {}).get("burdens", []):
        if f["id"] == fid:
            return f.get("fx") or []
    return []


def wired_ids() -> set:
    """Every feature/burden id that is mechanical in every people that has it."""
    seen: dict[str, bool] = {}
    for sid, s in SPECIES.items():
        for f in s["traits"]["features"] + s["traits"]["burdens"]:
            ok = bool(f.get("fx")) and all(x.get("kind") in IMPLEMENTED for x in f["fx"])
            seen[f["id"]] = seen.get(f["id"], True) and ok
    return {k for k, v in seen.items() if v}


# ---------- difficulty ----------

def flags_of(src) -> dict:
    """The difficulty switches: from a Game, a World (the turn engine stamps `difficulty` on it), a dict, or None (unset)."""
    if isinstance(src, dict):
        return src
    got = getattr(src, "difficulty", None)
    if isinstance(got, dict):
        return got
    if getattr(src, "store", None) is not None:
        return D.flags(src)
    return D.flags_for(None)


def lv(x, flags: dict):
    """A number with a softer and a harder reading ({moderate, realism}): realism's where survival is on."""
    if isinstance(x, dict):
        return x["realism" if flags.get("survival") else "moderate"]
    return x


# ---------- who is of which people ----------

def _rec(state: dict, eid: str):
    from .character import recorded
    return recorded(state, eid)


def npc_record(state: dict, eid: str) -> dict | None:
    """An NPC's recorded people (`people` section, written with no colon so no details reader takes it for a look line):
    {species, kindred, hidden}; None for an NPC with no record (human-unspecified)."""
    text = (state.get("prose", {}).get(eid, {}).get(NPC["section"]) or "").split()
    if not text:
        return None
    sp, rest = text[0], text[1:]
    code = next((t[1:] for t in rest if t.startswith("~")), None)
    if code in UNCODE:
        return {"species": UNCODE[code], "kindred": None, "hidden": True}
    if sp not in SPECIES:
        return None
    return {"species": sp, "kindred": rest[0] if rest and not rest[0].startswith("~") else None, "hidden": False}


def species_of(state: dict, eid: str) -> str | None:
    """The true people of anyone: the PC's creation record, an NPC's record; None when nothing is recorded."""
    ent = state["entities"].get(eid, {})
    if ent.get("type") == "pc":
        r = _rec(state, eid)
        return r["species"] if r and r.get("species") in SPECIES else None
    r = npc_record(state, eid)
    return r["species"] if r else None


def revealed(state: dict, eid: str) -> bool:
    return bool((state.get("prose", {}).get(eid, {}).get(PE["revealed"]["section"]) or "").strip())


def apparent(state: dict, eid: str) -> str:
    """The people others take this person for: a hidden kind passes as human until it is revealed by events."""
    sp = species_of(state, eid) or "human"
    return "human" if sp in HIDDEN and not revealed(state, eid) else sp


def mixed(game) -> bool:
    """NPCs of this campaign belong to peoples (the brief's `peoples: mixed`, set by `runtime.play --new`)."""
    try:
        return (game.store.get_world("brief", {}) or {}).get("peoples") == "mixed"
    except Exception:
        return False


# ---------- the PC's active traits ----------

def _species_atom(state: dict, pc: str):
    from .project import _open_atom
    return _open_atom(state, pc, "prose.species")


def _lines(state: dict, eid: str, section: str) -> list[str]:
    return [x for x in (state.get("prose", {}).get(eid, {}).get(section) or "").splitlines() if x.strip()]


def traits(state: dict, pc: str, flags: dict | None = None, now: int | None = None) -> list[tuple[str, bool, list]]:
    """(id, is_burden, fx) for the PC's recorded features and, where weaknesses apply, burdens; minus the gifts an unmet
    need or a broken oath has stopped. The ids come from the record; the fx from the rules at the time of use (every
    outcome they shape is carried by its event)."""
    rec = _rec(state, pc)
    if not rec or rec["species"] not in SPECIES:
        return []
    flags = flags_of(flags)
    sp = SPECIES[rec["species"]]["traits"]
    out = [(f["id"], False, f.get("fx") or []) for f in sp["features"] if f["id"] in rec["features"]]
    if flags.get("weaknesses"):
        out += [(f["id"], True, f.get("fx") or []) for f in sp["burdens"] if f["id"] in rec["burdens"]]
    now = state["clock"] if now is None else now
    stopped = set()
    for fid, _, fx in out:
        for x in fx:
            if x["kind"] == "need" and need_days(state, pc, x, flags, now) > 0:
                stopped |= set(x.get("disables", []))
            if x["kind"] == "oath" and oath_broken(state, pc):
                stopped |= set(x.get("lose", []))
    return [t for t in out if t[0] not in stopped]


def has_fx(state: dict, pc: str, kind: str, flags=None) -> list[tuple[str, dict]]:
    return [(fid, x) for fid, _, fx in traits(state, pc, flags) for x in fx if x["kind"] == kind]


# ---------- promises (the existing promise machinery) ----------

def _broken(state: dict, pc: str, as_holder: bool = True) -> list[dict]:
    items = state.get("open_items", {}).values()
    out = []
    for i in items:
        if i.get("kind") != "promise" or i.get("status") != "broken":
            continue
        if (i.get("holder") == pc) if as_holder else (i.get("counterparty") == pc):
            made_good = any(j.get("status") == "fulfilled" and j.get("holder") == i.get("holder") and
                            j.get("counterparty") == i.get("counterparty") and (j.get("event_seq") or 0) > (i.get("event_seq") or 0)
                            for j in items)
            if not made_good:
                out.append(i)
    return out


def oath_broken(state: dict, pc: str) -> bool:
    """A promise the PC made is broken and not made good (a later promise to the same person kept)."""
    return bool(_broken(state, pc))


# ---------- needs (thirst, a night in the open, the sky, water) ----------

_ROAD_STAGE = "on the road, day"      # the summary survival gives each day's walk on a journey


def _since(state: dict, pc: str, how: str, now: int) -> tuple[int, int | None]:
    """(the last time the need was met, how many days that meal holds, or None for the need's own interval); creation
    counts as met."""
    atom = _species_atom(state, pc)
    base = atom["valid_from"] if atom else 0
    if how == "feed":
        best, hold = base, None
        for ln in _lines(state, pc, "fed"):
            m = re.search(r"\bt(\d+)\b.*\bholds (\d+)", ln)
            if m and best <= int(m.group(1)) <= now:      # a feed later than `now` had not happened yet
                best, hold = int(m.group(1)), int(m.group(2)) or None
        return best, hold
    cls = how.split(":", 1)[1]
    ents = state["entities"]
    here = ents.get(pc, {}).get("loc")

    def fits(lid):
        k = ents.get(lid, {}).get("kind")
        if cls == "outdoors":
            return k in ("city", "town", "village", "waypoint", "market", "square", "gate", "docks", "graveyard", "well", "alley")
        return k in PLACES.get(cls, [])
    if here and fits(here):
        return now, None
    if cls == "outdoors":
        from . import survival as SURV
        if SURV.on_road(state, pc):               # a journey is open: loc is still the place they set out from
            return now, None
    # `location_visit.last_t` is stamped on ARRIVAL. A need for a kind of place is met for as long as the PC stays, so the
    # last moment it was met is the moment they left: the arrival at the next place they went to (the next visit by seq).
    visits = state.get("location_visit", {})
    last = []
    for lid, v in visits.items():
        if fits(lid):
            later = [w["last_t"] for w in visits.values() if w["last_seq"] > v["last_seq"]]
            last.append(max(v["last_t"], min(later)) if later else v["last_t"])
    best = max([base] + last)
    if cls == "outdoors":
        # A closed journey leaves no move home (canon kept `loc` at the place they set out from), so the days walked under the
        # open sky left no visit. Each walked stage is a `time_pass` summarised "on the road, day k" (survival.journey_outcome):
        # the need was met until the last of them ended. Newest first, and no further back than the best already found.
        evs = state.get("events", ())
        for i in range(len(evs) - 1, -1, -1):
            e = evs[i]
            if e["t_end"] <= best:
                break
            if e["kind"] == "time_pass" and str(e.get("summary", "")).startswith(_ROAD_STAGE):
                best = e["t_end"]
                break
    return best, None


def need_days(state: dict, pc: str, x: dict, flags: dict, now: int | None = None) -> int:
    """Whole days the need has gone unmet past its interval (0 when met). An animal's blood holds a shorter while."""
    now = state["clock"] if now is None else now
    last, hold = _since(state, pc, x["satisfied_by"], now)
    days = lv(x["every_days"], flags)
    every = min(days, hold) * cal.MIN_PER_DAY if hold else days * cal.MIN_PER_DAY
    gap = now - last
    return 0 if gap <= every else 1 + (gap - every) // cal.MIN_PER_DAY


def unmet(state: dict, pc: str, nid: str, flags=None) -> bool:
    flags = flags_of(flags)
    rec = _rec(state, pc)
    if not rec or not flags.get("weaknesses"):
        return False
    sp = SPECIES.get(rec["species"], {}).get("traits", {})
    for f in sp.get("features", []) + sp.get("burdens", []):
        if f["id"] in rec["burdens"] + rec["features"]:
            for x in f.get("fx") or []:
                if x["kind"] == "need" and x["id"] == nid:
                    return need_days(state, pc, x, flags) > 0
    return False


# ---------- conditions ----------

class Ctx:
    """What a condition may read: the state, the time and place, the referee's factors, the attempt's words and target."""

    def __init__(self, state, pc, *, flags=None, region=None, seed=None, now=None, loc=None, chosen=(), present=None,
                 place_kind=None, text="", target=None, skill=None, road=None):
        self.state, self.pc, self.flags = state, pc, flags_of(flags)
        self.road = road                          # a moment judged inside a journey staged THIS turn (no record is saved yet)
        self.region, self.seed = region, seed
        self.now = now
        self.loc = loc
        self.chosen, self.present = list(chosen or ()), dict(present or {})
        self.place_kind = place_kind
        self.text = text or ""
        self.target, self.skill = target, skill

    def on_road(self) -> bool:
        """A journey is open (survival): the PC is on the road, whatever place canon's `loc` still names. A caller that
        judged the moment itself (road=True/False, e.g. the timeline's answer after this turn's arrival) is the answer; the saved
        record, cleared only after this step, is read only when no answer was given."""
        from . import survival as SURV
        return bool(self.road) if self.road is not None else SURV.on_road(self.state, self.pc)

    def kind(self):
        if self.on_road():
            return "road"
        if self.loc and self.loc in self.state["entities"]:
            return self.state["entities"][self.loc].get("kind")
        return self.place_kind

    def part(self):
        return cal.date(self.now)["part"] if self.now is not None else None

    def outdoors(self) -> bool:
        if self.on_road():
            return True
        if self.region is None or not self.loc:
            return False
        from . import place as PL
        return PL.open_air(self.region, self.loc)

    def weather(self):
        if self.now is None or self.seed is None:
            return None
        return cal.weather(self.seed, cal.day(self.now))

    def settlement(self):
        if self.region is None or not self.loc:
            return None
        from . import region as R
        try:
            return R.settlement_of(self.region, self.loc)
        except KeyError:
            return None


def ctx_for(w, text: str = "", target: dict | None = None, chosen=(), present=None, skill=None) -> Ctx:
    """The condition context of a roll in the turn engine (the referee's World view)."""
    return Ctx(w.state, w.pc, flags=getattr(w, "difficulty", None), region=w.region, seed=w.seed, now=w.now,
               loc=w.ent(w.pc).get("loc"), chosen=chosen, present=present, text=text, target=target, skill=skill)


def holds(cond: str, cx: Ctx) -> bool:
    name, _, arg = cond.partition(":")
    st, pc = cx.state, cx.pc
    part = cx.part()
    dp = PE["day_parts"]
    if name == "day":
        return part in dp["day"]
    if name == "after_dark":
        return part in dp["after_dark"]
    if name == "night":
        return part in dp["night"]
    if name == "outdoors":
        return cx.outdoors()
    if name == "indoors":
        return cx.loc is not None and cx.region is not None and not cx.outdoors()
    if name in ("sunlit", "sky_light"):
        w = cx.weather()
        if not w or not cx.outdoors() or w["state"] in PE["weather"]["covered"]:
            return False
        return part in (dp["day"] if name == "sunlit" else dp["night"])
    if name == "freezing":
        if any(x.get("to") and "freezing" in x["to"] for _, x in has_fx(st, pc, "immune", cx.flags)):
            return False
        w = cx.weather()
        if not w or not cx.outdoors():
            return False
        from . import place as PL
        return PL.local_temp(cx.seed, cx.region, cx.loc, w) <= PE["weather"]["freezing_c"]
    if name in ("forest", "hills"):
        s = cx.settlement()
        return bool(s) and s.get("terrain") in PLACES["forest_terrain" if name == "forest" else "hill_terrain"]
    if name == "water":
        if cx.kind() in PLACES["water"]:
            return True
        if not cx.outdoors() or cx.on_road():
            return False
        from . import place as PL
        try:
            return bool(PL.profile(cx.seed, cx.region, cx.loc)["landscape"]["water"])
        except (KeyError, TypeError):
            return False
    if name == "consecrated":
        return cx.kind() in PLACES["consecrated"] or cx.place_kind == "temple"
    if name in ("underground", "market", "cramped"):
        return cx.kind() in PLACES[name]
    if name == "place":
        if arg == "outdoors":
            return cx.outdoors()
        return cx.kind() in PLACES.get(arg, [])
    if name == "at_forge":
        return cx.kind() == "forge"
    if name == "settled_lands":
        s = cx.settlement()
        return bool(s) and s.get("kind") in ("city", "town", "village")
    if name == "town_has_temple":
        s = cx.settlement()
        return bool(s) and any(x.get("kind") == "temple" for x in s.get("sites", []))
    if name == "factor":
        return arg in cx.chosen
    if name == "present":
        return arg in cx.present
    if name == "topic":
        rx = TOPICS.get(arg)
        return bool(rx and rx.search(cx.text))
    if name == "target_present":
        return cx.target is not None
    if name == "target_role":
        return bool(cx.target) and (cx.target.get("role") or "") in AUD.get(arg, [])
    if name == "target_species":
        return bool(cx.target) and apparent(st, cx.target["id"]) == arg
    if name == "hostile_present":
        here = st["entities"].get(pc, {}).get("loc")
        for eid in _present(st, here):                     # the road-aware view: nobody left behind is here
            if True:
                r = st["relationships"].get(f"{eid}|{pc}")
                if r and (r["trust"] <= -2 or r["resentment"] >= 1):
                    return True
        return False
    if name == "unarmoured":
        inv = st["entities"].get(pc, {}).get("inventory", {})
        return not any(inv.get(a) for a in PE["armour"])
    if name == "horns_hidden":
        from . import continuity as CT
        look = " ".join(CT.details(st, pc).values()).lower()
        return any(re.search(rf"\b{w}\b", look) for w in PE["hidden_look"])
    if name == "kind_known":
        return revealed(st, pc)
    if name == "oath_broken":
        return oath_broken(st, pc)
    if name == "broke_promise_to":
        return any(species_of(st, i.get("counterparty")) == arg for i in _broken(st, pc))
    if name == "full_moon_night":
        if cx.now is None:
            return False
        d, mod = divmod(cx.now, cal.MIN_PER_DAY)
        return (cal.moon(d)["full"] and mod >= cal.moon(d)["rise"]) or (d > 0 and cal.moon(d - 1)["full"] and mod < 300)
    if name == "need_unmet":
        return unmet(st, pc, arg, cx.flags)
    if name == "seething":
        return cx.now is not None and any(int(m) > cx.now for ln in _lines(st, pc, "moods") for m in re.findall(r"until (\d+)", ln))
    if name == "restrained":
        if cx.now is None:
            return False
        d = cx.now // cal.MIN_PER_DAY
        return any(f"d{d}" in ln.split() for ln in _lines(st, pc, PE["moon"]["restrain_section"]))
    if name == "far_from_people":
        return cx.on_road() or cx.kind() in PE["moon"]["far_kinds"]
    return False


def all_hold(x: dict, cx: Ctx) -> bool:
    return all(holds(c, cx) for c in x.get("when", [])) and not any(holds(c, cx) for c in x.get("unless", []))


# ---------- the roll ----------

def roll_parts(state: dict, pc: str, skill: str, chosen=(), present=None, place_kind=None, ctx: Ctx | None = None) -> list[tuple[str, int]]:
    """Every contribution of the PC's people to one roll, as (source, value): the recorded skill step, then each fx."""
    rec = _rec(state, pc)
    if not rec:
        return []
    cx = ctx or Ctx(state, pc, chosen=chosen, present=present, place_kind=place_kind)
    if ctx is not None:
        cx.chosen = list(chosen or cx.chosen)
        cx.present = dict(present or cx.present)
        cx.place_kind = place_kind or cx.place_kind
    out = []
    if rec["mods"].get(skill):
        out.append(("skill_step", rec["mods"][skill]))
    for fid, _, fx in traits(state, pc, cx.flags, cx.now):
        for x in fx:
            k = x["kind"]
            if k == "roll_mod":
                if (x["skills"] == "*" or skill in x["skills"]) and skill not in x.get("except", []) and all_hold(x, cx):
                    out.append((fid, max(-1, min(1, x["value"]))))
            elif k == "sense":
                if skill in x["skills"] and x["cancels"] in cx.chosen and all_hold(x, cx):
                    out.append((fid, 1))
            elif k == "need":
                days = need_days(state, pc, x, cx.flags, cx.now) if cx.now is not None else 0
                if days and (x["skills"] == "*" or skill in x["skills"]):
                    out.append((fid, -min(lv(x.get("max", 1), cx.flags), days if x["penalty"] == "per_day" else 1)))
            elif k == "law":
                if x.get("effect") == "word_counts_less" and skill == "persuade" and cx.flags.get("prejudice") and cx.target \
                        and (cx.target.get("role") or "") in AUD.get(x["audience"], []):
                    out.append((fid, -1))
    if cx.now is not None:
        for g in active_gifts(state, pc, cx.now):
            if skill in g.get("skills", []):
                out.append((g["id"], 1))
        if skill != "fight" and holds("seething", cx):
            out.append(("seething", -1))
    return out


def roll_mod(state: dict, pc: str, skill: str, chosen=(), present=None, place_kind=None, ctx: Ctx | None = None) -> tuple[int, str | None]:
    """(value, code of the PC's species atom): the species part of one roll, within character.json species_mod_range."""
    from .character import CC
    parts = roll_parts(state, pc, skill, chosen, present, place_kind, ctx)
    if not parts:
        return 0, None
    lo, hi = CC["species_mod_range"]
    v = max(lo, min(hi, sum(v for _, v in parts)))
    if not v:
        return 0, None
    atom = _species_atom(state, pc)
    return (v, atom["code"]) if atom else (0, None)


def adjust(w, prop: dict, text: str) -> dict:
    """Knowledge without a roll and work done faster: an attempt on a topic the PC's people knows is made at easy
    difficulty; a time_factor shortens its stated minutes. The proposal (and so the roll event) carries the result."""
    if not prop or not prop.get("feasible", True) or not _rec(w.state, w.pc):
        return prop
    cx = ctx_for(w, text)
    out = prop
    for fid, x in has_fx(w.state, w.pc, "knows", cx.flags):
        if prop.get("skill") in x["skills"] and holds(f"topic:{x['topic']}", cx) and all_hold(x, cx) \
                and prop.get("difficulty") in ("standard", "hard", "extreme"):
            out = dict(out, difficulty="easy", knows=fid)
    for fid, x in has_fx(w.state, w.pc, "time_factor", cx.flags):
        if holds(f"topic:{x['topic']}", cx):
            def scale(band):
                return dict(band, effects=[dict(e, minutes=max(1, int(e["minutes"] * x["factor"])))
                                           if isinstance(e, dict) and e.get("type") == "time" and isinstance(e.get("minutes"), int) else e
                                           for e in band.get("effects", [])])
            out = dict(out, outcomes={k: scale(v) for k, v in (out.get("outcomes") or {}).items()})
    return out


# ---------- wounds ----------

def material(state: dict, ev: dict) -> set:
    p = ev.get("payload", {})
    src = str(p.get("source") or "")
    got = {k for k, rx in MATERIAL.items() if rx.search(src)}
    by = next((x["id"] for x in ev.get("participants", []) if x.get("role") == "actor" and x["id"] != p.get("entity")), None)
    if by and (state["entities"].get(by, {}).get("role") or "") in PE["materials"]["armed_roles_iron"]:
        got |= {"iron", "cut"}
    return got or {"blunt"}


def shift_severity(state: dict, ev: dict, sev: dict, flags=None) -> tuple[dict, list[str]]:
    """The wound a damage event leaves, stepped by the hurt person's people (severity_shift fx): (severity, ids applied)."""
    from . import conditions as CDN
    eid = ev["payload"]["entity"]
    if state["entities"].get(eid, {}).get("type") != "pc" or not _rec(state, eid):
        return sev, []
    ladder = [s["name"] for s in CDN.CD["severity"]]
    mats = material(state, ev)
    i, used = ladder.index(sev["name"]), []
    today = ev["t_start"] // cal.MIN_PER_DAY
    softened_today = any(c.get("since", -1) // cal.MIN_PER_DAY == today and c.get("shifted")
                         for c in (state["entities"][eid].get("conditions") or {}).values())
    cx = Ctx(state, eid, flags=flags, now=ev["t_start"])
    for fid, x in has_fx(state, eid, "severity_shift", flags):
        if x["sources"] != "any" and not (mats & set(x["sources"])):
            continue
        if mats & set(x.get("unless_sources", [])):
            continue
        if x.get("only") and ladder[i] not in x["only"]:
            continue
        if x.get("once_per_day") and softened_today:
            continue
        if not all_hold(x, cx):
            continue
        j = max(0, min(len(ladder) - 1, i + x["by"]))
        if j != i:
            i, used = j, used + [fid]
    return CDN.SEVERITIES[ladder[i]], used


# ---------- factors: travel, carrying, practice ----------

def _factor(state, pc, kind, flags, **match) -> float:
    f = 1.0
    for _, x in has_fx(state, pc, kind, flags):
        if all(x.get(k) == v for k, v in match.items()):
            f *= x["factor"]
    return f


def travel_minutes(w, minutes: int, mode: str = "foot") -> int:
    f = _factor(w.state, w.pc, "travel_factor", flags_of(w), mode=mode)
    return minutes if f == 1.0 else int(round(minutes * f))


def carry_limit(state: dict, pc: str, flags=None) -> float | None:
    """The PC's carrying limit, or None for the law's own (no record, or no factor)."""
    from .consistency import LAW
    f = _factor(state, pc, "carry_factor", flags)
    return None if f == 1.0 else round(LAW["carry_limit"] * f, 2)


def cooldown_factor(state: dict, pc: str, flags=None) -> float:
    return _factor(state, pc, "cooldown_factor", flags)


# ---------- thresholds and speech ----------

def threshold(state: dict, pc: str, site: dict, flags=None) -> tuple[bool, str]:
    """A private home (or an iron-bound door, for the fae) takes the PC in only on an invitation from someone who lives
    there: a resident who trusts them or is fond of them. The PC's own room is always theirs."""
    req = has_fx(state, pc, "invite_required", flags)
    if not req or site.get("type") != "loc":
        return True, ""
    kind = site.get("kind")
    for fid, x in req:
        if kind not in PLACES.get(x["where"], []):
            continue
        if ((state["entities"].get(pc, {}).get("home") or {}).get("loc")) == site["id"]:
            continue
        ok = False
        for eid, e in state["entities"].items():
            if e.get("type") == "npc" and e.get("home_loc") == site["id"] and e.get("status", "alive") == "alive":
                r = state["relationships"].get(f"{eid}|{pc}")
                if r and (r["trust"] >= 1 or r["affection"] >= 1):
                    ok = True
                    break
        if not ok:
            what = "an iron-bound threshold" if x["where"] == "iron_threshold" else "a home"
            return False, f"you cannot cross {what} uninvited, and no one who lives in {site.get('name', 'there')} has asked you in"
    return True, ""


# Only the lead-in is case-insensitive; the name itself must be capitalised, or "call me when supper is ready" reads as a
# false name. A lowercase name ("my name is ash") still counts after the lead-ins that can only introduce a name; "call me"
# and "they call me" are also asks ("call me later"), so those need the capital.
# A negated clause ("my name is not Bob") asserts no name: `not`/`never` is never read as the name. It is a denial, false
# only when what it denies is the PC's own name.
_NOT = r"(?!(?i:not|never)\b)"
_NAME_SAID = re.compile(r"\b(?i:my name is|my name's|i am called|i'm called|call me|they call me|i am named)\s+" + _NOT + r"([A-Z][\w'\-]+)")
_NAME_SAID_LOWER = re.compile(r"\b(?i:my name is|my name's|i am called|i'm called|i am named)\s+" + _NOT + r"([a-z][\w'\-]+)")
_NAME_DENIED = re.compile(r"\b(?i:my name is not|my name's not|my name isn't|my name is never|i am not called|i'm not called|"
                          r"i am not named)\s+([A-Za-z][\w'\-]+)")
_DENY_PROMISE = re.compile(r"\b(?:i|we)\s+(?:never|did not|didn't|have not|haven't)\s+(?:promise|promised|swear|swore|sworn|agree|agreed|"
                           r"made (?:a|any|no) (?:deal|bargain|promise))\b", re.I)


_FILLER = frozenset("a an the to of for with about and or but so at in on by from that this it its any anything nothing thing things "
                    "something ever at all i we you your my our me us them him her he she they not no".split())


_MONEY = frozenset("copper coppers coin coins money silver gold debt debts owe owed owing pay paid repay repaid payment price".split())


def _stems(text: str) -> set[str]:
    return {w[:4] for w in _words(text)}


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z']+", text.lower()) if w not in _FILLER and len(w) > 1}


def _related(said: set[str], wording: set[str]) -> bool:
    """A denied word concerns the promise: the same stem, one word inside the other ('pay' in 'repay'), or both are money."""
    for a in said:
        for b in wording:
            if a[:4] == b[:4] or (len(a) >= 3 and a in b) or (len(b) >= 3 and b in a) or (a in _MONEY and b in _MONEY):
                return True
    return False


def _denies_open_promise(state: dict, pc: str, said: str) -> bool:
    """A denial ("I never promised ...") is a known falsehood only if it can concern a promise the PC holds open. It does when
    what is denied is general (nothing but filler once the promisee's own name is set aside: "I never promised you anything",
    "I never agreed to that") or shares a content word (compared by its first four letters) with an open promise's wording.
    A denial of something else ("I never promised to buy a horse" while holding a promise to repay three copper) is true.
    Only the PC's own assertions count (`_asserted`): a question or reported words deny nothing."""
    mine = [i for i in state.get("open_items", {}).values()
            if i.get("holder") == pc and i.get("status") == "open" and i.get("kind") == "promise"]
    if not mine:
        return False
    for m in _DENY_PROMISE.finditer(said):
        if not _asserted(said, m.start()):
            continue                                    # a question or someone else's words denies nothing for the PC
        tail = re.split(r"[.!?;\n]", said[m.end():], maxsplit=1)[0]
        said_words = _words(tail)
        for i in mine:
            name = state["entities"].get(i.get("counterparty"), {}).get("name", "")
            rest = {w for w in said_words if w[:4] not in _stems(name)}
            if not rest or _related(rest, _words(str(i.get("wording") or ""))):
                return True
    return False


_REPORTED = re.compile(r"\b(?:told me|tells me|said|says|asked|asks|heard|claims?|claimed|wrote|writes|thinks?|thought|"
                       r"believes?|believed|suspects?|wonders?|wondered)\b", re.I)


def _asserted(said: str, at: int) -> bool:
    """Whether the clause starting at `at` is the PC's own assertion: not a question ("Do you think my name is Bob?") and
    not someone else's words reported ("Bob told me, 'My name is Bob.'"). A line the PC speaks as fact still counts;
    "I said my name is X" is the PC's own claim."""
    start = max(said.rfind(c, 0, at) for c in ".!?") + 1
    ends = [i for i in (said.find(c, at) for c in ".!?") if i != -1]
    end = min(ends) if ends else len(said)
    if end < len(said) and said[end] == "?":
        return False                                    # a question asserts nothing
    lead = said[start:at]
    for r in _REPORTED.finditer(lead):
        if not re.search(r"\bI\s*$", lead[:r.start()], re.I):
            return False                                # someone else's words, or what the PC thinks they think
    return True


def refuse_speech(game, said: str | None) -> str | None:
    """`cannot lie`: the PC's typed words are refused where the engine can tell they are a known falsehood (a false name
    of their own; denying a promise they hold open). None to let the line stand."""
    if not said or not has_fx(game.state, game.pc, "cannot", flags_of(game)):
        return None
    st, pc = game.state, game.pc
    name = st["entities"][pc]["name"].lower().split()
    if any(d.group(1).lower() in name for d in _NAME_DENIED.finditer(said) if _asserted(said, d.start())):
        return "You cannot say that: it is your name, and your kind cannot speak what they know to be false. Say it another way."
    for m in list(_NAME_SAID.finditer(said)) + list(_NAME_SAID_LOWER.finditer(said)):
        if _asserted(said, m.start()) and m.group(1).lower() not in name:
            return "You cannot say that: it is not your name, and your kind cannot speak what they know to be false. Say it another way."
    if _denies_open_promise(st, pc, said):
        return "You cannot say that: you made that promise and it still binds you. Your kind cannot speak a known falsehood."
    return None


# ---------- first impressions ----------

def _audience(aud, npc: dict, state: dict, pc_sp: str) -> bool:
    if aud == "everyone":
        return apparent(state, npc["id"]) != pc_sp
    if "species" in aud:
        return apparent(state, npc["id"]) in aud["species"]
    if "roles" in aud:
        roles = AUD.get(aud["roles"], []) if isinstance(aud["roles"], str) else aud["roles"]
        return (npc.get("role") or "") in roles
    if aud.get("long_lived"):
        return SPECIES.get(apparent(state, npc["id"]), {}).get("lifespan", {}).get("years", 0) >= PE["long_lived_years"]
    return False


def impression(state: dict, npc_id: str, pc: str, flags=None, region=None, seed=None) -> dict:
    """{axis: steps} an NPC's regard starts at on first meeting the PC: their people's attitude to the people the PC
    passes for, plus the PC's first-impression traits, bounded by impression.max_steps. {} where no one judges (no record,
    or prejudice off)."""
    flags = flags_of(flags)
    if not flags.get("prejudice") or not _rec(state, pc):
        return {}
    npc = state["entities"].get(npc_id)
    if not npc or npc.get("type") != "npc":
        return {}
    pc_sp = apparent(state, pc)
    npc_sp = species_of(state, npc_id) or "human"
    ax = PE["impression"]["axis"]
    steps = {ax: 0}
    if npc_sp != pc_sp:
        steps[ax] += SPECIES.get(npc_sp, {}).get("relations", {}).get(pc_sp, {}).get("attitude", 0)
    elif pc_sp != "human":
        steps[ax] += 1                                    # one's own people, far from home
    cx = Ctx(state, pc, flags=flags, region=region, seed=seed, now=state["clock"], loc=npc.get("loc"))
    mine = [x for _, _, fx in traits(state, pc, flags) for x in fx]
    floors = [x["value"] for x in mine if x["kind"] == "reception_floor"
              and (x["audience"] == "everyone" or _audience(x["audience"], npc, state, pc_sp))]
    if floors:                                            # the reception a people meets, not what the PC's own traits add
        steps[ax] = max(steps[ax], max(floors))
    for x in mine:
        if x["kind"] == "first_impression" and _audience(x["audience"], npc, state, pc_sp) and all_hold(x, cx):
            a = x.get("axis", ax)
            steps[a] = steps.get(a, 0) + x["steps"]
        elif x["kind"] == "law" and x.get("effect") == "brand_demand" and (npc.get("role") or "") in AUD.get(x["audience"], []) \
                and all_hold(x, cx):
            steps[ax] -= 1
    m = PE["impression"]["max_steps"]
    return {a: max(-m, min(m, v)) for a, v in steps.items() if max(-m, min(m, v))}


# ---------- gifts used today ----------

def _gift_lines(state: dict, pc: str) -> list[dict]:
    out = []
    for ln in _lines(state, pc, "gifts"):
        m = re.match(r"(\w+) d(\d+) t(\d+) until (\d+)(?: skills ([\w,]+))?(?: :: (.*))?$", ln.strip())
        if m:
            out.append({"id": m.group(1), "day": int(m.group(2)), "t": int(m.group(3)), "until": int(m.group(4)),
                        "skills": (m.group(5) or "").split(",") if m.group(5) else [], "words": m.group(6) or ""})
    return out


def uses_today(state: dict, pc: str, gid: str, now: int) -> int:
    return sum(1 for g in _gift_lines(state, pc) if g["id"] == gid and g["day"] == now // cal.MIN_PER_DAY)


def active_gifts(state: dict, pc: str, now: int) -> list[dict]:
    return [g for g in _gift_lines(state, pc) if g["t"] <= now < g["until"]]


def glamour_words(state: dict, pc: str) -> str | None:
    g = [x for x in active_gifts(state, pc, state["clock"]) if x["id"] == "glamour" and x["words"]]
    return g[-1]["words"] if g else None


# ---------- NPCs of a people (Part B) ----------

def roles_of(sp: str) -> dict:
    return SPECIES.get(sp, {}).get("roles") or {"excel": [], "common": [], "rare": [], "skill_bonus": {}}


def fit(sp: str, role: str) -> float:
    r = roles_of(sp)
    f = NPC["fit"]
    role = role or ""
    return f["excel"] if role in r["excel"] else f["common"] if role in r["common"] else f["rare"] if role in r["rare"] else f["other"]


def weights(role: str, port: bool, counts: dict) -> dict:
    out = {}
    for sid, s in SPECIES.items():
        w = s["population"]["per_thousand_in_a_human_town"] * fit(sid, role) * NPC["scale"].get(sid, 1.0)
        if sid in NPC["port_only"] and not port:
            w = 0
        if counts.get(sid, 0) >= NPC["caps_per_settlement"].get(sid, 10 ** 9):
            w = 0
        if w > 0:
            out[sid] = w
    return out


def _grown_at(sp: str) -> int:
    """The age this people counts its own grown (the same reading as safety.people_adult_at, by people id)."""
    from . import safety as SAFE
    try:
        filed = int(((SPECIES.get(sp) or {}).get("lifespan") or {}).get("adult_at") or SAFE.ADULT_AT_DEFAULT)
    except (TypeError, ValueError):
        filed = SAFE.ADULT_AT_DEFAULT
    return max(filed, SAFE.ADULT_AT_FLOOR.get(sp, SAFE.ADULT_AT_DEFAULT))


def draw(seed, npc_id: str, role: str, port: bool, counts: dict) -> tuple[str, str | None]:
    """An NPC's people: a pure function of `<seed>:species:<id>` over the town table scaled by how well the role fits."""
    rng = random.Random(f"{seed}:species:{npc_id}")
    ws = weights(role, port, counts)
    total = sum(ws.values())
    x = rng.random() * total
    pick = "human"
    for sid, w in sorted(ws.items()):
        if x < w:
            pick = sid
            break
        x -= w
    kin = None
    if SPECIES[pick].get("kindreds"):
        kin = rng.choice(sorted(SPECIES[pick]["kindreds"]))
    return pick, kin


def grown_draw(seed, npc_id: str, role: str, port: bool, counts: dict, age: int) -> tuple[str, str | None]:
    """A people for a grown NPC (canon age `age`, 18 or more) that counts them grown: drawn from the peoples whose own
    adult age they have reached, on their own stream (49_safety "Open, for the owner of peoples.py": a working adult is
    never a child by their own people). Used only when the ordinary draw gave a people that would not."""
    rng = random.Random(f"{seed}:species-grown:{npc_id}")
    ok = {sid: w for sid, w in weights(role, port, counts).items() if _grown_at(sid) <= age}
    pick, x = "human", rng.random() * sum(ok.values())
    for sid, w in sorted(ok.items()):
        if x < w:
            pick = sid
            break
        x -= w
    kin = rng.choice(sorted(SPECIES[pick]["kindreds"])) if SPECIES[pick].get("kindreds") else None
    return pick, kin


def _port(region, loc) -> tuple[bool, str | None]:
    from . import region as R
    from . import place as PL
    try:
        s = R.settlement_of(region, loc)
    except KeyError:
        return False, None
    try:
        water = PL.profile(region.get("seed", ""), region, s["id"])["landscape"]["water"]
    except Exception:
        water = []
    return bool(set(water) & set(PLACES["port_water"])), s["id"]


def settlement_counts(state: dict, region: dict, sid: str | None) -> dict:
    from . import region as R
    out: dict[str, int] = {}
    if not sid:
        return out
    for eid, e in state["entities"].items():
        if e.get("type") != "npc":
            continue
        try:
            if R.settlement_of(region, e.get("home_loc") or "")["id"] != sid:
                continue
        except KeyError:
            continue
        sp = species_of(state, eid)
        if sp:
            out[sp] = out.get(sp, 0) + 1
    return out


def record_text(sp: str, kin: str | None) -> str:
    if sp in HIDDEN:
        return f"human ~{CODES[sp]}"
    return sp + (f" {kin}" if kin else "")


def npc_events(state: dict, region: dict, seed, npc_ids, make) -> tuple[dict, list]:
    """Record a people on each NPC without one (an `author` section `people`), in id order. `make(state, kind, payload,
    summary)` appends one event and returns the new state."""
    out = []
    for eid in sorted(npc_ids):
        e = state["entities"].get(eid)
        if not e or e.get("type") != "npc" or npc_record(state, eid) or state.get("prose", {}).get(eid, {}).get(NPC["section"]):
            continue
        port, sid = _port(region, e.get("home_loc") or e.get("loc") or "")
        kin_ids = [*(e.get("parents") or []), e.get("mother"), e.get("father"), e.get("parent")]    # `parents` is what lifecourse writes
        parent = next((state["entities"][k] for k in kin_ids if k and k in state["entities"] and species_of(state, k)), None) or \
            next((state["entities"].get(k) for k in kin_ids if k), None)
        if e.get("role") == "child" and parent and species_of(state, parent["id"]):
            sp, kin = species_of(state, parent["id"]), (npc_record(state, parent["id"]) or {}).get("kindred")
        else:
            from . import safety as SAFE
            counts = settlement_counts(state, region, sid)
            sp, kin = draw(seed, eid, e.get("role") or "", port, counts)
            age = SAFE.age_of(state, seed, eid)
            if age is not None and age >= SAFE.ROMANCE_FLOOR and _grown_at(sp) > age:   # a grown NPC is grown by their people
                sp, kin = grown_draw(seed, eid, e.get("role") or "", port, counts, age)
        state, ev = make(state, "author", {"entity": eid, "section": NPC["section"], "text": record_text(sp, kin)},
                         f"{NPC['summary']}: {apparent_name(sp)}")
        out.append(ev)
    return state, out


def apparent_name(sp: str) -> str:
    return "human" if sp in HIDDEN else sp


def excel(state: dict, npc_id: str) -> bool:
    e = state["entities"].get(npc_id, {})
    sp = species_of(state, npc_id)
    return bool(sp) and (e.get("role") or "") in roles_of(sp)["excel"]


def teach_extra(state: dict, npc_id: str, skill: str | None) -> int:
    """An NPC in a role their people excel at teaches further: extra ranks before "the rest comes with practice"."""
    sp = species_of(state, npc_id)
    if not skill or not sp or not excel(state, npc_id) or skill not in roles_of(sp)["skill_bonus"]:
        return 0
    return NPC["excel_teach_extra_ranks"]


def npc_skill_bonus(state: dict, npc_id: str, skill: str) -> int:
    sp = species_of(state, npc_id)
    return roles_of(sp)["skill_bonus"].get(skill, 0) if sp and excel(state, npc_id) else 0


def people_phrase(state: dict, npc_id: str) -> str | None:
    """"a dwarf" (or "a cat-kindred beastkin") as others see this person; None for a human or an unrecorded one."""
    rec = npc_record(state, npc_id)
    if not rec or rec["hidden"] or rec["species"] == "human":
        return None
    s = SPECIES[rec["species"]]
    adj = f"{rec['kindred']}-kindred {s['name']}" if rec.get("kindred") else s["name"]
    return ("an " if adj[0] in "aeiou" else "a ") + adj


def voice_line(state: dict, npc_id: str, pc: str, flags=None) -> str:
    """For the speech plan and the reference sheet: the speaker's people, whether they are among the best at their work,
    and a regard cue (a closed word, never free text) toward the PC by people."""
    bits = []
    who = people_phrase(state, npc_id)
    e = state["entities"].get(npc_id, {})
    if who:
        bits.append(f"people: {who}")
        if excel(state, npc_id):
            bits.append(f"a master of the trade ({SPECIES[species_of(state, npc_id)]['plural']} make the best {e.get('role')}s)")
    flags = flags_of(flags)
    if flags.get("prejudice") and _rec(state, pc):
        npc_sp, pc_sp = species_of(state, npc_id) or "human", apparent(state, pc)
        if npc_sp != pc_sp:
            rel = SPECIES.get(npc_sp, {}).get("relations", {}).get(pc_sp)
            if rel and rel["attitude"]:
                cue = {-2: "cold", -1: "curt", 1: "warm", 2: "kindred"}[rel["attitude"]]
                bits.append(f"regard by people: {cue} ({rel['why']})")
    return "; ".join(bits)


def seen_people(game, eid: str) -> str | None:
    """/codex and /inspect: a person's people once the PC has seen them; a hidden kind only once revealed."""
    st = game.state
    e = st["entities"].get(eid, {})
    if e.get("type") != "npc" or not npc_record(st, eid):
        return None
    if eid not in game.met and e.get("loc") != st["entities"][game.pc].get("loc"):
        return None
    sp = species_of(st, eid)
    if sp in HIDDEN and not revealed(st, eid):
        return None
    phrase = people_phrase(st, eid) or ("a human" if sp == "human" else None)
    if not phrase:
        return None
    return phrase[:1].upper() + phrase[1:] + ("; among the best at their trade" if excel(st, eid) else "")


# ---------- writing events ----------

class _W:
    """Appends events: inside a turn through the turn engine's `_raw` (so they join that turn's commit and checks), or for
    a command as its own commit (like a /character edit)."""

    def __init__(self, game, state, turn, events=None, raw=True, t=None):
        self.game, self.state, self.turn, self.raw = game, state, turn, raw
        self.events = events if events is not None else []
        self.triples = []
        self.t = state["clock"] if t is None else t

    def add(self, kind, payload, parts=(), changes=(), summary="", vis="private", loc=None, t=None, causes=None, salience=1):
        from . import project
        t = self.t if t is None else t
        if self.raw:
            self.state, e = self.game._raw(self.state, kind, payload, t, t, self.turn, parts=parts, changes=changes, loc=loc,
                                           summary=summary, vis=vis, causes=causes, salience=salience)
        else:
            seq = self.state["seq"] + 1
            e = {"id": f"EVT-{seq:06d}", "seq": seq, "turn": self.turn, "t_start": t, "t_end": t, "kind": kind,
                 "participants": [{"id": i, "role": r} for i, r in parts],
                 "changes": [dict(zip(("entity", "path", "op", "before", "after"), c)) for c in changes], "visibility": vis,
                 **project.stamp(), "recorded_at": self.game.now_fn() if self.game else "", "summary": summary[:160],
                 "salience": salience, "payload": payload}
            if loc:
                e["location_id"] = loc
            if causes:
                e["causes"] = causes
            after = project.apply(self.state, e)
            self.triples.append((self.state, after, e))
            self.state = after
        self.events.append(e)
        return e

    def put(self, e: dict | None, t=None, causes=None):
        """Append an event the effect core built (effects.py), at `t`."""
        if e is None:
            return None
        return self.add(e["kind"], e["payload"], parts=[(p["id"], p["role"]) for p in e["participants"]],
                        changes=[tuple(c[k] for k in ("entity", "path", "op", "before", "after")) for c in e["changes"]],
                        summary=e["summary"], vis=e["visibility"], loc=e.get("location_id"), t=t, causes=causes, salience=e["salience"])

    def code(self):
        return self.state["events"][-1]["code"]


def _hurt(w: _W, eid: str, amount: int, source: str, actor: str | None = None, condition: bool = False):
    """Harm through a damage event, never past 1 hp (only a confirmed risk can kill the PC; a gift never kills anyone)."""
    from . import effects as FXC
    e = w.put(FXC.harm(w.state, eid, amount, source, actor))
    if e is None:
        return None
    if condition:                                         # a command commits alone: its wound is made here, as the turn would
        from . import conditions as CDN
        made = CDN.from_damage(w.state, e, w.game.seed, flags=flags_of(w.game))
        if made and made["cid"] not in (w.state["entities"][eid].get("conditions") or {}):
            c = made["condition"]
            w.put(FXC.condition(w.state, eid, made["cid"], c, "damage", f"{c['kind']} ({c['site']}): damage",
                                loc=w.state["entities"][eid].get("loc")))
    return e


def _relate(w: _W, a: str, b: str, axis: str, delta: int, code: str, t=None):
    from . import effects as FXC
    if not delta:
        return None
    return w.put(FXC.relate(w.state, a, b, axis, delta, code, salience=1), t=t)


def _present(state: dict, loc: str, but=(), road: bool | None = None, tl=None, at: int | None = None) -> list[str]:
    """Who is at `loc`. While the PC is on the road (survival: canon keeps their `loc` at the place they set out from),
    nobody there is with them: nobody can be targeted, paid, frightened, read or seen by them, by any command. A caller
    that judged the moment itself (`road`, as the moonrise does after this turn's arrival) is the answer; the saved
    journey record, cleared only after the peoples step, is read only when no answer was given. With the turn's timeline
    `tl` and a minute `at` (the moonrise), who is there is who the timeline puts there at that minute (`npc_loc_at`), not
    where the turn's end leaves them: off-screen moves are staged at the end of the turn before this step runs."""
    from . import survival as SURV
    if road is None:
        road = any(e.get("type") == "pc" and e.get("loc") == loc and SURV.on_road(state, eid) for eid, e in state["entities"].items())
    if road:
        return []
    def there(eid, e):
        return (tl.npc_loc_at(eid, at) if tl is not None and at is not None else e.get("loc")) == loc
    return sorted(eid for eid, e in state["entities"].items() if e.get("type") == "npc" and there(eid, e)
                  and e.get("status", "alive") == "alive" and eid not in but)


def _reveal(w: _W, pc: str, witnesses: list[str], how: str, t=None):
    """The PC's people is seen for what it is: recorded on the PC; each witness is frightened and trusts them less."""
    if not witnesses:
        return
    w.add("author", {"entity": pc, "section": PE["revealed"]["section"], "patch": f"t{w.t if t is None else t} {how}: {' '.join(witnesses)}"},
          summary=PE["revealed"]["summary"], t=t)
    code = w.code()
    wn = PE["wolf_night"]
    for eid in witnesses:
        _relate(w, eid, pc, "fear", wn["seen_fear"], code, t)
        _relate(w, eid, pc, "trust", wn["seen_trust"], code, t)


def _roll(w: _W, game, pc: str, skill: str, why: str, index: int, cx: Ctx, t=None) -> str:
    """A check the engine makes for the PC (the moon, a temper): the same dice and bands as the referee; the event carries
    every modifier with its source code."""
    import hashlib
    from . import referee as REF
    from . import progression as PROG
    from .character import within_clamp
    st = w.state
    slot = game._dice_turn if getattr(game, "_dice_turn", None) is not None else w.turn   # a /review replacement rolls the superseded turn's own slot
    dice = REF.roll(game.seed, slot, index)
    p_mod, p_src = PROG.mod(st, pc, skill)
    s_mod, s_src = roll_mod(st, pc, skill, ctx=cx)
    s_mod = within_clamp(p_mod, s_mod) if s_mod else 0
    total = sum(dice) + REF.RF["difficulty_mod"]["standard"] + p_mod + s_mod
    band = REF.band_for(total)
    mods = ([{"src_code": p_src, "value": p_mod}] if p_mod else []) + ([{"src_code": s_src, "value": s_mod}] if s_mod else [])
    w.add("roll", {"check": f"{skill} ({why})"[:60], "difficulty": "standard", "mods": mods, "dice": dice, "band": band,
                   "seed": hashlib.sha256(f"{game.seed}:roll:{slot}:{index}".encode()).hexdigest()[:16]},
          parts=[(pc, "actor")], summary=f"{skill} check: {band}", vis="private", t=t)
    return band


def _claim(w: _W, statement: str, loc: str | None, kind: str, holders: list[str], t=None, sensitivity="local", route="witnessed"):
    n = 1 + max([int(k.split("-")[1]) for k in w.state.get("claims", {})] or [0])
    cid = f"CLM-{n:06d}"
    payload = {"id": cid, "statement": statement[:400], "truth": "true", "sensitivity": sensitivity, "kind": kind}
    if loc:
        payload["origin"] = {"place": loc, "t": w.t if t is None else t}
    from . import effects as FXC
    w.put(FXC.record_claim(w.state, payload, summary="something is known"), t=t)
    for h in holders:
        w.put(FXC.learns(w.state, h, cid, route, summary="someone knows"), t=t)
    return cid


# ---------- the turn's world step: new NPCs, first impressions, the PC's clocks ----------

def _beat(out, fact: str, plain: str):
    if out is None:
        return
    from . import mechanics as M
    n = len(out.beats) + 1
    out.beats.append(M.Beat(f"b{n}", "change", fact, plain))
    out.stop = f"b{n}"


def step(game, staged: dict, events: list, out, turn: int):
    """One world step a turn (turn.py, before injuries are made): peoples for NPCs created this turn (mixed campaigns),
    first impressions of the PC, and the PC's burdens on the clock. Returns (staged, events)."""
    pc = game.pc
    w = _W(game, staged, turn, events, raw=True, t=staged["clock"])
    flags = flags_of(game)
    if mixed(game):
        made = [e["payload"]["entity"]["id"] for e in events if e["kind"] == "create_entity"
                and e["payload"]["entity"].get("type") == "npc"]
        if made:
            def make(st, kind, payload, summary):
                w.state = st
                e = w.add(kind, payload, summary=summary)
                return w.state, e
            w.state, _ = npc_events(w.state, game.region, game.seed, made, make)
    if not _rec(w.state, pc):
        return w.state, w.events
    _impressions(game, w, flags)
    _clock(game, w, out, flags)
    return w.state, w.events


def tail(game, staged: dict, events: list, out, turn: int, since: int):
    """Time the turn's later steps added after this module's own step (survival's forced sleep or collapse): the clocks that
    run on time (sunlight, the night's mending, the full moon) are checked over [since, now] too, so an exhausted wolf
    asleep across a moonrise still changes. Nothing earlier is looked at again."""
    w = _W(game, staged, turn, events, raw=True, t=staged["clock"])
    if staged["clock"] <= since or not _rec(w.state, game.pc):
        return w.state, w.events
    _clock(game, w, out, flags_of(game), since=since)
    return w.state, w.events


def _impressions(game, w: _W, flags):
    pc = game.pc
    if not flags.get("prejudice"):
        return
    before = game.state["relationships"]
    here = w.state["entities"][pc].get("loc")
    atom = _species_atom(w.state, pc)
    if not atom:
        return
    for eid in _present(w.state, here):
        if f"{eid}|{pc}" in before:
            continue
        for axis, steps in sorted(impression(w.state, eid, pc, flags, game.region, game.seed).items()):
            _relate(w, eid, pc, axis, steps, atom["code"])


def _sunlit_minutes(game, tl, t0: int, t1: int) -> int:
    """Minutes of [t0, t1) the PC spent under the open, uncovered daytime sky. Where the PC was (a place's own sky, a walk,
    the road, a bed under a roof on the way) is the turn's timeline's answer (`timeline.Timeline.open_sky_at`), the one
    every reader shares; the day part and the weather are judged here, five minutes at a time."""
    covered = PE["weather"]["covered"]
    day = PE["day_parts"]["day"]
    n = 0
    t = t0
    while t < t1 and n < 2 * cal.MIN_PER_DAY:
        if cal.date(t)["part"] in day and cal.weather(game.seed, cal.day(t))["state"] not in covered and tl.open_sky_at(t):
            n += min(5, t1 - t)
        t += 5
    return n


def _sun_ticks(game, tl, t0: int, t1: int, every: int) -> list[int]:
    """The instants of the sun's ticks over [t0, t1): tick k falls in the five minutes where the sunlit minutes first
    pass (k - 1) * every, so their number is the ceiling `_clock` charges."""
    covered = PE["weather"]["covered"]
    day = PE["day_parts"]["day"]
    n, out, t = 0, [], t0
    while t < t1 and n < 2 * cal.MIN_PER_DAY:
        if cal.date(t)["part"] in day and cal.weather(game.seed, cal.day(t))["state"] not in covered and tl.open_sky_at(t):
            n += min(5, t1 - t)
            while n > len(out) * every:
                out.append(t)
        t += 5
    return out


def owed_sun(game, staged: dict, events: list, out, turn: int):
    """The sun the hp floor kept `_clock` from charging (`out.sun_owed`), charged now that the conditions step has healed:
    each owed tick, in time order, only against the hp a heal of this turn gave back at or before its instant (a heal's
    `t_end`), less what earlier owed ticks took. Nothing is owed when nothing was blocked."""
    owed = getattr(out, "sun_owed", None)
    if not owed:
        return staged, events
    out.sun_owed = None
    pc = game.pc
    heals = sorted((e["t_end"], e["payload"].get("amount", 0)) for e in events
                   if e["kind"] == "heal" and e["payload"].get("entity") == pc)
    amount = 0
    for tick in owed["ticks"]:
        back = sum(a for t, a in heals if t <= tick)
        if back - amount >= owed["per"]:
            amount += owed["per"]
    if amount <= 0:
        return staged, events
    w = _W(game, staged, turn, events, raw=True, t=staged["clock"])
    if _hurt(w, pc, amount, owed["source"]):
        _beat(out, "direct sunlight burns the PC's skin: blisters rise and the pain is real; shade is needed now",
              "The sunlight burns you. You need shade.")
    return w.state, w.events


def _timeline(game, st0: dict, w, out=None):
    """The turn's timeline (runtime/timeline.py) as this module reads it: the start state, the state and events as staged
    now, and the action's journey plan (survival saves the journey last, so the plan is the end of the turn's answer)."""
    from . import survival as SURV
    from . import timeline as TL
    return TL.build(st0, w.state, w.events, game.pc, getattr(out, "survival_plan", None), region=game.region,
                    survival=SURV.active(game))


def _clock(game, w: _W, out, flags, since=None):
    pc = game.pc
    st0 = game.state
    t0, t1 = (st0["clock"] if since is None else since), w.state["clock"]
    here = w.state["entities"][pc].get("loc")
    tl = _timeline(game, st0, w, out)                      # one account of where the PC was, built once for this pass
    if since is None and out is not None:
        out.sun_owed = None
    # sunlight on the clock
    for fid, x in has_fx(w.state, pc, "exposure", flags):
        mins = _sunlit_minutes(game, tl, t0, t1)
        if mins > 0:
            # the cap is the TURN's: the tail (a forced sleep's hours) is a second pass of this clock in the same turn, so
            # it charges only what the step's pass left under the cap (a turn never burns past max_per_turn)
            per = x.get("amount", 1)
            cap = PE["sun"]["max_per_turn"] * per
            charged = sum(e["payload"].get("amount", 0) for e in w.events if e["kind"] == "damage"
                          and e["payload"].get("entity") == pc and e["payload"].get("source") == x["source"])
            every = lv(x["every_minutes"], flags)
            amount = min(cap - charged, min(PE["sun"]["max_per_turn"], -(-mins // every)) * per)
            hurt = _hurt(w, pc, amount, x["source"]) if amount > 0 else None
            if hurt:
                _beat(out, "direct sunlight burns the PC's skin: blisters rise and the pain is real; shade is needed now",
                      "The sunlight burns you. You need shade.")
            got = hurt["payload"]["amount"] if hurt else 0
            if since is None and out is not None and amount > got:
                # the hp floor blocked the rest: it is owed, tick by tick, and charged after the conditions step only
                # against hp a heal gave back before each tick (owed_sun), as the same wait split at the heal would
                ticks = _sun_ticks(game, tl, t0, t1, every)
                first = -(-got // per)
                out.sun_owed = {"source": x["source"], "per": per, "ticks": ticks[first:first + -(-(amount - got) // per)]}
    # a fed night-walker mends overnight: fed or not is judged at each dawn, not at the turn's end, so one long wait mends
    # on the same nights as the same time waited in short steps
    for d in range(t0 // cal.MIN_PER_DAY, t1 // cal.MIN_PER_DAY + 1):
        dawn = d * cal.MIN_PER_DAY + 300
        if t0 < dawn <= t1 and any(x["kind"] == "night_mending" for _, _, fx in traits(w.state, pc, flags, now=dawn) for x in fx):
            for cid, c in sorted((w.state["entities"][pc].get("conditions") or {}).items()):
                if c.get("status") == "active" and c["kind"] != "grave wound" and c["heals_t"] > dawn:
                    from . import effects as FXC, conditions as CDN
                    lower = _one_severity_down(c)          # it closes ONE severity: a wound becomes a bruise; a bruise closes
                    after = dict(c, kind=lower, heals_t=dawn + min(c["heals_t"] - dawn, int(CDN.SEVERITIES[lower]["days"] * 1440))) \
                        if lower else dict(c, heals_t=dawn)
                    w.put(FXC.condition(w.state, pc, cid, after, "rested",
                                        f"{c['kind']} ({c['site']}): mends in the night", loc=here), t=dawn)
    # the full moon
    for fid, x in has_fx(w.state, pc, "forced", flags):
        if x["trigger"] == "full_moon_rise":
            for d in range(t0 // cal.MIN_PER_DAY, t1 // cal.MIN_PER_DAY + 1):
                rise = d * cal.MIN_PER_DAY + cal.moon(d)["rise"]
                if cal.moon(d)["full"] and t0 < rise <= t1:
                    _moonrise(game, w, out, flags, x, d, rise, tl)
        elif x["trigger"] in ("provoked", "insulted_before_witnesses") and since is None:
            _temper(game, w, out, flags, x)
    if since is not None:
        return                                              # the rest is judged once, over the action's own interval
    # a broken promise felt from afar
    if any(x["what"] == "broken_promise" for _, x in has_fx(w.state, pc, "reveal", flags)):
        for iid, i in sorted(w.state.get("open_items", {}).items()):
            if i.get("counterparty") == pc and i.get("status") == "broken" and (st0.get("open_items", {}).get(iid) or {}).get("status") == "open":
                who = w.state["entities"].get(i["holder"], {}).get("name", "someone")
                _beat(out, f"the PC feels it the moment it happens: {who} has broken a promise made to them", f"You feel it: {who} has broken their promise to you.")
    # a need newly unmet
    for fid, x in has_fx(w.state, pc, "need", flags):
        if need_days(w.state, pc, x, flags) > 0 and need_days(st0, pc, x, flags, t0) == 0:
            name = next((f["name"] for f in SPECIES[species_of(w.state, pc)]["traits"]["burdens"] if f["id"] == fid), fid)
            _beat(out, f"the PC's need comes on: {name.lower()}; everything is harder until it is met",
                  f"{name}: the need has come on, and everything is harder until it is met.")


def _moonrise(game, w: _W, out, flags, x, d: int, rise: int, tl):
    """The change at the full moon's rise, judged where the turn's timeline puts the PC at that minute: the place `loc`
    names then (not the staged end of the turn) and whether they were on the road (then nobody at that place sees it)."""
    pc = game.pc
    here, road = tl.loc_at(rise), tl.on_road_at(rise)
    cx = Ctx(w.state, pc, flags=flags, region=game.region, seed=game.seed, now=rise, loc=here, road=road)
    if any(holds(c, cx) for c in x.get("unless", [])):
        how = "restrained" if holds("restrained", cx) else "far from people"
        w.add("author", {"entity": pc, "section": "moon", "patch": f"d{d}: the change came, {how}; no one was harmed"},
              summary="the full moon", t=rise)
        _beat(out, f"the full moon rises and the change comes; the PC is {how} and rides it out until dawn",
              f"The full moon rises and the change takes you; {how}, you ride it out until dawn.")
        return
    band = _roll(w, game, pc, "endure", "the full moon", 4700 + d % 200, cx, t=rise)
    _reveal(w, pc, [] if road else _present(w.state, here, road=road, tl=tl, at=rise), "the change at moonrise", t=rise)
    if band != "failure":
        w.add("author", {"entity": pc, "section": "moon", "patch": f"d{d}: the change came; you kept hold of your mind"},
              summary="the full moon", t=rise)
        _beat(out, "the full moon rises and the change tears through the PC; they keep hold of their own mind through the night",
              "The full moon rises and the change tears through you, but you keep hold of your mind.")
        return
    from .world import _rand
    from . import region as R
    table = PE["wolf_night"]["outcomes"]
    r = _rand(game.seed, "wolf_night", d) * sum(wt for _, wt in table)
    pick = table[-1][0]
    for name, wt in table:
        if r < wt:
            pick = name
            break
        r -= wt
    from . import survival as SURV
    if pick != "hurt" and road:
        # On the road canon keeps `loc` at the place the PC set out from: the wolf runs open country there, so no town,
        # no owner and no resident is touched or taught anything (PR #6 review: full-moon consequences on a journey).
        w.add("author", {"entity": pc, "section": "moon", "patch": f"d{d}: the wolf had the night on the road"},
              summary="the full moon", t=rise)
        _beat(out, "the full moon rose on the road and the wolf took the PC's mind; it ran the open country, far from any town, unseen",
              "The wolf ran the open country until dawn, far from any town; no one saw it.")
        return
    try:
        sett = R.settlement_of(game.region, here)
    except KeyError:
        sett = None
    town = sett["name"] if sett else "the place"
    folk = []
    if sett:
        ids = {s["id"] for s in sett.get("sites", [])} | {sett["id"]}
        folk = sorted(eid for eid, e in w.state["entities"].items() if e.get("type") == "npc" and e.get("home_loc") in ids
                      and e.get("status", "alive") == "alive" and e.get("role") != "child")
    text = PE["wolf_night"]["texts"][pick]
    if pick == "hurt":
        _hurt(w, pc, 2, "a night as the wolf")
    elif pick == "fright":
        _claim(w, f"A great wolf ran the lanes of {town} on the night of the full moon.", here, "rumour", folk[:2], t=rise)
        for eid in _present(w.state, here, road=road, tl=tl, at=rise):   # who was there at the rise, as the timeline has it
            _relate(w, eid, pc, "fear", 1, w.code(), rise)
    elif pick == "livestock":
        owner = next((e for e in folk if w.state["entities"][e].get("role") in ("farmer", "drover", "stallholder")), folk[0] if folk else None)
        _claim(w, f"An animal was killed in a broken pen in {town} on the full-moon night, and its owner wants to know who.", here,
               "rumour", [owner] if owner else [], t=rise)
    else:
        _claim(w, f"A door and a fence were torn apart in {town} on the full-moon night.", here, "rumour", folk[:1], t=rise)
    w.add("author", {"entity": pc, "section": "moon", "patch": f"d{d}: the wolf had the night ({pick})"}, summary="the full moon", t=rise)
    _beat(out, f"the full moon rose and the wolf took the PC's mind; by dawn: {text}", text)


_PROVOKE_ACTS = {"insult", "threaten", "threat", "rebuke", "mock"}


def _temper(game, w: _W, out, flags, x, after_speech: bool = False) -> str:
    """The temper check. At the world step it reads blows and any provoking words already in the turn's events; after the
    narration has recorded the NPCs' own lines (`after_speech`, see `speech_step`) it reads those lines only. One check a
    turn either way: a roll already made this turn (the step's, for a blow) is never made again. Returns the plain line the
    player is told when the temper is up, else ''."""
    pc = game.pc
    if any(f"t{w.turn} " in ln for ln in _lines(w.state, pc, "moods")):
        return ""
    if any(e["kind"] == "roll" and "keeping one's temper" in str(e["payload"].get("check", "")) and e.get("turn") == w.turn
           for e in w.events):
        return ""
    struck = not after_speech and any(e["kind"] == "damage" and e["payload"].get("entity") == pc and
                                      any(p["role"] == "actor" and p["id"] != pc for p in e["participants"]) for e in w.events)
    insulted = [e for e in w.events if e["kind"] == "utterance" and e["payload"].get("listener") == pc
                and e["payload"].get("act") in _PROVOKE_ACTS]
    here = w.state["entities"][pc].get("loc")
    if x["trigger"] == "insulted_before_witnesses":
        hit = bool(insulted) and len(_present(w.state, here)) >= 2
    else:
        hit = struck or bool(insulted)
    if not hit:
        return ""
    cx = Ctx(w.state, pc, flags=flags, region=game.region, seed=game.seed, now=w.t, loc=here)
    band = _roll(w, game, pc, "endure", "keeping one's temper", 4800, cx)
    if band == "failure":
        until = w.t + PE["seething"]["minutes"]
        w.add("author", {"entity": pc, "section": "moods", "patch": f"t{w.turn} seething until {until}"}, summary="temper up")
        _beat(out, "the PC's temper is up: backing down will cost them; for the next hour everything but a fight comes harder",
              "Your temper is up. For the next hour, everything but a fight comes harder.")
        return "Your temper is up. For the next hour, everything but a fight comes harder."
    return ""


def speech_step(game, staged: dict, events: list, turn: int):
    """After the narration has recorded what the NPCs said (turn.record_speech): words aimed at the PC that provoke
    (an insult, a threat, a rebuke) put a provoked temper to its check, decided by the committed utterance's act, never by
    the prose. The events join the turn's own commit. Returns (staged, events, note): the narration is already written, so
    a temper that came up is told in the turn's note."""
    pc = game.pc
    w = _W(game, staged, turn, events, raw=True, t=staged["clock"])
    if not _rec(w.state, pc):
        return w.state, w.events, ""
    if not any(e["kind"] == "utterance" and e["payload"].get("listener") == pc and e["payload"].get("act") in _PROVOKE_ACTS
               for e in w.events):
        return w.state, w.events, ""
    flags, note = flags_of(game), ""
    for fid, x in has_fx(w.state, pc, "forced", flags):
        if x["trigger"] in ("provoked", "insulted_before_witnesses"):
            note = _temper(game, w, None, flags, x, after_speech=True) or note
    return w.state, w.events, note


# ---------- the campaign's start: NPC peoples, their regard for each other, the shared history ----------

def creation_events(state: dict, region: dict, seed, recorded_at: str) -> list:
    """Turn-0 events after everything else (a `peoples: mixed` campaign): a people for every NPC, NPC-to-NPC regard where
    the seed made a relationship, and the shared history as claims held by people of the peoples it names."""
    class _G:
        now_fn = staticmethod(lambda: recorded_at)
    w = _W(_G(), state, 0, raw=False)

    def make(st, kind, payload, summary):
        w.state = st
        e = w.add(kind, payload, summary=summary, salience=0)
        return w.state, e
    npcs = [eid for eid, e in state["entities"].items() if e.get("type") == "npc"]
    w.state, _ = npc_events(w.state, region, seed, npcs, make)
    from .project import _open_atom
    for key in sorted(state["relationships"]):
        a, b = key.split("|")
        if a not in npcs or b not in npcs:
            continue
        sa, sb = species_of(w.state, a) or "human", apparent(w.state, b)
        att = SPECIES[sa]["relations"].get(sb, {}).get("attitude", 0) if sa != sb else 0
        atom = _open_atom(w.state, a, f"prose.{NPC['section']}")
        if att and atom:
            _relate(w, a, b, PE["impression"]["axis"], att, atom["code"])
    for h in SP["history"]:
        holders = [eid for eid in sorted(npcs) if apparent(w.state, eid) in h["between"]][: NPC["history_holders"]]
        if holders:
            _claim(w, f"{h['name'][:1].upper() + h['name'][1:]}, some {h['years_ago']} years ago: {h['what']}", None, "history",
                   holders, sensitivity="public", route="innate")   # a people's own story
    return w.events


# ---------- what the player sees ----------

def sheet_lines(game) -> list[str]:
    st, pc = game.state, game.pc
    rec = _rec(st, pc)
    if not rec or rec["species"] not in SPECIES:
        return []
    flags = flags_of(game)
    out = []
    names = {f["id"]: f["name"] for f in SPECIES[rec["species"]]["traits"]["features"] + SPECIES[rec["species"]]["traits"]["burdens"]}
    for fid, x in has_fx(st, pc, "need", flags):
        days = need_days(st, pc, x, flags)
        if days:
            stops = ", ".join(names.get(i, i) for i in x.get("disables", []))
            out.append(f"{names[fid]}: unmet for {days} day(s); rolls come harder" + (f", and {stops} have stopped" if stops else "")
                       + (". /feed <someone willing>, /feed <someone> pay, or /feed animal." if x["satisfied_by"] == "feed" else "."))
    gifts = []
    for fid, x in has_fx(st, pc, "daily", flags):
        n = D.daily_uses(game, x["uses"])
        gifts.append(f"{names[fid]} {max(0, n - uses_today(st, pc, x['id'], st['clock']))} of {n} left today (/gift {x['id']})")
    if gifts:
        out.append("Gifts: " + "; ".join(gifts) + ".")
    if any(x["trigger"] == "full_moon_rise" for _, x in has_fx(st, pc, "forced", flags)):
        nf = cal.next_full(cal.day(st["clock"]))
        out.append(f"The moon is {cal.moon(cal.day(st['clock']))['phase']}; the next full moon rises on day {nf + 1}. /restrain to be chained that night.")
    for _, x in has_fx(st, pc, "reveal", flags):
        if x["what"] == "weather_ahead":
            out.append(f"The wind says tomorrow will be {cal.weather(game.seed, cal.day(st['clock']) + 1)['state']}.")
    if revealed(st, pc):
        out.append("Some have seen what you are.")
    return out


def place_lines(game, loc_id: str) -> list[str]:
    st, pc = game.state, game.pc
    if not _rec(st, pc):
        return []
    flags = flags_of(game)
    out = []
    what = {x["what"] for _, x in has_fx(st, pc, "reveal", flags)}
    kind = st["entities"].get(loc_id, {}).get("kind")
    if "consecrated" in what:
        out.append("A prickle under your skin: this ground is consecrated." if kind in PLACES["consecrated"] else "No prickle: nothing hallowed here.")
    if "weather_ahead" in what:
        out.append(f"The wind says tomorrow will be {cal.weather(game.seed, cal.day(st['clock']) + 1)['state']}.")
    if "npc_mood" in what:
        from . import affect as AFF
        for eid in _present(st, loc_id):
            env = AFF.envelope(st, eid, st["clock"], pc, True)
            r = st["relationships"].get(f"{eid}|{pc}") or {}
            mood = env.get("top")
            turned = (r.get("trust", 0) < 0 or r.get("resentment", 0) > 0)
            if mood in ("fear", "anger", "resentment", "contempt") or turned:
                from . import codex as CDX
                out.append(f"You read {CDX.label(game, eid)}: " + (f"{mood}" if mood else "") + (", and turned against you" if turned else "") + ".")
    inv = invite_note(game, loc_id)
    if inv:
        out.append(inv)
    return out


def invite_note(game, loc_id: str) -> str | None:
    site = game.state["entities"].get(loc_id, {}) | {"id": loc_id}
    ok, why = threshold(game.state, game.pc, site, flags_of(game))
    return None if ok else why[:1].upper() + why[1:] + "."


def thing_lines(game, key: str) -> list[str]:
    st, pc = game.state, game.pc
    if not any(x["what"] == "item_value" for _, x in has_fx(st, pc, "reveal", flags_of(game))):
        return []
    e = st["entities"].get(key) if key.startswith("ITM-") else None
    if e and e.get("value") is not None:
        return [f"Your eye for made things: worth {e['value']} copper" + (f", {e['quality']} work" if e.get("quality") else "") + "."]
    from .world import ECON
    base = ECON.get("base_price", {}).get(key) if isinstance(ECON.get("base_price"), dict) else None
    return [f"Your eye for made things: worth about {base} copper each."] if base else []


# ---------- commands: /gift, /feed, /restrain ----------

HELP = ("Your people: /gift <gift> [who or words] uses a once-a-day gift; /feed <who> (willing), /feed <who> pay, or /feed animal "
        "answers the thirst; /restrain has you chained for tonight's full moon.")


def _commit(game, w: _W, text: str, request_id):
    from .turn import TurnResult
    from . import safety as SAFE
    if w.events and (refused := SAFE.guard_commit(game, w.events)) is not None:   # phase 49 backstop: never a child
        return refused
    if w.events:
        game.commit_batch("people", w.events, w.state, request_id=None, turn=w.turn, scene_text="", segments=[],
                          scene_meta={"kind": "correction"}, usage=[], response={"kind": "command", "text": text}, answers=request_id)
        game.memory.after_commit(w.triples)
        game.state = w.state
    return TurnResult("command", text)


def _match_present(game, words: str) -> str | None:
    from . import codex as CDX
    st, pc = game.state, game.pc
    low = words.strip().lower().removeprefix("the ")
    if not low:
        return None
    for eid in _present(st, st["entities"][pc]["loc"]):
        e = st["entities"][eid]
        names = {e["name"].lower(), (e.get("short") or "").lower(), (e.get("role") or "").lower(), CDX.label(game, eid).lower().removeprefix("the ")}
        if low in names or any(low.startswith(n) and n for n in names if len(n) > 2):
            return eid
    return None


def command(game, cmd: str, arg: str, request_id=None):
    from .turn import TurnResult
    st, pc = game.state, game.pc
    if not _rec(st, pc):
        return TurnResult("command", "Nothing about your people needs that. " + HELP)
    flags = flags_of(game)
    w = _W(game, st, game.store.last_turn() + 1, raw=False)
    if cmd == "gift":
        return _gift(game, w, flags, arg, request_id)
    if cmd == "feed":
        return _feed(game, w, flags, arg, request_id)
    if cmd == "restrain":
        if not any(x["trigger"] == "full_moon_rise" for _, x in has_fx(st, pc, "forced", flags)):
            return TurnResult("command", "Nothing in you needs chaining.")
        d = st["clock"] // cal.MIN_PER_DAY
        w.add("author", {"entity": pc, "section": PE["moon"]["restrain_section"], "patch": f"d{d} chained"}, summary="chained for the night")
        return _commit(game, w, "You see to the chains for tonight. If the moon is full, the change will come and go with no one hurt.", request_id)
    return TurnResult("command", HELP)


def _one_severity_down(c: dict) -> str | None:
    """The severity below this condition's own, or None for the lightest (it has nothing lower to become)."""
    from . import conditions as CDN
    order = [s["name"] for s in CDN.CD["severity"]]
    i = order.index(c["kind"]) if c["kind"] in order else 0
    return order[i - 1] if i > 0 else None


def _gift(game, w: _W, flags, arg: str, request_id):
    from .turn import TurnResult
    st, pc = game.state, game.pc
    gid, _, rest = arg.strip().partition(" ")
    gid = gid.lower().replace("-", "_")
    rec = _rec(st, pc)
    sp = SPECIES[rec["species"]]["traits"]
    names = {f["id"]: f["name"] for f in sp["features"] + sp["burdens"]}
    dailies = {x["id"]: (fid, x) for fid, x in has_fx(st, pc, "daily", flags)}
    if gid not in dailies:
        byname = {names[fid].lower().replace(" ", "_"): k for k, (fid, _) in dailies.items()}
        gid = byname.get(gid, gid)
    if gid not in dailies:
        have = ", ".join(sorted(dailies)) or "none"
        return TurnResult("command", f"You have no such gift. Yours: {have}.")
    fid, x = dailies[gid]
    now = st["clock"]
    limit = D.daily_uses(game, x["uses"])
    if uses_today(st, pc, gid, now) >= limit:
        return TurnResult("command", f"{names[fid]} is spent for today ({limit} of {limit}); it comes back tomorrow.")
    eff = x["effect"]
    here = st["entities"][pc]["loc"]
    until, extra, words, text = now + int(eff.get("minutes", 1)), "", "", ""
    if eff["type"] == "boon":
        extra = " skills " + ",".join(eff["skills"])
        text = f"{names[fid]}: for the next {eff['minutes']} minutes, {' and '.join(eff['skills'])} come easier."
    elif eff["type"] == "heal_step":
        open_ = [(cid, c) for cid, c in sorted((st["entities"][pc].get("conditions") or {}).items())
                 if c.get("status") == "active" and c["kind"] != "grave wound"]
        if not open_:
            return TurnResult("command", "Nothing on you needs mending that the touch can reach (a grave wound is beyond it).")
        from . import conditions as CDN
        order = [s["name"] for s in CDN.CD["severity"]]
        cid, c = max(open_, key=lambda kv: order.index(kv[1]["kind"]))
    elif eff["type"] == "glamour":
        from . import continuity as CT
        from . import security as SEC
        words = SEC.clean_field(rest, 80).rstrip(". ")
        if not words or not CT.value_ok(words, "appearance", ()):
            return TurnResult("command", "Say what the glamour shows, in plain words of a look: /gift glamour green eyes and copper hair.")
        text = f"For an hour, strangers see: {words}. It fools the eye, not the touch."
    elif eff["type"] == "singe":
        target = _match_present(game, rest) if rest.strip() else None
        if rest.strip() and not target:
            return TurnResult("command", "No one by that name is within reach.")
        text = "A gout of hot breath: enough to light a fire." if not target else ""
    w.add("author", {"entity": pc, "section": "gifts", "patch": f"{gid} d{now // cal.MIN_PER_DAY} t{now} until {until}{extra}"
                     + (f" :: {words}" if words else "")}, summary=f"a gift used: {names[fid]}")
    code = w.code()
    if eff["type"] == "heal_step":
        from . import effects as FXC
        from . import conditions as CDN
        lower = _one_severity_down(c)
        if lower:                                         # one severity down: it now mends on that severity's own time, never sooner
            kind = lower
            after = dict(c, kind=kind, heals_t=now + min(max(0, c["heals_t"] - now), int(CDN.SEVERITIES[kind]["days"] * 1440)))
        else:                                             # already the lightest: the touch halves what remains, and rest does the rest
            kind = c["kind"]
            after = dict(c, heals_t=now + int(max(0, c["heals_t"] - now) * CDN.CD["treated_factor"]))
        w.put(FXC.condition(w.state, pc, cid, after, "rested", f"{c['kind']} ({c['site']}): eased by a touch", loc=here))
        text = (f"Your touch eases the {c['kind']} ({c['site']}) to a {kind}; with rest it mends." if kind != c["kind"] else
                f"Your touch eases the {c['kind']} ({c['site']}); with rest it mends sooner.")
    elif eff["type"] == "singe" and target:
        label = st["entities"][target]["name"] if target in game.met else f"the {st['entities'][target].get('role') or 'stranger'}"
        _relate(w, target, pc, "fear", 1, code)           # a gift is no attack: harm to someone else goes through a fight
        text = (f"Your breath singes the air beside {label}, who is frightened but unhurt. "      # (asked first, settled as one)
                "To do them harm, attack them in play.")
    if eff.get("reveals"):
        _reveal(w, pc, _present(w.state, here), names[fid].lower())
        if _present(w.state, here):
            text += " Everyone here has seen what you are."
    return _commit(game, w, text, request_id)


def _feed(game, w: _W, flags, arg: str, request_id):
    from .turn import TurnResult
    st, pc = game.state, game.pc
    needs = [x for _, x in has_fx(st, pc, "need", flags) if x["satisfied_by"] == "feed"]
    if not needs:
        return TurnResult("command", "Nothing in you needs that.")
    F = PE["feed"]
    now = st["clock"]
    here = st["entities"][pc]["loc"]
    a = arg.strip()
    pay = bool(re.search(r"\b(?:pay|paid|for coin|for copper)\b", a, re.I))
    who_words = re.sub(r"\b(?:pay|paid|for coin|for copper|from|on)\b", " ", a, flags=re.I).strip()
    every = lv(needs[0]["every_days"], flags)
    if re.search(F["words"], a, re.I) and not _match_present(game, who_words):
        kind = st["entities"][here].get("kind")
        try:
            from . import region as R
            skind = R.settlement_of(game.region, here).get("kind")
        except KeyError:
            skind = None
        from . import survival as SURV
        on_road = SURV.on_road(st, pc)            # a journey is open: the PC is on the open road, not at the inn they left
        if not on_road and kind not in F["animal_places"] and skind not in F["animal_places"]:
            return TurnResult("clarify", "There is no animal here to drink from. Try a village, a market or the open road.")
        w.add("author", {"entity": pc, "section": "fed", "patch": f"fed t{now} by an animal holds {F['animal_holds_days']}"},
              summary="the thirst answered")
        return _commit(game, w, f"You drink from an animal. It answers the thirst, poorly: it holds a day, not {every}.", request_id)
    donor = _match_present(game, who_words)
    if not donor:
        return TurnResult("clarify", "Whose blood? Name someone here who is willing (/feed <who>), offer to pay (/feed <who> pay), or /feed animal.")
    r = st["relationships"].get(f"{donor}|{pc}") or {}
    willing = r.get("trust", 0) >= F["willing_trust"] or r.get("affection", 0) >= 1
    label = st["entities"][donor]["name"] if donor in game.met else f"the {st['entities'][donor].get('role') or 'stranger'}"
    paid = 0
    if not willing:
        hostile = r.get("trust", 0) < 0 or r.get("resentment", 0) > 0 or r.get("fear", 0) > 0
        if not pay:
            return TurnResult("clarify", f"{label[:1].upper() + label[1:]} has not agreed to that. Ask someone who trusts you, "
                                         f"offer to pay ({F['price_copper']} copper: /feed {who_words} pay), or /feed animal. Nothing is taken unwilling.")
        if hostile:
            return TurnResult("clarify", f"{label[:1].upper() + label[1:]} will not, for any price. Nothing is taken unwilling.")
        from . import psychology as PSY                    # a price is an offer: whether to take it is the donor's own decision
        d = PSY.decide(game.world(), donor, "help", sitting=now // cal.MIN_PER_DAY)
        if d.choice != "accept":
            return TurnResult("clarify", f"{label[:1].upper() + label[1:]} {d.say if d.choice == 'decline' else 'is not willing, not now'}. Nothing is taken unwilling.")
        have = st["entities"][pc].get("inventory", {}).get("copper", 0)
        if have < F["price_copper"]:
            return TurnResult("clarify", f"You have {have} copper; the price is {F['price_copper']}.")
        from . import effects as FXC
        paid = F["price_copper"]
        w.put(FXC.pay(w.state, pc, donor, paid, "blood", here, method="sale"))   # the donor is paid for what they give
    w.add("author", {"entity": pc, "section": "fed", "patch": f"fed t{now} by {donor} holds {every}"}, summary="the thirst answered")
    others = _present(w.state, here, but=(donor,))
    _reveal(w, pc, others, "drinking blood")
    text = f"{label[:1].upper() + label[1:]} gives a little blood" + (f" for {paid} copper" if paid else ", willingly") + \
        ". The thirst is answered." + (" Others here saw it." if others else "")
    return _commit(game, w, text, request_id)
