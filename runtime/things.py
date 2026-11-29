"""Things: the objects of a scene that a deed can change (creative compiler M1; docs/systems/45_creative_compiler.md).

A thing is an `item` entity with a `class` from rules/things.json: a table, a door, a barrel. It has a condition, counted
parts, a small state, and is always in exactly one place (a location or one pack). A fixture the place ordinarily has is
not stored until an attempt first changes it (`here_ref` answers "new:<class>" for it and the effect core creates it).

This module only reads. `plan` turns the words of an authorised deed into a typed plan, a closed operation with the
things it names resolved against this scene, or says plainly what is missing; it never guesses a thing that is not here.
The effect core (`effects.py`, `thing.*` ops) validates the plan's effects and is the only code that builds their events;
the projector's `alter` kind is the only writer.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

TH = json.loads((Path(__file__).resolve().parents[1] / "rules" / "things.json").read_text())
CLASSES = TH["classes"]
OPS = {k: v for k, v in TH["ops"].items() if not k.startswith("_")}
PART_WORDS = frozenset(p for c in CLASSES.values() for p in c["parts"])
ORDER = ("intact", "damaged", "broken")
SETTLEMENTS = ("city", "town", "village", "waypoint")
_DETS = {"the", "a", "an", "my", "this", "that", "one", "its", "his", "her", "their", "some", "another"}
_PREPS = {p for o in OPS.values() for p in o.get("preps", [])} | {"with", "using", "to", "on", "onto", "out", "at"}
_BREAKS = {"so", "and", "then", "while", "until", "before", "because", "but"}
_STATES = {"shut", "closed", "open", "tight", "fast", "hard", "loose", "free", "back", "apart"}
_MANY = set(TH["many"])
_ORDINAL = {w: n for n, w in enumerate(TH["ordinals"], 1)}
_IMPOSSIBLE = set(TH["impossible_modifiers"])
_BEYOND = set(TH["beyond_count"])
_PASS = r"\b(?:out(?: of| through| by| via)?|through|via)\s+(?:(?:the|a|an|that|this|its|an? \w+|the \w+)\s+)?"
_RETRACT = re.compile(TH["retract"], re.I)
_HELD = re.compile(TH["held_markers"], re.I)
_OUTCOME = re.compile(TH["outcome_tail"], re.I)
_LEAD = {"i", "then", "now", "next", "quickly", "quietly", "carefully", "try", "attempt", "to", "just", "and"}


def is_thing(e: dict | None) -> bool:
    return bool(e) and e.get("type") == "item" and e.get("class") in CLASSES


def ordinary(place: dict) -> list[str]:
    kind = place.get("kind")
    return TH["ordinary"].get("settlement" if kind in SETTLEMENTS else kind, [])


def at(state: dict, loc: str) -> list[dict]:
    """The things that are canon at `loc`, oldest first."""
    return sorted((e for e in state["entities"].values() if is_thing(e) and e.get("loc") == loc), key=lambda e: e["id"])


def fixed_to(state: dict, thing_id: str) -> list[dict]:
    """What is fixed to a thing (the wedge under a door), oldest first."""
    return sorted((e for e in state["entities"].values() if e.get("type") == "item" and e.get("fixed_to") == thing_id), key=lambda e: e["id"])


def hold(state: dict, loc: str | None) -> tuple[dict, dict | None] | None:
    """The way in to `loc` if it is held shut: (the door, what holds it). The hold is on the inside: it keeps out whoever
    is outside, and whoever is inside can pull it free."""
    for e in (at(state, loc) if loc else []):
        if CLASSES[e["class"]].get("entrance") and (e.get("state") or {}).get("held"):
            return e, next(iter(fixed_to(state, e["id"])), None)
    return None


def hold_words(state: dict, loc: str) -> str | None:
    """A held door in words: "the door is wedged shut with a table leg"."""
    h = hold(state, loc)
    if not h:
        return None
    door, w = h
    use = TH["use_words"].get(((w or {}).get("state") or {}).get("use"), "held shut")
    return f"{door['name']} is {use if door['state']['held'] == 'fast' else 'loosely ' + use}" + (f" with {w['name']}" if w else "")


def held_words(state: dict, loc: str, cls: str) -> str | None:
    """A held fixture of class `cls` here (a barred window) in words: "the window is barred shut with a table leg"."""
    for e in (at(state, loc) if loc else []):
        if e.get("class") == cls and (e.get("state") or {}).get("held"):
            w = next(iter(fixed_to(state, e["id"])), None)
            use = TH["use_words"].get(((w or {}).get("state") or {}).get("use"), "held shut")
            return f"{e['name']} is {use if e['state']['held'] == 'fast' else 'loosely ' + use}" + (f" with {w['name']}" if w else "")
    return None


def passage(state: dict, place: dict, text: str, also=()) -> str | None:
    """The ref of a thing here that is a way out other than the door (a window) and that the words name, if any."""
    low = text.lower()
    for cls in sorted(c for c, spec in CLASSES.items() if spec.get("passage")):
        if not re.search(rf"{_PASS}{cls}(?:s|sill)?\b", low):
            continue                                      # going through it, not climbing near it or up to it
        ref = here_ref(state, place, cls, also)
        if ref:
            return ref
    return None


def loose(state: dict, loc: str) -> list[dict]:
    """Loose things lying at a place: parts that came off something and are neither carried nor fixed to anything."""
    return sorted((e for e in state["entities"].values() if e.get("type") == "item" and e.get("kind") == "part" and e.get("loc") == loc
                   and not e.get("fixed_to")), key=lambda e: e["id"])


def keeper(state: dict, loc: str) -> str | None:
    """Whose the fixtures of a place are: the living person whose home it is (the innkeeper's inn), else nobody's."""
    return min((e["id"] for e in state["entities"].values() if e.get("type") == "npc" and e.get("home_loc") == loc
                and e.get("status", "alive") == "alive"), default=None)


def card_classes(seed, region: dict, state: dict, place_id: str) -> frozenset:
    """Catalogue classes the place's own card names (its profile features and pinned details: "a bench placed facing one
    grave"). What the place is described as having is there to act on, whether or not `ordinary` lists it for the kind."""
    from . import place as PL
    try:
        lines = PL.fixtures(seed, region, state, place_id)
    except Exception:                                   # noqa: BLE001 - a card that cannot be drawn names nothing
        return frozenset()
    words = {_sing(x) for line in lines for x in re.findall(r"[a-z']+", line.lower())}
    return frozenset(c for c in CLASSES if c in words)


def scene(w) -> frozenset:
    """`card_classes` for the place the PC of a world view stands in."""
    here = (w.state["entities"].get(w.pc) or {}).get("loc")
    return card_classes(w.seed, w.region, w.state, here) if here else frozenset()


def here_ref(state: dict, place: dict, cls: str, also=()) -> str | None:
    """The thing of class `cls` at this place: its id, "new:<cls>" if the place ordinarily has one nobody has changed yet,
    None if there is none."""
    hit = next((e["id"] for e in at(state, place["id"]) if e["class"] == cls), None)
    return hit or (f"new:{cls}" if cls in ordinary(place) or cls in also else None)


def resolve(state: dict, place: dict, ref, also=()) -> tuple[dict | None, bool]:
    """(the thing a ref names, whether it must first be created). A "new:" ref for a class that already has its thing
    here names that thing."""
    if not isinstance(ref, str):
        return None, False
    if ref.startswith("new:"):
        cls = ref[4:]
        got = here_ref(state, place, cls, also) if cls in CLASSES else None
        if got is None:
            return None, False
        if not got.startswith("new:"):
            return state["entities"][got], False
        c = CLASSES[cls]
        return {"type": "item", "name": c["name"], "kind": "fixture", "class": cls, "loc": place["id"], "condition": "intact",
                "parts": {p: s["count"] for p, s in sorted(c["parts"].items())}, "value": c["value"]}, True
    e = state["entities"].get(ref)
    return (e, False) if is_thing(e) or (e or {}).get("kind") == "part" else (None, False)


def count_word(n: int) -> str:
    return TH["count_words"][n] if 0 <= n < len(TH["count_words"]) else str(n)


def describe(state: dict, e: dict) -> str | None:
    """A changed thing as a look shows it: "the table, a leg short"; "the door, wedged shut with a table leg". None for a
    thing nothing has changed."""
    c = CLASSES[e["class"]]
    notes = []
    for p, spec in sorted(c["parts"].items()):
        gone = spec["count"] - (e.get("parts") or {}).get(p, spec["count"])
        if gone:
            notes.append(f"{'a' if gone == 1 else count_word(gone)} {p}{'' if gone == 1 else 's'} short")
    if e.get("condition") == "broken":
        notes.append("broken")
    elif e.get("condition") == "damaged" and not notes:
        notes.append("damaged")
    held = (e.get("state") or {}).get("held")
    if held:
        w = next(iter(fixed_to(state, e["id"])), None)
        use = TH["use_words"].get(((w or {}).get("state") or {}).get("use"), "held shut")
        notes.append((use if held == "fast" else f"loosely {use}") + (f" with {w['name']}" if w else ""))
    return f"{e['name']}, {', '.join(notes)}" if notes else None


# ---------- reading a deed ----------

def _sing(w: str) -> str:
    w = w.removesuffix("'s")
    return w[:-1] if w.endswith("s") and not w.endswith("ss") and w[:-1] in (set(CLASSES) | PART_WORDS) else w


_OPVERBS = frozenset(w for o in OPS.values() for w in o["words"])
_NOT_NOW = re.compile(TH["not_now"], re.I)


def _verb_fix(w: str) -> str:
    """A misspelt operation verb, one letter out and with its first letter right ("wrentch", "smahs" is two: left alone).
    Verbs only: a noun is never guessed, so no thing is conjured by a slip of the pen."""
    if w in _OPVERBS or len(w) < 5:
        return w
    def near(a: str, b: str) -> bool:
        if a[0] != b[0] or abs(len(a) - len(b)) > 1:
            return False
        if len(a) == len(b):
            d = [i for i in range(len(a)) if a[i] != b[i]]
            return len(d) == 1 or (len(d) == 2 and d[1] == d[0] + 1 and a[d[0]] == b[d[1]] and a[d[1]] == b[d[0]])
        lo, hi = (a, b) if len(a) < len(b) else (b, a)
        return any(hi[:i] + hi[i + 1:] == lo for i in range(len(hi)))
    hits = sorted(v for v in _OPVERBS if len(v) >= 5 and near(w, v))
    return hits[0] if len(hits) == 1 else w


def normalise(text: str) -> str:
    """The same deed with its first-person clause first: a fronted adverb or clause moved out of the way ("Slowly I ...",
    "Working my nails under the hoop, I ..."; a fronted "With the board, I ..." keeps its tool), and a thing named in one
    clause carried to the next that says "it" or "its" ("I grab the stool and twist one of its legs off")."""
    t = text.strip()
    m = re.match(r"^(?:[A-Za-z]+ly|then|now|next),?\s+(i\b.*)$", t, re.I)
    if m:
        t = m.group(1)
    m = re.match(r"^(?!i\b)([^.!?,]+),\s+(i\s+\w+.*)$", t, re.I)
    if m:
        head, rest = m.group(1).strip(), m.group(2).strip()
        named = [w for w in (_sing(x) for x in re.findall(r"[a-z']+", head.lower())) if w in CLASSES]
        parts = [w for w in (_sing(x) for x in re.findall(r"[a-z']+", head.lower())) if w in PART_WORDS]
        if len(set(named)) == 1 and re.search(r"\b(?:it|its)\b", rest, re.I):   # "Grabbing the stool, I wrench one of its legs free"
            it_is = f"the {named[0]} {parts[-1]}" if parts else f"the {named[0]}"      # "Gripping the bench's end leg, I break it free": the leg
            rest = re.sub(r"\bits\b", f"the {named[0]}'s", re.sub(r"\bit\b", it_is, rest, flags=re.I), flags=re.I)
        if head.lower().startswith(("with ", "using ", "holding ")):   # the tool goes after the deed and before its purpose
            tool = re.sub(r"^(?:with|using|holding)\s+", "", head, flags=re.I)
            main, sep, tail = re.split(r"(\s+(?:so|to|until)\b)", rest.rstrip(".!"), maxsplit=1) + ["", ""] if not re.search(r"\s+(?:so|to|until)\b", rest) else re.split(r"(\s+(?:so|to|until)\b)", rest.rstrip(".!"), maxsplit=1)
            rest = f"{main} with {tool}{sep}{tail}."
        t = rest
    t = re.sub(r"\b(?:one|another|each|either) of (?=the\b|its\b|my\b|\w+'s\b)", "", t, flags=re.I)   # "one of the stool's legs": a leg of it
    m = re.match(r"^(i\s+)use\s+(.+?)\s+to\s+(\w+)\s+(.+?)[.!]*$", t, re.I)
    if m:                                                 # "I use the leg to bar the door": I bar the door with the leg
        t = f"I {m.group(3)} {m.group(4)} with {m.group(2)}."
    low = t.lower()
    nouns = [w for w in (_sing(x) for x in re.findall(r"[a-z']+", low)) if w in CLASSES]
    m = re.search(r"\band\s+(?:then\s+)?(\w+)\s+(?:(?:one|a|an|another) of )?its\s+(\w+?)s?\s+(?:off|loose|free|away)\b", low)
    if m and nouns and m.group(2) in PART_WORDS:
        return f"I {m.group(1)} a {m.group(2)} off the {nouns[0]}."
    m = re.search(r"\band\s+(?:then\s+)?(\w+)\s+it\b(?!\s+(?:off|out|loose|free))", low)
    if m and len(set(nouns)) == 1 and not any(_sing(x) in PART_WORDS for x in re.findall(r"[a-z']+", low)) and _verb_fix(m.group(1)) in OPS["damage"]["words"]:
        return f"I {m.group(1)} the {nouns[0]}."
    return t[:1].upper() + t[1:] if t else t


def deed_reading(state: dict, actor: str, text: str, names=(), also=()) -> tuple[str, dict] | None:
    """(the line as a first-person deed, its plan) when the words are, strictly, a present deed on the things here that the
    planner can carry out: no quotation, question, taking back, condition, wish, report, other time or other person, and an
    operation verb at its head (a bare imperative that addresses nobody is the player's own deed). Otherwise None: the
    ordinary reading stands."""
    if re.search(r"[\"“”‘’?*]", text) or _RETRACT.search(text) or re.search(r"[.!;:]\s+\S", text.strip()):
        return None                                      # one sentence, said once: a second sentence may take the first back
    said = re.split(r"\b(?:so that|so|until|in order to)\b", text.lower(), maxsplit=1)[0]
    if _NOT_NOW.search(said) or any(n and len(n) > 2 and re.search(rf"\b{re.escape(n.lower())}\b", text.lower()) for n in names):
        return None                                      # judged on the words as typed, before any clause is moved or dropped:
                                                         # "If nobody objects, I ...", "Tomorrow, I ...", "I do not ... and twist ..."
    t = normalise(text)
    low = t.lower()
    first = (re.findall(r"[a-z']+", low) or [""])[0]
    if first != "i":
        if _verb_fix(first) not in _OPVERBS:
            return None
        t, low = "I " + t[0].lower() + t[1:], "i " + low
    ws = re.findall(r"[a-z']+", low)
    core = re.split(r"\b(?:so that|so|until|in order to)\b|\bto\s+(?!the\b|a\b|an\b|my\b|its\b)", low, maxsplit=1)[0]   # its purpose is not the deed
    if len(ws) < 3 or _verb_fix(ws[1]) not in _OPVERBS or _NOT_NOW.search(core):
        return None
    if any(n and len(n) > 2 and re.search(rf"\b{re.escape(n.lower())}\b", low) for n in names) or re.search(r"\b(?:him|her|them|someone|somebody)\b", low):
        return None
    p = plan(state, actor, t, also)
    return (t, p) if p and "op" in p else None


def _phrases(text: str) -> tuple[str, list[tuple[str, list[str]]]]:
    """(verb, [(preposition or '', noun phrase words)]) of a first-person deed, cut at its first purpose or next clause."""
    ws = [_sing(x) for x in re.findall(r"[a-z']+|,", normalise(text).lower())]
    while ws and ws[0] in _LEAD:
        ws = ws[1:]
    if not ws:
        return "", []
    verb, out, prep, cur = _verb_fix(ws[0]), [], "", []
    for i, w in enumerate(ws[1:], 1):
        nxt = ws[i + 1] if i + 1 < len(ws) else ""
        if w == "," or w in _BREAKS or (w == "to" and nxt not in _DETS):
            break
        if w in _PREPS:
            if prep or cur:
                out.append((prep, cur))
            prep, cur = (prep + " " + w if prep and not cur else w), []
            continue
        if w in ("i", "i'm", "which", "who") and cur:     # "the leg I'm holding": the noun phrase ends, and so does the reading
            break
        if w not in _DETS and not (w.endswith("ly") and len(w) > 4):
            cur.append(w)
    if prep or cur:
        out.append((prep, cur))
    out = [(p, np[:-1] if len(np) > 1 and np[-1] in _STATES else np) for p, np in out]   # "the door shut": the door
    return verb, out


def _class_in(np: list[str]) -> str | None:
    return next((w for w in reversed(np) if w in CLASSES), None)


def _held_matches(state: dict, actor: str, np: list[str], fixed_here: str | None = None) -> list[str]:
    """Carried things (or, with `fixed_here`, things fixed in place there) a noun phrase can name: its head is a word of
    the thing's name and no other word names a different kind of thing."""
    if not np:
        return []
    nouns = set(CLASSES) | PART_WORDS
    ents = state["entities"]
    if fixed_here:
        pool = [e for e in ents.values() if e.get("type") == "item" and e.get("fixed_to") and e.get("loc") == fixed_here]
    else:
        pool = [ents[k] for k, q in (ents[actor].get("inventory") or {}).items() if q and k in ents and ents[k].get("type") == "item"]
    out = []
    for e in pool:
        named = [x for x in re.findall(r"[a-z]+", e["name"].lower()) if x not in _DETS]
        words, heads = set(named), set(named[-1:])        # "a table leg" is a leg, not a table: the phrase's head must be its head
        if fixed_here and (e.get("state") or {}).get("use"):  # what holds a door can be called by what it does: "the wedge"
            words |= {e["state"]["use"]}
            heads |= {e["state"]["use"]}
        if np[-1] in heads and all(w in words or w not in nouns for w in np):
            out.append(e["id"])
    return sorted(out)


def plan(state: dict, actor: str, text: str, also=()) -> dict | None:
    """The typed plan of a deed on things: {op, thing (id or "new:<class>"), part?, with?, use?, evidence}, or
    {"refuse": reason} when the words name a thing of the catalogue that is not here or not in hand, or None when the
    deed is not one of the closed operations (it then goes on to the referee as before)."""
    ents = state["entities"]
    place = ents.get((ents.get(actor) or {}).get("loc") or "") or {}
    verb, ph = _phrases(text)
    if not ph or place.get("type") != "loc":
        return None
    if re.search(r"\b(?:do not|don't|did not|didn't|will not|won't|never|would|if)\b", text.lower().split(" so ")[0]):
        return None                                      # denied, conditional or not now: no plan is read out of it
    if _RETRACT.search(text) and verb in {w for o in OPS.values() for w in o["words"]}:
        return {"refuse": "it is not clear whether you mean to do it; say plainly what you do"}
    raw = re.findall(r"[a-z']+|\d+", text.lower())
    if ph[0][0] in ("out", "at", "off", "loose") and ph[0][1]:   # "kick out the bench leg", "hack at the door": the object
        ph = [("", ph[0][1])] + ph[1:]
    obj = ph[0][1] if ph[0][0] == "" else []
    pps = ph[1:] if ph[0][0] == "" else ph
    refusals: list[str] = []

    if set(re.findall(r"[a-z]+", text.lower())) & _BEYOND and verb in _OPVERBS:
        return {"refuse": "that is more than hands can do"}                       # "into a thousand pieces, forever"
    if _OUTCOME.search(text) and verb in {w for o in OPS.values() for w in o["words"]}:
        return {"refuse": "say only what you do; what comes of it is not yours to say"}   # "... and the glass becomes doves"

    def ground(cls: str) -> str | None:
        ref = here_ref(state, place, cls, also)
        if ref is None:
            refusals.append(f"there is no {cls} here")
        return ref

    def done(op: str, thing: str, **more) -> dict:
        return {"op": op, "thing": thing, "evidence": text.strip()[:200]} | more

    if verb in OPS["release"]["words"]:
        fixed = _held_matches(state, actor, obj, fixed_here=place["id"]) if obj else []
        named = next((_class_in(np) for p, np in pps if p.split(" ")[-1] in OPS["secure"]["preps"] and _class_in(np)), None)
        if named:                                         # "out from under the window": only what holds THAT fixture, not the oldest leg
            fixed = [f for f in fixed if ents[ents[f]["fixed_to"]]["class"] == named]
        target = ents[fixed[0]]["fixed_to"] if fixed else None
        elsewhere = fixed and any(p.split(" ")[-1] in OPS["detach"]["preps"] and _class_in(np) and _class_in(np) != ents[target]["class"]
                                  for p, np in pps)        # "another leg off the table": from the table, not from under the door
        if fixed and not elsewhere:                       # "pull the table leg out from under the door"
            return done("release", target, **{"with": fixed[0]})
        cls = _class_in(obj) if obj else None
        if cls and not any(w in PART_WORDS for w in obj):
            t = next((e for e in at(state, place["id"]) if e["class"] == cls and (e.get("state") or {}).get("held")), None)
            w = next(iter(fixed_to(state, t["id"])), None) if t else None
            if w:                                         # "unbar the door"
                return done("release", t["id"], **{"with": w["id"]})
            if here_ref(state, place, cls, also) and "secure" in CLASSES[cls]["ops"] and verb in ("unwedge", "unbar", "unblock", "free"):
                refusals.append(f"nothing is holding {CLASSES[cls]['name']}")
        under = next((_class_in(np) for p, np in pps if p.split(" ")[-1] in OPS["secure"]["preps"] and _class_in(np)), None)
        if obj and under and under != cls and here_ref(state, place, under, also) and verb not in OPS["secure"]["words"]:
            refusals.append(f"there is no {' '.join(obj)} holding {CLASSES[under]['name']}")
    if verb in OPS["exit"]["words"]:
        way = passage(state, place, text, also)           # out by a window: a way out other than the door
        if way:
            return done("exit", way)
    if verb in OPS["secure"]["words"] and re.search(r"(?<!won't )(?<!not )(?<!cannot )(?<!can't )(?<!never )\bopen\b", text.lower()) \
            and any(_class_in(np) for _p, np in ph):
        return {"refuse": "holding something open is not a thing the world keeps track of; nothing is changed"}   # never its opposite
    if verb in OPS["secure"]["words"]:
        S = OPS["secure"]
        tool, target, prep = None, None, ""
        if obj and not _class_in(obj[-1:]):               # "wedge the table leg under the door"
            tool, hit = obj, next(((p, np) for p, np in pps if p.split(" ")[-1] in S["preps"] and _class_in(np)), None)
            if hit:
                target, prep = _class_in(hit[1]), hit[0].split(" ")[-1]
        elif obj:                                         # "bar the door with the table leg"
            target = _class_in(obj)
            tool = next((np for p, np in pps if p in ("with", "using") and np), None)
        if tool and target and CLASSES[target].get("ops") and "secure" in CLASSES[target]["ops"]:
            ref = ground(target)
            held = _held_matches(state, actor, tool)
            if ref and not held:
                if any(w in PART_WORDS or w in CLASSES for w in tool):   # "my head through the window" is no tool: not ours to refuse
                    refusals.append(f"you have no {' '.join(tool)} in hand")
            elif ref:
                return done("secure", ref, **{"with": held[0], "use": S["use_verbs"].get(verb) or S["use"].get(prep, "wedge")})
    if verb in OPS["take"]["words"] and obj:
        obj2 = obj[1:] if obj[0] == "up" else obj        # "pick up the table leg"
        nouns = set(CLASSES) | PART_WORDS
        lying = [e for e in loose(state, place["id"]) if obj2 and (named := [x for x in re.findall(r"[a-z]+", e["name"].lower()) if x not in _DETS])
                 and obj2[-1] == named[-1]                # "a table leg" is a leg: "the table" never names it (as _held_matches)
                 and all(w in set(named) or w not in nouns for w in obj2)]
        if lying:
            return done("take", lying[0]["id"])
    if (verb in OPS["detach"]["words"] or verb in OPS["damage"]["words"]) and obj:
        mine = _held_matches(state, actor, obj)
        source = any(p.split(" ")[-1] in OPS["detach"]["preps"] and _class_in(np) for p, np in pps)
        if mine and not source:                           # a thing in hand that the words can mean ("the table leg I am holding")
            cls0 = _class_in(obj)
            there = cls0 and here_ref(state, place, cls0, also) and any(w in PART_WORDS for w in obj)
            if _HELD.search(text) or not there:
                return done("damage", mine[0])
            refusals.append(f"say whether you mean the {obj[-1]} in your hand or one still on {CLASSES[cls0]['name']}")
            return {"refuse": refusals[0]}
    if verb in OPS["detach"]["words"] and obj:
        part = next((w for w in reversed(obj) if w in PART_WORDS), None)
        cls = _class_in(obj) or next((_class_in(np) for p, np in pps if p.split(" ")[-1] in OPS["detach"]["preps"] and _class_in(np)), None)
        elsewhere = any(_class_in(np) and _class_in(np) != cls for _p, np in pps) if _class_in(obj) else False
        before = [_sing(w) for w in raw]
        before = before[:before.index(part)] if part in before else before
        if part and cls and not elsewhere:                # "the table leg ... under the door" is not taking a leg off the table
            if part not in CLASSES[cls]["parts"]:
                refusals.append(f"{CLASSES[cls]['name']} has no {part} to take off")
            elif any(w in ("0", "zero", "no") for w in before) or re.search(r"(?:^|\s)-\s*\d|\b(?:minus|negative)\b", text.lower()):
                refusals.append(f"say how many: one {part} at a time")   # none, or fewer than none, is not one
            elif any(w in _MANY or re.fullmatch(r"\w+teen|\w+ty|\d\d+|[2-9]", w) for w in before):
                refusals.append(f"one {part} at a time")   # a count is never read as one and never granted as many
            elif any(_ORDINAL.get(w, 0) > CLASSES[cls]["parts"][part]["count"] for w in before):
                refusals.append(f"{CLASSES[cls]['name']} has only {count_word(CLASSES[cls]['parts'][part]['count'])} {part}s")
            elif any(w in _IMPOSSIBLE for w in raw):
                refusals.append(f"{CLASSES[cls]['name']} has no such {part}")   # "a golden leg": not what is there
            else:
                ref = ground(cls)
                if ref:
                    return done("detach", ref, part=part)
    if verb in OPS["damage"]["words"]:
        hit = _class_in(obj) if obj and _class_in(obj) and not any(w in PART_WORDS for w in obj) else \
            next((np[-1] for p, np in pps[:1] if not obj and p in OPS["damage"]["preps"] and np and _class_in(np[-1:])), None)
        ref = ground(hit) if hit else None                # "smash the window", "stamp on the stool"
        if ref:
            return done("damage", ref)
    return {"refuse": refusals[0]} if refusals else None


# ---------- narration: the words may not change a thing the turn did not change ----------

_CL = TH["claims"]
_CHANGE, _NEGATED, _DEPART = (re.compile(_CL[k], re.I) for k in ("change", "negation", "departure"))
_OBJ = "|".join(sorted(_CL["gift_objects"], key=len, reverse=True))
_GIFT, _GIFT_OK = re.compile(_CL["gift"].replace("{OBJ}", _OBJ), re.I), re.compile(_CL["gift_carried"], re.I)
_OBJ_RE = re.compile(r"\b(" + _OBJ + r")s?\b", re.I)
_COINS = {"coin", "copper", "silver", "gold", "purse", "money", "pouch"}


def _gift_carried(sent: str, at: int, given: str, paid: bool) -> bool:
    """A gift sentence is carried only by what this turn's events and the scene hold: a coin gift by a turn that moves coin,
    an object by that object (or what it holds) being in the turn's wording, a sum by that sum being there. A sale turn
    does not license a ring pressed into the PC's hand."""
    from . import prose as P
    low = given.lower()
    nums = {a["value"] for a in P.amounts(given)} | {int(n) for n in re.findall(r"\b(\d+)\b", given)}
    if {a["value"] for a in P.amounts(sent)} - nums:
        return False
    nouns = {m.group(1).lower() for m in _OBJ_RE.finditer(sent[at:])}
    if not nouns:
        return paid
    things = nouns - _COINS                               # "a silver ring" is a ring, not silver
    if things:
        return any(re.search(rf"\b{re.escape(n)}s?\b", low) for n in things)
    return paid
_NOUNS = re.compile(r"\b(" + "|".join(sorted(set(CLASSES) | PART_WORDS | set(TH["use_words"]))) + r")s?\b", re.I)


def _asserted(text: str) -> set[str]:
    """The things a text plainly says were changed: a thing noun and a change in one clause that does not deny it."""
    out = set()
    for clause in re.split(r"[.;:!?]|,| but | and ", text.lower()):
        if _NEGATED.search(clause):
            continue
        for ch in _CHANGE.finditer(clause):               # the thing is the subject just before the change ("the leg cracks off"),
            out |= {m.group(1) for m in _NOUNS.finditer(clause) if 0 <= ch.start() - m.end() <= 12}   # not scenery ("a barred window")
    return out


def check_claims(segs: list, given: str, people: list[str] = ()) -> list:
    """Sentences of a model-written scene that claim a change to a thing (a leg off, a door wedged, a window in pieces)
    or that someone present goes out, when nothing the turn's beats or the scene's standing context says carries it.
    Blocking findings: the sentence is dropped, so the player is never shown a deed's result that canon does not hold."""
    from . import prose as P
    carried = _asserted(given)
    gone = bool(_DEPART.search(given))
    paid = bool(_GIFT_OK.search(given))                  # the turn itself carries goods or coin changing hands
    names = [n.lower() for n in people if n and len(n) > 2]
    out = []
    for i, sg in enumerate(segs):
        if getattr(sg, "source", "") != "model" or sg.kind not in ("narrate", "texture", "stop"):
            continue
        for sent in re.split(r"(?<=[.!?])\s+", P.unquoted(sg.text)):
            extra = _asserted(sent) - carried
            if extra:
                out.append(P.Finding("thing_claim_unsupported", "block", i, sent.strip()[:80], span=sent.strip()))
            elif (m := re.search(r"\byou\s+(\w+)\b[^.;!?]*", sent, re.I)) and _NOUNS.search(m.group(0)) and not _NEGATED.search(sent) \
                    and m.group(1).lower() not in ("are", "have", "see", "hear", "feel", "notice", "stand", "sit", "wait", "watch", "look", "can", "still",
                                                  "find", "spot", "settle", "lean", "rest", "pass", "reach", "enter", "cross", "approach", "glance", "gaze", "turn") \
                    and m.group(1).lower().rstrip("s") not in given.lower():
                out.append(P.Finding("deed_unsupported", "block", i, sent.strip()[:80], span=sent.strip()))   # a deed of the PC's on a thing that the turn does not carry
            elif (mg := _GIFT.search(sent)) and not _gift_carried(sent, mg.start(), given, paid) and not _NEGATED.search(sent) \
                    and not re.search(r"\b(?:would|could|might|may|if)\b", sent[:mg.start()], re.I):   # "would give ten silver to be rid of you" is no gift   # coin given to the PC that no event gives
                out.append(P.Finding("gift_unsupported", "block", i, sent.strip()[:80], span=sent.strip()))
            elif not gone and any((m := re.search(rf"\b{re.escape(n)}\b(?:\s+\w+){{0,2}}\s+{_DEPART.pattern}", cl))
                                  and not _NEGATED.search(cl[:m.end()])        # the person is the subject of the going, a word or two
                                  for cl in re.split(r"[,;]| but ", sent.lower()) for n in names):   # before it, and it is not denied
                out.append(P.Finding("departure_unsupported", "block", i, sent.strip()[:80], span=sent.strip()))
    return out

