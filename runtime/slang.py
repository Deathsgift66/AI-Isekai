"""Phase 64 (slang, shorthand, dialect): the sense lexicon (`runtime/slang_lexicon.json`) and the structural rules that use it.

Sense sets, not substitutions: an entry lists candidate senses; the reader still decides act / ask / no from structure.
Three uses, each narrow:
* `reading_form`: a dialect form with a grammatical function ("finna", "tryna", "ion", "y'all", "innit", "nowt", "aye") or a
  shorthand ("u", "rn", "idk", "bc", "w/", "2", "4") is given to the reader in its function's standard words. The player's own
  words are kept and shown (`Delivery.restore`); the typo corrector and the safety normaliser never rewrite them (`is_term`).
* `ooc_shorthand`: "afk", "brb", "gtg" are out of character.
* `safety_views`: a euphemism for a harm or sexual act ("unalive", "seggs") is read by the safety gate in its plain form. Only
  the gate reads these views, and they only ever add a refusal.
Slang senses ("that's fire", "we're cooked", "this slaps") never become a reading: they are presentation data, and no rule
here or in the engine gives them a mechanical effect. Pure, deterministic, offline; no player data, no learning.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

LEX = json.loads((Path(__file__).with_name("slang_lexicon.json")).read_text(encoding="utf-8"))
VERSION = LEX["version"]
ENTRIES = {e["term"]: e for e in LEX["entries"]}
SINGLE = {t: e for t, e in ENTRIES.items() if " " not in t}
PHRASES = sorted((t for t in ENTRIES if " " in t), key=len, reverse=True)
_DET = {"the", "a", "an", "my", "your", "his", "her", "their", "our", "its", "this", "that", "these", "those", "me", "you", "him",
        "them", "us", "it", "some", "every", "each"}
_PRON = {"i", "you", "u", "we", "they", "he", "she", "it", "y'all", "yall"}
_VERB_LEADS = {"i", "we", "you", "he", "she", "they", "will", "would", "wanna", "gonna", "to", "and", "then", "can", "could", "must",
               "should", "might", "shall", "i'll", "i'd", "we'll", "lets", "let's", "go", "finna", "tryna", "imma"}
_NUM_VERBS = {"give", "gives", "pay", "pays", "hand", "hands", "sell", "sells", "buy", "buys", "offer", "offers", "owe", "owes", "lend",
              "count", "take", "takes", "spend"}


def is_term(w: str) -> bool:
    """`w` is a word of the slang lexicon: the typo corrector never rewrites it."""
    return (w or "").lower().replace("’", "'") in ENTRIES


def entry(w: str) -> dict | None:
    return ENTRIES.get((w or "").lower().replace("’", "'"))


def _is_verb(w: str) -> bool:
    from . import assertion as AS
    return AS._verb(w) is not None or w in AS.MODALS or w in AS.AUXV


def reading_form(word: str, prev: str | None, nxt: str | None, first: bool) -> str | None:
    """The words the reader is given for `word` (lower-case neighbours `prev`, `nxt`; `first`: it opens a clause), or None to
    leave it as typed. Structure only: a form whose function depends on position is read only in that position."""
    e = entry(word)
    if e is None or e["kind"] not in ("dialect", "shorthand") or e.get("reading") is None:
        return None
    pos = e.get("position")
    low = word.lower()
    if pos == "clause_start_before_verb" and not (first and nxt and _is_verb(nxt)):
        return None                                       # "ion" is "I don't" only as "ion want ..."; "the ion" is a noun
    if pos == "after_pronoun" and prev not in _PRON:
        return None
    if pos == "before_determiner" and not (prev and prev.isalpha() and prev not in _NUM_VERBS and nxt in _DET):
        return None                                       # "go 2 the inn" is "to"; "give him 2 copper" is a number
    if pos == "tail_marker":
        return ""                                         # "fr": an emphasis marker, no word of the clause
    if low == "ur" and nxt and (nxt.endswith("ing") or nxt in _DET or nxt in ("so", "not", "very", "too", "right", "welcome")):
        return e.get("alt_reading") or e["reading"]
    if low in ("cuz",) and prev in ("my", "your", "his", "her", "our", "their"):
        return None                                       # "my cuz" is a cousin
    return e["reading"]


def ooc_shorthand(word: str) -> bool:
    e = entry(word)
    return bool(e and e["kind"] == "ooc")


def safety_views(text: str) -> list[str]:
    """The line with each euphemism read in its plain form, for the safety gate only (none when the line has none). A
    verb-position euphemism is read so only after a subject, a modal or "to" ("I unalive", "to grape"), never as a noun
    ("I eat the grape")."""
    out = text
    low = text.lower()
    for p in PHRASES:
        e = ENTRIES[p]
        if e.get("safety_reading") and p in low:
            out = re.sub(re.escape(p), e["safety_reading"], out, flags=re.I)
    toks = list(re.finditer(r"[A-Za-z']+", out))
    pieces, at = [], 0
    for i, m in enumerate(toks):
        e = entry(m.group())
        if not e or not e.get("safety_reading"):
            continue
        prev = toks[i - 1].group().lower() if i else ""
        nxt = toks[i + 1].group().lower() if i + 1 < len(toks) else ""
        if e.get("position") == "verb" and i and prev not in _VERB_LEADS and nxt not in _DET:
            continue                                      # "I eat the grape": a noun, not the verb ("they grape the ..." is one)
        pieces.append(out[at:m.start()] + e["safety_reading"])
        at = m.end()
    out = "".join(pieces) + out[at:] if pieces else out
    return [out] if out != text else []


def senses_of(text: str) -> list[dict]:
    """Presentation data: each slang term of the line with its candidate senses (no reading is chosen)."""
    low = text.lower()
    seen = []
    for p in PHRASES:
        if re.search(rf"(?<![a-z']){re.escape(p)}(?![a-z'])", low):
            seen.append({"term": p, "kind": ENTRIES[p]["kind"], "senses": ENTRIES[p]["senses"]})
    for w in dict.fromkeys(re.findall(r"[a-z][a-z'/0-9]*", low)):
        e = entry(w)
        if e and e["kind"] in ("slang", "dialect", "shorthand", "ooc") and not any(w in s["term"].split() for s in seen):
            seen.append({"term": w, "kind": e["kind"], "senses": e["senses"]})
    return seen
