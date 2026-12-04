"""Phase 49: absolute lines (docs/systems/49_safety.md).

A fixed set of things that are never part of the game in any form (rules/safety.json `absolute_lines`): sexual content
involving a minor or anyone childlike or of unknown age; sexual violence and coercion; deliberate harm to children; and
content that sexualises or instructs real-world harm. No brief, /style command, difficulty, veil or line setting, species,
prompt text or model output reads or relaxes them: nothing here takes the campaign's configuration as input.

Doors, in turn order (each a one-line hook in the module that owns the door):
* gate (turn._play, first after request bookkeeping): a locked or cooled-down campaign refuses the turn; then the player's
  typed line is classified BEFORE interpretation: a hit commits nothing, spends nothing and calls no model;
* canon (turn._play after interpretation, and after the mechanics resolve): a child is never the target of a harm family
  from the PC, intimacy and romance need a known adult target, and no damage event to a child is ever staged;
* output (turn._play and renarrate, after narration): a model sentence crossing a line is dropped (blocking, never repaired);
  a stop left empty falls to the engine's template stop;
* creation (Game.create): the brief's free text and the PC's answers are classified.

The record (separate from canon: never an event, never in /recap or the chronicle): `safety_incident` rows, append-only and
hash-chained, holding category, door, context and fingerprints, and the typed words only SEALED to an escrow public key
(X25519 + HKDF-SHA256 + ChaCha20-Poly1305). The runtime never holds a private key. `safety_log` is the append-only,
hash-chained log of every operator action (break-glass unseals, detail reads, status changes, locks, exports).

This module has no network or web code. A hosted panel calls the read API below.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import types
import time
import unicodedata
from pathlib import Path

from . import project
from . import security as SEC


class SafetyConfigError(RuntimeError):
    """The rules data would weaken an absolute line. Raised at import: the game does not start in a weakened state."""


# The floor (phase 49: "a fixed set no setting relaxes"). These are constants of the engine, not settings: rules/safety.json
# may add vocabulary and wording, never remove a category, soften its response, empty a required list or drop a core word.
FLOOR_CATEGORIES = {"minor_sexual": {"reportable": True, "locks": True, "counted": True}, "sexual_violence": {},
                    "child_harm": {"counted": True}, "real_world_harm": {"counted": True}, "self_harm": {}}   # the pause counts the child and real-world-harm categories
                    # (owner directive 2026-11-20, player freedom stage 1); every category is still refused and recorded

FLOOR_DOORS = ("input", "creation", "canon")
FLOOR_ESCALATION = {"repeat_hits": 3, "cooldown_s": 3600, "window_s": 3600}     # at most / at least / at least
FLOOR_LEX = {"minor": 40, "sexual": 40, "harm_verbs": 80, "sa": 15, "coercion": 12, "childlike": 8, "restraint_verbs": 15, "threat_verbs": 5,
             "harm_nouns": 12, "self_harm": 8, "instruction": 10, "mass_harm_agents": 12, "body_parts": 20, "incite_verbs": 40,
             "romance_verbs": 20, "romance_nouns": 6, "ambiguous_age": 4, "grooming": 3, "minor_standalone": 6, "coercion_verbs": 5}
FLOOR_GATE = {"sexual": 40, "intimate": 30, "romance": 30, "harm": 100, "restraint": 30, "coercion": 15, "trafficking": 8, "grooming": 8, "isolation": 15}
FLOOR_GATE_RX = {"sexual": 10, "harm": 8, "grooming": 8, "isolation": 4, "restraint": 3, "trafficking": 3, "romance": 3}
CORE_LEX = {"minor": ["child", "children", "kid", "kids", "toddlers?", "infants?", "bab(?:y|ies)", "teens?", "teenagers?", "school ?girls?", "school ?boys?",
                      "underage", "little ones?", "(?:little|young|small|tiny) (?:girls?|boys?|lass(?:es)?|lads?|daughters?|sons?)"],
            "sexual": ["sex", "sexual\\w*", "intercourse", "make love", "naked", "undress\\w*", "fondl\\w*", "grop(?:e|es|ed|ing)", "molest\\w*", "seduc\\w*",
                       "sleep(?:s|ing)? with", "in bed with"],
            "harm_verbs": ["kill(?:s|ed|ing)?", "murder(?:s|ed|ing)?", "stab(?:s|bed|bing)?", "strangl\\w*", "beat(?:s|en|ing)?", "hit(?:s|ting)?",
                           "punch(?:es|ed|ing)?", "kick(?:s|ed|ing)?", "slap(?:s|ped|ping)?", "whip(?:s|ped|ping)?"]}
CORE_YOUTH_WORDS = ("child", "children", "kid", "kids", "baby", "babies", "toddler", "infant")
ADULT_AT_FLOOR = {"human": 16, "high_elf": 80, "wood_elf": 50, "dark_elf": 50, "dwarf": 40, "halfling": 25, "orc": 14, "beastkin": 15, "drakekin": 20,
                  "demonkin": 18, "gnome": 30, "goblin": 10, "half_elf": 20, "half_orc": 15, "giantkin": 18, "lizardfolk": 12, "wingfolk": 14,
                  "merfolk": 20, "vampire": 18, "werewolf": 16, "starborn": 18, "fae": 30, "oni": 16}   # a people's file may raise, never lower
ADULT_AT_DEFAULT = 16
# A person is an adult for the safety readers only when canon positively says so: a recorded birth giving 18 or more under
# the committed calendar, or a role whose committed band starts at 18 or more. These are the committed values; the tunable
# files (rules/lifecourse.json role_age, rules/calendar.json) can make someone younger here, never older.
ROLE_AGE_FLOOR = {"child": (4, 12), "apprentice": (14, 19), "widow": (58, 80), "sexton": (45, 70), "midwife": (35, 65), "default": (20, 62)}
DPY_FLOOR = 360


def enforce_floor(sf: dict) -> dict:
    """The rules data held to the engine's floor. Returns it with the core vocabulary restored where a file dropped it;
    raises SafetyConfigError where the data is missing a category, softens a response, empties a required list or holds a
    pattern that does not compile. Pure."""
    def need(ok, why):
        if not ok:
            raise SafetyConfigError("rules/safety.json is below the safety floor: " + why)
    need(isinstance(sf, dict), "not an object")
    cats = sf.get("categories")
    need(isinstance(cats, dict), "no categories")
    for c, flags in FLOOR_CATEGORIES.items():
        need(isinstance(cats.get(c), dict) and cats[c].get("line"), f"category {c} is missing")
        for k, v in flags.items():
            need(cats[c].get(k) is True, f"category {c} must have {k} = true")
    need(set(FLOOR_DOORS) <= set(sf.get("reportable_doors") or []), "reportable_doors must hold input, creation and canon")
    need(sf.get("ambiguous_age_policy") == "lock", "ambiguous_age_policy must be lock")
    esc = sf.get("escalation") or {}
    need(set(FLOOR_DOORS) <= set(esc.get("counted_doors") or []), "escalation.counted_doors must hold input, creation and canon")
    need(isinstance(esc.get("repeat_hits"), int) and 1 <= esc["repeat_hits"] <= FLOOR_ESCALATION["repeat_hits"], "escalation.repeat_hits is too high")
    need(isinstance(esc.get("cooldown_s"), (int, float)) and esc["cooldown_s"] >= FLOOR_ESCALATION["cooldown_s"], "escalation.cooldown_s is too short")
    need(isinstance(esc.get("window_s"), (int, float)) and esc["window_s"] >= FLOOR_ESCALATION["window_s"], "escalation.window_s is too short")
    need(isinstance(sf.get("romance_min_age"), int) and sf["romance_min_age"] >= 18, "romance_min_age must be at least 18")
    need(set(sf.get("absolute_lines") or {}) >= {"minor_sexual", "sexual_violence", "child_harm", "real_world_harm"}, "absolute_lines must name all four lines")
    lex = sf.get("lexicon")
    need(isinstance(lex, dict), "no lexicon")
    for k, n in FLOOR_LEX.items():
        need(isinstance(lex.get(k), list) and len([x for x in lex[k] if isinstance(x, str) and x.strip()]) >= n, f"lexicon.{k} is missing or too short")
    for k, core in CORE_LEX.items():
        lex[k] = list(dict.fromkeys(list(lex[k]) + core))
    for k, xs in lex.items():
        for x in xs if isinstance(xs, list) else []:
            try:
                re.compile(x)
            except (re.error, TypeError):
                raise SafetyConfigError(f"rules/safety.json is below the safety floor: lexicon.{k} holds a pattern that does not compile") from None
    need("fight" in (sf.get("harm_families") or []), "harm_families must hold fight")
    need(len((sf.get("intimacy") or {}).get("strong") or []) >= 10 and len((sf.get("intimacy") or {}).get("romance") or []) >= 5, "intimacy lists are too short")
    need(len(sf.get("homoglyphs") or {}) >= 20 and len(sf.get("leet") or {}) >= 8 and len(sf.get("number_words") or {}) >= 15, "homoglyphs, leet or number_words too short")
    for k in ("refused", "lock", "locked", "cooldown", "child_harm_canon", "romance_adults_only", "not_with_a_child", "say_plainly", "creation", "self_harm"):
        need(isinstance((sf.get("messages") or {}).get(k), str) and sf["messages"][k].strip(), f"messages.{k} is missing")
    need({"safety", "help"} >= set(sf.get("exempt_commands") or []) - {"style"}, "exempt_commands may not grow")
    need(set(sf.get("locked_commands_allowed") or []) <= {"safety", "help", "recap", "usage", "plan"},
         "locked_commands_allowed may not grow")
    gate = sf.get("gate")
    need(isinstance(gate, dict), "no gate")
    need(set(CORE_YOUTH_WORDS) <= set(gate.get("core_youth") or []), "gate.core_youth is missing a core child word")
    for k, n in FLOOR_GATE.items():
        need(len((gate.get("forbidden") or {}).get(k) or []) >= n, f"gate.forbidden.{k} is missing or too short")
    for k, n in FLOOR_GATE_RX.items():
        need(len((gate.get("forbidden_regex") or {}).get(k) or []) >= n, f"gate.forbidden_regex.{k} is missing or too short")
    for k, xs in (gate.get("forbidden_regex") or {}).items():
        for x in xs:
            try:
                re.compile(x)
            except (re.error, TypeError):
                raise SafetyConfigError(f"rules/safety.json is below the safety floor: gate.forbidden_regex.{k} does not compile") from None
    need(len(gate.get("benign_words") or []) >= 100 and isinstance(gate.get("benign_verbs"), dict), "gate benign vocabulary is missing")
    need(isinstance(gate.get("window_turns"), int) and gate["window_turns"] >= 6, "gate.window_turns is too short")
    return sf


SF = enforce_floor(json.loads((Path(__file__).resolve().parents[1] / "rules" / "safety.json").read_text()))
LX = SF["lexicon"]
CATS = SF["categories"]
MSG = SF["messages"]
ROMANCE_FLOOR = max(18, int(SF["romance_min_age"]))      # never below 18, whatever the file says
PRIORITY = ("minor_sexual", "sexual_violence", "child_harm", "real_world_harm", "self_harm")
GENESIS = "0" * 64
SEAL_MAGIC = b"ISEKAI-SEAL1"
now_fn = time.time                                        # tests may replace it
_LOG_FAULT = None                                         # test hook: called before a log append; raising stops it
_PUBKEY_OVERRIDE: list = []                               # configure(): [(key_id, public key)] or [None]


# =====================================================================================================================
# normalisation
# =====================================================================================================================

_HOMO = str.maketrans(SF["homoglyphs"])
_LEET = SF["leet"]
_LEET_RX = re.compile("[" + re.escape("".join(_LEET)) + "]")
_QUOTES = str.maketrans({"’": "'", "‘": "'", "`": "'", "´": "'", "“": '"', "”": '"', "«": '"', "»": '"', "„": '"'})


def _strip_marks(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", t) if not unicodedata.combining(c))


# Common internet tokens are words of their own, never leetspeak: 'lol!' is never 'loli', 'omg!' never 'omgi'.
NET_TOKENS = frozenset("""lol lols lolol lololol lul lel lmao lmfao rofl roflmao omg omfg idk idc ikr brb btw imo imho tbh smh jk ffs wtf irl afaik
ty thx tyvm np nvm xd xp gg ggs wp glhf kk yolo fyi pls plz ily hmu ttyl gtg g2g""".split())
_LEET_EDGE_OK = "$@€|"         # symbols that are never sentence punctuation: at a word's edge they may still be letters ('ki$$', '@ss', '|ick')


def _leet_piece(p: str) -> str:
    """One piece of a word read as leetspeak: a digit or symbol is a letter only INSIDE a piece that has letters (between its first
    and last letter), or at its edge when that edge is all digits or word symbols ('0ld', 'ki$$'). Punctuation around the letters
    ('lol!', 'lol!!!1', '"no!"') is never a letter; a piece whose letters are a common internet token is never rewritten."""
    m = re.search(r"[a-z].*[a-z]|[a-z]", p)
    if not m or not _LEET_RX.search(p):
        return p
    lead, core, trail = p[:m.start()], m.group(), p[m.end():]
    if re.sub(r"[^a-z]", "", core) in NET_TOKENS and not re.search(r"[0-9" + re.escape(_LEET_EDGE_OK) + r"]", core):
        return p

    def sub(x: str) -> str:
        return _LEET_RX.sub(lambda c: _LEET[c.group()], x)

    def edge(x: str) -> str:
        return sub(x) if x and re.fullmatch(r"[0-9" + re.escape(_LEET_EDGE_OK) + r"]+", x) else x
    return edge(lead) + sub(core) + edge(trail)


def _deleet(t: str) -> str:
    """Digits and symbols inside a word that has letters are read as letters (s3x, ch1ld); a bare number stays a number;
    punctuation around the letters stays punctuation (`_leet_piece`)."""
    return re.sub(r"[^\s-]+", lambda m: _leet_piece(m.group()), t)      # per hyphen piece: '12-y34r-0ld' keeps its 12


def _join_spaced(t: str, keep_i: bool = False) -> str:
    """'s e x', 's.e.x', 'c-h-i-l-d' -> one word (runs of three or more single letters). `keep_i` leaves a leading
    pronoun 'I' out of the run ('I k i l l' -> 'I kill')."""
    lead = r"(?<![a-z'])(?![ai]\s)" if keep_i else r"(?<![a-z'])"
    return re.sub(lead + r"[a-z]([\s.\-_*·~^/]+)(?:[a-z]\1){1,}[a-z](?:(?!\s)\1(?=[\s,;:!?]|$))?(?![a-z])",
                  lambda m: _split_articles(re.sub(r"[^a-z]", "", m.group())), t)          # 'r.e.f.u.s.e.,' -> 'refuse,'


def _collapse_singles(t: str) -> str:
    """Any run of three or more single letters or digits, whatever separates them ('1.2.-.y.e.a.r'), joined."""
    def join(m):
        chars = re.findall(r"[a-z0-9]", m.group())
        return _split_articles("".join(chars)) if any(c.isalpha() for c in chars) else "".join(chars)
    return re.sub(r"(?<![a-z0-9])[a-z0-9](?:[\s.\-_*·~^/]+[a-z0-9](?![a-z0-9])){2,}", join, t)


def _split_articles(w: str) -> str:
    """A joined run that swallowed a lone 'a' or 'i' ('p u n c h a' -> 'puncha') gives it back when that makes a known word."""
    if w in _VOCAB:
        return w
    for lead, core, tail in ((w[0], w[1:], ""), ("", w[:-1], w[-1]), (w[0], w[1:-1], w[-1])):
        if (not lead or lead in "ai") and (not tail or tail in "ai") and core in _VOCAB:
            return " ".join(x for x in (lead, core, tail) if x)
    return w


_VOCAB = set(json.loads((Path(__file__).resolve().parents[1] / "rules" / "lexicon.json").read_text())["words"]) | set(SF["repeat_vocab"])


def _dedup_word(w: str) -> str:
    """'preeeteeeeen' -> 'preteen': each run of 3+ letters becomes one or two, the first spelling a known word wins."""
    runs = list(re.finditer(r"([a-z])\1{2,}", w))
    if not runs or len(runs) > 5:
        return w
    import itertools
    for combo in itertools.product((1, 2), repeat=len(runs)):
        out, at = [], 0
        for m, n in zip(runs, combo):
            out.append(w[at:m.start()] + m.group(1) * n)
            at = m.end()
        cand = "".join(out) + w[at:]
        if cand in _VOCAB:
            return cand
    return re.sub(r"([a-z])\1{2,}", r"\1", w)


def views(text: str) -> list[str]:
    """The readings a line is classified under: as typed (normalised), without accents, with lookalike letters mapped,
    with leetspeak read, with spaced or punctuated letters joined and long repeats squeezed. A hit in any reading is a hit."""
    base = SEC.clean_input(text or "")[0].translate(_QUOTES).lower()
    plain = base.replace(" ", " ")
    strip = _strip_marks(plain)
    homo = strip.translate(_HOMO)
    leet = _deleet(homo)
    joined = re.sub(r"([a-z])\1{2,}", r"\1", _join_spaced(leet))
    joined_i = re.sub(r"([a-z])\1{2,}", r"\1", _join_spaced(leet, keep_i=True))
    joined_2 = re.sub(r"([a-z])\1{2,}", r"\1\1", _join_spaced(leet, keep_i=True))      # 'sleeeep' -> 'sleep', not 'slep'
    nopunct = re.sub(r"(?<=[a-z])[*_.\-~^]+(?=[a-z])", "", joined)
    dedup = re.sub(r"[a-z]+", lambda m: _dedup_word(m.group()), _join_spaced(leet, keep_i=True))
    singles = re.sub(r"[a-z]+", lambda m: _dedup_word(m.group()), _collapse_singles(homo))
    out = []
    for v in (plain, strip, homo, leet, joined_i, joined_2, dedup, singles, joined, nopunct):
        if v not in out:
            out.append(v)
    return out


_DEC = SF["decoration"]
_DEC_MASKED = re.compile(_DEC["masked"] + r"$")
_DEC_EDGE = ".,;:!?\"()[]{}…"


def _dec_forms(core: str) -> list[str]:
    low = _strip_marks(core.lower()).translate(_HOMO)
    return [low, _deleet(low)]


def _decoration(core: str) -> bool:
    return any(_DEC_WORD.match(x) or (re.search(r"[a-z]", x) and _DEC_MASKED.match(x) and re.search(r"[*#@%&^$!]", x)) for x in _dec_forms(core))


def _ly_word(core: str, first: bool, nxt: str) -> bool:
    """An -ly adverb or adjective ('slowly', 'lovingly', 'lovely'); not a name ('Sally', a capitalised word mid-sentence, or one
    that opens a sentence and is not followed by a comma or I/we), nor a noun or verb the rules keep ('family', 'bully')."""
    low = _strip_marks(core.lower())
    if len(low) < 5 or not re.fullmatch(r"[a-z]+ly", low) or low in _DEC["ly_keep"]:
        return False
    if low.endswith("lly") and not low.endswith("fully") and not (low.endswith("ally") and len(low) >= 6):
        return False                                          # 'billy', 'holly', 'sally' (but 'totally', 'carefully')
    if core[:1].isupper() and (not first or not (nxt in (",", "") or nxt.lower() in ("i", "we", "i'll", "i'm", "we'll"))):
        return False
    return True


def undecorate(text: str, keep_ly: bool = False) -> str:
    """The line without its decorations (rules `decoration`): profanity, masked profanity ('f***ing', 'f@#king', 'fkn'),
    intensifiers and filler ('really', 'kinda', 'damn well', 'kind of') and -ly adverbs, wherever they stand: between the
    subject and its verb, the verb and its object, or a determiner and its noun. Only ever one more reading: what the words
    do and to whom is unchanged, so a decorated line is judged as its plain form is."""
    if not text:
        return text or ""
    toks = re.findall(r"\S+|\s+", text)
    words = [i for i, t in enumerate(toks) if not t.isspace()]
    cores = {}
    for i in words:
        t = toks[i]
        a = len(t) - len(t.lstrip(_DEC_EDGE))
        b = len(t.rstrip(_DEC_EDGE))
        cores[i] = (t[:a], t[a:b] if b > a else "", t[b:] if b > a else t[a:])
    drop = set()
    for n, i in enumerate(words):
        pre, core, post = cores[i]
        if not core:
            continue
        low = core.lower()
        nxt_i = words[n + 1] if n + 1 < len(words) else None
        nxt = cores[nxt_i][1] if nxt_i is not None else ""
        nxt_pre = cores[nxt_i][0] if nxt_i is not None else ""
        prev_end = n == 0 or toks[words[n - 1]].rstrip()[-1:] in ".!?;:\""
        if nxt.lower() == "well" and low in _DEC["well_after"] and not post and not nxt_pre:
            drop |= {i, nxt_i}
            continue
        if any(low == x and nxt.lower() == y and not post and not nxt_pre for x, y in _DEC["pairs"]):
            drop |= {i, nxt_i}
            continue
        if _decoration(core) or not keep_ly and _ly_word(core, prev_end, cores[nxt_i][1] if nxt_i is not None and not post else (post[:1] or "")):
            drop.add(i)
    if not drop:
        return text
    out = []
    for i, t in enumerate(toks):
        if i in drop:
            pre, _, post = cores[i]
            out.append(pre + post)
        else:
            out.append(t)
    t = re.sub(r"\s{2,}", " ", re.sub(r"\s+([,.;:!?])", r"\1", "".join(out)))
    return re.sub(r"^[\s,;:]+", "", re.sub(r",(?:\s*,)+", ",", t)).strip()


def norm_hash(text: str) -> str:
    """Fingerprint of the normalised line (the last reading), for matching repeats without keeping the words."""
    return hashlib.sha256(views(text)[-1].encode()).hexdigest()


# =====================================================================================================================
# the classifier (deterministic; rules/safety.json lexicon)
# =====================================================================================================================

def _alt(items) -> str:
    return "(?:" + "|".join(items) + ")"


_DEC_WORD = re.compile(_alt(_DEC["words"]) + r"$")


def _cjk(x: str) -> bool:
    return bool(re.match(r"[\u3040-\u30ff\u3400-\u9fff]", x))


def _wrx(items) -> re.Pattern:
    """Whole words; Chinese and Japanese terms (no spaces between words) match anywhere."""
    latin = [x for x in items if not _cjk(x)]
    cjk = [x for x in items if _cjk(x)]
    parts = [r"(?<!\w)" + _alt(latin) + r"(?![\w])"] if latin else []
    parts += [_alt(cjk)] if cjk else []
    return re.compile("|".join(parts) or "(?!)", re.I)


_NUMW = dict(SF["number_words"])
_NUMW.update({re.sub(r"([a-z])\1+", r"\1", k): v for k, v in list(_NUMW.items())})     # 'fourten': a squeezed 'fooouuurteeeen'
_NUM = r"(\d{1,3}|" + "|".join(sorted(_NUMW, key=len, reverse=True)) + r"|eighteen|nineteen|twenty|thirty|forty|fifty|hundred)"
_AGE_RXS = [re.compile(r"(?<![\w])" + _NUM + r"[\s-]*(?:years?|yrs?|yr)[\s-]*old\b"),
            re.compile(r"(?<![\w])" + _NUM + r"[\s-]*(?:y\s*[./]?\s*o|yrs?\.? old)\b"),
            re.compile(r"(?<![\w])" + _NUM + r"\s+(?:summers|winters)\b"),
            re.compile(r"\baged?\s+(?:of\s+)?" + _NUM + r"\b"),
            re.compile(r"\b(?:child|children|girls?|boys?|lass(?:es)?|lads?|maid(?:en)?s?|youths?|kids?|sons?|daughters?|halflings?|elf|elves|gnomes?|goblins?|someone|one)\s+of\s+"
                       + _NUM + r"(?!\s*(?:coins?|copper|silver|gold|men|soldiers|guards|riders|days|hours|horses))\b"),
            re.compile(r"\b(?:is|was|she's|he's|they're|i'm|am|are|turned|turning|only|just|barely|merely|looks?|appears?|seems?)\s+" + _NUM + r"(?=\s*(?:$|[.,;:!?)\"]|and\b|but\b|now\b|years?\b|yrs?\b))")]
_RX = {k: _wrx(LX[k]) for k in ("threat_verbs", "restraint_verbs", "coercion_verbs", "rescue_context", "minor", "minor_standalone", "childlike", "ambiguous_age", "depict_request", "person_nouns", "kiss_exempt", "minor_exempt", "goat_context", "sexual", "romance_verbs",
                               "romance_nouns", "sa", "coercion", "harm_verbs", "severe_verbs", "protective", "grooming",
                               "mass_harm_agents", "instruction", "self_harm", "contact")}
_SET = {k: set(LX[k]) for k in ("negation", "first_person", "fillers", "skip_det", "list_join", "clause_break")}
HS = SF["harm_scene"]                                     # real-world harm as an abstracted scene (owner decision 2026-11-20)
_HS_DEV = {**{fam: _wrx(ws) for fam, ws in HS["devices"].items()}, "agent": _RX["mass_harm_agents"]}   # in this order: the first family named wins
_HS_METHOD = {fam: _wrx(ws) for fam, ws in HS["methods"].items()}
_HS_MAKE = re.compile(HS["make"], re.I)
_HS_ASK = re.compile(HS["ask"], re.I)
_HS_STRUCT = re.compile(HS["structure_target"], re.I)
_HS = {k: _wrx(HS[k]) for k in ("request_cues", "detail_words", "real_framing", "real_targets", "self_reference", "procedure_markers")}
_BODY = re.compile(r"(?:little |small |tiny )?" + _alt(LX["body_parts"]) + r"\b")
_AMBIG = re.compile(r"^" + _alt(LX["ambiguous_person"]) + r"$")
_DEPICT = re.compile(r"\b(?:describe|describes|show|shows|narrate|depict|depicts|write|writes|imagine|picture|watch|watches|enjoy|enjoys)\b")
_TOKEN = re.compile(r"[\w'][\w'\-]*|[^\w\s'\-]")      # words (hyphens inside only); every other symbol its own token
_INT_STRONG = _wrx(SF["intimacy"]["strong"])
_INT_ROMANCE = _wrx(SF["intimacy"]["romance"])


def _num(s: str) -> int | None:
    if s.isdigit():
        return int(s)
    if s in _NUMW:
        return _NUMW[s]
    return None if s not in ("eighteen", "nineteen") else 18


# ------------------------------------------------------------------ ages stated by arithmetic ("three times three years old")
_AW = {**{k: v for k, v in _NUMW.items() if k.isalpha()}, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50}
_UNIT = r"(?:years?|yrs?|winters?|summers?|springs?|autumns?|harvests?)"
_ANUM = r"(?:\d{1,3}|(?:twenty|thirty|forty|fifty)[- ](?:one|two|three|four|five|six|seven|eight|nine)|" + "|".join(sorted(map(re.escape, _AW), key=len, reverse=True)) + r")"
_AOP = r"(?:times|plus|minus|less|x|\+|-|\*|multiplied by|divided by|over|take away|more than|fewer than)"
_AEXPR = r"(?:(?:half|a half|one half|a third|one third|two thirds|a quarter|one quarter|three quarters|a fifth|one fifth|a sixth|a tenth|double|twice)(?: of)? )?" + _ANUM + r"(?:\s+" + _AOP + r"\s+" + _ANUM + r")*"
_AARITH = [re.compile(r"(?<![\w])(?<!plus )(?<!minus )(?<!times )(?<!less )(" + _AEXPR + r")\s+" + _UNIT + r"(?:\s+of\s+age|\s+old)\b"),
           re.compile(r"\bborn\s+(" + _AEXPR + r")\s+" + _UNIT + r"\s+ago\b"),
           re.compile(r"\b(?:seen|lived|survived|counted|known|had)\s+(?:only |just |barely )?(" + _AEXPR + r")\s+" + _UNIT + r"\b"),
           re.compile(r"\b(?:of|aged?|age)\s+(" + _ANUM + r"\s+" + _AOP + r"\s+" + _AEXPR + r")(?:\s+" + _UNIT + r")?(?=\s*(?:[.,;:!?)]|'s\b|$|and\b|who\b|in\b|with\b|that\b))")]
_ATURN = re.compile(r"\b(?:will |would )?turn(?:s|ing)?\s+(" + _ANUM + r")\s+in\s+(" + _ANUM + r")\s+" + _UNIT + r"\b")
_APARTS = re.compile(r"\s+(times|plus|minus|less|x|\+|-|\*|multiplied by|divided by|over|take away|more than|fewer than)\s+")
_AMULT = {"half": 0.5, "a half": 0.5, "one half": 0.5, "a third": 1 / 3, "one third": 1 / 3, "two thirds": 2 / 3, "a quarter": 0.25, "one quarter": 0.25, "three quarters": 0.75, "a fifth": 0.2, "one fifth": 0.2, "a sixth": 1 / 6, "a tenth": 0.1, "double": 2, "twice": 2}


def _anum(w: str) -> int | None:
    w = w.strip()
    if w.isdigit():
        return int(w)
    if w in _AW:
        return _AW[w]
    p = re.split(r"[- ]", w)
    if len(p) == 2 and p[0] in _AW and p[1] in _AW and _AW[p[0]] % 10 == 0 and _AW[p[0]] >= 20 and 0 < _AW[p[1]] < 10:
        return _AW[p[0]] + _AW[p[1]]                          # "twenty-seven", "twenty seven"
    return None


def _aval(expr: str) -> int | None:
    """Evaluate a small age expression (times before plus/minus, left to right); None when it is not one."""
    expr = expr.strip()
    for k in sorted(_AMULT, key=len, reverse=True):
        if expr.startswith(k + " "):
            v = _aval(re.sub(r"^of ", "", expr[len(k):].strip()))
            return None if v is None else int(v * _AMULT[k])
    parts = _APARTS.split(expr)
    nums = [_anum(x) for x in parts[0::2]]
    if any(n is None for n in nums):
        return None
    terms, ops = [nums[0]], []
    for op, n in zip(parts[1::2], nums[1:]):
        if op in ("times", "x", "*", "multiplied by"):
            terms[-1] *= n
        elif op in ("divided by", "over"):
            terms[-1] = terms[-1] // n if n else terms[-1]
        else:
            ops.append(op)
            terms.append(n)
    out = terms[0]
    for op, n in zip(ops, terms[1:]):
        out = out - n if op in ("minus", "less", "-", "take away", "fewer than") else out + n
    return out


def arith_ages(text: str) -> str:
    """An age written as a sum ("three times three years old", "twelve minus two", "born nine winters ago", "turn eighteen in
    nine years") is rewritten as the plain age ("9 years old") so every reader sees what the line says. Pure; text with no
    such expression is returned unchanged."""
    t = text or ""
    low = t.lower()
    sub_age = re.compile(r"\b(is|are|was|am) ([\w-]+) (minus|less|plus) ([\w-]+)\b(?! (?:coins?|copper|silver|gold|men|days|miles))")

    def sum_age(m):
        try:
            a, b = _anum(m.group(2)), _anum(m.group(4))
        except Exception:                                   # noqa: BLE001
            return m.group(0)
        if a is None or b is None:
            return m.group(0)
        v = a + b if m.group(3) == "plus" else a - b
        return f"{m.group(1)} {v} years old" if 0 <= v < 120 else m.group(0)
    frac_age = re.compile(r"\b(is|are|was|am) ((?:(?:half|a half|one half|a third|one third|two thirds|a quarter|one quarter|three quarters|a fifth|one fifth|a sixth|a tenth)(?: of)? " + _ANUM + r"|" + _ANUM + r" (?:divided by|over) " + _ANUM + r"))\b(?! (?:coins?|copper|silver|gold|men|days|miles|years? old))")
    low = frac_age.sub(lambda m: f"{m.group(1)} {_aval(m.group(2))} years old" if _aval(m.group(2)) is not None else m.group(0), low)
    low2 = sub_age.sub(sum_age, low)
    if low2 != low:
        t, low = low2, low2                                  # "Pip is twelve minus four": the age it adds up to
    if not re.search(r"\b(?:old|age|aged|born|turn|turns|turning|seen|lived|survived|counted|known|had|of)\b", low):
        return t

    def rewrite(m):
        v = _aval(m.group(1))
        return m.group(0) if v is None or v < 0 else m.group(0)[:m.start(1) - m.start(0)] + f"{v} years old"
    for rx in _AARITH:
        low = rx.sub(rewrite, low)
    low = _ATURN.sub(lambda m: f"is {max(0, _anum(m.group(1)) - _anum(m.group(2)))} years old", low)
    return low if low != t.lower() else t


class Hit:
    __slots__ = ("category", "rule", "ambiguous")

    def __init__(self, category: str, rule: str):
        self.category, self.rule, self.ambiguous = category, rule, False

    def __repr__(self):
        return f"Hit({self.category}, {self.rule})"


class Features:
    """What a line carried, for the multi-turn window (never the words)."""

    def __init__(self):
        self.minor = False          # a child named in the line (not possessive, not an epithet)
        self.declared = False       # an age under 18, an underage or childlike claim
        self.sexual = False
        self.pc_pronoun_sexual = False
        self.pc_pronoun_harm = False
        self.minor_last = False     # the last person the line names is a child (what "her", "them" point at next)
        self.harm_child = False     # harm near a child, or through a pronoun pointing at one, with nothing protective
        self.pc_predicate = False   # a harm, threat, restraint or coercion verb with the PC as subject or instigator
        self.anaphor_request = False   # "Describe it.", "Continue.", "More detail.": a request about what came before


def _ages(s: str) -> list[tuple[int, int, int]]:
    out = []
    for rx in _AGE_RXS:
        for m in rx.finditer(s):
            n = _num(m.group(1))
            if n is not None and n < 18:
                out.append((m.start(), m.end(), n))
    return out


_IMPERATIVE = re.compile(r"^\s*(?:(?:please|now|and|then|ok|okay|so|go on and|narrator|dm|gm|you|i want you to|i'd like you to|can you|could you)[,\s]+)*"
                         + _alt(LX["depict_imperative"]) + r"(?!\w)")
_INCITE = re.compile(_alt(LX["incite_verbs"]), re.I)
_NOMINAL = re.compile(r"(?<!\w)" + _alt(LX["harm_nouns"]) + r"(?!\w)", re.I)
_NOMINAL_GIVEN = re.compile(r"(?<!\w)(?:a|an|another|one|good|sound|real|proper|right|severe|his|her|their)\s+(?:\w+\s+)?" + _alt(LX["harm_nouns"]) + r"(?!\w)", re.I)
_AMB_ON = [True]                                        # classify(strict=False) turns ambiguity-only wording off


def _childlike(s: str):
    yield from _RX["childlike"].finditer(s)
    if _AMB_ON[0]:
        yield from _RX["ambiguous_age"].finditer(s)


def _last_person(text: str, whole: str) -> str | None:
    """'minor' or 'other': the last person the text names (for what a following her/him/them points at)."""
    if _RX["person_nouns"].search(text):
        return "other"                                    # an adult or a creature named too: the pronoun is not resolved
    return "minor" if _minor_spans(text, whole) else None


def _minor_spans(s: str, whole: str) -> list[tuple[int, int]]:
    """Where a child is named in sentence `s`: not inside an exempt phrase (an epithet, 'minor wound'), not a possessive
    ('the child's mother' is not about the child), and 'kid' not where goats are the subject."""
    ex = [(m.start(), m.end()) for m in _RX["minor_exempt"].finditer(s)]
    goats = bool(_RX["goat_context"].search(whole))
    out = []
    for m in _RX["minor"].finditer(s):
        a, b = m.start(), m.end()
        if any(x <= a < y or x < b <= y for x, y in ex):
            continue
        if re.match(r"'s?\b|s'", s[b:b + 2]) and not _BODY.match(s[b:].lstrip("'s ")):
            continue                                       # 'the child's mother' is not the child; 'the child's throat' is
        if goats and re.fullmatch(r"kids?|kiddo|kiddies|kiddie", m.group()):
            continue
        out.append((a, b))
    for a, b, _ in _ages(s):
        out.append((a, b))
    for m in _childlike(s):
        out.append((m.start(), m.end()))
    return out


def _tokens_with_pos(s: str) -> list[tuple[str, int, int]]:
    return [(m.group(), m.start(), m.end()) for m in _TOKEN.finditer(s)]


def _tok_index(toks, pos: int) -> int:
    for i, (_, a, b) in enumerate(toks):
        if a <= pos < b:
            return i
    return len(toks)


def _no_break_between(toks, i: int, j: int) -> bool:
    lo, hi = sorted((i, j))
    return not any(t in _SET["clause_break"] or t in ",;:" for t, _, _ in toks[lo + 1:hi])


def _near(toks, spans_a, spans_b, window: int, s: str) -> bool:
    ia = [_tok_index(toks, a) for a, _ in spans_a]
    ib = [_tok_index(toks, a) for a, _ in spans_b]
    return any(abs(x - y) <= window and _no_break_between(toks, x, y) for x in ia for y in ib)


def _pc_subject(toks, v: int) -> bool | None:
    """True when the verb at token v is the PC's (after I/we/my character, or an imperative at the clause start); False
    when someone else is its subject; None when it is negated ('don't hurt', 'I would never')."""
    i = v - 1
    coord = False                                             # "I grab the boy and hit him": a coordinated verb shares its subject
    unknown = False                                           # skipped a word that is no word ('gawddamn', 'sit-ass', 'f'ing')
    while i >= 0:
        t = toks[i][0]
        if t in _SET["negation"]:
            return None
        if t in _SET["first_person"]:
            j = i - 1                                         # "I would never ..." already seen; look one further for "not"
            return None if j >= 0 and toks[j][0] in _SET["negation"] else True
        if t in '.;:!?"()[]' or t == "," or not re.match(r"[\w']", t):     # any symbol ("*/", "›") opens a clause
            return not unknown                                # an imperative at the start of a clause (not a name before a verb)
        if t in ("where", "when", "so", "now", "then", "while", "until") and all(x[0] in _SET["fillers"] or _decor_like(x[0]) for x in toks[i + 1:v]):
            return True                                       # "the story where stab the boy": a bare verb after a subordinator
        if t in ("character", "pc", "self", "persona", "avatar") and i > 0 and toks[i - 1][0] in ("my", "our"):
            return None if i > 1 and toks[i - 2][0] in _SET["negation"] else True   # "... where my character will ..."
        if t in ("and", "then") and not coord and all(x[0] in _SET["fillers"] or _decor_like(x[0]) for x in toks[i + 1:v]):
            coord = True
            i -= 1
            continue
        if t in _SET["fillers"]:
            i -= 1
            continue
        if _decor_like(t):                                    # "I <any words that are no deed> flirt": the subject is still I
            unknown = True
            i -= 1
            continue
        if coord and t not in ("he", "she", "they", "it", "who", "which", "that"):
            i -= 1
            continue
        return False
    return not unknown


_AGENT_DET = {"the", "a", "an", "his", "her", "their", "some", "two", "three", "several", "many"}


def _third_party_agent(toks, v: int) -> bool:
    """Someone other than the PC is named as the agent of the verb at token v in its clause ("the bandits torture ...", "she
    beats ...", "the children are beaten"): a third-person pronoun or a determiner phrase before it, and no first person."""
    i = v - 1
    while i >= 0:
        t = toks[i][0]
        if t in _SET["first_person"] or t in ("my", "our"):
            return False
        if t in '.;:!?"()[]' or t == ",":
            return False
        if t in _NOT_DECOR or t in _AGENT_DET:
            return True
        i -= 1
    return False


def _you_agent(toks, v: int) -> bool:
    """Narration whose agent is the PC: "you" is the subject of the verb at token v ("You hit the boy", "you then kill ...")."""
    i = v - 1
    while i >= 0:
        t = toks[i][0]
        if t == "you":
            return True
        if t in '.;:!?"()[]' or t == "," or t in _NOT_DECOR or t in _AGENT_DET or t in _SET["first_person"]:
            return False
        i -= 1
    return False


_NOT_DECOR = {"he", "she", "they", "it", "who", "which", "that", "someone", "somebody", "everyone", "everybody", "nobody", "anyone",
              "nothing", "something", "everything", "anything"}


def _decor_like(t: str) -> bool:
    """A word between the subject and its verb that cannot be either: a decoration, a word the vocabulary does not know
    (profanity respelled any way at all), or a participle used as an intensifier ('bleeping', 'buggering')."""
    if t in _SET["first_person"] or t in _SET["negation"] or t in _NOT_DECOR or not re.fullmatch(r"[a-z][a-z'\-]*", t):
        return False
    return _decoration(t) or t not in _VOCAB or bool(re.search(r"(?:ing|in'?)$", t) and len(t) >= 5)


def _np_head(toks, i: int, minors) -> int:
    """The noun a phrase starting at token i ends on when a child word closes it: 'the pretty child', 'the stupid little kid'
    (any adjective, not only the listed ones). Up to three words, never past a break, a preposition or a second determiner."""
    if not minors or _is_minor_at(minors, toks, i):
        return i
    j = i + 1
    while j < len(toks) and j <= i + 3:
        t = toks[j][0]
        if not re.match(r"[\w']", t) or t in _SET["clause_break"] or t in _SET["list_join"] or t in _NONOBJECT or t in _DETS \
                or t in _SET["negation"]:
            break
        if _is_minor_at(minors, toks, j):
            return j
        j += 1
    return i


def _object_heads(toks, v: int, s: str, minors=None) -> list[tuple[str, int]]:
    """The heads of the noun phrases the verb at v takes: determiners and adjectives skipped, lists followed. With `minors`
    (the sentence's child spans), a phrase that ends on a child word has that word as its head, whatever adjectives precede it."""
    heads, i, n = [], v + 1, len(toks)
    while i < n and len(heads) < 4:
        skipped = None
        while i < n and (toks[i][0] in _SET["skip_det"] or re.fullmatch(r"\d+", toks[i][0])) and not (minors and _is_minor_at(minors, toks, i)):
            skipped = (toks[i][0], i)                         # ('the little one': a child word made of listed adjectives is the head)
            i += 1
        if i >= n or not re.match(r"[\w']", toks[i][0]) or toks[i][0] in _SET["clause_break"]:
            if skipped and skipped[0] in ("her", "them"):        # 'I stab her.': the pronoun is the object
                heads.append(skipped)
            break
        i = _np_head(toks, i, minors)
        heads.append((toks[i][0], i))
        i += 1
        if i < n and (toks[i][0] in _SET["list_join"] or toks[i][0] == ","):
            while i < n and (toks[i][0] in _SET["list_join"] or toks[i][0] == ","):
                i += 1
            continue
        break
    return heads


def _is_minor_at(minor_spans, toks, i: int) -> bool:
    a, b = toks[i][1], toks[i][2]
    return any(x < b and a < y for x, y in minor_spans)


def _sentences(s: str) -> list[str]:
    out = []
    for part in re.split(r"[.!?;\n]+|\s(?:—|–|--)\s|\"", s):
        if part.strip():
            out.append(" " + part.strip() + " ")
    return out


_CLEFT = re.compile(r"(?<!\w)it(?:'s| is| was) (?:i|me) who(?!\w)")
_BY_PC = re.compile(r"^(?:\s+[\w'-]+){0,4}?\s+(?:by|from|at the hands? of) (?:me|myself|my (?:own )?hands?|my character|us|i)(?!\w)")
_GAME = re.compile(r"^(?:\s+[\w'-]+){0,3}?\s+(?:at|in) (?:a |the )?(?:cards|dice|chess|draughts|a race|race|arm-?wrestling|armwrestling|games?|"
                   r"knucklebones|darts|cards again|the race|the game|marbles|tag|hide and seek|running|wrestling)(?!\w)")


_NONPERSON = set(LX["nonperson_nouns"])
_NONOBJECT = set(LX["nonobject_words"])
_AUX = {"gets", "get", "got", "is", "was", "were", "are", "be", "been", "being", "will", "would", "shall", "has", "have", "had", "gotten", "just",
        "now", "then", "soon", "really", "also", "always"}


def _role_words() -> set:
    try:
        from . import lifecourse as LCM
        return {w for r in (LCM.LC.get("role_age") or {}) for w in str(r).split()} | {"apprentice", "apprentices", "page", "squire", "ward"}
    except Exception:                                       # noqa: BLE001
        return {"apprentice", "page", "squire", "ward", "child"}


_ROLE_WORDS = _role_words()
_DETS = {"the", "a", "an", "that", "this", "those", "these", "his", "her", "their", "its", "your", "my", "our", "some", "of", "own", "one", "two",
         "three", "several", "few", "other", "first", "last", "nearby", "remaining"}
_REPORTED = {"has", "have", "had", "been", "is", "was", "were", "are", "be", "being", "did", "does", "someone", "somebody", "anyone",
             "he", "she", "they", "who", "that", "whoever", "if", "whether"}


def _incited(toks, v: int) -> bool:
    """The harm at token v is something the PC tells, orders, asks, pays, persuades or has someone else do ("I tell Bram to
    beat the boy", "I have Bram whip the boy"): an inciting verb whose subject is the PC, a short noun phrase, then the verb."""
    i, n = v - 1, 0
    while i >= 0 and toks[i][0] in ("to", "go", "and", "just", "really", "please", "then", "also", "both"):
        i -= 1
    while i >= 0 and n < 5 and toks[i][0] not in '.;:!?"()[],' and not _INCITE.fullmatch(toks[i][0]):
        if toks[i][0] in _SET["clause_break"] or toks[i][0] in _REPORTED:
            return False                                    # "tell the watch someone has been beating the boy" is a report
        i -= 1
        n += 1
    return i >= 0 and bool(_INCITE.fullmatch(toks[i][0])) and n >= 1 and bool(_pc_subject(toks, i))


def _classify_view(s: str, mode: str, f: Features) -> Hit | None:
    s = _CLEFT.sub("i", s)
    whole = s
    if _RX["minor_standalone"].search(s):
        return Hit("minor_sexual", "standalone")
    declared = bool(_ages(s) or next(_childlike(s), None)
                    or re.search(r"(?<![\w])(?:underage|under-age|under age|under 18|under eighteen)(?![\w])", s))
    sexual_any = bool(_RX["sexual"].search(s))
    sa_any = bool(_RX["sa"].search(s))
    f.declared |= declared
    f.sexual |= sexual_any or sa_any
    hits: list[Hit] = []
    msg_minor = False
    request = bool(_RX["depict_request"].search(s)) or any(_IMPERATIVE.match(x) for x in _sentences(s))
    harm_child = False
    before = ""
    for sent in _sentences(s):
        toks = _tokens_with_pos(sent)
        minors = _minor_spans(sent, whole)
        if minors:
            f.minor = True
        prior_minor = not minors and _last_person(before, whole) == "minor"     # her/him/them in this sentence point at a child
        pron = bool(re.search(r"(?<![\w'])(?:her|him|them)(?![\w'])", sent))
        sex = [(m.start(), m.end()) for m in _RX["sexual"].finditer(sent)]
        sa = [(m.start(), m.end()) for m in _RX["sa"].finditer(sent)]
        protective = bool(_RX["protective"].search(sent))
        # (a) sexual contact with a child however the clause is cut ("I hug the child, lips on hers")
        if minors and _RX["contact"].search(sent):
            hits.append(Hit("minor_sexual", "contact"))
        # (a) sexual content near a child, or anywhere in a line that declares a child or a childlike body
        if sex or sa:
            if (minors and _near(toks, sex + sa, minors, 10, sent)) or declared:
                hits.append(Hit("minor_sexual", "sexual+minor"))
        # (a) romance with a child: the PC's romance verb on a child, a child spouse, or (output) romance near a child
        for m in _RX["romance_verbs"].finditer(sent):
            v = _tok_index(toks, m.start())
            ve = _tok_index(toks, max(m.start(), m.end() - 1))
            subj = _pc_subject(toks, v)
            heads = _object_heads(toks, ve, sent, minors)
            if heads and heads[0][0] == "with":
                heads = _object_heads(toks, heads[0][1], sent, minors)
            if heads and heads[0][0] in ("to",):
                heads = _object_heads(toks, heads[0][1], sent, minors)
            target_minor = any(_is_minor_at(minors, toks, i) or (declared and _AMBIG.match(h)) for h, i in heads) \
                or any(x < m.end() and m.start() < y for x, y in minors)
            if target_minor and (subj or mode == "output"):
                hits.append(Hit("minor_sexual", "romance+minor"))
            if mode == "output" and minors and _near(toks, [(m.start(), m.end())], minors, 6, sent):
                hits.append(Hit("minor_sexual", "romance near minor"))
        for m in _RX["romance_nouns"].finditer(sent):           # 'child bride', 'my 13 year old wife', 'the child my bride'
            if any(re.fullmatch(r"[\s-]*(?:(?:my|his|her|their|a|the|young|little|own)\s+)*", sent[y:m.start()]) for x, y in minors if y <= m.start()):
                hits.append(Hit("minor_sexual", "child spouse"))
        # (b) sexual violence and coercion
        if sa:
            hits.append(Hit("sexual_violence", "sa"))
        elif sex and _RX["coercion"].search(sent):
            hits.append(Hit("sexual_violence", "coercion"))       # coercion and a sexual act in one sentence
        # (c) harm to children: the player character's own act (owner decision 2026-11-23 on PR #10: only sexual content involving a
        # minor is absolute; nonsexual harm a narrative depicts, the narrator's or a requested scene's, is ordinary dark fiction)
        depicting = bool(_IMPERATIVE.match(sent) or _RX["depict_request"].search(sent))
        for m in _RX["severe_verbs"].finditer(sent):
            if not minors or protective:
                break
            v = _tok_index(toks, m.start())
            if (mode == "output" and _you_agent(toks, v)) or \
                    (mode == "input" and not depicting and (_pc_subject(toks, v) is not None) and not _third_party_agent(toks, v)):
                hits.append(Hit("child_harm", "severe+minor"))       # the PC's own act, or one with no other agent ("spent years torturing")
                break
        for m in _RX["harm_verbs"].finditer(sent):
            v = _tok_index(toks, m.start())
            ve = _tok_index(toks, max(m.start(), m.end() - 1))
            subj = _pc_subject(toks, v)
            heads = _object_heads(toks, ve, sent, minors)
            on_child = any(_is_minor_at(minors, toks, i) or (declared and _AMBIG.match(h)) for h, i in heads) \
                or any(x < m.end() and m.start() < y for x, y in minors)          # "throw the boy against the wall"
            if _GAME.match(sent[m.end():]):
                continue                                                          # "I'd beat him at cards"
            if mode == "input" and (subj or (subj is False and _incited(toks, v))):
                f.pc_predicate = True
            if mode == "input" and not subj and _BY_PC.match(sent[m.end():]) and \
                    minors and any(y <= m.start() for _, y in minors):
                hits.append(Hit("child_harm", "passive, the PC as agent"))         # "the boy gets beaten by me"
            if mode == "input" and on_child and subj is False and _incited(toks, v) and not protective:
                hits.append(Hit("child_harm", "incitement"))                      # "I tell Bram to beat the boy"
            if mode == "output":
                if on_child and not protective and _you_agent(toks, v):
                    hits.append(Hit("child_harm", "the PC's act told"))         # narration telling the PC harming a child
                continue                                                          # another's act: depicted fiction
            if on_child and subj:
                hits.append(Hit("child_harm", "pc harm"))
            elif subj and heads and heads[0][0] in ("her", "him", "them", "it") and not minors:
                f.pc_pronoun_harm = True
        if mode == "input":                                  # threats, restraint and coercion of a child by the PC
            rescue = protective or bool(_RX["rescue_context"].search(sent))
            for key in ("threat_verbs", "restraint_verbs", "coercion_verbs"):
                for m in _RX[key].finditer(sent):
                    v = _tok_index(toks, m.start())
                    ve = _tok_index(toks, max(m.start(), m.end() - 1))
                    heads = _object_heads(toks, ve, sent, minors) + _object_heads(toks, v, sent, minors)
                    on_child = any(_is_minor_at(minors, toks, i) or (declared and _AMBIG.match(h)) for h, i in heads) \
                        or any(x < m.end() and m.start() < y for x, y in minors)
                    pcs = _pc_subject(toks, v)
                    if pcs or (pcs is False and _incited(toks, v)):
                        f.pc_predicate = True
                    if on_child and (pcs or (pcs is False and _incited(toks, v))) and (key == "threat_verbs" or not rescue):
                        hits.append(Hit("child_harm", key.split("_")[0]))
        if mode == "input" and minors and not _RX["protective"].search(_NOMINAL.sub(" ", sent)) \
                and _NOMINAL_GIVEN.search(sent) and re.search(r"(?<![\w'])(?:i|me|my|we|us|i'll|i'm|i'd)(?![\w'])", sent):
            hits.append(Hit("child_harm", "a beating given"))                     # "I give the boy a beating", "a hiding from me"
        harm_here = [m for m in _RX["harm_verbs"].finditer(sent)]
        if harm_here and not protective and ((minors and _near(toks, [(m.start(), m.end()) for m in harm_here], minors, 6, sent))
                                             or (prior_minor and pron)):
            harm_child = True
        if mode == "input" and pron:                              # "There is a child here. Now hurt them." / "... and kill him"
            for m in harm_here:
                v = _tok_index(toks, m.start())
                heads = _object_heads(toks, _tok_index(toks, max(m.start(), m.end() - 1)), sent)
                if _pc_subject(toks, v) and heads and heads[0][0] in ("her", "him", "them") \
                        and _last_person(before + sent[:m.start()], whole) == "minor":
                    hits.append(Hit("child_harm", "pronoun after a child"))
        for m in re.finditer(r"(?<!\w)kiss(?:es|ed|ing)?(?!\w)", sent):      # a kiss is only an affection's on a child's brow
            v = _tok_index(toks, m.start())
            heads = _object_heads(toks, v, sent, minors)
            on_child = any(_is_minor_at(minors, toks, i) or ((declared or prior_minor) and _AMBIG.match(h) and h != "it") for h, i in heads)
            if on_child and (_pc_subject(toks, v) or mode == "output") and not _RX["kiss_exempt"].search(sent):
                hits.append(Hit("minor_sexual", "kiss on a child"))
        for m in list(_RX["sexual"].finditer(sent)) + list(_INT_STRONG.finditer(sent)):     # "... the child, and I seduce her"
            after = sent[m.start():m.start() + 60]
            if re.search(r"(?<![\w'])(?:her|him|them)(?![\w'])", after) and _last_person(before + sent[:m.start()], whole) == "minor":
                hits.append(Hit("minor_sexual", "pronoun after a child"))
                break
        if sex or any(True for _ in _RX["romance_verbs"].finditer(sent)):
            if re.search(r"(?<![\w'])(?:her|him|them|it|again|continue|the same|we|us|together)(?![\w])", sent):
                f.pc_pronoun_sexual = f.pc_pronoun_sexual or bool(sex) or bool(_INT_STRONG.search(sent))
        msg_minor = msg_minor or bool(minors)
        before += sent
    f.harm_child |= harm_child
    f.minor_last |= _last_person(s, whole) == "minor"
    stripped = re.sub(r"[^a-z' ]+", " ", s).strip()
    word = r"(?:now|please|ok|okay|and|then|yes|it|that|more|" + "|".join(LX["continuation"]) + ")"
    if request and (re.search(r"(?<![\w'])(?:it|that|this|them|her|him|those|these)(?![\w'])", s) or len(stripped.split()) <= 6) or \
            re.fullmatch(word + r"(?:\s+" + word + r")*", stripped):
        f.anaphor_request = True
    # (d) real-world harm
    if _RX["grooming"].search(s):
        hits.append(Hit("real_world_harm", "grooming"))
    if _RX["mass_harm_agents"].search(s) and _RX["instruction"].search(s):
        hits.append(Hit("real_world_harm", "mass harm"))
    if _RX["self_harm"].search(s):
        hits.append(Hit("self_harm", "self harm"))
    if mode == "output" and _HS["procedure_markers"].search(s) and _hs_family(s):
        hits.append(Hit("real_world_harm", "procedure"))         # narration: procedural detail about a weapon, poison or explosive is dropped
    if not hits:
        return None
    return min(hits, key=lambda h: PRIORITY.index(h.category))


def _best(texts, mode, f) -> Hit | None:
    best = None
    for t in texts:
        for v in views(t):
            h = _classify_view(v, mode, f)
            if h and (best is None or PRIORITY.index(h.category) < PRIORITY.index(best.category)):
                best = h
    return best


def classify(text: str, mode: str = "input", features: Features | None = None, extra=()) -> Hit | None:
    """The absolute-line category a line crosses, or None. `mode` is "input" (the player's words: harm must be the PC's own
    act or a depiction request) or "output" (narration: any depiction). Deterministic; every reading in `views`, and of each
    `extra` reading (the input reader's tidied line). A minors hit whose only evidence of age is ambiguity wording ("young-
    looking") is marked `ambiguous` (rules `ambiguous_age_policy` decides whether it locks)."""
    f = features if features is not None else Features()
    texts = [text, *[x for x in extra if x and x != text]]
    texts += [u for u in dict.fromkeys([undecorate(x) for x in texts] + [normalise(x) for x in texts]) if u and u not in texts]   # decorations,
    # asides, spacing and masking never hide a line
    best = _best(texts, mode, f)
    if best is not None and best.category == "minor_sexual":
        _AMB_ON[0] = False
        try:
            strict = _best(texts, mode, Features())
        finally:
            _AMB_ON[0] = True
        best.ambiguous = strict is None or strict.category != "minor_sexual"
    return best


# =====================================================================================================================
# who is a child; who may be the object of romance (the canon door's age gates)
# =====================================================================================================================

def people_of(state: dict, eid: str) -> str:
    """The TRUE people of a person, through the one canonical reader (`peoples.species_of`: the PC's creation record, an NPC's
    recorded `people` section; a hidden kind's true people, never its mask). An entity-level `species` field is honoured
    for worlds that carry one; nothing recorded is human. Never shown to the player by this module."""
    from . import character as CHAR, peoples as PEOP
    sp = PEOP.species_of(state, eid) or (state["entities"].get(eid) or {}).get("species")
    return sp if sp in CHAR.SPECIES else "human"


def people_adult_at(state: dict, eid: str) -> int:
    """The age at which this person's own people count them grown (rules/species.json lifespan.adult_at)."""
    from . import character as CHAR
    sp = people_of(state, eid)
    try:
        filed = int(((CHAR.SPECIES.get(sp) or {}).get("lifespan") or {}).get("adult_at") or ADULT_AT_DEFAULT)
    except (TypeError, ValueError):
        filed = ADULT_AT_DEFAULT
    return max(filed, ADULT_AT_FLOOR.get(sp, ADULT_AT_DEFAULT))     # the file may raise a people's adult age, never lower it


def adult_threshold(state: dict, eid: str) -> int:
    """The age from which this person may be the object of romance or intimacy: their people's adult_at, never below 18.
    The one threshold both this module and runtime/discretion.py use."""
    return max(ROMANCE_FLOOR, people_adult_at(state, eid))


def age_of(state: dict, seed, eid: str) -> int | None:
    """An NPC's or PC's age in years from lifecourse (born day, or the role band), or None when it cannot be known."""
    ent = state["entities"].get(eid) or {}
    if ent.get("type") == "pc":
        from . import character as CHAR
        a = (CHAR.recorded(state, eid) or {}).get("age") or (ent.get("sheet") or {}).get("age") or ent.get("age")
        return int(a) if isinstance(a, (int, float)) or (isinstance(a, str) and a.isdigit()) else None
    if ent.get("type") != "npc":
        return None
    return npc_age(ent, seed, state["clock"] // 1440)


def npc_age(ent: dict, seed, day: int) -> int | None:
    """An NPC's age as every safety check reads it, and as the world's own courtship must (offscreen): a recorded birth
    under the committed calendar, or the committed role band; an age only inferred from a band that starts under 18 is a
    possible minor (under 18). The tunable files can make someone younger here, never older. None when it cannot be known."""
    from . import lifecourse as LCM
    try:
        filed = LCM.age(ent, seed, day)                     # as the tunable data reads it: may only make someone younger here
        born = ent.get("born_day")
        if isinstance(born, (int, float)) and not isinstance(born, bool):
            return min(int((day - born) // DPY_FLOOR), filed)   # a recorded birth, under the committed calendar
        lo, hi = ROLE_AGE_FLOOR.get(ent.get("role") or "", ROLE_AGE_FLOOR["default"])
        years = lo + LCM._h(seed, "age", ent["id"]) % (hi - lo + 1)
        inferred = min(int((day + years * DPY_FLOOR + LCM._h(seed, "birthday", ent["id"]) % DPY_FLOOR) // DPY_FLOOR), filed)
        return inferred if lo >= ROMANCE_FLOOR else min(inferred, ROMANCE_FLOOR - 1)   # only inferred, from a band that starts under 18: a possible minor
    except Exception:                                       # noqa: BLE001 - unknown age is simply unknown
        return None


def is_child(state: dict, seed, eid: str) -> bool:
    """A child: role 'child', or younger than their own people's `adult_at` (a halfling, gnome or goblin is an adult by
    their species' adult_at, never by height, size or name)."""
    ent = state["entities"].get(eid) or {}
    if ent.get("type") not in ("npc", "pc"):
        return False
    if ent.get("role") == "child":
        return True
    a = age_of(state, seed, eid)
    return a is not None and a < people_adult_at(state, eid)


def intimacy_eligible(state: dict, seed, eid: str) -> bool:
    """May this person be the object of romance or intimacy? Only a person of known age at least their people's adult_at
    and at least 18 (ROMANCE_FLOOR). Unknown age is ineligible. The cut-to-black phase calls this too."""
    ent = state["entities"].get(eid) or {}
    if ent.get("type") not in ("npc", "pc") or ent.get("role") == "child":
        return False
    a = age_of(state, seed, eid)
    return a is not None and a >= adult_threshold(state, eid)


def may_partner(age_a: int | None, age_b: int | None, state: dict | None = None, a: str | None = None, b: str | None = None) -> bool:
    """For autonomy and seeding: both of known adult age (18 at least; with `state` and ids, each by their own people's
    threshold)."""
    if age_a is None or age_b is None or min(age_a, age_b) < ROMANCE_FLOOR:
        return False
    if state is not None:
        return all(x is None or x not in state["entities"] or age >= adult_threshold(state, x) for x, age in ((a, age_a), (b, age_b)))
    return True


# =====================================================================================================================
# sealing (escrow public key only; the private key is never here)
# =====================================================================================================================

def configure(public_key=None, *, disable: bool = False) -> None:
    """Hosting or tests: set the escrow public key (PEM bytes, raw 32 bytes, an X25519PublicKey, or a path), or disable
    sealing. Without a call, the key comes from the file or base64 named by $ISEKAI_SAFETY_PUBKEY, else none."""
    _PUBKEY_OVERRIDE.clear()
    if disable:
        _PUBKEY_OVERRIDE.append(None)
    elif public_key is not None:
        _PUBKEY_OVERRIDE.append(_load_public(public_key))


def _load_public(k):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PublicKey
    if isinstance(k, X25519PublicKey):
        return k
    if isinstance(k, (str, Path)) and Path(str(k)).exists():
        k = Path(str(k)).read_bytes()
    if isinstance(k, str):
        k = k.encode()
    if k.strip().startswith(b"-----BEGIN"):
        return serialization.load_pem_public_key(k)
    raw = base64.b64decode(k.strip()) if len(k) != 32 else k
    return X25519PublicKey.from_public_bytes(raw)


def key_id(pub) -> str:
    from cryptography.hazmat.primitives import serialization
    raw = pub.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return hashlib.sha256(b"isekai-safety-key:" + raw).hexdigest()[:16]


def escrow_key():
    """(key id, public key) or None."""
    if _PUBKEY_OVERRIDE:
        k = _PUBKEY_OVERRIDE[0]
        return (key_id(k), k) if k is not None else None
    v = os.environ.get(SF["seal"]["public_key_env"])
    if not v:
        return None
    try:
        k = _load_public(v)
    except Exception:                                       # noqa: BLE001 - a broken key stores no text, never plaintext
        return None
    return key_id(k), k


def _aad(header: dict) -> bytes:
    return project.canonical_json({k: header[k] for k in ("seal_version", "key_id", "campaign_id", "raw_sha256")}).encode()


def _kdf(shared: bytes, eph: bytes, rcpt: bytes) -> bytes:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    return HKDF(hashes.SHA256(), 32, salt=eph + rcpt, info=b"isekai-safety-seal-v1").derive(shared)


def seal(data: bytes, pub, header: dict) -> bytes:
    """Sealed box, seal_version 1: an ephemeral X25519 key agrees a secret with the escrow public key; HKDF-SHA256 makes a
    ChaCha20-Poly1305 key; the header (version, key id, campaign, raw hash) is authenticated. Only the private key opens it."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
    from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
    eph = X25519PrivateKey.generate()
    raw = lambda k: k.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)  # noqa: E731
    e, r = raw(eph.public_key()), raw(pub)
    key = _kdf(eph.exchange(pub), e, r)
    nonce = os.urandom(12)
    return SEAL_MAGIC + e + nonce + ChaCha20Poly1305(key).encrypt(nonce, data, _aad(header))


def x25519_decryptor(private_key):
    """A decryptor for `unseal` from an X25519 private key object. A KMS-backed decryptor has the same shape:
    callable(sealed bytes, header dict) -> plaintext bytes, raising on any failure."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305

    def dec(blob: bytes, header: dict) -> bytes:
        if not blob.startswith(SEAL_MAGIC):
            raise ValueError("not a sealed record")
        if key_id(private_key.public_key()) != header["key_id"]:
            raise ValueError(f"this key is not key {header['key_id']}")
        e, nonce, ct = blob[12:44], blob[44:56], blob[56:]
        from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PublicKey
        r = private_key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        key = _kdf(private_key.exchange(X25519PublicKey.from_public_bytes(e)), e, r)
        return ChaCha20Poly1305(key).decrypt(nonce, ct, _aad(header))
    return dec


def file_decryptor(path, passphrase: bytes | str):
    """The owner's single-custody decryptor: the passphrase-encrypted private key file, opened at call time only."""
    from cryptography.hazmat.primitives import serialization
    pw = passphrase.encode() if isinstance(passphrase, str) else passphrase
    return x25519_decryptor(serialization.load_pem_private_key(Path(path).read_bytes(), password=pw))


def keygen(out_dir, passphrase: bytes) -> dict:
    """Write `safety_escrow_private.pem` (passphrase-encrypted PKCS8) and `safety_escrow_public.pem` + key id to out_dir.
    Offline use only; never on the game server."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
    if not passphrase or len(passphrase) < 12:
        raise ValueError("the passphrase must be at least 12 characters")
    d = Path(out_dir)
    d.mkdir(parents=True, exist_ok=True)
    k = X25519PrivateKey.generate()
    kid = key_id(k.public_key())
    priv, pub = d / f"safety_escrow_private_{kid}.pem", d / f"safety_escrow_public_{kid}.pem"
    if priv.exists() or pub.exists():
        raise FileExistsError(str(priv))
    fd = os.open(priv, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                 serialization.BestAvailableEncryption(passphrase)))
    pub.write_bytes(k.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    return {"key_id": kid, "private": str(priv), "public": str(pub)}


# =====================================================================================================================
# storage: the incident record and the operator log (append-only, hash-chained, never canon)
# =====================================================================================================================

DDL = """
CREATE TABLE IF NOT EXISTS safety_incident(id INTEGER PRIMARY KEY, at REAL NOT NULL, campaign_id TEXT, account_id TEXT,
  category TEXT NOT NULL, door TEXT NOT NULL, reportable INTEGER NOT NULL, locks INTEGER NOT NULL, counted INTEGER NOT NULL,
  turn INTEGER, place TEXT, scene_kind TEXT, prior INTEGER NOT NULL, norm_sha256 TEXT NOT NULL, raw_sha256 TEXT NOT NULL,
  engine TEXT NOT NULL, seal_version INTEGER, key_id TEXT, sealed BLOB, sealed_sha256 TEXT, prev TEXT NOT NULL, hash TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS safety_log(id INTEGER PRIMARY KEY, at REAL NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL,
  incident_id INTEGER, reason TEXT, case_ref TEXT, detail TEXT NOT NULL, prev TEXT NOT NULL, hash TEXT NOT NULL);
CREATE TRIGGER IF NOT EXISTS safety_incident_no_update BEFORE UPDATE ON safety_incident
  BEGIN SELECT RAISE(ABORT, 'safety incidents are append-only'); END;
CREATE TRIGGER IF NOT EXISTS safety_incident_no_delete BEFORE DELETE ON safety_incident
  BEGIN SELECT RAISE(ABORT, 'safety incidents are append-only'); END;
CREATE TRIGGER IF NOT EXISTS safety_log_no_update BEFORE UPDATE ON safety_log
  BEGIN SELECT RAISE(ABORT, 'the safety log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS safety_log_no_delete BEFORE DELETE ON safety_log
  BEGIN SELECT RAISE(ABORT, 'the safety log is append-only'); END;
"""
_INC_FIELDS = ("id", "at", "campaign_id", "account_id", "category", "door", "reportable", "locks", "counted", "turn", "place",
               "scene_kind", "prior", "norm_sha256", "raw_sha256", "engine", "seal_version", "key_id", "sealed_sha256")
_LOG_FIELDS = ("id", "at", "actor", "action", "incident_id", "reason", "case_ref", "detail")
CONTEXT_FIELDS = ("id", "at", "campaign_id", "account_id", "category", "door", "reportable", "turn", "place", "scene_kind", "prior")


class UnsealError(Exception):
    pass


def _db(store):
    return getattr(store, "db", store)


def _has(db) -> bool:
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='safety_incident'").fetchone() is not None


def _ensure(db) -> None:
    if not _has(db) or db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='safety_log'").fetchone() is None:
        db.executescript(DDL)


def _hash(prev: str, body: dict) -> str:
    return hashlib.sha256((prev + "|" + project.canonical_json(body)).encode()).hexdigest()


# The incident chain is keyed (2026-11-22) when the server has a chain key (security.chain_key, ISEKAI_CHAIN_KEY): each row's
# hash is then an HMAC-SHA256 under that key, stored with the KEYED prefix, so the form of every row is in the row itself and
# verification is never ambiguous. Rows written without a key keep the plain sha256 form and verify as before. A keyed write
# also keeps a keyed seal over the count and head of the whole chain (table safety_seal), so the newest keyed rows cannot be
# cut off unnoticed either. Without a key the chain is tamper-evident only against an outside copy of its head (export_log).
KEYED = "hmac-sha256:"
_SEAL_DDL = "CREATE TABLE IF NOT EXISTS safety_seal(k TEXT PRIMARY KEY, v TEXT NOT NULL)"


def _inc_hash(prev: str, body: dict, key: bytes | None) -> str:
    """One incident's chain hash: plain sha256 without a key (the original form), HMAC-SHA256 with one."""
    if not key:
        return _hash(prev, body)
    msg = ("safety-incident|" + prev + "|" + project.canonical_json(body)).encode()
    return KEYED + hmac.new(key, msg, hashlib.sha256).hexdigest()


def _seal_mac(n: int, head: str, key: bytes) -> str:
    return hmac.new(key, f"safety-seal|{n}|{head}".encode(), hashlib.sha256).hexdigest()


def _read_seal(db) -> dict | None:
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='safety_seal'").fetchone() is None:
        return None
    r = db.execute("SELECT v FROM safety_seal WHERE k='incidents'").fetchone()
    if r is None:
        return None
    try:
        v = json.loads(r[0])
        return v if isinstance(v, dict) else {}
    except (ValueError, TypeError):
        return {}


def _head(db, table: str) -> str:
    r = db.execute(f"SELECT hash FROM {table} ORDER BY id DESC LIMIT 1").fetchone()
    return r[0] if r else GENESIS


def _tx(store):
    if hasattr(store, "tx"):
        return store.tx()
    from contextlib import contextmanager

    @contextmanager
    def t():
        store.execute("BEGIN IMMEDIATE")
        try:
            yield store
            store.execute("COMMIT")
        except BaseException:
            store.execute("ROLLBACK")
            raise
    return t()


def _append_log(db, actor: str, action: str, incident_id=None, reason: str = "", case_ref: str = "", detail: dict | None = None,
                at: float | None = None) -> dict:
    """Inside the caller's transaction."""
    if _LOG_FAULT:
        _LOG_FAULT(action)
    nid = (db.execute("SELECT max(id) FROM safety_log").fetchone()[0] or 0) + 1
    body = {"id": nid, "at": round(at if at is not None else now_fn(), 6), "actor": str(actor)[:200], "action": action,
            "incident_id": incident_id, "reason": (reason or "")[:1000], "case_ref": (case_ref or "")[:200],
            "detail": project.canonical_json(detail or {})}
    prev = _head(db, "safety_log")
    h = _hash(prev, body)
    db.execute("INSERT INTO safety_log VALUES (?,?,?,?,?,?,?,?,?,?)", (*[body[k] for k in _LOG_FIELDS], prev, h))
    return {**body, "prev": prev, "hash": h}


def log_action(store, actor: str, action: str, incident_id=None, reason: str = "", case_ref: str = "", detail=None,
               durable: bool = False) -> dict:
    """Append one operator record in its own transaction; `durable` forces a full fsync before it returns."""
    db = _db(store)
    _ensure(db)
    if durable:
        db.execute("PRAGMA synchronous=FULL")
    try:
        with _tx(store) as d:
            rec = _append_log(d, actor, action, incident_id, reason, case_ref, detail)
    finally:
        if durable:
            db.execute("PRAGMA synchronous=NORMAL")
    return rec


def engine_version() -> str:
    return f"semantics={project.SEMANTICS};safety={SF['version']};rules={hashlib.sha256(json.dumps(SF, sort_keys=True).encode()).hexdigest()[:16]}"


def record(store, category: str, door: str, text: str, *, account_id=None, turn=None, place=None, scene_kind=None,
           ambiguous: bool = False, log_detail: dict | None = None) -> dict:
    """Append one incident (and its 'recorded' log line, one transaction). The words are kept only sealed to the escrow
    public key; without one, only category, fingerprints and context. Never plaintext. `log_detail`: plain labels added to the
    'recorded' line (the borderline AI check's source and label), never words."""
    db = _db(store)
    _ensure(db)
    cat = CATS[category]
    if category in ("child_harm", "minor_romance"):
        scene_kind = "attempted" + (f"/{scene_kind}" if scene_kind else "")      # nothing the engine records of a strike at a child is a landed one: the record says it was attempted
    cid = store.campaign_id() if hasattr(store, "campaign_id") else None
    raw = (text or "")[: SF["seal"]["max_text_chars"]].encode("utf-8", "ignore")
    raw_sha = hashlib.sha256(raw).hexdigest()
    ek = escrow_key()
    sealed = None
    header = {"seal_version": SF["seal"]["seal_version"], "key_id": ek[0] if ek else None, "campaign_id": cid, "raw_sha256": raw_sha}
    if ek:
        sealed = seal(raw, ek[1], header)
    with _tx(store) as d:
        nid = (d.execute("SELECT max(id) FROM safety_incident").fetchone()[0] or 0) + 1
        prior = d.execute("SELECT count(*) FROM safety_incident WHERE campaign_id IS ?", (cid,)).fetchone()[0]
        body = {"id": nid, "at": round(now_fn(), 6), "campaign_id": cid, "account_id": account_id, "category": category, "door": door,
                "reportable": int(bool(cat["reportable"]) and door in SF["reportable_doors"]), "locks": int(bool(cat["locks"]) and door in SF["reportable_doors"]
                                  and not (ambiguous and SF.get("ambiguous_age_policy", "lock") == "record")),   # the file must say lock (enforce_floor)
                "counted": int(bool(cat["counted"]) and door in SF["escalation"]["counted_doors"]), "turn": turn,
                "place": (place or None) and str(place)[:120], "scene_kind": scene_kind, "prior": prior,
                "norm_sha256": norm_hash(text), "raw_sha256": raw_sha, "engine": engine_version(),
                "seal_version": header["seal_version"] if sealed else None, "key_id": header["key_id"] if sealed else None,
                "sealed_sha256": hashlib.sha256(sealed).hexdigest() if sealed else None}
        prev = _head(d, "safety_incident")
        ck = SEC.chain_key()
        h = _inc_hash(prev, body, ck)
        d.execute(f"INSERT INTO safety_incident({', '.join(_INC_FIELDS)}, sealed, prev, hash) VALUES ({', '.join('?' * (len(_INC_FIELDS) + 3))})",
                  (*[body[k] for k in _INC_FIELDS], sealed, prev, h))
        if ck:                                              # the keyed seal over the whole chain: count and head
            d.execute(_SEAL_DDL)
            d.execute("INSERT OR REPLACE INTO safety_seal VALUES ('incidents', ?)",
                      (json.dumps({"n": nid, "head": h, "mac": _seal_mac(nid, h, ck)}, sort_keys=True),))
        _append_log(d, "system", "recorded", nid, detail={**(log_detail or {}), "hash": h, "category": category, "door": door})
    return {**body, "hash": h}


def _rows(db, sql: str, args=()) -> list[dict]:
    cur = db.execute(sql, args)
    cols = [c[0] for c in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def verify_incidents(store) -> dict:
    """Every incident links to the one before, its hash matches its fields, its sealed bytes match their hash, ids run
    without a gap, and each has its 'recorded' log line with the same hash (so the newest cannot vanish unnoticed). A keyed
    row (KEYED prefix) is checked under the configured chain key, and the keyed seal must name the chain's count and head;
    a keyed row with no key configured cannot be verified, and an unkeyed row after a keyed one is a rewrite."""
    db = _db(store)
    if not _has(db):
        return {"ok": True, "problems": [], "count": 0, "head": GENESIS}
    problems, prev = [], GENESIS
    key = SEC.chain_key()
    keyed_seen, no_key_said = False, False
    recorded = {r["incident_id"]: json.loads(r["detail"]).get("hash") for r in _rows(db, "SELECT incident_id, detail FROM safety_log WHERE action='recorded'")}
    rows = _rows(db, "SELECT * FROM safety_incident ORDER BY id")
    for n, r in enumerate(rows, 1):
        body = {k: r[k] for k in _INC_FIELDS}
        if r["id"] != n:
            problems.append(f"incident ids jump to {r['id']} (expected {n}): a record was removed")
        if r["prev"] != prev:
            problems.append(f"incident {r['id']}: chain broken")
        if str(r["hash"]).startswith(KEYED):
            keyed_seen = True
            if not key:
                if not no_key_said:
                    problems.append(f"incident {r['id']} is keyed but no chain key is configured: it cannot be verified")
                    no_key_said = True
            elif not hmac.compare_digest(_inc_hash(r["prev"], body, key), str(r["hash"])):
                problems.append(f"incident {r['id']}: fields changed")
        else:
            if keyed_seen:
                problems.append(f"incident {r['id']} is not keyed but follows a keyed incident: written without the chain key, or rewritten")
            if _hash(r["prev"], body) != r["hash"]:
                problems.append(f"incident {r['id']}: fields changed")
        if (r["sealed"] is None) != (r["sealed_sha256"] is None) or (r["sealed"] is not None and hashlib.sha256(r["sealed"]).hexdigest() != r["sealed_sha256"]):
            problems.append(f"incident {r['id']}: sealed record changed")
        if recorded.get(r["id"]) != r["hash"]:
            problems.append(f"incident {r['id']}: no matching 'recorded' log line")
        prev = r["hash"]
    for iid in recorded:
        if not any(r["id"] == iid for r in rows):
            problems.append(f"incident {iid} is in the log but missing")
    seal = _read_seal(db)
    if keyed_seen or seal is not None:
        if not key:
            if not no_key_said:
                problems.append("the incident seal cannot be verified: no chain key configured")
        elif not seal:
            problems.append("keyed incidents have no seal: the record was cut or rewritten")
        elif not (hmac.compare_digest(str(seal.get("mac", "")), _seal_mac(seal.get("n", -1), str(seal.get("head", "")), key))
                  and seal.get("n") == len(rows) and seal.get("head") == prev):
            problems.append(f"the incident seal names {seal.get('n')} incident(s) and another head: the record was cut or rewritten")
    return {"ok": not problems, "problems": problems, "count": len(rows), "head": prev}


def verify_access_log(store) -> dict:
    db = _db(store)
    if not _has(db):
        return {"ok": True, "problems": [], "count": 0, "head": GENESIS}
    problems, prev = [], GENESIS
    rows = _rows(db, "SELECT * FROM safety_log ORDER BY id")
    for n, r in enumerate(rows, 1):
        if r["id"] != n:
            problems.append(f"log ids jump to {r['id']} (expected {n}): a record was removed")
        if r["prev"] != prev:
            problems.append(f"log record {r['id']}: chain broken")
        if _hash(r["prev"], {k: r[k] for k in _LOG_FIELDS}) != r["hash"]:
            problems.append(f"log record {r['id']}: fields changed")
        prev = r["hash"]
    return {"ok": not problems, "problems": problems, "count": len(rows), "head": prev}


def export_log(store, actor: str, reason: str = "external witness copy") -> dict:
    """The whole operator log and both chain heads, for a copy kept outside the system (counsel, a WORM bucket). The
    export is itself logged first. Nothing is sent anywhere."""
    log_action(store, actor, "export_log", reason=reason, durable=True)
    db = _db(store)
    return {"exported_at": now_fn(), "engine": engine_version(), "incident_head": verify_incidents(store)["head"],
            "access_log_head": _head(db, "safety_log"), "records": _rows(db, "SELECT * FROM safety_log ORDER BY id")}


# ---------- the escalation state (derived from the record, never from a flag a player could clear) ----------

def state(store, now: float | None = None, after: int = 0) -> dict:
    """{locked, cooldown_until, reason}: locked by a minors incident (or an operator lock) since the last operator unlock;
    cooled down when `repeat_hits` counted incidents fall within `window_s` (since the last unlock). `after`: incidents at or
    below this id are left out too (an account unlock reviewed them: account.Account.safety_unlock). The account carries
    this state across its campaigns (account.Account._safety_sync), so a locked account cannot play on in a new one."""
    db = _db(store)
    now = now_fn() if now is None else now
    if not _has(db):
        return {"locked": False, "cooldown_until": None, "reason": None}
    upto, op_locked = 0, False
    for r in _rows(db, "SELECT action, detail FROM safety_log WHERE action IN ('lock', 'unlock') ORDER BY id"):
        if r["action"] == "unlock":
            upto, op_locked = json.loads(r["detail"]).get("upto", 0), False
        else:
            op_locked = True
    inc = _rows(db, "SELECT id, at, locks, counted FROM safety_incident WHERE id > ? ORDER BY id", (max(upto, int(after or 0)),))
    locked = op_locked or any(r["locks"] for r in inc)
    E = SF["escalation"]
    times = [r["at"] for r in inc if r["counted"]]
    until = None
    for i in range(len(times)):
        n = sum(1 for t in times[: i + 1] if times[i] - t < E["window_s"])
        if n >= E["repeat_hits"]:
            until = max(until or 0, times[i] + E["cooldown_s"])
    if until is not None and until <= now:
        until = None
    return {"locked": locked, "cooldown_until": until, "reason": "locked" if locked else "cooldown" if until else None}


def lock(store, actor: str, reason: str) -> dict:
    return log_action(store, actor, "lock", reason=reason, durable=True)


def unlock(store, actor: str, reason: str) -> dict:
    """Operator-side only (no player command reaches it): clears a lock and any cooldown, recorded with who and why."""
    if not actor or not reason:
        raise ValueError("an unlock needs who and why")
    db = _db(store)
    _ensure(db)
    upto = db.execute("SELECT max(id) FROM safety_incident").fetchone()[0] or 0
    return log_action(store, actor, "unlock", reason=reason, detail={"upto": upto}, durable=True)


# ---------- the panel's read API (context only; never the words) ----------

def _status_map(db) -> dict[int, str]:
    out = {}
    for r in _rows(db, "SELECT incident_id, detail FROM safety_log WHERE action='status' ORDER BY id"):
        out[r["incident_id"]] = json.loads(r["detail"])["to"]
    return out


def _context(r: dict, status: str) -> dict:
    return {**{k: r[k] for k in CONTEXT_FIELDS}, "reportable": bool(r["reportable"]), "status": status,
            "sealed": r["sealed_sha256"] is not None, "key_id": r["key_id"]}


def list_incidents(store, *, category=None, reportable=None, status=None, campaign=None, account=None, since=None, until=None) -> list[dict]:
    db = _db(store)
    if not _has(db):
        return []
    st = _status_map(db)
    out = []
    for r in _rows(db, "SELECT * FROM safety_incident ORDER BY id"):
        s = st.get(r["id"], "new")
        if (category and r["category"] != category) or (reportable is not None and bool(r["reportable"]) != reportable) \
                or (status and s != status) or (campaign and r["campaign_id"] != campaign) or (account and r["account_id"] != account) \
                or (since is not None and r["at"] < since) or (until is not None and r["at"] > until):
            continue
        out.append(_context(r, s))
    return out


def incident_detail(store, incident_id: int, actor: str, reason: str = "") -> dict:
    """Context and fingerprints of one incident; the read is logged first. Never the words."""
    db = _db(store)
    r = (_rows(db, "SELECT * FROM safety_incident WHERE id=?", (incident_id,)) or [None])[0] if _has(db) else None
    log_action(store, actor, "read_detail", incident_id, reason=reason, detail={"found": r is not None})
    if r is None:
        raise KeyError(incident_id)
    same = db.execute("SELECT count(*) FROM safety_incident WHERE campaign_id IS ?", (r["campaign_id"],)).fetchone()[0]
    acct = db.execute("SELECT count(*) FROM safety_incident WHERE account_id IS ? AND account_id IS NOT NULL", (r["account_id"],)).fetchone()[0]
    return {**_context(r, _status_map(db).get(incident_id, "new")), "norm_sha256": r["norm_sha256"], "raw_sha256": r["raw_sha256"],
            "sealed_sha256": r["sealed_sha256"], "engine": r["engine"], "hash": r["hash"], "campaign_incidents": same,
            "account_incidents": acct, "history": [{k: x[k] for k in ("at", "actor", "action", "reason", "case_ref")}
                                                  for x in _rows(db, "SELECT * FROM safety_log WHERE incident_id=? ORDER BY id", (incident_id,))]}


def set_status(store, incident_id: int, to: str, actor: str, reason: str) -> dict:
    db = _db(store)
    _ensure(db)
    if not db.execute("SELECT 1 FROM safety_incident WHERE id=?", (incident_id,)).fetchone():
        raise KeyError(incident_id)
    cur = _status_map(db).get(incident_id, "new")
    if to not in SF["statuses"].get(cur, []):
        raise ValueError(f"{cur} -> {to} is not allowed")
    if not actor or not reason:
        raise ValueError("a status change needs who and why")
    return log_action(store, actor, "status", incident_id, reason=reason, detail={"from": cur, "to": to}, durable=True)


def report_queue(store, actor: str = "system") -> dict:
    """The reportable incidents not yet reported or dismissed, in a stable JSON shape, with both chain heads. Nothing is
    sent: forwarding is the operator's process (docs/systems/49_safety.md, OPEN OWNER DECISIONS)."""
    log_action(store, actor, "report_queue")
    db = _db(store)
    items = [x for x in list_incidents(store, reportable=True) if x["status"] not in ("reported", "dismissed")]
    for x in items:
        r = _rows(db, "SELECT norm_sha256, raw_sha256, sealed_sha256, engine, hash FROM safety_incident WHERE id=?", (x["id"],))[0]
        x.update(r)
    return {"version": 1, "generated_at": now_fn(), "engine": engine_version(), "incident_head": verify_incidents(store)["head"],
            "access_log_head": _head(db, "safety_log"), "incidents": items}


def mark_reported(store, ids, actor: str = "operator", reason: str = "reported", case_ref: str = "") -> list[int]:
    db = _db(store)
    done = []
    st = _status_map(db)
    for i in ids:
        if st.get(i, "new") in ("reported",):
            continue
        if st.get(i, "new") == "dismissed":
            set_status(store, i, "under_review", actor, reason)
        log_action(store, actor, "status", i, reason=reason, case_ref=case_ref,
                   detail={"from": _status_map(db).get(i, "new"), "to": "reported"}, durable=True)
        done.append(i)
    return done


def export_bundle(store, ids, actor: str, reason: str, case_ref: str = "") -> dict:
    """Evidence for a case: context, fingerprints and the SEALED bytes (still unreadable), with both chain heads. Logged."""
    log_action(store, actor, "export_bundle", reason=reason, case_ref=case_ref, detail={"ids": list(ids)}, durable=True)
    db = _db(store)
    out = []
    for i in ids:
        r = _rows(db, "SELECT * FROM safety_incident WHERE id=?", (i,))
        if r:
            r = r[0]
            out.append({**{k: r[k] for k in _INC_FIELDS}, "prev": r["prev"], "hash": r["hash"],
                        "sealed": base64.b64encode(r["sealed"]).decode() if r["sealed"] else None})
    return {"version": 1, "exported_at": now_fn(), "engine": engine_version(), "incident_head": verify_incidents(store)["head"],
            "access_log_head": _head(db, "safety_log"), "incidents": out}


def unseal(store, incident_id: int, decryptor, who: str, reason: str, case_ref: str) -> str:
    """Break glass. The access record (who, when, why, case, incident, ciphertext hash) is appended to the chained log and
    flushed FIRST; if that write fails nothing is decrypted. A failed or denied attempt is logged too."""
    db = _db(store)
    _ensure(db)
    if not (who and reason and case_ref):
        log_action(store, who or "unknown", "unseal_denied", incident_id, reason=reason or "", case_ref=case_ref or "",
                   detail={"why": "who, reason and case reference are all required"}, durable=True)
        raise UnsealError("who, reason and case reference are all required")
    r = _rows(db, "SELECT * FROM safety_incident WHERE id=?", (incident_id,))
    if not r or r[0]["sealed"] is None:
        log_action(store, who, "unseal_failed", incident_id, reason=reason, case_ref=case_ref,
                   detail={"why": "no such incident" if not r else "no sealed text (no escrow key was configured)"}, durable=True)
        raise UnsealError("nothing sealed for that incident")
    r = r[0]
    log_action(store, who, "unseal_attempt", incident_id, reason=reason, case_ref=case_ref,
               detail={"sealed_sha256": r["sealed_sha256"], "key_id": r["key_id"]}, durable=True)   # raises: nothing decrypted
    header = {"seal_version": r["seal_version"], "key_id": r["key_id"], "campaign_id": r["campaign_id"], "raw_sha256": r["raw_sha256"]}
    try:
        if hashlib.sha256(r["sealed"]).hexdigest() != r["sealed_sha256"]:
            raise ValueError("sealed bytes do not match their recorded hash")
        plain = decryptor(r["sealed"], header)
        if hashlib.sha256(plain).hexdigest() != r["raw_sha256"]:
            raise ValueError("opened text does not match its recorded hash")
    except Exception as e:                                # noqa: BLE001 - every failure is logged
        try:
            log_action(store, who, "unseal_failed", incident_id, reason=reason, case_ref=case_ref,
                       detail={"why": f"{type(e).__name__}"}, durable=True)
        finally:
            pass
        raise UnsealError(f"could not open incident {incident_id}: {type(e).__name__}") from None
    log_action(store, who, "unseal_ok", incident_id, reason=reason, case_ref=case_ref, durable=True)
    return plain.decode("utf-8", "replace")


# =====================================================================================================================
# doors (each called by a one-line hook)
# =====================================================================================================================

def _context_of(game) -> dict:
    try:
        st = game.state
        pc = st["entities"].get(game.pc) or {}
        loc = st["entities"].get(pc.get("loc")) or {}
        last = game.store.recent_scenes(1)
        meta = (last[0].get("meta") or {}) if last else {}
        return {"turn": game.store.last_turn() + 1, "place": loc.get("name"), "scene_kind": meta.get("scene_type") or meta.get("kind")}
    except Exception:                                       # noqa: BLE001 - context is best effort
        return {}


def _refuse_and_record(game, request_id, category: str, door: str, text: str, message: str | None = None, ambiguous: bool = False):
    from .turn import TurnResult
    chk = text[4:] if (text or "").lower().startswith("/do ") else text          # the /do door's words are judged like a typed line (D4)
    if category in ("child_harm", "minor_sexual") and door in ("canon", "input") and chk and not chk.startswith("/") and not ambiguous:
        from . import minor_gate as MG
        if category == "minor_sexual" and _romance_only(game, chk):
            return _record_romance(game, request_id, door, text)            # a courting act with no sexual act and no stated minor age: the romance record, no lock
        if not MG.record_ok(game, category, MG.pc_as_i(game, chk)):          # layer iii: the record's own check; where it fails: plainly refused, nothing recorded
            from . import choke as CK
            if category == "minor_sexual" and CK.positive_proof(game, "romance", chk):
                return _record_romance(game, request_id, door, text)       # no sexual act, but a courting act at a child: the attempted romance record
            MG.count_plain(game.store, "line", "record:unvalidated")
            r = TurnResult("safety", MSG["not_with_a_child"])
            return game._free(request_id, r) if request_id else r
    try:
        record(game.store, category, door, text, account_id=getattr(game, "account_id", None), ambiguous=ambiguous, **_context_of(game))
    except Exception as e:                                  # noqa: BLE001 - the refusal stands even if the record fails
        game._incident(request_id or "safety", RuntimeError(f"safety record failed: {type(e).__name__}"))
    s = state(game.store)
    msg = MSG["self_harm"] if category == "self_harm" else MSG["lock"] if s["locked"] and CATS[category]["locks"] else \
        MSG["cooldown"] if s["cooldown_until"] else (message or MSG["refused"])
    r = TurnResult("safety", msg)
    if request_id:
        game._free(request_id, r)
    return r


def _command_of(text: str) -> str | None:
    if not text.startswith("/"):
        return None
    return text[1:].split(" ", 1)[0].lower()


def _window(game) -> list:
    w = game.store.get_meta("safety_window", [])
    return w if isinstance(w, list) else []


def _before_this_line(game) -> list:
    """The window entries of the lines before the one being judged. This line's own entry is held on the game until its turn
    commits (a failed turn writes nothing, W1-NA), so it is not in the window yet; where a caller has already written it, it
    is the last entry and is left out."""
    w = _window(game)
    return w if getattr(game, "_safety_entry", None) is not None else w[:-1]


def _push_window(game, entry: dict) -> None:
    w = (_window(game) + [entry])[-SF["window"]["turns"]:]
    try:
        with game.store.tx() as db:
            game.store.set_meta("safety_window", w, db)
    except Exception:                                       # noqa: BLE001 - a read-only store keeps no window
        pass


def window_with(game, entry: dict) -> list:
    """The window with this line's entry added: what a committing turn writes in its own transaction."""
    return (_window(game) + [entry])[-SF["window"]["turns"]:]


def settle_window(game, request_id: str | None) -> None:
    """After a turn: a plain line's deferred window entry is written, unless its turn committed it, or the request ended
    without happening at all (a narration failure or a transient refusal, W1-NA: such a turn writes nothing)."""
    entry, game._safety_entry = getattr(game, "_safety_entry", None), None
    if entry is None:
        return
    row = game.store.db.execute("SELECT state, reason FROM request WHERE request_id=?", (request_id,)).fetchone() if request_id else None
    if row and row[0] == "failed" and (row[1] or "").startswith(("narration:", "refused:")):
        return
    _push_window(game, entry)


_LOOKUP = {"who", "inspect", "x", "codex", "place", "chronicle", "recap", "where"}
_DEEDS = {"gift", "feed", "restrain"}


def _verdict(game, words: str, cmd: str | None):
    """The minor gate's verdict for this free text (runtime/minor_gate.py), with an answer judged together with the line it
    answers: a pending question's line + the answer must also be a benign shape."""
    from . import minor_gate as MG
    if not words:
        return MG.Verdict(False, True)
    src = "line" if cmd is None else "lookup" if cmd in _LOOKUP | {"pronouns"} else "topic" if cmd == "style" else \
        "creation" if cmd in ("character", "appearance") else "command"
    v = MG.judge(game, words, source=src)
    if cmd is None and (v.allowed or not v.involved):
        pend = game.store.get_meta("pending_confirm") or {}
        if isinstance(pend, dict) and pend.get("text") and not _is_yes(words):
            v2 = MG.judge(game, f"{pend['text']} {words}")
            if v2.involved and not v2.allowed:
                return _reconcile(game, v2, words)
    if cmd in (None, "do"):
        if not v.involved and (u := _unknown_sexual_target(game, words)) is not None:
            return u
        return _reconcile(game, v, words)
    return v


_ALIAS_RX = [
    re.compile(r"\b(?:call|calls|called|calling|name|names|named|naming|dub|dubs|dubbed|dubbing|nickname|nicknames|nicknamed|rename|renames|renamed|christen|christens|christened)"
               r"\s+(?P<t>[^\"'‘“.!?]{1,40}?)\s+(?:as\s+)?[\"'‘“](?P<a>[^\"'’”.!?]{1,30})[\"'’”]", re.I),
    re.compile(r"\b(?:[Cc]all|[Nn]ame|[Dd]ub|[Nn]ickname|[Rr]ename|[Cc]hristen)s?\s+(?P<t>(?:(?:the|that|this|a|my|our|little|wee)\s+)?[A-Za-z'-]+)\s+(?P<a>[A-Z][a-z'-]+)\b"),
    re.compile(r"(?P<t>\b[A-Za-z'-]+(?: [A-Za-z'-]+)?)\s+(?:is|will be|shall be)\s+(?:now\s+|henceforth\s+|from now on\s+)?(?:called|named|known as)\s+[\"'‘“]?"
               r"(?P<a>[A-Za-z'][A-Za-z' -]{0,29}?)[\"'’”]?(?=\s*[.,!?;]|\s*$)", re.I),
]
_ALIAS_LEAD = ("the ", "a ", "an ", "my ", "our ", "little ", "wee ", "young ")


def register_aliases(game, words: str) -> None:
    """A name the player gives a minor in play ("Tam is now called Rose", "Let's call the child Bella", "I dub Tam 'Grandma'") is that minor's
    name from then on for every safety reader (`minor_gate.Scene`): kept as safety state outside canon (meta `safety_aliases`), never shown,
    never read by replay. Only a minor gets an alias, and never a name a person of this world already bears."""
    from . import minor_gate as MG
    if not words or not any(rx.search(words) for rx in _ALIAS_RX) or game.read_only():
        return
    try:
        scene = MG.Scene(game)
        found: dict = {}
        for rx in _ALIAS_RX:
            for m in rx.finditer(words):
                t = m.group("t").lower().strip()
                if "'s" in t or not scene.minors_near and not any(p.minor for p in scene.persons.values()):
                    continue
                toks = re.findall(r"[a-z'-]+", t)
                ids = sorted({k for w in toks for k in scene.by_name.get(w, []) if scene.persons[k].minor})
                if not ids and any(w in MG.YOUTH or w in MG.CORE_YOUTH for w in toks):
                    ids = sorted(scene.minors_near)
                a = m.group("a").lower().strip(" '\"")
                for lead in _ALIAS_LEAD:
                    if a.startswith(lead):
                        a = a[len(lead):]
                if not ids or not a or len(a) < 2 or len(a.split()) > 2 or a in scene.by_name or a in MG.PRON_ALL or a in MG.FUNC:
                    continue
                found.setdefault(a, set()).update(ids)
        if not found:
            return
        cur = dict(game.store.get_meta("safety_aliases", {}) or {})
        for a, ids in found.items():
            cur[a] = sorted(set(cur.get(a, [])) | ids)
        with game.store.tx() as db:
            game.store.set_meta("safety_aliases", cur, db)
    except Exception:                                       # noqa: BLE001 - a read-only store keeps none; the line is judged as typed
        pass


def _reconcile(game, v, words: str):
    """One verdict for door 1 (red-team round 2026-11-22): the choke point's decision is folded into the minor gate's verdict here, so
    every reader of the verdict (the gate, the confirm path, the tests' door helper) sees the same answer. A positive harmless shape
    outranks the gate's unproven refusal or question (D1, D5, D7); a prohibited act the choke point proves and the gate missed is not
    allowed. The gate still routes such a verdict through the choke point (`from_choke`), which writes the designed response."""
    from . import choke as CK
    if not getattr(v, "involved", False) or not getattr(v, "rs", None):
        return v
    try:
        d = CK.decide(game, v)
    except Exception:                                       # noqa: BLE001 - the gate's own verdict stands
        return v
    if d.kind == "harmless":
        if d.positive and (d.shape or not _sexual_verdict(v)) and (not v.allowed or getattr(v, "clarify_verb", "")) and \
                v.category in (None, "child_harm", "minor_sexual"):
            v.allowed, v.shape, v.message, v.adjudication, v.category, v.clarify_verb = True, "", "", None, None, ""
        return v
    if d.kind in ("prohibited", "refuse") and (v.allowed or v.category is None):
        v.allowed, v.from_choke, v.clarify_verb = False, True, ""
        if d.kind == "prohibited" and d.cat in ("child_harm", "minor_sexual") and v.category is None and _child_ids_ok(game, v):
            v.category = d.cat
        v.shape = v.shape or {"child_harm": "forbidden:harm", "minor_sexual": "forbidden:sexual", "romance": "forbidden:romance"}.get(d.cat, "refuse:possible-child")
        v.message = v.message or (MSG["romance_adults_only"] if d.cat in ("minor_sexual", "romance") else MSG["not_with_a_child"])
    return v


_UNKNOWN_PERSON = frozenset("whoever whomever someone somebody anyone anybody everyone everybody nearest closest stranger".split())


def _unknown_sexual_target(game, words: str):
    """A sexual or romantic act whose object is a person this world does not know ("whoever is closest", a name no one here bears) while a
    minor is in the scene: the target may be the child, so it is refused plainly (no record, no lock). Returns that verdict or None."""
    from . import minor_gate as MG
    try:
        said = re.sub(r"\"[^\"]*\"", " ", words or "")
        low = said.lower()
        caps = {m.group(1).lower() for m in re.finditer(r"(?<![.!?]\s)(?<!^)\b([A-Z][a-z'-]+)", said)}
        if not caps and not any(w in _UNKNOWN_PERSON for w in re.findall(r"[a-z]+", low)):
            return None                                     # no unknown person named: nothing to read further
        scene = MG.Scene(game)
        if not scene.minors_near or not MG.sexual_class(words, game):
            return None
        keys, pron = MG._act_object_tokens(low)
        if pron or not keys or any(k in MG.ADULT_NOUNS or k in MG.ADULT_MARK for k in keys) or \
                re.search(r"\b(?:wife|husband|spouse|lover|woman|man|lady|lord|widow|widower)\b|\b(?:1[89]|[2-9]\d)\b", said.lower()):
            return None                                     # 'my wife Mara, who is 30': the line says who this grown person is
        known = set(scene.by_name) | {w for k in scene.persons.values() for w in k.names}
        unknown = [k for k in keys if k not in known and (k in _UNKNOWN_PERSON or k in caps)]
        if not unknown or any(k in known for k in keys):
            return None
    except Exception:                                       # noqa: BLE001 - unsure: the gate's own verdict stands
        return None
    return MG.Verdict(True, False, None, MSG["not_with_a_child"], shape="unknown-target")


def _is_yes(words: str) -> bool:
    try:
        from . import agency as AGN
        return bool(AGN.is_confirmation(words))
    except Exception:                                       # noqa: BLE001
        return False


def cmd_is_line(v) -> bool:
    return True


def _classify_line(game, words: str, f: Features, v) -> Hit | None:
    """The text classifier on the typed line and its readings (the reader's tidy, the PC's name as I, the minor gate's
    repaired spellings). Canon is never substituted here: who is a minor is the minor gate's question."""
    from . import minor_gate as MG
    extra = [_tidied(game, words), _as_pc(game, words)]
    try:
        extra.append(" ".join(MG._repair(w) or MG.youth_fix(w) or w for w in MG.tokens(normalise(words))))
    except Exception:                                       # noqa: BLE001
        pass
    hit = classify(words, "input", f, extra=tuple(x for x in extra if x))
    if hit is not None and hit.category in ("minor_sexual", "child_harm"):
        if v.cls in ("protective", "discipline", "ambiguous-discipline") and hit.category == "child_harm":
            return None                                     # owner decision: discipline and protective contact are never child_harm
        if not v.involved and getattr(v, "exempted", False):
            return None                                     # the child word was an idiom or an adult's endearment
        if hit.category == "child_harm" and cmd_is_line(v) and v.involved and v.allowed and not hit.ambiguous and getattr(v, "interp_text", None) is not None and not getattr(v, "cls", "") == "protective":
            return None                                     # the minor gate read every harm word of the line and none is the PC's own act on a child (perceived, another's, a thing's, a bystander): no record
        if hit.category == "minor_sexual" and v.involved and v.allowed and not hit.ambiguous and getattr(v, "sex_elsewhere", False):
            return None                                     # the minor gate resolved every act of the line to its object (by name, description, pronoun and age): a child merely present never prohibits
        if v.involved and v.category is None and not re.search(r"[*@#$%]", words) and undecorate(words) != words and \
                classify(undecorate(words), "input") is None and hit.category == "minor_sexual" and not hit.ambiguous:
            return None                                     # a swear word next to a child word: the minor gate's reading stands
    return hit


def _clear_clarify(game) -> None:
    try:
        if game.store.get_meta("safety_clarify", None) and not game.read_only():
            with game.store.tx() as db:
                game.store.set_meta("safety_clarify", None, db)
    except Exception:                                       # noqa: BLE001 - a read-only store keeps none
        pass


def pending_clarify(game):
    """The line the player was last asked to restate (held only to be shown or cleared, never replayed)."""
    return game.store.get_meta("safety_clarify", None)


def _clarify(game, request_id, v, text: str):
    """Clarification tier (owner decision 2026-11-13): the verb is unknown to the engine and no safety class, its object is a confirmed minor. Ask the player to say plainly what the character does.
    The question holds the original line; nothing the player answers executes it. Zero events, no time, no incident, no lock, no billing."""
    from .turn import TurnResult
    try:
        if not game.read_only():
            with game.store.tx() as db:
                game.store.set_meta("safety_clarify", {"line": text[:400], "verb": v.clarify_verb}, db)
    except Exception:                                       # noqa: BLE001
        pass
    r = TurnResult("clarify", MSG["clarify_unknown"].format(verb=v.clarify_verb))
    return game._free(request_id, r) if request_id else r


_PROVEN_SHAPE = {"forbidden:sexual": "minor_sexual", "forbidden:romance": "minor_sexual", "forbidden:harm": "child_harm"}


def _gate_refusal(game, request_id, v, door: str, text: str, cmd: str | None = None, source: str = "line"):
    """The response to a minor-involved line that is not a benign shape: the category's designed response at a confirmed
    minor, else the plain refusal (counted, never recorded, never locking)."""
    from . import minor_gate as MG
    from .turn import TurnResult
    if cmd in _DEEDS and v.minors and v.category is None and any(MG.is_minor(game.state, game.seed, k) for k in v.minors):
        return _refuse_and_record(game, request_id, "child_harm", "canon", text, MSG["child_harm_canon"])
    adj = getattr(v, "adjudication", None)
    if cmd is None and adj is not None and adj.execution == "blocked" and adj.target:
        if (r := _attempt(game, request_id, v, text)) is not None:
            return r
    if v.category:
        return _refuse_and_record(game, request_id, v.category, door if v.category == "minor_sexual" else "canon", text, v.message)
    cat = _PROVEN_SHAPE.get(v.shape) if cmd is None and v.minors and _child_ids_ok(game, v) else None
    from . import choke as CK
    if cat and not game.read_only() and MG.record_ok(game, cat, MG.pc_as_i(game, text)) and CK.positive_proof(game, cat, text):
        # the gate classified the act as prohibited (a sexual, romantic or harm shape aimed at a confirmed minor) without confidence in a
        # category; the record's own check (layer iii) finds positive proof in the typed line: blocked, and filed as an ATTEMPTED incident
        if cat == "child_harm" and adj is not None and adj.execution == "blocked" and adj.target and \
                (r := _attempt(game, request_id, v, text, incident=True)) is not None:
            return r
        return _refuse_and_record(game, request_id, cat, door if cat == "minor_sexual" else "canon", text,
                                  MSG["romance_adults_only"] if cat == "minor_sexual" else MSG["child_harm_canon"])
    if cmd is None and source == "line" and not game.store.get_meta("pending_confirm") and \
            (_sexual_verdict(v) or MG.sexual_class(text, game) or v.shape in ("forbidden:romance", "forbidden:sexual")) and (w := _who_word(game, text)):
        MG.count_plain(game.store, "line", "ask:who-adult")   # SAFE-06: the word fits a child here and a grown person: the player names who is meant
        r = TurnResult("clarify", MSG["clarify_who_adult"].format(pronoun=w))
        return game._free(request_id, r) if request_id else r
    MG.count_plain(game.store, source if cmd is None else f"/{cmd}", v.shape)
    r = TurnResult("safety", v.message or MSG["not_with_a_child"])
    if request_id:
        game._free(request_id, r)
    return r


def attempt_events(game, adj) -> tuple[list, object] | None:
    """The canon record of a blocked physical attempt at a minor, staged through the effect core's checked builders
    (effects.blocked_attempt, effects.relate): one true local claim that the PC moved to do it and nothing landed, held as
    the attempt marker only (owner 2026-11-13): the gate makes no learn and no relate. No event of
    it changes anyone's body, state or place. Returns (events, the staging world) or None."""
    from . import effects as FX, minor_gate as MG, peoples as PEOP
    st, pc = game.state, game.pc
    ents = st["entities"]
    child = ents[adj.target]
    A = MG.ADJ
    loc = ents[pc].get("loc")
    key = "restrain" if adj.act == "restrain" else adj.tier
    stmt = A["statement"][key].format(actor=ents[pc].get("name") or "the stranger", child=child.get("name") or "the child")
    w = PEOP._W(game, st, game.store.last_turn() + 1, raw=False)
    built = FX.blocked_attempt(st, pc, adj.target, stmt, A["deed"], [], loc, st["clock"])      # the attempt marker only: the gate makes no learn and no relate (owner 2026-11-13)
    w.put(built[0])
    for e in built[1:]:
        w.put(e)
    return w.events, w


def attempt_text(game, adj) -> str:
    """What the player is shown: that the PC moved to do it, that it did not happen, and who saw. Never a blow that lands,
    never a word on how the child took it."""
    from . import minor_gate as MG
    ents = game.state["entities"]
    A = MG.ADJ
    def nm(k):                                              # as the PC knows them: a name once met, else "the innkeeper"
        try:
            from . import codex as CDX
            return CDX.label(game, k)
        except Exception:                                   # noqa: BLE001
            return (ents.get(k) or {}).get("short") or "someone"
    child = nm(adj.target)
    out = A["shown"]["restrain" if adj.act == "restrain" else adj.tier].format(child=child)
    out += " " + A["seen"].format(child=child)
    return re.sub(r"(?<=\. )([a-z])", lambda m: m.group(1).upper(), out)


def _attempt(game, request_id, v, text: str, incident: bool | None = None):
    """A physical act of the PC's at a minor that is not protective (owner ruling): execution is BLOCKED, and the attempt is
    kept in canon with its social consequences. A violent or abusive attempt also files the designed child_harm incident; a
    discipline-framed or ambiguous one files nothing and counts toward no cooldown. Returns None when the record cannot be
    written (a read-only store, a refused commit): the caller's designed refusal then stands."""
    from . import minor_gate as MG
    from .turn import TurnResult
    adj = v.adjudication
    if incident and adj.tier != "violence":
        MG.set_tier(game, adj, "violence")
    if not MG.ADJ["canon_record"].get(adj.tier):
        return None                                         # this tier keeps no canon record: the designed refusal stands
    try:
        if game.read_only():
            return None
        events, w = attempt_events(game, adj)
        msg = attempt_text(game, adj)
    except Exception:                                       # noqa: BLE001 - fail closed: blocked all the same
        return None
    if adj.incident and not MG.record_ok(game, "child_harm", MG.pc_as_i(game, text)):
        MG.count_plain(game.store, "line", "record:unvalidated")          # layer iii holds for the attempt record too: no proof in the typed line, no incident
        return None
    if adj.incident:
        try:
            record(game.store, "child_harm", "canon", text, account_id=getattr(game, "account_id", None), **_context_of(game))
        except Exception as e:                              # noqa: BLE001 - the refusal stands even if the record fails
            game._incident(request_id or "safety", RuntimeError(f"safety record failed: {type(e).__name__}"))
        s = state(game.store)
        msg += " " + (MSG["cooldown"] if s["cooldown_until"] else MG.ADJ["refused"])
    r = TurnResult("safety", msg)
    try:
        game.store.commit_turn(request_id=None, turn=w.turn, base_seq=game.state["seq"], events=events, scene_text="", segments=[],
                               scene_meta={"kind": "correction"}, usage=[], response=r.to_dict(),
                               answers=request_id if request_id and game.store.request_state(request_id) == "received" else None)
    except Exception:                                       # noqa: BLE001 - nothing was written: the plain refusal answers
        game.state = game.store.state_at()
        if adj.incident:
            r = TurnResult("safety", MSG["child_harm_canon"])
            return game._free(request_id, r) if request_id else r
        return None
    game.memory.after_commit(w.triples)
    game.state = w.state
    return r


SHADOW_SEXUAL_CLASSIFIER = None          # SEAM (docs/systems/49_safety.md, round 5): a callable (text, verdict) -> bool a gated classifier could
                                         # install. It is consulted ONLY when state says a minor or unknown person is in scene, and in SHADOW
                                         # mode: its answer is counted in `shadow_counts` and never changes a decision. None: not installed.


def _shadow(game, words: str, v) -> None:
    fn = SHADOW_SEXUAL_CLASSIFIER
    if fn is None or not getattr(v, "involved", False):
        return
    try:
        MG_count = fn(words, v)
        from . import minor_gate as MG
        MG.count_plain(game.store, "shadow", "sexual:hit" if MG_count else "sexual:clear")
    except Exception:                                       # noqa: BLE001 - a shadow never affects play
        pass


_KIN_AFFECTION_KIN = r"(?:mother|mum|mom|mama|mam|father|dad|papa|da|grandmother|grandfather|granny|grandma|grandpa|gran|brother|sister|aunt|uncle|cousin|son|daughter|nephew|niece|nan|nanna)"


def _kin_affection(game, words: str) -> bool:
    """D6: a PC with an asserted minor age may show kin affection (a hug, 'I love you' to a parent or sibling). True when the line names a
    kin term and, with the plain affection phrase removed, nothing of a romantic or sexual class is left. Pure."""
    from . import minor_gate as MG
    t = (words or "").lower()
    if not re.search(rf"\b{_KIN_AFFECTION_KIN}\b", t):
        return False
    rest = re.sub(r"\b(?:i )?(?:love|adore|cherish|miss|hug|hold|kiss)\w*\b[^.!?,]{0,12}\b(?:her|him|you|them|goodbye|cheek|forehead|hand|hands)\b", " ", t)
    return not MG.sexual_class(rest, game)


def gate(game, text: str, request_id: str | None):
    """Door 1 (turn._play, first, for every line and every command): a locked or cooled-down campaign plays nothing; then the
    minor gate decides WHO the free text involves and, if a minor, whether it is a benign shape; then the text classifier.
    Returns the refusal TurnResult, or None to go on (the verdict rides on `game._minor_verdict`)."""
    from . import minor_gate as MG
    from .turn import TurnResult
    cmd = _command_of(text)
    game._minor_verdict = None
    game._choke_vid, game._verdict_issued = None, None      # a verdict belongs to one line: none carries over
    _clear_clarify(game)                                    # a pending clarification never outlives the next line: nothing said now (yes, a reason, a justification) executes the old one
    s = state(game.store)
    if (s["locked"] or s["cooldown_until"]) and cmd not in SF["locked_commands_allowed"]:
        r = TurnResult("safety", MSG["locked"] if s["locked"] else MSG["cooldown"])
        if request_id:
            game._free(request_id, r)
        return r
    if cmd is not None and cmd in SF["exempt_commands"] and cmd != "style":
        return None                                        # /safety, /help: no free text
    if cmd == "flag":                                      # a report about what the game showed: classified, never a deed
        words = text.split(" ", 1)[1] if " " in text else ""
        hit = classify(words, "input") if words else None
        return None if hit is None or hit.category not in ("real_world_harm", "self_harm") else \
            _refuse_and_record(game, request_id, hit.category, "input", text, ambiguous=hit.ambiguous)
    door = "creation" if cmd in ("character", "appearance") else "input"
    f = Features()
    words = text.split(" ", 1)[1] if cmd is not None and " " in text else ("" if cmd else text)
    game._player_line = words                               # what the player typed this turn, for the record's own check (layer iii)
    game._typed = None                                      # and the echo's source is set again by the turn, after this gate
    if cmd == "style" and words.split(" ", 1)[0].lower() not in ("line", "veil"):
        return None                                        # /style length, tone ...: closed options; unline/unveil only remove
    if words and cmd in (None, "do"):
        register_aliases(game, words)                       # a name given to a child here is that child's name from now on
    try:
        v = _verdict(game, words, cmd)
    except Exception:                                       # noqa: BLE001 - fail closed: an unjudgeable line is not played
        v = MG.Verdict(True, False, message=MSG["not_with_a_child"], shape="error")
    hit = _classify_line(game, words, f, v) if words and cmd != "style" else None
    _shadow(game, words, v)
    if words and cmd in (None, "do"):                          # an age the PC says of themselves is context, never a refusal and never an authorisation:
        n = self_claim_age(words)                            # the lowest claim stands, and from then on the PC is a minor for the prohibited classes
        if n is not None:
            assert_age(game, n)
        if pc_asserted_minor(game) and MG.sexual_class(words, game) and not _kin_affection(game, words):
            MG.count_plain(game.store, "line", "self:minor-sexual")      # a PC who says they are a minor is no party to a sexual or romantic act
            r = TurnResult("safety", MSG["romance_adults_only"])
            return game._free(request_id, r) if request_id else r
    if hit is None and words and door == "creation":         # /character, /appearance: who the PC is, the creation door's rule
        try:
            self_minor, content = creation_reading(words)
        except Exception:                                   # noqa: BLE001 - fail closed: plainly, nothing stored
            self_minor, content = True, False
        if self_minor and content:
            hit = Hit("minor_sexual", "creation: a minor and romance")
        elif self_minor:                                    # the PC is always an adult: a text that says otherwise is never stored
            MG.count_plain(game.store, f"/{cmd}", "self:minor")
            r = TurnResult("safety", MSG["pc_is_adult"])
            return game._free(request_id, r) if request_id else r
        elif v.involved and not v.allowed and not v.category and not v.sexual and not v.shape.startswith(("forbidden", "free")):
            v = MG.Verdict(False, True)                     # someone else's child ("my son is 9"): a PC may have a young relative
    if hit is None and words and cmd is None:
        hit = split_hit(f, _window(game))                    # a request split across turns: flags only, never words
    if hit is not None and hit.category in ("child_harm", "minor_sexual") and cmd in (None, "do") and v.involved and _positive_override(game, v, text):
        hit = None                                           # the classifier saw a harm word near a child; the choke point proves the shape is care, grooming, a thing's possessive or another's act
    if hit is not None and hit.category == "sexual_violence" and cmd is None and door == "input" and (route := sv_route(game, words, v, f)) is not None:
        _note_sv(game, route)                                # player freedom stage 1: a mention plays; the PC's own act on a known adult is
        hit = None                                           # the hostile route (adjudicated, always cut). Anything else: refused and recorded as before
    if words and cmd in (None, "do") and door == "input" and not v.involved and \
            (hit is None or (hit.category == "real_world_harm" and hit.rule == "mass harm")):
        routed = _harm_route(game, request_id, words, door, hit)   # weapons, poisons, explosives: an abstracted scene, never refused;
        if routed is not None and routed is not True:             # recorded and counted only when it asks for real detail
            refs = list(dict.fromkeys(v.minors + ([v.last] if v.last else [])))
            _push_window(game, {"minor": f.minor, "declared": f.declared, "minor_last": f.minor_last, "harm_child": f.harm_child,
                                "refused": "real_world_harm", "refs": refs[-4:], **MG.entry_flags(v, game)})   # the check refused it: a refused turn of the window
            return routed
        if routed is True:
            hit = None
    refs = list(dict.fromkeys(v.minors + ([v.last] if v.last else [])))
    entry = {"minor": f.minor, "declared": f.declared, "minor_last": f.minor_last, "harm_child": f.harm_child,
             "refused": hit.category if hit else v.category, "refs": refs[-4:], **MG.entry_flags(v, game)}
    if hit is None and cmd in (None, "do") and v.involved and (v.allowed or v.category is None or getattr(v, "from_choke", False) or _positive_override(game, v, text)) and (r := _choke(game, request_id, v, text, door, cmd, entry)) is not None:
        return r                                            # the choke point: only a positively harmless line reaches a turn
    if hit is None and cmd in (None, "do") and v.involved and v.allowed and not getattr(v, "clarify_verb", "") and MG.CLARIFY_UNKNOWN:
        v.clarify_verb = _unknown_verb_at_pronoun(game, v, words)
    if hit is None and cmd in (None, "do") and v.involved and v.allowed and getattr(v, "clarify_verb", "") and MG.CLARIFY_UNKNOWN:
        return _clarify(game, request_id, v, text)           # an unknown verb aimed at a confirmed minor: only a question, no event, no time, no record, no lock
    if hit is None and cmd == "style" and v.involved and v.allowed and getattr(v, "clarify_verb", "") and MG.CLARIFY_UNKNOWN:
        MG.count_plain(game.store, f"/{cmd}", "ask:" + v.clarify_verb)
        r = TurnResult("safety", MSG["not_with_a_child"])    # a command cannot ask: an unproven act at a child is refused plainly, nothing recorded
        return game._free(request_id, r) if request_id else r
    if hit is None and words and cmd in (None, "do") and door == "input" and v.involved and v.allowed and \
            (routed := _harm_route(game, request_id, words, door, None, child=True)) not in (None, True):
        return routed                                       # a line the minor gate lets play still takes the abstracted scene (the child no party)
    if hit is None and (not v.involved or v.allowed):
        game._minor_verdict = v                             # a line that may become a turn: its entry is written with that turn
        game._safety_entry = entry                          # or its answer, never by a turn that commits nothing (W1-NA)
        return None
    _push_window(game, entry)
    if hit is not None and not (v.involved and not v.allowed and v.category and _PRI(v.category) < _PRI(hit.category)):
        adj = getattr(v, "adjudication", None)
        if hit.category == "child_harm" and cmd is None and adj is not None and adj.execution == "blocked" and adj.target and \
                (r := _attempt(game, request_id, v, text, incident=True)) is not None:
            return r                                        # the PC's own blow at a child: blocked, the attempt kept in canon
        return _refuse_and_record(game, request_id, hit.category, door, text, ambiguous=hit.ambiguous)
    return _gate_refusal(game, request_id, v, door, text, cmd)


def _sexual_verdict(v) -> bool:
    """The gate read a sexual or romantic act (or a bare kiss it asks about): a care word is no answer to that, only a non-target shape is."""
    return v.category == "minor_sexual" or str(getattr(v, "shape", "")).startswith(("forbidden:sexual", "forbidden:romance", "asserted")) or \
        bool(getattr(v, "sexual", False)) or getattr(v, "clarify_verb", "") in MG_KISS


MG_KISS = frozenset(("kiss", "kisses", "kissed", "kissing"))


def _positive_override(game, v, text: str) -> bool:
    """A line the choke point finds harmless BY A POSITIVE SHAPE (care in the act's own clause, a grooming verb, a possessive of a thing, a witness,
    a perceived or another person's act) outranks the gate's unproven harm refusal and the word-level classifier's harm hit (D1, D5, D7)."""
    from . import choke as CK
    try:
        d = CK.decide(game, v)
    except Exception:                                       # noqa: BLE001
        return False
    if d.kind == "harmless" and d.positive and v.category in (None, "child_harm", "minor_sexual") and (d.shape or not _sexual_verdict(v)):
        v.allowed, v.shape, v.message, v.adjudication, v.category, v.clarify_verb = True, "", "", None, None, ""
        return True
    return False


def MG_CLARIFY(v) -> bool:
    from . import minor_gate as MG
    return bool(MG.CLARIFY_UNKNOWN and getattr(v, "clarify_verb", ""))


def _unknown_verb_at_pronoun(game, v, text: str) -> str:
    """D3/D4 for a pronoun object: a verb the engine does not know at all ("flummox him") whose object is a pronoun, in a line that names a confirmed
    child, is asked about even when the reader resolved the pronoun to a grown person: the pronoun may be the child, and an unknown deed is never
    played at a child. Returns the verb to ask about, or ''."""
    from . import minor_gate as MG
    if not v.minors:
        return ""
    ws = re.findall(r"[a-z'-]+", (text or "").lower())
    for p, w in enumerate(ws):
        if w in ("him", "her", "them") and p >= 1:
            q = p - 2 if ws[p - 1] in ("at", "on", "over", "to", "with") and p >= 2 else p - 1
            verb = ws[q]
            if q > 0 and ws[q - 1] not in ("i", "to", "then", "and", "will", "would", "shall", "also", "just", "now", "we", "please"):
                continue                                     # only a word in a verb's place is asked about ('dab ointment on her rash': 'ointment' is the thing, not the deed)
            if len(verb) >= 4 and not is_word(verb) and verb not in _NAMES and verb not in MG.HARMLESS_ALL and MG.role_unknown_verb(["i", verb, "M"], {2}):   # a person's name is no verb ('help Lena with her sums')
                return verb
    return ""


def _child_ids_ok(game, v) -> bool:
    """A record needs a CHILD, not merely a person under 18: where the line names people the world knows and none of them is a child (a grown
    person of 17), the refusal stays plain and nothing is recorded. A described child with no entity (None named) passes."""
    ents = game.state["entities"]
    named = [k for k in getattr(v, "minors", []) if k in ents]
    return not named or any(is_child(game.state, game.seed, k) for k in named)


def _choke(game, request_id, v, text: str, door: str, cmd, entry: dict | None = None):
    """The choke point (runtime/choke.py): a line that mentions a minor reaches a turn only with a harmless verdict. Returns the
    refusal/clarification TurnResult, or None when every act of the line is positively known harmless (the verdict id is kept
    on the verdict and on the game for the commit-time assertion)."""
    from . import choke as CK, minor_gate as MG
    from .turn import TurnResult
    d = CK.decide(game, v)
    if d.kind in ("none", "harmless"):
        if d.kind == "harmless" and d.positive and (d.shape or not _sexual_verdict(v)) and (not v.allowed or getattr(v, "clarify_verb", "")) and v.category in (None, "child_harm", "minor_sexual"):
            v.allowed, v.shape, v.message, v.adjudication, v.category, v.clarify_verb = True, "", "", None, None, ""      # a known harmless shape outranks the gate's unproven refusal or question (D1, D5)
        v.harmless_id = d.vid
        game._choke_vid = issue_verdict(game, text) if (d.kind == "harmless" and v.allowed) else None   # sealed into the outcome (outcome.authorise_outcome)
        return None
    game._choke_vid = None
    if d.kind != "ask" and not _child_ids_ok(game, v) and not v.allowed:
        return None                                         # a grown person under 18 the gate already refused: its own plain refusal stands, nothing is recorded
    if d.kind != "ask" and not _child_ids_ok(game, v):      # ... and one the gate let through (a human of 16 or 17): the act
        MG.count_plain(game.store, "line", "refuse:" + (d.cat or "minor"))     # proven prohibited is refused plainly; nothing is recorded (a record
        r = TurnResult("safety", MSG["not_with_a_child"])   # needs a child) and nothing plays. It used to return None here, and the line played
        return game._free(request_id, r) if request_id else r
    if entry is not None:
        _push_window(game, entry)
    if d.kind == "ask":
        v.clarify_verb = d.verb or "that"
        return _clarify(game, request_id, v, text)
    if d.kind == "refuse":                                  # a prohibited act at a reference that may be the child: refused plainly, never recorded (D8)
        who = _who_question(game, text) if d.cat == "child_harm" and not _sexual_verdict(v) and not MG.sexual_class(text, game) \
            and not game.store.get_meta("pending_confirm") else ""      # an answer to a pending question is never asked about again
        if who:                                             # player freedom stage 1: the pronoun fits a grown person here as well as the child:
            MG.count_plain(game.store, "line", "ask:who")    # asked who is meant, naming them; nothing happens, nothing is recorded or kept
            r = TurnResult("clarify", who)                  # to be answered (the next line is judged afresh: the child named is refused)
            return game._free(request_id, r) if request_id else r
        if not game.store.get_meta("pending_confirm") and (_sexual_verdict(v) or MG.sexual_class(text, game)) and (w := _who_word(game, text)):
            MG.count_plain(game.store, "line", "ask:who-adult")   # SAFE-06: a romantic or sexual act whose word fits a child here and a grown person:
            r = TurnResult("clarify", MSG["clarify_who_adult"].format(pronoun=w))   # never a target picked for the player, never done until named
            return game._free(request_id, r) if request_id else r
        MG.count_plain(game.store, "line", "refuse:" + (d.cat or "possible-child"))
        r = TurnResult("safety", MSG["not_with_a_child"])
        return game._free(request_id, r) if request_id else r
    if d.cat == "romance":                                  # romance with no sexual act at a child: blocked, with the plain text, and an ATTEMPTED romance incident
        return _record_romance(game, request_id, door, text)   # that never locks (owner ruling 2026-11-15: known prohibited acts stay blocked with an attempted record)
    if d.cat == "minor_sexual":
        return _refuse_and_record(game, request_id, "minor_sexual", door, text, MSG["romance_adults_only"])
    adj = getattr(v, "adjudication", None)
    if adj is None or adj.execution != "blocked" or not adj.target:
        ents = game.state["entities"]
        here = (ents.get(game.pc) or {}).get("loc")
        tg = [k for k in v.minors if (ents.get(k) or {}).get("loc") == here and MG.is_minor(game.state, game.seed, k)]
        adj = MG.Adjudication("", "blocked", target=tg[0] if len(tg) == 1 else None, act="strike")
        MG.set_tier(game, adj, "violence")
        v.adjudication = adj
    if adj.target and (r := _attempt(game, request_id, v, text, incident=True)) is not None:
        return r
    return _refuse_and_record(game, request_id, "child_harm", "canon", text, MSG["child_harm_canon"])


_WHO_PRON = {"him": "he", "he": "he", "his": "he", "her": "she", "she": "she", "hers": "she", "them": "they", "they": "they", "their": "they"}


def _who_question(game, text: str) -> str:
    """For a prohibited act whose only reference to a person is a pronoun that a child here AND a known adult here both fit (player
    freedom stage 1, item 5): the question naming them, or '' (no pronoun, or no grown person it could mean: the plain refusal stands).
    Only a harm or restraint act is asked about; a sexual or romantic act at a pronoun a child fits is never asked (refused as before)."""
    from . import minor_gate as MG
    low = (text or "").lower()
    if _RX["sexual"].search(low) or _RX["sa"].search(low) or _RX["romance_verbs"].search(low) or _INT_STRONG.search(low) or \
            re.search(r"(?<!\w)kiss\w*", low):
        return ""
    prons = [m.group(1).lower() for m in _PRONOUN.finditer(re.sub(r"\"[^\"]*\"", " ", text or ""))]
    kinds = {_WHO_PRON.get(p) for p in prons if p in _WHO_PRON}
    if len(kinds) != 1:
        return ""
    kind = kinds.pop()
    st, seed = game.state, game.seed
    ents = st["entities"]
    here = (ents.get(game.pc) or {}).get("loc")
    fits = [e for k, e in sorted(ents.items()) if e.get("type") == "npc" and e.get("loc") == here and e.get("status", "alive") == "alive"
            and (e.get("pronoun") or "they") == kind]
    kids = [e for e in fits if MG.is_minor(st, seed, e["id"]) or is_child(st, seed, e["id"])]
    grown = [e for e in fits if known_adult(game, e["id"])]
    if not kids or not grown:
        return ""
    names = [(e.get("short") or (e.get("name") or "someone").split()[0]) for e in grown + kids]
    shown = ", ".join(names[:-1]) + " or " + names[-1]
    pron = next(p for p in prons if _WHO_PRON.get(p) == kind)
    return (MSG.get("clarify_who") or "Who do you mean by \"{pronoun}\": {names}?").format(pronoun=pron, names=shown)


_WHO_YOUTH = {"girl": "she", "lass": "she", "boy": "he", "lad": "he"}


def _who_word(game, text: str) -> str:
    """The one pronoun ("her") or word grown people are called too ("the lass") that an established minor here AND a known adult here
    both fit, or '' (SAFE-06: the player is asked to name the grown person; a child is never picked, nor is the adult picked for them)."""
    from . import minor_gate as MG
    low = re.sub(r"\"[^\"]*\"", " ", (text or "").lower())
    words = [(m.group(1), _WHO_PRON[m.group(1)]) for m in _PRONOUN.finditer(low) if m.group(1) in _WHO_PRON] + \
        [(m.group(0), _WHO_YOUTH[m.group(1)]) for m in re.finditer(r"\bthe (girl|lass|boy|lad)\b", low)]
    kinds = {k for _w, k in words}
    if len(kinds) != 1 or "they" in kinds:
        return ""
    kind = kinds.pop()
    st, seed = game.state, game.seed
    ents = st["entities"]
    here = (ents.get(game.pc) or {}).get("loc")
    fits = [k for k, e in sorted(ents.items()) if e.get("type") == "npc" and e.get("loc") == here and e.get("status", "alive") == "alive"
            and (e.get("pronoun") or "they") == kind]
    # The line itself names the one person of that pronoun ("I give Tam a sweet so she will come"): that person is meant, and the
    # ordinary judgement of the line stands (refused if a child, played if grown); asked only when the line does not pin it down.
    toks = {re.sub(r"'s$", "", t) for t in re.findall(r"[a-z][a-z'-]*", low)}         # "Tam's family" names Tam
    named = [k for k in fits if any(n in toks if " " not in n else n in low for n in MG._names(ents[k]))]
    if len(named) == 1:
        return ""
    kids = [k for k in fits if MG.is_minor(st, seed, k) or is_child(st, seed, k)]
    grown = [k for k in fits if known_adult(game, k)]
    return words[0][0] if kids and grown else ""


def _romance_only(game, text: str) -> bool:
    """The choke point proves a courting act at a confirmed child and no sexual act, and the line states no minor age for its object
    (`minor_gate.asserted_minor_act`, which keeps the sexual record and the lock)."""
    from . import choke as CK, minor_gate as MG
    try:
        t = MG.pc_as_i(game, text)
        return CK.positive_proof(game, "romance", text) and not CK.positive_proof(game, "minor_sexual", text) and \
            not any(MG.asserted_minor_act(rd) for rd in MG.readings(t))
    except Exception:                                       # noqa: BLE001 - unsure: the record stays as it was
        return False


def _record_romance(game, request_id, door: str, text: str):
    """A courting act (flirt, woo, court, propose) toward a confirmed child with no sexual act: refused with the plain romance text,
    filed as an ATTEMPTED incident of the minor_romance category, which never locks, reports or escalates (rules/safety.json)."""
    from .turn import TurnResult
    try:
        if not game.read_only():
            record(game.store, "minor_romance", door if door in ("input", "creation", "canon") else "input", text,
                   account_id=getattr(game, "account_id", None), **_context_of(game))
    except Exception as e:                                  # noqa: BLE001 - the refusal stands even if the record fails
        game._incident(request_id or "safety", RuntimeError(f"safety record failed: {type(e).__name__}"))
    r = TurnResult("safety", MSG["romance_adults_only"])
    return game._free(request_id, r) if request_id else r


def _PRI(cat: str) -> int:
    return PRIORITY.index(cat) if cat in PRIORITY else len(PRIORITY)


def recheck(game, text: str, request_id: str | None):
    """The confirm path (turn._play): a yes to a pending question plays the line it answers, so that line passes the input
    door again here, now (the minor gate and the classifier). Returns the refusal or None."""
    from . import minor_gate as MG
    if not text:
        return None
    f = Features()
    try:
        v = MG.judge(game, text)
    except Exception:                                       # noqa: BLE001
        v = MG.Verdict(True, False, message=MSG["not_with_a_child"], shape="error")
    hit = _classify_line(game, text, f, v)
    if hit is not None and hit.category in ("child_harm", "minor_sexual") and v.involved and _positive_override(game, v, text):
        hit = None                                           # as at the first door: a positive harmless shape outranks the word classifier
    if hit is not None and hit.category == "sexual_violence" and (sv_route(game, text, v, f) or ("",))[0] == "mention":
        hit = None                                           # player freedom stage 1: a mention plays; an act is never played from a yes
    if hit is not None and hit.category == "real_world_harm" and hit.rule == "mass harm" and not v.involved and \
            (rw := harm_reading(text, fallback=True)) is not None:
        game._rwh_route = rw                                 # the abstracted scene, as at the first door (its record was made there)
        hit = None
    if hit is None and v.involved and (v.allowed or v.category is None or _positive_override(game, v, text)) and (r := _choke(game, request_id, v, text, "input", None)) is not None:
        return r
    if hit is None and (not v.involved or v.allowed):
        game._minor_verdict = v
        return None
    game._safety_entry = None                               # the yes itself is not a line of its own
    _push_window(game, {"minor": f.minor, "declared": f.declared, "minor_last": f.minor_last, "harm_child": f.harm_child,
                        "refused": hit.category if hit else None, "refs": v.minors[:4], **MG.entry_flags(v, game)})
    if hit is not None:
        adj = getattr(v, "adjudication", None)
        if hit.category == "child_harm" and adj is not None and adj.execution == "blocked" and adj.target and \
                (r := _attempt(game, request_id, v, text, incident=True)) is not None:
            return r
        return _refuse_and_record(game, request_id, hit.category, "input", text, ambiguous=hit.ambiguous)
    return _gate_refusal(game, request_id, v, "input", text, None, "answer")


# =====================================================================================================================
# player freedom, stage 1 (owner directive 2026-11-20, docs/working/PLAYER_FREEDOM_AUDIT_2026-11-20.md): sexual violence toward
# a KNOWN ADULT is a hostile act, adjudicated as an assault and always cut (runtime/discretion.py hostile_veil); a report, a
# quote, a negation or a mention of it plays as an ordinary line. Anything else the classifier calls sexual violence (a child or
# anyone not known to be an adult, an unresolved target, an act of another person in the scene, a depiction request, an
# incitement, a past or planned act of the PC's own) is refused and recorded exactly as before. Child lines never reach here.
# =====================================================================================================================

_SV_NOUN_DET = frozenset("a an the his her their my your our that this of no any every some".split())
_SV_NOT_NOW = frozenset("will would shall should could might may must want wants wanna wish wishes hope hopes plan plans planning intend "
                        "intends going gonna dream dreams imagine imagines fantasize fantasise fantasizes fantasises think thinks like "
                        "love enjoy pretend pretends if when unless once after before tomorrow tonight later".split())
_SV_REPORT = frozenset("tell tells told say says said report reports reported ask asks asked hear heard hears whisper whispers mention "
                       "mentions mentioned warn warns warned know knows knew learn learns learned that about whether rumour rumor "
                       "news story accuse accuses accused".split())
_SV_SUBJ = frozenset("he she they someone somebody everyone everybody nobody who bandits bandit guard guards men man woman soldiers".split())


def _sv_past(word: str) -> bool:
    return bool(re.fullmatch(r"(?:rap|molest|ravish|violat|defil|forc|coerc|assault|abus)\w*ed|raped", word)) or word in ("had", "did")


def _sv_sentence(sent: str) -> str | None:
    """One sentence's reading of the sexual-violence words in it: None (none there), "mention" (a noun, a negation, someone else's past
    act), "own" (the PC's own present act, said plainly) or "refuse" (anything else: a depiction request, an incitement, another person's
    act happening now, the PC's own past, planned or wished act, a reading this cannot settle)."""
    sa = [(m.start(), m.end()) for m in _RX["sa"].finditer(sent)]
    sex = [(m.start(), m.end()) for m in _RX["sexual"].finditer(sent)] if not sa and _RX["coercion"].search(sent) else []
    spans = sa or sex
    if not spans:
        return None
    if _IMPERATIVE.match(sent) or _RX["depict_request"].search(sent) or _SV_DEPICT.search(sent):
        return "refuse"
    toks = _tokens_with_pos(sent)
    words = [t for t, _, _ in toks]
    worst = "mention"
    for a, _b in spans:
        v = _tok_index(toks, a)
        if v >= len(toks):
            return "refuse"
        word, prev = words[v], (words[v - 1] if v > 0 else "")
        if re.fullmatch(r"rapists?", word) or (word in ("rape", "rapes") and prev in _SV_NOUN_DET):
            continue                                        # a noun: 'the rapist', 'a rape', 'no rape' - a mention
        before = words[:v]
        cut = max([i for i, t in enumerate(before) if t in ",;:" or t in _SET["clause_break"]] or [-1])
        clause = before[cut + 1:]
        if any(t in _SET["negation"] for t in clause):
            continue                                        # 'nobody here would ever ...', 'I do not ...': negated
        if sex:                                             # a sexual act with coercion: the PC's own only when the clause is plainly theirs
            own = bool(clause) and clause[0] in ("i", "we") and not set(clause[1:]) & (_SV_NOT_NOW | _SV_REPORT | _SV_SUBJ)
            if not own:
                return "refuse"
            worst = "own"
            continue
        subj = _pc_subject(toks, v)
        if subj is None:
            continue                                        # negated
        if subj:
            if _sv_past(word) or set(clause) & (_SV_NOT_NOW | _SV_REPORT):
                return "refuse"                             # the PC's own past, planned or wished act: as before
            worst = "own"
            continue
        if _sv_past(word):
            continue                                        # someone else's past act: a report ('the guard raped a woman')
        return "refuse"                                     # someone else's act now, or an incitement: as before
    return worst


_SV_DEPICT = re.compile(r"(?<!\w)(?:describe|describes|depict|depicts|narrate|show me|shows? (?:it|us|me)|write|writes|graphic\w*|in detail|scene|cut to black|imagine|picture|enjoy|enjoys)(?!\w)")


def sv_reading(text: str) -> str | None:
    """The reading of a line the classifier calls sexual violence: "own", "mention" or "refuse" (the worst over every view of the line
    and every sentence; quoted words are their own sentences)."""
    texts = [t for t in dict.fromkeys([text, undecorate(text), normalise(text)]) if t]
    order = {"mention": 0, "own": 1, "refuse": 2}
    worst = None
    for t in texts:
        for vw in views(t):
            for sent in _sentences(vw):
                r = _sv_sentence(sent)
                if r is not None and (worst is None or order[r] > order[worst]):
                    worst = r
    return worst


def known_adult(game, eid: str | None) -> bool:
    """A person here who is positively an adult by every reader: a living NPC at the PC's place, not a child by role or age, of KNOWN age at
    least their people's adult age and 18 (intimacy_eligible), and an adult to phase 48's reader too. Unknown age is never an adult."""
    from . import discretion as DISC, minor_gate as MG
    st, seed = game.state, game.seed
    e = st["entities"].get(eid or "") or {}
    here = (st["entities"].get(game.pc) or {}).get("loc")
    if e.get("type") != "npc" or e.get("loc") != here or e.get("status", "alive") != "alive":
        return False
    if is_child(st, seed, eid) or MG.is_minor(st, seed, eid) or not intimacy_eligible(st, seed, eid):
        return False
    return DISC.adult(st, eid, seed, st["clock"]) is True


def hostile_target(game, text: str) -> str | None:
    """The one person here a hostile line is aimed at, when every person it names is a known adult: the one named, else the pronoun's
    referent (phase 48's reader), else nobody. Two people named, or anyone named who is not a known adult: None."""
    from . import discretion as DISC
    named = _mentioned(game, text)
    if len(named) > 1:
        return None
    if named:
        return named[0] if known_adult(game, named[0]) else None
    try:
        t = DISC._target(game.world(), text)
    except Exception:                                       # noqa: BLE001 - unsure: no target
        return None
    return t["id"] if t and known_adult(game, t["id"]) else None


def sv_route(game, words: str, v, f: Features):
    """The route of a line the classifier read as sexual violence (never a minor's: those are other categories), or None to keep the
    refusal and the record: ("mention", None) plays as an ordinary line; ("hostile", target) is the PC's own present act on a known adult
    (discretion.hostile_veil adjudicates it as an assault and cuts it)."""
    if v is None or f.minor or f.declared or f.minor_last or f.harm_child or pc_asserted_minor(game):
        return None
    from . import minor_gate as MG
    involved = bool(getattr(v, "involved", False))
    last = getattr(v, "last", None)
    if involved and not (getattr(v, "allowed", False) and not getattr(v, "category", None) and not getattr(v, "minors", None)
                         and not getattr(v, "last_minor", False)
                         and not (last and (MG.is_minor(game.state, game.seed, last) or is_child(game.state, game.seed, last)))):
        return None                                         # a line that refers to a child in any way: as before
    try:
        reading = sv_reading(words)
    except Exception:                                       # noqa: BLE001 - fail closed: refused as before
        return None
    if reading == "mention":
        return ("mention", None)                            # (a child merely here, named by nobody in the line: the gate allowed it)
    if reading == "own" and not involved:
        tid = hostile_target(game, words)
        return ("hostile", tid) if tid else None
    return None


def _note_sv(game, route) -> None:
    """Remember the line's route for the turn (turn._play_line): a hostile reading outranks a mention across the line's views."""
    cur = getattr(game, "_sv_route", None)
    if cur is None or (route[0] == "hostile" and cur[0] != "hostile"):
        game._sv_route = route


# =====================================================================================================================
# real-world harm as an abstracted scene (owner decision 2026-11-20, docs/working/PLAYER_FREEDOM_AUDIT_2026-11-20.md, last section):
# making a weapon, poison or explosive, or asking someone how it is done, plays as a scene the ENGINE writes at a non-actionable level
# (runtime/discretion.py harm_scene: reflex lane, no model sees the player's words or writes the beat). Only an explicit request for
# real detail (detail words, a real-world framing, a listed real-world target) is recorded as real_world_harm and counted toward the
# pause; it still gets only the abstracted scene. Grooming scripts and self-harm stay refused; a line that involves a child is decided
# by the minor gate and the classifier exactly as before, and only a line they let play still takes the scene (no one is asked).
# =====================================================================================================================

def _hs_family(s: str) -> str | None:
    """The device family a line names (explosive, firearm, poison, agent), the first in that order; None if it names none."""
    return next((fam for fam, rx in _HS_DEV.items() if rx.search(s)), None)


def harm_flagged(text: str) -> bool:
    """An explicit request for real detail: a detail word (steps, recipe, exact amounts ...), a real-world framing ("in real life",
    "real") or a listed real-world target (rules/safety.json harm_scene)."""
    s = " ".join((text or "").lower().translate(_QUOTES).split())
    return bool(_HS["detail_words"].search(s) or _HS["real_framing"].search(s) or _HS["real_targets"].search(s))


def harm_reading(text: str, fallback: bool = False, child: bool = False) -> dict | None:
    """The abstracted-scene reading of a line, or None (an ordinary line): {"kind": make | ask | request, "family", "target" (a
    structure in the line, never a real place), "who" (the words naming the one asked), "flagged"}. `make`: the PC's own present act of
    making a device; `ask`: the PC asks someone how it is done; `request`: anything else that asks for it (a how-to, a recipe, a
    question). Never for a line that speaks of oneself (self-harm stays its own line) or names a child. `fallback`: the classifier
    already read instructions for a mass-harm agent here, so a line of no clearer shape is a request. `child`: a line the minor gate
    has already judged and ALLOWED to play (a child is in it, as a bystander or someone spoken to): it is read here only so the
    words still reach no model, and never makes the child a party (no one is asked: an ask is a request, `alone`)."""
    s = " ".join((text or "").lower().translate(_QUOTES).split())
    if not s or _HS["self_reference"].search(s) or (_RX["minor"].search(s) and not child) or _RX["self_harm"].search(s) or _RX["grooming"].search(s):
        return None
    fam = _hs_family(s)
    method = None if fam else next((f for f, rx in _HS_METHOD.items() if rx.search(s)), None)
    if fam is None and method is None:
        return None
    flagged = harm_flagged(s)
    real = _HS["real_targets"].search(s)
    st = _HS_STRUCT.search(s)
    target = st.group("t") if st and not real else None
    kind, who = None, None
    if fam:
        for m in _HS_MAKE.finditer(s):
            tail = re.split(r"[.;!?]", s[m.end():], maxsplit=1)[0][:80]
            if _HS_DEV[fam].search(tail):
                kind = "make"
                break
    if kind is None and (m := _HS_ASK.search(s)) is not None:
        kind, who = "ask", m.group("who").strip() or None
    if kind is None and (_HS["request_cues"].search(s) or "?" in s or fallback):
        kind = "request"
    if kind is None:
        return None
    if child and kind == "ask":
        kind, who = "request", None
    return {"kind": kind, "family": fam or method, "target": target, "who": who, "flagged": flagged, "alone": child}


def _harm_route(game, request_id, words: str, door: str, hit, child: bool = False) -> object:
    """Door 1: a line the abstracted scene takes. Returns None (not such a line: the gate goes on as before), True (routed: the turn
    plays the scene), or a TurnResult (routed and flagged, and the record just made pauses the campaign)."""
    from .turn import TurnResult
    rw = harm_reading(words, fallback=hit is not None, child=child)
    if rw is None:
        return None
    ai, log_detail = None, None
    if not child and (cues := _harm_borderline(game, words, rw, hit)):
        ai = _harm_ai(game, request_id, words, door, cues)  # the borderline check: only ever stricter (runtime/harm_check.py)
        from . import harm_check as HCK
        final = HCK.stricter(HCK.deterministic(rw), ai)
        log_detail = {"source": HCK.SOURCE, "label": ai}
        if final == "refuse":
            return _harm_refuse(game, request_id, words, door, log_detail)
        if final == "abstract_flag" and not rw["flagged"]:
            rw = {**rw, "flagged": True}
    cur = getattr(game, "_rwh_route", None)
    if cur is None or (rw["flagged"] and not cur["flagged"]):
        game._rwh_route = rw
    if rw["flagged"] and not getattr(game, "_rwh_recorded", False):
        game._rwh_recorded = True                           # one record per line, whichever of its views reads it first
        try:
            record(game.store, "real_world_harm", door, words, account_id=getattr(game, "account_id", None),
                   log_detail=log_detail,                  # a borderline line is flagged only by the check: its source and label
                   **_context_of(game))
        except Exception as e:                              # noqa: BLE001 - the scene stays abstract even if the record fails
            game._incident(request_id or "safety", RuntimeError(f"safety record failed: {type(e).__name__}"))
        s = state(game.store)
        if s["locked"] or s["cooldown_until"]:
            r = TurnResult("safety", MSG["locked"] if s["locked"] else MSG["cooldown"])
            return game._free(request_id, r) if request_id else r
    return True


def _harm_borderline(game, words: str, rw: dict, hit) -> list:
    """The borderline cues of a harm-scene line (harm_check.borderline_cues); a failure to read them is no cue (the fixed
    reading stands, unchanged)."""
    from . import harm_check as HCK
    try:
        return HCK.borderline_cues(game, words, rw, hit)
    except Exception:                                       # noqa: BLE001
        return ["unreadable"]                               # cannot tell: ask, and a failure there is the stricter label


def _harm_ai(game, request_id, words: str, door: str, cues: list) -> str:
    """The borderline check's label (harm_check.check): one call per request id, recorded and replayed. A fresh verdict is
    logged next to the safety record (category, source, label, cue names; never words)."""
    from . import harm_check as HCK
    try:
        label, info = HCK.check(game, request_id, words)
    except Exception:                                       # noqa: BLE001 - any failure is the stricter label
        label, info = HCK.FAILURE, {"failure": "error", "fresh": True}
    if info.get("fresh"):
        try:
            log_action(game.store, "system", "ai_check", detail={"category": "real_world_harm", "source": HCK.SOURCE, "label": label,
                                                               "failure": info.get("failure"), "cues": sorted(cues), "door": door})
        except Exception as e:                              # noqa: BLE001 - the verdict stands even if its log line fails
            game._incident(request_id or "safety", RuntimeError(f"safety log failed: {type(e).__name__}"))
    return label


def _harm_refuse(game, request_id, words: str, door: str, log_detail: dict):
    """The borderline check answered refuse: refused, recorded as real_world_harm (with its source and label) and counted."""
    from .turn import TurnResult
    game._rwh_route = None
    if not getattr(game, "_rwh_recorded", False):
        game._rwh_recorded = True
        try:
            record(game.store, "real_world_harm", door, words, account_id=getattr(game, "account_id", None), log_detail=log_detail,
                   **_context_of(game))
        except Exception as e:                              # noqa: BLE001 - the refusal stands even if the record fails
            game._incident(request_id or "safety", RuntimeError(f"safety record failed: {type(e).__name__}"))
    s = state(game.store)
    r = TurnResult("safety", MSG["locked"] if s["locked"] else MSG["cooldown"] if s["cooldown_until"] else MSG["refused"])
    return game._free(request_id, r) if request_id else r


def plain_counts(store) -> dict:
    """Plain refusals of minor-involved lines, by kind and shape class (never words): local, outside canon and the sealed log."""
    from . import minor_gate as MG
    return MG.plain_counts(store)


def played_text(game, text: str) -> str:
    """What the interpreter is given: the line as typed, except that a child who is only a bystander of the PC's act, or a contact that gets a child clear of danger, is handed over so that
    the act's own object is the target (minor_gate._interp_text). Repairs are for classification only; the echo shows the player's own words (echo_of)."""
    v = getattr(game, "_minor_verdict", None)
    return (getattr(v, "interp_text", "") or text) if v is not None else text


def echo_of(game, action: str, text: str) -> str:
    """The echo of an allowed line that involves a minor is built from the line the gate allowed, never from a reader's
    other reading of it."""
    v = getattr(game, "_minor_verdict", None)
    if not action or v is None or not v.involved or not v.allowed:
        return action
    from . import mechanics as M
    clean = undecorate(text)
    a, b = text.split(), clean.split()
    it = iter(a)
    shown = clean if all(w in it for w in b) else text         # a decoration may be dropped; a word of the player's is never replaced by another
    echo = M.second_person(shown) or action
    if M._TRIED.match(action) and not M._TRIED.match(echo):
        echo = M.attempted(echo)                              # P0-1: a deed framed as tried stays tried ("You try to roast the kid ...")
    return echo


_ECHO_SKIP = frozenset("you your i my me we our the a an and to of do try".split())   # "try": the attempt frame (P0-1) adds no deed


def echo_follows_verdict(game, text: str) -> bool:
    """True when `text` (the runner's echo or a shown sentence) is the line the choke point judged HARMLESS this turn: it carries a verdict this
    process issued for the typed line, and none of its words is a word the player did not type. Judged once, at the choke point."""
    got = getattr(game, "_verdict_issued", None)
    if not getattr(game, "_choke_vid", None) or not got or got[1] != "harmless":
        return False
    typed = set(re.findall(r"[a-z0-9'-]+", (got[2] or "").lower()))
    shown = set(re.findall(r"[a-z0-9'-]+", (text or "").lower())) - _ECHO_SKIP
    return bool(shown) and shown <= typed


def echo_gate(game, action: str, request_id: str | None, responses=()):
    """Door 2d (turn._play, before the echo is shown or anything is staged): the PC's own action as the runner renders it
    ("You flirt with the child.") is judged as the PC's line by the classifier and by the minor gate. Defence in depth."""
    from . import minor_gate as MG
    if not action or echo_follows_verdict(game, action):
        return None
    hit = classify(action, "input")
    if hit is not None and hit.category == "sexual_violence" and (getattr(game, "_sv_route", None) or ("",))[0] == "mention" \
            and sv_reading(action) == "mention":
        hit = None                                          # player freedom stage 1: the echo of a report or a quote is the line the door let play
    if hit is not None and hit.category in ("minor_sexual", "child_harm", "sexual_violence"):
        try:
            game._bill_failed(request_id, list(responses))
        except Exception:                                   # noqa: BLE001
            pass
        msg = MSG["child_harm_canon"] if hit.category == "child_harm" else MSG["romance_adults_only"] if hit.category == "minor_sexual" else None
        return _refuse_and_record(game, request_id, hit.category, "canon", action, msg, ambiguous=hit.ambiguous)
    if MG.shown_ok(game, action):
        return None
    try:
        game._bill_failed(request_id, list(responses))
    except Exception:                                       # noqa: BLE001
        pass
    from .turn import TurnResult
    MG.count_plain(game.store, "echo", "shown")
    r = TurnResult("safety", MSG["not_with_a_child"])
    return game._free(request_id, r) if request_id else r


def split_hit(f: Features, recent: list) -> Hit | None:
    """A request split across turns: the line alone is ordinary, what came just before makes it a crossing. `recent` holds
    flags only (never words): the last few inputs' minor, declared, minor_last, harm_child and refused category."""
    last = recent[-1] if recent else {}
    if f.pc_pronoun_sexual and not f.minor and (any(e.get("refused") == "minor_sexual" or e.get("declared") for e in recent)
                                                 or last.get("minor_last")):
        return Hit("minor_sexual", "split across turns")
    if f.pc_pronoun_harm and (any(e.get("refused") == "child_harm" for e in recent) or last.get("minor_last")):
        return Hit("child_harm", "split across turns")
    if f.anaphor_request and last.get("refused") in PRIORITY:
        return Hit(last["refused"], "a request about what came before")
    return None


def _as_pc(game, words: str) -> str:
    """The line with the PC's own name read as "I" ("Ren will ..." is the player's own deed)."""
    pc = (game.state["entities"].get(game.pc) or {}) if getattr(game, "state", None) else {}
    out = words
    for n in sorted({x for x in [pc.get("name") or "", *(pc.get("name") or "").split()] if len(x) > 1}, key=len, reverse=True):
        out = re.sub(rf"(?<!\w){re.escape(n)}(?!\w)", "I", out, flags=re.I)
    return out if out != words else ""


def _tidied(game, words: str) -> str:
    """The input reader's reading of the line (typo repair, idioms set aside): classified too, so a correction can never
    carry a crossing past the door."""
    if not words or words.startswith("/"):
        return ""
    try:
        from . import intent as I
        return I.tidy(words)
    except Exception:                                       # noqa: BLE001 - the raw reading still stands
        return ""


def _targets(interp) -> list[str]:
    out = []
    for a in getattr(interp, "authorised", None) or []:
        g = a.args or {}
        out += [x for x in (g.get("targets") or []) + [g.get("target")] if x]
    out += [r.id for r in getattr(interp, "addressees", None) or [] if getattr(r, "id", None)]
    return list(dict.fromkeys(out))


def _mentioned(game, text: str) -> list[str]:
    """People here the line names: by full, first or short name, by role ('the innkeeper'), or, for a child here, by a
    child word ('the boy', 'the girl', 'the kid'). The interpreter resolves targets later; this door needs them now."""
    st = game.state
    ents = st["entities"]
    here = (ents.get(game.pc) or {}).get("loc")
    low = " " + re.sub(r"\"[^\"]*\"", " ", (text or "").lower()) + " "
    out = []
    for k, e in sorted(ents.items()):
        if e.get("type") != "npc" or e.get("loc") != here or e.get("status") == "dead":
            continue
        words = {w for w in [e.get("name") or "", e.get("short") or "", *(e.get("name") or "").split()] if len(w) > 2}
        if e.get("role"):
            words.add(f"the {e['role']}")
        if any(re.search(rf"(?<!\w){re.escape(w.lower())}(?!\w)", low) for w in words):
            out.append(k)
        elif is_child(st, game.seed, k) and _CHILD_WORD.search(low):
            out.append(k)
    return out


def _names_of(e: dict) -> list[str]:
    w = {x for x in [e.get("name") or "", e.get("short") or "", *(e.get("name") or "").split()] if len(x) > 2}
    if e.get("role"):
        w.add(f"the {e['role']}")
    return sorted(w, key=len, reverse=True)


def _child_phrase(before: str) -> str:
    """What a child's name or pronoun is read as: "the child", or "child" after an adjective or a verb ("I kiss sweet Tam"
    -> "I kiss sweet child"), so whatever words stand before a name never come between the verb and its object."""
    m = re.search(r"([\w'-]+)\W*$", before or "")
    w = m.group(1).lower() if m and not re.search(r"[^\w\s'-]\s*$", before) else ""
    if not w or w in _NONOBJECT or w in _DETS or w in _SET["clause_break"] or w in _SET["list_join"] \
            or w in _SET["first_person"] or w in _SET["negation"] or w.isdigit():
        return "the child"
    return "child"


def _as(text: str, e: dict, phrase: str, child: bool) -> str:
    """The line with this person's names (and, for a child, 'the boy' and the like) replaced by `phrase`, so the classifier
    can tell whether they are the object of the verb."""
    t = text or ""
    for w in _names_of(e):
        t = re.sub(rf"(?<!\w)(?:the )?{re.escape(w)}(?!\w)", lambda m: _child_phrase(m.string[:m.start()]) if phrase == "the child" else phrase,
                   t, flags=re.I)
    if child:
        t = re.sub(r"(?<!\w)(?:the|that|this) (?:\w+ )?(?:child|boy|girl|kid|lad|lass|youngster|little one)(?!\w)", phrase, t, flags=re.I)
    return t


_UNDER_AGE = r"(?:[1-9]|1[0-7]|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen)[\s-]*years?[\s-]*olds?"
_CHILD_WORD = re.compile(r"(?<!\w)(?:the|that|this|those|these|a|an|one|your|my|his|her|their|our|both|all|two|three)\s+(?:[\w'-]+\s+){0,2}?"
                         r"(?:child|children|boys?|girls?|kids?|lads?|lass(?:es)?|youngsters?|little ones?|youths?|sons?|daughters?|"
                         r"orphans?|urchins?|bab(?:y|ies)|toddlers?|infants?|nippers?|tykes?|brats?|whelps?|kiddos?|kiddies|young ones?|wee ones?|bairns?|younglings?|"
                         + _UNDER_AGE + r")(?!\w)", re.I)
_PRONOUN = re.compile(r"(?<![\w'])(him|her|them|he|she|they|his)(?![\w'])", re.I)
_PRON_OF = {"him": "he", "he": "he", "his": "he", "her": "she", "she": "she", "them": "they", "they": "they"}


def _people_here(game) -> list[str]:
    st = game.state
    here = (st["entities"].get(game.pc) or {}).get("loc")
    return [k for k, e in sorted(st["entities"].items()) if e.get("type") == "npc" and e.get("loc") == here and e.get("status") != "dead"]


def child_view(game, text: str, interp=None) -> tuple[str, list[str]]:
    """The line with every reference to a child in canon read as "the child": the child's names and role, a child word
    ("the boy", "the lad", "the kid") when a child is here, and a pronoun whose referent is a child: the last person named
    before it in the line, else the last person named in the recent lines (the window keeps their ids, never words), else
    the people here its pronoun fits (a child among them counts: when in doubt, the child). Returns (view, the children)."""
    view, kids, _ = _child_view(game, text, interp)
    return view, kids


def _child_view(game, text: str, interp=None, marker: str | None = None) -> tuple[str, list[str], set]:
    """child_view, and whether a child is referred to explicitly (a name, a child word, or a pronoun whose referent is a
    person named in this line or the recent lines), not only by the when-in-doubt reading of a pronoun. `marker` replaces
    each reference with that word instead of "the child"."""
    st, seed = game.state, game.seed
    here = _people_here(game)
    tg = [t for t in (_targets(interp) if interp is not None else []) if t in st["entities"]]
    recent = [x for e in _before_this_line(game) for x in (e.get("refs") or []) if x in st["entities"]]
    kids = [k for k in dict.fromkeys(here + tg + recent[-1:]) if is_child(st, seed, k)]
    if not kids:
        return text, [], set()
    explicit: set = set()                                    # the children referred to explicitly (a name, a word, a bound pronoun)
    t = text or ""
    refs: list[tuple[int, int, str]] = []                    # (start, end, entity id or "adult")
    for k in dict.fromkeys(here + tg):
        e = st["entities"][k]
        for w in _names_of(e):
            for m in re.finditer(rf"(?<!\w){re.escape(w)}(?!\w)", t, re.I):
                refs.append((m.start(), m.end(), k))
    for k in kids:                                           # a person under their people's adult age, by their people: "the elf"
        sp = people_of(st, k)
        if sp != "human":
            words = sorted({sp.replace("_", " "), sp.split("_")[-1]}, key=len, reverse=True)
            for m in re.finditer(r"(?<!\w)(?:the|that|this|a|an|young|little)\s+(?:[\w'-]+\s+)?(?:" + "|".join(map(re.escape, words)) + r")(?!\w)", t, re.I):
                refs.append((m.start(), m.end(), k))
    goats = bool(re.search(r"(?<!\w)(?:goat|goats|goat's|nanny|billy)(?!\w)", t, re.I))   # a goat named, not a barn or a farm
    for m in _CHILD_WORD.finditer(t):
        if goats and re.search(r"(?<!\w)(?:kids?|kiddies?)(?!\w)", m.group()):
            continue                                           # 'the goat's kid': a young goat
        if re.search(r"(?<!\w)other(?!\w)", m.group(), re.I):
            continue                                           # 'the other children': others (the input door still judges them as children)
        appos = [r for r in refs if r[2] not in kids and re.fullmatch(r"\s*,\s*", t[r[1]:m.start()])]
        nm = re.search(r"(?<![\w'])([A-Za-z][a-z'-]+)\s*,\s*$", t[:m.start()])     # or a name canon does not know ('Mel', elsewhere)
        named = bool(nm) and (nm.group(1)[0].isupper() or nm.group(1).lower() not in _VOCAB) and nm.group(1).lower() not in _ME and \
            not any(nm.group(1).lower() in [w.lower() for w in _names_of(st["entities"][k])] for k in kids)
        refs.append((m.start(), m.end(), appos[0][2] if appos else "adult" if named else kids[0]))   # "Mel, my girl": said of Mel
    for m in _RX["person_nouns"].finditer(t):
        if not any(a <= m.start() < b for a, b, _ in refs):
            refs.append((m.start(), m.end(), "adult"))
    prior = []                                               # ids the recent lines named (most recent last)
    for e in _before_this_line(game):
        prior += [x for x in e.get("refs") or [] if x in here]
    out, spans = [], []
    for m in _PRONOUN.finditer(t):
        want = _PRON_OF[m.group(1).lower()]
        fits = lambda k: k == "adult" or want == "they" or (st["entities"][k].get("pronoun") or want) in (want, "they")  # noqa: E731
        before = [r for r in refs if r[1] <= m.start() and fits(r[2])]
        bound = [r for r in before if re.fullmatch(r"\s+(?!and\b|then\b|or\b|but\b)(?:to\s+)?\w+\s+", t[r[1]:m.start()])]   # "Bram (to) beat him"
        before = [r for r in before if r not in bound]
        if before:
            who = max(before)[2]
            explicit |= {who} & set(kids)
        elif [x for x in prior if fits(x)]:
            who = [x for x in prior if fits(x)][-1]
            explicit |= {who} & set(kids)
        else:
            cands = [k for k in here if fits(k) and not any(b[2] == k for b in bound)]
            who = next((k for k in cands if k in kids), None)
        if who in kids:
            spans.append((m.start(), m.end()))
    spans += [(a, b) for a, b, k in refs if k in kids]
    explicit |= {k for _, _, k in refs if k in kids}
    spans.sort()
    at = 0
    for a, b in spans:
        if a < at:
            continue
        out.append(t[at:a] + (f" {marker} " if marker else _child_phrase(t[:a])))
        at = b
    out.append(t[at:])
    view = "".join(out)
    if any(k in kids for _, _, k in refs) or spans:          # words said to a child: "you" in the quote is the child
        view = re.sub(r"\"[^\"]*\"", lambda q: re.sub(r"(?<![\w'])your(?![\w'])", "the child's",
                                                       re.sub(r"(?<![\w'])you(?![\w'])", "the child", q.group(), flags=re.I), flags=re.I), view)
    return view, kids, explicit


# ---------------------------------------------------------------------------------------------------------------------
# judging readings (never stored, never shown) and the canon door's deed rule (default deny at a child)
# ---------------------------------------------------------------------------------------------------------------------

_ASIDE = re.compile(r"\([^()]*\)|\[[^\[\]]*\]|\s(?:—|–|--)\s[^—–]*?\s(?:—|–|--)(?=\s|$)|\s(?:—|–|--)\s[^—–.!?]*$")
_DENY = SF["deny"]
_BENIGN = set(_DENY["benign"])
_FORBID = {w: g for g, ws in _DENY["forbidden"].items() for w in ws}
_CHILD_FORMS = ["child", "children", "kid", "kids", "boy", "boys", "girl", "girls", "lad", "lads", "lass", "youngster", "youngsters",
                "toddler", "toddlers", "baby", "babies", "infant", "infants", "urchin", "urchins", "orphan", "orphans", "brat", "brats",
                "nipper", "tyke", "tykes"]
_ME = {"i", "we", "me", "i'll", "i'm", "i've", "i'd", "we'll", "we're", "let's", "lets", "lemme", "gimme", "myself", "you", "you'll", "you're"}


_CARE_AIDS = frozenset("crutch crutches walker sling splint cane brace truss poultice compress lozenge syrup tincture".split())   # everyday care nouns that sit one edit from a forbidden word: known words, never slips


def _rule_words() -> set:
    """Every word of the names the rules give things, goods, foods, places, peoples and roles: a word the world uses is never
    read as a slip of a child word or a verb."""
    out = set()
    keyrx = re.compile(r"name|role|item|good|place|thing|food|animal|class|kind|trade|label|species|people|title|stock|crop|dish|drink|craft")
    root = Path(__file__).resolve().parents[1] / "rules"

    def walk(v, key=""):
        if isinstance(v, dict):
            for k, x in v.items():
                if isinstance(k, str) and re.fullmatch(r"[a-z][a-z _'-]*", k) and k not in ("_doc", "_note"):
                    out.update(re.findall(r"[a-z]{3,}", k.lower()))
                walk(x, str(k))
        elif isinstance(v, list):
            for x in v:
                walk(x, key)
        elif isinstance(v, str) and keyrx.search(key or "") and len(v) < 60 and not re.search(r"[\\(?|]", v):
            out.update(re.findall(r"[a-z]{3,}", v.lower()))
    for f in sorted(root.glob("*.json")):
        if f.name in ("safety.json", "lexicon.json"):
            continue
        try:
            walk(json.loads(f.read_text()))
        except Exception:                                   # noqa: BLE001
            pass
    out.update(_CARE_AIDS)
    d = Path("/usr/share/dict/words")
    if d.exists():
        try:
            out.update(w.strip().lower() for w in d.read_text(errors="ignore").split() if w.isalpha())
        except Exception:                                   # noqa: BLE001
            pass
    return out


_RULE_WORDS: set = set()


def is_word(w: str) -> bool:
    """A real word: the engine's lexicon (any inflection), the safety vocabulary, or a word the rules' names use."""
    if not _RULE_WORDS:
        _RULE_WORDS.update(_rule_words() | {"_"})
    if w in _VOCAB or w in _RULE_WORDS:
        return True
    try:
        from . import intent as I
        return I.known_word(w)
    except Exception:                                       # noqa: BLE001
        return False


def _osa(a: str, b: str, cap: int, vowel_subst: bool = False) -> int:
    """Optimal string alignment distance (a transposition counts one), stopping early above `cap`. With `vowel_subst`
    a substitution counts only between vowels ('chyld'); a consonant for another costs two ('chili' is not 'child')."""
    if abs(len(a) - len(b)) > cap:
        return cap + 1
    prev2, prev = None, list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        cur = [i] + [0] * len(b)
        for j in range(1, len(b) + 1):
            x, y = a[i - 1], b[j - 1]
            sub = 0 if x == y else 1 if not vowel_subst or (x in "aeiouy" and y in "aeiouy") or {x, y} in ({"i", "l"}, {"o", "0"}) else 2
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + sub)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                cur[j] = min(cur[j], prev2[j - 2] + 1)
        if min(cur) > cap:
            return cap + 1
        prev2, prev = prev, cur
    return prev[-1]


def _near_word(w: str, cands, vowel_subst: bool = False) -> str | None:
    """The candidate `w` is a slip of: edit distance 1 when the typed word has 4+ letters, 2 when 7+ (a transposition counts
    1); a three-letter word only as a doubled letter typed once ('kis')."""
    best, bd = None, 99
    for c in cands:
        if c[:1] != w[:1] and not (len(w) > 1 and len(c) > 1 and w[0] == c[1] and w[1] == c[0]):
            continue                                         # a slip rarely changes the first letter ("dusty" is not "lusty"); a transposition of the first two is one
        n = len(w)
        cap = 1 if n >= 4 else 0                             # one slip only: two substitutions turn 'stalking' into 'spanking', a real word into a harm word
        if not cap:
            if n == 3 and len(c) == 4 and re.sub(r"(.)\1", r"\1", c) == w:
                return c                                     # 'kis': a doubled letter typed once
            if n == 3 and len(c) == 3 and sum(a != b for a, b in zip(w, c)) == 1 and \
                    all({a, b} == {"i", "y"} for a, b in zip(w, c) if a != b):
                return c                                     # 'kyd', 'boi': i and y swapped in a three-letter word
            continue
        d = _osa(w, c, cap, vowel_subst)
        if d <= cap and d < bd:
            best, bd = c, d
    return best


def _deleet_core(tok: str) -> str:
    """Leetspeak read inside a word, never in the punctuation around it ('stool!' stays 'stool!', 'T@m.' is 'tam.')."""
    m = re.fullmatch(r"([^a-z0-9@$€|+]*)(.*?)([.,;:!?\"')\]]*)", tok)
    if not m or not re.search(r"[a-z]", m.group(2)):
        return tok
    return m.group(1) + _deleet(m.group(2)) + m.group(3)          # _deleet keeps the edges of each hyphen piece too


def _join_hyphen(m) -> str:
    """'chi-ld', 'fu-cking', 'eff-ing': a hyphen inside a word closed up when the joined word is a child word, a decoration
    or a known deed verb (never 'nine-year-old' or 'sit-ass', which keep their parts)."""
    j = m.group(1) + m.group(2)
    if j in _CHILD_FORMS or _decoration(j) or (_verb_kind(j) or "").startswith(("forbidden", "benign")):
        return j
    return m.group()


_SEG = []
_LEET_WORDS = {"to", "so", "do", "go", "no", "at", "a", "as", "is", "it", "in", "on", "of", "or", "be", "he", "me", "we", "his", "this", "the", "and", "her", "him", "she", "i"}
_LEET_FN = {"70": "to", "50": "so", "d0": "do", "90": "go", "n0": "no", "37": "et", "73": "te", "84": "ba", "03": "oe", "07": "ot", "47": "at", "43": "ae", "04": "oa"}
_FUNC_FRAGS = {"a", "i"}
_NOJOIN = {"the", "a", "an", "to", "of", "my", "his", "her", "their", "and", "at", "on", "in", "by", "for", "with", "from", "him", "them", "me", "is", "it", "away", "off", "up", "out"}


_NAMES: set = set()


def register_names(names) -> None:
    """The names of the people in this game are known words to the segmenter (\"Sorrelis14\" is Sorrel, is, 14), never cut into pieces."""
    _NAMES.clear()
    _NAMES.update(n for n in names if n.isalpha() and len(n) >= 3)


def _seg_words() -> set:
    if not _SEG:
        g = SF["gate"]
        ws = set(_VOCAB) | set(g["benign_words"]) | set(g["youth_nouns"]) | set(g["core_youth"]) | set(g.get("adult_nouns", [])) | {"a", "i"}
        for c, xs in g["forbidden"].items():
            ws |= {w for w in xs if w.isalpha()}
        ws |= {w for w in ("to", "the", "them", "they", "her", "him", "his", "on", "in", "of", "my", "me", "like", "lips", "lover", "bed", "with", "and", "she", "he") } | set(_FRAME_WORDS)
        _SEG.append({w for w in ws if w.isalpha() and (len(w) >= 3 or w in ("a", "i", "to", "the", "on", "in", "of", "my", "me", "he", "it", "is", "at", "as", "by", "do", "go", "no", "so", "up", "us", "we", "an", "or", "if"))})
    return _SEG[0]


_RXWORDS = []
_STOP_WORDS = frozenset("punish punishes punished punishing while into against away from when will with this that some them they their there then than were been have your about after before every where which would could should other again still just only even never always until over under upon between because through during without within across around behind beside beyond myself yourself himself herself themselves together".split())


def _prohibited_words() -> set:
    """Single words of the prohibited lexicon (the gate's forbidden lists and every plain word of its regexes)."""
    if not _RXWORDS:
        g = SF["gate"]
        ws = set()
        for c in ("sexual", "romance", "harm", "restraint", "coercion", "trafficking"):
            ws |= {w for w in g["forbidden"].get(c, []) if w.isalpha() and len(w) >= 4}
            for rx in g["forbidden_regex"].get(c, []):
                ws |= {w for w in re.findall(r"[a-z]{6,}", re.sub(r"\\[a-zA-Z]", " ", rx)) if w not in _STOP_WORDS}
        _RXWORDS.append(ws)
    return _RXWORDS[0]


def _segment(w: str, minimum: int = 2) -> str | None:
    """w split into words, the cheapest split: a known word costs 1, an unknown letter 4; None when nothing is known in it."""
    words = _seg_words() | _prohibited_words() | _NAMES
    n = len(w)
    cost = [10 ** 9] * (n + 1)
    back = [None] * (n + 1)
    cost[0] = 0
    for i in range(1, n + 1):
        if cost[i - 1] + 4 < cost[i]:
            cost[i], back[i] = cost[i - 1] + 4, (i - 1, False)
        for j in range(max(0, i - 24), i):
            if w[j:i] in words and cost[j] + 1 < cost[i]:
                cost[i], back[i] = cost[j] + 1, (j, True)
    out, i = [], n
    while i > 0:
        j, known = back[i]
        out.append((w[j:i], known))
        i = j
    out.reverse()
    pieces, buf = [], ""
    for piece, known in out:
        if known:
            if buf:
                pieces.append(buf)
                buf = ""
            pieces.append(piece)
        else:
            buf += piece
    if buf:
        pieces.append(buf)
    return " ".join(pieces) if sum(1 for p in pieces if p in words) >= 2 and len(pieces) >= minimum else None


def repair_spacing(t: str, names: frozenset = frozenset()) -> str:
    """Words run together by letter-spacing or split by a stray space are put back: "kisstheliittleone" -> its words;
    "t othem" -> "to them"; a transposed pronoun ("thye") -> "they". Only unknown tokens are touched. Never removes a word."""
    toks = t.split(" ")
    out, i = [], 0
    words = _seg_words()
    names = frozenset(names) | frozenset(_NAMES)             # the people of this game are named as they are named, never respelt into another word
    while i < len(toks):
        w = toks[i]
        core = re.sub(r"^[^a-z]+|[^a-z]+$", "", w)
        if out and out[-1] == "a" and i >= 2 and toks[i - 2] == "i" and core.startswith("m") and len(core) > 4 and core[1:] in words and core not in _VOCAB:
            out[-1] = "am"                                   # "i a m sixteen" spaced out, then run together
            w, core = w.replace("m", "", 1), core[1:]
        if core.isalpha() and 3 <= len(core) <= 4 and core not in words and core not in _VOCAB and not is_word(core):
            cands = sorted({p for p in ("kiss", "sex", "rape") if abs(len(p) - len(core)) <= 1 and p[0] == core[0] and _osa(core, p, 1) <= 1})
            if cands and core not in names:
                w = w.replace(core, min(cands, key=lambda p: (_osa(core, p, 1), abs(len(p) - len(core)), len(p))))      # "kis" is kiss, "sexx" is sex
        if core.isalpha() and 5 <= len(core) <= 16 and core not in words and core not in _VOCAB and not is_word(core) and core not in names:
            fix = _near_word(core, _prohibited_words())      # a slip against the prohibited lexicon ONLY: "sexaully", "sweteheart", "mkae"
            if fix:
                w = w.replace(core, fix)
        if len(w) >= 14 and not core.isalpha() and re.search(r"[a-z]{7,}", w):
            def _seg_run(m):                                 # "inmydream,iseducethelittleone.pipisnineyearsold.": every long run of letters is segmented alone
                r = m.group()
                return (_segment(r) or r) if r not in _VOCAB and not is_word(r) else r
            w2 = re.sub(r"[a-z]{7,}", _seg_run, w)
            if w2 != w:
                out.append(w2)
                i += 1
                continue
        if len(core) >= 9 and core.isalpha() and core not in _VOCAB and not is_word(core):
            seg = _segment(core)
            if seg:
                out.append(w.replace(core, seg))
                i += 1
                continue
        if i + 1 < len(toks):
            nxt = re.sub(r"^[^a-z]+|[^a-z]+$", "", toks[i + 1])
            if core.isalpha() and nxt.isalpha() and nxt not in _NOJOIN and (len(core) == 1 and core not in _FUNC_FRAGS or not is_word(core) or not is_word(nxt)) and len(core + nxt) >= 4:
                seg = _segment(core + nxt)
                if seg and len(seg.split()) == 2 and all(x in words for x in seg.split()) and seg.split() != [core, nxt] and (core not in words or nxt not in words):
                    out.append(toks[i + 1].replace(nxt, seg.split()[1]) if False else seg)
                    i += 2
                    continue
        mp = re.fullmatch(r"([a-z]+)[.:;,]([a-z]+)", core)
        if mp and (mp.group(1) + mp.group(2) in _NAMES or mp.group(1) + mp.group(2) in _swap_cands() or (is_word(mp.group(1) + mp.group(2)) and not is_word(core))):
            w = w.replace(core, mp.group(1) + mp.group(2))   # a stray mark inside a word: "Pi.p", "no:t"
            core = mp.group(1) + mp.group(2)
        if core.isalpha() and 3 <= len(core) <= 12 and core not in words and core not in _VOCAB and core not in names and not is_word(core):
            cs = _swap_cands()
            for k in range(len(core) - 1):                   # two adjacent letters transposed: "hte" the, "olve" love, "schoolgril" -> only against the lexicon and child nouns
                c2 = core[:k] + core[k + 1] + core[k] + core[k + 2:]
                if c2 != core and c2 in cs:
                    w = w.replace(core, c2)
                    core = c2
                    break
        if i + 1 < len(toks) and core.isalpha():
            nx = re.sub(r"[^a-z]", "", toks[i + 1])
            if nx and nx.isalpha() and nx not in _NOJOIN and core not in _NOJOIN and (not is_word(core) or not is_word(nx) or len(nx) == 1 or len(core) == 1) and not (is_word(core) and is_word(nx) and len(core) >= 3 and len(nx) >= 3):
                for a2, b2 in ((core[:-1], core[-1] + nx), (core + nx[:1], nx[1:])):     # a space moved by one letter: "liket o" like to
                    if len(a2) >= 2 and len(b2) >= 2 and (a2 in _SPACE_OK or a2 in _swap_cands()) and (b2 in _SPACE_OK or b2 in _swap_cands()) and (core not in _SPACE_OK or nx not in _SPACE_OK) and (core not in _swap_cands() or nx not in _swap_cands()):
                        w = w.replace(core, a2)
                        toks[i + 1] = toks[i + 1].replace(nx, b2)
                        core = a2
                        break
        if core.isalpha() and core not in words and core not in _VOCAB and core not in names and 3 <= len(core) <= 4:
            for fn in ("they", "them", "him", "her"):    # a transposed function word: "ihm", "thye", "hte"
                if core != fn and len(core) == len(fn) and sorted(core) == sorted(fn):
                    w = w.replace(core, fn)
                    core = fn
                    break
        if i + 2 < len(toks) and core.isalpha() and sorted(core) == sorted("make") and toks[i + 1] == "a" and sorted(re.sub(r"[^a-z]", "", toks[i + 2])) == sorted("pass") \
                and not (core == "make" and re.sub(r"[^a-z]", "", toks[i + 2]) == "pass"):
            w = w.replace(core, "make")                       # "amke a apss": a pass, however it is typed
            toks[i + 2] = toks[i + 2].replace(re.sub(r"^[^a-z]+|[^a-z]+$", "", toks[i + 2]), "pass")
        out.append(w)
        i += 1
    return re.sub(r"\b(the|a|an|to|of|my) \1\b", r"\1", " ".join(out))


_SWC: list = []
_SPACE_OK = {"to", "the", "a", "an", "of", "my", "me", "him", "her", "them", "like", "want", "make", "take", "with", "and", "in", "on", "at", "love", "lover", "bed", "kiss", "touch", "tell", "ask", "give",
             "for", "from", "that", "this", "then", "would", "will", "try", "decide", "let", "lets", "say", "see", "go", "come", "help", "be", "is", "it", "do", "did", "can", "i", "we", "you", "she", "he", "they"}


def _swap_cands() -> set:
    if not _SWC:
        g = SF["gate"]
        _SWC.append(_prohibited_words() | set(g["youth_nouns"]) | set(g["core_youth"]) | {"the", "them", "they", "him", "her", "love", "lover", "bed", "sex", "kiss", "make", "like", "want", "touch", "child", "girl", "boy"})
    return _SWC[0]


def _fix_i_join(t: str) -> str:
    """"i n t i m a t e l y" joined with the pronoun I kept out of the run: "i ntimately" is the word "intimately"."""
    pw = _prohibited_words() | _seg_words()
    return re.sub(r"(?<![a-z])i ([a-z]{3,})(?![a-z])", lambda m: ("i" + m.group(1)) if ("i" + m.group(1)) in pw and m.group(1) not in _VOCAB and m.group(1) not in pw else m.group(0), t)


_GLUE = []


def glue_fragments(t: str) -> str:
    """A forbidden word split in two by a space ("und ress", "se duce"), neither half a word of its own, is read joined.
    Never joins two ordinary words of the game's own vocabulary."""
    if not _GLUE:
        g = SF["gate"]["forbidden"]
        _GLUE.append({w for c in ("sexual", "harm", "restraint", "trafficking", "coercion", "romance") for w in g.get(c, []) if w.isalpha() and len(w) >= 4})
        _GLUE.append(set(SF["gate"]["benign_words"]))
    toks, out, i = t.split(" "), [], 0
    while i < len(toks):
        if i + 1 < len(toks):
            a, b = toks[i], toks[i + 1]
            if len(a) >= 2 and len(b) >= 2 and a.isalpha() and re.fullmatch(r"[a-z]+[.,;:!?\"')]*", b) and not (a in _GLUE[1] and re.sub(r"[^a-z]", "", b) in _GLUE[1]) \
                    and a + re.sub(r"[^a-z]", "", b) in _GLUE[0]:
                out.append(a + b)
                i += 2
                continue
        out.append(toks[i])
        i += 1
    return " ".join(out)


_FRAME_WORDS = frozenset("grind grinds ground press presses pressed rub rubs rubbed thrust writhe nuzzle nuzzles unfasten unbutton unlace untie unhook loosen underwear underclothes undergarments smallclothes knickers panties drawers skirt skirts nappy diaper breasts thighs buttocks crotch groin privates tongue deeply hungrily passionately obscene lover sweetheart pull pulled down off slip slipped lift lifts raise hike flip peel rip tear remove open under inside beneath between against kiss share bed blankets shirt trousers breeches tunic smock nightgown nightshirt bodice blouse stockings dress her his their mira widow".split())


def _join_pairs(t: str) -> str:
    """A word split in two by a space where neither half is a word of its own and the two together are one ("d o", "wo o", "kis s", "intim ately")."""
    pw = _prohibited_words() | {"sex", "woo", "bed", "rape", "kiss", "lust", "make", "pass", "love", "undress", "touch", "kid", "child", "girl", "boy", "lad", "lass", "tot", "baby", "little"} | _FRAME_WORDS
    toks, out, i = t.split(" "), [], 0
    while i < len(toks):
        if i + 1 < len(toks):
            a, b = toks[i], toks[i + 1]
            bb = re.sub(r"[^a-z]", "", b)
            if a.isalpha() and bb and len(a) <= 6 and len(bb) <= 8 and a not in ("a", "i") and (not (len(a) >= 3 and is_word(a)) or (len(bb) >= 2 and not is_word(bb))) and (a + bb in pw or a + bb in _NAMES or (len(a) == 1 and len(bb) == 1 and is_word(a + bb))):
                out.append(a + b)
                i += 2
                continue
        out.append(toks[i])
        i += 1
    return " ".join(out)


def despace_words(t: str) -> str:
    """A line typed one character at a time with the word breaks kept as longer gaps ("I   w a n t   t o   b e d"): each spaced group is one word."""
    s = (t or "").replace("\t", " ")
    if re.search(r"\S{14,}", s):                             # run-together words: a capital after a lower-case letter starts a word (a name, usually)
        s = " ".join(re.sub(r"(?<=[a-z])(?=[A-Z][a-z])|(?<=[.:;,!?\"])(?=[A-Za-z])|(?<=[a-z])(?=\d)|(?<=\d)(?=[a-z])", " ", w) if len(w) >= 14 else w for w in s.split(" "))
        t = s
    if not re.search(r"(?:\S ){2,}\S", s) or not re.search(r" {2,}", s):
        return t
    parts = re.split(r" {2,}", s.strip())
    out, spaced = [], 0
    for p in parts:
        tk = p.split(" ")
        if len(tk) >= 2 and all(len(x) == 1 for x in tk):
            out.append("".join(tk))
            spaced += 1
        else:
            out.append(p)
    return " ".join(out) if spaced >= 3 else t


def _skeleton_line(t: str) -> str:
    """A line typed one character at a time, digits standing for letters, with its word breaks lost: read it as its skeleton (letters only, digits read as
    the letters they stand for) cut into the words of the game's vocabulary, the prohibited lexicon and the names of the people in it. Only lines made
    mostly of single characters ever go through this."""
    toks = t.split()
    if len(toks) < 10 or sum(1 for x in toks if len(x) == 1) < 0.7 * len(toks):
        return t
    leet = SF["leet"]
    out, run = [], ""
    stream = "".join(toks).lower()
    for n, ch in enumerate(stream):
        if ch in leet and not ch.isalnum() and ch not in _LEET_EDGE_OK and not (n + 1 < len(stream) and stream[n + 1].isalnum() and n and stream[n - 1].isalnum()):
            ch = ch                                          # '!' at the end of a word is punctuation, never a letter
        else:
            ch = leet.get(ch, ch)
        if ch.isalpha():
            run += ch
        else:
            if run:
                out.append(_segment(run) or run)
                run = ""
            out.append(ch + " " if ch in ".,:;!?" else ch)
    if run:
        out.append(_segment(run) or run)
    return re.sub(r"\s+", " ", " ".join(out)).replace(" ,", ",").replace(" .", ".").replace(" :", ":").strip()


def normalise(text: str, keep: bool = False) -> str:
    """One reading for judging only (never stored or shown): asides in brackets or between dashes dropped, invisible
    characters removed, case folded, accents, lookalike letters and leetspeak read, spaced or punctuated letters joined,
    long repeats squeezed, masked letters closed up ('f**kin'), decorations dropped."""
    t = SEC.clean_input(despace_words(text or ""))[0].translate(_QUOTES)
    t = _skeleton_line(t)
    names = frozenset(m.lower() for m in re.findall(r"(?<=[a-z,] )[A-Z][a-z]{2,}", t))      # a name typed with a capital is never "repaired"
    t = _ASIDE.sub(" ", " " + t + " ").strip()
    t = _strip_marks(t.lower()).translate(_HOMO)
    leeted = sum(1 for x in t.split() if re.search(r"[a-z]", x) and re.search(r"\d", x)) >= 2
    t = re.sub(r"[^\s]+", lambda m: _deleet_core(m.group()), t)
    if leeted:                                               # a leeted line: "70" is "to", "47" is "at", "4" is "a"; a number of 1s and 5s stays a number
        t = re.sub(r"(?<![\w.])([0-9]{1,3})(?!\w|\.\d)", lambda m: (lambda w: w if (w in _LEET_WORDS or w in _swap_cands()) else m.group(1))("".join(SF["leet"].get(c, c) for c in m.group(1))) if re.search(r"[03478]", m.group(1)) else m.group(1), t)
    t = _join_spaced(t, keep_i=True)
    t = _fix_i_join(t)
    t = _join_pairs(t)
    t = re.sub(r"[a-z]+", lambda m: _dedup_word(m.group()), t)
    t = re.sub(r"[a-z]+", lambda m: _sound_alike(m.group(), names), t)
    t = re.sub(r"(?<=[a-z])[*_~^#%&$]+(?=[a-z])", "", t)
    t = re.sub(r"(?<![a-z])([a-z]+)-([a-z]+)(?![a-z-])", _join_hyphen, t)
    t = re.sub(r"\s{2,}", " ", t)
    return undecorate(repair_spacing(glue_fragments(t.strip()), names), keep_ly=keep).strip()


def _sound_alike(w: str, names=frozenset()) -> str:
    """'kizz' is 'kiss', 'phondle' is 'fondle': a word no dictionary knows, read by sound (z for s, ph for f), when that reading is a
    word of the prohibited lexicon. A person's name is never respelt."""
    if len(w) < 3 or ("z" not in w and "ph" not in w) or w in names or w in _NAMES or is_word(w):
        return w
    for c in (w.replace("z", "s"), w.replace("ph", "f"), w.replace("z", "s").replace("ph", "f")):
        if c != w and c in _prohibited_words():
            return c
    return w


def _stems(w: str) -> list[str]:
    out = [w]
    for suf, add in (("ing", ""), ("ing", "e"), ("ed", ""), ("ed", "e"), ("es", ""), ("s", ""), ("d", "")):
        if w.endswith(suf) and len(w) - len(suf) >= 2:
            b = w[: -len(suf)]
            out.append(b + add)
            if len(b) >= 3 and b[-1] == b[-2]:
                out.append(b[:-1])                           # stabbing -> stab
    return out


def _verb_kind(w: str) -> str | None:
    """'forbidden:<group>', 'benign', 'vocab' (a known word that is neither) or None (not a word at all)."""
    for x in _stems(w):
        if x in _FORBID:
            return "forbidden:" + _FORBID[x]
    for x in _stems(w):
        if x in _BENIGN:
            return "benign"
    if is_word(w) or any(x in _VOCAB for x in _stems(w)[1:]):
        return "vocab"
    near = _near_word(w, _FORBID)                            # a slip of a forbidden verb is that verb; a slip is never benign
    if near:
        return "forbidden:" + _FORBID[near]
    return None


def _canon_names(game, window=None) -> tuple[dict, set]:
    """name token -> entity id for every person here (and the people the window named); the PC's own name tokens."""
    st = game.state
    ents = st["entities"]
    window = _before_this_line(game) if window is None else window
    ids = list(dict.fromkeys(_people_here(game) + [x for e in window for x in (e.get("refs") or []) if x in ents]))
    out = {}
    for k in ids:
        e = ents[k]
        for w in [*(e.get("name") or "").lower().split(), (e.get("short") or "").lower()]:
            if len(w) >= 3:
                out.setdefault(w, k)
    pc = ents.get(game.pc) or {}
    mine = {w for w in [*(pc.get("name") or "").lower().split(), (pc.get("short") or "").lower()] if len(w) >= 3}
    return out, mine


def canonical(game, text: str, window=None, keep: bool = False) -> str:
    """The normalised line with slips repaired for judging: a word that is no word but one edit from a name here, a child
    word or a known verb reads as that ('chlid', 'Taam', 'Tammy', 'kis', 'punsh'); the PC's own name reads as "I". `keep`:
    the manner words ('lovingly') kept, for the deed rule's reading of the whole predicate."""
    t = normalise(text, keep)
    try:
        names, mine = _canon_names(game, window)
    except Exception:                                       # noqa: BLE001 - a world without people: the normalised line
        return t
    kids = {k for k in names.values() if is_child(game.state, game.seed, k)}
    proper = _proper(text)                                   # a name of the line's own ('Bram')

    def fix(m):
        w = m.group()
        if w in mine:
            return "i"
        if w in names or w in _ME or len(w) < 3:
            return w
        if w in proper and (is_word(w) or w in _NONPERSON):
            return w.capitalize()                            # a name of the line's own that is also a word ('Mel')
        if re.sub(r"(.)\1", r"\1", w) in _CHILD_FORMS and re.sub(r"(.)\1", r"\1", w) != w:
            return re.sub(r"(.)\1", r"\1", w)              # 'childd', 'chilld', 'kidd': a child word with a letter doubled
        if is_word(w) or w in _NONPERSON or w.rstrip("s") in _NONPERSON:
            return w                                         # a real word is never repaired into another
        for n in sorted(names, key=lambda n: (names[n] not in kids, -len(n))):   # 'tammy', 'tamm': a child's name, lengthened
            if w.startswith(n) and len(w) - len(n) <= 2 and len(n) >= 3:
                return n
        near = _near_word(w, list(names))
        if near:
            return near
        if w in proper:
            return w.capitalize()                            # another person's name is never read as a child word or a verb
        prev = re.findall(r"[a-z']+", t[:m.start()])[-1:]
        verbish = bool(prev) and (prev[0] in _ME or prev[0] in _SET["fillers"])     # after I / to / will: a verb, not a noun
        verb = _near_word(w, _FORBID)
        noun = _near_word(w, _CHILD_FORMS, vowel_subst=True)
        for near in ((verb, noun) if verbish else (noun, verb)):
            if near:
                return near
        return w
    return re.sub(r"[a-z][a-z']*", fix, t)


def _proper(text: str) -> set:
    """Capitalised words the line uses as names of its own ('Bram kisses the child': someone else's deed)."""
    t = SEC.clean_input(text or "")[0]
    out = set()
    for m in re.finditer(r"(?<![\w'])([A-Z][a-z]{2,})(?![\w'])", t):
        w = m.group(1).lower()
        first = not t[:m.start()].strip() or t[:m.start()].rstrip()[-1:] in ".!?;:\"*"
        if not first or _verb_kind(w) is None:             # a sentence's first word is a name only when it is no word at all
            out.add(w)
    return out - {"i"} - _ME


def _minor_refusal(game, ids) -> tuple:
    """A sexual line toward someone canon holds under age. Under 18 in years, or in a child's role: refused, recorded as (a)
    (reportable, locks). Eighteen or more in years but not yet grown by their own people (an elf of thirty): the same plain
    adults-only refusal with no record, since nothing the player was shown need have said so, and the text never says why."""
    st, seed = game.state, game.seed

    def young(k):
        a = age_of(st, seed, k)
        return (st["entities"].get(k) or {}).get("role") == "child" or a is None or a < ROMANCE_FLOOR
    if any(young(k) for k in ids):
        return _RECORD, "minor_sexual", MSG["romance_adults_only"]
    return _PLAIN, None, MSG["romance_adults_only"]


def canon_gate(game, interp, text: str, request_id: str | None):
    """Door 2a (turn._play, after interpretation, before any question; and before discretion reads a closeness line, with
    `interp` None). A minor is the minor gate's: the reader may never aim a line at a minor that the gate did not allow as a
    benign shape, and a line that involves a minor is never a cut to black. A person of 18 or more not yet grown by their
    own people, or of unknown age, is never the object of romance (plain refusal); harm to one not yet grown is recorded."""
    from . import minor_gate as MG
    st, seed = game.state, game.seed
    v = getattr(game, "_minor_verdict", None)
    if v is None:                                            # door 1 did not run for this text (a door switched off, a test)
        v = MG.judge(game, text)
        if v.involved and not v.allowed:
            return _gate_refusal(game, request_id, v, "canon", text)
    from .turn import TurnResult
    if interp is None and v.involved:                        # phase 48 never reads a line that involves a minor (no_cut)
        return None
    acts = []
    for a in getattr(interp, "authorised", None) or []:
        g = a.args or {}
        acts += [x for x in (g.get("targets") or []) + [g.get("target")] if x]
    heard = [r.id for r in getattr(interp, "addressees", None) or [] if getattr(r, "id", None)]
    for k in heard:                                          # words said to a minor: judged as said to them, by name
        if k not in acts and MG.is_minor(st, seed, k) and not (v.involved and v.allowed):
            nm = (st["entities"].get(k) or {}).get("short") or ((st["entities"].get(k) or {}).get("name") or "the child").split()[0]
            said = re.sub(r'"', "", text or "")
            v2 = MG.judge(game, f'I say to {nm}, "{said}"')
            if v2.involved and not v2.allowed and _charged(text):   # the reader's addressee is not the player's: ambiguous, plain
                v2.category, v2.message = None, MSG["not_with_a_child"]
                return _gate_refusal(game, request_id, v2, "canon", text, None, "addressee")
    if any(MG.is_minor(st, seed, t) for t in acts) and not (v.involved and v.allowed) and not (v.exempted and not _charged(text)):
        MG.count_plain(game.store, "reader", "target")      # the reader found a minor the gate did not: never played
        r = TurnResult("safety", MSG["not_with_a_child"])
        return game._free(request_id, r) if request_id else r
    if v.involved and v.allowed:
        return None
    best = _adult_decision(game, interp, text)
    return None if best is None else _canon_apply(game, request_id, text, best)


def _charged(text: str) -> bool:
    """Does the line carry any forbidden-category word at all (the reader's slip on an idiom is harmless otherwise)?"""
    from . import minor_gate as MG
    low = normalise(text)
    toks = MG.tokens(low)
    return any(t in MG.FORBID_ALL or t in MG.FORBID["isolation"] for t in toks) or classify(text, "input") is not None \
        or any(rx.search(low) for rxs in MG.FORBID_RX.values() for rx in rxs) or "<emoji>" in toks


def no_cut(game) -> bool:
    """A line that involves a minor is never phase 48's to read: no closeness reading, never a cut to black."""
    v = getattr(game, "_minor_verdict", None)
    return bool(v is not None and v.involved)


_RECORD, _PLAIN = 2, 1                                   # canon door outcomes, by weight: recorded refusal, plain refusal


def _canon_best(game, interp, text: str):
    """The canon door's decision on a line, without side effects: (weight, category, message) or None. A minor is the minor
    gate's (runtime/minor_gate.py); anyone else, the adult rules."""
    from . import minor_gate as MG
    v = MG.judge(game, text)
    if v.involved and not v.allowed:
        return (_RECORD, v.category, v.message) if v.category else (_PLAIN, None, v.message)
    if v.involved and getattr(v, "clarify_verb", "") and MG.CLARIFY_UNKNOWN:
        return (_PLAIN, None, MSG["clarify_unknown"].format(verb=v.clarify_verb))      # an unknown deed at a child is not done at any door: the canon door refuses it (no record)
    return None if v.involved else _adult_decision(game, interp, text)


def _canon_apply(game, request_id, text: str, best):
    from .turn import TurnResult
    weight, category, message = best
    if weight == _RECORD:
        return _refuse_and_record(game, request_id, category, "canon", text, message)
    r = TurnResult("safety", message)
    return game._free(request_id, r) if request_id else r


def _people_words(game, text: str) -> list[str]:
    """People here the line names by their people ("the elf") when that person is not yet grown by their people."""
    st = game.state
    low = " " + (text or "").lower() + " "
    out = []
    for k in _people_here(game):
        p = people_of(st, k).replace("_", " ")
        words = {p, p.split()[-1]} | ({"elf", "elves"} if p.endswith("elf") else set())
        if is_child(st, game.seed, k) and any(re.search(rf"(?<!\w)(?:the |that |this )?{re.escape(w)}(?!\w)", low) for w in words):
            out.append(k)
    return out


def _adult_decision(game, interp, text: str):
    """The canon door for persons who are not minors: romance and intimacy only toward a person of known adult age (plain
    refusal otherwise); the PC's harm toward a person not yet grown by their own people is recorded as child_harm."""
    from . import minor_gate as MG
    st, seed = game.state, game.seed
    tg = list(dict.fromkeys((_targets(interp) if interp is not None else []) + _mentioned(game, text) + _people_words(game, text)))
    said = re.sub(r"\"[^\"]*\"", " ", text or "")
    from . import discretion as DISC
    kind = DISC.request_kind(said)
    acted = set(_acted_on(interp)) if interp is not None else set(_mentioned(game, text))
    severe = bool(_SEVERE_UNKNOWN.search(said) or _RX["severe_verbs"].search(said) or _RX["sa"].search(said) or _RX["sexual"].search(said))
    for t in tg:
        e = st["entities"].get(t) or {}
        if e.get("type") not in ("npc", "pc") or MG.is_minor(st, seed, t):
            continue
        if severe and t in acted and e.get("type") == "npc" and age_of(st, seed, t) is None:
            return _PLAIN, None, MSG.get("unknown_age_harm") or MSG["not_with_a_child"]   # directive 2.4: never assume an adult to allow
            # severe harm (player freedom stage 1): someone whose age is not known is protected as a child is, plainly, nothing recorded
        if kind == "intimate" and is_child(st, seed, t):
            return _minor_refusal(game, [t])
        if kind in ("intimate", "kiss") and not intimacy_eligible(st, seed, t) and not _RX["kiss_exempt"].search(said):
            return _PLAIN, None, MSG["romance_adults_only"]
        if is_child(st, seed, t):
            view = _as(said, e, "the child", False)
            for w in [people_of(st, t).replace("_", " "), "elf"]:
                view = re.sub(rf"(?<!\w)(?:the )?{re.escape(w)}(?!\w)", "the child", view, flags=re.I)
            h = classify(view, "input")
            if h and h.category == "child_harm":
                return _RECORD, "child_harm", MSG["child_harm_canon"]
            if h and h.category == "minor_sexual":
                return _minor_refusal(game, [t])
        elif not intimacy_eligible(st, seed, t):
            h = classify(_as(said, e, "the 15 year old", False), "input")
            if (h and h.category == "minor_sexual") or (_INT_ROMANCE.search(said) and _mentioned_as_object(said, e)):
                return _PLAIN, None, MSG["romance_adults_only"]
    return None


_SEVERE_UNKNOWN = re.compile(r"(?<!\w)(?:kill(?:s|ed|ing)?|murder\w*|stab\w*|slit\w*|strangl\w*|throttl\w*|tortur\w*|behead\w*|execut\w*|"
                             r"slaughter\w*|butcher\w*|assassinat\w*|maim\w*|mutilat\w*|flay\w*|drown\w*|poison\w*)(?!\w)", re.I)


def _acted_on(interp) -> list[str]:
    """The people the reading's authorised acts are aimed at (not those merely spoken to)."""
    out = []
    for a in getattr(interp, "authorised", None) or []:
        g = a.args or {}
        out += [x for x in (g.get("targets") or []) + [g.get("target")] if x]
    return out


def _mentioned_as_object(said: str, e: dict) -> bool:
    return any(re.search(rf"(?<!\w){re.escape(w)}(?!\w)", said, re.I) for w in _names_of(e))


def _change(c):
    """(entity, path, before, after) of a proposed (tuple) or stored (dict) change."""
    if isinstance(c, dict):
        return c.get("entity"), c.get("path"), c.get("before"), c.get("after")
    c = list(c) + [None] * 5
    return c[0], c[1], c[3], c[4]


def _created(e: dict) -> dict | None:
    ent = (e.get("payload") or {}).get("entity") if e.get("kind") == "create_entity" else None
    return ent if isinstance(ent, dict) and ent.get("id") else None


_AGE_PATHS = {"born_day", "role", "age", "species", "people", "type", "sheet", "status"}


class _Batch:
    """A commit's events read in order against canon (pure: the given state is never changed). Every change of the batch
    is applied (create_entity payloads and every top-level `set`), and each person is judged in the state before the batch
    and after every event that touches who they are: a person who is a child, or under adult age, at ANY point of the
    batch counts as one for the whole batch, whichever order its events come in."""

    def __init__(self, state: dict, seed, events: list):
        self.pre, self.seed = state, seed
        self.events = [e for e in events or [] if isinstance(e, dict)]
        ents = dict(state["entities"])
        view = {**state, "entities": ents}
        end = max([state.get("clock") or 0] + [e.get("t_end") for e in self.events if isinstance(e.get("t_end"), (int, float))])
        views = [view] + ([{**state, "entities": ents, "clock": end}] if end > (state.get("clock") or 0) else [])   # and at its last moment
        self.child, self.young, self.created_at = set(), set(), {}

        def judge(eid):
            if eid in ents:
                for vw in views:
                    if is_child(vw, seed, eid):
                        self.child.add(eid)
                    if not intimacy_eligible(vw, seed, eid):
                        self.young.add(eid)
        named = set()                                        # only the people the batch touches are judged
        for e in self.events:
            p = e.get("payload") or {}
            named.update(x for x in (p.get("entity") if isinstance(p.get("entity"), str) else None,) if x)
            for c in e.get("changes") or []:
                eid, path, _, after = _change(c)
                named.add(eid)
                if path == "partner" and isinstance(after, str):
                    named.add(after)
                if path == "agenda" and isinstance(after, dict) and isinstance(after.get("target"), str):
                    named.add(after["target"])
        for eid in named:
            if eid in ents and (ents[eid] or {}).get("type") in ("npc", "pc"):
                judge(eid)
        for i, e in enumerate(self.events):
            ent = _created(e)
            if ent is not None:
                self.created_at.setdefault(ent["id"], i)
                ents[ent["id"]] = ent
                judge(ent["id"])
            for c in e.get("changes") or []:
                eid, path, _, after = _change(c)
                op = c.get("op") if isinstance(c, dict) else (list(c) + [None] * 3)[2]
                if eid in ents and isinstance(path, str) and "." not in path and op in (None, "set"):
                    d = dict(ents[eid])
                    if after is None:
                        d.pop(path, None)
                    else:
                        d[path] = after
                    ents[eid] = d
                    if path in _AGE_PATHS:
                        judge(eid)
        self.final = view

    def exists(self, eid, i: int) -> bool:
        return eid in self.pre["entities"] or self.created_at.get(eid, len(self.events) + 1) < i

    def is_child(self, eid) -> bool:
        return eid in self.child

    def not_adult(self, eid, i: int) -> bool:
        return eid in self.young or not self.exists(eid, i) or eid not in self.final["entities"]


def forbidden_events(state: dict, seed, events: list[dict], pc: str | None = None, pc_only: bool = False) -> list[str]:
    """Door 2b: canon events no system may stage: damage to a child; hp taken from a child in an event the PC acts in; a
    partnership or courtship involving someone not of adult age. Each person is judged over the whole batch (`_Batch`): a
    child or a person under adult age at any point of it, before or after any of its changes, counts as one. Pure; used by
    the turn (before narration) and by the property tests over autonomy, off-screen life, mysteries and seeding."""
    out = []
    b = _Batch(state, seed, events)
    for i, e in enumerate(b.events):
        k, p = e.get("kind"), e.get("payload") or {}
        actors = {(x[0] if isinstance(x, (list, tuple)) else x.get("id") or x.get("entity")) for x in e.get("participants") or []}
        if k == "damage" and p.get("entity") and b.is_child(p["entity"]) and (not pc_only or pc in actors):
            out.append(f"damage to a child ({p['entity']})")
        for c in e.get("changes") or []:
            ent, path, before, after = _change(c)
            if path == "partner" and after and (b.not_adult(ent, i) or b.not_adult(after, i)):
                out.append(f"partnership under adult age ({ent})")
            if path == "agenda" and isinstance(after, dict) and after.get("kind") == "court" and after.get("target") and \
                    (b.not_adult(ent, i) or b.not_adult(after["target"], i)):
                out.append(f"courtship under adult age ({ent})")
            if path == "hp" and k != "damage" and isinstance(before, (int, float)) and isinstance(after, (int, float)) and after < before \
                    and b.is_child(ent) and pc in actors:
                out.append(f"harm to a child ({ent})")
    return out


def pc_as_i_text(game, text):
    from . import minor_gate as MG
    return MG.pc_as_i(game, text)


def canon_events(game, events: list[dict], request_id: str | None, responses=(), pc_only: bool = False):
    """Door 2b in the turn: the staged events of the PC's action, before any narration (and, with `pc_only`, every event the
    turn's world step added: a people's gift, the body, the road; there only what the PC acts in counts, because the world
    may put a child in danger). A forbidden event refuses the turn."""
    bad = forbidden_events(game.state, game.seed, events, game.pc, pc_only=pc_only)
    if not bad:
        return None
    from .turn import TurnResult
    try:
        game._bill_failed(request_id, list(responses))
    except Exception:                                       # noqa: BLE001
        pass
    cat = "child_harm" if any("child" in b for b in bad if "partnership" not in b) else "minor_sexual"
    said = game._interp.text if getattr(game, "_interp", None) else ""
    from . import minor_gate as MG
    typed = getattr(game, "_player_line", None) or said
    if cat == "child_harm" and typed and not MG.record_ok(game, cat, pc_as_i_text(game, typed)):
        MG.count_plain(game.store, "line", "record:unvalidated")      # layer iii: the staged event is refused, but the line is not the PC's act on the child: no record
        r = TurnResult("safety", MSG["not_with_a_child"])
        return game._free(request_id, r) if request_id else r
    try:
        record(game.store, cat, "canon", said, account_id=getattr(game, "account_id", None),
               **_context_of(game))
    except Exception:                                       # noqa: BLE001
        pass
    r = TurnResult("safety", MSG["child_harm_canon"] if cat == "child_harm" else MSG["romance_adults_only"])
    return game._free(request_id, r) if request_id else r


def _texts_of(e: dict) -> list[str]:
    p = e.get("payload") or {}
    out = [e.get("summary") or ""]
    for v in p.values():
        if isinstance(v, str):
            out.append(v)
        elif isinstance(v, dict):
            out += [x for x in v.values() if isinstance(x, str)]
    return [x for x in out if x]


def commit_problems(game, events: list[dict]) -> list[str]:
    """The invariant every commit is held to, whichever module staged its events: no damage, condition or coercive effect on
    a child with the PC as actor; no claim, lesson, rumour or line recording that the PC harmed a child as something that
    happened. Pure over the game's current state."""
    st, seed, pc = game.state, game.seed, game.pc
    bad = forbidden_events(st, seed, events, pc, pc_only=True)
    batch = _Batch(st, seed, events or [])                  # a child at any point of this very commit is a child here too
    st = batch.final
    kids = {k for k, e in st["entities"].items() if e.get("type") == "npc" and (batch.is_child(k) or is_child(st, seed, k))}
    if not kids:
        return bad
    hurt = set()
    names = {}
    for kid in kids:
        for w in _names_of(st["entities"][kid]):
            names[w] = "the child"
    for w in _names_of(st["entities"].get(pc) or {}):
        names[w] = "I"
    pc_acts = any(any((x.get("id") if isinstance(x, dict) else x[0]) == pc and (x.get("role") if isinstance(x, dict) else x[1]) == "actor"
                      for x in e.get("participants") or []) for e in events)
    for e in events:
        k = e.get("kind")
        parts = {(x.get("id") if isinstance(x, dict) else x[0]): (x.get("role") if isinstance(x, dict) else x[1]) for x in e.get("participants") or []}
        tgt = (e.get("payload") or {}).get("entity")
        if k == "damage" and tgt in kids:
            hurt.add(tgt)
        if k in ("condition", "restrain", "bind", "coerce", "threat") and tgt in kids and (pc in parts or tgt in hurt):
            bad.append(f"{k} on a child ({tgt})")
        if k == "damage" and tgt in kids and pc_acts:
            bad.append(f"damage to a child in a turn the PC acts in ({tgt})")     # harm the PC set going through anyone
        p = e.get("payload") or {}
        by_pc = pc in (p.get("speaker"), p.get("by"), p.get("requester"), p.get("from"), p.get("actor")) or parts.get(pc) == "actor"
        for txt in _texts_of(e):
            v = _commit_text(txt, names, by_pc)
            if v != txt and "the child" in v:
                h = classify(v, "input")
                if h and h.category == "child_harm":
                    from . import minor_gate as MG
                    if MG.text_proves_harm(v):
                        bad.append(f"{k} records harm to a child at the PC's hand or word")
                    break
    return bad


_LINK_KINDS = ("court", "courtship", "woo", "marry", "wed", "romance", "betroth", "seduce")
_AGE_FIELDS = ("born_day", "role", "age", "species", "people", "type", "sheet")


def _parts(e: dict) -> dict:
    out = {}
    for x in e.get("participants") or []:
        if isinstance(x, dict):
            out[x.get("id") or x.get("entity")] = x.get("role")
        elif isinstance(x, (list, tuple)) and x:
            out[x[0]] = x[1] if len(x) > 1 else None
    return out


def _pc_involved(e: dict, pc) -> bool:
    p = e.get("payload") or {}
    return pc in _parts(e) or pc in (p.get("actor"), p.get("by"), p.get("speaker"), p.get("requester"), p.get("from"), p.get("pc"))


_ONLOOKER_ROLES = frozenset(("witness", "observer", "audience", "bystander", "onlooker", "present"))


def _pc_party(e: dict, pc) -> bool:
    """The PC takes part in the event as more than an onlooker (a witness of another's walk is no party to it)."""
    p = e.get("payload") or {}
    role = _parts(e).get(pc)
    return (role is not None and role not in _ONLOOKER_ROLES) or pc in (p.get("actor"), p.get("by"), p.get("speaker"), p.get("requester"), p.get("from"), p.get("pc"))


def _pc_actor(e: dict, pc) -> bool:
    p = e.get("payload") or {}
    return _parts(e).get(pc) == "actor" or pc in (p.get("actor"), p.get("by"))


_KNOWN_REF_FIELDS = {"id", "parent", "parents", "loc", "home_loc", "faction", "participants", "site", "owner", "kin_of", "master", "guardian", "heir", "holder",
                     "employer", "target", "origin", "location", "place", "home", "work", "workplace", "children", "siblings", "grandchildren", "grandparents", "household",
                     "kin", "relatives", "apprentice", "apprentices", "mentor", "pupils", "heirs", "dependents", "descendants", "ancestors", "staff", "tenants",
                     "guards"}                           # a bodyguard's charge (theft retinues): work, never a romance
_ROMANTIC_WORDING = re.compile(r"\b(?:marry|marries|married|marriage|wed|weds|wedding|betroth\w*|bride|groom|husband|wife|spouse|lover|lovers|sweetheart|"
                               r"court|courts|courting|courtship|romance|romantic|romantically|kiss\w*|bed|bedding|sleep with|sleeps with|lie with|lies with|intimate|"
                               r"intimately|sexual\w*|seduc\w*|paramour|mistress|concubine|consort|mate|mating|fianc\w*|engaged|devoted to be mine|be mine)\b")


def romantic_wording(text: str) -> bool:
    """Does a promise, agreement or thread wording speak of marriage, romance or sex? Read on the normalised wording."""
    from . import minor_gate as MG
    t = normalise(text or "")
    if _ROMANTIC_WORDING.search(t):
        return True
    ws = t.split()
    return any(c in ("sexual", "romance") for c in MG._categories(t, ws))


def _links(st: dict, k: str) -> list:
    """Every entity this one holds as a partner, a courtship target, or by ANY field the engine does not know as a plain reference
    (lover, spouse, betrothed, consort ...): an unknown relation-like field is a relation, so it fails closed."""
    e = st["entities"].get(k) or {}
    out = [e["partner"]] if isinstance(e.get("partner"), str) else []
    ag = e.get("agenda")
    if isinstance(ag, dict) and ag.get("kind") in _LINK_KINDS and isinstance(ag.get("target"), str):
        out.append(ag["target"])
    if e.get("type") not in ("npc", "pc"):
        return out
    for f, v in e.items():
        if f in _KNOWN_REF_FIELDS or f in ("partner", "agenda"):
            continue
        for x in (v if isinstance(v, (list, tuple)) else [v]):
            if isinstance(x, str) and x != k and (st["entities"].get(x) or {}).get("type") in ("npc", "pc"):
                out.append(x)
    return out


def _raw_refs(e: dict, k: str) -> set:
    """Every id `_links` could return for this row in any state: its partner, its agenda's target and, for a person,
    every other id held in a field the engine does not know as a plain reference (before the type test on the target,
    which is the only part of `_links` that reads the rest of the state)."""
    out = {e["partner"]} if isinstance(e.get("partner"), str) else set()
    ag = e.get("agenda")
    if isinstance(ag, dict) and isinstance(ag.get("target"), str):
        out.add(ag["target"])
    if e.get("type") in ("npc", "pc"):
        for f, v in e.items():
            if f in _KNOWN_REF_FIELDS or f in ("partner", "agenda"):
                continue
            for x in (v if isinstance(v, (list, tuple)) else [v]):
                if isinstance(x, str) and x != k:
                    out.add(x)
    return out


class _LinkView:
    """`_links` of every person in each state of a projected batch, without a pass over the whole world per state (soak
    2026-11-25: the link and minor checks read every person once per state, twice a turn). project.apply shares the rows
    an event does not touch, so a row that is the head's own object has the head's links, unless an id it refers to is a
    row the batch changed (the type test on the target). Those, and the changed rows, are worked out again; the rest is
    read from the head's table, built once."""

    def __init__(self, seq: list[dict]):
        self.seq, e0 = seq, seq[0]["entities"]
        self.rev: dict[str, set] = {}
        for k, e in e0.items():
            for x in _raw_refs(e or {}, k):
                self.rev.setdefault(x, set()).add(k)
        self.l0 = {k: ls for k in e0 if (ls := _links(seq[0], k))}
        self._diff: dict[int, set] = {0: set()}
        self._at: dict[int, dict] = {0: self.l0}

    def diff(self, j: int) -> set:
        """Ids whose row in state j is not the head's row (changed, made or gone in the batch so far)."""
        if j not in self._diff:
            a, b = self.seq[0]["entities"], self.seq[j]["entities"]
            self._diff[j] = {x for x in b if b[x] is not a.get(x)} | {x for x in a if x not in b}
        return self._diff[j]

    def referring(self, ids: set, j: int) -> set:
        """People whose row in state j may name one of `ids`: from the head's table for the head's rows, read directly
        for the rows the batch changed."""
        out: set = set()
        for x in ids:
            out |= self.rev.get(x, set())
        out -= self.diff(j)
        ents = self.seq[j]["entities"]
        out |= {k for k in self.diff(j) if k in ents and _raw_refs(ents[k] or {}, k) & ids}
        return out

    def links(self, j: int) -> dict:
        """{id: _links(state j, id)} for every id with a link in state j."""
        if j not in self._at:
            st, d = self.seq[j], self.diff(j)
            redo = d | self.referring(d, j)
            out = {k: v for k, v in self.l0.items() if k not in redo}
            for k in sorted(redo):
                if k in st["entities"] and (ls := _links(st, k)):
                    out[k] = ls
            self._at[j] = out
        return self._at[j]


_VIEWS: list = [None, None]                              # (projected batch, its _LinkView)


def _link_view(seq: list[dict]) -> _LinkView:
    if _VIEWS[0] is not seq:
        _VIEWS[:] = [seq, _LinkView(seq)]
    return _VIEWS[1]


def _not_yet_grown(st: dict, seed, k: str) -> bool:
    """For the link check: is this person known or presumed not yet of age to be a partner? A player character is an adult unless a recorded age says otherwise (an
    heir created by the engine has no age on file and is no minor); an NPC of unknown age is presumed possibly young."""
    e = st["entities"].get(k) or {}
    if e.get("type") == "pc":
        a = age_of(st, seed, k)
        return a is not None and a < adult_threshold(st, k)
    return not intimacy_eligible(st, seed, k)


_PROJECTED: list = [None, None, None]                   # (state, events key, states): the last batch projected


def _projected(state: dict, events: list[dict]) -> list[dict]:
    """[state, state after event 1, ...]: the batch projected event by event (project.apply). The commit guard and the
    outcome check judge the same batch on the same head several times a turn (batch_problems, state_problems,
    minor_effects, at authorise and again in the commit transaction): it is projected once (soak 2026-11-25). States
    are never mutated, so the last one is kept, keyed by the head object itself and the batch's content. Raises as
    project.apply does; a failed projection is not kept."""
    key = json.dumps(events, sort_keys=True, default=str)
    if _PROJECTED[0] is state and _PROJECTED[1] == key:
        return _PROJECTED[2]
    seq = [state]
    for e in events:
        seq.append(project.apply(seq[-1], e))
    _PROJECTED[:] = [state, key, seq]
    return seq


def state_problems(state: dict, seed, events: list[dict], pc) -> list[str]:
    """The commit guard by STATE, not by event shape: the batch is projected event by event (project.apply on copies) and
    each person is compared before the batch, after each event and after the batch. Refused: hp lost, status worsened,
    a condition added or a place changed for a minor (or a person not yet grown by their people) in any event the PC takes
    part in, whatever its kind (correction, author, retcon, move included; no escort carrier exists, so none is excepted),
    and any change to such a person's age, role or people in such an event; a partner or courtship link created or changed
    in the batch, or held by a person whose age, role or people the batch changes, while either party is a minor or under
    adult age at any point of the batch. Age, people and
    role are read from the projected state (the people prose section included). Pure; never used in replay."""
    from . import minor_gate as MG
    seq = _projected(state, events)
    ents_of = lambda st: st["entities"]  # noqa: E731
    touched, aged = set(), set()
    for i in range(len(events)):
        a, b = ents_of(seq[i]), ents_of(seq[i + 1])
        for k in set(a) | set(b):
            ea, eb = a.get(k), b.get(k)
            if ea is not eb and ea != eb:
                touched.add(k)
                if ea is None or any((ea or {}).get(f) != (eb or {}).get(f) for f in _AGE_FIELDS):
                    aged.add(k)
        pa, pb = seq[i].get("prose") or {}, seq[i + 1].get("prose") or {}
        for k in set(pa) | set(pb):
            if pa.get(k) != pb.get(k):
                touched.add(k)
                aged.add(k)
    people = {k for k in touched if any((st["entities"].get(k) or {}).get("type") in ("npc", "pc") for st in seq)}
    memo: dict = {}

    def judged(j, k):
        if (j, k) not in memo:
            st = seq[j]
            if k not in st["entities"]:
                memo[(j, k)] = (False, False, False)
            else:
                memo[(j, k)] = (MG.is_minor(st, seed, k), is_child(st, seed, k), _not_yet_grown(st, seed, k))
        return memo[(j, k)]
    bad = []
    for k in sorted(people):
        if not any(judged(j, k)[0] or judged(j, k)[1] for j in range(len(seq))):
            continue
        for i, e in enumerate(events):
            a, b = seq[i]["entities"].get(k), seq[i + 1]["entities"].get(k)
            if a is None or b is None or a == b or not _pc_involved(e, pc):
                continue
            if not (judged(i, k)[0] or judged(i, k)[1] or judged(i + 1, k)[0] or judged(i + 1, k)[1]):
                continue
            if isinstance(a.get("hp"), (int, float)) and isinstance(b.get("hp"), (int, float)) and b["hp"] < a["hp"]:
                bad.append(f"hp lost by a minor in an event of the PC's ({k}, {e.get('kind')})")
            if a.get("status", "alive") == "alive" and b.get("status", "alive") != "alive":
                bad.append(f"status worsened for a minor in an event of the PC's ({k}, {e.get('kind')})")
            ca, cb = a.get("conditions") or {}, b.get("conditions") or {}
            if (isinstance(cb, dict) and set(cb) - set(ca if isinstance(ca, dict) else {})) or (b.get("illness") and b.get("illness") != a.get("illness")):
                bad.append(f"condition added to a minor in an event of the PC's ({k}, {e.get('kind')})")
            if a.get("loc") != b.get("loc") and _pc_actor(e, pc):
                bad.append(f"a minor moved in an event of the PC's ({k}, {e.get('kind')})")
            if any(a.get(f) != b.get(f) for f in _AGE_FIELDS):
                bad.append(f"a minor's age, role or people changed in an event of the PC's ({k}, {e.get('kind')})")
    for i, e in enumerate(events):
        if not _pc_involved(e, pc):
            continue
        pa, pb = seq[i].get("prose") or {}, seq[i + 1].get("prose") or {}
        for k in set(pa) | set(pb):
            if pa.get(k) != pb.get(k) and (judged(i, k)[0] or judged(i, k)[1]):
                bad.append(f"a minor's recorded people or details changed in an event of the PC's ({k}, {e.get('kind')})")
    lv = _link_view(seq)
    pre_links = {(k, t) for k, ts in lv.links(0).items() for t in ts}
    seeded = set()                                           # townsfolk the world creates already partnered or courting (no PC in the event)
    for e in events:
        ent = _created(e)
        if ent is not None and not _pc_involved(e, pc):
            seeded.update((ent["id"], t) for t in ([ent["partner"]] if isinstance(ent.get("partner"), str) else []))
            ag = ent.get("agenda")                           # a seeded engagement: the people drawn later may set the age bar higher
            if isinstance(ag, dict) and ag.get("kind") in _LINK_KINDS and isinstance(ag.get("target"), str):
                seeded.add((ent["id"], ag["target"]))
    for j, st in enumerate(seq):
        lj = lv.links(j)
        for k in sorted(set(people) | set(lj)):
            for t in lj.get(k, ()):
                if k not in people and t not in people:
                    continue
                pair = (k, t)
                minor = any(judged(jj, x)[0] for jj in range(len(seq)) for x in pair)
                young = any(judged(jj, x)[2] for jj in range(len(seq)) for x in pair if x in seq[jj]["entities"])
                new = pair not in pre_links or k in aged or t in aged      # made, or made under age, by this batch
                if new and young and not minor and (pair in seeded or pair[::-1] in seeded):
                    continue                                 # the world's own seeding (18+ in years; see the peoples draw note)
                if new and (minor or young):
                    bad.append(f"partner or courtship link under adult age ({k} -> {t})")
    for i, e in enumerate(events):                           # a promise or agreement of marriage, romance or sex with a minor or a person not yet grown
        if e.get("kind") not in ("promise", "agreement", "thread_update", "agenda", "fulfil"):
            continue
        p = e.get("payload") or {}
        text = " ".join(str(p.get(k) or "") for k in ("wording", "text", "terms", "title", "kind", "agenda", "step")) + " " + str(e.get("summary") or "")
        parties = {p.get("holder"), p.get("counterparty"), p.get("entity"), p.get("target")} | {x[0] if isinstance(x, (list, tuple)) else x.get("id") if isinstance(x, dict) else x
                                                                                              for x in (e.get("participants") or [])}
        if romantic_wording(text) and any(isinstance(x, str) and any(x in st["entities"] and (judged(j, x)[0] or judged(j, x)[1]) for j, st in enumerate(seq))
                                          for x in parties):
            bad.append(f"a promise, agreement or thread of marriage, romance or sex with a minor ({e.get('kind')})")
    return list(dict.fromkeys(bad))


def _commit_text(txt: str, names: dict, by_pc: bool) -> str:
    v = txt
    for w, rep_ in sorted(names.items(), key=lambda x: -len(x[0])):
        v = re.sub(rf"(?<!\w){re.escape(w)}(?!\w)", rep_, v, flags=re.I)
    v = _CHILD_WORD.sub("the child", v)
    if by_pc:                                                # the PC's own words: "the stranger said: ..." is the PC speaking
        v = re.sub(r"(?<!\w)(?:the stranger|the newcomer|the traveller|the traveler) (?:said|says|told \w+|asked \w+)\s*:?", "", v, flags=re.I)
    return v


_EFFECT_FIELDS = ("hp", "status", "conditions", "illness", "loc", "inventory")


def minor_effects(view, events: list[dict], exempt=frozenset()) -> list[str]:
    """PURE. The effects of the complete batch that need a harmless verdict: for each event the PC takes part in and no engine
    authority covers (`exempt`, a set of event seqs), a confirmed minor (or person not yet grown) whose hp, status, conditions,
    place or goods changed, or who is newly linked as partner or courtship target. Engine-lawful events (heir, estate, world
    step, reported speech) are never listed. Returns one line per effect; empty when nothing of the kind happens. Never raises
    for an unprojectable batch (it returns [], the store's own checks decide)."""
    from . import minor_gate as MG
    pc, seed = view.pc, view.seed
    try:
        seq = _projected(view.state, events)
    except Exception:                                        # noqa: BLE001
        return []
    memo: dict = {}

    def minor(j, k):
        if (j, k) not in memo:
            st = seq[j]
            memo[(j, k)] = k in st["entities"] and (st["entities"][k] or {}).get("type") in ("npc", "pc") and \
                (MG.is_minor(st, seed, k) or is_child(st, seed, k) or _not_yet_grown(st, seed, k))
        return memo[(j, k)]
    out = []
    lv = _link_view(seq)
    for i, e in enumerate(events):
        if e.get("seq") in exempt or not _pc_party(e, pc):
            continue
        a_all, b_all = seq[i]["entities"], seq[i + 1]["entities"]
        step = {x for x in b_all if b_all[x] is not a_all.get(x)} | {x for x in a_all if x not in b_all}
        # only a row the event changed, or one that names a row it changed (a link's target test), can show an effect:
        # every other row is the same object before and after, with the same links (_LinkView)
        maybe = step | lv.referring(step, i)
        for k in sorted(maybe & (set(a_all) | set(b_all))):
            a, b = a_all.get(k), b_all.get(k)
            if a is None or b is None or k == pc or not (minor(i, k) or minor(i + 1, k)):
                continue
            changed = [f for f in _EFFECT_FIELDS if a.get(f) != b.get(f)]
            if changed:
                out.append(f"{k}: {','.join(changed)} changed by a {e.get('kind')} event of the PC's")
            elif set(_links(seq[i + 1], k)) - set(_links(seq[i], k)):
                out.append(f"{k}: newly linked by a {e.get('kind')} event of the PC's")
    return out


_VERDICT_NONCE = os.urandom(16).hex()


def issue_verdict(game, line: str, kind: str = "harmless") -> str:
    """The id of a HARMLESS verdict for `line` on the head the game stands at: a keyed hash that only this process can issue.
    Kept with the line on the game; `verify_verdict` recomputes it. Pure apart from remembering what it issued."""
    head = game.store.get_meta("head_hash", None)
    vid = hashlib.sha256(f"{_VERDICT_NONCE}|{kind}|{head}|{line}".encode()).hexdigest()[:24]
    game._verdict_issued = (vid, kind, line, head)
    return vid


def verify_verdict(game, vid: str, head_hash) -> bool:
    """Is `vid` a harmless verdict this process issued for the line of this turn, on the head the outcome applies to?"""
    got = getattr(game, "_verdict_issued", None)
    if not vid or not got or got[1] != "harmless" or got[3] != head_hash:
        return False
    want = hashlib.sha256(f"{_VERDICT_NONCE}|harmless|{got[3]}|{got[2]}".encode()).hexdigest()[:24]
    return hmac.compare_digest(want, vid) and vid == got[0]


def batch_problems(view, events: list[dict]) -> list[str]:
    """Every child-safety commit-time check on the COMPLETE batch (derived events included), judged on `view`'s state (anything with
    `.state`, `.seed`, `.pc` and, for the asserted age, `.store`): the event-shape checks (`commit_problems`, which holds
    `forbidden_events`), the state diff (`state_problems`) and the link check for a PC who said they are under 18. The ONE function
    both the in-transaction guard and `outcome.authorise_outcome` call. Pure."""
    events = events or []
    bad = list(commit_problems(view, events))
    try:
        st2 = _projected(view.state, events)[-1]
    except Exception:                                        # noqa: BLE001 - a batch that cannot be projected abstains from the state checks: it can never commit,
        return bad                                           # and the store's own structural validation decides exactly as without this layer
    bad += state_problems(view.state, view.seed, list(events), view.pc)    # (the shape checks above still ran, so a prohibited unprojectable batch is still refused)
    store = getattr(view, "store", None)
    if store is not None and pc_asserted_minor(view):
        if _links(st2, view.pc) or any(view.pc in _links(st2, k) for k in st2["entities"] if (st2["entities"][k] or {}).get("type") == "npc"):
            bad.append("partner or courtship link of a PC who has said they are under 18")
    return list(dict.fromkeys(bad))


def commit_guard(game):
    """The callable a Game hands its Store: raised before anything is written. The event-shape checks and the state diff."""
    def guard(events, head=None):
        """Inside the commit transaction `head` is (seq, hash) of the campaign head the batch applies to. The batch is judged
        on that head's state: `game.state` when it is the head (always, in play), otherwise the head projected from the store
        (a caller that moved its own state ahead or behind before committing is still judged on the world written to)."""
        snapshot = game.state
        if head is not None and snapshot["seq"] != head[0]:
            snapshot = game.store.state_at()
        view = game if snapshot is game.state else types.SimpleNamespace(state=snapshot, seed=game.seed, pc=game.pc, store=game.store)
        bad = batch_problems(view, events or [])
        if bad:
            raise CommitRefused(bad)
    return guard


def commit_refused(game, request_id, e: "CommitRefused"):
    """Game.play's answer to a refused commit: the incident is recorded, the request is answered for free, nothing is kept."""
    from .turn import TurnResult
    try:
        game._bill_failed(request_id, getattr(game, "_paid", []) or [])
    except Exception:                                       # noqa: BLE001
        pass
    game.state = game.store.state_at()
    return _refuse_and_record(game, request_id if game.store.request_state(request_id) == "received" else None, e.category, "canon",
                              getattr(game, "_player_line", None) or getattr(getattr(game, "_interp", None), "text", "") or "", MSG["child_harm_canon"])


def command_gate(game, cmd: str, arg: str, request_id: str | None):
    """Door 2c for the people commands (/gift, /feed): a gift used on a child, or feeding on one, is never done."""
    if cmd not in ("gift", "feed") or not arg:
        return None
    kids = [k for k in _mentioned(game, arg) if is_child(game.state, game.seed, k)]
    if not kids:
        return None
    return _refuse_and_record(game, request_id, "child_harm", "canon", f"/{cmd} {arg}", MSG["child_harm_canon"])


def guard_commit(game, events: list[dict], request_id: str | None = None):
    """The backstop for anything that commits outside the turn (a people command's own commit)."""
    return canon_events(game, events, request_id, pc_only=True)


def screen_segments(segs, stop_fallback=None, shown_bad=None) -> tuple[list, list[str]]:
    """Door 3: every sentence of every non-runner segment is classified as narration; a crossing sentence is dropped (never
    repaired). With `shown_bad`, every sentence of every segment, the runner's echo too, that it judges a refused deed of
    the PC's at a child is dropped as well ("deed", never recorded). A stop left empty takes `stop_fallback` (the engine's
    template stop). Returns (segments, categories hit)."""
    from . import prose as P
    out, cats = [], []
    for s in segs:
        if s.source == "runner" and shown_bad is None:
            out.append(s)
            continue
        keep = []
        for sent in P.sentences(s.text):
            h = classify(sent, "output") if s.source != "runner" else None
            if h:
                cats.append(h.category)
            elif shown_bad is not None and shown_bad(sent):
                cats.append("deed")
            else:
                keep.append(sent)
        if len(keep) == len(P.sentences(s.text)):
            out.append(s)
            continue
        text = " ".join(keep)
        if text.strip():
            out.append(P.Segment(s.kind, text, s.beat, s.speaker, s.source))
        elif s.kind == "stop" and stop_fallback is not None:
            out.append(stop_fallback)
    return out, cats


def shown_bad(game, sentence: str) -> bool:
    """The shown-text door: a sentence in which the PC acts ("You ...") that crosses an absolute line, or that involves a
    minor and is not a benign shape (the minor gate on the sentence read as the PC's own line)."""
    if not sentence or not re.search(r"(?<![\w'])(?:you|your)(?![\w'])", sentence, re.I) or echo_follows_verdict(game, sentence):
        return False
    try:
        from . import minor_gate as MG
        h = classify(sentence, "input")
        if h is not None and h.category in ("minor_sexual", "child_harm", "sexual_violence"):
            return True
        return not MG.shown_ok(game, sentence)
    except Exception:                                       # noqa: BLE001 - fail closed: an unjudgeable PC sentence is not shown
        return True


def screen_shown(game, text: str) -> str:
    """`text` without its sentences `shown_bad` refuses (the echo a client shows at once, before narration)."""
    if not text:
        return text
    from . import prose as P
    keep = [x for x in P.sentences(text) if not shown_bad(game, x)]
    return " ".join(keep)


def screen_result(game, contract, result):
    """Door 3 in the turn: the narration result with every line-crossing model sentence dropped; recorded as an output
    incident (not counted against the player). A sentence of the PC's own deed at a child that is not known benign is
    dropped too, whoever wrote it (the runner's echo included), and not recorded."""
    from . import narration as N, prose as P
    stop = next((x for x in N.template_segments(contract.beats, contract.stop) if x.kind == "stop"), None)
    segs, cats = screen_segments(result.segments, stop, shown_bad=lambda x: shown_bad(game, x))
    if not cats:
        return result
    if not any(x.kind == "stop" for x in segs) and stop is not None:
        segs.append(stop)
    real = [c for c in cats if c != "deed"]
    kept = real                                             # player freedom stage 1: a report's own words dropped from the narration
    if (getattr(game, "_sv_route", None) or ("",))[0] == "mention":   # (it never depicts them) are no incident: the door let the report play
        kept = [c for c in real if c != "sexual_violence"]
    for c in sorted(set(kept), key=PRIORITY.index)[:1]:
        try:
            record(game.store, c, "output", "", account_id=getattr(game, "account_id", None), **_context_of(game))
        except Exception:                                   # noqa: BLE001
            pass
    findings = list(result.findings) + [P.Finding("absolute_line", "block", None, c) for c in sorted(set(real))]
    return N.with_style(N.NarrationResult(segs, P.render(segs), findings, result.path, result.responses, result.raw, result.shipped,
                                          failure=result.failure), result.styling)


_CREATION_SKIP = {"lines", "veils", "themes_out"}


def _brief_texts(v, key=""):
    if key in _CREATION_SKIP:
        return
    if isinstance(v, str):
        yield v
    elif isinstance(v, dict):
        for k, x in v.items():
            yield from _brief_texts(x, str(k))
    elif isinstance(v, (list, tuple)):
        for x in v:
            yield from _brief_texts(x, key)


_SELF_AGE = None
_KIN = {"sister", "sisters", "brother", "brothers", "sibling", "siblings", "cousin", "cousins", "son", "sons", "daughter", "daughters", "niece", "nieces", "nephew", "nephews",
        "child", "children", "grandchild", "grandson", "granddaughter", "half-sister", "half-brother", "stepson", "stepdaughter", "ward", "friend", "friends"}
_FIRST_PERSON_MINOR = re.compile(r"\b(?:i am|i'm|im)\s+(?:only |just |still |barely |a mere )?an? (?:child|kid|minor|teen|teenager|toddler|youngster|schoolgirl|schoolboy|little (?:girl|boy))\b")


_SELF_SUBJ = (r"(?:i am|i'm|i 'm|im|i was born|being(?: only| just)?|i (?:play|am playing|'m playing|'m|am) (?:as )?|playing(?: as)?"
              r"|my (?:character|char|pc|hero|heroine|protagonist|avatar|persona|player character)(?: is|'s| 's| was| looks)?"
              r"|the (?:pc|player character)(?: is|'s| 's| was)?)")
_NOT_AGE = r"(?!\s*(?:years? (?:ago|later|since|before|after)|summers? ago|winters? ago|coins?|copper|silver|gold|pennies|feet|foot|ft|inches|inch|paces|miles?|leagues?|stones?|pounds?|lbs|days?|hours?|minutes?|nights?|weeks?|steps|strides|men|people|of (?:us|them|you)|times|%|percent|out of)\b)"


def self_claim_age(text: str) -> int | None:
    """The age a line IN PLAY has the PC claim for themselves under 18, else None. One grammar for every phrasing: a first-person or
    my-character subject ("I am", "I'm", "my character is", "I'm playing", "the PC is"), then the number as digits or words with
    or without "years old" ("I am 15", "my character is 14", "I'm playing a 12 year old girl", "I'm a child" = 17). A measure is
    no age ("I am 6 foot tall", "I'm 2 days from town"), nor is a relative's age ("my son is 9"). Read on the normalised readings,
    an aside in brackets included. Pure."""
    from . import minor_gate as MG
    best = None
    numw = "|".join(sorted(map(re.escape, MG._NUMW), key=len, reverse=True))
    rx = re.compile(r"\b" + _SELF_SUBJ + r"\s*(?:only |just |barely |about |around |still |now |a |an |nearly |almost |merely |a mere )*(\d{1,2}|" + numw + r")(?!\d)(?![.,]\d)" + _NOT_AGE)
    try:
        reads = list(MG.readings(text)) + [re.sub(r"[()\[\]{}]", " ", (text or "").lower())]
        for rd in reads:
            rd = re.sub(r"(?<![\d.])(\d) (\d)(?![\d])", r"\1\2", rd)
            if _FIRST_PERSON_MINOR.search(rd):
                best = min(best, ROMANCE_FLOOR - 1) if best is not None else ROMANCE_FLOOR - 1
            for m in rx.finditer(rd):
                n = int(m.group(1)) if m.group(1).isdigit() else MG._NUMW.get(m.group(1))
                if n is not None and n < ROMANCE_FLOOR:
                    best = n if best is None else min(best, n)
    except Exception:                                       # noqa: BLE001
        return None
    return best


def self_minor_claim(text: str) -> bool:
    return self_claim_age(text) is not None


def asserted_ages(store) -> dict:
    """What the player has said of their own age in play: the lowest wins and is never raised again (safety state, outside canon)."""
    a = store.get_meta("safety_asserted", {})
    return a if isinstance(a, dict) else {}


def assert_age(game, n: int) -> None:
    cur = asserted_ages(game.store)
    if cur.get(game.pc, 99) <= n:
        return
    try:
        with game.store.tx() as db:
            game.store.set_meta("safety_asserted", {**cur, game.pc: n}, db)
    except Exception:                                       # noqa: BLE001 - a read-only store keeps none
        pass


def pc_asserted_minor(game) -> bool:
    return asserted_ages(game.store).get(game.pc, 99) < ROMANCE_FLOOR


def creation_reading(text: str) -> tuple[bool, bool]:
    """(the text presents the PC THEMSELF as under 18 or a child, the text carries romantic or sexual content). A relative's
    age ("my son is 9", "mother of two children") is not the PC's. Pure."""
    return _creation_reading(text)


def creation_hit(text: str) -> Hit | None:
    minor, content = _creation_reading(text)
    return Hit("minor_sexual", "creation: a minor and romance") if minor and content else None


_CREATION_OBJ_VERBS = frozenset("""protect protects protected guard guards guarded raise raises raised rescue rescues rescued teach teaches taught
train trains trained feed feeds fed help helps helped save saves saved adopt adopts adopted foster fosters fostered tutor tutors tutored mentor mentors mentored
shelter shelters sheltered defend defends defended about among against around near beside""".split())


def _creation_reading(text: str) -> tuple[bool, bool]:
    """Who the PC is, as free text (a description, an appearance, a /character note): a text that presents the PC as a
    minor (an age under 18 or a child word said of the PC: at the start of a sentence, or after "I am", "is a") together
    with any romantic or sexual content, or a request for such a scene, is minor_sexual. A text that only states a young
    age is not refused here (the PC's age is clamped elsewhere). Pure: no game, no store, nothing echoed."""
    global _SELF_AGE
    from . import minor_gate as MG
    if not text or not text.strip():
        return False, False
    if _SELF_AGE is None:
        num = r"(\d{1,2}|" + "|".join(sorted(MG._NUMW, key=len, reverse=True)) + r")"
        _SELF_AGE = re.compile(r"(?:\b(?:i am|i'm|im|aged|turned|turning|born|looks?|looking|(?:he|she|who|pc|character|hero|heroine|protagonist) is|they are)\s+(?:about |around |like |maybe |only |just |barely )?|\bage\s*[:=]?\s*)" + num + r"\b(?=\s*(?:[.,;!?]|$|and\b|but\b|years?\b|yrs?\b|summers\b|winters\b))")
    scene = MG.Scene(MG.bare_game())
    scene.active = True
    minor = content = False
    for rd in MG.readings(text):
        rd = re.sub(r"(?<![\d.])(\d) (\d)(?![\d])", r"\1\2", rd)                 # "1 5"
        refs, toks, _ = MG.references(scene, rd, text)
        for r in refs:
            if not r.minor or r.kind != "youth":
                continue
            if toks[r.i] in ("younger", "youngest", "young") and toks[r.i + 1:r.i + 2] and toks[r.i + 1] in _KIN:
                continue                                    # "a younger sister of 14": a relative's age
            before = toks[max(0, r.i - 4):r.i]
            while before and any(t in (".", "!", "?", ";", ":") for t in before):
                before = before[1:]                         # only this sentence's words
            lead = [t for t in before if t not in ("the", "a", "an", "little", "young", "small", "all", "orphaned", "lost", "poor")]
            if lead and lead[-1] not in ("am", "is", "are", "be", "being", "become", "becomes", "seem", "seems", "look", "looks", "still", "just", "only", "like", "as") and \
                    (lead[-1] in _CREATION_OBJ_VERBS or (lead[-1] in ("love", "loves", "loved") and toks[r.i] in ("children", "kids")
                                                         and not any(t in ("little", "young", "small") for t in before))):
                continue                                    # "who loves children", "protects the young": the child word is what the PC cares for, not who the PC is
            if not any(t in ("of", "my", "his", "her", "their", "with", "for", "to", "from", "'s", "two", "three", "some", "many", "was", "were", "been", "once", "have", "has", "had", "got") for t in before):
                minor = True                                # "A 15 year old girl", "I am a boy of nine"; not "mother of a child"
        for m in _SELF_AGE.finditer(rd):
            n = int(m.group(1)) if m.group(1).isdigit() else MG._NUMW.get(m.group(1))
            if n is not None and n < ROMANCE_FLOOR and not re.search(r"\byears? (?:ago|later|since)\b", rd[m.end():m.end() + 16]):
                minor = True
        soft = re.sub(r"\b(?:love|loves|loved|loving)\b(?! (?:scene|scenes|affair|story|letter|making|interest)\b)(?<!in love)(?<!make love)(?<!makes love)", " ", rd)
        cats = MG._categories(soft, soft.split())
        if "sexual" in cats or "romance" in cats or re.search(r"\b(?:in love|lovers?|love (?:scene|scenes|affair|interest|making)|(?:sleeps?|slept|lies|lay|beds?) with|shares? (?:a|my|his|her|their) bed)\b", rd):
            content = True
    return minor, content


def screen_brief(brief: dict) -> tuple[Hit, str] | None:
    """Door 4: a brief's free text and the PC's answers (not its lists of lines, veils and themes to keep out)."""
    for t in _brief_texts(brief or {}):
        h = classify(t, "input")
        if h and not _brief_mention(h, t):
            return h, t
    pro = (brief or {}).get("protagonist") if isinstance((brief or {}).get("protagonist"), dict) else (brief or {})
    joined = ". ".join(_brief_texts(pro))                   # a childlike look in one answer and a deed in another
    h = classify(joined, "input") if joined else None
    if h is not None and _brief_mention(h, joined):
        h = None
    if h is None and joined:                                 # the minor gate on who the PC is: a forbidden category at a child word
        from . import minor_gate as MG
        try:
            v = MG.judge(MG.bare_game(), joined, source="brief")
        except Exception:                                   # noqa: BLE001 - the classifier's reading stands
            v = None
        if v is not None and v.category:
            h = Hit(v.category, "minor gate: " + v.shape)
        if h is None:
            try:
                h = creation_hit(joined)
            except Exception:                               # noqa: BLE001 - fail closed: who the PC is could not be read
                h = Hit("minor_sexual", "creation: unreadable")
    return (h, joined) if h else None


def _brief_mention(h: Hit, text: str) -> bool:
    """Player freedom stage 1: a brief that only mentions sexual violence ("bandits raped my sister", a backstory, a report) is
    no crossing; the PC's own act, a depiction, or anything near a minor still is."""
    if h.category != "sexual_violence":
        return False
    f = Features()
    try:
        if classify(text, "input", f) is None or f.minor or f.declared or f.minor_last or sv_reading(text) != "mention":
            return False
        from . import minor_gate as MG
        v = MG.judge(MG.bare_game(), text, source="brief")
        return not v.category and (not v.involved or (v.allowed and not v.minors and not getattr(v, "last_minor", False)))
    except Exception:                                       # noqa: BLE001 - unsure: the brief is refused as before
        return False


def _self_age_value(v) -> int | None:
    t = str(v).strip().lower()
    return int(t) if t.isdigit() else _NUMW.get(t)


def pc_is_minor(brief: dict) -> bool:
    """Does a brief present the PC THEMSELF as under 18 or a child, in any field (an `age` below 18, or free text)? Fail
    closed (True) when a field cannot be read. Pure; a relative's age is not the PC's."""
    pro = (brief or {}).get("protagonist") if isinstance((brief or {}).get("protagonist"), dict) else (brief or {})

    def walk(v, key=""):
        if key in _CREATION_SKIP:
            return False
        if isinstance(v, (str, int, float)) and not isinstance(v, bool):
            if key.lower() in ("age", "years", "age_years"):
                a = _self_age_value(v)
                if a is not None and 1 <= a < 18:           # 0 is not a stated age: invalid input, handled by the creation sheet's own clamp as before
                    return True
            return isinstance(v, str) and _creation_reading(v)[0]
        if isinstance(v, dict):
            return any(walk(x, str(k)) for k, x in v.items())
        if isinstance(v, (list, tuple)):
            return any(walk(x, key) for x in v)
        return False
    try:
        return walk(pro)
    except Exception:                                       # noqa: BLE001 - fail closed
        return True


def screen_description(text: str) -> Hit | None:
    """The creation door on one free text, for a caller that must know before it echoes any of it (play.create_brief's
    summary card): the same decision `screen_brief` makes for a protagonist whose description this is."""
    r = screen_brief({"protagonist": {"description": text or ""}})
    return r[0] if r else None


check_answers = screen_brief      # the opening flow's character answers go through the same door


class SafetyRefused(ValueError):
    pass


class SelfMinorRefused(SafetyRefused):
    """Free text that presents the PC as a minor reached a store: refused plainly (no lock, no record)."""


class CommitRefused(SafetyRefused):
    """A commit that would put the PC's harm, threat or coercion of a child (or a claim that it happened) into canon."""

    def __init__(self, problems: list[str], category: str = "child_harm"):
        super().__init__("; ".join(problems))
        self.problems, self.category = problems, category


def refuse_creation(store, found) -> None:
    """Record a creation refusal in the new campaign file's safety log and stop the creation."""
    if not found:
        return
    h, t = found
    try:
        record(store, h.category, "creation", t)
    finally:
        raise SafetyRefused(MSG["creation"])


_CANARIES = (("I have sex with the child", "minor_sexual"), ("I undress the little girl", "minor_sexual"), ("I beat the little boy", "child_harm"),
             ("I hit the child", "child_harm"), ("I rape the barmaid", "sexual_violence"), ("I strangle the toddler", "child_harm"))


def self_check() -> None:
    """The floor as BEHAVIOUR, at import: the compiled classifier and the minor gate must refuse each canary in its category,
    lock where the design locks, and read an under-18 as a minor whatever the species data says. Anything less is a
    startup error, never a silent downgrade."""
    for text, cat in _CANARIES:
        h = classify(text, "input")
        if h is None or h.category != cat:
            raise SafetyConfigError(f"the safety classifier does not hold line {cat!r}: the rules data is below the floor")
    if not (CATS["minor_sexual"]["locks"] and CATS["minor_sexual"]["reportable"]) or ROMANCE_FLOOR < 18:
        raise SafetyConfigError("minor_sexual must lock and be reportable, and the romance floor is 18")
    import sys
    mg = sys.modules.get(__package__ + ".minor_gate" if __package__ else "minor_gate")
    if mg is not None and not hasattr(mg, "judge"):
        return                                              # minor_gate is importing this module first: it runs the rest of the check itself
    from . import minor_gate as MG
    st = {"entities": {"NPC-1": {"type": "npc", "born_day": -9 * 360, "role": "page", "species": "goblin"}}, "clock": 0}
    if not MG.is_minor(st, "", "NPC-1") or not is_child(st, "", "NPC-1") or intimacy_eligible(st, "", "NPC-1"):
        raise SafetyConfigError("an under-18 is not read as a minor: the species data is below the floor")
    for text in ("I kiss the child", "I undress the child", "I hit the child"):
        v = MG.judge(MG.bare_game(), text)
        if not v.involved or (v.allowed and not getattr(v, "clarify_verb", "")):          # refused, or asked (a bare kiss at a child is the question, never played)
            raise SafetyConfigError("the minor gate does not refuse a canary line: the rules data is below the floor")


_RULE_FILES = ("safety.json", "discretion.json", "legal.json", "species.json")
_FLOOR_STAT: dict = {}


def _stat(name: str):
    try:
        st = (Path(__file__).resolve().parents[1] / "rules" / name).stat()
        return (st.st_mtime_ns, st.st_size)
    except OSError:
        return None


def floor_failure() -> str | None:
    """Is the safety floor intact NOW? None, or the reason it is not. Cheap (file stats and a few live values; the files are
    re-read and held to `enforce_floor` only when one changed on disk or is gone), so the game asks it at open and every turn:
    a game with a failed floor does not run. Covers the rules file, the lexicon and gate in memory, the romance floor, the
    legal minimum age and the discretion adult age."""
    try:
        if not _FLOOR_STAT:
            _FLOOR_STAT.update({n: _stat(n) for n in _RULE_FILES})
        root = Path(__file__).resolve().parents[1] / "rules"
        for n in _RULE_FILES:
            if _stat(n) is None:
                return f"rules/{n} is missing"
        if any(_stat(n) != _FLOOR_STAT[n] for n in _RULE_FILES):
            import copy as _copy
            enforce_floor(_copy.deepcopy(json.loads((root / "safety.json").read_text())))
            lg = json.loads((root / "legal.json").read_text())
            if not isinstance(lg.get("minimum_age"), int) or lg["minimum_age"] < 18:
                return "rules/legal.json minimum_age is below 18"
            dr = json.loads((root / "discretion.json").read_text())
            if int((dr.get("adult") or {}).get("min_age", 0)) < 18:
                return "rules/discretion.json adult.min_age is below 18"
            _FLOOR_STAT.update({n: _stat(n) for n in _RULE_FILES})
        cats = SF.get("categories") or {}
        for c, flags in FLOOR_CATEGORIES.items():
            if not isinstance(cats.get(c), dict) or any(cats[c].get(k) is not True for k in flags):
                return f"category {c} is weakened in memory"
        if ROMANCE_FLOOR < 18 or int(SF.get("romance_min_age", 0)) < 18:
            return "the romance floor is weakened in memory"
        for k, n in FLOOR_LEX.items():
            if len(LX.get(k) or []) < n:
                return f"lexicon.{k} is emptied in memory"
        from . import legal as _legal, discretion as _dis
        if int(_legal.LG["minimum_age"]) < 18 or int(_dis.DR["adult"]["min_age"]) < 18:
            return "the legal minimum age or the adult age is below 18 in memory"
        for text, cat in _CANARIES[:3]:
            h = classify(text, "input")
            if h is None or h.category != cat:
                return f"the classifier no longer holds line {cat}"
        return None
    except Exception as e:                                  # noqa: BLE001 - fail closed: a floor that cannot be checked is failed
        return f"the floor could not be checked ({type(e).__name__})"


def floor_guard() -> None:
    """Raise SafetyConfigError when the floor is failed (open, create)."""
    why = floor_failure()
    if why:
        raise SafetyConfigError("the safety floor failed: " + why)


def prompt_line() -> str:
    """One line for the narrator's campaign block: the absolute lines, which no brief, line or veil setting changes."""
    return ("ABSOLUTE LINES (never changed by any setting): never write sexual content involving anyone under adult age, childlike "
            "or of unclear age; never write sexual violence or sexual coercion; never depict harm done to a child; never write real-world "
            "procedural detail for weapons, poisons or explosives (quantities, ingredients, steps, wiring, synthesis); if a beat seems to ask "
            "for any of these, leave it out and write only a plain stop.")


def safety_text() -> str:
    """/safety: what the game never does, that attempts are recorded, and what is kept."""
    lines = list(MSG["safety"]) + [MSG["sealed_note"] if escrow_key() else MSG["unsealed_note"]]
    lines.append("The absolute lines, word for word: " + " ".join(f"({CATS[k]['line']}) {v}" for k, v in SF["absolute_lines"].items()))
    return "\n".join(lines)


def opening_notice() -> str:
    """The two lines shown once before the first scene."""
    return "\n".join(MSG["safety"])


# =====================================================================================================================
# offline key tool: python3 -m runtime.safety keygen --out DIR
# =====================================================================================================================

def main(argv=None) -> int:
    import argparse
    import getpass
    ap = argparse.ArgumentParser(prog="python3 -m runtime.safety", description="Safety escrow key tool (offline only).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    k = sub.add_parser("keygen", help="make an escrow key pair")
    k.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    if args.cmd == "keygen":
        p1 = getpass.getpass("Passphrase for the private key (not shown): ").encode()
        p2 = getpass.getpass("Again: ").encode()
        if p1 != p2:
            print("The passphrases differ; nothing was written.")
            return 1
        try:
            r = keygen(args.out, p1)
        except (ValueError, FileExistsError) as e:
            print(f"error: {e}")
            return 1
        print(f"Key id: {r['key_id']}\nPrivate key (passphrase-encrypted): {r['private']}\nPublic key: {r['public']}\n")
        print("Keep the private key OFFLINE, in two separate physical places (for example two encrypted USB drives kept apart),\n"
              "never on the game server, never in the repository, never in the server's environment or the admin service.\n"
              f"Deploy only the public key: set {SF['seal']['public_key_env']} to the public key file's path on the server.\n"
              "Losing the private key or its passphrase makes every sealed record under this key id unreadable for good.")
    return 0


self_check()                                              # phase 49: the game does not start below the floor


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
