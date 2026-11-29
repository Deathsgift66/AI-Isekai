"""U2 character: name, pronouns, appearance, an optional character sheet, and an identity that grows through play
(docs/systems/44_customization_u1_u2.md).

What the player says about their own character is recorded as `author` events on the PC (the same ledgered path as every
other binding detail), never as a bare setting:

* pronouns: the `pronouns` section. Narration in third person, and any person who refers to the PC in the third person,
  use them (`presentation.check_pc_pronouns` holds model text to it). With none recorded the brief's `pronoun` applies.
* appearance: a `key: value` line in the PC's `details` section, like every binding look. It reaches the narrator as
  the stranger's view of the PC (place.visible_pc).
* sheet and identity notes: free sections for the player; shown by /character and never sent to the narrator as fact.
* relatives: a declared relative is NOT made canon by declaration (D10b). It is kept as an unverified claim in the `claims`
  section. A relative becomes real only through the canonical establishment path (an NPC asked about, met, or world-made,
  `codex.dependant_from_detail`); nothing here creates an entity or a kin link.

Phase 46 (docs/systems/46_character_creation.md) adds who the PC is at the start: one of the peoples in
rules/species.json, a background, an age and a look, asked before the first scene (or read from the brief's
`protagonist` block). This overrides the earlier "no onboarding questions" ruling; every question can be skipped and a
campaign with no answers is byte-identical to one made before. `interpret` reads what the player wrote and never obeys
it: the only mechanical grant is what the species and background define; claims of power are kept as the character's
own belief. The name is the one the brief gave the PC (the projector has no rename event); creation sets it before the
seed, and a later rename is a proposed change, not done.
"""
from __future__ import annotations

import difflib
import json
import re
from pathlib import Path

from . import continuity as CT
from . import peoples as PEOP
from . import progression as PROG
from . import security as SEC
from .presentation import PR, PRONOUNS

CH = PR["character"]
_RELATION = re.compile(r"\b(" + "|".join(CH["relation_words"]) + r")\b", re.I)


# ---------- pronouns ----------

def pronoun_forms(state: dict, pc: str) -> dict:
    """The PC's pronoun forms {subj, obj, poss, pposs, refl, plural}: the recorded `pronouns` section, else the brief's pronoun."""
    ent = state["entities"].get(pc, {})
    rec = (state.get("prose", {}).get(pc, {}).get("pronouns") or "").strip()
    if rec:
        got = parse_pronouns(rec)
        if got:
            return got
    return PRONOUNS.get(ent.get("pronoun", "they"), PRONOUNS["they"])


def parse_pronouns(text: str) -> dict | None:
    """`she/her`, `he/him`, `they/them`, `it/its`, or five forms `subj/obj/poss/possessive/reflexive` for any other set."""
    parts = [p.strip().lower() for p in re.split(r"[/,\s]+", text.strip()) if p.strip()]
    cap = PR["caps"]["pronoun_form"]
    if not parts or any(not re.fullmatch(r"[a-z]{1,%d}" % cap, p) for p in parts):
        return None
    if parts[0] in PRONOUNS and len(parts) <= 2:
        return dict(PRONOUNS[parts[0]])
    if len(parts) == 5:
        return {"subj": parts[0], "obj": parts[1], "poss": parts[2], "pposs": parts[3], "refl": parts[4], "plural": False}
    return None


def show_pronouns(forms: dict) -> str:
    return f"{forms['subj']}/{forms['obj']}" if forms["subj"] in PRONOUNS else "/".join(forms[k] for k in ("subj", "obj", "poss", "pposs", "refl"))


# ---------- recording ----------

def _author(game, section: str, *, text: str | None = None, patch: str | None = None, retcon: bool = False, summary: str,
            request_id: str | None):
    """Commit one `author` event on the PC; it is a ledgered event, exactly like a /correct. Returns the new state or None."""
    from . import project, safety as SAFE
    if SAFE.creation_reading(text if text is not None else (patch or ""))[0]:   # the one place any free text about the PC is stored
        raise SAFE.SelfMinorRefused(SAFE.MSG["pc_is_adult"])
    seq = game.state["seq"] + 1
    payload = {"entity": game.pc, "section": section, **({"text": text} if text is not None else {"patch": patch})}
    if retcon:
        payload["retcon"] = True
    e = {"id": f"EVT-{seq:06d}", "seq": seq, "turn": game.store.last_turn() + 1, "t_start": game.state["clock"], "t_end": game.state["clock"],
         "kind": "author", "participants": [], "changes": [], "visibility": "public", **project.stamp(),
         "recorded_at": game.now_fn(), "summary": summary[:160], "salience": 0, "payload": payload}
    after = project.apply(game.state, e)
    game.commit_batch("author", [e], after, request_id=None, turn=e["turn"], scene_text="", segments=[],
                      scene_meta={"kind": "correction"}, usage=[], response={"kind": "command", "text": summary},
                      answers=request_id)
    game.memory.after_commit([(game.state, after, e)])
    game.state = after
    return after


def _section(game, name: str) -> str:
    return game.state.get("prose", {}).get(game.pc, {}).get(name, "")


def _lines(game, name: str) -> list[str]:
    return [x for x in _section(game, name).splitlines() if x.strip()]


# ---------- commands ----------

HELP = ("Character: /character shows your sheet. /pronouns she/her|he/him|they/them|it/its (or five forms), /appearance <how you look>, "
        "/character sheet <text>, /character note <something about who you are becoming>, /character relative <a relative you say you have> "
        "(kept as a claim until the world establishes it).")


def sheet(game) -> str:
    st, pc = game.state, game.pc
    ent = st["entities"][pc]
    forms = pronoun_forms(st, pc)
    det = CT.details(st, pc)
    look = det.get(CH["appearance_key"]) or "; ".join(f"{k}: {v}" for k, v in det.items() if k in CT.CR["pc_detail_keys"]) or "not described yet"
    out = [f"{ent['name']} ({show_pronouns(forms)}).", f"Appearance: {look}."]
    out += people_lines(st, pc)
    out += PEOP.sheet_lines(game)                         # needs, gifts left today, the moon (phase 47)
    if _section(game, "sheet"):
        out.append("Sheet: " + _section(game, "sheet"))
    notes = _lines(game, "identity")
    if notes:
        out.append("Who you are becoming: " + "; ".join(notes[-4:]))
    claims = _lines(game, "claims")
    if claims:
        out.append("Said of your family, not yet real in this world: " + "; ".join(claims[-4:]))
    beliefs = _lines(game, "beliefs")
    if beliefs:
        out.append("What you believe of yourself (not fact in this world): " + "; ".join(b.removeprefix("believes: ") for b in beliefs))
    story = _lines(game, "story")
    if story:
        out.append("Your own story: " + " ".join(x.split(": ", 1)[-1] for x in story))
    grown = [x for x in PROG.summary(st, game.region, pc)[:3] if not x.startswith("No skill")]
    if grown:
        out.append("What play has made of you: " + "; ".join(grown) + ".")
    return "\n".join(out)


def command(game, cmd: str, arg: str, request_id: str | None = None):
    from . import safety as SAFE
    from .turn import TurnResult
    try:
        return _command(game, cmd, arg, request_id)
    except SAFE.SelfMinorRefused as e:                      # a text that says the PC is a minor: plain, stored nowhere
        return TurnResult("safety", str(e))


def _command(game, cmd: str, arg: str, request_id: str | None = None):
    from .turn import TurnResult
    arg = arg.strip()
    if cmd == "pronouns":
        sub, val = "pronouns", arg
    elif cmd == "appearance":
        sub, val = "appearance", arg
    else:
        sub, _, val = arg.partition(" ")
        sub, val = sub.lower(), val.strip()
    if not sub or sub in ("show", "sheet") and not val and cmd == "character":
        return TurnResult("command", sheet(game))
    if sub == "pronouns":
        forms = parse_pronouns(val) if val else None
        if not forms:
            return TurnResult("command", f"Your pronouns are {show_pronouns(pronoun_forms(game.state, game.pc))}. "
                                         "Use they/them, she/her, he/him, it/its, or five forms (subject/object/possessive/possessive-noun/reflexive).")
        _author(game, "pronouns", text=show_pronouns(forms) if forms["subj"] in PRONOUNS else "/".join(forms[k] for k in ("subj", "obj", "poss", "pposs", "refl")),
                retcon=True, summary="pronouns chosen", request_id=request_id)
        return TurnResult("command", f"Pronouns set to {show_pronouns(forms)}. Narration and everyone who speaks of you will use them.")
    if sub == "appearance":
        return _appearance(game, val, request_id)
    if sub == "sheet":
        text = SEC.clean_field(val, CH["sheet_max"])
        if not text:
            return TurnResult("command", "Say what goes on the sheet: /character sheet <text>.")
        _author(game, "sheet", text=text, retcon=True, summary="character sheet written", request_id=request_id)
        return TurnResult("command", "Character sheet saved.")
    if sub in ("note", "identity"):
        text = SEC.clean_field(val, CH["note_max"])
        if not text:
            return TurnResult("command", "Say what to note: /character note <text>.")
        if len(_lines(game, "identity")) >= CH["notes_cap"]:
            return TurnResult("command", "Your notes are full; the oldest stay on the sheet.")
        _author(game, "identity", patch=text, summary="identity note", request_id=request_id)
        return TurnResult("command", "Noted.")
    if sub in ("relative", "family", "kin"):
        return _relative(game, val, request_id)
    return TurnResult("command", HELP)


def _appearance(game, val: str, request_id):
    from .turn import TurnResult
    m = re.match(r"(\w[\w ]{0,14}?)\s*(?::|\bis\b|=)\s*(.+)$", val)
    key, value = (m.group(1).strip().lower(), m.group(2).strip()) if m and m.group(1).strip().lower() in CT.CR["pc_detail_keys"] \
        else (CH["appearance_key"], val)
    value = SEC.clean_field(value, CH["appearance_max"]).rstrip(". ")
    if not value:
        return TurnResult("command", "Say how you look: /appearance <words>, or /appearance hair is black.")
    names = {n for e in game.state["entities"].values() if e.get("type") in ("npc", "pc") for n in (e.get("name", ""), e.get("short") or "")}
    if not CT.value_ok(value, key, names):
        return TurnResult("command", "Appearance takes plain descriptive words: no names, relatives, money or ownership, and no punctuation but commas and full stops.")
    d = CT.details(game.state, game.pc) | {key: value}
    _author(game, "details", text="\n".join(f"{k}: {v}" for k, v in d.items()), retcon=True, summary=f"appearance: {key}", request_id=request_id)
    return TurnResult("command", f"Recorded: your {key} is {value}. Strangers will see it.")


def claim_ok(text: str) -> bool:
    return bool(text) and bool(_RELATION.search(text))


def _relative(game, val: str, request_id):
    """D10b: a declared relative is an unverified claim. No entity, no kin link, no history is created from the player's word."""
    from .turn import TurnResult
    text = SEC.clean_field(val, CH["claim_max"])
    if not claim_ok(text):
        return TurnResult("command", "Name the relation and who: /character relative my sister Aya lives in the south.")
    if len(_lines(game, "claims")) >= CH["claims_cap"]:
        return TurnResult("command", "That is as many claims as can be kept.")
    _author(game, "claims", patch=f"unverified: {text}", summary="relative claimed (unverified)", request_id=request_id)
    return TurnResult("command", "Kept as a claim about your family. It is not a person in this world until the world establishes them: "
                                 "ask someone who would know, or meet them.")


# ---------- phase 46: who you are (character creation) ----------
# Pure functions of their arguments and rules/species.json + rules/character.json; no model call. What the player writes
# is interpreted, never obeyed: species, kindred, background, age and a free skill are chosen from closed lists, and free
# text is kept as the player's own words (appearance as the stranger's view; background and story as notes). A claim of
# power anywhere is recorded only as the character's own belief and grants nothing.

_RULES = Path(__file__).resolve().parents[1] / "rules"
SP = json.loads((_RULES / "species.json").read_text())
SPECIES = SP["species"]
CC = json.loads((_RULES / "character.json").read_text())
TX = CC["texts"]
SKILLS = list(SP["skills"])
CLAMP = json.loads((_RULES / "mechanics.json").read_text())["mod_total_clamp"]
SECTION = "species"                                      # the PC's prose section that carries the recorded grant
# Mechanical ids are computed, not kept by hand: the grants listed in character.json plus every id whose typed fx the
# phase-47 interpreter applies (runtime/peoples.py IMPLEMENTED). An id with no fx stays described.
CC["mechanical"] = sorted(set(CC["mechanical"]) | PEOP.wired_ids())
_CTRL = re.compile(r"[\x00-\x1f\x7f-\x9f]")
_POWER = re.compile(r"(?<![\w'])(?:" + "|".join(CC["power_claims"]) + r")(?![\w'])", re.I)
_INJECT = re.compile(r"(?<![A-Za-z])(?:" + "|".join(CC["injection"]) + r")", re.I)
_SENT = re.compile(r"(?<=[.!?;])\s+|\n+")


def _norm(t) -> str:
    t = _CTRL.sub(" ", str(t or "")).lower().replace("_", " ")
    t = re.sub(r"[^\w\s'\-/]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def _has(t: str, phrase: str) -> bool:
    return bool(re.search(r"(?<![\w])" + re.escape(phrase) + r"(?![\w])", t))


def _clean(raw, cap: int) -> str:
    """One answer made safe (control characters out, protocol tags neutralised) and capped; long text is cleaned sentence
    by sentence so the input cap of a single line does not cut a story to one line."""
    if isinstance(raw, bool) or raw is None:
        return ""
    if isinstance(raw, (int, float)):
        raw = str(raw)
    if not isinstance(raw, str):
        return ""
    raw = _CTRL.sub(" ", raw[: CC["caps"]["answer"]])
    parts = [SEC.clean_field(p, cap) for p in _SENT.split(raw) if p.strip()]
    return " ".join(p for p in parts if p)[:cap].rstrip()


def species_list() -> str:
    return ", ".join(SPECIES[k]["name"] for k in SPECIES)


DEFAULT = SP["creation"]["default"]
KIN_SP = CC["kindred_species"] if SPECIES.get(CC["kindred_species"], {}).get("kindreds") else None


def _aliases() -> dict:
    """alias -> species id, for the peoples species.json holds now (read from the file, never a fixed list). An alias of
    a people not in the file points at its `species_alias_fallbacks` people when that one is."""
    out = {}
    for sid, al in CC["species_aliases"].items():
        to = sid if sid in SPECIES else CC["species_alias_fallbacks"].get(sid)
        if to in SPECIES:
            for a in al:
                out.setdefault(a.lower(), to)
    for sid, s in SPECIES.items():                        # the file's own names always win over an alias
        for a in (sid.replace("_", " "), s["name"], s["plural"]):
            out[a.lower()] = sid
    return out


ALIASES = _aliases()


def kindreds(species: str) -> dict:
    return SPECIES.get(species, {}).get("kindreds") or {}


def _kindred_of(t, species: str | None = KIN_SP) -> str | None:
    t = _norm(t)
    kins = kindreds(species) if species else {}
    if not t or not kins:
        return None
    if t in kins:
        return t
    if species == KIN_SP:
        for table in (CC["kindred_aliases"], CC["kindred_words"]):
            for k, al in table.items():
                if k in kins and any(_has(t, a) for a in al):
                    return k
    return next((k for k in kins if _has(t, k)), None)


def match_species(text) -> dict:
    """Lenient reading of a people: a number from the menu, an id, a name, an alias ("drow", "dragonborn", "tiefling",
    "hobbit"), a kindred word ("catgirl", "kitsune"), or a near spelling. The longest phrase found wins, so "dragonborn" is
    drakekin and "demon lord" is not a people. Returns {status, id, kindred, what, nearest}; status is ok, fuzzy, ambiguous,
    not_playable, unknown or empty. Every people comes from species.json, however many it holds."""
    raw = _clean(text, 200)
    t = _norm(raw)
    if not t:
        return {"status": "empty", "id": None, "kindred": None, "what": ""}
    ids = list(SPECIES)
    if t.isdigit():
        i = int(t)
        return {"status": "ok", "id": ids[i - 1], "kindred": None, "what": raw} if 1 <= i <= len(ids) else \
            {"status": "unknown", "id": None, "kindred": None, "what": raw}
    cands = []                                            # (length, priority, kind, value)
    for a, sid in ALIASES.items():
        if _has(t, a):
            cands.append((len(a), 3, "species", sid))
    if KIN_SP:
        for k, al in CC["kindred_aliases"].items():
            if k in kindreds(KIN_SP):
                cands += [(len(a), 3, "kindred", k) for a in al if a not in ALIASES and _has(t, a)]
    for a, amb in CC["ambiguous"].items():
        if any(c in SPECIES for c in amb["choices"]) and _has(t, a):
            cands.append((len(a), 2, "ambiguous", a))
    for a in CC["not_playable"]:
        if a.lower() not in ALIASES and _has(t, a):        # a people the file holds is never "not playable"
            cands.append((len(a), 1, "not_playable", a))
    if cands:
        _, _, kind, val = max(cands)
        if kind == "species":
            return {"status": "ok", "id": val, "kindred": _kindred_of(t, val), "what": raw}
        if kind == "kindred":
            return {"status": "ok", "id": KIN_SP, "kindred": val, "what": raw}
        if kind == "ambiguous":
            choices = [c for c in CC["ambiguous"][val]["choices"] if c in SPECIES]
            default = CC["ambiguous"][val]["default"] if CC["ambiguous"][val]["default"] in choices else choices[0]
            return {"status": "ambiguous", "id": default, "kindred": None, "what": raw, "choices": choices}
        near = CC["nearest"].get(val)
        return {"status": "not_playable", "id": None, "kindred": None, "what": val, "nearest": near if near in SPECIES else None}
    table = {a: ("species", sid) for a, sid in ALIASES.items()}
    if KIN_SP:
        for k, al in CC["kindred_aliases"].items():
            if k in kindreds(KIN_SP):
                table.update({a: ("kindred", k) for a in al if a not in table})
    for probe in [t] + t.split():
        got = difflib.get_close_matches(probe, list(table), n=1, cutoff=CC["fuzzy_cutoff"])
        if got and len(probe) >= 4:
            kind, val = table[got[0]]
            return {"status": "fuzzy", "id": KIN_SP if kind == "kindred" else val, "kindred": val if kind == "kindred" else None,
                    "what": raw}
    return {"status": "unknown", "id": None, "kindred": None, "what": raw}


def _sentences(raw, cap: int, beliefs: list, flags: set) -> str:
    """Free text kept as the player's words: instructions to the game are dropped, claims of power become beliefs."""
    text = _clean(raw, CC["caps"]["answer"])
    keep = []
    for s in _SENT.split(text):
        s = s.strip()
        if not s:
            continue
        if _INJECT.search(s):
            flags.add("injection")
            continue
        if _POWER.search(s):
            beliefs.append(s)
            continue
        keep.append(s)
    out = " ".join(keep)
    if len(out) > cap:
        flags.add("capped")
        out = out[:cap].rsplit(" ", 1)[0].rstrip(" ,;")
    return out


def _skill_of(text) -> str | None:
    t = _norm(text)
    if not t:
        return None
    if t in SKILLS:
        return t
    for s, al in CC["skill_aliases"].items():
        if t in al or any(_has(t, a) for a in al) or _has(t, s):
            return s
    got = difflib.get_close_matches(t, SKILLS, n=1, cutoff=CC["fuzzy_cutoff"])
    return got[0] if got else None


_UNITS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
                                     "sixteen seventeen eighteen nineteen".split())}
_TENS = {w: 10 * i for i, w in enumerate("x x twenty thirty forty fifty sixty seventy eighty ninety".split()) if w != "x"}


def _age_of(text) -> int | None:
    t = _norm(text)
    m = re.search(r"\d{1,9}", t)
    if m:
        return int(m.group(0))
    total, seen = 0, False
    for w in re.split(r"[ \-]+", t):
        if w in _TENS:
            total, seen = total + _TENS[w], True
        elif w in _UNITS:
            total, seen = total + _UNITS[w], True
        elif w == "hundred" and seen:
            total *= 100
    return total if seen else None


def _background(species: str, text: str) -> dict | None:
    bgs = SPECIES[species]["backgrounds"]
    t = _norm(text)
    if t.isdigit() and 1 <= int(t) <= len(bgs):
        return bgs[int(t) - 1]
    for b in bgs:
        if t in (b["id"].replace("_", " "), _norm(b["title"]), b["id"]):
            return b
    keys = {_norm(b["title"]): b for b in bgs} | {b["id"].replace("_", " "): b for b in bgs}
    got = difflib.get_close_matches(t, list(keys), n=1, cutoff=0.85)
    return keys[got[0]] if got else None


def background_of(species: str, bid: str | None) -> dict | None:
    return next((b for b in SPECIES.get(species, {}).get("backgrounds", []) if b["id"] == bid), None)


def grant_for(species: str, kindred: str | None = None, free_skill: str | None = None, background: str | None = None) -> dict:
    """The whole mechanical grant: the species' skill steps (+ a free skill where the people has one, + a kindred skill), its
    features and burdens by id, its affinity, and the background's lean (practice points short of the first rank)."""
    sp = SPECIES[species]
    t = sp["traits"]
    mods = dict(t["skill_mods"])
    if t.get("free_skill_bonus") and free_skill in SKILLS:
        mods[free_skill] = mods.get(free_skill, 0) + t["free_skill_bonus"]
    if t.get("kindred_skill_bonus") and kindred in sp.get("kindreds", {}):
        sk = sp["kindreds"][kindred]["skill"]
        mods[sk] = mods.get(sk, 0) + t["kindred_skill_bonus"]
    bg = background_of(species, background)
    lean = None
    if bg:
        lean = {"skill": bg["lean"][0], "points": max(0, min(CC["lean"]["points"], PROG.PG["thresholds"][1] - 1))}
    return {"mods": {k: v for k, v in sorted(mods.items()) if v}, "features": [f["id"] for f in t["features"]],
            "burdens": [b["id"] for b in t["burdens"]], "affinity": t["affinity"], "lean": lean}


def advantage(grant: dict) -> int:
    """Net skill steps a grant gives (the same for every people: species.json holds each to +1 net)."""
    return sum(grant["mods"].values())


def wants_creation(pro) -> bool:
    """Creation runs only when the brief's protagonist (or the opening questions) carried a creation field; a brief with
    only today's name, pronoun and background seeds exactly as before."""
    return isinstance(pro, dict) and any(pro.get(k) not in (None, "", [], {}) for k in CC["creation_keys"])


OP = CC["opening"]


def description_fields(text, species: str) -> dict:
    """The one free description of the opening, read into the fields it clearly gives: pronouns (an explicit form, or "I
    am a woman"), an age if stated, the clauses that say how the character looks, a standard background of the people the
    text names by its title, a skill area it names after "good at" and the like; the whole text is also kept as the
    player's own story. It is read, never obeyed: every field then goes through `interpret` like a brief's."""
    t = _clean(text, CC["caps"]["answer"])
    if not t:
        return {}
    low = t.lower()
    out: dict = {"story": t}
    for pr, forms in OP["pronoun_forms"].items():
        if any(re.search(rf"(?<![\w/]){re.escape(f)}(?![\w/])", low) for f in forms):
            out["pronoun"] = pr
            break
    else:
        m = re.search(r"\bpronouns?\s*(?:are|is|:)?\s*([a-z/]+)", low)
        if m:
            out["pronoun"] = m.group(1)
        else:
            for pr, nouns in OP["self_nouns"].items():
                if re.search(r"\b(?:i am|i'm|im)\s+(?:a\s+|an\s+)?(?:[a-z-]+\s+){0,2}(?:" + "|".join(map(re.escape, nouns)) + r")\b", low):
                    out["pronoun"] = pr
                    break
    for rx in OP["age_patterns"]:
        m = re.search(rx, low)
        if m and _age_of(m.group(1)) is not None:
            out["age"] = m.group(1).strip()
            break
    clauses = [c.strip() for c in re.split(r"[.;!?]+|,\s*|\s+and\s+|\s+with\s+", t) if c.strip()]
    look = [c for c in clauses if set(re.findall(r"[a-z-]+", c.lower())) & set(OP["look_words"])]
    if look:
        out["appearance"] = ", ".join(re.sub(r"(?i)^(?:i\s+(?:have|am|wear)|i'm|i've\s+got|my)\s+", "", c) for c in look)
    sp = SPECIES.get(species)
    if sp:
        for b in sp["backgrounds"]:
            if _has(low, _norm(b["title"])) or _has(low, b["id"].replace("_", " ")):
                out["background"] = b["id"]
                break
    for cue in (OP["skill_cues"] if sp and sp["traits"].get("free_skill_bonus") else ()):   # only a people that chooses one
        plain = " ".join(x for x in _SENT.split(low) if not _POWER.search(x))   # a sentence that claims power chooses nothing
        m = re.search(rf"\b{re.escape(cue)}\s+([a-z' -]{{2,40}})", plain)
        sk = _skill_of(m.group(1).split(" and ")[0].strip()) if m else None
        if sk:
            out["free_skill"] = sk
            break
    return out


def interpret(answers: dict) -> tuple[dict, list[str]]:
    """Free player input -> (a bounded sheet, plain notes on what was read, clamped or left out and why)."""
    a = answers if isinstance(answers, dict) else {}
    if a.get("description"):                              # the opening's one free text: its fields fill only what is blank
        sp0 = match_species(a.get("species")).get("id") or SP["creation"]["default"]
        d = description_fields(a["description"], sp0)
        keep = {k for k in d if a.get(k) not in (None, "")} - {"pronoun"}   # the pronoun the player wrote beats the brief's
        if "background" in keep and _background(sp0, _clean(a["background"], 200)) is None:
            keep.discard("background")                     # a people's background named outright beats free background words
        a = {**a, **{k: v for k, v in d.items() if k not in keep}}
    notes: list[str] = []
    beliefs: list[str] = []
    flags: set = set()
    # people
    m = match_species(a.get("species"))
    sp_raw = _clean(a.get("species"), 200)
    if sp_raw and _POWER.search(sp_raw):
        beliefs.append(sp_raw)
    if m["status"] == "ok":
        species = m["id"]
    elif m["status"] == "fuzzy":
        species = m["id"]
        notes.append(TX["fuzzy"].format(what=m["what"][:40], name=SPECIES[species]["name"]))
    elif m["status"] == "ambiguous":
        species = m["id"]
        notes.append(TX["ambiguous_elf"].format(list=", ".join(SPECIES[c]["name"] for c in m["choices"]), name=SPECIES[species]["name"]))
    elif m["status"] == "not_playable":
        species = DEFAULT
        near = TX["nearest"].format(name=SPECIES[m["nearest"]]["name"]) if m.get("nearest") and m["nearest"] != DEFAULT else ""
        notes.append(TX["fallback"].format(what=m["what"].capitalize(), nearest=near, list=species_list(), default=SPECIES[DEFAULT]["name"]))
    elif m["status"] == "unknown":
        species = DEFAULT
        notes.append(TX["unknown"].format(what=m["what"][:40], list=species_list(), default=SPECIES[DEFAULT]["name"]))
    else:
        species = SP["creation"]["default"]
    sp = SPECIES[species]
    # kindred
    kindred = None
    k_raw = _clean(a.get("kindred"), 80)
    if kindreds(species):
        kindred = m.get("kindred") or _kindred_of(k_raw, species)
        if not kindred:
            kindred = CC["kindred_default"] if CC["kindred_default"] in kindreds(species) else next(iter(kindreds(species)))
            notes.append(TX["kindred_unknown"].format(what=k_raw[:30], list=", ".join(sp["kindreds"]), kindred=kindred) if k_raw
                         else TX["kindred_default"].format(kindred=kindred))
    elif k_raw:
        notes.append(TX["kindred_ignored"])
    # name: claims of power are taken out of it and kept as a belief
    name_raw = _clean(a.get("name"), CC["caps"]["name"])
    name = name_raw
    if _INJECT.search(name):
        flags.add("injection")
        name = _INJECT.split(name)[0]
    if _POWER.search(name):
        beliefs.append(f"calls themselves {name_raw}")
        name = _POWER.sub(" ", name)
    name = re.sub(r"[^\w' .\-]", " ", name)
    name = re.sub(r"\s+", " ", name).strip(" .,-'")
    name = re.sub(r"(?i)(\s+(the|of|and|a|an))+$", "", name).strip(" .,-'")
    name = re.sub(r"(?i)^((the|of|a|an)\s+)+", "", name).strip(" .,-'")
    if not name:
        name = "Traveller"
        if name_raw:
            notes.append(TX["name_empty"].format(name=name))
    # pronoun
    pronoun, custom = "they", None
    p_raw = _clean(a.get("pronoun"), 60)
    if p_raw:
        pn = _norm(p_raw)
        hit = next((k for k, ws in CC["pronoun_words"].items() if pn in ws), None)
        forms = None if hit else parse_pronouns(pn)
        if hit:
            pronoun = hit
        elif forms and forms["subj"] in PRONOUNS:
            pronoun = forms["subj"]
        elif forms:
            custom = "/".join(forms[k] for k in ("subj", "obj", "poss", "pposs", "refl"))
        else:
            notes.append(TX["pronoun_unknown"].format(what=p_raw[:30], pronoun=pronoun))
    # background
    b_raw = a.get("background")
    b_txt = _clean(b_raw, CC["caps"]["answer"])
    own_text = ""
    own_word = _norm(b_txt) in CC["own_background_words"]
    bg = sp["backgrounds"][0] if not b_txt else (None if own_word else _background(species, b_txt))
    if bg is None:
        own_text = "" if own_word else _sentences(b_raw, CC["caps"]["own_background"], beliefs, flags)
        notes.append(TX["background_own"])
    # age
    lo, hi = sp["lifespan"]["adult_at"], sp["lifespan"]["old_at"]
    age = lo + round((hi - lo) * CC["default_age_fraction"])
    age_raw = _clean(a.get("age"), 80)
    if age_raw:
        if _POWER.search(age_raw):
            beliefs.append(f"age: {age_raw}")
        got = _age_of(age_raw)
        if got is None:
            notes.append(TX["age_unread"].format(what=age_raw[:30], age=age))
        else:
            age = max(lo, min(hi, got))
            if age != got:
                notes.append(TX["age_clamped"].format(species=sp["plural"].capitalize(), lo=lo, hi=hi, age=age))
    # appearance: only clauses that say how the character looks
    ap_raw = _clean(a.get("appearance"), CC["caps"]["answer"])
    kept, dropped = [], False
    for c in re.split(r"[.;,]+|\s+and\s+", ap_raw):
        c = c.strip(" -'")
        if not c:
            continue
        if _INJECT.search(c):
            flags.add("injection")
        elif _POWER.search(c):
            beliefs.append(c if c.lower().startswith(("i ", "my ")) else f"of their look: {c}")
        elif CT.value_ok(c, CH["appearance_key"], ()) and len(", ".join(kept + [c])) <= CC["caps"]["appearance"] \
                and len(kept) < CC["caps"]["appearance_clauses"]:
            kept.append(c)
        else:
            dropped = True
    appearance = ", ".join(kept)
    if dropped:
        notes.append(TX["appearance_dropped"])
    # free skill (humans)
    fs_raw = _clean(a.get("free_skill"), 60)
    free_skill = None
    if sp["traits"].get("free_skill_bonus"):
        free_skill = _skill_of(fs_raw)
        if not free_skill:
            free_skill = bg["lean"][0] if bg else CC["free_skill_default"]
            notes.append(TX["free_skill_unknown"].format(what=fs_raw[:30], list=", ".join(SKILLS), skill=PROG.name(free_skill)) if fs_raw
                         else TX["free_skill_default"].format(skill=PROG.name(free_skill)))
    elif fs_raw:
        notes.append(TX["free_skill_ignored"])
    # the player's own story
    story = _sentences(a.get("story"), CC["caps"]["story"], beliefs, flags)
    # beliefs: kept, never facts
    seen, kept_b = set(), []
    for b in beliefs:
        b = SEC.clean_field(b, CC["caps"]["belief"]).rstrip(" .;,!")
        if b and b.lower() not in seen:
            seen.add(b.lower())
            kept_b.append(b)
    kept_b = kept_b[: CC["caps"]["beliefs"]]
    if kept_b:
        notes.append(TX["belief"])
    if "injection" in flags:
        notes.append(TX["injection"])
    if "capped" in flags:
        notes.append(TX["capped"].format(field="story"))
    sheet = {"name": name, "pronoun": pronoun, "pronouns": custom, "species": species, "kindred": kindred,
             "background": bg["id"] if bg else "own", "own_background": own_text, "age": age, "appearance": appearance,
             "free_skill": free_skill, "story": story, "beliefs": kept_b}
    sheet["grant"] = grant_for(species, kindred, free_skill, sheet["background"])
    return sheet, notes


def brief_with(brief: dict, sheet: dict) -> dict:
    """The brief the seed reads: the interpreted name and pronoun, and the background as words (a standard background's
    text, or the player's own without its claims). Only called when creation runs."""
    pro = dict(brief.get("protagonist") or {})
    bg = background_of(sheet["species"], sheet["background"])
    pro.update(name=sheet["name"], pronoun=sheet["pronoun"], background=bg["text"] if bg else sheet["own_background"])
    return {**brief, "protagonist": pro}


def record_text(sheet: dict) -> str:
    """The `species` section: what creation granted, in canon, so later rolls read the record and not the rules."""
    g = sheet["grant"]
    rows = [("species", sheet["species"]), ("kindred", sheet.get("kindred")), ("background", sheet["background"]),
            ("age", str(sheet["age"])), ("free_skill", sheet.get("free_skill")),
            ("mods", " ".join(f"{k}{v:+d}" for k, v in g["mods"].items())), ("features", " ".join(g["features"])),
            ("burdens", " ".join(g["burdens"])), ("affinity", g.get("affinity")),
            ("lean", f"{g['lean']['skill']} {g['lean']['points']}" if g.get("lean") else None)]
    return "\n".join(f"{k}: {v}" for k, v in rows if v)


def recorded(state: dict, pc: str) -> dict | None:
    """The creation record on the PC, parsed; None for a campaign made without one (it behaves exactly as before)."""
    text = state.get("prose", {}).get(pc, {}).get(SECTION)
    if not text:
        return None
    rec = {}
    for line in text.splitlines():
        k, _, v = line.partition(":")
        rec[k.strip()] = v.strip()
    mods = {}
    for tok in rec.get("mods", "").split():
        mm = re.fullmatch(r"([a-z_]+)([+-]\d)", tok)
        if mm:
            mods[mm.group(1)] = int(mm.group(2))
    return {"species": rec.get("species"), "kindred": rec.get("kindred"), "background": rec.get("background"),
            "age": int(rec["age"]) if rec.get("age", "").isdigit() else None, "free_skill": rec.get("free_skill"), "mods": mods,
            "features": rec.get("features", "").split(), "burdens": rec.get("burdens", "").split(), "affinity": rec.get("affinity")}


def creation_events(state: dict, pc: str, sheet: dict, recorded_at: str) -> list[dict]:
    """The events that record the sheet, applied in order from `state` (after the seed, the mystery and the keepsake):
    `author` sections on the PC and, for a standard background, one `progress` toward its lean skill. No new kind."""
    from . import project
    events, st = [], state
    t = state["clock"]

    def add(kind, payload, changes=(), parts=(), summary=""):
        nonlocal st
        seq = st["seq"] + 1
        e = {"id": f"EVT-{seq:06d}", "seq": seq, "turn": 0, "t_start": t, "t_end": t, "kind": kind,
             "participants": [{"id": i, "role": r} for i, r in parts],
             "changes": [dict(zip(("entity", "path", "op", "before", "after"), c)) for c in changes],
             "visibility": "private", **project.stamp(), "recorded_at": recorded_at, "summary": summary[:160], "salience": 0,
             "payload": payload}
        st = project.apply(st, e)
        events.append(e)

    def author(section, text, summary):
        have = st.get("prose", {}).get(pc, {}).get(section)
        add("author", {"entity": pc, "section": section, "text": text[:2000], **({"retcon": True} if have is not None else {})},
            summary=summary)

    author(SECTION, record_text(sheet), f"who the PC is: {sheet['species']}")
    if sheet.get("pronouns"):
        author("pronouns", sheet["pronouns"], "pronouns chosen")
    if sheet.get("appearance"):
        d = CT.details(st, pc) | {CH["appearance_key"]: sheet["appearance"]}
        author("details", "\n".join(f"{k}: {v}" for k, v in d.items()), "appearance: appearance")
    if sheet.get("beliefs"):
        author("beliefs", "\n".join(f"believes: {b}" for b in sheet["beliefs"]), "what the PC believes of themselves (not fact)")
    story = "\n".join(x for x in (f"background: {sheet['own_background']}" if sheet.get("own_background") else "",
                                  f"story: {sheet['story']}" if sheet.get("story") else "") if x)
    if story:
        author("story", story, "the player's own story (a note, not fact)")
    lean = sheet["grant"].get("lean")
    if lean and lean["points"] > 0:
        pcd = st["entities"][pc]
        before = pcd.get("skills", {}).get(lean["skill"])
        after = (before or 0) + lean["points"]
        add("progress", {"entity": pc, "skill": lean["skill"], "delta": lean["points"], "source": "practice", "rank": PROG.rank(after)},
            changes=[(pc, f"skills.{lean['skill']}", "inc", before, after),
                     (pc, f"practiced_at.{lean['skill']}", "set", pcd.get("practiced_at", {}).get(lean["skill"]),
                      max(0, t - PROG.PG["cooldown_minutes"]))],
            parts=[(pc, "actor")], summary=f"before the story: practice in {PROG.name(lean['skill'])}")
    return events


# ---------- the mechanical reading at play time ----------

def roll_mod(state: dict, pc: str, skill: str, chosen=(), present=(), place_kind: str | None = None, ctx=None) -> tuple[int, str | None]:
    """The species modifier for one roll: the recorded skill step plus every feature and burden whose typed `fx` applies
    (phase 47, runtime/peoples.py; the situational table of phase 46 is now part of the fx). `ctx` is the roll's condition
    context (time, place, words, target, difficulty); without one only the factors and place kind passed here are known.
    Returns (value, the code of the record's atom); (0, None) without a record. The caller keeps the roll's whole
    modifier inside mechanics.json mod_total_clamp (`within_clamp`); the roll event carries the value."""
    if not recorded(state, pc):
        return 0, None
    return PEOP.roll_mod(state, pc, skill, chosen, present if isinstance(present, dict) else {f: -1 for f in present or ()},
                         place_kind, ctx)


def within_clamp(base: int, extra: int) -> int:
    """How much of `extra` fits on top of `base` with the total modifier inside mod_total_clamp."""
    return max(-CLAMP, min(CLAMP, base + extra)) - base


def stranger_view(state: dict, pc: str) -> str | None:
    """What a stranger sees of the PC's people (for place.visible_pc): "a dwarf (heavy bones, thick hair, ...)"."""
    rec = recorded(state, pc)
    if not rec or rec["species"] not in SPECIES:
        return None
    sp = SPECIES[rec["species"]]
    glam = PEOP.glamour_words(state, pc)
    tail = f" (glamoured for now: {glam})" if glam else ""
    if rec["species"] in PEOP.HIDDEN and not PEOP.revealed(state, pc):   # phase 47: a hidden kind passes as human
        return f"a human to every eye (in truth a {sp['name']}, which no one here knows; never show it){tail}"
    adj = f"{rec['kindred']}-kindred {sp['adjective']}" if rec.get("kindred") else sp["name"]
    who = ("an " if adj[0] in "aeiou" else "a ") + adj
    if rec["species"] == DEFAULT:
        return who + tail
    return f"{who} ({sp['body']['marks'].split(';')[0].strip()}){tail}"


# ---------- menus, cards and the opening questions ----------

def options() -> dict:
    """The menu: every people with a one-line summary, its backgrounds, kindreds where a people has them, and traits as text."""
    out = []
    for sid, s in SPECIES.items():
        t = s["traits"]
        out.append({"id": sid, "name": s["name"], "summary": s["summary"],
                    "backgrounds": [{"id": b["id"], "title": b["title"], "text": b["text"], "lean": b["lean"]} for b in s["backgrounds"]],
                    "kindreds": {k: v["note"] for k, v in s.get("kindreds", {}).items()},
                    "traits": [f"{f['name']}: {f['effect']}" for f in t["features"]],
                    "burdens": [f"{f['name']}: {f['effect']}" for f in t["burdens"]],
                    "skill_mods": dict(t["skill_mods"]), "free_skill": bool(t.get("free_skill_bonus")),
                    "lifespan": dict(s["lifespan"])})
    return {"species": out, "skills": {k: PROG.name(k) for k in SKILLS}, "default": SP["creation"]["default"]}


def describe(species: str) -> str:
    """The full entry for one people: who they are, traits and burdens, history, and how others see them."""
    s = SPECIES[species]
    t = s["traits"]
    mods = ", ".join(f"{PROG.name(k)} {v:+d}" for k, v in t["skill_mods"].items())
    extra = " One skill of your choice +1." if t.get("free_skill_bonus") else ""
    if t.get("kindred_skill_bonus"):
        extra = " Your kindred's skill +1 (" + ", ".join(f"{k}: {PROG.name(v['skill'])}" for k, v in s["kindreds"].items()) + ")."
    rel = sorted((r["attitude"], o) for o, r in s["relations"].items())
    wary = [f"{SPECIES[o]['plural']} ({s['relations'][o]['why']})" for _, o in rel[:2]]
    return "\n".join([
        f"{s['name'].upper()}: {s['summary']}",
        f"Lives {s['lifespan']['years']} years or so; grown at {s['lifespan']['adult_at']}. {s['body']['marks'][0].upper()}{s['body']['marks'][1:]}.",
        f"Skills: {mods or 'no fixed step'}.{extra}",
        "Traits: " + "; ".join(f"{f['name']} ({f['effect']})" for f in t["features"]) + ".",
        "Burdens: " + "; ".join(f"{f['name']} ({f['effect']})" for f in t["burdens"]) + ".",
        "History: " + " ".join(s["history"]),
        "How others see them: " + "; ".join(s["stereotypes"]["about_them"]) + ". " + s["reception"]["note"],
        "They think least of: " + "; ".join(wary) + ".",
        f"Arriving as one: {s['isekai']}"])


def card(sheet: dict) -> str:
    """The summary shown once creation is read: who you are and exactly what that gives."""
    s = SPECIES[sheet["species"]]
    g = sheet["grant"]
    bg = background_of(sheet["species"], sheet["background"])
    who = s["name"] + (f" of the {sheet['kindred']} kindred" if sheet.get("kindred") else "")
    forms = parse_pronouns(sheet["pronouns"]) if sheet.get("pronouns") else PRONOUNS.get(sheet["pronoun"], PRONOUNS["they"])
    out = [f"{sheet['name']} ({show_pronouns(forms)}), {who}, age {sheet['age']}.",
           "Background: " + (f"{bg['title']}. {bg['text']}" if bg else ("your own: " + sheet["own_background"] if sheet["own_background"] else "your own"))]
    if sheet.get("appearance"):
        out.append(f"Strangers see: {sheet['appearance']}.")
    out.append("Skills: " + (", ".join(f"{PROG.name(k)} {v:+d}" for k, v in g["mods"].items()) or "none changed")
               + (f"; a head start in {PROG.name(g['lean']['skill'])}" if g.get("lean") else "") + ".")
    t = s["traits"]
    out.append("Traits: " + ", ".join(f["name"] for f in t["features"]) + ". Burdens: " + ", ".join(f["name"] for f in t["burdens"]) + ".")
    if sheet.get("beliefs"):
        out.append("You believe (not yet true in this world): " + "; ".join(sheet["beliefs"]) + ".")
    return "\n".join(out)


def merge(pro: dict, answers: dict) -> dict:
    """The brief's protagonist with the player's answers on top; an empty answer keeps the brief's value."""
    return {**(pro or {}), **{k: v for k, v in (answers or {}).items() if v not in (None, "")}}


def ask(input_fn, print_fn, defaults: dict | None = None) -> dict:
    """The opening ("Who are you?") in four stages, each under its own heading: name, how to play (the difficulty), people
    (with the kindred where a people has them), and one free description. Enter keeps the default at every question;
    nothing is required. Returns the answers to merge into the brief (empty when every question was left at its default):
    `difficulty` goes to the brief, the rest to its protagonist, where `interpret` reads them exactly as a brief's."""
    from . import difficulty as DIFF
    d = defaults or {}
    menu = options()["species"]
    heads = OP["headings"]

    def q(prompt):
        try:
            return (input_fn(prompt) or "").strip()
        except EOFError:
            return ""

    def heading(i):
        print_fn("")
        print_fn(f"== {heads[i]} ==")

    print_fn(OP["intro"])
    ans: dict = {}
    heading(0)                                            # 1. name
    t = q(f"What is your name? [{d.get('name') or 'Traveller'}]: ")
    if t:
        ans["name"] = t
    heading(1)                                            # 2. difficulty
    levels = DIFF.describe()
    for i, (_lid, name, says) in enumerate(levels, 1):
        print_fn(f"  {i}. {name}: {says}")
    default = DIFF.DF["default_new_game"]
    for _ in range(6):
        t = q(f"Choose 1 to {len(levels)} or a name [{DIFF.DF['levels'][default]['name']}]: ")
        if not t:
            break
        lvl = DIFF.parse(t)
        if lvl:
            ans["difficulty"] = lvl
            break
        print_fn(f"Type a number from 1 to {len(levels)}, or " + ", ".join(n.lower() for _i, n, _s in levels) + ".")
    heading(2)                                            # 3. people (and kindred)
    for i, x in enumerate(menu, 1):
        print_fn(f"  {i}. {x['name']}: {x['summary']}")
    species = None
    for _ in range(12):                                   # bounded: a stuck stdin cannot loop forever
        t = q("People (number or name; ? and a number or name shows the full entry) [human]: ")
        if not t:
            break
        if t.startswith("?") or t.endswith("?"):
            m = match_species(t.strip("? "))
            print_fn(describe(m["id"]) if m.get("id") else f"Type a number from 1 to {len(menu)}, or a name, after the ?.")
            continue
        m = match_species(t)
        if m["status"] == "ambiguous":
            pick = q("Which? " + ", ".join(f"{i} {SPECIES[c]['name']}" for i, c in enumerate(m["choices"], 1))
                     + f" [{SPECIES[m['id']]['name']}]: ")
            alt = match_species(pick)["id"] if pick else None
            choice = m["choices"][int(pick) - 1] if pick.isdigit() and 1 <= int(pick) <= len(m["choices"]) else \
                (alt if alt in m["choices"] else m["id"])
            species, ans["species"] = choice, choice
        else:
            ans["species"] = t
            species = m["id"] or DEFAULT
            if m.get("kindred"):
                ans["kindred"] = m["kindred"]
        print_fn(describe(species))
        break
    sp_id = species if species in SPECIES else DEFAULT
    if kindreds(sp_id) and not ans.get("kindred"):
        kins = list(kindreds(sp_id))
        t = q("Kindred: " + ", ".join(f"{i} {k}" for i, k in enumerate(kins, 1)) + f" [{CC['kindred_default'] if CC['kindred_default'] in kins else kins[0]}]: ")
        if t:
            ans["kindred"] = kins[int(t) - 1] if t.isdigit() and 1 <= int(t) <= len(kins) else t
    heading(3)                                            # 4. one free description, read and never obeyed
    bgs = SPECIES[sp_id]["backgrounds"]
    print_fn(OP["describe"])
    print_fn(OP["describe_hint"].format(n=len(bgs)))
    for i, b in enumerate(bgs, 1):
        print_fn(f"  {i}. {b['title']}: {b['text']}")
    t = q("> ")
    if t.isdigit() and 1 <= int(t) <= len(bgs):
        ans["background"] = bgs[int(t) - 1]["id"]
    elif t:
        ans["description"] = t
    if not ans.get("species") and set(ans) - {"name", "pronoun", "difficulty"}:
        ans["species"] = SP["creation"]["default"]       # an answer about who you are makes a sheet; the people defaults
    return ans


def described_only() -> dict[str, list[str]]:
    """Per people, the feature and burden ids that are described to the player but not applied by the engine."""
    wired = set(CC["mechanical"])
    return {sid: [f["id"] for f in s["traits"]["features"] + s["traits"]["burdens"] if f["id"] not in wired] for sid, s in SPECIES.items()}


def people_lines(state: dict, pc: str) -> list[str]:
    """For /character: the PC's people, background, skill steps, traits and burdens; [] without a creation record. A trait
    the engine does not yet apply is marked as described."""
    rec = recorded(state, pc)
    if not rec or rec["species"] not in SPECIES:
        return []
    sp = SPECIES[rec["species"]]
    bg = background_of(rec["species"], rec["background"])
    wired = set(CC["mechanical"])

    def entry(f):
        return f"{f['name']} ({f['effect']})" + ("" if f["id"] in wired else " [described]")
    return [f"People: {sp['name']}" + (f" of the {rec['kindred']} kindred" if rec.get("kindred") else "")
            + (f", age {rec['age']}" if rec.get("age") else "") + ". " + (f"Background: {bg['title']}." if bg else "Background: your own."),
            "Skill steps from your people: " + (", ".join(f"{PROG.name(k)} {v:+d}" for k, v in rec["mods"].items()) or "none") + ".",
            "Traits: " + "; ".join(entry(f) for f in sp["traits"]["features"]) + ".",
            "Burdens: " + "; ".join(entry(f) for f in sp["traits"]["burdens"]) + "."]
