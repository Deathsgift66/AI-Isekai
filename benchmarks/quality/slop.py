"""Slop score: how much of the narrator's prose leans on words and phrases that mark machine-written fiction.

A port of slop-score's word and trigram index (sam-paech/slop-score, MIT; lists in slop_data/, see its NOTICE.md) and of
its "not X, but Y" contrast pattern. A proxy for the "AI-written" feel; it never judges a line on its own, and offline it
measures the template narrator, so only live or local-model sessions give a meaningful figure.

The game's own vocabulary is exempt: a word that appears in rules/*.json (the engine writes it: "tankard", "firelight",
"locket") or in a name in the session is the world speaking, not the model reaching for a stock word. That keeps the score
on the model's word choice and stops it ever pressing to rename canon.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

_DATA = Path(__file__).with_name("slop_data")
_RULES = Path(__file__).resolve().parents[2] / "rules"

_BE_NEG = r"(?:is\s+not|are\s+not|was\s+not|were\s+not|isn't|aren't|wasn't|weren't|ain't)"
NOT_BUT = re.compile(                                    # slop-score js/regexes-stage1.js RE_NOT_BUT, ported
    rf"\b(?:{_BE_NEG}|not(?!\s+(?:that|only)\b))\s+(?:(?!\bbut\b|[.?!]).){{1,100}}?[,;:]\s*but\s+"
    r"(?!when\b|while\b|which\b|who\b|whom\b|whose\b|where\b|if\b|that\b|as\b|because\b|although\b|though\b|till\b|until\b|"
    r"unless\b|here\b|there\b|then\b|my\b|we\b|I\b|you\b|it\s+seems\b|it\s+appears\b|it\s+felt\b|it\s+looks?\b|anything\b)",
    re.I)
_QUOTES = str.maketrans({c: "'" for c in "‘’‚‛′ʼ＇`"})
_WORD = re.compile(r"^[a-z]+(?:'[a-z]+)?$")


def _load(name: str) -> frozenset[str]:
    return frozenset(e[0] for e in json.loads((_DATA / name).read_text()))


@lru_cache(maxsize=1)
def lists() -> tuple[frozenset[str], frozenset[str]]:
    return _load("slop_list.json"), _load("slop_list_trigrams.json")


@lru_cache(maxsize=1)
def game_words() -> frozenset[str]:
    """Every word in the rules' strings: the engine's own vocabulary."""
    out: set[str] = set()

    def walk(v):
        if isinstance(v, str):
            out.update(re.findall(r"[a-z']+", v.lower()))
        elif isinstance(v, dict):
            for k, x in v.items():
                walk(k)
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
    for p in sorted(_RULES.glob("*.json")):
        walk(json.loads(p.read_text()))
    return frozenset(out)


def tokens(text: str) -> list[str]:
    """slop-score's wordsOnlyLower + alphaTokens."""
    toks = (t.strip("'") for t in re.findall(r"[a-z']+", text.lower().translate(_QUOTES)))
    return [t for t in toks if t and _WORD.match(t)]


def score(text: str, exempt: frozenset[str] | set[str] = frozenset()) -> dict:
    words, trigrams = lists()
    toks = tokens(text)
    n = len(toks)
    hits: dict[str, int] = {}
    for t in toks:
        if t in words and t not in exempt:
            hits[t] = hits.get(t, 0) + 1
    tri: dict[str, int] = {}
    for i in range(n - 2):
        g = f"{toks[i]} {toks[i + 1]} {toks[i + 2]}"
        if g in trigrams:
            tri[g] = tri.get(g, 0) + 1
    not_but = len(NOT_BUT.findall(text))
    per_k = (lambda k: round(k * 1000 / n, 2)) if n else (lambda k: 0.0)
    return {"words": n, "slop_words_per_1k": per_k(sum(hits.values())), "slop_trigrams_per_1k": per_k(sum(tri.values())),
            "not_but_per_1k": per_k(not_but), "top_words": sorted(hits.items(), key=lambda kv: (-kv[1], kv[0]))[:10],
            "top_trigrams": sorted(tri.items(), key=lambda kv: (-kv[1], kv[0]))[:10]}


def slop(sess: dict) -> dict:
    """The score over every narrator segment of a quality `Session` (benchmarks/quality/session.py)."""
    names = {w for e in (sess.get("entities") or {}).values() if isinstance(e, dict)
             for w in re.findall(r"[a-z']+", str(e.get("name", "")).lower())}
    text = "\n".join(s["text"] for t in sess.get("turns", []) for s in t.get("segments", []) if s.get("text"))
    return score(text, game_words() | names)
