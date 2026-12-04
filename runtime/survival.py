"""Survival in Realism (phase 47, docs/systems/47_survival.md): hunger, fatigue and the road as a hardship.

Runs only when the campaign's difficulty gives it the `survival` flag (runtime/difficulty.py); every hook below returns at
once otherwise, so a campaign without it writes no event and reads no rule from here.

Canon. The PC carries one `author` section, `survival`, rewritten (retcon) whenever it changes: the clocks' loads (hours
equivalent) as of a reference time `at`, the stages last told, the last meal and sleep, hunger harm owed back, collapses
and an open journey. Between writes a load grows at the plain awake rate, so the record plus the clock gives the state at
any time. What changes a clock is an ordinary event the turn already writes or that this module stages through the
existing kinds: a `consume` of carried food or a `transfer` paid for a meal (eating), a `time_pass` whose reason says the
PC sleeps and how well (sleeping), a `time_pass` on the road or a long `move` (travel), a `damage`/`heal` (hunger harm and
its mending), a `transfer`/`promise` (a rescue's price and the debt). No new event kind, no projector change: replay
re-applies the events as written, and `project.apply` never reads rules/survival.json.
"""
from __future__ import annotations

import json
import random
import re
from pathlib import Path

from . import calendar as cal
from . import conditions as CDN

ROOT = Path(__file__).resolve().parents[1]
SV = json.loads((ROOT / "rules" / "survival.json").read_text())
H, F, RD = SV["hunger"], SV["fatigue"], SV["road"]
SECTION = "survival"
SLEEP_RE = re.compile(SV["sleep_words"], re.I)
AWAKE_REASON = ", awake"                # mechanics._wait marks a wait the player kept awake on its time event
AWAKE_RE = re.compile(r"\b(?:stay(?:ing)?|keep(?:ing)?|remain(?:ing)?)\s+awake\b|\bon\s+watch\b|\bkeep(?:ing)?\s+(?:a\s+)?(?:watch|vigil)\b|\bstand(?:ing)?\s+(?:a\s+)?watch\b", re.I)
INT_KEYS = ("since", "at", "meal", "slept", "harm", "harm_t", "collapses", "told_at")
FLOAT_KEYS = ("fed", "rest")


# ---------- the switch ----------

def active(game) -> bool:
    """Survival runs for this campaign (the difficulty's `survival` flag)."""
    from . import difficulty as D
    return D.on(game, "survival")


# ---------- the record ----------

def record(state: dict, pc: str) -> dict | None:
    """The PC's survival record, parsed; None when there is none."""
    text = (state.get("prose", {}).get(pc) or {}).get(SECTION)
    if not text:
        return None
    rec = {}
    for line in text.splitlines():
        k, _, v = line.partition(":")
        k, v = k.strip(), v.strip()
        if k in INT_KEYS:
            rec[k] = int(v) if re.fullmatch(r"-?\d+", v) else 0
        elif k in FLOAT_KEYS:
            rec[k] = float(v) if re.fullmatch(r"-?\d+(?:\.\d+)?", v) else 0.0
        else:
            rec[k] = v
    return rec


def on(state: dict, pc: str) -> bool:
    rec = record(state, pc)
    return bool(rec and rec.get("mode") == "on")


def record_text(rec: dict) -> str:
    order = ("mode", "since", "at", "fed", "rest", "meal", "slept", "fed_stage", "rest_stage", "harm", "harm_t", "collapses", "journey")
    out = []
    for k in order:
        if k not in rec or rec[k] in (None, ""):
            continue
        v = rec[k]
        out.append(f"{k}: {round(v, 2) if isinstance(v, float) else v}")
    return "\n".join(out)


def fresh(t: int) -> dict:
    return {"mode": "on", "since": t, "at": t, "fed": 0.0, "rest": 0.0, "meal": t, "slept": t, "fed_stage": "well-fed",
            "rest_stage": "rested", "harm": 0, "harm_t": t, "collapses": 0}


def start_event(state: dict, pc: str, seq: int, t: int, turn: int, recorded_at: str, rec: dict | None = None) -> dict:
    """The `author` event that turns the clocks on (at creation, or when the player changes to Realism later)."""
    from . import project
    have = (state.get("prose", {}).get(pc) or {}).get(SECTION) is not None
    rec = rec or fresh(t)
    return {"id": f"EVT-{seq:06d}", "seq": seq, "turn": turn, "t_start": t, "t_end": t, "kind": "author", "participants": [],
            "changes": [], "visibility": "private", **project.stamp(), "recorded_at": recorded_at,
            "summary": "survival: the body's needs are counted from now" if rec.get("mode") == "on" else "survival: switched off by the player",
            "salience": 0, "payload": {"entity": pc, "section": SECTION, "text": record_text(rec), **({"retcon": True} if have else {})}}


# ---------- the clocks ----------

def stage_of(load: float, stages: list) -> str:
    name = stages[0][0]
    for n, at in stages:
        if load >= at:
            name = n
    return name


def _traits(state: dict, pc: str) -> set:
    """The PC's recorded people's feature and burden ids, through a tiny adapter: a campaign without a creation record (or
    a build without character.py's record) has none."""
    try:
        from . import character as CHAR
        rec = CHAR.recorded(state, pc) or {}
    except Exception:                                       # noqa: BLE001 - the adapter must work with or without it
        return set()
    return set(rec.get("features") or []) | set(rec.get("burdens") or [])


def needs_food(state: dict, pc: str) -> bool:
    """A people that needs no ordinary food (a vampire's own thirst is another system's) has no fed clock."""
    return not (_traits(state, pc) & set(SV["peoples"]["no_food"]))


def loads_at(rec: dict, t: int, state: dict | None = None, pc: str | None = None) -> tuple[float, float]:
    """(fed, rest) loads at `t`: the record's, plus plain awake time since."""
    h = max(0, t - rec.get("at", t)) / 60
    fed = rec.get("fed", 0.0) + h * H["rate"]["awake"]
    if state is not None and not needs_food(state, pc):
        fed = 0.0
    return fed, rec.get("rest", 0.0) + h * F["rate"]["awake"]


class Clock:
    """The two loads advanced through a turn's pieces of time, in order."""

    def __init__(self, rec: dict, food: bool = True):
        self.fed, self.rest, self.t = rec.get("fed", 0.0), rec.get("rest", 0.0), rec.get("at", 0)
        self.meal, self.slept, self.food = rec.get("meal", self.t), rec.get("slept", self.t), food
        self.starve_at = None                               # when the load last crossed into starving during this advance
        self.starved = []                                   # (crossed at or None: before this advance, ended at) per stretch a meal ended

    def run(self, t1: int, kind: str = "awake", residual: float | None = None) -> None:
        h = max(0, t1 - self.t) / 60
        if h <= 0:
            self.t = max(self.t, t1)
            return
        f0, t0 = self.fed, self.t
        if kind == "season":                                # a season of rest is provisioned: fed and rested at its end
            self.fed, self.rest, self.meal, self.slept = 0.0, 0.0, t1, t1
        elif kind == "sleep":
            self.fed += h * H["rate"]["sleep"]
            res = F["residual"]["poor"] if residual is None else residual
            if h >= F["min_sleep_hours"]:
                self.rest, self.slept = min(self.rest, res), t1
            else:
                self.rest = max(min(self.rest, res), self.rest - h * F["nap_factor"])
        elif kind == "long":                                # days waited: awake by day, asleep at night where one is
            self.fed += h * H["rate"]["awake"]
            self.rest, self.slept = (F["residual"]["poor"] if residual is None else residual), t1
        else:
            r = "road" if kind == "road" else "awake"
            self.fed += h * H["rate"][r]
            self.rest += h * F["rate"][r]
        if not self.food:
            self.fed = 0.0
        self._crossed(f0, t0, t1)
        self.t = t1

    def _crossed(self, f0: float, t0: int, t1: int) -> None:
        """Note when the fed load first reached the starving stage within a piece of time that began below it (a reset by a
        meal or a season clears it), so harm counts from then and not from the end of a long turn."""
        at = dict(H["stages"])["starving"]
        if self.fed < at:
            self.starve_at = None
        elif f0 < at:
            self.starve_at = t0 + round((at - f0) / (self.fed - f0) * (t1 - t0)) if self.fed > f0 else t1

    def ended(self, t: int, load: float) -> None:
        """A meal at `t` with the fed load at `load`: a starving stretch it ends is kept, so its harm still falls due."""
        if self.food and load >= dict(H["stages"])["starving"]:
            self.starved.append((self.starve_at, t))

    def eat(self, t: int) -> None:
        self.run(t)
        self.ended(t, self.fed)
        self.fed, self.meal = 0.0, t
        self.starve_at = None

    def work(self, fed_h: float, rest_h: float) -> None:
        if self.food:
            f0 = self.fed
            self.fed += fed_h
            self._crossed(f0, self.t, self.t)
        self.rest += rest_h


def _pc_in(e: dict, pc: str) -> bool:
    return any(p.get("id") == pc for p in e.get("participants", []))


def sleep_reason(quality: str, exposed: bool = False, where: str = "") -> str:
    return (f"the PC sleeps: {quality}" + (", exposed" if exposed else "") + (f", {where}" if where else ""))[:80]


def _residual(reason: str) -> float | None:
    m = re.match(r"the PC sleeps: (full|partial|poor)(, exposed)?", reason or "")
    if not m:
        return None
    return F["residual"][m.group(1)] + (F["exposure_extra"] if m.group(2) else 0)


LOST_ON_ROAD = " lost on the road"        # the summary of a thing that fell out of the pack: used up, not eaten
INTO_WORK = " go into the work"           # the summary of an ingredient used up in a craft (effects entity.create): not eaten


def pieces(events: list[dict], pc: str, state: dict | None = None) -> tuple[list, list]:
    """(segments, meals) of the PC's own time in these events: segments (t0, t1, kind, residual), meals (t)."""
    segs, meals = [], []
    edible, meal_for = set(H["edible"]), set(H["meal_for"])
    for e in events:
        k, p = e["kind"], e.get("payload") or {}
        dur = e["t_end"] - e["t_start"]
        if k == "time_pass" and _pc_in(e, pc) and dur > 0:
            reason = p.get("reason", "")
            res = _residual(reason)
            if res is not None:
                segs.append((e["t_start"], e["t_end"], "sleep", res))
            elif reason.startswith("the PC is on the road"):
                segs.append((e["t_start"], e["t_end"], "road", None))
            elif dur >= SV["season_days"] * cal.MIN_PER_DAY:
                segs.append((e["t_start"], e["t_end"], "season", None))
            elif dur >= SV["long_wait_hours"] * 60 and not reason.endswith(AWAKE_REASON):   # a long wait dozes, unless kept awake
                segs.append((e["t_start"], e["t_end"], "long", F["residual"]["poor"]))
        elif k == "move" and p.get("entity") == pc and dur > 60:
            segs.append((e["t_start"], e["t_end"], "road", None))
        elif k == "consume" and p.get("entity") == pc and p.get("itype") in edible and not e.get("summary", "").endswith((LOST_ON_ROAD, INTO_WORK)):
            meals.append(e["t_end"])               # a loaf lost on the road is a `consume` too (the schema has no reason field): not eaten
        elif k == "transfer" and p.get("from") == pc and p.get("for") in meal_for:
            meals.append(e["t_end"])
    return sorted(segs), sorted(meals)


def advance(rec: dict, segs: list, meals: list, t_end: int, food: bool = True) -> Clock:
    c = Clock(rec, food)
    marks = sorted([(s[0], 1, s) for s in segs] + [(m, 0, None) for m in meals])
    inside = {m for m in meals for s in segs if s[0] < m < s[1] and s[2] != "season"}
    for t, is_seg, s in marks:
        if is_seg:
            t0, t1, kind, res = s
            c.run(t0)
            c.run(t1, kind, res)
            last = max((m for m in inside if t0 < m < t1), default=None)
            if last is not None and c.food:                 # a meal inside the segment: hunger counts only the time after it
                rate = H["rate"][{"sleep": "sleep", "road": "road"}.get(kind, "awake")]
                c.ended(last, c.fed - (t1 - last) / 60 * rate)
                c.fed = (t1 - last) / 60 * rate
                c.meal = last
                at = dict(H["stages"])["starving"]
                c.starve_at = t1 - round((c.fed - at) / rate * 60) if c.fed >= at else None
        elif t not in inside:
            c.eat(t)
    c.run(t_end)
    return c


# ---------- sleep: where and how well ----------

def sleep_quality(state: dict, pc: str, seed, region: dict, present: list[dict], t: int) -> tuple[str, bool, str]:
    """(quality, exposed, where) for sleeping here now: one's own room (a rented room counts) is full rest; an inn's
    common-room floor, with the keeper's leave, partial; anywhere else rough and poor, exposed to foul or cold weather."""
    from . import home as HOME
    from . import place as PL
    from . import relationships as REL
    if on_road(state, pc):
        return "poor", _exposed(state, pc, seed, region, t, True), "camped by the road"
    if HOME.is_home_here(state, pc):
        return "full", False, "in your own room"
    here = state["entities"][state["entities"][pc]["loc"]]
    if here.get("kind") == SV["lodging_kind"]:
        keeper = next((p for p in present if p.get("role") == SV["keeper_role"]), None)
        if keeper is None or REL.axes(state, keeper["id"], pc).get("trust", 0) >= SV["keeper_min_trust"]:
            return "partial", False, "on the common-room floor"
        return "poor", _exposed(state, pc, seed, region, t, True), "turned out by the keeper, " + OUTSIDE_WALL
    outside = here.get("kind") in SV["outdoor_kinds"] or PL.open_air(region, here["id"])
    return "poor", _exposed(state, pc, seed, region, t, outside), "sleeping rough"


def _exposed(state, pc, seed, region, t, outside: bool) -> bool:
    if not outside:
        return False
    w = cal.weather(seed, cal.day(t))
    tr = _traits(state, pc)
    if tr & set(SV["peoples"]["cold_proof"]):              # cold does not reach them; wet still does
        return w["state"] in SV["exposure_weather"] and w["state"] not in ("snow", "sleet", "blizzard")
    return w["state"] in SV["exposure_weather"] or w.get("temp_c", 15) <= SV["exposure_cold_c"]


def is_sleep(it, now: int) -> bool:
    """The player chose to sleep: the words say so, or a wait until morning that starts at night."""
    hour = (now % cal.MIN_PER_DAY) // 60
    lo, hi = SV["night_hours"]
    if AWAKE_RE.search(it.text or ""):                       # "staying awake on watch": kept awake, whatever else it says
        return False
    if SLEEP_RE.search(it.text or ""):
        return True
    return it.until_part in SV["sleep_until"] and (hour >= lo or hour < hi)


def mark_sleep(w, it, events: list[dict], beats: list) -> None:
    """mechanics._wait hook: a sleep is a wait whose time_pass says so, with where and how well."""
    if not events or not is_sleep(it, w.now):
        return
    q, exposed, where = sleep_quality(w.state, w.pc, w.seed, w.region, w.present(), w.now)
    events[0]["payload"]["reason"] = sleep_reason(q, exposed, where)
    events[0]["summary"] = f"the PC sleeps ({q} rest)"
    words = {"full": "You sleep properly, " + where + ".", "partial": "You sleep, after a fashion, " + where + ".",
             "poor": "You sleep badly, " + where + "."}[q] + (" The weather gets into your bones." if exposed else "")
    if beats:
        beats[0].fact += f"; the PC sleeps {where} ({q} rest" + (", exposed to the weather" if exposed else "") + ")"
        beats[0].plain += " " + words


# ---------- the roll and the narrator ----------

def penalty(rec: dict | None) -> int:
    if not rec or rec.get("mode") != "on":
        return 0
    v = H["penalty"].get(rec.get("fed_stage", ""), 0) + F["penalty"].get(rec.get("rest_stage", ""), 0)
    return max(SV["penalty_floor"], v)


def roll_mod(state: dict, pc: str) -> tuple[int, str | None]:
    """(value, the record atom's code) for a roll: hunger and fatigue as last told; (0, None) without survival."""
    v = penalty(record(state, pc))
    if not v:
        return 0, None
    from .project import _open_atom
    atom = _open_atom(state, pc, f"prose.{SECTION}")
    return (v, atom["code"]) if atom else (0, None)


def cue(state: dict, pc: str) -> list[str]:
    """The PC's body for the narrator, in the line the PC's wounds use: only what the record says, nothing when well."""
    rec = record(state, pc)
    if not rec or rec.get("mode") != "on":
        return []
    parts = [H["cue"][rec["fed_stage"]] for _ in [0] if rec.get("fed_stage") in H["cue"]] + \
            [F["cue"][rec["rest_stage"]] for _ in [0] if rec.get("rest_stage") in F["cue"]]
    return [f"Your body now: {'; '.join(parts)}"] if parts else []


BODY_WORDS = {"hunger": (r"\b(?:hungry|hunger|starving|starved|famished|ravenous|stomach\s+(?:growls|rumbles|aches|twists)|empty\s+stomach)\b", 1),
              "fatigue": (r"\b(?:exhausted|exhaustion|tired|weary|bone-weary|heavy[- ]limbed|eyes\s+(?:droop|close)|yawn\w*)\b", 1)}


def allowed_body(state: dict, pc: str) -> dict | None:
    """What the PC's body may be said to feel (validation only); None without survival."""
    rec = record(state, pc)
    if not rec or rec.get("mode") != "on":
        return None
    return {"hunger": [n for n, _ in H["stages"]].index(rec.get("fed_stage", "well-fed")) >= 2,
            "fatigue": [n for n, _ in F["stages"]].index(rec.get("rest_stage", "rested")) >= 1}


def body_claims(sentence: str, allowed: dict, beats: str = "") -> list[str]:
    """Hunger or weariness the prose puts on the PC ("you", "your") that neither the record nor this turn's beats give:
    invented. A truthful mention passes."""
    low = sentence.lower()
    if not re.search(r"\b(?:you|your|yours)\b", low):
        return []
    out = []
    for k, (rx, _) in BODY_WORDS.items():
        if not allowed.get(k) and re.search(rx, low) and not re.search(rx, beats or "") and k not in (beats or ""):
            out.append(f"the PC {k} not in canon")
    return out


# ---------- words for the player ----------

def _n(k: int) -> str:
    return NUMBER_WORDS[k] if 0 <= k < len(NUMBER_WORDS) else str(k)


def when_words(t: int, now: int) -> str:
    d, dn = cal.day(t), cal.day(now)
    part = cal.date(t)["part"]
    if d == dn:
        return {"night": "tonight", "deep night": "in the small hours"}.get(part, f"this {part}")
    if d == dn - 1:
        return {"night": "last night", "deep night": "last night"}.get(part, f"yesterday {part}")
    n = dn - d
    return f"{NUMBER_WORDS[n]} days ago" if n < len(NUMBER_WORDS) else "many days ago"


NUMBER_WORDS = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"]


def status_lines(state: dict, pc: str) -> list[str]:
    rec = record(state, pc)
    if not rec or rec.get("mode") != "on":
        return []
    now = state["clock"]
    fed, rest = loads_at(rec, now, state, pc)
    fs, rs = stage_of(fed, H["stages"]), stage_of(rest, F["stages"])
    out = []
    if needs_food(state, pc):
        out.append(f"{H['words'][fs].capitalize()}; you last ate {when_words(rec.get('meal', now), now)}.")
    else:
        out.append("Ordinary food is nothing to you.")
    out.append(f"{F['words'][rs].capitalize()}; you last slept {when_words(rec.get('slept', now), now)}.")
    if rec.get("harm"):
        out.append("Hunger has worn you down; food will mend it.")
    j = journey(rec)
    if j:
        out.append(road_line(state, j))
    return out


def status_text(game) -> str:
    from . import difficulty as D
    lvl = D.level(game)
    head = f"Difficulty: {D.DF['levels'][lvl]['name']}." if lvl else "Difficulty: not set (play as before)."
    lines = status_lines(game.state, game.pc)
    if not lines:
        return head + " Your body's needs are not counted in this story."
    return " ".join([head] + lines)


# ---------- the turn step ----------

def step(game, staged: dict, events: list[dict], out, turn: int):
    """After the action: advance the clocks over this turn's time, stage any journey bookkeeping, hunger harm or its
    mending, a forced sleep, a collapse and its rescue, and write the record when it changed. Stage changes are told
    once, in `out.survival_note`."""
    if not active(game):
        return staged, events
    pc = game.pc
    rec = record(staged, pc)
    now = staged["clock"]
    if rec is None or rec.get("mode") != "on":
        rec = fresh(now) if rec is None or rec.get("mode") != "on" else rec
        staged = _write(game, staged, events, turn, rec, now, "survival: the body's needs are counted from now")
        return staged, events
    notes, changed = [], False
    plan = getattr(out, "survival_plan", None)
    # on the road at the end of the turn: the journey answer the timeline gives (runtime/timeline.py, `open_at_end`), asked
    # once here. The saved record is still the turn's START (this step saves the new one last); the action's plan carries
    # the journey it leaves (`journey_after`): a walk home closed it, a first stage opened it.
    road = journey(dict(rec, journey=plan.get("journey_after", "")) if plan is not None else rec) is not None
    if plan:
        staged, events = _stage_plan(game, staged, events, turn, plan)
        changed = True
    ref = getattr(out, "referee", None) or {}
    said = getattr(out, "pc_action", "") or ""
    got = gathering(said) if road else ("forage" if FORAGE_RE.search(said) else None)   # on the road: fish and hunt feed too
    if got and road and gathering_gap(game.seed, road_scene(staged, pc, game.seed, game.region) or {}, got, now):
        got = None                                         # the land here cannot give it (no water, the weather): nothing found
    if ref.get("band") in ("success", "partial") and got and _rural(game, staged, road):
        how = {"forage": "forages", "fish": "catches", "hunt": "hunts down"}[got]
        n0 = len(events)
        staged, events = _stage_plan(game, staged, events, turn, {"book": [{"kind": "forage", "t": now, "summary": f"the PC {how} enough to eat"}]})
        if road and len(events) > n0:                      # told plainly: the find was eaten at once (the day's food)
            notes.append({"forage": "You find enough to eat and eat it.", "fish": "You catch enough to eat and cook it over a small fire.",
                          "hunt": "You bring down enough to eat and cook it over a small fire."}[got])
        changed = True
    food = needs_food(staged, pc)
    segs, meals = pieces(events, pc, staged)
    c = advance(rec, segs, meals, now, food)
    fam = (getattr(out, "referee", None) or {}).get("family")
    if (getattr(out, "referee", None) or {}).get("band"):
        if fam in ("work", "craft"):
            c.work(H["labour_hours"], F["labour_hours"])
        elif fam == "fight":
            c.work(H["fight_hours"], F["fight_hours"])
    changed = changed or bool(segs or meals) or fam in ("work", "craft", "fight")
    new = dict(rec, at=now, fed=round(c.fed, 2), rest=round(c.rest, 2), meal=c.meal, slept=c.slept)
    if plan is not None:
        new["journey"] = plan.get("journey_after", "")
    # forced sleep: exhausted past the limit, judged over the time awake after the turn's last sleep (none after it: no more)
    woke = max((s[1] for s in segs if s[2] == "sleep"), default=None)
    if c.rest >= F["forced_after_hours"] and (woke is None or now > woke):
        fc = F["forced_chance"]
        per_hour = min(fc["max"], fc["base"] + fc["growth"] * (c.rest - F["forced_after_hours"]))
        p = 1 - (1 - per_hour) ** max(1 / 6, (now - (rec.get("at", now) if woke is None else woke)) / 60)
        if random.Random(f"{game.seed}:survival:forced:{now // 60}").random() < p:
            staged, events, text, slept_cross = _forced_sleep(game, staged, events, turn, out, new, now, road)
            if c.starve_at is None and slept_cross is not None:
                c.starve_at = slept_cross               # hunger crossed into starving during the forced sleep: harm counts from then
            notes.append(text)
            now = staged["clock"]
            changed = True
    fs, rs = stage_of(new["fed"], H["stages"]) if food else "well-fed", stage_of(new["rest"], F["stages"])
    # hunger harm: a slow clock while starving, never a death; at the floor a collapse instead. A starving stretch a meal
    # ended this turn (a journey's bread) still owes what fell due before the meal; the meal ends the stretch.
    collapsed = False
    for sa, ate in c.starved:
        if sa is not None:
            new["harm_t"] = max(sa, rec.get("at", sa))
        elif rec.get("fed_stage") != "starving":
            new["harm_t"] = rec.get("at", ate)
        staged, events, collapsed, due = _starving_due(game, staged, events, turn, out, new, now, ate)
        changed = changed or due
        if collapsed:
            break
    if fs == "starving" and not collapsed:
        if rec.get("fed_stage") != "starving" or c.starved:     # the harm clock runs from the crossing, not the turn's end
            sa = c.starve_at
            new["harm_t"] = now if sa is None else min(now, max(sa, rec.get("at", sa)))
        staged, events, collapsed, due = _starving_due(game, staged, events, turn, out, new, now, now)
        changed = changed or due
    if collapsed:
        notes.append("")                                  # the collapse tells itself in its own beat
        now = staged["clock"]
        fs, rs = "well-fed", stage_of(new["rest"], F["stages"])      # the collapse reset rest: the stage follows it
    if fs in ("well-fed", "peckish") and new.get("harm"):
        staged, events = _mend(game, staged, events, turn, new, now)
        changed = True
    for key, stage, table, texts in (("fed_stage", fs, H["stages"], SV["texts"]["hunger"]),
                                     ("rest_stage", rs, F["stages"], SV["texts"]["fatigue"])):
        old = rec.get(key)
        if old != stage:
            names = [n for n, _ in table]
            worse = names.index(stage) > names.index(old) if old in names else True
            if worse or names.index(old) >= 2 or (key == "rest_stage" and old != names[0] and stage == names[0]):
                notes.append(texts[stage])
            new[key] = stage
            changed = True
    if fs in ("hungry", "starving") and rec.get("fed_stage") != fs:
        offer = _keeper_offer(game, staged, road)
        if offer:
            notes.append(offer)
    if changed:
        f2, r2 = loads_at(new, staged["clock"])
        new["fed"], new["rest"], new["at"] = round(f2 if food else 0.0, 2), round(r2, 2), staged["clock"]
        staged = _write(game, staged, events, turn, new, staged["clock"], "survival: the body's state")
    staged = keep_camp(game, staged, events, turn, new, staged["clock"])   # the temporary road location: opened, or left behind
    if notes:
        out.survival_note = " ".join(n for n in notes if n)
    return staged, events


FORAGE_RE = re.compile(r"\b(?:forag\w*|gather\w*\s+(?:berries|nuts|roots|mushrooms|food|greens)|hunt\w*\s+for\s+food|look\w*\s+for\s+food|find\s+(?:some\s+)?food)\b", re.I)


def _rural(game, staged, road: bool | None = None) -> bool:
    """Food can be found off the land around a village or a waypoint, or on the open road, not in a town's streets.
    `road`: on the road at the end of the turn (`step` asks the turn's journey once); None reads the saved record."""
    from . import region as R
    if on_road(staged, game.pc) if road is None else road:     # an open journey: `loc` is still the town they set out from
        return True
    try:
        return R.settlement_of(game.region, staged["entities"][game.pc]["loc"])["kind"] in SV["forage_settlements"]
    except KeyError:
        return False


def note(out) -> str:
    return getattr(out, "survival_note", "")


def _write(game, staged, events, turn, rec, t, summary):
    have = (staged.get("prose", {}).get(game.pc) or {}).get(SECTION) is not None
    payload = {"entity": game.pc, "section": SECTION, "text": record_text(rec), **({"retcon": True} if have else {})}
    staged, e = game._raw(staged, "author", payload, t, t, turn, summary=summary, vis="private")
    events.append(e)
    game._checked.add(e["seq"])
    game._engine[e["seq"]] = "survival"
    return staged


def _add(game, staged, events, turn, kind, payload, t0, t1, parts=(), changes=(), summary="", loc=None, salience=1, unwilled=False):
    """Stage one event of the body or the road. Every one passes the turn's per-event authority check like any other,
    except the two a collapse imposes while the PC lies senseless (`unwilled`: the care paid from their purse and the debt
    for the rest), which nobody can will, like what a death leaves (turn.py estates)."""
    road = game.road_turn(staged) if hasattr(game, "road_turn") else on_road(staged, game.pc)   # out on the road: the town left behind sees none of it
    staged, e = game._raw(staged, kind, payload, t0, t1, turn, parts=parts, changes=changes,
                          loc=loc or staged["entities"][game.pc].get("loc"), summary=summary, salience=salience, vis="local")
    events.append(e)
    if unwilled:
        game._checked.add(e["seq"])
        game._engine[e["seq"]] = "survival"
    return staged


def _put(game, staged, events, turn, e: dict | None, t0, t1, salience=None, unwilled=False, loc=None):
    """Stage an event the effect core built (effects.py), from `t0` to `t1`; None (the core refused it) stages nothing."""
    if e is None:
        return staged
    return _add(game, staged, events, turn, e["kind"], e["payload"], t0, t1, parts=[(p["id"], p["role"]) for p in e["participants"]],
                changes=[tuple(c[k] for k in ("entity", "path", "op", "before", "after")) for c in e["changes"]], summary=e["summary"],
                salience=e["salience"] if salience is None else salience, unwilled=unwilled, loc=loc)


def _starving_due(game, staged, events, turn, out, rec, now, until):
    """The harm the starving time from the record's `harm_t` to `until` owes, staged at `now`: one tick a day, and at the
    floor a collapse instead. (staged, events, collapsed, anything due)."""
    every = H["harm_every_hours"] * 60
    ticks = (until - rec.get("harm_t", until)) // every    # one for each day starving
    if ticks <= 0:
        return staged, events, False, False
    heals = len(staged["entities"][game.pc].get("conditions") or {})    # each wound heals at most once: the walk always ends
    while ticks > 0:                                       # in time order: a wound that heals before a tick gives its hit points back first
        k = _ticks_before_a_heal(game, staged, rec.get("harm_t", until), ticks) if heals > 0 else ticks
        heals -= 1
        hp = staged["entities"][game.pc].get("hp")
        room = (hp - SV["collapse"]["at_hp"] - 1) if hp is not None else k
        if room > 0 and k > 0:
            staged, events = _harm(game, staged, events, turn, rec, now, min(k, room))
        if hp is not None and k > room:
            staged, events, _text = _collapse(game, staged, events, turn, out, rec, now)
            return staged, events, True, True
        ticks -= k
        if ticks > 0:                                      # the wound(s) due before the next tick heal now, at their own time
            tick = rec.get("harm_t", until) + every
            due = [x for x in CDN.due(staged, tick) if x[0] == game.pc and not game.lagging(staged, x[0], x[2]["heals_t"])]
            staged, events = game._heal(staged, events, turn, due)
    return staged, events, False, True


def _ticks_before_a_heal(game, staged, harm_t: int, ticks: int) -> int:
    """How many of the next `ticks` starving ticks fall before any of the PC's wounds heals (each tick that finds a wound
    unhealed slows it, as _harm does). `ticks` when none heals in between."""
    every, delay = H["harm_every_hours"] * 60, H["heal_delay_hours"] * 60
    first = ticks
    for c in (staged["entities"][game.pc].get("conditions") or {}).values():
        due, since = c.get("heals_t"), c.get("since")
        if c.get("status") != "active" or not isinstance(due, int):
            continue
        for j in range(1, first + 1):
            tick = harm_t + j * every
            if due <= tick:                                # healed before (or at) this tick: the ticks before it come first
                first = j - 1
                break
            if not isinstance(since, int) or tick >= since:
                due += delay
    return first


def _harm(game, staged, events, turn, rec, now, n: int = 1):
    pc = game.pc
    hp = staged["entities"][pc].get("hp")
    if hp is None:
        return staged, events
    ticks = n
    from . import effects as FXC
    e = FXC.wear_down(staged, pc, n, "hunger", "hunger wears the PC down")
    if e is None:                                          # nothing left to take: hunger never kills
        return staged, events
    n = e["payload"]["amount"]
    staged = _put(game, staged, events, turn, e, now, now)
    every, delay, t0 = H["harm_every_hours"] * 60, H["heal_delay_hours"] * 60, rec.get("harm_t", now)
    for cid, c in sorted((staged["entities"][pc].get("conditions") or {}).items()):   # wounds heal slower while starving
        due, slow, since = c.get("heals_t"), 0, c.get("since")   # each tick slows only a wound that existed at the tick and was
        for j in range(1, ticks + 1):                     # still unhealed then: one whose time came earlier in the interval heals then
            tick = t0 + j * every                         # (heal_due), unslowed; one taken after the tick is not slowed by it
            if isinstance(due, int) and tick < due and (not isinstance(since, int) or tick >= since):
                due, slow = due + delay, slow + 1
        if slow:
            staged = _put(game, staged, events, turn, FXC.slowed(staged, pc, cid, delay * slow,
                                                                 f"{c['kind']} ({c['site']}): slower to heal while starving"), now, now)
    rec["harm"] = rec.get("harm", 0) + n
    # the clock moves on by the ticks spent, so starving time short of the next tick carries into the next turn
    rec["harm_t"] = min(now, rec.get("harm_t", now) + ticks * H["harm_every_hours"] * 60)
    return staged, events


def _mend(game, staged, events, turn, rec, now):
    pc = game.pc
    ent = staged["entities"][pc]
    hp, cap = ent.get("hp"), ent.get("hp_max")
    back = min(rec["harm"], (cap - hp) if (cap is not None and hp is not None) else rec["harm"])
    if hp is not None and back > 0:
        staged = _add(game, staged, events, turn, "heal", {"entity": pc, "amount": back, "source": "fed again"}, now, now,
                      parts=[(pc, "target")], changes=[(pc, "hp", "set", hp, hp + back)], summary="food mends what hunger took")
    rec["harm"] = 0
    return staged, events


def _forced_sleep(game, staged, events, turn, out, rec, now, road: bool):
    """Sleep takes the PC where they stand. What it costs depends on where: nothing at home or an inn; in a public place
    a thief may lift some coin, or the watch moves the PC on. `road`: on the road at the end of the turn, the turn's own
    journey answer (`step`), not the saved start-of-turn record: back at the inn after walking home is the inn."""
    from . import home as HOME
    pc = game.pc
    w = game.world(staged)
    here = w.here()
    if road:            # an open journey: `loc` is still the place they set out from, but they are out on the road, in the open
        #                 (no inn, no thief or watch of that town)
        q, exposed, where = "poor", _exposed(staged, pc, game.seed, game.region, now, True), "by the road"
    else:
        q, exposed, where = ("partial", False, "where you sat") if (HOME.is_home_here(staged, pc) or here.get("kind") == SV["lodging_kind"]) \
            else ("poor", _exposed(staged, pc, game.seed, game.region, now, here.get("kind") in SV["outdoor_kinds"]), "where you dropped")
    t1 = now + F["forced_minutes"]
    from . import effects as FXC
    staged = _put(game, staged, events, turn, FXC.spend_time(staged, [(pc, "target")], F["forced_minutes"],
                                                             sleep_reason(q, exposed, "against your will"),
                                                             summary="sleep takes the PC where they are"), now, t1)
    c = Clock(dict(rec, at=now))
    c.run(t1, "sleep", F["residual"][q] + (F["exposure_extra"] if exposed else 0))
    rec.update(fed=round(c.fed, 2), rest=round(c.rest, 2), slept=t1, at=t1)
    crossed = c.starve_at                                  # when hunger crossed into starving inside the sleep, if it did
    text = "Exhaustion wins: you fall asleep " + where + "."
    tags = set() if road else set(here.get("tags", []))
    coin = staged["entities"][pc].get("inventory", {}).get("copper", 0)
    rng = random.Random(f"{game.seed}:survival:asleep:{now}")
    if q == "poor" and tags & set(SV["forced"]["robbed_tags"]) and coin and rng.random() < SV["forced"]["robbed_chance"]:
        n = min(coin, SV["forced"]["robbed_max"])
        staged = _put(game, staged, events, turn, FXC.used_up(staged, pc, "copper", n, f"while the PC slept, {n} copper was taken",
                                                              role="target"), t1, t1)
        text += f" You wake with {n} copper fewer in your purse."
    elif q == "poor" and tags & set(SV["forced"]["watch_tags"]):
        text += " A watchman shakes you awake and tells you to move along."
    else:
        text += " You wake stiff, hours later."
    _beat(out, "the PC falls asleep where they are and wakes hours later" + (f"; {n} copper was taken from the PC's purse meanwhile"
          if "fewer in your purse" in text else ""), text)
    return staged, events, "", crossed


def _collapse(game, staged, events, turn, out, rec, now):
    """Starving at the floor: the PC collapses, is found and fed at a cost (coin first, the rest a debt), and loses time.
    Never a death: the engine kills the PC only after a confirmed risk under standard mortality (phase 41)."""
    pc = game.pc
    CL = SV["collapse"]
    loc = staged["entities"][pc]["loc"]
    from . import region as R

    def town_of(lid):
        try:
            return R.settlement_of(game.region, lid)["id"]
        except KeyError:
            return None
    alive = [e for e in staged["entities"].values() if e.get("type") == "npc" and e.get("status", "alive") == "alive"
             and not game.lagging(staged, e["id"], now)]          # nobody from a town whose life has not caught up
    present = [e for e in alive if e.get("loc") == loc]
    town = town_of(loc)
    near = [e for e in alive if town and town_of(e.get("loc")) == town]
    pool = sorted(present, key=lambda e: (e.get("role") not in CL["rescuer_roles"], e["id"])) or \
        sorted(near, key=lambda e: (e.get("role") not in CL["rescuer_roles"], e["id"]))
    # on the road at the end of the turn, the one answer the timeline gives (runtime/timeline.py): the journey this turn's
    # record carries (`rec` holds the plan's `journey_after`), not the saved record, which is still the turn's START (a
    # first stage ending in a barn is the road; a walk home is the inn)
    who = None if journey(rec) is not None else (pool[0] if pool else None)
    t1 = now + CL["minutes"]
    from . import effects as FXC
    staged = _put(game, staged, events, turn, FXC.spend_time(staged, [(pc, "target")] + ([(who["id"], "actor")] if who else []), CL["minutes"],
                                                             "the PC lies collapsed from hunger", summary="the PC collapses from hunger",
                                                             salience=2), now, t1)
    coin = staged["entities"][pc].get("inventory", {}).get("copper", 0)
    paid = min(coin, CL["cost_copper"])
    owe = CL["cost_copper"] - paid
    name = who["name"] if who else "the people who found you"
    care = f"{name}'s care" if who else "the care of the people who found you"
    if paid and who:
        staged = _put(game, staged, events, turn, FXC.care_paid(staged, pc, who["id"], paid, f"the PC's care costs {paid} copper"),
                      t1, t1, unwilled=True)
    elif paid:
        staged = _put(game, staged, events, turn, FXC.used_up(staged, pc, "copper", paid, f"the PC pays {paid} copper to those who found them",
                                                              role="target"), t1, t1)
    if owe and who:
        n = 1 + max([int(k.split("-")[1]) for k in staged["open_items"]] or [0])
        staged = _add(game, staged, events, turn, "promise", {"id": f"OI-{n:06d}", "holder": pc, "counterparty": who["id"],
                      "wording": f"Repay {owe} copper to {who['name']}.", "due_t": t1 + CL["due_days"] * cal.MIN_PER_DAY},
                      t1, t1, parts=[(pc, "target"), (who["id"], "actor")], summary="a debt for the PC's care", salience=2, unwilled=True)
    rec.update(collapses=rec.get("collapses", 0) + 1, meal=t1, fed=0.0, rest=float(F["residual"]["partial"]), slept=t1, harm_t=t1, at=t1)
    text = (f"You collapse from hunger. You come to hours later in {care}, fed broth and bread"
            + (f"; it cost {paid} copper" if paid else "") + (f", and {owe} copper more is owed for it" if owe and who else "") + ".")
    _beat(out, f"the PC collapses from hunger and is found and fed by {name}" + (f"; the care costs {paid} copper" if paid else "")
          + (f"; the PC owes {owe} copper more" if owe and who else ""), text)
    return staged, events, ""


def _beat(out, fact: str, plain: str) -> None:
    """A beat the body imposes: what it opens to the narrator is falling, waking and coming to, nothing the player chose."""
    from . import mechanics as M
    from . import prose as P
    out.involuntary = sorted(set(out.involuntary) | set(P.INVOLUNTARY["hurt"]) | set(P.INVOLUNTARY["rest"]) | set(P.INVOLUNTARY["arrival"]))
    n = len(out.beats) + 1
    out.beats.append(M.Beat(f"b{n}", "change", fact, plain))
    out.stop = f"b{n}"


def _keeper_offer(game, staged, road: bool | None = None) -> str:
    """An innkeeper here sees a hungry PC and says what a meal costs: words only, buying is still the player's. `road`: on
    the road at the end of the turn (`step` asks the turn's journey once); None reads the saved record."""
    from . import world as W
    pc = game.pc
    if on_road(staged, pc) if road is None else road:      # the inn is days behind: nobody there sees the PC
        return ""
    loc = staged["entities"][pc]["loc"]
    keeper = next((e for e in staged["entities"].values() if e.get("type") == "npc" and e.get("loc") == loc
                   and e.get("role") == SV["keeper_role"] and e.get("status", "alive") == "alive"), None)
    if not keeper:
        return ""
    return f"The innkeeper sees the look of you and nods at the pot over the fire: a meal is {W.price(keeper, 'meal')} copper."


# ---------- the road ----------

def journey(rec: dict | None) -> dict | None:
    """The open journey in the record: dest, origin, total and done minutes of walking (always from the origin), mode, when it
    began, and whether the PC is walking back to the origin."""
    if not rec or not rec.get("journey"):
        return None
    parts = rec["journey"].split("|")
    if len(parts) < 6:
        return None
    return {"dest": parts[0], "origin": parts[1], "total": int(parts[2]), "done": int(parts[3]), "mode": parts[4], "since": int(parts[5]),
            "back": len(parts) > 6 and parts[6] == "1"}


def on_road(state: dict, pc: str) -> bool:
    """A journey is open: the PC is between settlements. Canon keeps their `loc` at the place they set out from until they
    arrive (one `move`, as today) or turn back; while on the road nobody there is with them (turn.world)."""
    return journey(record(state, pc)) is not None


def away_on_road(state: dict, e: dict) -> bool:
    """A player character whose canonical `loc` is a place they have set out from: they are not in that room (witness lists)."""
    return e.get("type") == "pc" and on_road(state, e["id"])


ROAD_WALK = "the PC is on the road"
ROAD_CAMP = "camped by the road"


# where a sleep was under a roof (sleep_quality and the road's nights): a camp, sleeping rough or a forced sleep is not
_ROOFED = ("in your own room", "on the common-room floor", "at the inn in ", "in a barn at ")


def _roofed(reason: str) -> bool:
    return reason.startswith("the PC sleeps") and any(w in reason for w in _ROOFED)


# a sleep explicitly out of doors though `loc` stays indoors: turned out of an inn by its keeper (sleep_quality)
OUTSIDE_WALL = "against the wall outside"


def _outdoors(reason: str) -> bool:
    return reason.startswith("the PC sleeps") and OUTSIDE_WALL in reason


def away(game, out) -> bool:
    """The PC spends this turn on the road and ends it there (a journey open before it, or one this turn leaves open):
    nobody at the place they set out from comes or goes in their scene."""
    plan = getattr(out, "survival_plan", None)
    if plan is not None:
        return bool(plan.get("journey_after"))
    return active(game) and on_road(game.state, game.pc)


def road_line(state: dict, j: dict) -> str:
    name = state["entities"].get(j["origin"] if j["back"] else j["dest"], {}).get("name", "your destination")
    left = max(0, j["done"] if j["back"] else j["total"] - j["done"])
    days = round(left / 60 / RD["stage_hours"])
    ahead = "less than a day" if days < 1 else f"about {NUMBER_WORDS[min(days, 10)]} day{'s' if days != 1 else ''}"
    return f"You are on the road to {name}, {ahead} of walking still ahead."


def _path(region: dict, a: str, b: str) -> list[tuple[str, int, str]]:
    """[(settlement, minutes from a, terrain of the leg reaching it)] along the shortest foot route, a first."""
    from . import region as R
    best, prev, frontier = {a: 0.0}, {}, [(0.0, a)]
    while frontier:
        frontier.sort()
        d, x = frontier.pop(0)
        if x == b:
            break
        if d > best.get(x, 1e18):
            continue
        for nb, r in R.neighbors(region, x):
            if "foot" not in r["hours"]:
                continue
            nd = d + r["hours"]["foot"]
            if nd < best.get(nb, 1e18):
                best[nb], prev[nb] = nd, (x, r["terrain"])
                frontier.append((nd, nb))
    if b not in best:
        return []
    out, x = [], b
    while x != a:
        out.append((x, int(round(best[x] * 60)), prev[x][1]))
        x = prev[x][0]
    return [(a, 0, "")] + out[::-1]


def _factor(state, pc) -> float:
    f = 1.0
    for tid, v in SV["peoples"]["travel_factor"].items():
        if tid in _traits(state, pc):
            f = max(f, v)
    return f


STAGE_WORDS = re.compile(r"\b(?:stages?|day by day|one day|a day at a time|by days?)\b", re.I)
DECLINE = re.compile(r"^\s*(?:no|nope|nay|not\s+(?:now|yet|today)|maybe(?:\s+later)?|later|never\s*mind|cancel|i\s+stay|stay)\b[\s.!,]*$", re.I)
STAY_TEXT = "You stay where you are."
GO_ON = re.compile(r"^\s*(?:i\s+)?(?:yes|go on|continue|carry on|keep going|keep walking|press on|walk on|onward|on|set off|move on)\b", re.I)
# a road choice is the whole line: the verb, then only road words ("on", "along the road", "to <place>"); anything else
# ("I continue to rest here", "I go on sleeping", "I return to sleep") is read by the ordinary interpreter (PR #6 review)
_ROAD_TAIL = r"(?:\s+(?:on|onwards?|ahead|forward|along|the|road|way|walking|travell?ing|then|again|now|please|towards?|to|for|home|back))*"
YES_LEAD = re.compile(r"^\s*(?:yes|yeah|aye|ok(?:ay)?|sure)\s*[,.!]*\s*", re.I)
GO_BACK = re.compile(r"^\s*(?:i\s+)?(?:turn back|go back|head back|walk back|return)\b", re.I)
ON_ROAD_OK = re.compile(r"^\s*(?:i\s+)?(?:eat|drink|sleep|camp|rest|wait|nap|make camp|lie down|check|look in my|forage|inventory|inv\b|"
                        r"say\b|mutter|whisper|talk to myself)|^\s*[\"\u201c]", re.I)   # words said aloud never conflict with the road
                        # (other deeds are played on the road scene: turn.world, road_guard)


def reply(game, text: str, pending: dict | None) -> tuple[str, str | None]:
    """Before the turn reads the words: an answer to the journey question ("yes" goes straight through, "stages" stops
    each day), or, on the road, the road's own answers (go on, turn back) as the travel line they stand for. Anything else
    on the road that the road cannot hold comes back as mode "road" with the question to show instead."""
    if not active(game) or text.startswith("/"):
        return text, None
    if pending and pending.get("kind") == "journey":
        from . import agency as AGN
        from . import discretion as DISC                   # one reading of an answer: only an affirmative choice selects
        if DISC.affirms(text, STAGE_WORDS, strict=True):
            return "yes", "stages"
        if STAGE_WORDS.search(text) or DECLINE.search(text):   # the option named but not chosen ("I don't want to travel in
            return STAY_TEXT, "stay"                       # stages", "stages? no."), or a plain no: the PC stays, nothing is written
        return text, ("straight" if AGN.is_confirmation(text) else None)
    j = journey(record(game.state, game.pc))
    if not j:
        return text, None
    ents = game.state["entities"]
    from . import discretion as DISC
    ahead, behind = (j["origin"], j["dest"]) if j["back"] else (j["dest"], j["origin"])   # walking home: going on is going home
    # a road verb that is denied, hedged or asked keeps the road question; one followed by anything but road words
    # ("I go on sleeping", "I return to sleep") is read by the ordinary interpreter
    # a leading "yes" only acknowledges the question: "Yes, turn back." turns back, "Yes, go on." goes on; a bare "Yes." goes on
    body = YES_LEAD.sub("", text, count=1) if YES_LEAD.match(text) and YES_LEAD.sub("", text, count=1).strip(" .!,") else text
    if GO_BACK.search(body):                               # "turn back", never "I won't turn back" or "turn back? no"
        if not DISC.affirms(body, GO_BACK):
            return road_question(game.state, j), "road"
        if _road_only(GO_BACK, body, ents[behind]["name"]):
            return f"I travel to {ents[behind]['name']}", None
    elif GO_ON.search(body):
        if not DISC.affirms(body, GO_ON):
            return road_question(game.state, j), "road"
        if _road_only(GO_ON, body, ents[ahead]["name"]):
            return f"I travel to {ents[ahead]['name']}", None
    if ROAD_WORDS.search(text) and not ON_ROAD_OK.search(text):   # a road choice denied or hedged ("I won't go on"): asked again,
        return road_question(game.state, j), "road"         # free, never played as something else
    if CAMP_RE.search(text):                               # making camp out here is bedding down by the road (a camp's sleep)
        return "I sleep", None
    if ON_ROAD_OK.search(text) or re.match(rf"^\s*(?:i\s+)?(?:go|travel|walk|head)\b.*\b(?:{re.escape(ents[j['dest']]['name'].lower())}|{re.escape(ents[j['origin']]['name'].lower())})\b", text.lower()):
        return text, None
    if absent_person(game.state, game.pc, text):           # someone left behind (or met elsewhere) is not out here
        return (f"Nobody like that is out here with you; you left {ents[j['origin']]['name']} behind. " + road_question(game.state, j)), "road"
    fixture = road_fixture(text)
    if fixture:                                            # the town's furniture and doors stayed in the town
        return f"There is no {fixture} out here on the open road.", "road"
    kind = gathering(text)
    if kind:                                               # fish, hunt, forage: the stretch and the weather decide if it can work
        gap = gathering_gap(game.seed, road_scene(game.state, game.pc, game.seed, game.region) or {}, kind, game.state["clock"])
        if gap:
            return gap, "road"
    if MOVE_RE.search(text):                               # a walk anywhere but on or back: the road question, as before
        return road_question(game.state, j), "road"
    if SERVICE_RE.search(text):                            # shops, rooms, storage and work are in the towns, not out here
        return (f"There is nobody out here to deal with; the shops, rooms and stores of {ents[behind]['name']} are behind you. "
                + road_question(game.state, j)), "road"
    return text, None                                      # anything else is done out here, on the road scene (turn.world)


def _road_only(rx, text: str, place: str) -> bool:
    """The rest of the line after a road verb is only road words or the place's own name: a choice of road, nothing more."""
    rest = text[rx.search(text).end():].lower()
    rest = rest.replace(place.lower(), " ")
    return re.fullmatch(_ROAD_TAIL + r"[\s.!,]*", rest) is not None


def road_question(state: dict, j: dict) -> str:
    ents = state["entities"]
    ahead, behind = (j["origin"], j["dest"]) if j["back"] else (j["dest"], j["origin"])
    return (f"{road_line(state, j)} Out here you can go on to {ents[ahead]['name']}, make camp and sleep, eat from your pack, "
            f"or turn back to {ents[behind]['name']}.")


# ---------- the road as a place (Phase 1 travel) ----------
# While a journey is open the PC's canonical `loc` stays at the place they set out from (one `move` when they arrive).
# The ACTIVE place is a transient road scene built from the journey, the route and the seed: never written to state,
# never an entity, so nothing at the origin (its people, things, fixtures, storage, shops) can be reached through it.
# `turn.world` sets it as `w.road`, `World.here()` returns it, and `w.present()` returns the road party (nobody yet:
# travelling companions and road encounters join this list later, without a permanent road location).

ROAD_PREFIX = "road:"
WATER_TERRAIN = ("marsh",)                        # always wet underfoot; elsewhere a stream crosses some stretches
SERVICE_RE = re.compile(r"\b(?:buy|purchase|sell|rent|hire|order|deposit|withdraw|bank|store|stash|lodge|check\s+in|"
                        r"work\s+for|apply\s+for|trade|barter|haggle|shop)\b", re.I)
MOVE_RE = re.compile(r"^\s*(?:i\s+)?(?:go|walk|run|travel|head|return|enter|leave|visit|ride|hurry|stroll|wander|"
                     r"sneak|climb\s+into|step\s+into)\b", re.I)


CAMP_RE = re.compile(r"^\s*(?:i\s+)?(?:(?:make|pitch|set\s+up|establish|build|strike)\s+(?:a\s+|my\s+|our\s+)?camp|camp)"
                     r"(?:\s+(?:here|for\s+the\s+night|by\s+the\s+road|and\s+(?:sleep|rest|bed\s+down)))*[\s.!]*$", re.I)


# The deed itself must be the gathering: the verb starts a clause ("I fish", "I go hunting for game", "then I set
# snares"; "You fish in the stream." as the runner renders the deed), so "I carve a wooden fish", "I repair my fishing rod" or "I hunt for my lost coin" are not fishing or hunting.
_GATHER_LEAD = (r"(?:^|[,;.!?]\s*|\b(?:and|then)\s+)(?:(?:i|you)\s+)?(?:(?:try|tries|attempt|attempts|want|wants|start|starts|begin|begins|"
                r"decide|decides|go|goes|set\s+out|head\s+out)\s+(?:to\s+)?)?")
_GAME = (r"(?:game|food|meat|supper|dinner|breakfast|a\s+meal|something\s+to\s+eat|fish|trout|salmon|perch|pike|carp|eels?|"
         r"deer|rabbits?|hares?|birds?|fowl|ducks?|geese|pheasants?|grouse|boar|squirrels?|quail)")
FISH_RE = re.compile(_GATHER_LEAD + r"(?:(?:fish(?:es|ing)?|angl(?:e|es|ing))(?=\s*(?:$|[,;.!?]|\b(?:in|at|from|off|along|by|the|a|"
                     r"for\s+(?:a\s+|some\s+)?" + _GAME + r")\b))|cast\s+(?:a|my)\s+line|set\s+(?:a\s+)?(?:net|lines?))", re.I)
HUNT_RE = re.compile(_GATHER_LEAD + r"(?:hunt(?:s|ing)?(?=\s*(?:$|[,;.!?]|\b(?:in|along|through|on|around|about|across)\b|"
                     r"\s+(?:down\s+)?(?:for\s+)?(?:a\s+|an\s+|some\s+|the\s+)?(?:small\s+|wild\s+)?" + _GAME + r"\b))|"
                     r"stalk(?:s|ing)?\s+(?:a\s+|an\s+|some\s+|the\s+)?(?:small\s+|wild\s+)?" + _GAME + r"\b|"
                     r"trap(?:s|ping)?\s+(?:a|some|for)\b|(?:set|lay)\s+(?:a\s+|some\s+)?(?:snares?|traps?)|snare(?:s)?\s+(?:a|an|some)\b)", re.I)


ROAD_WORDS = re.compile(r"\b(?:go(?:ing)?\s+on|turn(?:ing)?\s+back|go(?:ing)?\s+back|head(?:ing)?\s+back|keep\s+(?:going|walking)|press\s+on|carry\s+on|walk\s+on|move\s+on)\b", re.I)


ROAD_FIXTURES = ("door", "window", "well", "cellar", "roof", "ladder", "barrel", "lantern", "oven", "loft", "stairs", "bench",
                 "altar", "counter", "table", "hearth", "fireplace", "bar", "shelf", "bed", "chair", "stool", "wall", "gate")


def road_fixture(text: str) -> str | None:
    """A built thing the line names (the door, a bench) that a stretch of open road does not have, or None."""
    low = re.sub(r"[\"\u201c\u201d][^\"\u201c\u201d]*[\"\u201c\u201d]", " ", (text or "").lower())
    return next((n for n in ROAD_FIXTURES if re.search(rf"\b(?:the|a|an|that|this)\s+(?:[a-z]+\s+)?{n}s?\b", low)), None)


def absent_person(state: dict, pc: str, text: str, party=()) -> bool:
    """The line names a person (by name, or "the <role>") who is not in the road party: nobody but the party is out here."""
    low = re.sub(r"[\"\u201c\u201d][^\"\u201c\u201d]*[\"\u201c\u201d]", " ", (text or "").lower())
    for eid, e in state["entities"].items():
        if e.get("type") != "npc" or eid in party:
            continue
        name, role = (e.get("name") or "").lower(), (e.get("role") or "").lower()
        if (name and len(name) > 2 and re.search(rf"\b{re.escape(name)}\b", low)) or (role and re.search(rf"\b(?:the|that|this)\s+{re.escape(role)}\b", low)):
            return True
    return False


def gathering(text: str) -> str | None:
    """Which way of getting food off the land the line is: fish, hunt or forage (None: none of them)."""
    t = text or ""
    if re.search(r"[\"\u201c]", t):
        return None
    return "fish" if FISH_RE.search(t) else "hunt" if HUNT_RE.search(t) else "forage" if FORAGE_RE.search(t) else None


def gathering_gap(seed, place: dict, kind: str, now: int) -> str | None:
    """Why the land here cannot give food this way now (rules/survival.json road.gathering), or None."""
    g = RD["gathering"][kind]
    weather = cal.weather(seed, cal.day(now))["state"]
    if g["needs"] == "water" and not place.get("water"):
        return "There is no water along this stretch of road to fish in."
    if g["needs"] == "wild" and "wild" not in (place.get("tags") or []):
        return "There is no open country here to hunt in."
    if weather in g["barred_weather"]:
        return {"fish": f"The {weather} makes fishing hopeless today.", "hunt": f"Nothing moves in the {weather}; there is nothing to hunt today.",
                "forage": f"Under the {weather} there is nothing to forage today."}[kind]
    return None


ROADSIDE = "roadside"                    # the kind of a temporary road location (a camp, a stop by the road)


def is_road(place: dict | None) -> bool:
    return bool(place) and (str(place.get("id", "")).startswith(ROAD_PREFIX) or place.get("kind") == ROADSIDE)


def stop_key(j: dict) -> str:
    """Which stop on which journey: the two ends and the minutes walked. A new stage is a new stop (a new camp)."""
    return f"{j['origin']}>{j['dest']}@{j['done']}"


def open_camp(state: dict, pc: str) -> dict | None:
    """The PC's open temporary road location (at most one), or None."""
    return next((e for _k, e in sorted(state["entities"].items()) if e.get("kind") == ROADSIDE and e.get("traveller") == pc
                 and e.get("status") == "active"), None)


def _stretch(state: dict, pc: str, seed, region: dict, j: dict) -> dict:
    """The stretch of road at the journey's present point: terrain, water, the place it leads to. Deterministic."""
    from . import region as R
    ents = state["entities"]
    try:
        a, b = R.settlement_of(region, j["origin"])["id"], R.settlement_of(region, j["dest"])["id"]
    except KeyError:
        a = b = None
    path = _path(region, a, b) if a and b and a != b else []
    terrain, leg = "plains", 0
    if path and path[-1][1]:
        at = j["done"] / max(1, j["total"]) * path[-1][1]           # where along the unscaled route the PC stands
        leg = next((i for i, (_s, m, _t) in enumerate(path) if m >= at and i), len(path) - 1)
        terrain = path[leg][2] or "plains"
    water = terrain in WATER_TERRAIN or random.Random(f"{seed}:road-water:{a}:{b}:{leg}").random() < 0.5
    toward = ents.get(j["origin"] if j["back"] else j["dest"], {}).get("name", "the next town")
    return {"terrain": terrain, "water": water, "leg": leg, "toward": toward}


def road_scene(state: dict, pc: str, seed, region: dict) -> dict | None:
    """The active place while a journey is open, None when none is. The PC's open temporary road location when it is this
    stop's (a real `loc` entity: what is set down there stays there, the land's find budget is its own); before one is made
    (the turn that stops, an old save), a transient view of the same stretch whose id is no entity's. Either way never the
    town left behind: canon's `loc` stays there until arrival."""
    j = journey(record(state, pc))
    if not j:
        return None
    camp = open_camp(state, pc)
    if camp and camp.get("road_stop") == stop_key(j):
        return dict(camp, party=[])
    st = _stretch(state, pc, seed, region, j)
    tags = ["road", "outdoors", "wild", st["terrain"]] + (["water"] if st["water"] else [])
    return {"id": f"{ROAD_PREFIX}{j['origin']}>{j['dest']}:{st['leg']}", "type": "loc", "kind": "road", "name": f"the road to {st['toward']}",
            "terrain": st["terrain"], "water": st["water"], "tags": tags, "transient": True, "origin": j["origin"], "dest": j["dest"],
            "party": []}


def camp_entity(state: dict, pc: str, seed, region: dict, rec: dict) -> dict | None:
    """A new temporary road location for the journey in `rec` (where it stands now), or None with no journey open."""
    j = journey(rec)
    if not j:
        return None
    st = _stretch(state, pc, seed, region, j)
    n = 1 + max([int(k.split("-")[1]) for k in state["entities"] if k.startswith("LOC-")] or [0])
    tags = ["road", "outdoors", "wild", st["terrain"]] + (["water"] if st["water"] else [])
    return {"id": f"LOC-{n:06d}", "type": "loc", "kind": ROADSIDE, "name": f"the road to {st['toward']}", "status": "active",
            "terrain": st["terrain"], "water": st["water"], "tags": tags, "traveller": pc, "road_stop": stop_key(j),
            "origin": j["origin"], "dest": j["dest"]}


def keep_camp(game, staged: dict, events: list, turn: int, rec_after: dict, t: int) -> dict:
    """End of a turn (step): close the PC's open road location when they have left it (gone on, turned back, arrived),
    and open one where a journey stands still at the turn's end. World events (`_engine`), not the player's deeds."""
    pc = game.pc
    j = journey(rec_after)
    camp = open_camp(staged, pc)
    from . import effects as FXC
    if camp and (not j or camp.get("road_stop") != stop_key(j)):
        staged = _put(game, staged, events, turn, FXC.roadside_closed(staged, camp["id"], "the PC moves on from the roadside"), t, t,
                      unwilled=True, loc=camp["id"])
        camp = None
    if j and camp is None:
        new = camp_entity(staged, pc, game.seed, game.region, rec_after)
        staged = _put(game, staged, events, turn, FXC.roadside_opened(staged, new, "the PC stops by the road"), t, t, unwilled=True,
                      loc=new["id"])
    return staged


def road_look(w, place: dict) -> tuple[str, str]:
    """(fact, plain) for looking around on the road: the stretch, the hour, the weather, water if any."""
    from . import calendar as cal
    part = cal.date(w.now)["part"]
    weather = cal.weather(w.seed, cal.day(w.now))["state"]
    water = " A stream runs beside the road here." if place.get("water") else ""
    if place.get("kind") == ROADSIDE:                     # what has been set down or made at this stop stays here
        left = [e["name"] for _k, e in sorted(w.state["entities"].items()) if e.get("type") == "item" and e.get("loc") == place["id"]]
        water += (" Here by the road: " + ", ".join(left) + ".") if left else ""
    j = journey(record(w.state, w.pc))
    plain = (f"You stand on {place['name']}, {place['terrain']} country on either side, in the {part}; the weather is {weather}."
             f"{water} Nobody else is in sight.") + (f" {road_line(w.state, j)}" if j else "")
    fact = (f"the PC is on {place['name']} through {place['terrain']} country, {part}, weather {weather}"
            + ("; a stream beside the road" if place.get("water") else "") + "; nobody else in sight")
    return fact, plain


READ_RE = re.compile(r"^\s*(?:i\s+)?read\b\s*(?:(?:the|a|an|my|some|from|in|through)\s+)*([a-z][a-z' -]*)?", re.I)


def road_read(w, text: str) -> tuple[str, str] | None:
    """(fact, plain) for reading on the road, None when the line is no reading. Out here only what the PC carries is there
    to read: a book, letter or map in the pack, by its own name; anything else is not with them."""
    m = READ_RE.match(text or "")
    if not m:
        return None
    want = (m.group(1) or "").strip().split()
    carried = [e.get("name", "") for e in w.state["entities"].values() if e.get("loc") == w.pc] + \
        [k for k, n in (w.ent(w.pc).get("inventory") or {}).items() if n and not k.startswith("ITM-")]
    hit = next((c for c in carried if want and any(x in c.lower().split() for x in want[-1:])), None)
    if hit:
        return f"the PC reads {hit} by the road", f"You read {hit} for a while by the side of the road."
    return "the PC has nothing like that to read out here", "You have nothing like that with you to read out here."


class RoadRefused(ValueError):
    """A road action whose events would reach the place the journey left (or anything not with the PC on the road)."""

    def __init__(self, why: str):
        super().__init__(f"road: {why}")
        self.why = why


ROAD_REFUSED_TEXT = "Out here on the road you can only use what you carry; {origin} and everything in it are behind you."


def road_guard(state: dict, pc: str, prop: dict) -> None:
    """Raise RoadRefused when one proposed event of a road action would change, or involve, anything but the PC, what they
    carry, or something new made on the road. The world's own events (`_engine`: an encounter, the journey) and the
    move that ends the journey are not the action's reach and pass. Run on every proposed event of the action while the
    journey is open (turn.stage), so no path through the interpreter, referee or effects can touch the town."""
    if prop.get("_engine") or prop.get("kind") == "move":
        return
    ents = state["entities"]
    camp = open_camp(state, pc)
    here = {pc} | ({camp["id"]} if camp else set())        # with the PC, or at the roadside where they stopped
    party = here | {eid for eid, e in ents.items() if e.get("loc") in here} \
        | {k for k, n in ((ents.get(pc) or {}).get("inventory") or {}).items() if n}   # what the PC carries is on the road with them
    for p in prop.get("participants", []):
        if p["id"] in ents and p["id"] not in party:
            raise RoadRefused(f"{p['id']} is not on the road")
    for c in prop.get("changes", []):
        eid = c.get("entity")
        if eid in ents and eid not in party:
            raise RoadRefused(f"{eid} is not on the road")
        if c.get("path") == "loc" and c.get("after") not in (*here, None) and eid != pc:
            raise RoadRefused(f"{eid} would be left at {c.get('after')}")


def road_where(state: dict, pc: str, prop: dict) -> dict:
    """Where a road event happened: the PC's open roadside location, seen by whoever is there with them (nobody yet;
    companions later), never by the town left behind (perception reads `local` and `public` events by place, and canon's
    `loc` is still that town). With no roadside location yet, private and placeless."""
    if prop.get("_engine") or prop.get("kind") == "move":
        return prop
    camp = open_camp(state, pc)
    out = dict(prop)
    if camp:
        out["location_id"] = camp["id"]
        if out.get("visibility") == "public":
            out["visibility"] = "local"
        return out
    if out.get("visibility") in ("local", "public"):
        out["visibility"] = "private"
    out.pop("location_id", None)
    return out


def journey_question(game, w, parsed, answered: bool) -> str | None:
    """"I travel to X" between settlements in Realism asks once how to go; the answer decides (reply)."""
    if answered or not getattr(w, "survival", False) or getattr(parsed, "verb", "") != "move" or not parsed.targets:
        return None
    if on_road(w.state, w.pc):
        return None
    from . import region as R
    try:
        a, b = R.settlement_of(w.region, w.ent(w.pc)["loc"])["id"], R.settlement_of(w.region, parsed.targets[0])["id"]
    except KeyError:
        return None
    path = _path(w.region, a, b) if a != b else []
    if not path:
        return None
    total = round(path[-1][1] * _factor(w.state, w.pc))
    days = max(1, -(-total // (RD["stage_hours"] * 60)))
    inv = w.ent(w.pc).get("inventory", {})
    food = sum(inv.get(k, 0) for k in H["edible"])
    via = [w.state["entities"].get(s, {}).get("name") for s, _m, _t in path[1:-1]]
    name = w.state["entities"].get(parsed.targets[0], {}).get("name", "there")
    food_words = ("you carry no food" if not food else f"you carry food for {food} day{'s' if food != 1 else ''}") if needs_food(w.state, w.pc) else "you need no ordinary food"
    return (f"{name} is about {days} day{'s' if days != 1 else ''} on foot ({round(total / 60)} hours of walking)"
            + (f" by way of {', '.join(x for x in via if x)}" if any(via) else "") + f"; {food_words}, and nights away from an inn are spent "
            f"in the open. Go straight through? Say yes to travel on until you arrive (stopping only if hunger or exhaustion forces "
            f"it), 'stages' to stop at the end of each day's walk, or anything else to stay.")


def _road_event(seed, key: str, terrain: str, weather: str) -> dict | None:
    rng = random.Random(f"{seed}:road:{key}")
    if rng.random() >= RD["event_chance"]:
        return None
    ok = [e for e in RD["events"] if (not e.get("terrain") or terrain in e["terrain"]) and (not e.get("when_weather") or weather in e["when_weather"])]
    total = sum(e["weight"] for e in ok)
    if not total:
        return None
    pick = rng.random() * total
    for e in ok:
        pick -= e["weight"]
        if pick < 0:
            return e
    return ok[-1]


def _kept_out(w, place: str, t: int, back: bool = False) -> str | None:
    """Why the PC may not go into `place` at `t` (consistency.entry: banishment, curfew, a held door, a bar, opening
    hours), as for any other move. Turning back to where the journey began is going in again: the PC is out on the road,
    so a door held shut there keeps them out too."""
    from . import consistency as CON
    from . import things as T
    ents = w.state["entities"]
    ok, why = CON.entry(w.state, w.pc, ents[place] | {"id": place}, t, flags=getattr(w, "difficulty", None))
    if not ok:
        return why
    if back and ents[place].get("type") == "loc" and T.hold(w.state, place):
        return f"the door of {ents[place]['name']} will not open; something holds it shut from inside"
    return None


def journey_outcome(w, it, here_id: str, dest_id: str):
    """mechanics._move hook in Realism: a journey between settlements walked by day-stages, each night a camp (an inn where
    the day ends at a town that has one), food eaten from the pack each evening (or foraged), the weather and the odd
    road event, all through ordinary events; it stops at a stage end when the player asked for stages or when hunger or
    exhaustion forces it. None: not a journey (a walk inside a settlement), handled as before."""
    from . import effects as FXC
    from . import mechanics as M
    from . import region as R
    rec = record(w.state, w.pc) or fresh(w.now)
    j = journey(rec)
    try:
        a, b = R.settlement_of(w.region, here_id)["id"], R.settlement_of(w.region, dest_id)["id"]
    except KeyError:
        return None
    ents = w.state["entities"]
    resumed = bool(j)
    if j:
        jd = R.settlement_of(w.region, j["dest"])["id"]
        jo = R.settlement_of(w.region, j["origin"])["id"]
        if b == jd:
            back, origin, dest, total, done, mode = False, j["origin"], j["dest"], j["total"], j["done"], j["mode"]
        elif b == jo:
            back, origin, dest, total, done, mode = True, j["origin"], j["dest"], j["total"], j["done"], "straight"
        else:
            b1 = M.Beat("b1", "refusal", f"the PC is on the road to {ents[j['dest']]['name']} and cannot go elsewhere from here",
                        road_question(w.state, j))
            return M.Outcome("move", [], [b1], "b1", M.second_person(it.text), success=False, lane="reflex")
        a = jo
        b = jd
    else:
        if a == b:
            return None
        path0 = _path(w.region, a, b)
        if not path0:
            return None
        origin, dest, done, back = here_id, dest_id, 0, False
        total = round(path0[-1][1] * _factor(w.state, w.pc))
        mode = getattr(w, "journey_mode", None) or "straight"
        j = {"since": w.now}
    path = _path(w.region, a, b)
    scale = (total / path[-1][1]) if path and path[-1][1] else 1.0
    marks = [(s, round(m * scale), terr) for s, m, terr in path]          # settlement, minutes of walking from the origin
    inv = dict(w.ent(w.pc).get("inventory", {}))
    food, coin, torch = inv.get("bread", 0), inv.get("copper", 0), inv.get(RD["fire_good"], 0)
    eats = needs_food(w.state, w.pc)
    clock = Clock(dict(rec, **dict(zip(("fed", "rest"), loads_at(rec, w.now, w.state, w.pc))), at=w.now), eats)
    t, pos, k = w.now, done, 0
    goal = 0 if back else total
    events, book, days = [], [], []
    stopped = None
    while pos != goal:
        k += 1
        # k restarts at 1 on each continuation: a resumed journey keys its chance by where it stands, so no two stages share a roll
        sk = f"{k}@{done}" if resumed else str(k)
        left = abs(goal - pos)
        walk = left if left <= RD["stage_hours"] * 60 + RD["stretch_minutes"] else RD["stage_hours"] * 60   # a short last leg is walked on
        step_dir = -1 if back else 1
        # end the day at a settlement on the way when one lies near the day's end (an inn, a barn)
        stop_at = None
        for s, m, _terr in marks[1:-1]:
            d = (m - pos) * step_dir
            if 0 < d <= walk + 120 and d >= walk - 180 and d < left:
                stop_at, walk = s, d
                break
        terrain = next((terr for s, m, terr in marks[1:] if m * step_dir >= (pos + step_dir * walk) * step_dir), marks[-1][2]) or "plains"
        weather = cal.weather(w.seed, cal.day(t))
        ev = _road_event(w.seed, f"{origin}:{dest}:{j['since']}:{sk}:{int(back)}", terrain, weather["state"])
        delay, line = 0, []
        if ev and ev["id"] == "toll":
            if coin >= ev["copper"]:
                book.append({"kind": "consume", "itype": "copper", "qty": ev["copper"], "t": t, "summary": "a toll paid on the road"})
                coin -= ev["copper"]
                line.append(ev["text"])
            else:
                delay = 120
                line.append("a toll at a bridge you cannot pay; the long way round costs two hours")
        elif ev and ev["id"] == "lost_item":
            goods = sorted(x for x, n in inv.items() if n > 0 and x in ("rope", "arrow", "herb", "torch", "bread") and not x.startswith("ITM-"))
            if goods:
                lost = goods[random.Random(f"{w.seed}:lost:{t}").randrange(len(goods))]
                book.append({"kind": "consume", "itype": lost, "qty": 1, "t": t, "summary": f"a {lost}{LOST_ON_ROAD}", "lost": True})
                inv[lost] -= 1
                food, torch = inv.get("bread", 0), inv.get(RD["fire_good"], 0)
                line.append(f"a {lost.replace('_', ' ')} slips out of your pack on the road and is gone")
            else:
                ev = None
        elif ev:
            delay = ev.get("delay_minutes", 0)
            line.append(ev["text"])
        arrive = abs(goal - pos) == walk and stop_at is None
        reason = f"the PC is on the road to {ents[origin if back else dest]['name']}, day {k}"
        if arrive and not back:
            why = FXC.entry_refused(w.state, w.pc, dest, t + walk + delay, getattr(w, "difficulty", None))
            if why:                                    # the destination keeps the PC out when this stage ends: nothing is walked
                still = " You are still on the road outside: wait it out, or turn back." if j.get("dest") else ""
                b1 = M.Beat("b1", "refusal", f"the PC cannot go in: {why}; the PC stays outside", f"You cannot go in: {why}.{still}")
                return M.Outcome("move", [], [b1], "b1", M.second_person(it.text), success=False, lane="reflex")
            events.append(FXC.arrive(w.state, w.pc, here_id, dest, walk + delay,
                                     f"{ents[w.pc]['name']} reaches {ents[dest]['name']} after {k} day{'s' if k != 1 else ''} on the road"[:160],
                                     t + walk + delay, getattr(w, "difficulty", None)))
        else:
            events.append(FXC.spend_time(w.state, [(w.pc, "actor")], walk + delay, reason[:80], summary=f"on the road, day {k}", loc=here_id))
        clock.run(t + walk + delay, "road")
        t += walk + delay
        pos += step_dir * walk
        if arrive:
            days.append(f"Day {k}: {round((walk + delay) / 60)} hours on the road" + (f"; {line[0]}" if line else "") + ".")
            break
        # the night
        kept_out = _kept_out(w, stop_at, t) if stop_at is not None else None   # a town on the way takes the PC in only
        lodge = None if kept_out else stop_at                                   # if they may enter it then (ban, curfew)
        shelter = lodge is not None and any(x["kind"] == SV["lodging_kind"] for x in next(
            (s_["sites"] for s_ in w.region["settlements"] if s_["id"] == lodge), []))
        night = []
        if shelter and coin >= RD["inn_room_copper"]:
            book.append({"kind": "consume", "itype": "copper", "qty": RD["inn_room_copper"], "t": t, "summary": f"a bed at the inn in {ents[lodge]['name']}"})
            coin -= RD["inn_room_copper"]
            q, exposed, where = "full", False, f"at the inn in {ents[lodge]['name']}"
            night.append(f"a bed at the inn in {ents[lodge]['name']} for {RD['inn_room_copper']} copper")
        elif lodge is not None:
            q, exposed, where = "partial", False, f"in a barn at {ents[lodge]['name']}"
            night.append(f"a night in a barn at {ents[lodge]['name']}")
        else:
            if kept_out:
                night.append(f"no way into {ents[stop_at]['name']} ({kept_out}), so you camp outside it")
            q, where = "poor", "camped by the road"
            exposed = _exposed(w.state, w.pc, w.seed, w.region, t, True)
            if ev and ev["id"] == "travellers":
                q = "partial"
            if exposed and torch > 0:
                book.append({"kind": "consume", "itype": RD["fire_good"], "qty": 1, "t": t, "summary": "a torch burned for a fire on the road"})
                torch -= 1
                inv[RD["fire_good"]] = torch
                exposed = False
                night.append("a fire from a torch kept off the worst")
            if ev and ev["id"] == "wolves":
                exposed = True
            weather_now = cal.weather(w.seed, cal.day(t))["state"]
            night.append(f"a night in the open ({weather_now})" + (", cold and wet through" if exposed else ""))
        if eats:
            if food > 0:
                book.append({"kind": "consume", "itype": "bread", "qty": 1, "t": t + 30, "summary": "the PC eats bread on the road"})
                food -= 1
                inv["bread"] = food
                clock.eat(t + 30)
                night.append("you ate from your pack" + ("; that was the last of your food" if food == 0 else ""))
            else:
                chance = RD["forage"].get(terrain, 0.25) + sum(v for tid, v in SV["peoples"]["forage_bonus"].items() if tid in _traits(w.state, w.pc))
                if random.Random(f"{w.seed}:forage:{origin}:{dest}:{j['since']}:{sk}").random() < chance:
                    book.append({"kind": "forage", "t": t + 60, "summary": "the PC forages enough to eat"})
                    clock.eat(t + 60)
                    night.append("you foraged enough to eat")
                else:
                    night.append("you went to sleep hungry; there was nothing to find")
        events.append(FXC.spend_time(w.state, [(w.pc, "actor")], RD["camp_minutes"], sleep_reason(q, exposed, where),
                                     summary=f"the PC sleeps ({q} rest)", loc=here_id))
        clock.run(t + RD["camp_minutes"], "sleep", F["residual"][q] + (F["exposure_extra"] if exposed else 0))
        t += RD["camp_minutes"]
        days.append(f"Day {k}: {round((walk + delay) / 60)} hours on the road" + (f"; {line[0]}" if line else "") + "; " + "; ".join(night) + ".")
        fs, rs = stage_of(clock.fed, H["stages"]), stage_of(clock.rest, F["stages"])
        if mode == "stages" or (eats and fs == "starving") or rs == "exhausted":
            stopped = "you chose to go by stages" if mode == "stages" else ("hunger stops you" if fs == "starving" else "exhaustion stops you")
            break
    finished = pos == goal
    ends = {"journey_after": "" if finished else f"{dest}|{origin}|{total}|{pos}|{mode}|{j['since']}|{int(back)}", "book": book}
    text = " ".join(days)
    nights = sum(1 for e in events if (e.get("payload") or {}).get("reason", "").startswith("the PC sleeps"))
    hungry = sum(1 for d in days if "hungry" in d)
    spent = sum(b["qty"] for b in book if b["kind"] == "consume" and b["itype"] == "copper")
    brief = (f"{_n(k)} day{'s' if k != 1 else ''} of walking, {_n(nights)} night{'s' if nights != 1 else ''} out"
             + (f"; {_n(hungry)} night{'s' if hungry != 1 else ''} you went to sleep hungry" if hungry else "")
             + (f"; {spent} copper spent on the way" if spent else "")
             + (f"; {len([b for b in book if b.get('lost')])} thing lost" if any(b.get("lost") for b in book) else "") + ".")
    if finished and not back:
        shadow = M.World({**w.state, "clock": t}, w.region, w.pc, w.seed, w.met_ids, w.claims, w.sociolect, w.turn, w.talk_history)
        first = w.first_visit(dest) if getattr(w, "first_visit", None) else w.visited_town(dest) is None
        fact, plain, anchors = M.describe_place(shadow, ents[dest] | {"id": dest}, first)
        beats = [M.Beat("b1", "change", f"the journey, told truthfully: {text}", brief[0].upper() + brief[1:]),
                 M.Beat("b2", "arrive", f"the PC arrives at {ents[dest]['name']}; " + fact, plain, anchors=anchors,
                        refresh={"loc": dest, "first": first, "fact0": fact, "plain0": plain})]
        stop = "b2"
    elif finished:
        why = _kept_out(w, origin, t, back=True)        # turning back is going in again: judged when the PC gets there
        if why:
            b1 = M.Beat("b1", "refusal", f"the PC cannot go back in: {why}", f"You cannot go back in: {why}.")
            return M.Outcome("move", [], [b1], "b1", M.second_person(it.text), success=False, lane="reflex")
        beats = [M.Beat("b1", "change", f"the PC turns back and walks home: {text}", f"You turn back: {brief} You are back at {ents[origin]['name']}.")]
        stop = "b1"
    else:
        left = abs(goal - pos)
        ahead = origin if back else dest
        q = (f"You stop for the night on the road ({stopped}), about {round(left / 60)} hours of walking from "
             f"{ents[ahead]['name']}. Go on, rest here, or turn back?")
        barred = _kept_out(w, ahead, t, back=False)       # a sentence the PC was given is theirs to know: said at once,
        if barred and ("banished" in barred or "barred" in barred):   # not after days of walking to a shut gate
            q = f"{q[:-len(' Go on, rest here, or turn back?')]}. As things stand {barred}, and you will be turned away there. Go on, rest here, or turn back?"
        beats = [M.Beat("b1", "change", f"the journey so far: {text}", "So far: " + brief), M.Beat("b2", "observe", "the PC is camped on the road; " + q, q)]
        stop = "b2"
    out = M.Outcome("move", events, beats, stop, M.second_person(it.text), minutes=t - w.now, lane="express",
                    novelty={"state_changes": 1, "first_visit": 0})
    out.survival_plan = ends
    return out


def _stage_plan(game, staged, events, turn, plan):
    """The journey's bookkeeping, in time order: food eaten, a toll or a bed paid, a torch burned, a thing lost, a meal
    foraged (found, then eaten). A step the canon refuses (nothing left to eat) is left out."""
    from . import effects as FXC
    pc = game.pc
    for b in sorted(plan.get("book", []), key=lambda x: x["t"]):
        inv = staged["entities"][pc].get("inventory", {})
        if b["kind"] == "consume":
            staged = _put(game, staged, events, turn, FXC.used_up(staged, pc, b["itype"], b["qty"], b["summary"]), b["t"], b["t"])
        elif b["kind"] == "forage":
            camp = open_camp(staged, pc) if on_road(staged, pc) else None
            at = camp["id"] if camp else staged["entities"][pc]["loc"]   # the roadside's own find budget, never the town's
            found = FXC.foraged(staged, pc, "bread", at, b["t"], "the PC forages food")
            if found is None:
                continue                                   # the day's find is spent (referee.json discover budget)
            staged = _put(game, staged, events, turn, found, b["t"], b["t"])
            staged = _put(game, staged, events, turn, FXC.used_up(staged, pc, "bread", 1, b["summary"]), b["t"], b["t"])
    return staged, events


# ---------- commands ----------

def command(game, cmd: str, arg: str, request_id: str | None = None):
    """/status: the body in words. /difficulty [level]: the way to play, and a change of it, which is recorded."""
    from . import difficulty as D
    from .turn import TurnResult
    if cmd == "status":
        return TurnResult("command", status_text(game))
    want = D.parse(arg) if arg.strip() else None
    lvl = D.level(game)
    menu = " ".join(f"{name}: {says}" for _i, name, says in D.describe())
    if not arg.strip():
        now = f"You are playing on {D.DF['levels'][lvl]['name']}." if lvl else "No difficulty was chosen for this story; it plays as before."
        return TurnResult("command", f"{now} {menu} Change with /difficulty easy|moderate|realism.")
    if want is None:
        return TurnResult("command", f"Choose easy, moderate or realism. {menu}")
    if want == lvl:
        return TurnResult("command", f"You are already playing on {D.DF['levels'][want]['name']}.")
    if on_road(game.state, game.pc):
        return TurnResult("command", "You are on the road: arrive or turn back before changing how you play.")
    was, will = D.flags_for(lvl)["survival"], D.flags_for(want)["survival"]
    t = game.state["clock"]
    old = D.DF["levels"][lvl]["name"] if lvl else "unset"
    new = D.DF["levels"][want]["name"]
    rows = [("difficulty", None, f"{old} to {new} at {cal.fmt(t)}", f"the player changes the difficulty to {new}")]
    if will and not was:
        rows.append((SECTION, record_text(fresh(t)), None, "survival: the body's needs are counted from now"))
    elif was and not will and on(game.state, game.pc):
        rec = dict(record(game.state, game.pc) or {}, mode="off", at=t)
        rec.pop("journey", None)
        rows.append((SECTION, record_text(rec), None, "survival: switched off by the player"))
    if want not in D.LEVELS:
        raise ValueError(want)
    _commit(game, rows, request_id, meta_updates={"difficulty": want})   # the level, the record and the request: one commit
    told = {(False, True): " Hunger, fatigue and the road count from now.", (True, False): " Hunger, fatigue and the road no longer count."}
    return TurnResult("command", f"Difficulty changed from {old} to {new}; the change is in your story's record." + told.get((was, will), ""))


def _commit(game, rows, request_id, meta_updates: dict | None = None) -> None:
    """Commit `author` events on the PC as one ledgered correction turn (like /pronouns). `meta_updates` (the new
    difficulty) are written in the same transaction as the events and the request's settlement: all of it or none."""
    from . import project
    st, events = game.state, []
    turn = game.store.last_turn() + 1
    for section, text, patch, summary in rows:
        seq = st["seq"] + 1
        have = (st.get("prose", {}).get(game.pc) or {}).get(section) is not None
        body = {"text": text, **({"retcon": True} if have else {})} if text is not None else {"patch": patch}
        e = {"id": f"EVT-{seq:06d}", "seq": seq, "turn": turn, "t_start": st["clock"], "t_end": st["clock"], "kind": "author",
             "participants": [], "changes": [], "visibility": "private", **project.stamp(), "recorded_at": game.now_fn(),
             "summary": summary[:160], "salience": 0, "payload": {"entity": game.pc, "section": section, **body}}
        before, st = st, project.apply(st, e)
        events.append((before, st, e))
    game.commit_batch("author", [x[2] for x in events], st, request_id=None, turn=turn, scene_text="",
                      segments=[], scene_meta={"kind": "correction"}, usage=[], response={"kind": "command", "text": rows[0][3]},
                      answers=request_id, meta_updates=meta_updates)
    game.memory.after_commit(events)
    game.state = st
