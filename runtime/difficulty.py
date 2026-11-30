"""The three ways to play (rules/difficulty.json): easy, moderate, realism. One setting per campaign, chosen at the start.

The level is campaign meta (`difficulty`); a campaign with none plays as before (`unset`). Callers ask `flags(game)` and
read one of four switches. Nothing here writes canon: a flag decides only whether a system generates events at all.

  survival    hunger and thirst, fatigue, hardship on the road (realism only)
  prejudice   others treat the PC by their people: first impressions, law burdens, regard (moderate, realism)
  weaknesses  a people's burdens apply (moderate, realism); features always apply
  power_cap   strong gifts keep their stated limits (moderate, realism); easy allows `easy_daily_uses` a day
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DF = json.loads((ROOT / "rules" / "difficulty.json").read_text())
LEVELS = tuple(DF["levels"])


def parse(text) -> str | None:
    """The level a player's word names ("hard", "2", "Realism"), or None."""
    t = str(text or "").strip().lower()
    return next((lvl for lvl, words in DF["aliases"].items() if t in words), None)


def level(game) -> str | None:
    """The campaign's recorded level, or None for a campaign made without one."""
    try:
        lvl = game.store.get_meta("difficulty")
    except Exception:                                     # a store without the key, or a bare state in a test
        lvl = None
    return lvl if lvl in LEVELS else None


def flags_for(lvl: str | None) -> dict:
    return dict(DF["levels"][lvl]["flags"] if lvl in LEVELS else DF["unset"])


def flags(game) -> dict:
    return flags_for(level(game))


def on(game, flag: str) -> bool:
    return bool(flags(game).get(flag))


def daily_uses(game, stated: int = 1) -> int:
    """How often a once-a-day gift may be used: as stated where power is capped, more on easy."""
    return stated if on(game, "power_cap") else max(stated, DF["easy_daily_uses"])


def describe() -> list[tuple[str, str, str]]:
    """(id, name, what it says) for the opening question, in order."""
    return [(k, v["name"], v["says"]) for k, v in DF["levels"].items()]


def set_level(game, lvl: str, db=None) -> None:
    """Record the level (at creation, or later by the player's own command)."""
    if lvl not in LEVELS:
        raise ValueError(lvl)
    if db is None:
        with game.store.tx() as db_:
            game.store.set_meta("difficulty", lvl, db_)
    else:
        game.store.set_meta("difficulty", lvl, db)
