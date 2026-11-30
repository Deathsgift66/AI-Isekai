"""Geography claims: narration may not invent water the landscape does not have (WLD5-06).

`place.landscape()` derives, for each settlement, which kinds of water it has (river, lake, coast). This module checks
claims, not words: a sentence that says there is a harbour, a ship, a river or a lake here is a claim about the
landscape, and it is checked against that landscape. Mentions that are not claims pass: the names of places in the
world (a gate called "River Gate" belongs to a landscape that has a river by construction), negated or distant
mentions ("far from the sea"), figures of speech ("a river of faces"), and quoted speech. Findings are `repair`
severity, the same ladder as `wrong_weather`. Nothing here changes canon.
"""
from __future__ import annotations

import re

from . import prose as P

# claim class -> (words, the water kind that must exist). "boat" claims need any water at all.
CLASSES = {
    "sea": ({"harbour", "harbor", "harbours", "harbors", "seagull", "seagulls", "gull", "gulls", "tide", "tides", "surf", "lighthouse",
             "ocean", "sea", "seaside", "seashore", "breakers"}, "coast"),
    "river": ({"river", "riverbank", "riverside", "riverbed", "riverboat", "rivers"}, "river"),
    "lake": ({"lake", "lakeshore", "lakeside", "lakes"}, "lake"),
    "boats": ({"boat", "boats", "ferry", "ferries", "wharf", "wharves", "jetty", "quay", "pier", "barge", "barges", "ship", "ships", "dock",
               "docks", "gangplank", "moorings", "rowboat", "fishermen", "masts"}, "any"),
    "water": ({"waves", "stream", "streams", "brook", "brooks", "pond", "ponds", "millpond", "canal", "canals", "creek", "creeks"}, "any"),
}
# Closed-class frames (grammar, not a word list of banned mentions): they decide whether a mention claims the land here.
SALT = {"wind", "winds", "air", "spray", "breeze", "smell", "tang"}               # "a salt wind" claims the sea
NEGATORS = {"no", "not", "never", "without", "nor"}                               # govern the noun phrase they head
DISTANCE = {"far", "miles", "leagues", "days", "distant", "long"}                   # "far from the sea", "the sea, far to the south"
REPORT = {"talks", "talk", "talked", "speaks", "speak", "spoke", "tells", "tell", "told", "tales", "tale", "stories", "story", "dreams",
          "dream", "dreamed", "dreamt", "imagine", "imagines", "remember", "remembers", "remembered", "news", "songs", "song", "sings",
          "sing", "if", "wishes", "wish", "longs", "misses", "rumour", "rumours", "rumor", "word", "says", "said", "saying"}            # a mention reported, not seen
DEPICT = {"sign", "signboard", "painted", "painting", "picture", "pictured", "carved", "carving", "tapestry", "mural", "toy", "model",
          "embroidered", "drawn", "drawing", "woodcut", "etched"}                                          # a likeness of the thing
MAKES = {"building", "builds", "build", "built", "mending", "mends", "mend", "making", "makes", "sells", "selling", "sold", "buys",
         "buying", "carves", "tars", "caulks"}                                                             # the thing as goods or work
ELSEWHERE = {"towns", "town", "folk", "people", "country", "lands", "traders", "merchants", "cities", "villages", "men", "trade"}
SUBJECTS = {"he", "she", "they", "it", "who", "i", "we", "you", "which", "that"}  # "she docks his pay": a verb, not a dock
SKIP = {"the", "a", "an", "this", "that", "its", "their", "his", "her", "our", "your", "old", "great", "little", "small", "big", "wide",
        "open", "grey", "gray", "cold", "dark", "near", "nearby", "local", "salt", "brown", "black", "deep", "far", "whole"}
FIGURES = {"of", "-like"}
MANAGE = {"run", "runs", "ran", "running", "keep", "keeps", "kept", "keeping"}      # "runs a tight ship": an outfit kept, not a vessel
COPULA = {"is", "are", "am", "was", "were", "be", "been", "being", "seems", "seem", "seemed", "looks", "look", "looked", "feels", "feel",
          "felt", "sounds", "sound", "got", "gets", "get"}
DEGREE = {"all", "quite", "completely", "utterly", "totally", "rather", "entirely", "somewhat", "a", "bit", "little", "so", "very"}
SIMILE = {"like", "as"}                                                            # a simile compares; it claims nothing here
WORD = re.compile(r"[A-Za-z']+|[.!?;:,]")


def _names(landscape: dict) -> list[str]:
    return [n for n in landscape.get("names", []) if n]


def _figure(sent: list[str], i: int, cls: str) -> bool:
    """A predicate about a person, not a claim about the land: 'at sea' as the complement of a copula ('he is all at sea',
    'you look quite at sea': a state of mind, or someone away on a voyage) and a boat word as the indefinite object of
    run/keep ('she runs a tight ship': how an outfit is kept)."""
    if cls == "sea" and sent[i] == "sea" and i >= 2 and sent[i - 1] == "at":
        j = i - 2
        while j >= 0 and sent[j] in DEGREE:
            j -= 1
        if j >= 0 and (sent[j] in COPULA or sent[j].endswith(("'s", "'re", "'m"))):
            return True
    if cls == "boats":
        for k in range(max(0, i - 3), i):
            if sent[k] in ("a", "an") and k >= 1 and sent[k - 1] in MANAGE and not set(sent[k + 1:i]) & {",", "and"}:
                return True
    return False


def _reported(sent: list[str], i: int, cls: str) -> bool:
    """The mention sits in a report, a likeness, goods, or a distance, not in a claim about this place (RV5-09)."""
    before = sent[:i]
    if set(before) & REPORT or set(sent) & DEPICT:
        return True
    j = i - 1
    while j >= 0 and sent[j] in SKIP:                     # back over the noun phrase: "the far side of the harbour" stays a claim
        j -= 1
    head = sent[j] if j >= 0 else ""
    if head in NEGATORS or (j >= 1 and sent[j - 1] in NEGATORS):                  # "no harbour", "never seen the sea"
        return True
    if head == "from" and cls in ("sea", "river", "lake") and (j < 1 or sent[j - 1] != "away"):   # goods "from the coast"
        return True
    if head == "from" and j >= 2 and sent[j - 2] in DISTANCE:
        return True
    if head in MAKES or head in SUBJECTS:                  # "building a boat"; "she docks his pay"
        return True
    if j >= 1 and sent[j] in ("from", "to") and sent[j - 1] in DISTANCE:
        return True
    after = sent[i + 1:i + 5]
    if after[:1] and after[0] in ELSEWHERE:                # "the river towns"
        return True
    return len(after) >= 2 and after[0] in (",", "is", "lies", "was") and bool(set(after[1:]) & DISTANCE)   # "the sea, far to the south"


def claims(text: str, landscape: dict) -> list[tuple[str, str]]:
    """(word, missing water) for each claim in `text` the landscape cannot support. Empty when it supports them all.
    A mention is a claim unless the noun phrase is negated ("no harbour"), the thing is far off ("far from the sea"), only
    reported or pictured ("talks of the sea", "a painted ship on the inn sign"), goods or work ("fish from the coast",
    "building a boat"), another sense of the word ("she docks his pay"), or a figure ("a river of faces")."""
    water = set(landscape.get("water", []))
    if not landscape or "water" not in landscape:
        return []
    low = text
    for name in sorted(_names(landscape), key=len, reverse=True):          # a place's own name is not a claim about the land
        low = re.sub(re.escape(name), " ", low, flags=re.I)
    sents, cur = [], []
    for m in WORD.finditer(low):
        t = m.group(0).lower().strip("'")
        cur.append(t)
        if t in ".!?;:":
            sents.append(cur)
            cur = []
    if cur:
        sents.append(cur)
    out = []
    for sent in sents:
        for i, w in enumerate(sent):
            hit = [(cls, need) for cls, (words, need) in CLASSES.items() if w in words]
            if w == "salt" and i + 1 < len(sent) and sent[i + 1] in SALT:
                hit = [("sea", "coast")]
            for cls, need in hit:
                has = bool(water) if need == "any" else need in water
                if has:
                    continue
                if i + 1 < len(sent) and sent[i + 1] in FIGURES:            # "a river of faces", "a sea of hats"
                    continue
                j = i - 1
                while j >= 0 and sent[j] in SKIP:
                    j -= 1
                if j >= 0 and sent[j] in SIMILE:                            # "fills and empties like a tide" (R6D)
                    continue
                if w in ("surf", "tide", "tides", "dock", "docks") and i + 1 < len(sent) and sent[i + 1] in ("over", "up", "off", "away", "in"):
                    continue                                                  # verbs and idioms: "tide over", "dock pay"
                if _reported(sent, i, cls) or _figure(sent, i, cls):
                    continue
                out.append((w, "open sea" if need == "coast" else "water" if need == "any" else need))
    return out


def check(segs: list[P.Segment], landscape: dict | None) -> list[P.Finding]:
    """Findings for model prose (not the runner's lines, not speech) that claims water this place does not have."""
    if not landscape:
        return []
    out = []
    for i, s in enumerate(segs):
        if s.source != "model" or s.kind not in ("narrate", "texture", "stop"):
            continue
        for word, need in claims(P.unquoted(s.text), landscape):
            out.append(P.Finding("geography_claim", "repair", i, f"{word}: no {need} here"))
            break
    return out
