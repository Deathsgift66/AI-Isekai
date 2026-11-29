"""Realistic theft (owner direction 2026-11-21; rules/theft.json). A lift is bounded by what its victim carries today, never
by a daily allowance on the thief: the take depends on who you pick. Who carries what comes from their station (a beggar,
a labourer, a trader, gentry), drawn once per person per day from the campaign seed and never more than they own, less
what was already lifted from them that day (read from the log through `World.lifts`). The difficulty of the lift is the
station's, one step harder while the person is on guard after a lift or a caught hand. The difficulty the player chose at
the start (`World.level`, rules/difficulty.json) shapes all of it through `profile`: how easy lifts are, how full purses
run, how long a victim stays on guard, and whether a caught hand reaches the watch. Before a confirmed attempt the player
is told all of it in plain words (`risk_note`).

Pure reads of canon and the seed: no state is written here, and nothing here is replayed."""
from __future__ import annotations

import json
import random
from pathlib import Path

TH = json.loads((Path(__file__).resolve().parents[1] / "rules" / "theft.json").read_text())
DAY = 1440


def profile(w) -> dict:
    """The theft rules of the difficulty the player chose (rules/theft.json `by_difficulty`)."""
    lvl = getattr(w, "level", None)
    return TH["by_difficulty"].get(lvl or "unset", TH["by_difficulty"]["unset"])


def station(npc: dict) -> str:
    return TH["roles"].get(npc.get("role") or "", TH["default_station"])


def _day_start(now: int) -> int:
    return now // DAY * DAY


def lifted_today(w, npc_id: str) -> int:
    """Copper already lifted from this person today (the log, through `World.lifts`; 0 with no log)."""
    fn = getattr(w, "lifts", None)
    return int(fn(npc_id, _day_start(w.now))) if fn else 0


def carried(w, npc: dict) -> int:
    """The copper this person has on them right now."""
    lo, hi = TH["stations"][station(npc)]["purse"]
    hi = min(TH["most_carried"], max(lo, round(hi * profile(w)["purse_scale"])))
    purse = random.Random(f"{w.seed}:purse:{npc['id']}:{w.now // DAY}").randint(lo, hi)
    own = (npc.get("inventory") or {}).get("copper", 0) or 0
    return max(0, min(own, purse - lifted_today(w, npc["id"])))


def _lifted_since(w, npc_id: str, since: int) -> int:
    fn = getattr(w, "lifts", None)
    return int(fn(npc_id, since)) if fn else 0


def caught_since(w, npc_id: str, since: int) -> bool:
    """A thief was caught at this person's purse since then (the incident claim a caught lift writes)."""
    return any(c.get("kind") == "incident" and c.get("deed") == "robbed" and (c.get("ids") or {}).get("target") == npc_id
               and (c.get("origin") or {}).get("t", -1) >= since for c in (w.state.get("claims") or {}).values())


def wary(w, npc: dict) -> bool:
    """On guard: robbed or caught a thief within the difficulty's `wary_days` (today counts as the first)."""
    days = profile(w)["wary_days"]
    if days <= 0:
        return False
    since = _day_start(w.now) - (days - 1) * DAY
    return _lifted_since(w, npc["id"], since) > 0 or caught_since(w, npc["id"], since)


def guards(w, npc: dict) -> list[dict]:
    """Those here paid to guard this person (a merchant's bodyguards, a noble's house guards: `guards` names their charge)."""
    return [p for p in w.present() if p.get("guards") == npc["id"] and p.get("status", "alive") == "alive"]


def _lvl(w) -> str:
    lvl = getattr(w, "level", None)
    return lvl if lvl in TH["by_difficulty"] and not lvl.startswith("_") else "unset"


def guard_hurt(w, npc: dict) -> int:
    """What a guard's grip costs a thief caught at this person's purse at this difficulty (0: shoved off, unhurt)."""
    return TH["guarded"]["hurt"][_lvl(w)] if guards(w, npc) else 0


def _town(w, loc: str | None) -> str | None:
    from . import region as R
    try:
        return R.settlement_of(w.region, loc)["id"] if loc else None
    except (KeyError, TypeError):
        return None


def heat(w, loc: str | None = None) -> float:
    """How much recent theft has put the town of `loc` (default: where the PC is) on its guard: each caught hand and each
    unnoticed lift there, fading linearly over the difficulty's `heat_days` (rules/theft.json `heat`). Read from canon (the
    incident claims a caught hand writes) and the log (`World.thefts`); 0 with neither."""
    days = profile(w).get("heat_days", 0)
    town = _town(w, loc or w.ent(w.pc).get("loc"))
    if days <= 0 or town is None:
        return 0.0
    H, span = TH["heat"], days * DAY
    since = w.now - span

    def fade(t):
        return max(0.0, 1 - (w.now - t) / span)
    total = 0.0
    for c in (w.state.get("claims") or {}).values():
        o = c.get("origin") or {}
        if c.get("kind") == "incident" and c.get("deed") == "robbed" and o.get("t", -1) > since and _town(w, o.get("place")) == town:
            total += H["caught"] * fade(o["t"])
    fn = getattr(w, "thefts", None)
    for t, place in (fn(since) if fn else []):
        if _town(w, place) == town:
            total += H["lifted"] * fade(t)
    return total


def heat_steps(w, loc: str | None = None) -> int:
    return min(TH["heat"]["max_steps"], int(heat(w, loc) // TH["heat"]["per_step"]))


def difficulty(w, npc: dict) -> str:
    steps = TH["steps"]
    i = steps.index(TH["stations"][station(npc)]["difficulty"]) + profile(w)["step"] + (1 if wary(w, npc) else 0) \
        + (TH["guarded"]["step"] if guards(w, npc) else 0) + heat_steps(w)
    return steps[max(0, min(len(steps) - 1, i))]


def risk_note(w, npc: dict, who: str) -> str:
    """What the player is told before they commit: who this is, what they are likely to carry, how hard it is."""
    st, G = TH["stations"][station(npc)], TH["guarded"]
    gs = guards(w, npc)
    tell = st["tell"] + (G["tell"].format(n=G["one"] if len(gs) == 1 else G["many"].format(k=len(gs))) if gs else "")
    return TH["risk"].format(who=who[:1].upper() + who[1:], tell=tell, wary=TH["wary_tell"] if wary(w, npc) else "",
                             heat=TH["heat"]["tell"] + " " if heat_steps(w) else "",
                             level=TH["levels"][difficulty(w, npc)], caught=G["caught"][_lvl(w)] if gs else profile(w)["caught"])
