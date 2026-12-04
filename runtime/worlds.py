"""Starting worlds: a few ready-made kinds of story, and the player's own, built into a seeding brief (runtime/seed.py).

A preset sets the story's kind (title, tone, genre, culture, world rules and limits); the town itself, its people and its
map always come from the seed, so no preset promises a landscape the generator might not make. Every field can be
overridden by the player's own words, and the character is the player's (or a nameless traveller's when they give none).

    python3 -m runtime.play --new mystery --db story.db        # a preset by name
    python3 -m runtime.play --new my_brief.yaml --db story.db  # a brief file, as before
"""
from __future__ import annotations

import copy
from pathlib import Path

from . import character as CHAR, seed as S

GENERIC_ANCHORS = {"left_behind": "a whole life on Earth", "regret": "things I never got to say", "want": "to find my footing here"}
GENERIC_PROTAGONIST = {"name": "Traveller", "pronoun": "they",
                       "background": "Woke in a strange world with no memory of arriving and its language already in their mouth."}
_COMMON = {"lines": ["harm to children"], "themes_out": ["torture", "sexual violence"], "veils": ["sex", "graphic injury"]}

PRESETS: dict[str, dict] = {
    "mystery": {"summary": "a quiet town with a secret worth uncovering (the example story)",
                "file": Path(__file__).resolve().parent / "tests" / "fixtures" / "brief_example.yaml"},
    "adventure": {"summary": "bold deeds, rough roads and people who need a hand",
                  "title": "Far From Home", "tone": "adventurous, warm, dangers real but surmountable; humour allowed",
                  "genre": "fantasy adventure", "culture": "dorn", "themes_in": ["courage", "loyalty", "found family"],
                  "world_rules": ["Work for hire is posted at the inn and the gate.",
                                  "Roads outside town are watched by day and risky by night."]},
    "cozy": {"summary": "slow, gentle life: a trade, neighbours, small kindnesses",
             "title": "A Quiet Life", "tone": "cozy, gentle, low stakes; small joys and small troubles; no grimdark",
             "genre": "slice of life", "culture": "vael", "themes_in": ["belonging", "craft", "small kindnesses"],
             "world_rules": ["Neighbours notice who helps and who does not, and remember it."],
             "lines": ["harm to children", "graphic violence"]},
    "intrigue": {"summary": "guilds, debts and favours; every friendship has a price",
                 "title": "Debts and Favours", "tone": "tense, clever, grounded; words cut deeper than knives",
                 "genre": "political intrigue", "culture": "sahir", "themes_in": ["ambition", "debt", "trust"],
                 "world_rules": ["Every guild keeps a ledger of favours owed.",
                                 "Secrets are currency; selling one makes an enemy."]},
    "survival": {"summary": "hunger, cold and coin matter; realism difficulty",
                 "title": "Hard Ground", "tone": "harsh, grounded, quietly hopeful; violence has weight",
                 "genre": "survival", "culture": "harrow", "difficulty": "realism",
                 "themes_in": ["endurance", "what people owe each other"],
                 "world_rules": ["Food, warmth and rest are never free here."]},
}

SETTING_KEYS = ("title", "tone", "genre", "culture", "world_rules", "themes_in", "lines", "veils", "difficulty")
CHARACTER_KEYS = ("name", "pronoun", "people", "background", "description")
ANCHOR_KEYS = ("want", "left_behind", "regret")


def describe() -> str:
    return "\n".join(f"  {k}: {v['summary']}" for k, v in PRESETS.items())


def _items(v) -> list[str]:
    if isinstance(v, str):
        return [x.strip() for x in v.replace(";", "\n").splitlines() if x.strip()]
    return [str(x).strip() for x in (v or []) if str(x).strip()]


def build(world: str | None = None, **given) -> dict:
    """A brief from a preset (default: mystery) or a brief file, with the player's setting, character and anchors on top.
    Empty values are ignored. Raises ValueError for an unknown preset or file."""
    given = {k: v for k, v in given.items() if v not in (None, "", [])}
    key = (world or "mystery").strip()
    if key.lower() in PRESETS:
        p = PRESETS[key.lower()]
        brief = S.load_brief(p["file"]) if "file" in p else \
            {**copy.deepcopy(_COMMON), **{k: copy.deepcopy(v) for k, v in p.items() if k != "summary"}}
    elif Path(key).is_file():
        brief = S.load_brief(Path(key))
    else:
        raise ValueError(f"unknown world {world!r}; choose one of: {', '.join(PRESETS)} (or a brief file)")
    own_character = any(given.get(k) for k in CHARACTER_KEYS)
    if own_character or "protagonist" not in brief:
        pro = CHAR.merge({}, {"name": given.get("name"), "pronoun": given.get("pronoun"), "species": given.get("people"),
                              "background": given.get("background"), "description": given.get("description")})
        if not own_character:
            pro = dict(GENERIC_PROTAGONIST)
        pro.setdefault("species", CHAR.SP["creation"]["default"])
        brief["protagonist"] = pro
        brief["anchors"] = dict(GENERIC_ANCHORS)          # a preset's own anchors belong to its own character
    brief["anchors"] = {**(brief.get("anchors") or GENERIC_ANCHORS), **{k: given[k] for k in ANCHOR_KEYS if k in given}}
    for k in ("title", "tone", "genre", "culture", "difficulty"):
        if k in given:
            brief[k] = str(given[k]).strip()
    for k in ("world_rules", "themes_in"):
        if k in given:
            brief[k] = _items(given[k])
    for k in ("lines", "veils"):                          # the player's limits add to the preset's, never replace them
        if k in given:
            brief[k] = list(dict.fromkeys(list(brief.get(k) or []) + _items(given[k])))
    brief.setdefault("title", "A Stranger's Arrival")
    return brief
