"""The in-turn timeline (docs/working/TURN_TIMELINE_PLAN_2026-11-20.md, step A): one ordered account of the PC's time in a
turn, read-only and pure.

Several systems judge one turn at different moments (peoples: sun, night mending, moonrise; conditions: healing;
survival: hunger, starving harm), each from its own view of the turn. This module builds the single chronological
reference they will share: the PC's segments of time (awake, asleep under a roof, asleep under the open sky, walking
the road, camped or waiting by the road), the PC's moves, meals (a journey plan's booked meals included), dawns,
full-moon rises, starving ticks and the PC's wound deadlines, with pure queries over them.

Consumers (step B): the peoples clock (peoples._clock, PEOP.step and PEOP.tail) builds one timeline per pass and reads
where the PC was at a moonrise (`loc_at`, `on_road_at`), who saw it there (`npc_loc_at`: off-screen moves are staged at
the turn's end, before that step) and the sun's exposure (`open_sky_at`) from it (B1, B2); the
conditions step (turn.conditions) reads the starving ticks and the PC's wound deadlines (`ticks`, `wound_deadline`) from
the turn's timeline (`for_turn`), the one tick list (B4: survival.starving_ticks and postponed are gone); a second
action of the turn (turn.second_action) is read against `state_after`, the journey as the timeline has it after the
first action (B5: survival.after_first is gone; C: survival.open_sky_spans and sheltered_spans are gone too). The
module writes nothing, changes no event's meaning, reads no file that replay hashes beyond what survival/peoples already
read, and needs no `project.SEMANTICS` bump.

Inputs (`build`):
- `st0`: the state at the start of the turn (`game.state`): its clock is the turn's start, its survival record says
  whether a journey was open when the turn began;
- `staged`: the state as the reader sees it (its clock is "now"); the PC's conditions, hit points and pack are read here;
- `events`: the turn's events so far;
- `plan`: the action's `survival_plan` (`journey_after`, `book`), when the action was a journey.

The journey, one answer (owner condition 1). The saved record is the START of the turn's view (survival saves the new
record last). A journey open at the start covers the turn from its start; one set out this turn, from its first road
span. A journey still open at the end (the plan's `journey_after`, or the saved record once survival has written it)
covers the rest of the turn; one that closes in the turn ends with its last leg: the arrival `move`, or the last day
walked home (a time_pass: walking home writes no move). Inside that window a bed at an inn or a barn on the way is still
the road (`on_road_at`) but under a roof (`roofed_at`, `open_sky`). Where the step-A helpers answered differently (a
first stage that ends under a roof; the time after a walk home), this is the answer the consumers now share
(runtime/tests/test_timeline_consumers.py).

Not here yet: the fed stage at an instant (`fed_stage_at`). A long wait's dozing (survival's
"long" piece) is awake time here: `asleep_at` is true only in a sleep the events name.

Same-minute order (owner condition 3): entries sort by (t, RANK[kind], seq, kind, data). `seq` is the source event's seq
(a booked meal not yet staged sorts after the turn's events in book order; a derived instant has seq 0); `data` is
compared as canonical JSON, so equal inputs always give an identical tuple. A move's entry sits at its END (the minute
the PC is somewhere else); a segment's at its start.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field

from . import calendar as cal
from . import survival as SURV

# Same-minute order of the entry kinds (lower first), with the reason for each neighbour:
#   segment     0  a span of time that begins at this minute frames everything that happens in it;
#   move       10  an arrival is complete before anything else at its minute is judged (a moonrise at the minute of
#                  arrival is at the destination, peoples._arrived_before uses `t_end <= t`);
#   meal       20  food eaten at a minute is eaten before the instants that minute brings are judged;
#   dawn       30  dawn after a meal (fed at dawn), before a wound's deadline (night mending can move it);
#   moonrise   40  the change at the rise, after the dawn's judgement (they never share a minute in the calendar);
#   wound_due  50  a wound due at the very minute of a starving tick heals first (`wound_deadline`: `t < heals_t`);
#   starve_tick 60 a tick last: it is owed by the starving time before its minute.
RANK = {"segment": 0, "move": 10, "meal": 20, "dawn": 30, "moonrise": 40, "wound_due": 50, "starve_tick": 60}

DAWN_MINUTE = 300               # the dawn peoples._clock judges night mending at: d * MIN_PER_DAY + 300
SEGMENTS = ("awake", "sleep_roofed", "sleep_open", "road", "camp")
ROAD_MOVE_MINUTES = 60          # a PC move longer than this is a walk on the road (survival.pieces, peoples._on_road_at)
OUTDOOR_MOVE_MINUTES = 30       # a move longer than this is out of doors; a shorter one is judged where it ends (peoples)


def _key(e: tuple):
    t, rank, seq, kind, data = e
    return (t, rank, seq, kind, json.dumps(data, sort_keys=True, default=str))


def _pc_in(e: dict, pc: str) -> bool:
    return any(p.get("id") == pc for p in e.get("participants", []) or [])


def _reason(e: dict) -> str:
    return str((e.get("payload") or {}).get("reason", ""))


def _is_sleep(reason: str) -> bool:
    return reason.startswith("the PC sleeps")


@dataclass(frozen=True)
class Timeline:
    """The ordered entries of one turn and the facts the queries read. Build it with `build`; never mutate it."""
    pc: str
    t0: int
    t1: int
    entries: tuple
    open_at_start: bool                      # a journey was open when the turn began (the saved record in st0)
    open_at_end: bool                        # a journey is open when the turn ends
    start_loc: str | None
    journey_end: str = ""                    # that journey as the record will carry it ("" when it closed or none was open)
    region: dict | None = field(default=None, compare=False, repr=False)
    _moves: tuple = field(default=(), repr=False)          # (t_start, t_end, from, to), by t_end then seq
    _road: tuple = field(default=(), repr=False)           # walked or camped road spans, long moves included
    _walked: bool = field(default=False, repr=False)       # the road spans include days walked or camped (a Realism journey)
    _roofed: tuple = field(default=(), repr=False)         # sleeps under a roof (an inn, a barn, one's own room)
    _sleeps: tuple = field(default=(), repr=False)         # every sleep of the PC
    _outside: tuple = field(default=(), repr=False)        # sleeps out of doors though `loc` is a roof (turned out of an inn)
    _ticks: tuple = field(default=(), repr=False)
    _wounds: tuple = field(default=(), repr=False)         # (cid, heals_t, since) of the PC's active conditions
    _npc_start: tuple = field(default=(), repr=False)      # (eid, loc) of every NPC at the turn's start
    _npc_moves: tuple = field(default=(), repr=False)      # (t_end, seq, eid, loc): the turn's NPC loc changes and arrivals

    # ---------- where ----------

    def loc_at(self, t: int):
        """Where `loc` puts the PC at minute `t`: where the turn began, then each PC move that had ended by `t`
        (peoples._loc_at)."""
        here = self.start_loc
        for _a, b, _frm, to in self._moves:
            if b <= t:
                here = to
        return here

    def npc_loc_at(self, eid: str, t: int):
        """Where `loc` puts NPC `eid` at minute `t`, by the same rule as the PC's `loc_at`: where they were when the turn
        began, then each change of their `loc` this turn (a move, off-screen life's walk, an arrest) that had ended by `t`.
        Off-screen moves are staged dated at the turn's end before the peoples step reads the state, so the staged `loc` is
        the END of the turn's answer, never the answer at an earlier instant (a moonrise during a wait). Someone made this
        turn is nowhere (None) before the minute they were made."""
        here = dict(self._npc_start).get(eid)
        for b, _seq, who, to in self._npc_moves:
            if who == eid and b <= t:
                here = to
        return here

    def journey_window(self) -> tuple[int, int | None] | None:
        """(start, end) of the journey in this turn, or None when the turn has none: it starts at the turn's start when a
        journey was open then, else at its first road span; it ends (exclusive) where the journey closes in this turn, the
        end of its last leg (the arrival move, or the last day walked home, which writes no move), and is None (open
        past the turn) when a journey is open at the end."""
        if not (self.open_at_start or self.open_at_end or self._road):
            return None
        start = self.t0 if self.open_at_start else min(a for a, _ in self._road)
        if self.open_at_end:
            return start, None
        end = max([b for _a, b in self._road] + [start])
        if self.open_at_start or self._walked:            # a Realism journey's last leg: the move that sets off as the road ends
            leg = [b for a, b, _f, _t in self._moves if a <= end < b]
            end = max([end] + leg)
        return start, end

    def on_road_at(self, t: int) -> bool:
        """Was the PC between settlements at minute `t`? One answer from the saved journey (the start of the turn), the
        turn's road spans and moves, and the journey left open at its end. A bed on the way is still the road."""
        if any(a <= t < b for a, b in self._road):
            return True
        win = self.journey_window()
        if win is None:
            return False
        start, end = win
        return start <= t and (end is None or t < end)

    def asleep_at(self, t: int) -> bool:
        return any(a <= t < b for a, b in self._sleeps)

    def _move_at(self, t: int):
        for a, b, frm, to in sorted(self._moves):
            if a <= t < b:
                return a, b, frm, to
        return None

    def _open_air(self, place) -> bool:
        if self.region is None:
            raise ValueError("timeline built without a region: the place's own sky cannot be judged")
        from . import place as PL
        return place is not None and PL.open_air(self.region, place)

    def open_sky_at(self, t: int) -> bool:
        """Under the open sky at minute `t` (day or night, whatever the weather): never in a bed under a roof; always in a
        sleep the events put out of doors (turned out of an inn, `loc` still the inn); on a move,
        outdoors if it is longer than a short walk, else judged where it ends; on the road; else where `loc` puts them."""
        if any(a <= t < b for a, b in self._roofed):
            return False
        if any(a <= t < b for a, b in self._outside):
            return True
        mv = self._move_at(t)
        if mv is not None:
            return mv[1] - mv[0] > OUTDOOR_MOVE_MINUTES or self._open_air(mv[3])
        if self.on_road_at(t):
            return True
        return self._open_air(self.loc_at(t))

    def roofed_at(self, t: int) -> bool:
        return not self.open_sky_at(t)

    def _cuts(self, a: int, b: int) -> list[int]:
        pts = {a, b}
        for x, y in list(self._road) + list(self._roofed) + list(self._sleeps) + list(self._outside):
            pts |= {x, y}
        for x, y, _f, _t in self._moves:
            pts |= {x, y}
        return sorted(p for p in pts if a <= p <= b)

    def open_sky(self, a: int, b: int) -> list[tuple[int, int]]:
        """The spans of [a, b) spent under the open sky, merged and in order."""
        out = []
        cuts = self._cuts(a, b)
        for x, y in zip(cuts, cuts[1:]):
            if y > x and self.open_sky_at(x):
                if out and out[-1][1] == x:
                    out[-1] = (out[-1][0], y)
                else:
                    out.append((x, y))
        return out

    # ---------- the body ----------

    def ticks(self) -> list[int]:
        """The minutes this turn's starving harm ticks fall due, as survival.step's harm clock counts them over the turn's
        time so far (the journey's booked meals included), up to the last tick before the collapse floor."""
        return list(self._ticks)

    def wound_deadline(self, cid: str) -> int | None:
        """When the PC's condition `cid` heals once the starving ticks it reaches first have slowed it a day each (a tick
        at the very minute it heals comes after the healing), as the same wait split into shorter turns would (each tick's
        harm slows only wounds still active). None for an unknown condition."""
        heals, since = next(((h, s) for c, h, s in self._wounds if c == cid), (None, None))
        if heals is None:
            return None
        for t in sorted(self._ticks):
            if t < heals and (since is None or t >= since):    # a tick before the wound was taken slows nothing of it
                heals += SURV.H["heal_delay_hours"] * 60
        return heals

    # ---------- the instants ----------

    def of(self, kind: str) -> list[tuple]:
        return [e for e in self.entries if e[3] == kind]

    def instants(self, kind: str) -> list[int]:
        return [e[0] for e in self.entries if e[3] == kind]

    def segments(self) -> list[tuple[int, int, str]]:
        return [(e[4]["t0"], e[4]["t1"], e[4]["kind"]) for e in self.entries if e[3] == "segment"]


def _journey_open(st, pc) -> bool:
    return SURV.on_road(st, pc)


def _booked_meals(staged: dict, pc: str, events: list[dict], plan: dict | None) -> list[tuple[int, str]]:
    """The plan's meals that the turn has not staged yet, as survival's `_stage_plan` will book them: a loaf the pack covers
    (in book order), or a find off the land. Once `_stage_plan` has run they are ordinary events and come from there."""
    if not plan:
        return []
    staged_marks = {(e["t_end"], e.get("summary", "")) for e in events if e.get("kind") in ("consume", "discover")}
    inv = dict(staged["entities"][pc].get("inventory") or {})
    out = []
    for b in sorted(plan.get("book", []), key=lambda x: x["t"]):
        if (b["t"], b.get("summary", "")) in staged_marks:
            continue
        if b["kind"] == "consume" and inv.get(b["itype"], 0) >= b["qty"]:
            inv[b["itype"]] -= b["qty"]
            if b["itype"] in SURV.H["edible"] and not b.get("summary", "").endswith(SURV.LOST_ON_ROAD):
                out.append((b["t"], b.get("summary", "")))
        elif b["kind"] == "forage":
            out.append((b["t"], b.get("summary", "")))
    return out


def _starving_ticks(st0: dict, staged: dict, events: list[dict], pc: str, extra_meals: list[int], survival: bool) -> list[int]:
    """The starving ticks survival.step's harm clock will charge for the turn so far, read from the start-of-turn record
    (the record survival saves last is the turn's start). The same clock as `step` (its `c.starved` stretches, then the
    starving time to now); a forced sleep or collapse `step` adds later is not in it (condition 4)."""
    if not survival:
        return []
    rec = SURV.record(st0, pc)
    ent = staged["entities"][pc]
    if rec is None or rec.get("mode") != "on" or not SURV.needs_food(staged, pc) or ent.get("hp") is None:
        return []
    H = SURV.H
    now = staged["clock"]
    segs, meals = SURV.pieces(events, pc, staged)
    c = SURV.advance(rec, segs, sorted(meals + list(extra_meals)), now, True)
    day, ticks, harm_t = H["harm_every_hours"] * 60, [], rec.get("harm_t")

    def run(start, until):
        n = max(0, (until - start) // day)
        ticks.extend(start + k * day for k in range(1, n + 1))
        return min(now, start + n * day)

    for sa, ate in c.starved:
        if sa is not None:
            harm_t = max(sa, rec.get("at", sa))
        elif rec.get("fed_stage") != "starving":
            harm_t = rec.get("at", ate)
        harm_t = run(ate if harm_t is None else harm_t, ate)
    if SURV.stage_of(round(c.fed, 2), H["stages"]) == "starving":
        if rec.get("fed_stage") != "starving" or c.starved:
            sa = c.starve_at
            harm_t = now if sa is None else min(now, max(sa, rec.get("at", sa)))
        run(now if harm_t is None else harm_t, now)
    # the ticks the PC's hit points can bear, read in time order: a wound that heals before a tick gives its hit points back
    # first (a tick at the very minute it heals comes after), and each tick borne slows the wounds still open then (as
    # wound_deadline reads them), so a later wound is not healed early by a budget its own slowing would have changed
    hp, floor, cap = ent["hp"], SURV.SV["collapse"]["at_hp"], ent.get("hp_max")
    delay = H["heal_delay_hours"] * 60
    open_ = [[c["heals_t"], c.get("since"), c.get("amount", 0)] for c in (ent.get("conditions") or {}).values()
             if c.get("status") == "active" and isinstance(c.get("heals_t"), int)]
    borne = []
    for t in ticks:
        for w in sorted(open_):
            if w[0] <= t:
                hp = hp + w[2] if cap is None else min(cap, hp + w[2])
                open_.remove(w)
        if hp - floor - 1 <= 0:
            break
        hp -= 1
        borne.append(t)
        for w in open_:
            if w[0] > t and (not isinstance(w[1], int) or t >= w[1]):
                w[0] += delay
    return borne


def build(st0: dict, staged: dict, events: list[dict], pc: str, plan: dict | None = None, *, region: dict | None = None,
          survival: bool | None = None) -> Timeline:
    """The turn's timeline from the start state, the state as read now, the turn's events and the journey plan. Pure:
    nothing is staged, nothing is mutated. `region` lets the place-based queries (open_sky, roofed_at) judge a place's
    own sky; `survival` says whether the campaign counts hunger (default: the start record is on)."""
    t0, t1 = st0["clock"], staged["clock"]
    j0 = _journey_open(st0, pc)
    if plan is not None:
        j1, jend = bool(plan.get("journey_after")), plan.get("journey_after") or ""
    elif SURV.record(staged, pc) != SURV.record(st0, pc):
        j1 = _journey_open(staged, pc)       # survival has saved this turn's record: its journey is the end's
        jend = (SURV.record(staged, pc) or {}).get("journey") or ""
    else:
        j1, jend = j0, (SURV.record(st0, pc) or {}).get("journey") or ""
    if survival is None:
        rec0 = SURV.record(st0, pc)
        survival = bool(rec0 and rec0.get("mode") == "on")
    entries = []
    moves, road, roofed, sleeps, outside = [], [], [], [], []
    raw = []                                # (t_start, t_end, seq, label) for the segment partition
    for e in events:
        k, p, seq = e.get("kind"), e.get("payload") or {}, e.get("seq", 0) or 0
        a, b = e.get("t_start", t0), e.get("t_end", t0)
        if k == "move" and p.get("entity") == pc:
            moves.append((a, b, p.get("from"), p.get("to"), seq))
            entries.append((b, RANK["move"], seq, "move", {"from": p.get("from"), "to": p.get("to"), "t_start": a, "t_end": b}))
            if b - a > ROAD_MOVE_MINUTES:
                road.append((a, b))
                raw.append((a, b, seq, "road"))
        elif k == "time_pass" and _pc_in(e, pc) and b > a:
            reason = _reason(e)
            if reason.startswith(SURV.ROAD_WALK):
                road.append((a, b))
                raw.append((a, b, seq, "road"))
            elif _is_sleep(reason):
                sleeps.append((a, b))
                if SURV._roofed(reason):
                    roofed.append((a, b))
                    raw.append((a, b, seq, "sleep_roofed"))
                else:
                    if SURV._outdoors(reason):
                        outside.append((a, b))
                    if SURV.ROAD_CAMP in reason:
                        road.append((a, b))
                    raw.append((a, b, seq, "sleep_unroofed"))
            elif SURV.ROAD_CAMP in reason:
                road.append((a, b))
                raw.append((a, b, seq, "camp"))
    moves.sort(key=lambda m: (m[1], m[4]))
    npc_start = tuple(sorted((eid, ent.get("loc")) for eid, ent in st0["entities"].items() if ent.get("type") == "npc"))
    npc_moves = []
    for e in events:                        # NPC whereabouts: every loc change of someone else, and anyone made this turn
        b, seq = e.get("t_end", t0), e.get("seq", 0) or 0
        if e.get("kind") == "create_entity":
            ent = (e.get("payload") or {}).get("entity") or {}
            if ent.get("type") == "npc" and ent.get("id") not in st0["entities"]:
                npc_moves.append((b, seq, ent["id"], ent.get("loc")))
        for c in e.get("changes", []) or []:
            if c.get("path") == "loc" and c.get("op") == "set" and c.get("entity") != pc:
                npc_moves.append((b, seq, c["entity"], c.get("after")))
    npc_moves.sort(key=lambda m: (m[0], m[1]))
    walked = len(road) > len([m for m in moves if m[1] - m[0] > ROAD_MOVE_MINUTES])
    tl = Timeline(pc=pc, t0=t0, t1=t1, entries=(), open_at_start=j0, open_at_end=j1,
                  start_loc=st0["entities"][pc].get("loc"), journey_end=jend, region=region,
                  _moves=tuple((a, b, f, to) for a, b, f, to, _s in moves), _road=tuple(sorted(road)), _walked=walked,
                  _roofed=tuple(sorted(roofed)), _sleeps=tuple(sorted(sleeps)), _outside=tuple(sorted(outside)))

    # the PC's segments: a partition of [t0, t1] by what the events say, the journey covering the rest
    cuts = sorted({t0, t1} | {x for a, b, _s, _l in raw for x in (a, b) if t0 <= x <= t1}
                  | {x for a, b, _f, _t in tl._moves for x in (a, b) if t0 <= x <= t1}
                  | {x for x in ([min(a for a, _ in road)] if road else []) if t0 <= x <= t1})
    segs = []
    for x, y in zip(cuts, cuts[1:]):
        if y <= x:
            continue
        here = [r for r in raw if r[0] <= x < r[1]]
        label = here[-1][3] if here else None
        if label == "sleep_roofed":
            kind, asleep = "sleep_roofed", True
        elif label == "sleep_unroofed":
            kind, asleep = ("camp" if tl.on_road_at(x) else "sleep_open"), True
        elif label == "road":
            kind, asleep = "road", False
        elif label == "camp" or tl.on_road_at(x):
            kind, asleep = "camp", False
        else:
            kind, asleep = "awake", False
        if segs and segs[-1][2] == kind and segs[-1][3] == asleep and segs[-1][1] == x:
            segs[-1] = (segs[-1][0], y, kind, asleep)
        else:
            segs.append((x, y, kind, asleep))
    for a, b, kind, asleep in segs:
        entries.append((a, RANK["segment"], 0, "segment", {"kind": kind, "t0": a, "t1": b, "asleep": asleep}))

    # meals: the turn's own, then the plan's booked ones not yet staged
    _segs, meals = SURV.pieces(events, pc, staged)
    meal_seq = {}
    for e in events:
        if e.get("kind") in ("consume", "transfer") and e.get("t_end") in meals:
            meal_seq.setdefault(e["t_end"], e.get("seq", 0) or 0)
    for m in meals:
        entries.append((m, RANK["meal"], meal_seq.get(m, 0), "meal", {"booked": False}))
    booked = _booked_meals(staged, pc, events, plan)
    for i, (m, summary) in enumerate(booked):
        entries.append((m, RANK["meal"], 10 ** 9 + i, "meal", {"booked": True, "summary": summary}))

    # dawns and full-moon rises in (t0, t1], as peoples._clock counts them
    for d in range(t0 // cal.MIN_PER_DAY, t1 // cal.MIN_PER_DAY + 1):
        dawn = d * cal.MIN_PER_DAY + DAWN_MINUTE
        if t0 < dawn <= t1:
            entries.append((dawn, RANK["dawn"], 0, "dawn", {"day": d}))
        moon = cal.moon(d)
        rise = d * cal.MIN_PER_DAY + moon["rise"]
        if moon["full"] and t0 < rise <= t1:
            entries.append((rise, RANK["moonrise"], 0, "moonrise", {"day": d, "loc": tl.loc_at(rise), "road": tl.on_road_at(rise)}))

    # starving ticks and the PC's wound deadlines
    ticks = _starving_ticks(st0, staged, events, pc, [m for m, _s in booked], survival)
    for t in ticks:
        entries.append((t, RANK["starve_tick"], 0, "starve_tick", {}))
    wounds = []
    for cid, c in sorted((staged["entities"][pc].get("conditions") or {}).items()):
        if c.get("status") == "active" and c.get("heals_t") is not None:
            wounds.append((cid, c["heals_t"], c.get("since")))
            if t0 < c["heals_t"] <= t1:
                entries.append((c["heals_t"], RANK["wound_due"], 0, "wound_due", {"cid": cid, "heals_t": c["heals_t"]}))

    entries.sort(key=_key)
    return Timeline(pc=pc, t0=t0, t1=t1, entries=tuple(entries), open_at_start=j0, open_at_end=j1, start_loc=tl.start_loc,
                    journey_end=jend, region=region, _moves=tl._moves, _road=tl._road, _walked=walked, _roofed=tl._roofed, _sleeps=tl._sleeps,
                    _outside=tl._outside,
                    _ticks=tuple(ticks), _wounds=tuple(wounds), _npc_start=npc_start, _npc_moves=tuple(npc_moves))


def for_turn(game, staged: dict, events: list[dict], out=None) -> Timeline:
    """The turn's timeline as a step mid-turn reads it: the start state (`game.state`), the state and events staged so far,
    the action's journey plan, the region, and whether the campaign counts the body's needs."""
    return build(game.state, staged, events, game.pc, getattr(out, "survival_plan", None), region=game.region,
                 survival=SURV.active(game))


def state_after(tl: Timeline, staged: dict) -> dict:
    """The state a later action of the turn (turn.second_action) is read against: canon as staged so far (where the PC
    is: `loc_at(t1)` is the staged `loc`, every PC move being staged), with the PC's journey as this timeline says it
    stands at the end of the actions so far (`journey_end`: the plan's `journey_after`, else the record). Survival saves
    the record last, so the staged record still says the turn's START: after an arrival or a walk home it would put the
    PC on the road (a sleep at the inn read as a camp, nobody present). A read-only view, never staged."""
    rec = SURV.record(staged, tl.pc)
    if rec is None or (rec.get("journey") or "") == tl.journey_end:
        return staged
    rec = dict(rec, journey=tl.journey_end)
    prose = dict(staged.get("prose", {}))
    prose[tl.pc] = dict(prose.get(tl.pc) or {}, **{SURV.SECTION: SURV.record_text(rec)})
    return {**staged, "prose": prose}


def clock_pieces(events: list[dict], pc: str, staged: dict, plan: dict | None = None) -> tuple[list, list]:
    """(segments, meals) as survival's clock reads them, with the plan's booked meals not yet staged added."""
    segs, meals = SURV.pieces(events, pc, staged)
    return segs, sorted(meals + [m for m, _s in _booked_meals(staged, pc, events, plan)])
