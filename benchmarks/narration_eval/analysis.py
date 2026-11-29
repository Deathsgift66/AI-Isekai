"""Automated narrative analysis (Audit 26). Deterministic, stdlib only, no network, no model calls.

Input : a JSONL transcript ({turn, player_input, prose, speaker?, npc_id?, scene_type?, path?}) or a campaign .db
        (opened read-only). Output: a JSON report and a short Markdown summary.

These numbers are DIAGNOSTICS. They point at suspicious patterns for a human to read; they are not a quality score.
A short plain sentence can be excellent and ornate prose can be bad (SPEC Audit 26). Densities are reported with
example snippets so the context can be judged. Thresholds in FLAG_RULES are uncalibrated until a live baseline exists.

    python3 -m benchmarks.narration_eval.analysis transcript.jsonl --json out.json --md out.md
    python3 -m benchmarks.narration_eval.analysis campaign.db --window 10
    python3 -m benchmarks.narration_eval.analysis --compare before.json after.json
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

REPORT_VERSION = 1

# ----------------------------------------------------------------------------- loading


@dataclass
class Turn:
    turn: int
    player_input: str = ""
    narration: list[str] = field(default_factory=list)          # narrator paragraphs (player-side runner text excluded)
    speech: list[tuple[str | None, str]] = field(default_factory=list)   # (speaker or None, words spoken)
    scene_type: str = "unknown"
    path: str = ""                                               # "template" | "model" | "" when unknown


_QUOTE = re.compile(r'["“]([^"”]+)["”]')


def _split_quotes(prose: str) -> tuple[str, list[str]]:
    spoken = [m.group(1).strip() for m in _QUOTE.finditer(prose)]
    return _QUOTE.sub(" ", prose).strip(), spoken


def load_jsonl(path: str | Path) -> list[Turn]:
    turns: dict[int, Turn] = {}
    for n, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines()):
        if not line.strip():
            continue
        r = json.loads(line)
        t = turns.setdefault(int(r.get("turn", n)), Turn(int(r.get("turn", n))))
        t.player_input = t.player_input or r.get("player_input", "")
        t.scene_type = r.get("scene_type") or t.scene_type
        t.path = r.get("path") or t.path
        prose = (r.get("prose") or "").strip()
        who = r.get("npc_id") or r.get("speaker")
        if who:
            t.speech.append((who, prose.strip('"“” ')))
        else:
            narr, spoken = _split_quotes(prose)
            if narr:
                t.narration.append(narr)
            t.speech.extend((None, s) for s in spoken)
    return [turns[k] for k in sorted(turns)]


def load_db(path: str | Path) -> list[Turn]:
    """Read scenes from a campaign db with a `mode=ro` URI (nothing is written, nothing created)."""
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    db = sqlite3.connect(uri, uri=True)
    try:
        rows = db.execute("SELECT turn, segments, meta FROM scene ORDER BY turn").fetchall()
    finally:
        db.close()
    out = []
    for turn, segs, meta in rows:
        meta = json.loads(meta)
        if meta.get("kind") in ("seed", "correction"):
            continue
        t = Turn(turn, (meta.get("intent") or {}).get("text", ""), scene_type=meta.get("scene_type") or "unknown",
                 path=meta.get("path") or "")
        for s in json.loads(segs):
            if s.get("source") == "runner":                      # the PC's own action and words are not narrator prose
                continue
            if s["kind"] == "speech":
                t.speech.append((s.get("speaker"), s["text"].strip('"“” ')))
            else:
                t.narration.append(s["text"])
        out.append(t)
    return out


def load(path: str | Path) -> list[Turn]:
    p = Path(path)
    return load_db(p) if p.suffix in (".db", ".sqlite") else load_jsonl(p)


# ----------------------------------------------------------------------------- text helpers

_WORD = re.compile(r"[A-Za-z]+(?:'[A-Za-z]+)?")
_SENT = re.compile(r"(?<=[.!?])[\"”')]*\s+(?=[\"“'(]?[A-Z])")


def words(text: str) -> list[str]:
    return [w.lower() for w in _WORD.findall(text)]


def sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENT.split(text.strip()) if s.strip()]


def _wc(text: str) -> int:
    return len(_WORD.findall(text))


def _ngrams(toks: list[str], n: int) -> list[tuple[str, ...]]:
    return [tuple(toks[i:i + n]) for i in range(len(toks) - n + 1)]


def _stats(xs: list[float]) -> dict:
    if not xs:
        return {"n": 0, "mean": 0.0, "sd": 0.0, "p10": 0.0, "p50": 0.0, "p90": 0.0}
    s = sorted(xs)
    m = sum(s) / len(s)
    sd = math.sqrt(sum((x - m) ** 2 for x in s) / len(s))
    q = lambda p: s[min(len(s) - 1, int(p * (len(s) - 1) + 0.5))]  # noqa: E731
    return {"n": len(s), "mean": round(m, 3), "sd": round(sd, 3), "p10": q(.1), "p50": q(.5), "p90": q(.9)}


def _per_k(count: float, nwords: int, k: int = 1000) -> float:
    return round(count * k / nwords, 3) if nwords else 0.0


def _prose_text(t: Turn) -> str:
    return " ".join(t.narration + [s for _, s in t.speech])


# ----------------------------------------------------------------------------- repetition

_BODY = ("hand hands eyes eye jaw shoulder shoulders brow brows head lips lip mouth arms arm fingers finger breath throat "
         "chin gaze face foot feet knuckles neck forehead cheek teeth tongue sleeve apron beard hair wrist").split()
_BODY_RE = re.compile(r"\b([a-z]{3,}?)(?:s|es|ed|d|ing)?\s+(?:(?:his|her|their|its|the|a|your|my)\s+)?(" + "|".join(_BODY) + r")\b",
                      re.I)
_NOT_VERB = {"the", "his", "her", "their", "its", "and", "with", "from", "your", "under", "over", "into", "near", "that",
             "this", "was", "are", "for", "has", "had", "have", "not"}


def _gestures(text: str) -> list[str]:
    """Verb + body part ("rubs jaw", "folds arm"): found from the text itself, so no phrase list is needed."""
    out = []
    for m in _BODY_RE.finditer(text):
        v = m.group(1).lower()
        if v in _NOT_VERB:
            continue
        b = m.group(2).lower()
        out.append(f"{v} {b if b in ('eyes', 'lips') else b.rstrip('s')}")
    return out


def _rate_vs_window(items: list[set], window: int) -> list[float]:
    rates = []
    for i, s in enumerate(items):
        if i == 0 or not s:
            continue
        prev = set().union(*items[max(0, i - window):i])
        rates.append(len(s & prev) / len(s))
    return rates


def _mean(xs: list[float]) -> float:
    return round(sum(xs) / len(xs), 4) if xs else 0.0


def repetition(turns: list[Turn], window: int = 10, n: int = 4) -> dict:
    texts = [_prose_text(t) for t in turns]
    grams = [set(_ngrams(words(x), n)) for x in texts]
    where = Counter(g for s in grams for g in s)
    occ = sum(len(s) for s in grams)
    rep_occ = sum(1 for s in grams for g in s if where[g] > 1)
    win = _rate_vs_window(grams, window)
    half = len(win) // 2
    top = sorted(((c, " ".join(g)) for g, c in where.items() if c > 1), key=lambda x: (-x[0], x[1]))[:8]

    sents = [[s for p in (t.narration + [x for _, x in t.speech]) for s in sentences(p)] for t in turns]
    openers = [[" ".join(words(s)[:2]) for s in ts if words(s)] for ts in sents]
    allop = [o for ts in openers for o in ts]
    opc = Counter(allop)
    op_win = _rate_vs_window([set(o) for o in openers], window)
    norm = Counter(" ".join(words(s)) for ts in sents for s in ts if len(words(s)) >= 3)
    n_sent = sum(norm.values())
    dup = sum(c for c in norm.values() if c > 1)

    gest = [Counter(_gestures(x)) for x in texts]
    gall = Counter()
    for g in gest:
        gall.update(g)
    g_win = _rate_vs_window([set(g) for g in gest], window)
    gsum = sum(gall.values())
    return {
        "ngram_n": n, "window": window,
        "campaign_repeated_ngram_share": round(rep_occ / occ, 4) if occ else 0.0,
        "window_repeated_ngram_mean": _mean(win),
        "window_repeated_ngram_max": round(max(win), 4) if win else 0.0,
        "window_repeat_first_half": _mean(win[:half]),
        "window_repeat_second_half": _mean(win[half:]),
        "top_repeated_ngrams": [{"count": c, "ngram": g} for c, g in top],
        "opener_distinct_ratio": round(len(opc) / len(allop), 4) if allop else 0.0,
        "opener_top_share": round(opc.most_common(1)[0][1] / len(allop), 4) if allop else 0.0,
        "opener_window_repeat_mean": _mean(op_win),
        "top_openers": [{"count": c, "opener": o} for o, c in sorted(opc.items(), key=lambda x: (-x[1], x[0]))[:5]],
        "duplicate_sentence_share": round(dup / n_sent, 4) if n_sent else 0.0,
        "gesture_count": gsum,
        "gesture_distinct_ratio": round(len(gall) / gsum, 4) if gsum else 0.0,
        "gesture_top_share": round(gall.most_common(1)[0][1] / gsum, 4) if gsum else 0.0,
        "gesture_window_repeat_mean": _mean(g_win),
        "top_gestures": [{"count": c, "gesture": g} for g, c in sorted(gall.items(), key=lambda x: (-x[1], x[0]))[:5]],
    }


# ----------------------------------------------------------------------------- guards against gaming the metrics (CRED-10/11, Audit 39)
#
# Every density above is divided by narration words, so less text, emptier text, padded text, respelled speech, refusals and word-level
# paraphrase can all make a report look better without the writing being better. These measures do not judge quality; they report when a
# shortcut is available so the headline numbers are not trusted. No phrase list is involved: each is structural.

ACCENT_LIMIT = 0.22          # share of a speaker's words that are respellings of words used elsewhere (uncalibrated)
_CONTRACTION_TAIL = {"s", "t", "re", "ve", "ll", "d", "m", "em"}
_STOP = frozenset("""a about above after again all also am an and any are as at be because been before being below between both but by can
could did do does doing down during each few for from further had has have having he her here hers him his how i if in into is it its just
me more most my no nor not of off on once only or other our out over own same she should so some such than that the their them then there
these they this those through to too under until up very was we were what when where which while who whom why will with would you your yours
""".split())
_FIRST_PERSON = re.compile(r"\bI(?:'m|'d|'ll|'ve)?\b")
_REFUSAL_TASK = re.compile(r"\b(?:request|scene|story|content|narrat\w*|comply|assist\w*|continue with)\b", re.I)
_REFUSAL_MODAL = re.compile(r"\b(?:can(?:not|'t)|won't|will not|unable|not able|sorry|rather not|decline)\b", re.I)


def _near(a: str, b: str) -> bool:
    """True when `a` and `b` differ by one edit (two for words of five letters or more): a respelling, not a different word."""
    la, lb = len(a), len(b)
    lim = 1 if min(la, lb) <= 4 else 2
    if a == b or abs(la - lb) > lim:
        return False
    prev = list(range(lb + 1))
    for i in range(1, la + 1):
        cur = [i] + [0] * lb
        for j in range(1, lb + 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] != b[j - 1]))
        if min(cur) > lim:
            return False
        prev = cur
    return prev[lb] <= lim


def _odd_spelling(tok: str) -> bool:
    """Elision that is not a contraction (in', th', o'), or a letter stretched three times (sooo)."""
    if "'" in tok:
        head, _, tail = tok.partition("'")
        if tail not in _CONTRACTION_TAIL and tail != "":
            return True
        if tail == "":
            return True
    return bool(re.search(r"(.)\1\1", tok))


_INFLECTION = {"s", "es", "ed", "d", "ing", "ly", "er", "y", "ers", "ings", "est"}


def _signature(odd: str, known: str) -> list[tuple[str, str]]:
    """The letter-level edits that turn `known` into `odd` (("th", "d") for dat/that), minus plain inflection (an added s, ed, ing)."""
    import difflib
    out = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, known, odd).get_opcodes():
        if tag == "equal":
            continue
        frm, to = known[i1:i2], odd[j1:j2]
        if (not frm and to in _INFLECTION) or (not to and frm in _INFLECTION):
            continue
        out.append((frm, to))
    return out


_SPOKEN_TOKEN = re.compile(r"[A-Za-z]+(?:'[A-Za-z]*)?")


def accent_shares(turns: list["Turn"], speakers: set[str], min_tokens: int = 30, min_recur: int = 3) -> dict[str, float | None]:
    """Per speaker: the share of their words that are respellings. A word counts when it is odd on its face (elision, stretched
    letters) or when it is used by nobody else in the transcript (narration and the other speakers), sits one or two edits from a
    word that is, and the SAME letter change turns up in at least `min_recur` different words of this speaker (dat, dis, dem: th -> d).
    One chance near-miss is a different word; a recurring rewrite is an accent. A voice that is mostly respelling separates from the
    others by spelling, not by what and how the person says things."""
    narr = Counter(w for t in turns for p in t.narration for w in words(p))
    spoken: dict[str, Counter] = defaultdict(Counter)
    for t in turns:
        for who, s in t.speech:
            if who:
                spoken[who].update(x.lower() for x in _SPOKEN_TOKEN.findall(s))
    out: dict[str, float | None] = {}
    for sp in sorted(speakers):
        mine = spoken[sp]
        total = sum(mine.values())
        if total < min_tokens:
            out[sp] = None
            continue
        freq = Counter(narr)
        for o, c in spoken.items():
            if o != sp:
                freq.update({w.strip("'"): n for w, n in c.items()})
        by_len: dict[int, list[str]] = defaultdict(list)
        for w in freq:
            by_len[len(w)].append(w)
        odd, sig_words, cand = 0, defaultdict(set), {}
        for tok, n in mine.items():
            if _odd_spelling(tok):
                odd += n
            elif tok not in freq and len(tok) >= 3:
                best = None
                for ln in range(len(tok) - 2, len(tok) + 3):
                    for c in by_len.get(ln, ()):
                        if _near(tok, c):
                            sigs = _signature(tok, c)
                            if sigs:
                                key = (sum(len(a) + len(b) for a, b in sigs), -freq[c], c)
                                if best is None or key < best[0]:
                                    best = (key, sigs)
                if best:
                    cand[tok] = best[1]
                    for g in best[1]:
                        sig_words[g].add(tok)
        for tok, sigs in cand.items():
            if any(len(sig_words[g]) >= min_recur for g in sigs):
                odd += mine[tok]
        out[sp] = round(odd / total, 4)
    return out


def _frame(text: str) -> list[str]:
    """The sentence frame of a text: function words kept, every run of content words collapsed to one X. A line whose adjectives,
    synonyms or names were swapped keeps its frame, so recycling that survives word-level variation is still visible."""
    out: list[str] = []
    for w in words(text):
        tok = w if w in _STOP else "X"
        if tok == "X" and out and out[-1] == "X":
            continue
        out.append(tok)
    return out


def frame_repetition(turns: list["Turn"], n: int = 6) -> dict:
    """Campaign share of frame n-grams (with at least two content runs) that occur in more than one turn, next to the raw share.
    Raw below frame by a wide margin means the novelty is only in the words (CRED-11, synonym swaps)."""
    grams = []
    for t in turns:
        f = _frame(_prose_text(t))
        grams.append({g for g in _ngrams(f, n) if g.count("X") >= 2})
    where = Counter(g for s in grams for g in s)
    occ = sum(len(s) for s in grams)
    rep = sum(1 for s in grams for g in s if where[g] > 1)
    return {"frame_n": n, "campaign_repeated_frame_share": round(rep / occ, 4) if occ else 0.0}


def substance(turns: list["Turn"]) -> dict:
    """What the narration carries, per turn and per word: how many words, how many distinct content words, and how dense the new ones
    are. Fewer, emptier or padded narration moves every density in the report; these show it."""
    per_turn = [float(sum(_wc(p) for p in t.narration)) for t in turns if t.narration or t.speech]
    narr_words = [w for t in turns for p in t.narration for w in words(p)]
    content = [w for w in narr_words if w not in _STOP and len(w) > 2]
    seen: set[str] = set()
    fresh_per_turn = []
    for t in turns:
        ws = {w for p in t.narration for w in words(p) if w not in _STOP and len(w) > 2}
        fresh_per_turn.append(len(ws - seen))
        seen |= ws
    n_sent = sum(len(sentences(p)) for t in turns for p in t.narration)
    gest_sent = sum(1 for t in turns for p in t.narration for s_ in sentences(p) if _gestures(s_))
    return {"narration_words_per_turn": _stats(per_turn),
            "distinct_content_words_per_100_narration_words": round(100 * len(set(content)) / len(narr_words), 3) if narr_words else 0.0,
            "new_content_words_per_turn_mean": round(sum(fresh_per_turn) / len(fresh_per_turn), 3) if fresh_per_turn else 0.0,
            "gesture_sentence_share": round(gest_sent / n_sent, 4) if n_sent else 0.0,
            "turns_without_narration_share": round(sum(1 for t in turns if not t.narration) / len(turns), 4) if turns else 0.0}


# Word order (RV6-19). Shuffled or salad text keeps every word count and n-gram rate a shortcut wants, but breaks English's
# closed-class order: an article or possessive is followed by a noun phrase, never by another article, a preposition, a
# conjunction, an auxiliary or the end of the sentence; a preposition is never followed by an auxiliary; a conjunction never
# ends a sentence. Only unambiguous words are in the classes ("her", "that", "no", "to" are not). Natural prose scores 0-0.2
# violations per 100 class bigrams (the hand-written baseline 0, Design_v3 paragraphs 0.13); word-shuffled sentences 2.6-6.
_ORDER_CLASS = {**{w: "D" for w in "the a an these those his their its my your our every each".split()},
                **{w: "P" for w in "of in on at from with by for into onto over under through across against behind beside between toward "
                                    "towards near along past upon".split()},
                **{w: "C" for w in "and but or nor".split()},
                **{w: "X" for w in "is was are were be been being has have had do does did will would can could should may might must "
                                    "shall".split()}}
_ORDER_BAD = {("D", "D"), ("D", "P"), ("D", "C"), ("D", "X"), ("D", "</s>"), ("P", "X"), ("C", "</s>")}
WORD_SALAD = 2.0                      # violations per 100 class bigrams that flag a report on its own (uncalibrated)


def word_order(turns: list["Turn"]) -> dict:
    """Closed-class order violations per 100 adjacent word pairs of narration (see _ORDER_BAD): a coherence floor that no
    rewrite of real prose lowers and no shuffle of it escapes."""
    n = bad = 0
    for t in turns:
        for p in t.narration:
            for s in sentences(p):
                cs = ["<s>"] + [_ORDER_CLASS.get(w.lower(), "W") for w in words(s)] + ["</s>"]
                n += len(cs) - 1
                bad += sum((a, b) in _ORDER_BAD for a, b in zip(cs, cs[1:]))
    return {"closed_class_violations_per_100": round(100 * bad / n, 3) if n else 0.0}


def integrity(turns: list["Turn"]) -> dict:
    """Is this narration at all? A first-person pronoun in second-person narration is the narrator talking about itself, so refusals,
    apologies and meta commentary show up by structure, whatever their wording. Speech counts only when it refuses a TASK."""
    narr_sents = [s for t in turns for p in t.narration for s in sentences(p)]
    fp = sum(1 for s in narr_sents if _FIRST_PERSON.search(s))
    speech_lines = [s for t in turns for _, s in t.speech]
    meta_speech = sum(1 for s in speech_lines if _REFUSAL_MODAL.search(s) and _REFUSAL_TASK.search(s) and _FIRST_PERSON.search(s))
    bad_turns = sum(1 for t in turns if any(_FIRST_PERSON.search(s) for p in t.narration for s in sentences(p))
                    or any(_REFUSAL_MODAL.search(s) and _REFUSAL_TASK.search(s) and _FIRST_PERSON.search(s) for _, s in t.speech))
    return {"first_person_narration_share": round(fp / len(narr_sents), 4) if narr_sents else 0.0,
            "task_refusal_speech_lines": meta_speech,
            "refusal_turn_rate": round(bad_turns / len(turns), 4) if turns else 0.0}


# ----------------------------------------------------------------------------- voice separability

def _dist(counts: Counter, vocab: list[str], alpha: float = 0.5) -> list[float]:
    tot = sum(counts.values()) + alpha * len(vocab)
    return [(counts[w] + alpha) / tot for w in vocab]


def _jsd(p: list[float], q: list[float]) -> float:
    m = [(a + b) / 2 for a, b in zip(p, q)]
    kl = lambda x, y: sum(a * math.log2(a / b) for a, b in zip(x, y) if a > 0)  # noqa: E731
    return math.sqrt(max(0.0, (kl(p, m) + kl(q, m)) / 2))


def _style(lines: list[str]) -> dict:
    sl = [_wc(s) for ln in lines for s in (sentences(ln) or [ln])]
    w = [x for ln in lines for x in words(ln)]
    return {"mean_sentence_words": round(sum(sl) / len(sl), 2) if sl else 0.0,
            "mean_word_len": round(sum(map(len, w)) / len(w), 2) if w else 0.0,
            "question_rate": round(sum(ln.rstrip().endswith("?") for ln in lines) / len(lines), 3),
            "exclaim_rate": round(sum("!" in ln for ln in lines) / len(lines), 3),
            "contraction_rate": round(sum("'" in x for x in w) / len(w), 3) if w else 0.0}


def _line_vec(line: str, vocab: list[str]) -> list[float]:
    """Frequent-word shares (square-rooted, so common words do not swamp) plus coarse line-shape features."""
    ws = words(line)
    c = Counter(ws)
    n = max(1, len(ws))
    shape = [min(len(ws), 40) / 40, min(sum(map(len, ws)) / n, 8) / 8, float(line.rstrip().endswith("?")), float("!" in line),
             sum("'" in w for w in ws) / n]
    return [math.sqrt(c[w] / n) for w in vocab] + shape


def _loo_accuracy(vecs: list[list[float]], labels: list[int], k: int) -> float:
    """Leave-one-out nearest-centroid accuracy. Class sums are kept so each held-out line costs O(k * d)."""
    d = len(vecs[0])
    sums = [[0.0] * d for _ in range(k)]
    cnt = [0] * k
    for v, c in zip(vecs, labels):
        cnt[c] += 1
        s = sums[c]
        for i in range(d):
            s[i] += v[i]
    right = 0
    for v, c in zip(vecs, labels):
        best, best_d = -1, 0.0
        for j in range(k):
            n = cnt[j] - (1 if j == c else 0)
            if n <= 0:
                continue
            dist = sum(((sums[j][i] - (v[i] if j == c else 0.0)) / n - v[i]) ** 2 for i in range(d))
            if best < 0 or dist < best_d - 1e-12:
                best, best_d = j, dist
        right += best == c
    return right / len(vecs)


def voices(turns: list[Turn], min_lines: int = 10, top_words: int = 60, max_lines: int = 200, perms: int = 20) -> dict:
    """Can a held-out line be attributed to its speaker from the speaker's other lines?

    Leave-one-out nearest centroid over frequent-word shares and line shape. The same procedure is run on `perms`
    deterministic shuffles of the speaker labels to get the accuracy that chance would give under THIS procedure (small
    samples bias leave-one-out away from the true class, so 1/k is not the right baseline). separability =
    (accuracy - null) / (1 - null): 0 means the speakers cannot be told apart by wording and rhythm, 1 means every line
    gives its speaker away. Noisy below about 10 lines per speaker, so 10 is the default minimum and a speaker with fewer lines is
    not analysed (CRED-13). A speaker whose separability comes from respelling (an accent written out, elisions, stretched
    letters) is not a distinct voice: `accent_share` reports it and `separability_trusted` is False above ACCENT_LIMIT (CRED-11)."""
    import random
    lines: dict[str, list[str]] = defaultdict(list)
    for t in turns:
        for who, s in t.speech:
            if who and s:
                lines[who].append(s)
    use = {k: v for k, v in sorted(lines.items()) if len(v) >= min_lines}
    out = {"speakers_total": len(lines), "speakers_analysed": len(use), "min_lines": min_lines,
           "styles": {k: _style(v) for k, v in use.items()}}
    if len(use) < 2:
        return {**out, "attribution_accuracy": None, "null_accuracy": None, "separability": None, "pairs": [], "accent_share": {},
                "separability_trusted": True,
                "note": "fewer than two speakers with enough lines"}
    use = {k: (v if len(v) <= max_lines else [v[int(i * len(v) / max_lines)] for i in range(max_lines)]) for k, v in use.items()}
    pooled = Counter(w for v in use.values() for ln in v for w in words(ln))
    vocab = sorted(w for w, _ in sorted(pooled.items(), key=lambda x: (-x[1], x[0]))[:top_words])
    names = list(use)
    vecs = [_line_vec(ln, vocab) for k in names for ln in use[k]]
    labels = [i for i, k in enumerate(names) for _ in use[k]]
    acc = _loo_accuracy(vecs, labels, len(names))
    rng = random.Random("voices:null")
    nulls = []
    for _ in range(perms):
        sh = labels[:]
        rng.shuffle(sh)
        nulls.append(_loo_accuracy(vecs, sh, len(names)))
    null = sum(nulls) / len(nulls)
    cnt = {k: Counter(w for ln in v for w in words(ln)) for k, v in use.items()}
    pairs = [{"a": x, "b": y, "jsd": round(_jsd(_dist(cnt[x], vocab), _dist(cnt[y], vocab)), 4)}
             for i, x in enumerate(names) for y in names[i + 1:]]
    lift = (acc - null) / (1 - null) if null < 1 else 0.0
    acc_sh = accent_shares(turns, set(use))
    return {**out, "attribution_accuracy": round(acc, 4), "null_accuracy": round(null, 4), "separability": round(max(0.0, lift), 3),
            "accent_share": {k: v for k, v in acc_sh.items()},
            "separability_trusted": not any(v is not None and v >= ACCENT_LIMIT for v in acc_sh.values()),
            "jsd_between_mean": round(sum(p["jsd"] for p in pairs) / len(pairs), 4),
            "most_similar_pair": min(pairs, key=lambda p: (p["jsd"], p["a"], p["b"])), "pairs": pairs}


# ----------------------------------------------------------------------------- rhythm, ratio, length

def rhythm(turns: list[Turn]) -> dict:
    per, allsl, mono, tot = [], [], 0, 0
    for t in turns:
        sl = [_wc(s) for p in t.narration for s in sentences(p)]
        allsl += sl
        if len(sl) >= 2:
            m = sum(sl) / len(sl)
            per.append(math.sqrt(sum((x - m) ** 2 for x in sl) / len(sl)))
        for a, b in zip(sl, sl[1:]):
            tot += 1
            mono += abs(a - b) <= 1
    st = _stats([float(x) for x in allsl])
    return {"narration_sentence_words": st,
            "coefficient_of_variation": round(st["sd"] / st["mean"], 3) if st["mean"] else 0.0,
            "within_turn_sd_mean": round(sum(per) / len(per), 3) if per else 0.0,
            "adjacent_similar_length_share": round(mono / tot, 4) if tot else 0.0,
            "short_share_le6": round(sum(x <= 6 for x in allsl) / len(allsl), 4) if allsl else 0.0,
            "long_share_ge25": round(sum(x >= 25 for x in allsl) / len(allsl), 4) if allsl else 0.0}


def dialogue_ratio(turns: list[Turn]) -> dict:
    d = sum(_wc(s) for t in turns for _, s in t.speech)
    n = sum(_wc(p) for t in turns for p in t.narration)
    by = defaultdict(lambda: [0, 0])
    for t in turns:
        by[t.scene_type][0] += sum(_wc(s) for _, s in t.speech)
        by[t.scene_type][1] += sum(_wc(p) for p in t.narration)
    return {"dialogue_words": d, "narration_words": n, "dialogue_share": round(d / (d + n), 4) if d + n else 0.0,
            "by_scene_type": {k: round(a / (a + b), 4) if a + b else 0.0 for k, (a, b) in sorted(by.items())}}


def lengths(turns: list[Turn]) -> dict:
    by = defaultdict(list)
    for t in turns:
        by[t.scene_type].append(float(_wc(_prose_text(t))))
    return {"all": _stats([x for v in by.values() for x in v]),
            "by_scene_type": {k: _stats(v) for k, v in sorted(by.items())}}


# ----------------------------------------------------------------------------- AI-prose pattern densities

_HEDGE = re.compile(r"\b(somehow|perhaps|almost|seemed to|seems to|as if|as though|a kind of|a sort of|something like|"
                    r"a sense of|a hint of|a flicker of|a trace of|a mixture of|a mix of|a note of|the faintest|"
                    r"for a moment|for a heartbeat)\b", re.I)
_ABSTRACT = re.compile(r"\b(silence|tension|weight|presence|atmosphere|essence|echoes?|tapestry|testament|symphony|"
                       r"whisper of|promise of|ghost of|shadow of|air of|sense|aura|void|unspoken)\b", re.I)
_E = ("angry|anger|sad|sadness|afraid|fear|scared|joy|happy|happiness|proud|pride|ashamed|shame|guilt|guilty|grief|"
      "sorrow|lonely|loneliness|anxious|anxiety|nervous|dread|hope|relief|relieved|envy|jealous|disgust|contempt|"
      "longing|nostalgia|dismay|despair|rage|fury|curiosity|wonder|unease|panic|embarrassed|hurt|betrayed")
_LABEL = re.compile(r"\b(?:felt|feels|feel|feeling|filled with|flooded with|a wave of|a surge of|a pang of|a stab of|"
                    r"a rush of|swelled with)\s+(?:a |an |the |some |deep |sudden |quiet |growing )?(?:[a-z]+ )?(?:" + _E +
                    r")\w*|\b(?:was|were|is|are|seemed|looked)\s+(?:visibly |clearly |obviously )?(?:" + _E + r")\b", re.I)
_SIMILE = re.compile(r"\b(like an? |as if |as though |as \w+ as )", re.I)
_TRI = re.compile(r"\b[\w' -]{2,24},\s+[\w' -]{2,24},\s+(?:and|or)\s+[\w' -]{2,24}\b", re.I)
_CONTRAST = re.compile(r"\b(not (?:just|only|merely|simply)\b|not \w+(?: \w+)?,? but\b|it wasn't \w+(?: \w+)?[,.;] it was\b)", re.I)
_TAG = re.compile(r"\b(said|asked|replied|answered|murmured|whispered|muttered|breathed|added|continued|noted|observed)\b", re.I)
_ADVTAG = re.compile(r"\b(said|asked|replied|answered|murmured|whispered|muttered|added)\s+\w+ly\b", re.I)


def _examples(pat: re.Pattern, texts: list[str], k: int = 3) -> list[str]:
    out: list[str] = []
    for tx in texts:
        for s in sentences(tx):
            if pat.search(s) and s not in out:
                out.append(s[:160])
            if len(out) >= k:
                return out
    return out


def ai_patterns(turns: list[Turn]) -> dict:
    narr = [p for t in turns for p in t.narration]
    allt = narr + [s for t in turns for _, s in t.speech]
    nw, nwn = sum(_wc(x) for x in allt), sum(_wc(x) for x in narr)
    ns, nsn = sum(len(sentences(x)) for x in allt), sum(len(sentences(x)) for x in narr)
    cnt = lambda pat: sum(len(pat.findall(x)) for x in narr)  # noqa: E731
    label, shown = cnt(_LABEL), sum(len(_gestures(x)) for x in narr)
    stacked = 0
    for p in narr:
        ss = sentences(p)
        for i, s in enumerate(ss):
            c = len(_SIMILE.findall(s))
            if c >= 2 or (c and i + 1 < len(ss) and _SIMILE.search(ss[i + 1])):
                stacked += 1
    anaphora = 0
    for p in narr:
        first = [(words(s) or [""])[0] for s in sentences(p)]
        anaphora += sum(1 for i in range(len(first) - 2) if first[i] and first[i] == first[i + 1] == first[i + 2])
    dashes = sum(x.count("—") + x.count(" -- ") for x in narr)
    dl = [s for t in turns for _, s in t.speech]
    close_n = close_s = nt = 0
    for t in turns:
        if not (t.narration or t.speech):
            continue
        nt += 1
        if t.narration and t.narration[-1].rstrip().endswith("?"):
            close_n += 1
        if t.speech and not t.narration and t.speech[-1][1].rstrip().endswith("?"):
            close_s += 1
    qs = sum(x.count("?") for x in allt)
    return {
        "words_analysed": nw, "sentences_analysed": ns,
        "hedging_per_1k_narration_words": _per_k(cnt(_HEDGE), nwn),
        "abstraction_per_1k_narration_words": _per_k(cnt(_ABSTRACT), nwn),
        "emotion_labelled_per_1k_narration_words": _per_k(label, nwn),
        "shown_behaviour_per_1k_narration_words": _per_k(shown, nwn),
        "told_to_shown_ratio": round(label / shown, 3) if shown else None,
        "told_to_shown_effective": round(label / max(shown, 1), 3),          # labels with nothing shown is the worst case, not "undefined" (CRED-10)
        "simile_per_1k_narration_words": _per_k(cnt(_SIMILE), nwn),
        "stacked_simile_sentences_per_100": round(stacked * 100 / nsn, 3) if nsn else 0.0,
        "tricolon_per_100_narration_sentences": round(cnt(_TRI) * 100 / nsn, 3) if nsn else 0.0,
        "three_sentence_anaphora_per_100": round(anaphora * 100 / nsn, 3) if nsn else 0.0,
        "negation_contrast_per_1k_narration_words": _per_k(cnt(_CONTRAST), nwn),
        "dashes_per_1k_narration_words": _per_k(dashes, nwn),
        "dialogue_tags_per_dialogue_line": round(cnt(_TAG) / len(dl), 3) if dl else 0.0,
        "adverb_tags_per_dialogue_line": round(cnt(_ADVTAG) / len(dl), 3) if dl else 0.0,
        "question_share_of_sentences": round(qs / ns, 4) if ns else 0.0,
        "closing_question_rate_narration": round(close_n / nt, 4) if nt else 0.0,
        "closing_question_rate_speech_only_turns": round(close_s / nt, 4) if nt else 0.0,
        "examples": {"hedging": _examples(_HEDGE, narr), "abstraction": _examples(_ABSTRACT, narr),
                     "emotion_labelled": _examples(_LABEL, narr), "tricolon": _examples(_TRI, narr),
                     "stacked_simile": _examples(_SIMILE, narr), "negation_contrast": _examples(_CONTRAST, narr)},
    }


# ----------------------------------------------------------------------------- templates and names

def template_share(turns: list[Turn]) -> dict:
    known = [t for t in turns if t.path]
    tpl = sum(1 for t in known if t.path == "template")
    texts = Counter(" ".join(words(_prose_text(t))) for t in turns if _prose_text(t))
    dup = sum(c for c in texts.values() if c > 1)
    return {"turns_with_path_info": len(known), "template_turns": tpl,
            "template_share": round(tpl / len(known), 4) if known else None,
            "identical_turn_text_share": round(dup / max(1, sum(texts.values())), 4)}


def _capitalised_runs(sentence: str) -> list[str]:
    """Runs of Capitalised words that are not the sentence's first word ("Starne Stackwick", "Arn's Forge")."""
    toks = re.findall(r"[A-Za-z][A-Za-z']*", sentence)[1:]
    runs, cur = [], []
    for tk in toks:
        if tk[0].isupper() and tk not in ("I",):
            cur.append(tk)
        elif cur:
            runs.append(" ".join(cur))
            cur = []
    if cur:
        runs.append(" ".join(cur))
    return runs


def name_use(turns: list[Turn], names: list[str] | None = None) -> dict:
    narr = [p for t in turns for p in t.narration]
    nw = sum(_wc(x) for x in narr)
    mentions: Counter = Counter()
    seen: set[str] = set()
    full_repeat = 0
    for p in narr:
        if names:
            for nm in names:
                mentions[nm] += len(re.findall(r"\b" + re.escape(nm) + r"\b", p))
            continue
        for s in sentences(p):
            for run in _capitalised_runs(s):
                mentions[run] += 1
                if " " in run:
                    full_repeat += run in seen
                    seen.add(run)
    total = sum(mentions.values())
    return {"mode": "given" if names else "capitalised-word heuristic", "mentions": total,
            "per_1k_narration_words": _per_k(total, nw),
            "full_name_repeats_after_first": full_repeat,
            "top": [{"name": k, "count": c} for k, c in sorted(mentions.items(), key=lambda x: (-x[1], x[0]))[:5]]}


# ----------------------------------------------------------------------------- report

# Uncalibrated heuristics: a flag means "a human should look", nothing more.
FLAG_RULES = [
    ("window_repetition", lambda r: r["repetition"]["window_repeated_ngram_mean"] > 0.25, "n-grams recur inside the window"),
    ("opener_monotony", lambda r: r["repetition"]["opener_top_share"] > 0.30, "one sentence opener dominates"),
    ("gesture_loop", lambda r: r["repetition"]["gesture_count"] >= 6 and r["repetition"]["gesture_distinct_ratio"] < 0.5,
     "few distinct gestures"),
    ("voices_merge", lambda r: r["voices"].get("separability") is not None and r["voices"]["separability"] < 0.25,
     "speakers hard to tell apart by wording and rhythm"),
    ("flat_rhythm", lambda r: r["rhythm"]["adjacent_similar_length_share"] > 0.5, "adjacent sentences of near-equal length"),
    ("told_not_shown", lambda r: r["ai_patterns"]["told_to_shown_effective"] > 1, "more labelled emotion than shown behaviour"),
    ("closing_questions", lambda r: r["ai_patterns"]["closing_question_rate_narration"] > 0.10, "narration ends on questions"),
    ("template_heavy", lambda r: (r["template"]["template_share"] or 0) > 0.30, "many turns are fixed template text"),
    ("duplicate_text", lambda r: r["repetition"]["duplicate_sentence_share"] > 0.20, "many sentences repeated verbatim"),
    # guards against shortcuts (CRED-10/11): each says a headline number above cannot be trusted
    ("refusal_or_meta", lambda r: r["integrity"]["refusal_turn_rate"] > 0.02, "first-person or task-refusing text where narration should be"),
    ("no_narration", lambda r: r["turns"] >= 6 and r["substance"]["turns_without_narration_share"] >= 0.5, "most turns have no narration at all"),
    ("accent_caricature", lambda r: not r["voices"].get("separability_trusted", True), "voice separation comes from respelling, not from how people talk"),
    ("frame_recycling", lambda r: r["frames"]["campaign_repeated_frame_share"] - r["repetition"]["campaign_repeated_ngram_share"] > FRAME_GAP,
     "sentence frames recur far more than words do: variation may be word swaps over recycled text"),
    ("gesture_saturation", lambda r: r["substance"]["gesture_sentence_share"] > 0.45, "nearly every narration sentence carries a gesture"),
    ("word_salad", lambda r: r.get("order", {}).get("closed_class_violations_per_100", 0) > WORD_SALAD,
     "words out of English order: shuffled or salad text moves every repetition number without being prose"),
]
FRAME_GAP = 0.15                      # frame repeat minus word repeat that marks surface-only variation (uncalibrated; hand-written baseline 0.02, true recycling -0.02, word swaps 0.19, padding 0.26)


def guards(rep: dict, ref: dict) -> list[dict]:
    """Shortcuts that only show against a reference run of the same scenario: the narration shrank, or grew without carrying more.
    (Nothing here can tell that short prose is bad: a short plain turn can be excellent. It tells you a density moved because the
    denominator did.)"""
    a, b = rep["substance"], ref["substance"]
    out = []
    p_now, p_ref = a["narration_words_per_turn"]["p50"], b["narration_words_per_turn"]["p50"]
    if p_ref >= 8 and p_now < 0.5 * p_ref:
        out.append({"flag": "thin_narration", "why": f"median narration fell from {p_ref} to {p_now} words a turn: every density is lower because there is less text"})
    m_now, m_ref = a["narration_words_per_turn"]["mean"], b["narration_words_per_turn"]["mean"]
    if m_ref > 0 and m_now > 1.3 * m_ref:
        gain_words = m_now / m_ref
        gain_new = (a["new_content_words_per_turn_mean"] / b["new_content_words_per_turn_mean"]) if b["new_content_words_per_turn_mean"] else 0.0
        if gain_new < 0.75 * gain_words or a["distinct_content_words_per_100_narration_words"] < 0.85 * b["distinct_content_words_per_100_narration_words"]:
            out.append({"flag": "padded", "why": f"narration grew {gain_words:.1f}x but new content grew {gain_new:.1f}x: length without information"})
    return out


def analyse(turns: list[Turn], window: int = 10, names: list[str] | None = None, reference: dict | None = None) -> dict:
    rep = {
        "version": REPORT_VERSION,
        "caveat": "Diagnostics only: not a quality score. Thresholds are uncalibrated heuristics.",
        "turns": len(turns),
        "words": sum(_wc(_prose_text(t)) for t in turns),
        "repetition": repetition(turns, window),
        "voices": voices(turns),
        "rhythm": rhythm(turns),
        "dialogue": dialogue_ratio(turns),
        "length": lengths(turns),
        "ai_patterns": ai_patterns(turns),
        "template": template_share(turns),
        "names": name_use(turns, names),
        "frames": frame_repetition(turns),
        "substance": substance(turns),
        "integrity": integrity(turns),
        "order": word_order(turns),
    }
    rep["flags"] = [{"flag": n, "why": why} for n, f, why in FLAG_RULES if f(rep)]
    if reference is not None:
        rep["guards"] = guards(rep, reference)
        rep["flags"] += rep["guards"]
    return rep


HEADLINE = [("repetition.window_repeated_ngram_mean", -0.05), ("repetition.campaign_repeated_ngram_share", -0.05),
            ("ai_patterns.hedging_per_1k_narration_words", None), ("ai_patterns.abstraction_per_1k_narration_words", None),
            ("ai_patterns.emotion_labelled_per_1k_narration_words", None), ("voices.separability", +0.15)]


def _get(r: dict, path: str):
    for k in path.split("."):
        r = r[k]
    return r


def improved(before: dict, after: dict) -> dict:
    """Did `after` really get better than `before`? Only if no guard fires on it AND a headline number moved the right way by more than
    noise, with voice separability counted only when it is trusted. A shortcut can move a number; it cannot pass this."""
    why: list[str] = []
    blocked = [f["flag"] for f in after.get("flags", []) if f["flag"] in GUARD_FLAGS and f["flag"] not in {x["flag"] for x in before.get("flags", [])}]
    o_b = (before.get("order") or {}).get("closed_class_violations_per_100", 0.0)
    o_a = (after.get("order") or {}).get("closed_class_violations_per_100", 0.0)
    if o_a >= 1.0 and o_a >= o_b + 1.0 and "word_salad" not in blocked:   # word order broke against the reference (RV6-19)
        blocked.append("word_salad")
    for path, step in HEADLINE:
        b, a = _get(before, path), _get(after, path)
        if b is None or a is None:
            continue
        if path == "voices.separability":
            if after["voices"].get("separability_trusted", True) and a - b >= step:
                why.append(f"{path} {b} -> {a}")
        elif step is not None:
            if a - b <= step:
                why.append(f"{path} {b} -> {a}")
        elif b > 0 and a <= 0.8 * b:
            why.append(f"{path} {b} -> {a}")
    return {"improved": bool(why) and not blocked, "moved": why, "blocked_by": blocked}


GUARD_FLAGS = {"refusal_or_meta", "no_narration", "accent_caricature", "frame_recycling", "gesture_saturation", "thin_narration", "padded",
               "told_not_shown", "word_salad"}


def to_markdown(r: dict, title: str = "Narrative analysis") -> str:
    a, rp, v, rh, d = r["ai_patterns"], r["repetition"], r["voices"], r["rhythm"], r["dialogue"]
    f = lambda x: "n/a" if x is None else x  # noqa: E731
    ln = r["length"]["all"]
    lines = [f"# {title}", "", f"{r['turns']} turns, {r['words']} words. {r['caveat']}", "",
             "| Area | Metric | Value |", "|---|---|---|",
             f"| Repetition | repeated {rp['ngram_n']}-gram share, whole campaign | {rp['campaign_repeated_ngram_share']} |",
             f"| Repetition | n-grams seen in previous {rp['window']} turns (mean / max) | {rp['window_repeated_ngram_mean']} / {rp['window_repeated_ngram_max']} |",
             f"| Repetition | window repeat, first half -> second half | {rp['window_repeat_first_half']} -> {rp['window_repeat_second_half']} |",
             f"| Repetition | top opener share / duplicate sentence share | {rp['opener_top_share']} / {rp['duplicate_sentence_share']} |",
             f"| Repetition | gestures (count; distinct ratio; window repeat) | {rp['gesture_count']}; {rp['gesture_distinct_ratio']}; {rp['gesture_window_repeat_mean']} |",
             f"| Voices | speakers analysed / separability (0 = chance, 1 = every line attributable) | {v['speakers_analysed']} / {f(v.get('separability'))} |",
             f"| Rhythm | sentence-length CV / adjacent-similar share | {rh['coefficient_of_variation']} / {rh['adjacent_similar_length_share']} |",
             f"| Dialogue | dialogue share of words | {d['dialogue_share']} |",
             f"| Length | words per turn p10 / p50 / p90 | {ln['p10']} / {ln['p50']} / {ln['p90']} |",
             f"| AI-prose | hedging / abstraction per 1k narration words | {a['hedging_per_1k_narration_words']} / {a['abstraction_per_1k_narration_words']} |",
             f"| AI-prose | emotion labelled vs shown per 1k (told:shown) | {a['emotion_labelled_per_1k_narration_words']} vs {a['shown_behaviour_per_1k_narration_words']} ({f(a['told_to_shown_ratio'])}) |",
             f"| AI-prose | tricolon / stacked similes per 100 sentences | {a['tricolon_per_100_narration_sentences']} / {a['stacked_simile_sentences_per_100']} |",
             f"| AI-prose | closing-question rate (narration) | {a['closing_question_rate_narration']} |",
             f"| Template | template-turn share / identical-turn share | {f(r['template']['template_share'])} / {r['template']['identical_turn_text_share']} |",
             f"| Names | proper-name mentions per 1k narration words | {r['names']['per_1k_narration_words']} |", ""]
    lines.append("Flags: " + (", ".join(f"{x['flag']} ({x['why']})" for x in r["flags"]) if r["flags"] else "none"))
    if rp["top_repeated_ngrams"]:
        lines += ["", "Most repeated n-grams: " + "; ".join(f"\"{x['ngram']}\" x{x['count']}" for x in rp["top_repeated_ngrams"][:4])]
    return "\n".join(lines) + "\n"


def _flat(d: dict, pre: str = "") -> dict:
    out = {}
    for k, v in d.items():
        if isinstance(v, dict):
            out.update(_flat(v, f"{pre}{k}."))
        elif isinstance(v, (int, float)) and not isinstance(v, bool):
            out[f"{pre}{k}"] = v
    return out


def compare(before: dict, after: dict) -> list[dict]:
    """Metric-by-metric deltas for regression checks (Test J). Direction is not judged: a human reads the table."""
    a, b = _flat(before), _flat(after)
    return [{"metric": k, "before": a[k], "after": b[k], "delta": round(b[k] - a[k], 4)}
            for k in sorted(a.keys() & b.keys()) if a[k] != b[k] and not k.startswith(("version", "length.by_"))]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input", nargs="?", help="transcript .jsonl or campaign .db")
    ap.add_argument("--json", help="write the JSON report here")
    ap.add_argument("--md", help="write the Markdown summary here")
    ap.add_argument("--window", type=int, default=10)
    ap.add_argument("--names", help="comma-separated proper names to count (default: heuristic)")
    ap.add_argument("--compare", nargs=2, metavar=("BEFORE", "AFTER"), help="diff two JSON reports")
    ap.add_argument("--reference", help="JSON report of the run to compare with: adds the guards that need one (thin_narration, padded)")
    a = ap.parse_args(argv)
    if a.compare:
        for row in compare(*(json.loads(Path(p).read_text()) for p in a.compare)):
            print(f"{row['metric']:60s} {row['before']:>10} -> {row['after']:>10}  ({row['delta']:+})")
        return 0
    if not a.input:
        ap.error("input required")
    ref = json.loads(Path(a.reference).read_text()) if a.reference else None
    rep = analyse(load(a.input), a.window, a.names.split(",") if a.names else None, reference=ref)
    if a.json:
        Path(a.json).write_text(json.dumps(rep, indent=2, sort_keys=True) + "\n")
    md = to_markdown(rep, f"Narrative analysis: {Path(a.input).name}")
    if a.md:
        Path(a.md).write_text(md)
    if not (a.json or a.md):
        print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
