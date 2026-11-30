"""Off-screen life: everyone is busy with their own life, at no model cost (docs/systems/40_offscreen_life.md).

Level of detail:
* Stage: people present with the PC. Full speech plans and narration (phases 1-2).
* Near: the PC's settlement. Advanced every turn, a day at a time.
* Far: other settlements already peopled. Advanced analytically, on the PC's arrival, over every day since
  they were last simulated. Events keep their true times.
* Dormant: unvisited settlements. Peopled on first arrival (phase 27).

`advance` is one pure function of (state, town, day span, seed), so near and far are the same simulation. Splitting
a span anywhere gives the same world, and a property test checks that.

Each day it runs trade (phase 19) and personal agendas from rules/agendas.json: saving for an improvement,
courting, feuding, mending a quarrel, opening a stall. Agendas are chosen from traits. Each step is a deterministic,
dice-gated `agenda` event with preconditions. Completed steps that are newsworthy become town talk, so the player
hears that the baker got his oven.
"""
from __future__ import annotations

import copy
import json
import math
from pathlib import Path

from . import calendar as cal
from . import project
from . import safety as SAFE

ROOT = Path(__file__).resolve().parents[1]
AG = json.loads((ROOT / "rules" / "agendas.json").read_text())
DEMO = json.loads((ROOT / "rules" / "demography.json").read_text())
CT = DEMO["courtship"]                                  # D5: the pace of courtship


def _rand(seed, *k) -> float:
    from .world import _rand as r
    return r(seed, *k)


def _rel(view: dict, state: dict, a: str, b: str) -> dict:
    if (a, b) not in view:
        r = state.get("relationships", {}).get(f"{a}|{b}", {})
        view[(a, b)] = {"affection": r.get("affection", 0), "resentment": r.get("resentment", 0), "respect": r.get("respect", 0)}
    return view[(a, b)]


def _clamp(x: int) -> int:
    from .project import MECH
    c = MECH["relationship"]["clamp"]
    return max(-c, min(c, x))


def townsfolk(state: dict, region: dict, town: str) -> list[str]:
    from .world import _settlement
    return sorted(k for k, e in state["entities"].items() if e.get("type") == "npc" and e.get("status", "alive") == "alive"
                  and _settlement(region, e.get("home_loc") or e.get("loc") or "") == town)


def _tradeless(role: str | None) -> bool:
    """Whether a person has no trade to leave: nothing listed in role_sells, goods or services. An innkeeper sells no stock
    goods but keeps an inn, so it never counts (R5: an innkeeper used to open a stall and abandon the inn)."""
    from .world import ECON
    return not ECON["role_sells"].get(role or "")


def _sells(role: str | None) -> list[str]:
    from .world import ECON
    return [i for i in ECON["role_sells"].get(role or "", []) if i in ECON["stock_goods"]]


STOCK = json.loads((Path(__file__).resolve().parents[1] / "rules" / "stock.json").read_text())


def trade_day(npc: dict, inv: dict, role: str | None, d: int, seed, banned=(), sold_log: dict | None = None) -> dict:
    """One day of a trader's restocking and sales (phase 19), on a copy of their inventory. Goods in `banned` (a law
    the trader keeps, D6) are neither restocked nor sold; `sold_log` collects what was sold."""
    from .world import WR, price
    e = WR["economy"]
    top = e["max_stock"] + AG["improvement_stock_bonus"] * len(npc.get("improvements") or [])
    inv = dict(inv)
    coin = inv.get("copper", 0)
    from . import calendar as CALM                       # rotating stock by the calendar (rules/stock.json): market day, imports, seasons
    when = CALM.date(d * CALM.MIN_PER_DAY)
    market = when["weekday"] == STOCK["market_day"]
    for item in _sells(role):
        if item in banned:
            continue
        have = inv.get(item, 0)
        per_day = e["restock_per_day"] * (STOCK["market_day_restock_mult"] if market else 1)
        if item in STOCK["imported"] and not market or when["season"] not in STOCK["seasons"].get(item, [when["season"]]):
            per_day = 0                                  # imports wait for market day; a good out of season is not had
        add = min(per_day, top - have, coin // max(1, e["restock_cost"]))
        if add > 0:
            have += add
            coin -= add * e["restock_cost"]
        lo, hi = e["daily_sales"]
        sold = min(have, lo + int(_rand(seed, "sales", npc["id"], item, d) * (hi - lo + 1)))
        if sold:
            coin += sold * price({"inventory": {item: have}}, item)
            have -= sold
            if sold_log is not None:
                sold_log[item] = sold_log.get(item, 0) + sold
        if have != inv.get(item, 0) or item in inv:
            inv[item] = have
    if _sells(role):                                     # the town's money goes out as well as in: a trader's keep (rent, food)
        coin -= min(coin, AG["trader_upkeep"])
    if coin > AG["trader_wealth_cap"]:                   # the town's other trade is not simulated, so profits would
        coin -= math.ceil((coin - AG["trader_wealth_cap"]) * AG["surplus_spend_rate"])   # pile up forever: surplus is spent
    if coin != inv.get("copper", 0) or "copper" in inv:
        inv["copper"] = coin
    return inv


def _market(region: dict, town: str) -> str | None:
    from . import region as R
    try:
        return next((s["id"] for s in R.settlement_of(region, town)["sites"] if s.get("kind") == "market"), None)
    except KeyError:
        return None


def _partnered(v: dict, state: dict, x: str) -> bool:
    """Whether x is in a live partnership: a pointer to someone who has died no longer counts (the dead keep theirs)."""
    p = v["partner"][x]
    return bool(p) and (v["status"][p] if p in v["status"] else state["entities"].get(p, {}).get("status", "alive")) == "alive"


def _kin(state: dict, v: dict, a: str, b: str) -> bool:
    """Close kin by the recorded family links: parent and child, siblings (a shared parent), grandparent and grandchild."""
    ents = state["entities"]
    par = lambda x: set((v["parents"][x] if x in v["parents"] else ents.get(x, {}).get("parents")) or [])  # noqa: E731
    ea, eb = ents.get(a, {}), ents.get(b, {})
    blood = {"brother", "sister", "son", "daughter", "child", "mother", "father", "parent"}
    if (ea.get("kin_of") == b and ea.get("relation") in blood) or (eb.get("kin_of") == a and eb.get("relation") in blood):
        return True                                      # a narrated relative (codex dependant) is recorded as kin_of, not parents
    if ea.get("kin_of") and ea.get("kin_of") == eb.get("kin_of"):       # two siblings of one person, or two children of one person
        for grp in ({"brother", "sister"}, {"son", "daughter", "child"}):
            if ea.get("relation") in grp and eb.get("relation") in grp:
                return True
    pa, pb = par(a), par(b)
    if b in pa or a in pb or pa & pb:
        return True
    return bool({g for p in pa for g in par(p)} & {b}) or bool({g for p in pb for g in par(p)} & {a})


def marital_status(state: dict, k: str) -> str:
    """D5: married, engaged, widowed, divorced, uninterested or single, read from canon fields: a living partner; a
    courtship at the `engaged` stage (held by either of the pair); the late partner (`widow_of`, or a seeded
    `former_partner` who died); a parting; a `disposition` against marrying."""
    ents = state["entities"]
    e = ents[k]
    p = e.get("partner")
    if p and ents.get(p, {}).get("status", "alive") == "alive":
        return "married"
    if _engaged(k, {x: y.get("agenda") for x, y in ents.items() if y.get("type") == "npc" and y.get("status", "alive") == "alive"}):
        return "engaged"
    former = (e.get("former_partner") or {}).get("end")
    if p or e.get("widow_of") or former == "death":
        return "widowed"
    if former == "parted":
        return "divorced"
    return "uninterested" if e.get("disposition") == "uninterested" else "single"


def _engaged(k: str, agendas: dict) -> bool:
    """Whether k is betrothed: their own courtship, or someone's courtship of them, has reached the `engaged` stage."""
    a = agendas.get(k) or {}
    if a.get("kind") == "court" and a.get("stage") == "engaged":
        return True
    return any((x or {}).get("kind") == "court" and x.get("target") == k and x.get("stage") == "engaged" for x in agendas.values())


def _spoken_for(v: dict, x: str) -> bool:
    """D5: someone already courting, or betrothed, is not free to be courted (nor to court a second person)."""
    a = v["agenda"].get(x) or {}
    return a.get("kind") == "court" or _engaged(x, v["agenda"])


def _late_partner_day(state: dict, v: dict, x: str) -> int | None:
    """The day x was widowed, for mourning: a seeded late partner's recorded day, else the day the partner's death
    entered canon (the status atom), else today if they died in this very advance (not yet in canon)."""
    dead = v["widow_of"].get(x) if x in v["widow_of"] else state["entities"].get(x, {}).get("widow_of")
    if dead:
        if dead in v.get("died", {}):
            return v["died"][dead]                       # died within this advance, on the day the advance noted
        if state["entities"].get(dead, {}).get("status") != "dead":
            return None                                  # not seen to die: the caller treats it as today
        from .project import _open_atom
        a = _open_atom(state, dead, "status")
        return a["valid_from"] // cal.MIN_PER_DAY if a else 0
    f = state["entities"].get(x, {}).get("former_partner") or {}
    return f.get("day") if f.get("end") == "death" else None


def _mourning(state: dict, v: dict, x: str, d: int | None) -> bool:
    if d is None:
        return False
    dead = v["widow_of"].get(x) if x in v["widow_of"] else state["entities"].get(x, {}).get("widow_of")
    day = _late_partner_day(state, v, x)
    if dead and day is None:
        return True                                      # widowed in this advance
    return day is not None and d - day < CT["mourning_days"]


def _history(state: dict, v: dict, x: str) -> str:
    """single, widowed or divorced, for the inclination to court again."""
    e = state["entities"].get(x, {})
    if (v["widow_of"].get(x) if x in v["widow_of"] else e.get("widow_of")) or (e.get("former_partner") or {}).get("end") == "death":
        return "widowed"
    return "divorced" if (e.get("former_partner") or {}).get("end") == "parted" else "single"


def inclination(npc: dict, tr: dict, history: str) -> float:
    """D5, individual choice: how minded a person is to court, from their history and temperament; 0 for someone
    not interested in marrying."""
    if npc.get("disposition") == "uninterested":
        return 0.0
    base = CT["inclination"].get(history, 1.0)
    return max(0.0, base * (1 + sum(w * tr.get(t, 0) for t, w in CT["inclination_trait"].items())))


def compatibility(a: dict, b: dict) -> float:
    """D5: how well two people suit, 0..1, from rules/demography.json `courtship.compatibility`:
    * traits: closeness on the listed temperament axes (each -2..2);
    * values: shared values when both have them recorded, else neutral;
    * circumstances: closeness in wealth and in age, and how their trades sit together.
    Each side is {traits, values, copper, age, role, trades}."""
    w = CT["compatibility"]
    axes = CT["trait_axes"]
    traits = 1 - sum(abs(a["traits"].get(t, 0) - b["traits"].get(t, 0)) for t in axes) / (4 * len(axes))
    va, vb = set(a.get("values") or []), set(b.get("values") or [])
    values = len(va & vb) / max(1, min(len(va), len(vb))) if va and vb else 0.5
    cw = CT["circumstances"]
    ca, cb = max(0, a.get("copper", 0)), max(0, b.get("copper", 0))
    wealth = (min(ca, cb) + 5) / (max(ca, cb) + 5)
    gap = AG["kinds"]["court"]["max_age_gap"]
    age = max(0.0, 1 - abs(a.get("age", 0) - b.get("age", 0)) / gap)
    trade = CT["trade"]["none"] if not (a.get("trades") and b.get("trades")) else \
        CT["trade"]["same"] if a.get("role") == b.get("role") else CT["trade"]["different"]
    circ = cw["wealth"] * wealth + cw["age"] * age + cw["trade"] * trade
    return round(w["traits"] * traits + w["values"] * values + w["circumstances"] * circ, 4)


def _age_floor(state: dict, eid: str, d) -> int | None:
    """The youngest this person can be, from the state alone (no seed): a stored birth day, or the youngest age of their
    role's band; None for anyone else. Used only when a caller gives no ages, so an unknown age stays ineligible."""
    from . import lifecourse as LCM
    e = state["entities"].get(eid) or {}
    day = d if d is not None else state.get("clock", 0) // cal.MIN_PER_DAY
    if e.get("born_day") is not None:
        return (day - e["born_day"]) // LCM.DPY
    if e.get("type") != "npc" or not e.get("role"):
        return None
    return LCM.LC["role_age"].get(e["role"], LCM.LC["role_age"]["default"])[0]


def _eligible(kind: str, eid: str, v: dict, state: dict, region: dict, town: str, folk: list[str], age_of=None, d=None) -> list[str | None]:
    """Possible targets (None for a solitary agenda); empty when the agenda does not fit this person now."""
    need = AG["kinds"][kind]["needs"]
    past = set(v["agenda_log"][eid] or [])
    if need == "seller":                                 # only while something is left to buy, and not straight after giving up
        things = AG["improvements"].get(v["role"][eid] or "", AG["improvements"]["default"])   # on one (SIM-05: the WLD5-19 rule)
        return [None] if _sells(v["role"][eid]) and any(t not in (v["improvements"][eid] or []) for t in things) \
            and DROPPED_SAVE not in past else []
    if need == "no_trade":                               # someone with half the stake already saved
        spec = AG["kinds"]["open_stall"]               # a town keeps its role mix: no civic role converts, and stalls are capped
        stalls = sum(1 for x in v["role"] if v["role"][x] == spec["role"] or (v["agenda"].get(x) or {}).get("kind") == "open_stall")
        return [None] if _tradeless(v["role"][eid]) and _market(region, town) and v["role"][eid] not in WATCH_ROLES \
            and v["role"][eid] not in spec["keep_roles"] and stalls < spec["max_stalls"] \
            and kind not in past and v["inv"][eid].get("copper", 0) * 2 >= AG["kinds"]["open_stall"]["cost"] else []   # a stall tried and dropped is not tried again at once (WLD5-19)
    if need == "unpartnered":
        if _partnered(v, state, eid) or state["entities"].get(eid, {}).get("disposition") == "uninterested" or _spoken_for(v, eid) \
                or _mourning(state, v, eid, d):
            return []                                    # D5: not minded to marry, already courting or betrothed, or in mourning
        spec = AG["kinds"][kind]                         # adults of a bearable age gap who are not close kin
        gap = age_of is not None
        if age_of is None:                               # no ages given: only the age the state alone proves (phase 49)
            age_of = lambda x: _age_floor(state, x, d)   # noqa: E731

        def adult(x) -> bool:                            # phase 49: unknown age, or under their own people's adult age, never courts or is courted
            a = age_of(x)
            return a is not None and a >= spec["min_age"] and SAFE.may_partner(a, a, state, x, x)
        if not adult(eid):
            return []
        return [t for t in folk if t != eid and not _partnered(v, state, t) and f"court:{t}" not in past and not _kin(state, v, eid, t)
                and state["entities"].get(t, {}).get("disposition") != "uninterested" and not _spoken_for(v, t)
                and not _mourning(state, v, t, d)
                and adult(t) and SAFE.may_partner(age_of(t), age_of(eid), state, t, eid)
                and (not gap or abs(age_of(t) - age_of(eid)) <= spec["max_age_gap"])]
    if need == "grudge":
        return [t for t in folk if t != eid and _rel(v["rel"], state, eid, t)["resentment"] >= 1 and f"{kind}:{t}" not in past
                and f"mend:{t}" not in past]
    return []


WATCH_ROLES = set(json.loads((ROOT / "rules" / "watch.json").read_text())["watch_roles"])
DROPPED_SAVE = "save_for:dropped"                       # the agenda log's mark of a saving plan given up unfinished


FIELDS = ("agenda", "agenda_log", "improvements", "role", "routine", "partner",
          "illness", "status", "parents", "children", "master", "heir_of", "widow_of", "born_day",       # lifecourse fields (phase 41)
          "jailed_until")                                                                               # D6: the cells


def _view(state: dict, folk: list[str]) -> dict:
    ents = state["entities"]
    v = {f: {k: copy.deepcopy(ents[k].get(f)) for k in folk} for f in FIELDS}
    for k in folk:
        v["status"][k] = v["status"][k] or "alive"
    v["inv"] = {k: dict(ents[k].get("inventory") or {}) for k in folk}
    v["rel"] = {}
    v["died"] = {}                                       # D5: deaths in this advance, by day (for mourning)
    return v


def newsworthy(state: dict, kind: str, about: str, target: str | None, at: int, pending=(), salience: float | None = None) -> bool:
    """Salience x people affected x novelty, against the threshold in rules/agendas.json. `pending` holds news already
    drafted in this span as (kind, about, target, at, fmt), so one long span and many short ones judge alike."""
    nw = AG["news"]
    window = nw["novelty_days"] * 1440
    recent = any(c.get("kind") == "news" and c.get("about") == about and c.get("deed") == kind
                 and at - (c.get("origin") or {}).get("t", -10 ** 9) < window for c in state.get("claims", {}).values()) or \
        any(p[0] == kind and p[1] == about and at - p[3] < window for p in pending)
    score = (salience or nw["salience"].get(kind, 1)) * (2 if target else 1) * (nw["stale_novelty"] if recent else 1.0)
    return score >= nw["news_at"]


class Cx:
    """Everything one advance knows while it runs: working views, the proposals so far, and helpers that keep every
    change against the value the previous proposal left (so the proposals apply cleanly in order)."""

    def __init__(self, state, region, town, seed, mode, pc, culture):
        from .personality import traits
        self.state, self.region, self.town, self.seed, self.mode, self.pc, self.culture = state, region, town, seed, mode, pc, culture
        self.folk = townsfolk(state, region, town)
        self.v = _view(state, self.folk)
        self.start_inv = {k: dict(self.v["inv"][k]) for k in self.folk}
        self.tr = {k: traits(state["entities"][k], seed) for k in self.folk}
        self.props: list[dict] = []
        self.pending: list[tuple] = []
        self.new_people: dict[str, dict] = {}
        self.ids: dict[str, int] = {}
        self.threads = {k: dict(e) for k, e in state["entities"].items() if e.get("type") == "thread" and (e.get("kind") in ("last_wish", "inheritance") or e.get("anchor"))}
        self.town_life = copy.deepcopy(state["entities"].get(town, {}).get("life_month"))
        from . import factions as FAC                  # factions homed here (phase 43): working views and stored values
        self.factions = FAC.homed(state, region, town)
        self.fv = {f: FAC.defaults(state["entities"][f] | {"_town": town}, seed) for f in self.factions}
        self.fstored = {f: {k: copy.deepcopy(state["entities"][f].get(k)) for k in FAC.FIELDS} for f in self.factions}
        t = state["entities"].get(town, {})
        self.fac_town = {"offices": copy.deepcopy(t.get("offices")), "laws": copy.deepcopy(t.get("laws"))}
        self.claim_n = max([int(k.split("-")[1]) for k in state.get("claims", {})] or [0])
        self.locs: dict[str, str] = {}                  # D6: where the watch has carried someone in this advance

    def new_claim(self) -> str:
        self.claim_n += 1
        return f"CLM-{self.claim_n:06d}"

    def faction_ev(self, fid, step, updates: dict, at, note=""):
        """A change to a faction's own state, each field against the value the last proposal stored."""
        ch = []
        for k, new in updates.items():
            ch.append((fid, k, "set", copy.deepcopy(self.fstored[fid][k]), copy.deepcopy(new)))
            self.fstored[fid][k] = copy.deepcopy(new)
            self.fv[fid][k] = copy.deepcopy(new)
        return self.raw("faction", {"faction": fid, "step": step}, ch, [], at, summary=f"{self.state['entities'][fid]['name']}: {note or step}",
                        vis="private")

    def town_ev(self, fid, step, updates: dict, at):
        ch = []
        for k, new in updates.items():
            ch.append((self.town, k, "set", copy.deepcopy(self.fac_town[k]), copy.deepcopy(new)))
            self.fac_town[k] = copy.deepcopy(new)
        return self.raw("faction", {"faction": fid, "step": step}, ch, [], at, summary=f"{self.state['entities'][fid]['name']}: {step}", vis="local")

    def pc_ev(self, fid, step, changes, at):
        return self.raw("faction", {"faction": fid, "step": step}, changes, [(self.pc, "target")], at,
                        summary=f"{self.state['entities'][fid]['name']}: {step}", vis="local")

    def signal(self, fid, pid, step_id, text, at) -> str:
        """Talk that foreshadows a step: held by the faction's members, spreading from its home."""
        from . import factions as FAC
        cid = self.new_claim()
        home = self.state["entities"][fid].get("home_loc") or self.town
        self.raw("claim", {"id": cid, "statement": text[:400], "truth": "true", "sensitivity": "local", "about": fid, "kind": "signal",
                           "origin": {"place": home, "t": at}}, [], [], at, summary="talk of a faction's doings", vis="public")
        for m in FAC.members(self.state, fid):
            if self.v["status"].get(m, "alive") == "alive":
                self.raw("learn", {"entity": m, "claim_id": cid, "route": "innate"}, [], [(m, "actor")], at, summary="a member knows")
        return cid

    def tell_pc(self, fid, text, at):
        """Word sent to the PC by a faction (a warning, an invitation)."""
        cid = self.new_claim()
        self.raw("claim", {"id": cid, "statement": text[:400], "truth": "true", "sensitivity": "private", "about": fid, "kind": "faction_word"},
                 [], [], at, summary="word from a faction")
        self.raw("learn", {"entity": self.pc, "claim_id": cid, "route": "told_by"}, [], [(self.pc, "target")], at, summary="word reaches the PC")

    def npc(self, k: str) -> dict:
        base = self.new_people.get(k) or self.state["entities"][k]
        return base | {f: self.v[f][k] for f in FIELDS if k in self.v[f]}

    def setv(self, field, eid, new):
        old = self.v[field].get(eid)
        self.v[field][eid] = copy.deepcopy(new)
        return (eid, field, "set", copy.deepcopy(old), copy.deepcopy(new))

    def raw(self, kind, payload, changes, parts, at, summary="", vis="private", salience=0):
        from . import mechanics as M
        p = M.ev(kind, payload, changes=changes, participants=parts, summary=summary or kind.replace("_", " "), visibility=vis, salience=salience)
        p["at"] = at
        self.props.append(p)
        if kind == "create_entity" and payload["entity"].get("type") == "thread":
            self.threads[payload["entity"]["id"]] = dict(payload["entity"])
        if kind == "thread_update" and payload["thread"] in self.threads:
            self.threads[payload["thread"]]["stage"] = payload["stage"]
        return p

    def life(self, eid, step, changes, at, target=None):
        payload = {"entity": eid, "step": step} | ({"target": target} if target else {})
        role = "actor" if self.v["status"].get(eid, "alive") == "alive" else "target"        # the dead do not act
        return self.raw("life", payload, changes, [(eid, role)] + ([(target, "target")] if target else []), at,
                        summary=f"{self.npc(eid)['name']}: {step}", vis="private")

    def news(self, kind, about, target, at, fmt, place=None):
        from .lifecourse import LC, bonded
        if "text" in fmt:                               # a faction's public doings are always news (phase 43)
            self.pending.append((kind, about, target, at, fmt, place or self.state["entities"][about].get("home_loc")))
            return
        nw = AG["news"]
        sal = nw["salience"].get(kind) or LC["salience"].get(kind, 1)
        if bonded(self.state, about, self.pc) or (target and bonded(self.state, target, self.pc)) or \
                newsworthy(self.state, kind, about, target, at, self.pending, sal):
            self.pending.append((kind, about, target, at, fmt, place))

    def room(self, k, at, other=None) -> bool:
        """L5: room for one more major life event this month, unless it touches someone bonded to the PC."""
        from .lifecourse import LC, bonded, month_key
        if bonded(self.state, k, self.pc) or (other and bonded(self.state, other, self.pc)):
            return True
        t = self.town_life or {}
        return t.get("m") != month_key(at) or t.get("n", 0) < LC["max_major_life_events"]

    def count(self, at):
        from .lifecourse import month_key
        old = copy.deepcopy(self.town_life)
        m = month_key(at)
        self.town_life = {"m": m, "n": (old or {}).get("n", 0) + 1 if (old or {}).get("m") == m else 1}
        return (self.town, "life_month", "set", old, copy.deepcopy(self.town_life))

    def new_id(self, prefix: str) -> str:
        if prefix not in self.ids:
            self.ids[prefix] = max([int(k.split("-")[1]) for k in self.state["entities"] if k.startswith(prefix + "-")] or [0])
        self.ids[prefix] += 1
        return f"{prefix}-{self.ids[prefix]:06d}"

    def given_name(self, cid: str) -> str:
        from . import names as NM
        cult = NM.CULTURES[self.culture] if self.culture in NM.CULTURES else NM.derive_culture(self.seed, self.culture)
        return NM.NameBook(cult, f"{self.seed}:birth:{cid}").person(self.state["entities"].get(self.town, {}).get("name", "town")).split()[0]

    def add_person(self, e: dict):
        k = e["id"]
        self.new_people[k] = e
        self.folk.append(k)
        for f in FIELDS:
            self.v[f][k] = copy.deepcopy(e.get(f))
        self.v["inv"][k] = dict(e.get("inventory") or {})
        self.start_inv[k] = dict(self.v["inv"][k])
        from .personality import traits
        self.tr[k] = traits(e, self.seed)
        self.born_here = getattr(self, "born_here", set()) | {k}

    def graveyard(self) -> str:
        from . import region as R
        try:
            return next((s["id"] for s in R.settlement_of(self.region, self.town)["sites"] if s.get("kind") == "graveyard"), self.town)
        except KeyError:
            return self.town

    def gave_wish(self, k) -> bool:
        return any(t.get("of") == k and t.get("kind") == "last_wish" and t.get("stage") in ("asked", "fulfilled", "farewell")
                   for t in self.threads.values())


def advance(state: dict, region: dict, town: str, d0: int, d1: int, seed, mode: str = "standard", pc: str | None = None,
            culture: str = "harrow") -> tuple[list[dict], list[dict]]:
    """(proposals, news drafts) for the days after d0 up to d1 in `town`. Proposals apply in order: agenda and life
    events (a `_relate` item follows the step that causes it) and, last, one `economy` summary per person whose coin
    or stock changed."""
    from . import factions as FAC
    from . import lifecourse as LCM
    from . import watch as WATCH
    cx = Cx(state, region, town, seed, mode, pc, culture)
    ents, v, tr, props = state["entities"], cx.v, cx.tr, cx.props
    clamp = _clamp(99)

    def agenda_ev(eid, step, after, at, extra=(), target=None):
        kind = (after or v["agenda"][eid] or {}).get("kind", "none")
        payload = {"entity": eid, "agenda": kind, "step": step} | ({"target": target} if target else {})
        cx.raw("agenda", payload, [cx.setv("agenda", eid, after)] + list(extra),
               [(eid, "actor")] + ([(target, "target")] if target else []), at, summary=f"{cx.npc(eid)['name']}: {kind} {step}")

    def relate(a, b, axis, delta, at):
        r = _rel(v["rel"], state, a, b)
        new = _clamp(r[axis] + delta)
        if new != r[axis]:
            r[axis] = new
            props.append({"_relate": (a, b, axis, delta), "at": at})

    def close(eid, kind, step, at, target=None, extra=(), fmt=None):
        """Complete or abandon: the agenda ends and goes in the person's short log of past agendas."""
        entry = DROPPED_SAVE if (kind, step) == ("save_for", "abandon") else f"{kind}:{target}" if target else kind
        log = cx.setv("agenda_log", eid, ((v["agenda_log"][eid] or []) + [entry])[-6:])
        agenda_ev(eid, step, None, at, extra=[log] + list(extra), target=target)
        if fmt is not None:
            cx.news(kind, eid, target, at, fmt)

    # ---- D5: courtship over months, by compatibility, circumstances and individual choice ----
    def person(x, d):
        e = cx.npc(x)
        return {"traits": tr[x], "values": (e.get("psychology") or {}).get("values"), "copper": v["inv"][x].get("copper", 0),
                "age": SAFE.npc_age(e, seed, d) or 0, "role": v["role"][x], "trades": not _tradeless(v["role"][x])}

    def compat(a, b, d):
        return compatibility(person(a, d), person(b, d))

    def lean(x):
        return inclination(cx.npc(x), tr[x], _history(state, v, x))

    def court_open(x, d):
        """A courtship begins at about `start_yearly` a year for someone fully inclined (the agenda draw happens on
        `choose_daily` of days, so the gate is scaled by it)."""
        p = CT["start_yearly"] * lean(x) / LCM.DPY / AG["choose_daily"]
        return p > 0 and _rand(seed, "court-open", x, d) < p

    def court_step(k, a, t, d, at):
        """One day of a courtship: a meeting now and then (it can warm either heart, or sour the match); a betrothal
        once both are fond enough and the courtship has lasted long enough for how well they suit; the wedding on the
        day set, sooner for a couple who can afford it."""
        if _partnered(v, state, t) or _partnered(v, state, k):        # either of them already matched elsewhere (review fix)
            close(k, "court", "abandon", at, target=t)
            return
        if a.get("stage") == "engaged":
            if d >= a.get("wed_day", d) and t in live and cx.room(k, at, t):
                close(k, "court", "complete", at, target=t, extra=[cx.setv("partner", k, t), cx.setv("partner", t, k), cx.count(at)])
                cx.news("wed", k, t, at, {})
            return
        theirs = v["agenda"][t] or {}
        if theirs.get("kind") == "court" and theirs.get("target") != k or _engaged(t, {x: y for x, y in v["agenda"].items() if x != k}):
            close(k, "court", "abandon", at, target=t)               # they have given their heart elsewhere
            return
        if t not in live or _rand(seed, "agenda-step", k, d) >= CT["meeting_daily"]:
            return
        c = compat(k, t, d)
        if _rand(seed, "court-sour", k, t, d) < CT["sour_per_meeting"] * (1 - c):
            close(k, "court", "abandon", at, target=t)               # it does not take
            return
        agenda_ev(k, "progress", dict(a, steps=a.get("steps", 0) + 1), at, target=t)
        lo, hi = CT["warm_chance"]
        if _rand(seed, "court-warm", k, t, d) < lo + (hi - lo) * c:
            relate(k, t, "affection", 1, at)
        back = (CT["reciprocate_base"] + CT["reciprocate_per_warmth"] * tr[t].get("warmth", 0) + CT["reciprocate_per_compat"] * c) * min(1.0, lean(t))
        if _rand(seed, "agenda-recip", t, k, d) < back:
            relate(t, k, "affection", 1, at)
        lo, hi = CT["courtship_days"]
        if _rel(v["rel"], state, k, t)["affection"] >= clamp and _rel(v["rel"], state, t, k)["affection"] >= clamp \
                and d - a["since"] >= lo + (hi - lo) * (1 - c):
            elo, ehi = CT["engagement_days"]
            wait = elo + int(_rand(seed, "court-wed", k, t, d) * (ehi - elo + 1))
            if v["inv"][k].get("copper", 0) + v["inv"][t].get("copper", 0) < CT["poor_copper"]:
                wait += CT["poor_extra_days"]                         # a poor couple saves for the wedding first
            agenda_ev(k, "progress", dict(a, steps=a.get("steps", 0) + 1, stage="engaged", wed_day=d + wait), at, target=t)
            cx.news("court", k, t, at, {})

    # ---- D6: laws bind townsfolk. One look per person and law per night (curfew) or trading day (banned goods), only
    # while such a law is in force: no per-minute simulation, and near and far towns run the same code ----
    NL = WATCH.NL
    law_rec: dict[str, int] = {}

    def rec(x):
        if x not in law_rec:
            law_rec[x] = WATCH.record(state, x) if x in ents else 0
        return law_rec[x]

    def settle_purse(x, at):
        """The trade summary so far for one person, as the span's closing summary would write it: canon then holds today's
        purse (so a fine mid-span is paid from it), and the closing summary goes on from there."""
        changes = [(x, f"inventory.{i}", "set", cx.start_inv[x].get(i), q) for i, q in sorted(v["inv"][x].items()) if cx.start_inv[x].get(i) != q]
        if changes:
            p = M_ev("economy", {"entity": x, "reason": "trade and spending"}, changes,
                     [(x, "actor" if v["status"][x] == "alive" else "target")], f"{cx.npc(x)['name']} trades through the days")
            p["at"] = at
            props.append(p)
            cx.start_inv[x] = dict(v["inv"][x])

    def law_state(laws_now):
        """The canon state with this advance's laws for the town (a law passed earlier in the span binds already)."""
        return {**state, "entities": {**ents, town: {**ents.get(town, {}), "laws": laws_now}}}

    def watchmen(at):
        return [m for m in cx.folk if v["status"][m] == "alive" and v["role"][m] in WATCH_ROLES and (cx.npc(m).get("jailed_until") or 0) <= at]

    patrols = WATCH.patrol_windows(state, town)          # causal S2: a search for an unnamed culprit puts the watch on the streets

    def seen(x, law_id, where, t, pos, d):
        """(watch member who saw it, townsperson who saw it): the watch where it happened or on its rounds through the
        streets (every offence in the street while it patrols for an unnamed culprit), else a neighbour who was there and
        noticed."""
        dt = NL["detect"]
        street = (ents.get(where, {}).get("kind") in ("city", "town", "village", "waypoint")) or WATCH._open_air(ents.get(where, {}).get("kind"))
        for m in watchmen(t):
            if m == x or m not in pos:
                continue
            free, there = pos[m]
            on_duty = free == (cx.npc(m).get("routine") or {}).get("day")
            p = dt["watch_here"] if there == where else (dt["watch_patrol"] if law_id == "curfew" and street and on_duty else 0)
            if there != where and street and on_duty and WATCH.patrolling(state, town, t, patrols):
                p = max(p, WATCH.UC["patrol_detect"])
            if p and _rand(seed, "law-seen", law_id, x, m, d) < p:
                return m, None
        for w in sorted(pos):
            if w == x or pos[w][1] != where or v["role"][w] in WATCH_ROLES:
                continue
            p = dt["witness_here"] + sum(c * tr[w].get(t_, 0) for t_, c in dt["witness_trait"].items())
            if _rand(seed, "law-seen", law_id, x, w, d) < p:
                return None, w
        return None, None

    def ruling(x, law, by, witness, at, d):
        """The watch deals with it at once: a warning, a fine paid to the watch, or the cells (D6, the PC's ladder)."""
        from . import region as R
        law_id = law["id"]
        step, fine = WATCH.npc_penalty(rec(x), law_id, v["inv"][x].get("copper", 0))   # judged on the purse as it is today
        cid = cx.new_id("THR")
        cx.raw("create_entity", {"entity": {"id": cid, "type": "thread", "kind": "case", "name": "a case for the watch", "scope": "local",
                                            "stage": "open", "participants": [], "visibility": "private", "suspect": x, "deed": law_id,
                                            "law": law_id, "severity": 1, "town": town, "heat": 1, "clock": 0}},
               [], [], at, summary="the watch opens a case")
        if step == "fined":
            for who in (x, by):                          # the trade so far reaches canon first, so the fine is paid from today's purse
                settle_purse(who, at)
            mine, theirs = cx.start_inv[x].get("copper", 0), cx.start_inv[by].get("copper")
            cx.raw("transfer", {"itype": "copper", "qty": fine, "from": x, "to": by, "for": "fine", "method": "fine"},
                   [(x, "inventory.copper", "inc", mine, mine - fine), (by, "inventory.copper", "inc", theirs, (theirs or 0) + fine)],
                   [(x, "actor"), (by, "target")], at, summary=f"{cx.npc(x)['name']} pays a fine", vis="local")
            for who, dq in ((x, -fine), (by, fine)):
                cx.start_inv[who]["copper"] = cx.start_inv[who].get("copper", 0) + dq
                v["inv"][who]["copper"] = v["inv"][who].get("copper", 0) + dq
        ch = [(cid, "stage", "set", "open", step), (cid, "closed_t", "set", None, at)]
        payload = {"entity": x, "case": cid, "step": step, "town": town}
        if step == "jailed":
            until = at + NL["jail_days"] * cal.MIN_PER_DAY
            house = WATCH.watch_house(state, region, town)
            here = cx.locs.get(x, cx.npc(x).get("loc"))
            if house and here != house and house in ents:
                cx.raw("move", {"entity": x, "from": here, "to": house, "mode": "carried"}, [(x, "loc", "set", here, house)],
                       [(x, "target")], at, summary=f"the watch takes {cx.npc(x)['name']} away", vis="local")
                cx.locs[x] = house
            ch.append(cx.setv("jailed_until", x, until))
            payload["until"] = until
        cx.raw("sentence", payload, ch, [(x, "target")] + ([(by, "actor")] if by else []), at, summary=f"the watch: {step}", vis="local", salience=2)
        law_rec[x] = rec(x) + 1
        if witness:                                      # the neighbour who told thinks the less of them
            relate(witness, x, "respect", -1, at)
        if law_id == "banned_goods":                     # the contraband is taken
            for item in law["goods"]:
                if v["inv"][x].get(item):
                    v["inv"][x][item] = 0
        what = "breaking the curfew" if law_id == "curfew" else "selling " + " and ".join(law["goods"]) + " against the law"
        cx.news(f"law_{step}", x, None, at, {"law": what})

    def deal(x, law, by, witness, at, d):
        """Seen by the watch: dealt with. Seen by a neighbour: told to the watch as often as such a person would."""
        if by:
            return ruling(x, law, by, None, at, d)
        if witness:
            ms = watchmen(at)
            p = WATCH.WT["report_base"] + sum(c * tr[witness].get(t_, 0) for t_, c in WATCH.WT["report_trait"].items())
            if ms and _rand(seed, "law-report", law["id"], x, witness, d) < p:
                ruling(x, law, ms[0], witness, at, d)

    def law_night(d, at, live, laws_now):
        """The night before day d under a curfew: who was out, and who saw them."""
        t = (d - 1) * cal.MIN_PER_DAY + NL["curfew_minute"]
        law = WATCH.curfew_law(state, region, town, t, laws_now)
        if not law:
            return
        from . import place as PL
        st2 = law_state(laws_now)
        pos = {}
        for x in live:
            e = cx.npc(x)
            if v["role"][x] == "child" or PL.bedbound(e) or (e.get("jailed_until") or 0) > t:
                continue
            free = PL.scheduled(e, t, region, st2, law=False)
            pos[x] = (free, WATCH.curfew_place(e, t, region, st2, free, laws_now, rec(x), v["inv"][x].get("copper", 0)))
        for x in sorted(pos):
            e = cx.npc(x)
            if WATCH.exempt(e, law) or not WATCH.abroad(st2, e, pos[x][1], law):
                continue
            by, witness = seen(x, "curfew", pos[x][1], t, pos, d)
            deal(x, law, by, witness, at, d)

    def goods_laws(k, d, laws_now):
        """(goods this trader holds back today, the laws they break today) under banned-goods laws."""
        t = (d - 1) * cal.MIN_PER_DAY + NL["trade_minute"]
        banned, defied = [], []
        e = cx.npc(k)
        for law in laws_now:
            if law["id"] != "banned_goods" or law["from_t"] > t or not set(law["goods"]) & set(_sells(v["role"][k])) or WATCH.exempt(e, law):
                continue
            if WATCH.defies(e, tr[k], "banned_goods", d - 1, rec(k), v["inv"][k].get("copper", 0)):
                defied.append(law)
            else:
                banned += law["goods"]
        return tuple(banned), defied

    def caught_selling(k, law, d, at):
        from . import place as PL
        t = (d - 1) * cal.MIN_PER_DAY + NL["trade_minute"]
        st2 = law_state(cx.fac_town.get("laws") or [])
        stall = PL.scheduled(cx.npc(k), t, region, st2)
        pos = {m: (PL.scheduled(cx.npc(m), t, region, st2, law=False), PL.scheduled(cx.npc(m), t, region, st2)) for m in watchmen(t)}
        by, _ = seen(k, "banned_goods", stall, t, pos, d)
        if by:
            return ruling(k, law, by, None, at, d)
        ms = watchmen(at)                                # a buyer talks
        if ms and _rand(seed, "law-talk", k, d) < NL["detect"]["trade_talk"]:
            ruling(k, law, ms[0], None, at, d)

    for d in range(d0 + 1, d1 + 1):
        at = d * cal.MIN_PER_DAY
        live = [k for k in cx.folk if v["status"][k] == "alive" and (cx.npc(k).get("jailed_until") or 0) <= at]
        laws_now = cx.fac_town.get("laws") or []
        if laws_now:
            law_night(d, at, live, laws_now)             # D6: last night's curfew, kept or broken
        for k in live:                                  # the day's trade settles at midnight
            if _sells(v["role"][k]) and (v["illness"][k] or {}).get("stage") not in ("bedridden", "dying") \
                    and (cx.npc(k).get("jailed_until") or 0) <= at:                       # a stall shuts while its keeper is abed (SIM-02)
                banned, defied = goods_laws(k, d, laws_now) if laws_now else ((), [])
                sold: dict = {}
                v["inv"][k] = trade_day(cx.npc(k), v["inv"][k], v["role"][k], d, seed, banned, sold)
                for law in defied:                       # D6: contraband sold today
                    if any(sold.get(i) for i in law["goods"]):
                        caught_selling(k, law, d, at)
        for k in live:
            if v["status"][k] != "alive" or v["role"][k] == "child" or (v["illness"][k] or {}).get("stage") in ("bedridden", "dying") \
                    or (cx.npc(k).get("jailed_until") or 0) > at:
                continue                                 # children and the gravely ill pursue no plans
            a = v["agenda"][k]
            if a is None:
                if _rand(seed, "agenda-choose", k, d) >= AG["choose_daily"]:
                    continue
                opts = []
                for kind, spec in sorted(AG["kinds"].items()):
                    if kind == "court" and not court_open(k, d):
                        continue                         # D5: a courtship begins at a yearly rate, by inclination
                    targets = _eligible(kind, k, v, state, region, town, [x for x in live if v["status"][x] == "alive" and v["role"][x] != "child"],
                                         lambda x: SAFE.npc_age(cx.npc(x), seed, d) or 0, d)   # phase 49: the safety age reader, never a looser one
                    if targets:
                        w = max(0.05, spec["base"] + sum(x * tr[k].get(t, 0) for t, x in spec["weight"].items()))
                        opts.append((kind, w, targets))
                if not opts:
                    continue
                roll = _rand(seed, "agenda-kind", k, d) * sum(w for _, w, _ in opts)
                kind, targets = next(((kd, ts) for kd, w, ts in opts if (roll := roll - w) < 0), (opts[-1][0], opts[-1][2]))
                if kind == "court":                      # D5: drawn to whom they suit best, not to anyone at random
                    ws = [compat(k, x, d) ** 2 for x in targets]
                    pick = _rand(seed, "agenda-target", k, d) * sum(ws)
                    target = next((x for x, wt in zip(targets, ws) if (pick := pick - wt) < 0), targets[-1])
                else:
                    target = targets[int(_rand(seed, "agenda-target", k, d) * len(targets))]
                new = {"kind": kind, "since": d}
                if target:
                    new["target"] = target
                if kind == "save_for":
                    things = AG["improvements"].get(v["role"][k] or "", AG["improvements"]["default"])
                    left = [t for t in things if t not in (v["improvements"][k] or [])]
                    lo, hi = AG["kinds"]["save_for"]["cost"]
                    new |= {"thing": left[int(_rand(seed, "agenda-thing", k, d) * len(left))],
                            "cost": lo + int(_rand(seed, "agenda-cost", k, d) * (hi - lo + 1))}
                if kind == "open_stall":
                    new["cost"] = AG["kinds"]["open_stall"]["cost"]
                agenda_ev(k, "start", new, at, target=target)
                continue
            kind, t = a["kind"], a.get("target")
            limit = CT["abandon_after_days"] if kind == "court" else AG["abandon_after_days"]
            if (t and (t not in cx.folk or v["status"][t] != "alive")) or (d - a["since"] > limit and a.get("stage") != "engaged"):
                close(k, kind, "abandon", at, target=t)
                continue
            if kind == "court":
                court_step(k, a, t, d, at)
                continue
            spec = AG["kinds"][kind]
            if kind in ("save_for", "open_stall"):
                if v["inv"][k].get("copper", 0) >= a["cost"]:
                    v["inv"][k]["copper"] -= a["cost"]
                    if kind == "save_for":
                        close(k, kind, "complete", at, extra=[cx.setv("improvements", k, (v["improvements"][k] or []) + [a["thing"]])],
                              fmt={"thing": a["thing"]})
                    else:
                        mk = _market(region, town)
                        close(k, kind, "complete", at, extra=LCM._pin_age(cx, k) + [cx.setv("role", k, spec["role"]),
                                                              cx.setv("routine", k, dict(v["routine"][k] or {}) | {"day": mk})],
                              fmt={"place": ents.get(mk, {}).get("name", "the market")})
                continue
            if t not in live or _rand(seed, "agenda-step", k, d) >= spec["daily"]:
                continue
            if kind == "feud":
                first = not a.get("steps")
                agenda_ev(k, "progress", dict(a, steps=a.get("steps", 0) + 1), at, target=t)
                relate(k, t, "resentment", 1, at)
                relate(t, k, "resentment", 1, at)
                if first:
                    cx.news("quarrel", k, t, at, {})
                if _rel(v["rel"], state, k, t)["resentment"] >= clamp and _rel(v["rel"], state, t, k)["resentment"] >= clamp:
                    close(k, kind, "complete", at, target=t, fmt={})
            elif kind == "mend":
                agenda_ev(k, "progress", dict(a, steps=a.get("steps", 0) + 1), at, target=t)
                relate(k, t, "resentment", -1, at)
                if _rel(v["rel"], state, t, k)["resentment"] > 0 and \
                        _rand(seed, "agenda-recip", t, k, d) < spec["daily"] + 0.15 * (2 + tr[t].get("warmth", 0)):
                    relate(t, k, "resentment", -1, at)
                if _rel(v["rel"], state, k, t)["resentment"] <= 0 and _rel(v["rel"], state, t, k)["resentment"] <= 0:
                    close(k, kind, "complete", at, target=t, fmt={})
        LCM.day(cx, d, at, live)
        for k in live:                                  # D5: the day of a death in this advance, for mourning
            if v["status"][k] != "alive":
                v["died"].setdefault(k, d)
        FAC.day(cx, d, at)
    for k in cx.folk:                                   # one trade summary per person for the whole span
        changes = [(k, f"inventory.{i}", "set", cx.start_inv[k].get(i), q) for i, q in sorted(v["inv"][k].items()) if cx.start_inv[k].get(i) != q]
        if changes:
            p = M_ev("economy", {"entity": k, "reason": "trade and spending" if d1 - d0 > 1 else "a day of trade"}, changes,
                     [(k, "actor" if v["status"][k] == "alive" else "target")], f"{cx.npc(k)['name']} trades through the days")
            p["at"] = d1 * cal.MIN_PER_DAY
            props.append(p)
    news = []
    for kind, k, t, at, fmt, place in cx.pending:
        stmts = AG["statements"] if kind in AG["statements"] else LCM.LC["statements"]
        f = {"actor": cx.npc(k)["name"], "target": cx.npc(t)["name"] if t else "", **fmt}
        news.append({"statement": fmt["text"] if "text" in fmt else stmts[kind].format(**f), "about": k, "place": place or cx.npc(k).get("home_loc") or cx.npc(k).get("loc"),
                     "t": at, "witnesses": [x for x in (k, t) if x and v["status"].get(x) == "alive"], "deed": kind, "kind": "news"})
    return props, news


def M_ev(kind, payload, changes, parts, summary):
    from . import mechanics as M
    return M.ev(kind, payload, changes=changes, participants=parts, summary=summary, visibility="private")


advance_daily = advance                                 # the daily kernel, kept as the reference for the plan kernel (D2, 5.2)


# ---------------------------------------------------------------------------------------------------------------------
# Batched application (D2 stage 0). A catch-up is planned as one unit against working views, so it is applied as one
# unit: one private copy of the state and every event applied to it in place (project._apply_inplace), instead of a full
# copy per event. The index still gets one (before, after, event) triple per event, but `before` and `after` are small
# per-event views over the one final state (EventView), holding exactly what index.update and index.perceived read.

class AtomsAt(project.Atoms):
    """The atom history as index.update sees it just after one event of a batch: the first `end` atoms of the final
    history, and the positions this event replaced. An atom an event made and a later event closed reads as closed; the
    later event writes it again anyway, so the index ends with every row's final value, as a rebuild has it. Lookups by
    code past `end` find nothing, as they did at the time. Read-only."""
    __slots__ = ("_live", "_end")

    @classmethod
    def at(cls, live, end: int, touched: set) -> "AtomsAt":
        v = object.__new__(cls)
        v._live, v._end = live, end
        v.open, v.by_code, v.corrected, v.touched, v.multi = live.open, live.by_code, live.corrected, touched, live.multi
        return v

    def __len__(self):
        return self._end

    def __getitem__(self, i):
        if isinstance(i, slice):
            return [self._live[j] for j in range(*i.indices(self._end))]
        if i < 0:
            i += self._end
        if not 0 <= i < self._end:
            raise IndexError("history index out of range")
        return self._live[i]

    def __iter__(self):
        for j in range(self._end):
            yield self._live[j]


def _people_light(ents: dict, ids) -> dict:
    """What perception and event text read of a person at one moment: status, place and name."""
    return {k: (ents[k].get("status"), ents[k].get("loc"), ents[k].get("name")) for k in ids if k in ents}


CU = json.loads((ROOT / "rules" / "catchup.json").read_text())


def _event(p: dict, seq: int, turn: int, stamp: dict, recorded_at: str, code: str | None) -> dict:
    """The event `Game._raw` records for one off-screen proposal (a `_relate` item cites `code`, the step before it)."""
    if "_relate" in p:
        a, b, axis, delta = p["_relate"]
        kind, payload, parts, changes, summary, vis, causes = "relate", {"a": a, "b": b, "axis": axis, "delta": delta, "reason_code": code}, \
            [(a, "actor"), (b, "target")], (), f"{axis} shifts", "private", [code]
    else:
        kind, payload, summary, vis, causes = p["kind"], p["payload"], p["summary"], p["visibility"], None
        parts = [(x["id"], x["role"]) for x in p["participants"]]
        changes = [(c["entity"], c["path"], c["op"], c["before"], c["after"]) for c in p["changes"]]
    e = {"id": f"EVT-{seq:06d}", "seq": seq, "turn": turn, "t_start": p["at"], "t_end": p["at"], "kind": kind,
         "participants": [{"id": i, "role": r} for i, r in parts],
         "changes": [dict(zip(("entity", "path", "op", "before", "after"), c)) for c in changes], "visibility": vis,
         **stamp, "recorded_at": recorded_at, "summary": summary[:160], "salience": 0, "payload": payload}
    if causes:
        e["causes"] = causes
    return e


def apply_batch(state: dict, props: list[dict], turn: int, recorded_at: str, batched: bool | None = None) -> tuple[dict, list[dict], list[tuple]]:
    """Apply off-screen proposals in order, exactly as one `_raw` per proposal would (same events, same records), on one
    private copy. A `_relate` item is caused by the step just before it. Returns (state, events, index triples). Raises
    project.ProjectError (the caller drops the whole span) and never mutates `state`. With `batched` False (or
    rules/catchup.json `batch_apply` false) every event gets its own copy and real before and after states, as before
    stage 0: the slow path, kept as an operator's fallback and as the reference the tests compare against."""
    import collections
    stamp = project.stamp()
    if not (CU["batch_apply"] if batched is None else batched):
        cur, events, triples, code = state, [], [], None
        for p in props:
            e = _event(p, cur["seq"] + 1, turn, stamp, recorded_at, code)
            after = project.apply(cur, e)
            if "_relate" not in p:
                code = after["events"][-1]["code"]
            triples.append((cur, after, e))
            events.append(e)
            cur = after
        return cur, events, triples
    s = project._copy(state)
    ents = s["entities"]
    atoms = s["atoms"]
    if not isinstance(atoms, project.Atoms):
        s["atoms"] = atoms = project.Atoms.build(atoms)
    start_oi = json.loads(json.dumps(s["open_items"]))
    start_sched = json.loads(json.dumps(s["schedule"]))
    events, marks = [], []
    code = None
    for p in props:
        e = _event(p, s["seq"] + 1, turn, stamp, recorded_at, code)
        kind, payload = e["kind"], e["payload"]
        n_a, n_c, n_bel = len(atoms), len(s["competitors"]), len(s["beliefs"])
        atoms.touched = set()
        project._apply_inplace(s, e)
        if "_relate" not in p:
            code = s["events"][-1]["code"]
        scan = e.get("location_id") and e["visibility"] in ("public", "local")
        ids = [x["id"] for x in e["participants"]] if not scan else \
            [k for k, x in ents.items() if x.get("type") in ("npc", "pc")] + [x["id"] for x in e["participants"]]
        if kind == "create_entity":
            ids.append(payload["entity"]["id"])
        marks.append({"n_a": n_a, "end": len(atoms), "touched": atoms.touched, "pairs": s["competitors"][n_c:],
                      "light": _people_light(ents, ids), "holders": {b["holder_id"] for b in s["beliefs"][n_bel:]}})
        events.append(e)
    project._settle(s)                                   # plain tables again (project._Cow): the rows written are the state's own
    ents = s["entities"]
    # what the per-event views hold: the final values of rows whose last writer is that event
    seqs = {e["seq"]: i for i, e in enumerate(events)}
    rel_at = collections.defaultdict(dict)
    for key, r in s["relationships"].items():
        if r.get("last_seq") in seqs:
            rel_at[seqs[r["last_seq"]]][key] = r
    visit_at = collections.defaultdict(dict)
    for k, v in s["location_visit"].items():
        if v.get("last_seq") in seqs:
            visit_at[seqs[v["last_seq"]]][k] = v
    holders = {}
    for i, m in enumerate(marks):
        for h in m["holders"]:
            holders[h] = i
    final_b = s["beliefs"]
    bel_at = collections.defaultdict(list)
    if holders:
        for b in final_b:
            if b["holder_id"] in holders:
                bel_at[holders[b["holder_id"]]].append(b)
    oi = {k: v for k, v in s["open_items"].items() if start_oi.get(k) != v}
    sched = {k: v for k, v in s["schedule"].items() if start_sched.get(k) != v}
    triples, last = [], len(events) - 1
    base_entities, base_prose = ents, s["prose"]
    for i, (e, m) in enumerate(zip(events, marks)):
        over = {k: dict(ents[k], status=st, loc=loc, name=nm) for k, (st, loc, nm) in m["light"].items()
                if (ents[k].get("status"), ents[k].get("loc"), ents[k].get("name")) != (st, loc, nm)}
        after = {"atoms": AtomsAt.at(atoms, m["end"], m["touched"]), "competitors": m["pairs"],
                 "entities": collections.ChainMap(over, base_entities) if over else base_entities, "prose": base_prose,
                 "relationships": rel_at.get(i, {}), "beliefs": bel_at.get(i, []),
                 "open_items": oi if i == last else {}, "schedule": sched if i == last else {},
                 "location_visit": visit_at.get(i, {}), "events": s["events"], "claims": s.get("claims", {})}
        before = {"atoms": range(m["n_a"]), "competitors": (), "open_items": {}, "schedule": {}}
        triples.append((before, after, e))
    return s, events, triples
