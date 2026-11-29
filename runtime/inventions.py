"""Inventions: narration may not make up what the turn did not give (narration audit 2026-11).

A model-written sentence that says the PC now holds, receives or finds an object, that a notable stranger stands in the
room, or that the PC is wounded, with no event this turn and nothing in the scene's known words behind it, is dropped
(blocking finding with the sentence as its span: `narration.drop_flagged`). Validators only drop or hold model text; they
never write canon.

Conservative by construction: only the shapes below are read, a sentence that is framed (a negation, a condition, a
modal, a memory, a report) states nothing, and an idiom ("gives you a nod", "hands you a look", "pays you no mind") names
no object so it never matches. Rules: rules/things.json claims.gift_objects and rules/narration.json `inventions`.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import prose as P

ROOT = Path(__file__).resolve().parents[1]
INV = json.loads((ROOT / "rules" / "narration.json").read_text())["inventions"]
_OBJECTS = frozenset(json.loads((ROOT / "rules" / "things.json").read_text())["claims"]["gift_objects"])
_OBJ = "|".join(sorted(_OBJECTS, key=len, reverse=True))
_ADJ = r"(?:[\w'-]+\s+){0,3}?"
_FRAME = re.compile(INV["frame"], re.I)
_ITEM = [re.compile(x.replace("{OBJ}", _OBJ).replace("{ADJ}", _ADJ), re.I) for x in INV["item"]]
_HAND = re.compile(INV["hand"], re.I)
_OBJ_RE = re.compile(r"\b(" + _OBJ + r")s?\b", re.I)
_PERSON = re.compile(INV["person"].replace("{NOTABLE}", "|".join(INV["notable"])).replace("{ADJ}", _ADJ), re.I)
_PERSON_AT_YOU = re.compile(INV["person_at_you"].replace("{GENERIC}", "|".join(INV["generic"])).replace("{ADJ}", _ADJ), re.I)
_WOUND = [re.compile(x, re.I) for x in INV["wound"]]
_HURT = re.compile(INV["hurt_given"], re.I)
_VESSELS = frozenset(INV["vessels"])


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z']+", text.lower()))


def _has(low: str, noun: str) -> bool:
    return bool(re.search(rf"\b{re.escape(noun)}(?:s|es)?\b", low))


def check(segs: list, given: str, people: list[str] = (), held: list[str] = (), hurt: bool = False) -> list:
    """Findings for sentences of model narration (narrate, texture, stop) that invent an object in the PC's hands, a notable
    person in the room or a wound on the PC. `given`: the contract's own words (beats, plans, place card, memories);
    `people`: the names, epithets and roles of the people of the scene; `held`: what the PC already carries; `hurt`: canon
    allows the PC a wound this turn."""
    low_given = (given + " " + " ".join(held) + " " + " ".join(people)).lower()
    hurt = hurt or bool(_HURT.search(given))
    out = []
    for i, sg in enumerate(segs):
        if getattr(sg, "source", "") != "model" or sg.kind not in ("narrate", "texture", "stop"):
            continue
        for sent in P.sentences(P.unquoted(sg.text)):
            if _FRAME.search(sent) or sent.rstrip().endswith("?"):
                continue
            kind = None
            if any(rx.search(sent) for rx in _ITEM) or (_HAND.search(sent) and _OBJ_RE.search(sent)):
                nouns = {m.group(1).lower() for m in _OBJ_RE.finditer(sent)} - _VESSELS
                if nouns and not any(_has(low_given, n) for n in nouns):
                    kind = "invented_item"
            if kind is None:
                m = _PERSON.search(sent) or _PERSON_AT_YOU.search(sent)
                if m and not _has(low_given, m.group("who").lower()):
                    kind = "invented_person"
            if kind is None and not hurt and any(rx.search(sent) for rx in _WOUND):
                kind = "invented_wound"
            if kind:
                out.append(P.Finding(kind, "block", i, sent.strip()[:80], span=sent.strip()))
    return out
