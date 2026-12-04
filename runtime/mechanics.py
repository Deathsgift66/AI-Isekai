"""Deterministic resolution of typed intents into an Outcome (00_architecture.md step 5).

An Outcome is what the narration contract is built from: proposed events (canon), beats (what the scene must
show, in order), the beat the scene stops on, and the involuntary things that happen to the PC. Beats carry a
`fact` for the model and a `plain` sentence that the template narrator can print as-is, so every beat has a
guaranteed-valid rendering.

Phase 1 resolves look, move, wait, inventory, give and talk. Open-ended attempts are routed as `attempt`
outcomes with no world change; phase 3 adds the referee that resolves them.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import calendar as cal
from . import region as R
from .intent import Intent

WITHIN_SETTLEMENT_MIN = 10


@dataclass
class Beat:
    id: str
    kind: str                         # observe | arrive | npc | change | refusal | stop
    fact: str                         # what must be shown, for the model
    plain: str                        # a safe sentence rendering it, for the template narrator
    anchors: list[str] = field(default_factory=list)   # words at least one of which must appear when shown
    speaker: str | None = None        # NPC allowed to speak in this beat
    mandatory: bool = True
    speech: dict | None = None        # SpeechPlan for the speaker (phase 2)
    refresh: dict | None = None       # a place description that the turn re-renders from the post-turn snapshot (CTX7-01); code-only

    def to_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items() if v not in (None, [], "") and k != "refresh"}


@dataclass
class Outcome:
    verb: str
    events: list[dict]                # proposed: kind, payload, changes, participants, duration, summary, visibility
    beats: list[Beat]
    stop: str                         # beat id the scene ends on
    pc_action: str                    # second-person rendering of the player's own action (runner-rendered)
    pc_speech: str | None = None      # the player's own words, verbatim (runner-rendered)
    pc_words: str | None = None       # the player's unquoted words, recorded as an utterance but not shown as a quote
    involuntary: list[str] = field(default_factory=list)
    minutes: int = 0
    tension: float = 0.0
    success: bool = True
    lane: str = "express"
    novelty: dict = field(default_factory=dict)
    unresolved: bool = False
    referee: dict | None = None
    responses: list = field(default_factory=list)       # model calls made during resolution
    consent: list[str] = field(default_factory=list)    # PC-willed event kinds the player explicitly agreed to (phase 24)
    confirm_proposal: dict | None = None                # the referee proposed harm or theft: ask the player before rolling
    told: list = field(default_factory=list)            # what the NPC's line tells the PC (tell, learn): staged only if the shown text carried it (VAL-07)

    @property
    def pc_said(self) -> str | None:
        """Every word of the PC's that becomes an utterance event: quoted speech, or the player's own unquoted words."""
        return self.pc_speech or self.pc_words


# ---------- helpers ----------

_PRON = [(r"^i\b", "you"), (r"\bi'm\b", "you're"), (r"\bi've\b", "you've"), (r"\bi'll\b", "you'll"), (r"\bi'd\b", "you'd"),
         (r"\bmyself\b", "yourself"), (r"\bmine\b", "yours"), (r"\bmy\b", "your"), (r"\bme\b", "you"), (r"(?<!\b[a-z] )\bi\b(?! [a-z]\b)", "you"),   # never the i of a spelt-out word ("f u k k i n")
         (r"\bam\b", "are")]


def second_person(text: str) -> str:
    """The player's own sentence turned to second person ("I ask her" -> "You ask her"). Speech is removed;
    it is rendered separately and verbatim."""
    s = re.sub(r"\s+", " ", re.sub(r'["“][^"”]*["”]', "", text)).strip().rstrip(".!?,;:")
    if not s:
        return ""
    low = s[0].lower() + s[1:]
    for pat, rep in _PRON:
        low = re.sub(pat, rep, low, flags=re.I)
    if not low.startswith("you") and not re.match(r"^[^,;:]{1,80}[,;:]\s*you\b", low):
        low = "you " + low                                # a fronted reason keeps its place ("Because you feel sick, you call out")
    low = re.sub(r"^you (\w+)", lambda m: "you " + _third_to_second(m.group(1)), low)
    low = re.sub(r"\byou (just |once )?was\b", r"you \1were", low)   # "where I was" -> "where you were"
    return low[0].upper() + low[1:] + "."


_TRIED = re.compile(r"^You\s+(?:try|tries|tried|attempt|attempts|make\s+an\s+attempt|set\s+out|mean|want|intend|start|begin|"
                    r"are|were|will|would|can|could|might|may|must|should|do|did|does|don't|have|has|had)\b", re.I)


# deeds done whatever the roll: a failed search still searched (it found nothing), a poor performance or day's work was
# still given, a rest still taken. Only the result is in doubt, so the PC's line keeps the deed ("You search the crates.").
DONE_ON_FAILURE = ("search", "perform", "work", "rest")


def attempted(line: str) -> str:
    """The PC's rendered action as an attempt ("You pick the lock." -> "You try to pick the lock."): for an outcome that
    failed or changed nothing, so the runner's own line never claims a deed canon does not hold. A line that already says
    it was tried is kept."""
    s = (line or "").strip()
    if not s or _TRIED.match(s) or not re.match(r"^You\s+\w", s):
        return s
    return "You try to " + re.sub(r"^You\s+", "", s)


def _third_to_second(verb: str) -> str:
    return verb  # player text is already first person ("I go"), so the verb form is right for "you"


def cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def display_name(e: dict, known: bool) -> str:
    if known:
        return e["name"]
    role = e.get("role") or e.get("kind") or "stranger"
    return f"the {role}"


def short_ref(e: dict, known: bool) -> str:
    return (e.get("short") or e["name"].split()[0]) if known else f"the {e.get('role') or e.get('kind') or 'stranger'}"


def ev(kind, payload, *, minutes=0, changes=(), participants=(), summary="", visibility="local", salience=1, loc=None, anchor=None):
    e = {"kind": kind, "payload": payload, "minutes": minutes,
         "changes": [dict(zip(("entity", "path", "op", "before", "after"), c)) for c in changes],
         "participants": [{"id": i, "role": r} for i, r in participants], "summary": summary[:160],
         "visibility": visibility, "salience": salience}
    if loc:
        e["location_id"] = loc
    if anchor:
        e["anchor"] = anchor[:40]
    return e


# ---------- context ----------

@dataclass
class World:
    """Read-only view the resolver needs: projected state, region map, seed, and who the PC has met."""
    state: dict
    region: dict
    pc: str
    seed: str = "0"
    met_ids: frozenset = frozenset()          # unused since phase 2; names are learned by introduction
    claims: list = field(default_factory=list)
    sociolect: list = field(default_factory=list)
    turn: int = 0
    talk_history: object = None               # callable(npc_id) -> recent utterances between npc and PC
    recent_text: list = field(default_factory=list)   # last scenes' text, for template variety (phase 5)
    recall: object = None                     # callable(viewer, text, targets, k) -> evidence lines (phase 8)
    reasons: object = None                    # callable(npc) -> what turned them toward or against the PC (phase 11)
    holds: object = None                      # callable(holder, claim_id) -> bool, via knows() (phase 12)
    lethal: bool = False                      # this turn's risk was confirmed under standard mortality (phase 41)
    confirm_gate: bool = False                # the player has not confirmed this attempt and risky actions ask first
    proposal: dict | None = None              # a referee proposal the player has just confirmed: used, not asked again
    confirmed: bool = False                   # the player said yes to this attempt's risk (referee effect tables, AGN7-04)
    reading: object = None                    # the turn's validated Interpretation (runtime/interpret.py, R7)
    offers: list = field(default_factory=list)   # code-made offers shown last turn, by id (AGN7-03)
    first_visit: object = None                # callable(place_id) -> bool from the event log: the one "have I been here" (CTX7-02)
    repayments: object = None                 # callable(frm, to) -> [(seq, qty)]: copper handed over toward a debt, from the log
    lifts: object = None                      # callable(npc, since_t) -> copper lifted from them since then, from the log (theft.py)
    level: str | None = None                  # the difficulty the player chose at the start (rules/difficulty.json), None if unrecorded
    thefts: object = None                     # callable(since_t) -> [(t, place)] of every lift since then, from the log (theft.heat)

    def template(self, kind: str, **kw) -> str:
        from . import variety as V
        opts = V.VR["templates"][kind]
        t = V.pick(opts, f"{self.seed}:{self.turn}:{kind}", self.recent_text)
        kw.setdefault("Part", str(kw.get("part", "")).capitalize())
        return t.format(**kw)

    @property
    def now(self) -> int:
        return self.state["clock"]

    def ent(self, eid: str) -> dict:
        return self.state["entities"][eid]

    def here(self) -> dict:
        """The ACTIVE place: the road scene while a journey is open (survival.road_scene, set by turn.world as `road`),
        else the PC's canonical location."""
        road = getattr(self, "road", None)
        return road if road else self.ent(self.ent(self.pc)["loc"])

    def present(self, loc: str | None = None) -> list[dict]:
        loc = loc or self.ent(self.pc)["loc"]
        return [e for e in self.state["entities"].values()
                if e.get("type") == "npc" and e.get("loc") == loc and e.get("status", "alive") == "alive"]

    def met(self, npc: str) -> bool:
        """The PC knows this NPC's name once it has been introduced (utterance events, phase 2)."""
        return npc in self.state.get("names_known", {}).get(self.pc, ())

    def places(self) -> list[dict]:
        road = getattr(self, "road", None)
        if road:                                         # on the road: the two ends of the journey and the map's settlements,
            ends = [self.ent(x) | {"id": x} for x in (road["dest"], road["origin"]) if x in self.state["entities"]]
            return ends + [self.ent(s["id"]) | {"id": s["id"]} for s in self.region["settlements"]
                           if s["id"] not in (road["dest"], road["origin"])]   # never a street or shop of the town left behind
        here = self.ent(self.pc)["loc"]
        try:
            settle = R.settlement_of(self.region, here)
        except KeyError:
            return []
        out = [self.ent(x["id"]) | {"id": x["id"]} for x in settle["sites"]]
        out.append(self.ent(settle["id"]) | {"id": settle["id"]})
        for s in self.region["settlements"]:
            if s["id"] != settle["id"]:
                out.append(self.ent(s["id"]) | {"id": s["id"]})
        return out

    def sites_elsewhere(self) -> list[dict]:
        """The sites of the other settlements (not reachable by name from `places`), each with `settlement`, its town's id,
        and `visited`: a full place name typed for one of them is a journey, never a question between look-alike names."""
        here = self.ent(self.pc)["loc"]
        try:
            mine = R.settlement_of(self.region, here)["id"]
        except KeyError:
            return []
        return [self.ent(x["id"]) | {"id": x["id"], "settlement": s["id"], "visited": self.visited(x["id"]) is not None}
                for s in self.region["settlements"] if s["id"] != mine for x in s["sites"]]

    def visited(self, loc: str) -> dict | None:
        return self.state["location_visit"].get(loc)

    def visited_town(self, loc: str) -> dict | None:
        """Like `visited`, but a settlement's own node counts a visit to any of its sites (the PC has been to the town),
        the newest such visit. A site still counts only itself (ENV-01/CRED-08)."""
        hit = self.visited(loc)
        try:
            sett = R.settlement_of(self.region, loc)
        except KeyError:
            return hit
        if sett["id"] != loc:
            return hit
        seen = [v for v in (self.visited(x["id"]) for x in sett["sites"]) if v] + ([hit] if hit else [])
        return max(seen, key=lambda v: v["last_seq"]) if seen else None


def describe_place(w: World, loc: dict, first: bool, people: list[tuple[str, str]] | None = None) -> tuple[str, str, list[str]]:
    """(fact, plain, anchors) for a place. `people` is [(label, pronoun)] from the turn's snapshot when the caller has one
    (the arrival text then lists exactly the people on the sheet, each distinguishable); otherwise the world's own."""
    tags = ", ".join(loc.get("tags", [])[:3])
    parent = w.state["entities"].get(loc.get("parent", ""), {})
    part = cal.date(w.now)["part"]
    weather = cal.weather(w.seed, cal.day(w.now))["state"]
    if people is None:
        people = [(display_name(p, w.met(p["id"])), p.get("pronoun", "they")) for p in w.present(loc["id"])]
    from . import place as PL                          # a settlement's own lanes show the street, not an empty room (WLD5-03)
    who = "; ".join(f"{lab} ({pro})" for lab, pro in people[:4]) \
        or PL.street_line(w.state, w.region, loc, w.now) or "nobody of note"
    fact = (f"{'first visit to' if first else 'at'} {loc['name']} ({loc.get('kind', 'place')}{'; ' + tags if tags else ''}"
            f"{', in ' + parent['name'] if parent.get('name') else ''}); {part}, {weather}; present: {who}")
    if first:
        plain = w.template("arrive_first", place=loc["name"], part=part, weather=weather)
    else:
        plain = w.template("arrive_familiar", place=loc["name"])
    if people:
        plain += " " + cap(w.template("present", who=people[0][0]))
    short = loc["name"].split()[-1] if loc.get("name") else ""
    return fact, plain, [a for a in {loc["name"], short, loc.get("kind", "")} if a]


# ---------- resolvers ----------

def resolve(w: World, it: Intent, provider=None, reading=None) -> Outcome:
    """Run the executor the intent names. `reading` is the turn's validated Interpretation (runtime/interpret.py): talk
    reacts to it and writes its canon act from it; without one, the words are read as said."""
    reading = reading if reading is not None else getattr(w, "reading", None)
    if it.verb == "talk":
        return _talk(w, it, reading)
    fn = {"look": _look, "move": _move, "wait": _wait, "inventory": _inventory, "give": _give, "buy": _buy,
          "store": _stash, "retrieve": _stash, "gesture": _gesture, "drop": _set_down, "pickup": _set_down}.get(it.verb)
    out = fn(w, it) if fn else _attempt(w, it, provider)
    if it.verb in ("give", "buy"):
        _echo_follows_transfer(w, it, out)
    if it.verb == "move" and not out.events and out.success is False and getattr(it, "untold_if_refused", False):
        out.pc_action = ""                                  # a journey that is not made is not told as made ("You run for the door.")
    return out


def _echo_follows_transfer(w: World, it: Intent, out: Outcome) -> None:
    """What is shown of a hand-over or a purchase is built from the transfer that happened, never from the player's own
    words or sum (phase 62): if no coin or goods moved, the text says plainly that nothing was paid, given or bought (the
    beat that follows says why); if something moved, the player's own wording is kept only when every amount in it is the
    amount that moved, else the text states the amount that did."""
    from . import assertion as AS
    moved = [e for e in out.events if e.get("kind") == "transfer" and (e.get("payload") or {}).get("qty")]
    paid = [e["payload"] for e in moved if e["payload"].get("from") == w.pc]
    got = [e["payload"] for e in moved if e["payload"].get("to") == w.pc]
    verb = "buy" if it.verb == "buy" else "pay" if re.match(r"^\s*(?:i\s+)?(?:re)?pay\b", it.text.lower()) else "give"
    if not (paid or got if it.verb == "buy" else paid):
        beat = (out.beats[0].plain if out.beats else "") or ""
        out.pc_action = "" if re.match(r"\s*(?:nothing|nobody|no one)\b", beat, re.I) else \
            {"buy": "Nothing is bought.", "pay": "Nothing is paid.", "give": "Nothing is given."}[verb]
        return
    try:
        amt = AS.amount(it.text)
    except Exception:                                      # noqa: BLE001 - the reader never breaks a turn
        amt = None
    if it.verb == "buy" and not got:                      # a meal or a drink is served and consumed: its own echo says what was served
        return
    items = list(getattr(amt, "items", ()) or ())
    coin_sum = sum(p_["qty"] for p_ in paid if p_.get("itype") in ("copper", "silver", "gold")) if it.verb == "buy" else paid[0]["qty"]
    goods_sum = sum(p_["qty"] for p_ in got) if it.verb == "buy" else None
    stated = [i for i in items if i.value is not None]
    ok = all(i.value == (coin_sum if i.unit else goods_sum if goods_sum is not None else paid[0]["qty"]) for i in stated)
    if ok:
        return
    npc = w.ent((paid[0] if it.verb == "give" else got[0]).get("to" if it.verb == "give" else "from"))
    name = display_name(npc, w.met(npc["id"])) if npc else "them"
    def what(p_):                                       # a kind of goods, or one carried thing by its own name (no itype)
        if p_.get("itype"):
            return p_["itype"].replace("_", " ")
        e = w.state["entities"].get(p_.get("item") or "") or {}
        return re.sub(r"^(?:an?|the)\s+", "", (e.get("name") or "thing").lower())
    if it.verb == "buy":
        out.pc_action = f"You buy {goods_sum} {what(got[0])} for {coin_sum} {what(paid[0])}."
    else:
        out.pc_action = f"You {verb} {paid[0].get('qty', 1)} {what(paid[0])} to {name}."


def _gesture(w: World, it: Intent) -> Outcome:
    """A nod, a smile, a bow: the PC's own action, shown as written. No check, no dice, no practice credit (CRED-07)."""
    npc = w.ent(it.targets[0]) if it.targets else None
    if it.manner.startswith("clock:until:"):           # "how long until dark?": minutes to the part named, from the calendar
        word = it.manner.split(":", 2)[2]
        part = {"dark": "night", "nightfall": "night", "dusk": "evening", "sunset": "evening", "sunrise": "dawn", "daybreak": "dawn",
                "noon": "midday"}.get(word, word)
        starts = {name: at for at, name in cal.CAL["day_parts"]} | {"midnight": 1440}
        mins = (starts.get(part, 0) - w.now % 1440) % 1440
        if mins == 0 or cal.date(w.now)["part"] == part:
            say = f"It is {cal.date(w.now)['part']} already."
        else:
            h, m_ = divmod(mins, 60)
            half = 20 <= m_ < 45
            h += 1 if m_ >= 45 else 0
            span = "less than an hour" if h == 0 else f"about {h}{' and a half' if half else ''} hour{'s' if h != 1 or half else ''}"
            say = f"{cap(span)} until {word}, by the sky: it is {cal.date(w.now)['part']} now."
        b = Beat("b1", "observe", f"the PC judges how long until {word}: {mins} minutes; nothing else happens", say, anchors=[word])
        return Outcome("gesture", [], [b], "b1", "", lane="reflex")
    if it.manner == "clock":                           # the time asked: read from the clock, nothing spent (2026-11)
        d = cal.date(w.now)
        sky = _sky(w, w.here()["id"], w.now)
        b = Beat("b1", "observe", f"the PC judges the time and the sky: {cal.fmt(w.now)}; {sky}; nothing else happens",
                 f"It is {d['part']}: {cal.fmt(w.now)}. {cap(sky)}.", anchors=[d["part"]])
        return Outcome("gesture", [], [b], "b1", "", lane="reflex")
    if it.manner.startswith("door:"):                  # a door or window opened or shut: no stored state, so told as done,
        from . import things as T                     # unless something holds it fast here (phase 45)
        what = it.target_text or "door"
        held = T.hold_words(w.state, w.here()["id"]) if what == "door" else T.held_words(w.state, w.here()["id"], what)
        if held:
            b = Beat("b1", "refusal", f"the PC cannot move the {what}: {held}", f"The {what} will not move: {held}.")
            return Outcome("gesture", [], [b], "b1", second_person(it.text), success=False, lane="reflex")
        opened = it.manner.startswith("door:open")
        if it.manner.endswith(":look"):                # "open the window and look outside": opened, and the sky is what shows (P1-B3)
            sky = _sky(w, w.here()["id"], w.now)
            b = Beat("b1", "observe", f"the PC opens the {what} and looks out: {sky}; nothing else changes",
                     f"The {what} swings open; {sky}.", anchors=[what])
            return Outcome("gesture", [], [b], "b1", second_person(it.text), lane="reflex")
        b = Beat("b1", "observe", f"the PC {'opens' if opened else 'shuts'} the {what}; nothing else changes",
                 f"The {what} {'swings open' if opened else 'closes'}; the room goes on as before.", anchors=[what])
        return Outcome("gesture", [], [b], "b1", second_person(it.text), lane="reflex")
    if it.manner.startswith("handle"):                 # P1-B3: handling what is in the room: nothing is taken, spent or moved for good
        what = it.target_text or "it"
        if it.manner.startswith("handle:goods:"):      # held up, not bought: it is the seller's until it is paid for
            b = Beat("b1", "observe", f"the PC handles the {what} the {it.manner.split(':', 2)[2]} sells; it is not the PC's until paid for",
                     f"It stays the {it.manner.split(':', 2)[2]}'s until you pay for it.", anchors=[what])
        else:
            b = Beat("b1", "observe", f"the PC handles the {what}; nothing is taken, spent or decided", f"Nothing comes of it beyond that.", anchors=[what])
        return Outcome("gesture", [], [b], "b1", second_person(it.text), lane="reflex")
    if it.manner == "flavour":                         # a small act of the PC's own: no check, no dice, no practice
        b = Beat("b1", "observe", "the PC takes a quiet moment; nothing changes hands and nothing is decided", "A quiet moment passes.")
        return Outcome("gesture", [], [b], "b1", second_person(it.text), lane="reflex")
    if npc is not None:
        name = display_name(npc, w.met(npc["id"]))
        b = Beat("b1", "observe", f"the PC makes a small gesture toward {name}; nothing changes hands and nothing is decided",
                 f"{cap(name)} takes it in with a glance.", anchors=[short_ref(npc, w.met(npc["id"])), npc.get("pronoun", "")])
    else:
        b = Beat("b1", "observe", "the PC makes a small gesture; nothing changes hands and nothing is decided", "The moment passes quietly.")
    return Outcome("gesture", [], [b], "b1", second_person(it.text), lane="reflex")


def _look(w: World, it: Intent) -> Outcome:
    """Observation is built by the engine from state (D10a): no model call is needed for it, and the reflex lane keeps it
    so. A person looked at is described by what anyone can see; a fixture by the place's own list; the place by
    `look_description`."""
    here = w.here()
    if it.targets:
        npc = w.ent(it.targets[0])
        name = display_name(npc, w.met(npc["id"]))
        seen = _person_seen(w, npc)
        fact = f"looks at {name}: {npc.get('role', '')}, {npc.get('pronoun', 'they')}" + (f"; {'; '.join(seen)}" if seen else "") + "; visible state only"
        plain = cap(name) + (f", the {npc['role']}" if npc.get("role") and name != f"the {npc['role']}" else "") + \
            (f": {'; '.join(seen)}." if seen else " is busy with the ordinary business of the place.")
        b = Beat("b1", "observe", fact, plain, anchors=[short_ref(npc, w.met(npc["id"])), npc.get("pronoun", "")])
        return Outcome("look", [], [b], "b1", second_person(it.text), lane="reflex")
    from . import survival as SURV
    if SURV.is_road(here):                               # the road scene: what is out here, never the town left behind
        read = SURV.road_read(w, it.text)
        if read is not None:                             # "I read my book": only what the PC carries can be read out here
            ok = not read[0].startswith("the PC has nothing")   # a reading that is not made is not told as made
            return Outcome("look", [], [Beat("b1", "observe" if ok else "refusal", read[0], read[1], anchors=[])], "b1",
                           second_person(it.text) if ok else "", success=ok, lane="reflex")
        fact, plain = SURV.road_look(w, here)
        return Outcome("look", [], [Beat("b1", "observe", fact, plain, anchors=[])], "b1", second_person(it.text), lane="reflex")
    thing = _fixture_looked_at(w, here, it)
    if thing is not None:
        b = Beat("b1", "observe", f"the PC looks at {thing[0]}; only what is there", thing[1], anchors=thing[2])
        return Outcome("look", [], [b], "b1", second_person(it.text), lane="reflex")
    fact, plain, anchors = look_description(w, here)
    b = Beat("b1", "observe", fact + "; describe what is notable now, not the whole room again", plain, anchors=anchors,
             refresh={"loc": here["id"], "first": False, "fact0": fact, "plain0": plain, "look": True})
    return Outcome("look", [], [b], "b1", second_person(it.text), lane="reflex")


# ---------- local observation (D10a) ----------
# What the PC sees on looking around, from state alone: the place card (profile, fixtures and pinned details), the
# clock and the weather, today's crowd, market and festival, the place's own sounds and smells for this day and hour,
# who is here and what is visible of them, the ways on, and what has changed since the PC came. The words vary with
# the state, never by chance: the same state looked at twice reads the same, and a second look at an unchanged scene
# says so instead of repeating the room.

def _obs_cfg() -> dict:
    from . import place as PL
    return PL.PLC["observe"]


def _person_seen(w: World, npc: dict) -> list[str]:
    """What anyone can see of a person: how their age shows and their visible stance toward the PC, from state."""
    from . import place as PL
    out = []
    try:
        long, _short = PL.age_look(npc, w.seed, w.now)
        if long:
            out.append(long)
    except (KeyError, TypeError, ValueError, StopIteration):     # an entity with no age data: nothing to show
        pass
    doing = _doing(w, npc)
    if doing:
        out.append(doing)
    return out


def _doing(w: World, npc: dict) -> str:
    """The visible stance the scene context derives (context.build): talking with the PC, hostile or wary."""
    from . import affect as AFF
    cfg = _obs_cfg()["doing"]
    if (getattr(w, "focus", None) or {}).get("them") == npc["id"]:
        return cfg["talking with the PC"]
    top = AFF.envelope(w.state, npc["id"], w.now, w.pc, True).get("top")
    if top in ("anger", "resentment", "contempt"):
        return cfg["hostile toward the PC"]
    if top == "fear":
        return cfg["wary of the PC"]
    return ""


def _fixture_looked_at(w: World, here: dict, it: Intent) -> tuple[str, str, list[str]] | None:
    """A look at a thing: the place's fixture the words name, or the plain fact that a named fixture is not here."""
    from . import place as PL
    phrase = (it.target_text or "").strip()
    if not phrase or phrase in ("around", "about", "room", "here", "place"):
        return None
    words = [x for x in re.findall(r"[a-z]+", phrase.lower()) if len(x) > 3]
    stems = {x.rstrip("s") for x in words}
    for f in PL.fixtures(w.seed, w.region, w.state, here["id"]):
        text = f.split(": ", 1)[-1]
        fw = {x.rstrip("s") for x in re.findall(r"[a-z]+", text.lower()) if len(x) > 3}
        if stems & fw:
            return text, cap(text) + ".", words[:2]
    gap = PL.fixture_gap(w.seed, w.region, w.state, here["id"], it.text)
    if gap:
        return phrase, cap(gap) + ".", []
    return None


def _exits(w: World, here: dict) -> list[str]:
    try:
        sett = R.settlement_of(w.region, here["id"])
    except KeyError:
        return []
    out = [x["name"] for x in sett["sites"] if x["id"] != here["id"]]
    if sett["id"] != here["id"]:
        out.append(sett["name"])
    return [n for n in out if n][:_obs_cfg()["max_exits"]]


def _sky(w: World, here_id: str, t: int) -> str:
    from . import place as PL
    state = cal.weather(w.seed, cal.day(t))["state"]
    phrase = _obs_cfg()["weather"].get(state, state)
    return phrase if PL.open_air(w.region, here_id) or not PL.known(w.region, here_id) else f"outside, {phrase}"


def _an(phrase: str) -> str:
    return ("an " if phrase[:1].lower() in "aeiou" else "a ") + phrase


def look_description(w: World, loc: dict, first: bool = False, people: list[tuple[str, str]] | None = None) -> tuple[str, str, list[str]]:
    """(fact, plain, anchors) for looking around (D10a). Same signature as `describe_place`, so the turn re-renders it
    from the post-turn snapshot's people (CTX7-01). Every sentence comes from state; nothing is drawn at random."""
    from . import consistency as CON
    from . import place as PL
    cfg = _obs_cfg()
    here_id = loc["id"]
    known = PL.known(w.region, here_id)
    part = cal.date(w.now)["part"]
    weather = cal.weather(w.seed, cal.day(w.now))["state"]
    present = w.present(here_id)
    if people is None:
        people = [(display_name(p, w.met(p["id"])), p.get("pronoun", "they")) for p in present]
    doing = {display_name(p, w.met(p["id"])): _doing(w, p) for p in present}
    parent = w.state["entities"].get(loc.get("parent", ""), {})
    s = []
    if known:
        prof = PL.profile(w.seed, w.region, here_id)
        if prof["root"]:
            land = prof["landscape"]
            s.append(f"{loc['name']}, a {prof['terrain']} {prof['settlement_kind']} of {land['material']}: {land['scenery']}.")
        else:
            s.append(f"{loc['name']}, {_an(loc.get('kind', 'place'))} in {prof['settlement']}.")
    else:
        s.append(f"{loc['name']}" + (f", in {parent['name']}" if parent.get("name") else "") + ".")
    visit = w.state.get("location_visit", {}).get(here_id)
    change = []
    if visit and visit.get("last_t") is not None and visit["last_t"] < w.now:
        then = visit["last_t"]
        was = cal.date(then)["part"]
        if was != part:
            change.append(f"{was} has turned to {part}")
        sky0, sky1 = _sky(w, here_id, then).removeprefix("outside, "), _sky(w, here_id, w.now).removeprefix("outside, ")
        if sky0 != sky1:
            change.append(f"the weather has changed ({sky0} then, {sky1} now)")
    if change:
        s.append("Since you came, " + "; ".join(change) + ".")
    s.append(f"{cap(part)}; {_sky(w, here_id, w.now)}.")
    ent = w.state["entities"].get(here_id, {}) | {"id": here_id, "kind": loc.get("kind"), "hours": loc.get("hours", "always")}
    if known:
        today = PL.today(w.seed, w.region, here_id, w.now, weather)
        bits = [f"People about: {today['footfall_text']}."] if today["footfall"] or not present else []   # "no one" never beside someone
        if today["market_day"]:
            bits.append("It is market day.")
        if today["festival"]:
            bits.append(f"{today['festival']['name']}: {today['festival']['text']}.")
        if bits:
            s.append(" ".join(bits))
    if not CON.open_now(ent, w.now):
        s.append(cfg["closed"])
    fixtures = [f.split(": ", 1)[-1] for f in PL.fixtures(w.seed, w.region, w.state, here_id)]
    if fixtures:
        s.append(f"You can see {_and_list(fixtures)}.")
    lying = [f"{n} {k.replace('_', ' ')}" if n > 1 else k.replace("_", " ") for k, n in sorted((ent.get("inventory") or {}).items()) if n] + \
        [e["name"] for e in w.state["entities"].values() if e.get("type") == "item" and e.get("loc") == here_id and e.get("owner") == w.pc
         and not e.get("fixed_to")]
    if lying:                                          # set down here (2026-12-02): still where it was left
        s.append(f"On the ground: {_and_list(lying)}.")
    amb = PL.ambient_lines(w.seed, w.region, w.state, here_id, w.now, weather)
    if amb:
        s.append(cap("; ".join(amb)) + ".")
    shown = people[:cfg["max_people"]]
    if shown:
        labels = [lab for lab, _ in shown]
        line = f"{cap(_and_list(labels))} {'is' if len(labels) == 1 else 'are'} here."
        line += "".join(f" {cap(lab)} is {doing[lab]}." for lab in labels if doing.get(lab))
    else:
        street = PL.street_line(w.state, w.region, loc, w.now) or cfg["nobody"]
        line = cap(street) + ("" if street.endswith(".") else ".")
    s.append(line)
    exits = _exits(w, loc)
    if exits:
        s.append(f"From here: {_and_list(exits)}.")
    plain = " ".join(s)
    who = "; ".join(f"{lab} ({pro})" for lab, pro in shown) or "nobody of note"
    tags = ", ".join(loc.get("tags", [])[:3])
    fact = (f"at {loc['name']} ({loc.get('kind', 'place')}{'; ' + tags if tags else ''}{', in ' + parent['name'] if parent.get('name') else ''}); "
            f"{part}, {weather}" + (f"; fixtures: {', '.join(fixtures)}" if fixtures else "") + f"; present: {who}")
    if any(plain in t for t in (w.recent_text or [])):     # looked at already and nothing changed: say so, not the room again
        plain = f"{cfg['unchanged']} {line}"
        fact = "nothing has changed since the PC last looked; " + fact
    short = loc["name"].split()[-1] if loc.get("name") else ""
    return fact, plain, [a for a in {loc["name"], short, loc.get("kind", "")} if a]


def _carried(key: str, qty: int, label: str) -> str:
    """One carried thing as a player would say it: coin by count, a single item by its own name (never "1 a ..")."""
    if re.fullmatch(r"[A-Z]+-\d+", key):
        return label if qty == 1 else f"{qty} of {label}"
    return f"{qty} {key.replace('_', ' ')}" if qty != 1 or key in ("copper", "silver", "gold") else f"one {key.replace('_', ' ')}"


def _and_list(parts: list[str]) -> str:
    return parts[0] if len(parts) == 1 else " and ".join(parts) if len(parts) == 2 else "; ".join(parts[:-1]) + "; and " + parts[-1]


def _inventory(w: World, it: Intent) -> Outcome:
    inv = w.ent(w.pc).get("inventory", {})
    label = {k: (w.state["entities"].get(k, {}).get("name") or "something") if re.fullmatch(r"[A-Z]+-\d+", k) else k
             for k in inv}                                # an item entity is shown by its name, never its id
    parts = [_carried(k, q, label[k]) for k, q in sorted(inv.items()) if q]
    items = "nothing of value" if not parts else _and_list(parts)
    b = Beat("b1", "observe", f"the PC's belongings: {items}", w.template("inventory", items=items), anchors=[label[k] for k in inv][:3])
    return Outcome("inventory", [], [b], "b1", "You check what you carry.", lane="reflex")


def span_words(minutes: int) -> str:
    """A span of time as the clock measured it: "3 days", "5 hours", "45 minutes"."""
    for unit, size in (("day", cal.MIN_PER_DAY), ("hour", 60)):
        if minutes >= size and minutes % size == 0:
            n = minutes // size
            return f"{n} {unit}{'s' if n != 1 else ''}"
    if minutes >= 120:
        return f"about {round(minutes / 60)} hours"
    return f"{minutes} minute{'s' if minutes != 1 else ''}"


def _wait(w: World, it: Intent) -> Outcome:
    now = w.now
    requested = it.minutes if not it.until_part and it.manner != "season" else None
    if it.until_part:
        mod = now % cal.MIN_PER_DAY
        part = it.until_part
        if part == "sleep":                            # "I sleep": the night by night, a nap by day (2026-11)
            part = "morning" if cal.date(now)["part"] in ("evening", "night", "deep night") else "nap"
        if part == "nap":
            start = (mod + 60) % cal.MIN_PER_DAY
        elif part.startswith("clock:"):                # "until 9 pm"
            hh, mm = part[6:].split(":")
            start = int(hh) * 60 + int(mm)
        else:
            start = {"dawn": 300, "morning": 420, "midday": 720, "noon": 720, "afternoon": 840, "evening": 1020, "dusk": 1080, "night": 1260,
                     "midnight": 0}.get(part, 420)
        minutes = (start - mod) % cal.MIN_PER_DAY or cal.MIN_PER_DAY
        if getattr(it, "next_day", False):             # "until tomorrow morning", "until tomorrow at 9 pm": tomorrow's, never today's
            minutes = cal.MIN_PER_DAY - mod + start
    elif it.manner == "season":                        # a confirmed season of rest (phase 41): nothing interrupts it
        minutes = it.minutes
    else:
        minutes = max(1, min(it.minutes or 10, 3 * cal.MIN_PER_DAY))
    from . import pacing as PACE
    due = None if it.manner == "season" else PACE.due_interrupt(w.state, w.pc, now, now + minutes)
    later = now + minutes
    if due:
        minutes = due["due_t"] - now
        later = due["due_t"]
    d0, d1 = cal.date(now), cal.date(later)
    w0, w1 = cal.weather(w.seed, d0["day"])["state"], cal.weather(w.seed, d1["day"])["state"]
    change = f"time passes to {d1['part']} ({cal.fmt(later)})" + (f"; weather turns {w1}" if w1 != w0 else "")
    turned = cal.CAL.get("weather_turned", {}).get(w1, w1)    # "turned snowy", never "turned snow"
    same = d0["day"] == d1["day"] and d0["part"] == d1["part"]   # a short wait inside one part of the day never says "{part} comes"
    plain = w.template("wait_same" if same else "wait", part=d1["part"]) + (f" The weather has turned {turned}." if w1 != w0 else "")
    from . import survival as SURV
    awake = bool(SURV.AWAKE_RE.search(it.text or ""))     # "staying awake on watch": survival must not read it as a doze
    events = [ev("time_pass", {"reason": "the PC waits, awake" if awake else "the PC waits"}, minutes=minutes, participants=[(w.pc, "actor")],
                 summary="time passes", loc=w.ent(w.pc)["loc"])]
    action = second_person(it.text)
    cap_min = 3 * cal.MIN_PER_DAY
    if requested and requested > cap_min and not due:     # an honest cap: the echo and the clock say the same span (CTX7-08)
        action = f"You wait {span_words(minutes)}; no single wait runs longer than that."
        change += f"; the longest single wait is {span_words(cap_min)}, the {span_words(requested)} asked for did not all pass"
    elif due and requested and requested != minutes:      # a promise falling due ends the wait early
        action = f"You wait {span_words(minutes)}."
    beats = [Beat("b1", "change", change, plain, anchors=[d1["part"]])]
    if getattr(w, "survival", False):                    # Realism (phase 47): a sleep says where and how well
        from . import survival as SURV
        SURV.mark_sleep(w, it, events, beats)
    if due:
        other = due["counterparty"] if due["holder"] == w.pc else due["holder"]
        who = display_name(w.ent(other), w.met(other)) if other in w.state["entities"] else "someone"
        beats.append(Beat("b2", "change", f"the waiting stops: the time promised to {who} has come (\"{due['wording']}\")",
                          f"The hour you promised {who} has come.", anchors=[who.split()[-1]]))
    lane = "reflex" if minutes <= 60 and not due else "express"
    return Outcome("wait", events, beats, beats[-1].id, action, minutes=minutes, lane=lane,
                   novelty={"state_changes": 0})


def _move(w: World, it: Intent) -> Outcome:
    pc = w.ent(w.pc)
    here_id = pc["loc"]
    if not it.targets:
        parent = w.state["entities"].get(w.here().get("parent", ""))
        exiting = not it.target_text or re.search(r"\b(?:leave|exit|out|outside|outdoors|street)\b", it.text.lower())
        low = it.text.lower()
        if re.search(r"\bleave\b.{0,40}\b(?:alone|be|untouched|in peace|as it is)\b", low):
            b = Beat("b1", "observe", "the PC leaves it alone; nothing happens", "You leave it be.")   # "I leave the bench alone" goes nowhere
            return Outcome("move", [], [b], "b1", second_person(it.text), success=False, lane="reflex")
        left = re.search(r"\bleave\b\s*(.*)$", low)
        if left:                                         # "I leave 5 copper on the stall", "I leave a note for her": leaving a thing
            here_words = set(re.findall(r"[a-z]+", f"{w.here().get('name', '')} {w.here().get('kind', '')}".lower()))   # is not going
            going = {"the", "this", "that", "my", "room", "inn", "place", "building", "house", "shop", "hall", "here", "town", "city", "village",
                     "outside", "out", "now", "quietly", "quickly", "at", "once", "by", "through", "door", "gate", "behind", "again", "for", "good",
                     "street", "streets", "lane", "lanes", "in", "a", "hurry", "without", "word", "then", "and"} | here_words
            if any(x not in going for x in re.findall(r"[a-z]+", left.group(1))):
                b = Beat("b1", "refusal", "the PC stays: leaving a thing behind or for someone is not a way of going, and nothing is left or given",
                         "You stay where you are, and nothing is left behind. To hand something over, give it to someone; to go, say where.")
                return Outcome("move", [], [b], "b1", second_person(it.text), success=False, lane="reflex")
        if not exiting:
            b = Beat("b1", "refusal", f"the PC knows no place called \"{it.target_text}\" from here; nothing happens",
                     "You know of no such place from here.")
            return Outcome("move", [], [b], "b1", second_person(it.text), success=False, lane="reflex")
        if parent and parent.get("type") == "loc" and parent.get("kind") in R.SETTLEMENT_KINDS:
            dest_id = parent["id"]
        else:
            b = Beat("b1", "refusal", "the PC did not name where to go; nothing happens", "You pause, unsure which way to go.")
            return Outcome("move", [], [b], "b1", second_person(it.text), success=False, lane="reflex")
    else:
        dest_id = it.targets[0]
    if getattr(w, "survival", False):                    # Realism (phase 47): between settlements the road goes by day-stages
        from . import survival as SURV
        road = SURV.journey_outcome(w, it, here_id, dest_id)
        if road is not None:
            return _road_refusal(w, it, here_id, road) or road
    if dest_id == here_id:
        b = Beat("b1", "refusal", "the PC is already here", f"You are already at {w.here()['name']}.")
        return Outcome("move", [], [b], "b1", second_person(it.text), success=False, lane="reflex")
    try:
        a, b_ = R.settlement_of(w.region, here_id)["id"], R.settlement_of(w.region, dest_id)["id"]
    except KeyError:
        b = Beat("b1", "refusal", "that place cannot be reached from here", "There is no way there from here that you know of.")
        return Outcome("move", [], [b], "b1", second_person(it.text), success=False, lane="reflex")
    if a == b_:
        minutes, mode = WITHIN_SETTLEMENT_MIN, "walk"
    else:
        t = R.travel_minutes(w.region, a, b_, "foot")
        if t is None:
            b = Beat("b1", "refusal", "no known route leads there", "No road you know of leads there.")
            return Outcome("move", [], [b], "b1", second_person(it.text), success=False, lane="reflex")
        from . import peoples as PEOP                     # a people's stride on the road (phase 47); the move carries the minutes
        minutes, mode = PEOP.travel_minutes(w, t) + (WITHIN_SETTLEMENT_MIN if dest_id != b_ else 0), "walk"
    from . import things as T
    held = T.hold_words(w.state, here_id)                # a door the PC is behind stays shut until what holds it comes out (phase 45)
    if held:
        b = Beat("b1", "refusal", f"the PC cannot walk out: {held}; it must come out first, or another way be found",
                 f"You cannot walk out: {held}. It must come out first, or you must find another way.")
        return Outcome("move", [], [b], "b1", second_person(it.text), success=False, lane="reflex")
    dest = w.ent(dest_id)
    from . import consistency as CON
    ok, why = CON.entry(w.state, w.pc, dest | {"id": dest_id}, w.now + minutes, flags=getattr(w, "difficulty", None))
    if not ok:
        b = Beat("b1", "refusal", f"the PC cannot go in: {why}", f"You cannot go in: {why}.")
        return Outcome("move", [], [b], "b1", second_person(it.text), success=False, lane="reflex")
    # arriving at a town the PC has lived in is not a first visit (ENV-01); the start place counts as visited. When the turn
    # engine supplies the event-log derivation (`first_visit`, the one familiarity also reads) it decides (CTX7-02).
    first = w.first_visit(dest_id) if getattr(w, "first_visit", None) else w.visited_town(dest_id) is None
    met, met_fact = [], None
    if a != b_:                                          # a surprise on the road (rules/encounters.json): it stops the journey at the
        from . import encounters as ENC                  # road into the town (the town's own place), with the people really there
        from . import composer as COMP                  # rules/composer.json `enabled` (off by default): off, the road is drawn exactly as before
        kind = COMP.pick(w, a, b_) if COMP.enabled() else ENC.draw(w, a, b_)
        if kind is not None:
            dest_id, dest = b_, w.ent(b_)
            first = w.first_visit(dest_id) if getattr(w, "first_visit", None) else w.visited_town(dest_id) is None
            met, met_fact = (COMP.scene if COMP.enabled() else ENC.scene)(w, kind, a, b_, minutes)
    events = [ev("move", {"entity": w.pc, "from": here_id, "to": dest_id, "mode": mode}, minutes=minutes,
                 changes=[(w.pc, "loc", "set", here_id, dest_id)], participants=[(w.pc, "actor")],
                 summary=f"{pc['name']} goes to {dest['name']}"[:160], loc=dest_id, salience=2 if first else 1)] + met
    # describe the destination as it will be after the move
    shadow = World({**w.state, "clock": w.now + minutes}, w.region, w.pc, w.seed, w.met_ids, w.claims, w.sociolect, w.turn, w.talk_history)
    fact, plain, anchors = describe_place(shadow, dest | {"id": dest_id}, first)
    journey = ""
    if a != b_:
        hours = round(minutes / 60, 1)
        journey = f"the journey takes about {hours} hours on foot; "
    beats = [Beat("b1", "arrive", journey + fact, plain, anchors=anchors,
                  refresh={"loc": dest_id, "first": first, "fact0": fact, "plain0": plain})]
    tension = 0.0
    if met_fact:                                         # the scene the road brought: the last beat, so the turn stops on it
        beats.append(Beat("b2", "observe", met_fact, met_fact[:1].upper() + met_fact[1:] + "."))
        tension = 0.6
    return Outcome("move", events, beats, beats[-1].id, second_person(it.text), minutes=minutes,
                   lane="express", tension=tension, novelty={"state_changes": 1, "first_visit": int(first)})


def _road_refusal(w: World, it: Intent, here_id: str, road: Outcome) -> Outcome | None:
    """A journey (Realism) is held to the same rules as any other move: setting out, the door the PC is behind must not be
    held shut; arriving, the destination must let the PC in (consistency.entry: banishment, a held door, a bar, the
    curfew, opening hours) at the time the arrival stage ends, read from canon as it stands when that stage is walked
    (a hold or a banishment that began while the PC was on the road counts). Refused, nothing is walked or written."""
    from . import consistency as CON
    from . import survival as SURV
    from . import things as T
    if not road.events:
        return None
    if not SURV.on_road(w.state, w.pc):                  # setting out: what holds the door shut must come out first
        held = T.hold_words(w.state, here_id)
        if held:
            b = Beat("b1", "refusal", f"the PC cannot walk out: {held}; it must come out first, or another way be found",
                     f"You cannot walk out: {held}. It must come out first, or you must find another way.")
            return Outcome("move", [], [b], "b1", second_person(it.text), success=False, lane="reflex")
    t = w.now
    for e in road.events:
        t += e.get("minutes", 0)
        if e["kind"] == "move" and e["payload"].get("entity") == w.pc:
            dest_id = e["payload"]["to"]
            ok, why = CON.entry(w.state, w.pc, w.ent(dest_id) | {"id": dest_id}, t, flags=getattr(w, "difficulty", None))
            if not ok:
                b = Beat("b1", "refusal", f"the PC cannot go in: {why}", f"You cannot go in: {why}.")
                return Outcome("move", [], [b], "b1", second_person(it.text), success=False, lane="reflex")
    return None


def debt_owed(item: dict) -> int:
    """The sum a 'Repay N copper ...' promise names (0 for any other promise)."""
    m = re.match(r"Repay (\d+)", str(item.get("wording", "")))
    return int(m.group(1)) if m else 0


def _due_first(item: dict) -> tuple:
    return (item["due_t"] if item.get("due_t") is not None else float("inf"), item.get("event_seq") or 0, item["id"])


def debt_ledger(debts: list[dict], payments: list[tuple[int, int]]) -> dict[str, int]:
    """What is still owed on each 'Repay N' debt the PC owes one lender, from that lender's repayments (seq, qty) in the
    log. The one rule (XS-01/02/13): each repayment goes whole to the debt that falls due first (then the oldest made)
    among those made before it that still have something owed; what it pays beyond that debt is not carried to another
    (one payment settles at most one obligation). `_give` applies the same rule when it chooses what a payment settles."""
    order = sorted(debts, key=_due_first)
    left = {i["id"]: debt_owed(i) for i in order}
    for seq, qty in sorted(payments):
        to = next((i for i in order if (i.get("event_seq") or 0) < seq and left[i["id"]] > 0), None)
        if to is not None:
            left[to["id"]] = max(0, left[to["id"]] - qty)
    return left


def debts(w: World, npc_id: str) -> list[tuple[dict, int]]:
    """(promise, copper still owed) for every 'Repay' debt the PC owes `npc_id`, in the order a payment settles them."""
    items = sorted((i for i in w.state.get("open_items", {}).values() if i.get("kind", "promise") == "promise" and i.get("holder") == w.pc
                    and i.get("counterparty") == npc_id and str(i.get("wording", "")).startswith("Repay ")), key=_due_first)
    if not items:
        return []
    left = debt_ledger(items, list(w.repayments(w.pc, npc_id)) if getattr(w, "repayments", None) else [])
    return [(i, left[i["id"]]) for i in items]


FINE_NAMED = re.compile(r"\bfines?\b")
DEBT_NAMED = re.compile(r"\b(?:debts?|loans?|owe[sd]?|owing|repay\w*|pay\s+(?:\w+\s+)?back|back\s+what)\b")


def _give(w: World, it: Intent) -> Outcome:
    from . import lifecourse as LIFE
    kept = LIFE.delivery(w, it)                          # a last wish delivered (phase 41)
    if kept:
        return kept
    if re.match(r"^(?:i\s+)?pay\b", it.text.strip().lower()) and (not it.targets or not it.qty):
        from . import watch as WATCH                   # "pay the fine" / "pay 5 copper" to the watchman who demanded it
        for p in w.present():
            case = WATCH.confronted(w.state, w.pc, p["id"]) if WATCH.is_watch(p) else None
            if case and (not it.targets or it.targets[0] == p["id"]):
                it.targets = [p["id"]]
                it.itype = it.itype or "copper"
                it.qty = it.qty or (w.state["entities"][case].get("demand") or {}).get("fine") or None
                break
    if it.targets and not it.itype:                    # a single thing the PC carries, by its name: a made thing, a keepsake (AG3)
        from . import outcomes as OUTC
        handed = OUTC.give_item(w, it)
        if handed:
            return handed
    if not it.targets or not it.qty:
        b = Beat("b1", "refusal", "unclear what to give or to whom; nothing changes hands", "Nothing changes hands.")
        return Outcome("give", [], [b], "b1", second_person(it.text), success=False, lane="reflex")
    npc_id = it.targets[0]
    npc = w.ent(npc_id)
    itype = it.itype or "copper"
    have = w.ent(w.pc).get("inventory", {}).get(itype, 0)
    name = display_name(npc, w.met(npc_id))
    if have < it.qty:
        coin, word = itype in ("copper", "silver", "gold"), itype.replace("_", " ")   # goods are in the pack, not the purse
        said = (f"Your purse holds only {have} {word}." if coin and have else f"Your purse holds no {word}." if coin
                else f"You have only {have} {word}." if have else f"You have no {word}.")
        b = Beat("b1", "refusal", f"the PC has only {have} {itype}; the hand-over does not happen", said, anchors=[itype])
        return Outcome("give", [], [b], "b1", second_person(it.text), success=False, lane="reflex")
    theirs = npc.get("inventory", {}).get(itype)
    events = [ev("transfer", {"itype": itype, "qty": it.qty, "from": w.pc, "to": npc_id, "method": "gift"}, minutes=1,   # unless it settles something
                 changes=[(w.pc, f"inventory.{itype}", "inc", have, have - it.qty),
                          (npc_id, f"inventory.{itype}", "inc", theirs, (theirs or 0) + it.qty)],
                 participants=[(w.pc, "actor"), (npc_id, "target")], summary=f"PC gives {it.qty} {itype} to {npc['name']}",
                 loc=w.ent(w.pc)["loc"])]
    beats = [Beat("b1", "npc", f"{name} receives {it.qty} {itype} and reacts in character (one short reaction, may speak one line)",
                  f"{cap(name)} takes the {itype}.", anchors=[short_ref(npc, w.met(npc_id)), npc.get("pronoun", "")],
                  speaker=npc_id)]
    beats[0].speech = {"speaker": npc_id, "act": "acknowledge", "say": f"acknowledges the {it.qty} {itype}", "max_words": 12}
    # One hand-over settles at most one obligation (XS-13, ECO-01), chosen by one explicit rule: the one the words name
    # ("the fine", "the loan"); else a fine the watchman is demanding on the spot, if the coin covers it; else the debt
    # that falls due first (debt_ledger). Nothing else is credited with the same coin: no second debt, no faction amends.
    from . import watch as WATCH
    case = WATCH.confronted(w.state, w.pc, npc_id) if WATCH.is_watch(npc) else None
    fine = ((w.state["entities"][case].get("demand") or {}).get("fine", 0)) if case else 0
    low = it.text.lower()
    named = "fine" if FINE_NAMED.search(low) else "debt" if DEBT_NAMED.search(low) else None
    fine_due = bool(case and itype == "copper" and fine > 0)
    owing = [(i, left) for i, left in debts(w, npc_id) if left > 0] if itype == "copper" else []
    if named == "fine" and fine_due and it.qty < fine:     # a short fine is not paid at all: the coin stays in the purse
        b = Beat("b1", "refusal", f"{name} wants the whole fine of {fine} copper, not {it.qty}; nothing changes hands",
                 f"{cap(name)} wants the whole {fine} copper.", anchors=[short_ref(npc, w.met(npc_id)), npc.get("pronoun", "")],
                 speaker=npc_id)
        return Outcome("give", [], [b], "b1", second_person(it.text), success=False, lane="reflex")
    settles = ("fine" if named == "fine" and fine_due else "debt" if named == "debt" and owing else
               "fine" if fine_due and it.qty >= fine else "debt" if owing else None)
    if settles == "fine":                                  # handing the watchman the fine settles the case (phase 39)
        events[0]["payload"]["for"] = "fine"
        events[0]["payload"]["method"] = "fine"
        events.append(WATCH._close(w.state, case, "fined", w.pc, w.now))
        beats[0].speech["say"] = "takes the fine and closes the matter"
    elif settles == "debt":                                # repaying a debt: in full fulfils it, in part goes toward it (phase 14)
        item, left = owing[0]
        events[0]["payload"]["for"] = "debt"               # a repayment is a promise kept, not also a gift
        events[0]["payload"]["method"] = "repayment"
        events[0]["visibility"] = "private"                # (no gift bond, no gifts_from_pc experience)
        if it.qty >= left and item["status"] == "open":
            events.append(ev("fulfil", {"item_id": item["id"]}, participants=[(w.pc, "actor"), (npc_id, "target")],
                             summary="the debt is repaid", loc=w.ent(w.pc)["loc"], salience=2))
            beats[0].fact += "; this repays the debt"
        elif it.qty >= left:
            beats[0].fact += "; this pays off the debt, late"
        else:
            beats[0].fact += f"; this goes toward the debt, and {left - it.qty} copper is still owed"
    from . import emergence as EMG
    errand = EMG.open_errand(w.state, w.pc, npc_id) if settles is None else None   # delivering an errand fulfils it (phase 24)
    if errand:
        qty, want, reward = EMG.terms(errand)
        if itype == want and it.qty >= qty:
            settles = "errand"
            events.append(ev("fulfil", {"item_id": errand["id"]}, participants=[(w.pc, "actor"), (npc_id, "target")],
                             summary="the errand is done", loc=w.ent(w.pc)["loc"], salience=2))
            pay = min(reward, npc.get("inventory", {}).get("copper", 0))
            # the errand's goods are bought by the one who asked for them when the reward is paid (one deal, P2); unpaid,
            # the record does not say what the hand-over was
            events[0]["payload"]["method"] = "purchase" if pay else "unknown"
            if pay:
                from .effects import deal_token
                events[0]["_deal"] = deal_token(w.pc, npc_id, itype, it.qty, pay)
                mine = w.ent(w.pc).get("inventory", {}).get("copper")
                theirs_c = npc.get("inventory", {}).get("copper", 0)
                events.append(ev("transfer", {"itype": "copper", "qty": pay, "from": npc_id, "to": w.pc, "method": "sale"}, minutes=0,
                                 changes=[(npc_id, "inventory.copper", "inc", theirs_c, theirs_c - pay),
                                          (w.pc, "inventory.copper", "inc", mine, (mine or 0) + pay)],
                                 participants=[(npc_id, "actor"), (w.pc, "target")], summary=f"{npc['name']} pays the PC {pay} copper",
                                 loc=w.ent(w.pc)["loc"]))
                events[-1]["_deal"] = events[0]["_deal"]
            from . import conditions as CDN
            hp, hp_max = npc.get("hp"), CDN.hp_cap(npc)          # seeded townsfolk carry no hp_max: the same cap the need reads (CBT-02b)
            if want == EMG.EM["remedy_item"] and hp is not None and hp_max and hp < hp_max:     # the remedy is used at once
                held = (theirs or 0) + it.qty
                heal = min(EMG.EM["remedy_heals"], hp_max - hp)
                events.append(ev("consume", {"entity": npc_id, "itype": want, "qty": qty}, minutes=0,
                                 changes=[(npc_id, f"inventory.{want}", "inc", held, held - qty)], participants=[(npc_id, "actor")],
                                 summary=f"{npc['name']} uses the {want}", loc=w.ent(w.pc)["loc"]))
                events.append(ev("heal", {"entity": npc_id, "amount": heal, "source": "the remedy"}, minutes=0,
                                 changes=[(npc_id, "hp", "inc", hp, hp + heal)], participants=[(npc_id, "target"), (w.pc, "actor")],
                                 summary=f"{npc['name']} feels better", loc=w.ent(w.pc)["loc"], salience=2))
            beats[0].fact += f"; this completes the errand and {'they pay the ' + str(pay) + ' copper agreed' if pay == reward else 'they pay what they can, ' + str(pay) + ' copper'}"
            beats[0].speech["say"] = f"thanks the PC for the {want.replace('_', ' ')} and pays {pay} copper"
    if settles is None and itype == "copper":             # amends to a faction turned against the PC (phase 43)
        from . import factions as FAC
        events += FAC.amends(w, npc_id, it.qty)
    return Outcome("give", events, beats, "b1", second_person(it.text), minutes=1, novelty={"state_changes": 1})


def _set_down(w: World, it: Intent) -> Outcome:
    """Drop or pick up (owner 2026-12-02). Counted goods move between the PC's pack and the place's own inventory (a
    transfer, method put_down / pick_up: custody, never an acquisition); a thing of the PC's own is set down or taken up
    where they stand (alter put / take). What lies here stays until someone picks it up."""
    down = it.verb == "drop"
    here = (w.here() or {}).get("id") or w.ent(w.pc)["loc"]   # on a journey, the roadside camp, never the town left behind
    ents = w.state["entities"]
    if here not in ents:                                  # on the move with no camp yet: there is nowhere goods would stay
        b = Beat("b1", "refusal", "the PC is on the move; nothing is set down or picked up",
                 "You are on the move; there is nowhere to set anything down." if down else "Nothing lies here.")
        return Outcome(it.verb, [], [b], "b1", second_person(it.text), success=False, lane="reflex")
    key = it.itype
    label = ents[key]["name"] if key and key.startswith("ITM-") and key in ents else (key or "").replace("_", " ")
    if key and key.startswith("ITM-"):
        item = ents.get(key) or {}
        held = (w.ent(w.pc).get("inventory") or {}).get(key) == 1
        if (down and not held) or (not down and (item.get("loc") != here or held)):
            b = Beat("b1", "refusal", f"{label} is not {'in the pack' if down else 'here'}; nothing changes", "It isn't there.")
            return Outcome(it.verb, [], [b], "b1", second_person(it.text), success=False, lane="reflex")
        from . import effects as FX
        e = FX.set_down(w.pc, key, here, down, label)
    else:
        src, dst = (w.pc, here) if down else (here, w.pc)
        have = (ents[src].get("inventory") or {}).get(key) or 0
        if not key or not have:
            b = Beat("b1", "refusal", f"no {label or 'such thing'} {'in the pack' if down else 'lies here'}; nothing changes",
                     f"You have no {label}." if down else f"There is no {label} here.")
            return Outcome(it.verb, [], [b], "b1", second_person(it.text), success=False, lane="reflex")
        qty = max(1, min(it.qty or 1, have))
        if not down:
            from . import consistency as CON
            from . import peoples as PEOP
            if not CON.can_carry(w.ent(w.pc).get("inventory", {}), key, qty, limit=PEOP.carry_limit(w.state, w.pc, getattr(w, "difficulty", None))):
                b = Beat("b1", "refusal", f"the PC cannot carry {label} as well; it stays where it lies", "You cannot carry that as well.")
                return Outcome(it.verb, [], [b], "b1", second_person(it.text), success=False, lane="reflex")
        from . import effects as FX
        e = FX.set_down_goods(w.state, w.pc, key, qty, here, down, label)
        label = f"{qty} {label}" if qty > 1 else label
    the = "" if label[:1].isdigit() or re.match(r"(?i)(?:a|an|the|some)\s", label) else "the "
    b = Beat("b1", "change", f"the PC {'sets down' if down else 'picks up'} {label} here",
             f"{cap(the + label)} lies here now, where anyone could take it." if down else f"You have {the}{label} again.",
             anchors=[label.split()[-1]])
    return Outcome(it.verb, [e], [b], "b1", second_person(it.text), minutes=1, lane="reflex")


def _stash(w: World, it: Intent) -> Outcome:
    """Store in or take from the PC's stash at home (phase 36): only at home, only what is there."""
    from . import home as HOME
    store_ = it.verb == "store"
    sid = HOME.stash_id(w.state, w.pc)
    here, h = w.ent(w.pc)["loc"], HOME.home(w.state, w.pc)
    at_home = HOME.is_home_here(w.state, w.pc)
    stash_loc = w.state["entities"][sid].get("loc", here if at_home else None) if sid else None   # a stash stands in its room
    # the stash is reached only where it stands (never from another room); things are put away only in the room the
    # PC rents now, and a room they moved out of still gives back what they left there
    ok = sid and stash_loc == here and (at_home or (not store_ and h and h.get("loc") != stash_loc))
    if not ok:
        b = Beat("b1", "refusal", "the PC has no room of their own here; nothing is stored or taken", "You have no room of your own here.")
        return Outcome(it.verb, [], [b], "b1", second_person(it.text), success=False, lane="reflex")
    src, dst = (w.pc, sid) if store_ else (sid, w.pc)
    itype = HOME.item_in_text(w.state, w.pc, it.text, src)
    if not itype:
        b = Beat("b1", "refusal", "that is not there to move; nothing changes", "It isn't there.")
        return Outcome(it.verb, [], [b], "b1", second_person(it.text), success=False, lane="reflex")
    from .intent import goods
    qty = 1 if itype.startswith("ITM-") else max(1, goods(it.text.lower())[1])
    have = w.state["entities"][src].get("inventory", {}).get(itype, 0)
    qty = min(qty, have)
    theirs = w.state["entities"][dst].get("inventory", {}).get(itype)
    label = w.state["entities"][itype]["name"] if itype.startswith("ITM-") else itype.replace("_", " ")
    from . import consistency as CON
    from . import peoples as PEOP                        # a people's frame sets the carrying limit (phase 47)
    if not store_ and not CON.can_carry(w.ent(w.pc).get("inventory", {}), itype, qty,
                                        limit=PEOP.carry_limit(w.state, w.pc, getattr(w, "difficulty", None))):
        b = Beat("b1", "refusal", f"the PC cannot carry {label} as well; it stays in the room", "You cannot carry that as well.")
        return Outcome(it.verb, [], [b], "b1", second_person(it.text), success=False, lane="reflex")
    ev_ = ev("transfer", {**HOME.what(itype), "qty": qty, "from": src, "to": dst, "method": "stash"}, minutes=1,   # not an acquisition
             changes=[(src, f"inventory.{itype}", "inc", have, have - qty), (dst, f"inventory.{itype}", "inc", theirs, (theirs or 0) + qty)],
             participants=[(w.pc, "actor")], summary=f"PC {'stores' if store_ else 'takes out'} {label}", loc=w.ent(w.pc)["loc"],
             visibility="private")
    b = Beat("b1", "change", f"the PC {'puts away' if store_ else 'takes out'} {label} in their room", f"You {'put away' if store_ else 'take out'} {label}.",
             anchors=[label.split()[-1]])
    return Outcome(it.verb, [ev_], [b], "b1", second_person(it.text), minutes=1, lane="reflex")


def _goods_words(text: str) -> str:
    """"how much is a room?" names the room-night the innkeeper sells; speech topics match goods by their listed name."""
    return re.sub(r"\b(?:room|bed)s?\b(?!\s+night)", "room night", text)


def _talk(w: World, it: Intent, reading=None) -> Outcome:
    from . import interpret as IP
    from . import speech as SP
    present = w.present()
    target = w.ent(it.targets[0]) if it.targets else (present[0] if len(present) == 1 and not it.target_text else None)
    if target is None:                                 # a named but unresolved listener is never swapped for the one who is here
        b = Beat("b1", "observe", "nobody here answers; the words hang in the air", "Nobody answers.")
        return Outcome("talk", [], [b], "b1", second_person(it.text) if not it.speech else "", pc_speech=it.speech, lane="reflex")
    tid = target["id"]
    history = w.talk_history(tid) if w.talk_history else []
    from .intent import strip_frame
    words = it.speech or strip_frame(it.text)          # what is meant, with the command frame ("ask the X about") removed
    if reading is None or not reading.acts:            # the words' own reading when the turn did not hand one down
        acc = reading.accepts if reading is not None else None
        reading = IP.read_words(w, words, tid)
        reading.accepts = acc
    plan = SP.plan(w, tid, _goods_words(words), None, w.turn, history, reading=reading)
    name = display_name(target, w.met(tid))
    loc = w.ent(w.pc)["loc"]
    events = []
    from . import who as WHO                          # a whisper is heard by the listener alone (who-recognition, 2026-12-02)
    hush = "private" if WHO.hushed(getattr(w, "typed", None) or it.text) else "local"
    if it.speech:
        pc = w.ent(w.pc)
        names = {pc["name"], pc.get("short") or pc["name"].split()[0]}
        intro = any(re.search(rf"\b(?:i'm|i am|my name is|my name's|call me|name's)\s+{re.escape(n)}\b", it.speech, re.I) for n in names)
        payload = {"speaker": w.pc, "listener": tid, "act": IP.canon_act(reading), "topic": (plan.topic_id or plan.topic)[:80],
                   "text": it.speech[:600]}
        if intro:
            payload["introduce"] = True
        events.append(ev("utterance", payload, minutes=1, participants=[(w.pc, "actor"), (tid, "target")],
                         summary=f"PC speaks to {target['name']}"[:160], loc=loc, visibility=hush))
    elif it.text.strip() and _spoken(words, target):  # unquoted ("ask the innkeeper about rumours"): still the player's turn in the history,
        payload = {"speaker": w.pc, "listener": tid, "act": IP.canon_act(reading), "topic": (plan.topic_id or plan.topic)[:80],
                   "text": _spoken(words, target)[:600]}       # as the words meant, never the command frame (RV5-05)
        events.append(ev("utterance", payload, minutes=1, participants=[(w.pc, "actor"), (tid, "target")],
                         summary=f"PC speaks to {target['name']}"[:160], loc=loc, visibility=hush))
    else:
        events.append(ev("time_pass", {"reason": "conversation"}, minutes=1, participants=[(w.pc, "actor"), (tid, "target")],
                         summary=f"PC speaks with {target['name']}"[:160], loc=loc))
    from . import language as LANG
    lang = LANG.used_with_pc(w.state, w.region, w.seed, tid)          # comprehension (phase 42)
    r = LANG.rank(w.ent(w.pc), lang)
    if r < 3 and not LANG.understands_request(IP.p_act(reading) if it.speech else "statement", r):
        plan.act, plan.say, plan.claims, plan.events, plan.decision, plan.offer = "not_understood", "does not follow the PC's words", [], [], None, None
    told_by_pc = plan.pc_told if plan.act != "not_understood" else []
    if hush == "private":                              # what the PC told in a whisper: the listener alone learns it
        told_by_pc = [dict(e, visibility="private") if e.get("visibility") in ("local", "public") else e for e in told_by_pc]
    events += plan.events + told_by_pc                 # the reply's events; what the PC told (MA-020)
    told = []
    for cid in plan.claims if r >= 2 else []:
        told.append(ev("tell", {"speaker": tid, "listener": w.pc, "claim_id": cid, "stance_asserted": "true"}, minutes=0,
                         participants=[(tid, "actor"), (w.pc, "target")], summary=f"{target['name']} confides something",
                         visibility="private", salience=3, loc=loc))
    if r == 1:                                         # gist: half-sure, and sometimes misheard
        planned = [e["payload"]["id"] for e in plan.events + plan.pc_told if e.get("kind") == "claim"]
        n_new = 1 + max([int(k.split("-")[1]) for k in list(w.state.get("claims", {})) + planned] or [0])
        for cid in plan.claims:
            heard = LANG.misheard(w.state, cid, w.seed, w.ent(w.pc), lang) if cid in w.state.get("claims", {}) else None
            if heard:
                c = w.state["claims"][cid]
                new = f"CLM-{n_new:06d}"
                n_new += 1
                events.append(ev("claim", {"id": new, "statement": heard[:400], "truth": "false", "sensitivity": c["sensitivity"],
                                           "derived_from": cid, "kind": "misheard"} | ({"about": c["about"]} if c.get("about") else {}),
                                 summary="something is misheard", visibility="private"))
                cid = new
            told.append(ev("learn", {"entity": w.pc, "claim_id": cid, "route": "told_by", "confidence": LANG.LG["gist_confidence"]},
                             participants=[(w.pc, "actor")], summary="the PC catches the gist", visibility="private", loc=loc))
    if lang != LANG.COMMON:
        events += LANG.practice_events(w, lang, plan.to_dict())
    anchors = [short_ref(target, w.met(tid)), target.get("pronoun", "")]
    if plan.introduce:
        anchors.append(target.get("short") or target["name"].split()[0])
    beats = [Beat("b1", "npc", f"{name} responds to the PC in one short turn of speech, following the speech plan",
                  plan.plain, anchors=anchors, speaker=tid)]
    beats[0].speech = LANG.filtered(plan.to_dict(), r, lang, LANG.tongue_name(w.region, w.seed, lang), w.seed, w.ent(w.pc))
    if r < 3:
        beats[0].plain = f"{cap(name)} answers in {LANG.tongue_name(w.region, w.seed, lang)}" + (", and you follow the gist." if r == 1 else ".")
    bare = it.speech and it.speech.strip() == it.text.strip()        # unquoted speech with no command verb: the words are the whole turn
    action = "" if it.speech and (bare or not re.sub(r'["“][^"”]*["”]', "", it.text).strip()) else second_person(it.text)
    if action and it.speech and re.search(r'["”]\s*[,;]?\s*(?:then|and)\b', it.text):   # 'I lean in and say, "...," then wait':
        action = second_person(re.split(r'["“]', it.text, maxsplit=1)[0])                # the words follow the act that says them
    return Outcome("talk", events, beats, "b1", action, pc_speech=it.speech, pc_words=None if it.speech else _spoken(words, target)[:600] or None, minutes=1,
                   novelty={"state_changes": 0, "new_facts": len(plan.claims) if r >= 1 else 0},
                   consent=consent(w, reading), told=told)


def consent(w: World, reading) -> list[str]:
    """What the player's own words authorise beyond speech, read from the Interpretation and never from the plan that
    stages the events (AGN7-03): the kinds an explicitly accepted offer may stage, and a `tell` for an assertion."""
    from . import agency as AGN
    from . import interpret as IP
    out = []
    key = IP.offer_kind(w, reading.accepts) if reading is not None else None
    if key:
        out += [k for k in AGN.LG["offer"].get(key, []) if k in ("promise", "transfer", "tell", "move")]
    if IP.tells(reading) or IP.denies(reading):          # the PC's own word, or a report it passes on now (conv3 F3); a denial too
        out.append("tell")
    return out


def _spoken(words: str, target: dict) -> str:
    """What an unquoted talk turn says, without its command frame or the listener's own name ("ask the innkeeper about
    the rumours" -> "What do you know about the rumours?"): the content `intent.strip_frame` recovers (RV5-05)."""
    refs = [r for r in (target.get("name"), target.get("short"), target.get("role")) if r]
    s = words.strip()
    for r in sorted(refs, key=len, reverse=True):
        s = re.sub(rf"^(?:(?:with|to)\s+)?(?:the\s+)?{re.escape(r.lower())}\b[\s,]*", "", s, flags=re.I)
    s = re.sub(r"^(?:with|to)\s+(?:him|her|them)\b\s*", "", s.strip())
    s = re.sub(r"\bi\b", "I", s.strip())
    return s[:1].upper() + s[1:] if s else ""


def standing(w: World, seller: str) -> dict:
    """What `seller`'s own memory of the PC does to the terms of trade (MA-021): {adj, refuse, why, cause}. Read from the
    relationship axes the PC's deeds wrote (a caught theft costs trust, insults leave resentment, gifts and help leave
    affection), each with the event that set it. Broken trust or a grudge charges more, and past the refuse line the
    seller will not deal; goodwill takes a copper off a service. Deterministic and read-side: nothing is stored."""
    from . import relationships as REL
    from .outcomes import OC
    S = OC["standing"]
    ax = REL.axes(w.state, seller, w.pc)
    rel = w.state.get("relationships", {}).get(f"{seller}|{w.pc}") or {}

    def cause(axis):
        seqs = [r[1] for r in (rel.get("reasons") or {}).get(axis, [])]
        return max(seqs) if seqs else None
    if ax["trust"] <= S["refuse_trust"] or ax["resentment"] >= S["refuse_resentment"]:
        why = "trust" if ax["trust"] <= S["refuse_trust"] else "resentment"
        return {"adj": 0, "refuse": True, "why": why, "cause": cause(why)}
    if ax["trust"] <= S["surcharge_trust"] or ax["resentment"] >= S["surcharge_resentment"]:
        why = "trust" if ax["trust"] <= S["surcharge_trust"] else "resentment"
        return {"adj": S["surcharge"], "refuse": False, "why": why, "cause": cause(why)}
    if ax["affection"] >= S["fond_affection"] or ax["trust"] >= S["fond_trust"]:
        why = "affection" if ax["affection"] >= S["fond_affection"] else "trust"
        return {"adj": -S["fond_off"], "refuse": False, "why": why, "cause": cause(why)}
    return {"adj": 0, "refuse": False, "why": "", "cause": None}


def _standing_adj(st: dict, item: str | None) -> int:
    from .world import ECON
    return 0 if st["adj"] < 0 and item in ECON["stock_goods"] else st["adj"]   # stock goods: the regular's price instead


def asking_price(w: World, seller: str, item: str) -> int | None:
    """The price this seller asks the PC for one `item`: the market's price moved by what they remember of the PC, or
    None when they will not deal with the PC at all."""
    from .world import price as _price
    st = standing(w, seller)
    if st["refuse"]:
        return None
    return max(1, _price(w.ent(seller), item) + _standing_adj(st, item))


def standing_terms(w: World, seller: str, d) -> None:
    """An accepted sale or let (psychology.decide) on the terms this seller's memory of the PC sets: the payment's sum
    moved on both sides at once (conserved), the deed that moved it cited, the words naming the price paid; or turned
    down when they will not deal. Applied wherever such a decision is made or re-made, so terms shown are terms kept."""
    if d.choice != "accept" or d.request not in ("sell", "rent"):
        return
    st = standing(w, seller)
    if st["refuse"]:
        d.choice, d.reasons, d.events = "decline", ["grudge"], []
        d.say = "will not deal with the PC after what passed between them"
        return
    adj = _standing_adj(st, d.item)
    pay = next((e for e in d.events if e.get("kind") == "transfer" and e["payload"].get("from") == w.pc
                and e["payload"].get("itype") == "copper"), None)
    if not adj or pay is None:
        return
    price = pay["payload"]["qty"]
    new = max(1, price + adj)
    if new == price:
        return
    if new > (w.ent(w.pc).get("inventory") or {}).get("copper", 0):
        d.choice, d.reasons, d.events = "decline", ["the PC cannot pay"], []
        d.say = f"wants {new} copper from the PC, more than the PC has"
        return
    for c in pay["changes"]:
        c["after"] = (c["before"] or 0) + (new if c["entity"] == seller else -new)
    pay["payload"]["qty"] = new
    pay["summary"] = pay["summary"].replace(f"{price} copper", f"{new} copper")
    from . import effects as FXC
    code = FXC.event_code(w.state, st["cause"]) if st["cause"] is not None else None
    if code:
        pay["causes"] = list(pay.get("causes") or []) + [code]
    d.say = d.say.replace(f"for {price} copper", f"for {new} copper") + (
        ", more than they would ask of someone they trusted" if adj > 0 else ", a little less for someone they like")


def _buy(w: World, it: Intent) -> Outcome:
    """Buying at the asking price: choosing to buy is the player's consent to pay the listed price (phase 14)."""
    from . import psychology as PSY
    from . import speech as SP
    present = w.present()
    target = w.ent(it.targets[0]) if it.targets else None
    if target is None and it.target_text:              # the player named a seller who is not here: never substitute one
        b = Beat("b1", "refusal", f"nobody here answers to \"{it.target_text}\"; nothing is bought", "Nobody here by that description.")
        return Outcome("buy", [], [b], "b1", second_person(it.text), success=False, lane="reflex")
    if target is None and it.itype:
        sellers = [p for p in present if it.itype in PSY.ECON["role_sells"].get(p.get("role"), [])]
        target = sellers[0] if sellers else None
    low = it.text.lower()                              # "I buy the beggar a rope", "a rope for the beggar": the goods come to the PC,
    for p in present:                                  # so the line is never told as a gift it did not make (probe 2026-11-11)
        if target is not None and p["id"] == target["id"]:
            continue
        names = [n.lower() for n in (p.get("name"), p.get("short"), p.get("role")) if n and len(n) > 2]
        if any(re.search(rf"\bfor\s+(?:the\s+)?{re.escape(n)}\b|\b(?:buy|purchase|order)\s+(?:the\s+)?{re.escape(n)}\b", low) for n in names):
            b = Beat("b1", "refusal", "buying for someone else is two deeds: buy it, then give it; nothing is bought yet",
                     "Buying for someone else takes two steps: buy it, then give it. Nothing is bought yet.")
            return Outcome("buy", [], [b], "b1", second_person(it.text), success=False, lane="reflex")
    if target is None or not it.itype:
        b = Beat("b1", "refusal", "nobody here sells that", "Nobody here sells that.")
        return Outcome("buy", [], [b], "b1", second_person(it.text), success=False, lane="reflex")
    name = display_name(target, w.met(target["id"]))
    # A service is bought only for what it does (ECO-05): a meal or an ale is eaten or drunk there and then, one at a
    # time; a room is let by the week (rent), never sold by the night; work on something of the PC's that does not
    # exist (a horseshoe, a repair) is not bought at all. Coin never changes hands for nothing.
    consumed = {"meal": "eats", "ale": "drinks"}.get(it.itype)
    if it.itype in PSY.ECON.get("services", []) and not consumed:
        why = (f"{name} lets rooms by the week and does not sell a night's bed; asking to rent a room is the way to get one"
               if it.itype == "room_night" else f"there is nothing of the PC's here for {name} to {it.itype.replace('_', ' ')}")
        plain = ("Rooms here are let, not sold: ask to rent one." if it.itype == "room_night"
                 else "There is nothing of yours here for that.")
        b = Beat("b1", "refusal", f"{why}; nothing is bought", plain, anchors=[short_ref(target, w.met(target["id"]))])
        return Outcome("buy", [], [b], "b1", second_person(it.text), success=False, lane="reflex")
    d = PSY.decide(w, target["id"], "sell", it.itype, 1 if consumed else it.qty or 1)
    if d.choice == "accept":                           # a price promised the PC, or a regular's price (AG3): cited, then kept
        from . import outcomes as OUTC
        OUTC.price_breaks(w, target["id"], d)
        standing_terms(w, target["id"], d)             # what the seller remembers of the PC (MA-021)
    b = Beat("b1", "npc", f"{name} " + (f"completes the sale: {d.say}" if d.choice == "accept" else f"turns the sale down: {d.say}"),
             cap(name) + (" makes the sale." if d.choice == "accept" else " shakes their head."),
             anchors=[short_ref(target, w.met(target["id"])), target.get("pronoun", "")], speaker=target["id"])
    b.speech = {"speaker": target["id"], "act": "decide", "say": d.say, "max_words": 16,
                "slots": {"for": "decide", "decision": d.to_dict()}}   # code-only: the realiser says the reason (sold out)
    if consumed and d.choice == "accept":
        for e_ in d.events:                            # the log's row says what was paid for: "eat the meal" later is this meal
            if e_["kind"] == "transfer" and (e_.get("payload") or {}).get("for") == it.itype:
                e_["summary"] = f"{e_['summary']} for {it.itype}"
        what = "a meal" if it.itype == "meal" else "an ale"
        b.fact += f"; the PC {consumed} {what} there and then" + ("; it is served one at a time" if (it.qty or 1) > 1 else "")
        b.plain = f"{cap(name)} serves you {what}, and you {consumed[:-1]} it there."
    action = second_person(it.text)
    if consumed and (it.qty or 1) > 1:                 # never a silent reduction: the echo says what was bought (2026-11)
        action = f"You buy {'a meal' if it.itype == 'meal' else 'an ale'}: meals and drinks are served one at a time." if d.choice == "accept" \
            else "Meals and drinks are served one at a time."
    return Outcome("buy", d.events, [b], "b1", action, minutes=2, success=d.choice == "accept",
                   novelty={"state_changes": len(d.events)})


_THINGS = {"stall", "stand", "shop", "counter", "table", "cart", "market", "till", "crate", "barrel", "shelf", "tray", "basket", "pocket",
           "pouch", "purse", "bag", "door", "window", "house", "inn", "tavern", "place", "room", "bar", "desk", "chest", "box", "wall", "roof"}


def _explicit_target(w: World, text: str) -> list[str]:
    """The person-like phrase a needs-target attempt names ("from the king", "with Brannoc") when nobody present answers to it.
    A stall, a counter or a pocket is a thing, not a person, so it never counts. Only used when no target was matched."""
    m = re.search(r"\bfrom\s+(?:the\s+|that\s+|this\s+|a\s+|an\s+)?([A-Za-z][\w' -]*?)\s*(?:[.,!?;]|\bto\b|\band\b|$)", text, re.I) or \
        re.search(r"\b(?:with|at|on)\s+(?:the|that|this)\s+([A-Za-z][\w' -]*?)\s*(?:[.,!?;]|\bto\b|\band\b|$)", text, re.I)
    if not m:
        return []
    phrase = m.group(1).strip()
    words = set(phrase.lower().split())
    if not words or words & _THINGS or words <= {"him", "her", "them", "it", "me", "myself", "here", "there"}:
        return []
    here = w.here()
    if words & set(re.findall(r"[a-z]+", (here.get("name", "") + " " + " ".join(here.get("tags", []))).lower())):
        return []
    return [phrase]


def attempt_target(w: World, text: str, targets=None) -> dict | None:
    """Who an attempt is aimed at among the people here: one named (name, short name or role), the person the object's head
    noun already chose ("slap the innkeeper's apprentice"), else for him/her/them the person last in focus (phase 10).
    The one rule the attempt and the question before it (theft.risk_note) share."""
    low = text.lower()
    present = w.present()
    target = None
    for p in present:
        names = {p["name"].lower(), (p.get("short") or "").lower(), (p.get("role") or "").lower()}
        if any(n and re.search(rf"\b{re.escape(n)}\b", low) for n in names):
            target = p
            break
    if targets:
        pick = next((p for p in present if p["id"] == targets[0]), None)
        if pick is not None:
            target = pick
    pro = re.search(r"\b(him|her|them)\b", low)
    if target is None and pro:
        focus = getattr(w, "focus", None) or {}
        fid = focus.get(pro.group(1)) or focus.get("them")
        target = next((p for p in present if p["id"] == fid), None)
    return target


def _attempt(w: World, it: Intent, provider=None) -> Outcome:
    """Open-ended attempts go to the referee (phase 3): grammar proposal or referee model, hidden roll, validated effects."""
    from . import referee as RF
    low = it.text.lower()
    present = w.present()
    target = attempt_target(w, it.text, getattr(it, "targets", None))
    pro = re.search(r"\b(him|her|them)\b", low)
    named = getattr(it, "family", None)
    natural = getattr(it, "form", "") == "natural" and not named   # D8: an open attempt; a family word elsewhere in the line is no family
    fam = next((f for f, _rx in RF.FAMILIES if f["name"] == named), None) if named else (None if natural else RF.family(it.text))
    if target is None and fam and fam.get("needs_target") and len(present) == 1:
        named = {(n or "").lower() for e in w.state["entities"].values() if e.get("type") == "npc"
                 for n in (e.get("name"), e.get("short"), e.get("role"))}
        absent = [n for n in named if n and re.search(rf"\b{re.escape(n)}\b", low)]
        if not absent and not pro:                     # an explicit target nobody here answers to ("from the king"): never substitute
            absent = _explicit_target(w, it.text)
        if absent:                                     # the player named someone who is not here: never substitute whoever is
            b = Beat("b1", "refusal", f"nobody here answers to \"{absent[0]}\"; nothing happens", "Nobody here by that description.")
            return Outcome("attempt", [], [b], "b1", second_person(it.text), success=False, lane="reflex")
        target = present[0]
    res, responses = RF.resolve_attempt(w, it.text, target, provider, named, open_attempt=natural, line=getattr(it, "line", ""))
    if res.needs_confirm:                              # nothing is rolled or staged until the player says yes
        b = Beat("b1", "observe", "the attempt waits for the player's confirmation", "")
        return Outcome("attempt", [], [b], "b1", second_person(it.text), pc_speech=it.speech, lane="reflex",
                       responses=responses, confirm_proposal=res.proposal)
    from . import interpret as _IP
    if _IP.names_no_product(it.text):
        res.events = [e for e in res.events if e.get("kind") not in ("make", "discover", "create_entity")]    # no product named: nothing is made or found
    efx_free = getattr(it, "effect_free", False) and any(e.get("kind") == "roll" for e in res.events)
    if not efx_free and any(e.get("kind") == "roll" for e in res.events) and not _IP.effects_grounded(w, it.text, (res.proposal or {}).get("family")):
        efx_free = True                                 # the one choke point: nothing is made or found without an explicit, grounded object
    if efx_free:                                        # phase 62: an object the scene does not hold: the roll and its time, no effect
        res.events = [e for e in res.events if e.get("kind") in ("roll", "time_pass", "attempt")]
        res.beats = [Beat("b1", "observe", "the attempt is made; nothing that lasts comes of it", "The attempt is made, but nothing that lasts comes of it.")]
    lane = "deliberate" if res.source == "model" else "express"
    out = Outcome("attempt", res.events, res.beats, res.beats[-1].id, second_person(it.text), pc_speech=it.speech, lane=lane,
                  tension=res.tension, success=res.band != "failure", minutes=0,
                  novelty={"state_changes": sum(1 for e in res.events if e.get("changes")), "check_resolved": 1 if res.band else 0},
                  unresolved=res.source == "fallback")
    struck = any(e.get("kind") == "damage" and (e.get("payload") or {}).get("entity") == w.pc for e in res.events)
    out.involuntary = ["fall", "slip", "struck", "hurt", "bruised", "knocked"] if struck and not efx_free else []   # a blow, not a failed plea (RV5-01)
    if not res.events and res.proposal.get("feasible") is False and res.beats and res.beats[0].kind == "refusal":
        out.pc_action = ""                              # a refused open attempt: the text never claims the deed ("You carry a grudge. It cannot be done here.")
    elif out.pc_action and (efx_free or (res.band == "failure" and res.proposal.get("family") not in DONE_ON_FAILURE)):
        out.pc_action = attempted(out.pc_action)        # a failed or effect-free attempt is shown as tried, never as done (narration phase 1)
    out.referee = {"source": res.source, "band": res.band, "dice": res.dice, "total": res.total, "dropped": res.dropped,
                   "family": res.proposal.get("family"), "skill": res.proposal.get("skill"), "target": res.proposal.get("target")}
    from . import outcomes as OUTC                     # what the band changes in canon, through the effect core (AG3)
    if not efx_free:
        OUTC.route(w, it, res, out)
    if res.band:                                       # doing is how the PC grows (phase 23)
        from . import progression as PROG
        pc = w.ent(w.pc)
        stakes = any(e.get("kind") not in ("roll", "time_pass", "attempt", "progress") for e in res.events)   # an attempt that changed nothing taught nothing
        from . import peoples as PEOP                    # a people that learns quickly rests less between gains (phase 47)
        gain = PROG.practice_gain(pc, res.proposal.get("skill"), res.band, res.proposal.get("difficulty", "standard"), w.now, stakes,
                                  cooldown=PEOP.cooldown_factor(w.state, w.pc, getattr(w, "difficulty", None)))
        if gain:
            out.events = list(out.events) + [PROG.event(pc, res.proposal["skill"], gain, "practice", w.now)]
    if out.pc_action and res.proposal.get("family") not in DONE_ON_FAILURE and not _ATTEMPT_DONE.search(out.pc_action) and \
            not any(e.get("kind") not in NO_DEED_KINDS for e in out.events):
        out.pc_action = attempted(out.pc_action)        # corrective stage 3: an attempt whose committed events change nothing (a roll, its time, a lesson)
    out.responses = responses                           # is shown as tried, whatever the band: the line never claims a deed canon does not hold
    return out


# Events that are no deed of the PC's on the world: the roll and its time, the bare attempt record, progress and practice. An open attempt
# whose outcome holds only these changed nothing, so its own line is framed as tried ("You slip Sistot 3 copper." -> "You try to ...").
NO_DEED_KINDS = frozenset(("roll", "time_pass", "attempt", "progress", "practice"))
_ATTEMPT_DONE = re.compile(r"^You\s+(?:look|listen|wait|watch|stand|sit|think|consider|ponder|smile|nod|shrug|sigh|laugh|grin|frown|wave|bow|"
                           r"glance|stare|gaze|breathe|rest|pause|linger|stay|remain)\b", re.I)    # a deed that is done in the trying itself
