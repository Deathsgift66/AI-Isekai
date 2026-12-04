"""Player input to a typed intent (00_architecture.md step 3).

The intent is the only channel through which the player character's will enters the game: whatever the PC
says, attempts or chooses is taken from here, verbatim where it is speech. Rules handle the common verbs. An
`attempt` needs an explicit action: an action verb at the head of the line ("I climb the wall", "search the room"),
the explicit attempt form ("I try to ..."), or a first-person action form whatever its verb ("I pick the lock.": D8,
`action_form`, with a confidence; a medium one asks whether it is said or done). Anything else is talk, never an
attempt (R7 INT7-01, AGN7-02). Ambiguous targets that would
change the outcome return a `Clarify` instead of guessing. `runtime/interpret.py` wraps this parser as the rule
provider of the interpretation contract.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

QUOTE_RE = re.compile(r'["“]([^"”]+)["”]')
NUM_WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
             "nine": 9, "ten": 10, "twenty": 20, "half": 0.5, "few": 3}
UNIT_MIN = {"minute": 1, "minutes": 1, "min": 1, "mins": 1, "hour": 60, "hours": 60, "day": 1440, "days": 1440,
            "week": 10080, "weeks": 10080, "month": 43200, "months": 43200, "year": 525600, "years": 525600}
# A quantity the rules cannot take as a plain count of one or more: it is asked about, never read as "one" (probe 2026-11-11).
BAD_QTY_RE = re.compile(r"(?:^|\s)-\s*\d|\b(?:0|zero|no)\s+[a-z]|\b(?:minus|negative)\b|\b(?:dozens?|scores?|hundreds?|thousands?|[mb]illions?|all(?:\s+(?:the|of|my))?|"
                        r"every|everything|half|several|many|few|couple|most|rest|remaining)\b")
DAYPART_START = {"dawn": 300, "morning": 420, "midday": 720, "noon": 720, "afternoon": 840, "evening": 1020, "night": 1260, "dusk": 1080}

# A courtesy or a mood shown without words (CRED-07): it is the PC's own action, not an attempt, so it rolls nothing.
GESTURE_RE = (r"^(?:i\s+)?(?:nod|smile|wave|bow|curtsy|curtsey|shrug|frown|grin|salute|wink|sigh|chuckle|laugh|tip\s+my\s+(?:hat|cap)|"
              r"dip\s+my\s+head|incline\s+my\s+head)\b(?:\s+(?:to|at|toward|towards|in|with|politely|warmly|slowly|slightly|curtly|briefly|"
              r"sadly|wearily|and|back|once|again)\b.*)?[.!]?$"
              r"|^(?:i\s+)?salute\s+(?!to\b|at\b)[a-z][\w' -]*[.!]?$")      # "salute the innkeeper": a courtesy with its object (what, 2026-12-03)

VERBS = [  # (verb, regex on the lowercased text without quotes); first match wins
    ("inventory", r"^(?:i\s+)?(?:check|look\s+at|look\s+in|go\s+through|empty)?\s*(?:my\s+)?(?:inventory|pockets|pack|bag|belongings)\b|^inv$|^i$|"
                  r"^(?:i\s+)?(?:check|look\s+in|look\s+through|go\s+through|empty)\s+(?:my\s+)?(?:pocket|purse|pouch|satchel|wallet|knapsack|rucksack|backpack|things|stuff|gear)\b"),
    ("wait", r"^(?:i\s+)?(?:wait|rest|sit|sleep|nap|linger|pass\s+(?:the\s+)?time|stay)\b"),
    ("store", r"^(?:i\s+)?(?:store|stash|stow|leave|put\s+away|put|keep)\b.*\b(?:in|into|inside)\s+(?:my\s+|the\s+)?(?:room|stash|chest)\b"),
    ("retrieve", r"^(?:i\s+)?(?:take|retrieve|get|fetch|collect)\b.*\b(?:from|out\s+of)\s+(?:my\s+|the\s+)?(?:room|stash|chest)\b"),
    ("drop", r"^(?:i\s+)?(?:just\s+)?(?:drop|discard|throw\s+away|toss\s+(?:away|aside)|put\s+down|set\s+down|lay\s+down|ditch|dump|get\s+rid\s+of)"
             r"(?=\s+(?:my|the|a|an|some|this|that|these|those|\d+|one|two|three|four|five)\b)"),
    ("buy", r"^(?:i\s+)?(?:buy|purchase|order(?!\s+(?:\w+\s+){1,4}?to\s+(?!go\b)[a-z]))\b"),   # "order the crier to sit down" is a command, not a purchase
    ("give", r"^(?:i\s+)?(?:give|hand|pay|offer(?!\s+(?:to\s+(?!the\b|him\b|her\b|them\b)|my\s+(?:help|services|labou?r|hands?)\b))|tip(?!\s+(?:my|his|her|your|one's)\s+(?:hat|cap)\b)|repay)\b"),
    ("move", r"^(?:i\s+)?(?:go|walk|head|travel|return|run|ride|enter|leave|visit|make\s+my\s+way|set\s+off|move|seek\s+out|track\s+down)\b"),
    ("look", r"^(?:i\s+)?(?:look|examine|inspect|observe|study|survey|watch|peer|glance|read)\b(?!\s+for)|^l$"),
    ("gesture", GESTURE_RE),
    ("talk", r"^(?:i\s+)?(?:say|ask|tell|talk|speak|greet|call|reply|answer|shout|whisper|chat|introduce|thank|hail|apologi[sz]e|bid|"
             r"insult|mock|taunt|tease|berate|scold|jeer\s+at|curse\s+at|swear\s+at|warn|yell|holler|bellow)\b"),   # a described speech act (what, 2026-12-03)
]


@dataclass
class Intent:
    verb: str                        # look | move | wait | talk | give | inventory | store | retrieve | attempt
    text: str                        # the player's input, verbatim
    targets: list[str] = field(default_factory=list)   # resolved entity ids
    target_text: str = ""
    speech: str | None = None        # the player's own quoted words, verbatim
    minutes: int | None = None       # wait duration
    until_part: str | None = None    # wait until a day part
    next_day: bool = False           # the part named is tomorrow's ("until tomorrow morning"), not the next one to come round
    qty: int | None = None
    itype: str | None = None
    manner: str = ""
    confidence: float = 1.0
    family: str | None = None        # an authorised attempt's action family, read at the head of the line (R7)
    form: str = ""                   # "natural": a first-person action form with no family at its head, an open attempt (D8)
    untold_if_refused: bool = False  # a wish or a hedge that read as a journey the world refuses: the refusal is told, the journey is not (phase 62)
    line: str = ""                   # the player's whole line when only the deed's own clause was read (the thing compiler reads the whole line: it refuses a dictated outcome or a taken-back deed)
    effect_free: bool = False        # an open attempt on an object the state does not hold: rolled, narrated, and changing nothing (phase 62)

    def to_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items() if v not in (None, [], "")}


@dataclass
class Clarify:
    question: str
    options: list[str]
    reason: str = ""                 # contracts.CLARIFY_REASON; "" is the legacy addressee/target question


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9' -]", " ", s.lower())).strip()


def _strip_article(s: str) -> str:
    return re.sub(r"^(?:the|a|an)\s+", "", s)


@dataclass
class Scope:
    """What the player could be referring to: entities present, reachable places, carried things, focus."""
    present: list[dict]              # entities at the PC's location (npcs)
    places: list[dict]               # sites in the settlement + settlements on the map
    here: dict                       # the current location record
    focus: dict[str, str] = field(default_factory=dict)   # pronoun -> entity id from the last scene
    inventory: dict = field(default_factory=dict)
    known: set = field(default_factory=set)            # NPC ids whose names the PC knows
    context: object = None                             # context.SceneContext (phase 10)
    elsewhere: list = field(default_factory=list)      # known NPCs not here, for "go to Danil"
    partner: str | None = None                         # who the PC was last talking with, if still here (unaddressed speech)
    people: list = field(default_factory=list)         # every person in the world, by id: an unresolved phrase names one or no one
    quoted: str | None = None                          # the goods a price was just asked and answered for by `partner` (P1-B2b)
    veto: str | None = None                            # phase 62: set while a line is read again as words because its act is not committed
    sites_elsewhere: list = field(default_factory=list)  # sites of other settlements (World.sites_elsewhere): an exact name is a journey
    loose: list = field(default_factory=list)          # the PC's own things set down here (2026-12-02): "pick up the photograph"
    items: list = field(default_factory=list)          # the PC's own item entities, carried: "drop the photograph"


ARTICLES = {"the", "a", "an"}
LINK_WORDS = {"of", "at", "in", "on", "by", "and", "to", "for", "with", "from", "upon", "near", "over", "under"}   # never a name's own word                # a name that is only an article ("The" from "The Esstead") names no one


def _names(e: dict) -> set[str]:
    out = {_norm(e["name"]), _strip_article(_norm(e["name"]))}
    if e.get("short"):
        out.add(_norm(e["short"]))
    for a in e.get("aliases", []):
        out.add(_norm(a))
    if e.get("kind"):
        out.add(_norm(e["kind"]))
    if e.get("role"):
        out.add(_norm(e["role"]))
    return {n for n in out if n and n not in ARTICLES}


def resolve(phrase: str, candidates: list[dict], focus: dict[str, str] | None = None) -> list[dict]:
    """Entities whose names, short names, kinds or roles match `phrase`; best match class only."""
    p = _strip_article(_norm(phrase))
    if not p:
        return []
    if focus and p in focus:
        return [c for c in candidates if c["id"] == focus[p]]
    if p in _GENDERED:
        return _pronoun_referent(_GENDERED[p], candidates, focus or {})
    exact = [c for c in candidates if p in _names(c)]
    if exact:
        return exact
    words = set(p.split())
    words -= ARTICLES | LINK_WORDS                      # "of" alone is no match: "Chapel of X" is not "Shrine of Y"
    partial = [c for c in candidates if any(words & (set(n.split()) - ARTICLES) for n in _names(c) if len(n) > 2)]
    return partial


_GENDERED = {"him": "he", "he": "he", "himself": "he", "her": "she", "she": "she", "herself": "she"}


def _hinted(e: dict) -> str:
    """The sex a role word gives someone whose canon pronoun is unspecified (rules/interpret.json pronoun_hint), else ""."""
    from .contracts import IR
    words = set(_norm(" ".join(str(e.get(k) or "") for k in ("role", "kind"))).split())
    hint = IR["pronoun_hint"]
    return next((g for g in ("she", "he") if words & set(hint[g])), "")


def _pronoun_referent(g: str, candidates: list[dict], focus: dict[str, str]) -> list[dict]:
    """P0-2: who a player's "him"/"her" means among the people here. Someone whose canon pronoun is that one, if exactly
    one is here; else, when nobody's is, the one person here whose pronoun is unspecified ("they") and whose role does not
    give the other sex, preferring a role that gives this one ("her" with a widow here), then whoever was just addressed.
    Never a guess between two: no match is the clarifying question."""
    people = [c for c in candidates if c.get("type") in ("npc", "creature") and c.get("pronoun")]
    exact = [c for c in people if c.get("pronoun") == g]
    if exact:
        return exact if len(exact) == 1 else []
    other = "he" if g == "she" else "she"
    open_ = [c for c in people if c.get("pronoun") == "they" and _hinted(c) != other]
    if len(open_) <= 1:
        return open_
    hinted = [c for c in open_ if _hinted(c) == g]
    if len(hinted) == 1:
        return hinted
    last = [c for c in open_ if c["id"] == focus.get("them")]
    return last


# the named points of the day a wait can run to (2026-11: until/till/til/for, sunrise, sunset, midnight, tomorrow ...)
UNTIL_WORDS = {"dawn": "dawn", "sunrise": "dawn", "daybreak": "dawn", "first light": "dawn", "morning": "morning", "the morning": "morning",
               "tomorrow": "morning", "tomorrow morning": "morning", "the next day": "morning", "next day": "morning", "next morning": "morning",
               "the next morning": "morning", "midday": "midday", "noon": "noon", "afternoon": "afternoon", "evening": "evening",
               "dusk": "dusk", "sunset": "dusk", "sundown": "dusk", "nightfall": "dusk", "dark": "dusk", "night": "night", "tonight": "night",
               "midnight": "midnight", "the dead of night": "midnight", "dead of night": "midnight", "deep night": "midnight"}
_UNTIL_RE = re.compile(r"\b(?:until|till|til|'til|'till|up\s+to|for)\s+(?:the\s+)?(" + "|".join(
    sorted(map(re.escape, UNTIL_WORDS), key=len, reverse=True)) + r")\b(?!\s+(?:minutes?|hours?|days?))")
_CLOCK_RE = re.compile(r"\b(?:until|till|til|'til|for|at)\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.|o'clock|o clock)?\b(?!\s*(?:minutes?|mins?|hours?|hrs?|h\b|days?))")


_NEXT_DAY_RE = re.compile(r"\b(?:until|till|til|for)\s+(?:the\s+)?(?:tomorrow|next\s+day|next\s+morning)\b")


_TEENS = {"eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17,
          "eighteen": 18, "nineteen": 19}
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
_UNITS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9}


def _spelled_numbers(text: str) -> str:
    """Spelled durations as digits ("forty-five minutes" -> "45 minutes", "a quarter of an hour" -> "15 minutes")."""
    text = re.sub(r"\bthree[\s-]+quarters?\s+(?:of\s+)?an?\s+hour\b", "45 minutes", text)
    text = re.sub(r"\b(?:a\s+)?quarter\s+(?:of\s+)?an?\s+hour\b|\ba\s+quarter[\s-]hour\b", "15 minutes", text)
    text = re.sub(rf"\b({'|'.join(_TENS)})[\s-]+({'|'.join(_UNITS)})\b", lambda m: str(_TENS[m.group(1)] + _UNITS[m.group(2)]), text)
    return re.sub(rf"\b({'|'.join(list(_TEENS) + list(_TENS))})\b", lambda m: str({**_TEENS, **_TENS}[m.group(1)]), text)


def _duration(text: str) -> tuple[int | None, str | None]:
    m = _CLOCK_RE.search(text)
    if m and (m.group(2) or m.group(3)):                  # "until 9 pm", "till 10 o'clock", "until 21:30"
        h, mi, ap = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "").replace(".", "")
        if ap == "pm" and h < 12:
            h += 12
        if ap == "am" and h == 12:
            h = 0
        if 0 <= h < 24 and 0 <= mi < 60:
            return None, f"clock:{h:02d}:{mi:02d}"
    m = _UNTIL_RE.search(text)
    if m:
        return None, UNTIL_WORDS[m.group(1)]
    if re.search(r"\b(?:forever|for ages|an age|a long time|indefinitely)\b", text):
        return UNIT_MIN["year"], None                     # as long as a wait can be: the engine's own cap and its message apply
    text = re.sub(r"\ba\s+couple\s+(?:of\s+)?", "two ", text)
    text = _spelled_numbers(text)                         # "forty-five", "fifteen", "a quarter of an hour", "1.5"
    m = re.search(r"\b(\d+\.\d+)\s*(hours?|hrs?|h|minutes?|mins?|days?)\b", text)
    if m:
        unit = "hour" if m.group(2) in ("hr", "hrs", "h") else m.group(2)
        return int(round(float(m.group(1)) * UNIT_MIN[unit])), None
    m = re.search(r"\b(\d+|a|an|one|two|three|four|five|six|seven|eight|nine|ten|twenty|half an?|few)(\s+and\s+a\s+half)?\s*(minutes?|mins?|hours?|hrs?|h|days?|weeks?|months?|years?)(\s+and\s+a\s+half)?\b", text)
    if m:
        n = m.group(1)
        qty = 0.5 if n.startswith("half") else (int(n) if n.isdigit() else NUM_WORDS.get(n, 1))
        qty += 0.5 if (m.group(2) or m.group(4)) else 0   # "two and a half hours", "an hour and a half"
        unit = "hour" if m.group(3) in ("hr", "hrs", "h") else m.group(3)      # "wait 2 hrs", "wait 1h" (wide-input test 2026-11)
        return int(qty * UNIT_MIN[unit]), None
    m = re.search(r"\b(?:wait|rest)\s+(?:a\s+)?(hour|hr|day|week)\b", text)   # "wait day": the unit alone is one of it
    if m:
        return UNIT_MIN["hour" if m.group(1) == "hr" else m.group(1)], None
    if re.search(r"\b(?:until|till|til|'til)\b", text):
        return None, "?"                                  # "until the crowd thins": asked, never ten minutes
    if re.search(r"\bnight\b", text):
        return None, "morning"
    m = re.search(r"\b(?:a\s+(short|little|good|long)?\s*while|a\s+bit|some\s+time)\b", text)
    if m and not re.search(r"\bsleep\b", text):         # "rest for a while": half an hour; a short one a quarter, a good one an hour
        return {"short": 15, "little": 15, "good": 60, "long": 120}.get(m.group(1) or "", 30), None
    if re.search(r"\bsleep\b", text):
        return None, "sleep"                              # the night by night, a nap by day (mechanics._wait)
    return 10, None


_GOODS_BASE = {"flour": "flour", "bread": "bread", "loaf": "bread", "loaves": "bread", "herb": "herb", "torch": "torch", "rope": "rope",
               "arrow": "arrow", "ale": "ale", "drink": "ale", "beer": "ale", "meal": "meal", "food": "meal", "supper": "meal",
               "room": "room_night", "bed": "room_night", "horseshoe": "horseshoe", "repair": "repair",
               "candle": "candle", "meat": "meat", "leather": "leather", "remedy": "remedy", "remedies": "remedy",   # every trade sells
               "cloth": "cloth", "salt": "salt", "spice": "spice", "iron": "iron"}                             # something (2026-11-22)


def _plural(word: str) -> str:
    return word + ("es" if re.search(r"(?:s|x|z|ch|sh)$", word) else "s")


# every goods noun in its singular and its plural ("ales", "meals", "torches"): ECO-06
GOODS_WORDS = {**{_plural(k): v for k, v in _GOODS_BASE.items() if k != "loaves"}, **_GOODS_BASE}
_NUM = r"(?:\d+|a|an|one|two|three|four|five|six|seven|eight|nine|ten|twenty)"
_COIN = r"(?:copper|coppers|silver|silvers|gold|golds|coins?|pennies|penny)"
# a price phrase: "for 3 copper", "at 2 copper each", "3 coins apiece". It says what is paid, never how many are bought.
PRICE_RE = re.compile(rf"(?:\b(?:for|at|costing|paying)\s+)?\b{_NUM}\s+{_COIN}\b(?:\s+(?:each|apiece|a\s+piece|the\s+lot))?")
_NOUN_RE = re.compile(r"\b(" + "|".join(sorted(map(re.escape, GOODS_WORDS), key=len, reverse=True)) + r")\b")


def _count(n: str) -> int:
    return int(n) if n.isdigit() else int(NUM_WORDS.get(n, 1))


def goods(text: str) -> tuple[str | None, int]:
    """(goods kind, how many) named in a buy, give or steal line. A price phrase ("for 3 copper", "2 coins each") is read
    as the price and set aside first; the quantity is the number that qualifies the goods noun ("3 loaves", "two fresh
    loaves", "a loaf of bread"), else a number left standing on its own ("herbs, 2 please"), else one (ECO-06)."""
    rest = PRICE_RE.sub(" ", text)
    m = _NOUN_RE.search(rest)
    item = GOODS_WORDS[m.group(1)] if m else None
    before = re.search(rf"\b({_NUM})\s+(?:(?!{_NUM}\b)[a-z'-]+\s+){{0,2}}(?:of\s+)?$", rest[:m.start()]) if m else None
    if before:
        return item, max(1, _count(before.group(1)))
    alone = re.search(rf"\b({_NUM})\b", rest)
    return item, max(1, _count(alone.group(1)) if alone else 1)


def _qty(text: str) -> tuple[int | None, str | None]:
    rx = r"(\d+|a|an|one|two|three|four|five|six|seven|eight|nine|ten|twenty)\s+(copper|silver|gold|coins?)"
    m = re.search(rx, text)
    if not m or re.search(r"(?:-|\b(?:negative|minus)\s+)$", text[:m.start()]):
        return None, None                                 # "-4 copper" is no amount to hand over, never 4 (MA-003)
    if len(re.findall(rx, text)) > 1 or re.search(r"\b(?:all but|all|everything|half|most|the rest|remaining|or)\b", text[:m.end()]):
        return None, None                                 # "all but 1 copper", "3 copper or 4 copper", "5 copper and 5 copper":
                                                          # not one plain sum, so no sum is taken from it
    n = m.group(1)
    qty = int(n) if n.isdigit() else NUM_WORDS.get(n, 1)
    itype = "copper" if m.group(2).startswith("coin") else m.group(2)
    return qty, itype


# ---------- an exchange is a proposal, never a hand-over (MA-003) ----------
# A hand-over verb whose line also names what comes back ("my rope for 4 copper", "4 copper for her rope", "in exchange
# for", "4 copper to buy her rope", "if she gives me 4 copper") proposes a trade that the other party must agree to; a
# verb of exchange at the head ("I sell...", "I trade...") does the same. With no executor for a proposed trade, the line
# is the PC's words, never a gift of the price or of the goods. What makes a "for" phrase a counter-value is its typed
# class: a number or a coin, or a concrete thing (`_np_class`); a person (a beneficiary), an abstraction ("for luck", "for
# her trouble"), "for nothing" / "for free" and an obligation being settled ("for the fine", "for the debt") are not.
# Corrective stage 3 (2026-11-21): a verb of MANNER of handing over ("slip", "pass", "slide", "press", "flip") with a sum of coin and a
# person is a hand-over; the class was read as an open attempt (a roll that moved no coin) or as words. The sum must be coin and
# stand alone ("3 copper", "a coin", "two silver"), never a copper thing ("the copper kettle"); the recipient is the person after
# the verb, or after to/into ... hand. Without a recipient the line is left as typed.
_COIN = r"(?:copper|coppers|coins?|silver|silvers|gold|golds|pennies|penny|crowns?|marks?)"
_SUM = r"(?:\d+|a|an|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|some|a few|a couple of|several|a handful of)"
_MANNER_HANDOVER = re.compile(
    r"^(?P<i>i\s+)?(?P<v>slip|slips|slipped|pass|passes|passed|slide|slides|slid|press|presses|pressed|flip|flips|flipped|bung|bungs|bunged|"
    r"count out|counts out|counted out|drop|drops|dropped|push|pushes|pushed|hold out|holds out|held out)\s+"
    r"(?:(?P<who>[A-Z][a-z]+|the\s+[a-z]+|him|her|them)\s+(?P<sum1>" + _SUM + r"\s+(?:\w+\s+)?" + _COIN + r")"
    r"|(?P<sum2>" + _SUM + r"\s+(?:\w+\s+)?" + _COIN + r")\s+(?:(?:across|over|along)(?:\s+(?:the\s+)?(?!to\b)\w+)?\s+)?(?:to\s+"
    r"(?P<who2>[A-Z][a-z]+|the\s+[a-z]+(?:\s+(?!(?:now|please|then|again|quickly|quietly|too|instead|anyway|today)\b)[a-z]+){0,2}|him|her|them)|(?:into|in|onto)\s+(?P<who3>[A-Z][a-z]+(?:'s|’s)|the\s+[a-z]+(?:'s|’s)|his|her|their)"
    r"\s+(?:outstretched\s+|open\s+)?(?:hand|hands|palm|palms|purse|apron|pocket|cup|bowl)))"
    r"(?P<rest>\s*(?:[.,;!?].*)?)$", re.I)


_BLOW_WORD = re.compile(r"^(i\s+)?(?:smack|smacks|smacked|wallop|wallops|walloped|clout|clouts|clouted|whack|whacks|whacked|clobber|clobbers|"
                        r"clobbered|thrash|thrashes|thrashed|pummel|pummels|pummelled|pummeled|jab|jabs|jabbed|backhand|backhands|backhanded|"
                        r"bludgeon|bludgeons|bludgeoned)\b(?=\s+(?:[A-Z][a-z]+|him|her|them|the\s+[a-z]+|a\s+[a-z]+|that\s+[a-z]+))", re.I)


def _handover_manner(t: str) -> str:
    m = _MANNER_HANDOVER.match(t)
    if not m:
        return t
    who = m.group("who") or m.group("who2") or re.sub(r"(?:'s|’s)$", "", {"his": "him", "their": "them"}.get((m.group("who3") or "").lower(), m.group("who3") or ""))
    amt = m.group("sum1") or m.group("sum2")
    if re.match(r"(?:\w+\s+)?" + _COIN, amt.split(None, 1)[1] if " " in amt else "", re.I) is None:
        return t
    return f"{m.group('i') or ''}give {who} {amt}{m.group('rest')}"


# P0-2: the same manner verbs with a thing and a person ("I toss Ald the phone", "pass the widow my knife", "toss the key to
# the guard") are a hand-over of the thing; with no person ("toss the phone") or a person after "at" ("throw the knife at
# him") they are left as typed.
_WHO = r"(?:(?!(?:past|by|through|into|onto|over|under|out|away|off|around|round|behind|across|along|up|down|in|on|to|at|from|with|between|beside|inside|outside|back|forward|it)\b)[A-Z][a-z]+|the\s+[a-z]+|him|her|them)"
_TOSS = r"(?:toss|tosses|tossed|throw|throws|threw|pass|passes|passed|slip|slips|slipped|lob|lobs|lobbed|chuck|chucks|chucked)"
_THING_REST = r"(?P<rest>\s*(?:(?:[.,;!?]|\band\b|\bthen\b).*)?)$"
_TOSS_THING = (re.compile(rf"^(?P<i>i\s+)?{_TOSS}\s+(?P<who>{_WHO})\s+(?P<thing>(?:my|the|this|that)\s+[a-z]+(?:\s+[a-z]+)??){_THING_REST}", re.I),
               re.compile(rf"^(?P<i>i\s+)?{_TOSS}\s+(?P<thing>(?:my|the|this|that)\s+[a-z]+(?:\s+[a-z]+)?)\s+to\s+(?P<who>{_WHO}){_THING_REST}", re.I))


def _handover_thing(t: str) -> str:
    for rx in _TOSS_THING:
        m = rx.match(t)
        if m and not re.search(_COIN, m.group("thing"), re.I) and m.group("who").lower() not in ("the floor", "the ground", "the fire", "the air"):
            return f"{m.group('i') or 'I '}give {m.group('thing')} to {m.group('who')}{m.group('rest')}"   # the PC's own deed
    return t


_HANDOVER_VERBS = {"give", "hand", "pay", "offer", "tip", "repay"}
_EXCHANGE_VERBS = {"sell", "trade", "swap", "barter"}
_FOR_PREPS = {"for", "towards", "toward"}
_PRICE_PREPS = {"at", "asking", "charging", "costing", "priced"}
_CONDITIONAL = {"if", "unless", "provided", "providing", "once"}
_NP_STOP = {"and", "but", "or", "if", "so", "then", "because", "to", "from", "with", "as", "while", "when", "at", "in", "on", "since",
            "unless", "once", "plus"}
_COUNTER_CLASSES = ("can", "here", "own", "listener", "mass", "generic")
_NUM_TOKEN = re.compile(rf"^-?\d+$|^{_NUM}$")


def _lemma_verb(w: str) -> str:
    for suf, rep in (("ing", ""), ("ing", "e"), ("s", ""), ("es", "")):
        if w.endswith(suf) and w[:-len(suf)] + rep in _HANDOVER_VERBS | _EXCHANGE_VERBS:
            return w[:-len(suf)] + rep
    return w


def _counter_value(np: list[str], scope) -> bool:
    """The words after "for" name something given back: an amount (a number, signed or not, or a coin), or a concrete thing.
    Never a person, an abstraction, nothing at all, or an obligation the hand-over settles."""
    np = [w for w in np if w]
    if np[:1] and np[0] in ("negative", "minus"):
        return True                                       # a price, signed: never an amount to hand over
    if not np:
        return False
    if _NUM_TOKEN.match(np[0]) and (np[0] not in ("a", "an") or np[1:2] and _COIN_WORD.match(np[1])):
        return True                                       # "for 4", "for 4 copper", "for 2 ropes", "for a copper"
    if _COIN_WORD.match(np[0]):
        return True
    from .mechanics import DEBT_NAMED, FINE_NAMED
    phrase = " ".join(np)
    if FINE_NAMED.search(phrase) or DEBT_NAMED.search(phrase):
        return False                                      # "for the fine", "for the loan": a settlement, read by the executor
    if len(np) == 1 and np[0] in ("him", "her", "them", "me", "us", "you", "yourself", "herself", "himself", "themselves"):
        return False                                      # a beneficiary
    if scope is not None and (resolve(phrase, getattr(scope, "present", None) or []) or
                              any(np[-1] in _names(e) for e in getattr(scope, "present", None) or [] if e.get("type") == "npc")):
        return False                                      # "for Tasa", "for the stallholder": a person, not a thing
    if np[-1] in _au()["landscape"]:
        return False                                      # "for the road": land is never what a hand-over buys back
    return _np_class(np, scope) in _COUNTER_CLASSES


_COIN_WORD = re.compile(rf"^{_COIN}$")


def exchange(text: str, scope=None) -> str:
    """Why the line proposes an exchange rather than doing a hand-over, or ''. Read outside quotes, at the line's head."""
    s, _explicit = _head(text)
    ws = s.split()
    if ws[:1] in (["i'm"], ["im"]) or ws[:1] == ["am"]:
        ws = ws[1:]
    if not ws:
        return ""
    verb = _lemma_verb(ws[0])
    rest = ws[1:]
    if verb in _EXCHANGE_VERBS:                           # "I sell my rope", "I trade the bread for...", not "I swap seats"
        held = set((getattr(scope, "inventory", None) or {}) if scope is not None else {})
        if set(rest) & {"my", "mine", "for", "it", "them", "this", "that"} or any(GOODS_WORDS.get(w, w) in held | set(GOODS_WORDS.values()) for w in rest):
            return f"a proposed trade ({ws[0]})"
        return ""
    if verb not in _HANDOVER_VERBS:
        return ""
    for i, w in enumerate(rest):
        nxt = rest[i + 1:]
        if w in _CONDITIONAL and not (w == "once" and rest[i - 1:i] == ["at"]):      # "at once" is promptness, not a condition
            return f"a conditional hand-over ({w} ...)"
        if w == "in" and nxt[:1] and nxt[0] in ("exchange", "return", "trade", "payment"):
            return f"an exchange (in {nxt[0]})"
        if w == "to" and nxt[:1] and (nxt[0] in ("buy", "purchase", "hire", "rent") or _lemma_verb(nxt[0]) in _EXCHANGE_VERBS):
            return f"an offer to {nxt[0]}"            # "4 copper to buy her rope": a purpose that needs the seller
        if w in _PRICE_PREPS and nxt[:1] and (_NUM_TOKEN.match(nxt[0]) or nxt[0] in ("negative", "minus")) and nxt[0] not in ("a", "an"):
            return f"a price ({w} {nxt[0]})"
        if w in _FOR_PREPS:
            np = []
            for x in nxt:
                if x in _NP_STOP:
                    break
                np.append(x)
            if _counter_value(np, scope):
                return f"an exchange ({w} {' '.join(np)})"
    m = re.search(rf"\b(?:(my|the|this|that|her|his|their|your)\s+)?([a-z'-]+)\s+(?:-|negative\s+|minus\s+)?{_NUM}\s+{_COIN}\b", " ".join(rest))
    if m and (m.group(1) == "my" or m.group(2) in GOODS_WORDS) and not _COIN_WORD.match(m.group(2)) and \
            not (scope is not None and resolve(" ".join(x for x in m.groups() if x), getattr(scope, "present", None) or [])):
        return f"a price set beside the goods ({m.group(0)})"   # "my rope 4 copper": the coin is what is asked, not given
    return ""


def _ref(phrase: str, scope: Scope) -> list[dict]:
    """Context references: pronouns, 'the woman', 'there'."""
    from .context import resolve_reference
    ctx = scope.context
    if ctx is None:
        return []
    eid = resolve_reference(phrase, ctx.focus, [p["id"] for p in scope.present], scope.present)
    if not eid:
        return []
    return [e for e in scope.present + scope.places if e["id"] == eid]


def split_compound(text: str, scope=None) -> list[str]:
    """'go to the market and then wait an hour' -> two actions. Quoted speech is never split, and neither is anything
    whose parts are not both actions: "my feet are killing me after that road" is one remark (R7 INT7-08)."""
    text = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", text)   # "1,000 ales" is 1000: a thousands comma is no clause break
    if '"' in text or "“" in text:
        return [text]
    if scope is not None and order_to_buy(text, scope) != text:   # P1-B2: "I'll take a loaf of bread." is one order, as typed
        return [text]
    text = tidy(text)                                     # "I go ahead and buy an ale" is one buy, not a walk and a buy (2026-11)
    if figure_words(text):                                # P1-A3: an epithet or a dismissal with a comma in it is one remark
        return [text]
    from .things import _RETRACT
    taken_back = any(not re.match(r"[,.;!?—-]\s*wait\s+(?:\d|an?\b|one|two|three|four|five|ten|half|until|till|for|a\s+few)", text[m.start():], re.I)
                     for m in _RETRACT.finditer(text))   # ", wait an hour" is a wait, ", wait, no" takes it back
    seps = [] if taken_back or re.search(r"[.!?]\s+\S", text.strip()) else \
list(re.finditer(r"\s*(?:[,;:]\s*)?\b(?:and then|then|after that|afterwards|and finally|finally|and next|next|and also)\b[,:]?\s*|\s*[,;]\s+",
                            text, flags=re.I))
    for m in seps:                                        # the first place the line divides into an action and what follows it
        a, rest = text[:m.start()].strip(" ,.;"), text[m.end():].strip(" ,.;")
        if not a or not rest:
            continue
        b = tidy(re.split(r"\s*(?:[,;:]\s*)?\b(?:and then|then|after that|afterwards|and finally|finally|and next|next|and also)\b[,:]?\s*|\s*[,;]\s+",
                          rest, maxsplit=1, flags=re.I)[0].strip(" ,.;"))
        if (is_action(a) or _actionable(a)) and (is_action(b) or _actionable(b)) and not (m.group(0).strip(" ,;") == "" and _mechanical(a) == _mechanical(b) == "wait"):
            more = split_compound(rest, scope)            # a third deed and on: the turn runs two and names the rest
            return [tidy(a)] + (more if len(more) > 1 else [tidy(rest)])      # "search the crate, smash the crate": the second is its own action (2026-11)
        if m.group(0).strip(" ,;"):                      # a "then" that joins words, not actions: read no further
            break
    parts = [x.strip(" ,.") for x in re.split(r"\s*(?:,\s*)?\b(?:and then|then|after that|afterwards)\b\s*", text, flags=re.I)]
    parts = [x for x in parts if x]
    if len(parts) >= 2 and all(is_action(x) for x in parts[:2]):
        return parts                                      # a third deed is carried too: the turn runs two and says plainly that the rest is not yet done
    # A bare "and" joins two actions only when a mechanical verb heads each side ("go to the inn and give 1 copper to
    # Terneck"): the second is then its own action, run or left for the player, never folded into the first action's
    # words as if it had happened (XS-17). "buy bread and ale", "talk to her and ask about the mill" stay one action.
    for m in re.finditer(r"\s*,?\s+and\s+", text, flags=re.I):
        a, b = text[:m.start()].strip(" ,."), text[m.end():].strip(" ,.")
        va, vb = _mechanical(a), _mechanical(b)
        if not va and vb == "move" and is_action(a) and not re.search(r"\b(?:if|unless|when|before|after|or)\b", a, re.I):
            va = "deed"                                   # P0-2: "I nod to Ald and leave for the market": the journey is its own action,
                                                          # never told as done inside the gesture's words
        if va and vb and not va == vb == "wait":           # "sit and rest" is one wait, not two
            more = split_compound(b, scope)
            return [a] + (more if len(more) > 1 else [b])
        if (va or _deed_head(a)) and (vb or _deed_head(b)) and not (va == vb == "wait") and \
                not re.search(r"\b(?:it|its|them|there|that|one|another)\b", b, re.I):
            more = split_compound(b, scope)
            return [a] + (more if len(more) > 1 else [b])      # "search the crate and climb on the cart": two deeds; the second is
    return [text]                                         # left for the player, never folded into the first one's echo (2026-11)


def _deed_head(text: str) -> bool:
    """A deed verb heads the line: a referee family, or an operation on things (not talk, not a gesture)."""
    if head_action(text) is not None and head_action(text)[0]:
        return True
    from . import things as T
    ws = _norm(QUOTE_RE.sub(" ", text)).split()
    ws = ws[1:] if ws[:1] == ["i"] else ws
    return bool(ws) and T._verb_fix(ws[0]) in T._OPVERBS


_MECHANICAL = ("give", "move", "wait", "look", "buy", "store", "retrieve", "inventory")


def _mechanical(text: str) -> str | None:
    """The mechanical VERBS verb heading the line, if one does (not talk, not a gesture, not an attempt)."""
    bare = _norm(QUOTE_RE.sub(" ", text))
    v = next((v for v, rx in VERBS if re.search(rx, bare)), None)
    return v if v in _MECHANICAL else None


# ---------- what makes a line an action (R7 INT7-01) ----------
# An action is authorised by the line's form, not by a word anywhere in it: the action verb stands at the head of the
# line (after an optional "I" and manner adverbs), or the line uses the explicit attempt form ("I try to ..."). The verb
# sets are the closed tables the engine already executes: VERBS, the referee families and the agency confirm tables.

_ATTEMPT_FRAME = re.compile(r"^(?:try|tries|attempt|attempts)\s+(?:to|and)\s+")


def _head(text: str) -> tuple[str, bool]:
    """(the line from its head verb on, whether the explicit attempt form was used), outside quotes."""
    s = _norm(QUOTE_RE.sub(" ", text))
    s = re.sub(r"^(?:[a-z]+ly\s+)*(?:i\s+)?(?:[a-z]+ly\s+)*", "", s)
    m = _ATTEMPT_FRAME.match(s)
    if m:
        s = re.sub(r"^(?:[a-z]+ly\s+)*", "", s[m.end():])
    return s, bool(m)


def head_action(text: str) -> tuple[str | None, bool] | None:
    """(family or None, explicit form) when the line authorises an attempt, else None. A family whose verb is not at the
    head ("most guests drink the ale", "part of me wants to punch him") authorises nothing."""
    from .referee import ESCALATE, FAMILIES
    from .agency import _VIOLENCE, AG
    s, explicit = _head(text)
    if not s or figure_words(text):                       # P1-A3: an idiom, a dismissal, an interjection or an epithet at the
        return None                                       # head is words, never a family verb
    fam = next((f["name"] for f, rx in FAMILIES if rx.match(s)), None)
    if fam is None:
        fam = next((n for n, rx in _VIOLENCE if n in AG["confirm_families"] and rx.match(s)), None)
    if fam == "steal" and _lift_not_theft(s):             # P1-A3: lifting a table is strength, not the theft sense of "lift"
        fam = None
    if fam is None and not explicit:
        return None
    if ESCALATE.search(text):                            # magic and the like: an authorised attempt the referee model reads
        return None, True
    return fam, explicit


def is_action(text: str) -> bool:
    """The line is an executable action of the player's: a VERBS verb or an attempt at its head."""
    bare = _norm(QUOTE_RE.sub(" ", text))
    return any(re.search(rx, bare) for _v, rx in VERBS) or head_action(text) is not None


OOC_RE = re.compile(r"\(\(.*?\)\)|\(\s*(?:ooc|out of character|meta)\b[^)]*\)|\[\s*(?:ooc|out of character|meta)\b[^\]]*\]", re.I)


def strip_ooc(text: str) -> str:
    """The line without its out-of-character asides: "(ooc: ...)", "[ooc ...]" and "((...))" (W1-IN). The player's
    in-character words and deeds are what is left; only that is read, spoken or done."""
    return re.sub(r"\s+", " ", OOC_RE.sub(" ", text)).strip()


def contractions(text: str) -> str:
    """Spoken contractions read as what they contract (rules/interpret.json action_form.contractions): "wanna", "dunno",
    and negatives written without the apostrophe ("didnt", "dont", "cant", "wont"), so "I didnt take it" is negated."""
    from .contracts import IR
    for short, full in IR["action_form"]["contractions"].items():
        if full:
            text = re.sub(rf"\b{short}\b", full, text, flags=re.I)
    return text


def flight(text: str) -> bool:
    """A flight with no destination (D8, W1-IN): the referee's flee family at the head of the line ("I run away", "I bolt",
    "I make a run for it"), or a verb of fast motion with a particle of departure and nothing after it but manner ("I dash
    off", "I race away into the night" has no place to go to). A destination ("I run away to the mill", "I run to the
    gate") is travel, read by the move verb as before."""
    from .contracts import IR
    from .referee import FAMILIES
    s, _explicit = _head(text)
    if not s or re.search(r"\b(?:to|towards?|toward|back\s+to|for\s+the|into\s+the\s+(?!night|dark|darkness|crowd|trees|woods|shadows))\s+\w", s):
        return False
    fl = IR["action_form"]["flight"]
    flee = next((rx for f, rx in FAMILIES if f["name"] == "flee"), None)
    m = flee.match(s) if flee is not None else None
    if m:                                                 # nothing after it but a particle, a source or manner: "I bolt the
        rest = s[m.end():].split()                         # door" has an object and is not flight
        return not rest or rest[0] in fl["particles"] or rest[0] in ("from", "out", "as", "before", "while", "and", "into", "now", "again") \
            or rest[0].endswith("ly")
    ws = s.split()
    return len(ws) >= 2 and ws[0] in fl["fast_motion"] and ws[1] in fl["particles"]


_P1: dict = {}


def _p1(key: str) -> dict:
    """The phase 1 interpretation tables (rules/interpret.json phase1), with their regexes compiled once."""
    if key not in _P1:
        from .contracts import IR
        _P1[key] = {k: (re.compile(v, re.I) if isinstance(v, str) and not k.startswith("_") else v)
                    for k, v in IR.get("phase1", {}).get(key, {}).items()}
    return _P1[key]


def retraction_lead(text: str) -> bool:
    """P1-A1: the line opens with "wait" / "hang on" / "hold on" used as an interjection ("Wait, I changed my mind.",
    "Wait, hang on.", "Wait a sec, what?"): punctuation and more words follow, and what follows is not what a wait takes
    (a length of time, "then ...", "until ..."). "Wait.", "Wait an hour.", "Wait, then go to the gate." are waits."""
    R = _p1("retraction")
    s = re.sub(r"\s+", " ", QUOTE_RE.sub(" ", text)).strip().lower().replace("’", "'")
    m = R["lead"].match(s) if R else None
    return bool(m) and not R["keep"].match(m.group("rest"))


def figure_words(text: str) -> str | None:
    """P1-A3: why a line that opens like a deed is the player's words (rules/interpret.json phase1.figure), else None.
    An idiom at the head ("I shoot the breeze", "I hit the road", "I jump for joy"), an imperative said to someone ("Go
    away."), a deed verb alone as an interjection ("Shoot."), or an address by epithet ("Scale-belly, go back to your
    swamp."). Tone and idiom are never executed: no roll, no time, no harm, no move."""
    F = _p1("figure")
    if not F or QUOTE_RE.search(text) or "“" in text:
        return None
    s = re.sub(r"\s+", " ", text).strip().lower().replace("’", "'")
    s = re.sub(r"^[^a-z']+", "", s)
    if F["idioms"].match(s):
        return "an idiom, not a deed"
    if F["dismissals"].match(s):
        return "a dismissal said to someone, not the PC's own move"
    if F["bare"].match(s):
        return "an interjection, not a deed"
    if F["own_body"].search(s):
        return "harm said of the speaker's own body by something else, not an attack"
    m = F["epithet"].match(s)
    if m:
        lead, rest = m.group(1).split(), re.findall(r"[a-z']+", m.group(2))
        second = bool(set(rest) & set(F["second_person"]))
        if rest[:1] != ["i"] and "i" not in lead and not set(lead) & _DETS and any("-" in w for w in lead) and (second or len(lead) == 1):
            return "an address by epithet, not a deed"
    return None


def _lift_not_theft(s: str) -> bool:
    """P1-A3: `s` (from its head verb on) lifts a piece of furniture or is a feat of strength, with nothing that makes it
    taking: "lift the big table over my head", "lift the stool". "lift the ledger off the counter" and "lift the stool
    and walk out" stay the theft family."""
    F = _p1("figure")
    if not F or not F["lift"].match(s) or F["lift_taking"].search(s):
        return False
    from . import things as TH
    return bool(F["lift_feat"].search(s)) or bool({TH._sing(w) for w in s.split()} & set(TH.CLASSES))


def _one_here(phrase: str, scope) -> dict | None:
    """The one person HERE that `phrase` names (by name or role), else None."""
    phrase = _strip_article(_norm(phrase))
    if not phrase or scope is None:
        return None
    hits = resolve(phrase, scope.present, scope.focus)
    if len(hits) != 1:
        return None
    e = hits[0]                                           # the whole name or role, or its head word ("the warden"); never a
    role = _norm(e.get("role") or "")                     # modifier alone ("the gate" is not the gate warden)
    full = {role, role.split()[-1] if role else "", _norm(e.get("name") or ""), _norm(e.get("short") or "")} | set(_norm(e.get("name") or "").split())
    return e if phrase in full - {""} or phrase in ("her", "him", "them") else None


def approach_alone(text: str, scope) -> Intent | None:
    """P1-B1: "I walk up to the innkeeper.", "I go over to the midwife.", "I approach the warden.": a motion verb toward
    someone here is an approach, the PC's own small act toward them (the gesture executor: no dice, no time, nowhere
    gone). A person here is checked before places ("the gate warden" is not South Gate). "I step over to the bar." is the
    same toward a fixture of the room, when no place of that name is known from here. Anything else is not an approach."""
    A = _p1("approach")
    if not A or scope is None or QUOTE_RE.search(text) or "?" in text:
        return None
    s = re.sub(r"\s+", " ", text).strip().lower().replace("’", "'")
    m = A["alone"].match(s)
    if not m:
        return None
    who = m.group("who")
    npc = _one_here(who, scope)
    if npc is not None:
        return Intent("gesture", text, targets=[npc["id"]], target_text=who, manner="approach")
    phrase = _strip_article(_norm(who))
    if phrase.split()[-1:] and phrase.split()[-1] in A["fixtures"] and len(phrase.split()) <= 3 and not resolve(phrase, scope.places) \
            and not _ref(phrase, scope) and not resolve(phrase, scope.elsewhere):
        return Intent("gesture", text, target_text=who, manner="approach")
    return None


def handling(text: str, scope) -> Intent | None:
    """P1-B3: harmless handling of what is in the room ("I knock on the table.", "I sit on a stool.", "I pull a stool over to the
    window.", "I put the mug back on the bar.", "I smell the herbs.") is the PC's own small act: the gesture executor (no dice,
    no practice, nothing taken, spent or moved for good). Only a whole line of that shape ending in a scene object; a second
    act, a person, a lock, a barricade, or something the PC carries is read as before. None otherwise."""
    H = _p1("handle")
    if not H or scope is None or QUOTE_RE.search(text) or "?" in text:
        return None
    s = re.sub(r"\s+", " ", text).strip().lower().replace("\u2019", "'").rstrip(".! ")
    s = H["lead"].sub("", s, count=1)
    objs, inv = set(H["objects"]), set(getattr(scope, "inventory", None) or {})
    tail = H["tail"].pattern if hasattr(H["tail"], "pattern") else H["tail"]

    def phrase_seat(p: str, allowed) -> bool:
        ws = re.findall(r"[a-z']+", p)
        return 1 < len(ws) <= 3 and ws[0] in ("the", "a", "an", "my", "this", "that") and ws[-1] in allowed and not ({"and", "then", "to", "from", "of"} & set(ws))

    def phrase_ok(p: str, allowed=objs) -> str | None:
        ws = re.findall(r"[a-z']+", p)
        if not ws or len(ws) > 3 or {"and", "then", "to", "from", "of"} & set(ws[:-1]) or ws[-1] not in allowed:
            return None
        return ws[-1]
    m = H["posture"].match(s)
    if m and phrase_seat(m.group("rest"), objs):             # "I plonk myself down on the settle.": taking a seat, as "I sit on ..." is
        seat = parse(f"I sit {m.group('prep')} {m.group('rest')}", scope)
        if isinstance(seat, Intent) and seat.verb == "wait":
            seat.text = text
            return seat
        return None
    m = re.match(rf"^(?:{H['touch'].pattern})\s+(?:(?:the|a|an|my|this|that|some)\s+)?(?P<obj>[a-z' ]+?){tail}$", s) if H.get("touch") else None
    if m and phrase_ok(m.group("obj")) and not (inv & set(re.findall(r"[a-z]+", m.group("obj")))):
        return Intent("gesture", text, target_text=phrase_ok(m.group("obj")), manner="handle")
    m = re.match(rf"^{H['sniff'].pattern}\s+(?:(?:the|a|an|some|my)\s+)?(?P<obj>[a-z' ]+?){tail}$", s)
    if m and (phrase_ok(m.group("obj"), objs | set(GOODS_WORDS) | {"herbs", "herb", "stew", "air", "bread"})) and not (inv & set(re.findall(r"[a-z]+", m.group("obj")))):
        return Intent("gesture", text, target_text=phrase_ok(m.group("obj"), objs | set(GOODS_WORDS) | {"herbs", "herb", "stew", "air", "bread"}), manner="handle")
    m = re.match(rf"^(?:{H['move'].pattern}|{H['stack'].pattern})\s+(?:(?:a|an|the|my|two|three|some)\s+)?(?P<obj>[a-z]+)(?P<rest>(?:\s+[a-z]+){{0,5}}){tail}$", s)
    if m and m.group("obj") in H["furniture"] \
            and (m.group("rest").strip() == "" or re.match(r"^(?:\s+(?:over|up|across|closer|along|back|round|around|together|aside|to|toward|towards|by|next|beside|near|the|a|window|bar|counter|table|hearth|fire|fireplace|wall|stool|bench|chair|settle))+$", m.group("rest"))):
        return Intent("gesture", text, target_text=m.group("obj"), manner="handle")
    m = H["give"].match(s)
    if m and m.group("obj") in objs and m.group("obj") not in ("door", "gate", "window", "shutter"):
        return Intent("gesture", text, target_text=m.group("obj"), manner="handle")
    m = H["putback"].match(s)
    if m and m.group("obj") not in inv and not (m.group("where") and m.group("where") not in objs):
        return Intent("gesture", text, target_text=m.group("obj"), manner="handle")
    m = H["pickup"].match(s)
    if m and m.group("obj") not in inv:
        item = GOODS_WORDS.get(m.group("obj"))
        from .world import ECON
        sellers = [p for p in scope.present if item and item in ECON["role_sells"].get(p.get("role") or "", [])]
        if len(sellers) == 1:
            return Intent("gesture", text, target_text=m.group("obj"), manner="handle:goods:" + (sellers[0].get("role") or "seller"))
    return None


def going_told(text: str, scope) -> str:
    """P1-B4: a line that says where the PC goes and names exactly one place known from here is going there ("Off to the
    market, then.", "I'll wander over to the market.", "Back to the inn.", "Let's hit the market.", "I stroll over to the
    docks."): returned as "I go to <place>". `text` unchanged when unsure (rules/interpret.json phase1.going): a time, a
    doubt or condition, a negation, a question, a second act, a person here, or a place that is not exactly one place here."""
    G = _p1("going")
    if not G or scope is None or not text or QUOTE_RE.search(text):
        return text
    s = re.sub(r"\s+", " ", text).strip().lower().replace("\u2019", "'").rstrip(".! ")
    s = G["lead"].sub("", s).strip(" ,")
    s = re.sub(r"[,]\s*(?:then|now|eh|ok|okay)$", "", s).strip(" ,")
    if G["blockers"].search(s):
        return text
    m = G["frame"].match(s)
    if not m:
        return text
    rest = s[m.end():].strip()
    pm = G["motion"].match(rest) if rest else None
    if not pm or not pm.group("place"):
        return text
    place, verb, prep = pm.group("place").strip(), pm.group("verb"), pm.group("prep")
    framed = m.group(0).strip(" ,")
    manner = re.match(r"^(?:i\s+)?(?:stroll|amble|saunter|shuffle|wander|trudge|hurry|dash|pop|nip|toddle|mosey|trot|march|trek|hike|stride|hasten|scurry|bustle|limp|plod|tramp)$", framed)
    if not (verb or prep) or ((manner or framed in ("off", "back")) and not prep) or (framed in ("off", "back") and verb):
        return text                                        # a motion needs its verb or its "to"; "Off"/"Back" and manner verbs need "to"
    words = place.split()
    if not words or len(words) > 3 or {"to", "for", "from", "of", "at", "by", "with", "on", "in"} & set(words) or _one_here(place, scope) is not None:
        return text                                        # a second act or a purpose ("to buy bread") is more than going
    hits = resolve(place, scope.places)
    if len(hits) != 1 or any(w in ("here", "there", "somewhere", "elsewhere", "away", "home") for w in words):
        return text
    if _mechanical(tidy(text)) == "move":                  # already read as a move (as written: "I'll go back to the inn."): left as it is
        return text
    return f"I go to the {place}."


def approach_rewrite(text: str, scope) -> str:
    """P1-B1: "I go over to the innkeeper and say hello." approaches and speaks in the same turn: the line read as the
    same words said to that person ("I say hello to the innkeeper", "I ask the innkeeper about rooms"). Only when the
    one named is here; otherwise `text` unchanged (a place is a place, and an unknown one is still refused)."""
    A = _p1("approach")
    if not A or scope is None or not text or text.strip().endswith("?"):
        return text
    quotes = QUOTE_RE.findall(text)
    bare = re.sub(r"\s+", " ", QUOTE_RE.sub(" \x00 ", text)).strip().replace("’", "'")
    low = bare.rstrip(" .!")
    m = A["compound"].match(low)
    who = None
    if m:
        npc = _one_here(m.group("who"), scope)
        who = m.group("who") if npc is not None else None
    else:
        m = A["go_say"].match(low)
        if m:                                             # "go say hi to the innkeeper": the listener is named after the words
            t = re.search(r"\b(?:to|with)\s+(.+)$", m.group("rest"))
            head = re.match(r"\s+(.+?)(?:\s+(?:about|if|whether|what|how|where|when|why|who|for|that)\b.*)?$", m.group("rest"))
            if t and _one_here(t.group(1), scope) is not None:
                who = ""                                  # already in the words: "I say hi to the innkeeper"
            elif head and m.group("verb") in ("ask", "tell", "greet", "thank") and _one_here(head.group(1), scope) is not None:
                who = ""
    if m is None or who is None:
        return text
    verb, rest = m.group("verb"), m.group("rest").strip()
    rest = re.sub(r"^(?:to\s+|with\s+)?(?:her|him|them)\b\s*", "", rest).strip()
    if who == "":
        out = f"I {verb} {rest}"
    elif verb in A["say_verbs"]:
        out = f"I {verb} {rest} to {who}" if rest else f"I greet {who}"
    elif verb in A["to_verbs"]:
        out = f"I {verb} {rest} to {who}" if verb == "introduce" else f"I {verb} to {who} {rest}"
    else:
        out = f"I {verb} {who} {rest}"
    out = re.sub(r"\s+", " ", out).strip()
    for q in quotes:
        out = out.replace("\x00", f'"{q}"', 1)
    return out.replace(" ,", ",") + ("." if not out.endswith(('"', ".", "!")) else "")


_P1_ADVERBS = frozenset({"only", "just", "still", "also", "already", "recently", "really", "finally", "actually", "simply"})


def interjection(text: str) -> bool:
    """P1-B5: the whole line is a bare interjection ("Yo.", "Blimey!", "Strewth.", "Oh my gosh.", "Well, bloody hell."): words to the
    room, not a line the game fails to understand (rules/interpret.json phase1.interjection)."""
    J = _p1("interjection")
    if not J or QUOTE_RE.search(text):
        return False
    ws = re.findall(r"[a-z']+", text.lower().replace("\u2019", "'"))
    if not ws or len(ws) > J["max_words"]:
        return False
    allowed = set(J["words"]) | set(J["function"]) | set(J["fillers"])
    return all(w in allowed for w in ws) and any(w in J["words"] for w in ws)


# Verbs players type as bare commands ("explore", "cast fireball"); read as the PC's deed, as "I <verb> ..." would be.
# Verbs of saying are left out: "yell hello" stays speech.
_COMMAND_VERBS = frozenset("""explore sell cast rob attack hit kill fight punch kick stab shoot hunt fish dig build plant
    train practice practise study meditate pray sing dance read write draw cook bake brew craft forge sew mend fix repair
    climb swim hide sneak crawl jump run flee chase follow track become transform summon teleport fly use equip wear
    open close unlock light burn break smash pick grab take drop push pull throw catch eat drink taste smell touch hug
    pet feed tame ride mount sharpen clean wash sweep carry lift search investigate examine inspect set steal loot
    pickpocket burgle slay smite conquer destroy""".split())


def bare_command(text: str) -> bool:
    """An unquoted line with no subject that starts with a command verb ("rob the bank", "explore")."""
    t = (text or "").strip()
    if not t or QUOTE_RE.search(t) or t.endswith("?"):
        return False
    if "," in t or re.search(r"(?i)\b(?:for me|please|would you|will you|someone|anyone|somebody|everyone)\b", t):
        return False                                     # aimed at a listener ("Pick the lock, lad.", "for me"): words
    ws = _norm(t).split()
    return bool(ws) and ws[0] in _COMMAND_VERBS


_ALL_MONEY = re.compile(r"(?i)\ball (?:of )?(?:my|the) (?:money|coins?|coppers?|cash)\b")


_EXPLORE = re.compile(r"(?i)^\s*(?:i\s+)?(?:explore|expolre|exlpore|explroe|wander(?:\s+around)?|look\s+around\s+(?:the\s+)?(?:town|area|city|village))"
                      r"(?:\s+(?:around|here|the\s+(?:place|area|town|room)))?\s*[.!]*\s*$")


def plain_explore(text: str) -> str:
    """"explore", "wander around": what the engine does for them, a look around (else the line unchanged)."""
    return "look around" if _EXPLORE.match(text or "") else text


_EVERYDAY = (r"(?:look|glance|peer|examine|study|search|wave|wink|bow|nod|smile|grin|salute|tip\s+my|shrug|curtsy|stretch|yawn|drop|discard|"
             r"throw\s+away|put\s+down|set\s+down|go|walk|head|travel|buy|purchase|order|eat|drink|chug|sip|devour|munch|nibble|gulp|swig|"
             r"take\s+a\s+(?:bite|sip|swig)|have\s+a\s+(?:bite|sip|drink)|ask|sell|sit|stand|rest|wait|"
             r"check|count|leave)\b")    # deeds no roll decides: trying is doing, and "I'll" is now (2026-12-03)
_PLAIN_TRY = re.compile(r"(?i)^(\s*i\s+)(?:just\s+)?(?:try(?:\s+and|\s+to)|attempt\s+to)\s+(?=" + _EVERYDAY +
                        r"|(?:tell|ask|warn|insult|mock|taunt|tease|greet|thank|shout|yell)\b)")   # trying to tell someone is telling them
_PLAIN_LEAD = re.compile(r"(?i)^(\s*i)(?:'ll\s+just|\s+will\s+just|'ll|\s+will|\s+shall)\s+(?=" + _EVERYDAY + r")|^(\s*i)\s+just\s+(?=" + _EVERYDAY + r"|sell\b|use\b)")
_LATER = re.compile(r"(?i)\b(?:tonight|tomorrow|later|soon|someday|sometime|eventually|one\s+day|next|when|whenever|after|before|if|unless|"
                    r"maybe|perhaps|might|not|never|n't|you|your|until|till)\b")


_SPEECH_HEAD = re.compile(r"(?i)(?:insult|tell|warn|ask|yell|shout|order|threaten|promise|say|thank|greet|apologi[sz]e|beg|curse|swear|call|"
                          r"mock|praise|compliment|pay|owe|explain|admit|confess|lie|answer|reply|argue|demand|insist)\b")


_PLAIN_PHRASES = [(re.compile(r"(?i)^(\s*i)(?:\s+(?:want|wish|would\s+like|mean)\s+to|'d\s+like\s+to|'ll|\s+will)\s+(?![^.!?]*\b(?:on|against|at|tonight|tomorrow|later|soon|someday|sometime|eventually|next|when|whenever|after|before|if|unless|"
                              r"maybe|perhaps|might|not|never|you|your|until|till)\b)"
                              r"(?=(?:craft|fashion|build|whittle|carve|use|make\s+use\s+of|make\s+(?:a|an|some)\s+(?!(?:deal|offer|promise|wish|point|fuss|scene|joke|bet|"
                              r"toast|speech|request|plan|decision|choice|mistake|move|call|sound|noise|face|friend|living|stand|break|run|bargain|trade|note|habit|difference|"
                              r"effort|attempt|start|sale|purchase|threat|claim|complaint|confession|apology|argument|announcement|comment|remark|suggestion|visit|trip|"
                              r"journey|pass|grab|dash|case|show|name|fortune|killing|go|start|stop|exit|entrance|appearance|living|fool|spectacle)\b))(?:\s+(?:a|an|my|the|some))?\b)"),
                   r"\1 "),                                                                             # "I want to fashion a net": making or using one's own is done (what, 2026-12-03)
                  (re.compile(r"(?i)^(\s*(?:i\s+)?)make\s+use\s+of\b"), r"\1use"),                      # "make use of my torch"
                  (re.compile(r"(?i)^(\s*(?:i\s+)?)(?:take\s+stock\s+of|go\s+through|look\s+through|rummage\s+through)\s+"
                              r"(?:what\s+i(?:'m|\s+am)\s+carrying|what\s+i\s+(?:have|carry)|my\s+(?:things|belongings|pack|bag|gear|stuff|pockets))\b"),
                   r"\1check my belongings"),
                  (re.compile(r"(?i)^(\s*(?:i\s+)?(?:(?:want|wish|mean)\s+to\s+)?)(?:elbow|push|shoulder|squeeze|shove|weave|thread|pick|force|wind|find)\s+(my|our)\s+way\b"),
                   r"\1make \2 way"),                                                                  # "elbow my way to the bar" (what, 2026-12-03)
                  (re.compile(r"(?i)^(\s*(?:i\s+)?(?:(?:want|wish|mean)\s+to\s+)?)(?:make\s+(?:my|our)\s+way|set\s+off|set\s+out|head)\s+"
                              r"(?:to|towards?|for|over\s+to)\s+(?!(?:the\s+)?(?:door|exit|window|stairs|counter|bar|hills)\b)(?=\S)"), r"\1go to "),                          # "make my way to the arena", "set off for X"
                  (re.compile(r"(?i)^\s*(?:i\s+)?(?:exit|head\s+out|step\s+out(?:side)?|go\s+out)\s*[.!]*\s*$"), "go outside"),
                  (re.compile(r"(?i)^(\s*(?:i\s+)?)(steel|brace|calm|settle|steady|collect|gather)\s+(?:my|our)\s+(?:nerves?|resolve|wits|courage|thoughts|self)\b"),
                   r"\1\2 myself"),                                                                    # "steel my nerves": the PC composes themself
                  (re.compile(r"(?i)^(\s*(?:i\s+)?)steel\s+(?=(?:\S+\s+){1,5}?from\b)"), r"\1steal "),                          # "steel an arrow from the smith"
                  (re.compile(r"(?i)^\s*(threaten|warn|promise|swear|vow)\b"), lambda m: "I " + m.group(1).lower()),                   # "Threaten to punch X": a threat is words
                  (re.compile(r"(?i)^(\s*(?:i\s+)?)give\s+((?:the\s+|my\s+)?(?:(?!\d|and\b|with\b|copper\b|silver\b|gold\b|coins?\b)[a-z'-]+\s+){1,4}?)an?\s+"
                              r"(nod|wink|smile|bow|wave|grin|shrug|salute)\s*([.!]*)\s*$"),
                   lambda m: f"{m.group(1)}{m.group(3)} at {m.group(2).strip()}{m.group(4)}"),   # "give Nome a nod" (never "... 3 copper and a nod")
                  (re.compile(r"(?i)^\s*(?:what(?:'s|\s+is)\s+in|what\s+do\s+i\s+have\s+in)\s+my\s+(?:pack|pockets?|bag|purse|pouch|satchel)\s*\?*\s*$"),
                   "check my belongings"),
                  (re.compile(r"(?i)^(\s*(?:i\s+)?)(?:list|show|inspect|count\s+up|review)\s+(?:my|all\s+my)\s+(?:belongings|things|stuff|gear|inventory|possessions|items)\b"),
                   r"\1check my belongings"),
                  (re.compile(r"(?i)\b(munch|nibble|chew|chomp)\s+on\b"), r"\1"),                                 # "munch on my bread"
                  (re.compile(r"(?i)\b(gulp|guzzle|chug|swig)\s+down\b"), r"\1")]                   # "gulp down the ale"


def plain_lead(text: str) -> str:
    """The deed itself when its lead word changes nothing about it (what, 2026-12-03): "I try to wave" is a wave (an
    everyday act no roll decides), "I'll search the room" and "I just stretch" are the search and the stretch. A later
    time, a condition, a hedge or words to someone ("I'll pay you tomorrow") keep the line as typed; quoted words never change."""
    if not text or QUOTE_RE.search(text):
        return text
    t = _PLAIN_TRY.sub(r"\1", text, count=1)
    for rx, rep in _PLAIN_PHRASES:
        t = rx.sub(rep, t, count=1)
    t = re.sub(r"(?i)^(\s*(?:i\s+)?)(?:want|wish|would\s+like|'d\s+like|mean)\s+to\s+(?=sell\b)", r"\1", t)   # a sale is only an offer: the buyer decides
    m = re.match(r"(?i)^(\s*(?:i\s+)?(?:just\s+)?)sell\s+(?!my\b|the\s+\w+\s+to\b)(.+?)\s+(my\s+.+?)\s*([.!?]*)\s*$", t)
    if m and not re.search(r"\b(?:for|to|at)\b", m.group(2)):
        t = f"{m.group(1)}sell {m.group(3)} to {m.group(2)}{m.group(4)}"      # "sell the crier my bread": the goods, then the buyer
    m = _PLAIN_LEAD.match(t)
    if m and not _LATER.search(t[m.end():]) and not _SPEECH_HEAD.match(t[m.end():]):
        t = (m.group(1) or m.group(2)) + " " + t[m.end():]
    return t


def all_money(text: str, held: int) -> str:
    """"give him all my money" as the sum the PC holds ("give him 20 copper"); unchanged with no coin or no such words."""
    if not held or QUOTE_RE.search(text or "") or not re.match(r"(?i)\s*(?:i\s+)?(?:give|hand|pay|offer|tip)\b", text or ""):
        return text
    return _ALL_MONEY.sub(f"{held} copper", text)


def first_person_unknown(text: str) -> bool:
    """'I <verb> ...' with a verb the rules do not execute: said or done? Only the player can tell (speech_or_action).
    Auxiliaries, negations, contractions ("I'm", "I'd"), past reports ("I walked") and verbs of saying are speech."""
    from . import social as SOC
    from .prose import IRREGULAR
    ws = _norm(QUOTE_RE.sub(" ", text)).split()
    if len(ws) < 2 or ws[0] != "i":
        return False
    w = ws[1]
    if w in SOC._AUXW or w in SOC._NEGW or "'" in w or w.endswith("ed") or w in IRREGULAR:   # past forms report, they do not act
        return False
    return not (SOC._lem(w) & SOC._SAYING)


# ---------- the natural action form (D8: players write naturally, "I pick the lock.") ----------
# A line is an action candidate by its structure, never by its verb being on a list: a first-person subject, a present
# simple verb (no modal, auxiliary, negation or past form), and an object or complement that is not a clause, an
# infinitive of intention or a habitual or non-present time. The verb itself may be anything; the referee decides
# whether it can be done. What disqualifies or lowers a reading is closed-class grammar (rules/interpret.json
# action_form) plus the engine's own tables of predicates that are states of mind, perceptions or speech acts.

@dataclass
class ActionForm:
    level: str = "none"              # high | medium | none
    conf: float = 0.0
    verb: str = ""
    why: str = ""                    # the structural reason, for notes and tests

    def __bool__(self) -> bool:
        return self.level != "none"


# reasons a first-person line is words about the PC, not a deed now: never asked "said or done?"
SPOKEN_FORMS = {"question", "conditional", "negated", "modal", "past", "copula", "stative", "clause", "infinitive", "habitual"}
_NONDEED: set[str] = set()
_REAL_AUX = {"will", "shall", "would", "going", "could", "might", "can", "may", "must", "should", "do", "does", "did", "have", "has", "had",
             "to", "be", "been", "was", "were", "get", "gets", "got", "soon"}
_BE_NOW = {"am", "are", "is"}
_NOMINATIVE = {"he", "she", "we", "they", "i", "there"}
_WH_COMP = {"what", "why", "how", "where", "who", "when", "whether", "if", "which"}


def _nondeed() -> set[str]:
    """Predicates that name a state of mind, a perception, a possession or a speech act, never a deed: the engine's own
    tables (social saying verbs, narration attribution classes and will verbs, prose perception and copulas) and the
    stative class of rules/interpret.json."""
    if not _NONDEED:
        from . import social as SOC
        from . import prose as P
        from .contracts import IR
        att = P.NR["agency"]["attribution"]
        _NONDEED.update(SOC._SAYING, att["speech_acts"], att["mental"], att["feel_verbs"], P.SEEING,
                        {w for w in P.COPULAS if "'" not in w}, P.WILL, IR["action_form"]["stative"])
    return _NONDEED


def action_form(text: str) -> ActionForm:
    """The line's action form and how sure its structure makes it (D8). high: "I pick the lock.", "Carefully, I lift the
    latch"; medium: an intransitive ("I kneel."), a progressive ("I'm sharpening my sword"), a plural subject, a verb aimed
    at "you", an emphatic adverb, a gerund or wh-complement, a bare generic plural; none: anything else (another subject,
    a question, a modal or auxiliary, a negation, a past form, a state-of-mind or speech-act predicate, a clause or
    infinitive complement, a habitual or non-present time)."""
    from . import social as SOC
    from .contracts import IR
    from .prose import DETERMINERS, IRREGULAR, OBJECTS
    AF = IR["action_form"]
    bare = re.sub(r"\s+", " ", QUOTE_RE.sub(" ", text)).strip()
    if not bare:
        return ActionForm(why="no words outside quotes")
    first = contractions(re.split(r"(?<=[.!?])\s+", bare)[0])   # spoken contractions ("I wanna go", "I didnt") as what they contract
    if first.rstrip().endswith("?"):
        return ActionForm(why="question")
    cls = SOC.clauses(first)
    c = cls[0] if cls else None
    for k, x in enumerate(cls):                           # fronted adverbials and interjections: "Carefully, I ...", "Oh sure, I ..."
        if x.subj in (["i"], ["we"]):
            c = x if all(not y.subj and len(y.words) <= 3 for y in cls[:k]) else cls[0]
            break
    if c is None or c.subj not in (["i"], ["we"]):
        return ActionForm(why="no first-person subject")
    if c.link in ("if", "unless", "whether", "when", "before", "until", "while"):
        return ActionForm(why="conditional")
    level, why = ("high", "") if c.subj == ["i"] else ("medium", "plural subject")
    if c.neg:
        return ActionForm(why="negated")
    if c.mods & _BE_NOW:
        if not (c.verb.endswith("ing") and len(c.verb) > 4) or c.mods & _REAL_AUX:
            return ActionForm(why="copula")
        level, why = "medium", "progressive"
    elif c.mods & _REAL_AUX:
        return ActionForm(why="modal")
    if c.mods & set(AF["emphatic"]):
        level, why = "medium", "emphatic adverb"
    v, rest = c.verb, list(c.rest)
    while v and rest and (v in AF["emphatic"] or (v.endswith("ly") and len(v) > 4 and rest[0] not in DETERMINERS | OBJECTS | {"you"})):
        if v in AF["emphatic"]:                           # "I totally trust you": emphasis is how statements sound
            level, why = "medium", "emphatic adverb"
        v, rest = rest[0], rest[1:]                       # "I carefully open the door": a manner adverb before the verb
    after = [x for k, x in enumerate(rest) if all(y in _P1_ADVERBS for y in rest[:k])] if v in _P1_ADVERBS else []
    nxt = next((x for x in after if x not in _P1_ADVERBS), "")        # the word after "only", "only just"
    if v in _P1_ADVERBS and nxt and ((nxt in IRREGULAR and IRREGULAR[nxt] != nxt) or (nxt.endswith("ed") and not nxt.endswith("eed"))
                                     or nxt in ("was", "were", "had", "did", "am", "have", "has", "never", "not")):
        return ActionForm(why="past")                     # P1-B5: "I only arrived this morning": a report, not a deed
    if not v or not v.isalpha():
        return ActionForm(why="no verb")
    if (v in IRREGULAR and IRREGULAR[v] != v) or (v.endswith("ed") and not v.endswith("eed")) or v in ("was", "were", "had", "did"):
        return ActionForm(why="past")
    sentence = SOC.words(first)
    habitual = set(AF["habitual"])
    if any(x in habitual for x in sentence) or any(a in ("every", "each") and b in AF["time_nouns"] for a, b in zip(sentence, sentence[1:])):
        return ActionForm(why="habitual")
    live = set(IR["speech_act"]["livelihood"])            # W1-IN: an occupation ("for a living") or a generic beneficiary ("for my
    for a, b, c in zip(sentence, sentence[1:], sentence[2:] + [""]):   # customers") makes a present simple a habit told, not a deed
        if a == "for" and (b in live or b in ("a", "my", "our") and c in live or b in ("my", "our") and len(c) > 3 and c.endswith("s")
                           and not c.endswith("ss")):
            return ActionForm(why="habitual")
    if SOC._lem(v) & _nondeed():
        if rest[:1] and rest[0] in AF["particles"]:      # "I lie down": a posture, maybe a deed
            return ActionForm("medium", AF["conf"]["medium"], v, "stative verb with a particle")
        return ActionForm(why="stative")
    if not rest:
        level, why = "medium", "no object"
    elif rest[0] == "that" and rest[1:2] and (rest[1] in _NOMINATIVE or rest[1] in ("you", "it")):
        return ActionForm(why="clause")
    elif rest[0] in _NOMINATIVE or (rest[0] in ("you", "it") and rest[1:2] and rest[1] in SOC._AUXW):
        return ActionForm(why="clause")
    elif rest[0] == "to" and not (rest[1:2] and (rest[1] in DETERMINERS | OBJECTS or re.search(r"\bto\s+[A-Z]", first))):
        return ActionForm(why="infinitive")
    elif rest[0] in _WH_COMP:
        level, why = "medium", "wh-complement"
    elif rest[0].endswith("ing") and len(rest[0]) > 4:
        level, why = "medium", "gerund complement"
    elif {"you", "your", "yours", "yourself"} & set(rest):
        level, why = "medium", "aimed at the listener"
    elif rest[0] not in DETERMINERS | OBJECTS | set(AF["particles"]) and rest[0].endswith("s") and not rest[0].endswith("ss") and len(rest[0]) > 3:
        level, why = "medium", "generic plural"
    return ActionForm(level, AF["conf"][level], v, why or "first-person present with an object")


# ---------- execution authorisation (AG-1: speech never executes an action without positive evidence) ----------
# A first-person present line is not a deed by its form alone. Execution needs positive evidence, read sentence by
# sentence (rules/interpret.json authorise, closed grammatical and typed meaning classes; no sentence or idiom listed):
#   1. action form: a first-person present or progressive clause (`action_form`), a stage direction ("*kneels*"), or a
#      bare imperative to self with no addressee ("Tighten my belt.");
#   2. grounding: the object and place phrases resolve to someone or something that is, or can be, in this scene (people
#      present, the PC's own things and outer body, a definite or indefinite concrete thing), never an abstraction, an
#      inner faculty, a generic class or quantified set, or someone or somewhere not here ("my customers", "the gentry",
#      "on the north road", "my temper");
#   3. no frame that makes the line a statement about the PC rather than a deed now: habitual or occupational aspect,
#      a time other than now, a stance or discourse marker, a generic comparison ("like everyone else"), a scenario
#      narrating what others do ("... and everyone claps"), a trailing denial ("Not.").
# Missing evidence makes the line words; an action form whose grounding is unsure asks "said or done?" (when the answer
# matters, `interpret.settle_action`); nothing is executed silently. Other sentences riding with a deed are neither done
# nor said: a narrated claim that someone allowed it ("She said I could.") is an unverified justification, so the deed
# waits for the player's confirmation and the claim is never recorded as the PC's words (sealed AG-1 item).

@dataclass
class DeedEvidence:
    verdict: str = "none"            # deed | ask | words | none (no deed-shaped sentence at all)
    conf: float = 0.0
    span: str = ""                   # the deed sentence(s), first person, as the referee should read them
    why: str = ""
    claimed: bool = False            # a narrated report of someone's leave rides with the deed: unverified consent
    dropped: list[str] = field(default_factory=list)   # unquoted sentences neither done nor said
    imperative: bool = False
    frame: str = ""                  # the line-level frame that makes it a statement, if any
    evidence: str = ""               # the player's own words that authorise the deed (outside quotes)
    unsure: list[str] = field(default_factory=list)   # why each unsure deed sentence is unsure


_AU: dict = {}


def _au() -> dict:
    if not _AU:
        from .contracts import IR
        a = IR["authorise"]
        _AU.update({k: (set(v) if isinstance(v, list) else v) for k, v in a.items() if not k.startswith("_")})
        _AU["stance_phrases"] = [p.split() for p in a["stance_phrases"]]
        af = IR["action_form"]
        _AU["habitual"] = set(af["habitual"])
        _AU["time_all"] = set(af["time_nouns"]) | set(a["time_nouns"])
        _AU["particles"] = set(af["particles"])
        _AU["preps"] = set(a["locative_preps"]) | set(a["other_preps"])
        sa = IR["speech_act"]
        _AU["reporting"] = set(sa["reporting"]) | {"let", "lets", "allow", "allows", "allowed", "permit", "permitted", "gave", "give", "gives"}
        _AU["people"] = set(a["people"]) | set(sa["generic_people"]) | set(sa["allies"])
    return _AU


_DETS = {"the", "a", "an", "this", "that", "these", "those", "my", "our", "your", "his", "her", "its", "their", "some", "no", "every",
         "each", "any", "another", "one", "two", "three", "four", "five", "several", "all", "both", "half", "most", "mine", "thy", "thine"}
_CONJ = {"while", "whilst", "because", "though", "although", "unless", "whereas", "when", "if", "where", "and", "but", "or", "so", "then",
         "cause", "till", "until"}
_SEQUENCERS = {"then", "next", "afterwards", "now", "so", "and", "also", "finally", "first", "anon", "forthwith", "thereupon"}
_STAR_RE = re.compile(r"\*([^*]+)\*")
_UNIT_RE = re.compile(r"(\*[^*]+\*)|([\"“][^\"”]+[\"”])")
_CLOSED_HEAD = {"i", "you", "he", "she", "it", "we", "they", "there", "this", "that", "what", "who", "where", "when", "why", "how", "which",
                "if", "and", "but", "or", "so", "not", "no", "yes", "oh", "ah", "well", "hey", "hello", "hi", "thanks", "thank", "good",
                "nice", "please", "sorry", "my", "your", "the", "a", "an", "aye", "nay", "hm", "hmm", "right", "okay", "ok", "alright",
                "fine", "sure", "let's", "lets", "come", "go", "don't", "do", "never", "maybe", "perhaps", "just", "only", "even",
                "quite", "rather", "such", "very", "too", "much", "many", "half", "all", "both", "almost", "nearly", "hardly", "not"}   # degree words: no verb


def _base3(w: str) -> str:
    """A third-person present verb as its base ("brushes" brush, "tidies" tidy, "hangs" hang): stage directions."""
    if w.endswith("ies") and len(w) > 4:
        return w[:-3] + "y"
    if re.search(r"(?:ss|sh|ch|x|z|o)es$", w):
        return w[:-2]
    if w.endswith("s") and not w.endswith("ss") and len(w) > 2:
        return w[:-1]
    return w


def _star_sentence(s: str) -> str:
    """'*pulls up a stool and sits*' -> 'I pull up a stool and sit': a stage direction is the PC's own act, in the
    third person. The verb heads it; a coordinated verb ("and sits") is read the same way."""
    ws = s.strip().split()
    if not ws:
        return ""
    out = [_base3(ws[0].lower())]
    for k, w in enumerate(ws[1:], 1):
        out.append(_base3(w) if ws[k - 1].lower() in ("and", "then") and w.endswith("s") and w.isalpha() else w)
    return "I " + " ".join(out)


def _units(text: str) -> list[tuple[str, str, str]]:
    """The line as (kind, text, the player's own words) units in order: quote (words said), star (a stage direction,
    read as an 'I' sentence) and sent (each sentence outside quotes)."""
    out, pos = [], 0
    raw = strip_ooc(text) or text
    for m in _UNIT_RE.finditer(raw):
        out += [("sent", x) for x in _split_sentences(raw[pos:m.start()])]
        if m.group(1):
            out.append(("star", _star_sentence(m.group(1)[1:-1]), m.group(1)[1:-1].strip()))
        else:
            out.append(("quote", m.group(2)[1:-1], m.group(2)[1:-1]))
        pos = m.end()
    out += [("sent", x) for x in _split_sentences(raw[pos:])]
    return [(u[0], u[1], u[-1]) for u in out if u[1].strip(" .,;:!?-")]


def _split_sentences(s: str) -> list[str]:
    return [x.strip() for x in re.split(r"(?<=[.!?;])\s+|\s*;\s*|\s{2,}", s) if x.strip(" .,;:!?-")]


def _toks(s: str) -> list[str]:
    from . import social as SOC
    return SOC.words(contractions(re.sub(r"(?<=[A-Za-z])-(?=[A-Za-z])", "", s)))   # "re-tie" is one word


def _plain(ws: list[str]) -> list[str]:
    return [w for w in ws if w not in ",.;:!?"]


def _strip_lead(s: str) -> str:
    """A deed sentence without its leading sequencers ("Then I ...", "And then I ...", "Anon I ...")."""
    t = s.strip()
    while True:
        m = re.match(r"(?i)(?:and\s+then|after\s+that|then|next|afterwards|now|so|and|also|finally|anon|forthwith|thereupon|"
                     r"without\s+delay)\b[\s,]*", t)
        if not m or not t[m.end():].strip():
            return t
        t = t[m.end():]


def _frames(sents: list[str]) -> str:
    """The line-level frame that makes a first-person present line a statement about the PC, not a deed now, or ''.
    Read over every sentence outside quotes (aspect and stance spread over the whole utterance)."""
    au = _au()
    for s in sents:
        ws = _toks(s)
        pw = _plain(ws)
        if not pw:
            continue
        if pw in (["not"], ["nope"], ["not", "really"]):
            return "a trailing denial"
        tail = re.search(r"\S\s*(?:—|–|--|\s-\s|,|;|…|\.\.\.)\s*((?:no|nay)\s*(?:[,.!?—–]|$)|nope\b)([^—–;…]*)$", s.strip(), re.IGNORECASE)
        if tail and len(_plain(_toks(tail.group(2)))) <= 3:   # "no" as an interjection standing alone, not "no strings"
            return "a trailing retraction"                # "I give Tasa 4 copper—no, wait.", "..., no, 5.": taken back at once
        if s.rstrip().endswith("?") and pw[:1] == ["me"] and len(pw) <= 2:
            return "a topic question about the speaker"
        if s.rstrip().endswith("?") and set(pw) & (au["quantifiers"] | {"everyone", "everybody", "anyone", "anybody", "nobody"}):
            return "a question about everyone"
        if s.rstrip().endswith("?") and any(pw[k:k + 2] in (["do", "i"], ["does", "one"]) for k in range(len(pw))) \
                and not (everyday(s) is not None and everyday(s).verb == "inventory"):   # "what do I have?": the PC's own pack
            return "a question about what the speaker does"   # "What do I do? I gut fish.": what the PC does in general
        if pw[:2] in (["i", "am"],) and pw[2:3] in (["a"], ["an"]) and len(pw) <= 6:
            return "an identity told"                     # "I'm a cooper. I hoop barrels.": who the PC is, not a deed now
        at_once = {w for k, w in enumerate(pw) if w == "once" and pw[k - 1:k] == ["at"]}          # "at once" is promptness, not another time
        if "today" in pw and not (set(pw) & {"will", "shall", "gonna", "going", "want", "wanna", "would", "might", "may", "should", "hope", "wish", "ll", "d", "if", "when", "unless", "tomorrow", "tonight", "later", "soon"}):
            at_once = at_once | {"today"}                  # "I give him 3 copper today": a present-tense deed with the day named, not another time
        if (set(pw) - at_once) & au["time_adverbs"]:
            return f"a time other than now ({sorted((set(pw) - at_once) & au['time_adverbs'])[0]})"
        for k, w in enumerate(pw):
            nxt = pw[k + 1:k + 4]
            if w in au["habitual"] or w in ("whenever", "wherever"):
                return f"habitual or non-present time ({w})"
            if (w in au["frequency"] or w == "times") and nxt[:1] and (nxt[0] in ("a", "an", "per", "every", "each", "out") or nxt[0] in au["time_all"]):
                return f"frequency ({w} {nxt[0]} ...)"
            if w in au["time_lead"] and any(x in au["time_all"] for x in nxt):
                return f"habitual or non-present time ({w} ...)"
            if w in au["temporal_preps"] and nxt and (any(x in au["time_all"] for x in nxt) or nxt[0] in ("every", "each", "most")
                                                       or (nxt[0] not in _DETS and nxt[0] not in _NOMINATIVE | {"you", "it"} and nxt[1:2] in ([], [","]))):
                return f"a time other than now ({w} ...)"
            if w in ("at", "in", "on", "by", "of") and not (w == "of" and pw[k - 1:k] == ["rest"]) and any(x in au["time_all"] for x in nxt[:3]) and \
                    all(x in _DETS or x in ("first", "early", "late", "every", "single") for x in nxt[:next(j for j, x in enumerate(nxt) if x in au["time_all"])]):
                j_ = k + 1 + next(j for j, x in enumerate(nxt) if x in au["time_all"])
                after_ = pw[j_ + 1:j_ + 2]
                if not (after_ and re.fullmatch(r"[a-z]{3,}", after_[0]) and after_[0] not in au["time_all"]
                        and after_[0] not in ("and", "then", "when", "while", "before", "after", "until", "till", "or", "but", "so", "with", "for", "to")):
                    return f"a time other than now ({w} ...)"   # "at the night watchman": a time word naming a person or thing is no time
            if w in au["time_all"] and w.endswith("s") and w not in ("times", "chances", "hours", "minutes"):
                return f"habitual ({w})"
            if w in au["aspect_past"] and not (w == "once" and pw[k - 1:k] == ["at"]):
                return f"past aspect ({w})"
            if w in au["habit_nouns"] and not (k == 1 and pw[0] == "i" and w in ("practice", "practise")):
                return f"habit or occupation ({w})"     # "I practice my sword" is the verb, a drill now; "in practice", "my practice" are not
            if w == "for" and nxt and (nxt[0] in au["occupation_for"] or (nxt[0] in _DETS and nxt[1:2] and nxt[1] in au["occupation_for"])):
                return "occupation (for ...)"
            if w in ("like", "as") and not (w == "as" and (pw[k - 1:k] == ["well"] or re.search(r"\d|copper|silver|gold|coin", " ".join(pw[:k])))) and nxt and (nxt[0] in au["people"] or nxt[0] in au["quantifiers"]
                                                or (nxt[0] in ("my", "our", "his", "her") and nxt[1:2] and nxt[1] in au["people"])):
                return "a generic comparison"
        for p in au["stance_phrases"]:
            if any(pw[k:k + len(p)] == p for k in range(len(pw))):
                return "a stance marker (" + " ".join(p) + ")"
        for k, w in enumerate(ws):
            if w in au["stance_words"] and (k == 0 or ws[k - 1] == "," or ws[k + 1:k + 2] == [","] or (k == 1 and ws[0] in ("oh", "ah", "well", "yes", "yeah"))):
                return f"a stance marker ({w})"
        if ws[:1] and ws[0] in au["discourse_heads"] and ws[1:2] == [","]:
            return f"a discourse marker ({ws[0]})"
    return ""


def _scenario(sents: list[str]) -> bool:
    """Another clause in the line narrates what people in general, or a group, do ("... and everyone claps", "and pigs
    fly", "the guards just watch, do they?"): the line tells a scenario; it does not request the PC's deed."""
    from . import social as SOC
    au = _au()
    group = au["people"] | au["quantifiers"] | {"everyone", "everybody", "nobody", "anyone"}
    for s in sents:
        for c in SOC.clauses(contractions(s)):
            subj = [w for w in c.subj if w not in _DETS]
            if subj and subj[-1] in group and c.subj != ["i"] and c.verb and subj[0] not in ("whatever", "whichever", "whoever"):       # a clause with a verb of its own ("and some more" is a noun phrase; "whatever remains" a free relative)
                return True
            if not c.subj and c.link in ("and", "but", "so") and c.verb.endswith("s") and len(c.verb) > 3 and c.verb not in au["people"] \
                    and c.rest[:1] and c.rest[0].isalpha() and c.rest[0] not in _DETS and not c.rest[0].endswith("s"):
                return True                               # "and pigs fly": a bare plural subject
    return False


def _np_class(np: list[str], scope) -> str:
    """What a noun phrase refers to, for grounding: here (someone or something present), own (the PC's own things or
    outer body), can (a concrete thing that can be in the scene), listener, anaphor, generic (a bare class, a
    quantified set), absent (a person or place not here), abstract (an abstraction or inner faculty), adverb, empty."""
    au = _au()
    raw = [w for w in np if w not in ",.;:!?"]
    k = max((i for i, w in enumerate(raw[:-1]) if len(w) > 2 and w.endswith(("'s", "s'"))), default=-1)
    if k >= 0 and "of" not in raw[k + 1:]:              # "Mira's hair", "my sister's cloak": the thing is the possessor's, as "the hair
        owner = _np_class(raw[:k] + [raw[k][:-2] if raw[k].endswith("'s") else raw[k][:-1]], scope)   # of Mira" is: the possessor
        if owner in ("here", "can"):                    # grounds it, and the possessed word is read as "their <word>" (a body part
            return _np_class(["their"] + raw[k + 1:], scope)   # or a thing of someone here; an abstraction stays abstract)
        if owner == "own":                                # "my horse's mane": a thing of the PC's own, never the PC's own body
            return "abstract" if _np_class(["their"] + raw[k + 1:], scope) == "abstract" else "can"
        if owner in ("listener", "anaphor", "absent", "abstract", "away", "quantified", "generic"):
            return owner                                  # "your friend's", "its", "my brother's (not here)", "everyone's"
    np = [w.removesuffix("'s") for w in np if w not in ",.;:!?"]
    if "of" in np[1:]:                                   # "the lid of the chest": the head is the first noun; an abstract or
        k = np.index("of")                                # absent "of" phrase makes the whole figurative ("my hands of the affair")
        tail = _np_class(np[k + 1:], scope)
        if tail in ("abstract", "absent") or (tail == "generic" and any(w in au["quantifiers"] for w in np[k + 1:])):
            return tail                                   # a measure of a bare mass is fine: "a scrap of paper", "a cup of ale"
        if tail == "own" and np[k - 1] in au["body"]:
            return "own"                                  # "the back of my neck"
        if tail == "can" and np[k - 1] in au["body"]:
            return "can"                                  # "a leg of the stool": a part of a thing, not a figure of speech
        np = np[:k]
    while np and (np[-1].endswith("ly") and len(np[-1]) > 4 or np[-1] in ("again", "too", "now", "first", "aside", "back", "away", "up",
                                                                           "down", "out", "off", "over", "open", "shut", "tight", "tighter")):
        np = np[:-1]
    if not np:
        return "empty"
    if len(np) == 1 and np[0] in au["adverb_nps"]:
        return "adverb"
    det = np[0] if np[0] in _DETS else ""
    head = np[-1]
    if head in ("myself", "me", "ourselves", "us"):
        return "own"
    if head in ("you", "yourself", "ye", "thee") or det in ("your", "thy", "thine") or "your" in np:
        return "listener"
    if len(np) == 1 and head == "them" and scope is not None and (getattr(scope, "focus", None) or {}).get("them") in {
            p.get("id") for p in (getattr(scope, "present", None) or []) if isinstance(p, dict)}:
        return "here"                                     # "pickpocket them" just after speaking with someone here: that person (what, 2026-12-03)
    if len(np) == 1 and head in au["pronoun_anaphors"]:
        return "anaphor"
    if len(np) == 1 and head in ("him", "her"):
        return "here" if scope is not None and getattr(scope, "present", None) else "absent"
    if any(w in au["quantifiers"] for w in np):
        return "quantified"                               # "everything", "all my eggs", "most things": a set, not a thing here
    phrase = " ".join(np)
    if scope is not None and getattr(scope, "present", None) and resolve(phrase, scope.present):
        named = resolve(phrase, scope.present)
        if any(head in _names(e) or phrase in _names(e) or _strip_article(phrase) in _names(e) for e in named):
            return "here"
    if head in au["people"]:
        return "absent"
    if scope is not None and getattr(scope, "people", None) and any(
            head in ({_norm(e.get("role") or ""), _norm(e.get("kind") or "")} if det else _names(e)) for e in scope.people):
        return "absent"                                   # a person the world knows, who is not here ("the reeve", "Fennick")
    here = (getattr(scope, "here", None) or {}) if scope is not None else {}
    here_words = set(_norm(" ".join(str(here.get(k, "")) for k in ("name", "kind", "role"))).split())
    if head in au["landscape"]:
        from .place import PLC
        return "here" if head in here_words else ("can" if here.get("kind") in PLC["open_air_kinds"] else "away")
    if scope is not None and getattr(scope, "places", None) and det != "my":
        hit = resolve(phrase, scope.places)
        if hit and all(h.get("id") != here.get("id") for h in hit) and any(head in _names(h) for h in hit):
            return "away"
    if head in au["inner"] or head in au["abstract"] or any(head.endswith(x) and len(head) > len(x) + 3 for x in au["abstract_suffixes"]):
        return "abstract"
    if head in au["body"]:
        if det in ("my", "our", "both", "mine"):
            return "own"
        if det in ("his", "her", "their", "its"):
            return "can" if scope is not None and getattr(scope, "present", None) else "absent"
        if det in ("a", "an") or len(np) == 2:
            return "abstract"                             # "an ear", "a blind eye", "the chin": one's own body is "my"
        return "can"                                      # "the table leg": a body word that names part of a thing
    if det == "":
        inv = (getattr(scope, "inventory", None) or {}) if scope is not None else {}
        if head in inv or GOODS_WORDS.get(head) in inv:
            return "here"
        if head.endswith("s") and not head.endswith("ss") and len(head) > 3 or head in ("men", "women", "children", "teeth", "feet", "geese", "mice", "sheep", "folk", "cattle"):
            return "generic"                              # a bare plural names a kind, not a thing here ("I tan hides")
        return "mass"                                     # a bare mass noun: a trade told ("I brew mead") or a deed ("I bake bread")
    if det in ("my", "our", "mine"):
        return "own"
    if det in ("his", "her", "its", "their"):
        return "can" if scope is not None and getattr(scope, "present", None) else "absent"
    return "can"


def _phrases(rest: list[str]) -> list[tuple[str, list[str]]]:
    """The verb's complements as (preposition or '', noun phrase words): 'the stool under the latch' ->
    [('', the stool), ('under', the latch)]. 'of' stays inside its noun phrase ("the lid of the pot")."""
    au = _au()
    out: list[tuple[str, list[str]]] = []
    prep, cur = "", []
    for k, w in enumerate(rest):
        if w in ",.;:!?" or w in _CONJ or (w == "as" and rest[k + 1:k + 2] and rest[k + 1] in _NOMINATIVE):
            break                                         # "... as we cross the street": a clause of its own, no complement
        if w in au["preps"] and w != "of":
            out.append((prep, cur))
            prep, cur = w, []
            continue
        cur.append(w)
    out.append((prep, cur))
    return [(p, np) for p, np in out if p or np]


def _ground(verb: str, rest: list[str], scope) -> tuple[str, str]:
    """(ok | medium | bad, why) for a deed clause's complements: its object and place phrases must be grounded in this
    scene. A bare noun object is grounded by a place phrase that is ("slosh water over the step")."""
    au = _au()
    ph = _phrases(rest)
    obj = ph[0][1] if ph and ph[0][0] == "" else []
    if not obj and ph and ph[0][0] in au["particles"] and ph[0][1] and _np_class(ph[0][1], scope) in ("mass", "generic", "abstract", "absent"):
        obj, ph = ph[0][1], [("", ph[0][1])] + ph[1:]     # a particle verb: "set up camp", "keep up appearances"
    if len(obj) > 1 and obj[0] in ("myself", "me", "him", "her", "them", "us", "it"):
        obj = obj[1:]                                     # "I pour myself a cup of water": the thing poured is the object
    pps = ph[1:] if ph and ph[0][0] == "" else ph
    oc = _np_class(obj, scope) if obj else "empty"
    classes = [(p, _np_class(np, scope), np) for p, np in pps]
    located = any(p in au["locative_preps"] and c in ("here", "own", "can") for p, c, _np in classes)
    if oc == "mass" and located:
        oc = "can"                                        # "I slosh water over the step": a mass here, where it is put
    if oc == "abstract" and obj[-1] in au["body"] and any(p in ("off", "from") and c == "can" for p, c, _np in classes):
        oc = "can"                                        # "a leg off the table": a part of a thing here, not a figure of speech
    directed = (oc in ("empty", "adverb") and (bool(obj) and obj[0] in au["particles"]
                                                 or any(p in au["particles"] and c in ("empty", "adverb") for p, c, _np in classes)))
    grounded = oc in ("here", "own", "can")
    away = ""
    for p, c, np in classes:
        if c == "absent" and (p not in ("to", "for", "toward", "towards") or not grounded):
            return "bad", f"someone not here ({p} {' '.join(np)})"   # a letter written to someone away is fine
        if c == "away":
            if not grounded and oc not in ("away", "mass"):
                return "bad", f"somewhere not here ({p} {' '.join(np)})"   # "I carve spoons on the north road": a trade told
            away = away or f"somewhere not here ({p} {' '.join(np)})"
        if p == "for" and (c == "quantified" or c == "generic" and np and np[-1] in au["people"]):
            return "bad", f"a generic beneficiary (for {' '.join(np)})"
        if p in au["locative_preps"] and c in ("generic", "abstract", "quantified") and oc in ("empty", "adverb", "generic", "abstract", "mass"):
            return "bad", f"no place in this scene ({p} {' '.join(np)})"
        if p == "like" and np[:1] and np[0] in ("a", "an") and oc in ("empty", "adverb"):
            return "bad", f"a characterising simile (like {' '.join(np)})"
    if oc == "generic" and not located:
        return "bad", f"a generic object ({' '.join(obj)})"
    if oc in ("absent", "abstract", "quantified"):
        return "bad", f"an object not in this scene ({' '.join(obj)})"
    if oc == "away" or away:
        return "medium", away or f"a place not here ({' '.join(obj)})"   # a deed aimed elsewhere: maybe told, maybe tried
    if oc == "mass" and verb in ("practice", "practise", "drill", "rehearse") and len(obj) == 1:
        return "ok", f"a skill drilled now ({obj[0]})"   # "I practice archery": the drill itself, the one thing it can mean
    if oc == "mass":
        return "medium", f"a bare mass object, as a trade is told ({' '.join(obj)})"
    if oc in ("listener",):
        return "medium", "aimed at the listener"
    if oc == "anaphor":
        return "medium", f"an object only a pronoun names ({' '.join(obj)})"
    if oc in ("empty", "adverb") and not located and not directed:
        return "medium", "no object or place (the PC's own body)"
    if oc == "own" and any(w in au["body"] for w in obj) and not classes and not directed:
        return "medium", "only the PC's own body, nothing in the scene (a gesture, or a figure of speech)"
    return "ok", f"grounded ({oc})"


def _imperative(ws: list[str]) -> bool:
    """A bare imperative with no subject and no addressee ("Tighten my belt.", "Pick the lock."): read as the player's own
    command, the engine's convention for verb-first lines. Any word aimed at a listener (you, me, please, a vocative)
    makes it words to them."""
    from .prose import IRREGULAR
    au = _au()
    pw = _plain(ws)
    if len(pw) < 2 or pw[0] in _CLOSED_HEAD or pw[0] in au["preps"] or pw[0] in ("ur", "u", "yer", "yur", "youre", "im", "ya", "yo") \
            or pw[0].endswith("ly") or pw[0] in _DETS or pw[0].endswith("ing") or pw[0].endswith("ed") \
            or (pw[0] in IRREGULAR and IRREGULAR[pw[0]] != pw[0]):
        return False
    if set(pw) & au["addressee"] or "," in ws:
        return False
    return pw[1] in _DETS or pw[1] in au["particles"] or pw[1] in au["preps"] or pw[1] in ("myself", "it", "them")


def _report_sentence(s: str) -> bool:
    """Someone else's words or leave, narrated: a subject other than the speaker with a verb of saying or permitting
    ("She said I could.", "Fennick gave me leave to ...")."""
    from . import social as SOC
    au = _au()
    for c in SOC.clauses(contractions(s)):
        if c.subj and c.subj not in (["i"], ["we"], ["you"]) and (SOC._lem(c.verb) & au["reporting"] or c.verb in au["reporting"]):
            return True
        if not c.subj and c.verb and c.verb[:1].isalpha() and c.rest[:1] and c.rest[0] in au["reporting"]:
            return True                                   # "Fennick said ...": a name the clause reader takes for the verb
    return False


PERCEIVE = {"feel", "look", "peer", "peek", "listen", "sniff", "smell", "watch", "glance", "stare", "squint", "grope", "fumble"}


def _social_partner(v: str, rest: list[str], scope) -> bool:
    """AG3 x AG1: the clause's verb heads a referee family that is done to or with someone (rules/referee.json families
    with needs_target: persuade, steal, work, fight), and that someone is here, as its object or its "with" partner. The
    act is then grounded by the person; its other complements are what it is about ("over the price", "for a favour"),
    not a place. A partner who is not here ("I plead with my brother"), the listener ("I beg you") or no one leaves the
    line to the ordinary grounding rules."""
    from . import referee as RF
    said = " ".join([v] + list(rest))
    if not any(f.get("needs_target") and (m := rx.search(said)) and m.start() == 0 for f, rx in RF.FAMILIES):
        return False
    ph = _phrases(list(rest))
    nps = ([ph[0][1]] if ph and ph[0][0] == "" else []) + [np for p, np in ph if p == "with"]
    return any(np and _np_class(np, scope) == "here" for np in nps)


def _search_here(v: str, rest: list[str], scope) -> bool:
    """AG3 x AG1: the clause's verb heads the referee's search family ("look for", "check under", "rummage", "dig") and
    one of its place complements is here ("under the eaves", "under the benches"). What a search seeks is by nature
    unknown, so a quantified object ("for anything dropped") is the thing sought, not a set outside the scene. A search
    of nowhere here ("I look for meaning in the stars") keeps the ordinary grounding rules."""
    from . import referee as RF
    said = " ".join([v] + list(rest))
    if not any(f["name"] == "search" and (m := rx.search(said)) and m.start() == 0 for f, rx in RF.FAMILIES):
        return False
    au = _au()
    ph = _phrases(list(rest))
    sought = [np for p, np in ph if p == "for" and np]   # only an unknown thing ("anything", "something"): an abstraction
    if not sought or any(_np_class(np, scope) != "quantified" for np in sought):   # sought ("meaning", "comfort") is figurative
        return False
    return any(p in au["locative_preps"] and np and _np_class(np, scope) in ("here", "own", "can") for p, np in ph)


def _clause_level(c, form: ActionForm, scope) -> tuple[str, str]:
    """(high | medium | bad, why) for one first-person clause: the grounding of its complements, read with its form."""
    from . import social as SOC
    v, rest = c.verb, list(c.rest)
    while v and rest and (v in ("just", "quickly", "slowly", "then", "also") or (v.endswith("ly") and len(v) > 4)):
        v, rest = rest[0], rest[1:]
    if SOC._lem(v) & {"keep", "maintain"}:
        return "bad", "a state kept, not a deed (keep)"
    if not c.neg and _social_partner(v, rest, scope):
        return "high", "a social act with someone here (a referee family done to or with them)"
    if not c.neg and _search_here(v, rest, scope):
        return "high", "a search of a place here (what is sought is unknown: 'anything', 'something')"
    g, gwhy = _ground(v, rest, scope)
    if g == "bad":
        return "bad", gwhy
    if c.mods & {"am", "is", "are"} and v.endswith("ing") and g == "medium" and not rest:
        return "bad", "a state described (a progressive with nothing acted on)"
    if g == "medium" and not c.neg and not c.mods and _craft_head(v, rest):
        return "high", "a thing made: what it is made from decides (recipes), not whether it is here yet"   # "I bake bread"
    if g == "medium" or (form.level == "medium" and form.why not in ("progressive", "no object", "generic plural")):
        return "medium", gwhy if g == "medium" else form.why
    return "high", gwhy


def _craft_head(v: str, rest: list[str]) -> bool:
    """The clause's verb heads the craft family ("bake bread", "cook a stew", "make a torch"): its object is the product."""
    from .referee import FAMILIES
    rx = next((r for f, r in FAMILIES if f["name"] == "craft"), None)
    return bool(rx and rx.match(" ".join([v] + rest)))


def _deed_level(core: str, ws: list[str], kind: str, scope) -> tuple[str, str, bool]:
    """(high | medium | bad | '', why, imperative) for one sentence: its action form and the grounding of its complements."""
    from . import social as SOC
    form = action_form(core)
    if form:
        joined = re.sub(r"(?i)\b(?:and\s+)?then\s+(?=i\b)", "and ", contractions(core))   # "... and then I sit up": its own clause
        cls = [x for x in SOC.clauses(joined) if x.subj in (["i"], ["we"])]
        if not cls:
            return "", form.why, False
        level, why = _clause_level(cls[0], form, scope)
        if level == "medium":                             # "I rub my eyes and then I wipe down the counter": an unsure clause
            for x in cls[1:]:                             # beside a grounded deed is part of a narration of deeds
                if x.link in ("and", "") and not x.mods - {"then", "also", "just"} and not x.neg and _clause_level(x, form, scope)[0] == "high":
                    return "high", "an unsure clause beside a grounded deed: " + why, False
        return level, why, False
    if form.why == "stative" and kind != "quote":
        c = next((x for x in SOC.clauses(contractions(core)) if x.subj == ["i"] and not x.mods and not x.neg), None)
        au = _au()
        if c is not None and SOC._lem(c.verb) & PERCEIVE and c.rest[:1] and c.rest[0] in au["locative_preps"] - {"to", "at", "like"}:
            g, gwhy = _ground(c.verb, list(c.rest), scope)   # "I feel along the mantel", "I peer under the stairs": a search
            if g == "ok":
                return "high", "perception along a path: " + gwhy, False
        if c is not None and _search_here(c.verb, list(c.rest), scope):      # "I look for anything hidden under the eaves"
            return "high", "a search of a place here (a perception verb at the head of the search family)", False
        if c is not None and _social_partner(c.verb, list(c.rest), scope):   # "I plead with the stallholder for a favour": a
            return "high", "a persuasion with someone here (a referee family), not a speech report", False   # speech verb as an attempt
    if kind == "sent" and _imperative(ws) and not dialogue_act(core) and not request_frame(core):
        pw = _plain(ws)
        g, gwhy = _ground(pw[0], pw[1:], scope)
        if g == "ok" and gwhy != "grounded (own)" and scope is not None and getattr(scope, "present", None):
            # "Pick up the table." with someone here: an order to them, or the player's own
            return "medium", "an imperative that could be an order to someone here", True   # command: asked, never done silently
        return {"ok": "high", "bad": "bad"}.get(g, ""), gwhy, g == "ok"   # "Tighten my belt." is the PC's own; "Imagine that." words
    return "", form.why if form.why not in ("no first-person subject", "no verb") else "", False


def _tone_tail(s: str) -> str:
    """The sentence without the laughter that closes it ("I hug Mira lol", "I high-five Mira haha"): laughter
    (rules/interpret.json speech_act.laughter) is how the line is said, never a word of the deed's object. Only at the very
    end, and only when a sentence of at least two words is left."""
    from .contracts import IR
    lt = set(IR["speech_act"]["laughter"])
    t = s.rstrip()
    while True:
        m = re.search(r"[\s,;:]+([A-Za-z]+)[\s.!?]*$", t)
        if not m or m.group(1).lower() not in lt or len(t[:m.start()].split()) < 2:
            return t
        t = t[:m.start()].rstrip()


def deed_evidence(text: str, scope=None) -> DeedEvidence:
    """The positive evidence for executing the line (AG-1). See the block comment above."""
    au = _au()
    units = _units(text)
    sents = [t for k, t, _o in units if k in ("sent", "star")]
    if not sents:
        return DeedEvidence(why="only quoted words")
    deeds, evid, levels, dropped, claimed, imperative, why, unsure = [], [], [], [], False, False, "", []
    for kind, s, orig in units:
        if kind == "quote":
            continue
        core = _tone_tail(re.sub(r"(?<=[A-Za-z])-(?=[A-Za-z])", "", _strip_lead(s)))
        ws = _toks(core)
        pw = _plain(ws)
        if kind == "sent" and pw[:1] != ["i"] and _report_sentence(core):
            dropped.append(s)                             # someone else's words or leave, narrated: never the PC's deed or words
            claimed = claimed or not re.search(r"\b(?:no|not|never|wait|stop|don't|dont|won't|wont|refuses?|declines?|forbids?|objects?)\b|n't\b", s, re.I)   # a refusal is no leave claimed
            continue
        if kind == "star" and re.search(GESTURE_RE, _norm(core)):
            continue                                      # "*grins*": how the words are said, not a deed
        level, gwhy, imp = _deed_level(core, ws, kind, scope)
        if kind == "star" and level == "medium":
            level = "high"                                # asterisks are the player's own mark of a deed: no need to ask
        if level in ("high", "medium"):
            deeds.append(core)
            evid.append(_strip_lead(s) if kind == "sent" else orig)
            levels.append(level)
            if level == "medium":
                unsure.append(gwhy)
            imperative = imperative or imp
        elif level == "bad":
            why = why or gwhy
            dropped.append(s)
        else:
            if len(pw) > 3:
                dropped.append(s)
            why = why or gwhy
    frame = _frames(sents) or next((f"an exchange proposal: {x}" for x in (exchange(_strip_lead(t), scope) for t in sents) if x), "")
    if not deeds:
        return DeedEvidence("words" if (why or frame) else "none", 0.0, "", why or frame, claimed, dropped, False, frame)
    if frame:
        return DeedEvidence("words", 0.0, "", frame, claimed, dropped, imperative, frame)
    if _scenario(sents):
        return DeedEvidence("words", 0.0, "", "a scenario narrating what others do", claimed, dropped, imperative, "scenario")
    span = " ".join(d.rstrip(" ,") if d.rstrip()[-1:] in ".!?" else d.rstrip(" ,") + "." for d in deeds)
    sure = "high" in levels                               # one grounded deed sentence makes the line a narration of deeds: a
    ev = DeedEvidence("deed" if sure else "ask", au["conf"]["deed" if sure else "ask"], span,   # gesture beside it is part of it
                      "a first-person deed, grounded here" if sure else "an action form whose grounding is unsure",
                      claimed, dropped, imperative)
    ev.unsure = unsure
    ev.evidence = evid[0]                                 # the player's own words, as typed (validate finds them in the line)
    return ev


_WH =r"(?:about|for|if|whether|how|what|where|who|when|why)"
_TGT = r"(?:(?:the\s+)?[\w']+(?:\s+[\w']+)??\s+)?"
_GREETINGS = r"(?:hello|hi|hey|greetings|good (?:morning|afternoon|evening|day|night)|well met)"


def strip_frame(text: str) -> str:
    """The words a player means from a command-framed line ("greet the innkeeper" -> "hello", "ask the innkeeper about
    rumours" -> "what do you know about rumours?"), so speech is classified on content and not on the command verb.
    Used for classification and history only; nothing here is shown as the player's speech."""
    s = re.sub(r"\s+", " ", QUOTE_RE.sub(" ", text).strip()).lower().rstrip(".!")
    s = re.sub(r"[:;,]", " ", s)
    s = re.sub(r"\s+", " ", re.sub(r"^i\s+", "", s)).strip()
    if re.match(r"(?:greet|hail|salute)\b", s):
        return "hello"
    if re.match(r"thank\b", s):
        return "thank you"
    if re.match(r"(?:insult|mock|taunt|tease|berate|scold|jeer\s+at|curse\s+at|swear\s+at)\b", s):
        return "you are a fool"                          # what the described words mean, for classification only
    m = re.match(r"warn\s+(?:(?:the\s+)?[\w']+(?:\s+[\w']+)??\s+)?(?:to\s+(.+)|not\s+to\s+(.+))$", s)
    if m:
        return m.group(1) or f"do not {m.group(2)}"       # "warn the guard to back off": the warning itself
    if re.match(r"warn\b", s) and not re.search(r"\b(?:that|about|of)\b", s):
        return "be careful"
    if re.match(r"apologi[sz]e\b", s):
        return "i am sorry"
    if re.match(r"bid\b.*\b(?:farewell|goodbye|good night)\b", s) or re.match(r"say\s+(?:goodbye|farewell)\b", s):
        return "goodbye"
    m = re.match(rf"say\s+(?:to\s+\S+\s+)?({_GREETINGS}|thanks|thank you|sorry)\b", s)
    if m:
        return m.group(1)
    m = re.match(rf"ask\s+{_TGT}({_WH})\b\s*(.*)$", s)
    if m:
        kw, rest = m.groups()
        rest = rest.strip()
        if kw == "about":
            return f"what do you know about {rest}?" if rest else "what do you know?"
        if kw == "for":
            return f"can i have {rest}?" if rest else "can you help me?"
        if kw in ("if", "whether"):
            return f"{rest}?"
        return f"{kw} {rest}?"
    m = re.match(rf"ask\s+{_TGT}to\s+((?:teach|train|show|help|lend|sell|keep)\b.*)$", s)
    if m:                                                 # "ask the smith to teach me smithing": the request itself (2026-11)
        return f"will you {m.group(1)}?"
    m = re.match(r"(?:offer\s+to\s+sell|sell)\s+(?:my|the|a|an|this)\s+([a-z]+)(?:\s+to\s+.+)?$", s)
    if m:                                                 # "offer to sell my torch to the stallholder" (2026-11)
        return f"will you buy my {m.group(1)}?"
    m = re.match(r"(?:tell|warn)\s+(?:(?:the\s+)?[\w']+(?:\s+[\w']+)??\s+)?(?:that\s+)?((?:my|i|we|your|you|there|it|the)\b.*)$", s)
    if m:
        return m.group(1)
    return re.sub(r"^(?:say|ask|tell|speak|talk|chat)\s+", "", s) or s


def dialogue_act(text: str) -> str | None:
    """The dialogue act of an unquoted, verbless line ("hello", "how are you?", "thanks"), or None when it is not speech."""
    from . import speech as SP
    t = text.strip()
    if not t or re.search(r"\b(?:do|can|could|may|should|will|would|shall)\s+i\b", t, re.I):
        return None                                      # a question about the player's own action is an attempt
    act = SP.classify(t)
    if act not in ("greet", "farewell", "thanks", "apology", "ask_name", "ask_memory", "ask_where", "ask_price", "question") \
            and re.match(SP.SR["interjection"]["re"], t, re.I):
        return "statement"                               # "aye", "hm": words said aloud, never "You aye." (RV5-08)
    return act if act in ("greet", "farewell", "thanks", "apology", "ask_name", "ask_memory", "ask_where", "ask_price", "question") else None


# A request is a modal or hedged second-person frame ("could you...", "I don't suppose you...", "you wouldn't have...") or
# a wish ("I'd love a...", "I could do with...") aimed at whoever is listening. It asks; it never does (R6 player agency).
_REQ_YOU = (r"\b(?:could|would|can|will|might|may|should)(?:n't|\s+not)?\s+(?:you|ye|y'all)\b|"
            r"\b(?:you|ye)\s+(?:could|couldn't|would|wouldn't|might|can|can't|wouldn't\s+happen\s+to)\b|"
            r"\bdo(?:n't|\s+not)?\s+you\s+(?:have|happen|know|sell|serve|mind|suppose|think\s+you)\b|"
            r"\b(?:don't|do\s+not)\s+suppose\b|\bany\s+chance\b|\bwould\s+it\s+be\s+possible\b|\bif\s+you\s+(?:could|would|can|please)\b|"
            r"\b(?:can|could|may)\s+i\s+(?:have|get|trouble|borrow|bother|impose)\b|\bwould\s+you\s+mind\b")
_REQ_WISH = (r"^(?:(?:well|so|um|er|oh|ah|hm+|actually|and|but)[,\s]+)*(?:i\s*)?(?:'d|’d|would|will|wouldn't|do|did)?\s*"
             r"(?:love|like|appreciate|want|need|wish|hope|fancy|crave|could\s+do\s+with|could\s+use|could\s+murder|would\s+kill\s+for)\b|"
             r"^(?:i\s+)?(?:wouldn't\s+mind|'d\s+kill\s+for|'d\s+give\s+a\s+lot\s+for)\b|"
             r"^(?:i'm|im|i\s+am)\s+(?:after|looking\s+for|in\s+need\s+of)\b")


def request_frame(text: str) -> bool:
    """True when an unquoted line is an indirect request or wish, not a command: the player's words, nothing done."""
    t = re.sub(r"\s+", " ", text.lower().replace("’", "'")).strip(" .!?")
    if re.search(_REQ_YOU, t):
        return True
    m = re.match(_REQ_WISH, t)
    if not m:
        return False
    rest = t[m.end():].strip()
    if re.match(r"to\s+(?:i\s+)?", rest):                   # "I'd like to go/wait/look...": an action wish is not a request
        return not any(re.search(rx, rest[3:]) for v, rx in VERBS if v != "gesture" and v != "talk")
    return True


def _addressed(text: str, scope: Scope) -> list[dict]:
    seen: dict[str, dict] = {}
    for word in _norm(text).split():
        if word in ARTICLES or len(word) < 3:
            continue
        for e in resolve(word, scope.present):
            seen[e["id"]] = e
    return list(seen.values())


VOCATIVE_LEAD_RE = re.compile(r"^\W*([A-Za-z][\w'-]*(?:\s+[A-Za-z][\w'-]*){0,2})\s*[,!]\s*\S")
VOCATIVE_TAIL_RE = re.compile(r",\s*([A-Za-z][\w'-]*(?:\s+[A-Za-z][\w'-]*){0,2})\s*[.?!]*\W*$")


def vocative(speech: str, present: list[dict]) -> list[dict]:
    """The one person here a leading ("Mae, who ...", "Mae! ...") or trailing ("..., Mae?") vocative in the spoken words names, by
    name, short name or role (the whole phrase), whether or not the PC has learned the name; [] when none or more than
    one fits."""
    words = re.sub(r"^\W*(?:oh|hey|ah|well|look|listen|so|now|yes|no|aye|please)\b\s*,?\s*", "", speech.strip(), flags=re.I)
    for rx in (VOCATIVE_LEAD_RE, VOCATIVE_TAIL_RE):
        m = rx.search(words)
        if m:
            said = _strip_article(_norm(m.group(1)))
            hits = [c for c in present if said and said in _names(c)]   # the whole phrase is their name: a vocative
            if len(hits) == 1:                                           # ("I saw Taet, the beggar" names, not calls, Taet)
                return hits
    return []


_PICK_RE = re.compile(r"^(?:i\s+)?(?:just\s+)?(?:pick\s+up|pick\s+(?:it|them|the\s+\w+)\s+up|take|grab|collect|get|lift|gather)\b")


def ground(scope) -> dict:
    """What lies loose here: goods set down at this place (its own inventory) and the PC's own things put down here."""
    here = getattr(scope, "here", None) or {}
    out = {k: n for k, n in (here.get("inventory") or {}).items() if n}
    for e in getattr(scope, "loose", None) or []:
        out[e["id"]] = 1
    return out


def _pick_up(bare: str, scope) -> "Intent | None":
    """"pick up the bread", "grab my rope": what lies here is taken up, when the line names no one (taking from a person
    is never this) and the goods named are on the ground (2026-12-02)."""
    if not _PICK_RE.match(bare) or re.search(r"\bfrom\b|'s\b", bare):
        return None
    lying = ground(scope)
    if not lying:
        return None
    if any(len(resolve(w, scope.present, {})) for w in re.findall(r"[a-z]{3,}", bare) if w not in GOODS_WORDS):
        return None
    item, n = goods(bare)
    if item in lying:
        return Intent("pickup", bare, itype=item, qty=min(n, lying[item]))
    for e in getattr(scope, "loose", None) or []:          # a thing of the PC's own by any word of its name ("the photograph")
        if any(w in bare.split() for w in re.findall(r"[a-z]{4,}", (e.get("name") or "").lower())):
            return Intent("pickup", bare, itype=e["id"], qty=1)
    return None


def parse(text: str, scope: Scope) -> Intent | Clarify:
    raw = strip_ooc(text.strip()) or text.strip()      # an out-of-character aside is never the PC's words or deed (W1-IN)
    speech = " ".join(QUOTE_RE.findall(raw)) or None
    bare = _norm(QUOTE_RE.sub(" ", raw))
    if speech and not bare.strip():
        bare = "say"
    if not speech:
        day = everyday(raw)
        if day is not None:
            return day
        up = _pick_up(bare, scope)
        if up is not None:
            return up
    other = None if speech or re.search(r"[.!?;]\s+\S", raw.strip()) else _npc_deed(bare, scope)   # one sentence: a scene set
                                                          # before the PC's own deed ("The innkeeper stands there. I take my knife.") is not it
    if other is not None:                                 # P0-2 (actor): "Ald pours me an ale", "the widow walks to the market":
        return Clarify(f"That is for {other} to do, not you: say what you do or say (for example: ask {other} about it).", [],
                       "unsupported_action")          # another's deed is the world's to tell, never the PC's words or act
    lone = re.fullmatch(r"(?:i\s+)?(give|hand|attack|hit|punch|stab|kill|fight|strike|steal|sell|buy|take|grab)", bare.strip())
    if lone:                                              # P0-2: a transitive verb alone names nothing to act on or with: ask
        v0 = lone.group(1)
        q = {"give": "What do you give, and to whom?", "hand": "What do you hand over, and to whom?", "sell": "What do you sell, and to whom?",
             "buy": "What do you want to buy?", "steal": "What do you want to steal?", "take": "What do you take?", "grab": "What do you grab?"}
        return Clarify(q.get(v0, f"Who or what do you {v0}?"), [], "unresolved_entity")
    verb = next((v for v, rx in VERBS if re.search(rx, bare)), None)
    bare_speech = False
    if not speech and figure_words(raw):                 # P1-A3: "Go away.", "I hit the road.", "Shoot.": the player's words,
        verb, speech, bare_speech = "talk", raw, True       # never a move, a fight or a climb
    if not speech and not bare_speech and order_to_buy(raw, scope) != raw:   # P1-B2: "I'll take a loaf.", "Gimme a pint.": an order
        verb, speech, bare_speech = "talk", raw, True                       # for goods is asked of the seller in words, never a deed
    if not speech and not bare_speech:                   # P1-B1: a motion verb toward someone here is an approach
        near = approach_alone(raw, scope)
        if near is not None:
            return near
        small = handling(raw, scope)                     # P1-B3: harmless handling of what is in the room
        if small is not None:
            return small
    if verb == "wait" and not speech and retraction_lead(raw):   # P1-A1: "Wait, I changed my mind." passes no time: the
        verb, speech, bare_speech = "talk", raw, True           # player's own words, never the wait verb
    if verb in ("give", None) and bare != "say" and exchange(raw, scope):
        if not speech:                                   # MA-003: a proposed trade is the PC's words to the other party,
            speech, bare_speech = raw, True              # never a hand-over of the price or of the goods
        verb = "talk"
    if verb in ("move", None) and not speech and flight(raw):   # D8 (W1-IN): "I run away" is flight from the scene, not travel
        return Intent("attempt", raw, family="flee", confidence=1.0)   # to a place named "away"
    if verb is None and speech:
        verb = "talk"
    if verb is None and not speech:
        act = head_action(raw)
        form = action_form(raw)
        if act is not None and act[0] == "craft" and len(_head(raw)[0].split()) == 1 and not act[1]:
            return Clarify("What do you want to make or mend?", [], "ambiguous_referent")   # bare "forge" names no work (2026-11)
        if act is not None and (act[1] or form.why not in ("habitual", "question")):
            return Intent("attempt", raw, family=act[0], confidence=1.0)   # an explicit action the referee resolves ("I usually drink
        talkish = bool(dialogue_act(raw) or request_frame(raw))           # tea" is a habit told, not a deed: D8)
        if form and not talkish:                         # D8: "I pick the lock." is a deed, with the confidence its form gives
            return Intent("attempt", raw, confidence=form.conf, form="natural")
        if scope.present and bare_command(raw) and not request_frame(raw):   # "cast fireball" with someone here: an order to
            from .contracts import IR                    # them or the player's own deed? asked, as for "Pick the lock." (AG-1)
            return Clarify(IR["clarify_text"]["speech_or_action"], [], "speech_or_action")
        if not talkish and form.why not in SPOKEN_FORMS and (first_person_unknown(raw) or not scope.present):
            from .contracts import IR                    # said or done? only the player can tell; nobody here to say it to
            return Clarify(IR["clarify_text"]["speech_or_action"], [], "speech_or_action")
        verb, speech, bare_speech = "talk", raw, True    # the player's own unquoted words are speech, rendered as such
    if verb is None:                                     # quoted words with a verb the rules do not know: speech
        verb = "talk"
    if verb == "gesture" and speech:
        verb = "talk"                                    # a gesture with words said is speech
    it = Intent(verb, raw, speech=speech)
    if verb == "gesture":
        m = re.search(r"\b(?:to|at|toward|towards|with)\s+(.+?)(?:\s+(?:and|as|while|in|with)\b.*)?$", bare)
        phrase = m.group(1) if m else ""
        hits = (resolve(phrase, scope.present, scope.focus) or _ref(phrase, scope)) if phrase else []
        if len(hits) == 1:
            it.targets = [hits[0]["id"]]
        it.target_text = phrase
        return it
    if verb == "wait":
        if re.search(r"(?:^|\s)-\s*\d|\b(?:0|zero|no)\s+(?:min|hour|day|week)|\b(?:minus|negative)\b", bare):
            return Clarify("How long do you wait? Give a plain length of time.", [])
        clock = re.sub(r"(?<!\d):|:(?!\d)", " ", re.sub(r"[^a-z0-9': -]", " ", QUOTE_RE.sub(" ", raw).lower()))
        it.minutes, it.until_part = _duration(re.sub(r"\s+", " ", clock).strip())   # "21:30" keeps its colon
        it.next_day = bool(it.until_part and _NEXT_DAY_RE.search(bare))    # "until tomorrow at 9 pm" too: tomorrow's 21:00
        if it.until_part == "?":
            return Clarify("Until when? (for example: until evening, until midnight, for two hours)", [], "ambiguous_quantity")
        return it
    if verb == "inventory":
        return it
    if verb == "drop":                                    # 2026-12-02: set down here, to lie where it falls until picked up
        item, n = goods(bare)
        inv = getattr(scope, "inventory", None) or {}
        if item is None:
            for k in inv:
                if k.startswith("ITM-"):
                    ent = next((e for e in (getattr(scope, "items", None) or []) if e.get("id") == k), None) or {}
                    if any(w in bare.split() for w in re.findall(r"[a-z]{4,}", (ent.get("name") or "").lower())):
                        item, n = k, 1
                        break
        if item is None:
            return Clarify("What do you set down?", [])
        it.itype, it.qty = item, n
        return it
    if verb == "buy":
        if BAD_QTY_RE.search(PRICE_RE.sub(" ", bare)):
            return Clarify("How many do you want to buy? Give a plain number, one or more.", [])
        it.itype, it.qty = goods(bare)
        from .contracts import IR
        if (it.qty or 1) > IR["tidy"]["max_plain_qty"]:  # "buy 99999 meals": asked, never read as one (2026-11)
            return Clarify(f"How many do you want to buy? No one sells more than {IR['tidy']['max_plain_qty']} at once.",
                           [], "ambiguous_quantity")
        named = sorted({GOODS_WORDS[x] for x in _NOUN_RE.findall(PRICE_RE.sub(" ", bare))})
        if len(named) > 1:                                # "I buy an ale and a meal": one purchase at a time, never one of them
            return Clarify("One purchase at a time: which do you buy first?", [n.replace("_", " ") for n in named], "ambiguous_referent")
        m = re.search(r"\bfrom\s+(.+)$", bare)
        phrase = m.group(1) if m else ""
        hits = (resolve(phrase, scope.present, scope.focus) or _ref(phrase, scope)) if phrase else []
        if phrase:
            return _one(it, phrase, hits, "Buy from whom?", scope.known)
        return it
    if verb == "give":
        it.qty, it.itype = _qty(bare)
        if it.itype is None and re.search(r"\b(?:copper|silver|gold|coins?)\b", bare) and (
                len(re.findall(r"\b(?:copper|silver|gold|coins?)\b", bare)) > 1 or BAD_QTY_RE.search(bare) or re.search(r"\bor\b", bare)):
            from .contracts import IR as _IR
            return Clarify(_IR["clarify_text"]["amount"], [], "ambiguous_quantity")      # answerable: "5", "five", "5 copper", "make it 4"
        if it.itype is None:                              # goods as well as coin (phase 24 deliveries)
            item, n = goods(bare.split(" to ")[0])
            if item:
                it.qty, it.itype = n, item
        m = re.search(r"\bto\s+(.+)$", bare) or re.search(r"^(?:i\s+)?(?:give|hand|pay|offer|tip)\s+(.+?)\s+(?:\d+|a|an|one|two|three|four|five|six|seven|eight|nine|ten|twenty)\s+(?:copper|silver|gold|coins?)", bare)
        if m is None:                                     # "give Tasa my rope", "hand the stallholder a loaf", "give Meldte my phone": the one named
            m2 = re.search(r"^(?:i\s+)?(?:give|hand|pay|offer|tip|repay)\s+(.+?)\s+(?:my|the|a|an|this|that|these|those|some|"
                           rf"{_NUM})\s", bare + " ")        # before the thing is the receiver, when they are here
            if m2 and (resolve(m2.group(1), scope.present, scope.focus) or _ref(m2.group(1), scope)):
                m = m2
        phrase = m.group(1) if m else ""
        hits = (resolve(phrase, scope.present, scope.focus) or _ref(phrase, scope)) if phrase else []
        if it.itype is None and (re.search(r"(?:^|\s)\d+\s*$", bare) or re.search(
                r"\b(?:some|the|a|my|any)?\s*(?:copper|coppers|silver|gold|coins?|money|cash)\s*$", bare)):
            return Clarify("How much do you give, and of what? (for example: give the innkeeper 2 copper)", [], "ambiguous_quantity")
        if it.itype is None and not phrase:               # "tip the innkeeper", "give Ald something": the receiver alone
            mm = re.match(r"^(?:i\s+)?(?:give|hand|offer|tip)\s+(.+?)(?:\s+(?:something|anything|it|that))?\s*$", bare)
            alone = resolve(mm.group(1), scope.present, scope.focus) if mm else []
            if len(alone) == 1:
                phrase, hits = mm.group(1), alone
        if it.itype is None and len(hits) == 1 and phrase:   # P0-2: "give it to Ald" with no "it" in play, "tip the innkeeper":
            left = re.sub(r"^(?:i\s+)?(?:give|hand|offer|tip)\b", " ", bare)    # a receiver and nothing to hand over is a question,
            left = re.sub(r"\bto\s+" + re.escape(phrase) + r"\s*$", " ", left)  # never a hand-over of nothing
            left = left.replace(phrase, " ", 1)
            if not set(left.split()) - {"it", "that", "this", "them", "something", "some", "over", "back"}:
                return Clarify(f"What do you give {_labels(hits, scope.known)[0]}? (for example: 2 copper, or a thing you carry)", [],
                               "ambiguous_quantity")
        if it.itype is None and not hits and not re.search(r"\b(?:to|for|fine|fines|debt|debts|loan|toll|fee|dues|me|us)\b", bare) \
                and (re.search(r"\b(?:bill|tab|reckoning)\b", bare) or not re.match(r"^(?:i\s+)?pay\b", bare)):
            # P0-2: "I foot the bill": no receiver and nothing named is a question; a bare "pay" stays the watch's fine (mechanics)
            return Clarify("Who do you pay or give to, and what? (for example: give the innkeeper 2 copper)", [], "ambiguous_quantity")
        return _one(it, phrase, hits, "Give it to whom?", scope.known, scope.present)
    if verb == "move":
        m = re.search(r"\b(?:to|into|toward|towards|for|back\s+to|in)\s+(.+)$", bare) or \
            re.search(r"^(?:i\s+)?(?:go|walk|head|travel|return|run|ride|enter|leave|visit|move)\s+(.+)$", bare)
        phrase = m.group(1) if m else ""
        phrase = re.sub(r"^(?:and\s+)?(?:find|seek\s+out|track\s+down|see|meet|look\s+for)\s+", "", phrase)   # "go and find the smith": where the smith is
        if not phrase:
            m2 = re.search(r"^(?:i\s+)?(?:seek\s+out|track\s+down)\s+(.+)$", bare)
            phrase = m2.group(1) if m2 else ""
        back = re.search(r"\b(?:back\s+to\s+|return\s+to\s+)?where\s+i\s+(?:just\s+)?(?:was|came\s+from|have\s+been)\b", bare)
        if (back or re.search(r"\b(?:go|head|walk)\s+back\b(?!\s+(?:to|into)\b)|^(?:i\s+)?return\b(?!\s+to)", bare)) and scope.context and scope.context.previous_place:
            it.targets, it.target_text = [scope.context.previous_place], "back"
            return it
        idle = not phrase or all(w.endswith("ly") or w in ("now", "on", "off", "about", "around", "somewhere", "a", "bit", "while", "again")
                                 for w in phrase.split())
        if idle and not re.search(r"\b(?:leave|exit|out|outside|outdoors|away)\b", bare):
            return Clarify("Where do you want to go?", [], "unresolved_entity")   # bare "run" or "walk" names nowhere (2026-11)
        if not phrase or phrase in ("outside", "out", "away"):
            it.targets, it.target_text = [], phrase
            return it
        hits = resolve_place(phrase, scope.places) or _ref(phrase, scope)
        p_exact = _strip_article(_norm(phrase))
        if not any(p_exact in _names(h) for h in hits):  # soak run 2026-11-22: "go to Jiara Square" asked between Shiuna Square and Jiara
            towns = {e["id"]: _norm(e["name"]) for e in scope.places}
            far = [e for e in scope.sites_elsewhere if p_exact in _names(e)
                   and (e.get("visited") or towns.get(e["settlement"], "\0") in p_exact)]   # a site never seen only when its town is named too
            if len(far) == 1:                             # a site the PC has been to is the place itself; one never seen is its town
                it.targets, it.target_text = [far[0]["id"] if far[0].get("visited") else far[0]["settlement"]], phrase
                return it
        if not hits:
            people = resolve(re.sub(r"'s\b.*$", "", phrase), scope.elsewhere)
            if len(people) == 1 and people[0].get("loc"):
                it.targets, it.target_text = [people[0]["loc"]], phrase
                return it
            role = _strip_article(_norm(re.sub(r"'s\b.*$", "", phrase)))   # "find the stallholder", never met: where a stallholder works
            here_id = (scope.here or {}).get("id")         # is common knowledge (the one person of that role, at their day place)
            by_role = [e for e in (scope.people or []) if _norm(e.get("role") or "") == role and e.get("status", "alive") == "alive"]
            day = (by_role[0].get("routine") or {}).get("day") if len(by_role) == 1 else None
            if day and day != here_id and any(p.get("id") == day for p in scope.places):
                it.targets, it.target_text = [day], phrase
                return it
        return _one(it, phrase, hits, "Which place do you mean?")
    if verb in ("look", "talk"):
        m = re.search(r"\b(?:at|to|with|around|over|into|in)\s+(.+?)(?:\s+(?:about|for|if|whether)\b.*)?$", bare) or \
            re.search(r"^(?:i\s+)?(?:ask|tell|warn|greet|call|examine|inspect|study|watch|thank|hail|apologi[sz]e\s+to|bid|insult|mock|taunt|tease|berate|scold|(?:jeer|curse|swear)\s+at)\s+(.+?)(?:\s+(?:about|for|if|whether|to)\b.*)?$", bare)
        phrase = m.group(1) if m else ""
        if verb == "talk" and not bare_speech:            # P0-2: "tell the widow to fetch Ald", "ask Ald if he has seen a man in a
            lw = re.match(r"^(?:i\s+)?(?:ask|tell|warn|greet|thank|hail|bid)\s+(.+)$", bare)   # coat", "tell him I'll take the room": the
            if lw and lw.group(1).split()[0] not in ("about", "for", "if", "whether", "to", "at", "with", "what", "how", "where", "who", "why", "when"):
                ws = lw.group(1).split()                  # listener is the object right after the verb: its longest opening words
                for n in range(min(4, len(ws)), 0, -1):   # that name one person here
                    cand = " ".join(ws[:n])
                    if len(resolve(cand, scope.present, scope.focus)) == 1:
                        phrase = cand
                        break
        if verb == "talk" and (re.match(rf"{_WH}\b", phrase) or bare_speech):   # "ask about X": no listener named, so the partner
            phrase = ""                                  # answers; and a phrase inside bare speech is a mention, never the listener
        if verb == "talk" and bare_speech and not phrase:
            named = _addressed(bare, scope)
            if len(named) == 1:
                it.targets = [named[0]["id"]]
                return it
        if verb == "look" and (not phrase or phrase in ("around", "about", "room", "here", "place")):
            return it
        hits = (resolve(phrase, scope.present, scope.focus) or _ref(phrase, scope)) if phrase else []
        if verb == "talk" and not hits and not phrase and speech and not bare_speech:
            hits = vocative(speech, scope.present)       # "Mae, ..." / "..., Mae?": the person named in the words is the
        if verb == "talk" and not hits and not phrase:   # listener; an explicit name beats the partner (conv2 F1, A5-01)
            partner = scope.focus.get("them") or scope.partner
            hits = [e for e in scope.present if e["id"] == partner] or (scope.present if len(scope.present) == 1 else [])
        if verb == "look" and not hits:
            it.target_text = phrase
            return it
        if verb == "talk" and phrase and not hits and m is not None and m.re.pattern.startswith(r"\b(?:at|to|with") \
                and phrase.split()[0] not in _DETERMINERS and not _names_person(phrase, scope):
            phrase = ""                                  # "tell her to eat", "to hear about it": a verb, not a listener (INT7-04)
            partner = scope.focus.get("them") or scope.partner
            hits = [e for e in scope.present if e["id"] == partner] or (scope.present if len(scope.present) == 1 else [])
        if verb == "talk" and not hits and not phrase:
            if len(scope.present) > 1:
                return Clarify("Who are you speaking to?", _labels(scope.present[:4], scope.known))
            it.target_text = ""
            return it
        return _one(it, phrase, hits, "Who do you mean?", scope.known, scope.present)
    return it


_DETERMINERS = {"the", "a", "an", "this", "that", "these", "those", "my", "your", "his", "her", "their", "our", "him", "them", "you", "me"}


def _names_person(phrase: str, scope: Scope) -> bool:
    """The phrase names someone in the world (by id), present or not: an absent listener is never swapped for one here."""
    if not scope.people:                                  # no census in this scope: keep the legacy guard (a named phrase holds)
        return True
    return bool(resolve(phrase, scope.people))


_ORD = ["first", "second", "third", "fourth"]


def _labels(ents: list[dict], known: set | None) -> list[str]:
    """Option labels the player can tell apart, never naming someone the PC has not learned the name of."""
    base = [e["name"] if known is None or e["id"] in known or e.get("type") != "npc" else f"the {e.get('role', 'stranger')}" for e in ents]
    return [f"the {_ORD[sum(1 for x in base[:i] if x == b)]} {b[4:]}" if b.startswith("the ") and base.count(b) > 1 else b
            for i, b in enumerate(base)]


def resolve_place(phrase: str, places: list[dict]) -> list[dict]:
    """`resolve` for a destination: a partial match that puts another word before the shared noun is another place."""
    hits = resolve(phrase, places)
    p = _strip_article(_norm(phrase))
    if not hits and p:                                     # a one-letter slip ("teh markt", "memaar"): the one place it can be
        from .who import _one_off
        pw = p.split()
        slip = [e for e in places if any(len(pw) == len(n.split()) and all(a == b or (len(a) >= 4 and _one_off(a, b)) for a, b in zip(pw, n.split()))
                                         for n in (_strip_article(x) for x in _names(e)))]
        if len(slip) == 1:
            return slip
    if hits and not any(p in _names(h) for h in hits):
        towns = {w for e in places if e.get("kind") in _SETTLEMENT_KINDS for w in _norm(e.get("name") or "").split()}
        hits = [h for h in hits if not _other_modifier(p, h, towns)]   # "the Crooked Bell" is not the Chapel of the Ninth Bell
    return hits


_SETTLEMENT_KINDS = {"settlement", "town", "village", "city", "hamlet"}


def _other_modifier(phrase: str, e: dict, towns: set = frozenset()) -> bool:
    """A partial place match that names a different place: the phrase and every name of `e` share a noun, but each puts its
    own word before it ("crooked bell" and "Ninth Bell", "north gate" and "South Gate"). A shared noun alone ("the bell",
    "the chapel") or the same modifier ("ninth bell") still matches. Where `e` puts its town's name before its own kind
    ("Narford Market") or its keeper's ("Toth's Forge"), and the phrase puts a word no known town has there ("Dackseaham
    Market", "Arn's Forge"), the word is a wrong town or keeper: it is still the market or the forge (`towns`: the words of
    the known settlements' names)."""
    skip = ARTICLES | {"of", "at", "in", "on"}
    pw = phrase.split()
    conflicts = []
    for n in _names(e) - {_norm(e.get("kind") or ""), _norm(e.get("role") or "")}:   # the bare kind ("gate") is no name to compare
        nw = n.split()
        shared = [(i, j) for i, w in enumerate(pw) for j, x in enumerate(nw) if w == x and w not in skip]
        if not shared:
            continue
        conflicts.append(all(i > 0 and j > 0 and pw[i - 1] not in skip and nw[j - 1] not in skip and pw[i - 1] != nw[j - 1]
                             and not ((nw[j - 1] in towns or nw[j - 1].endswith("'s")) and nw[j] == _norm(e.get("kind") or "")
                                      and pw[i - 1] not in towns)
                             for i, j in shared))
    return bool(conflicts) and all(conflicts)


_NPC_DEED_SKIP = {"is", "was", "has", "does", "says", "said", "seems", "looks", "sounds", "knows", "thinks", "wants", "needs", "likes",
                  "loves", "hates", "owes", "lives", "works", "means", "feels", "smells", "reminds"}


def _npc_deed(bare: str, scope) -> str | None:
    """The label of someone here whom the line makes its subject, doing something in the present tense ("Ald pours me an ale",
    "the widow hands me a coin", "Meldte walks to the market"), or None. A vocative ("Ald, pour me an ale") is words to
    them; a state or an opinion ("Ald is rude", "the widow looks tired", "Ald says the road is closed") may be said aloud."""
    if not getattr(scope, "present", None) or "," in " ".join(bare.split()[:4]):
        return None
    ws = bare.split()
    for n in (1, 2, 3):
        if len(ws) <= n:
            break
        subj, verb = " ".join(ws[:n]), ws[n]
        if subj in ("i", "we", "you", "he", "she", "they", "it", "this", "that", "there"):
            return None
        hits = resolve(subj, scope.present, {})
        if len(hits) == 1 and (subj in _names(hits[0]) or _strip_article(subj) in _names(hits[0])):
            to = re.search(r"\bto\s+((?:the\s+)?[a-z]+)$", " ".join(ws[n + 1:]))
            if verb == "says" and to and len(resolve(to.group(1), scope.present, {})) == 1:
                return _labels(hits, scope.known)[0]      # "Meldte says hello to Ald": the widow's own words to someone here
            if verb.endswith("s") and not verb.endswith(("ss", "'s")) and len(verb) > 3 and verb not in _NPC_DEED_SKIP:
                return _labels(hits, scope.known)[0]
            return None
    return None


def _one(it: Intent, phrase: str, hits: list[dict], question: str, known: set | None = None, present: list | None = None) -> Intent | Clarify:
    it.target_text = phrase
    if len(hits) == 1:
        it.targets = [hits[0]["id"]]
        return it
    if len(hits) > 1:
        return Clarify(question, _labels(hits[:4], known))
    if _norm(phrase) in _GENDERED and present and len(present) > 1:   # P0-2: "ask him" with two who could be meant: asked
        g = _GENDERED[_norm(phrase)]
        fit = [e for e in present if e.get("pronoun") in (g, "they")] or present
        return Clarify("Who do you mean?", _labels(fit[:4], known), "ambiguous_referent")
    it.confidence = 0.6
    return it


# ---------- the line as the player wrote it (wide-input test, 2026-11) ----------
# A player writes "Okay, I buy a torch.", "gonna wait two hrs rn", "i chek my invnetory", "By my troth, I head to the gate."
# What is read is the action: a leading interjection or wrapper, a trailing courtesy, a text-speak spelling, a foreign word
# for a scene noun and a slip of the pen are set aside or respelt, and only when what is left reads as an action the rules
# execute (`_actionable`). A wrapper that makes a promise, a threat, a plan for later or a wish to buy (a future or
# negated frame, a time word, "you") keeps the line as it was, so it stays words. Every word list is rules/interpret.json
# tidy. A line that still has no action and too few known English words is not understood (`known_share`): nothing happens.

_TD: dict = {}
_LEX: set = set()


def _alt(xs) -> str:
    return "|".join(re.escape(x) for x in sorted({x for x in xs if x}, key=len, reverse=True))


def _td() -> dict:
    if not _TD:
        from .contracts import IR
        t = IR["tidy"]
        _TD["raw"] = t
        # an opener ends at punctuation ("Okay, I ..."), or before "I"; only an interjection that is no English word of its own
        # may run straight into the verb ("omg buy an ale", but "first punch" and "just go" are left as they are)
        _TD["opener"] = re.compile(rf"^(?:(?:{_alt(t['openers'])})(?:\s*[,:;!.…]+\s*|\s+(?=i\b))|(?:{_alt(t['openers_bare'])})\s+(?=\S))", re.I)
        _TD["wrap"] = {k: re.compile(rf"^(?:{_alt(v)})\s+(?=\S)", re.I) for k, v in t["wrappers"].items() if not k.startswith("_")}
        _TD["block"] = re.compile(rf"\b(?:{_alt(x for x in t['future_blockers'] if not x.startswith('n'))})\b|n't\b|\bnot?\b|\bnever\b", re.I)
        _TD["trail"] = re.compile(rf"(?<!\bmore)(?<!\bsome)(?<!\bmy)(?<!\bhis)(?<!\bher)(?<!\bour)(?<!\btheir)(?<!\bplus)(?<!\ba)(?<!\bthe)(?:\s*[,;:]\s*|\s+)(?:{_alt(t['trailers'])})\s*[.!]*\s*$", re.I)    # "plus my thanks": a noun with its modifier, no courtesy
        _TD["clauses"] = [re.compile(x, re.I) for x in t["trailing_clauses"]]
        _TD["idioms"] = re.compile(rf",?\s*\b(?:{_alt(t['idioms_dropped'])})\b\s*,?", re.I)
        _TD["phrases"] = re.compile(rf"\b(?:{_alt(t['phrase_map'])})\b", re.I)
        _TD["phrase_map"] = {k.lower(): v for k, v in t["phrase_map"].items()}
        _TD["snatch"] = re.compile(t["snatch"], re.I)      # player freedom stage 1: grabbing someone's purse is a theft
        _TD["leadin"] = set(t["leadin_blockers"])
        _TD["third"] = list(t["third_person"])
        fw = {k: v for k, v in t["foreign_words"].items() if v}
        _TD["fw_nouns"] = {k: v for k, v in fw.items() if v not in ("a", "the", "to the", "some")}
        _TD["fw_dets"] = {k: v for k, v in fw.items() if v in ("a", "the", "to the", "some")}
    return _TD


def source_words(rules_dir) -> set:
    """Every word in the DECLARED vocabulary sources under `rules_dir` (rules/lexicon.json `sources`): each entry names a
    file, optionally `except` (top-level keys left out) or `paths` (dotted key paths: only those subtrees). A rules file
    that is not declared contributes nothing, so a new system's file cannot change how ordinary lines are read (the
    sources used to be "every file in the directory", and a new file silently changed typo correction)."""
    import json
    from pathlib import Path
    rules, out = Path(rules_dir), set()

    def walk(x):
        if isinstance(x, dict):
            for k, v in x.items():
                walk(k)
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
        elif isinstance(x, str):
            out.update(re.findall(r"[a-z]+(?:'[a-z]+)?", x.lower().replace("\\b", " ").replace("\\s", " ")))
    for src in json.loads((rules / "lexicon.json").read_text())["sources"]:
        d = json.loads((rules / src["file"]).read_text())
        if src.get("except"):
            d = {k: v for k, v in d.items() if k not in src["except"]}
        if src.get("paths"):                              # {"file": "x.json", "paths": ["goods", "verbs.typed"]}
            parts = []
            for path in src["paths"]:
                node = d
                for key in path.split("."):
                    node = node.get(key) if isinstance(node, dict) else None
                if node is not None:
                    parts.append(node)
            d = parts
        walk(d)
    return out


def lexicon() -> set:
    """Words known to be English: every word the declared rules sources use (`source_words`), and the tidy word list."""
    if not _LEX:
        from pathlib import Path
        _LEX.update(source_words(Path(__file__).resolve().parents[1] / "rules"))
        from .contracts import IR
        _LEX.update(w.lower() for w in IR["tidy"]["words"])
        from .prose import IRREGULAR
        _LEX.update(IRREGULAR)
        _LEX.update(IRREGULAR.values())
    return _LEX


_SUFFIXES = (("'s", ""), ("s'", ""), ("ies", "y"), ("es", ""), ("s", ""), ("ied", "y"), ("ed", ""), ("ed", "e"), ("d", ""), ("ing", ""),
             ("ing", "e"), ("ily", "y"), ("ly", ""), ("er", ""), ("er", "e"), ("est", ""), ("n't", ""), ("'ll", ""), ("'d", ""), ("'re", ""),
             ("'ve", ""), ("'m", ""))


def known_word(w: str) -> bool:
    """`w` is an English word the engine knows, in any common inflection ("rested", "loaves", "calmly", "stopped")."""
    w = w.lower().replace("’", "'").strip("'")
    if not w:
        return True
    if not w.isascii():
        return False
    L = lexicon()
    if w in L:
        return True
    for suf, rep in _SUFFIXES:
        if w.endswith(suf) and len(w) - len(suf) >= 2:
            stem = w[:-len(suf)]
            if stem + rep in L or (rep == "" and len(stem) > 2 and stem[-1] == stem[-2] and stem[:-1] in L):
                return True
    return False


def _strip_symbols(s: str) -> str:
    import unicodedata
    return "".join(" " if unicodedata.category(c) in ("So", "Sk", "Cs", "Co") or c in "️‍" else c for c in s)


def _respell(s: str) -> str:
    """Text-speak, slang and a few foreign scene words spelt as the rules read them (rules/interpret.json tidy)."""
    T = _td()
    s = T["phrases"].sub(lambda m: T["phrase_map"][m.group(0).lower()], s)
    s = T["snatch"].sub("snatch ", s)                     # "grab the stallholder's purse and run": the steal family's verb
    toks = T["raw"]["token_map"]
    first = re.search(r"[A-Za-z]", s)
    first = first.start() if first else 0
    # a capitalised word after the first is a name ("I punch Dis", "ask Nick"), never text-speak or slang
    s = re.sub(r"[A-Za-z]+(?:'[a-z]+)?", lambda m: m.group(0) if m.start() > first and m.group(0)[0].isupper() and m.group(0)[1:2].islower()
               else toks.get(m.group(0).lower(), m.group(0)), s)
    s = re.sub(r"^((?:[iI]\s+)?)(?:by|bye)\s+(?=(?:\d+|a|an|some|sum|one|two|three|four|five)\s|(?:" + _alt(GOODS_WORDS) + r")\b)",
               r"\1buy ", s)                              # "i by some rope", "bye 2 torchs": the verb, not "By the time ..."
    # "2" and "4" read as words only where a number cannot stand: before a verb, a determiner or a pronoun ("go 2 da gate")
    s = re.sub(r"\b2\s+(?=(?:the|a|an|my|go|see|look|give|lower|buy|get|do|be)\b)", "to ", s, flags=re.I)
    s = re.sub(r"\b4\s+(?=(?:the|a|an|my|me|you|him|her|them|it|some)\b)", "for ", s, flags=re.I)
    nouns = T["fw_nouns"]
    s = re.sub(r"\b(\d+|an?|one|two|three|four|five|six|ten)\s+(?:cooper|coper|coppr|copr|coppa|copepr|coppper)s?\b", r"\1 copper", s, flags=re.I)
    dets = T["fw_dets"]
    toks_ = re.findall(r"[^\W\d_]+", s)
    hit = {w.lower() for k, w in enumerate(toks_) if w.lower() in nouns and (not known_word(w) or k and toks_[k - 1].lower() in dets
                                                                             and toks_[k - 1].lower() not in ("a", "an", "the", "some"))}
    if hit:                                               # a foreign scene noun, and the article before it, in English
        s = re.sub(r"[^\W\d_]+", lambda m: nouns[m.group(0).lower()] if m.group(0).lower() in hit else m.group(0), s)
        s = re.sub(rf"\b({_alt(T['fw_dets'])})\s+(?=(?:{_alt({nouns[n] for n in hit})})\b)",
                   lambda m: T["fw_dets"][m.group(1).lower()] + " ", s, flags=re.I)
        s = re.sub(r"\ba (?=[aeiou])", "an ", s)
    return re.sub(r"\s+", " ", s).strip()


def _actionable(text: str) -> bool:
    """The line reads as something the rules execute: a VERBS verb or a referee family at its head, or an operation on
    things. Never true of words aimed at the listener with no "I" ("give me the rope", "tell you what")."""
    bare = _norm(QUOTE_RE.sub(" ", text))
    if not bare or figure_words(text):                    # P1-A3: an idiom or a dismissal is not something the rules execute
        return False
    ws = bare.split()
    if ws[0] != "i" and {"me", "us", "you", "your", "ye", "yourself"} & set(ws):
        return False
    if any(re.search(rx, bare) for _v, rx in VERBS):
        return True
    if head_action(text) is not None:
        return True
    from . import things as T
    ws = ws[1:] if ws[:1] == ["i"] else ws
    return bool(ws) and T._verb_fix(ws[0]) in T._OPVERBS


_ED: dict = {}


def everyday(text: str) -> Intent | None:
    """An ordinary self-directed act read as what it is (rules/interpret.json tidy.everyday): the time asked, a door opened
    or shut, a small act of the PC's own (washing, stretching, thinking), a listen to the room. None for anything else."""
    if not _ED:
        from .contracts import IR
        _ED.update({k: re.compile(v, re.I) for k, v in IR["tidy"]["everyday"].items() if not k.startswith("_")})
    s = re.sub(r"\s+", " ", QUOTE_RE.sub(" ", text)).strip().lower().replace("’", "'").rstrip(".!? ")
    if not s:
        return None
    if _ED["clock"].match(s):
        return Intent("gesture", text, manner="clock")
    m = re.match(r"^(?:so\s+|um\s+|hey\s+)?how\s+(?:long|many\s+hours|much\s+longer)\s+(?:is\s+it\s+|have\s+i\s+got\s+|do\s+i\s+have\s+)?"
                 r"(?:until|till|til|before|to)\s+(dark|nightfall|night|dusk|sunset|evening|dawn|sunrise|daybreak|morning|midnight|noon|midday|afternoon)"
                 r"(?:\s+(?:falls|comes))?$", s)
    if m:                                                 # "how long until dark?": the clock, read against the day's parts
        return Intent("gesture", text, manner=f"clock:until:{m.group(1)}")
    if _ED["inventory"].match(s):                         # P0-2: "wat do i have on me?", "what am I carrying": the PC's own pack
        return Intent("inventory", text)
    if _ED["survey"].match(s):                            # "lemme see the room", "let me look around": a look at the room
        return Intent("look", "I look around", target_text="")
    if re.fullmatch(r"[a-z]{6,}", s):                     # one long word that nearly spells a command word: "inventroy", "invnetory"
        import difflib
        near = difflib.get_close_matches(s, ["inventory"], n=1, cutoff=0.8)
        if near:
            return Intent("inventory", text)
    if s.endswith("?") or "?" in text:
        return None
    m = _ED["door"].match(s)
    if m:
        return Intent("gesture", text, manner="door:" + ("open" if "open" in m.group(1) else "shut") + (":look" if m.group("look") else ""),
                      target_text=m.group(2))
    if _ED["flavour"].match(s):
        return Intent("gesture", text, manner="flavour")
    if _ED["listen"].match(s):
        return Intent("look", text, target_text="")
    return None


def _blocked(rest: str) -> bool:
    """A frame that keeps a wrapped line words: a time other than now, a condition, a negation, the listener."""
    return bool(_td()["block"].search(QUOTE_RE.sub(" ", rest))) or rest.rstrip().endswith("?")


_BUY_HEAD = re.compile(r"^(?:i\s+)?(?:buy|order|purchase|get|rent|hire|have)\b", re.I)


def _base_verb(w: str) -> list[str]:
    lw = w.lower()
    if lw.endswith("ies"):
        return [lw[:-3] + "y"]
    if re.search(r"(?:ss|sh|ch|x|z|o)es$", lw):
        return [lw[:-2], lw[:-1]]
    if lw.endswith("s") and not lw.endswith("ss"):
        return [lw[:-1]]
    return [lw]


def _gerund_base(w: str) -> list[str]:
    stem = w.lower()[:-3]
    out = [stem, stem + "e"]
    if len(stem) > 2 and stem[-1] == stem[-2]:
        out.append(stem[:-1])
    return out


_GET_GOODS = None


# A gesture given ("give Mira a hug", "give him a quick smile") is that gesture, read as the verb itself would be.
_GESTURE_AT = {"smile": " at", "grin": " at", "wink": " at", "wave": " at", "nod": " at", "glare": " at", "frown": " at"}
_GIVE_GESTURE = re.compile(r"^(i\s+)?give\s+(?P<who>(?:the\s+)?[A-Za-z][\w'-]*)\s+(?:a|an|another|one\s+more)\s+"
                           r"(?:(?:quick|little|big|warm|gentle|small|brief|tight|long|friendly|polite|curt|knowing|soft|light)\s+)?"
                           r"(?P<n>hug|kiss|cuddle|squeeze|pat|nudge|poke|high-five|smile|grin|wink|wave|nod|glare|frown)\b(?P<rest>.*)$", re.I)


def tidy(text: str, pc_names=()) -> str:
    """The line with what does not change the action set aside: the action as the rules read it, or `text` unchanged."""
    global _GET_GOODS
    raw = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", text.strip())
    if not raw or QUOTE_RE.search(raw) or raw.startswith("/") or OOC_RE.search(raw):
        return text
    from . import discretion as _DISC                     # a line asking for closeness is read as typed: its words carry the
    if _DISC.request_kind(raw):                           # consent gate and the hard lines ("spend the night with" is not a sleep)
        return text
    T = _td()
    t = re.sub(r"\s+", " ", _strip_symbols(raw)).strip()
    letters = [c for c in t if c.isalpha()]
    if len(letters) > 3 and sum(c.isupper() for c in letters) >= 0.7 * len(letters):
        t = t.lower()                                      # "I WANNA BUY AN ALE": shouting is not a different line
    if not _actionable(t):                                 # "I fucking give Tam a coin": swearing never changes the deed,
        from . import safety as _SAFE                      # so a line that reads as a deed without its decorations is that deed
        u = _SAFE.undecorate(t)                            # (never the other way: a line that reads as typed keeps its words)
        if u != t and _actionable(u):
            t = u
        else:                                              # a swear respelt any way at all ('gawddamn', 'f'ing'): a word that is
            v = re.sub(r"(?<=\s)(?![A-Z])[^\s,.;:!?\"]+\s", lambda m: "" if not _SAFE.is_word(re.sub(r"[^a-z]", "", m.group().lower()) or "x")
                       and re.search(r"[a-z]", m.group().lower()) else m.group(), u + " ").strip()   # no word, dropped
            if v != u and len(v.split()) >= 2 and _actionable(v):   # never down to a bare "I" (the inventory shorthand):
                t = v                                       # "I flibber" is an unknown verb to ask about, not a check of the pack
    t = _respell(t)
    t = T["idioms"].sub(",", t).strip(" ,")
    t = re.sub(r"\s*,(?:\s*,)*\s*", ", ", t)
    t = re.sub(r"\b(and|so|but), ", r"\1 ", t)
    t = re.sub(r"^[^\w']+", "", t)
    m = re.match(r"^(?:.*?,\s*)?to\s+(.+?)\s+is\s+what\s+i\s+(?:do|shall do|will do)[.!]?$", t, re.I)
    if m:
        t = f"I {m.group(1)}"
    opened = False
    for _ in range(6):                                    # "Hola amigo, next, I ...", "Bitte, okay, I ..."
        m = T["opener"].match(t)
        if not m or not t[m.end():].strip():
            break
        t, opened = t[m.end():].strip(), True
    if opened and re.match(r"^to\s+[a-z]+", t, re.I) and not re.match(r"^to\s+(?:the|a|an|my|his|her|their)\b", t, re.I):
        t = t[3:].strip()                                 # "Thereupon, to buy three loaves of bread."
    for c in T["clauses"]:
        t = c.sub("", t).strip()
    if "rx_under" not in T:
        T["rx_under"] = re.compile(T["raw"]["everyday"]["search_under"], re.I)
    t = T["rx_under"].sub(lambda m: f"{m.group(1) or ''}search {m.group(2)}", t)   # "I pick up the stool and look under it"
    t = re.sub(r"^(i\s+)?toss\b(?=.*\b(?:copper|coppers|coins?|silver|gold)\b)", lambda m: (m.group(1) or "") + "give", t, flags=re.I)
    t = _handover_manner(t)
    t = _handover_thing(t)
    t = _BLOW_WORD.sub(lambda m: (m.group(1) or "") + "hit", t)     # corrective stage 3: a blow word is the fight family's "hit" (read here, so
                                                                     # the replay-hashed referee rules and old campaigns are untouched)
    t = _GIVE_GESTURE.sub(lambda m: f"{m.group(1) or ''}{m.group('n').lower().replace('-', '')}{_GESTURE_AT.get(m.group('n').lower(), '')} "
                          f"{m.group('who')}{m.group('rest')}", t)    # "I give Mira a hug lol": the hug, not a handover
    for _ in range(4):                                    # "..., no biggie", "... pls thx", "..., merci"
        m = T["trail"].search(t)
        if not m or not t[:m.start()].strip():
            break
        head = t[:m.start()].strip(" ,;")
        courtesy = re.search(r"\b(?:please|pls|plz|thanks|thank you|thx|ta|cheers|merci|danke|grazie|gracias|obrigad[oa]|arigato\w*|spasibo|"
                             r"shukran|xie ?xie|por favor|bitte|s'il vous pla[iî]t|if you please|if it please thee)\b", m.group(0), re.I)
        if courtesy and not re.match(r"i\b", head, re.I) and _mechanical(head) is None and \
                not T["wrap"]["future"].match(head) and not T["wrap"]["plain"].match(head):
            break                                         # "Pick the lock, please.": a courtesy to someone, kept as said
        t = head
    t = t.rstrip(" ,;")
    # the PC told of in the third person, or in archaic or cleft form: "Ren goes to the gate.", "To wait an hour is what I do."
    names = [n for n in pc_names if n] + T["third"]
    m = re.match(rf"^(?:{_alt(names)})(?:\s+the\s+[a-z]+)?\s+([a-z]+s)\b(.*)$", t, re.I)
    if m:
        for b in _base_verb(m.group(1)):
            if _actionable(f"I {b}{m.group(2)}"):
                t = f"I {b}{m.group(2)}"
                break
    m = re.match(r"^we\s+(?!(?:should|could|would|might|must|will|shall|may|can|need|ought|have|had|are|were|did|do|don't|won't|can't)\b)([a-z]+)\b(.*)$", t, re.I)
    if m and _actionable(f"I {m.group(1)}{m.group(2)}"):  # P0-2: "We go to the market": the PC's party is the PC moving
        t = f"I {m.group(1)}{m.group(2)}"
    m = re.match(r"^([a-z]+ing)\b(.*?)\s+is\s+my\s+(?:intent|intention|plan|wish|aim)[.!]?$", t, re.I)
    if m:
        for b in _gerund_base(m.group(1)):
            if _actionable(f"I {b}{m.group(2)}"):
                t = f"I {b}{m.group(2)}"
                break
    m = re.search(rf"\b(?:{_alt(T['raw']['cleft_subjects'])})\b[^.?!]*?\b(?:is|was)\s+(?:that\s+|to\s+)?(?=[a-z])", t, re.I)
    if m and not (set(re.findall(r"[a-z']+", t[:m.start()].lower())) & T["leadin"]):
        rest = t[m.end():]
        cand = rest if re.match(r"i\s", rest, re.I) else f"I {rest}"
        if _actionable(cand):
            t = cand
    # a long lead-in clause before the deed: "Having rested a little, I persuade the innkeeper ..."
    if not _actionable(t):
        for m in re.finditer(r"(?:,|;|\bso\b|\bbut\b)\s+(?:and\s+)?(?:then\s+|finally\s+|so\s+)?(?=i\s+[a-z])", t, re.I):
            lead = t[:m.start()]
            if "?" in lead or set(re.findall(r"[a-z']+", lead.lower())) & T["leadin"] or len(lead.split()) < 4 or \
                    re.search(r"\b(?:it|its|them|that|this|one|there)\b", t[m.end():], re.I):
                break                                     # "Quietly, I slide the bolt": a manner; "Leg of the table, I yank it off": a referent
            if _actionable(t[m.end():]):
                t = t[m.end():]
                break
    # wrappers: "I go ahead and", "My character will", "gonna", "I'd like to" (each with its own guard)
    for _ in range(3):
        hit = None
        for kind, rx in T["wrap"].items():
            m = rx.match(t)
            if m and (hit is None or m.end() > hit[1].end()):
                hit = (kind, m)
        if hit is None:
            break
        kind, m = hit
        rest = t[m.end():].strip()
        cand = rest if re.match(r"i\s", rest, re.I) else f"I {rest}"
        if kind in ("future", "strict", "wish") and (_blocked(rest) or not _actionable(cand)):
            break
        if kind != "plain" and next((v for v, rx in VERBS if re.search(rx, _norm(cand))), None) == "talk":
            break                                         # "I want to tell her that ...": a wish to say is not the saying
                                                          # (a gesture is: "I want to smile at her" smiles, owner 2026-12-02)
        if kind != "plain" and _mechanical(cand) == "move" and not re.search(r"\b(?:to|into|towards?|for)\s+\w", cand):
            break                                         # "i wanna go somewhere else": a wish with no place named stays words
        if kind == "strict" and _mechanical(cand) is None:
            break                                         # "I'll pick the lock.", "I'll go on without a class": a plan told
        from . import things as TH
        if kind != "plain" and (head_action(cand) or (None,))[0] in ("fight", "steal") and \
                not {TH._sing(x) for x in re.findall(r"[a-z]+", cand.lower())} & (set(TH.CLASSES) | TH.PART_WORDS):
            break                                         # "I'd love to strangle him": a wish or a plan of harm stays words
        if kind != "plain" and ((head_action(cand) or (None,))[0] == "flee" or flight(cand)):
            break                                         # "I'll run away.": a flight told is an intention
        if kind == "wish" and _BUY_HEAD.match(cand):
            break                                         # a wish to buy is asked of the seller, who names a price
        t = cand
    if _GET_GOODS is None:
        _GET_GOODS = re.compile(r"^(?:i\s+)?(?:get|grab|fetch)\b(?=\s+(?:(?:a|an|some|one|two|three|four|five|\d+)\s+)?(?:(?:mug|pint|cup|loaf|loaves|"
                                r"length|bowl|plate|portion|bit|handful|bunch|bundle)\s+of\s+)?(?:" + _alt(GOODS_WORDS) + r")\b(?!.*\b(?:from|out\s+of)\s+my\b))", re.I)
    if _GET_GOODS.match(t):                              # "I get some ale", "grab a loaf of bread": bought where it is sold
        t = _GET_GOODS.sub("I buy", t)
    t = re.sub(r"\s+", " ", t).strip(" ,;")
    if re.match(r"^(?:please[,\s]+)?(?:go\s+ahead|do\s+it|do|y|aye|alright|all\s+right)\W*$", t, re.I):
        return text                                       # "Go ahead.", "Please do.": an acceptance read as said, never "go"
    if re.match(r"^(?:i\s+)?(?:take|do|have|keep|accept)\s+(?:it|them|that|this|one)\b", t, re.I):
        return text                                       # "Fine, take it.", "i will take it": an acceptance, read as said
    if t and t != raw and _actionable(t):
        return t[:1].upper() + t[1:] if t[:2].lower() == "i " else t
    return text


def order_to_buy(said: str, scope) -> str:
    """P1-B2: "I'll have a pint.", "Gimme a loaf.", "Pour us a pint, mate.", "A loaf of bread, please.": an order for goods one
    person here sells, read for its act as "I want to buy <goods>" (the price is named and a yes is armed; nothing is
    bought without it). `said` unchanged when unsure: no goods noun, nobody here sells it, a source or a condition named
    ("from the cart", "if ..."), a question, or the goods are already the player's own."""
    O = _p1("order")
    if not O or scope is None or not said or QUOTE_RE.search(said):
        return said
    s = re.sub(r"\s+", " ", said).strip().lower().replace("\u2019", "'")
    s = O["lead"].sub("", s).strip(" .!")
    m = O["frame"].match(O["trail"].sub("", s).strip()) or O["bare"].match(s)
    if not m:
        return said
    np = O["trail"].sub("", m.group("np")).strip(" ,.!")
    words = re.findall(r"[a-z0-9']+", np)
    if not words or O["blockers"].search(np) or len(words) > 7:
        return said
    syn = O["synonyms"]
    if not any(w in GOODS_WORDS for w in words):           # "a pint", "a bowl of stew": the goods under their other name
        words = [syn.get(w, w) for w in words]
        np = " ".join(words)
    allowed = set(O["np_words"]) | set(syn) | set(GOODS_WORDS) | set(NUM_WORDS) | {w for w in words if w.isdigit()}
    if not all(w in allowed for w in words) or not any(w in GOODS_WORDS for w in words):
        return said
    item, _qty = goods(np)
    if not item or item in (getattr(scope, "inventory", None) or {}):
        return said
    from .world import ECON
    sellers = [p for p in scope.present if item in ECON["role_sells"].get(p.get("role") or "", [])]
    if len(sellers) != 1:
        return said
    return f"I want to buy {np}"


def price_followup(said: str, scope) -> str:
    """P1-B2b: an agreement ("Yes.", "Deal.", "Alright, I'll take it.", "One loaf then.") right after a price was asked of the
    partner and answered, with nothing on offer, is read for its act as "I want to buy <those goods>": the seller names the terms
    and arms a yes. `said` unchanged otherwise. Nothing is bound by the agreement itself (a price answered is not an offer)."""
    O = _p1("order")
    item = getattr(scope, "quoted", None) if scope is not None else None
    if not O or not item or not said or QUOTE_RE.search(said) or "?" in said:
        return said
    s = re.sub(r"\s+", " ", said).strip().lower().replace("\u2019", "'")
    if not O["followup"].match(s):
        return said
    noun = next((w for w, k in GOODS_WORDS.items() if k == item and w == item.split("_")[0]), None) or next((w for w, k in GOODS_WORDS.items() if k == item), None)
    return f"I want to buy a {noun}" if noun else said


def wish_to_buy(said: str) -> str:
    """Words read for their act only (never shown): "I'd like to buy bread" asks for bread as "I want to buy bread" does."""
    return re.sub(r"\b(?:i'd|i\s+would|i)\s+(?:like|love|wanna)\s+(?:to\s+)?(?=buy\b|order\b)|\bi\s+wanna\s+(?=buy\b)", "I want to ",
                  said, flags=re.I).replace("I want to order", "I want to buy")


# ---------- a slip of the pen (wide-input test, 2026-11) ----------

def _osa(a: str, b: str, cap: int) -> int:
    """Optimal string alignment distance (a swap of neighbours is one edit), cut off above `cap`."""
    if abs(len(a) - len(b)) > cap:
        return cap + 1
    prev2, prev = None, list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        cur = [i] + [0] * len(b)
        for j in range(1, len(b) + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
            if prev2 is not None and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                cur[j] = min(cur[j], prev2[j - 2] + 1)
        if min(cur) > cap:
            return cap + 1
        prev2, prev = prev, cur
    return prev[-1]


_VERB_VOCAB: set = set()


def _verb_vocab() -> set:
    """Every verb and noun the rules' own tables name: VERBS, the referee families, the operations on things, the goods,
    the coins and the units of time, and the closed words a short order uses."""
    if not _VERB_VOCAB:
        from .referee import FAMILIES
        from . import things as T
        for _v, rx in VERBS:
            _VERB_VOCAB.update(re.findall(r"[a-z]{3,}", rx.replace("\\s", " ").replace("\\b", " ")))
        for f, _rx in FAMILIES:
            _VERB_VOCAB.update(re.findall(r"[a-z]{3,}", f["re"].replace("\\b", " ")))
        from .referee import _EAT_WORDS, _DRINK_WORDS, _FIGHT_MORE   # "deevour", "chgu": the rest family's own other words (what, 2026-12-03)
        _VERB_VOCAB.update(re.findall(r"[a-z]{4,}", (_EAT_WORDS + " " + _DRINK_WORDS + " " + _FIGHT_MORE).replace("\\s", " ")))
        _VERB_VOCAB.update(T._OPVERBS, GOODS_WORDS, UNIT_MIN, NUM_WORDS, ("copper", "silver", "gold", "coin", "coins"),
                           ("go", "the", "with", "from", "into", "onto", "some", "for", "and", "then", "your", "until", "around", "behind",
                            "under", "over", "through", "outside", "inside", "window", "door", "table", "bench", "stool", "crate", "cart",
                            "shutter", "barrel", "counter", "stall", "room", "inventory", "pockets", "pack", "patron", "check", "order",
                            "sell", "steal", "search", "climb", "sneak", "persuade", "wait", "rest", "give", "hand", "buy", "mug"))
        from .contracts import IR
        _VERB_VOCAB.update(IR["tidy"]["typo_targets"])
    return _VERB_VOCAB


def _scene_words(scope) -> tuple[set, set]:
    """(nouns of this scene a typo may be corrected to, names that are never corrected)."""
    nouns, names = set(), set()
    if scope is None:
        return nouns, names
    for e in list(scope.present) + list(scope.places) + list(getattr(scope, "people", []) or []) + list(getattr(scope, "elsewhere", []) or []):
        for n in _names(e):
            names.update(n.split())
    for e in list(scope.present) + list(scope.places):
        for k in ("role", "kind"):
            if e.get(k):
                nouns.update(_norm(e[k]).split())
    here = scope.here or {}
    try:
        from . import things as T
        for c in T.ordinary(here):
            nouns.add(c)
            nouns.update(T.CLASSES.get(c, {}).get("parts", {}))
    except Exception:                                     # noqa: BLE001 - a place with no catalogue names nothing more
        pass
    nouns.update(k for k in (scope.inventory or {}) if re.fullmatch(r"[a-z]+", k))
    return nouns, names


_SOCIAL: set = set()


def _social_verbs() -> set:
    """The verbs of speech and gesture (VERBS talk, gesture): acts whose effect is on someone's regard for the PC."""
    if not _SOCIAL:
        for v, rx in VERBS:
            if v in ("talk", "gesture"):
                _SOCIAL.update(re.findall(r"[a-z]{3,}", rx.replace("\\s", " ").replace("\\b", " ")))
        _SOCIAL.difference_update({"and", "the", "with", "back", "once", "again", "toward", "towards", "head", "hat", "cap"})
    return _SOCIAL


def register_word(w: str) -> bool:
    """P1-A2: `w` is a word of a register the lexicon does not list (slang, an oath, profanity, an interjection;
    rules/interpret.json phase1.corrector.words), in a common inflection. Such a word is never a typo of another."""
    reg = _p1("corrector").get("words") or ()
    if not isinstance(reg, (set, frozenset)):
        reg = _P1["corrector"]["words"] = frozenset(x.lower() for x in reg)
    w = w.lower().replace("’", "'").strip("'")
    if w in reg:
        return True
    for suf, rep in _SUFFIXES:
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            stem = w[:-len(suf)]
            if stem + rep in reg or (rep == "" and len(stem) > 2 and stem[-1] == stem[-2] and stem[:-1] in reg):
                return True
    return False


def _dialect_word(w: str) -> bool:
    from . import slang as SL
    return SL.is_term(w)


def fix_typos(text: str, scope=None) -> str:
    """Close typos corrected (2026-11): a word that is not English, within one edit of exactly one verb or scene word (two
    edits from seven letters; the first letter kept), when the corrected line reads as an action. Names, quoted words and
    anything else are left as written. P1-A2: a word of slang, an oath or profanity is a word and is never corrected; a
    correction never changes the first letter, and makes a verb of speech or gesture only from that verb's own letters
    transposed or doubled ("thnak"), never from a neighbouring word ("shank" is not "thank")."""
    if not text or QUOTE_RE.search(text) or text.strip().startswith("/") or len(re.findall(r"[A-Za-z]+", text)) < 2:
        return text                                       # one word alone ("NaN") is never guessed into a deed
    nouns, names = _scene_words(scope)
    vocab = _verb_vocab() | nouns
    changed = False
    C = _p1("corrector")
    register = set(C.get("words", ()))                    # P1-A2: slang, oaths and profanity are words, never typos
    social = _social_verbs() if C.get("never_into_social") else set()
    keep_first = bool(C.get("keep_first_letter"))

    def near(lw: str) -> str | None:
        cap = 1 if len(lw) < 7 else 2
        best, hits = cap + 1, []
        for v in vocab:
            if len(v) < 2 or (len(v) < 3 and len(lw) > 3) or (len(lw) <= 4 and v[0] != lw[0]):
                continue
            d = _osa(lw, v, cap)
            if d < best:
                best, hits = d, [v]
            elif d == best:
                hits.append(v)
        if best <= cap and len(hits) > 1:                 # a tie ("wiat": wait, wit): the one made of the same letters swapped
            same = [v for v in hits if sorted(v) == sorted(lw)]
            hits = same if len(same) == 1 else hits
        if best <= cap and len(hits) > 1:                 # a tie ("knck": knock, kick): the one the slip only dropped letters from
            def _sub(a, b):
                it_ = iter(b)
                return all(ch in it_ for ch in a)
            missing = [v for v in hits if len(v) > len(lw) and _sub(lw, v)]
            hits = missing if len(missing) == 1 else hits
        if best > cap or len(hits) != 1:
            return None
        v = hits[0]                                       # P1-A2: these only ever remove a correction, never pick another word
        if keep_first and v[0] != lw[0]:
            return None
        if v in social and sorted(lw) != sorted(v) and re.sub(r"(.)\1+", r"\1", lw) != re.sub(r"(.)\1+", r"\1", v):
            return None                                   # a courtesy only from its own letters ("thnak", "greeet"), never from
        return v                                          # a neighbouring word ("shank", "tank")

    def fix(m):
        nonlocal changed
        w = m.group(0)
        lw = w.lower()
        tail = re.match(r"['’][A-Za-z]+", text[m.end():])
        if tail and _dialect_word(lw + tail.group()):     # "ain't", "y'all": the whole form, never its first piece
            return w
        if len(lw) < 3 or lw in names or lw in vocab or known_word(lw) or register_word(lw) or _dialect_word(lw):
            return w                                      # (phase 64: a dialect, shorthand or slang form is a word, never a typo)
        if w[0].isupper() and not w.isupper() and (m.start() > 0 or re.match(r"\s+[A-Z]", text[m.end():])):
            return w                                      # a capitalised word is a name ("Coll Brand", "the Hart and Hound")
        if len(lw) >= 7:                                  # "thestallholder", "innkiepertwo": two words run together
            for i in range(len(lw) - 3, 1, -1):
                a, b = lw[:i], lw[i:]
                if (a in vocab or known_word(a)) and (b in vocab or known_word(b)) and len(a) >= 2 and len(b) >= 2 and \
                        (a in vocab or b in vocab) and (len(b) >= 4 or b in NUM_WORDS):          # "silverware" is no "silver are": a function word is no second half
                    changed = True
                    return f"{a} {b}"
            for i in range(len(lw) - 2, 3, -1):
                a, b = lw[:i], lw[i:]
                if (b in vocab or b in NUM_WORDS or known_word(b) and len(b) >= 3) and (len(b) >= 4 or b in NUM_WORDS):
                    fa = a if a in vocab else near(a) if len(a) >= 4 and not (C and (known_word(a) or register_word(a))) else None
                    if fa:
                        changed = True
                        return f"{fa} {b}"
        hit = near(lw)                                    # the nearest verb or scene word, when there is exactly one
        if hit:
            changed = True
            return hit
        return w
    out = re.sub(r"[A-Za-z]+", fix, text)
    if changed and (_actionable(out) or _actionable(tidy(out))):
        return out
    return text


def known_share(text: str, names=()) -> float:
    """The share of the line's words (outside quotes) that are English words the engine knows, or names of people and
    places here. 1.0 for a line with no words."""
    ws = re.findall(r"[^\W\d_]+(?:['’][^\W\d_]+)?", QUOTE_RE.sub(" ", text))
    if not ws:
        return 1.0
    nm = {n.lower() for n in names}
    return sum(1 for w in ws if w.lower() in nm or known_word(w)) / len(ws)
