"""NPC-27 (owner ruling 2026-11-25): in-game calendar names and historically grounded story hooks.

    calendar_findings(profile) -> (errors, warnings)
    hook_findings(profile)     -> (errors, warnings)

Rule 1: in-world text uses only the canonical weekdays of rules/calendar.json. A real-world weekday name (Monday ..
Sunday, any case, plural too) or an invented ordinal day (Firstday .. Tenthday, "fifth-day") anywhere in a profile's
text is an error. Any other capitalised word ending in "day" that is not canonical (for example "Marketday" for the
canonical "Market") is a warning for the reviewer.

Rule 2: every hook is backed by at least one documented history fact. A hook passes when one entry of
history.facts shares a named entity with it, or two content words (stemmed, stopwords dropped). The biography alone
does not back a hook. A hook that states a past event (past tense) naming a person or place found in neither
history.facts nor history.biography is a warning: it may be fabricating undocumented history.

Rule 1 also catches generic stand-ins for a weekday: "rest day", "rest-day", lowercase "restday", "chapel day",
"temple day", "sabbath", "every seventh day", "the first/last day of the week" are errors naming the canonical day
("a day of rest after the harvest" and "the first day of the month" are not weekday references and pass).

Rule 2 also requires word quantities and time expressions in a hook to be stated by a history fact in the same or an
equivalent expression: fractions ("half", "halved", "a third"), counted time ("ten winters" = "ten years", "a fortnight"
= "two weeks"), counted coin ("eight silver"), relative time ("tomorrow", "next year", "last winter"), anchored time
("by midsummer", "past midwinter"), recurrence ("every winter"), exclusivity ("the only", "nobody but") and
completion ("already written"). Each is an error under rule 2.

NPC-29 (owner ruling 2026-11-25): coin names come only from rules/economy.json and named feasts only from
rules/place.json (festivals and local fairs). A real-world coin used as money (shilling, penny, silver crown, mark of
silver, ducat ...) or a real-world religious feast or holiday (Michaelmas, Lady Day, Christmas ...) anywhere in a
profile is an error. Context decides: the crown of a head, a royal crown, a kiln mark, a pound of flour, a sovereign
ruler and a penny-whistle are not coin. A capitalised "<Name> Day", "-mas" or "-tide" feast name that is in neither
registry is a warning for the reviewer.

NPC-30 (owner ruling 2026-11-26) extends rule 2: a hook asserting a concealment or omission ("has told no one",
"nobody knows", "has not told", "kept it from", "without telling", "no one at the hall knows") is an error unless a
history fact states the same concealment (a concealment expression plus a shared name or two content words).

Deterministic, pure standard library. Wired into npc_library.validate through profile_depth_findings.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[2]

REAL_WEEKDAY = re.compile(r"\b(?:mon|tues|wednes|thurs|fri|satur|sun)days?\b", re.I)
ORDINAL_DAY = re.compile(r"\b(?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|1st|2nd|3rd|[4-9]th)"
                         r"-?days?\b", re.I)
DAY_WORD = re.compile(r"\b[A-Z][a-z]*(?:-[a-z]+)*-?day\b")
# Ordinary English words ending in -day; never a weekday name.
ORDINARY_DAY = frozenset({"today", "yesterday", "holiday", "birthday", "midday", "someday", "everyday", "payday",
                          "heyday", "doomsday", "weekday", "workday", "washday", "noonday", "day", "nameday",
                          "name-day", "saint-day", "feast-day", "feastday", "wedding-day", "market-day"})


# Generic stand-ins for a weekday (rule 1). Each pattern maps to the canonical day it stands for, or None when the
# calendar decides (the order of rules/calendar.json: first = Moonday, last/seventh = Restday).
_ORD = r"(?:first|second|third|fourth|fifth|sixth|seventh|last|final)"
WEEKDAY_STANDIN = re.compile(
    r"\b(?:rest[- ]?days?|chapel[- ]?days?|church[- ]?days?|temple[- ]?days?|kirk[- ]?days?|shrine[- ]?days?|"
    r"prayer[- ]?days?|sabbaths?|lord'?s[- ]days?|"
    r"(?:every|each) seventh day|"
    r"(?:the )?" + _ORD + r" day of (?:the|each|every|a) week)\b", re.I)
CANONICAL_TEXT = re.compile(r"\bRestdays?\b")      # the canonical spelling itself, never a stand-in


def _standin_day(phrase: str) -> str | None:
    weekdays = _order().split(", ")
    p = phrase.casefold()
    for i, o in enumerate(("first", "second", "third", "fourth", "fifth", "sixth", "seventh")):
        if re.search(r"\b" + o + r" day", p):
            return weekdays[i]
    if re.search(r"\b(?:last|final) day|rest|sabbath|lord", p):
        return weekdays[-1]
    return None


@lru_cache(maxsize=1)
def canonical_calendar() -> tuple[frozenset, frozenset]:
    cal = json.loads((REPO / "rules" / "calendar.json").read_text(encoding="utf-8"))
    return frozenset(cal["weekdays"]), frozenset(m["name"] for m in cal["months"])


def _texts(node, path=""):
    if isinstance(node, str):
        yield path, node
    elif isinstance(node, dict):
        for k, v in node.items():
            if not str(k).startswith("_"):
                yield from _texts(v, f"{path}.{k}" if path else str(k))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _texts(v, f"{path}[{i}]")


def calendar_findings(profile: dict) -> tuple[list[str], list[str]]:
    weekdays, _ = canonical_calendar()
    errors, warnings, seen = [], [], set()
    for path, text in _texts(profile):
        for m in REAL_WEEKDAY.finditer(text):
            errors.append(f"real-world weekday '{m.group(0)}' in {path}; use the canonical calendar ({_order()}) (NPC-27)")
        for m in ORDINAL_DAY.finditer(text):
            errors.append(f"invented day name '{m.group(0)}' in {path}; use the canonical calendar ({_order()}) (NPC-27)")
        standins = set()
        for m in WEEKDAY_STANDIN.finditer(text):
            if CANONICAL_TEXT.fullmatch(m.group(0)):
                continue
            standins.add(m.group(0).casefold())
            day = _standin_day(m.group(0))
            hint = f"name the weekday: '{day}'" if day else "name the canonical weekday"
            errors.append(f"weekday stand-in '{m.group(0)}' in {path}; {hint} ({_order()}) (NPC-27)")
        for m in DAY_WORD.finditer(text):
            w = m.group(0)
            if w.casefold() in standins:
                continue
            if (w in weekdays or w.casefold() in ORDINARY_DAY or REAL_WEEKDAY.fullmatch(w) or ORDINAL_DAY.fullmatch(w)
                    or (path, w) in seen):
                continue
            seen.add((path, w))
            warnings.append(f"'{w}' in {path} is not a canonical weekday ({_order()}); check it is not an invented "
                            "day name (NPC-27)")
    return errors, warnings


@lru_cache(maxsize=1)
def _order() -> str:
    cal = json.loads((REPO / "rules" / "calendar.json").read_text(encoding="utf-8"))
    return ", ".join(cal["weekdays"])


# ---------------------------------------------------------------- hooks

STOP = frozenset("""
a about above after again against all also always among an and another any anyone anything are around as at away back
be because been before being below between both but by came can cannot come comes could did does doing done down during
each either else even ever every everyone everything few for from further gets give given gives goes going gone good got
had has have having he her here hers herself him himself his how however i if in into is it its itself just keep keeps
kept know knows known last least less like little long made make makes many may might more most much must my myself
near need needs never next no nobody none nor not nothing now of off often on once one only onto or other others our
out over own people quite rather really said same say says see seen she should since so some someone something soon
still such take takes than that the their theirs them themselves then there these they thing things this those though
through thus till to told tells too toward towards under until up upon us very was way well were what when where which
while who whom whose why will with within without would year years yet you your yours time times day days week weeks
wants want wanted tries trying asks asked looking looks find finds found
""".split())
FUNCTION_CAPS = frozenset({"I", "A", "An", "The", "He", "She", "They", "It", "His", "Her", "Their", "Its", "If", "When",
                           "But", "And", "Or", "So", "Yet", "Then", "Now", "Once", "One", "Some", "Someone", "Anyone",
                           "No", "Not", "Nobody", "Everyone", "This", "That", "These", "Those", "There", "Here", "What",
                           "Who", "Why", "How", "Where", "While", "After", "Before", "Since", "Until", "Unless",
                           "Although", "Though", "As", "At", "In", "On", "Of", "To", "For", "From", "With", "By", "Mr",
                           "Mrs", "Master", "Mistress", "Old", "Young", "Lady", "Lord", "Sir", "Dame", "Common"})
CAP = re.compile(r"[A-Z][a-zA-Z]+(?:-[A-Z][a-zA-Z]+)*")
WORD = re.compile(r"[a-z][a-z'-]*")
PAST = re.compile(r"\b(?:was|were|had|did|once|ago|used to|\w{3,}ed)\b", re.I)


def _stem(w: str) -> str:
    w = w.strip("'-")
    for suf in ("ings", "ing", "ers", "ies", "ied", "ed", "es", "er", "s"):
        if len(w) - len(suf) >= 4 and w.endswith(suf):
            return w[:len(w) - len(suf)][:6]
    return w[:6]


def content_stems(text: str) -> set[str]:
    return {_stem(w) for w in WORD.findall(text.casefold()) if len(w) >= 4 and w not in STOP}


def _own_names(profile: dict) -> set[str]:
    idn = profile.get("identity") or {}
    parts = [idn.get("full_name", ""), idn.get("preferred_name", ""), *(idn.get("aliases") or [])]
    return {w.casefold() for s in parts if isinstance(s, str) for w in CAP.findall(s)}


def entities(text: str, own: set[str] = frozenset(), *, mid_sentence: bool = False) -> set[str]:
    """Capitalised words that are not function words or the character's own name, casefolded. With mid_sentence, a
    word that opens a sentence is skipped (it may be capitalised only for that reason)."""
    weekdays, months = canonical_calendar()
    out = set()
    for m in CAP.finditer(text):
        w = m.group(0)
        if w in FUNCTION_CAPS or w.casefold() in own or w in weekdays or w in months:
            continue
        if mid_sentence:
            before = text[:m.start()].rstrip(" \"'(“‘")
            if not before or before[-1] in ".!?:;":
                continue
        out.add(w.casefold())
    return out


def hook_support(hook: str, facts: list[str], own: set[str]) -> int | None:
    """Index of the first history fact that backs the hook, or None."""
    he, hs = entities(hook, own), content_stems(hook)
    for i, f in enumerate(facts):
        if he & entities(f, own) or len(hs & content_stems(f)) >= 2:
            return i
    return None


NUMBER = re.compile(r"\b(?:\d+(?:[.,]\d+)?|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|"
                    r"fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|"
                    r"eighty|ninety|hundred|thousand|dozen|twice|thrice)\b", re.I)
# Specific claims a hook may only repeat, never introduce: each family found in a hook must appear in some fact.
DETAIL_FAMILIES = {
    "concealment": re.compile(r"\b(?:secret\w*|hid(?:e|es|den|ing)|conceal\w*|ha(?:s|ve)n[\u2019']t told|ha(?:s|ve) not told|"
                              r"never told|not told|without telling|keeps? (?:it )?quiet|does ?n[\u2019']?o?t know|"
                              r"unaware|behind \w+ back)\b", re.I),
    "suspicion": re.compile(r"\b(?:suspect\w*|suspicio\w*|doubts?|distrust\w*|believes? (?:that )?\w+ (?:is|was|has)|"
                            r"is sure (?:that )?\w+ (?:is|was|has))\b", re.I),
    "promise": re.compile(r"\b(?:promis\w*|vow\w*|swor[en]|oath\w*|pledg\w*)\b", re.I),
    "deadline": re.compile(r"\b(?:deadline|expir\w*|due|runs? out|lapse\w*|by the end of|before the end of|"
                           r"(?:within|in) (?:a |an |\w+ )?(?:days?|weeks?|months?|years?|seasons?))\b", re.I),
}


# ---- word quantities and time expressions (rule 2): each needs the same or an equivalent expression in a fact
ONES = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
        "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17,
        "eighteen": 18, "nineteen": 19, "dozen": 12, "score": 20}
TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
_NUM = (r"(?:\d+|(?:a |one |two |three |four |five |six |seven |eight |nine |ten |half a )?(?:hundred|thousand)"
        r"(?: and)?(?: (?:" + "|".join(TENS) + r")(?:[- ](?:" + "|".join(k for k in ONES if ONES[k] < 10) + r"))?| (?:"
        + "|".join(ONES) + r"))?|(?:" + "|".join(TENS) + r")(?:[- ](?:" + "|".join(k for k in ONES if ONES[k] < 10)
        + r"))?|(?:half )?a dozen|" + "|".join(k for k in ONES if k not in ("one", "score")) + r")")
# Days per unit of counted time; every year-like word ("winters", "harvests") counts as a year.
TIME_DAYS = {"day": 1, "night": 1, "week": 7, "sennight": 7, "fortnight": 14, "month": 30, "moon": 30, "season": 90,
             "year": 360, "winter": 360, "summer": 360, "spring": 360, "autumn": 360, "harvest": 360}
_ADJ = r"(?:(?:more|extra|full|whole|long|hard|lean|short|bitter|cold|good|odd|silver|gold|copper) )?"
COUNTED = re.compile(r"\b(" + _NUM + r")[ -]" + _ADJ + r"([a-z]+)\b", re.I)
FORTNIGHT = re.compile(r"\b(?:(" + _NUM + r") )?fortnights?\b", re.I)


def _value(num: str) -> float:
    t = num.casefold().replace("-", " ").replace(" and ", " ")
    if t.strip().isdigit():
        return int(t)
    total, cur = 0.0, 0.0
    for w in t.split():
        if w in ("a",):
            cur = cur or 1
        elif w == "half":
            cur = 0.5
        elif w in ONES:
            cur = (cur or 1) * ONES[w] if w == "dozen" else cur + ONES[w]
        elif w in TENS:
            cur += TENS[w]
        elif w == "hundred":
            cur = (cur or 1) * 100
        elif w == "thousand":
            total += (cur or 1) * 1000
            cur = 0
    return total + cur


def _unit(word: str) -> str:
    w = word.casefold()
    for suf, rep in (("ies", "y"), ("es", ""), ("s", "")):
        if w.endswith(suf) and (w[:-len(suf)] + rep) in TIME_DAYS:
            return w[:-len(suf)] + rep
    return w


def counted_details(text: str, currency: frozenset) -> set[tuple]:
    """Counted time and coin: ("time", days) or ("coin", value, unit). "ten winters" and "ten years" are equal."""
    out = set()
    for m in COUNTED.finditer(text):
        unit = _unit(m.group(2))
        adj = m.group(0)[len(m.group(1)):].strip(" -").split()
        coin = next((a for a in adj if a.casefold() in currency), None)
        if unit in TIME_DAYS:
            out.add(("time", _value(m.group(1)) * TIME_DAYS[unit]))
        elif coin or unit.rstrip("s") in currency:
            out.add(("coin", _value(m.group(1)), (coin or unit).casefold().rstrip("s")))
    for m in FORTNIGHT.finditer(text):
        out.add(("time", (_value(m.group(1)) if m.group(1) else 1) * 14))
    return out


_KIN = r"(?:elf|elves|elven|orc|orcs|ling|lings|giant|blood|bloods|breed|breeds|sister|sisters|brother|brothers|sibling|siblings|moon|light|hearted|wit|wits)"
# "a third" is a fraction only before "of", a state word or the end of a clause ("a third gone"); "a third time" and
# "a third complaint" are ordinals (counted by NUMBER's "twice"/"three" where they matter).
_FRAC_END = r"(?=\s+of\b|\s+(?:gone|left|spent|used|share|part|more|less|again)\b|\s*[.,;:!?)]|\s*$)"
FRACTION = re.compile(r"\b(?:half(?![- ]" + _KIN + r"\b)|halves|halved|halving|"
                      r"(?:(?:a|one|two) thirds?|two-thirds|(?:a|one|three) quarters?|three-quarters|a (?:fifth|tenth))"
                      + _FRAC_END + r")", re.I)
_SEASONS = r"(?:spring|summer|autumn|winter|harvest|thaw|midwinter|midsummer)"


@lru_cache(maxsize=1)
def _calendar_words() -> str:
    weekdays, months = canonical_calendar()
    return "|".join(sorted({w.casefold() for w in weekdays | months}, key=len, reverse=True))


def _time_families():
    cal = _calendar_words()
    anchor = r"(?:the )?(?:" + _SEASONS + r"|year'?s end|the new year|new year|" + cal + r")"
    return {
        "relative time": re.compile(r"\b(?:tomorrow|tonight|yesterday|(?:next|last|this coming) (?:year|month|week|"
                                    r"season|" + _SEASONS + r"|" + cal + r"))\b", re.I),
        "anchored time": re.compile(r"\b(?:by|before|until|till|past|after|since) " + anchor + r"\b", re.I),
        "recurrence": re.compile(r"\b(?:every|each) (?:other )?(?:year|month|week|season|" + _SEASONS + r"|" + cal
                                 + r")s?\b", re.I),
    }


ANCHOR_CLASS = {"by": "by", "before": "by", "until": "by", "till": "by", "past": "after", "after": "after",
                "since": "after"}
EXCLUSIVE = re.compile(r"\b(?:the only|the sole|nobody but|no one but|no-one but|none but|"
                       r"nobody else|no one else|no-one else|only (?:he|she|they|him|her|them) (?:knows?|can|could|has|have))\b",
                       re.I)
ALREADY = re.compile(r"\balready (?:been )?(\w+)", re.I)
DURATION = re.compile(r"\b(?:years|winters|summers|seasons|decades)(?: spent)? (?:of (\w+)|as an? (\w+)|(\w+ing))\b", re.I)
ANOTHER = re.compile(r"\b(?:another|one more) (year|month|week|season|" + _SEASONS + r")\b", re.I)


def _time_key(fam: str, phrase: str) -> tuple:
    words = phrase.casefold().replace("the ", "").split()
    if fam == "anchored time":
        return (ANCHOR_CLASS[words[0]], " ".join(words[1:]).rstrip("s"))
    if fam == "recurrence":
        return (" ".join(w for w in words[1:] if w != "other").rstrip("s"),)
    return (" ".join(words),)


@lru_cache(maxsize=1)
def currency_names() -> frozenset:
    eco = json.loads((REPO / "rules" / "economy.json").read_text(encoding="utf-8"))
    return frozenset(k.casefold() for k in eco["currency"])


def quantity_gaps(hook: str, facts: list[str]) -> list[str]:
    """Word quantities and time expressions in a hook with no same or equivalent expression in a fact."""
    text = " ".join(facts)
    gaps = []
    have = counted_details(text, currency_names())
    for d in sorted(counted_details(hook, currency_names()) - have, key=str):
        m = next((m.group(0) for m in list(COUNTED.finditer(hook)) + list(FORTNIGHT.finditer(hook))
                  if d in counted_details(m.group(0), currency_names())), str(d))
        gaps.append(f"a counted {'time' if d[0] == 'time' else 'sum'} ('{m}')")
    frac_have = {re.sub(r"halv\w*|halves", "half", m.group(0).casefold()).split()[-1] for m in FRACTION.finditer(text)}
    for m in FRACTION.finditer(hook):
        key = re.sub(r"halv\w*|halves", "half", m.group(0).casefold()).split()[-1]
        if key not in frac_have:
            gaps.append(f"a fraction ('{m.group(0)}')")
    for fam, rx in _time_families().items():
        fact_keys = {_time_key(fam, m.group(0)) for m in rx.finditer(text)}
        for m in rx.finditer(hook):
            if _time_key(fam, m.group(0)) not in fact_keys:
                gaps.append(f"{'a' if fam != 'anchored time' else 'an'} {fam} ('{m.group(0)}')")
    if (m := EXCLUSIVE.search(hook)) and not EXCLUSIVE.search(text):
        gaps.append(f"an exclusivity claim ('{m.group(0)}')")
    for m in ALREADY.finditer(hook):
        if not re.search(r"\balready\b", text, re.I) and not re.search(r"\b" + re.escape(m.group(1)[:4]), text, re.I):
            gaps.append(f"a completed act ('{m.group(0)}')")
    for m in ANOTHER.finditer(hook):
        unit = m.group(1).casefold()
        if not re.search(r"\b(?:another|one more|a further) " + unit + r"\b", text, re.I):
            gaps.append(f"a counted time ('{m.group(0)}')")
    for m in DURATION.finditer(hook):
        act = _stem(next(g for g in m.groups() if g).casefold())[:5]
        if not any(re.search(r"\b(?:years|winters|summers|seasons|decades)\b", f, re.I) and act in f.casefold()
                   for f in facts):
            gaps.append(f"a duration ('{m.group(0)}')")
    return gaps


def detail_gaps(hook: str, facts: list[str]) -> list[str]:
    """Specific details (quantities, durations, deadlines, concealments, suspicions, promises, fractions, time
    expressions, exclusivity, completed acts) in a hook that no history fact carries."""
    text = " ".join(facts)
    have = {m.group(0).casefold() for m in NUMBER.finditer(text)}
    gaps = [f"'{m.group(0)}'" for m in NUMBER.finditer(hook) if m.group(0).casefold() not in have]
    gaps += [f"a {fam} ('{m.group(0)}')" for fam, rx in DETAIL_FAMILIES.items()
             if (m := rx.search(hook)) and not rx.search(text)]
    gaps += quantity_gaps(hook, facts)
    return gaps


# NPC-30: a hook asserting a concealment or omission ("has told no one", "nobody knows", "has not told", "kept it from",
# "without telling", "no one at the hall knows") needs a history fact stating the same concealment: a fact with a
# concealment expression that shares a name or two content words with the hook. "Has not said whether/which/who"
# is an undecided choice, not a concealment; "keeps him from the hall" is not secrecy.
_WHO = r"(?:no ?one|no-one|nobody|none|not a soul|not one)"
_SAID_NOT_CONCEAL = r"(?!\s+(?:whether|which|who|what|when|where|how|if|yes|no)\b)"
OMISSION = re.compile(
    r"\b(?:(?:has|have|had)(?: still| yet)? (?:told|said|shown|mentioned)(?: (?:it|this|that))?(?: to)? " + _WHO +
    r"|told " + _WHO + r"|tells? " + _WHO +
    r"|" + _WHO + r"(?: (?:else|of them|of \w+|(?:at|in|on|among) (?:the |his |her |their )?[\w'-]+(?: [\w'-]+)?))?"
    r"(?: yet)? (?:knows?|knew|has heard|has guessed|suspects?|has noticed)"
    r"|(?:has|have|had)(?: still| yet)? (?:not|never) (?:yet )?(?:told|mentioned|admitted|confessed|shown|said" +
    _SAID_NOT_CONCEAL + r")"
    r"|ha(?:s|ve)n[\u2019']t (?:yet )?(?:told|mentioned|admitted|confessed|said" + _SAID_NOT_CONCEAL + r")"
    r"|never (?:told|mentioned|admitted|confessed)"
    r"|(?:kept|keeps?|keeping) (?:it|this|that|the (?:news|truth|matter|secret|letter|debt|loss)) "
    r"(?:from|quiet|secret|hidden|to (?:him|her|them)sel(?:f|ves))"
    r"|without (?:telling|informing|a word to)|in secret|secretly|behind (?:his|her|their|[\w'-]+'s) back)\b", re.I)
CONCEALS = re.compile(OMISSION.pattern[:-3] + r"|secret\w*|hid(?:e|es|den|ing)|conceal\w*|unaware|"
                      r"(?:does|do|did) ?n[\u2019']?o?t know|knows? nothing|keeps? (?:it )?quiet|privately|"
                      r"only (?:he|she|they|[A-Z]\w+) knows?|not told)\b", re.I)
_CONCEAL_WORDS = frozenset(_stem(w) for w in "told tell telling tells said says know knows knew known secret secretly "
                           "hidden keep kept mention mentioned anyone heard nobody shown".split())


def concealment_gaps(hook: str, facts: list[str], own: set[str] = frozenset()) -> list[str]:
    """NPC-30: each concealment the hook asserts needs a fact that states a concealment about the same matter."""
    m = OMISSION.search(hook)
    if not m:
        return []
    hs, he = content_stems(hook) - _CONCEAL_WORDS, entities(hook, own)
    for f in facts:
        if CONCEALS.search(f) and (he & entities(f, own) or len(hs & (content_stems(f) - _CONCEAL_WORDS)) >= 2):
            return []
    return [f"a concealment ('{m.group(0)}')"]


def hook_findings(profile: dict) -> tuple[list[str], list[str]]:
    errors, warnings = [], []
    hist = profile.get("history") or {}
    facts = [f.get("text", "") for f in hist.get("facts") or [] if isinstance(f, dict) and isinstance(f.get("text"), str)]
    documented = " ".join(facts + [hist.get("biography", "") if isinstance(hist.get("biography"), str) else ""]).casefold()
    own = _own_names(profile)
    for hook in profile.get("hooks") or []:
        if not isinstance(hook, str):
            continue
        if hook_support(hook, facts, own) is None:
            errors.append(f"hook is not backed by any history.facts entry (needs a shared name or two content words; "
                          f"NPC-27): {hook[:80]}")
        gaps = detail_gaps(hook, facts)
        if not any(g.startswith("a concealment") for g in gaps):
            for g in concealment_gaps(hook, facts, own):
                errors.append(f"hook asserts {g} that no history.facts entry states about the same matter (NPC-30): "
                              f"{hook[:80]}")
        if gaps:
            errors.append(f"hook states {', '.join(dict.fromkeys(gaps))} that no history.facts entry records (NPC-27): "
                          f"{hook[:80]}")
        for sentence in re.split(r"(?<=[.!?;])\s+", hook):
            if not PAST.search(sentence):
                continue
            missing = sorted(e for e in entities(sentence, own, mid_sentence=True)
                             if not re.search(r"\b" + re.escape(e) + r"\b", documented))
            if missing:
                warnings.append(f"hook states a past event naming {', '.join(repr(m) for m in missing)}, found in no "
                                f"history fact or biography; document it or recast as a future development (NPC-27): "
                                f"{sentence[:80]}")
    return errors, warnings


# ---------------------------------------------------------------- NPC-29: coin and feast names

@lru_cache(maxsize=1)
def festival_names() -> frozenset:
    """Named feasts of rules/place.json (festivals and local fairs), casefolded, without a leading 'the'."""
    place = json.loads((REPO / "rules" / "place.json").read_text(encoding="utf-8"))
    names = [f["name"] for f in place.get("festivals", [])] + list((place.get("local_fair") or {}).get("names", []))
    return frozenset(re.sub(r"^the ", "", n.casefold()) for n in names)


# Real-world religious feasts and holidays. "Midsummer" and "Midwinter" alone are seasons, never flagged.
REAL_FEAST = re.compile(
    r"\b(?:Michaelmas|Martinmas|Candlemas|Lammas(?:tide)?|Christmas(?:tide)?|Xmas|Yuletide Mass|Easter(?:tide)?|"
    r"Whitsun(?:tide|day)?|Pentecost|Hallowe'?en|All Hallows(?:'? Eve)?|Hallowmas|All Saints'?(?: Day)?|"
    r"All Souls'?(?: Day)?|Lady Day|Shrovetide|Shrove Tuesday|Good Friday|Ash Wednesday|Palm Sunday|Epiphany|"
    r"Twelfth Night|Childermas|Corpus Christi|Ascension Day|Assumption Day|Lent(?:en)?(?= (?:fast|season|term))|"
    r"Advent(?= (?:season|fast|wreath|candle))|Midsummer (?:Day|Eve)|St\.? \w+'s Day|Saint \w+'s Day)\b")
FEAST_LIKE = re.compile(r"\b[A-Z][a-z]+(?:mas|tide)\b|\b(?:[A-Z][a-z]+'?s? ){1,2}(?:Day|Eve)\b")
# Real-world coins. Words with ordinary senses (crown, mark, sovereign, pound, groat) count only as money in context.
_CNUM = r"(?:\d+|a|an|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|twenty|thirty|forty|fifty|" \
        r"sixty|hundred|half a|a few|few|some)"
_METAL = r"(?:silver|gold|golden|copper|brass)"
_COUNT = r"(?:\d+|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|twenty|thirty|forty|fifty|sixty|hundred)"
REAL_COIN = re.compile(
    r"\b(?:shillings?|pence|ha'?penn(?:y|ies)|halfpenn(?:y|ies)|farthings?|guineas?(?! (?:fowl|pig|hen|worm)s?\b)|"
    r"ducats?|florins?|doubloons?|thalers?|deniers?|dollars?|pfennigs?|kopecks?|roubles?|rupees?|"
    r"penn(?:y|ies)(?![- ](?:whistles?|royal)\b)|"
    r"(?:" + _COUNT + r"|" + _METAL + r"|half)[ -]crowns?(?! of\b)|crowns? (?:a|each|apiece|per) (?:day|week|month|year|head)|"
    r"(?:" + _METAL + r") marks?|(?:" + _CNUM + r") marks? (?:of|in) (?:" + _METAL + r")|"
    r"(?:\d+|two|three|four|five|six|seven|eight|nine|ten|twenty|fifty|hundred) (?:" + _METAL + r" )?sovereigns|"
    r"(?:" + _METAL + r") sovereigns?|(?:\d+|a|two|three|four|five|six|seven|eight|nine|ten|twenty) groats?(?! (?:porridge|gruel)\b)|"
    r"groats? (?:a|each|apiece|per) (?:day|week|month|year))\b")


# Modern metric units in in-world prose (the schema's height_cm and the master's "NNN cm" are out-of-world data).
METRIC_UNIT = re.compile(r"\b(?:kilo(?:gram|gramme|metre|meter)s?|kilos|kgs?|kms?|litres?|liters?|millilitres?|"
                         r"milliliters?|millimetres?|millimeters?|tonnes)\b", re.I)


def realworld_findings(profile: dict) -> tuple[list[str], list[str]]:
    """NPC-29: real-world coin and feast names are errors; an unregistered capitalised feast-like name warns."""
    allowed_feasts, coins = festival_names(), currency_names()
    errors, warnings, seen = [], [], set()
    for path, text in _texts(profile):
        for m in REAL_COIN.finditer(text):
            if m.group(0).casefold().rstrip("s") in coins:
                continue
            errors.append(f"real-world coin '{m.group(0)}' in {path}; coin names come from rules/economy.json "
                          f"({', '.join(sorted(coins))}) (NPC-29)")
        flagged = set()
        for m in REAL_FEAST.finditer(text):
            if re.sub(r"^the ", "", m.group(0).casefold()) in allowed_feasts:
                continue
            flagged.add(m.group(0))
            errors.append(f"real-world feast '{m.group(0)}' in {path}; named feasts come from rules/place.json "
                          f"festivals and local fairs (NPC-29)")
        for m in METRIC_UNIT.finditer(text):
            errors.append(f"modern metric unit '{m.group(0)}' in {path}; use period measures (stone, pound, "
                          f"league, pint, span) (NPC-29)")
        weekdays, months = canonical_calendar()
        for m in FEAST_LIKE.finditer(text):
            w = m.group(0)
            name = w.casefold()
            if (any(w in f or f in w for f in flagged) or name in allowed_feasts or (path, w) in seen
                    or name.split()[0] in {x.casefold() for x in weekdays | months} | {"the", "a", "his", "her",
                                                                                         "their", "every", "each",
                                                                                         "that", "this", "one"}):
                continue
            seen.add((path, w))
            warnings.append(f"'{w}' in {path} looks like a named feast that is not in rules/place.json; use a "
                            f"registered festival or describe the day (NPC-29)")
    return errors, warnings


def npc27_findings(profile: dict) -> tuple[list[str], list[str]]:
    e1, w1 = calendar_findings(profile)
    e2, w2 = hook_findings(profile)
    e3, w3 = realworld_findings(profile)
    return e1 + e2 + e3, w1 + w2 + w3
