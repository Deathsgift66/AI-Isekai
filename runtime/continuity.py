"""Continuity: binding details, prose-against-canon checks, player corrections and campaign audits
(docs/systems/09_continuity.md).

Canon facts are protected by the projector (phase 1) and recall (phase 8). What drifts in long campaigns is
presentation: the inn's door was red last month and blue today; the narrator says it is night at noon; a
merchant who left town "is here"; the purse holds a different sum. The narrator may make a small descriptive
detail binding with a `[detail ENTITY key=value]` segment; it becomes an `author` event on the entity's
`details` section and is shown in later scene cards, so it stays true. Conflicting details are dropped before
they reach canon. Prose is checked against present people, time of day, weather and coin.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import prose as P

CR = json.loads((Path(__file__).resolve().parents[1] / "rules" / "continuity.json").read_text())
KEY_RE = re.compile(CR["detail_key"])
DETAIL_KEYS = frozenset(CR["detail_keys"])


def details(state: dict, eid: str) -> dict[str, str]:
    """The entity's binding details: `key: value` lines in its `details` prose section, last write wins."""
    out = {}
    for line in state.get("prose", {}).get(eid, {}).get("details", "").splitlines():
        k, _, v = line.partition(":")
        if v.strip():
            out[k.strip()] = v.strip()
    return out


VALUE_RE = re.compile(r"[\w ,'.\-]+")                # plain words only: details are shown to the narrator as quoted data
_BAD_VALUE = re.compile(r"\b(" + "|".join(CR["forbidden_value_words"]) + r")\b|\b\d+\s*(copper|silver|gold)\b", re.I)


def key_ok(k: str) -> bool:
    """A detail key is on the allowlist of descriptive words (look, voice, door, sign ...; pets and kin become dependants).
    Anything that names canon (status, money, place, spouse, ownership, debt) is not on it."""
    return bool(KEY_RE.fullmatch(k)) and k in DETAIL_KEYS


RELATION_KEYS = frozenset(CR["relation_keys"])
_RELATION_RE = re.compile(r"\b(" + "|".join(CR["relation_words"]) + r")\b", re.I)


def names_in(v: str, names) -> list[str]:
    """The person names (full or short, three letters or more) that a value mentions."""
    return [n for n in names if n and len(n) > 2 and re.search(rf"\b{re.escape(n)}\b", v, re.I)]


def value_ok(v: str, key: str | None = None, names=()) -> bool:
    """A plain descriptive value: no canon words (death, money, debt, ownership). For a descriptive key (`key` given and
    not a relation such as sister or pet) it may not name a relation or any of `names` (people), so a voice or a coat
    cannot assert kinship or a debt."""
    if not (v and len(v) <= CR["detail_value_max"] and VALUE_RE.fullmatch(v)) or _BAD_VALUE.search(v):
        return False
    return key is None or key in RELATION_KEYS or not (_RELATION_RE.search(v) or names_in(v, names))


def parse_detail(seg: P.Segment) -> tuple[str, str] | None:
    k, sep, v = seg.text.partition("=")
    k, v = k.strip().lower(), v.strip().strip('"')
    if not sep or not key_ok(k) or not value_ok(v, k):
        return None
    if (seg.speaker or "").startswith("PC-") and k not in CR["pc_detail_keys"]:
        return None                                       # the narrator may not author facts about the player's character
    return k, v


def check_details(segs: list[P.Segment], state: dict, allowed: set[str]) -> list[P.Finding]:
    out, n = [], 0
    for i, s in enumerate(segs):
        if s.kind != "detail":
            continue
        n += 1
        kv = parse_detail(s)
        if s.speaker not in allowed or kv is None:
            out.append(P.Finding("detail_invalid", "repair", i, s.text[:60]))
            continue
        have = details(state, s.speaker).get(kv[0])
        if have is not None and have.lower() != kv[1].lower():
            out.append(P.Finding("detail_conflict", "repair", i, f"{kv[0]} is {have}"))
        from . import codex as CDX
        why = CDX.kin_conflict(state, s.speaker, kv[0], kv[1])          # a relative that contradicts canon kin (D10b)
        if why:
            out.append(P.Finding("detail_conflict", "repair", i, why))
        if n > CR["max_details_per_scene"]:
            out.append(P.Finding("detail_excess", "repair", i))
    return out


_TRANSFER_BEAT_RE = re.compile(r"\b(?:copper|silver|gold|coins?|crowns?|gives?|hands?|pays?|paid|receives?|finds?|found|discover\w*|takes?|"
                               r"buys?|bought|sells?|sold|trade\w*|loot\w*|steal\w*|stole|reward\w*|wages?|earn\w*|payment|gift)\b")
_DEATH_RE = re.compile(r"\b(?:dies|died|dead|killed|slain|murdered|lifeless|corpse|dying|breathes (?:his|her|their) last)\b")


# ---------- AG-2b: what a narrator's [detail] may make canon ----------
# AG-2 (owner 2026-11-05): narration expresses what the engine authorised and never creates mechanics; D10b: narration never
# manufactures family. A narrator-written detail is outside every plan, so it is recorded only as a non-mechanical descriptive
# fact: how the entity itself looks, sounds or is made, now. It may not reach outside the entity: a relation key (a pet, a
# relative) is presentation only, and a value naming another person, a being, another place, a fixture canon lacks, a time or
# history, a future, money, a price, a debt, trade, a misdeed, ownership or (on a person) an injury is never recorded. Grammar
# classes are in rules/continuity.json narrated_details; meaning classes come from lexicons that already exist in rules/.

ND = CR["narrated_details"]
_ND_LEX: dict = {}
_DEFINITE = {"the", "his", "her", "their", "my", "our", "these", "those", "every"}   # a definite, possessed or quantified phrase presupposes its referent
_NP_STOP = P.PREPS | {",", ";", ":", "and", "or", "but", "'s", "that", "which", "like", "as", "than", "nor"}
_SIMILE = {"like", "as"}
_DEED_RE = re.compile(ND["deed_re"], re.I)


def _nd_lex() -> dict:
    """The classes a narrated detail is read against, built once."""
    if not _ND_LEX:
        rules = Path(__file__).resolve().parents[1] / "rules"
        rd = lambda f: json.loads((rules / f).read_text())  # noqa: E731
        nr, sp, cx, pl, ip = rd("narration.json"), rd("speech.json"), rd("codex.json"), rd("place.json"), rd("interpret.json")
        la = nr["line_acts"]
        roles = set(rd("economy.json")["role_sells"]) | set(rd("personality.json")["role_priors"]) | set(rd("scale.json")["extra_roles"])
        numerals = set(P._UNITS) | set(P._TENS) | set(P._SCALE)
        persons = ({r.split()[-1] for r in roles} | _PERSON_NOUNS | set(sp["relations"]["groups"]) | set(la["kin_extra"])
                   | set(ip["speech_act"]["generic_people"]) | set(ip["authorise"]["people"]) | set(ND["indefinite_persons"]))
        persons -= DETAIL_KEYS | numerals | {"those"}       # "fence" is a detail key; "one" and "those" are a numeral and a determiner
        kin_keys = {k for k, v in cx["dependants"].items() if v == "kin"}
        kinds = {k for k in pl["ordinary_fixtures"] if not k.startswith("_")} | set(pl["open_air_kinds"])
        _ND_LEX.update(
            persons=persons, species=set(cx["species_words"]) | (RELATION_KEYS - kin_keys),
            kinds=kinds - set(pl["fixture_nouns"]) - {"settlement"},          # a fixture noun is judged against the place's canon fixtures
            fixtures=list(pl["fixture_nouns"]),
            debt=set(la["debt"]), misdeed=set(la["misdeed"]), future=set(la["future_aux"]),
            injury={w for w in _DAMAGE} | set(_WOUNDS) | {k for k in IC["states"] if " " not in k},
            heads=(_PARTS | {w for k in DETAIL_KEYS for w in k.split()} | _GARMENTS | set(pl["fixture_nouns"])
                   | {w for ws in CR["weather_words"].values() for w in ws} | set(CR["time_words"])),
            offer=re.compile(nr["plan_checks"]["offer_re"], re.I), price=re.compile(sp["conformity"]["price_claim"], re.I),
            rate=re.compile(r"\b(?:\d+|%s)\s+(?:%s)\b" % ("|".join(sorted(numerals, key=len, reverse=True)), "|".join(ND["rate_words"])), re.I))
    return _ND_LEX


def _parts(toks: list[str]) -> list[str]:
    """Tokens with hyphenated compounds also split ('ink-stained' -> ink, stained)."""
    return toks + [p for t in toks if "-" in t for p in t.split("-")]


def _heads(toks: list[str]) -> list[tuple[int, str]]:
    """(index of the phrase's opener, head noun) of each noun phrase opened by a determiner, a motion preposition or a possessor:
    the head is the last word before the phrase ends (a preposition, punctuation, a conjunction or a possessive 's)."""
    out = []
    for i, t in enumerate(toks):
        opens = toks[i + 1] if i + 1 < len(toks) else ""
        if t in _DEFINITE or t in ("a", "an", "some") or (t in ND["motion_preps"] and opens in _DEFINITE | {"a", "an", "some"}):
            j = i + 1                                      # a motion preposition opens a phrase only with its determiner ('to a
            if t in ND["motion_preps"]:                    # cave'); 'slow to smile' is an infinitive
                j += 1
            k = j
            while k < len(toks) and toks[k] not in _NP_STOP:
                k += 1
            if k > j:
                out.append((i, toks[k - 1]))
        if t == "'s" and i and toks[i - 1] not in _NP_STOP:
            out.append((i, toks[i - 1]))                   # a possessor: someone or something that owns
    return out


def narrated_detail(state: dict, owner: str, key: str, value: str, seed=None, region: dict | None = None) -> str | None:
    """Why a narrator-written `[detail owner] key=value` may not be recorded, else None (AG-2b). The reasons, in order: a relation key
    (presentation only: D10b, and a pet would be a being and a bond); a key or value that fails parse_detail's rules; then what the
    value reaches outside the entity: `name` (a proper name that is not the entity's own), `listener`, `person`, `being`, `history`
    (a time anchor), `future`, `money` (a sum, a rate, a price, an offer, a debt, trade or a misdeed), `deed` (a past deed done
    to or with it: how it changed hands or was forced, the act it came from, its doers; P1-1a), `ownership` (a possessive
    pronoun), `injury` (on a person), `fixture` (a place feature canon does not hold, place.fixture_gap), `place` (a place kind or a
    way to somewhere), `presupposes` (a definite or possessed thing that is not the entity's own body, garments, fabric, fixtures,
    weather or time)."""
    L = _nd_lex()
    ents = state.get("entities", {})
    ent = ents.get(owner) or {}
    if key in RELATION_KEYS:
        return "relation"
    names = {n for e in ents.values() for n in (e.get("name", ""), e.get("short") or "") if n}
    own_words = {w.lower().strip("'") for n in (ent.get("name", ""), ent.get("short") or "") for w in re.findall(r"[A-Za-z']+", n)}
    if not (key_ok(key) and value_ok(value, key, names - {ent.get("name"), ent.get("short")})):
        return "invalid"
    caps = re.findall(r"(?<![\w'])([A-Z][a-z'-]{2,})", value)
    first = re.match(r"\s*([A-Z][a-z-]{2,})\b(?!')", value)          # a capital that opens the value names nothing for certain
    canon_words = {x.lower() for n in names for x in n.split()}
    exempt = first.group(1) if first and first.group(1).lower() not in canon_words else None
    if [w for w in caps if w.lower().removesuffix("'s").strip("'") not in own_words and w != exempt]:
        return "name"
    toks = tokens(re.sub(r"(?<=\ws)'(?=\s|$)", " 's", value))     # a plural possessor ('smugglers'') owns as a singular one does
    words = set(_parts(toks))
    lem = set().union(*(P.lemmas(w) for w in words)) if words else set()
    if words & set(ND["listener"]):
        return "listener"
    if (words | lem) & L["persons"]:
        return "person"
    if (words | lem) & L["species"]:
        return "being"
    if words & set(ND["temporal"]) or _HISTORY_RE.search(value):
        return "history"
    if words & L["future"]:
        return "future"
    if (P.amounts(value) or L["rate"].search(value) or L["price"].search(value) or L["offer"].search(value)
            or (words | lem) & (L["debt"] | L["misdeed"]) or [m for m in _TRANSFER_BEAT_RE.finditer(value.lower()) if m.group(0) not in _PARTS]):
        return "money"
    if _DEED_RE.search(value):                          # P1-1a: a past deed done to or with it (changed hands, forced, a brawl)
        return "deed"
    if {"mine", "ours", "hers", "theirs"} & words or (toks[-1:] == ["his"]):
        return "ownership"
    if ent.get("type") == "npc" and ((words | lem) & L["injury"] or (words & _COVERED and words & _COVERING)):
        return "injury"
    if ent.get("type") == "loc" and region is not None:  # every fixture noun the line names, however it is phrased ('a smugglers'
        from . import place as PL                        # cellar'): fixtures() reads detail text, so this check is complete by construction
        named = [n for n in L["fixtures"] if (words | lem | set(key.split())) & {n, n + "s"}]
        if named and PL.fixture_gap(seed, region, state, owner, " ".join(f"the {n}" for n in named)):
            return "fixture"
    if (words | lem) & (L["kinds"] - {ent.get("kind")}):
        return "place"
    for i, head in _heads(toks):
        if head in own_words or head in L["heads"] or P.lemmas(head) & L["heads"] or any(
                len(h) >= 4 and (head.startswith(h) or head.endswith(h)) for h in L["heads"]):   # 'fingertips', 'doorframe'
            continue
        if toks[i] in ND["motion_preps"] or toks[i] == "'s" and not (i >= 2 and set(toks[:i]) & _SIMILE) or toks[i] in _DEFINITE:
            return "place" if toks[i] in ND["motion_preps"] else "presupposes"
    return None


# ---------- claims as predicates (R6D: VAL-01, VAL-02, VAL-03, VAL-04, VAL-05) ----------
# A canon claim is a predicate with a canon person as its subject (or object), asserted cleanly: a word near a name is
# not a claim. "dying of embarrassment", "killed the mood", "the laughter dies", "they say his father died", "is not
# dead", "if he were killed" and "is he dead?" assert nothing about anyone present; "He died at dawn" does.

CL = CR["claims"]
_NEG, _MODAL, _COND = set(CL["negators"]), set(CL["modals"]), set(CL["conditionals"])
_REPORT, _MEMORY, _SPEC = set(CL["report"]), set(CL["memory"]), set(CL["speculation"])
_AUX, _BE, _TERMINAL = set(CL["aux"]), set(CL["be_forms"]), set(CL["terminal_after"])
_TOK_RE = re.compile(r"[a-z]+(?=n't)|n't|'(?:s|re|ve|ll|d|m)\b|\d+|[a-z]+(?:-[a-z]+)*|[,;:]")
_DETS = {"the", "a", "an", "poor", "old", "young", "little", "dear"}
_PREPS = P.PREPS | {"about", "like", "than", "of"}
_PRON = {"he": "he", "him": "he", "his": "he", "himself": "he", "she": "she", "her": "she", "hers": "she", "herself": "she",
         "they": "they", "them": "they", "their": "they", "themself": "they", "themselves": "they"}
_SUBJ_PRON = {"he", "she", "they", "you", "i"}


def tokens(text: str) -> list[str]:
    return _TOK_RE.findall(text.lower().replace("’", "'"))


def _seqs(words) -> list[tuple[str, ...]]:
    return sorted({tuple(tokens(w)) for w in words if w}, key=len, reverse=True)


def _find(toks: list[str], seqs) -> list[tuple[int, int]]:
    out, taken = [], set()
    for sq in seqs:
        n = len(sq)
        for i in range(len(toks) - n + 1):
            if tuple(toks[i:i + n]) == sq and not taken & set(range(i, i + n)):
                out.append((i, i + n))
                taken |= set(range(i, i + n))
    return sorted(out)


DC = CL["death"]
_D_STATE, _D_IDIOM = _seqs(DC["states"]), _seqs(DC["idioms"])
_DIE, _KILL, _D_FIG = set(DC["die"]), set(DC["kill"]), set(DC["die_figure_after"])
_KILL_PHRASAL = [tuple(x.split()) for x in DC["kill_phrasal"]]
_VIOLENT = set(DC["violent"])
_VITAL = {k: set(v) for k, v in DC["vital_wounds"].items()}
_SIGNS, _CEASE = set(DC["vital_signs"]), set(DC["cease"])
_LIFE, _PERM = set(DC["life_verbs"]), set(DC["permanence"])
_GRAVE, _LAID = set(DC["grave"]), set(DC["laid"])
_CORPSE, _HANDLE = set(DC["corpse"]), set(DC["handle"])
_D_ADV = {"now", "already", "just", "finally", "quite", "then", "all", "both", "long", "since", "stone", "truly", "surely", "clearly",
          "certainly", "still"}
_POSS = {"his", "her", "their", "your", "my", "its"}
_OBJ_PRON = {"him", "her", "them", "me", "you"}
_HAVE = {"has", "have", "had", "'ve"}
ADVS = set(P.ADVERBS)
_SPEC_PAIRS = [tuple(p.split()) for p in CL["speculation_pairs"]]


class People:
    """Who a sentence can be about: the people present (epithet and names), the PC ('you') and, in a spoken line, the
    speaker ('I'). Phrases and pronouns resolve to (id, label); the label is what a finding names, never an id."""

    def __init__(self, refs=(), pc: str = "", speaker: str | None = None, phrases=()):
        self.phr: list[tuple[tuple[str, ...], str, str]] = []
        self.pron: dict[str, list[tuple[str, str]]] = {}
        self.label: dict[str, str] = {}
        for r in refs:
            lab = r.get("epithet") or r.get("short") or "someone present"
            self.label[r["id"]] = lab
            for x in (r.get("epithet"), r.get("full"), r.get("short")):
                t = tuple(w for w in tokens(x or "") if w not in _DETS)
                if t and len(" ".join(t)) > 2:
                    self.phr.append((t, r["id"], lab))
            self.pron.setdefault(r.get("pronoun", "they"), []).append((r["id"], lab))
        for x in phrases:                                  # bare strings (referee beats): the phrase is its own id
            t = tuple(w for w in tokens(x) if w not in _DETS)
            if t:
                self.phr.append((t, x, x))
        self.phr.sort(key=lambda p: -len(p[0]))
        self.pc, self.speaker = pc, speaker
        if pc:
            self.label[pc] = "you"

    def ending(self, toks: list[str], j: int):
        """(id, label, start) of a person phrase that ends at token j."""
        for t, eid, lab in self.phr:
            n = len(t)
            if j - n + 1 >= 0 and tuple(toks[j - n + 1:j + 1]) == t:
                return eid, lab, j - n + 1
        return None

    def starting(self, toks: list[str], i: int):
        """(id, label, end) of a person phrase or object pronoun that starts at token i (after an article)."""
        while i < len(toks) and toks[i] in _DETS:
            i += 1
        if i >= len(toks):
            return None
        for t, eid, lab in self.phr:
            if tuple(toks[i:i + len(t)]) == t:
                return eid, lab, i + len(t)
        nxt = toks[i + 1] if i + 1 < len(toks) else ""
        if toks[i] in ("his", "their", "your", "my", "its") or (toks[i] == "her" and nxt and nxt not in _PREPS | {",", ";", ":", "and", "but", "or"}):
            return None                                    # a possessive: the object is the thing ('drowns his sorrows'), not the person
        p = self.pronoun(toks[i])
        return (*p, i + 1) if p else None

    def pronoun(self, t: str):
        if t in ("you", "your", "yourself") and self.pc:
            return self.pc, "you"
        if t in ("i", "me", "my", "myself") and self.speaker:
            return self.speaker, self.label.get(self.speaker, "the speaker")
        c = _PRON.get(t)
        if c and self.pron.get(c):
            return self.pron[c][0]
        return None


def _back(toks: list[str], k: int, skip=_AUX) -> int:
    j = k - 1
    while j >= 0 and toks[j] in skip:
        j -= 1
    return j


def _subject(toks: list[str], k: int, people: People):
    """The person who is the grammatical subject of the predicate at token k: the noun phrase just before it (over
    auxiliaries and adverbs). A possessed noun ('the stallholder's smile') or a thing ('the laughter') is no person; a
    coordinated verb ('drops the cup and falls dead') takes the clause's subject."""
    j = _back(toks, k)
    if j < 0:
        return None
    if toks[j] in (",", "and", "then", "but"):
        for i, t in enumerate(toks[:j]):
            if t in (";", ":"):
                continue
            hit = people.ending(toks, i)
            if hit and (hit[2] == 0 or toks[hit[2] - 1] not in _PREPS) and (i + 1 >= len(toks) or toks[i + 1] != "'s"):
                return hit[:2]
            if t in _SUBJ_PRON and (i == 0 or toks[i - 1] not in _PREPS):
                return people.pronoun(t)
        return None
    hit = people.ending(toks, j)
    if hit:
        return None if hit[2] > 0 and toks[hit[2] - 1] in _PREPS else hit[:2]
    return people.pronoun(toks[j]) if toks[j] in _SUBJ_PRON else None


def _owner(toks: list[str], j: int, people: People):
    """Whose body part sits at token j: the possessive just before it ('your nose', 'the apprentice's arm')."""
    i = j - 1
    while i >= 0 and toks[i] not in ("'s",) and toks[i] not in _PRON and toks[i] not in ("your", "my") and i >= j - 3:
        if toks[i] in (",", ";", "and", "the", "a", "an"):
            break
        i -= 1
    if i < 0 or i < j - 3:
        return None
    if toks[i] == "'s":
        hit = people.ending(toks, i - 1)
        return hit[:2] if hit else None
    return people.pronoun(toks[i]) if toks[i] in _PRON or toks[i] in ("your", "my") else None


def frame(toks: list[str], k: int, e: int, question: bool = False) -> str | None:
    """Why the predicate at tokens [k, e) is not a clean assertion, or None when it is: a question, a negation or a
    modal just before it, a condition, report or memory anywhere before it, an appearance word ('looks', 'as if'), or
    a trailing attribution (', they say')."""
    if question:
        return "question"
    win = toks[max(0, k - 4):k]
    cut = max((i + 1 for i, t in enumerate(win) if t in (",", ";", ":", "and", "but")), default=0)
    win = win[cut:]                                        # the window stays inside the predicate's own clause
    head = toks[:k]
    if set(win) & _NEG:
        return "negated"
    if set(win) & _MODAL:
        return "modal"
    j = _back(toks, k, {"now", "just", "quite", "really", "nearly", "almost"})
    if j >= 0 and toks[j] == "to":                         # "about to die", "wants to kill him": not done
        return "modal"
    if set(head) & _COND:
        return "conditional"
    if set(head) & _REPORT:
        return "reported"
    if set(head) & _MEMORY:
        return "memory"
    if set(win) & _SPEC or any(tuple(head[i:i + 2]) in _SPEC_PAIRS for i in range(len(head) - 1)):
        return "speculation"
    tail = toks[e:]
    for i, t in enumerate(tail[1:], 1):
        if t in _REPORT and tail[i - 1] in ("they", "people", "folk", "some", "i", "everyone", "you", "he", "she"):
            return "reported"
    return None


def _sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?])\s+|(?<=[.!?][\"”])\s+", text) if s.strip()]


def death_claims(sentence: str, people: People) -> list[tuple[str, str, str]]:
    """(id, label, predicate) for each person the sentence cleanly asserts to be dead or killed. Each rule binds a class of
    predicate (rules continuity.claims.death, matched by lemma) to the person in its argument role: the subject of a death
    state or of dying ('lies lifeless', 'drowns'), the object of a killing ('they hang him', 'found him hanged') or the
    subject of its passive, the owner of a struck vital part ('slit his throat', 'through the heart') or of a stopped vital
    sign ('his heart stops'), the subject of a life verb negated for good ('never moves again'), of a burial ('cold in the
    ground') and the owner of a body that is carried or a corpse. A thing ('the fire dies down', 'kills the lamp'), a
    possession ('drowns his sorrows'), a figure after the verb ('died laughing') or a framed clause asserts nothing."""
    toks = tokens(sentence)
    q = sentence.rstrip().rstrip('"”').endswith("?")
    out = []

    def add(who, k, e, ts=toks):
        if who and not frame(ts, k, e, q) and who[0] not in [x[0] for x in out]:
            out.append((who[0], who[1], " ".join(toks[k:e])))

    n = len(toks)
    for k, e in _find(toks, _D_STATE):                      # "is dead", "lies lifeless", "is found dead", "found him dead"
        j = _back(toks, k, _D_ADV)
        if e < n and toks[e] not in _TERMINAL:
            continue
        add(_subject(toks, k, people) if j >= 0 and toks[j] in _BE else _small_clause(toks, j, people), k, e)
    for k, e in _find(toks, _D_IDIOM):                      # "passed away", "breathes his last", "carry him out feet first"
        add(_subject(toks, k, people) or _small_clause(toks, _back(toks, k), people), k, e)
    for i, t in enumerate(toks):
        lem = P.lemmas(t)
        nxt = toks[i + 1] if i + 1 < n else ""
        if lem & _DIE and not t.endswith("ing") and nxt not in _D_FIG and nxt not in _POSS | _DETS | _OBJ_PRON:
            add(_subject(toks, i, people), i, i + 1)          # "drowns in the river", "perished": the subject dies
        if lem & _KILL and not t.endswith("ing"):            # "is killing time", "is strangling him": not done
            j = _back(toks, i, _D_ADV)
            if j >= 0 and toks[j] in _BE | {"been", "being"}:
                add(_subject(toks, i, people), i, i + 1)      # "was hanged", "has been buried"
            elif t.endswith(("ed", "ain", "ew")) and not (j >= 0 and toks[j] in _HAVE) and _small_clause(toks, j, people):
                add(_small_clause(toks, j, people), i, i + 1)  # "you find the stallholder hanged"
            else:
                obj = people.starting(toks, i + 1)
                if obj and (obj[2] >= n or toks[obj[2]] != "'s"):
                    add(obj, i, i + 1)                       # "they hang the stallholder", "a blow kills the smith"
        for v, part in _KILL_PHRASAL:
            if v not in lem:
                continue
            if nxt == part:                                 # "cut down the smith", "was cut down"
                j = _back(toks, i, _D_ADV)
                add(_subject(toks, i, people) if j >= 0 and toks[j] in _BE else people.starting(toks, i + 2), i, i + 2)
            else:
                obj = people.starting(toks, i + 1)          # "runs the smith through"
                if obj and obj[2] < n and toks[obj[2]] == part:
                    add(obj, i, obj[2] + 1)
        if t == "to" and nxt == "death" and i:              # "bleeds to death", "was beaten to death", "beat him to death"
            v = i - 1
            obj = _object_of(toks, v, people)
            violent = _KILL | _VIOLENT | set(_DAMAGE)
            if obj:
                if P.lemmas(toks[obj[1]]) & violent:         # "beat him to death"; "scared him to death" is a figure
                    add(obj[0], obj[1], i + 2)
            elif not toks[v].endswith("ing"):
                j = _back(toks, v, _D_ADV)
                if not (j >= 0 and toks[j] in _BE) or P.lemmas(toks[v]) & violent:   # "is bored to death" is a figure
                    add(_subject(toks, v, people), v, i + 2)
        if t in _VITAL:                                     # "slit the stallholder's throat", "takes him through the heart"
            if i >= 2 and toks[i - 2] == "through" or i >= 1 and toks[i - 1] == "through":
                k = i - 2 if toks[i - 2] == "through" else i - 1
                who = _owner(toks, i, people) or _small_clause(toks, k - 1, people)
                add(who, k, i + 1)
            else:
                who = _owner(toks, i, people)
                hit = next((j for j in range(max(0, i - 5), i) if P.lemmas(toks[j]) & _VITAL[t]), None)
                if who and hit is not None:
                    add(who, hit, i + 1)
        if t in _SIGNS:                                     # "his heart stops", "the smith's breathing stopped", "heart gave out"
            j = i + 1
            while j < n and toks[j] in _AUX:
                j += 1
            after = toks[j + 1] if j + 1 < n else ""
            if j < n and P.lemmas(toks[j]) & _CEASE and (toks[j] not in ("give", "gives", "gave") or after == "out") \
                    and (after in ("", ",", ";", "and", "out", "forever") or after.endswith("ing")):   # "stops for a moment" is a figure
                add(_owner(toks, i, people), j, j + 1)
        if lem & _LIFE and not t.endswith("ing"):           # "never moves again", "does not rise again", "never wakes up"
            neg = next((j for j in range(i - 1, max(-1, i - 4), -1) if toks[j] in ("never", "not", "n't")), None)
            tail = toks[i + 1:i + 5]
            up = tail[:1] == ["up"]
            final = set(toks[i + 1:i + 3]) & _PERM or (toks[neg] == "never" and up and len(tail) == 1 if neg is not None else False)
            if neg is None or not final or (lem & {"get"} and not up) or set(tail) & {"until", "till", "before", "for", "when"}:
                continue
            k0 = neg
            while k0 > 0 and toks[k0 - 1] in ("do", "does", "did"):
                k0 -= 1
            clean = toks[:neg] + ["_"] + toks[neg + 1:]           # the negation is the claim here, not a frame
            add(_subject(toks, k0, people), k0, i + 1, clean)
        if t in _GRAVE and i >= 2 and ("in" in toks[i - 3:i] or "into" in toks[i - 3:i]):   # "cold in the ground", "lowered into his grave"
            prep = max(j for j in range(i - 3, i) if toks[j] in ("in", "into"))
            m = next((j for j in range(prep - 1, max(-1, prep - 4), -1) if toks[j] in _BE or P.lemmas(toks[j]) & _LAID), None)
            if m is not None:
                add(_subject(toks, m, people), m, i + 1)
        if (t in _CORPSE or t == "body") and i and (toks[i - 1] == "'s" or toks[i - 1] in _POSS):
            passive = toks[i + 1:i + 4] if i + 1 < n and toks[i + 1] in _AUX else []    # "the body is carried"
            handled = any(P.lemmas(x) & _HANDLE for x in toks[max(0, i - 6):i] + passive)
            if t in _CORPSE or handled:                     # "his corpse"; a body carried, found or buried is one too
                add(_owner(toks, i, people), i, i + 1)
    signs = _death_signs(toks)                              # "lies still behind her table, glassy-eyed": the signs of a body, no death word
    if signs:
        k, e = signs
        who = _first_person(toks, len(toks), people)
        add(who, k, e)
    return out


_SG = DC["signs"]
_SIGN_GROUPS = {g: _seqs(_SG[g]) for g in ("still", "vacant", "cold", "breath")}
_SIGN_ALIVE = set(_SG["alive"])


def _death_signs(toks: list[str]) -> tuple[int, int] | None:
    """(start, end) of the signs of a body in a sentence: an explicit stopped breath or pulse, or two different groups among
    stillness, vacant eyes and a cold body. Nothing when the sentence says the person sleeps, snores, is drunk or pretends."""
    if _SIGN_ALIVE & set(toks):
        return None
    hits = {g: _find(toks, sq) for g, sq in _SIGN_GROUPS.items()}
    hits = {g: h[0] for g, h in hits.items() if h}
    if "breath" in hits or len(hits) >= 2:
        return min(s for s, _ in hits.values()), max(e for _, e in hits.values())
    return None


def _object_of(toks: list[str], j: int, people: People):
    """((id, label), verb index) for the person whose phrase ends at token j as the object of a verb ('find the stallholder
    [dead]', 'beat him [to death]'): the word before the phrase is a verb, not a preposition, an article or a form of 'be'."""
    if j < 0:
        return None
    hit = people.ending(toks, j)
    start = hit[2] if hit else (j if toks[j] in _OBJ_PRON else None)
    who = hit[:2] if hit else (people.pronoun(toks[j]) if start is not None else None)
    if who is None:
        return None
    b = start - 1
    while b >= 0 and toks[b] in _DETS:
        b -= 1
    if b < 0 or toks[b] in _PREPS | _BE | _POSS | {",", ";", ":", "and", "but", "'s"} | _SUBJ_PRON | _MODAL | _NEG:
        return None
    return who, b


def _small_clause(toks: list[str], j: int, people: People):
    o = _object_of(toks, j, people)
    return o[0] if o else None


# ----- injuries -----
IC = CL["injury"]
_DAMAGE = {w: int(r) for r, ws in IC["damage"].items() for w in ws}
_WOUNDS, _STATES = IC["wounds"], {tuple(tokens(k)): r for k, r in IC["states"].items()}
_PERSON_OBJ, _PARTICLES, _FIG_AFTER = set(IC["person_object"]), set(IC["particles"]), set(IC["figure_after"])
_LIMBS, _OUTFLOW, _GARMENTS = set(IC["severable"]), set(IC["outflow"]), set(IC["garments"])
_COVERED, _COVERING = set(IC["covered"]), set(IC["covering"])
_PARTS = set(CR["body_parts"])
_LOC_PREPS = {"on", "across", "above", "below", "over", "along", "under", "in", "to"}


def _rank(t: str) -> int:
    """The injury rank of a damage word in any inflection ('broken' 3, 'gashed' 2), 0 if it is none."""
    return max((_DAMAGE.get(x, 0) for x in P.lemmas(t)), default=0)


def _part(t: str) -> bool:
    return t in _PARTS or bool(P.lemmas(t) & _PARTS)


def _first_person(toks: list[str], k: int, people: People):
    """The first person named (or a subject pronoun) before token k: the clause's subject for an elided owner."""
    for i in range(k):
        hit = people.ending(toks, i)
        if hit and (hit[2] == 0 or toks[hit[2] - 1] not in _PREPS):
            return hit[:2]
        if toks[i] in _SUBJ_PRON and people.pronoun(toks[i]):
            return people.pronoun(toks[i])
    return None


def _figure_after(toks: list[str], i: int) -> bool:
    """'broken his back for this stall', 'split his sides laughing': a purpose or a gerund after the part is a figure."""
    return i < len(toks) and (toks[i] in _FIG_AFTER or (toks[i].endswith("ing") and len(toks[i]) > 4))


def _phrasal(toks: list[str], i: int) -> bool:
    """A damage word used as a phrasal verb: 'breaks into a smile', 'cuts in', 'snaps at', 'breaks off'."""
    return i + 1 < len(toks) and toks[i + 1] in _PARTICLES and not (i + 2 < len(toks) and _part(toks[i + 2]))


def _np_start(toks: list[str], i: int) -> int:
    """Where the noun phrase that ends with the part at token i begins: 'the stallholder's left arm' -> 'the'."""
    j = i - 1
    while j >= 0 and j >= i - 4 and toks[j] not in _PREPS and toks[j] not in (",", ";", ":", "and", "but"):
        if toks[j] in _POSS or toks[j] in _DETS:
            return j
        if toks[j] == "'s":
            j -= 1
            continue
        j -= 1
    return i


def _injury_hits(toks: list[str], people: People) -> list[tuple]:
    """(who, rank, k, e) for each injury predicate bound to a person: on a body part (its owner), on the person, or as
    blood flowing to a part or a garment. See injury_claims."""
    hits, n = [], len(toks)
    for i, t in enumerate(toks):
        if _part(t):
            owner = _owner(toks, i, people)
            s = _np_start(toks, i)
            prev = toks[s - 1] if s > 0 else ""
            a = i - 1                                        # attributive: "his broken nose", "a bleeding arm"
            while a > s and (toks[a] in ADVS or toks[a] in ("left", "right")):
                a -= 1
            if a >= s and a < i and _rank(toks[a]) and not _figure_after(toks, i + 1):
                hits.append((owner or _first_person(toks, a, people), _rank(toks[a]), a, a + 1))
                continue
            if prev and _rank(prev) and not _phrasal(toks, s - 1) and not _figure_after(toks, i + 1):
                hits.append((owner or _first_person(toks, s - 1, people), _rank(prev), s - 1, s))   # "breaks his jaw"
                continue
            if prev and P.lemmas(prev) & {"lose"} and P.lemmas(t) & _LIMBS:        # "lost my right hand"
                hits.append((owner or _first_person(toks, s - 1, people), 3, s - 1, s))
                continue
            if toks[i + 1:i + 4] == ["to", "the", "bone"] and owner:            # "opens his arm to the bone"
                hits.append((owner, 2, i + 1, i + 4))
                continue
            if prev in _LOC_PREPS and s >= 2:                                    # "a gash on his brow", "a cut across your palm"
                w = next((j for j in range(s - 2, max(-1, s - 6), -1) if toks[j] in _WOUNDS), None)
                if w is not None and (w == 0 or toks[w - 1] not in _PREPS or toks[w - 1] == "with"):
                    hits.append((owner or _first_person(toks, w, people), _WOUNDS[toks[w]], w, w + 1))
                    continue
            if prev in _PREPS and prev != "of":              # a part after a preposition is no subject ('two of your fingers' is)
                continue
            j = i + 1                                        # the part as subject: "your nose breaks", "his arm hangs broken"
            while j < n and j <= i + 4 and toks[j] in _AUX | ADVS | {"and", "badly", "hangs", "hang", "looks", "look", "left"}:
                j += 1
            if j < n and _rank(toks[j]) and not _phrasal(toks, j):
                hits.append((owner, _rank(toks[j]), j, j + 1))
            elif j < n and toks[j] in ("a", "an") and "blood" in toks[j:j + 5]:   # "his face is a mess of blood"
                hits.append((owner, 2, j, j + 1))
        elif t in _WOUNDS and i and toks[i - 1] in _POSS | {"the"} and not (i + 1 < n and _part(toks[i + 1])):
            who = people.pronoun(toks[i - 1]) if toks[i - 1] in _POSS else _first_person(toks, i, people)
            hits.append((who, _WOUNDS[t], i, i + 1))     # "clutches at the wound", "his wound"
        elif P.lemmas(t) & _PERSON_OBJ and not _phrasal(toks, i):
            obj = people.starting(toks, i + 1)               # "stabbed him", "stabs the apprentice"
            if obj and (obj[2] >= n or toks[obj[2]] not in {"'s"} | _PARTICLES):
                hits.append((obj[:2], _rank(t), i, i + 1))
        if t == "blood" and i + 1 < n and P.lemmas(toks[i + 1]) & _OUTFLOW:   # "blood runs down her arm", "blood soaks your sleeve"
            for d, x in enumerate(toks[i + 2:i + 9]):
                if _part(x) or x in _GARMENTS or P.lemmas(x) & _GARMENTS:
                    hits.append((_owner(toks, i + 2 + d, people), 2, i, i + 2))
                    break
                if x in (",", ";", "and", "but"):
                    break
        elif t in _COVERED:                                  # "covered in your own blood", "the apprentice's shirt is soaked"
            tail = toks[i + 1:i + 6]
            if set(tail) & _COVERING and set(tail) & {"in", "with"}:
                who = _subject(toks, i, people)
                j = _back(toks, i)
                if who is None and j >= 2 and toks[j - 1] == "'s":
                    hit = people.ending(toks, j - 2)
                    who = hit[:2] if hit else None
                elif who is None and j >= 1 and toks[j - 1] in _POSS:
                    who = people.pronoun(toks[j - 1])
                hits.append((who, 2, i, i + 1))
    for k, e in _find(toks, list(_STATES)):                 # the person in an injured state: "is bleeding", "lies out cold"
        nxt = toks[e] if e < n else ""
        if nxt in _DETS | _POSS | _OBJ_PRON or nxt in _PARTICLES - {"in", "with", "at"} or nxt in ("the", "a", "an"):
            continue                                         # "bleeding the town dry", "cut him off", "is cut up about it"
        if toks[k] == "cut" and not (_back(toks, k) >= 0 and toks[_back(toks, k)] in _BE):
            continue                                         # "cut" is a state only in the passive: "is cut badly"
        who = _subject(toks, k, people)
        if who is None and toks[k:e] in (["out", "cold"], ["knocked", "out"]):
            hit = people.ending(toks, k - 1) if k else None  # "lays the stallholder out cold"
            who = hit[:2] if hit else None
        if who:
            hits.append((who, _STATES[tuple(toks[k:e])], k, e))
    for i, t in enumerate(toks):                             # "the stallholder bleeds", "you bleed from a cut"
        if P.lemmas(t) & {"bleed"} and not t.endswith("ing") and not (i + 1 < n and toks[i + 1] in _OBJ_PRON | _DETS | _POSS):
            who = _subject(toks, i, people)
            if who:
                hits.append((who, 2, i, i + 1))
    return hits


def injury_claims(text: str, refs, pc: str, allowed: dict, speaker: str | None = None) -> list[str]:
    """'word (who)' for each injury the text cleanly asserts on a person's body that is worse than canon allows
    (`allowed`: id -> worst rank). Bound, not near: a damage word on a part's owner ('your nose breaks', 'his broken nose',
    'breaks his arm', 'a gash on his brow', 'lost my hand'), on a person ('is bleeding', 'stabbed him', 'out cold'),
    blood flowing to a part or a garment ('blood runs down her arm', 'blood soaks your sleeve'). A damage word used as a
    phrasal verb ('breaks into a smile', 'cuts in'), on a thing ('breaks the seal'), with a figure after the part ('broken
    his back for this stall') or in a framed clause is no injury."""
    people = People(refs, pc, speaker)
    out: list[str] = []
    for sent in _sentences(text):
        toks = tokens(sent)
        q = sent.rstrip().rstrip('"”').endswith("?")
        for who, rank, k, e in _injury_hits(toks, people):
            if who is not None and not frame(toks, k, e, q) and rank > allowed.get(who[0], 0):
                out.append(f"{' '.join(toks[k:e])} ({who[1]})")
                break
    return out


# ----- sums of money -----
_POSSESS = [tuple(tokens(p)) for p in CL["possession"]]
_COIN_VERBS = set(CL["coin_verbs"])
_COIN_SEEN, _COIN_PURSE = set(CL["coin_seen_verbs"]), set(CL["coin_purse_words"])


def money_claims(sentence: str, allowed_amounts: set[int] | None, inventory: dict) -> list[tuple[str, str]]:
    """(kind, sum) for each sum the sentence cleanly states that canon does not back: the PC's purse with a sum other
    than the inventory's (`wrong_amount`), or any other sum that no beat or plan of the turn carries (`unearned_goods`;
    `allowed_amounts` None means the turn moves money of an unstated sum, so only the purse is judged). Hypotheticals
    ("wouldn't give two copper for it") and memories state no sum."""
    out = []
    toks = tokens(sentence)
    q = sentence.rstrip().endswith("?")
    owned = any(tuple(toks[i:i + len(p)]) == p for p in _POSSESS for i in range(len(toks)))
    for a in P.amounts(sentence):
        k = len(tokens(sentence[:a["start"]]))
        e = k + len(tokens(a["text"]))
        if frame(toks, k, e, q):
            continue
        if owned and a["coin"] in ("copper", "silver", "gold"):
            if a["value"] != inventory.get(a["coin"], 0):
                out.append(("wrong_amount", a["text"]))
            continue
        if a["coin"] in ("copper", "silver", "gold") and a["value"] and a["value"] == inventory.get(a["coin"], 0) and set(toks) & _COIN_PURSE and not set(toks) & _COIN_VERBS:
            continue                                       # exactly what the purse holds: the purse described, not money earned
        if a["value"] == 1 and re.match(r"(?:a|an|one)\b", a["text"], re.I) and not set(toks) & _COIN_VERBS and (
                set(toks) & _COIN_SEEN or re.search(r"\boff\s+(?:the|your|its)\s+(?:price|cost|bill|fee)\b", sentence, re.I)):    # "knocks a copper off the price"
            continue                                       # "a silver coin gleams in a puddle": a thing seen, no money moves
        if allowed_amounts is not None and a["value"] not in allowed_amounts:
            out.append(("unearned_goods", a["text"]))
    return out


def beat_amounts(text: str) -> set[int]:
    return {a["value"] for a in P.amounts(text)} | {int(n) for n in re.findall(r"\b(\d+)\b", text)}


def unsupported_claims(text: str, ref_phrases: list[str], *, death: bool = True, transfer: bool = True,
                       refs=(), pc: str = "", allowed_amounts: set[int] | None = frozenset()) -> list[tuple[str, str]]:
    """Claims no event backs: a present person cleanly asserted dead or killed (`status_contradiction`), or a sum of
    money stated that no beat carries (`unearned_goods`). `death`/`transfer` say whether such a claim is to be judged
    at all; `ref_phrases` are bare names or roles (referee beats), `refs` the reference sheet (pronouns bind too)."""
    people = People(refs, pc, phrases=ref_phrases)
    out = []
    for sent in _sentences(text):
        if death:
            out += [("status_contradiction", f"{lab}: {pred}") for _, lab, pred in death_claims(sent, people)]
        if transfer:
            out += [x for x in money_claims(sent, allowed_amounts, {}) if x[0] == "unearned_goods"]
    return out


_RELATION = set(CR["relation_words"])


def backstory_claims(sentence: str, people: People, given: str) -> list[str]:
    """Invented kin history for a present person (VAL-02): 'the stallholder's wife died two winters back', 'he lost his
    wife'. A relation the contract never mentions, given a death or a loss in a clean assertion."""
    toks = tokens(sentence)
    q = sentence.rstrip().endswith("?")
    out = []
    for k, t in enumerate(toks):
        if t not in _RELATION or t in given:
            continue
        own = _owner(toks, k, people)
        if not own:
            continue
        rest = toks[k + 1:k + 5]
        died = bool(_find(rest, _D_STATE) or _find(rest, _D_IDIOM) or any(P.lemmas(x) & (_DIE | _KILL) for x in rest))
        lost = k >= 2 and toks[k - 2] in ("lost", "buried", "mourns", "mourned") or k >= 3 and toks[k - 3] in ("lost", "buried")
        if (died or lost) and not frame(toks, k, k + 1, q):
            out.append(f"{own[1]}'s {t}")
    return out


def absent_claims(sentence: str, name: str) -> bool:
    """An absent person named as here or acting now (subject of a clean clause): 'Mara stands at the bar'. Gossip,
    memories, possessives and mentions after a preposition ('something about Thaedern's temper') are not claims."""
    toks = tokens(sentence)
    nt = tokens(name)
    q = sentence.rstrip().endswith("?")
    for i in range(len(toks) - len(nt) + 1):
        if toks[i:i + len(nt)] != nt:
            continue
        e = i + len(nt)
        if e < len(toks) and toks[e] == "'s" and (e + 1 >= len(toks) or toks[e + 1] not in _BE | {"here", "at", "in"}):
            continue
        if i and toks[i - 1] in _PREPS | {"that", "remembers", "remember"}:
            continue
        if not frame(toks, i, e, q):
            return True
    return False


TIME_CLAIMS = [(tw, [re.compile(p.replace("{T}", re.escape(tw)), re.I) for p in CR["time_claims"]]) for tw in CR["time_words"]]
WEATHER_CLAIMS = {k: [re.compile(p, re.I) for p in v] for k, v in CR["weather_state_claims"].items()}
CANON_BLOCK = frozenset(CR["canon_block"])


def sev(kind: str) -> str:
    """A claim that contradicts canon (a death, coin, goods, an injury) blocks: the template floor is the right
    fallback for it. Softer drift (time, weather, an absent name) is a repair."""
    return "block" if kind in CANON_BLOCK else "repair"


def time_claim(sentence: str, ok: set[str]) -> str | None:
    """The time word a sentence asserts about the present moment, when it is not one of `ok`."""
    for tw, rxs in TIME_CLAIMS:
        if tw not in ok and any(rx.search(sentence) for rx in rxs):
            return tw
    return None


_WEATHER_AFTER = P.PREPS | {"hard", "harder", "heavily", "lightly", "softly", "gently", "steadily", "again", "still", "now", "outside", "all",
                             "today", "tonight", "and", "but", "so", "here", "there", "since", "already"}


def weather_claim(sentence: str, ok: set[str]) -> str | None:
    """The weather a sentence asserts now, unless the weather verb takes an object: 'it is raining questions' is a
    figure (R6D); 'it is raining hard' and 'it is raining on the roofs' are claims."""
    for w, rxs in WEATHER_CLAIMS.items():
        if w in ok:
            continue
        for rx in rxs:
            m = rx.search(sentence)
            if not m:
                continue
            nxt = re.match(r"\s+([a-z']+)", sentence[m.end():].lower())
            if nxt and nxt.group(1) not in _WEATHER_AFTER and m.group(0).lower().rstrip().endswith("ing"):
                continue
            return w
    return None


_WN = CR["weather_nouns"]
_WN_WORDS, _WN_BE, _WN_FOLLOW = _WN["words"], set(_WN["be_complements"]), set(_WN["verb_followers"])
_WN_HABIT, _WN_NOT = set(_WN["habitual"]), set(_WN["not_verbs"])
_WN_ADV = {"still", "now", "already", "softly", "gently", "thickly", "lightly", "steadily", "slowly", "quietly", "heavily", "hard", "thinly"}


def _finite(toks: list[str], j: int) -> bool:
    """Token j is the present-tense verb of the clause it starts: 'is falling', 'settles on', 'covers the', 'drums softly'."""
    v = toks[j] if j < len(toks) else ""
    nxt = toks[j + 1] if j + 1 < len(toks) else ""
    if v in ("is", "are", "'s"):
        return nxt in _WN_BE or (nxt.endswith("ing") and len(nxt) > 4)
    if v.endswith("ing") and len(v) > 4:
        return True                                        # "snow falling on the roofs": a participle clause, still now
    if len(v) < 4 or not v.endswith("s") or v.endswith(("ss", "us", "is")) or v in _WN_NOT:
        return False
    return nxt in ("", ",", ";", ":", "and", "but") or nxt in _DETS or nxt in _PREPS or nxt in _WN_FOLLOW or nxt.endswith("ly")


def weather_noun_claim(sentence: str, ok: set[str]) -> str | None:
    """The weather a sentence asserts by making a weather noun the subject of a present-tense clause, whatever the verb
    ('Snow settles on the wall'); None when the noun is an object, a modifier, after a preposition, or the clause is
    framed (a condition, memory, report, negation) or habitual ('snow falls here every winter'). R6D's claim approach:
    a predicate bound to its subject, not a word list of verbs."""
    toks = tokens(sentence)
    q = sentence.rstrip().endswith("?")
    for i, t in enumerate(toks):
        key = _WN_WORDS.get(t)
        if not key or t in ok or key in ok:
            continue
        if i and (toks[i - 1] in _PREPS or toks[i - 1] == "'s"):
            continue                                       # "the smell of rain", "talk of snow": an object, not the subject
        j = i + 1
        while j < len(toks) and (toks[j] in _WN_ADV or toks[j] in _WN_HABIT or (toks[j].endswith("ly") and len(toks[j]) > 3)):
            j += 1
        if j >= len(toks) or not _finite(toks, j) or toks[j] in _WN_NOT:
            continue
        if set(toks[i + 1:]) & _WN_HABIT or frame(toks, i, j + 1, q):
            continue
        return t
    return None


def check_prose(segs: list[P.Segment], *, names: dict[str, str], present: set[str], remembered: str, part: str,
                weather: str, inventory: dict, refs: list | tuple = (), beat_text: str = "", parts: list | tuple = (),
                injury: dict | None = None, pc: str = "", allowed_amounts: set[int] | None = None, given: str = "",
                body: dict | None = None) -> list[P.Finding]:
    """Prose claims that contradict canon: absent people described as here, a claim that it is another time of
    day or other weather now, the purse with a sum it does not hold, a present person cleanly asserted dead, a sum of
    money no beat carries, an injury worse than any the turn's events or standing conditions give, invented kin
    history. Lines inside quotes are speech and judged as testimony (check_testimony). `refs` are the people present
    (name, epithet, pronoun); `beat_text` is the contract's beat facts, the only source of a death or a transfer;
    `allowed_amounts` the sums the beats and plans carry (default: read from `beat_text`); `parts` the parts of the
    day a move or wait crossed; `injury` maps entity id to the worst injury rank allowed; `given` is the contract's
    own wording (a relation it mentions is not invented)."""
    beats_low = beat_text.lower()
    death_beat = bool(_DEATH_RE.search(beats_low)) or "kill" in beats_low
    transfer_beat = bool(_TRANSFER_BEAT_RE.search(beats_low))
    if allowed_amounts is None:
        allowed_amounts = beat_amounts(beat_text)
    if transfer_beat and not allowed_amounts:
        allowed_amounts = None                              # money moves this turn, by a sum the beats do not state
    people = People(refs, pc)
    given_low = (given or beat_text).lower()
    out = []
    ok_part = {w for p in {part, *parts} for w in CR["part_words"].get(p, [])} | {p for p in parts}
    ok_weather = set(CR["weather_words"].get(weather, []))
    for i, s in enumerate(segs):
        if s.source != "model" or s.kind in ("speech", "detail"):
            continue
        text = P.unquoted(s.text)
        low = text.lower()
        for name, eid in names.items():
            if eid not in present and re.search(rf"\b{re.escape(name.lower())}\b", low) and name.lower() not in remembered:
                hit = next((x for x in _sentences(text) if absent_claims(x, name)), None)
                if hit:
                    out.append(P.Finding("absent_person", "repair", i, name, span=hit))
        for sent in P.sentences(low):
            tw = time_claim(sent, ok_part)
            if tw:
                out.append(P.Finding("wrong_time_of_day", "repair", i, f"{tw} at {part}", span=sent))
                break
        for sent in P.sentences(low):
            ww = weather_claim(sent, ok_weather) or weather_noun_claim(sent, ok_weather)
            if ww:
                out.append(P.Finding("wrong_weather", "repair", i, f"{ww} in {weather}", span=sent))
                break
        for sent in _sentences(text):
            if not death_beat:
                out += [P.Finding("status_contradiction", sev("status_contradiction"), i, f"{lab} described as dead ({pred})", span=sent)
                        for _, lab, pred in death_claims(sent, people)]
            out += [P.Finding(k, sev(k), i, d, span=sent) for k, d in money_claims(sent, allowed_amounts, inventory)]
            out += [P.Finding("invented_backstory", "repair", i, d, span=sent) for d in backstory_claims(sent, people, given_low)]
            if injury is not None:
                out += [P.Finding("injury_unsupported", sev("injury_unsupported"), i, d, span=sent)
                        for d in injury_claims(sent, refs, pc, injury)]
            if body is not None:                           # Realism: hunger or weariness canon does not give (phase 47)
                from . import survival as SURV
                out += [P.Finding("body_unsupported", "repair", i, d, span=sent) for d in SURV.body_claims(sent, body, beats_low)]
    return out


_ROLE_WORDS = {r.split()[-1] for r in json.loads((Path(__file__).resolve().parents[1] / "rules" / "social.json").read_text())["rank"]}
_PERSON_NOUNS = _ROLE_WORDS | set(CR["relation_words"]) | set(CL["history_markers"][:CL["history_markers"].index("regent") + 1])
_NAME_RE = re.compile(r"(?<![\w'])([A-Z][a-z]{2,})\b")
_DEATH_WORDS = {w for x in DC["states"] + DC["idioms"] for w in tokens(x)} | _DIE | _KILL | {"died", "dies", "drowned", "killed", "hanged",
                                                                                          "buried", "slain", "murdered", "grave", "corpse"}


def _hearsay(sentence: str, people: People) -> list[str]:
    """People a spoken line names who are not on the sheet (absent, or never seen): 'the innkeeper', 'old Maren', 'my husband'.
    A person noun is a role of the world, a relation or a title; a name is a capitalised word that is not the first of the
    sentence (or is, before a death predicate)."""
    toks = tokens(sentence)
    out = []
    for i, t in enumerate(toks):
        if t not in _PERSON_NOUNS or people.ending(toks, i):
            continue
        if i == 0 or toks[i - 1] in _DETS | _POSS | {"our"}:
            out.append(t)                                  # "the innkeeper", "my husband"
        elif i >= 2 and toks[i - 2] in _DETS | _POSS | {"our"} and toks[i - 1] not in P.GRAMMAR:
            out.append(f"{toks[i - 1]} {t}")               # "the gate warden", "the night watchman"
    words = sentence.split()
    for m in _NAME_RE.finditer(sentence):
        w = m.group(1).lower()
        first = m.start() == len(sentence) - len(sentence.lstrip())
        if w in P.STOP or w in GRAMMAR_WORDS or w in _DEATH_WORDS or people.ending(tokens(m.group(1)), 0):
            continue
        if first and not (len(words) > 1 and (P.lemmas(words[1].lower().strip(".,;!?")) & (_DIE | {"is", "was"}))):
            continue
        out.append(w)
    return out


GRAMMAR_WORDS = P.GRAMMAR | set(P.ADVERBS) | {"old", "poor", "young", "little", "dear", "aye", "nay", "well", "yes", "no", "oh", "ah"}


def check_testimony(segs: list[P.Segment], beats: list[dict], *, refs=(), pc: str = "", injury: dict | None = None,
                    grounding: str = "") -> list[P.Finding]:
    """An NPC's line is canon testimony (it becomes an utterance), so its claims about the world are checked against
    what the speaker can know, as claims, not words (R6D, VAL-05, RV6-09): a person present (or the PC, or the speaker)
    cleanly said to be dead or hurt beyond canon is `speech_contradicts_canon`; a death told of anyone else ('the innkeeper's
    dead', 'Old Maren drowned') that nothing the speaker knows supports (`grounding`: the plan, their memories, recent lines,
    the scene) is `speech_unfounded`, as is history told with a past-time anchor that names a title, a death, a war or a
    disaster nothing supports. A bare predicate answers for the person just named ('The innkeeper? Dead.'). A planned lie
    (`denied`) is the plan's own claim. All are repairs; code holds a line that keeps them to its plan (narration.hold_to_plan)."""
    plans = {b["id"]: b.get("speech") or {} for b in beats if b.get("speech")}
    ground = set(tokens(grounding))
    known_death = bool(ground & _DEATH_WORDS)
    out = []
    for i, s in enumerate(segs):
        if s.kind != "speech" or s.source != "model":
            continue
        pl = plans.get(s.beat or "", {})
        if pl.get("denied"):
            continue
        line = " ".join(P.QUOTED_RE.findall(s.text)) or s.text.strip('"')
        people = People(refs, pc, speaker=s.speaker)
        last, adhoc = None, set()                          # the person the line last named: an elided subject is theirs
        for sent in _sentences(line):
            heard = _hearsay(sent, people)
            adhoc |= set(heard)
            local = People(refs, pc, speaker=s.speaker, phrases=heard)
            toks = tokens(sent)
            dead = death_claims(sent, local)
            if not dead and last and toks and (_find(toks[:2], _D_STATE) or P.lemmas(toks[0]) & (_DIE | _KILL)) \
                    and not frame(toks, 0, 1, sent.rstrip().endswith("?")):
                dead = [(last[0], last[1], toks[0])]       # "The innkeeper? Dead."
            named = [x for x in (local.starting(toks, j) for j in range(len(toks))) if x]
            last = (named[-1][0], named[-1][1]) if named else last
            for eid, lab, pred in dead:
                if eid in adhoc:
                    if not (known_death and lab.split()[-1] in ground):
                        out.append(P.Finding("speech_unfounded", "repair", i, f"says {lab} is dead, which nothing they know supports", span=sent))
                else:
                    out.append(P.Finding("speech_contradicts_canon", "repair", i, f"says {lab} is dead", span=sent))
                break
            if dead:
                continue
            if injury is not None:
                hurt = injury_claims(sent, refs, pc, injury, speaker=s.speaker)
                if hurt:
                    out.append(P.Finding("speech_contradicts_canon", "repair", i, f"claims an injury: {hurt[0]}", span=sent))
                    continue
            if _HISTORY_RE.search(sent.lower()):
                novel = [w for w in toks if w in _HISTORY_MARKERS and w not in ground]
                if novel:
                    out.append(P.Finding("speech_unfounded", "repair", i, f"tells history nothing supports ({novel[0]})", span=sent))
    return out


_HISTORY_RE = re.compile(CL["history_anchor"], re.I)
_HISTORY_MARKERS = set(CL["history_markers"])


def unmet_names(segs: list[P.Segment], unmet: dict[str, str], introduced: set[str] = frozenset()) -> list[P.Finding]:
    """A person the PC has not met is described, never named (ARC-13). In model narration the name is replaced by
    the epithet in code (auto), an appositive echo ("Grirn, the smith," -> "the smith") collapsed; in a spoken line
    the speaker's own introduction is allowed (`introduced`), anyone else's unmet name is a repair."""
    table = {n: ep for n, ep in unmet.items() if n and len(n) >= 3 and n not in introduced}
    for n, ep in list(table.items()):                   # the surname alone names them too ("Ask Babury"), R6D
        last = n.split()[-1] if len(n.split()) > 1 else ""
        if len(last) >= 3 and last not in introduced:
            table.setdefault(last, ep)
    if not table:
        return []
    names_re = "|".join(re.escape(n) for n in sorted(table, key=len, reverse=True))
    # a name in any case ("SEN") when it is written as a name (capital first), never the common word ("ford")
    pat = re.compile(r"(?<![\w'])(?=[A-Z])(?i:(%s))(?![\w])" % names_re)
    lookup = {n.lower(): ep for n, ep in table.items()}
    out = []
    for i, s in enumerate(segs):
        if s.source != "model" or s.kind == "detail":
            continue
        if s.kind == "speech":
            m = pat.search(s.text)
            if m:
                out.append(P.Finding("unmet_name", "repair", i, m.group(1)))
            continue
        if not pat.search(s.text):
            continue
        t = pat.sub(lambda m: lookup[m.group(1).lower()], s.text)
        for ep in set(table.values()):                  # "the smith, the smith," -> "the smith"
            t = re.sub(rf"({re.escape(ep)})(?:'s)?,?\s+{re.escape(ep)},?", r"\1", t, flags=re.I)
        t = re.sub(r"(^|[.!?]\s+)([a-z])", lambda m: m.group(1) + m.group(2).upper(), t)
        s.text = t
        out.append(P.Finding("unmet_name_described", "auto", i))
    return out


def audit(store) -> list[dict]:
    """Whole-campaign continuity audit: binding details rewritten without a retcon, and shipped scenes that
    still carried continuity findings."""
    problems = []
    seen: dict[tuple, str] = {}
    for e in store.events():
        if e["kind"] == "author" and e["payload"].get("section") == "details" and "patch" in e["payload"]:
            for line in e["payload"]["patch"].splitlines():
                k, _, v = line.partition(":")
                key = (e["payload"]["entity"], k.strip())
                if key in seen and seen[key] != v.strip() and not e["payload"].get("retcon"):
                    problems.append({"turn": e["turn"], "kind": "detail_rewritten", "detail": f"{key} {seen[key]} -> {v.strip()}"})
                seen[key] = v.strip()
    kinds = {"absent_person", "wrong_time_of_day", "wrong_weather", "wrong_amount", "detail_conflict", "status_contradiction", "unearned_goods",
             "injury_unsupported"}
    for t in sorted(store.scenes_text()):
        sc = store.scene(t)
        shipped = {f["kind"] for f in sc["meta"].get("final_findings", [])} & kinds
        if shipped:
            problems.append({"turn": t, "kind": "shipped_with", "detail": sorted(shipped)})
    return problems


# ---------- answers from memory: the line is held to the memory it answers from (CTX7-07) ----------

_DATE_RE = re.compile(r"\((?:[^()]*\b(?:ago|today|yesterday|earlier|just now|last)\b[^()]*)\)", re.I)


def is_memory_plan(pl: dict) -> bool:
    """A plan that answers from the speaker's memory: an answer whose `say` starts "remembers:" or that names the memory
    events it answers from (`memory_refs`). A plan that merely carries memories as context (`remembers` on a greeting or a
    price) is not one."""
    return pl.get("act") == "answer" and bool(pl.get("memory_refs") or str(pl.get("say", "")).startswith("remembers:"))


def cited_memory(pl: dict) -> str:
    """The memory an answer is about: the body of its own "remembers:" say, plus the text of each event it cites by reference
    (`memory_refs`, resolved into `memory_cites`). The speaker's other memories (`remembers`) are context, not the answer."""
    say = str(pl.get("say", ""))
    body = say.split(":", 1)[1] if say.startswith("remembers:") else ""
    cites = [c.get("text", "") for c in pl.get("memory_cites") or [] if isinstance(c, dict)] if pl.get("memory_refs") else []
    return " ".join(cites + [body])


_PC_LABEL = {"stranger"}              # recall.pc_label: how a speaker's memory says the PC before the name is given


def _forms(words: list[str]) -> set[str]:
    return {x for w in words for x in P.lemmas(w)}


def check_remembered(segs: list[P.Segment], beats: list[dict]) -> list[P.Finding]:
    """A line that answers from memory is canon (an utterance) and the plan already carries the memory, so it is checked
    against the memory cited, as claims: any sum it states is one the memory carries; it engages the remembered event
    (shares its content, so it neither changes the subject nor answers a different question); and it does not deny what
    the memory records (a negation of the event's own words that the memory itself does not make). Repairs of that line;
    code holds a line that keeps them to its plan (narration.hold_to_plan). Whether the words are true to the event beyond
    this needs a model: the typed interface is Judge(line, cited_event) -> supports | contradicts | unrelated | unsure."""
    plans = {b["id"]: b.get("speech") or {} for b in beats if b.get("speech")}
    out = []
    for i, s in enumerate(segs):
        pl = plans.get(s.beat or "", {})
        if s.kind != "speech" or s.source != "model" or not is_memory_plan(pl) or pl.get("denied") or pl.get("guarded"):
            continue
        cited = _DATE_RE.sub(" ", cited_memory(pl))
        if not cited.strip():
            continue
        line = " ".join(P.QUOTED_RE.findall(s.text)) or s.text.strip('"')
        have = {a["value"] for a in P.amounts(cited)}
        said = {a["value"] for a in P.amounts(line)}
        if said - have:
            out.append(P.Finding("speech_off_memory", "repair", i, "states a sum the memory does not carry", span=line))
            continue
        body = [w for w in P.content_words(cited) if len(w) >= 4 and w not in _PC_LABEL]
        lf = _forms(P.words(line))
        hits = sum(1 for w in set(body) if P.lemmas(w) & lf) + (1 if have and said & have else 0)
        need = min(2, len(set(body)) + len(have))
        if need and hits < need:
            out.append(P.Finding("speech_off_memory", "repair", i, "does not answer from the memory cited", span=line))
            continue
        for sent in _sentences(line):
            toks = tokens(sent)
            if set(toks) & _NEG and not set(tokens(cited)) & _NEG and _forms(toks) & _forms(body):
                out.append(P.Finding("speech_off_memory", "repair", i, "denies what the memory records", span=sent))
                break
    return out
