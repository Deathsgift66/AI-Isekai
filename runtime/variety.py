"""Variety: long-window repetition control over committed scenes (docs/systems/05_variety.md).

Every committed scene stores a small fingerprint in its metadata (paragraph openers, closing type, gestures
per speaker, distinctive 4-grams, senses). Before narration, `hints()` reads recent fingerprints and returns a
short avoid list: worn phrases, gestures a present character has overused, the closing type of the last
scenes, an overused opener. Validators flag the same patterns as repairable style findings. Variety only
shapes presentation: it never removes a mandatory fact or changes what a character decides, and a familiar
place is allowed to stay familiar.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import prose as P

VR = json.loads((Path(__file__).resolve().parents[1] / "rules" / "variety.json").read_text())
CLOSING_RE = {k: re.compile(v, re.I) for k, v in VR["closings"].items()}
GESTURE_RE = re.compile(r"\b(" + "|".join(re.escape(g) for g in sorted(VR["gestures"], key=len, reverse=True)) + r")\b", re.I)


@dataclass
class Hints:
    avoid_phrases: list[str] = field(default_factory=list)
    avoid_gestures: dict[str, list[str]] = field(default_factory=dict)   # speaker id -> gestures
    avoid_closing: str | None = None
    avoid_opener: str | None = None

    def to_dict(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v}


def opener(par: str) -> str:
    w = (re.findall(r"[A-Za-z']+", par) or [""])[0].lower()
    if w in ("you", "your"):
        return "you"
    if w in ("the", "a", "an"):
        return "article"
    if w in ("he", "she", "they", "it", "his", "her", "their"):
        return "pronoun"
    if w in ("in", "on", "at", "by", "from", "behind", "across", "outside", "inside", "under"):
        return "preposition"
    if w.endswith("ly"):
        return "adverb"
    return "name" if par[:1].isupper() else "other"


def closing(text: str) -> str | None:
    last = P.sentences(text)[-1] if P.sentences(text) else ""
    for k, rx in CLOSING_RE.items():
        if rx.search(last):
            return k
    return None


def _h(s: str) -> int:
    return int(hashlib.sha256(s.encode()).hexdigest()[:8], 16)


def _distinct(g: str) -> tuple:
    """Rank key for a 4-gram: more and longer content words first, then a stable hash (never the alphabet, ARC-06)."""
    cw = [w for w in g.split() if w not in P.STOP]
    return (-len(cw), -sum(len(w) for w in cw), _h(g))


def ngrams(text: str, n: int = VR["ngram"]) -> list[str]:
    ws = P.words(P.unquoted(text))
    grams = {" ".join(ws[i:i + n]) for i in range(len(ws) - n + 1)}
    return sorted((g for g in grams if sum(1 for w in g.split() if w not in P.STOP) >= 2), key=_distinct)


def _key(s: P.Segment, beat_speakers: dict) -> str:
    return s.speaker or beat_speakers.get(s.beat or "", "") or "narration"


def features(segs: list[P.Segment], text: str, beat_speakers: dict | None = None, exempt_text: str = "",
             place: str | None = None) -> dict:
    """Fingerprint of model-written text in a scene. Runner text (the player's own line) and template text are
    excluded from everything, openers included (ARC-05); grams the contract itself supplied (`exempt_text`: beat
    facts and speech plans) are the code's words, not the narrator's habit (ARC-08). `place` lets hints tell a
    place's own identity from repetition (ARC-07)."""
    model = [s for s in segs if s.source == "model"]
    model_text = " ".join(s.text for s in model)
    paras = [p for p in P.render(model).split("\n\n") if p.strip()]
    gestures: dict[str, list[str]] = {}
    for s in model:
        key = _key(s, beat_speakers or {})
        for m in GESTURE_RE.finditer(P.unquoted(s.text)):
            gestures.setdefault(key, []).append(m.group(1).lower())
    given = set(ngrams(exempt_text)) if exempt_text else set()
    fp = {"openers": [opener(p) for p in paras], "closing": closing(model_text) if model_text else None,
          "gestures": gestures, "ngrams": [g for g in ngrams(model_text) if g not in given][:VR["fp_ngrams_kept"]]}
    if fp["closing"] is None and model_text:
        fp["closing"] = "other"
    if place:
        fp["place"] = place
    return fp


def hints(recent_meta: list[dict], speakers: list[str], signatures=(), *, exempt_text: str = "", place: str | None = None,
          key: str = "") -> Hints:
    """Avoid hints from recent fingerprints. Never flagged as worn: grams the current contract supplies (`exempt_text`,
    which also carries established detail values), a speaker's signature (a list, or a dict speaker -> signature,
    whose gesture is exempt for that speaker), and a place's identity phrases (grams seen only at this place)."""
    fps = [m["fp"] for m in recent_meta if m.get("fp")]
    h = Hints()
    counts: dict[str, int] = {}
    last_seen: dict[str, int] = {}
    places: dict[str, set] = {}
    for i, fp in enumerate(fps[-VR["ngram_scene_window"]:]):
        for g in fp.get("ngrams", []):
            counts[g] = counts.get(g, 0) + 1
            last_seen[g] = i
            places.setdefault(g, set()).add(fp.get("place"))
    sigs = signatures if isinstance(signatures, dict) else {}
    sig_words = {w for sg in (signatures.values() if isinstance(signatures, dict) else signatures) for w in P.words(sg or "")}
    given = set(ngrams(exempt_text)) if exempt_text else set()
    worn = sorted((g for g, c in counts.items() if c >= VR["worn_after_scenes"] and not set(g.split()) & sig_words - P.STOP
                   and g not in given and not (place and places[g] == {place})),
                  key=lambda g: (-counts[g], -last_seen[g], _h(g)))
    h.avoid_phrases = worn[:VR["max_avoid_phrases"]]
    for spk in speakers:
        seen: dict[str, int] = {}
        for fp in fps[-VR["gesture_window"]:]:
            for g in fp.get("gestures", {}).get(spk, []):
                seen[g] = seen.get(g, 0) + 1
        own = set(P.words(sigs.get(spk) or ""))
        over = sorted(g for g, c in seen.items() if c >= VR["gesture_cap"] and not set(g.split()) <= own)
        if over:
            h.avoid_gestures[spk] = over
    last = [fp.get("closing") for fp in fps[-VR["closing_window"]:]]
    if len(last) == VR["closing_window"] and last[0] and last[0] != "other" and all(x == last[0] for x in last):
        h.avoid_closing = last[0]
    ops = [o for fp in fps[-5:] for o in fp.get("openers", [])]
    if ops:
        top = max(set(ops), key=lambda o: (ops.count(o), o))
        if ops.count(top) / len(ops) > VR["opener_share"]:
            h.avoid_opener = top
    return h


def end_on(recent_meta: list[dict], key: str, *, acts=(), speech_stop: bool = False, exclude=()) -> tuple[str, str]:
    """(kind, request) for how this scene should end: the ending kind least used in recent closings, ties broken by
    a stable hash of `key`, so endings rotate by code instead of a prose rule (PRS-09). Never 'someone waits'.
    'last_words' (LIT-07: the scene ends on the speaker's line) is offered only when the stop beat is spoken
    (`speech_stop`), and the turn's speech `acts` that suit it (a refusal, a farewell, comfort received) weigh it up."""
    used = [m["fp"].get("closing") for m in recent_meta if m.get("fp")][-VR["end_on_window"]:]
    opts = {k: v for k, v in VR["end_on"].items() if not k.startswith("_") and (v.get("needs") != "speech_stop" or speech_stop)}
    opts = {k: v for k, v in opts.items() if k not in exclude} or opts       # phase 50: kinds set aside (a run of one ending type)

    def rank(k):
        use = sum(used.count(x) for x in opts[k]["counts"])
        return (use - (opts[k].get("act_weight", 0) if set(acts) & set(opts[k].get("acts", ())) else 0), _h(f"{key}:{k}"))
    kind = min(opts, key=rank)
    return kind, opts[kind]["ask"]


def check(segs: list[P.Segment], h: Hints | None, beat_speakers: dict | None = None) -> list[P.Finding]:
    if h is None:
        return []
    out = []
    for i, s in enumerate(segs):
        if s.source != "model":
            continue
        low = " ".join(P.words(P.unquoted(s.text)))
        for ph in h.avoid_phrases:
            if ph in low:
                out.append(P.Finding("worn_phrase", "repair", i, ph))
        key = _key(s, beat_speakers or {})
        for g in h.avoid_gestures.get(key, []):
            if re.search(rf"\b{re.escape(g)}\b", s.text, re.I):
                out.append(P.Finding("worn_gesture", "repair", i, g))
    model_text = " ".join(s.text for s in segs if s.source == "model")
    if h.avoid_closing and model_text and closing(model_text) == h.avoid_closing:
        stop = next((i for i in reversed(range(len(segs))) if segs[i].kind == "stop" and segs[i].source == "model"), None)
        out.append(P.Finding("same_closing", "repair", stop, h.avoid_closing))   # a style note: shipped, counted, never a call
    return out


class Template(str):
    """A template string that fills its own phrases: {wx_under}, {wx_is} from `weather` and {part_at} from `part`, so
    "in the morning clear" and "under a fog night sky" never reach the player whatever the weather state is."""

    def format(self, *a, **kw):
        ph = VR.get("phrases", {})
        w, part = kw.get("weather"), kw.get("part")
        if w is not None:
            kw.setdefault("wx_under", ph.get("under", {}).get(w, f"in {w}"))
            kw.setdefault("wx_is", ph.get("is", {}).get(w, str(w)))
        if part is not None:
            kw.setdefault("part_at", ph.get("part_at", {}).get(part, f"in the {part}"))
        return str.format(self, *a, **kw)


def pick(options: list[str], key: str, recent_plains: list[str]) -> str:
    """Deterministic choice among template variants, skipping variants used in recent scenes when possible."""
    start = int(hashlib.sha256(key.encode()).hexdigest()[:8], 16) % len(options)
    order = options[start:] + options[:start]
    for o in order:
        stem = o.split("{")[0].strip() or o
        if not any(stem and stem in r for r in recent_plains):
            return Template(o)
    return Template(order[0])
