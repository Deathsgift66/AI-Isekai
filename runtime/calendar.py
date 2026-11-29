"""Game-time formatting and weather (Implementation Spec sections 0 and 14, ticket 1.4).

`t` is integer game minutes since the campaign epoch (day 0, 00:00). All functions are pure
functions of `t` (or `(seed, day)`) and `rules/calendar.json`; the model never computes dates.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

CAL = json.loads((Path(__file__).resolve().parents[1] / "rules" / "calendar.json").read_text())
MIN_PER_DAY = CAL["minutes_per_hour"] * CAL["hours_per_day"]
DAYS_PER_YEAR = sum(m["days"] for m in CAL["months"])


def day(t: int) -> int:
    if t < 0:
        raise ValueError("t before epoch")
    return t // MIN_PER_DAY


def date(t: int) -> dict:
    d = day(t)
    year, doy = divmod(d, DAYS_PER_YEAR)
    for i, m in enumerate(CAL["months"]):
        if doy < m["days"]:
            break
        doy -= m["days"]
    mod = t % MIN_PER_DAY
    part = [name for start, name in CAL["day_parts"] if mod >= start][-1]
    hh, mm = divmod(mod, CAL["minutes_per_hour"])
    return {"day": d, "year": CAL["epoch_year"] + year, "month": i, "month_name": m["name"], "dom": doy + 1,
            "weekday": CAL["weekdays"][d % len(CAL["weekdays"])], "season": m["season"],
            "part": part, "hh": hh, "mm": mm}


def fmt(t: int) -> str:
    """Prose form, e.g. 'Midweek, 3 Reaping 412, morning (09:05)'."""
    x = date(t)
    return f"{x['weekday']}, {x['dom']} {x['month_name']} {x['year']}, {x['part']} ({x['hh']:02d}:{x['mm']:02d})"


def fmt_stub(t: int) -> str:
    """Packet stub form: campaign day, e.g. 'd212'."""
    return f"d{day(t)}"


def season(d: int) -> str:
    return date(d * MIN_PER_DAY)["season"]


def moon(d: int) -> dict:
    """The moon on day `d` (phase 47): a pure function of the day and rules/calendar.json `moon`. `full` is true on the
    full_nights nights of the full moon; `rise` is the minute of the day it rises."""
    m = CAL["moon"]
    age = (d + m["offset"]) % m["cycle_days"]
    phase = [name for start, name in m["phases"] if age >= start][-1]
    full = m["full_from"] <= age < m["full_from"] + m["full_nights"]
    return {"day": d, "age": age, "phase": "full" if full else phase, "full": full, "rise": m["rise_minute"]}


def next_full(d: int) -> int:
    """The first day on or after `d` with a full moon."""
    for k in range(CAL["moon"]["cycle_days"] + 1):
        if moon(d + k)["full"]:
            return d + k
    raise ValueError("no full moon in a cycle")


def _h(*parts) -> int:
    return int.from_bytes(hashlib.sha256(":".join(map(str, parts)).encode()).digest()[:8], "big")


def weather(seed: str | int, d: int) -> dict:
    """Pure function of (seed, day). The sky holds for a spell of `spell_days`, so weather is
    continuous across scenes; temperature varies a little each day around the season norm."""
    w = CAL["weather"]
    s = season(d)
    table = w["seasons"][s]
    spell = d // w["spell_days"]
    total = sum(weight for _, weight in table["states"])
    pick = _h(seed, "spell", spell, s) % total
    for state, weight in table["states"]:
        if pick < weight:
            break
        pick -= weight
    temp = table["temp_c"] + (_h(seed, "temp", d) % 7) - 3
    return {"day": d, "season": s, "state": state, "temp_c": temp, "spell": spell}
