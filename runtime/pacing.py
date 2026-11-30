"""Pacing: rhythm, length, time compression, hook budget and due-time interruptions (docs/systems/04_pacing.md).

Pacing never creates events. It reads the resolved outcome and recent scene metadata and decides how much
attention the turn deserves: how many words, whether time is compressed into a line or a moment lingers,
whether an optional hook may be offered, and where a long wait or journey must stop because something the
player is bound to (a promise falling due) arrives. Its state is derived from scene metadata, so it replays.
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import asdict, dataclass
from pathlib import Path

from . import calendar as cal

ROOT = Path(__file__).resolve().parents[1]
PC_ = json.loads((ROOT / "rules" / "pacing.json").read_text())
NR = json.loads((ROOT / "rules" / "narration.json").read_text())


@dataclass
class Rhythm:
    tension: float              # decayed tension carried into this turn
    since_peak: int             # turns since the last peak scene
    type_run: int               # how many recent scenes share the last scene type
    last_type: str | None
    long_streak: int            # consecutive scenes that ran over target
    attention_debt: int         # open hooks the player has not engaged, plus open items due within a day
    turns_since_hook: int


@dataclass
class PacePlan:
    scene_type: str
    mode: str                   # compress | normal | linger
    word_target: int
    hook_allowed: bool
    breathing: bool
    attention_debt: int
    preference: str
    weight: float = 0.0         # significance of the turn (0-1), from its events

    def to_dict(self) -> dict:
        return asdict(self)


def scene_type(verb: str, family: str | None, far: bool) -> str:
    key = "move_far" if verb == "move" and far else (family or verb)
    return PC_["scene_types"].get(key, PC_["scene_types"].get(verb, "exploration"))


def rhythm(recent: list[dict], open_due: int) -> Rhythm:
    """From scene metadata, oldest first."""
    t, since_peak = 0.0, len(recent)
    for i, m in enumerate(recent):
        t = t * PC_["tension_decay"] + (1 - PC_["tension_decay"]) * m.get("tension", 0.0)
        if m.get("tension", 0.0) >= PC_["peak_tension"]:
            since_peak = len(recent) - 1 - i
    types = [m.get("scene_type") for m in recent[-PC_["rhythm_window"]:] if m.get("scene_type")]
    run = 0
    for x in reversed(types):
        if x != types[-1]:
            break
        run += 1
    streak = 0
    for m in reversed(recent):
        if m.get("word_target") and m.get("words", 0) > m["word_target"] * PC_["long_scene_ratio"]:
            streak += 1
        else:
            break
    ignored, since_hook = 0, len(recent)
    for i, m in enumerate(recent):
        for h in m.get("hooks", []):
            since_hook = len(recent) - 1 - i
            ignored += 0 if h.get("engaged") else 1
    return Rhythm(t, since_peak, run, types[-1] if types else None, streak, ignored + open_due, since_hook)


def word_target(lane: str, novelty: dict, player_words: int, tension: float) -> int:
    cfg, wt = NR["lanes"][lane], NR["word_target"]
    nov = min(1.0, sum(novelty.get(k, 0) * w for k, w in wt["novelty_weights"].items()))
    lo, hi = wt["mirror_clamp"]
    mirror = min(hi, max(lo, player_words / wt["mirror_words"])) if player_words else 1.0
    words = cfg["base_words"] * (0.7 + 0.8 * nov) * mirror * (1.0 - wt["tension_shrink"] * tension)
    return int(min(cfg["ceiling_words"], max(wt["floor_words"], words)))


SG = PC_["significance"]


def significance(events: list[dict], *, verb: str, first_visit: bool = False, place_kind: str = "",
                 acts: list[str] = (), said: list[str] = (), felt: float = 0.0, gap_days: int = 0, stage: str = "") -> float:
    """How much this turn matters, 0-1, read from what canon recorded (PRS-03): the salience and kind of the turn's
    events, the kind of place on a first visit (a ruin over a village), the speech act (a revelation, an
    introduction, comfort received, forgiveness), news of a death in what is said, the strongest feeling the
    speaker holds now (`felt`, 0-100, from affect) and a meeting after a long absence between people who were close
    (`gap_days` since they last spoke, `stage` of the bond; LIT-02, LIT-14). A mundane purchase stays near zero."""
    w = 0.0
    for e in events:
        w = max(w, SG["salience"].get(str(e.get("salience", 0)), 0.0), SG["kinds"].get(e.get("kind", ""), 0.0))
    if first_visit:
        w = max(w, SG["first_visit"].get(place_kind, SG["first_visit"]["default"]))
    for a in acts:
        w = max(w, SG["acts"].get(a, 0.0))
    if any(re.search(rf"\b{re.escape(x)}\b", s.lower()) for s in said for x in SG["death_words"]):
        w = max(w, SG["death_news"])
    fe = SG["felt"]
    if felt >= fe["at"]:
        w = max(w, fe["base"] + fe["span"] * min(1.0, (felt - fe["at"]) / max(1, fe["full_at"] - fe["at"])))
    ab = SG["absence"]
    if gap_days >= ab["days"] and stage in ab["stages"]:
        w = max(w, ab["base"] + ab["span"] * min(1.0, math.log(gap_days / ab["days"]) / math.log(ab["full_days"] / ab["days"])))
    if verb in SG["mundane_verbs"] and not first_visit:
        w = min(w, SG["mundane_cap"])
    return round(min(1.0, w), 2)


def plan(*, lane: str, verb: str, family: str | None, far: bool, minutes: int, novelty: dict, tension: float,
         player_words: int, recent: list[dict], open_due: int, preference: str | None, weight: float | None = None,
         acts: list[str] = ()) -> PacePlan:
    """`weight` is the turn's significance (see significance()); a caller without one gets the older reading, where
    any first visit or new fact lingers. `acts` are the turn's speech acts: a conversation's length follows what the
    speaker does (an acknowledgement is shorter than an answer, news longer), not a fixed share of base (LIT-02)."""
    pref = preference if preference in PC_["preferences"] else PC_["default_preference"]
    cfg = PC_["preferences"][pref]
    r = rhythm(recent, open_due)
    st = scene_type(verb, family, far)
    lw = PC_["linger_when"]
    breathing = r.since_peak < PC_["breathing_turns_after_peak"] and tension < PC_["peak_tension"]
    if weight is None:
        weighty = novelty.get("new_facts", 0) >= lw["new_facts_at_least"] or (lw["first_visit"] and novelty.get("first_visit"))
        weight = 0.0
    else:
        weighty = weight >= SG["linger_at"]                # significance, not any new fact (ARC-20)
    if minutes >= PC_["compress_minutes"] and tension < lw["tension_at_least"] and not novelty.get("first_visit"):
        mode = "compress"
    elif tension >= lw["tension_at_least"] or weighty:
        mode = "linger"
    elif breathing and r.since_peak < len(recent):        # only after a real peak, not at the start of play
        mode = "aftermath"                               # the turns after a peak: quieter, room for what happened
    else:
        mode = "normal"
    effective_tension = max(tension, r.tension * 0.5)
    if verb == "move":
        player_words = 0                                  # an arrival is sized by the place, not by how much was typed
    lift = 1.0 + SG["lift"] * weight
    acted = [PC_["act_words"][a] for a in acts if a in PC_["act_words"]]
    words = word_target(lane, novelty, player_words, effective_tension) * cfg["word_scale"] * lift * (max(acted) if acted else 1.0)
    if mode == "compress":
        words = min(words, PC_["compress_words"])
    elif mode == "linger":
        words *= PC_["linger_scale"]
    elif mode == "normal" and r.type_run >= PC_["monotony_run"] and st in PC_["routine_types"] and st == r.last_type:
        words *= PC_["routine_shrink"]                   # routine compresses: the fifth quiet look is shorter
    if r.long_streak >= PC_["long_scene_streak"]:
        words *= PC_["streak_shrink"]
    words = int(min(NR["lanes"][lane]["ceiling_words"] * (PC_["linger_scale"] if mode == "linger" else 1.0) * lift,
                    max(NR["word_target"]["floor_words"], words)))
    hook_allowed = (lane != "reflex" and tension < PC_["peak_tension"] and not breathing
                    and r.turns_since_hook >= cfg["min_turns_between_hooks"] and r.attention_debt < cfg["max_attention_debt"])
    return PacePlan(st, mode, words, hook_allowed, breathing, r.attention_debt, pref, weight)


def due_interrupt(state: dict, pc: str, t0: int, t1: int) -> dict | None:
    """The first open item involving the PC that falls due inside (t0, t1]: waits and journeys stop there."""
    due = [i for i in state["open_items"].values()
           if i["status"] == "open" and i.get("due_t") is not None and pc in (i.get("holder"), i.get("counterparty"))
           and t0 < i["due_t"] <= t1]
    return min(due, key=lambda i: (i["due_t"], i["id"])) if due else None


def open_due_count(state: dict, pc: str, now: int) -> int:
    return sum(1 for i in state["open_items"].values()
               if i["status"] == "open" and i.get("due_t") is not None and pc in (i.get("holder"), i.get("counterparty"))
               and now <= i["due_t"] <= now + cal.MIN_PER_DAY)


MODE_NOTE = {"compress": "time passes quickly: summarize the stretch in one or two sentences, no scene-setting",
             "normal": "",
             "linger": "this moment matters: allow detail, a pause, the sense requested",
             "aftermath": "just after something hard: slower and quieter, room for its aftermath, nothing new pressed on you"}
