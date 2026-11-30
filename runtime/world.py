"""World simulation: trade, prices, rumors and news (docs/systems/19_world_simulation.md).

Three slow processes run alongside autonomy whenever time advances. Traders in the player's settlement restock
and sell a little each day, so stock and coin move and prices follow scarcity. Public incidents (a blow struck,
an insult in front of others, a lie called out) become claims that witnesses hold. Talk of a deed goes only by mouth
(causal S1): it reaches the rest of a town by evening once a living holder there chooses to repeat it, and travels along
roads to neighbouring towns at walking pace, up to two hops, from towns whose people pass it on. When a
faction's clock fills, what it did becomes public news that spreads the same way. All of it is canon; the
player hears of it through `knows()` (rumor layer), recall and speech like anything else.
"""
from __future__ import annotations

import hashlib
import json
from collections import OrderedDict
from pathlib import Path

from . import region as R

ROOT = Path(__file__).resolve().parents[1]
WR = json.loads((ROOT / "rules" / "world.json").read_text())
ECON = json.loads((ROOT / "rules" / "economy.json").read_text())


def _rand(seed, *k) -> float:
    return int.from_bytes(hashlib.sha256(":".join(map(str, (seed, *k))).encode()).digest()[:4], "big") / 2**32


def _settlement(region, loc):
    try:
        return R.settlement_of(region, loc)["id"]
    except KeyError:
        return None


def price(npc: dict, item: str) -> int:
    """Asking price: the base price scaled by scarcity of the seller's own stock (services use the base)."""
    base = ECON["prices_copper"].get(item, 0)
    if item not in ECON["stock_goods"]:
        return base
    e = WR["economy"]
    stock = npc.get("inventory", {}).get(item, 0)
    f = 1 + e["scarcity_k"] * (e["target_stock"] - stock) / e["target_stock"]
    return max(1, round(base * max(e["price_floor"], min(e["price_ceiling"], f))))


def recognises(state: dict, who: str, subject: str) -> bool:
    """Whether `who` can tie talk to `subject` (causal S1, D1): they have met (a relationship either way) or they hold the
    name (an introduction). Townsfolk know one another; only the player character is a stranger to those who never met them."""
    if (state["entities"].get(subject) or {}).get("type") != "pc":
        return True
    rel = state.get("relationships", {})
    return f"{who}|{subject}" in rel or f"{subject}|{who}" in rel or subject in state.get("names_known", {}).get(who, ())


def actor_label(state: dict, actor: str, hearers, seed) -> str:
    """How a deed's doer is named in the talk about it (causal S1, D1): by name only if someone who saw it holds the name;
    otherwise as a stranger, by their fixed look (scenecraft), so the story attaches to a face, not to an identity."""
    e = state["entities"].get(actor) or {}
    if e.get("type") != "pc" or any(actor in state.get("names_known", {}).get(h, ()) for h in hearers):
        return e.get("name") or "someone"
    from .scenecraft import look, look_text
    lk = look_text(look(seed, e))
    return f"a stranger ({lk})" if lk else "a stranger"


def notable(state: dict, events: list[dict], pc: str, seed="0") -> list[dict]:
    """Public incidents in this turn's events, as claim drafts: {statement, about, place, t, witnesses}. The doer is named
    only as the witnesses know them (`actor_label`)."""
    from .perception import perceivers
    out = []
    ents = state["entities"]
    for e in events:
        k, p = e["kind"], e.get("payload", {})
        actor = next((x["id"] for x in e.get("participants", []) if x["role"] == "actor"), None)
        place = e.get("location_id")
        if not place or e.get("visibility") not in ("public", "local"):
            continue
        tmpl, a, tgt, deed = None, None, None, None
        if k == "damage" and actor == pc:
            deed, a, tgt = "damage", pc, p["entity"]
        elif k == "status_change" and actor == pc and p.get("to") == "dead" and p.get("entity") in ents:
            deed, a, tgt = "killing", pc, p["entity"]           # a killing by the PC's hand: seen, told, and the watch can hear of it
        elif k == "attempt" and actor == pc and p.get("verb") == "steal" and p.get("outcome") == "failure" and p.get("target") in ents:
            deed, a, tgt = "theft", pc, p["target"]          # a hand caught in the act: witnessed, so the watch can hear of it
        elif k == "utterance" and p.get("speaker") == pc and p.get("act") == "insult":
            deed, a, tgt = "insult", pc, p["listener"]
        elif k == "utterance" and p.get("listener") == pc and p.get("act") == "doubt":
            deed, a, tgt = "doubt", pc, p["speaker"]
        elif k == "fulfil":                               # a kept word travels too (phase 22): the creditor tells it
            item = state["open_items"].get(p.get("item_id"), {})
            if item.get("holder") == pc and item.get("counterparty") and item.get("wording", "").startswith("Repay "):
                deed, a, tgt = "repaid", pc, item["counterparty"]
            elif item.get("holder") == pc and item.get("counterparty") and item.get("wording", "").startswith("Bring "):
                deed, a, tgt = "kept", pc, item["counterparty"]
        if deed:
            tmpl = WR["rumor"]["notable"][deed]
        if not tmpl:
            continue
        seen = perceivers(state, e)
        if deed in ("repaid", "kept"):
            seen = {tgt: "target", **seen}
        if len(set(seen) - {a, tgt}) < 1 and k == "utterance":
            continue                                      # an insult nobody else heard does not travel
        parts = {"actor": actor_label(state, a, set(seen) - {a}, seed), "target": ents.get(tgt, {}).get("name", "someone"),
                 "place": ents.get(place, {}).get("name", "town")}
        out.append({"statement": tmpl.format(**parts), "parts": parts,                  # names for the telling; ids and the
                    "ids": {k: v for k, v in (("actor", a), ("target", tgt)) if v},       # event it reports for knowing (MEM7-01/13)
                    "event": e["seq"], "about": a, "place": place, "t": e["t_start"], "witnesses": sorted(set(seen) - {a}), "deed": deed})
    return out


RU = json.loads((ROOT / "rules" / "rumor.json").read_text())


class History:
    """The world as it was at a moment, read from history, so talk does not depend on how the player split their time
    (causal S1 fix). `born`/`died` are {entity: time}; `loc_at_seq(seq)` is where an event happened; `bond_at(seq, a, b)`
    the relationship a held toward b just after event `seq`. With nothing given it reads the present state (pure calls)."""

    def __init__(self, born: dict | None = None, died: dict | None = None, loc_at_seq=None, bond_at=None):
        self.born, self.died, self.loc_at_seq, self.bond_at = born, died, loc_at_seq, bond_at

    def alive(self, state: dict, eid: str, t: int) -> bool:
        e = state["entities"].get(eid) or {}
        if self.died is None:
            return e.get("status", "alive") == "alive"
        b, d = self.born.get(eid), self.died.get(eid)
        if b is not None and b > t:
            return False
        if d is not None:
            return d > t
        return e.get("status", "alive") == "alive"

    def learned_where(self, state: dict, belief: dict, claim: dict) -> str | None:
        """Where the holder was when they learned it: the event that taught them, else (an eyewitness) where it happened;
        else, with no history, where they are now."""
        if self.loc_at_seq is not None:
            loc = self.loc_at_seq(belief.get("source_event"))
            if loc:
                return loc
            if belief["source_kind"] == "witnessed" and claim.get("origin"):
                return claim["origin"]["place"]
        h = state["entities"].get(belief["holder_id"]) or {}
        return h.get("loc") or h.get("home_loc")

    def bond(self, state: dict, seq, a: str, b: str) -> dict:
        if self.bond_at is not None and seq is not None:
            return self.bond_at(seq, a, b) or {}
        return state.get("relationships", {}).get(f"{a}|{b}") or {}


NOW = History()


def residents(state: dict, region: dict, place: str, seed, at: int | None = None, hist: "History | None" = None,
              cache: dict | None = None) -> list[dict]:
    """The people of a settlement who are alive (at `at`, by `hist`; else now), most sociable first (deterministic). The
    sorted roll of everyone ever homed there is worked out once per town per call (`cache`)."""
    from .personality import traits
    key = ("residents", place)
    everyone = cache.get(key) if cache is not None else None
    if everyone is None:
        sites = set()
        try:
            s = R.settlement_of(region, place)
            sites = {x["id"] for x in s.get("sites", [])} | {s["id"]}
        except KeyError:
            pass
        everyone = sorted((e for e in state["entities"].values() if e.get("type") == "npc" and e.get("home_loc") in sites),
                          key=lambda e: (-traits(e, seed).get("sociability", 0), e["id"]))
        if cache is not None:
            cache[key] = everyone
    if at is None or hist is None:
        return [e for e in everyone if e.get("status", "alive") == "alive"]
    return [e for e in everyone if hist.alive(state, e["id"], at)]


def teller(state: dict, region: dict, place: str, seed, at: int | None = None, hist: "History | None" = None,
           cache: dict | None = None) -> dict | None:
    """Who repeats talk in a settlement: the most sociable person living there (deterministic)."""
    people = residents(state, region, place, seed, at, hist, cache)
    return people[0] if people else None


def drift_chance(hops: int, who: dict | None, seed) -> float:
    from .personality import traits
    p = RU["drift_base"] + RU["drift_per_hop"] * max(0, hops - 1)
    if who:
        tr = traits(who, seed)
        p += sum(w * tr.get(k, 0) for k, w in RU["trait_weights"].items())
    return max(0.0, min(RU["drift_max"], p))


def drifted(state: dict, region: dict, cid: str, place: str, hops: int, at: int, seed, n_new: int,
            hist: "History | None" = None, cache: dict | None = None) -> dict | None:
    """A distorted retelling of claim `cid` arriving at `place`, or None if it arrives intact (phase 35). The teller is who
    lived there when it arrived (`hist`)."""
    c = state["claims"][cid]
    deed, parts = c.get("deed"), c.get("parts")
    if hops < 1 or not deed or not parts or deed not in RU["drift"] or c.get("derived_from"):
        return None                                      # a distorted version is not distorted again
    who = teller(state, region, place, seed, at, hist, cache)
    if _rand(seed, "drift", cid, place) >= drift_chance(hops, who, seed):
        return None
    forms = RU["drift"][deed]
    p2 = dict(parts)
    if _rand(seed, "drift_place", cid, place) < RU["swap_place_chance"]:
        try:
            sites = R.settlement_of(region, place).get("sites", [])
            if sites:
                p2["place"] = sites[int(_rand(seed, "drift_site", cid, place) * len(sites)) % len(sites)]["name"]
        except KeyError:
            pass
    statement = forms[int(_rand(seed, "drift_form", cid, place) * len(forms)) % len(forms)].format(**p2)
    cred = round((c.get("credibility", 1.0)) * RU["credibility_per_hop"] ** hops * 0.8, 3)
    return {"id": f"CLM-{n_new:06d}", "statement": statement[:400], "truth": "false", "sensitivity": "local", "about": c.get("about"),
            "kind": c.get("kind", "incident"), "deed": deed, "parts": p2, "derived_from": cid, "credibility": cred,
            "origin": {"place": place, "t": at}} | {k: c[k] for k in ("ids", "event") if c.get(k) is not None}   # the same people, the
                                                                                                                    # same event, told worse


_TRAVEL: "OrderedDict[tuple, list]" = OrderedDict()      # small LRU keyed by the road network's content, not the region object
_TRAVEL_MAX = 256


def _network(region: dict) -> tuple:
    """The road network's content, the part of `_travel`'s key that does not depend on the town."""
    return (tuple((s["id"], tuple(x["id"] for x in s.get("sites", []))) for s in region["settlements"]),
            tuple((r["a"], r["b"], r["hours"]["foot"]) for r in region["routes"]))


def _travel(region: dict, home: str, net: tuple | None = None) -> list[tuple[str, tuple[int, int]]]:
    """(place, (minutes after the telling, hops)) for talk starting in `home`, in arrival order. The road network never
    changes within a campaign, so this is worked out once per town instead of per claim per turn. `net` is
    `_network(region)` when the caller already has it (spread asks once per claim per turn: reading every road for
    each was most of its cost, soak 2026-11-25)."""
    key = (home, *(net or _network(region)))
    hit = _TRAVEL.get(key)
    if hit is not None:
        _TRAVEL.move_to_end(key)
        return hit
    arrivals = {home: (WR["rumor"]["in_town_dwell_minutes"], 0)}
    frontier = [home]
    while frontier:
        s = frontier.pop(0)
        t, hops = arrivals[s]
        if hops >= WR["rumor"]["max_hops"]:
            continue
        for nb, route in R.neighbors(region, s):
            ta = t + int(route["hours"]["foot"] * 60) + WR["rumor"]["road_dwell_minutes"]
            if nb not in arrivals or arrivals[nb][0] > ta:
                arrivals[nb] = (ta, hops + 1)
                frontier.append(nb)
    out = sorted(arrivals.items(), key=lambda kv: kv[1])
    _TRAVEL[key] = out
    if len(_TRAVEL) > _TRAVEL_MAX:
        _TRAVEL.popitem(last=False)
    return out


EVENT_DEEDS = {v: k for k, v in WR["rumor"]["event_deeds"].items()}     # what befell a victim -> the crime it was


def _gated(c: dict) -> bool:
    """Talk about someone's deed travels only by mouth (causal S1, D2): it needs a teller. Announcements (faction news,
    an arrest, a signal) are cried in the square and keep the plain road schedule."""
    return bool(c.get("deed")) or c.get("kind") == "incident"


def _doer_victim(c: dict) -> tuple[str | None, str | None]:
    """(doer, victim) of a deed claim. An event claim (causal S2: kind incident, no deed) names no doer; its `about` is the
    victim, as a loss's is."""
    ids = c.get("ids") or {}
    event_only = c.get("deed") in (None, "loss") or c.get("deed") in EVENT_DEEDS
    doer = ids.get("actor") or (c.get("about") if not event_only else None)
    victim = ids.get("target") or (c.get("about") if event_only else None)
    return doer, victim


def is_event_claim(c: dict) -> bool:
    """An event claim (causal S2): what happened and to whom, with no one named as having done it: a loss, or an incident
    whose deed is what befell the victim (rules/world.json `rumor.event_deeds`, e.g. "struck")."""
    return c.get("deed") == "loss" or (c.get("kind") == "incident" and c.get("deed") in EVENT_DEEDS)


def event_deed(c: dict) -> str | None:
    """The crime an event claim reports (theft for a loss), or None."""
    if c.get("deed") == "loss":
        return "theft"
    return EVENT_DEEDS.get(c.get("deed")) if c.get("kind") == "incident" else None


def own_deeds(state: dict, who: str) -> set[str]:
    """Claims that tell of something `who` did (causal S2 fix): about them or naming them as the doer, an event claim whose
    true attribution names them (they know what they did, even if the event claim names no one), a covert theft of theirs
    that surfaced as a loss, and retellings and statements of any of these."""
    claims = state.get("claims", {})
    deedish = ("incident", "attribution", "testimony", "report")
    out = {k for k, c in claims.items() if (c.get("about") == who and (c.get("deed") or c.get("kind") in deedish))
           or (c.get("ids") or {}).get("actor") == who
           or (c.get("source_seq") is not None and c.get("deed") == "loss" and who == _covert_taker(state, c))}
    events = set()
    for k, c in claims.items():
        if c.get("kind") == "attribution" and c.get("truth") == "true" and c.get("about") == who:
            if c.get("of"):
                out.add(c["of"])
            if c.get("event") is not None:
                events.add(c["event"])
    out |= {k for k, c in claims.items() if c.get("event") is not None and c["event"] in events}
    out |= {k for k, c in claims.items() if c.get("derived_from") in out or (c.get("kind") == "testimony" and c.get("of") in out)}
    return out


def _covert_taker(state: dict, c: dict) -> str | None:
    """Who took what a surfaced loss reports: only the PC's covert takings ever surface (consequence.unnoticed_thefts)."""
    return next((k for k, e in state["entities"].items() if e.get("type") == "pc"), None)


def split_drafts(state: dict, drafts: list[dict], seed="0") -> list[dict]:
    """Causal S2: a crime draft (a deed in `WR["rumor"]["event"]`, done by someone to someone) becomes two claims: the event
    (kind incident, about the victim, no doer: what happened) held by everyone who saw it, then the attribution (kind
    attribution, `of` the event, `by` the first who saw it, about the doer, truth from canon) held by those who saw who did
    it. A suspicion of a covert theft becomes the loss (held by the victim) and the victim's attribution (inferred). Other
    drafts pass unchanged."""
    ents = state["entities"]
    forms = WR["rumor"]["event"]
    out = []
    for d in drafts:
        ids = d.get("ids") or {}
        if d.get("deed") in forms and ids.get("actor") and ids.get("target") and d.get("kind", "incident") == "incident":
            parts = {"target": (d.get("parts") or {}).get("target") or ents.get(ids["target"], {}).get("name", "someone"),
                     "place": (d.get("parts") or {}).get("place") or ents.get(d.get("place") or "", {}).get("name", "town")}
            seen = list(d.get("witnesses", []))
            by = ids["target"] if ids["target"] in seen else (seen[0] if seen else None)
            out.append({"statement": forms[d["deed"]].format(**parts), "about": ids["target"], "kind": "incident", "parts": parts,
                        "deed": WR["rumor"]["event_deeds"][d["deed"]],
                        "ids": {"target": ids["target"]}, "place": d["place"], "t": d["t"], "witnesses": seen,
                        **({"event": d["event"]} if d.get("event") is not None else {})})
            out.append(dict(d, kind="attribution", of_prev=True, truth="true", **({"by": by} if by else {})))
        elif d.get("deed") == "theft" and d.get("suspects") and d.get("source_seq") is not None:
            victim = d["suspects"][0]
            out.append({"statement": d["loss_statement"], "about": victim, "deed": "loss", "kind": "incident", "place": d["place"],
                        "t": d["t"], "witnesses": [victim], **({"cause": d["cause"]} if d.get("cause") else {})})
            out.append(dict({k: v for k, v in d.items() if k != "loss_statement"}, kind="attribution", of_prev=True, by=victim,
                            ids={"actor": d["about"], "target": victim}))
        else:
            out.append(d)
    return out


def tell_chance(state: dict, c: dict, who: dict, seed, bond: dict | None = None) -> float:
    """How likely a person who holds a story is to repeat it (causal S1, D2): sociable people talk, careful ones less; a
    victim weighs their bond with whoever wronged them (fear and fondness keep them quiet, resentment loosens the tongue).
    `bond` is that bond as it stood when they learned it (causal S1 fix); by default, as it is now."""
    from .personality import traits
    r = RU["retell"]
    tr = traits(who, seed)
    p = r["base"] + sum(w * tr.get(k, 0) for k, w in r["trait"].items())
    doer, victim = _doer_victim(c)
    if victim and who["id"] == victim:
        p += r["victim_shift"]
        if bond is None:
            bond = state.get("relationships", {}).get(f"{victim}|{doer}") or {}
        p += sum(w * (bond.get(axis) or 0) for axis, w in r["victim_bond"].items())
    return max(0.0, min(r["max"], p))


def relays(state: dict, region: dict, root: str, town: str, seed, cache: dict | None = None, at: int | None = None,
           hist: "History | None" = None) -> bool:
    """Whether a town that has the talk passes it on along its roads: one of its people living when it arrived (`at`), the
    most sociable (`teller`) first, must be willing to carry it. A town with nobody living in it passes nothing on (causal
    S1, D2)."""
    from .personality import traits
    key = (root, town, at)
    if cache is not None and key in cache:
        return cache[key]
    r = RU["retell"]
    residents(state, region, town, seed, cache=cache if cache is not None else {})       # the town's roll, worked out once
    everyone = (cache or {}).get(("residents", town)) or residents(state, region, town, seed, at, hist)
    alive = (lambda e: hist.alive(state, e["id"], at)) if (hist is not None and at is not None) else \
        (lambda e: e.get("status", "alive") == "alive")                  # noqa: E731
    ok = any(alive(who) and _rand(seed, "relay", root, town, who["id"]) <
             max(0.0, min(r["max"], r["relay_base"] + sum(w * traits(who, seed).get(k, 0) for k, w in r["trait"].items())))
             for who in everyone)
    if cache is not None:
        cache[key] = ok
    return ok


def _told_arrivals(state: dict, region: dict, cid: str, c: dict, root: str, holders: list[dict], seed, cache: dict,
                   hist: "History" = NOW) -> list:
    """(place, (time, hops)) for talk that has a teller (causal S1, D2). A town fills with the story only after a willing
    holder repeats it there, after the in-town dwell from when they learned it; it leaves a town along the roads only if
    that town passes it on (`relays`); a town that already has it seeds the onward walk from its arrival. Everything is
    read as it was at the time (`hist`: where they learned it, alive when they would tell, their bond when they learned
    it), so the outcome does not depend on how the player split their time (causal S1 fix)."""
    import heapq
    ents = state["entities"]
    t0 = c["origin"]["t"]
    doer, victim = _doer_victim(c)
    dwell, road_dwell, max_hops = WR["rumor"]["in_town_dwell_minutes"], WR["rumor"]["road_dwell_minutes"], WR["rumor"]["max_hops"]
    heap = []
    for b in holders:
        h = ents.get(b["holder_id"]) or {}
        at = max(t0, b["valid_from"]) + dwell
        if h.get("type") != "npc" or h["id"] == doer or not hist.alive(state, h["id"], at):
            continue                                     # only the living talk, and nobody spreads their own deed
        town = _settlement(region, hist.learned_where(state, b, c) or "")
        bond = hist.bond(state, b.get("source_event"), victim, doer) if victim and h["id"] == victim and doer else None
        if town is None or _rand(seed, "retell", cid, h["id"]) >= tell_chance(state, c, h, seed, bond):
            continue                                     # a holder who keeps it to themselves
        heapq.heappush(heap, (at, town, 0))
    for town, rows in state.get("place_claims", {}).items():
        if cid in rows:
            heapq.heappush(heap, (rows[cid]["arrived"], town, rows[cid].get("hops", 0)))
    done: dict[str, tuple[int, int]] = {}
    while heap:
        t, town, hops = heapq.heappop(heap)
        if town in done:
            continue
        done[town] = (t, hops)
        if hops >= max_hops or not relays(state, region, root, town, seed, cache, t, hist):
            continue
        for nb, route in R.neighbors(region, town):
            if nb not in done:
                heapq.heappush(heap, (t + int(route["hours"]["foot"] * 60) + road_dwell, nb, hops + 1))
    return sorted(done.items(), key=lambda kv: kv[1])


def spread(state: dict, region: dict, t1: int, seed="0", hist: "History" = NOW, since: int | None = None) -> list[dict]:
    """Rumor arrivals due by t1. Talk about a deed goes only where someone carries it (causal S1, D2): it fills a town
    after a living holder there repeats it, and travels along roads from towns that pass it on. Announcements keep the
    plain schedule: the origin settlement after the in-town dwell, then along roads. A retelling can drift (phase 35):
    the town then hears a distorted, less credible version, derived from the original."""
    from . import mechanics as M
    out = []
    have = state.get("place_claims", {})
    n_new = 1 + max([int(k.split("-")[1]) for k in state.get("claims", {})] or [0])
    derived_at = {(c.get("derived_from"), c.get("origin", {}).get("place")) for c in state.get("claims", {}).values() if c.get("derived_from")}
    claims_all = state.get("claims", {})
    root = lambda k: claims_all.get(k, {}).get("derived_from") or k  # noqa: E731  (a story and its retellings)
    told = {(root(k), place) for place, rows in have.items() for k in rows}
    holders: dict[str, list[dict]] = {}
    for b in state.get("beliefs", []):
        if b["valid_to"] is None:
            holders.setdefault(b["claim_id"], []).append(b)
    relay_cache: dict = {}
    net = _network(region)
    for cid, c in sorted(state.get("claims", {}).items()):
        if c.get("sensitivity") not in ("public", "local") or not c.get("origin"):
            continue
        fades = c.get("kind") in WR["rumor"]["fading_kinds"] or _gated(c)
        last = c["origin"]["t"] + WR["rumor"]["news_talk_days"] * 1440 if fades else None   # nothing arrives after this
        if last is not None and since is not None and since > last:
            continue                                     # old news and old talk: everything due was delivered by earlier turns
        home = _settlement(region, c["origin"]["place"])
        if home is None:
            continue
        t0 = c["origin"]["t"]
        if _gated(c):
            arrivals = _told_arrivals(state, region, cid, c, root(cid), holders.get(cid, []), seed, relay_cache, hist)
        else:
            arrivals = [(pl, (t0 + dt, h)) for pl, (dt, h) in _travel(region, home, net)]
        for place, (ta, hops) in arrivals:
            if last is not None and ta > last:
                continue                                 # cut off by when it would arrive, not by when the player stops (S2 fix)
            if ta <= t1 and cid not in have.get(place, {}) and (cid, place) not in derived_at and (root(cid), place) not in told:
                d = drifted(state, region, cid, place, hops, ta, seed, n_new, hist, relay_cache)
                if d:                                       # the town hears the distorted version instead
                    pc_ = M.ev("claim", d, summary="talk changes in the telling", visibility="public")
                    pc_["at"] = ta
                    pr = M.ev("rumor", {"claim_id": d["id"], "place": place, "hops": hops}, summary="talk spreads", visibility="public")
                    pr["at"] = ta
                    out += [pc_, pr]
                    derived_at.add((cid, place))
                    told.add((root(cid), place))
                    n_new += 1
                    continue
                p = M.ev("rumor", {"claim_id": cid, "place": place, "hops": hops}, summary="talk spreads", visibility="public")
                p["at"] = ta
                out.append(p)
                told.add((root(cid), place))
    return out


def faction_news(state: dict) -> list[dict]:
    """Factions whose clocks have filled and whose news is not yet a claim."""
    out = []
    told = {c.get("about") for c in state.get("claims", {}).values() if c.get("kind") == "faction_news"}
    for eid, e in sorted(state["entities"].items()):
        clk = e.get("clock")
        if e.get("type") == "faction" and clk and clk.get("filled", 0) >= clk.get("segments", 6) and eid not in told:
            out.append({"statement": WR["faction_fill_news"].format(faction=e["name"], effect=clk.get("on_fill", "acted")),
                        "about": eid, "place": e.get("home_loc"), "kind": "faction_news"})
    return out
