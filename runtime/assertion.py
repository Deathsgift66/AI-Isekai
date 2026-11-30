"""Shared assertion reader (phase 62): who does what, and is the player really doing it.

A pure, deterministic, standard-library clause reader. Modules that match a word in the player's line
ask it three things before they act: which clause carries the match (`clause_of`), whether that clause is
the player's own plain commitment (`committed`/`verdict`), and what the verb's object, beneficiary and noun
head are (`object_of`, `beneficiary_of`, `head_noun`). `amount` is the one tokeniser for coin sums.

The reader can only VETO or DOWNGRADE a module's reading, never grant one: "act" means the clause is the
player's own affirmative, unhedged, unconditional, non-question, non-quoted, non-reported, non-retracted
present/future/imperative statement; "no" means the player explicitly is not doing it; "ask" means the
reader is not sure (hedge, question, conditional, wish, sarcasm marker, unparseable): say what to type.

Design (published, not per phrase): exact-span tokens with contractions normalised and a map back to the
original span; clause segmentation at hard boundaries; NegEx/ConText style cues (negation, hedge/modal,
conditional, hypothetical/wish, question, report, sarcasm marker, retraction) from `assertion_rules.json`,
each with a scope that ends at termination words; subject, tense and verb lemma per clause.
The rules live beside the module, not in rules/, because intent.lexicon() reads every rules/*.json as
English vocabulary and these cue lists must not leak into the typo vocabulary.
"""
from __future__ import annotations

import json
import contextvars
import functools
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

VERSION = "assertion-1"

_R = json.loads(Path(__file__).with_name("assertion_rules.json").read_text(encoding="utf-8"))


def _ws(key):
    return frozenset(_R[key].split())


def _phrases(key):
    tab = {}
    for ph in _R[key].split("|"):
        w = tuple(ph.split())
        if w:
            tab.setdefault(w[0], []).append(w)
    for v in tab.values():
        v.sort(key=len, reverse=True)
    return tab


def _pmap(key):
    out = {}
    for item in _R[key].split():
        a, b = item.split(":")
        out[a] = b
    return out


def _m(tab, ws, i):
    """Words consumed by the longest phrase of `tab` starting at ws[i], else 0. An adverb inside a phrase
    ("I quickly think") does not break it."""
    for ph in tab.get(ws[i], ()):
        j, k, n = i, 0, len(ph)
        while k < n:
            if j >= len(ws):
                break
            if ws[j] == ph[k]:
                j += 1
                k += 1
            elif k > 0 and _noise(ws[j]):
                j += 1
            else:
                break
        if k == n:
            return j - i
    return 0


CONTR = {k: v.split() for k, v in _R["contractions"].items()}
IS_S = _ws("is_s")
FILLERS = _ws("fillers")
ADVERBS = _ws("adverbs")
POLITE = _phrases("polite")
TERMINATORS = _ws("terminators")
ALT = _phrases("alt_starts")
COND = _phrases("cond_subs")
COND_LEADS = frozenset(" ".join(p) for v in COND.values() for p in v) | {"should", "were", "had"}
TEMP = _phrases("temporal_subs")
FRAME_HEDGE = _phrases("frame_hedge")
SARC_INTERJ = _ws("sarcasm_interj")
SARC_EVAL = _ws("sarcasm_eval")
SARC_TAIL_ONLY = frozenset(_R["sarcasm_tail_only"].split("|"))
SARC_TAIL_LEAD = frozenset(_R["sarcasm_tail"].split("|"))
PAST_ADV = _phrases("past_adv")
PREP_HEADS = _ws("prep_heads")
SAME_FORM_PAST = frozenset({"cast", "hit", "cut", "put", "set", "let", "shut", "hurt", "quit", "bet", "cost", "spread",
                            "read", "burst", "thrust", "slit", "split", "shed", "rid", "lay"})
NOT_GERUND = frozenset({"nothing", "anything", "something", "everything", "morning", "evening", "building", "ceiling",
                        "wedding", "painting", "clothing", "offering", "feeling", "darling", "sibling", "pudding"})
PAREN_VERBS = frozenset({"think", "guess", "suppose", "reckon", "suspect", "believe", "hope", "say", "figure",
                         "imagine", "wonder"})
TRIGGER_LEADS = frozenset({"when", "whenever", "once", "as soon as"})
TEMP_LEADS = frozenset(" ".join(p) for v in TEMP.values() for p in v)
TEMP_NP = _ws("temporal_need_pronoun")
FRAME_HEADS = _phrases("frame_heads")
REASON = _phrases("reason_subs")
WISH = _phrases("wish_starts")
HYP = _phrases("hyp_starts")
WH = _ws("wh_words")
AUXQ = _ws("aux_q")
SUBJ_PRON = _ws("subj_pron")
PC_PRON = _ws("pc_pron")
LISTENER = _ws("listener_pron")
THIRD = _ws("third_pron") | {"which", "whose"}
DET = _ws("det")
PREP = _ws("prep")
CONJ = _ws("conj")
MODALS = _ws("modals")
AUXV = _ws("auxv")
PARTICLES = _ws("particles")
DIRECTIONS = _ws("directions")
RETRACT = _phrases("retract")
RETRACT_ALL = {tuple(p.split()) for p in _R["retract_all"].split("|")}
RETRACT_PUNCT = {tuple(p.split()) for p in _R["retract_need_punct"].split("|")}
RETRACT_STRONG = {k: [p for p in v if p not in RETRACT_PUNCT and p[0] != "or" and len(p) > 1]
                  for k, v in RETRACT.items()}
RETRACT_STRONG = {k: v for k, v in RETRACT_STRONG.items() if v}
I_MEAN_NOT = _ws("retract_i_mean_not")
NEG = _phrases("negation")
PSEUDO = _phrases("pseudo_negation")
HEDGE_NEG = _phrases("hedge_neg")
UNSURE_NEG = _phrases("unsure_neg")
NEGC = _ws("neg_complement") | {"give"}
CONTROL = _ws("control")
CONTROL_OBJ = _ws("control_obj")
CAUSATIVE = _ws("causative")
HEDGE = _phrases("hedge")
HEDGE_MODALS = _ws("hedge_modals")
COMMIT_AFTER = _phrases("modal_commit_after")
REPORT_SAY = _ws("report_say")
REPORT_SAY_COMMIT = _ws("report_say_commit")
REPORT_THINK = _ws("report_think")
REPORT_PERCEIVE = _ws("report_perceive")
REPORT_ALL = REPORT_SAY | REPORT_THINK | REPORT_PERCEIVE
REPORT_FRAMES = _phrases("report_frames")
TELL_OBJ = frozenset({"tell", "tells", "told", "assure", "assures", "assured", "warn", "warns", "warned"})
SARCASM = _phrases("sarcasm")
SARC_LEAD = _ws("sarcasm_lead")
SARC_TAIL = _phrases("sarcasm_tail")
PHR_ADJ = _phrases("phrasal_adjacent")
PHR_SEP = _phrases("phrasal_sep")
TARGET_PREPS = _ws("target_preps")
TARGET_VERBS = _ws("target_verbs")
DITRANS = _ws("ditransitive")
PERSON_OBJ = _ws("person_objects")
ROLES = _ws("roles")
BODY = _ws("body_parts")
NOT_LY = _ws("not_nounish_ly")
VERBS = _ws("verbs")
UNIT_MAP = _pmap("unit_map")
UNIT_WORDS = _ws("unit_words")
MONEY = _ws("money_words")
NUMW = {k: int(v) for k, v in _pmap("num_ones").items()}
VAGUE = _ws("vague_qty")
CONTAINERS = _ws("money_containers")              # hold money but are no quantity of it: "some purse" is a thing, "some purse of gold" is vague
FRACTION = _ws("fraction_words")
SYMBOLS = _ws("symbol_words")
ONE_NOT_AFTER = _ws("one_not_amount_after")
ONE_NOT_BEFORE = _ws("one_not_amount_before")
ED_NON = _ws("ed_nonverbs")
IRR_PAST = _pmap("irregular_past")
IRR_PP = _pmap("irregular_pp")
HEDGE_ADV = frozenset({"maybe", "perhaps", "probably", "possibly", "hopefully", "presumably"})
IRR_FORMS = {**{k: (v, "past") for k, v in IRR_PP.items()}, **{k: (v, "past") for k, v in IRR_PAST.items()}}

_TOKEN_RE = re.compile(
    r"\d+(?:[.,]\d+)*"
    r"|[^\W\d_]+(?:['’][^\W\d_]+)*(?:-[^\W\d_]+(?:['’][^\W\d_]+)*)*"
    r"|\.\.\.|…|--|[—–]|\S"
)
_DQ_OPEN = {'"', "“", "„", "«"}
_DQ_CLOSE = {'"', "”", "»"}
_SQ = {"'", "‘", "’"}
_SENT_END = {".", "!", "?"}

# ------------------------------------------------------------------ data classes


@dataclass(frozen=True)
class Clause:
    text: str
    start: int
    end: int
    subject: str            # "pc" | "listener" | "third" | "none"
    polarity: str           # "affirmed" | "negated"
    mood: str               # statement command question conditional hypothetical wish hedged
    tense: str              # present | future | past
    quoted: bool
    reported: bool
    sarcasm_marked: bool
    retracted: bool
    purpose: bool
    verbs: tuple
    unsure: bool = False
    index: int = 0
    sentence: int = 0
    _w: tuple = field(default=(), repr=False, compare=False)
    _acts: tuple = field(default=(), repr=False, compare=False)


@dataclass(frozen=True)
class Reading:
    text: str
    clauses: tuple
    unsure: bool = False
    error: str = ""
    version: str = VERSION


@dataclass(frozen=True)
class Item:
    start: int
    end: int
    text: str
    value: int | None = None        # whole count in the item's own unit
    symbol: str | None = None       # "a", "couple", "half", "all", "everything", "rest": the caller resolves it
    unit: str | None = None         # "copper" | "silver" | "gold" | None
    negative: bool = False
    zero: bool = False
    following: str = ""


@dataclass(frozen=True)
class Amount:
    items: tuple

    @property
    def multiple(self):
        return len(self.items) > 1


@dataclass(frozen=True)
class Unreadable:
    reason: str
    start: int
    end: int
    text: str


class _T:
    __slots__ = ("w", "s", "e", "q", "kind", "cap")  # q: id of the quotation the token sits in, 0 outside

    def __init__(self, w, s, e, q, kind, cap):
        self.w, self.s, self.e, self.q, self.kind, self.cap = w, s, e, q, kind, cap


class _P:
    """A clause under construction."""

    def __init__(self, toks, lead, rel):
        self.toks = toks
        self.lead = lead
        self.rel = rel
        self.strong = False
        self.term = ""
        self.quoted = False
        self.purpose = False
        self.neg_comp = False
        self.negc_head = False
        self.alt = False
        self.orf = False
        self.subj = None
        self.frame = ""
        self.sent = 0
        # results
        self.subject = "none"
        self.neg = 0
        self.hedge = False
        self.question = False
        self.cond = False
        self.cond_start = False
        self.temporal = False
        self.hyp = False
        self.wish = False
        self.command = False
        self.tense = "present"
        self.unsure = False
        self.reported = False
        self.sarcasm = False
        self.retracted = False
        self.marker = None
        self.corr = False
        self.carry = False
        self.acts = ()
        self.front_unsafe = False
        self.past_in = False
        self.carry_past = False
        self.already = False
        self.doubt_next = False
        self.verbs = ()
        self.empty = False
        self.words = []


# ------------------------------------------------------------------ tokens


def _raw(text):
    out = []
    for m in _TOKEN_RE.finditer(text):
        t = m.group()
        c = t[0]
        kind = "n" if c.isdecimal() else ("w" if c.isalpha() else "p")
        out.append((t, m.start(), m.end(), kind))
    return out


def _quote_spans(text, raw):
    spans, unbalanced = [], False
    n, i = len(raw), 0
    while i < n:
        t, s, e, kind = raw[i]
        if kind == "p" and t in _DQ_OPEN:
            j = next((j for j in range(i + 1, n) if raw[j][3] == "p" and raw[j][0] in _DQ_CLOSE), None)
            if j is None:
                spans.append((i, n - 1))
                unbalanced = True
                break
            spans.append((i, j))
            i = j + 1
            continue
        if kind == "p" and t in _SQ:
            prev = text[s - 1] if s > 0 else " "
            nxt = text[e] if e < len(text) else " "
            if (prev.isspace() or prev in "([{-—–:,;") and (nxt.isalnum()):
                for j in range(i + 1, n):
                    tj, sj, ej, kj = raw[j]
                    if kj == "p" and tj in ("'", "’"):
                        pj = text[sj - 1]
                        nj = text[ej] if ej < len(text) else " "
                        if not pj.isspace() and not nj.isalnum():
                            spans.append((i, j))
                            i = j
                            break
        i += 1
    return spans, unbalanced


def _is_base_verb_word(w):
    return w in VERBS and w not in ("back",)


def _expand(lw, nxt, prev, nxt2=""):
    if lw == "id" and nxt in ("like", "love", "rather", "better", "prefer", "say", "be", "go"):
        return ["i", "would"]
    if lw == "ill" and prev not in ("am", "is", "are", "was", "were", "be", "feel", "felt", "so", "very", "too", "fell",
                                    "looks", "look", "gets", "get", "been") and (
            _is_base_verb_word(nxt) or (prev == "" and nxt2 in ("the", "a", "an", "my", "your", "his", "her", "our", "their",
                                                                "you", "him", "them", "it"))):
        return ["i", "will"]                         # "Ill repay you"; "I am ill" is left alone
    if lw in CONTR:
        out = list(CONTR[lw])
        if lw == "ain't" and prev == "i":
            out[0] = "am"
        return out
    if lw.endswith("n't") and len(lw) > 3:
        return [lw[:-3], "not"]
    if "'" in lw:
        base, _, suf = lw.rpartition("'")
        if base:
            if suf == "ll":
                return [base, "will"]
            if suf == "re":
                return [base, "are"]
            if suf == "ve":
                return [base, "have"]
            if suf == "m":
                return [base, "am"]
            if suf == "d":
                return [base, "had" if nxt in ("been", "better") else "would"]
            if suf == "s":
                return [base, "is"] if base in IS_S else [base]
        if lw.endswith("s'"):
            return [lw[:-1]]
    return [lw]


def _normalise(text, raw, qspans):
    qid = {}
    for n, (a, b) in enumerate(qspans, 1):
        for i in range(a, b + 1):
            qid[i] = n
    out = []
    for i, (t, s, e, kind) in enumerate(raw):
        q = qid.get(i, 0)
        if kind == "w" and t.lower() == "at" and i + 1 < len(raw) and raw[i + 1][0].lower() == "once":
            out.append(_T("at", s, e, q, "x", False))        # "at once" is one adverb
            continue
        if kind == "w" and t.lower() == "once" and out and out[-1].kind == "x" and out[-1].w == "at":
            out.append(_T("immediately", s, e, q, "w", False))
            continue
        if i and "\n" in text[raw[i - 1][2]:s] and not q and not qid.get(i - 1, 0) and out and out[-1].w not in ".!?":
            pe = raw[i - 1][2]
            out.append(_T(".", pe, pe, 0, "p", False))        # a line break ends the sentence
        if kind == "p":
            out.append(_T(t, s, e, q, "p", False))
            continue
        if kind == "n":
            out.append(_T(t, s, e, q, "n", False))
            continue
        lw = t.lower().replace("’", "'")
        nxt = raw[i + 1][0].lower() if i + 1 < len(raw) else ""
        prev = out[-1].w if out and out[-1].kind == "w" else ""
        nxt2 = raw[i + 2][0].lower() if i + 2 < len(raw) else ""
        for part in _expand(lw, nxt, prev, nxt2):
            out.append(_T(part, s, e, q, "w", 2 if (len(t) > 1 and t.isupper()) else 1 if t[0].isupper() else 0))
    # polite phrases are noise: if you please, if you like ...
    ws = [(i, t.w) for i, t in enumerate(out) if t.kind in "wn" and not t.q]
    k = 0
    while k < len(ws):
        words = [w for _, w in ws[k:k + 6]]
        n = _m(POLITE, words, 0)
        if n:
            for _, (idx, _w) in zip(range(n), ws[k:k + n]):
                out[idx].kind = "x"
            k += n
        else:
            k += 1
    _permission_formulas(out)
    return out


_PERM_HEADS = frozenset({"may", "might", "please", "pleases", "mind", "trouble", "bother", "problem", "imposition", "would", "could", "kind", "like"})
_PERM_SUBJ = frozenset({"i", "you", "it", "that", "this", "we"})
_PERM_FUNC = frozenset({"at", "all", "too", "much", "really", "very", "in", "the", "least", "bit", "a", "little", "so", "not", "no", "is", "be", "are", "s", "do",
                        "does", "t", "n't", "if", "of", "to", "for", "with", "me", "us", "you", "it", "that", "this", "any", "an", "your", "my", "well", "if", "was"})


_COURTESY_DEGREE = re.compile(r"^(?:you|i|we)(?:\s+(?:d|re|m|ll|would|will|are|am|were|could|might|may|do|did|don|t|not|n't))*\s*(?:be\s+)?(?:so\s+[a-z]+(?:\s+as\s+to\b.*)?)$")
_COURTESY_INTRUDE = re.compile(r"^i(?:\s+(?:d|m|am|would|will|ll|do|not|n't|t))*\s+not\s+[a-z]+ing$")
_COURTESY_THAT = re.compile(r"^that(?:\s+(?:s|is|would|will|be|not|n't|t))*\s+(?:alright|fine|okay|ok|good|acceptable|agreeable|convenient)$")
_COURTESY_EXPERIENCER = re.compile(r"^(?:it|that|this)(?:\s+(?:s|is|would|will|was|be|not|n't|t|all|just|the|same|fine|alright|okay|ok|no|any))*\s*(?:suits?|pleases?|to|with|for)?\s*(?:to|with|for|suits?|pleases?)?\s+(?:you|me|us)$")


def is_permission(words):
    """True when the words of an if-clause (after "if") ask the listener's leave and put no condition on the world, by structure: (a) subject I,
    you or it, a permission head, and nothing but function words, negations and auxiliaries besides ("it is no trouble at all", "you don't
    mind", "I may"); (b) subject I/you, an auxiliary or copula, a degree word and one adjective, with an optional "as to ..." request
    ("you'd be so kind", "you would be so good as to serve me"); (c) it/that and an experiencer "you" ("it's all the same to you")."""
    ws = [w for x in words for w in re.findall(r"[a-z]+", x.lower().replace("n't", " not"))]
    if not ws:
        return False
    joined = " ".join(ws)
    if _COURTESY_DEGREE.match(joined) or _COURTESY_EXPERIENCER.match(joined) or _COURTESY_THAT.match(joined) or _COURTESY_INTRUDE.match(joined):
        return True
    if ws[0] not in _PERM_SUBJ or not any(w in _PERM_HEADS for w in ws):
        return False
    return all(w in _PERM_SUBJ or w in _PERM_HEADS or w in _PERM_FUNC or w in AUXV or w in MODALS for w in ws)


def _permission_formulas(toks):
    """STRUCTURE: an if-clause whose subject is I, you or it and whose only content is a permission head (may, might, please, mind, trouble,
    would, could, like ...) with function words around it names no third party and no event: "if I may", "if it is no trouble at all", "if you
    would", "if you don't mind". It asks the listener's leave and puts no condition on the world, so it is decoration (marked noise like
    the polite phrases). "If you can spare it", "if it rains", "if he agrees" carry a verb, a noun or a third party and stay conditions."""
    idx = [i for i, t in enumerate(toks) if t.kind in "wnp" and not t.q]
    pos = {i: n for n, i in enumerate(idx)}
    for n, i in enumerate(idx):
        if toks[i].kind != "w" or toks[i].w != "if":
            continue
        j, words, stop = n + 1, [], None
        while j < len(idx) and len(words) <= 9:
            t = toks[idx[j]]
            if t.kind == "p":
                stop = j
                break
            if t.kind in "wn":
                words.append((idx[j], t.w))
            j += 1
        if not words:
            continue
        if not is_permission([w for _i, w in words]):
            continue
        if True:
            for k in [i] + [ii for ii, _w in words]:
                toks[k].kind = "x"
            if stop is not None and toks[idx[stop]].w == ",":
                toks[idx[stop]].kind = "x"


# ------------------------------------------------------------------ lexicon helpers

_VERB_CACHE_MAX = 65536          # the verb memo is keyed on player words: bounded (LRU), so no stream of novel words grows it


def _verb(w):
    """(lemma, form) when `w` is a known verb form, else None. Forms: base 3sg past ing. Memoised (bounded LRU)."""
    try:
        return _verb_memo(w)
    except TypeError:                # an unhashable word: computed, never memoised (as the dict memo would have raised)
        return _verb_of(w)


def _verb_cache_size() -> int:
    return _verb_memo.cache_info().currsize


def _verb_of(w):
    r = None
    if w in IRR_FORMS:
        r = IRR_FORMS[w]
    elif w in VERBS:
        r = (w, "base")
    elif len(w) > 3:
        if w.endswith("ing") and len(w) > 4:
            st = w[:-3]
            for c in (st, st + "e", st[:-1] if len(st) > 2 and st[-1] == st[-2] else None):
                if c and c in VERBS:
                    r = (c, "ing")
                    break
        if r is None and w.endswith("ed") and w not in ED_NON:
            st = w[:-2]
            for c in (st, st + "e", w[:-1], st[:-1] if len(st) > 2 and st[-1] == st[-2] else None,
                      st[:-1] + "y" if st.endswith("i") else None):
                if c and c in VERBS:
                    r = (c, "past")
                    break
        if r is None and w.endswith("s") and not w.endswith("ss"):
            for c in (w[:-1], w[:-2] if w.endswith("es") else None, w[:-3] + "y" if w.endswith("ies") else None):
                if c and c in VERBS:
                    r = (c, "3sg")
                    break
    return r


_verb_memo = functools.lru_cache(maxsize=_VERB_CACHE_MAX)(_verb_of)


def _is_past_word(w):
    if w in IRR_FORMS and w not in ("put", "got"):
        return True
    return len(w) > 3 and w.endswith("ed") and w not in ED_NON


def _isadv(w):
    return w in ADVERBS or (w.endswith("ly") and len(w) > 4 and w not in NOT_LY)


def _noise(w):
    """An adverb that carries no cue of its own and may sit inside a phrase."""
    return _isadv(w) and w not in _CUE_ADV


_CUE_ADV = frozenset()


def _init_cue_adv():
    global _CUE_ADV
    one = set()
    for tab in (HEDGE, NEG, WISH, SARCASM, HEDGE_NEG, HYP, PSEUDO, REPORT_FRAMES, RETRACT):
        for v in tab.values():
            one.update(ph[0] for ph in v)
    one.update(HEDGE_ADV)
    _CUE_ADV = frozenset(w for w in one if w in ADVERBS or w.endswith("ly"))


_init_cue_adv()


def _ahead(S, i, k):
    out = []
    j = i
    while j < len(S) and len(out) < k:
        if S[j].kind in "wn":
            out.append((j, S[j].w))
        j += 1
    return out


def _has_content(cur):
    return any(t.kind in "wn" and t.w not in FILLERS for t in cur)


# ------------------------------------------------------------------ segmentation


def _is_dash(S, i):
    t = S[i]
    if t.w in ("\u2014", "\u2013", "--"):
        return True
    # a lone hyphen with a space on both sides
    return t.w == "-" and 0 < i < len(S) - 1 and S[i - 1].e < t.s and S[i + 1].s > t.e


def _comma_split(S, i):
    la = _ahead(S, i + 1, 3)
    if not la:
        return False
    w0 = la[0][1]
    w1 = la[1][1] if len(la) > 1 else ""
    if w0 in SUBJ_PRON and (w1 in MODALS or w1 in AUXV or w1 in ("not",) or _isadv(w1) or _verb(w1)):
        return True
    if (w0 in MODALS or w0 in AUXV) and w1 in SUBJ_PRON:
        return True
    if w0 in ("and", "but", "so", "then", "because", "if", "unless", "when", "while", "although", "though",
              "however", "yet", "since", "instead", "or", "nor"):
        return True
    ws = [w for _, w in la]
    if _m(RETRACT, ws, 0):
        return True
    if w0 == "no":
        after = S[la[0][0] + 1] if la[0][0] + 1 < len(S) else None
        if w1 in SUBJ_PRON or (after is not None and (after.w == "," or _is_dash(S, la[0][0] + 1))):
            return True
    return False


def _split(S):
    pieces = []
    cur = []
    st = {"lead": "", "rel": "main", "purpose": False, "neg_comp": False, "subj": None, "frame": "",
          "alt": False, "orf": False, "negc_head": False}

    def reset():
        st.update(lead="", rel="main", purpose=False, neg_comp=False, subj=None, frame="", alt=False,
                  orf=False, negc_head=False)

    def flush(strong=False, term=""):
        nonlocal cur
        if cur and any(t.kind in "wn" for t in cur):
            p = _P(cur, st["lead"], st["rel"])
            p.purpose, p.neg_comp, p.subj, p.frame = st["purpose"], st["neg_comp"], st["subj"], st["frame"]
            p.alt, p.orf, p.negc_head = st["alt"], st["orf"], st["negc_head"]
            p.strong, p.term = strong, term
            pieces.append(p)
            cur = []
            reset()
        elif cur and pieces:
            pieces[-1].toks.extend(cur)
            pieces[-1].strong = pieces[-1].strong or strong
            pieces[-1].term = pieces[-1].term or term
            cur = []
        elif cur:
            cur = []

    def begin(lead="", rel="main", **kw):
        reset()
        st.update(lead=lead, rel=rel, **kw)

    n = len(S)
    i = 0
    while i < n:
        t = S[i]
        if t.kind == "x":
            cur.append(t)
            i += 1
            continue
        if t.kind == "p":
            w = t.w
            if w in _SENT_END:
                cur.append(t)
                flush(True, w)
            elif w in ("...", "…"):
                cur.append(t)
                flush(False, "...")
            elif w == ";":
                cur.append(t)
                flush(True, ";")
            elif w == ":":
                cur.append(t)
                flush(False, ":")
            elif _is_dash(S, i):
                cur.append(t)
                flush(False, "-")
            elif w == ",":
                cur.append(t)
                if _has_content(cur) and _comma_split(S, i):
                    flush(False, ",")
            else:
                cur.append(t)
            i += 1
            continue
        la = _ahead(S, i, 7)
        ws = [x[1] for x in la]
        w = ws[0]
        content = _has_content(cur)

        def take(nw):
            """Append the next nw word tokens to cur and return the index after them."""
            j = la[nw - 1][0] + 1
            cur.extend(S[i:j])
            return j

        n_h = _m(HYP, ws, 0)
        if n_h and not content:
            i = take(n_h)
            continue
        # a subordinate clause without a comma ends where a new subject and verb begin:
        # "if he attacks again I will yield"
        if st["rel"] == "sub" and w in SUBJ_PRON and len(ws) > 1:
            body = [x.w for x in cur if x.kind == "w"][len(st["lead"].split()):]
            nx = ws[1]
            if (len(body) >= 2 and any(_verb(x) or x in MODALS or x in AUXV for x in body)
                    and (nx in MODALS or nx in AUXV or nx == "not" or _isadv(nx) or _verb(nx))):
                flush(False, "")
                begin("", "main")
        # report frames at the start: "they say", "i heard that"
        n_fr = _m(REPORT_FRAMES, ws, 0)
        if n_fr and not content:
            i = take(n_fr)
            if ws[:n_fr] == ["according", "to"]:       # "according to him," names the speaker
                while i < n and S[i].kind != "p" and len([x for x in cur if x.kind in "wn"]) < 6:
                    cur.append(S[i])
                    i += 1
                st["subj"] = "third"
            flush(False, "")
            begin("", "frame", frame="reported")
            continue
        # strong mid-clause retraction
        n_rs = _m(RETRACT_STRONG, ws, 0)
        if n_rs and any(t2.kind == "p" and t2.w in _SENT_END for t2 in S[i:la[min(n_rs, len(la)) - 1][0]]):
            n_rs = 0                      # a phrase never spans a full stop
        if content and n_rs:
            flush(False, "")
            begin("", "main")
            # fall through: the phrase tokens start the new piece
        content = _has_content(cur)

        tail = [x.w for x in cur if x.kind in "wn"][-2:]
        keeps_scope = (w == "yet" and tail[-1:] in (["not"], ["no"])) or (
            w == "but" and (tail == ["not", "help"] or tail[-1:] == ["not"]))     # "can't help but", "can not but"
        if w in TERMINATORS and content and not keeps_scope:
            flush(False, "")
            begin(w, "but")
            i = take(1)
            continue
        n_alt = _m(ALT, ws, 0)
        if n_alt:
            if content:
                flush(False, "")
            begin(ws[0], "alt", alt=True)
            i = take(n_alt)
            continue
        if w == "because" and len(ws) > 1 and ws[1] == "of":
            cur.append(t)
            i += 1
            continue
        n_c = _m(COND, ws, 0)
        if n_c:
            first = ws[0]
            if first in ("should", "were", "had"):
                n_c = 1
            if content:
                flush(False, "")
            begin(first if n_c == 1 else " ".join(ws[:n_c]), "sub")
            i = take(n_c)
            continue
        if w == "as" and len(ws) > 2 and ws[1] not in ("soon", "long", "if", "though", "well", "much", "many", "a", "an") and (
                (ws[1] in SUBJ_PRON and ws[1] not in PC_PRON) or _np_subject_then_verb(ws[1:])):
            if content:
                flush(False, "")
            begin("as", "sub")                            # "As the innkeeper waited, I give ...": a realised circumstance with a subject of its own
            i = take(1)
            continue
        n_t = _m(TEMP, ws, 0)
        if n_t:
            nxt = ws[n_t] if len(ws) > n_t else ""
            ok = ws[0] not in TEMP_NP or nxt in SUBJ_PRON or _np_subject_then_verb(ws[n_t:])
            if ws[0] == "once" and (nxt in ("more", "again", "upon") or (cur and cur[-1].w == "at")
                                    or (la[0][0] + 1 < n and S[la[0][0] + 1].w == ",")):
                ok = False
            if ws[0] == "since" and nxt in ("then", "now"):
                ok = False
            if ok:
                if content:
                    flush(False, "")
                begin(" ".join(ws[:n_t]), "sub")
                i = take(n_t)
                continue
        n_r = _m(REASON, ws, 0)
        if n_r:
            if content:
                flush(False, "")
            purpose = ws[0] != "because"
            begin(" ".join(ws[:n_r]), "purpose" if purpose else "sub", purpose=purpose)
            i = take(n_r)
            continue
        if w == "because":
            if content:
                flush(False, "")
            begin("because", "sub")
            i = take(1)
            continue
        if w in ("and", "or", "nor") and content:
            nx = ws[1] if len(ws) > 1 else ""
            if w == "nor":
                flush(False, "")
                begin("nor", "and")
                i = take(1)
                continue
            if nx == "then" and w == "and":
                flush(False, "")
                begin("and then", "and")
                i = take(2)
                continue
            if nx in SUBJ_PRON or (_verb(nx) and _verb(nx)[1] in ("base", "past") and nx not in DET
                                   and nx not in PREP and nx not in MODALS and nx not in AUXV
                                   and any(_verb(x.w) for x in cur if x.kind == "w")):
                if w == "or":
                    st["orf"] = True
                flush(False, "")
                begin(w, "and")
                if w == "or":
                    st["orf"] = True
                i = take(1)
                continue
            if w == "or":
                st["orf"] = True
            cur.append(t)
            i += 1
            continue
        if w == "so" and content:
            nx = ws[1] if len(ws) > 1 else ""
            if nx in SUBJ_PRON:                # "so" + a bare verb is subordinate, not coordinated
                flush(False, "")
                begin("so", "and")
                i = take(1)
                continue
        if w == "then" and content and not (cur and cur[-1].w == "back"):
            nx = ws[1] if len(ws) > 1 else ""
            if nx in SUBJ_PRON or (_verb(nx) and _verb(nx)[1] in ("base", "past")):
                flush(False, "")
                begin("then", "and")
                i = take(1)
                continue
        if w == "by" and content and len(ws) > 1 and ws[1].endswith("ing") and len(ws[1]) > 4:
            flush(False, "")
            begin("by", "means")
            i = take(1)
            continue
        rel_that = False
        if w == "that" and content and len(ws) > 1 and cur and cur[-1].w not in REPORT_ALL and cur[-1].w != "so":
            nx = ws[1]
            rel_that = nx in MODALS or nx in ("is", "was", "are", "were", "has", "had", "does", "did") or (
                _verb(nx) is not None and _verb(nx)[1] in ("3sg", "past") and nx not in SUBJ_PRON)
        if rel_that or (w in ("who", "whom", "which", "whose") and content and cur and cur[-1].w not in (
                "wonder", "know", "ask", "tell", "see", "decide", "choose")):
            flush(False, "")
            begin(w, "rel")
            i = take(1)
            continue
        if w == "to" and content and len(ws) > 1:
            nx = ws[1]
            v = _verb(nx)
            words = [x.w for x in cur if x.kind in "wn"]
            k = len(words) - 1
            while k >= 0 and (_isadv(words[k]) or words[k] == "not"):
                k -= 1
            lastw = words[k] if k >= 0 else ""
            infinitive = bool(v and v[1] == "base" and nx not in DET and nx not in PREP and nx not in SUBJ_PRON)
            if (not infinitive and nx.isalpha() and S[la[1][0]].cap != 1 and not _function_word(nx)
                    and nx not in DET and nx not in THIRD and nx not in ("him", "her", "them")):
                # scope is positional: an unknown or misspelt word after "to" is an infinitive unless the verb
                # before it takes a place or a person ("go to town", "give coin to beggar")
                takes_object = len(ws) > 2 and (ws[2] in DET or ws[2] in POSSESSIVES or ws[2] in PERSON_OBJ
                                                 or ws[2][0].isdigit())
                lastverb = next((_verb(x)[0] for x in reversed(words) if _verb(x)), None)
                infinitive = lastw in NEGC or lastw in CONTROL or (
                    lastverb is not None and (takes_object or "to" in words or lastverb not in PREP_HEADS))
            if infinitive:
                kind = None
                subj = None
                if lastw in NEGC or (k >= 1 and (words[k - 1], words[k]) == ("give", "up")) or "too" in words:
                    kind = "neg"
                elif lastw in CONTROL:
                    kind = "ctrl"
                else:
                    # object control: tell/ask/want/... + person + to V
                    ob = None
                    for b in (1, 2):
                        if k - b >= 0 and words[k - b] in CONTROL_OBJ:
                            mid = words[k - b + 1:k + 1]
                            if len(mid) == 1 and (mid[0] in PERSON_OBJ or mid[0] in ROLES or mid[0] in THIRD):
                                ob = mid[0]
                            elif len(mid) == 2 and mid[0] in DET and mid[1] in ROLES:
                                ob = mid[1]
                            elif len(mid) == 1 and cur and cur[-1].cap:
                                ob = mid[0]
                            lem = words[k - b]
                            if ob is not None:
                                subj = "pc" if ob in ("me", "us") else ("listener" if ob == "you" else "third")
                                kind = "obj"
                                st["frame"] = "say" if lem in REPORT_SAY else ""
                            break
                if kind == "ctrl":
                    cur.append(t)
                    i += 1
                    continue
                if kind == "neg":
                    st["negc_head"] = True
                    flush(False, "")
                    begin("to", "comp", neg_comp=True)
                    i = take(1)
                    continue
                if kind == "obj":
                    fr = st["frame"]
                    flush(False, "")
                    begin("to", "comp", subj=subj, frame=fr)
                    i = take(1)
                    continue
                flush(False, "")
                begin("to", "purpose", purpose=True)
                i = take(1)
                continue
        if w == "without" and len(ws) > 1 and len(ws[1]) > 5 and ws[1].endswith("ing") and (
                _verb(ws[1]) or ws[1] not in NOT_GERUND):
            if content:
                flush(False, "")
            begin("without", "comp", neg_comp=True)
            i = take(1)
            continue
        # gerund complement of a stopping verb: "stop attacking", "give up fighting"
        if content and len(w) > 5 and w.endswith("ing") and (_verb(w) or w not in NOT_GERUND):
            words = [x.w for x in cur if x.kind in "wn"]
            k = len(words) - 1
            if k >= 0 and words[k] in ("from", "on"):
                k -= 1
            lastw = words[k] if k >= 0 else ""
            if (lastw in NEGC and lastw not in ("give", "too", "afraid", "scared", "unwilling", "unable", "reluctant",
                                                "forget", "forgets", "forgot")) or (
                    k >= 1 and (words[k - 1], words[k]) == ("give", "up")):
                st["negc_head"] = True
                flush(False, "")
                begin("", "comp", neg_comp=True)
                cur.append(t)
                i += 1
                continue
        # causative: let/make/have/help him VERB
        if w in CAUSATIVE and content and len(ws) > 2 and ws[1] in ("him", "her", "them", "it", "you") and (
                _verb(ws[2]) and _verb(ws[2])[1] == "base"):
            i = take(1)
            flush(False, "")
            begin("", "comp")
            continue
        cur.append(t)
        i += 1
        # speech / cognition verb followed by a clause
        if w in REPORT_ALL and not (i < n and S[i].w == ":") and not (st["rel"] == "sub" and i < n and S[i].w == ",") \
                and not (w in ("thought", "thoughts") and len(cur) > 1 and cur[-2].w == "second") \
                and not (len(cur) > 2 and frame_lead([t.w for t in cur[:4]])) \
                and not (len(cur) > 1 and (cur[-2].w in DET or cur[-2].w in POSSESSIVES)):      # "the answer", "their reply": a noun, not a verb of saying    # "On second thought," takes the last deed back   # "Since she answered, I buy": the reason ends at its comma
            la2 = _ahead(S, i, 6)
            ws2 = [x[1] for x in la2]
            k = 0
            if w in TELL_OBJ and ws2 and ws2[0] in PERSON_OBJ:
                k = 1
            that = k < len(ws2) and ws2[k] == "that"
            if that:
                k += 1
            while k < len(ws2) and ws2[k] in FILLERS and ws2[k] not in SUBJ_PRON:
                k += 1
            if k < len(ws2):
                c0 = ws2[k]
                c1 = ws2[k + 1] if k + 1 < len(ws2) else ""
                clause_ok = (c0 in SUBJ_PRON and (c1 in MODALS or c1 in AUXV or c1 == "not" or _isadv(c1) or _verb(c1))
                             ) or (that and c0 not in PREP and c0 not in CONJ)
                hyp = w == "say" and not _has_content(cur[:-1]) and c0 in PC_PRON
                if clause_ok and not hyp:
                    # the head keeps its object, "that" and fillers; the content starts at its own first word
                    j = la2[k][0]
                    cur.extend(S[i:j])
                    flush(False, "")
                    begin("", "frame", frame=w)
                    i = j
                    continue
    flush(False, "")
    return pieces


# ------------------------------------------------------------------ clause analysis


TIME_ADV = frozenset({"yesterday", "today", "tomorrow", "tonight", "later", "earlier", "afterwards", "meanwhile",
                      "eventually", "formerly", "previously", "recently"})
TIME_HEAD = frozenset({"last", "next", "this", "that"})
TIME_NOUN = frozenset({"night", "week", "month", "year", "morning", "evening", "time", "day", "winter", "summer",
                       "spring", "autumn"})


def _past_kind(words):
    """"past" for a past-time adverbial anywhere in the clause, "already" for that word alone, else None."""
    kind = None
    n = len(words)
    for i, w in enumerate(words):
        if _m(PAST_ADV, words, i):
            return "past"
        if w == "last" and i + 1 < n and words[i + 1] in TIME_NOUN:
            return "past"
        if w == "before" and (i == n - 1 or (i >= n - 3 and words[i + 1] not in SUBJ_PRON and words[i + 1] not in DET)):
            return "past"
        if w == "already":
            kind = "already"
    return kind


def _only_time(words):
    """True when the words are nothing but fillers and past-time adverbials ("Back then", "Last week")."""
    i, n = 0, len(words)
    seen = False
    while i < n:
        ln = _m(PAST_ADV, words, i)
        if ln:
            i += ln
            seen = True
        elif words[i] == "once" and (i == 0 or words[i - 1] != "at"):
            i += 1
            seen = True
        elif words[i] in FILLERS or words[i] in ("then", "once", "at", "the", "back"):
            i += 1
        elif words[i] == "last" and i + 1 < n and words[i + 1] in TIME_NOUN:
            i += 2
            seen = True
        elif words[i] in TIME_ADV or words[i] == "already":
            i += 1
            seen = seen or words[i - 1] != "already"
        else:
            return False
    return seen


def _skipfill(words, cm, k):
    n = len(words)
    while k < n:
        w = words[k]
        if w == "at" and k + 1 < n and words[k + 1] == "once":
            k += 2
            continue
        if w == "back" and k + 1 < n and words[k + 1] == "then":
            k += 2
            continue
        if w == "i" and k + 2 < n and words[k + 1] == "mean" and words[k + 2] in SUBJ_PRON:
            k += 2                          # "I mean, I yield": a self-correction opener
            continue
        if w in FILLERS or w in TIME_ADV:
            k += 1
            continue
        if w in TIME_HEAD and k + 1 < n and words[k + 1] in TIME_NOUN:
            k += 2
            continue
        # vocative: a short non-verb, non-pronoun run closed by a comma, with more words after it
        if (k + 1) in cm or (k + 2) in cm or (k + 3) in cm:
            end = next(x for x in (k + 1, k + 2, k + 3) if x in cm)
            run = words[k:end]
            if end < n and all(x not in SUBJ_PRON and x not in MODALS and x not in AUXV and x not in DET
                               and x not in WH and x not in PREP and x not in CONJ and not _verb(x)
                               and x not in ("not", "never", "no", "maybe", "perhaps") for x in run):
                k = end
                continue
        break
    return k


def _subject(words, caps, k):
    """Return (subject, index_after_subject, imperative)."""
    n = len(words)
    i = k
    while i < n and (_isadv(words[i]) or words[i] in ("not", "never", "and", "but") or words[i] in HEDGE_ADV):
        i += 1
    if i >= n:
        return "none", i, False
    t = words[i]
    nx = words[i + 1] if i + 1 < n else ""
    if t in PREP and t not in ("up", "down", "off", "out", "back", "away", "aside", "forward", "ahead", "to", "of"):
        # a fronted prepositional phrase ("In an imaginary world I accept"): the subject comes after it
        for j in range(i + 1, min(n - 1, i + 8)):
            if words[j] in PC_PRON:
                return "pc", j + 1, False
        return "none", i, False
    if (t in MODALS or t in AUXV) and nx in SUBJ_PRON and i > k and words[i - 1] in ("never", "not", "once", "seldom", "rarely", "hardly"):
        return ("pc" if nx in PC_PRON else "listener" if nx == "you" else "third"), i + 2, False   # "Never will I yield"
    if t in PC_PRON:
        return "pc", i + 1, False
    if t == "let" and nx in ("us", "me"):
        return "pc", i + 2, True
    if t in LISTENER:
        return "listener", i + 1, False
    if t == "no" and nx in ("one", "guard", "man", "woman", "person"):
        return "third", i + 2, False
    if t in THIRD or t in ("him", "her", "them"):
        return "third", i + 1, False
    if t in REPORT_SAY and _is_past_word(t) or t in ("says", "asks", "asked"):
        return "third", i + 1, False  # "...," said the guard
    if t in DET:
        return "third", i + 1, False
    v = _verb(t)
    is_mod_next = nx in MODALS or nx in AUXV or (_verb(nx) is not None and _verb(nx)[1] in ("3sg", "past") and nx not in AUXV)
    if v is not None and v[1] == "base":
        if is_mod_next and not (nx in AUXV and nx in ("do", "does", "did")):
            return "third", i + 1, False
        if caps[i] and nx and (_verb(nx) and _verb(nx)[1] in ("3sg", "past")):
            return "third", i + 1, False
        return "pc", i, True
    if v is not None and v[1] in ("3sg", "past", "ing"):
        return "none", i, False
    if t in MODALS or t in AUXV:
        return "none", i, False
    # unknown word
    if is_mod_next or (nx in ("is", "was", "has", "says", "said")):
        return "third", i + 1, False
    if nx in ("and", "or") and i + 2 < n and words[i + 2] in PC_PRON and t not in PC_PRON and t not in ("you",):
        return "pc", i + 3, False       # "Mara and I attack": the player is among the doers
    if t == "me" and nx == "and" and i + 2 < n:
        return "pc", i + 3, False
    if nx in ("and", "or") and i + 2 < n and words[i + 2] not in SUBJ_PRON and _verb(words[i + 2]) is None \
            and not _function_word(words[i + 2]) and words[i + 2] not in DET:
        return "third", i + 3, False    # "mara and bob hide"
    if (not caps[i] and i + 1 < n and caps[i + 1] and nx.isalpha() and not _function_word(t) and nx not in PC_PRON and nx not in DET
            and not (i + 2 < n and _verb(words[i + 2]) is not None and _verb(words[i + 2])[1] in ("3sg", "past"))):
        return "pc", i, True            # an unknown lowercase word before a name opens an order: "slap Nasdaet", "thump Tid"
    if caps[i] and nx and not (nx in DET or nx in PERSON_OBJ or nx in PREP or nx in PC_PRON or nx[0].isdigit()):
        return "third", i + 1, False    # a name: "Mara and Bob yield"
    if not nx:
        return "pc", i, True
    if nx in DET or nx in PERSON_OBJ or nx in PREP or nx in THIRD or nx in PC_PRON or nx.isdigit() or nx[0].isdigit():
        return "pc", i, True
    return "none", i, False


def _analyse(p, prev, pieces):
    toks = p.toks
    words, caps, cm, spans = [], [], set(), []
    for t in toks:
        if t.kind in "wn":
            words.append(t.w)
            caps.append(t.cap)
            spans.append((t.w, t.s, t.e))
        elif t.kind == "p" and t.w == ",":
            cm.add(len(words))
    p.words = spans
    n = len(words)
    if n > 40:
        p.unsure = True
    L = len(p.lead.split()) if p.lead else 0
    if p.lead in ("should", "were", "had") or p.rel == "rel":
        L = 0
    if p.rel == "comp" and p.lead == "" and p.subj is None and p.neg_comp:
        L = 0
    # retraction marker at the start
    k = 0
    for start in ({0, L} if L else {0}):
        kk = _skipfill(words, cm, start) if start else _skipfill(words, cm, 0)
        if kk < n:
            ln = _m(RETRACT, words, kk)
            if ln:
                ph = tuple(words[kk:kk + ln])
                if ph == ("i", "mean")[:ln] or ph == ("i", "mean"):
                    nxt = words[kk + ln] if kk + ln < n else ""
                    if nxt in I_MEAN_NOT:
                        ln = 0
                if ln and ph in RETRACT_PUNCT:
                    # needs punctuation, a dash or a stop right after (or the end of the piece)
                    after = kk + ln
                    tok_after_comma = after in cm or after >= n or p.term in (":", "-", ",", ".", "!", "?", "...", ";")
                    if ph == ("no", "no") or ph == ("make", "that"):
                        tok_after_comma = True
                    if ph == ("i", "mean") and words[after:after + 1] and words[after] in ("i", "we"):
                        tok_after_comma = True                # "..., I mean I wallop him": a new clause of the player's own
                    if not tok_after_comma:
                        ln = 0
                if ln:
                    p.marker = "all" if ph in RETRACT_ALL else "prev"
                    k = kk + ln
                    while k < n and words[k] in ("no", "wait", "sorry", "oh", "uh", "um", "hmm", "ah", "hold", "on"):
                        k += 1            # "no no no, wait, I yield"
                    break
    if p.marker is None and prev is not None and words[:2] == ["i", "mean"] and (2 in cm or words[2:3] in (["i"], ["we"])) and words[2:3] != ["it"]:
        p.marker = "prev"                  # "..., I mean, I wallop him" / "..., I mean I wallop him": the filler skip would swallow the marker
        k = 2
    if p.marker is None:
        # a bare leading "no," retracts a previous clause; with nothing before it, it only marks doubt
        kk = _skipfill(words, cm, L)
        if kk < n and words[kk] == "no" and ((kk + 1) in cm or (kk + 1 == n and p.term in (":", "-", "\u2014", "\u2013"))):
            if prev is not None:
                p.marker = "prev"
                k = kk + 1
            else:
                p.doubt_next = True
                k = kk + 1
        else:
            k = L
    k_front = k
    k = _skipfill(words, cm, k)
    if k >= n > 0 and p.marker is None and words[n - 1] in VERBS and not p.doubt_next:
        k = n - 1                 # "Look": a filler that is also the verb
    scan0 = k
    if (p.marker is not None or p.doubt_next) and k >= n:
        p.empty = True
        return
    if n and not p.quoted and p.marker is None and p.term in (",", ":", "") and (
            _only_time(words) or ((k >= n or words[k:] == ["once"]) and (_past_kind(words) == "past" or "once" in words))):
        p.empty = True            # "Back then," / "Last week,": the time frames the clause that follows
        p.carry_past = True
        return
    rest = [x for x in words[k:] if x not in FILLERS]
    if rest and len(rest) <= 2 and all(x in HEDGE_ADV for x in rest):
        p.empty = True            # "Maybe yes," doubts whatever comes next
        p.hedge = True
        return
    if (p.term == "," and 0 < n - k <= 3 and not p.quoted and p.rel == "main"
            and _front_safe(words[k_front:], caps[k_front:], {c - k_front for c in cm} | {n - k_front})
            and all(x not in SUBJ_PRON and x not in MODALS and x not in AUXV and x not in DET and x not in WH
                    and x not in PREP and x not in CONJ and _verb(x) is None and not _isadv(x)
                    and x not in ("not", "never", "no", "maybe", "perhaps") for x in words[k:])):
        p.empty = True  # a vocative: "Mara,"
        return
    # start-of-clause moods
    for start in {0, L, k}:
        if start < n and _m(WISH, words, start) and words[start + 2:start + 3] != ["to"]:
            p.wish = True
    ln = _m(HYP, words, k) if k < n else 0
    if ln:
        p.hyp = True
        k += ln - (1 if words[k + ln - 1] in SUBJ_PRON else 0)
    if p.rel == "sub" and p.lead in COND_LEADS:
        p.cond_start = True
        p.cond = True
    if p.rel == "sub" and p.lead in TEMP_LEADS:
        p.temporal = True
        p.cond = True
    # questions: wh-word or auxiliary inversion
    ksub = k
    if k < n:
        w0 = words[k]
        w1 = words[k + 1] if k + 1 < n else ""
        w2 = words[k + 2] if k + 2 < n else ""
        if w0 in WH and not (w0 == "when" and w1 in SUBJ_PRON):
            p.question = True
            if w1 in AUXQ:
                ksub = k + 2
            else:
                ksub = k
        elif w0 in AUXQ and (w1 in SUBJ_PRON or w1 == "one" or (w1 == "not" and w2 in SUBJ_PRON)):
            p.question = True
            ksub = k + (2 if w1 == "not" else 1)
        elif w0 in AUXQ and w1 in DET and w0 in ("is", "are", "was", "were", "do", "does", "did", "will", "would", "can", "could"):
            p.question = True
            ksub = k + 1
    # subject
    if p.subj is not None and (ksub >= n or words[ksub] not in SUBJ_PRON and words[ksub] not in DET):
        subject, si, imp = p.subj, ksub, False
        if ksub < n and (words[ksub] in THIRD or words[ksub] in PERSON_OBJ):
            si = ksub + 1
    else:
        subject, si, imp = _subject(words, caps, ksub)
    if p.question and ksub == k and k < n and words[k] in WH and subject in ("pc",) and imp:
        subject = "third"
    if p.alt or p.rel in ("comp", "means") or p.purpose:
        if subject == "none" or (imp and p.rel in ("comp", "means", "purpose", "alt")):
            subject, imp = "inherit", False
    elif p.rel == "and" and (subject == "none" or imp):
        # elided subject after a coordinator inherits the previous clause's
        if prev is not None and prev.subject not in ("none",):
            subject, imp = "inherit", False
    elif p.rel == "but" and (subject == "none" or imp) and prev is not None and prev.subject != "none":
        subject, imp = "inherit", False
    if subject == "inherit":
        subject = prev.subject if prev is not None else "none"
        p.command = prev.command if prev is not None else False
    p.subject = subject
    if imp and subject == "pc":
        p.command = True
    if subject == "pc" and not p.question and not p.quoted and not (si >= 2 and words[si - 2] in ("and", "or")):
        end = si if imp else si - 1
        if imp and si >= 2 and words[si - 2] == "let":
            end = si - 2
        if end > k_front and words[end - 1] in MODALS | AUXV and any(
                x in ("no", "never", "not", "nor", "neither", "seldom", "rarely", "hardly", "nowhere") for x in words[k_front:end]):
            end = k_front                       # "Never will I yield", "Under no circumstances will I yield"
        if end > k_front and not _front_safe(words[k_front:end], caps[k_front:end], {c - k_front for c in cm}):
            p.front_unsafe = True   # fronted material outside the safe-opener whitelist: ask
    # auxiliary / modal region after the subject
    aux = []
    i = si
    going = False
    while i < n:
        w = words[i]
        if _isadv(w) or w == "not" or w == "never":
            i += 1
        elif w in MODALS or w in AUXV:
            if w == "had" and i + 1 < n and words[i + 1] == "better":
                aux.append("had_better")
                i += 2
                continue
            aux.append(w)
            i += 1
        elif w == "going" and i + 1 < n and words[i + 1] == "to":
            going = True
            aux.append("going_to")
            i += 2
        elif w == "about" and i + 1 < n and words[i + 1] == "to":
            going = True
            aux.append("going_to")
            i += 2
        else:
            break
    main_i = i
    main = words[main_i] if main_i < n else ""
    p.acts = _act_spans(words, spans, main_i, aux, cm)
    # tense
    tense = "present"
    ppast = _is_past_word(main) if main else False
    if "will" in aux or "shall" in aux or "going_to" in aux or "would" in aux:
        tense = "future"
    if "was" in aux or "were" in aux or "did" in aux or "had" in aux:
        tense = "past"
    elif ("have" in aux or "has" in aux) and main and main not in ("to", "got") and (
            ppast or main == "been" or main in SAME_FORM_PAST or _verb(main) is not None):
        tense = "past"                  # "I have cast fireball": done already; "I have to / I've got to X" is obligation
    elif aux and aux[-1] in ("am", "is", "are", "be", "been", "being") and not ("have" in aux):
        tense = "present" if tense != "future" else tense
    elif main and ppast and subject in ("pc", "listener", "third") and not (aux and aux[-1] in ("am", "is", "are", "be", "been", "being")):
        tense = "past"
    if main == "used" and main_i + 1 < n and words[main_i + 1] == "to":
        tense = "past"
    if p.rel in ("comp", "means") and prev is not None and p.subject == prev.subject and tense == "present" and not aux:
        tense = prev.tense if not (main and ppast) else tense
    if p.rel == "and" and not aux and tense == "present" and prev is not None and imp is False and p.subject == prev.subject:
        tense = prev.tense
    pk = _past_kind(words) or ("past" if p.past_in else None)
    if pk and tense == "present" and subject in ("pc", "listener", "third") and not p.question:
        if pk == "past":
            tense = "past"
        elif main in SAME_FORM_PAST or (main_i + 1 < n and words[main_i] in SAME_FORM_PAST):
            tense = "past"
        else:
            pk = "already"
    p.tense = tense
    p.already = pk == "already" and tense == "present"
    # passive with a modal and a pc subject: the pc is not the doer
    if subject == "pc" and aux and aux[-1] in ("be",) and any(a in MODALS for a in aux) and main and _is_past_word(main):
        p.unsure = True
    # modal hedges
    hedge = False
    neg_absorbed = set()
    j = si
    while j < main_i:
        w = words[j]
        if w in HEDGE_MODALS or w == "would":
            j2 = j + 1
            while j2 < n and _isadv(words[j2]):
                j2 += 1
            nxt_not = j2 < n and words[j2] in ("not", "never")
            if nxt_not:
                if w in ("may", "might"):
                    hedge = True
                    neg_absorbed.add(j2)
                # "can not", "would never", "should not": the modal is absorbed into the negation (cue scan)
            elif w == "would":
                if not _m(COMMIT_AFTER, words, j):
                    hedge = True
            else:
                hedge = True
        elif w == "had_better":
            hedge = True
        j += 1
    if "had_better" in aux:
        hedge = True
    # cue scan: negation, hedge phrases, wish phrases
    neg = 0
    last_neg = None
    i = scan0
    while i < n:
        ln = _m(PSEUDO, words, i)
        if ln and words[i] == "not" and words[i + 1] in ("only", "just", "merely") and not p.corr:
            ln = 0                  # "can't just run" is a plain negation unless a "but also" follows
        if ln:
            i += ln
            continue
        ln = _m(HEDGE_NEG, words, i)
        if ln:
            hedge = True
            i += ln
            continue
        ln = _m(UNSURE_NEG, words, i)
        if ln:
            p.unsure = True
            i += ln
            continue
        if i in neg_absorbed:
            i += 1
            continue
        ln = _m(NEG, words, i)
        if ln:
            w = words[i]
            if w == "not" and i + 1 < n and (words[i + 1] in DET or words[i + 1] in POSSESSIVES or words[i + 1] in ROLES) and (
                    (i in cm and i > scan0) or (i == scan0 and (i + 1) not in cm and p.term == ":")):
                i += ln                 # "I punch the stallholder, not the drover": the contrast names the wrong person, it negates no act
                continue
            if w == "nor" and neg > 0:
                i += ln
                continue
            if p.negc_head and w in NEGC:
                i += ln
                continue
            if w == "no" and i + 1 < n and words[i + 1] == "wait":
                i += ln
                continue
            if w == "no" and i in cm and i > scan0 and i + 1 < n and not any(x in SUBJ_PRON or x in MODALS or x in AUXV or x in NEG_WORDS_ALL for x in words[i + 1:]):
                i += ln                 # "I give Tasa 2 copper, no strings.": a trailing "no <noun>" is an aside about the deed, no refusal of it
                continue
            between = words[last_neg + 1:i] if last_neg is not None else []
            coordinated = (any(x in ("and", "or") for x in between)
                           and all(x in ("and", "or", "will", "would", "can", "could", "do", "does", "did", "shall",
                                         "should", "must", "may", "might", "ever") for x in between))
            if not coordinated:
                neg += 1        # "do not and will not" is one refusal
            last_neg = i
            i += ln
            continue
        ln = _m(HEDGE, words, i)
        if ln:
            hedge = True
            i += ln
            continue
        ln = _m(WISH, words, i)
        if ln:
            if not (words[i:i + ln] == ["i", "wish"] and words[i + ln:i + ln + 1] == ["to"]):
                p.wish = True           # "I wish to rest" is a formal "I want to rest"; "I wish I could" is a wish
            i += ln
            continue
        i += 1
    if p.neg_comp:
        neg += 1
        if prev is not None and prev.neg and prev.rel != "but":
            p.unsure = True
    if p.alt:
        neg += 1
    p.neg = neg
    if neg >= 2:
        p.unsure = True
    p.hedge = hedge or p.already or p.front_unsafe
    # inherit the scope of a coordinated clause with an elided subject
    if p.rel in ("and", "means", "comp") and prev is not None and (p.subject == prev.subject):
        elided = (si == ksub or si == scan0) and (subject_elided(words, ksub, si))
        if elided or p.rel in ("means", "comp"):
            if prev.neg and not p.neg and p.rel != "but" and not (p.lead in ("then", "so")):
                p.neg = prev.neg
                if p.rel == "means":
                    p.unsure = True
            p.hedge = p.hedge or prev.hedge
            p.question = p.question or prev.question
            p.cond = p.cond or prev.cond
            p.hyp = p.hyp or prev.hyp
            p.wish = p.wish or prev.wish
    elif p.rel == "but" and prev is not None and p.subject == prev.subject and subject_elided(words, ksub, si):
        p.hedge = p.hedge or prev.hedge
        p.question = p.question or prev.question
        p.cond = p.cond or prev.cond
    if p.orf and p.neg == 0:
        p.hedge = True            # "run or hide" is a choice, not a commitment; "not run or hide" is a refusal
    if p.rel == "and" and prev is not None and prev.reported:
        p.reported = True
    if prev is not None and prev.term == ":" and prev.words and prev.words[-1][0] in REPORT_SAY and (
            prev.subject != "pc" or prev.tense == "past") and not p.quoted:
        p.reported = True          # "The note says: attack at dawn"
    # "they want me to run": somebody else's wish or order, not the player's act
    if p.rel == "comp" and p.subj is not None and prev is not None and prev.subject != "pc":
        p.reported = True
    # frame (reported speech / cognition content)
    if p.frame and prev is not None:
        h = prev
        f = p.frame
        if h.reported:
            p.reported = True
        h_plain = h.subject == "pc" and h.tense != "past" and h.neg == 0 and not h.reported and not (
            h.question or h.cond or h.hyp or h.wish)
        if f in REPORT_SAY_COMMIT and h_plain and not h.hedge:
            pass                    # "I swear I will repay you": the player's own commitment
        elif f in REPORT_THINK and h_plain and f not in ("doubt", "doubts", "doubted"):
            p.hedge = True          # "I think I will run": a hedge
        else:
            p.reported = True
    # verbs
    p.verbs = _verbs_of(words, si if subject != "none" else k, main_i, p)
    rest = words[scan0:]
    if prev_frame_start(rest) and p.term in (",", ":") and len(rest) <= 8:
        p.hedge = True                  # "Hypothetically," / "Picture it:" frame the clause that follows
        p.empty = True
        p.carry = True
    elif p.term == ":" and rest and not p.quoted and p.marker is None and not _only_safe_opener(rest, caps[scan0:]) \
            and not any(x in REPORT_SAY for x in rest):
        p.hedge = True                  # an unknown fronted phrase and a colon: the clause after it is not plain
        p.empty = True
        p.carry = True
    rest = words[k_front:]
    bare_imperative = (p.term in (".", "!", ";") and len(rest) >= 2 and rest[0].isalpha() and not _function_word(rest[0])
                       and (rest[1] in DET or rest[1] in POSSESSIVES
                            or (len(rest) >= 3 and rest[1] in ("to", "into", "onto", "toward", "towards", "for", "through") and rest[2] in DET)))    # "Tighten my belt.": an unknown verb and its object, by position
    if (rest and not bare_imperative and not any(x in PC_PRON for x in rest) and p.term in (",", ":", "-", "...", "!", ".", ";")
            and not p.quoted and p.rel == "main" and p.marker is None and not p.empty
            and not any(_finite(rest, i) for i in range(len(rest)))
            and not _front_safe(rest, caps[k_front:], {c - k_front for c in cm} | {len(rest)})):
        p.hedge = True              # "In an imaginary world," / "Oh, of course,": unsafe fronted material
        p.empty = True
        p.carry = True
    # a doubtful fragment ("Maybe not,") doubts the clause that follows it
    if p.subject == "none" and not p.verbs and (p.hedge or p.neg) and not p.empty and not p.quoted:
        p.empty = True
        p.carry = True
    if p.subject == "none" and not p.empty:
        p.unsure = True
    return


def subject_elided(words, ksub, si):
    """True when the clause has no subject word of its own (it began at the verb)."""
    return si <= ksub or (ksub < len(words) and (_verb(words[ksub]) is not None and words[ksub] not in SUBJ_PRON)
                          and words[ksub] not in THIRD and words[ksub] not in DET)


def _finite(ws, i):
    """A finite verb of a real clause (not a participle used as an adjective: "a borrowed moon")."""
    w = ws[i]
    if w in MODALS or w in AUXV:
        return True
    v = _verb(w)
    if v is None:
        return False
    if v[1] in ("base", "3sg"):
        return v[1] == "3sg" or i == 0 or (ws[i - 1] not in DET and ws[i - 1] not in PREP)
    return i > 0 and ws[i - 1] not in DET and ws[i - 1] not in POSSESSIVES and ws[i - 1] not in PREP and not (
        i > 1 and ws[i - 2] in DET)


INTERJ = frozenset({"oh", "ah", "ha", "wow", "hah", "pfft", "lol", "gee", "aw", "ooh", "heh", "ugh", "yay", "whoa", "haha",
                    "aha", "oho", "hmph", "huh", "eh", "bah", "meh", "tsk", "oops", "phew", "yikes", "hooray", "woo", "psst"})
UNSAFE_ADV = frozenset({"naturally", "obviously", "clearly", "definitely", "absolutely", "surely", "totally", "certainly",
                        "supposedly", "apparently", "evidently", "presumably", "hypothetically", "theoretically",
                        "honestly", "frankly", "basically", "technically", "literally", "ironically", "seriously"})
SAFE_OPEN = (FILLERS | frozenset({"agreed", "deal", "and", "but", "first", "next", "then", "sir", "madam", "friend", "mate",
                                   "pal", "boss", "chief", "lord", "lady", "thank", "thanks", "ok", "alright", "not", "never",
                                   "maybe", "perhaps", "no"})) - INTERJ
FRONT_ING_UNSAFE = frozenset(_R["front_ing_unsafe"].split())
SAFE_FRONT_PHRASES = _phrases("safe_front_phrases")
UNSAFE_SINGLES = frozenset(w for v in FRAME_HEDGE.values() for ph in v for w in ph[:1])


def _front_safe(front, caps, commas):
    """True when everything before the subject is a plain opener: accept words (yes, okay, right, sure, very well),
    a vocative (a name, a role, a short noun before a comma), a time or manner adverb or "with/without ..." phrase,
    or sequencing (first, next, then). Anything else frames the clause and makes it ask."""
    n = len(front)
    i = 0
    while i < n:
        w = front[i]
        nx = front[i + 1] if i + 1 < n else ""
        if w in INTERJ:
            return False
        if (w, nx) in (("very", "well"), ("all", "right"), ("at", "once"), ("i", "mean"), ("no", "wait"), ("wait", "no")):
            i += 2
            continue
        ln = _m(SAFE_FRONT_PHRASES, front, i)
        if ln:
            i += ln                                # "By my troth, I buy a torch": a courtesy or an oath, no frame
            continue
        ln = _m(PAST_ADV, front, i)
        if ln or (w == "last" and nx in TIME_NOUN) or w == "once":
            i += ln or 2 if w == "last" else ln or 1          # past-time frames are read by the tense rule
            continue
        if w in ("with", "without"):
            j = i + 1
            while j < n and j - i <= 3 and front[j] not in SUBJ_PRON and j not in commas:
                j += 1
            i = max(j, i + 2)
            continue
        if w.endswith("ing") and len(w) > 4 and w not in FRONT_ING_UNSAFE and w not in UNSAFE_SINGLES and (nx in ("my", "our") or _physical_complement(front[i + 1:i + 5])):
            j = i + 1
            while j < n and j not in commas:
                j += 1
            i = j                                  # "Working my fingernails under the hoop,": a manner participle on the player's own body or tool, no one else's doing
            continue
        if w in SAFE_OPEN or w in ADVERBS or w in TIME_ADV or w in ROLES:
            i += 1
            continue
        if w == "for" and "sake" in front[i + 1:i + 6] and "argument" not in front[i + 1:i + 6]:
            i += front[i + 1:i + 6].index("sake") + 2      # "For the drover's sake,": a reason given, not a frame
            continue
        if (w.endswith("ing") and len(w) > 4 and nx == "" and (i + 1) in commas and w not in UNSAFE_SINGLES
                and w not in FRONT_ING_UNSAFE and w.isalpha()):
            i += 1                                # "Yawning, I stretch": a participial manner opener, not a frame
            continue
        if _isadv(w) and w not in _CUE_ADV and w not in SARC_EVAL and w not in UNSAFE_SINGLES and w not in UNSAFE_ADV:
            i += 1
            continue
        if (caps[i] and not w.endswith(("ing", "ed", "ly")) and w not in UNSAFE_SINGLES and _verb(w) is None
                and w not in PREP and w not in DET and w not in CONJ and w not in WH and w not in MODALS):
            i += 1                                # a name
            continue
        # a lowercase vocative: up to three plain words closed by a comma ("old tam,")
        j = next((c for c in sorted(commas) if i < c <= i + 3), None)
        if j is not None and all(
                x.isalpha() and len(x) > 2 and not x.endswith(("ing", "ed", "ly")) and x not in PREP and x not in DET
                and x not in CONJ and x not in _CUE_ADV and x not in UNSAFE_SINGLES and x not in INTERJ
                and _verb(x) is None for x in front[i:j]):
            i = j
            continue
        return False
    return True


def prev_frame_start(rest):
    return bool(rest) and any(_m(FRAME_HEDGE, rest, i) for i in range(min(3, len(rest))))


def _only_safe_opener(rest, caps):
    """Words before a colon that frame nothing: adverbs of time or manner, a single name."""
    if len(rest) == 1 and (caps[0] or _isadv(rest[0]) or rest[0] in TIME_ADV):
        return True
    return all(_isadv(x) or x in TIME_ADV or x in FILLERS or x in ("at", "once", "then", "now") for x in rest)


LINKING = frozenset({"feel", "feels", "seem", "seems", "look", "looks", "become", "becomes", "get", "gets", "remain",
                     "stay", "sound", "sounds", "am", "is", "are", "be"})


def _act_spans(words, spans, main_i, aux, cm):
    """Char spans of the words that may carry the player's act: the main verb (the first word after the subject,
    auxiliaries and adverbs, or the imperative head), the verbs of a control chain ("want to rest", "try to
    open"), and the predicate after a linking verb ("I feel afraid"). Any other verb in the clause is subordinate."""
    n = len(words)
    m = main_i
    if m < n and words[m] == "to" and m + 1 < n:
        m += 1                              # "I have to run", "I ought to run"
    if m >= n:
        return ()
    idx = {m}
    if (aux and aux[-1] in ("am", "is", "are", "be")) or words[m] in LINKING:
        idx.update(range(m, min(n, m + 4)))
    while m + 2 < n and words[m] in CONTROL and words[m + 1] == "to":
        m += 2
        idx.add(m)
    if main_i > 0 and words[main_i - 1] in ("do", "does", "did", "have", "has", "had"):
        idx.add(main_i - 1)                 # "I'll do it": "do" is the verb when nothing else is
    for i in range(m + 1, n):               # "I beg you, spare me", "I take it and run": a coordinated bare verb
        v = _verb(words[i])
        takes_object = i + 1 < n and (words[i + 1] in DET or words[i + 1] in POSSESSIVES or words[i + 1] in PERSON_OBJ)
        if ((v is not None and v[1] == "base") or (v is None and takes_object and words[i].isalpha())) and (
                i in cm or words[i - 1] in ("and", "then")) and words[i] not in DET and not _function_word(words[i]):
            idx.add(i)
    for i in list(idx):
        if i + 1 < n and words[i + 1] in PARTICLES:
            idx.add(i + 1)                  # "give up", "lay down"
    return tuple((spans[i][1], spans[i][2]) for i in sorted(idx) if i < n)


def _verbs_of(words, si, main_i, p):
    n = len(words)
    out = []
    in_np = False
    i = si
    skip_to = -1
    while i < n:
        w = words[i]
        if i < skip_to:
            i += 1
            continue
        if w in DET or w in ("my", "your", "his", "her", "our", "their") or w[0].isdigit():
            in_np = True
            i += 1
            continue
        if (w in PREP and not (w in VERBS and i == main_i)) or w in CONJ or w == "to" or w in SUBJ_PRON or w in MODALS:
            in_np = False
            i += 1
            continue
        if in_np:
            i += 1
            continue
        if w in AUXV:
            nx = words[i + 1] if i + 1 < n else ""
            if (w in ("do", "does", "did", "have", "has", "had") and nx and nx not in ("not", "to", "better", "been")
                    and not _isadv(nx) and _verb(nx) is None and nx not in MODALS and nx not in AUXV
                    and i > si - 1 and nx not in PREP and nx not in CONJ):
                out.append("do" if w in ("do", "does", "did") else "have")
            i += 1
            continue
        v = _verb(w)
        if v is not None:
            lem = v[0]
            joined = _join_phrasal(words, i, lem)
            if joined:
                out.append(joined[0])
                skip_to = i + joined[1]
            else:
                out.append(lem)
            i += 1
            continue
        if (i == main_i and w.isalpha() and w not in ("not", "never", "too", "very", "so", "all", "also", "rather")
                and p.subject == "pc"
                and not any(x in ("am", "is", "are", "was", "were", "be", "been", "being") for x in words[si:main_i])):
            out.append(w[:-2] if (w.endswith("ed") and len(w) > 5) else w)
        i += 1
    # unique, order kept
    seen, res = set(), []
    for v in out:
        if v not in seen:
            seen.add(v)
            res.append(v)
    # a bare auxiliary is the verb when nothing else is
    if not res:
        for w in words[si:]:
            if w in AUXV and w not in ("do", "does", "did"):
                res.append("be" if w in ("am", "is", "are", "was", "were", "been", "be") else w)
                break
    return tuple(res)


def _join_phrasal(words, i, lem):
    """("give up", n_words_consumed) when words[i] + a particle form a known phrasal verb."""
    n = len(words)
    nx = words[i + 1] if i + 1 < n else ""
    nx2 = words[i + 2] if i + 2 < n else ""
    for ph in PHR_ADJ.get(lem, ()):
        if len(ph) == 2 and nx == ph[1]:
            return (" ".join(ph), 2)
    for ph in PHR_SEP.get(lem, ()):
        if len(ph) == 2 and nx == ph[1]:
            return (" ".join(ph), 2)
        if len(ph) == 2 and nx in PERSON_OBJ and nx2 == ph[1]:
            return (" ".join(ph), 3)
    if lem == "give" and nx == "up":
        after = nx2
        if (not after or after in CONJ or after in PREP or after in ("it", "him", "her", "them", "now", "already")
                or _isadv(after)):
            return ("give up", 2)
    return None


# ------------------------------------------------------------------ reading


def _fail_closed(text, err):
    c = Clause(text=text, start=0, end=len(text), subject="none", polarity="affirmed", mood="hedged", tense="present",
               quoted=False, reported=False, sarcasm_marked=False, retracted=False, purpose=False, verbs=(),
               unsure=True, index=0, sentence=0)
    return Reading(text=text, clauses=(c,), unsure=True, error=err)


def read(text):
    """Read one player line into clauses. Pure and deterministic; never raises."""
    return _read_cached(text if isinstance(text, str) else str(text))


MAX_TOKENS = 400        # a longer line is not segmented: one unsure clause, so the verdict is "ask"
MAX_CHARS = 1500


@lru_cache(maxsize=1024)
def _read_cached(text):
    try:
        return _read(text)
    except Exception as exc:  # fail closed: an unreadable line is a clarification, never an act
        return _fail_closed(text, type(exc).__name__)


_INVERTED_COND = re.compile(r"(^|[.!?;]\s+|[\"“]\s*)(should|were|had)(\s+)(?=(?:i|we|he|she|they|you|it|the|a|an|my|your|his|her|their|[A-Z][a-z]+)\b[^,;:.!?]{0,40}[,:])", re.I)


def _inverted_to_if(text):
    """STRUCTURE: a fronted clause that opens on an inverted auxiliary and its subject and closes on a comma ("Should the smith consent,
    ...", "Were he willing, ...", "Had I the coin, ...") is a conditional frame like "If the smith consent, ...". Rewritten to "If" at the
    same length (offsets keep), so the existing frame handling reads it."""
    return _INVERTED_COND.sub(lambda m: m.group(1) + ("If" + " " * (len(m.group(2)) - 2)) + m.group(3), text)


def _read(text):
    text = _inverted_to_if(text)
    if len(text) > MAX_CHARS:
        return _fail_closed(text, "")
    raw = _raw(text)
    if len(raw) > MAX_TOKENS:
        return _fail_closed(text, "")
    qspans, unbalanced = _quote_spans(text, raw)
    T = _normalise(text, raw, qspans)
    # sections: text runs and quote runs
    sections = []
    for t in T:
        if sections and sections[-1][0] == t.q:
            sections[-1][1].append(t)
        else:
            sections.append((t.q, [t]))
    pieces = []
    for qid, toks in sections:
        if qid == 0:
            pieces.extend(_split(toks))
        else:
            p = _P(toks, "", "quote")
            p.quoted = True
            pieces.append(p)
    if len(pieces) > 1 and pieces[0].term == ":" and not pieces[0].quoted:
        w0 = [t.w for t in pieces[0].toks if t.kind in "wn"]
        k0 = next((i for i, x in enumerate(w0[:3]) if x == "not"), None)      # "Mate, not the drover:": a vocative may come first
        if k0 is not None and not any(x in HEDGE_ADV or x in INTERJ for x in w0[:k0]) and 2 <= len(w0) - k0 <= 5 and w0[k0 + 1] in ("the", "my", "your", "his", "her", "their", "our"):
            pieces.pop(0)           # "Not the drover: I punch the stallholder": a contrast naming the wrong person, no doubt
    # sentence ids
    s = 0
    for p in pieces:
        p.sent = s
        if p.strong:
            s += 1
    for idx, p in enumerate(pieces):
        p.corr = idx + 1 < len(pieces) and pieces[idx + 1].lead == "but"
    prev = None
    doubt = False
    carry_hedge = False
    carry_past = False
    for idx, p in enumerate(pieces):
        p.past_in = carry_past
        _analyse(p, prev if not p.quoted else None, pieces)
        if carry_past and not p.empty:
            carry_past = False
        if p.carry_past:
            carry_past = True
        if carry_hedge and not p.empty:
            p.hedge = True
            carry_hedge = False
        if p.empty and p.hedge or p.carry:
            carry_hedge = True
        if doubt and not p.empty:
            p.unsure = p.unsure or p.neg == 0     # "No, I yield": a refusal or a correction, so ask
            doubt = False
        doubt = doubt or p.doubt_next
        prev = p if not p.quoted else prev
    _sentence_pass(pieces, text)
    clauses = []
    for idx, p in enumerate(pieces):
        clauses.append(_freeze(p, idx, text, unbalanced))
    return Reading(text=text, clauses=tuple(clauses), unsure=unbalanced or any(c.unsure for c in clauses))


def _sentence_pass(pieces, text):
    groups = {}
    for p in pieces:
        groups.setdefault(p.sent, []).append(p)
    ordered = [groups[k] for k in sorted(groups)]
    # raw "/s" sarcasm marker
    for m in re.finditer(r"(?:^|\s)/s(?=[\s.,!?;]|$)", text, re.I):
        pos = m.start()
        for p in pieces:
            if p.toks and p.toks[0].s <= pos <= p.toks[-1].e:
                p.sarcasm = True
    for m in re.finditer(r"\*\s*(?:rolls?|rolling) (?:my |his |her )?eyes[^*]*\*", text, re.I):
        for p in pieces:
            if p.toks and p.toks[0].s <= m.start() <= p.toks[-1].e:
                p.sarcasm = True
    for gi, g in enumerate(ordered):
        text_pieces = [p for p in g if not p.quoted]
        if len(text_pieces) > 1 and text_pieces[-1].question and len(text_pieces[-1].words) == 2 and text_pieces[-1].words[0][0] in AUXQ and text_pieces[-1].words[1][0] in SUBJ_PRON:
            for p in text_pieces:
                p.question = True              # "I buy the rope, do I": a tag question, with or without the mark, asks about the deed before it
        # question mark ends the sentence
        if any(t.w == "?" for p in text_pieces for t in p.toks):
            for p in text_pieces:
                p.question = True
        # conditional start spreads over the whole sentence
        if any(p.cond_start or (p.temporal and p.lead in TRIGGER_LEADS and p.subject != "pc") for p in text_pieces):
            for p in text_pieces:
                if not p.purpose:
                    p.cond = True
        if any(p.hyp for p in text_pieces):
            for p in text_pieces:
                p.hyp = True
        for i, p in enumerate(text_pieces):
            if (i and p.hedge and p.subject == "pc" and len(p.words) <= 3 and p.verbs and set(p.verbs) <= PAREN_VERBS
                    and p.rel == "main"):
                for q in text_pieces[:i]:         # "I attack, I think": the hedge covers what it trails
                    q.hedge = True
        wish_at = None
        for i, p in enumerate(text_pieces):
            if p.wish:
                wish_at = i if wish_at is None else wish_at
        if wish_at is not None:
            for p in text_pieces[wish_at:]:
                p.wish = True
        # sarcasm: explicit markers only
        sarc = any(p.sarcasm for p in text_pieces)
        allw = [w for p in text_pieces for w, _, _ in p.words]
        if any(_m(SARCASM, allw, i) for i in range(len(allw))):
            sarc = True
        if allw:
            # an interjection with an evaluative or intensifying word: "Wow, great idea, ..."
            first = next((i for i, x in enumerate(allw[:4]) if x in SARC_INTERJ), None)
            if first is not None and any(x in SARC_EVAL for x in allw[first + 1:first + 5]):
                sarc = True
            # an interjection or accept word first and an agreeing tail last: "Yeah, I'm ecstatic, sure"
            if any(x in SARC_LEAD for x in allw[:3]) and len(allw) > 2 and _tail_tag(text_pieces, SARC_TAIL_LEAD, 4):
                sarc = True
            # a trailing tag after the clause: "I accept the job, sure." (a leading "Sure," stays a plain yes)
            if _tail_tag(text_pieces, SARC_TAIL_ONLY, 3):
                sarc = True
        if sarc:
            for p in text_pieces:
                p.sarcasm = True
            only_marker = len(allw) <= 4 and all(_m(SARCASM, allw, i) for i in (0,))
            if only_marker and gi > 0:
                for p in ordered[gi - 1]:
                    if not p.quoted:
                        p.sarcasm = True
    # "Actually, I Y instead": a correction by replacement takes the deed before it back
    for idx, p in enumerate(pieces[:-1]):
        if p.marker is None and idx > 0 and p.words and p.words[0][0] == "actually" and len(p.words) <= 2:
            if any(w in ("instead", "rather") for q in pieces[idx + 1:] if q.sent == pieces[idx + 1].sent for w, _, _ in q.words):
                p.marker = "prev"
    _sentence_corrections(pieces)
    # retraction
    last_sent_pieces = []
    for idx, p in enumerate(pieces):
        if p.marker is None:
            continue
        if p.marker == "all":
            for q in pieces[:idx]:
                q.retracted = True
            continue
        # retract the previous clauses of the same sentence, else the previous sentence
        same = [q for q in pieces[:idx] if q.sent == p.sent and not q.quoted]
        if same:
            targets = same
        else:
            prev_sent = max((q.sent for q in pieces[:idx]), default=None)
            targets = [q for q in pieces[:idx] if q.sent == prev_sent] if prev_sent is not None else []
        if targets and all(not q.verbs for q in targets):         # "Actually, no: I ...": the marker pieces of this sentence take the deed of the one before back too
            prev_sent = max((q.sent for q in pieces[:idx] if q.sent < p.sent), default=None)
            if prev_sent is not None:
                targets = targets + [q for q in pieces[:idx] if q.sent == prev_sent]
        for q in targets:
            q.retracted = True
    # quotes: reported when introduced or followed by a speech verb
    for idx, p in enumerate(pieces):
        if not p.quoted:
            continue
        a = pieces[idx - 1] if idx > 0 else None
        b = pieces[idx + 1] if idx + 1 < len(pieces) else None
        if a is not None and not a.quoted and a.sent == p.sent:
            ws = [w for w, _, _ in a.words][-3:]
            if any(w in REPORT_SAY for w in ws):
                p.reported = True
        if b is not None and not b.quoted and b.sent == p.sent:
            ws = [w for w, _, _ in b.words][:4]
            if any(w in REPORT_SAY for w in ws):
                p.reported = True


def _tail_tag(text_pieces, tails, window):
    """True when the sentence ends in a comma-led tag from `tails` (one or two words) within the last `window` words."""
    toks = [t for p in text_pieces for t in p.toks if t.kind != "x"]
    while toks and toks[-1].kind == "p" and toks[-1].w in (".", "!", "?", "...", "\u2026"):
        toks.pop()
    every = [i for i, t in enumerate(toks) if t.kind in "wn"]
    idx = every[-window:]
    for pos, i in enumerate(idx):
        if i == 0 or toks[i - 1].w != "," or len(every) - len(idx) + pos < 2:
            continue                  # a tag follows the clause; a leading "Sure," does not
        for n in (2, 1):
            seq = [toks[j].w for j in idx[pos:pos + n]]
            if len(seq) == n and " ".join(seq) in tails:
                after = [toks[j].w for j in idx[pos + n:]]
                if after and (after[0] in SUBJ_PRON or after[0] in MODALS or _verb(after[0])):
                    continue          # a clause follows: the word was an opener, not a tag
                if seq == ["not"] and after and (after[0] in DET or after[0] in POSSESSIVES):
                    continue          # ", not the drover" names the wrong person; only a closing ", not!" is a sarcasm tail
                return True
    return False


def _freeze(p, idx, text, unbalanced):
    toks = [t for t in p.toks]
    start = toks[0].s
    end = toks[-1].e
    if p.quoted:
        start, end = toks[0].s, toks[-1].e
    mood = "statement"
    if p.question:
        mood = "question"
    elif p.wish:
        mood = "wish"
    elif p.hyp:
        mood = "hypothetical"
    elif p.cond:
        mood = "conditional"
    elif p.hedge:
        mood = "hedged"
    elif p.command and p.subject == "pc":
        mood = "command"
    unsure = p.unsure or unbalanced
    return Clause(
        text=text[start:end], start=start, end=end,
        subject=p.subject if p.subject in ("pc", "listener", "third", "none") else "none",
        polarity="negated" if p.neg > 0 else "affirmed",
        mood=mood, tense=p.tense, quoted=p.quoted, reported=p.reported, sarcasm_marked=p.sarcasm,
        retracted=p.retracted, purpose=p.purpose, verbs=p.verbs, unsure=unsure, index=idx, sentence=p.sent,
        _w=tuple(p.words), _acts=tuple(p.acts),
    )


# ------------------------------------------------------------------ public API


def committed(clause):
    """The player's own plain commitment: affirmed, unhedged, present/future/imperative, not quoted/reported/..."""
    return bool(
        clause.subject == "pc" and clause.polarity == "affirmed" and clause.mood in ("statement", "command")
        and clause.tense != "past" and not clause.quoted and not clause.reported and not clause.sarcasm_marked
        and not clause.retracted and not clause.purpose and not clause.unsure
    )


def clause_of(reading, start, end):
    """The clause that contains the match span [start, end); the first overlapping one if it straddles."""
    best = None
    for c in reading.clauses:
        if c.start <= start and end <= c.end:
            return c
        if best is None and c.start < end and start < c.end:
            best = c
    return best


def _clause_verdict(c):
    if c.unsure:
        return "ask"
    if c.quoted or c.retracted:
        return "no"
    if (c.reported or c.purpose) and c.mood == "hedged":
        return "no"                     # a hedge inside what somebody else said, or inside a purpose clause
    if c.mood in ("question", "conditional", "hypothetical", "wish", "hedged") or c.sarcasm_marked:
        return "ask"
    if c.reported or c.purpose:
        return "no"
    if c.subject == "none":
        return "ask"
    if c.subject != "pc":
        return "no"
    if c.polarity == "negated":
        return "no"
    if c.tense == "past":
        return "no"
    return "act"


_THIRD_SUBJ = frozenset({"he", "she", "they", "someone", "somebody", "anyone", "anybody", "everyone", "everybody", "nobody"})
_PERFECT_AUX = frozenset({"has", "have", "had", "having"})
NEG_WORDS_ALL = frozenset({"not", "never", "nor", "neither", "no", "n't"})
_JOINERS = frozenset({"and", "then", "but", "yet"})
# A clause that opens on one of these states something REAL (a reason, a circumstance, a description): it puts no condition on the deed
# ("Since he frowns", "Because he asks", "Now that he looks ready", "Seeing that he helped", "while he watches", ", which is all I owe").
# The markers that project a future or hypothetical condition (if, unless, once, when, as soon as, the moment, provided, so long as, on
# condition that, supposing, until) are not here: they stay contingent.
_REALISED_LEADS = {("since",), ("because",), ("as",), ("now", "that"), ("seeing", "that"), ("given", "that"), ("considering", "that"),
                   ("for",), ("whereas",), ("though",), ("although",), ("even", "though"), ("which",), ("who",), ("whom",),
                   ("whose",), ("so", "that"), ("in", "that")}
NONFINITE_HEADS = frozenset({"barring", "failing", "pending", "depending", "awaiting", "absent", "subject", "contingent", "dependent", "conditional", "short"})
_TRIGGER_PREV = frozenset({"moment", "second", "instant", "minute", "once", "when", "whenever", "if", "unless", "until", "till", "provided", "supposing", "assuming",
                           "should", "were", "had"})
_ADJ_FRAMES = frozenset({"absent", "contingent", "dependent", "conditional", "subject", "short"})
_FUTURE_AS = {("as", "soon"), ("as", "long"), ("as", "if"), ("as", "though")}


def _np_subject_then_verb(ws):
    """STRUCTURE: a noun phrase of its own and then a finite verb ("the stallholder counted it", "the innkeeper nods"): the words after "after",
    "before", "since" ... are a clause, not a prepositional phrase ("after the war")."""
    i = 0
    if i < len(ws) and (ws[i] in DET or ws[i] in POSSESSIVES):
        i += 1
    else:
        return False
    j = i
    while j < len(ws) and j - i < 4:
        v = _verb(ws[j])
        if j > i and (ws[j] in MODALS or ws[j] in AUXV or (v is not None and v[1] in ("past", "3sg")) or (v is None and _is_past_word(ws[j]))):
            return True                                   # an -ed word the verb list does not know is a past verb after its subject
        if v is not None and v[1] != "base" and j == i:
            return False
        j += 1
    return False



# ---- deferred time: an adjunct that places the deed AFTER now makes any irreversible deed ask ("now or later?")
_DEFER_ADV = frozenset({"tomorrow", "tonight", "later", "soon", "eventually", "someday", "sometime", "afterwards", "afterward", "shortly", "presently"})
_PART_OF_DAY = frozenset({"morning", "afternoon", "evening", "night", "weekend", "week", "month", "year", "fortnight", "season", "winter", "summer", "spring", "autumn",
                          "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "dawn", "dusk", "noon", "midday", "midnight", "sunset", "sunrise",
                          "nightfall", "sundown", "daybreak", "twilight"})
_TIME_UNIT = frozenset({"minute", "minutes", "hour", "hours", "day", "days", "week", "weeks", "month", "months", "year", "years", "moment", "moments", "while", "bit",
                        "second", "seconds", "fortnight", "morning", "evening", "afternoon", "night", "season"})
_DEFER_AFTER = frozenset({"supper", "dinner", "lunch", "breakfast", "work", "church", "mass", "prayers", "service", "sunset", "sunrise", "dark", "dawn", "dusk", "midnight",
                          "noon", "midday", "nightfall", "market", "school", "bed"})
_DEFER_AT = frozenset({"dawn", "dusk", "noon", "midnight", "midday", "sunset", "sunrise", "nightfall", "sundown", "daybreak", "twilight", "night"})
_SOON_QUANT = frozenset({"a", "an", "one", "two", "three", "four", "five", "ten", "few", "couple", "several", "half", "the", "some"})


NOW_MINUTE = contextvars.ContextVar("isekai_now_minute", default=None)    # the minute of the day the line is played at (set by the turn)


def _now_part() -> str | None:
    """The part of the day it is now, when the turn has said ("this morning" said in the morning is now, not later)."""
    m = NOW_MINUTE.get()
    if m is None:
        return None
    m %= 1440
    return "morning" if 300 <= m < 720 else "afternoon" if 720 <= m < 1020 else "evening" if 1020 <= m < 1260 else "night"


def deferred_time_spans(text):
    """STRUCTURE: char spans of the adjuncts that place the deed later than now: a deferred adverb ("later", "tomorrow", "soon"), "this/next" + a part of day or
    week, "in" + a quantity of time ("in an hour", "in a while"), "after/by/until/at/on" + a meal, a part of day or a weekday, "by and by", "before long".
    Immediate adjuncts ("now", "at once", "right away", "straight away", "today", "this instant") are not here."""
    toks = [(m.group(0).lower(), m.start(), m.end()) for m in re.finditer(r"[A-Za-z']+", text)]
    out, n = [], len(toks)
    for i, (w, a, b) in enumerate(toks):
        nx = toks[i + 1][0] if i + 1 < n else ""
        nx2 = toks[i + 2][0] if i + 2 < n else ""
        if w in _DEFER_ADV:
            st = a
            if i >= 2 and toks[i - 1][0] in ("little", "bit", "while", "much") and toks[i - 2][0] in ("a", "not", "very", "so", "too"):
                st = toks[i - 2][1]                       # "a little later", "not much later"
            out.append((st, b))
        elif w == "come" and (i == 0 or text[:a].rstrip()[-1:] in ".!?;:") and (nx in _PART_OF_DAY or nx in ("dawn", "nightfall", "sunrise", "sunset", "daybreak", "dusk", "winter", "spring", "summer", "autumn", "midsummer", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")):
            out.append((a, toks[i + 1][2]))      # "Come morning, I saddle the mare": a time that puts the deed later
        elif w == "by" and nx == "and" and nx2 == "by":
            out.append((a, toks[i + 2][2]))
        elif w == "before" and nx == "long":
            out.append((a, toks[i + 1][2]))
        elif w in ("this", "next") and nx in _PART_OF_DAY and not (w == "this" and nx == _now_part()):
            out.append((a, toks[i + 1][2]))
        elif w == "in" and (nx in _SOON_QUANT or nx.isdigit()) and (nx2 in _TIME_UNIT or (i + 3 < n and toks[i + 3][0] in _TIME_UNIT and nx2 in ("few", "couple", "good"))):
            end = toks[i + 3][2] if nx2 in ("few", "couple", "good") else toks[i + 2][2]
            out.append((a, end))
        elif w == "in" and nx == "the" and nx2 in ("morning", "evening", "afternoon") and "this" not in [t[0] for t in toks[max(0, i - 1):i]]:
            out.append((a, toks[i + 2][2]))
        elif w in ("after", "until", "till", "by") and (nx in _DEFER_AFTER or (nx == "the" and nx2 in _DEFER_AFTER)) :
            out.append((a, toks[i + 2][2] if nx == "the" else toks[i + 1][2]))
        elif w in ("by",) and nx in ("morning", "evening", "nightfall", "dusk", "noon", "midnight", "dawn"):
            out.append((a, toks[i + 1][2]))
        elif w == "at" and nx in _DEFER_AT:
            out.append((a, toks[i + 1][2]))
        elif w == "on" and nx in ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"):
            out.append((a, toks[i + 1][2]))
    return out


def restriction_lead(ws):
    """STRUCTURE: the words open a restriction that takes the deed before them back unless a condition holds: "but only if ...", "though only when ...",
    "only once ...". A restriction is a frame placed after the deed."""
    ws = [w.lower() for w in ws]
    if ws[:1] in (["but"], ["though"], ["although"], ["yet"], ["and"], ["however"]):
        ws = ws[1:]
    return ws[:1] == ["only"] and ws[1:2] in (["if"], ["when"], ["once"], ["after"], ["as"], ["while"], ["unless"], ["provided"], ["on"], ["so"])


def frame_lead(ws):
    """STRUCTURE: the words open a FRAME that puts a condition on the clause they lead or trail: a conditional or temporal-future subordinator,
    an inverted auxiliary, a closed class of conditional prepositions and adjectives (barring, failing, pending, subject to, short of, in the
    event of ...) or a stance participle ("Awaiting his word", "Depending on ...", "Hoping he nods"). A frame is never decoration: the
    reader judges it, so nothing may strip it first. A realised reason ("Seeing that he helped me") is not one."""
    ws = [w.lower() for w in ws]
    if len(ws) < 2 or _realised_lead(ws):
        return False                                      # a bare head ("Once,", "When,") is an adverb, not a frame
    if _m(FRAME_HEADS, ws, 0):
        return True
    return ws[0] in FRONT_ING_UNSAFE and len(ws) > 1          # a stance participle ("Hoping he nods,", "Expecting trouble,"); a manner participle ("Smiling warmly,") is not a frame


def _physical_complement(rest):
    """The complement of a fronted participle names a physical thing ("Grabbing the stool,", "Bracing a boot against the bench,"): a manner of the
    deed that follows, never a stance or a condition."""
    from . import things as TH
    phys = set(TH.PART_WORDS) | set(TH.CLASSES)
    return any(w in phys or w.rstrip("s") in phys or (w.endswith("'s") and w[:-2] in phys) for w in rest[:4]) and not any(w in SUBJ_PRON for w in rest[:3])


def _inanimate_result(ws):
    """The subject of an "until" clause is the deed's own object or a part of a thing ("until it cracks", "until a stave splits"): what the
    player's action itself does, no one else's doing awaited."""
    from . import things as TH
    if not ws:
        return False
    if ws[0] == "it":
        return True
    if ws[0] == "my" and len(ws) > 1:
        return True                            # "until my back cracks": the player's own body
    return ws[0] in ("a", "an", "the", "one") and len(ws) > 1 and ws[1] in (set(TH.PART_WORDS) | set(TH.CLASSES))


def _realised_lead(ws):
    if tuple(ws[:2]) in _FUTURE_AS:
        return False
    return any(tuple(ws[:len(k)]) == k for k in _REALISED_LEADS)


def _past_or_perfect(words):
    """The words state something that already happened: a past form, or a perfect ("he has paid")."""
    for k, w in enumerate(words):
        if w in _PERFECT_AUX and k + 1 < len(words):
            return True
        v = _verb(w)
        if v is not None and v[1] == "past":
            return True
    return False


def _attached_clause(text, c, prev) -> bool:
    """A clause that rides on the deed before it rather than standing as a deed: an infinitive after the deed's object ("I teach Bram to
    whittle", "I help her to stand": the content or purpose of the deed). It is judged with the deed, never on its own. An infinitive straight after a verb ("I want to attack", "I refuse to pay", "I'm going to
    buy") IS the deed under its frame, so it is never set aside."""
    ws = re.findall(r"[a-z']+", text[c.start:c.end].lower())
    if c.quoted or c.reported or not ws:
        return False
    if ws[0] == "to" and len(ws) > 1 and _verb(ws[1]) is not None and _verb(ws[1])[1] == "base" and not set(ws) & {"if", "unless", "whether", "should", "were", "had", "once", "when"}:
        pw = re.findall(r"[a-z']+", text[prev.start:prev.end].lower())
        return bool(pw) and _verb(pw[-1]) is None and pw[-1] not in SUBJ_PRON and pw[-1] not in ("it", "that", "this")
    return False                               # a while-clause of someone else's non-past doing stays a condition (test_assertion_generated, phase 62)


def _contingent(text, r, hit):
    """STRUCTURE, no opener list: besides the deed clause, the sentence holds another clause or frame that states a NON-PAST event or state
    of someone or something else, attached without and/then/but (fronted with a comma, trailing as a temporal or conditional adjunct,
    embedded after the deed's object, or an absolute/participial frame with a complement): the deed is contingent, so it asks. A past
    clause about what already happened ("Now that he has paid", "Since he asked") is a reason, not a condition; a purpose clause
    ("so he can eat") is not one either; a bare manner participle ("Smiling,") is decoration."""
    h0 = hit[0]
    hs, he = min(c.start for c in hit), max(c.end for c in hit)
    sent = [c for c in r.clauses if c.sentence == h0.sentence]
    ss, se = min(c.start for c in sent), max(c.end for c in sent)
    if any(ss <= a and b <= se for a, b in deferred_time_spans(text)):
        return True                            # "I give him 3 copper later", "This evening I attack him", "I go to the market after supper": not now
    for c in r.clauses:                        # a restriction after the deed, in this sentence or the next ("; but only if he agrees", ", though only when she nods")
        if c.start >= he and not c.quoted and not c.reported and restriction_lead(re.findall(r"[a-z']+", text[c.start:c.start + 40].lower())):
            return True
    for c in r.clauses:
        if c in hit or c.quoted or c.reported or c.retracted or c.sentence != h0.sentence:
            continue
        ws = [w for w in re.findall(r"[a-z']+", c.text.lower())]
        if c.verbs == ("be",) and ws[:1] and ws[0] in ("it", "that", "this", "there", "it's", "that's", "there's"):
            continue                           # "It's over, I yield": a state told as the reason, no event awaited
        if ws[:2] and ws[0] in ("until", "till") and c.start >= he and _inanimate_result(ws[1:4]):
            continue                           # "I stamp on the stool until it cracks": the end of the player's own action, what the deed itself does to its object (no one else's doing is awaited)
        if ws[:1] == ["to"] and c.start >= he and len(ws) > 1 and _verb(ws[1]) is not None and _verb(ws[1])[1] == "base" and "," not in c.text:
            continue                           # corrective stage 4: an infinitive after the deed ("I teach Bram to whittle", "I help her to stand") is what the deed is, or
                                               # its purpose: it has no tense of its own, so it states no event that is awaited
        if c.subject in ("third", "listener") and c.verbs and not _past_or_perfect(ws) and not _realised_lead(ws):
            if c.start >= he:
                lead = ws[0] if ws else ""
                tail = re.findall(r"[a-z']+", text[hs:he].lower())[-1:]
                if lead in _JOINERS or tail and tail[0] in _JOINERS:
                    continue
            elif c.end <= hs:
                pass
            return True
        if c.start >= he and not c.reported:
            toks = re.findall(r"[a-z']+|,", c.text.lower())
            for k in range(len(toks) - 2):                # "... to Dock Heswick the second the innkeeper accepts": a trigger of someone else's, even inside a to-phrase
                lead = toks[k:k + 2]
                if (lead in (["the", "moment"], ["the", "second"], ["the", "instant"], ["as", "soon"]) or toks[k] in ("once", "whenever", "unless", "until")) \
                        and not (toks[k] in ("until", "till") and _inanimate_result(toks[k + 1:k + 4])) and toks[k + 2:k + 3] not in (["i"], ["we"]) and toks[k + 3:k + 4] not in (["i"], ["we"]) and not _past_or_perfect(toks[k:]):
                    return True
            for k in range(len(toks)):
                if (k == 0 or toks[k - 1] == ",") and toks[k] != "," and frame_lead([t for t in toks[k:k + 6] if t != ","]):
                    inv = toks[k] in ("should", "were", "had")
                    if inv and toks[k + 1:k + 2] not in (["i"], ["we"]):
                        return True               # an inverted frame of someone else's, trailing after a comma
                    if not inv and c.subject != "pc" and not _past_or_perfect(toks[k:]):
                        return True               # a frame trailing the deed after a comma ("..., should the innkeeper balk"), whatever its words
        if c.purpose:
            continue
        if ws and c.end <= hs and (c.subject != "pc" or ws[0] in NONFINITE_HEADS) and frame_lead(ws) and not _past_or_perfect(ws):
            return True                       # a frame of someone else's (non-finite or finite), fronted (a trailing "pending whether ..." holds nothing back, by ruling): "Subject to his word,", "..., pending his answer", "Absent his consent,"
        if c.end <= hs and ws and ws[0].endswith("ing") and len(ws[0]) > 4 and c.text.rstrip().endswith(",") and not _realised_lead(ws):
            rest = [w for w in ws[1:] if not _isadv(w) and w not in PARTICLES]
            if rest and not (ws[0] not in FRONT_ING_UNSAFE and c.subject in ("pc", "none") and (rest[0] in ("my", "our") or _physical_complement(rest))):
                return True                   # "Pending his answer,", "Failing that,", "Barring trouble,": a participle with a complement
    for c in hit:                              # embedded after the deed: "... the second he nods", "... the moment Tid pays"
        ws = [(m.group(0), m.start()) for m in re.finditer(r"[A-Za-z']+", text[c.start:c.end])]
        acts = c._acts[0][1] - c.start if c._acts else 0
        low = [w.lower() for w, _p in ws]
        for k, (w, pos) in enumerate(ws):
            if pos < acts:
                continue
            named = (w[:1].isupper() and k > 0 and low[k] not in ("i", "i'm", "i'll") and low[k - 1] not in PREP and low[k - 1] not in DET
                     and not (k + 1 < len(ws) and ws[k + 1][0][:1].isupper()) and not ws[k - 1][0][:1].isupper())     # a lone name before its verb, not "Bostead Docks"
            if k > 0 and (low[k] in DET or low[k] in POSSESSIVES) and not (low[k - 1] in ("until", "till") and low[k] in ("my", "our")) and pos >= acts and (low[k - 1] in _TRIGGER_PREV or (low[k - 1] == "as" and k > 1 and low[k - 2] in ("soon", "long"))
                                                                  or (low[k - 1] == "that" and k > 1 and low[k - 2] in ("provided", "assuming", "supposing", "condition"))):
                if low[k - 1] in ("should", "were", "had"):
                    return True                    # "..., should the stallholder refuse": an inverted frame with a noun-phrase subject
                tail = low[k + 1:k + 4]
                vv = [(_verb(x) or ("", ""))[1] for x in tail]
                if any(x in MODALS or x in AUXV for x in tail[:2]) or any(f in ("3sg", "base") for f in vv) or (
                        tail and tail[0] not in PREP and tail[0] not in CONJ and tail[0] not in DET and not _isadv(tail[0])):
                    if not _past_or_perfect(tail):
                        return True                # "... the moment the stallholder walks off": a trigger with a noun-phrase subject (any word after it is its verb)
            subj = low[k] in _THIRD_SUBJ or named
            if not subj or k + 1 >= len(ws):
                continue
            if k > 0 and low[k - 1] in ("since", "because", "as", "though", "although", "whereas", "which", "who", "whom") and not (
                    low[k - 1] == "as" and k > 1 and low[k - 2] in ("soon", "long", "well")):
                continue                           # "... as he watches", "... since he frowns": a realised reason or circumstance, no condition
            nxt = low[k + 1:k + 3]
            if k > 0 and nxt and (low[k - 1] in _TRIGGER_PREV or (low[k - 1] == "as" and k > 1 and low[k - 2] in ("soon", "long"))) \
                    and nxt[0] not in PREP and nxt[0] not in CONJ and not _past_or_perfect(nxt[:2]):
                return True                        # "... the moment she balks": a trigger of someone else's, whatever the verb is (the word list may not know it)
            if any(x in MODALS or x in AUXV for x in nxt[:1]) and not _past_or_perfect(nxt[:2]):
                return True
            v = _verb(nxt[0]) if nxt else None
            if v is not None and v[1] in ("base", "3sg", "ing") and (low[k] in _THIRD_SUBJ or v[1] != "base") and not _past_or_perfect(low[k + 1:k + 3]):
                return True
    return False


CORR_WORDS = frozenset("wait no nope nah hold on hang sorry oops whoops hmm hm um uh er erm actually oh ah ahh well ok okay".split())
CORR_NEG = frozenset(("no", "nope", "nah", "oops", "whoops"))
SPEECH_HEADS = frozenset("tell say ask shout whisper yell call cry murmur mutter answer reply say".split())
REVISE = re.compile(r"^(?:(?:actually|no|nope|wait|sorry|oops|um|uh|er|erm|hmm|hm|well|ok|okay|or|rather|i mean|scratch that|make (?:it|that))\W+)*"
                    r"(?:make (?:it|that)|i mean|or rather|rather|actually|change (?:it|that) to)\W+(?:just |only )?(\d+|[a-z]+)\b(?:\s+[a-z]+)?\s*(?:instead)?\W*$", re.I)


def _sentence_corrections(pieces) -> None:
    """Corrections the punctuation took apart (corrective stage 2, 2026-11-21). The retraction phrases are read inside one piece ("no wait,
    I ..."); typed with their own stops ("I buy ale. Wait, no. I hit him instead.") they were a sentence of their own that took nothing back.
    Three shapes, each taking the PREVIOUS sentence's deed back (marker "prev" on the first piece of the correcting sentence):
      * a sentence made only of correction interjections with a no in it ("Wait, no.", "Hmm, nope.", "No, no.");
      * a sentence that ends in "instead" or "rather" after a sentence of the player's own deed ("I buy ale. I buy bread instead.");
      * a revision of the amount with no deed of its own ("Actually, make it 2.", "I mean three."): `line_cut` carries the new amount into
        the deed it revises.
    A quoted piece is the player's character speaking and is never a correction."""
    bys: dict = {}
    for p in pieces:
        if not p.quoted:
            bys.setdefault(p.sent, []).append(p)
    for s, ps in bys.items():                                # "I start for the market, but decide to stay here instead": within one sentence,
        for k, p in enumerate(ps):                           # a but/or clause of the player's own that ends in instead or rather replaces what came before
            ws = [w for w, _, _ in p.words]
            if k and p.marker is None and ws and ws[-1] in ("instead", "rather") and (p.lead in ("but", "or") or ws[0] in ("but", "or")) \
                    and p.verbs and p.subject == "pc" and any(q.verbs and q.subject == "pc" for q in ps[:k]):
                p.marker = "prev"
    order = sorted(bys)
    for k, s in enumerate(order):
        if k == 0:
            continue
        prev = bys[order[k - 1]]
        if not any(q.verbs and q.subject == "pc" for q in prev) and not any(q.retracted for q in prev):
            continue
        ws = [w for p in bys[s] for w, _, _ in p.words]
        if not ws:
            continue
        head = bys[s][0]
        if head.marker is not None:
            continue
        if all(w in CORR_WORDS for w in ws) and any(w in CORR_NEG for w in ws):
            head.marker = "prev"
            continue
        last = ws[-1]
        if last in ("instead", "rather") and any(p.verbs and p.subject == "pc" for p in bys[s]) and "of" not in ws[-2:-1]:
            head.marker = "prev"
            continue
        if REVISE.match(" ".join(ws)) and not any(p.verbs and p.verbs[0] not in ("make", "mean", "change") for p in bys[s]):
            head.marker = "prev"


def fully_withdrawn(text) -> bool:
    """The line's every deed of the player's own is taken back and nothing replaces it ("I give him 5 copper. Hmm, nope.", "I buy
    the rope. Scratch that."): what the player settled on is to do nothing, so nothing is done and nothing is said. A later deed, a
    quoted line or any words of another kind (a remark to someone) leave the line to the reader."""
    r = read(text)
    cl = r.clauses
    if any(c.quoted for c in cl):
        return False
    corr = lambda c: all(w in CORR_WORDS for w in re.findall(r"[a-z']+", text[c.start:c.end].lower()))      # noqa: E731 - "Hmm, nope." is no deed
    deeds = [i for i, c in enumerate(cl) if c.verbs and c.subject == "pc" and not corr(c)]
    if not deeds or not all(cl[i].retracted for i in deeds):
        return False
    if any(set(cl[i].verbs) & SPEECH_HEADS for i in deeds):
        return False                                      # "I tell Sistot: no, wait." - the words are what is told, not a correction
    tail = [c for c in cl[max(deeds) + 1:] if not c.retracted]
    words = [w for c in tail for w in re.findall(r"[a-z']+", text[c.start:c.end].lower())]
    return all(w in CORR_WORDS or w in ("scratch", "that", "never", "mind", "nevermind", "forget", "it", "cancel", "ignore", "disregard", "i", "take", "back")
               for w in words)


_NUMW = r"(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|a dozen|half)"
_LEADS = r"(?:(?:actually|no|nope|wait|sorry|oops|um|uh|er|erm|well|hmm|or|rather|i mean|scratch that|make (?:it|that)|change (?:it|that) to)\W+)*"
SWAP = re.compile(r"^" + _LEADS + r"((?:the |a |an |some |my |his |her |their |" + _NUMW + r" )?[a-z][a-z' -]{0,40}?|" + _NUMW + r")\s+instead\W*$", re.I)


def revised_deed(text):
    """The deed the player settled on when the line's last sentence only revises the deed before it, with no verb of its own:
    the amount ("I give him 5 copper. Actually, make it 3.", "... No, 2 instead.") or the thing, person or place ("I buy ale. No
    wait, bread instead.", "I go to the market. No, the inn instead."). Returns the revised deed's text, else None. The revision
    replaces the deed's number, or its last noun phrase; the deed's verb and its other people stay as the player typed them."""
    r = read(text)
    cl = [c for c in r.clauses if not c.quoted]
    if len(cl) < 2:
        return None
    last_s = cl[-1].sentence
    tail_cl = [c for c in cl if c.sentence == last_s]
    if any(c.verbs and c.subject == "pc" and not all(w in CORR_WORDS or w in ("make", "it", "that", "mean", "i", "change", "to", "instead", "rather")
                                                     or re.fullmatch(_NUMW, w) or w in ("copper", "silver", "gold", "coins", "coin", "pieces")
                                                     for w in re.findall(r"[a-z0-9']+", text[c.start:c.end].lower())) for c in tail_cl):
        return None                                       # the last sentence has a deed of its own: correction_tail reads it
    tail = " ".join(re.findall(r"[a-z0-9']+", text[tail_cl[0].start:].lower()))
    deed_cl = [c for c in cl if c.sentence < last_s and c.verbs and c.subject == "pc"]
    if not deed_cl:
        return None
    dc = deed_cl[-1]
    deed = text[dc.start:dc.end].strip().rstrip(" .!,;")
    numrx = re.compile(r"\b" + _NUMW + r"\b", re.I)
    m = REVISE.match(tail)
    if m and numrx.search(deed):
        unit = re.search(r"\b(copper|silver|gold|coins?|pieces?)\b", tail)
        out = numrx.sub(m.group(1), deed, count=1)
        if unit:                                          # "make it three silver": the unit too
            out = re.sub(r"(\b" + re.escape(m.group(1)) + r"\s+)(copper|silver|gold|coins?|pieces?)\b", r"\g<1>" + unit.group(1), out, count=1, flags=re.I)
        return out
    m = SWAP.match(tail)
    if not m:
        return None
    new = m.group(1).strip()
    nm = re.match(_NUMW + r"\b", new, re.I)
    if nm and nm.end() == len(new) and numrx.search(deed):
        return numrx.sub(new, deed, count=1)              # "No, 2 instead": the number, the unit kept
    if nm and numrx.search(deed):                          # "No, 2 copper instead": the amount (and its unit) of the deed
        k = numrx.search(deed).start()
        return deed[:k] + new
    vm = re.search(r"\b" + re.escape(dc.verbs[0][:4]) + r"[a-z]*\b", deed, re.I)
    if vm is None:
        return None
    rest = deed[vm.end():]
    dm = list(re.finditer(r"\b(?:the|a|an|some|my|his|her|their)\b|\b" + _NUMW + r"\b", rest, re.I))
    if len(dm) >= 2 and not nm and re.match(_NUMW + r"\b", rest[dm[1].start():], re.I):
        k1, k2 = vm.end() + dm[0].start(), vm.end() + dm[1].start()       # "give the stallholder 3 copper" -> "No, the widow instead": the
        return (deed[:k1] + new + " " + deed[k2:]).strip()                 # person who receives changes, the amount stays
    if dm:
        k = vm.end() + dm[0].start()
    else:
        pm = re.match(r"\s+(?:(?:to|into|at|for|from|toward|towards|up|out|with|on)\s+)*", rest)
        k = vm.end() + (pm.end() if pm else 0)
    return (deed[:k].rstrip() + " " + new).strip()


def revised_amount(text):
    """Kept for callers of the amount-only revision: (the deed taken back, the new amount) or None (see `revised_deed`)."""
    d = revised_deed(text)
    return d


def correction_tail(text):
    """Where the player's FINAL deed starts when the line takes an earlier deed back and then commits to another ("I give 3 copper to Kar - no wait,
    I go to the inn", "I buy bread. Actually, I go home instead", "I flee, or rather I yield"): the start of the first clause with a verb
    after the last retracted one, else None. What was taken back is never done, whatever follows; the clause that ends the line is read as the line
    and judged on its own (an unknown verb is words, an unrealised condition asks, a known committed deed acts)."""
    r = read(text)
    cl = r.clauses
    last = max((i for i, c in enumerate(cl) if c.retracted and c.verbs and c.subject == "pc"), default=None)
    if last is None:
        return None
    for c in cl[last + 1:]:
        if c.verbs and not c.quoted:
            return c.start                                # whatever it is (unknown verb, conditional, a known deed), it is judged on its own
    return None


def after_conditional_cut(text):
    """Where the LAST sentence of a line starts when an earlier sentence is conditional and the last is a plain committed deed of the player's own
    ("Should he object, I run away; I retrieve my knife."): the condition governs only its own sentence, the deed after it is a separate commitment. None
    when there is no such split (or a restriction follows: "; but only if ...")."""
    r = read(text)
    cl = [c for c in r.clauses if not c.quoted]
    if not cl:
        return None
    last = max(c.sentence for c in cl)
    if last == 0:
        return None
    tail = [c for c in cl if c.sentence == last]
    verbal = [c for c in tail if c.verbs]
    if not verbal or not all(committed(c) for c in verbal) or any(restriction_lead(re.findall(r"[a-z']+", text[c.start:c.start + 40].lower())) for c in tail):
        return None
    if deferred_time_spans(text[tail[0].start:]):
        return None
    before = [c for c in cl if c.sentence < last]
    if not any(c.mood in ("conditional", "hypothetical", "hedged") or frame_lead(re.findall(r"[a-z']+", text[c.start:c.start + 40].lower())) for c in before):
        return None
    return tail[0].start


def verdict(text, start, end):
    """"act" | "ask" | "no" for the clause(s) carrying the module's match span."""
    r = read(text)
    hit = [c for c in r.clauses if c.start < max(end, start + 1) and start < c.end]
    if not hit:
        return "ask"
    core = [c for k, c in enumerate(hit) if not (k and _attached_clause(text, c, hit[k - 1]))]
    hit = core or hit                          # corrective stage 4: an infinitive after the deed's object is part of it, never a deed of its own to judge
    vs = [_clause_verdict(c) for c in hit]
    for i, c in enumerate(hit):
        # only the clause's main verb (or a chained or coordinated one) can act: a later verb after an unknown
        # token, a typo'd "to" or "in order" is subordinate whatever the connecting word is
        if vs[i] == "act" and c._acts and not any(a < end and start < b for a, b in c._acts):
            vs[i] = "ask"
    if all(v == "act" for v in vs):
        return "ask" if _contingent(text, r, hit) else "act"
    if "ask" in vs:
        return "ask"
    if all(c.subject == "pc" and c.polarity == "affirmed" and not (c.quoted or c.reported or c.retracted) for c in hit) and _contingent(text, r, hit):
        return "ask"                           # a deed with a frame of someone else's doing that the reader could not take: still contingent
    return "no"


# ------------------------------------------------------------------ noun phrases


POSSESSIVES = frozenset({"my", "your", "his", "her", "our", "their", "its"})


def _function_word(w):
    return (w in PREP or w in CONJ or w in MODALS or w in AUXV or w in SUBJ_PRON or w in WH or w in PERSON_OBJ
            or w in ("not", "never", "to", "that", "than", "how") or _isadv(w))


def _nounish(w, verbs_ok=False):
    if _function_word(w):
        return False
    v = _verb(w)
    if v is not None and (v[1] != "base" or not verbs_ok):
        return False        # a verb form; a bare base verb is a noun only where the caller says so ("knife block")
    return True


def _np_bounds(ws, i, j):
    """Token index range [a, b) of the noun phrase around ws[i:j] (ws are words, no punctuation)."""
    n = len(ws)
    a = i
    while a > 0:
        w = ws[a - 1]
        if w in DET or w in ("my", "your", "his", "her", "our", "their"):
            a -= 1
            break
        if w == "of" and a - 2 >= 0 and _nounish(ws[a - 2]):
            a -= 1
            continue
        if _nounish(w):
            a -= 1
            continue
        break
    b = j
    while b < n:
        w = ws[b]
        prevw = ws[b - 1] if b > 0 else ""
        if w in DET or w in POSSESSIVES:
            break
        if w == "of" and b + 1 < n and (ws[b + 1] in DET or _nounish(ws[b + 1], True)):
            b += 1
            continue
        if _nounish(w):
            b += 1
            continue
        v = _verb(w)
        if (v is not None and v[1] == "base" and not _isadv(w) and prevw and _nounish(prevw)
                and not prevw.endswith("s") and prevw not in DET and w not in AUXV and w not in MODALS):
            b += 1
            continue
        break
    return a, b


def head_noun(text, start, end):
    """Span (start, end) of the head noun of the noun phrase that contains [start, end).

    Compound: the rightmost noun ("knife block" -> block, "magic fingers" -> fingers).
    "N of N": the left noun ("bowl of fruit" -> bowl). With no noun phrase around, the span itself."""
    raw = [(t, s, e) for t, s, e, k in _raw(text) if k in "wn"]
    words = [(t.lower().replace("’", "'"), s, e) for t, s, e in raw]
    idx = [i for i, (_, s, e) in enumerate(words) if s < end and start < e]
    if not idx:
        return (start, end)
    i, j = idx[0], idx[-1] + 1
    ws = [w for w, _, _ in words]
    a, b = _np_bounds(ws, i, j)
    seg = ws[a:b]
    if "of" in seg:
        seg = seg[:seg.index("of")]
        b = a + len(seg)
    head = None
    for k in range(b - 1, a - 1, -1):
        if ws[k] not in DET and ws[k] not in ("my", "your", "his", "her", "our", "their") and ws[k] != "of":
            head = k
            break
    if head is None:
        return (start, end)
    return (words[head][1], words[head][2])


def _np_right(ws, i):
    """End index (exclusive) of a noun phrase that starts at ws[i], or i when none starts there."""
    n = len(ws)
    if i >= n:
        return i
    w = ws[i]
    if w in PERSON_OBJ:
        return i + 1
    j = i
    has_det = w in DET or w in POSSESSIVES or w[0].isdigit()
    if has_det:
        j += 1
    start = j
    while j < n:
        x = ws[j]
        if x == "of" and j > start and j + 1 < n:
            j += 1
            if ws[j] in DET or ws[j] in POSSESSIVES:
                j += 1
            continue
        if _function_word(x) or x in ("plus", "minus", "versus", "per") or (x == "right" and ws[j + 1:j + 2] and ws[j + 1] in ("away", "now", "then", "there", "here", "after", "before")):
            break                                         # "right away" is an adverb, never the end of a noun phrase
        if j > start and (x in DET or x in POSSESSIVES or x[0].isdigit()):
            break
        v = _verb(x)
        if j == start:
            if v is not None and not has_det and v[1] != "base":
                break
            if v is not None and not has_det:
                break          # "run away": a bare verb is not a noun phrase
            j += 1
            continue
        if v is None:
            j += 1
            continue
        prevw = ws[j - 1]
        if v[1] == "base" and not prevw.endswith("s") and not _function_word(prevw):
            j += 1          # compound: "knife block"
            continue
        break
    return j if j > start or has_det and j > i else i


def _find_verb(clause, verb):
    ws = [w for w, _, _ in clause._w]
    first = verb.split()[0]
    for i, w in enumerate(ws):
        v = _verb(w)
        if (v is not None and v[0] == first) or w == first:
            return ws, i
    return ws, -1


def direct_object_of(clause, verb):
    """Span (start, end) of the noun phrase right after the verb (and its particle), else None."""
    ws, i = _find_verb(clause, verb)
    if i < 0:
        return None
    j = i + 1
    lem = (_verb(ws[i]) or (ws[i], ""))[0]
    joined = _join_phrasal(ws, i, lem)
    if joined:
        j = i + joined[1]
    elif j < len(ws) and ws[j] in PARTICLES and ws[j] not in PREP - PARTICLES:
        j += 1
    if j >= len(ws):
        return None
    if ws[j] in DIRECTIONS and ws[j] not in DET:
        return None
    if ws[j] in PREP and ws[j] != "of":
        return None
    e = _np_right(ws, j)
    if e <= j:
        return None
    return (clause._w[j][1], clause._w[e - 1][2])


def object_of(clause, verb):
    """What the verb is directed at: the "at/on/against" target of a casting or throwing verb, else the direct
    object. "I cast firebolt at the wall to intimidate the innkeeper": cast -> "the wall" (the innkeeper is in
    the purpose clause, a different Clause)."""
    ws, i = _find_verb(clause, verb)
    if i < 0:
        return None
    lem = (_verb(ws[i]) or (ws[i], ""))[0]
    if lem in TARGET_VERBS:
        for j in range(i + 1, len(ws)):
            if ws[j] in TARGET_PREPS:
                e = _np_right(ws, j + 1)
                if e > j + 1:
                    return (clause._w[j + 1][1], clause._w[e - 1][2])
                break
    return direct_object_of(clause, verb)


def beneficiary_of(clause):
    """Span of the person the clause's own verb is for or aimed at ("you", a name, "the <role>", him/her/them)."""
    ws = [w for w, _, _ in clause._w]
    n = len(ws)
    vi = -1
    for i, w in enumerate(ws):
        v = _verb(w)
        if v is not None and w not in AUXV and w not in MODALS:
            vi = i
            break
    if vi < 0:
        return None
    lem = _verb(ws[vi])[0]
    j = vi + 1
    joined = _join_phrasal(ws, vi, lem)
    if joined:
        if joined[1] == 3:
            return (clause._w[vi + 1][1], clause._w[vi + 1][2])
        j = vi + joined[1]
    # to / for + noun phrase (not an infinitive)
    for k in range(j, n):
        if ws[k] in ("to", "for") and k + 1 < n and not (_verb(ws[k + 1]) and _verb(ws[k + 1])[1] == "base" and ws[k + 1] not in ROLES):
            e = _np_right(ws, k + 1)
            if e > k + 1:
                return (clause._w[k + 1][1], clause._w[e - 1][2])
    if j < n:
        e = _np_right(ws, j)
        if e > j:
            first = ws[j:e]
            person = first[-1] in PERSON_OBJ or first[-1] in ROLES or (clause._w and
                                                                       clause.text[clause._w[j][1] - clause.start:][:1].isupper())
            if lem in DITRANS:
                e2 = _np_right(ws, e)
                if e2 > e and not first[0][0].isdigit():
                    return (clause._w[j][1], clause._w[e - 1][2])
                if first[-1] in PERSON_OBJ or first[-1] in ROLES:
                    return (clause._w[j][1], clause._w[e - 1][2])
            elif person:
                return (clause._w[j][1], clause._w[e - 1][2])
    return None


# ------------------------------------------------------------------ amounts


def _parse_digits(tok):
    """int for "1,000"; reason string for anything else ambiguous."""
    if not re.search(r"[.,]", tok):
        return int(tok)
    groups = re.split(r"[.,]", tok)
    if len(groups[0]) > 3 or any(len(g) != 3 for g in groups[1:]):
        if len(groups) == 2 and len(groups[1]) != 3:
            return "decimal or fraction of a coin"
        return "ambiguous separators"
    return int("".join(groups))


def _words_to_int(seq):
    """Number words to int (0..9999), or None when the words do not form one number."""
    total, cur, seen = 0, 0, False
    for w in seq:
        if w in ("a", "an"):
            cur = cur or 1
            seen = True
            continue
        if w == "and":
            continue
        if w == "hundred":
            cur = (cur or 1) * 100
            seen = True
        elif w == "thousand":
            total += (cur or 1) * 1000
            cur = 0
            seen = True
        elif w in NUMW:
            if w == "dozen":
                cur = (cur or 1) * 12
            else:
                cur += NUMW[w]
            seen = True
        else:
            return None
    return total + cur if seen else None


def _num_word(w):
    return w in NUMW or w in ("hundred", "thousand") or ("-" in w and all(p in NUMW and NUMW[p] < 100 for p in w.split("-")))


_COIN_NOUNS = frozenset({"coin", "coins", "piece", "pieces"})
_DET_WORDS = frozenset({"my", "your", "his", "her", "our", "their", "the", "these", "those", "this", "that", "all"})


def amount(text):
    """Every amount in the line, each with its own span (never summed): Amount | None | Unreadable.

    Digits with a separator are read by one locale-neutral rule: a separator followed by exactly three digits is
    a thousands separator ("1,000", "1.000"), anything else ("2.5", "1,5", "0.50") is Unreadable, as is a
    fraction of a coin or a vague quantity ("a few gold"). Number words read to 9,999; "a", "a couple of",
    "half", "all", "everything" and "the rest" come back as symbols for the caller to resolve."""
    raw = _raw(text)
    n = len(raw)
    low = [r[0].lower() for r in raw]

    def lw(k):
        return low[k] if 0 <= k < n else ""

    def is_word(k):
        return 0 <= k < n and raw[k][3] == "w"

    def unit_at(k):
        """(unit, next index); the index is k itself when no unit or coin noun is there."""
        word = lw(k)
        if word in UNIT_MAP and (len(word) > 1 or (k > 0 and raw[k - 1][3] == "n")):
            k2 = k + 1
            if lw(k2) in _COIN_NOUNS:
                k2 += 1
            return UNIT_MAP[word], k2
        if word in _COIN_NOUNS:
            return None, k + 1
        return None, k

    def negative_at(k):
        if lw(k - 1) in ("minus", "negative"):
            return True
        st = raw[k][1]
        return st > 0 and text[st - 1] == "-" and (st < 2 or text[st - 2].isspace() or text[st - 2] in "(")

    def following(k):
        return lw(k) if is_word(k) else ""

    def item(i0, j, **kw):
        st, en = raw[i0][1], raw[j - 1][2]
        if kw.get("negative") and st > 0 and text[st - 1] == "-":
            st -= 1
        return Item(st, en, text[st:en], following=following(j), **kw)

    items = []
    i = 0
    while i < n:
        t, s_, e_, kind = raw[i]
        w = low[i]
        nxt = lw(i + 1)
        if kind == "n":
            val = _parse_digits(t)
            if isinstance(val, str):
                return Unreadable(val, s_, e_, t)
            unit, j = unit_at(i + 1)
            items.append(item(i, j, value=val, unit=unit, negative=negative_at(i), zero=val == 0))
            i = j
            continue
        if kind != "w":
            i += 1
            continue
        # vague quantity right before money
        if w in VAGUE or (w == "a" and nxt in ("few", "bunch", "handful", "lot")):
            k = i + 1 + (1 if w == "a" else 0)
            if lw(k) == "of":
                k += 1
            if lw(k) in CONTAINERS and lw(k + 1) == "of" and lw(k + 2) in MONEY:
                k += 2                                       # "some purse of gold": the gold is the vague quantity
            if (lw(k) in MONEY and lw(k) not in CONTAINERS) or (lw(k) in UNIT_MAP and len(lw(k)) > 1):
                return Unreadable("vague quantity", s_, raw[k][2], text[s_:raw[k][2]])
        # a fraction of a coin
        if w in FRACTION and w != "half" and (lw(i - 1) in ("a", "an") or _num_word(lw(i - 1))) and (
                lw(i + 1) in MONEY or lw(i + 1) == "of" or lw(i + 1) in UNIT_MAP):
            st = raw[i - 1][1]
            return Unreadable("fraction of a coin", st, e_, text[st:e_])
        if _num_word(w) or (w in ("a", "an") and nxt in ("hundred", "thousand", "dozen")):
            if w == "one" and (nxt in ONE_NOT_AFTER or lw(i - 1) in ONE_NOT_BEFORE):
                i += 1
                continue
            j, seq = i, []
            while is_word(j):
                x = low[j]
                if "-" in x and _num_word(x):
                    seq.extend(x.split("-"))
                elif _num_word(x) or (x in ("a", "an") and j == i):
                    seq.append(x)
                elif (x == "and" and seq and ("hundred" in seq or "thousand" in seq) and _num_word(lw(j + 1))
                      and seq[-1] in ("hundred", "thousand")):
                    seq.append(x)
                else:
                    break
                j += 1
            val = _words_to_int(seq)
            if val is None:
                i += 1
                continue
            if val > 9999:
                return Unreadable("number too large to read", s_, raw[j - 1][2], text[s_:raw[j - 1][2]])
            if lw(j) in FRACTION and lw(j) != "half":
                return Unreadable("fraction of a coin", s_, raw[j][2], text[s_:raw[j][2]])
            unit, j2 = unit_at(j)
            items.append(item(i, j2, value=val, unit=unit, negative=negative_at(i), zero=val == 0))
            i = j2
            continue
        if w in ("a", "an"):
            unit, j = unit_at(i + 1)
            if j > i + 1:
                items.append(item(i, j, symbol="a", unit=unit))
                i = j
                continue
        if w == "couple" and lw(i - 1) == "a":
            k = i + 1 + (1 if lw(i + 1) == "of" else 0)
            unit, j = unit_at(k)
            items.append(item(i - 1, max(j, k), symbol="couple", unit=unit))
            i = max(j, k)
            continue
        if w == "no" and (nxt in MONEY or nxt in UNIT_WORDS):
            unit, j = unit_at(i + 1)
            items.append(item(i, max(j, i + 2), value=0, unit=unit, zero=True))
            i = max(j, i + 2)
            continue
        if w in SYMBOLS or (w == "the" and nxt in ("rest", "remainder")):
            sym = nxt if w == "the" else w
            sym = "rest" if sym in ("rest", "remainder") else sym
            k = i + (2 if w == "the" else 1)
            m = k + (1 if lw(k) == "of" else 0)
            while lw(m) in _DET_WORDS:
                m += 1
            unit, j = unit_at(m)
            standalone = m >= n or raw[m][3] == "p" or lw(m) in ("to", "for", "at", "and", "or", "but", "now", "then")
            if sym == "everything" or j > m or lw(m) in MONEY or standalone:
                items.append(item(i, max(k, j if j > m else k), symbol=sym, unit=unit if j > m else None))
                i = max(k, j if j > m else k)
                continue
        i += 1
    if not items:
        return None
    return Amount(tuple(items))
