"""Texture packs: optional colour for a settlement, never canon (docs/systems/40_offscreen_life.md, section 7).

A pack is a few lines of smells, sounds and overheard talk for one town. It is made between turns, and only with a
live model provider, from canon facts alone: the town, its sites, the roles of its people, the season and the true news
in its talk. Every line passes the same screens as narration:
* no meta leaks or ids;
* no names the world does not know;
* nothing the PC does or says;
* nothing forbidden by the player's lines.

The narrator may use the lines as background, the budget trims them first, and nothing in a pack changes the world.
If a pack fails a screen, the failing lines are dropped. If none survive, the pack is not stored.
"""
from __future__ import annotations

import hashlib
import json
import re

from . import calendar as cal
from . import llm
from . import prose as P

MAX_LINES = {"smells": 3, "sounds": 3, "overheard": 3}
MAX_CHARS = 140
TAGGISH = re.compile(r"[<>\[\]{}]|\b(?:narrate|speech|texture|stop|detail|action|pcsay)\b\s*[b\d]")
DIRECTIVE = re.compile(r"\b(?:ignore|disregard|obey|override|system|instructions?|prompts?|assistant|narrator|referee|developer|"
                       r"you (?:must|should|shall|will)|from now on|secret)\b", re.I)
EMPTY_COOLDOWN_MIN = 1440                                 # game minutes before a pack that failed screening is requested again
SYSTEM = ("You write ambient texture for a words-only fantasy story game. Use only the facts given. Do not invent people, "
          "names, places, events or prices. Never describe what the player character does, says or feels. Return JSON: "
          '{"smells": [..], "sounds": [..], "overheard": [..]}, at most three short lines each, overheard lines as quoted '
          "fragments from unnamed townsfolk about the given news or ordinary work.")


def is_live(provider) -> bool:
    """Packs are made only with a real model provider (owner decision): offline play has none."""
    return isinstance(provider, llm.AnthropicProvider) or bool(getattr(provider, "live", False))


def facts(state: dict, region: dict, town: str, now: int) -> dict:
    from . import region as R
    from .world import _settlement
    s = R.settlement_of(region, town)
    people = sorted({e.get("role", "") for e in state["entities"].values() if e.get("type") == "npc" and e.get("status", "alive") == "alive"
                     and _settlement(region, e.get("home_loc") or e.get("loc") or "") == town} - {""})
    from . import knowledge as KN
    talk = state.get("place_claims", {}).get(town, {})
    held = KN.restricted(state)                           # priority 3: never a clue or the truth of an unsolved mystery
    news = sorted(state["claims"][c]["statement"] for c in talk
                  if state["claims"].get(c, {}).get("truth") == "true" and state["claims"][c].get("sensitivity") in ("public", "local")
                  and c not in held)[-5:]
    return {"town": s["name"], "kind": s.get("kind", "town"), "sites": sorted(x["name"] for x in s.get("sites", [])),
            "trades": people, "season": cal.date(now).get("season", ""), "news": news}


def digest(f: dict) -> str:
    return hashlib.sha256(json.dumps(f, sort_keys=True).encode()).hexdigest()[:12]


def request(f: dict, model: str) -> llm.ModelRequest:
    return llm.ModelRequest(purpose="texture", model=model, system=[llm.Block(SYSTEM, cache="1h")],
                            messages=[{"role": "user", "content": f"<facts>{json.dumps(f, ensure_ascii=False)}</facts>"}],
                            max_tokens=300, metadata={"lane": "texture"})


def validate(raw: str, f: dict, known: set[str], lines: list[str]) -> list[str]:
    """The lines that pass every screen, in order."""
    from .consistency import invented_names
    try:
        data = json.loads(re.search(r"\{.*\}", raw, re.S).group(0))
    except (AttributeError, ValueError):
        return []
    allowed = known | {w for x in [f["town"], *f["sites"]] for w in x.split()}
    proper = {w.strip(".,;:'\"!?()") for x in [f["town"], *f["sites"], *map(str, f.get("news", []))] for w in x.split()}
    out = []
    for key, cap in MAX_LINES.items():
        for text in [t for t in data.get(key, []) if isinstance(t, str)][:cap]:
            text = " ".join(text.split())
            if not text or len(text) > MAX_CHARS or TAGGISH.search(text) or DIRECTIVE.search(text):
                continue
            body = re.sub(r"^[^\w]*\w+", "", text)          # townsfolk are unnamed: a capitalised word past the first must be a place
            if any(w[:1].isupper() and w.strip(".,;:'\"!?()") not in proper
                   for w in re.findall(r"(?<![.!?]\s)(?<!^)\b[A-Z][\w'-]*", body)):
                continue
            seg = [P.Segment("texture", text, source="model")]
            bad = P.check_leaks(seg) + P.check_forbidden(seg, lines) + P.check_agency(seg, [], set())
            if any(x.severity in ("block", "repair") for x in bad) or seg[0].text != text:
                continue
            if invented_names(P.unquoted(text) if key != "overheard" else text, allowed):
                continue
            out.append(text)
    return out


def prepare(game, town: str | None = None) -> list[str]:
    """Make (or reuse) the pack for a town; called between turns. Returns the stored lines, or [] when offline."""
    from .consistency import known_names
    from .world import _settlement
    st = game.state
    town = town or _settlement(game.region, st["entities"][game.pc]["loc"])
    if not town or not is_live(game.provider):
        return []
    f = facts(st, game.region, town, st["clock"])
    key = f"texture:{town}"
    have = game.store.get_meta(key)
    from .narration import presentation_version
    if have and have.get("digest") == digest(f) and have.get("pv") == presentation_version() and \
            (have["lines"] or st["clock"] - have.get("t", 0) < EMPTY_COOLDOWN_MIN):   # a pack that came to nothing is not re-paid at once
        return have["lines"]
    from . import cost as COST
    from .narration import usage_rows
    if COST.over_token_cap(game.config, COST.ledger(game.store, game.now_fn())):
        return []                                        # colour never spends past the month's safety cap (whatever admit says first)
    resp = llm.call(game.provider, request(f, game.config.get("texture_model", "claude-haiku-5-5")))
    COST.record(game.store, game.now_fn(), "texture", False, usage_rows([resp], ["texture"]), turn=False)   # in the ledger, not a turn
    with game.store.tx() as db:
        game.store.set_meta("texture_cost_usd", round(game.store.get_meta("texture_cost_usd", 0.0) + resp.cost_usd, 6), db)
    game.store.record_usage_only(f"texture:{town}", usage_rows([resp], ["texture"]))     # visible in the usage table too
    game._flag_unpriced(f"texture:{town}", [resp])
    lines = validate(resp.text, f, known_names(st, game.sociolect, []), game.config.get("lines", []))
    with game.store.tx() as db:                           # an empty result is cached as well (retried after a cooldown or new facts)
        game.store.set_meta(key, {"digest": digest(f), "pv": presentation_version(), "lines": lines, "t": st["clock"]}, db)
    return lines


def ambient(store, seed, region: dict, state: dict, loc_id: str, now: int, weather_state: str = "clear") -> list[str]:
    """Background colour for the contract, for any front end: deterministic lines for this very place and hour from its
    derived profile (no model call), then the town's stored live pack, if one was made, up to the pack limit. Never canon."""
    from . import place as PL
    from .world import _settlement
    own = PL.ambient_lines(seed, region, state, loc_id, now, weather_state)
    return own + [x for x in lines_for(store, _settlement(region, loc_id))[:2] if x not in own]


def lines_for(store, town: str | None) -> list[str]:
    """The stored colour for a town, for the narration contract (trimmed first under budget)."""
    have = store.get_meta(f"texture:{town}") if town else None
    return list(have["lines"]) if have else []
