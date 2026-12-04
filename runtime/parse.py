"""Optional sentence structure from spaCy (MIT; `en_core_web_sm` 3.8.0, MIT), adopted 2026-12-03 for the W5 "why" question.

The rules read a line with their own patterns first. Where they find no reason clause, the dependency parse may: a clause
of cause ("..., as I'm angry"), or of purpose ("I lock the door to feel safe", "... so tht I can rest") hanging off the
deed's own verb. A condition ("if", "as long as", "when") is never a reason. Without spaCy installed every function here
returns None and the game reads exactly as before; nothing here is ever recorded, so replay never depends on it.
"""
from __future__ import annotations

import re

_NLP = []                                              # [nlp or None], loaded once

_CAUSE = {"because", "since", "as", "for"}
_COND = {"if", "unless", "when", "whenever", "once", "until", "till", "while", "before", "after", "provided", "long", "soon", "though"}
# a "to" clause that completes the verb itself is no purpose: "tell him to go", "wait for her to finish", "want to rest"
_TAKES_TO = {"tell", "ask", "order", "warn", "beg", "urge", "wait", "want", "need", "expect", "let", "make", "help", "allow", "force",
             "try", "attempt", "plan", "mean", "intend", "hope", "wish", "decide", "start", "begin", "remember", "forget", "refuse",
             "agree", "promise", "offer", "invite", "encourage", "persuade", "convince", "dare", "teach", "pay", "signal", "wave", "nod"}
# "give 3 copper to Unhurn": the parser may read an unknown name as a verb; after these a bare "to X" is the one who receives
_TO_WHOM = {"give", "hand", "pay", "offer", "send", "sell", "lend", "pass", "toss", "throw", "show", "bring", "return", "deliver",
            "tip", "slip", "read", "explain", "say", "whisper", "introduce", "point", "wave", "nod", "bow", "talk", "speak", "write"}


def nlp():
    """spaCy's English pipeline, or None when spaCy or its model is not installed."""
    if not _NLP:
        try:
            import spacy
            _NLP.append(spacy.load("en_core_web_sm", disable=["ner", "lemmatizer"]))
        except Exception:                              # noqa: BLE001 - optional: not installed, or the model is missing
            _NLP.append(None)
    return _NLP[0]


def without_reason(text: str) -> str | None:
    """The deed with its reason or purpose clause set aside, read from the parse; None when there is none, the line is a
    condition, the words are quoted, or spaCy is not installed."""
    p = nlp()
    if p is None or not text or re.search(r'["“”]', text):
        return None
    doc = p(text)
    root = next((t for t in doc if t.dep_ == "ROOT"), None)
    if root is None or root.pos_ not in ("VERB", "AUX"):
        return None
    has_object = any(t.dep_ in ("dobj", "pobj", "prt") and t.i < len(doc) for t in root.subtree if t.i < root.i + 12)
    cuts = []
    for ch in root.children:
        if ch.dep_ not in ("advcl", "xcomp", "prep", "conj", "ccomp"):
            continue
        sub = list(ch.subtree)
        a, b = sub[0].i, sub[-1].i
        first = doc[a].text.lower()
        marks = [m.text.lower() for m in ch.children if m.dep_ == "mark"]
        if (marks and marks[0] in _COND) or (first == "as" and a + 1 < len(doc) and doc[a + 1].text.lower() in _COND):
            return None                                # a condition, not a reason: the line's frame is the reader's to judge
        cause = ch.dep_ == "advcl" and bool(marks) and marks[0] in _CAUSE \
            and not (marks[0] == "as" and a > root.i and not (a > 0 and doc[a - 1].text == ","))   # "as still as I can": a comparison
        if cause and marks[0] == "as" and not any(t.dep_ in ("nsubj", "nsubjpass") and t.text.lower() in ("i", "we") for t in ch.children):
            cause = False                                  # ", as you wish": a stance toward someone else, not the PC's reason
        to_clause = any(t.dep_ == "aux" and t.text.lower() == "to" for t in ch.children)
        if to_clause and (ch.text[:1].isupper() or (b - a == 1 and root.text.lower() in _TO_WHOM)):
            to_clause = False                          # "to Unhurn": a name the parser took for a verb, not a purpose
        purpose = ch.dep_ in ("advcl", "xcomp") and ch.pos_ in ("VERB", "AUX") and (to_clause or "so" in marks) and has_object and root.lemma_.lower() not in _TAKES_TO \
            and root.text.lower() not in _TAKES_TO and a > root.i
        so_that = first == "so" and a > root.i and ch.dep_ in ("advcl", "ccomp", "conj")
        for_i = ch.dep_ in ("prep", "conj", "ccomp") and first == "for" and a + 1 < len(doc) and doc[a + 1].text.lower() in ("i", "we", "it")
        if cause or purpose or so_that or for_i:
            cuts.append((a, b))
    if not cuts:
        return None
    keep = "".join(t.text_with_ws for t in doc if not any(a <= t.i <= b for a, b in cuts))
    keep = re.sub(r"\s+([,.;!?])", r"\1", keep).strip(" ,;")
    return keep if re.match(r"(?i)(?:i|we)\s+[a-z]+\s+\S", keep) else None
