"""Autonomy: the world goes on without the player (docs/systems/16_autonomy.md).

Time only advances when the player acts, but when it does, the world catches up: people follow their daily
routines, scheduled events (faction clocks, complications) fire when due, and friends and rivals meet and
change how they feel about each other. Settling is lazy and local: only the player's current settlement is
brought up to date (level of detail); other towns are settled when the player arrives. Everything that
happens is a canon event, ordered in time, so it is perceived, remembered and replayed like anything else.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from . import calendar as cal
from . import region as R
from . import survival as SURV

AU = json.loads((Path(__file__).resolve().parents[1] / "rules" / "autonomy.json").read_text())


def _rand(seed, *k) -> float:
    return int.from_bytes(hashlib.sha256(":".join(map(str, (seed, *k))).encode()).digest()[:4], "big") / 2**32


def routine_loc(npc: dict, t: int) -> str | None:
    r = npc.get("routine")
    if not r:
        return None
    night = cal.date(t)["part"] in AU["night_parts"]
    return r.get("night" if night else "day")


def _settlement(region, loc):
    try:
        return R.settlement_of(region, loc)["id"]
    except KeyError:
        return None


def _daylight(t: int) -> int:
    """The first moment at or after `t` that is not night: nobody sets out on the road in the dark."""
    while cal.date(t)["part"] in AU["night_parts"]:
        mod = t % cal.MIN_PER_DAY
        nxt = [start for start, _ in cal.CAL["day_parts"] if start > mod]
        t = t - mod + (nxt[0] if nxt else cal.MIN_PER_DAY)
    return t


def _walk_home(state: dict, region: dict, eid: str, npc: dict, here: str, home: str, pc_loc: str, t0: int, t1: int) -> dict | None:
    """A person released from the cells of another town walks home (SIM-03, XS-15b). They set out at first light after
    their release and arrive after the road's own travel time (region.travel_minutes, the PC's journey time), and the
    move is dated at their arrival, so no one crosses the country in no time. The departure is anchored on the release
    (`jailed_until`), so how the player splits time never delays it. Someone too ill to walk, in the player's company
    (a departure waits for the player, as the timetable's do) or with no road home stays where they are."""
    from . import mechanics as M
    from . import place as PL
    released = npc.get("jailed_until")
    if released is None or PL.bedbound(npc) or npc.get("loc") == pc_loc:
        return None
    road = R.travel_minutes(region, here, home, "foot")
    if road is None:
        return None
    want = PL.scheduled(npc, t1, region, state)
    dest = want if want in state["entities"] and _settlement(region, want) == home else npc.get("home_loc")
    if dest not in state["entities"] or dest == npc.get("loc"):
        return None
    arrive = _daylight(released) + road + (M.WITHIN_SETTLEMENT_MIN if dest != home else 0)
    if arrive > t1:
        return None                                       # still on the road
    at = arrive if arrive > t0 else t1                    # settled lazily: an arrival overdue is recorded now, as routine moves are
    left = sorted(x["id"] for x in state["entities"].values() if x.get("type") in ("npc", "pc") and x["id"] != eid
                  and x.get("loc") == npc["loc"] and x.get("status", "alive") == "alive" and not SURV.away_on_road(state, x))
    e = M.ev("move", {"entity": eid, "from": npc["loc"], "to": dest, "mode": "walk"},
             changes=[(eid, "loc", "set", npc["loc"], dest)], participants=[(eid, "actor")] + [(x, "witness") for x in left],
             summary=f"{npc['name']} walks home to {state['entities'].get(home, {}).get('name', 'their town')}"[:160], loc=dest, salience=0)
    e["at"] = at
    return e


def places_of(region: dict, loc: str) -> set:
    """A settlement's own node and every site in it (a site alone counts only itself)."""
    try:
        s = R.settlement_of(region, loc)
    except KeyError:
        return {loc}
    return {s["id"]} | {x["id"] for x in s["sites"]} if s["id"] == loc else {loc}


def last_left(db, pc: str, places: set) -> tuple[int, int] | None:
    """(seq, time) of the PC's last move out of `places` to somewhere else, from the memory index's `move` rows (one per
    move, keyed by the one moved; a PC's move is indexed at its destination), or None if they never left."""
    for seq, t, to, src in db.execute("SELECT seq, t, loc, src FROM move WHERE entity=? ORDER BY seq DESC", (pc,)):
        if src in places and to not in places:
            return seq, t
    return None


def comings_and_goings(events, state: dict, places: set, since: int, until: int | None = None) -> dict[str, list[str]]:
    """Who arrived at, left, or died at `places` in (since, until], net: someone who came and went again is neither, and
    the PC is never counted. Moves are read from the log's `move` events (`events`, in order: their payloads say from and
    to); deaths, births and newcomers from canon (the status atom; the day a person was born or came). This is the hook
    "who arrived or left since you last looked" needs (I1 deferred it: the state's event chain holds no payloads)."""
    from .project import _open_atom
    until = state["clock"] if until is None else until
    first_from, last_to = {}, {}
    for e in events:
        p = e.get("payload") or {}
        if e["kind"] != "move" or not since < e["t_start"] <= until or not ({p.get("from"), p.get("to")} & places):
            continue
        first_from.setdefault(p["entity"], p.get("from"))
        last_to[p["entity"]] = p.get("to")
    ents = state["entities"]
    arrived = {w for w in last_to if first_from[w] not in places and last_to[w] in places}
    left = {w for w in last_to if first_from[w] in places and last_to[w] not in places}
    lo, hi = since // cal.MIN_PER_DAY, until // cal.MIN_PER_DAY
    for k, e in ents.items():                              # born here or come to live here since
        if e.get("type") != "npc" or e.get("loc") not in places or k in left:
            continue
        came = (e.get("arrived_day"), e.get("born_day") if e.get("parents") else None)
        if any(isinstance(d, int) and lo < d <= hi for d in came):
            arrived.add(k)
    died = set()
    for k, e in ents.items():
        if e.get("type") == "npc" and e.get("status") == "dead" and (e.get("loc") in places or e.get("home_loc") in places):
            a = _open_atom(state, k, "status")
            if a and since < a["valid_from"] <= until:
                died.add(k)
    pcs = {k for k, e in ents.items() if e.get("type") == "pc"}
    return {"arrived": sorted(arrived - pcs - died), "left": sorted(left - pcs - died), "died": sorted(died)}


def since_last_here(store, db, state: dict, region: dict, pc: str, loc: str | None = None) -> dict[str, list[str]]:
    """Comings and goings at the PC's settlement (or `loc`'s) since the PC last left it; empty if they never left. Reads
    the committed log from the PC's departure on (`store.events`), so it costs what the absence recorded."""
    here = loc or state["entities"][pc]["loc"]
    town = _settlement(region, here)
    places = places_of(region, town) if town else {here}
    gone = last_left(db, pc, places)
    if gone is None:
        return {"arrived": [], "left": [], "died": []}
    return comings_and_goings(store.events(gone[0] + 1), state, places, gone[1], state["clock"])


def settle(state: dict, region: dict, pc: str, t0: int, t1: int, seed, engaged=(), flags=None) -> list[dict]:
    """Proposed events for (t0, t1]: due schedules, routine moves in the PC's settlement, off-screen meetings.
    Each proposal carries `at` (game time) and is returned in time order. Someone `engaged` with the PC in this turn's
    action (a party to it, or a speaker in its scene) and standing where the PC stands does not walk off at its end:
    nobody leaves mid-exchange and is then heard answering at a place they had left (W1-CU); they go on a later turn."""
    from . import mechanics as M
    out: list[dict] = []
    for row in sorted(state["schedule"].values(), key=lambda r: (r["due_t"], r["id"])):
        if row["status"] == "pending" and t0 < row["due_t"] <= t1:
            changes = []
            for fx in row.get("effects", []):
                if "faction" in fx and fx["faction"] in state["entities"]:
                    clock = state["entities"][fx["faction"]].get("clock", {})
                    before = clock.get("filled")
                    if before is not None:
                        after = min(clock.get("segments", 6), before + fx.get("clock", 1))
                        if after != before:
                            changes.append((fx["faction"], "clock.filled", "inc", before, after))
            e = M.ev("schedule_fire", {"id": row["id"]}, changes=changes, summary="a scheduled event comes due",
                     visibility=row.get("visibility", "secret"), salience=2)
            e["at"] = row["due_t"]
            out.append(e)
    here = _settlement(region, state["entities"][pc]["loc"])
    if here is None:
        return out
    doors_opened: set = set()
    whole: list[list[dict]] = []                          # a door's release is its two events together, never one of them
    for eid, npc in sorted(state["entities"].items()):
        if npc.get("type") != "npc" or npc.get("status", "alive") != "alive" or _settlement(region, npc.get("loc", "")) != here:
            continue
        if (npc.get("jailed_until") or 0) > t1:              # in the cells (phase 39): no routine until released
            continue
        from . import place as PL                         # the role's timetable shapes the day (WLD5-17)
        home = _settlement(region, npc.get("home_loc") or "")
        if home and home != here and npc.get("jailed_until") is not None:   # released far from home (SIM-03): the road home
            e = _walk_home(state, region, eid, npc, here, home, state["entities"][pc]["loc"], t0, t1)
            if e:
                out.append(e)
            continue
        if eid in engaged and npc.get("loc") == state["entities"][pc]["loc"]:
            continue
        from . import encounters as ENC0                  # someone met on the road goes on their way when their time is up
        due = ENC0.moves_on_at(npc)
        if due is not None and due <= t1:
            from . import effects as FXM
            seen = sorted(x["id"] for x in state["entities"].values() if x.get("type") in ("npc", "pc") and x["id"] != eid
                          and x.get("loc") == npc["loc"] and x.get("status", "alive") == "alive")
            e = FXM.moves_on(state, eid, f"{npc['name']} goes on their way", seen)
            e["at"] = max(t0 + 1, min(t1, due))
            out.append(e)
            continue
        from . import effects as FXC0
        from . import psychology as PSY0
        if FXC0.out_looking(state, npc, t1, PSY0.PS["go_look_away_minutes"]):   # stepped out to look at something: not back yet (phase 45)
            continue
        from . import things as T0                        # nobody leaves their own door wedged once the one who wedged it has gone
        if npc["loc"] != state["entities"][pc]["loc"] and npc["loc"] not in doors_opened and T0.hold(state, npc.get("loc")) \
                and FXC0.own_door_due(state, npc, npc["loc"], t1):
            freed = FXC0.pulled_free(state, eid, npc["loc"])
            for o in freed:
                o["at"] = t1
            whole.append(freed)
            out += freed
            doors_opened.add(npc["loc"])
        want = PL.scheduled(npc, t1, region, state, state["entities"][pc]["loc"])
        if npc.get("habits", {}).get("avoids_pc") and npc.get("loc") == state["entities"][pc]["loc"]:
            here_sites = [x["id"] for x in R.settlement_of(region, npc["loc"])["sites"] if x["id"] != npc["loc"]]
            want = npc.get("home_loc") if npc.get("home_loc") != npc["loc"] else (here_sites[0] if here_sites else None)
        if want and want != npc.get("loc") and want in state["entities"] and _settlement(region, want) == here:
            from . import effects as FXC
            from . import things as T                     # held doors (phase 45): the one inside pulls the hold out; a fast hold keeps
            opened = []                                   # the one outside out, a loose one gives way to their shove
            forced = FXC.pulled_free(state, eid, want, forced=True, own=FXC.own_door_due(state, npc, want, t1)) \
                if T.hold(state, want) and want not in doors_opened else []
            if T.hold(state, want) and want not in doors_opened and not forced:
                continue                                  # kept out: they stay, and the door they would have left by stays as it is
            if T.hold(state, npc["loc"]) and npc["loc"] not in doors_opened:
                opened = FXC.pulled_free(state, eid, npc["loc"])
                whole.append(opened)
                doors_opened.add(npc["loc"])
            if forced:
                whole.append(forced)
                opened += forced
                doors_opened.add(want)
            for o in opened:
                o["at"] = t1
            out += opened
            left = sorted(x["id"] for x in state["entities"].values() if x.get("type") in ("npc", "pc") and x["id"] != eid
                          and x.get("loc") == npc["loc"] and x.get("status", "alive") == "alive" and not SURV.away_on_road(state, x))
            e = M.ev("move", {"entity": eid, "from": npc["loc"], "to": want, "mode": "walk"},
                     changes=[(eid, "loc", "set", npc["loc"], want)], participants=[(eid, "actor")] + [(x, "witness") for x in left],
                     summary=f"{npc['name']} goes about their day", loc=want, salience=0)
            e["at"] = t1
            out.append(e)
    # one chance per pair per evening, at a fixed moment, so how the player splits time never changes the outcome
    for day in range(cal.day(t0), cal.day(t1) + 1):
        at = day * cal.MIN_PER_DAY + AU["meeting"]["minute_of_day"]
        if not t0 < at <= t1:
            continue
        seen = set()
        for key, r in sorted(state["relationships"].items()):
            a, b = key.split("|")
            if pc in (a, b) or (b, a) in seen:
                continue
            seen.add((a, b))
            ea, eb = state["entities"].get(a, {}), state["entities"].get(b, {})
            if ea.get("status", "alive") != "alive" or eb.get("status", "alive") != "alive":
                continue                                 # the dead keep no appointments
            if ea.get("loc") != eb.get("loc") or _settlement(region, ea.get("loc", "")) != here:
                continue
            if _rand(seed, "meet", a, b, day) >= AU["meeting"]["chance"]:
                continue
            if r.get("affection", 0) >= 1:
                axis, d, cap = AU["meeting"]["friend_axis"]
            elif r.get("resentment", 0) >= 1:
                axis, d, cap = AU["meeting"]["rival_axis"]
            else:
                continue
            if r.get(axis, 0) >= cap:
                continue
            e = {"_relate_npc": (a, b, axis, d), "at": at, "loc": ea.get("loc")}
            out.append(e)
    out.sort(key=lambda e: e["at"])
    out = out[:AU["max_events_per_settle"]]
    kept = {id(e) for e in out}                           # the cap never keeps half a release: drop the half it kept
    cut = {id(e) for grp in whole if any(id(e) in kept for e in grp) and not all(id(e) in kept for e in grp) for e in grp}
    out = [e for e in out if id(e) not in cut]
    return out + follow_through(state, region, pc, t1, seed, moving={e["payload"]["entity"] for e in out if e.get("kind") in ("move", "status_change")}, flags=flags)   # nobody who walks off or goes on their way acts


def promised_before(state: dict, item: dict, t: int) -> bool:
    """The promise was made a while before `t` (rules outcomes initiative.favour_after_minutes): a good turn is done
    later, never in the same breath as the promise."""
    from . import outcomes as OUTC
    evs = state.get("events", [])
    seq = item.get("event_seq")
    made = evs[seq]["t_start"] if isinstance(seq, int) and seq < len(evs) and evs[seq].get("seq") == seq else t
    return t - made >= OUTC.OC["initiative"]["favour_after_minutes"]


def _today(state: dict, day: int, test) -> bool:
    """Did an event of today pass `test`? Reads back the projected history, newest first, a turn at a time, and stops at
    the first turn with nothing of today in it. Not at the first older row: a turn's catch-up rows (a town's days lived,
    rumour) are stamped on earlier days than the rows before them (soak 2026-11-22: one person's gift twice a day)."""
    evs = state.get("events", [])
    cur, today = None, False
    for i in range(len(evs) - 1, -1, -1):
        row = evs[i]
        if row.get("turn") != cur:
            if cur is not None and not today:
                return False
            cur, today = row.get("turn"), False
        if row["t_start"] // cal.MIN_PER_DAY < day:
            continue
        today = True
        if test(row):
            return True
    return False


def earned(state: dict, npc: str, pc: str, axis: str, before_day: int | None = None) -> int:
    """How many of the reasons kept for `npc`'s view of the PC on `axis` (or axes, comma-separated) are deeds of play
    (events of a played turn, not the seeded past), optionally only those before `before_day`: a bond the PC built."""
    rel = state.get("relationships", {}).get(f"{npc}|{pc}") or {}
    evs = state.get("events", [])
    return sum(1 for ax in axis.split(",") for _size, seq, *_ in (rel.get("reasons") or {}).get(ax, [])
               if isinstance(seq, int) and seq < len(evs) and evs[seq].get("seq") == seq and evs[seq].get("turn", 0) > 0
               and (before_day is None or evs[seq]["t_start"] // cal.MIN_PER_DAY < before_day))


def approach(w, spoke) -> dict | None:
    """Someone here speaks to the PC first (initiative, A10-05 / A4-11): {npc, kind} or None. A person approaches for a
    reason of their own, in this order: a debt the PC owes them has fallen due, they have news of their own the PC has not
    heard, they need something the PC could fetch (an errand: terms, binding only on the PC's yes), the PC did them a
    kindness they remember, or they are curious about the stranger. Rate-limited so nobody interrupts constantly: at most
    once a day per person (their own roll for each window_minutes span under approach.chance), never someone who spoke with the PC within
    approach.quiet_minutes (`spoke(npc)` gives their recent words with the PC, newest last), nor someone cold toward the PC,
    asleep or jailed. Read-side: nothing is stored; what they say is the scene's planned line."""
    from . import codex as CDX
    from . import emergence as EMG
    from . import personality as PER
    from . import relationships as REL
    from . import speech as SP
    A = AU["approach"]
    st, pc, now = w.state, w.pc, w.now
    here = st["entities"][pc].get("loc")
    if _settlement(w.region, here or "") is None or cal.date(now)["part"] in AU["night_parts"]:
        return None
    day = now // cal.MIN_PER_DAY
    for npc in sorted(k for k, e in st["entities"].items() if e.get("type") == "npc" and e.get("status", "alive") == "alive"
                      and e.get("loc") == here and (e.get("jailed_until") or 0) <= now):
        if _rand(w.seed, "approach", npc, now // A["window_minutes"]) >= A["chance"] or SP._greet_warmth(w, npc) == "cold":
            continue
        said = spoke(npc)
        if any(now - (u.get("t") or 0) < A["quiet_minutes"] for u in said):
            continue
        if any((u.get("t") or 0) // cal.MIN_PER_DAY == day and (u.get("act", "").startswith("approach") or str(u.get("topic", "")).startswith("approach:"))
               for u in said):                                # a news or errand approach keeps its content's act; its topic marks it
            continue
        ax = REL.axes(st, npc, pc)
        kinds = {"debt": SP._debt_due(w, npc) is not None,
                 "news": CDX.news_for(st, npc, pc, now) is not None,
                 "need": EMG.offer(w, npc) is not None,
                 "thanks": ax["affection"] >= A["thanks_affection"] and ax["resentment"] <= 0,
                 "rumour": SP._pick_rumour(w, st["entities"][npc], [], __import__("random").Random(f"{w.seed}:approach:{npc}:{day}")) is not None,
                 "town": PER.traits(st["entities"][npc], w.seed)["sociability"] >= A["town_sociability"] and bool(SP._town_talk(w, st["entities"][npc])),
                 "ask": not any(u.get("act") == "approach_ask" for u in said) and PER.traits(st["entities"][npc], w.seed)["curiosity"] >= A["ask_curiosity"]}
        kind = next((k for k in A["kind_order"] if kinds.get(k)), None)
        if kind:
            return {"npc": npc, "kind": kind}
    return None


def follow_through(state: dict, region: dict, pc: str, t1: int, seed, moving=(), flags=None) -> list[dict]:
    """People act on what they promised and on how they feel about the PC, where the PC is (batch AG3).

    - A good turn someone promised the PC (a persuasion's commitment) is done when they are with the PC: they hand over
      something useful they have, and the promise is kept (effects.follow_through).
    - Someone the PC has made fond of them by sustained kindness (D9: affection at the threshold, at least two deeds of
      play that raised their affection, one of them on an earlier day, no grudge) sometimes presses something
      small on them, once a day at most.
    - Someone the PC has given a grudge (resentment earned in play) sometimes talks the PC down, once a day at most: a
      claim that travels as rumour.
    Nobody walking off in this same settle (`moving`) acts, at most one hand-over reaches the PC per settle (two gifts never
    race for the PC's pack), and nothing is coin. Proposals carry `at` = t1."""
    from . import effects as FXC
    from . import outcomes as OUTC
    from . import relationships as REL
    here = state["entities"][pc].get("loc")
    if _settlement(region, here or "") is None:
        return []
    I, goods = OUTC.OC["initiative"], [tuple(x) for x in OUTC.OC["gift_goods"] if x[0] != "copper"]
    present = sorted(k for k, e in state["entities"].items() if e.get("type") == "npc" and e.get("status", "alive") == "alive"
                     and e.get("loc") == here and (e.get("jailed_until") or 0) <= t1 and k not in moving)
    out, day, handed = [], t1 // cal.MIN_PER_DAY, False
    for item in OUTC.favours_due(state, pc, t1):
        if item["holder"] in present and not handed and promised_before(state, item, t1):
            evs = FXC.follow_through(state, item["holder"], pc, item["id"], goods, here, flags=flags)
            handed = handed or bool(evs)
            out += evs
    for npc in present:
        name = state["entities"][npc]["name"]
        ax = REL.axes(state, npc, pc)
        if not handed and ax["affection"] >= I["kindness_affection_at"] and ax["resentment"] <= 0 \
                and _rand(seed, "kindness", npc, day) < I["kindness_chance"] and earned(state, npc, pc, "affection") >= I["kindness_deeds"] \
                and earned(state, npc, pc, "affection", before_day=day) >= 1:
            summary = I["kindness_summary"].format(npc=name)
            tipped = f"{name} tips the PC off"
            if not _today(state, day, lambda r: r.get("summary") in (summary, tipped)):
                evs = FXC.kindness(state, npc, pc, goods, here, tip=OUTC.tellable(state, npc, pc), flags=flags)
                handed = handed or bool(evs)
                out += evs
        elif ax["resentment"] >= I["gossip_resentment_at"] and _rand(seed, "gossip", npc, day) < I["gossip_chance"] \
                and earned(state, npc, pc, "resentment") >= 1:
            said = I["gossip"].format(npc=name, pc=state["entities"][pc]["name"])
            if not any(c.get("statement") == said and (c.get("origin") or {}).get("t", -1) // cal.MIN_PER_DAY == day
                       for c in state.get("claims", {}).values()):
                n = 1 + max([int(k.split("-")[1]) for k in state.get("claims", {})] or [0]) + sum(1 for e in out if e["kind"] == "claim")
                out += FXC.gossip(state, npc, pc, said, here, t1, n)
    for e in out:
        e["at"] = t1
    return out
