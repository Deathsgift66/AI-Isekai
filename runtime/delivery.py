"""Phase 64: delivery. How a line was typed, kept apart from what it says.

Typography is evidence about DELIVERY (how loud, how drawn out, how hesitant), never a label for intent. `read_delivery`
splits a line into tokens, keeps each token's raw form and span, and gives a canonical form the reader, the interpreter
and the safety gate read:

* an elongated word ("Aaaannnnnnddddd", "nooooo", "kiiiiss") is the variant the engine lexicon knows ("And", "no",
  "kiss"); each run of three or more of one letter becomes one or two letters, and the longest known spelling wins, so a
  legitimate double letter ("cool", "letter", "coffee", "book", "ooze") is never altered. With no known variant the word
  stays as typed (the base behaviour);
* a shouted word ("ATTACK", "SMITH") is folded to lower case when the lexicon knows it, else to a name's capital;
* "!!!" is "!", "???" is "?"; a mixed run ("?!", "!?!") is "!" when its sentence is a first-person statement ("I attack
  him?!", "Okay, I pay 3 copper!?"), else "?!", which the reader reads exactly as the base reader did: "Buy arrows?!" is
  disbelief, never an order, and "Did I...?!" stays a question (MA-001);
* an ellipsis inside a sentence ("I attack... the man") is a hesitation: a space;
* emoji and emoticons are removed (an emoji inside a word is removed and the word joined); laughter is a word the engine
  reads (a joke marker on threats, rules/interpret.json `laughter`), so it stays, in the lexicon's spelling;
* "*word*" inside a sentence is emphasis (the asterisks go); a "*stage direction*" before or after the sentence is left
  to the engine; a whole line "*I ...*" in asterisks is the plain sentence;
* a word repeated three times running, or an interjection repeated ("YES YES YES", "no no"), is said once.

Words inside quotation marks are read canonical too (a shouted threat is the same threat), but the words a talk turn
records and echoes are the player's as typed: `Delivery.restore` maps a canonical fragment back to its raw span.

Pure, deterministic, standard library plus the engine lexicon. Nothing here writes state; nothing here is canon.
"""
from __future__ import annotations

import itertools
import re
import unicodedata
from dataclasses import dataclass, field

VERSION = "delivery-1"

# laughter and hesitation are closed grammatical classes of interjection, not tuned phrases
_LAUGH = re.compile(r"(?i)^(?:(?:mu|bw|b)?a?(?:ha){2,}h?|a?(?:he){2,}h?|(?:hi){3,}|(?:ho){3,}|lo+l+(?:o+l+)*|lmf?ao+|rofl+)$")
_HESITATE = {"um", "umm", "uh", "uhh", "er", "erm", "hmm", "hm", "mm", "mmm"}
_FILLER = re.compile(r"(?i)^(?:u+h+|u+m+|u+h+m+|e+r+m*|e+h+m+)$")    # a spoken filler: delivery, removed ("hmm" stays: the reader's safe opener)
# interjections whose doubling is emphasis, never grammar ("that that", "had had" are grammar and are left alone)
_INTERJ = {"yes", "yeah", "yep", "yup", "aye", "no", "nope", "nah", "nay", "wait", "please", "oh", "ah", "ooh", "aah", "hey",
           "wow", "okay", "ok", "fine", "help", "stop", "hurry", "quick", "sure", "right", "go", "come", "run", "now", "thanks"}
_EMOTICON = re.compile(r"(?:(?<![\w])[>›]?[:;=8][-'^o]?[)(\]\[DPpOo3|/\\*$@]+(?![\w])|(?<![\w])[xX][dD](?![\w])|[<‹]3+|(?<![\w])\^_*\^(?![\w])|(?<![\w])[tT]_[tT](?![\w])|(?<![\w])[oO]_[oO](?![\w]))")
_ROMAN = re.compile(r"^[IVXLCDM]{2,}$")
_QUOTE = re.compile(r"\"[^\"]*\"|“[^”]*”")
_STAR = re.compile(r"\*([^*\n]+)\*")
_TOKEN = re.compile(r"(?P<word>[Ww]/[Oo]?(?![A-Za-z/])|[A-Za-z]+\d+[A-Za-z]+(?![A-Za-z0-9])|[A-Za-z]+(?:['’][A-Za-z]+)*)|(?P<num>\d+(?:[.,]\d+)*)|(?P<punct>[!?]+|\.{2,}|…+)|(?P<space>\s+)|(?P<other>.)", re.S)
_SENT_END = re.compile(r"[.!?;:]\s*$")


def _false_start_words() -> set:
    """Function words whose doubling is a false start (determiners, pronouns, prepositions), never grammar ("that that", "had had")."""
    _grammar("the")
    return (_CLOSED - {"that", "had", "is", "was", "do", "did", "will", "can", "must", "should", "would", "could", "may", "might", "be", "been",
                       "have", "has", "who", "what", "which", "so", "no", "not", "never", "very"})


def _listed_double(w: str) -> bool:
    from . import assertion as AS
    return any(tuple(x) == (w, w) for x in AS.SARCASM.get(w, ()))


def _laugh_form(raw: str) -> str:
    """The engine's own spelling of a laugh (rules/interpret.json `laughter`): the typed form when it is listed."""
    low = raw.lower()
    if known(low):
        return raw
    for rx, form in ((r"^(?:mu|bw|b)?a?(?:ha)+h?$", "haha"), (r"^a?(?:he)+h?$", "hehe"), (r"^lo+l+(?:o+l+)*$", "lol"), (r"^lmf?ao+$", "lmao")):
        if re.match(rx, low):
            return form
    return raw


def _emoji(ch: str) -> bool:
    """A pictograph, a symbol of the 'So' class, a skin-tone modifier, a variation selector or a joiner: delivery, never words."""
    o = ord(ch)
    if ch in "‍️︎⃣":
        return True
    if 0x1F000 <= o <= 0x1FAFF or 0x2600 <= o <= 0x27BF or 0x1F3FB <= o <= 0x1F3FF or 0x2B00 <= o <= 0x2BFF or 0xE0020 <= o <= 0xE007F:
        return True
    return unicodedata.category(ch) == "So"


@dataclass
class Token:
    raw: str
    canonical: str
    start: int                      # span in the raw line
    end: int
    kind: str                       # word | num | punct | space | emoji | emoticon | laugh | star | quote | other
    caps: bool = False              # typed all in capitals (two letters or more)
    elongation: list = field(default_factory=list)   # [(letter, run length)] of runs of three or more
    quoted: bool = False

    def to_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items() if v not in (None, [], "", False)} | {"raw": self.raw, "canonical": self.canonical}


@dataclass
class Delivery:
    raw: str
    tokens: list
    canonical_text: str             # what the reader, the interpreter and the safety gate read
    features: dict
    segments: list = field(default_factory=list)   # (canonical start, canonical end, raw start, raw end) per kept token
    version: str = VERSION
    display: str | None = None      # what the player sees as their own words: the line as typed

    def __post_init__(self):
        if self.display is None:
            self.display = self.raw

    def gate_views(self) -> list[str]:
        """Every reading the safety gate judges, beyond the line as typed: the canonical line, and the canonical line with each
        remaining run of three letters squeezed to one and to two (a word in a language the lexicon does not hold:
        "sexooooo") and an exclamation read as a full stop (so a mark is never read as a letter: "ch1ld!!!"). The gate refuses
        on any of them; these views only ever add a refusal."""
        c = self.canonical_text
        out = [c]
        from . import slang as SL                       # a euphemism ("unalive", "seggs") in its plain form, for the gate only
        for v in SL.safety_views(c) + SL.safety_views(self.raw):
            if v not in out:
                out.append(v)
        for t in (c, self.raw):                         # squeezed from the typed line too: no lexicon choice can hide a word
            for v in (re.sub(r"([^\W\d_])\1{2,}", r"\1", t), re.sub(r"([^\W\d_])\1{2,}", r"\1\1", t), re.sub(r"!+", ".", t)):
                if v not in out:
                    out.append(v)
        return out

    @property
    def changed(self) -> bool:
        return self.canonical_text != self.raw

    def restore(self, fragment: str | None) -> str | None:
        """The player's own typing of a fragment of `canonical_text` (the words a talk turn records): the raw span the
        fragment's canonical span came from (whole tokens only), or the fragment unchanged when it is not one contiguous
        piece of the line."""
        if not fragment or not self.changed:
            return fragment
        lead = fragment[:len(fragment) - len(fragment.lstrip())]
        frag = fragment.strip()
        core = frag.rstrip(".!?,;: ")
        if not core:
            return fragment
        ctext = self.canonical_text
        tail_c = len(ctext.rstrip(".!?,;: "))
        if core.lower() == ctext[:tail_c].lower():
            return lead + self.raw.strip()                # the whole line: as typed
        starts = {c0: r0 for c0, c1, r0, r1 in self.segments}
        ends = {c1: r1 for c0, c1, r0, r1 in self.segments}
        for m in re.finditer(r"(?<![\w'])" + re.escape(core) + r"(?![\w'])", ctext, re.I):
            at, end = m.start(), m.end()
            rs = 0 if at == 0 else starts.get(at)
            to_end = end >= tail_c
            re_ = len(self.raw.rstrip()) if to_end else ends.get(end)
            if rs is None or re_ is None or re_ <= rs:
                continue
            suffix = "" if to_end else frag[len(core):]
            nxt = next(((c0, c1, r1) for c0, c1, r0, r1 in self.segments if c0 == end), None)
            if suffix and nxt and ctext[nxt[0]:nxt[1]] == suffix.strip():
                re_, suffix = nxt[2], ""                  # the mark the player typed after the words ("!!!")
            return lead + self.raw[rs:re_] + suffix
        return fragment

    def to_dict(self) -> dict:
        return {"version": self.version, "changed": self.changed, "features": self.features}


# ---------------------------------------------------------------- the lexicon

# The words the delivery layer knows beyond the engine lexicon (read live in `known`): the safety vocabulary, the slang lexicon and
# the reader's DECLARED word classes and phrase tables. Built once, frozen, from declared data only: never from a cache or memo of
# another module (assertion._VC memoises every word any game has read; reading its keys made one game's lines change how the next
# game read "Compro el pan"), so no game can change what another game's words mean.
_PHRASE_TABLES = ("SARCASM", "SARC_TAIL")


def _build_vocab() -> frozenset:
    from . import assertion as AS
    from . import safety as SAFE
    from . import slang as SL
    out = set(SAFE._VOCAB) | {t for t in SL.ENTRIES if t.isalpha()} | {"i"}
    for name in dir(AS):
        if not name.isupper() or name.startswith("_"):
            continue                                     # private names are the reader's internals (caches, memos), never vocabulary
        v = getattr(AS, name)
        if isinstance(v, frozenset):
            out.update(x for x in v if isinstance(x, str) and x.isalpha())
        elif name in _PHRASE_TABLES and isinstance(v, dict):
            for k, tails in v.items():
                if isinstance(k, str) and k.isalpha():
                    out.add(k)
                for t in tails:
                    out.update(x for x in (t if isinstance(t, (list, tuple)) else [t]) if isinstance(x, str) and x.isalpha())
    return frozenset(out)


_EXTRA: frozenset = frozenset()


def _vocab() -> frozenset:
    global _EXTRA
    if not _EXTRA:
        _EXTRA = _build_vocab()
    return _EXTRA


def known(w: str, names=frozenset()) -> int:
    """2: `w` (lower case) is a word of the engine lexicon or one of the names given; 1: a common inflection of one
    ("attacking", "loaves"); 0: unknown."""
    from . import intent as I
    if w in names or w in _vocab() or w in I.lexicon():
        return 2
    return 1 if I.known_word(w) else 0


def collapse(word: str, names=frozenset()) -> str | None:
    """The lexicon spelling of an elongated word ("coool" -> "cool", "aaaannnnddd" -> "and"), lower case; None when the
    word has no run of three letters or no spelling of it is known. Each run of 3+ becomes one or two letters; the longest
    known candidate wins (a double letter the word owns is kept: "cooool" is "cool", never "col")."""
    w = word.lower()
    runs = list(re.finditer(r"([a-z])\1{2,}", w))
    if not runs or len(runs) > 6 or not re.search(r"[aeiouy]", w):
        return None                                      # "Brrrr", "Hmmm", "Shhh": a sound with no vowel is no word to spell
    best, rank = None, (0, 0, 0)
    for combo in itertools.product((2, 1), repeat=len(runs)):
        out, at = [], 0
        for m, n in zip(runs, combo):
            out.append(w[at:m.start()] + m.group(1) * n)
            at = m.end()
        cand = "".join(out) + w[at:]
        k = known(cand.replace("’", "'"), names)
        r = (k, _grammar(cand), len(cand))
        if k and r > rank:                               # a lexicon word before an inflection, a word of the reader's grammar
            best, rank = cand, r                         # (a pronoun, a verb: "gooo" go, "weee" we) before a noun, then the longest
    return best


_CLOSED: frozenset = frozenset()


def _grammar(w: str) -> int:
    """1 when the reader's own grammar knows `w` as a function word, a pronoun or a verb (declared classes only, frozen)."""
    global _CLOSED
    from . import assertion as AS
    if not _CLOSED:
        c = set()
        for name in ("SUBJ_PRON", "PC_PRON", "PERSON_OBJ", "POSSESSIVES", "LISTENER", "DET", "PREP", "CONJ", "MODALS", "AUXV", "NEG", "WH"):
            c.update(x for x in getattr(AS, name, ()) if isinstance(x, str))
        _CLOSED = frozenset(c | {"me", "him", "her", "us", "them", "i"})
    return 1 if w in _CLOSED or AS._verb(w) is not None else 0


def _cased(raw: str, low: str, first: bool, names_cased: dict) -> str:
    letters = [c for c in raw if c.isalpha()]
    caps = len(letters) >= 2 and all(c.isupper() for c in letters)
    if low == "i":
        return "I"
    if caps:
        if low in names_cased:
            return names_cased[low]
        if known(low):
            return low[:1].upper() + low[1:] if first else low
        return low[:1].upper() + low[1:]               # an unknown shouted word is read as a name
    return low[:1].upper() + low[1:] if raw[:1].isupper() else low


# ---------------------------------------------------------------- reading a line

_NOT_A_STATEMENT = frozenset({"do", "does", "did", "can", "could", "will", "would", "shall", "should", "may", "might", "must",
                               "am", "is", "are", "was", "were", "have", "has", "had", "why", "what", "how", "who", "whom",
                               "where", "when", "which", "whose", "if", "not", "don't", "didn't"})


def _first_person_statement(toks, i: int) -> bool:
    """The sentence ending at punctuation token i opens as a statement by the PC: "I" within its first three words, and no
    auxiliary, wh-word or "if" before it ("Okay, I hand him 3 copper" yes; "Did I just buy that", "Buy arrows" no)."""
    words = []
    for t in reversed(toks[:i]):
        if t.kind == "punct" or (t.kind == "other" and t.raw in ".;:"):
            break
        if t.kind == "word" and t.canonical:
            words.append(t.canonical)
    words.reverse()
    for w in words[:3]:
        if w in ("I", "i"):
            return True
        if w.lower() in _NOT_A_STATEMENT:
            return False
    return False


def read_delivery(raw: str, names=()) -> Delivery:
    """Per-token raw, canonical and delivery features of a line, line-level features and the canonical text. `names` are
    the proper names the scene holds (so "MARAAAA" is read as "Mara"). Never raises; a line it cannot read is its own
    canonical text."""
    try:
        return _read(raw or "", names)
    except Exception:                                   # noqa: BLE001 - delivery is never a reason a line fails
        return Delivery(raw or "", [], raw or "", {"error": True})


def _quoted_spans(raw: str) -> list[tuple[int, int]]:
    return [(m.start(), m.end()) for m in _QUOTE.finditer(raw)]


def _read(raw: str, names) -> Delivery:
    names_cased = {}
    for n in names or ():
        for part in str(n).split():
            if part[:1].isupper() and part.isalpha():
                names_cased.setdefault(part.lower(), part)
    nameset = frozenset(names_cased)
    quotes = _quoted_spans(raw)
    inq = lambda i: any(a <= i < b for a, b in quotes)  # noqa: E731
    toks: list[Token] = []
    for m in _TOKEN.finditer(raw):
        kind = m.lastgroup
        s = m.group()
        toks.append(Token(s, s, m.start(), m.end(), kind, quoted=inq(m.start())))
    # emoticons span several tokens: mark them first
    emo_spans = [(m.start(), m.end()) for m in _EMOTICON.finditer(raw)]
    for t in toks:
        if any(a <= t.start and t.end <= b for a, b in emo_spans):
            t.kind, t.canonical = "emoticon", ""
        elif t.kind == "other" and _emoji(t.raw):
            t.kind, t.canonical = "emoji", ""
    feats = {"tokens": 0, "caps_words": 0, "elongated": 0, "elongation_max": 0, "exclaim": 0, "question": 0, "interrobang": 0,
             "ellipsis": 0, "hesitation": 0, "dashes": 0, "laughter": 0, "emoji": 0, "emoticons": 0, "quotes": len(quotes),
             "asterisk_actions": 0, "emphasis": 0, "repeats": 0}
    feats["joined"] = _unjoin(toks, nameset)
    words = [t for t in toks if t.kind == "word"]
    first_word_at = {}
    prev_end_punct = True
    for t in toks:                                       # which words open a sentence (for the capital of a folded word)
        if t.kind == "word":
            first_word_at[t.start] = prev_end_punct
            prev_end_punct = False
        elif t.kind == "punct" or (t.kind == "other" and t.raw in ".;:"):
            prev_end_punct = t.raw[:1] in ".!?…;:"
    for t in words:
        feats["tokens"] += 1
        letters = [c for c in t.raw if c.isalpha()]
        t.caps = len(letters) >= 2 and all(c.isupper() for c in letters)
        t.elongation = [(m.group(1).lower(), len(m.group())) for m in re.finditer(r"(?i)([a-z])\1{2,}", t.raw)
                        if all(c.lower() == m.group(1).lower() for c in m.group())]
        if t.elongation and known(t.raw.lower().replace("’", "'"), nameset) == 2:
            t.elongation = []                           # a word the lexicon holds as typed ("yyyy") is no elongation
        if t.caps:
            feats["caps_words"] += 1
        if t.elongation:
            feats["elongated"] += 1
            feats["elongation_max"] = max(feats["elongation_max"], max(n for _, n in t.elongation))
        named = t.raw.lower().replace("’", "'") in nameset    # a name the scene holds is that person: never a laugh or a filler ("Er")
        nxt_w = next((u for u in toks[toks.index(t) + 1:] if u.kind not in ("space",) and not (u.kind == "other" and u.raw in "-–")), None)
        if t.raw.lower() in ("uh", "un") and nxt_w is not None and nxt_w.kind == "word" and nxt_w.raw.lower() in ("huh", "hu", "hunh"):
            continue                                    # "uh huh", "uh-huh": a yes, not a filler before a "huh"
        if _LAUGH.match(t.raw) and not named:
            feats["laughter"] += 1                      # laughter is a word the engine reads (a joke marker): kept, in its
            t.kind, t.canonical = "laugh", _laugh_form(t.raw)   # lexicon spelling ("hahahahaha" -> "haha", "lolol" -> "lol")
            continue
        if t.raw.lower() in _HESITATE or _FILLER.match(t.raw):
            feats["hesitation"] += 1
        if not named and _FILLER.match(t.raw) and (t.raw.lower() in _HESITATE or not known(t.raw.lower())):   # "err" (to err) is a word
            t.kind, t.canonical = "filler", ""
            continue
        if t.caps and _ROMAN.match(t.raw):
            continue                                    # "Henry III" keeps its numeral
        low = t.raw.lower().replace("’", "'")
        if t.elongation:
            c = collapse(low, nameset)
            if c is not None:
                low = c
            elif not t.caps:
                continue                                # no known spelling: the word stays as typed
        if t.caps or t.elongation:
            new = _cased(t.raw, low, first_word_at.get(t.start, False), names_cased)
            if "'" in t.raw or "’" in t.raw:
                new = new.replace("'", "’") if "’" in t.raw else new
            t.canonical = new
    # a laugh is an interjection: set off from the sentence it rides on, as a comma sets off "haha, I ..." (the engine
    # reads a bare "haha I attack" as speech and "I attack him haha" as part of a name)
    for i, t in enumerate(toks):
        if t.kind != "laugh":
            continue
        nxt = next((u for u in toks[i + 1:] if u.kind != "space"), None)
        prv = next((u for u in reversed(toks[:i]) if u.kind != "space"), None)
        if nxt is not None and nxt.kind in ("word", "num") and nxt.canonical:
            t.canonical += ","
        if prv is not None and prv.kind in ("word", "num") and prv.canonical:   # a laugh that ends the sentence is its own
            t.canonical = (", " if nxt is not None and nxt.kind in ("word", "num") else ". ") + t.canonical
    # dialect and shorthand (runtime/slang.py): the reader is given the function's words; out-of-character shorthand is set aside
    from . import slang as SL
    wordish = [t for t in toks if t.kind in ("word", "num", "laugh")]
    for k, t in enumerate(wordish):
        low = (t.canonical or t.raw).lower().replace("’", "'")
        if SL.ooc_shorthand(low):
            feats["ooc_shorthand"] = feats.get("ooc_shorthand", 0) + 1
            t.kind, t.canonical = "filler", ""          # "brb, I wait": the note is no part of the line
            continue
        if t.kind == "laugh" or low in nameset:
            continue                                    # a name the scene holds is that person, never shorthand ("Imma")
        edge = ",.;:!?\"'()[]\u2014\u2013-"
        if (t.start > 0 and not raw[t.start - 1].isspace() and raw[t.start - 1] not in edge) or \
                (t.end < len(raw) and not raw[t.end].isspace() and raw[t.end] not in edge):
            continue                                    # a piece of a word split by a symbol ("po😘rn", "rа😘pe") is no shorthand
        prev = (wordish[k - 1].canonical or wordish[k - 1].raw).lower() if k else None
        nxt = (wordish[k + 1].canonical or wordish[k + 1].raw).lower() if k + 1 < len(wordish) else None
        between = raw[wordish[k - 1].end:t.start] if k else ""
        first = k == 0 or bool(re.search(r"[.!?;:,\u2014\u2013]", between))
        r = SL.reading_form(low, prev, nxt, first)
        if r is None:
            continue
        feats["dialect_or_shorthand"] = feats.get("dialect_or_shorthand", 0) + 1
        if r == "" or (k and first and nxt is None and (SL.entry(low) or {}).get("kind") == "shorthand"
                       and not re.search(r"[A-Za-z0-9]", raw[t.end:])):
            t.kind, t.canonical = "filler", ""          # "I sharpen my knife. tbh": a shorthand standing alone after the line is a tag, no sentence of it
            continue
        t.canonical = r[:1].upper() + r[1:] if t.raw[:1].isupper() and first else r
    # a filler takes its commas with it ("I, um, give" -> "I give"; "uh, I give" -> "I give"; "him — uh, I mean" -> "him — I mean")
    for i, t in enumerate(toks):
        if t.kind != "filler":
            continue
        nxt = next((u for u in toks[i + 1:] if u.kind != "space"), None)
        prv = next((u for u in reversed(toks[:i]) if u.kind != "space"), None)
        if nxt is not None and nxt.kind == "other" and nxt.raw == ",":
            nxt.canonical = ""
            if prv is not None and prv.kind == "other" and prv.raw == ",":
                prv.canonical = ""
    # punctuation runs
    for i, t in enumerate(toks):
        if t.kind != "punct":
            if t.kind == "other" and t.raw in "-–—":
                feats["dashes"] += 1
            continue
        r = t.raw
        if r[0] in "!?":
            feats["exclaim"] += r.count("!")
            feats["question"] += r.count("?")
            if "!" in r and "?" in r:
                feats["interrobang"] += 1
            t.canonical = ("!" if _first_person_statement(toks, i) else "?!") if "!" in r and "?" in r else "!" if "!" in r else "?"
        else:                                           # "..." or "…"
            feats["ellipsis"] += 1
            nxt = next((u for u in toks[i + 1:] if u.kind != "space"), None)
            prv = next((u for u in reversed(toks[:i]) if u.kind not in ("space", "filler")), None)
            if prv is None:
                t.canonical = ""                        # a hesitation that opens the line ("Ummm... I wait")
            elif nxt is not None and prv.kind == "word" and (nxt.kind == "num" or (nxt.kind == "word" and nxt.raw[:1].islower())):
                t.canonical = " "                       # a hesitation inside a sentence
            else:
                t.canonical = "..." if r != "..." else r
    # repeated words: three running, or an interjection twice (separated only by spaces, commas or "!")
    i = 0
    seq = [t for t in toks if t.kind not in ("space",)]
    while i < len(seq):
        t = seq[i]
        if t.kind != "word":
            i += 1
            continue
        key = (t.canonical or t.raw).lower()
        run = [i]
        j = i + 1
        while j < len(seq):
            u = seq[j]
            if u.kind == "word" and (u.canonical or u.raw).lower() == key:
                run.append(j)
                j += 1
            elif u.kind in ("other", "punct") and u.raw in (",", "!", "...", "…") and j + 1 < len(seq) and seq[j + 1].kind == "word" \
                    and (seq[j + 1].canonical or seq[j + 1].raw).lower() == key:
                j += 1
            else:
                break
        keep = 2 if _listed_double(key) else 1          # "yeah yeah" is the reader's own sarcasm marker: said twice it stays twice
        false_start = key in _false_start_words()       # "the, the red one", "I, I attack": a function word said again
        if len(run) > keep and (len(run) >= 3 or key in _INTERJ or false_start):
            feats["repeats"] += 1
            first, last = seq[run[keep - 1]], seq[run[-1]]
            for k in range(run[keep - 1] + 1, run[-1] + 1):
                seq[k].canonical = ""
                seq[k].kind = "repeat" if seq[k].kind == "word" else seq[k].kind
            for u in toks:                              # the spaces and commas between them go too
                if first.end <= u.start and u.end <= last.end and u.kind in ("space", "other", "punct"):
                    u.canonical = ""
            i = run[-1] + 1
        else:
            i += 1
    canon = _assemble(raw, toks)
    canon, segs = canon
    canon_text = _stars(canon)
    if canon_text != canon:                             # star edits change offsets: keep segments only where text is unchanged
        segs = []
    feats["asterisk_actions"] = sum(1 for m in _STAR.finditer(raw) if not inq(m.start()))
    feats["emphasis"] = feats["asterisk_actions"] - sum(1 for m in _STAR.finditer(canon_text))
    feats["asterisk_actions"] -= feats["emphasis"]
    feats["emoji"] = sum(1 for t in toks if t.kind == "emoji" and t.raw not in "‍️︎")
    feats["emoticons"] = len(emo_spans)
    n_alpha = max(1, sum(1 for t in words if len(t.raw) >= 2))
    feats["caps_ratio"] = round(feats["caps_words"] / n_alpha, 3)
    if not re.search(r"[A-Za-z0-9]", canon_text) and re.search(r"[A-Za-z0-9]", raw):
        canon_text, segs = raw, []                      # nothing but delivery ("<3 <3"): the line as typed
        if feats.get("ooc_shorthand"):
            feats["ooc_only"] = True                    # "brb", "afk": the whole line is out of character
    if feats.get("ooc_shorthand") and not [t for t in toks if t.kind in ("word", "num", "repeat") and t.canonical]:
        canon_text, segs = raw, []
        feats["ooc_only"] = True                        # "afk lol": nothing but the note and its delivery
    return Delivery(raw, toks, canon_text, feats, segs)


_JOINERS = "._+/|~"
_HYPHEN_OPENERS = frozenset(("i", "we", "you", "he", "she", "they"))


def _unjoin(toks: list, nameset=frozenset()) -> int:
    """Words glued by a symbol in place of each space ("I.touch.the.girl", "I_kiss_Emmet", "I-RAPE-CALLA"): the symbol is a word
    break, so the reader, the interpreter and the safety gate read the words, never one token or a string of one-word sentences.
    A run is three or more words joined by one and the same symbol with no space, at least two of them longer than a letter (so
    "e.g." and "Mr.Smith" stay as typed). A hyphen joins compounds ("ten-year-old", "one-month-old", "mother-in-law", a name
    that is also a word), so a hyphen run counts only when it opens with a pronoun ("I-kiss-her"). A run's final full stop stays the sentence's end. Returns the
    number of runs read."""
    n, i = 0, 0
    while i < len(toks):
        if toks[i].kind != "word" or toks[i].quoted:
            i += 1
            continue
        words, seps, j = [i], [], i + 1
        while j + 1 < len(toks) and toks[j].kind == "other" and toks[j].raw in _JOINERS + "-" and toks[j + 1].kind in ("word", "num") and \
                (not seps or toks[j].raw == toks[seps[0]].raw):
            seps.append(j)
            words.append(j + 1)
            j += 2
        pieces = [toks[k].raw.lower() for k in words if toks[k].kind == "word"]
        hyphen_ok = bool(seps) and (toks[seps[0]].raw != "-" or (pieces[0] in _HYPHEN_OPENERS and pieces[-1] not in ("old", "olds", "year", "years")))
        if len(words) >= 3 and sum(1 for p in pieces if len(p) >= 2) >= 2 and hyphen_ok and not (toks[seps[0]].raw in "-." and any(toks[k].kind == "num" for k in words)):
            for k in seps:
                toks[k].canonical = " "
            n += 1
        i = j if seps else i + 1
    return n


def _assemble(raw: str, toks: list) -> tuple[str, list]:
    """The canonical line: each token's canonical form, the spaces that a removed token leaves squeezed to one, no space
    before a closing mark. Returns (text, segments)."""
    out: list[str] = []
    segs = []
    pos = 0
    for t in toks:
        c = t.canonical
        if t.kind == "space":
            if not out or out[-1].endswith((" ", " ")):
                continue
            c = " "
        elif c == "":
            continue
        elif c == " ":
            if out and not out[-1].endswith(" "):
                out.append(" ")
                pos += 1
            continue
        if c.startswith((", ", ". ")) and out and out[-1] == " ":
            out.pop()
            pos -= 1
        if c in ("!", "?", ".", ",", ";", ":", "...") and out and out[-1] == " " and t.kind in ("punct", "other"):
            prev_raw = raw[max(0, t.start - 1):t.start]
            if not prev_raw.isspace():                  # the space came from a removed token: no space before a mark
                out.pop()
                pos -= 1
        if t.kind != "space":
            segs.append((pos, pos + len(c), t.start, t.end))
        out.append(c)
        pos += len(c)
    text = "".join(out).strip()
    lead = len("".join(out)) - len("".join(out).lstrip())
    if lead:
        segs = [(a - lead, b - lead, r0, r1) for a, b, r0, r1 in segs]
    return text, segs


def _is_verb(w: str) -> bool:
    from . import assertion as AS
    from . import intent as I
    return bool(w) and (AS._verb(w) is not None or AS._verb(I._base3(w)) is not None)


def _stars(text: str) -> str:
    """Asterisks inside a sentence are emphasis and go ("I *attack* him"); a stage direction before or after the sentence
    stays for the engine ("*grins* I attack"); a whole line "*I attack him*" is that sentence."""
    if "*" not in text:
        return text
    m = re.fullmatch(r"\s*\*([^*]+)\*\s*", text)
    if m and re.match(r"(?i)i\b", m.group(1).strip()):
        return m.group(1).strip()

    def emph(mm: re.Match) -> str:
        before, after = text[:mm.start()], text[mm.end():]
        inside = re.search(r"[A-Za-z0-9',][\s]*$", before) and not _SENT_END.search(before)
        if inside and re.match(r"\s*[A-Za-z0-9',]", after) and not re.match(r"\s*[.!?;:]", after):
            return mm.group(1)                          # inside a sentence: emphasis
        head = (re.findall(r"[A-Za-z']+", mm.group(1)) or [""])[0].lower()
        if inside and not _is_verb(head):
            return mm.group(1)                          # closing a sentence, and no stage direction ("I attack *him*.")
        return mm.group(0)
    return _STAR.sub(emph, text)
