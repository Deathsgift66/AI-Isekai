"""Social intelligence: rank, manners, lies told and lies caught, probing, public and private
(docs/systems/17_social_intelligence.md).

NPCs read the social situation, not just the words. Rank sets patience and the cost of favours. Insults and
flattery register. A person with a reason to hide something and a loose relationship with the truth denies
it, and the denial is recorded as a lie in canon (they hold what they deny). A person who remembers the player
catches the player's lies about who they are or whether they have met. Pressing on someone's secret twice
makes them ask why. Private matters wait for private moments.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

SO = json.loads((Path(__file__).resolve().parents[1] / "rules" / "social.json").read_text())
FLATTER = re.compile(SO["flattery"], re.I)


def rank(npc: dict) -> int:
    return SO["rank"].get(npc.get("role", ""), 0)


_SELF = re.compile(r"\b(?:i|i'm|i am|i was|i were|i've been|i have been|call me)\s+(?:[\w']+\s+){0,2}$")
_NEG = re.compile(r"(?:\b(?:don't|do not|never|no|not|won't|would not|wouldn't|nor)|n't)\s+(?:[\w']+\s+){0,3}$")   # words may carry a contraction ("he's")
_REPORTED = re.compile(r"\b(?!(?:i|you|we)\b)\w+\s+(?:said|says|told me|threatened|swore|warned me|called me)\b[^,.;:!?]*$")
_ADDR = re.compile(r"\b(?:you|your|yours|yourself|thou|thee|ye)\b")
_THIRD = {"he", "she", "they", "it", "i", "we", "him", "her", "them", "his", "their", "my", "our", "me", "this", "that", "there", "who",
          "he's", "she's", "they're", "it's", "i'm", "we're", "i'd", "i'll", "i've", "everyone", "someone", "anyone", "people"}
_HEDGE = re.compile(r"\b(?:if|whether|called|calls|call|said|says|so-called|supposing|suppose|maybe|perhaps)\b")


def hit(rx: re.Pattern, text: str) -> bool:
    """rx matches somewhere in text outside self-reference, negation and reported speech ("I was a fool", "I would never
    threaten you", "he said he'd kill me")."""
    t = text.lower()
    for m in rx.finditer(t):
        before = re.split(r"[,.;:!?]", t[:m.start()])[-1]
        if _SELF.search(before) or _NEG.search(before) or _REPORTED.search(before):
            continue
        if m.group(0) == "remember" and t[m.end():].lstrip().startswith("to "):      # "remember to lock the door"
            continue
        return True
    return False


def manner(text: str) -> str | None:
    if insult_read(text):
        return "insult"
    if FLATTER.search(text):
        return "flattery"
    return None


# ---------- the player's words as clauses (RV6-05, RV6-06) ----------
# Threats and insults are read from who does what to whom, not from words. A clause is split into its subject, its modality
# (will, could, would ...), its negation, its verb and its object; the word classes (rules/speech.json threat_reading,
# insult_reading) say only what a verb or a noun means.
_SR = json.loads((Path(__file__).resolve().parents[1] / "rules" / "speech.json").read_text())
TR, IR = _SR["threat_reading"], _SR["insult_reading"]
_HARM, _FATE, _LIFE, _HORIZON = set(TR["harm"]), set(TR["fate"]), set(TR["life"]), set(TR["horizon"])
_SEIZE, _BODY, _DISCLOSE, _PROPERTY = set(TR["seize"]), set(TR["body"]), set(TR["disclose"]), set(TR["property"])
_ADVERSITY, _PITY, _RUIN = set(TR["adversity"]), set(TR["pity"]), set(TR["ruin"])
_IDIOMS = [tuple(i.split()) for i in TR["idioms"]]
_SAYING = set(TR["saying"])
_FUTURE, _CAPACITY = {"will", "shall", "would", "going"}, {"could", "might", "can", "may"}
_AUXW = _FUTURE | _CAPACITY | {"to", "am", "are", "is", "be", "been", "do", "does", "did", "have", "has", "had", "must", "should", "just",
                               "really", "surely", "soon", "then", "also", "get", "gets", "got"}
_NEGW = {"not", "never", "no"}
_SUBJ = {"i", "we", "you", "he", "she", "they", "it", "nobody", "someone", "somebody", "everyone", "something", "anything", "nothing", "there"}
_DETW = {"the", "a", "an", "this", "that", "these", "those", "your", "my", "his", "her", "their", "our", "every", "some", "one", "any"}
_LINKS = {"or", "unless", "otherwise", "and", "if", "before", "when", "until", "but", "so", "else"}
_CONTR = [(r"\bwon't\b", "will not"), (r"\bcan't\b", "can not"), (r"\bshan't\b", "shall not"), (r"n't\b", " not"), (r"'ll\b", " will"),
          (r"'re\b", " are"), (r"'ve\b", " have"), (r"'m\b", " am"), (r"'d\b", " would"), (r"\b(he|she|it|that|there|who|what)'s\b", r"\1 is"),
          (r"\bgonna\b", "going to")]


def words(text: str) -> list[str]:
    """Lower-case words with contractions expanded ('you'll' -> 'you will'), punctuation kept as clause marks."""
    t = text.lower().replace("’", "'")
    for a, b in _CONTR:
        t = re.sub(a, b, t)
    return re.findall(r"[a-z]+(?:'s)?|[,.;:!?]", t)


def _lem(w: str) -> set[str]:
    from .prose import lemmas
    return lemmas(w.removesuffix("'s"))


@dataclass
class Clause:
    link: str                 # the word that joined it to the one before: or, unless, and, if ... ("" at the start)
    subj: list[str]           # its subject phrase ([] for an imperative)
    mods: set[str]            # auxiliaries and modals
    neg: bool
    verb: str
    rest: list[str]           # everything after the verb
    words: list[str]          # the whole clause


def clauses(text: str) -> list[Clause]:
    """The sentence's clauses, each split at its verb: 'Talk, or your daughter pays for it' -> [talk], [or | your daughter |
    pays | for it]. Good enough for short spoken lines; it never needs to know every verb, only where the subject ends."""
    out, cur, link = [], [], ""
    for w in words(text) + ["."]:
        if w in ",.;:!?" or (w in _LINKS and cur):
            scope = False                                  # a negated or hedged "I'm not saying ..." scopes over what it says
            while cur:
                c = _split(link, cur)
                c.neg = c.neg or scope
                inner = next((j for j, x in enumerate(c.rest[:2]) if x in ("i", "we") or (x == "you" and c.rest[j + 1:j + 2] and c.rest[j + 1] in _AUXW)), None)
                if inner is None or c.subj[:1] not in (["i"], ["we"], ["you"]) or not _lem(c.verb) & _SAYING:
                    out.append(c)
                    break
                out.append(Clause(c.link, c.subj, c.mods, c.neg, c.verb, c.rest[:inner], c.words[:len(c.words) - len(c.rest) + inner]))
                cur, link, scope = c.rest[inner:], c.link, c.neg     # "I swear I'll gut you": the sworn clause is its own
            cur, link = [], (w if w in _LINKS else ("" if w in ".!?;" else link))
            continue
        if w in _LINKS and not cur:
            link = w
            continue
        cur.append(w)
    return out


def _split(link: str, ws: list[str]) -> Clause:
    i, subj = 0, []
    if ws[0] in _SUBJ:
        subj, i = [ws[0]], 1
    elif ws[0] in _DETW:                                   # a noun phrase: "your little shop", "this stall"
        j = 2
        while j < len(ws) and j < 4 and ws[j] not in _AUXW and not _verbish(ws[j]):
            j += 1
        subj, i = ws[:j], j
    mods, neg = set(), False
    while i < len(ws) and (ws[i] in _AUXW or ws[i] in _NEGW):
        if ws[i] in ("have", "has", "had", "get", "got", "gets") and i + 1 < len(ws) and ws[i + 1] in _DETW | {"you", "it", "him", "her", "them"}:
            break                                          # a main verb: "I will have your tongue"
        neg = neg or ws[i] in _NEGW
        mods.add(ws[i])
        i += 1
    verb = ws[i] if i < len(ws) else ""
    return Clause(link, subj, mods, neg, verb, ws[i + 1:], ws)


def _verbish(w: str) -> bool:
    """Where a subject noun phrase ends: a word that is a verb of the reading's classes or plainly inflected as one."""
    from .prose import IRREGULAR
    return w in IRREGULAR or w.endswith("ed") or bool(_lem(w) & (_HARM | _FATE | _LIFE | _DISCLOSE | _SEIZE | {"happen", "go", "come"}))


def _theirs(np: list[str]) -> bool:
    """The listener or what is theirs: you, your daughter, this place, every finger you have."""
    return bool(np) and (np[0] in ("you", "yourself") or "your" in np[:3] or (np[0] in ("this", "that") and len(np) > 1 and bool(_lem(np[1]) & _PROPERTY))
                         or ("you" in np[1:5] and any(_lem(x) & _BODY for x in np[:4])))


def _object(rest: list[str]) -> list[str]:
    return rest[:next((k for k, w in enumerate(rest) if w in ("to", "for", "with", "at", "on", "in", "into", "by", "like", "off", "from")), len(rest))]


def _harm_to_listener(c: Clause, ultimatum: bool = False) -> bool:
    """The clause does harm to the listener or theirs: as the speaker's act on them ('I will break your arm', 'I take your
    tongue', 'I'll make you pay'), or as their fate ('you will pay for this', 'your inn burns', 'you will never walk again')."""
    v, lem, obj = c.verb, _lem(c.verb), _object(c.rest)
    if (c.subj[:1] in (["i"], ["we"]) or not c.subj) and not c.neg:   # the speaker acts ("I would never hurt you" does not)
        if lem & _HARM and _theirs(obj) and not (obj[:1] == ["you"] and obj[1:2] and obj[1] in _DETW):   # "cut you a slice": a gift
            return True
        if (lem & _SEIZE or ultimatum) and _theirs(obj) and any(_lem(x) & _BODY for x in obj[:4]):
            return True                                     # "I'll have your tongue"; "or I'll knock your teeth in"
        if v == "make" and obj[:1] == ["you"] and len(c.rest) > 1 and (_lem(c.rest[1]) & _FATE or c.rest[1] in ("wish", "speak", "talk")):
            return True
        if v == "see" and c.rest[:1] == ["you"] and len(c.rest) > 1 and _lem(c.rest[1]) & _FATE:
            return True                                     # "I'll see you hang"
        if lem & {"take", "seize", "have"} and len(obj) == 2 and obj[0] in ("your", "the", "this", "that") and _lem(obj[1]) & _PROPERTY:
            return True                                     # "I am taking the mill", "I will have your house"
    if _theirs(c.subj) or c.subj[:1] == ["you"]:              # the listener's fate
        if c.neg and lem & _LIFE and (set(c.rest[:3]) & _HORIZON or "live" in lem):
            return True                                     # "you will never walk again", "you will not see morning"
        if c.neg:
            return False
        if v in ("be", "are", "is", "get", "gets", "got") and c.rest[:1] and (_lem(c.rest[0]) & _FATE or c.rest[0] in ("sorry", "hurt", "dead")):
            return True                                     # "you will be sorry", "she got hurt"
        if lem & _FATE:
            if v.startswith("pay") and c.rest[:1] not in ([], ["for"]):
                return False                                # "you will pay at the door", "pay double"
            if v.startswith("regret") and c.rest[:1] and (c.rest[0] in ("not", "missing", "never") or c.rest[0].endswith("ing")):
                return False                                # "you will regret missing the fair"
            if lem & {"wish"} and "never" not in c.rest[:4]:
                return False
            return True
        if set(c.rest) & _RUIN and _theirs(c.subj):
            return True                                     # "your shop goes up in flames"
    if c.subj[:1] in (["nobody"], ["no"]) and (lem & {"hurt", "die"} or c.rest[:1] == ["hurt"]):
        return True                                         # "nobody gets hurt" (as the price of obeying)
    for k, w in enumerate(c.rest[1:], 1):                   # a fate wished on theirs: "unless you want this place to burn"
        if w == "to" and k + 1 < len(c.rest) and _lem(c.rest[k + 1]) & (_FATE | _HARM) and any(_theirs(c.rest[j:k]) for j in range(max(0, k - 3), k)):
            return True
    return False


def threat_read(text: str) -> str | None:
    """'threat', 'veiled' or None for a line said to someone. A threat is harm to the listener or theirs (see
    `_harm_to_listener`) said as intent (will, going to), as a certainty, or as the price of an ultimatum ('Talk, or ...',
    'One more lie and ...', 'unless you want this place to burn'). The same harm said as a capacity ('I could make things
    hard for you'), under a pity ('be a shame if your stall burned'), as what the speaker knows ('I know where you sleep'),
    as 'see what happens to your stall', or as word reaching the listener's people in an ultimatum is veiled. Harm to a
    thing ('cut the rope'), a gift ('cut you a slice'), a figure with no target ('kill for a meal'), a negation, the
    speaker's own past or a report of someone else's words is none."""
    ws = words(text)
    if any(ws[i:i + len(d)] == list(d) for d in _IDIOMS for i in range(len(ws))) and hit_free(text):
        return "threat"
    cs = clauses(text)
    if not cs or not hit_free(text):
        return None
    ultimatum = any(c.link in ("or", "unless", "otherwise") for c in cs) or (
        any(c.link == "and" for c in cs) and not cs[0].subj)          # "Cross me and ...", "One more lie and ..."
    pity = any(w in _PITY for w in ws) and "if" in ws
    best, theirs = None, None
    for k, c in enumerate(cs):
        if c.subj[:1] in (["he"], ["she"], ["they"], ["it"]) and theirs:
            c.subj = theirs                                       # "Your daughter's a pretty thing. Be a shame if she got hurt."
        np = next((c.words[j:j + 2] for j in range(len(c.words)) if _theirs(c.words[j:j + 2]) and c.words[j] != "you"), None)
        theirs = np or theirs
        if c.verb.endswith("ing") and c.mods & {"am", "are"} and c.subj[:1] in (["i"], ["we"]):
            c.mods.add("going")                                   # the progressive is intent: "I'm taking the mill"
        if _harm_to_listener(c, ultimatum and c.link in ("or", "unless", "and", "otherwise")):
            if c.mods & _CAPACITY and not c.mods & _FUTURE and not ultimatum:
                best = best or "veiled"                           # "I could hurt you"
            elif pity and c.link == "if":
                best = best or "veiled"                           # "be a shame if your stall burned down"
            elif c.mods & _FUTURE or ultimatum or c.link in ("or", "unless", "and") or (c.subj and c.verb.endswith("s")):
                return "threat"
        if pity and c.link == "if" and (_lem(c.verb) & _DISCLOSE and c.subj[:1] not in ([], ["i"], ["you"], ["we"])
                                        or (set(c.rest) & _RUIN and c.subj[:1] in (["it"], ["he"], ["she"], ["they"]))):
            best = best or "veiled"                               # "a shame if someone found out", "be a shame if it caught fire"
        h = next((j for j, w in enumerate(c.words) if _lem(w) & {"happen"}), None)
        if h and c.words[h - 1] in ("something", "anything", "what") and (pity or {"hate", "see"} & set(c.words[:h] + (cs[k - 1].words if k else []))) \
                and (c.words[h - 1] != "what" or _theirs(c.words[h + 2:h + 5])):
            best = best or "veiled"                               # "shame if something happened to it", "see what happens to your stall"
        if c.subj[:1] == ["i"] and c.verb == "know" and c.rest[:1] in (["where"], ["what"]) and set(c.rest[1:3]) & {"you", "your"}:
            best = best or "veiled"                               # "I know where you sleep", "I know where your children play"
        adv = next((j for j, w in enumerate(c.rest) if w in _ADVERSITY), None)
        if c.subj[:1] in (["i"], ["we"]) and adv is not None and not (adv and c.rest[adv - 1] in _DETW) and "for" in c.rest[adv:adv + 2] \
                and _theirs(c.rest[adv + 2:]):
            best = best or "veiled"                               # "I could make things very hard for you"
        if ultimatum and k and _theirs(c.subj) and c.subj[:1] != ["you"] and _lem(c.verb) & _DISCLOSE:
            best = best or "veiled"                               # "pay, or your wife hears about the widow"
    return best


def hit_free(text: str) -> bool:
    """The line is the speaker's own present stance: not a report of another's words, not 'I would never'."""
    t = text.lower()
    return not (_REPORTED.search(t) or re.search(r"\b(?:he|she|they|someone)\s+(?:said|says|swore|told me)\b", t))


def _alternatives(rx: str) -> list[str]:
    """The words of a plain alternation as rules/social.json lists them: \\b(?:a|b c|d)\\b -> [a, 'b c', d]."""
    return [w.replace("[- ]", " ").replace("\\", "") for w in re.sub(r"^\\b\(\?:|\)\\b$", "", rx).split("|")]


_SLURS = {w for w in _alternatives(SO["insults"]) + _alternatives(SO["insult_predicates"]) if " " not in w}
_CURSES = [w.split() for w in _alternatives(SO["insults"]) if " " in w]
_ACCUSE = set(IR["accusations"])
_SLURS |= _ACCUSE
_COPULA = {"are", "is", "am", "be", "were", "was", "been"}
_HYPO = {"would", "could", "might", "must", "should"}
_OBJ = {"me", "him", "her", "them", "us", "you", "himself", "herself", "myself", "yourself"}
_THIRD_REF = {"he", "she", "they", "him", "her", "them", "his", "their"}
_MODIFIER = {"a", "an", "such", "the", "no", "not", "nothing", "but", "just", "plain", "old", "fat", "little", "big", "great", "right", "real",
             "total", "utter", "complete", "very", "so"}


def _target_of(cw: list[str], i: int, text_ws: list[str]) -> str | None:
    """Whom the slur at token i of a clause is said of: 'listener', 'low' (the listener, but as a question, a hypothetical or
    a bare accusation), or None (a third party, the speaker, a thing, a negation, a warning). By structure: a predicate of
    'you' ('you are a fool', 'are you a liar?'), a small clause of the speaker's verb ('I call you a liar'), an exclamative
    ('what a fool you are'), or a vocative (the whole clause is 'you old fool', 'idiot')."""
    k = i - 1
    while k >= 0 and (cw[k] in _MODIFIER or cw[k] in _SLURS or cw[k].endswith(("ly", "ing", "ed"))):
        k -= 1                                             # back over the slur's own noun phrase: "a stupid old", "utterly"
    span = cw[k + 1:i]
    if k >= 1 and cw[k] in _SUBJ and cw[k - 1] in _COPULA:   # inverted with no article: "are you useless?"
        k, span = k - 1, cw[k:i]
    if k >= 0 and cw[k] in _COPULA:                        # a predicate: of whom?
        if k + 1 < i and cw[k + 1] in _SUBJ:               # inverted: "are you a liar", "is he a fool"
            subj, asked = cw[k + 1], True
        else:
            j = k - 1
            while j >= 0 and cw[j] in _HYPO | _NEGW | {"will", "to", "do", "really", "just", "truly"}:
                j -= 1
            subj, asked = (cw[j] if j >= 0 else ""), False
        if subj != "you" or (set(span) | set(cw[max(0, k - 3):k])) & {"no", "not", "never", "nothing"}:
            return None                                    # "the steward is a thief", "you're no coward", "I am a fool"
        if set(cw[max(0, k - 3):k]) & _HYPO:
            return None if cw[i + 1:i + 2] == ["to"] else "low"   # "you would be a fool to try": a warning
        return "low" if asked else "listener"
    if k >= 1 and cw[k] in _OBJ:                           # a small clause of a verb: "call me a liar", "think you a fool"
        v = k - 1
        while v >= 1 and cw[v - 1] in _HYPO | _FUTURE | _NEGW | {"do", "to"}:
            v -= 1
        agent = cw[v - 1] if v >= 1 else ""
        return "listener" if cw[k] == "you" and agent == "i" and not _NEGW & set(cw[:k]) else None
    if cw[:1] == ["what"] and cw[-2:] == ["you", "are"]:  # "what a useless lump you are"
        return "listener"
    tail = cw[i + 1:]
    if {"a", "an", "the", "such", "no", "not"} & set(span) or len(tail) > 1 or (tail and cw[i] not in _SLURS):
        return None                                        # "the idiot" (appositive), "some fool left", "old fool owes me"
    if cw[0] == "you" and not (set(cw[1:i] + tail) & (_DETW | _SUBJ | _AUXW | _NEGW | _OBJ)):
        return "listener"                                  # a vocative: "you old pig", "you miserable coward", "you lying wretch"
    if k < 0:
        if cw[i] in _ACCUSE:                               # a bare accusation: "Stop, thief!"; "Thief! He took my purse" is about him
            return None if set(text_ws) & _THIRD_REF else "low"
        return "listener"                                  # "Idiot!"
    return None


def insult_read(text: str) -> str | None:
    """None, "high" or "low": whether the line insults the one it is said to (CNV-04, RV6-06). The listener must be the
    grammatical target of the slur (`_target_of`); a curse ('damn you', 'shut up', 'go to hell') is aimed at them by its
    form. A third party ('my brother is a coward', 'you and I know the steward is a thief'), the speaker ('you must think
    me a fool'), an appositive ('my brother, the idiot'), a warning ('you'd be a fool to cross'), a negation, self-reference
    and reported speech are not insults to the listener. A question, a hypothetical or a bare accusation is "low": the tone
    may follow, but nothing may be written into canon."""
    tw = words(text)
    best = None
    for sent in re.split(r"(?<=[.!?])\s+", text.strip()):
        q = sent.rstrip().endswith("?")
        cs = clauses(sent)
        for c in cs:
            cw = c.words
            # "Show me an honest man and I'll show you a liar": a future clause joined by "and" to an opening imperative is
            # the consequence of a condition (the ultimatum shape threat_read reads), so what it calls the listener is not
            # said of them now; the tone may follow, canon may not (R7 INT7-05)
            cond = c.link == "and" and bool(cs) and not cs[0].subj and cs[0].link == "" and bool(c.mods & _FUTURE)
            flat = " ".join(cw)
            if c.link in ("if", "unless", "whether") or c.neg:
                continue
            if _REPORTED.search(flat) or re.search(r"\b(?:say|says|said|claim|claims|think|thinks)\b", flat) and cw[:1] not in (["you"], ["i"]):
                continue                                   # "they say the baron is a pig", "everyone thinks the reeve a liar"
            reads = [_target_of(cw, i, tw) for i, w in enumerate(cw) if w in _SLURS]
            if not c.neg and any(cw[j:j + len(cu)] == cu for cu in _CURSES for j in range(len(cw))):
                reads.append("listener")
            for r in reads:
                if r == "listener" and not q and not _HEDGE.search(flat) and not cond:
                    return "high"
                best = best or ("low" if r else None)
    return best


def public(w, npc_id: str) -> bool:
    """Others are within earshot: someone besides this NPC and the PC is present, awake, and does not live or
    work with the holder (a housemate or fellow lodger does not make a room public)."""
    from .autonomy import AU
    from .calendar import date
    holder = w.ent(npc_id)
    night = date(w.now)["part"] in AU["night_parts"]
    from . import place as PL
    from .calendar import day as _day, weather
    here = w.ent(w.pc)["loc"]
    if PL.known(w.region, here) and PL.crowded(w.seed, w.region, here, w.now, weather(w.seed, _day(w.now))["state"]):
        return True                                                         # a packed room is not private, whoever is named in it (ENV-03)
    for p in w.present():
        if p["id"] == npc_id:
            continue
        if (p.get("home_loc") and p.get("home_loc") == holder.get("home_loc")) or (p.get("routine") and p.get("routine") == holder.get("routine")):
            continue
        if night and p.get("home_loc") == p.get("loc"):                    # asleep in their own bed
            continue
        return True
    return False


def will_lie(npc: dict, traits: dict) -> bool:
    return traits.get("honesty", 0) <= SO["honesty_to_lie"]


def lie_tell(traits: dict) -> str:
    return SO["lie_tells"].get(str(max(-2, min(0, traits.get("honesty", 0)))), SO["lie_tells"]["0"])


def probing(history: list[dict], pc: str, topic_id: str) -> int:
    """How many of the PC's recent lines pressed on this topic."""
    return sum(1 for h in history[-SO["probe_window"]:] if h["speaker"] == pc and h.get("topic") == topic_id)


def caught_lie(w, npc_id: str, text: str) -> str | None:
    """A claim by the PC that this NPC knows is false: a false name to someone who knows the real one, or
    'we have never met' to someone who remembers meeting."""
    low = text.lower()
    pc = w.ent(w.pc)
    m = re.search(r"\b(?:my name is|my name's|call me|name's)\s+([a-z][a-z'-]+)", low)
    if not m:                                           # "I'm X" is a name claim only when X is a proper name
        m2 = re.search(r"\b(?:I'm|I am|i'm|i am)\s+([A-Z][a-z'-]+)\b", text)
        m = m2 if m2 and m2.group(1).lower() not in SO.get("not_names", []) else None
    names = {pc["name"].lower(), (pc.get("short") or pc["name"].split()[0]).lower()}
    if m and m.group(1).lower() not in names and w.pc in w.state.get("names_known", {}).get(npc_id, []):
        return f"knows the PC's real name is {pc['name'].split()[0]}"
    if re.search(r"\b(?:never met|we haven't met|don't know me|never been here|first time here)\b", low):
        if w.recall and w.recall(npc_id, "", [w.pc], 1):
            return "remembers meeting the PC before"
    return None
