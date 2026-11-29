"""World consistency: places keep hours and doors, packs have limits, the world's state stays lawful, and prose
does not invent geography (docs/systems/20_world_consistency.md).

`entry()` decides whether the PC may walk into a site now (hours, access, entry fees, friends inside).
`carry_weight()` bounds what the PC can hold. `check_state()` is the whole-world invariant pass run on every
staged turn before narration: if it finds anything unlawful the turn fails closed and nothing is written.
`invented_names()` flags proper nouns in narration that match nothing in the world. `law_lines()` hands the
campaign's world rules to the referee so infeasible magic is ruled out by the proposer, while the effect
whitelist (phase 3) makes it impossible regardless.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import calendar as cal

ROOT = Path(__file__).resolve().parents[1]
LAW = json.loads((ROOT / "rules" / "law.json").read_text())


def open_now(site: dict, t: int) -> bool:
    lo, hi = LAW["hours"].get(site.get("hours", "always"), [0, 1440])
    m = t % cal.MIN_PER_DAY
    return lo <= m < hi if lo <= hi else (m >= lo or m < hi)


def entry(state: dict, pc: str, site: dict, t: int, flags=None) -> tuple[bool, str]:
    """(allowed, reason). Friends inside can let the PC into members-only or invited places. A people that cannot cross
    a home's threshold uninvited needs a resident's welcome first (phase 47, peoples.threshold)."""
    from .relationships import stage
    from . import peoples as PEOP
    if site.get("id") != state["entities"].get(pc, {}).get("loc"):
        ok, why = PEOP.threshold(state, pc, site, flags)
        if not ok:
            return False, why
    banned = state["entities"].get(pc, {}).get("banned") or {}
    if banned:                                            # banishment by the watch (phase 39): the town and its sites
        town = site["id"] if site.get("kind") in ("city", "town", "village", "waypoint") else site.get("parent")
        for tid, until in banned.items():
            if until > t and town == tid:
                return False, f"you are banished from {state['entities'].get(tid, {}).get('name', 'this town')} until day {until // 1440 + 1}"
    if site.get("type") == "loc" and state["entities"].get(pc, {}).get("loc") != site.get("id"):
        from . import things as T                         # a door held shut from inside keeps out whoever is outside (phase 45)
        if T.hold(state, site.get("id")):
            return False, f"the door of {site['name']} will not open; something holds it shut from inside"
    barred = (state["entities"].get(pc, {}).get("barred") or {}).get(site.get("id"))
    if barred and barred > t:                            # a faction has barred the PC from its hall (phase 43)
        return False, f"you are barred from {site['name']} until day {barred // 1440 + 1}"
    if site.get("kind") != "waypoint" and site.get("type") == "loc":
        from .calendar import date
        from .factions import laws
        # a curfew, from the event that passed it (phase 43). The settlement's own lanes count as abroad for the PC as for
        # everyone else (watch.abroad; I4 / SIM-08: the PC used to be barred from sites but free in the streets)
        lanes = site.get("kind") in ("city", "town", "village")
        town = site["id"] if lanes else site.get("parent")
        home = (state["entities"].get(pc, {}).get("home") or {}).get("loc")
        for law in laws(state, town, t):
            if law["id"] == "curfew" and date(t)["part"] in law["parts"] and \
                    (lanes or (site.get("kind") not in law["exempt_kinds"] and site["id"] != home)):
                return False, f"the curfew keeps everyone off the streets of {state['entities'].get(town, {}).get('name', 'the town')} at night"
    if site.get("kind") in ("city", "town", "village", "waypoint") or site.get("type") != "loc":
        return True, ""
    if not open_now(site, t):
        return False, f"{site['name']} is shut at this hour"
    rule = LAW["access"].get(site.get("access", "public"), "open")
    if rule == "never":
        return False, f"{site['name']} is locked"
    if rule == "friend":
        inside = [eid for eid, e in state["entities"].items() if e.get("type") == "npc" and e.get("loc") == site["id"]
                  and e.get("status", "alive") == "alive"]          # the dead lie where they fell and vouch for no one (SIM-12)
        if not any(stage(state, eid, pc) in ("friend", "close friend") for eid in inside):
            return False, f"{site['name']} admits only those vouched for"
    return True, ""


def carry_weight(inv: dict) -> float:
    return round(sum(LAW["weights"].get(k, 1) * v for k, v in inv.items() if isinstance(v, (int, float))), 2)


def can_carry(inv: dict, item: str, qty: int, limit: float | None = None) -> bool:
    """`limit`: the carrier's own limit where their people sets one (peoples.carry_limit); the law's otherwise."""
    return carry_weight(inv) + LAW["weights"].get(item, 1) * qty <= (LAW["carry_limit"] if limit is None else limit)


def check_state(state: dict, events: list[dict]) -> list[str]:
    """Invariants over the staged world (Design v3 section 9.1, the parts not already enforced per event)."""
    out = []
    ents = state["entities"]
    died = {e["payload"]["entity"]: e.get("seq", 0) for e in events if e["kind"] == "status_change" and e["payload"].get("to") in ("dead", "departed")}
    for e in events:
        for p in e.get("participants", []):
            if p["role"] == "actor" and ents.get(p["id"], {}).get("status") in ("dead", "departed") and e["kind"] != "status_change" \
                    and not e.get("seq", 0) < died.get(p["id"], -1):           # what they did before dying this turn stands
                out.append(f"{e['id']}: {p['id']} acts while {ents[p['id']]['status']}")
    touched = {p["id"] for e in events for p in e.get("participants", [])} | {c["entity"] for e in events for c in e.get("changes", [])}
    for eid in sorted(touched):                          # only what this turn touched: an old violation never bricks later turns
        x = ents.get(eid)
        if x is None:
            continue
        for f in ("partner", "master", "heir_of", "widow_of"):
            if isinstance(x.get(f), str) and x[f] not in ents:
                out.append(f"{eid}.{f} names unknown {x[f]}")
        for f in ("parents", "children"):
            for k in x.get(f) or []:
                if k not in ents:
                    out.append(f"{eid}.{f} names unknown {k}")
    seqs = {e.get("seq") for e in events}
    claims = state.get("claims")
    if claims:
        for b in state.get("beliefs", []):
            if b.get("source_event") in seqs and b["claim_id"] not in claims:
                out.append(f"{b['holder_id']} believes unknown claim {b['claim_id']}")
    for eid in sorted(touched):
        x = ents.get(eid)
        if x is None:
            continue
        if x.get("type") in ("pc", "npc"):
            loc = x.get("loc")
            if loc is not None and ents.get(loc, {}).get("type") != "loc":
                out.append(f"{eid} is at {loc}, which is not a place")
            hp, mx = x.get("hp"), x.get("hp_max")
            if hp is not None and (hp < 0 or (mx is not None and hp > mx)):
                out.append(f"{eid} hp {hp} outside [0, {mx}]")
            for k, v in x.get("inventory", {}).items():
                if isinstance(v, (int, float)) and v < 0:
                    out.append(f"{eid} holds {v} {k}")
    for iid, item in state["open_items"].items():
        for who in (item.get("holder"), item.get("counterparty")):
            if who and who not in ents:
                out.append(f"{iid} names unknown {who}")
    return out + causal_problems(state, events)


SETTLEMENT_KINDS = ("city", "town", "village", "waypoint")


def settlement_of(state: dict, loc: str | None) -> str | None:
    """The settlement a place belongs to, read from canon alone (a site's `parent` chain), or None."""
    ents = state["entities"]
    seen = set()
    while loc and loc in ents and loc not in seen:
        e = ents[loc]
        if e.get("type") != "loc":
            return None
        if e.get("kind") in SETTLEMENT_KINDS:
            return loc
        seen.add(loc)
        loc = e.get("parent")
    return None


def home_town(state: dict, eid: str) -> str | None:
    """The settlement whose off-screen life simulates a person: where they live (offscreen.townsfolk's rule)."""
    e = state["entities"].get(eid) or {}
    return settlement_of(state, e.get("home_loc") or e.get("loc"))


def near_towns(state: dict) -> set:
    """The settlements of the living PCs: simulated every turn, a day at a time (phase 40 level of detail)."""
    return {settlement_of(state, e.get("loc")) for e in state["entities"].values()
            if e.get("type") == "pc" and e.get("status", "alive") == "alive"} - {None}


def watch_towns(state: dict) -> set:
    """Settlements where the watch has business this turn (phase 39): where a crime or a report was made, where its
    suspect lives or is, where an open mystery lies, where a case is open. Each is synced before the watch acts."""
    from .watch import WT
    ents = state["entities"]
    out = set()
    for c in state.get("claims", {}).values():
        if c.get("deed") in WT["crime_deeds"] or c.get("kind") == "report":
            out.add(settlement_of(state, (c.get("origin") or {}).get("place")))
            x = ents.get(c.get("about") or "", {})
            out |= {settlement_of(state, x.get("loc")), settlement_of(state, x.get("home_loc"))}
    for k, e in ents.items():
        if e.get("type") == "thread" and e.get("kind") in ("case", "mystery") and e.get("stage") in ("open", "warrant", "confronted",
                                                                                                     "patrol", "bounty_signalled", "bounty"):
            out |= {e.get("town"), settlement_of(state, e.get("site"))}
            s = ents.get(e.get("suspect") or "", {})
            out |= {settlement_of(state, s.get("loc")), settlement_of(state, s.get("home_loc"))}
    return out - {None}


def touched_people(state: dict, ev: dict) -> set:
    """NPCs an event reads or changes: its participants, the people its changes write, and a learner."""
    ents = state["entities"]
    ids = {p["id"] for p in ev.get("participants", [])} | {c["entity"] for c in ev.get("changes", [])}
    if ev["kind"] == "learn":
        ids.add(ev["payload"].get("entity"))
    return {x for x in ids if ents.get(x, {}).get("type") == "npc"}


def death_time(state: dict, eid: str, events=()) -> int | None:
    """When a person died: their death in `events`, else the time canon's status atom took the value."""
    for e in events:
        if e["kind"] == "status_change" and e["payload"].get("entity") == eid and e["payload"].get("to") == "dead":
            return e.get("t_start", 0)
    if state["entities"].get(eid, {}).get("status") != "dead" or "atoms" not in state:
        return None
    from .project import _open_atom
    a = _open_atom(state, eid, "status")
    return a["valid_from"] if a else None


def causal_problems(state: dict, events: list[dict]) -> list[str]:
    """D2 causal order (absent_town_catchup_v1 3.5) over one turn's events, in seq order:
    * late sync: an event dated on day d that reads or changes a person of a settlement other than the PC's own, while
      that settlement's off-screen life was simulated only up to an earlier day (its `advance` events in this turn are
      walked in order). The PC's settlement is advanced at the end of the turn, a day at a time, and is exempt;
    * the dead: nobody acts, witnesses or learns after their death. In another settlement this is judged by the clock
      (a catch-up may record a death dated earlier than what follows it); in the PC's own by the order of record, as the
      actor check above does (its catch-up runs after the action, the near level of detail)."""
    out = []
    ents = state["entities"]
    near = near_towns(state)
    first = {}
    for e in events:
        if e["kind"] == "advance":
            first.setdefault(e["payload"]["town"], e["payload"].get("from_day"))
    sim = {}
    dead_at, dead_seq = {}, {}
    for e in events:
        if e["kind"] == "status_change" and e["payload"].get("to") == "dead":
            dead_at.setdefault(e["payload"]["entity"], e.get("t_start", 0))
            dead_seq.setdefault(e["payload"]["entity"], e.get("seq", 0))
    town_of: dict = {}

    def town(x):
        if x not in town_of:
            town_of[x] = home_town(state, x)
        return town_of[x]

    for e in events:
        if e["kind"] == "advance":
            sim[e["payload"]["town"]] = e["payload"]["to_day"]
            continue
        t = e.get("t_start", 0)
        day = t // cal.MIN_PER_DAY
        people = touched_people(state, e)
        for x in sorted(people):
            s = town(x)
            if s is None or s in near:
                continue
            done = sim[s] if s in sim else first[s] if s in first else ents.get(s, {}).get("sim_day")
            if done is not None and day > done:
                out.append(f"{e['id']}: late sync: touches {x} of {s} on day {day}, simulated to day {done}")
        if e["kind"] == "status_change":
            continue
        acting = {p["id"] for p in e.get("participants", []) if p["role"] in ("actor", "witness")}
        if e["kind"] == "learn":
            acting.add(e["payload"].get("entity"))
        for x in sorted(acting & people):
            if x not in dead_at:
                died = death_time(state, x)
                if died is None:
                    continue
                dead_at[x], dead_seq[x] = died, -1
            if town(x) in near:
                late = dead_seq[x] < e.get("seq", 0) and t > dead_at[x]
            else:
                late = t > dead_at[x]
            if late:
                out.append(f"{e['id']}: {x} takes part after their death")
    return out


PROPER_RE = re.compile(r"(?<![.!?\"“]\s)(?<!^)\b([A-Z][a-z]{2,})\b")


def invented_names(text: str, known: set[str]) -> list[str]:
    """Capitalised words mid-sentence that match no entity, month, weekday, sacred name or local word."""
    out = []
    for sent in re.split(r"(?<=[.!?])\s+", text):
        words = sent.split()
        for w in words[1:]:
            w2 = re.sub(r"[^A-Za-z'-]", "", w)
            if len(w2) >= 3 and w2[0].isupper() and w2[1:].islower() and w2 not in known and w2.rstrip("'s") not in known:
                out.append(w2)
    return sorted(set(out))


def known_names(state: dict, sociolect: list, extra: list = ()) -> set[str]:
    names = set(LAW["allowed_proper"]) | set(extra)
    for e in state["entities"].values():
        names |= {w.strip("'s") for w in re.findall(r"[A-Za-z']+", e.get("name", ""))}
    names |= {m["name"] for m in cal.CAL["months"]} | set(cal.CAL["weekdays"])
    names |= {w for t in sociolect for w in re.findall(r"[A-Za-z']+", t.get("term", "")) if w[:1].isupper()}
    return names


def law_lines(world_rules: list[str]) -> list[str]:
    return [f"LAW {r}" for r in world_rules]
