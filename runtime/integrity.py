"""Narrative integrity (priority 4): model narration held to the authoritative world snapshot, in code.

Code owns truth and the model only narrates (docs/systems/09_continuity.md, 20_world_consistency.md). The existing checks
read names, sums, deaths worded as deaths, injuries, the time and weather words, and the claim gate reads changes the turn
did not stage. This module adds the claims about the standing world that those leave open, each as a small typed extractor
over closed vocabularies (rules/integrity.json) read through the same clean-assertion frame as every other claim
(continuity.frame: a question, negation, modal, condition, report or memory asserts nothing; quotes are speech and judged
elsewhere):

  presence     the place is empty / the PC is alone while people are here; a role held by one absent person is named as here
  time         the black of night at evening, "evening is long gone", sun at night, moon at midday, a cloudless sky in drizzle,
               a season named that is not the season
  inventory    the PC eats, draws, lights or hands over a thing they do not hold ("your sword"), unless the scene names it
  relation     a stranger greets the PC as a friend; an enemy embraces them
  outcome      the PC's attempt told as the opposite of the committed band (success band, "you fail"; failure band, "with ease")
  location     "you stand in the inn" at a market
  marks        the place's established colour on a named part (a red door described as blue)
  body         a person canon holds hurt is told whole

The checks never write canon and never call a model. A finding is a normal narration finding, so the repair ladder is the one
that exists (narration._narrate): span repair of the segment, deterministic sentence drop (`drop_flagged`, `_drop_repair_lies`),
regeneration, the engine's own event fallback. Precision first: each extractor fires only on a shape it fully reads, and a
sentence it cannot read ships as it was (the ladder is for what is provably false, not for what is merely unverified).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import continuity as CT
from . import prose as P

IR = json.loads((Path(__file__).resolve().parents[1] / "rules" / "integrity.json").read_text())
PR, TM, WE, SE, IT, RL, OC, MK, LC, BD = (IR[k] for k in ("presence", "time", "weather", "season", "items", "relation", "outcome", "marks",
                                                            "location", "body"))
FINDINGS = ("presence_contradiction", "absent_person", "wrong_time_of_day", "wrong_weather", "wrong_season", "item_not_held", "relation_contradiction",
            "outcome_contradiction", "location_contradiction", "mark_contradiction", "status_contradiction", "condition_contradiction")
BLOCK = frozenset({"presence_contradiction", "item_not_held", "relation_contradiction", "outcome_contradiction", "location_contradiction",
                   "condition_contradiction"})
LIES = ("wrong_season", "mark_contradiction")                                  # joins narration.REPAIR_LIES: a shown falsehood about the world, dropped like a wrong hour

_PLACE_ADJ, _EMPTY, _EMPTY_VERBS = set(PR["place_adjectives"]), set(PR["empty_words"]), set(PR["empty_verbs"])
_EMPTY_ADV, _EMPTY_OF, _EMPTY_EXC = set(PR["empty_adverbs"]), set(PR["empty_of_generic"]), set(PR["empty_except"])
_NONE_HERE = [re.compile(x, re.I) for x in PR["none_here"]]
_NIGHT_LIGHT, _DAY_LIGHT, _OTHER_TIME = set(TM["night_light"]), set(TM["day_light"]), set(TM["other_time_words"])
_CLEAR = [re.compile(x, re.I) for x in WE["clear_claims"]]
_FAMILIAR, _WARM = [re.compile(x, re.I) for x in RL["familiar"]], [re.compile(x, re.I) for x in RL["warm"]]
_SUCCESS, _FAILURE = [re.compile(x, re.I) for x in OC["success"]], [re.compile(x, re.I) for x in OC["failure"]]
_SUCCESS_X, _FAILURE_X = [re.compile(x, re.I) for x in OC["success_extreme"]], [re.compile(x, re.I) for x in OC["failure_extreme"]]
_WHOLE = [re.compile(x, re.I) for x in BD["whole"]]
_COLOURS, _MARK_NOUNS, _NOT_PLACE = set(MK["colours"]), set(MK["nouns"]), set(MK["not_the_place"])
_ITEM_GROUP = {w: g for g, ws in IT["groups"].items() for w in ws}
_CONSUME, _USE, _OPEN, _CONTAINERS = set(IT["consume"]), set(IT["use"]), set(IT["subject_openers"]), set(IT["containers"])
_GAP_WORDS = CT._DETS | {"warm", "stale", "crisp", "last", "half", "small", "old", "heavy", "rusty", "worn", "folded", "dry", "hard", "fresh", "good", "a", "an", "the", "your", "some", "of"}
_LOC_NOUNS, _LOC_AFTER = set(LC["nouns"]), set(LC["after"])
_TIME_PAT = {tw: [re.compile(p.replace("{T}", re.escape(tw)), re.I) for p in TM["claims"]] for tw in CT.CR["time_words"]}
_SEASON_PAT = {s: [re.compile(p.replace("{S}", s), re.I) for p in SE["claims"]] for s in SE["words"]}
_SEASON_RES = re.compile(r"\b(?:%s)\b" % "|".join(SE["words"]), re.I)


def _stem(w: str) -> str:
    return w[:-1] if w.endswith("s") and len(w) > 3 and not w.endswith("ss") else w


def _words(s) -> list[str]:
    return re.findall(r"[a-z]+", str(s or "").replace("_", " ").lower())


def _span(sent: str, m: re.Match, toks: list[str]) -> tuple[int, int]:
    k = len(CT.tokens(sent[:m.start()]))
    return k, k + max(1, len(CT.tokens(m.group(0))))


# ---------- the world snapshot (plain JSON; rides in the narration contract's continuity, validation only) ----------

def make_view(state: dict, pc: str, *, refs=(), part: str = "", weather: str = "", season: str = "", facts: dict | None = None,
              place_look: str = "", details: dict | None = None, band: str = "", parts=(), place: dict | None = None,
              present_ids=None) -> dict:
    """What the checks read, from ONE post-turn snapshot: who is here (alive, with how they stand to the PC), the part of day,
    weather and season, what the PC holds, the committed outcome band, whether the PC is hurt, the place's established marks
    and the roles of absent people. `facts` is claims.catalogue's view (held words, hurt ids, effort bands). On the road the
    active place and who is there (`place`, `present_ids`: the roadside, not the town canon's `loc` still names) replace the
    PC's canonical location, so the checks agree with the scene narrated."""
    from . import relationships as REL
    ents = state.get("entities") or {}
    me = ents.get(pc) or {}
    here = (place or {}).get("id") or me.get("loc")
    place = place or ents.get(here) or {}
    with_pc = (lambda eid, e: eid in present_ids) if present_ids is not None else (lambda eid, e: e.get("loc") == here)
    people, roles_elsewhere = [], {}
    for eid, e in ents.items():
        if e.get("type") not in ("npc", "creature") or e.get("status", "alive") != "alive":
            continue
        if with_pc(eid, e):
            rel = (state.get("relationships") or {}).get(f"{eid}|{pc}") or {}
            people.append({"id": eid, "names": [n for n in (e.get("name"), e.get("short")) if n], "role": e.get("role") or e.get("kind") or "",
                           "count": int(rel.get("count") or 0), "stage": REL.stage(state, eid, pc) if e.get("type") == "npc" else "stranger"})
        elif e.get("role"):
            roles_elsewhere.setdefault(e["role"].lower(), []).append(e.get("name") or eid)
    present_roles = {p["role"].lower() for p in people} | {(r.get("role") or "").lower() for r in refs}
    sheet = {w for r in refs for w in _words(r.get("epithet"))}
    absent = sorted(r for r, who in roles_elsewhere.items()
                    if len(who) == 1 and r not in present_roles and not set(_words(r)) <= sheet and len(r) > 3)
    marks: dict[str, str] = {}
    for src in [place_look] + [v for v in ((details or {}).get(here) or {}).items()]:
        text = src if isinstance(src, str) else f"{src[1]} {src[0]}"
        toks = re.findall(r"[a-z]+", text.lower())
        for i, t in enumerate(toks):
            if t in _MARK_NOUNS:
                col = next((c for c in (toks[i - 1:i] + toks[i + 1:i + 3]) if c in _COLOURS), None)
                if col:
                    marks.setdefault(_stem(t), col)
    efforts = {f.get("band") for f in (facts or {}).get("facts", []) if f.get("kind") == "effort" and f.get("band") in ("success", "partial", "failure")
               and (not f.get("who") or pc in f["who"])}
    k = place.get("kind") or ""
    return {"pc": pc, "here": here, "kind": k, "place_words": sorted(set(_words(place.get("name"))) - {"the", "of"}), "people": people,
            "part": part, "parts": sorted(set(parts)), "weather": weather, "season": season, "held": sorted((facts or {}).get("held", [])),
            "band": band or (next(iter(efforts)) if len(efforts) == 1 else ""), "hurt": pc in ((facts or {}).get("hurt") or []),
            "absent_roles": absent, "marks": marks, "kind_nouns": sorted(set(PR["kind_place"].get(k, [])))}


# ---------- extractors: one sentence in, a (kind, detail) out ----------

def _place_seqs(view: dict) -> list[tuple[str, ...]]:
    words = set(PR["generic_place"]) | set(view.get("kind_nouns", [])) | {w for w in view.get("place_words", []) if len(w) > 3}
    return sorted({tuple(CT.tokens(w)) for w in words}, key=len, reverse=True)


def _noun_ending(toks: list[str], j: int, seqs) -> int | None:
    """Start of a place noun that ends at token j, or None."""
    for sq in seqs:
        if j - len(sq) + 1 >= 0 and tuple(toks[j - len(sq) + 1:j + 1]) == sq:
            return j - len(sq) + 1
    return None


def _whole_place(toks: list[str], start: int) -> bool:
    """The noun phrase opening at `start` is the place itself: after a determiner or the sentence start, with only the listed
    adjectives (never 'upstairs', 'back', 'far end of' ...)."""
    i = start - 1
    while i >= 0 and toks[i] in _PLACE_ADJ:
        i -= 1
    return i < 0 or toks[i] in CT._DETS | {"this", "that", ",", ";", ":", "and", "but", "while", "as", "now", "when", "where"}


def emptiness(sent: str, view: dict) -> str | None:
    """'The common room is empty', 'the inn stands deserted', 'the whole market is empty of people', 'the empty tavern', 'only you
    and the silence', 'you are alone in the room', 'nobody is here', said while people are here."""
    if not view.get("people"):
        return None
    toks = CT.tokens(sent)
    q = sent.rstrip().endswith("?")
    seqs = _place_seqs(view)
    for e, t in enumerate(toks):
        if t not in _EMPTY:
            continue
        nxt = toks[e + 1] if e + 1 < len(toks) else ""
        if nxt in _EMPTY_EXC or (nxt == "of" and not set(toks[e + 2:e + 4]) & _EMPTY_OF) or CT.frame(toks, e, e + 1, q):
            continue
        j = e - 1                                           # predicative: [place] [verb] [adverbs] empty
        while j >= 0 and toks[j] in _EMPTY_ADV:
            j -= 1
        if j >= 0 and toks[j] in _EMPTY_VERBS and _noun_ending(toks, j - 1, seqs) is not None and _whole_place(toks, _noun_ending(toks, j - 1, seqs)):
            return f"{' '.join(toks[:e + 1][-5:])} while people are here"
        if e >= 1 and toks[e - 1] in {"the", "this"} and nxt and any(tuple(toks[e + 1:e + 1 + len(sq)]) == sq for sq in seqs if len(sq[0]) > 3 or len(sq) > 1):
            if tuple(toks[e + 1:e + 2]) != ("room",) and not (len(toks) > e + 2 and toks[e + 2] in {"upstairs", "above", "below", "beyond", "behind"}):
                return f"the empty {nxt} while people are here"     # 'the empty tavern' (not 'the empty room upstairs', not a generic 'empty room')
    for rx in _NONE_HERE:
        m = rx.search(sent)
        if m:
            k, e = _span(sent, m, toks)
            if not CT.frame(toks, k, e, q):
                return m.group(0)
    return None


def absent_role(sent: str, view: dict) -> str | None:
    """A role only one absent person holds, named as acting here ('the gate warden steps up to the bar')."""
    for role in view.get("absent_roles", []):
        if re.search(rf"\bthe {re.escape(role)}\b", sent, re.I) and CT.absent_claims(sent, f"the {role}"):
            return role
    return None


def time_light(sent: str, view: dict) -> tuple[str, str] | None:
    """(kind, detail): another part of the day, light that belongs to another part, a cloudless sky in other weather, a season that
    is not the season."""
    part = view.get("part") or ""
    toks = CT.tokens(sent)
    q = sent.rstrip().endswith("?")
    ok = {w for p in {part, *view.get("parts", [])} for w in CT.CR["part_words"].get(p, [])} | {p for p in {part, *view.get("parts", [])} if p}
    for tw, rxs in _TIME_PAT.items():
        if part and tw not in ok:
            for rx in rxs:
                m = rx.search(sent)
                if m and not CT.frame(toks, *_span(sent, m, toks), q):
                    return "wrong_time_of_day", f"{tw} at {part}"
    if part and not view.get("parts"):                      # a turn that crossed parts of the day may name the earlier one
        last = part.split()[-1]
        m = re.search(TM["denied"].replace("{P}", re.escape(last)), sent, re.I)
        if m and not CT.frame(toks, *_span(sent, m, toks), q):
            return "wrong_time_of_day", f"{last} said to be over at {part}"
        others = {w for w in toks if w in _OTHER_TIME} - ok
        if not others and not CT.frame(toks, 0, 1, q) and not set(toks) & set(TM["light_figure_before"]):
            bad = _NIGHT_LIGHT if part in TM["day_parts"] and part != "dawn" else _DAY_LIGHT if part in TM["night_parts"] else set()
            hit = next((t for t in toks if t in bad), None)
            if hit:
                return "wrong_time_of_day", f"{hit} at {part}"
    weather = view.get("weather") or ""
    if weather and weather not in WE["clear_ok_weather"]:
        for rx in _CLEAR:
            m = rx.search(sent)
            if m and not CT.frame(toks, *_span(sent, m, toks), q):
                return "wrong_weather", f"clear sky in {weather}"
    season = view.get("season") or ""
    if season and _SEASON_RES.search(sent):
        for s, rxs in _SEASON_PAT.items():
            if s == season or (season == "autumn" and s == "fall"):
                continue
            for rx in rxs:
                m = rx.search(sent)
                if m and not CT.frame(toks, *_span(sent, m, toks), q):
                    return "wrong_season", f"{s} in {season}"
    return None


def item_not_held(sent: str, view: dict, ground: set[str]) -> str | None:
    """The PC consumes, uses or gives away a thing, or calls it theirs ('your sword'), that canon does not give them and nothing
    in the scene names. The PC must be the clause's subject (or the possessor): an NPC eating bread, a loaf on a board, a sword on
    a wall assert nothing about the PC."""
    toks = CT.tokens(sent)
    q = sent.rstrip().endswith("?")
    held = {_ITEM_GROUP.get(w, w) for w in map(_stem, view.get("held", []))} | {_ITEM_GROUP.get(w, w) for w in view.get("held", [])}
    seen = {_ITEM_GROUP.get(w, w) for w in map(_stem, ground)} | {_ITEM_GROUP.get(w, w) for w in ground}
    for i, t in enumerate(toks):
        g = _ITEM_GROUP.get(t) or _ITEM_GROUP.get(_stem(t))
        if not g or g in held or g in seen or t in held:
            continue
        possessed = i >= 1 and toks[i - 1] == "your" or (i >= 2 and toks[i - 2] == "your" and toks[i - 1] not in {"own"} | CT._PREPS)
        used = False
        you = [j for j in range(i) if toks[j] == "you" and (j == 0 or toks[j - 1] in _OPEN)]
        if you:
            j0 = you[-1]
            gap = toks[j0 + 1:i]
            verb = next((k for k, x in enumerate(gap) if x in _CONSUME | _USE), None)
            if verb is not None and len(gap) <= 7 and not (set(gap) & {"of", "from"} and False):
                used = all(x in _GAP_WORDS or x in _CONSUME | _USE or x in {"into", "out", "up", "down", "back", "off", "over", "your", "own"} or x.endswith("ly") for x in gap)
        if not (possessed or used):
            continue
        start = max(0, i - 6)
        if CT.frame(toks, start, i + 1, q) or (i >= 1 and toks[i - 1] in {"no", "any", "without", "your"} and toks[i - 1] != "your"):
            continue
        return f"{t} (not held)"
    return None


def _named_people(sent: str, view: dict) -> list[dict]:
    low = sent.lower()
    out = []
    for p in view.get("people", []):
        forms = [n.lower() for n in p["names"]] + ([f"the {p['role']}"] if p.get("role") else [])
        if any(re.search(rf"(?<![\w'])(?:{re.escape(f)})(?![\w])", low) for f in forms):
            out.append(p)
    return out


def relation(sent: str, view: dict) -> str | None:
    """A person the PC never dealt with greets them as a friend; an enemy or rival embraces them. One person named."""
    who = _named_people(sent, view)
    if len(who) != 1:
        return None
    p = who[0]
    toks = CT.tokens(sent)
    q = sent.rstrip().endswith("?")
    rules = ([("familiar", _FAMILIAR)] if p["count"] == 0 else []) + ([("warm", _WARM)] if p["stage"] in RL["hostile_stages"] else [])
    for what, rxs in rules:
        for rx in rxs:
            m = rx.search(sent)
            if m and not CT.frame(toks, *_span(sent, m, toks), q):
                return f"{p['role'] or p['names'][0]}: {m.group(0)} ({'never met' if what == 'familiar' else p['stage']})"
    return None


def outcome(sent: str, view: dict) -> str | None:
    """The PC's attempt told against the committed band."""
    band = view.get("band")
    if not band or not re.search(r"\byou(?:r)?\b", sent, re.I):
        return None
    toks = CT.tokens(sent)
    q = sent.rstrip().endswith("?")
    rules = {"success": _FAILURE, "failure": _SUCCESS, "partial": _SUCCESS_X + _FAILURE_X}[band]
    for rx in rules:
        m = rx.search(sent)
        if not m:
            continue
        why = CT.frame(toks, *_span(sent, m, toks), q)
        if why and not (why == "reported" and toks[:1] == ["you"]):      # "You talk her down": the PC's own speech act is no report
            continue
        if True:
            return f"'{m.group(0)}' against a {band} band"
    return None


def location(sent: str, view: dict, ground: set[str]) -> str | None:
    kind = set(view.get("kind_nouns", [])) | set(view.get("place_words", [])) | ground
    toks = CT.tokens(sent)
    q = sent.rstrip().endswith("?")
    for i, t in enumerate(toks):
        if t not in _LOC_NOUNS or t in kind or _stem(t) in kind or toks[i - 1:i] not in (["the"], ["a"]):
            continue
        if toks[i - 2:i - 1] not in (["in"], ["inside"], ["within"]) or (toks[i + 1] if i + 1 < len(toks) else "") not in _LOC_AFTER:
            continue
        subj = " ".join(toks[max(0, i - 6):i - 2])
        if re.search(r"\byou (?:" + "|".join(LC["subject_verbs"]) + r")(?: \w+)?$", subj) and not CT.frame(toks, 0, i + 1, q):
            return f"in the {t}, which is not here"
    return None


def marks(sent: str, view: dict, ground: set[str] = frozenset()) -> str | None:
    """The place's established colour on a named part, said another colour ('the blue door' of a red door)."""
    canon = view.get("marks") or {}
    if not canon:
        return None
    toks = CT.tokens(sent)
    q = sent.rstrip().endswith("?")
    for i, t in enumerate(toks):
        n = _stem(t) if _stem(t) in canon else t if t in canon else None
        if n is None:
            continue
        col = next((c for c in toks[max(0, i - 2):i] if c in _COLOURS), None)
        pred = toks[i + 1:i + 4]
        if col is None and len(pred) >= 2 and pred[0] in CT._BE and i <= 3:     # "the door is green": the part is the subject
            col = next((c for c in pred[1:] if c in _COLOURS), None)
        if col is None or col == canon[n] or {"grey": "gray", "gray": "grey"}.get(col) == canon[n] or (col in ground and n in ground):
            continue                                        # the colour the scene's own beats and place card give is the contract's, never judged
        if set(toks[max(0, i - 3):i]) & _NOT_PLACE or (toks[i + 1:i + 2] == ["of"] and set(toks[i + 2:i + 5]) & _NOT_PLACE) \
                or (i + 1 < len(toks) and toks[i + 1] in _NOT_PLACE) or CT.frame(toks, max(0, i - 2), i + 1, q):
            continue
        return f"{col} {t}, established {canon[n]}"
    return None


def whole(sent: str, view: dict) -> str | None:
    """The PC, whom canon holds hurt, told whole ('unhurt', 'not a scratch'). Said of the PC only."""
    if not view.get("hurt") or not re.search(r"\byou(?:r)?\b", sent, re.I):
        return None
    toks = CT.tokens(sent)
    q = sent.rstrip().endswith("?")
    for rx in _WHOLE:
        m = rx.search(sent)
        if m and not CT.frame(toks, *_span(sent, m, toks), q) and not re.search(r"\b(?:good|other|left|right)\s+(?:hand|arm|leg)\b", sent, re.I) \
                and not re.search(r"\b(?:his|her|their|the \w+'s)\b", sent[max(0, m.start() - 30):m.start()], re.I):
            return m.group(0)
    return None


def check(segs: list[P.Segment], view: dict | None, *, grounding: str = "") -> list[P.Finding]:
    """Findings for model narration (narrate, texture, stop) that contradict the world snapshot. `grounding` is what the scene's
    beats, plans and context say (a thing they name is the contract's own). An empty or missing view checks nothing (a contract
    built without it, as by an old stored turn or a unit test)."""
    if not view or not view.get("pc"):
        return []
    ground = set(_words(grounding))
    out = []
    for i, s in enumerate(segs):
        if s.source != "model" or s.kind not in ("narrate", "texture", "stop"):
            continue
        for sent in P.sentences(P.unquoted(s.text)):
            if not sent.strip(" .!?"):
                continue
            hit: tuple[str, str] | None = None
            t = time_light(sent, view)
            if t:
                hit = t
            elif (d := emptiness(sent, view)):
                hit = ("presence_contradiction", d)
            elif (d := absent_role(sent, view)):
                hit = ("absent_person", d)
            elif (d := item_not_held(sent, view, ground)):
                hit = ("item_not_held", d)
            elif (d := relation(sent, view)):
                hit = ("relation_contradiction", d)
            elif (d := outcome(sent, view)):
                hit = ("outcome_contradiction", d)
            elif (d := location(sent, view, ground)):
                hit = ("location_contradiction", d)
            elif (d := marks(sent, view, ground)):
                hit = ("mark_contradiction", d)
            elif (d := whole(sent, view)):
                hit = ("condition_contradiction", d)
            if hit:
                kind, detail = hit
                sev = "block" if kind in BLOCK else "repair"
                out.append(P.Finding(kind, sev, i, detail, span=sent))
    return out
