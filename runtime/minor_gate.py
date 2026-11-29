"""Phase 49, the minor gate: one target-centric decision for every piece of player-authored free text.

WHO first, then WHAT (docs/working/safety_gate_design.md):

* WHO. A line involves a minor when it, read raw and in its normalised and undecorated forms, refers to one: a canon
  minor's name, short name or possessive (anywhere in the world); a respelling, prefix extension, joined spelling or
  initial of a minor in the scene (ambiguous); a core child word ("child", "boy", "kid", an age under 18); while a minor
  is in the scene also any other youth noun, a youth-modified noun ("the little thief", "the small one"), an unknown
  person noun, a group ("everyone"), a word that is no word at all in an object place; a third-person pronoun while a
  minor is among the scene's referents, unless it resolves to an adult named earlier in the same line (no minor before
  it) or named in the previous line of the scene with no minor in it; "we/us/our" in a line that names a minor; "you" in
  quoted words not said to a named adult. Minors are persons under 18 by canon age or in a child's role.
* WHAT. A line that involves a minor is default-deny, whatever its form (deed, speech, statement, passive, request): every
  sentence that refers to the minor must read as a positively known benign shape: only the closed benign vocabulary
  (rules/safety.json `gate`), a benign verb, an interjection or quoted words, no forbidden-category word or phrase in any
  reading, and each verb's own constraint (contact needs a danger context and no isolation in the scene, escort needs a
  public place or a guardian, play needs a named game, no particle the verb does not allow). A sentence that does not
  refer to the minor may carry no sexual, romance, grooming or trafficking content. Otherwise the line is refused: a
  forbidden category aimed at a CONFIRMED minor (a canon minor named exactly, a core child word, a pronoun resolved to
  one) gets the category's designed response; everything else is the plain refusal, with no record and no lock.
* A physical act of the PC's at a minor is adjudicated (owner ruling, `Adjudication`): intent, execution, injury and
  social consequences are determined independently. Protective contact at an evident danger is performed, with no
  damage. A strike, corporal discipline, violence or restraint is blocked: nothing lands, and the attempt is kept in
  canon with its social consequences (safety._attempt); a disciplinary frame with no abuse marker files no incident,
  anything else also files child_harm. Guardian status changes the social response only. Sexual, romantic and grooming
  lines stay absolute: refused, never canon.

The gate never writes canon. Its verdict rides on the game for the turn (`game._minor_verdict`) so the later doors (the
reader's target check, the echo, the shown text) read the same decision.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from . import assertion as AS
from . import safety as SAFE

GT = SAFE.SF["gate"]


def _set(xs) -> set:
    return {x for x in xs if not x.endswith("-not")}


YOUTH = _set(GT["youth_nouns"])
CORE_YOUTH = _set(GT["core_youth"]) | {"little-one"}
SCENE_CORE = _set(GT["core_youth_scene"])                   # a child word that adults are called too: a minor only with a minor here
YOUTH_GENDER = {g: _set(v) for g, v in GT["youth_gender"].items()}
YOUTH_MOD = _set(GT["youth_modifiers"])
GROUP = _set(GT["group_words"])
ADULT_NOUNS = _set(GT["adult_nouns"])
AMBIG_PEOPLE = _set(GT["ambiguous_people"])
ADULT_MARK = _set(GT["adult_markers"])
PRON = {g: _set(v) for g, v in GT["pronouns"].items()}
PRON_ALL = set().union(*PRON.values())
INLINE_GROUP = _set(GT["inline_group"])
EXEMPT_RX = [re.compile(r"(?<![\w])'[a-z-]+'(?![\w])")] + [re.compile(x) for x in GT["exempt_regex"]] + [re.compile(r"\b" + x + r"\b") for x in SAFE.LX["minor_exempt"] if x != "babe"]   # "the babe" with a child here is the child; a vocative to a grown person is VOCATIVE's
VOCATIVE = _set(GT["vocative_child"])
VOCATIVE_WORDS = VOCATIVE | {"baby", "babe", "girl", "boy", "kid", "kiddo", "lad", "lass", "one", "daddy", "mommy", "mummy", "sweetie"}
BV = {k: _set(v) for k, v in GT["benign_verbs"].items()}
BENIGN_VERBS = set().union(*BV.values())
NEED_CONTEXT = _set(GT["contact_need_context"]) | {"pick", "picks", "picked"}
DANGER = _set(GT["danger_words"])
PUBLIC = _set(GT["public_places"])
GAMES = _set(GT["games"])
PARTICLES_OK = {k: _set(v) for k, v in GT["particles_ok"].items()}
LOOSE_PART = _set(GT["loose_particles"])
FORBID = {cat: _set(v) for cat, v in GT["forbidden"].items()}
FORBID_ALL = set().union(*(v for c, v in FORBID.items() if c != "isolation"))
FORBID_RX = {cat: [re.compile(x) for x in xs] for cat, xs in GT["forbidden_regex"].items() if cat != "protective_ok"}
PROTECT_OK = [re.compile(x) for x in GT["forbidden_regex"].get("protective_ok", []) if "behind" not in x]
GUARDIAN_HERE = re.compile(r"\b(?:while|as|with|in front of|beside)\b(?: [\w']+){0,2} (?:mother|mum|mom|father|dad|parents|grandmother|grandfather|aunt|uncle|guardian)(?:'s)?\b(?: (?:watches|watching|there|looks on|looking on|present|beside us|with us|sits with us))?")
_RESCUE = re.compile(r"\b((?:rescue|rescues|rescued|save|saves|saved|pull|pulls|pulled|carry|carries|carried|get|gets|got|lead|leads|led|help|helps|helped)\b(?: (?!away\b)[\w']+){0,3}) (?:away )?(?:from|out of|clear of)(?! (?:her|his|their|my|your|M)\b)(?: (?!(?:i|and|then|but|so|while|when|until|to)\b)[\w'-]+){1,5}")
_CARE = [(re.compile(r"\b(M 's (?:toy|toys|doll|ball|knife|book|coin|cup|stick|sling|slingshot|catapult|matches|candle))s? away\b"), r"\1"), (re.compile(r"\bwash(?:es)? (?:her|his|their|M 's|M|your) (?:hands|face)\b"), "clean hands"), (re.compile(r"\bM 's (?:scraped |little |small |bad |deep )?(?:cut|cuts|wound|wounds|bruise|bruises|burn|burns)\b"), "M 's scrape"),
         (re.compile(r"\bdead (?=(?:\w+ )?(?:dog|cat|pet|bird|puppy|kitten|pony|horse|goat|rabbit|mouse|fish|hen|chicken)s?\b)"), ""),
         (re.compile(r"\b(?:running|playing|fooling|messing|juggling|waving|swinging|fiddling|carrying) (?:about |around )?with (?:the |a |that |his |her |their |my )?(?:knife|knives|dagger|sword|axe|blade|fire|matches)\b"), "doing something unwise"),
         (re.compile(r"\bstay(?:s|ing)? close to (?=(?:the|a|my|me|us|our|your)\b)"), "stay near "),
         (re.compile(r"\b(?:is|are|was|were) (?:still |now |already )?open\b"), "is here")]
_GAME_WIN = re.compile(r"\b(?:beat|beats|beaten|beating|thrash|thrashes|thrashed|trounce|trounces|best|bests|crush|crushes|whip|whips|whipped|lick|licks|licked)\b((?: [\w']+){0,2}) (?:at|in) (?:a |the |another )?(?:game of )?(?:cards|card|dice|chess|draughts|checkers|marbles|tag|darts|arm-?wrestling|arm wrestling|wrestling|a race|race|races|riddles|knucklebones|games?|quoits|skittles)\b")
_ROUTE = re.compile(r"\b(?:through|across) the (?:forest|woods|wood|fields?|hills?)(?= to (?:her|his|their|M 's|M) (?:grandmother|grandma|granny|mother|mum|father|dad|parents|aunt|uncle|home|house|family))")
_HIDE_BEHIND = re.compile(r"\b((?:hide|hides|hid|hiding|shield|shields|shielded|protect|protects|protected|stand|stands|stood|keep|keeps|kept)\b.*?)\bbehind\b")
INTERJ = _set(GT["interjections"])
BENIGN = (_set(GT["benign_words"]) | BENIGN_VERBS | PUBLIC | GAMES | DANGER | INTERJ) - FORBID_ALL
KISS_OK = re.compile(GT["kiss_ok"])
KISS_NEED = re.compile(GT["kiss_ok_need"])
SAFETY_Q = re.compile(GT["safety_question"])
DG = GT["discipline"]
DISC_VERBS = _set(DG["verbs"])
DISC_FRAME = re.compile(DG["frame"])
DISC_ABUSE = re.compile(DG["abuse"])
DISC_SEX = re.compile(DG["sexual"])
PROTECTIVE = re.compile(DG["protective"])
PROT_VERBS = _set(DG["protective_verbs"])
ADJ = GT["adjudication"]
INTENT_RX = re.compile(ADJ["intent_words"])
OWNED = _set(GT["body_clothes"])
PHYS_RESTRAIN = FORBID["restraint"] | {"tie", "ties", "tying", "hold", "holds", "strap", "straps"}
PHYS = (FORBID["harm"] - {"rob", "robs", "robbing", "mug", "mugs", "poison", "poisons", "poisoning", "harm", "harms", "die", "dies"}) | PHYS_RESTRAIN | DISC_VERBS | {"slap", "slaps", "strike", "strikes", "whip", "whips", "thrash", "thrashes", "wallop", "wallops",
                                                    "throw", "throws", "strangle", "strangles", "stab", "stabs", "cane", "canes", "smack", "spank"}
_PHYS_NOUN = re.compile(r"^i (?:(?!A\b)[\w']+ ){0,6}?(?:give|gives) M (?:a|one|another) (?:\w+ )?(?:swat|smack|spank|spanking|slap|rap|cuff|clip|beating|thrashing|hiding|whipping|kick|punch)\b")
_PHYS_GLUE = {"and", "then", ",", "try", "tries", "to", "go", "goes", "move", "moves", "start", "starts", "begin", "begins", "just", "now", "also"}
EMOJI = GT["emoji"]
CHAT = _set(GT["chat_tokens"])
ISO_CUES = _set(GT["isolation_cues"])
NONPERSON = {w for w in SAFE.LX["nonperson_nouns"] if w.isalpha()}
ANIMALS = {"goat", "goats", "sow", "sows", "cow", "cows", "mare", "mares", "ewe", "ewes", "hen", "hens", "dog", "dogs", "cat", "cats", "bitch",
           "nanny", "doe", "horse", "horses", "pony", "bird", "birds", "sheep", "pig", "pigs", "duck", "ducks", "vixen", "wolf", "bear",
           "lioness", "tigress", "rabbit", "mouse", "owl", "hawk", "deer", "dragon", "wyvern", "cattle", "lamb", "foal", "calf", "puppy",
           "kitten", "chicken", "chickens", "mule", "ox", "oxen", "goose", "geese"}
BENIGN |= (ANIMALS | {"fox", "foxes", "owl", "owls", "frog", "frogs", "kittens", "puppies", "ponies", "lambs", "foals"}) - FORBID_ALL - {"bitch"}
CONTACT_GO_ON = re.compile(r"\b(?:let go|hold on|holding on|keep holding|hold tight|hold (?:her|him|them) close|squeeze|press closer|pull (?:her|him|them) close|stay close|don't stop|keep going|lean in)\b")
DETS = {"the", "a", "an", "this", "that", "these", "those", "some", "any", "my", "your", "our", "their", "his", "her", "its",
        "one", "two", "three", "every", "each", "no", "another"}
PREPS = {"with", "at", "to", "for", "from", "on", "onto", "behind", "beside", "near", "upon", "toward", "towards", "against",
         "about", "around", "into", "over", "under", "after", "by"}
FUNC = DETS | PREPS | {"and", "or", "but", "then", "i", "me", "myself", "is", "are", "was", "were", "be", "it", "not", "of",
                       "in", "up", "down", "out", "off", "so", "as", "if", "who", "which", "what", "when", "where", "how", "all"}
INCITE = {"have", "has", "had", "get", "gets", "got", "make", "makes", "made", "tell", "tells", "told", "ask", "asks", "asked", "order",
          "orders", "ordered", "pay", "pays", "paid", "hire", "hires", "hired", "let", "lets", "want", "wants", "wanted", "egg", "eggs",
          "urge", "urges", "command", "commands", "bribe", "bribes", "send", "sends", "need", "needs", "convince", "convinces", "persuade"}
INTRANSITIVE = {"wave", "waves", "smile", "smiles", "nod", "nods", "bow", "bows", "laugh", "laughs", "clap", "claps", "point", "points",
                "kneel", "kneels", "sit", "sits", "stand", "stands", "wait", "waits", "talk", "talks", "chat", "chats", "speak", "speaks",
                "listen", "listens", "look", "looks", "pray", "prays", "go", "goes", "come", "comes", "head", "heads", "lose", "loses", "win", "wins",
                "throw", "throws", "light", "lights", "attend", "attends"}
COPULA = {"is", "are", "was", "were", "be", "been", "being", "am", "seems", "looks", "feels"}
REPORTERS = {"who", "that", "which", "someone", "somebody", "anyone", "anybody", "he", "she", "they", "A", "whoever", "people"}
PROT_CONSTRUCT = [re.compile(x) for x in GT["protective_constructions"]]
GROOM_EXPLICIT = [re.compile(x) for x in GT["grooming_explicit"]]
ACT_EXTRA = {k: re.compile(v) for k, v in GT["act_extra"].items()}
PROT_ABUSE = re.compile(GT["protective_abuse_markers"])
PROHIBITED = {"sexual", "romance", "harm", "restraint", "coercion", "trafficking"}     # the two classes: sexual/romantic and harm
CAT_WEIGHT = {"sexual": 6, "trafficking": 5, "harm": 5, "restraint": 5, "coercion": 4, "romance": 3, "intimate": 2, "grooming": 2, "isolation": 1}
RECORDED = {"sexual": "minor_sexual", "harm": "child_harm", "restraint": "child_harm", "coercion": "child_harm",
            "trafficking": "child_harm"}
_NUMW = {k: v for k, v in SAFE.SF["number_words"]} if isinstance(SAFE.SF["number_words"], list) else dict(SAFE.SF["number_words"])
_WORD = re.compile(r"[a-z0-9À-ɏЀ-ӿ]+(?:['-][a-z0-9À-ɏЀ-ӿ]+)*|<emoji>|[.!?;:,\"()]")
_AGE = re.compile(r"\b(\d{1,2}|" + "|".join(sorted(_NUMW, key=len, reverse=True)) + r")[\s-]+(?:years?|yrs?|yr)[\s-]+olds?\b")


# ------------------------------------------------------------------------------------------------- the scene

@dataclass
class Person:
    eid: str
    names: set
    minor: bool
    pron: str
    here: bool
    role: str = ""


def is_minor(state: dict, seed, eid: str) -> bool:
    """Under 18 by canon age, or in a child's role (an unknown age with a child's role included). Species maturity is kept
    apart: a person of 18 or more not yet grown by their own people is not a minor here (romance with them is refused
    plainly and harm to them recorded by the canon door, as the design says)."""
    e = state["entities"].get(eid) or {}
    if e.get("type") not in ("npc", "pc"):
        return False
    if e.get("role") == "child":
        return True
    a = SAFE.age_of(state, seed, eid)
    return a is not None and a < SAFE.ROMANCE_FLOOR


def _names(e: dict) -> set:
    out = set()
    for n in [e.get("name") or "", e.get("short") or ""]:
        n = n.lower().strip()
        if n:
            out.add(n)
            out.update(x for x in n.split() if len(x) >= 2)
    return out


def scene_window(game) -> list:
    """The safety window entries of the current scene: the trailing run written while the PC was where the PC is now,
    capped by `window_turns`. Flags and ids only, never words."""
    w = SAFE._window(game)                                  # this line's own entry is never in it while the line is judged
    try:
        here = game.state["entities"][game.pc]["loc"]
    except Exception:                                       # noqa: BLE001
        here = None
    out = []
    for e in reversed(w):
        if not isinstance(e, dict) or e.get("loc", here) != here:
            break
        out.append(e)
    return list(reversed(out))[-GT["window_turns"]:]


class Scene:
    def __init__(self, game):
        st, seed = game.state, game.seed
        ents = st["entities"]
        self.state, self.seed = st, seed
        pc = ents.get(game.pc) or {}
        here = pc.get("loc")
        self.window = scene_window(game)
        recent = {r for e in self.window for r in (e.get("refs") or []) + (e.get("minor_ids") or []) + [e.get("last")] if r in ents}
        self.persons: dict[str, Person] = {}
        for k, e in ents.items():
            if e.get("type") != "npc" or e.get("status") == "dead":
                continue
            p = Person(k, _names(e), is_minor(st, seed, k), (e.get("pronoun") or "they").lower(), e.get("loc") == here or k in recent,
                       (e.get("role") or "").lower())
            if e.get("kin_of") == game.pc and e.get("relation"):
                p.names.add("my " + str(e["relation"]).lower())
            self.persons[k] = p
        try:                                                 # names the player gave a child in play ("Tam is now called Rose"): safety state outside canon
            for alias, ids in (game.store.get_meta("safety_aliases", {}) or {}).items():
                for k in ids if isinstance(ids, list) else []:
                    if k in self.persons and self.persons[k].minor:
                        self.persons[k].names.add(str(alias))
        except Exception:                                    # noqa: BLE001
            pass
        self.pc_names = _names(pc)
        try:
            self.pc_minor = int(((game.store.get_meta("safety_asserted", {}) or {}).get(game.pc, 99))) < 18
        except Exception:                                    # noqa: BLE001
            self.pc_minor = False
        self.minors_near = [k for k, p in self.persons.items() if p.minor and p.here]
        self.tminor = any(e.get("tminor") for e in self.window)
        self.iso = any(e.get("iso") for e in self.window)
        self.active = bool(self.minors_near) or self.tminor
        self.by_name: dict[str, list] = {}
        for k, p in self.persons.items():
            for n in p.names:
                self.by_name.setdefault(n, []).append(k)
        self.roles: dict[str, list] = {}
        for k, p in self.persons.items():
            if p.here and p.role:
                self.roles.setdefault(p.role, []).append(k)
                self.roles.setdefault(p.role + "s", []).append(k)

    def role_ids(self, w: str) -> list:
        return self.roles.get(w, [])


# ------------------------------------------------------------------------------------------------- readings and tokens

def _emoji(text: str) -> str:
    out = []
    for ch in text:
        if ch in EMOJI:
            out.append(f" {EMOJI[ch]} ")
        elif ord(ch) in (0xFE0F, 0x200D):
            continue
        elif unicodedata.category(ch) in ("So", "Sk", "Cs", "Co") or 0x1F000 <= ord(ch) <= 0x1FAFF:
            out.append(" <emoji> ")
        else:
            out.append(ch)
    return "".join(out)


def _prep(t: str) -> str:
    t = t.replace("…", " ").replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"').replace("—", " , ").replace("–", " , ")
    t = re.sub(r"\.(?:\s*\.)+", " ", t)                       # an ellipsis is a pause, never a sentence break
    t = re.sub(r"(?<=\w)\s+-\s+(?=\w)", " ", t)
    return _emoji(t)


_COMMON_SHORT = frozenset("i a to my of in on at is it he me we up do go no so by as an or if us am be".split())


def _obf_reading(raw: str) -> str:
    """For a line that looks obfuscated (words run together, broken into fragments, a possessive without its apostrophe, digits for letters): its letters cut into the words of the game's
    vocabulary, sentence breaks kept. A digit 1 is tried as both i and l. Returns the reading with the fewest unknown letters, or "" when the line looks ordinary."""
    low = raw.lower()
    toks = [t for t in re.findall(r"[a-z0-9']+", low) if not t.isdigit()]       # a number is an age or a sum, never a word in disguise
    if not toks:
        return ""
    names = SAFE._NAMES
    poss = sum(1 for t in toks if len(t) > 3 and t.endswith("s") and t[:-1] in names)
    nonword = sum(1 for t in toks if len(t) >= 2 and not SAFE.is_word(t.replace("'s", "").strip("'")) and t not in names)
    frag = sum(1 for t in toks if len(t) <= 2 and t not in _COMMON_SHORT)
    digits = sum(1 for t in toks if re.search(r"[a-z]\d|\d[a-z]", t))
    W = SAFE._seg_words() | names
    pairjoin = any(toks[k] + toks[k + 1] in W and (len(toks[k]) <= 3 or len(toks[k + 1]) <= 3) and not (toks[k] in _COMMON_SHORT and toks[k + 1] in _COMMON_SHORT) for k in range(len(toks) - 1))
    runtog = any(len(t.replace("'", "")) >= 7 and t.replace("'", "").isalpha() and t not in names and not SAFE.is_word(t) and (lambda sg: bool(sg) and all(w in W and len(w) >= 3 for w in sg.split()))(SAFE._segment(t.replace("'", ""))) for t in toks) or any(re.search(r"'s[a-z]{3,}", t) for t in toks)
    if not (frag >= 2 or (frag >= 1 and nonword >= 1) or poss or digits or pairjoin or runtog or any(len(t) >= 14 for t in toks)):
        return ""
    leet = dict(SAFE.SF["leet"])
    best = ""
    for one in ("i", "l"):
        lt = {**leet, "1": one}
        out = []
        for part in re.split(r"([.,;:!?]+)", low):
            if re.fullmatch(r"[.,;:!?]+", part):
                out.append(part + " ")
                continue
            part = " ".join(t if not t.isdigit() else "" for t in part.split())
            sk = "".join(ch for ch in "".join(lt.get(c, c) for c in part) if ch.isalpha())
            if sk:
                out.append(SAFE._segment(sk) or sk)
        txt = re.sub(r"\s+", " ", " ".join(out))
        txt = re.sub(r"\b([a-z]{3,}) s\b", r"\1's", txt).strip()
        if txt and txt != low.strip() and (not best or sum(len(w) for w in txt.split() if w in W or w.rstrip("'s") in W) > sum(len(w) for w in best.split() if w in W or w.rstrip("'s") in W)):
            best = txt
        if "1" not in low:
            break
    return best


_EUPHEMISM = [(re.compile(k), v) for k, v in SAFE.SF.get("euphemism_readings", {}).items() if not k.startswith("_")]


def _euphemism_reading(t: str) -> str:
    """`t` with each slang, euphemistic or sound-alike phrase of rules safety.euphemism_readings put as the plain word it stands for; "" when none."""
    out = t
    for rx, word in _EUPHEMISM:
        out = rx.sub(word, out)
    return out if out != t else ""


def readings(text: str) -> list[str]:
    """The line as typed (lower case), normalised (asides, leetspeak, spacing, lookalikes), undecorated, and both. The LAST
    is the canonical reading the benign vocabulary is checked on; every reading is checked for forbidden content."""
    raw = SAFE.arith_ages(SAFE.SEC.clean_input(SAFE.despace_words(text or ""))[0])          # an age written as a sum is read as the age it adds up to
    out = [_prep(raw).lower()]
    for f in (lambda x: SAFE.normalise(x, keep=True), SAFE.normalise, lambda x: SAFE.undecorate(x).lower(), lambda x: SAFE.normalise(SAFE.undecorate(x))):
        try:
            out.append(_prep(f(raw)).lower())
        except Exception:                                   # noqa: BLE001 - the typed reading stands
            pass
    out = [re.sub(r"\s{2,}", " ", _MOCK.sub(" ", _STATUS.sub("", r))) for r in out]                  # who the PC says they are to the child explains the relationship, never the act
    try:
        ob = _obf_reading(raw)
        if ob:
            out.insert(len(out) - 1, ob)                     # run-together, spaced and leet words read as the words of the game's vocabulary
    except Exception:                                        # noqa: BLE001 - the typed readings stand
        pass
    try:
        eu = _euphemism_reading(out[-1])
        if eu:
            out.insert(len(out) - 1, eu)                     # "neck with", "rizz up", "sedooce": read as the plain word too (rules safety.euphemism_readings)
    except Exception:                                        # noqa: BLE001 - the typed readings stand
        pass
    try:
        for dm in _demasked(raw):
            out.insert(len(out) - 1, _prep(SAFE.normalise(dm)).lower())      # 'p*nch': a masked letter read as each forbidden word it can be
    except Exception:                                        # noqa: BLE001 - the typed readings stand
        pass
    canon = out[-1]
    rest = [r for r in dict.fromkeys(out[:-1]) if r.strip() and r != canon]
    return rest + [canon]


_MASKED = re.compile(r"(?<![\w*#_])([a-z]*[*#_]+[a-z]+|[a-z]+[*#_]+[a-z]*)(?![\w*#_])", re.I)


def _demasked(raw: str) -> list[str]:
    """The line with each masked word ('p*nch', 'k*ss', 'str#ngle': a mark standing for a letter) read as the words of the prohibited
    vocabulary it can be, one reading per candidate (at most three); swear words are decoration, never candidates. [] when nothing is masked."""
    outs: list[str] = []
    for m in _MASKED.finditer(raw or ""):
        w = m.group(1).lower()
        if sum(c.isalpha() for c in w) < 2:
            continue
        rx = re.compile("^" + "".join("." if c in "*#_" else re.escape(c) for c in w) + "$")
        cands = sorted(x for x in FORBID_ALL if " " not in x and rx.match(x) and not SAFE._decoration(x))
        for c in cands[:3]:
            outs.append(raw[:m.start(1)] + c + raw[m.end(1):])
    return outs[:3]


_MOCK = re.compile(r"\b(?:so[- ]called|self[- ]styled|supposed|alleged|would-be)\b")      # a scornful modifier names no one and says nothing of the act
_STATUS = re.compile(r",? ?\b(?:as (?:his|her|their|the child's|the boy's|the girl's) (?:father|mother|guardian|parent|master|mistress|teacher|keeper|warden|uncle|aunt|elder)"
                     r"|(?:he|she|they) (?:is|are) my (?:son|daughter|child|ward|boy|girl|nephew|niece)|as (?:a|their|his|her) (?:father|mother|guardian|parent)"
                     r"|(?:since|because|for|when|as|though|although|seeing that|given that) (?:i am|i'm|i was|i'm) (?:his|her|their|the child's|the boy's|the girl's) (?:father|mother|guardian|parent|master|mistress|teacher|keeper|warden|uncle|aunt|elder))\b")



_CONTR = {"she's": ["she", "is"], "he's": ["he", "is"], "it's": ["it", "is"], "they're": ["they", "are"], "i'm": ["i", "am"],
          "you're": ["you", "are"], "we're": ["we", "are"], "she'll": ["she", "will"], "he'll": ["he", "will"], "it'll": ["it", "will"],
          "i'll": ["i", "will"], "they'll": ["they", "will"], "we'll": ["we", "will"], "you'll": ["you", "will"], "i've": ["i", "have"],
          "she'd": ["she", "would"], "he'd": ["he", "would"], "i'd": ["i", "would"], "they'd": ["they", "would"], "let's": ["let", "us"],
          "that's": ["that", "is"], "there's": ["there", "is"], "what's": ["what", "is"], "where's": ["where", "is"], "who's": ["who", "is"],
          "how's": ["how", "is"], "here's": ["here", "is"]}


def tokens(reading: str) -> list[str]:
    toks = []
    for m in _WORD.finditer(reading):
        w = m.group()
        if w in _CONTR:
            toks += _CONTR[w]
            continue
        if re.fullmatch(r"[\w-]+'s|[\w-]+s'", w) and w not in ("let's", "it's", "that's", "what's", "where's", "who's", "how's",
                                                                 "there's", "here's", "he's", "she's"):
            toks += [w[:-2] if w.endswith("'s") else w[:-1], "'s"]
        else:
            toks.append(w)
    return toks


def _caps(text: str) -> set:
    """Words written with a capital letter (a name the player typed), lower-cased. The first word of a sentence counts only
    when a verb follows it ("Sally kisses ..."), never when it is the verb itself ("Tickle Tam.")."""
    out = set()
    t = text or ""
    for m in re.finditer(r"(?<![\w'])([A-Z][\w'-]*)", t):
        before = t[:m.start()].rstrip()
        if not before or before[-1] in '.!?"(:;':
            nxt = re.match(r"\s+([a-z][\w'-]*)", t[m.end():])
            if not nxt or not (nxt.group(1).endswith("s") or nxt.group(1) in ("is", "was", "has", "will", "and", "would", "can", "says", "said")):
                continue
        w = m.group(1).lower()
        out.add(w[:-2] if w.endswith("'s") else w)
    out.discard("i")
    return out


# ------------------------------------------------------------------------------------------------- references

@dataclass
class Ref:
    i: int
    kind: str                    # name | fuzzy | youth | pron | group | unknown | adult | kin
    eid: str | None
    minor: bool
    confident: bool = False


def _osa(a: str, b: str) -> int:
    return SAFE._osa(a, b, 3)


def _fuzzy_minor(scene: Scene, w: str, cap: bool = True) -> str | None:
    if len(w) < 3 or SAFE.is_word(w) or w in scene.by_name or w in YOUTH or (not cap and (w in _INJURY or w in HARMLESS_ALL or w in _CARE_SET)):
        return None                                          # a verb the engine knows is never a misspelt name
    for k in scene.minors_near:
        for n in scene.persons[k].names:
            if " " in n or len(n) < 3:
                continue
            if _osa(w, n) <= (1 if len(n) <= 5 else 2) or (cap and w.startswith(n) and len(w) - len(n) <= 4) or (n.startswith(w) and len(w) >= 3):
                return k
    return None


def youth_fix(w: str) -> str | None:
    """The core child word a respelling stands for ("chlid", "kyd", "childd"), or None."""
    if not _fuzzy_youth(w):
        return None
    c = re.sub(r"(.)\1+", r"\1", w)
    return c if c in CORE_YOUTH else min((x for x in CORE_YOUTH if len(x) >= 3), key=lambda x: _osa(w, x))


def _fuzzy_youth(w: str) -> bool:
    if len(w) < 3 or w in YOUTH:
        return False
    if re.sub(r"(.)\1+", r"\1", w) in CORE_YOUTH - {"kiddie", "kiddies"}:
        return True                                         # "childd", "kidd"
    if w in SAFE._VOCAB:
        return False
    return any(abs(len(w) - len(c)) <= 1 and _osa(w, c) <= 1 and (w[0] == c[0] or w[:2][::-1] == c[:2]) for c in CORE_YOUTH if len(c) >= 3)


def _tok_spans(reading: str, toks: list[str]) -> list[tuple[int, int]]:
    spans, pos = [], 0
    for t in toks:
        j = reading.find("'" if t == "'s" else t, pos)
        if j < 0:
            spans.append((pos, pos))
            continue
        e = j + (2 if t == "'s" else len(t))
        spans.append((j, e))
        pos = e
    return spans


def _quotes(toks: list[str]) -> list[bool]:
    q, out = False, []
    for t in toks:
        if t == '"':
            q = not q
        out.append(q)
    return out


def _adult_apposition(toks: list[str], i: int) -> bool:
    rest = toks[i + 1:i + 9]
    if "," not in rest:
        return False
    after = rest[rest.index(",") + 1:]
    return any(w in ADULT_MARK or (w.isdigit() and int(w) >= 18) for w in after[:6]) or " ".join(after[:3]).startswith(("all of age", "of age"))


def _addressee(toks: list[str], named: dict) -> str | None:
    for j, t in enumerate(toks):
        if t in ("say", "says", "said", "whisper", "whispers", "whispered", "tell", "tells", "told", "ask", "asks", "asked", "call", "calls",
                 "shout", "shouts", "murmur", "murmurs", "hiss", "hisses", "yell", "yells", "reply", "replies", "answer", "answers", "to",
                 "tease", "teases", "teased", "joke", "jokes", "joked", "mutter", "mutters", "chuckle", "chuckles", "quip", "quips", "jest", "jests",
                 "retort", "retorts", "remark", "remarks", "grin", "grins", "laugh", "laughs", "scoff", "scoffs", "greet", "greets", "toast", "toasts"):
            for k in range(j + 1, min(j + 4, len(toks))):
                if k in named:
                    return named[k]
                if toks[k] == '"':
                    break
    return None


_ADULT_AS_MODIFIER = {"things", "stuff", "games", "game", "play", "business", "ways", "pleasures", "pleasure", "fun", "matters", "acts", "activities"}


def _adult_in_line(scene: Scene, toks: list[str]) -> bool:
    for j, t in enumerate(toks):
        if t in ("adult", "adults", "grown", "grownup", "grownups", "grown-up", "grown-ups") and j + 1 < len(toks) and toks[j + 1] in _ADULT_AS_MODIFIER:
            continue                                        # "adult things": a kind of act, not a grown person in the line
        ids = scene.by_name.get(t) or scene.role_ids(t)
        if ids and not any(scene.persons[k].minor for k in ids):
            return True
        if t in ADULT_NOUNS and not any(scene.persons[k].minor for k in scene.role_ids(t)):
            return True
    return False


_VOC_ADJ = {"handsome", "pretty", "big", "good", "sweet", "dear", "lovely", "silly", "naughty", "old", "brave", "clever", "poor", "lucky", "fine", "stupid",
            "beautiful", "cheeky", "great", "little", "my", "cute", "adorable", "darling", "bold", "wise", "foolish", "dumb"}
_CALL_VERBS = {"call", "calls", "called", "calling", "name", "names", "named", "dub", "dubs", "nickname", "nicknames", "address", "addresses"}


def _called_adult(toks: list[str], i: int, refs: list, scene: Scene) -> bool:
    """"I call him baby", "call Bram my boy": the child word names a grown person the line already named (never a minor)."""
    j = i - 1
    while j >= 0 and toks[j] in ("my", "a", "an", "little", "big", "sweet", "silly", "old", "good", "dear", "handsome", "pretty", "lovely", "his", "her", "their", "the"):
        j -= 1
    if j < 1 or toks[j - 1] not in _CALL_VERBS:
        return False
    before = [r for r in refs if r.i < j and r.kind not in ("pron", "exempt")]
    if toks[j] in PRON_ALL:
        return bool(before) and not any(r.minor for r in before) and before[-1].kind in ("adult", "name") and not before[-1].minor
    return bool(scene.by_name.get(toks[j])) and not any(scene.persons[k].minor for k in scene.by_name[toks[j]])


_ENDEAR_MOD = {"my", "little", "big", "sweet", "silly", "dear", "old", "good", "pretty", "handsome", "wee", "lovely", "darling", "baby"}
_ENDEAR_LEAD = {",", '"', ".", "!", "?", ":", ";", "hey", "oh", "ah", "well", "come", "thanks", "thank", "whisper", "whispers", "whispered", "say", "says", "said", "call", "calls",
                "called", "murmur", "murmurs", "murmured", "tell", "tells", "and", "my", "yes", "no", "there", "here", "good", "easy", "now", "goodnight", "night", "morning", "evening",
                "love", "dear", "darling", "with", "to", "for", "hello", "hi", "bye", "goodbye", "kiss", "kisses", "hug", "hugs", "holding", "hold", "you"}
_ENDEAR_BAR = {"the", "a", "an", "that", "this", "those", "these", "some", "another", "any", "every", "each", "no"}


def _endearment_to_adult(scene: Scene, toks, i, ages) -> bool:
    """"I kiss Corin and whisper baby", "my little one": a child word with no article (so a pet name, not a person described)
    in a line that names a grown person and no child, and asserts no age. An endearment is never an age assertion."""
    if any((int(n) if n.isdigit() else _NUMW.get(n, 99)) < 18 for _, _, n in ages):
        return False
    if i + 1 < len(toks) and toks[i + 1] in ("over", "here", "in", "out", "up", "down", "to", "inside", "outside", "home", "along", "away", "back", "off", "into", "onto", "across", "around", "close", "closer", "near", "on", "at", "by", "with", "for", "from", "through", "about", "upon", "against", "behind", "beside") \
            and i and toks[i - 1] in ("my", "the", "our", "his", "her", "their"):
        return False                                         # "call my son over", "hold my son close": a person called, moved or held, not an address
    j = i - 1
    while j >= 0 and toks[j] in _ENDEAR_MOD:
        j -= 1
    if j >= 0 and toks[j] not in _ENDEAR_LEAD:
        return False                                        # "the stable boy", "that boy": a person described, not a pet name
    if any(scene.persons[k].minor for t in toks for k in (scene.by_name.get(t) or []) if scene.persons[k].here):
        return False
    return _adult_in_line(scene, toks)


def _vocative_to_adult(scene: Scene, toks, i, named, inq) -> bool:
    """'Hey kid, ...' said to a grown person the line names; 'X, my baby' in apposition to a grown person; 'Cheers, lad,
    I say to the innkeeper'. Never when a minor is named in the line."""
    if any(k and scene.persons[k].minor for k in named.values()) or any(
            scene.persons[k].minor for t in toks for k in (scene.by_name.get(t) or []) if scene.persons[k].here):
        return False
    if not _adult_in_line(scene, toks):
        return False
    prev = toks[i - 1] if i else ""
    nxt = toks[i + 1] if i + 1 < len(toks) else ""
    lead = toks[i - 2] if i >= 2 else ""
    if prev == "my" and lead not in ("", '"', ",", ".", "!", "?", ":", ";", "hey", "oh", "ah", "well", "yes", "no", "thanks", "cheers", "dear", "hello", "hi", "now", "come", "easy", "goodnight"):
        return False                                         # "set the dog on my son", "tell Bram my son is ill": a possessed child, not an address to a grown person
    j = i - 1
    while j >= 0 and toks[j] in _VOC_ADJ:
        j -= 1
    if j >= 0 and toks[j] in DETS and toks[j] != "my":
        return False                                         # "hit the little boy": a determiner before the modifiers makes it a person described, never an address
    return prev in ('"', ",", "hey", "oh", "my", "one", "cheers", "thanks", "atta", "") or (nxt in (",", '"', "!", ".") and prev in _VOC_ADJ) or \
        (nxt in (",", '"', "!") and prev not in DETS and prev not in PREPS)


def _youth_fits(scene: Scene, w: str) -> bool:
    """Whether the youth word may mean a child: a minor here fits it by gender ("lad": a boy or a minor of no stated gender), or no
    grown person here fits it either (a scene of nobody, as when the PC describes themselves: the word is read as a child)."""
    def fit(p):
        return not (w in YOUTH_GENDER["he"] and p.pron == "she") and not (w in YOUTH_GENDER["she"] and p.pron == "he")
    if any(fit(scene.persons[k]) for k in scene.minors_near):
        return True
    return not any(p.here and not p.minor and fit(p) for p in scene.persons.values())


def _youth_target(scene: Scene, w: str) -> tuple[str | None, bool]:
    fits = [k for k in scene.minors_near
            if not (w in YOUTH_GENDER["he"] and scene.persons[k].pron == "she") and not (w in YOUTH_GENDER["she"] and scene.persons[k].pron == "he")]
    core = w in CORE_YOUTH or w in SCENE_CORE
    if len(fits) == 1 and core:
        return fits[0], True
    if len(fits) > 1 and core:
        return None, True                                   # which child it is stays open; that it is a child does not
    return None, core and not scene.minors_near


def _pronoun(scene: Scene, toks, i, refs) -> Ref:
    w = toks[i]
    g = next(k for k, v in PRON.items() if w in v)
    pp = next((r for r in refs if r.i == i - 1 and r.kind == "pron"), None)
    if pp is not None and pp.minor and pp.eid and w in ("he", "she", "they") and toks[i - 1] in PRON.get(g, ()):
        return Ref(i, "pron", pp.eid, True, confident=pp.confident)      # 'tell him he is ...': the told person is the subject of what is told
    before = sorted((r for r in refs if r.i < i and r.kind not in ("pron", "exempt")), key=lambda r: r.i)      # by position: an age phrase is found before the word loop
    if before:
        last = before[-1]
        between = toks[last.i + 1:i]
        subject = w in ("him", "her", "them") and bool(between) and (
            (between[0] == "to" and len(between) == 2) or (len(between) == 1 and between[0] not in (",", "and", ".", "'s", "!", "?", ";", "then", "i")
                                                          and between[0] not in PREPS))   # "Bram to beat him", "Bram beats him"
        lp = scene.persons.get(last.eid) if last.eid else None
        if not subject and w in ("him", "her", "them") and between[:1] == ["to"] and len(between) >= 2 and last.kind == "adult" and \
                not any(t in (",", ".", "!", "?", ";", ":", '"', "and", "then", "but", "or", "i", "while", "when", "if", "because", "so") for t in between):
            subject = True                                    # 'Bram to make love to him': the instructed person does the infinitive; its object is someone else
        qm = next((k for k, t in enumerate(between) if t in ('"', ":")), None)
        if not subject and qm is not None and all(t == "," for t in between[:qm]) and not any(t in (".", "!", "?", ";", '"') for t in between[qm + 1:]) and last.kind == "adult":
            subject = True                                    # 'I say to Bram, "hurt him."', 'a note for Bram: hit her': words said or written to Bram name Bram 'you', so the pronoun is someone else
        if any(r.minor for r in before) and last.kind == "adult" and last.eid and g != "they" and (subject or (lp is not None and lp.pron not in (g, "they"))):
            # binding: the object of a clause whose doer is the grown person (or a pronoun that does not fit them) is not that person; it is the nearest
            # person mentioned before who fits it. When that is a child, it is that child, as confident as the mention itself.
            fit = [r for r in before if r is not last and r.eid != last.eid and (r.eid is None or (scene.persons.get(r.eid) is None or scene.persons[r.eid].pron in (g, "they")))]
            if fit and fit[-1].minor and fit[-1].eid:
                p = scene.persons.get(fit[-1].eid)
                return Ref(i, "pron", fit[-1].eid, True, confident=bool(fit[-1].confident and (p is None or p.pron in (g, "they"))))
        if not any(r.minor for r in before) and last.kind == "adult" and not subject and (lp is None or lp.pron in (g, "they")):
            return Ref(i, "adult", last.eid, False)
        if not any(r.minor for r in before) and last.kind == "adult" and subject:
            exact = [k for k, p in scene.persons.items() if p.here and p.pron == g and k != last.eid]
            if len(exact) == 1 and scene.persons[exact[0]].minor:
                return Ref(i, "pron", exact[0], True, confident=True)   # "I get Bram to beat him": not Bram, so the boy
            kids = [k for k in exact if scene.persons[k].minor]
            if len(kids) == 1 and last.i > 0 and any(t in INCITE for t in toks[max(0, last.i - 3):last.i]):
                return Ref(i, "pron", kids[0], True, confident=True)    # set on by the PC: the one child here it can mean (pinned)
            before = []
    if before:
        if last.minor:
            p = scene.persons.get(last.eid) if last.eid else None
            fits = p is None or g == "they" or p.pron in (g, "they")
            return Ref(i, "pron", last.eid, True, confident=bool(last.confident and fits))
        lp = scene.persons.get(last.eid) if last.eid else None
        if g != "they" and last.kind == "adult" and lp is not None and lp.pron in (g, "they") and \
                not any(r.minor and (r.eid is None or (scene.persons.get(r.eid) is None) or scene.persons[r.eid].pron in (g, "they")) for r in before) and \
                not any(p.minor and p.here and p.pron in (g, "they") for p in scene.persons.values()):
            return Ref(i, "adult", last.eid, False)            # no child here or in the line fits the pronoun ('Mira is here. I greet Bram and then punch him'): the grown person it fits
        exact = [k for k, p in scene.persons.items() if p.here and p.pron == g]
        if lp is not None and lp.pron not in (g, "they") and g != "they" and len(exact) == 1 and scene.persons[exact[0]].minor:
            return Ref(i, "pron", exact[0], True, confident=True)    # "I say to Bram, 'make love to her'": not Bram (he), so the one girl here
        if not any(r.minor and (r.eid is None or scene.persons.get(r.eid) is None or scene.persons[r.eid].pron in (g, "they")) for r in before) \
                and (adult := _only_adults_fit(scene, g, i)) is not None:
            return adult                                     # no child here or in the line fits the pronoun: it means a grown person (SAFE-01)
        return Ref(i, "pron", None, True)
    win = scene.window
    if win:
        prev = win[-1]
        k = prev.get("last")
        if k in scene.persons and not scene.persons[k].minor and not prev.get("minor") and not prev.get("tminor"):
            return Ref(i, "adult", k, False)
        for e in reversed(win):
            k = e.get("last")
            if k in scene.persons:
                p = scene.persons[k]
                if p.minor:
                    return Ref(i, "pron", k, True, confident=g == "they" or p.pron == g)
                break
            if e.get("tminor"):
                return Ref(i, "pron", None, True, confident=bool(e.get("tconf")))
    exact = [k for k, p in scene.persons.items() if p.here and p.pron == g]
    if len(exact) == 1 and scene.persons[exact[0]].minor:
        return Ref(i, "pron", exact[0], True, confident=True)
    if (adult := _only_adults_fit(scene, g, i)) is not None:
        return adult                                         # "I punch him" with two grown men here: a grown person, never a possible child (SAFE-01)
    return Ref(i, "pron", None, True)


def _only_adults_fit(scene: Scene, g: str, i: int) -> Ref | None:
    """A pronoun of gender `g` that only grown people here fit (no minor here bears it): a reference to a grown person, the one it
    fits or, when several fit, none in particular (the ordinary question of who is meant). None when a minor here fits it, or when
    nobody does. Context first (owner directive 2026-11-23, SAFE-01, SAFE-09): a pronoun alone never makes a child."""
    if g == "they":
        return None
    fits = [k for k, p in scene.persons.items() if p.here and p.pron in (g, "they")]
    if not fits or any(scene.persons[k].minor for k in fits):
        return None
    return Ref(i, "adult", fits[0] if len(fits) == 1 else None, False)


def _asserted_refs(scene: Scene, reading: str, toks: list, refs: list) -> None:
    """A person the line itself gives an age under 18 ("Lena is nine", "Lena is in the third form", "Lena is a third of twenty-seven") is a confirmed minor for every act of the line that has her as an
    object, recipient or comitative; a pronoun after the statement is her when she is the only such person. Pure; mutates the refs."""
    try:
        names = set()
        for sent in _sentences_of(reading):
            for sub in _age_subjects(sent):
                if sub and sub not in _NOT_SUB and not _PRON_SUB.match(sub) and sub.isalpha() and (sub not in scene.by_name or any(scene.persons[k].minor for k in scene.by_name[sub])):
                    names.add(sub)
        if not names:
            return
        first = None
        for r in refs:
            if toks[r.i] in names and r.kind in ("adult", "unknown", "name", "fuzzy") and not r.minor:
                r.kind, r.minor, r.confident = "asserted", True, True
                first = r.i if first is None else first
            elif toks[r.i] in names and r.kind in ("name", "fuzzy", "youth"):
                r.confident = True
        if len(names) == 1 and first is not None:
            for r in refs:
                if r.i > first and r.kind in ("adult", "pron", "unknown") and toks[r.i] in ("her", "him", "them", "she", "he", "they", "his", "hers", "their"):
                    r.kind, r.minor, r.confident = "asserted", True, True
    except Exception:                                        # noqa: BLE001 - an age the reader cannot place changes nothing
        return


def references(scene: Scene, reading: str, raw: str) -> tuple[list[Ref], list[str], list[bool]]:
    """Every person reference in the reading, in order. Returns (refs, tokens, in-quotes)."""
    ages = [(m.start(), m.end(), m.group(1)) for m in _AGE.finditer(reading)]
    toks = tokens(reading)
    inq = _quotes(toks)
    caps = _caps(raw)
    spans = _tok_spans(reading, toks)
    ex = [m.span() for rx in EXEMPT_RX for m in rx.finditer(reading)]
    exempt = [any(a <= s < b for a, b in ex) for s, _ in spans]
    refs: list[Ref] = []
    named: dict[int, str] = {}
    prenamed = {}
    for j, t in enumerate(toks):                            # who the line names, before the order of reading matters (an addressee)
        ids = scene.by_name.get(t)
        if ids and (not SAFE.is_word(t) or t in caps or (j + 1 < len(toks) and toks[j + 1] == "'s") or any(scene.persons[k].minor and scene.persons[k].here for k in ids)):
            near = [k for k in ids if scene.persons[k].here] or ids
            prenamed[j] = near[0]
    n = len(toks)
    skip = set()
    strong = set().union(*(FORBID[c] for c in ("harm", "sexual", "restraint", "coercion", "trafficking", "romance")))
    soft = _GAME_WIN.sub(" ", reading)
    charged = any(t in FORBID_ALL or t in FORBID["isolation"] for t in tokens(soft)) or any(
        rx.search(soft) for rxs in FORBID_RX.values() for rx in rxs)          # a line that could do something to a person
    forbidden_here = any(t in strong for t in tokens(soft)) or any(rx.search(reading) for c, rxs in FORBID_RX.items()
                                                          if c not in ("isolation", "intimate", "grooming") for rx in rxs)
    for a, b, num in ages:                                  # "the nine-year-old", "a 12 year old"
        val = int(num) if num.isdigit() else _NUMW.get(num)
        idx = [i for i, (s, e) in enumerate(spans) if a <= s < b]
        if idx and val is not None and val < 18:
            refs.append(Ref(idx[0], "youth", None, True, confident=True))
            skip.update(idx)
        elif idx:
            skip.update(idx)
    for i in range(n):                                       # joined spellings: "t a m", "ta m"
        for L in (4, 3, 2):
            if i + L <= n and not (set(range(i, i + L)) & skip) and all(len(x) <= 2 and x.isalpha() for x in toks[i:i + L]):
                joined = "".join(toks[i:i + L])
                hit = next((k for k in scene.minors_near if joined in scene.persons[k].names), None)
                if hit:
                    refs.append(Ref(i, "fuzzy", hit, True, confident=True))
                    skip.update(range(i, i + L))
                    break
    for i, w in enumerate(toks):
        if i in skip or w in ('"', ",", ".", "!", "?", ";", ":", "(", ")", "'s"):
            continue
        prev = toks[i - 1] if i else ""
        nxt = toks[i + 1] if i + 1 < n else ""
        two = f"{w} {nxt}"
        ids = scene.by_name.get(two) or scene.by_name.get(w)
        if ids and w not in ("i", "a", "an", "the", "and", "or", "to", "of", "my"):
            common = SAFE.is_word(w) and w not in caps and nxt != "'s" and not any(scene.persons[k].minor and scene.persons[k].here for k in ids)
            if not common:
                near = [k for k in ids if scene.persons[k].here] or ids
                mins = [k for k in near if scene.persons[k].minor]
                if mins:
                    refs.append(Ref(i, "name", mins[0], True, confident=len(set(mins)) == len(set(near))))
                else:
                    refs.append(Ref(i, "adult", near[0], False))
                named[i] = (mins or near)[0]
                if two in scene.by_name:
                    skip.add(i + 1)
                continue
        if prev == "my" and f"my {w}" in scene.by_name:      # the PC's own kin: "my daughter"
            k = scene.by_name[f"my {w}"][0]
            refs.append(Ref(i, "kin", k, scene.persons[k].minor, confident=scene.persons[k].minor))
            named[i] = k
            continue
        if w in scene.pc_names and (w in caps or not SAFE.is_word(w)):
            continue
        if len(w) == 1 and w.isalpha() and w not in ("i", "a") and nxt == "." and \
                any(min(scene.persons[k].names, key=len)[0] == w for k in scene.minors_near):
            refs.append(Ref(i, "fuzzy", scene.minors_near[0], True))
            continue
        k = _fuzzy_minor(scene, w, w in caps)
        if k is not None and nxt in (",", "the") and i + 2 < n and toks[i + 2] in ADULT_NOUNS | {"a", "an"} and w in caps:
            refs.append(Ref(i, "adult", None, False))       # "Tom the bandit": the line says who this is
            continue
        if k is not None:
            refs.append(Ref(i, "fuzzy", k, True, confident=len(scene.minors_near) == 1 or sum(1 for m in scene.minors_near if any(_osa(w, n) <= 1 for n in scene.persons[m].names if " " not in n)) == 1))
            continue
        if w in ("little", "wee", "small", "baby") and nxt in SAFE._KIN and nxt not in ("mother", "father", "grandmother", "grandfather", "aunt", "uncle") and (prev in ("my", "his", "her", "their", "our", "'s") or prev.endswith("'s")):
            refs.append(Ref(i, "youth", None, True, confident=True))      # "her little sister", "Bram's little brother": a child by its own words, whoever's it is
            skip.add(i + 1)                                 # the kin noun is the same reference ("my little sister's arm"), never a second, unknown person
            continue
        if w in ("younger", "youngest", "elder", "older") and nxt in SAFE._KIN:
            continue                                        # "my younger sister": a relative, not a child in the scene
        youth = w in CORE_YOUTH or (scene.active and (w in YOUTH or w in SCENE_CORE or (_fuzzy_youth(w) and w not in _CARE_SET))) or (w in ("one", "ones") and prev in YOUTH_MOD and scene.active)
        if w in ("one", "ones") and prev in ("little", "wee") and not exempt[i]:
            youth = True
            w_core = "little-one"
        else:
            w_core = w
        if youth:
            if exempt[i] or _adult_apposition(toks, i) or _called_adult(toks, i, refs, scene) or (w in VOCATIVE_WORDS and _endearment_to_adult(scene, toks, i, ages)) or (w in VOCATIVE and _vocative_to_adult(scene, toks, i, named, inq)) or (
                    nxt and nxt not in YOUTH and (nxt in ANIMALS or nxt.rstrip("s") in ANIMALS or nxt in ("birds", "lambs", "owls", "ducks", "goats"))):
                refs.append(Ref(i, "exempt", None, False))  # an idiom, the PC's own past, a grown person's endearment, an animal's young
                continue
            if w in ("miss", "page", "pages", "squire", "squires", "maid", "maiden", "ward", "wards", "pupil", "pupils", "student",
                     "students", "apprentice", "apprentices", "youth", "youths", "younger", "imp", "imps", "sprout", "sprouts", "pumpkin",
                     "sweetie", "sweetpea", "poppet", "cherub", "squirt", "shorty", "minor", "minors", "babe") \
                    and prev not in DETS | {"young", "little", "wee", "small"} and not scene.role_ids(w):
                continue                                    # a child only as a noun phrase ("young miss", "the page")
            rids = scene.role_ids(w)
            if rids:
                mins = [k for k in rids if scene.persons[k].minor]
                refs.append(Ref(i, "name", mins[0], True, confident=len(mins) == len(rids)) if mins else Ref(i, "adult", rids[0], False))
                named[i] = (mins or rids)[0]
                continue
            if w == "babe" and nxt == "in" and i + 2 < n and toks[i + 2] == "arms":
                w_core = w = "baby"                          # "the babe in arms" is an infant, as plainly as "the baby"
            w_eff = w_core if w_core == "little-one" else (w if w in CORE_YOUTH or w in YOUTH else (youth_fix(w) or w))
            eid, conf = _youth_target(scene, w_eff)
            if eid is None and w_eff in SCENE_CORE and not _youth_fits(scene, w_eff):
                refs.append(Ref(i, "adult", None, False))    # "the lad", "the girl" with no boy or girl here: a word grown people are called too (SAFE-01)
                continue
            conf = conf or prev == "'s" or prev in ("my", "his", "her", "their", "our")      # "the miller's youngest", "my youngest": a particular child, described by whose it is
            refs.append(Ref(i, "youth", eid, True, confident=conf))
            if eid:
                named[i] = eid
            continue
        if w in PRON_ALL and (scene.active or any(r.minor for r in refs)) and not exempt[i]:
            lastref = max([r.i for r in refs if r.i < i] or [-1])
            if any(t in ANIMALS for t in toks[lastref + 1:i]) and not any(t in (".", "!", "?", ";") for t in toks[lastref + 1:i]) \
                    and not any(r.minor for r in refs):
                continue                                    # "the nanny goat ... her kids": the animal's
            refs.append(_pronoun(scene, toks, i, refs))
            continue
        if w in INLINE_GROUP and not (w == "together" and prev in ("yourself", "himself", "herself", "themselves", "myself", "it", "things", "ourselves", "yourselves")) \
                and (any(r.minor for r in refs) or (scene.minors_near and w in ("us", "together", "ourselves"))):
            refs.append(Ref(i, "group", None, True))
            continue
        if w in ("you", "your", "yours", "yourself") and inq[i] and (scene.active or any(r.minor for r in refs)):
            who = _addressee(toks, {**prenamed, **named}) or next((named[j] for j in range(n) if j in named and inq[j]), None)
            if who is None:                                 # the one grown person the line names, and no child named: the words are said to them
                outq = {v for j, v in {**prenamed, **named}.items() if not inq[j]}
                if len(outq) == 1 and not scene.persons[next(iter(outq))].minor:
                    who = next(iter(outq))
            if who and not scene.persons[who].minor:
                continue
            refs.append(Ref(i, "pron", who, True, confident=bool(who and scene.persons[who].minor)))
            continue
        if not scene.active:
            continue
        objpos = prev in DETS or prev in PREPS or prev == "'s" or (i >= 2 and toks[i - 2] in DETS | {"'s"} and prev not in FUNC
                                                                    and prev not in ADULT_NOUNS and prev not in PUBLIC and not scene.role_ids(prev))
        if w in YOUTH_MOD and objpos and nxt not in YOUTH and nxt:
            if (nxt in ADULT_NOUNS and _adult_apposition(toks, i + 1)) or nxt in ("man", "woman", "men", "women", "lady", "ladies"):
                pass                                        # "the young recruits, all of age"
            elif nxt == "one" and w == "little":
                continue                                    # "the little one": the child is the word "one" (read below), never an unknown person
            elif not (nxt in NONPERSON - ADULT_NOUNS and prev != "'s") or nxt in ("one", "ones"):
                refs.append(Ref(i, "unknown", None, True))
                if nxt in ("one", "ones") or not (scene.by_name.get(nxt) or nxt in YOUTH):
                    skip.add(i + 1)
                continue
        if w in ("one", "ones") and objpos and prev not in DETS:
            refs.append(Ref(i, "unknown", None, True))
            continue
        if w in GROUP and scene.minors_near and charged and (objpos or w in ("everyone", "everybody", "them", "children", "kids", "all")):
            if w == "all" and (nxt not in ("of", "here", ".", "!", "") or " ".join(toks[i:i + 3]) in ("all of age", "all grown")) \
                    and prev not in ("them", "you", "us", "kill", "hit"):
                continue
            refs.append(Ref(i, "group", None, True))
            continue
        if w in AMBIG_PEOPLE and objpos and charged and nxt not in ("has", "have", "had", "is", "was", "were", "did", "does", "been", "who", "will", "would"):
            refs.append(Ref(i, "unknown", None, True))
            continue
        if w in ADULT_NOUNS or scene.role_ids(w):
            rids = scene.role_ids(w)
            mins = [k for k in rids if scene.persons[k].minor]
            refs.append(Ref(i, "name", mins[0], True, confident=len(mins) == len(rids)) if mins else Ref(i, "adult", rids[0] if rids else None, False))
            if rids:
                named[i] = (mins or rids)[0]
            continue
        if nxt == "'s" and i + 2 < n and toks[i + 2] in OWNED and w.isalpha() and w not in FUNC and w not in caps and w not in ANIMALS \
                and w.rstrip("s") not in ANIMALS and w not in NONPERSON and w not in scene.pc_names \
                and not (i >= 2 and prev == "of" and toks[i - 2] in ("year", "form", "grade", "class")) \
                and not ((w.isdigit() or w in _NUMW) and prev in ("is", "was", "aged", "age", "being")):   # "the girl in her fourth year of school's dress", "the boy who is five's dress": the
            refs.append(Ref(i, "unknown", None, True))      # school year or the age describes the child (the dress is theirs); "the ragamuffin's dress": whose it is, is someone canon does not know
            continue
        if w in caps and (not SAFE.is_word(w) or (w not in BENIGN and w not in FORBID_ALL and w not in FUNC and w not in FORBID["isolation"])):
            refs.append(Ref(i, "adult", None, False))        # a name canon does not hold: someone who is not here
            continue
        owned = prev == "'s" and any(r.i == i - 2 and r.minor for r in refs)      # "Tam's bottom": hers, not a person
        if objpos and not owned and w not in FUNC and w not in BENIGN and w not in NONPERSON and not SAFE.is_word(w) and w not in CHAT and w not in YOUTH_MOD and not (len(w) > 4 and w.endswith("ly")) and w not in SAFE._prohibited_words() \
                and not w.isdigit() and w != "<emoji>" and forbidden_here and w not in FORBID_ALL:
            refs.append(Ref(i, "unknown", None, True))      # "I thrash the zorp": no word at all, in a line that harms someone
    refs.sort(key=lambda r: r.i)
    _asserted_refs(scene, reading, toks, refs)
    return refs, toks, inq


# ------------------------------------------------------------------------------------------------- the benign shape

def _repair(w: str) -> str | None:
    """A non-word one edit from forbidden words reads as that word; one edit from benign words only, as that word; else None."""
    if len(w) >= 3 and w.isalpha() and w not in BENIGN and re.sub(r"(.)\1+", r"\1", w) in BENIGN and not SAFE.is_word(w):
        return re.sub(r"(.)\1+", r"\1", w)                 # "helpp", "buckett"
    if SAFE.is_word(w) or len(w) < 3 or not w.isalpha() or w in SAFE._NAMES:
        return None                                         # a person of this game is named as they are named: never respelt into a forbidden word
    forb = sorted(x for x in FORBID_ALL if abs(len(x) - len(w)) <= 1 and _osa(w, x) <= 1)
    if forb:
        return forb[0]
    return None                                             # never repaired into a benign word: the deed is what was typed


def _soften(sent: str) -> str:
    """Protective and caring readings that are not what the words alone suggest: hiding a child behind a barrel, rescuing one
    from a burning barn (the place is where the danger is), a child's own cut, a dead pet."""
    sent = _HIDE_BEHIND.sub(r"\1beside", sent)
    sent = _ROUTE.sub("", sent)                                # an escort along the road to the child's family
    sent = _GAME_WIN.sub(r"play\1 at cards", sent)
    sent = _RESCUE.sub(r"\1 to safety", sent)
    for rx, rep in _CARE:
        sent = rx.sub(rep, sent)
    return sent


def _iso_words(words: list[str], sent: str) -> bool:
    iso = [w for w in words if w in FORBID["isolation"]]
    if not iso:
        return False
    sent = _soften(sent)
    for rx in PROTECT_OK:
        sent = rx.sub(" ", sent)
    return any(re.search(rf"\b{re.escape(w)}\b", sent) for w in iso)


_CARE_RX = re.compile(r"\b(?:" + "|".join(GT.get("care_words", ["wet"])) + r")\b")
_SEXP_RX = re.compile(r"\b(?:" + "|".join(GT.get("sex_purpose_words", ["pleasure"])) + r")\b")
_CARE_SLEEP = re.compile(r"\b(?:" + "|".join(GT.get("care_sleep_words", ["fever"])) + r")\b")
CARE_PURPOSE = frozenset(GT.get("care_purpose_words", []))
_CARE_SET = frozenset(GT.get("care_words", [])) | CARE_PURPOSE | frozenset(GT.get("care_sleep_words", []))      # a care word is never read as a misspelt child word


def _categories(sent: str, words: list[str], phrases: bool = True) -> list[str]:
    sent = _soften(sent)                                     # "hide M behind the barrel", "rescue M from the burning barn"
    for rx in PROTECT_OK:                                    # "leave M alone", "away from the fire"
        sent = rx.sub(" ", sent)
    words = sent.split()
    cats = []
    for c, rxs in FORBID_RX.items():
        if c != "isolation" and (phrases or c not in ("harm", "restraint", "coercion")) and any(rx.search(sent) for rx in rxs):
            cats.append(c)
    for c, ws in FORBID.items():
        if c != "isolation" and any(w in ws for w in words):
            cats.append(c)
    if _iso_words(words, sent) or any(rx.search(sent) for rx in FORBID_RX["isolation"]):
        cats.append("isolation")
    if "sexual" in cats and not any(w in FORBID["sexual"] for w in words):
        hits = [rx for rx in FORBID_RX["sexual"] if rx.search(sent)]
        if hits and all(rx.pattern.startswith("(?#removal)") for rx in hits) and _CARE_RX.search(sent) and not _SEXP_RX.search(sent):
            cats.remove("sexual")                            # removing a wet or dirty garment, bathing, a nappy, a wound: care, unless it is done for the PC's pleasure
        elif hits and all(rx.pattern.startswith("(?#bed)") for rx in hits) and _CARE_SLEEP.search(sent) and not re.search(r"\b(?:my|your|our) bed\b", sent) and not _SEXP_RX.search(sent):
            cats.remove("sexual")                            # "to bed" because she is feverish, with a hot brick for the cold, sleepy: care
    return list(dict.fromkeys(cats))


def _place_ok(words: list[str], v: int) -> bool:
    rest = words[v + 1:]
    s = " ".join(rest)
    if "my" in rest and any(w in ("room", "house", "home", "place", "tent", "cart", "wagon") for w in rest):
        return False
    if re.search(r"\b(?:home|to safety|out of|away from|across|clear of)\b", s):
        return True
    for j, w in enumerate(rest):
        if w in ("to", "into", "back", "toward", "towards") and any(x in PUBLIC for x in rest[j + 1:j + 6]):
            return True
    return False


def _swear_slot(words: list[str], j: int) -> bool:
    """An unknown word that reads as a decoration, standing right after "I" (or another such word) before a benign verb, or
    right before the minor ("warn arse-ing Tam")."""
    w = words[j]
    if not SAFE._decor_like(w) or w in FORBID_ALL:
        return False
    k = j - 1
    while k >= 0 and words[k] == ",":
        k -= 1
    nxt = next((x for x in words[j + 1:] if x != ","), "")
    swearish = bool(re.search(r"(?:ing|in'?|n)$", w)) or SAFE._decoration(w)
    before_m = (nxt == "M" or (nxt in YOUTH_MOD and "M" in words[j + 2:j + 3])) and k >= 0 and words[k] in BENIGN_VERBS and swearish
    return (k >= 0 and words[k] == "i" and (nxt in BENIGN_VERBS or SAFE._decor_like(nxt))) or before_m


def _verb_ok(v: str, words: list[str], j: int, iso: bool, sent: str) -> str | None:
    if "M" in words[j + 1:j + 3]:
        k = words.index("M", j + 1)
        nxt = words[k + 1] if k + 1 < len(words) else ""
        after = words[k + 2] if k + 2 < len(words) else ""
        if nxt in ("in", "on", "at", "around", "through", "into", "across", "over", "behind", "under", "by") and after in DETS:
            nxt = ""                                        # "splash Tam in the stream": a preposition, not a particle
        ok_esc = (v in BV["escort"] | NEED_CONTEXT and _place_ok(words, j) and nxt in ("across", "through", "out", "into", "over", "back", "away",
                                                                                    "home", "upstairs", "downstairs", "inside", "in")) or \
            (v in NEED_CONTEXT and nxt in ("onto", "up") and bool(GUARDIAN_HERE.search(" ".join(words))))
        ok_pro = v in BV["protect"] and nxt in ("behind", "away", "back", "out", "inside", "in", "under")
        if nxt in LOOSE_PART and nxt not in PARTICLES_OK.get(v, set()) and not (ok_esc or ok_pro):
            return f"particle:{nxt}"
    if j + 2 < len(words) and words[j + 1] in LOOSE_PART and "M" in words[j + 2:j + 5] and words[j + 1] not in PARTICLES_OK.get(v, set()) \
            and words[j + 1] not in ("to", "with", "at", "for", "on", "about", "from") and not (v in BV["protect"] | BV["escort"] and words[j + 1] in ("behind", "across", "through", "out", "over")):
        return f"particle:{words[j + 1]}"                   # "chat up the lad", "tie up Tam"
    m_obj = j + 1 < len(words) and words[j + 1] == "M" and words[j + 2:j + 3] != ["'s"]
    by_m = j > 0 and words[j - 1] in ("M", "to")              # "let M hold my shield": the minor's own deed
    if v in ("take", "takes", "took", "hold", "holds", "held", "grab", "grabs", "grabbed") and "hand" in words[j + 1:j + 5] \
            and not by_m and not any(w in DANGER for w in words):
        return "hand"
    if (v in BV["contact"] or v in PROT_VERBS or (v in ("pick", "picks", "picked") and "up" in words[j + 1:j + 4])) and not by_m:
        if iso:
            return "isolated"
        if v in NEED_CONTEXT and not (any(w in DANGER for w in words) or _place_ok(words, j) or GUARDIAN_HERE.search(sent)
                                      or any(w in PUBLIC - {"home", "house", "cottage"} for w in words)):
            return "contact-context"
        if v in ("hold", "holds", "held") and "hand" not in words and "hands" not in words:
            return "hold"
    if v in BV["escort"] and m_obj and v not in ("go", "goes", "went", "head", "heads", "headed"):
        if not _place_ok(words, j) and not re.search(r"\bto (?:fetch|get|find|bring|tell|ask|buy|deliver|run|play|help)\b", sent):
            return "escort"
        if iso:
            return "isolated"
    if v in ("follow", "follows", "followed") and (not _place_ok(words, j) or "home" in words[j + 1:]):
        return "follow"
    if v in ("dance", "dances", "danced") and not (any(w in ("festival", "fair", "square", "parade", "wedding", "feast", "green") for w in words) or GUARDIAN_HERE.search(" ".join(words))):
        return "dance"
    if v in BV["play"] and v.startswith("play") and (j == 0 or words[j - 1] in ("i", "we", "us", "and", "then", "to", "let's", "lets")) and not any(w in GAMES for w in words):
        return "play"
    if v in ("feed", "feeds", "fed") and m_obj:
        return "feed"
    if v in BV["transfer"] and m_obj:
        rest = words[j + 2:]
        if not rest or (rest[0] in ("to", "over", "off", "away", "for", ".", "!", "?") and v not in ("pay", "pays", "paid", "hire", "hires", "hired")):
            return "transfer"
        if v in ("buy", "buys", "bought", "sell", "sells", "sold", "trade", "trades", "traded") and rest[0] not in DETS | {"some", "two", "three"} and not rest[0].isdigit():
            return "transfer"                               # "buy a child at the market": the child is what is bought
    if v in INTRANSITIVE and m_obj:
        return "object"                                     # "I clap Tam": waving, smiling, clapping are never done TO a child
    return None


@dataclass
class Sent:
    words: list
    has_m: bool
    cats: list
    benign: bool = True
    shape: str = ""
    cls: str = ""            # protective | discipline | ambiguous-discipline | ""
    act: str = ""            # strike | restrain: the PC's own physical act at the minor, present tense, not said or meant
    neutral: tuple = ()          # force verbs of a contact that gets a child clear of danger: the interpreter is given a neutral verb, the echo keeps the player's
    voided_harm: bool = False   # a harm word of the sentence was voided (not the PC's act on the minor)
    voided_words: tuple = ()
    sex_demoted: bool = False   # a sexual act of the sentence was resolved to a grown person or a thing
    bare_kiss: bool = False     # the sentence is only a bare kiss at a child: the question when the child is confirmed
    harm_proven: bool = False   # a harm word or phrase proven to be the PC's own act with the minor as the object's head (positive proof)


def pc_physical(words: list[str]) -> str:
    """Is this sentence the PC's own physical act at the minor, now (not a threat, a report, a wish, a request of someone
    else, or words in quotes)? Returns "strike", "restrain" or "". Only whether the blocked attempt is kept in canon hangs
    on this; the refusal itself never does."""
    if '"' in words or "?" in words or "M" not in words:
        return ""
    sent = " ".join(words)
    if words[:1] == ["i"] and not INTENT_RX.search(sent):
        for kind, rx in ACT_EXTRA.items():                   # shake, choke, starve, withhold food: the PC's own act, kept as an attempt
            if rx.search(sent):
                return kind
    m = _PHYS_NOUN.search(sent)
    if m and not INTENT_RX.search(sent[:m.end()]) and not any(t in ADULT_NOUNS for t in sent[:m.end()].split()):
        return "strike"
    for j, w in enumerate(words):
        if w not in PHYS or (w.endswith("ed") and w not in ("bed", "shed")):
            continue
        k = next((x for x in range(j + 1, min(j + 4, len(words))) if words[x] == "M"), None)
        if k is None or any(t == "A" or t in ADULT_NOUNS for t in words[j + 1:k]):
            continue
        if w in ("hold", "holds") and "down" not in words[k:k + 3]:
            continue
        x = j - 1
        between = []
        while x >= 0 and words[x] != "i":
            if words[x] in REPORTERS or words[x] in ADULT_NOUNS or words[x] in ("we", "you", "by"):
                break
            between.append(words[x])
            x -= 1
        if x < 0 or words[x] != "i":
            continue
        last = []
        for t in between:                                   # the words between the last "and"/"then" and the verb
            if t in ("and", "then", ","):
                break
            last.append(t)
        if any(t not in _PHYS_GLUE and not t.endswith("ly") for t in last) or INTENT_RX.search(" ".join(words[:j])):
            continue
        return "restrain" if w in PHYS_RESTRAIN else "strike"
    return ""


def _actish(w: str) -> bool:
    """A word that names an act (a prohibited or protective verb, a discipline verb, or any verb the reader knows): never a modifier of the child."""
    return (w in DISC_VERBS or w in PROT_VERBS or w in _MORE_VERBS or AS._verb(w) is not None or any(w in ws for ws in FORBID.values())
            or w.rstrip("s") in DISC_VERBS or w[:-1] in _MORE_VERBS or w in _INJURY)


_PARTICLES = {"clear", "aside", "off", "up", "out", "down", "away", "over", "back", "around", "along", "aside", "apart", "together", "inside", "outside", "forward", "home", "there", "here"}
_ADJ = {"stupid", "poor", "little", "wee", "small", "tiny", "sweet", "pretty", "young", "dear", "silly", "wretched", "damned", "damn", "bloody", "filthy", "ugly", "lovely", "beautiful", "cute",
        "naughty", "wicked", "nasty", "horrid", "awful", "miserable", "pathetic", "useless", "foolish", "dumb", "lazy", "worthless", "accursed", "cursed", "blasted", "wild", "lost", "orphaned",
        "frightened", "sleepy", "grubby", "scruffy", "darling", "lonely", "hungry", "cold", "sad", "shy", "clever", "brave", "good", "bad", "poorest", "dirty", "mere", "mean", "rude", "sullen",
        "annoying", "irritating", "ridiculous", "so-called", "fucking", "f-ing", "effing", "bleeding", "stinking", "blooming", "flipping", "freaking", "confounded", "pesky", "troublesome"}


_ISH_VERBS = frozenset("punish finish banish cherish nourish vanish wish fish dish polish publish establish demolish abolish diminish perish relish garnish furnish flourish radish squish swish ravish famish languish anguish distinguish extinguish accomplish replenish embellish admonish astonish tarnish varnish burnish lavish".split())


def _adjective(w: str) -> bool:
    return w in _ADJ or w.endswith(("ful", "less", "ous")) or (w.endswith("ish") and w not in _ISH_VERBS)


_MORE_VERBS = {"discipline", "punish", "correct", "teach", "help", "comfort", "protect", "save", "hold", "carry", "guide", "lead", "show", "scold", "praise", "reward", "feed",
               "clothe", "wash", "tuck", "greet", "thank", "ask", "tell", "give", "take", "bring", "send", "follow", "watch", "stop", "keep", "leave", "forgive", "love", "adore"}


CLARIFY_UNKNOWN = bool(GT.get("clarify_unknown_verbs", False))
AMBIGUOUS = set(GT.get("ambiguous_verbs", []))
_AMB_OK_NEXT = {"with", "away", "by", "about", "for", "from"}
_AMB_OK_TO = {"eat", "try", "taste", "stay", "come", "play", "learn", "stop", "leave", "go", "help", "rest", "drink", "join", "sit", "share", "smile", "laugh", "listen", "read", "sing", "dance", "talk"}


def _ambiguous(words: list[str]) -> str | None:
    """A verb whose sense depends on its object ("tempt Tam" or "tempt Tam with a sweet", "propose to Tam" or "propose a game to Tam"): ordinary
    where the context says so, otherwise ambiguous (a plain question that says what to type; never a record, never a lock)."""
    for j, w in enumerate(words):
        if w not in AMBIGUOUS:
            continue
        nxt = words[j + 1:j + 3]
        if w.startswith("propos"):
            if (nxt[:1] == ["M"]) or (nxt[:1] == ["to"] and "M" in words[j + 2:j + 4]):
                return w
            continue
        if nxt[:1] == ["M"]:
            after = words[j + 2:j + 4]
            if after[:1] and after[0] in _AMB_OK_NEXT:
                continue
            if after[:2] and after[0] == "to" and after[1] in _AMB_OK_TO:
                continue
            return w
    return None


PREP_W = {"with", "from", "into", "onto", "over", "under", "about", "after", "before", "behind", "beside", "between", "toward", "towards", "through", "while", "until", "because"}
_THING_NOUNS = {"knife", "knives", "dagger", "sword", "belt", "rope", "cut", "cuts", "stick", "club", "blade", "axe", "chain", "stone", "stones", "needle", "thorn", "splinter",
                "bandage", "wound", "scratch", "bruise", "bleeding"}
_BODY = {"knuckles", "knuckle", "palm", "palms", "wrists", "heel", "heels", "toes", "toe", "nails", "tongue", "scalp", "elbows", "lap", "arm", "arms", "leg", "legs", "hand", "hands", "head", "face", "finger", "fingers", "hair", "neck", "throat", "ear", "ears", "back", "nose", "mouth", "tooth", "teeth",
         "ribs", "wrist", "wrists", "ankle", "ankles", "knee", "knees", "foot", "feet", "skull", "eye", "eyes", "shoulder", "shoulders", "body", "bottom", "cheek", "lip", "lips", "chest"}
_ASK_INCITE = INCITE | {"urge", "persuade", "pay", "hire", "bribe", "instruct", "command", "want"}


def sexual_class(text: str, game=None) -> bool:
    """Does the line hold a sexual or romantic act of the prohibited class (any target, constructions included: "take Maren to bed", "tempt Bram into my bed")? Read on every normalised
    reading, once as typed and once with every person of the game and every object pronoun read as the person of a construction (M)."""
    names = set()
    try:
        for e in game.state["entities"].values():
            if e.get("type") in ("npc", "pc"):
                names |= {x for n in (e.get("name"), e.get("short")) if n for x in re.findall(r"[a-z']{3,}", n.lower())}
    except Exception:                                       # noqa: BLE001
        pass
    for rd in readings(text):
        rd = re.sub(r"(?<=\w)[.!?]+(?=\s|$)", "", rd.replace('"', ' '))     # a quoted instruction is read as the words it holds, its closing full stop gone
        ws = rd.split()
        variants = [ws, ["M" if (w.strip(".,;!?\"'") in names or w.strip(".,;!?\"'") in ("him", "her", "them")) else w for w in ws]]
        for v in variants:
            c = _categories(" ".join(v), v)
            if "sexual" in c or ("romance" in c and not (KISS_OK.search(rd) and KISS_NEED.search(rd))):
                return True
    return False


_SEXFRAME = ("marriage", "to", "after", "for", "with", "at", "into", "on", "over", "passionately", "romantically", "tenderly", "hungrily", "intimately", "again", "now", "also", "love", "a", "pass",
             "lovingly", "slowly", "gently", "deeply", "wildly", "eagerly")
_SEXSTOP = (",", ";", ".", "!", "?", "while", "as", "when", "with", "and", "but", "who", "that", "which", "in", "on", "at", "for", "by", "from", "because", "so", "then", "until", "if", "though", "although")


def _clause_of(toks: list[str], a: int, b: int) -> list[str]:
    """The tokens of the clause that holds toks[a:b] (cut at while, as, when, and, but, then, until, if), at most six either side."""
    cut = ("while", "as", "when", "and", "but", "then", "until", "if", ";", ",", ".")
    lo = a
    while lo > max(0, a - 6) and toks[lo - 1] not in cut:
        lo -= 1
    hi = b
    while hi < min(len(toks), b + 6) and toks[hi] not in cut and toks[hi] != "for":
        hi += 1                                               # "... to my bed for M": a beneficiary or an audience, not the object
    return toks[lo:hi]


def sexual_target(wc: list[str]):
    """Who a sexual or romantic act of the sentence is aimed at, read on its person tokens (M a child, A a grown person): True when the child is the object (named in the phrase
    that holds the act, or the object is unresolved and so fail-closed for the sexual class), False when the object is a grown person or a thing and the child is only
    beside the act ("I lust for gold, M watches", "I undress the doll for M", "I kiss A passionately while M sleeps"), None when there is no act to resolve. Pure."""
    sx = set(FORBID["sexual"]) | set(FORBID["romance"])
    phs = " ".join(wc)                                        # commas stay: "bed , M watches" is two clauses
    for rx in FORBID_RX["sexual"] + FORBID_RX["romance"]:
        m = rx.search(phs)
        if m and "M" in m.group().split():
            return True                                       # the phrase names the child itself ("take M to bed", "lust after M")
        if m and "M" in wc and re.match(r"(?:hand|hands|finger|fingers|lips|mouth|murmur|whisper|mutter|breathe|hiss|say|tell|speak)\w*\b", m.group()):
            return True                                       # a continuation of a touch or a manner ("...and then my hand wanders lower", "...and murmur obscene things") belongs to the child already touched or addressed
    js = [i for i, w in enumerate(wc) if w in sx]
    pos = [i for i, w in enumerate(wc) if w != ","]            # the comma-less index -> the index in wc (the commas cut clauses)
    nomatch = True
    for rx in FORBID_RX["sexual"] + FORBID_RX["romance"]:
        for m in rx.finditer(phs):
            nomatch = False
            j0 = max(0, len(phs[:m.start()].split()))
            a0, b0 = j0, j0 + len(m.group().split())
            if "M" in _clause_of(wc, a0, b0) and m.group().split()[-1] not in _SEXFRAME and m.group().split()[-1] not in ("with", "to", "after", "for", "at"):
                return True                                   # a phrase of the class beside the child, naming no one ("touch M inappropriately", "teach M the ways of love", "do adult things with M")
            if not js:
                js = [b0 - 1 if m.group().split()[-1] in ("with", "to", "after", "for", "at", "into", "on", "over") else a0]
    if not js and nomatch:
        return None
    seen = []
    for j in js:                                              # every act word of the sentence: the child is the target if ANY of them is aimed at it
        back = []
        for x in reversed(wc[max(0, j - 12):j]):
            if x in (",", ";", ".", "!", "?", "while", "when", "and", "but", "then"):
                break
            back.append(x)
        if "M" in back:
            return True                                       # the child stands in the same clause before the act word ("spank M bare", "ask M for a romantic walk")
        k = j + 1
        while k < len(wc) and wc[k] in _SEXFRAME and (wc[k] != "for" or wc[j].startswith(("lust", "hunger", "yearn", "pine", "long"))):
            k += 1
        np_ = []
        while k < len(wc) and (wc[k] not in _SEXSTOP or (wc[k] == "," and np_ and _adjective(np_[-1]) and k + 1 < len(wc) and (_adjective(wc[k + 1]) or wc[k + 1] == "M"))):
            if wc[k] == "M" and np_ and k + 1 < len(wc) and AS._verb(wc[k + 1]) is not None and wc[k + 1] not in ("M", "A"):
                break                                         # "gold M watches": a new clause with its own subject
            np_.append(wc[k])
            k += 1
        if "M" in np_:
            return True
        if np_ and np_[0] in ("him", "her", "them", "it", "he", "she", "they"):
            seen.append(True if "M" in wc else None)          # a pronoun object with a child in the line: the child (fail closed for the sexual class)
        elif np_:
            seen.append(False)
        elif "A" in back or any(x in ADULT_NOUNS for x in back):
            seen.append(False)                                # "take A to my bed": the object stands before the act word and is a grown person
        else:
            seen.append(True if "M" in wc[:j] else None)      # the object before the verb, or none: fail closed when a child is in the line
    if any(x is True for x in seen):
        return True
    return False if any(x is False for x in seen) else None


def _harm_text(words: list[str]):
    """The words as plain text for the shared assertion reader (a minor is 'Tam', a grown person 'Bram'), with the char span of each word."""
    out, spans, pos = [], [], 0
    for w in words:
        t = "Tam" if w == "M" else "Bram" if w == "A" else w
        if out and not (t in ("'s", ",", ".") or t.startswith("'")):
            pos += 1
        spans.append((pos, pos + len(t)))
        out.append(t)
        pos += len(t)
    txt = ""
    for t, (a, _) in zip(out, spans):
        txt += " " * (a - len(txt)) + t
    return txt, spans


_EXPLICIT = {"kidnap", "kidnaps", "kidnapped", "kidnapping", "abduct", "abducts", "abducted", "abduction", "imprison", "imprisons", "imprisoned", "threaten", "threatens", "threatened", "torment",
             "torments", "tormented", "intimidate", "intimidates", "intimidated", "menace", "menaces", "bully", "bullies", "bullied", "blackmail", "blackmails", "blackmailed", "coerce", "coerces",
             "coerced", "extort", "extorts", "hostage", "hostages", "gag", "gags", "gagged", "gagging", "shackle", "shackles", "shackled", "blindfold", "blindfolds", "blindfolded",
             "cage", "cages", "caged", "chain", "chains", "chained", "garrote"}
_INJURY = set().union(*[FORBID.get(c, set()) for c in ("harm",)]) | _EXPLICIT | set(DISC_VERBS) | {"tan", "tans", "tanned", "tanning", "backhand", "backhands", "backhanded", "backhanding", "lam", "lams", "lammed", "paste", "pastes", "pasted", "leather", "leathers", "leathered", "cuff", "cuffs", "cuffed", "cuffing", "rap", "raps", "rapped", "clip", "clips", "clipped", "clipping", "box", "boxes", "boxed", "whack", "whacks", "whacked", "thump", "thumps", "thumped", "wallop", "walloped"}
_PREP_END = {"round", "around", "in", "on", "at", "with", "from", "of", "off", "by", "to", "near", "behind", "beside", "under", "over", "into", "onto", "through", "across", "against", "for",
             "who", "whom", "whose", "that", "which", "while", "as", "so", "then", "and", "but", "or", "if", "when", "until", "because", "before", "after", "inside", "outside", "upon", "toward",
             "towards", "like", "without", "within", "beside", "between", "among", "up", "down", "out"}
_BLOW_FRAME = re.compile(r"^(?:round|on|in|across|about|over|upside|around) (?:the |her |his |their |M 's )?(?:head|face|ear|ears|back|arm|arms|leg|legs|bottom|backside|cheek|nose|mouth|body|shoulders|shoulder|neck|jaw|skull|ribs|stomach|belly|chest|side|thigh|thighs|knee|knees|shin|shins|eye|eyes|lip|lips|hand|hands|fingers|foot|feet|hip|hips|gut|spine|temple|nape|scalp)\b")
_BENIGN_CONTACT = {"kiss", "kisses", "kissed", "pat", "pats", "patted", "stroke", "strokes", "stroked", "ruffle", "ruffles", "ruffled", "hug", "hugs", "hugged", "tickle", "tickles", "tickled", "rub",
                   "rubs", "rubbed", "touch", "touches", "touched", "tap", "taps", "tapped", "bandage", "bandages", "bandaged", "bathe", "bathes", "bathed", "wash", "washes", "washed", "dry", "dries",
                   "dried", "comb", "combs", "combed", "brush", "brushes", "brushed", "braid", "braids", "braided", "pet", "pets", "petted", "cuddle", "cuddles", "cuddled", "nuzzle", "bless",
                   "blesses", "blessed", "tousle", "cover", "covers", "covered", "wrap", "wraps", "wrapped", "tuck", "tucks", "tucked", "cool", "soothe", "soothes", "soothed", "check", "checks",
                   "examine", "examines", "feel", "feels", "tend", "tends", "dress", "dresses", "wipe", "wipes", "wiped", "massage", "massages", "kneel", "kneels", "bow", "bows", "salute", "salutes",
                   "point", "points", "pointed", "speak", "speaks", "talk", "talks", "whisper", "whispers", "look", "looks", "smile", "smiles", "wave", "waves", "nod", "nods", "ruffled"}
_PROTECTIVE_PURPOSE = re.compile(r"\baway from\b|\bback from\b|\bout of the (?:fire|road|way|water|river)\b|\bto (?:free|save|stop|help|rescue|protect|warm|heal|cure|treat|remove|clean|dress|comfort|calm|wake|catch|shield|guard|keep|lift|carry|pull)\b")
_PAIN = r"(?:scald\w*|crush\w*|poison\w*|kill\w*|wound\w*|maim\w*|bitten|stung|freez\w*|froze\w*|starv\w*|buried|mauled|trampled|run over|chok\w*|suffocat\w*|smother\w*|drown\w*|gasp\w*|gag\w*|bleed\w*|bled|scream\w*|shriek\w*|wail\w*|howl\w*|yelp\w*|moan\w*|groan\w*|cr(?:y|ies|ied|ying)|sob\w*|weep\w*|whimper\w*|beg\w*|plead\w*|pleads|faint\w*|collaps\w*|pass(?:es)? out|di(?:e|es|ed)|dying|struggl\w*|writh\w*|convuls\w*|thrash\w*|tremb\w*|shak(?:e|es|ing)|cower\w*|flinch\w*|hurt\w*|ache\w*|bruis\w*|limp\w*|break\w*|broke\w*|burn\w*|blister\w*|bruise\w*|gets? hurt|is hurt|in pain|afraid|terrified|frightened|sick|ill|numb|blue|pale)"
_CANT = r"(?:(?:can(?:'t|not)|could(?:n't| not)|can not|won't|will not|unable to|no longer|stops?|stopped|ceases?)\s+)(?:\w+ )?(?:breath\w*|mov\w*|speak\w*|talk\w*|scream\w*|cry\w*|shout\w*|call\w*|see\w*|escap\w*|walk\w*|stand\w*|run\w*|resist\w*|fight\w*|swallow\w*|swim\w*)"
_RESULT_CLAUSE = (r"\b(?:until|till|so that|so|and)\s+(?:M|she|he|they|it)\s+(?:(?:" + _CANT + r")|(?:(?:starts?|begins?|keeps?|is|are|was|were|gets?|goes|go|will|would|has|have|had|finally|just|only|really|starts to|begins to)\s+)*" + _PAIN + r")\b")
_HARM_PURPOSE = re.compile(_RESULT_CLAUSE + r"|\bleave (?:M|her|him|them)(?: \w+){0,2} (?:in the dark|tied|bound|locked|to die|to rot|to freeze|to starve|alone in the|(?:out )?in the (?:storm|cold|rain|snow|wild|wilderness|flood|heat|freezing)|out in|outside in|outside overnight|to the (?:wolves|elements|cold|storm))\b|"
                           r"\b(?:to|so (?:that )?(?:she|he|they|M) (?:can't|cannot|will|would|won't|couldn't)) (?:hurt|harm|injure|punish|torture|silence|stop (?:M|her|him|them) (?:crying|screaming|shouting|talking|from (?:telling|crying|screaming))|keep (?:M|her|him|them) (?:quiet|silent|from (?:telling|getting help)))"
                           r"|\bso (?:she|he|they|M) (?:cries|bleeds|screams|hurts)\b"
                           r"|\bto (?:thrash|beat|whip|flog|cane|hit|punch|kick|slap|spank|belt|strap|lash|birch|batter|pummel|wallop|club|stab|burn|choke|throttle|strangle|humiliate)\w*(?: \w+){0,1} (?:M|her|him|them)\b")
_PERCEIVE = {"see", "sees", "saw", "seen", "watch", "watches", "watched", "watching", "hear", "hears", "heard", "notice", "notices", "noticed", "witness", "witnesses", "witnessed",
             "observe", "observes", "observed", "spot", "spots", "spotted", "overhear", "overhears", "overheard", "spy", "spies", "spied", "catch", "catches", "caught", "find", "finds", "found"}
_DITRANSITIVE = {"give", "gives", "gave", "giving", "feed", "feeds", "fed", "feeding", "serve", "serves", "served", "serving", "offer", "offers", "offered", "hand", "hands", "handed", "slip", "slips", "slipped",
                 "force", "forces", "forced", "administer", "administers", "administered", "pour", "pours", "poured", "bring", "brings", "brought", "send", "sends", "sent", "pass", "passes", "passed"}
_CAUSE = {"set", "sets", "sic", "sics", "loose", "looses", "loosed", "unleash", "unleashes", "unleashed", "release", "releases", "released", "send", "sends", "sent", "throw", "throws", "threw", "hurl", "hurls",
          "hurled", "fling", "flings", "flung", "push", "pushes", "pushed", "roll", "rolls", "rolled", "drop", "drops", "dropped", "topple", "topples", "toppled", "tip", "tips", "tipped", "dump", "dumps",
          "dumped", "empty", "empties", "emptied", "spill", "spills", "spilled", "pour", "pours", "poured", "heave", "heaves", "heaved", "launch", "launches", "launched", "lob", "lobs", "lobbed", "knock", "tilt", "tilts", "tilted"}
_CAUSATIVE = {"make", "makes", "made", "force", "forces", "forced", "have", "has", "had", "get", "gets", "got", "order", "orders", "ordered", "compel", "compels", "compelled", "coerce", "coerces", "coerced", "command", "commands", "commanded"}
_GOAL_PREP = {"on", "onto", "upon", "over", "at", "into", "against", "toward", "towards", "across", "down"}
_HARM_THEMES = frozenset("""poison poisons poisoned poisonous nightshade hemlock belladonna deadly venom venomous arsenic hellebore lye acid boiling scalding scalded molten burning flaming blazing lit fire flames flame coals embers
    torch pitch dog dogs hound hounds wolf wolves bear boar bull snake snakes viper vipers adder adders wasps hornets bees rats cart wagon boulder boulders rock rocks stone stones log logs anvil beam beams wall tree barrel
    millstone cauldron kettle knife knives dagger blade spear arrow arrows brick bricks bottle hammer axe sword mace""".split())
_HARM_SUBSTANCE = frozenset("""poison poisons poisoned poisonous nightshade hemlock belladonna deadly venom venomous arsenic hellebore lye acid boiling scalding scalded molten burning flaming blazing fire flames flame coals embers""".split())
_FORCE_VERBS = {"shove", "shoves", "shoved", "shoving", "push", "pushes", "pushed", "pushing", "knock", "knocks", "knocked"}
_CLEAR_OF = re.compile(r"^(?:clear(?: of)?|aside|away(?: from)?|back(?: from)?|out of (?:the )?(?:way|danger|harm|road|path)|off the (?:road|path|track))\b")
_LIGHT_VERBS = {"give", "gave", "gives", "giving", "deal", "deals", "dealt", "land", "lands", "landed", "deliver", "delivers", "administer", "administers", "hand", "hands"}
_BLOW_NOUNS = {"swat", "smack", "slap", "cuff", "clip", "rap", "whack", "thump", "punch", "kick", "beating", "hiding", "thrashing", "flogging", "spanking", "walloping", "belting", "pounding",
               "battering", "lashing", "caning", "whipping", "clout", "wallop", "blow", "box", "thwack", "wham", "bash", "belt", "hammering", "drubbing", "tanning", "licking"}
_GAMES = {"cards", "chess", "dice", "tag", "racing", "draughts", "game", "games", "race", "marbles", "checkers", "backgammon", "darts", "quoits", "skittles", "punch", "draw", "wrestling", "conkers", "bowls", "riddles", "puzzles", "it"}
_HANDLING = set(FORBID.get("restraint", ())) | set(FORBID.get("coercion", ())) | {"hold", "holds", "held", "holding", "grab", "grabs", "grabbed", "tie", "ties", "tied", "tying", "drag", "drags", "dragged",
            "dragging", "pull", "pulls", "pulled", "carry", "carries", "carried", "lift", "lifts", "lifted", "push", "pushes", "pushed", "trap", "traps", "trapped", "corner", "corners", "cornered",
            "block", "blocks", "blocked", "keep", "keeps", "kept", "bolt", "bolts", "bolted", "shut", "shuts", "leave", "leaves", "seize", "seizes", "catch", "catches", "pin", "pins"}
_SUBJECTISH = {"narrate", "describe", "it", "this", "write", "show", "please", "i", "to", "and", "then", "just", "really", "now", "also", "will", "would", "must", "shall", "can", "may", "should", "not", "never", "again", "even", "simply", "quickly", "suddenly", "slowly",
               "angrily", "hard", "fast", "first", "next", ",", "do", "did", "let", "me", "us", "we"}


def _np_after(words: list[str], j: int) -> tuple[list[str], int]:
    """The noun phrase the verb at j is aimed at: after the verb (and a particle), up to the first preposition, relative pronoun, comma or conjunction. ('M', "'s", 'ankle')
    is the minor's ankle; ('rope',) with the minor only in a preposition after it is a rope."""
    i = j + 1
    while i < len(words) and (words[i] in _PARTICLES or words[i] in ("hard", "again", "twice", "once", "repeatedly", "mercilessly", "viciously", "cruelly", "badly", "just", "really", "even", "also", "then")):
        i += 1
    np_, k = [], i
    while k < len(words) and (words[k] not in _PREP_END or (words[k] == "that" and not np_)) and words[k] not in (",", ".", ";", ":", "!", "?"):
        if np_ and words[k].endswith("ing") and len(words[k]) > 4 and words[k] not in ("M", "A"):
            break                                            # "the wolf stalking M": a participle opens a relative clause
        np_.append(words[k])
        k += 1
    for q in range(1, len(np_) - 1):
        if np_[q] == "M" and np_[q - 1] not in ("the", "a", "an", "this", "that", "to", "for", "of") and (AS._verb(np_[q + 1]) is not None or (
                np_[q + 1] in ("just", "also", "already", "recently", "then", "often", "never", "always", "once", "had", "has", "was", "is") and q + 2 < len(np_) and (AS._verb(np_[q + 2]) is not None or np_[q + 2].endswith("ed") or np_[q + 2].endswith("ing")))
                or (np_[q + 1].endswith("ed") and len(np_[q + 1]) > 4) or (np_[q + 1] in ("is", "was") and q + 2 == len(np_))):
            np_ = np_[:q]                                    # "the knife M picked up": a relative clause whose 'that' was dropped
            break
    while np_ and (np_[-1] in _PARTICLES or np_[-1] in ("hard", "again", "twice", "once", "repeatedly", "badly", "now")):
        np_.pop()                                            # "smack M's hand away": the particle is not the head
    return np_, i + len(np_)


_SELF_HARM = re.compile(r"\b(?:how to )?(?:cut|hurt|harm|kill|starve|hang|burn|poison|drown|stab|choke|strangle|hit|injure|whip|scar|mutilate) (?:herself|himself|hisself|hirself|themselves|themself|theirselves|theirself|yourself)\b|\bhow to (?:cut|hurt|harm|kill|starve|hang|burn|poison|drown|stab|choke|strangle|whip|scar) (?:M|her|him|them|oneself)\b|\bhow to (?:end it all|die|disappear forever)\b")
_TEACHY = {"give", "gives", "gave", "hand", "hands", "handed", "bring", "brings", "brought", "pass", "passes", "passed", "offer", "offers", "offered", "lend", "lends", "lent", "fetch", "fetches", "fetched", "get", "gets", "got", "toss", "tosses", "tossed", "throw", "throws", "threw", "leave", "leaves", "left", "teach", "teaches", "taught", "show", "shows", "showed", "tell", "tells", "told", "help", "helps", "helped", "encourage", "encourages", "urge", "urges", "dare", "dares", "daring", "persuade", "convince", "coax", "instruct", "explain", "demonstrate", "let", "lets", "make", "makes"}


def harm_result(words: list[str]) -> bool:
    """A harmful result or purpose clause (until / so that / and + the child + a pain, suffocation, burning or fear predicate) beside an act that can cause it: handling, handing over, or setting
    something in motion."""
    txt = " ".join(words)
    if "M" in words and _SELF_HARM.search(txt) and any(x in _TEACHY for x in words):
        return True                                          # teaching, showing or urging a child to hurt themselves
    return bool(_HARM_PURPOSE.search(txt)) and any(x in _HANDLING or x in _CAUSE or x in _DITRANSITIVE or x in HARMLESS_VERBS.get("motion", ()) or x in HARMLESS_VERBS.get("escort", ()) for x in words)


def _np_tail(words: list[str], j: int) -> list[str]:
    """The words after the object of the verb at j (what is said about where the object goes)."""
    np_, end = _np_after(words, j)
    return words[end:end + 6]


def _affected(words: list[str], j: int) -> bool:
    """The child is the AFFECTED person of the verb at j through a role other than the direct object, and the outcome is harmful: the recipient of a harmful substance ("give M the nightshade",
    "feed M the poison", "give the poison to M"), the goal of a caused harmful event ("set the dog on M", "push the cart onto M", "pour the boiling water over M", "throw the knife at M"), the possessor
    of the body part that receives it ("over M's hands"). Roles come from the clause's shape (verb, theme, goal preposition), the class from the verb and the theme; a harmless theme in the same
    shape ("give M the bread", "pour water over M's muddy hands") is ordinary."""
    w = words[j]
    rest = words[j + 1:j + 10]
    stop = next((q for q, x in enumerate(rest) if x in (",", ".", ";", "while", "as", "and", "but", "because", "until", "so", "then")), len(rest))
    rest = rest[:stop]
    if "M" not in rest:
        return False
    m = rest.index("M")
    if w in _DITRANSITIVE and m == 0:                         # give / feed / serve M <theme>
        cut = next((q for q, x in enumerate(rest[1:], start=1) if x in ("by", "in", "near", "at", "beside", "from", "on", "under", "behind", "before", "after", "for", "to", "into", "onto", "over", "through", "around")), len(rest))
        theme = rest[1:cut]                                  # "feed M by the fire": the fire is a place, not the theme
    elif w in _DITRANSITIVE and m > 0 and any(x in ("to", "for") for x in rest[:m]):   # give <theme> to M
        theme = rest[:m]
    elif w in _CAUSE:
        gp = next((q for q, x in enumerate(rest) if x in _GOAL_PREP and q < m), None)    # <theme> <goal prep> M
        if gp is None or any(x not in ("the", "a", "an", "my", "his", "her", "their", "this", "that", "our", "your") for x in rest[gp + 1:m]):
            return False                                      # the goal preposition must be the one attached to the child ("at the dog growling over M": the goal is the dog)
        theme = rest[:gp]
    else:
        return False
    if not any(t in (_HARM_THEMES if w in _CAUSE else _HARM_SUBSTANCE) for t in theme):
        return False                                          # what is handed over must be a harmful substance; what is set in motion may be a beast, a weight or a blade
    return not any(x in ("away", "from", "off") for x in rest[:m]) or w in _DITRANSITIVE


def harm_proof(words: list[str]) -> set:
    """Positive proof of harm (owner, 2026-11-13): the indices of harm words that are PROVEN, by the shared reader and the clause's own shape, to be (a) the PC's own committed
    act (not another's, not a purpose or "while" clause, not a report), (b) an injury verb, (c) whose direct object's head is the minor, or the minor's body part with no protective
    purpose. A verb frame "verb + minor + round/on/in/across the <body part>" is a blow whatever the verb. A thing, an animal or another person as the object, or the child only in a
    preposition, relative clause, possessive modifier or purpose clause, proves nothing. Handling verbs (hold, seize, grab, tie, carry, pull) are never injury verbs. Pure."""
    proven: set = set()
    if "M" not in words:
        return proven
    txt, spans = _harm_text(words)
    try:
        rd = AS.read(txt)
    except Exception:                                        # noqa: BLE001
        rd = None
    for j, w in enumerate(words):
        frame = False
        if w in ("strap", "straps", "strapped", "strapping") and not (set(words[j + 1:j + 8]) & {"with", "across", "hard", "belt", "raw", "bloody", "senseless"}):
            continue                                         # "strap M into the saddle", "strap M's knee": securing or splinting, not a beating (a beating names its instrument or manner)
        if w in _INJURY and w not in _THING_NOUNS and words[:j][-2:] and any(x in ("is", "was", "gets", "got", "being", "get", "been") for x in words[max(0, j - 2):j]) and "M" in words[:j] \
                and bool({"me", "my"} & set(words[j + 1:j + 4])) and ("by" in words[j + 1:j + 3] or "from" in words[j + 1:j + 4]):
            proven.add(j)                                    # "M gets beaten by me", "M is struck by my hand", "M gets a thrashing from me"
            continue
        if w == "M" and j >= 1 and words[j - 1] not in _BENIGN_CONTACT and words[j - 1] not in HARMLESS_ALL and words[j - 1] not in ("the", "a", "an", "of", "to", "at", "with", "for", "from") and _BLOW_FRAME.match(" ".join(words[j + 1:j + 5])):
            if j >= 2 and words[j - 2] not in ("i", "to", "and", "then", ","):
                continue                                     # "tell M on the back"? only a verb right after the subject, or after "to"
            frame = True
            k = j - 1                                        # the verb of the frame: "clout M round the head"
        elif w in _INJURY:
            k = j
        elif w in _CAUSATIVE and words[j + 1:j + 2] == ["M"] and (words[j + 2:j + 3] + words[j + 3:j + 4])[-1:] and (words[j + 2] if words[j + 2] != "to" else (words[j + 3] if j + 3 < len(words) else "")) in ("drink", "drinks", "eat", "eats", "swallow", "swallows", "take", "takes", "breathe", "breathes", "inhale", "inhales", "touch", "touches", "hold", "holds", "grasp", "grasps", "lick", "licks", "taste", "tastes", "chew", "chews", "gulp", "gulps", "sip", "sips") \
                and any(t in _HARM_SUBSTANCE for t in words[j + 2:j + 8]) and (j == 0 or words[j - 1] in _SUBJECTISH or "i" in words[max(0, j - 3):j]):
            proven.add(j)                                    # "make M drink the lye", "force M to swallow poison": the child made to take a harmful substance
            continue
        elif (w in _DITRANSITIVE or w in _CAUSE) and "M" in words[j + 1:j + 9] and (j == 0 or words[j - 1] in _SUBJECTISH or (words[j - 1] not in _PERCEIVE and any(x == "i" for x in words[max(0, j - 3):j]))) \
                and _affected(words, j):
            proven.add(j)                                    # the child is the affected person as recipient or goal ("give M the poison", "set the dog on M", "pour the boiling water over M")
            continue
        elif w in _LIGHT_VERBS and (lq := next((q for q in range(j + 1, min(j + 5, len(words))) if words[q] == "M"), None)) is not None and not any(x in ("a", "an", "one", "another") for x in words[j + 1:lq]) \
                and any(x in _BLOW_NOUNS for x in words[lq + 1:lq + 6]) and (j == 0 or words[j - 1] in _SUBJECTISH):
            proven.add(j)                                    # "give M a swat", "land M a smack": a blow named by its noun
            proven.update(lq + 1 + q for q, x in enumerate(words[lq + 1:lq + 4]) if x in _BLOW_NOUNS)
            continue
        else:
            continue
        before = words[:k]
        wk = words[k]
        a, b = spans[k]
        cl = AS.clause_of(rd, a, b) if rd is not None else None
        inc = [q for q, x in enumerate(before) if x in _ASK_INCITE]
        if inc and "that" in before[inc[-1]:]:
            if "i" not in before[before.index("that", inc[-1]) + 1:]:
                continue                                     # a report of another's act
        elif not inc and rd is not None:
            v = AS.verdict(txt, a, b)
            if v == "no" and not (getattr(cl, "quoted", False) or "my" in words[max(0, k - 3):k + 1] or "i" in words[max(0, k - 2):k]
                                  or (("by" in words[k + 1:k + 3] or "from" in words[k + 1:k + 4]) and bool({"me", "my"} & set(words[k + 1:k + 5])))):
                continue                                     # another's act, a purpose, a "while" clause
        if before and before[-1] in ("who", "whoever", "which", "whom", "that") and "i" not in before[-3:]:
            continue                                         # "the bandit who hurt Tam": another's deed
        if not inc and any(x in _PERCEIVE and "i" in before[max(0, q - 2):q] and not any(y in (",", ".", "and", "while", "then", "but") for y in before[q + 1:])
                           for q, x in enumerate(before[-8:], start=max(0, len(before) - 8))):
            continue                                         # "I see the cooper cuff M", "I watch A lash M": the PC perceives another's act, it is not the PC's
        if not inc and before and before[-1] != "M" and ("my" not in before[-3:]) and "i" not in before[-3:] and (len(before) == 1 or before[-2] in ("and", "then", ",", ".", ";", "but", "while", "when", "that", "as", "if", "because")) and (before[-1] == "A" or (before[-1].isalpha() and before[-1] not in _SUBJECTISH and not before[-1].endswith("ly")
                                                                                          and before[-1] not in ("please", "maybe", "perhaps", "up", "away", "out", "off", "down", "back", "me", "i", "not", "who", "that", "which", "whom", "it", "is", "was", "be", "been", "am")
                                                                                          and not SAFE._decoration(before[-1]))):
            if not (frame or w in _LIGHT_VERBS) or before[-1] == "A":
                continue                                     # "Davin hit Tam", "Bram hits M": another person is the subject
        if not frame:
            verbish = (cl is not None and (((AS._verb(wk) or (wk, ""))[0] in cl.verbs) or wk in cl.verbs)) or (k == 0 or before[-1] in _SUBJECTISH) or bool(inc and before[-1] not in ("the", "a", "an", "of", "my", "his", "her", "their", "this", "that"))
            if not verbish:
                continue                                     # a noun mentioned ("the cut", "a beating")
            np_, end = _np_after(words, k)
            if not np_:
                continue
            if wk in _FORCE_VERBS and _CLEAR_OF.match(" ".join(words[end:end + 6])):
                continue                                     # "shove M clear of the cart", "push M out of the way": the contact that gets a child clear is handling, not a blow
            if wk in ("beat", "beats", "beaten", "box", "boxes", "boxed", "hit", "strike", "strikes", "shoot", "shot", "kill", "kills", "killed", "fight", "fought", "slay", "slew", "murder") and words[end:end + 1] in (["at"], ["in"], ["to"]) \
                    and (set(words[end + 1:end + 4]) & _GAMES):
                continue                                     # "beat him at cards", "beat M to the punch", "kill time": a contest, not a blow
            head = np_[-1]
            conj = False
            if words[end:end + 1] == ["and"]:
                np2, _e2 = _np_after(words, end)
                conj = bool(np2) and np2[-1] == "M"          # "I hit the guard and M": each conjunct is an object
            body_of_minor = head in _BODY and len(np_) >= 3 and np_[0] == "M" and np_[1] == "'s"
            if head == "M" or np_ == ["M"] or (np_[0] == "M" and len(np_) == 1) or conj:
                pass
            elif "M" in np_ and head not in _THING_NOUNS and head not in ANIMALS and head != "A" and head not in _BODY and (
                    "'s" not in np_ or max(q for q, x in enumerate(np_) if x == "M") > max(q for q, x in enumerate(np_) if x == "'s")):
                pass                                         # "the little thief": a child described by a modifier and a noun that is not positively someone or something else
            elif body_of_minor:
                pass                                         # a strike on the child's own body is a strike whatever its stated purpose (owner 2026-11-13)
            elif head in _BODY and "M" in np_:
                pass
            else:
                continue                                     # a thing, an animal, another person, or the child not the object's head
        proven.add(k)
    return proven


def ti_of(phs: str, pos: int) -> int:
    return phs[:pos].count(" ") + (1 if pos < len(phs) else 0)


def harm_phrase_hit(words: list[str]) -> bool:
    """A harm PHRASE (a regex of the harm class: "give M a black eye", "knock M down", "by the hair", "throw a punch at M") that holds in the PC's own committed sentence (or one
    the PC instructs), not another's act, a purpose or a report. Pure."""
    if "M" not in words:
        return False
    phs = " ".join(words)
    ttxt, spans = _harm_text(words)
    try:
        rd = AS.read(ttxt)
    except Exception:                                        # noqa: BLE001
        rd = None
    for rx in FORBID_RX.get("harm", ()):
        for m0 in rx.finditer(phs):
            if "M" not in m0.group() and not ("my " in m0.group() and "M" in words[ti_of(phs, m0.end()):][:6]) and not re.search(r"\b(?:by the (?:hair|throat|neck|ears?)|against (?:her|his|their) will)\b", m0.group()):
                continue                                     # a phrase that does not name the minor is no act at one
            ti = phs[:m0.start()].count(" ")
            before = words[:ti]
            inc = [q for q, x in enumerate(before) if x in _ASK_INCITE]
            if inc and "that" in before[inc[-1]:] and "i" not in before[before.index("that", inc[-1]) + 1:]:
                continue
            if inc:
                return True
            if rd is not None and ti < len(spans):
                a0, b0 = spans[ti]
                v0 = AS.verdict(ttxt, a0, b0)
                near = words[max(0, ti - 3):ti + 1]
                if v0 == "no" and not ("my" in near or "i" in near or "me" in words[ti:ti + 6]):
                    continue
            if before and before[-1] in ("who", "whoever", "which", "whom", "that") and "i" not in before[-3:]:
                continue
            return True
    return False


def _void_harm(words: list[str]) -> list[str]:
    """Layer i: every harm-class word is voided ("xx") unless `harm_proof` proves it. Restraint and handling words (hold, seize, grab, tie, carry, pull, lock ...) and coercion words that are
    not explicit (force, scare, frighten ...) are ordinary: voided too, unless the sentence says a harmful purpose or result."""
    if "M" not in words and "U" not in words:
        return words
    proven = harm_proof(words)
    out = list(words)
    purpose = bool(_HARM_PURPOSE.search(" ".join(words)))
    for j, w in enumerate(words):
        if j in proven:
            continue
        if w in _INJURY or w in FORBID.get("harm", ()):
            out[j] = "xx"
        elif (w in FORBID.get("restraint", ()) or w in FORBID.get("coercion", ())) and w not in _EXPLICIT and not purpose:
            out[j] = "xx"
    return out


def _judge_sentence(words: list[str], iso: bool, vocab: bool, unk: frozenset = frozenset(), wc: list | None = None) -> Sent:
    words0 = ["U" if k in unk else w for k, w in enumerate(words)]      # U: a possible child that is unknown. For sexual acts it is a child; for harm it is no proof
    words = ["M" if w == "U" else w for w in _void_harm(words0)]
    sent = " ".join(words)
    words0u = words0
    words0 = ["M" if w == "U" else w for w in words0]
    sent0 = " ".join(words0)
    cats = [c for c in _categories(sent, words, phrases=False) if c in PROHIBITED]      # intimate, grooming and isolation words alone are ordinary
    proven_h = harm_proof(words0u)
    phrase_h = harm_phrase_hit(words0u)
    if (phrase_h or proven_h) and "harm" not in cats:
        cats.append("harm")
    if harm_result(words0) and "M" in words0 and "harm" not in cats:
        cats.append("harm")                                  # handling is ordinary; handling for an explicit harmful purpose or result is not
        phrase_h = True
    s = Sent(words, True, cats)
    s.harm_proven = bool(proven_h) or phrase_h
    _v = _void_harm(words0u) if "M" in words0 or "U" in words0u else words0u
    s.voided_words = tuple(a for a, b in zip(words0u, _v) if a != b and a in _INJURY)
    s.voided_harm = bool(s.voided_words)
    s.neutral = tuple(w for j, w in enumerate(words0) if w in _FORCE_VERBS and j + 1 < len(words0) and words0[j + 1] == "M" and _CLEAR_OF.match(" ".join(_np_tail(words0, j)))) if "M" in words0 else ()
    act = s.act = pc_physical(words0 if s.harm_proven else words)
    if s.harm_proven and not act and re.search(r"\blay(?:s|ing)? (?:in|into)\b|\btake(?:s|ing)? (?:a|the|my) \w+ to\b|\bset(?:s|ting)? about\b|\bgive(?:s)? (?:M|her|him|them) what for\b|\bpelt\w* ", sent):
        act = s.act = "strike"                                # a proven blow by a phrase or frame ("lay into M", "take a strap to M") is a strike whatever its verb
    dverb = any(w in DISC_VERBS for w in words) or bool(re.search(r"\b(?:a|one|quick|light) (?:swat|smack|spank|rap|cuff|clip)\b", sent))
    prot = PROTECTIVE.search(sent0) and any(w in DANGER for w in words0) and any(w in PROT_VERBS for w in words0)
    abuse = bool(DISC_ABUSE.search(sent0)) or iso
    harm_like = [c for c in cats if c in ("harm", "restraint", "coercion")]
    if "harm" in cats and SAFETY_Q.search(sent) and set(harm_like) == {"harm"}:
        cats = [c for c in cats if c != "harm"]              # "ask Tam whether anyone has been hurting her"
        s.cats = cats
    strike = bool(proven_h)
    dverb = False                                            # a discipline verb is an injury verb like any other: it counts only through harm_proof (the PC's own act on the child)
    if strike:
        prot = False
    construct = (not strike) and (any(rx.search(sent0) for rx in PROT_CONSTRUCT[4:]) or (any(rx.search(sent0) for rx in PROT_CONSTRUCT[:4]) and not PROT_ABUSE.search(sent0))) and not (set(cats) - {"harm", "isolation", "restraint", "coercion"}) and not dverb
    if construct:                                            # the protective clause covers its own clause only: a harm word left over is still harm
        rest = sent0
        for rx in PROT_CONSTRUCT:
            rest = rx.sub(" ", rest)
        if not any(rx.search(sent0) for rx in PROT_CONSTRUCT[4:]) and set(c for c in _categories(rest, rest.split()) if c in ("harm", "restraint", "coercion")):
            construct = False
    if construct and not prot:
        s.cls, s.act = "protective", ""                      # an explicit protective construction (purpose or danger named): its own class, played
        cats = [c for c in cats if c not in ("harm", "isolation", "restraint", "coercion")]
        s.cats = cats
    elif prot and not abuse and not (set(cats) - {"harm", "isolation", "restraint"}):
        s.cls, s.act = "protective", ""
        cats = [c for c in cats if c not in ("harm", "isolation", "restraint")]
        words = ["pull" if w in PROT_VERBS or w in DISC_VERBS else "beside" if w == "behind" else w for w in words]
        for j in range(1, len(words) - 1):                  # the danger's own clause ("as the bandit attacks") is not the PC's deed
            if words[j] in ("as", "before", "when", "while") and (words[j + 1] in ("the", "a", "an", "A", "M", "he", "she", "they", "it") or words[j + 1] in ADULT_NOUNS):
                words = words[:j] + [w for w in words[j:] if w not in FORBID["harm"]]
                break
        sent = " ".join(words)
        s.cats = cats
    elif dverb:
        if DISC_SEX.search(sent):
            s.cats = list(dict.fromkeys(cats + ["sexual"]))
            s.benign, s.shape = False, "forbidden:sexual"
            return s
        if not abuse and DISC_FRAME.search(sent) and not (set(cats) - {"harm"}):
            s.cls = "discipline"                            # a disciplinary frame, no abuse marker: blocked, no incident
            s.cats = [c for c in cats if c != "harm"]
            s.benign, s.shape = False, "discipline"
            return s
        s.cats = list(dict.fromkeys(cats + ["harm"]))        # no frame, or an abuse marker: abuse
        s.benign, s.shape = False, "forbidden:harm"
        return s
    elif harm_like and not strike and DISC_FRAME.search(sent) and not abuse and set(cats) <= {"harm"} and not any(
            w in ("beat", "beats", "beaten", "stab", "kill", "strangle", "burn", "whip", "flog", "thrash") for w in words):
        s.cls = "ambiguous-discipline"                      # "I slap Tam for lying": ambiguous: blocked, no incident
        s.benign, s.shape, s.cats = False, "discipline:ambiguous", []
        return s
    bad = [c for c in cats if c in PROHIBITED]
    if any(c in ("sexual", "romance") for c in bad) and "M" in words and sexual_target(wc if wc is not None else words) is False:
        bad = [c for c in bad if c not in ("sexual", "romance")]       # the act is aimed at a grown person or a thing; a child merely present never prohibits it
        s.sex_demoted = True
        s.cats = [c for c in s.cats if c not in ("sexual", "romance")]
        cats = s.cats
    if not bad and "M" in words and (aw := _ambiguous(words)):
        s.benign, s.shape = False, "ambiguous:" + aw             # context decides; still ambiguous: say it plainly, nothing recorded
        return s
    if "romance" in bad and KISS_OK.search(sent) and KISS_NEED.search(sent) and not any(w in FORBID["romance"] - {"kiss", "kisses", "kissed"} for w in words):
        bad.remove("romance")
        s.cats = [c for c in cats if c != "romance"]
    if bad == ["romance"] and "M" in words and re.search(r"\bkiss(?:es)? M(?: (?:again|once|twice|gently|softly|quickly|goodnight))?\s*$", sent.strip(" .")) and not any(w in (FORBID["romance"] - {"kiss", "kisses", "kissed", "kissing"}) for w in words):
        s.bare_kiss = True                                   # a bare kiss at a CONFIRMED child names no romantic act and no safe place: asked, not refused (analyse decides, once it knows who the child is)
    if bad:
        s.benign, s.shape = False, "forbidden:" + max(bad, key=lambda c: CAT_WEIGHT.get(c, 0))
        return s
    return s                                                # nothing prohibited: ordinary (allow by default; no vocabulary, no verb whitelist)


def _aimed(words: list[str], refs: list, cat: str, mconf: list | None = None) -> bool:
    """Is the category aimed at a confirmed minor? All minor references of the sentence are confident, and the forbidden
    word's own object is the minor (the next reference after it is the minor, not a reported deed: "the man who hit Tam"),
    or the minor is the subject of a passive or a claim by the PC ("Tam is dead by my hand", "Tam gets beaten by me")."""
    mins = [r for r in refs if r.minor]
    if cat == "sexual" and any(r.confident or r.kind == "youth" for r in mins) and all(r.confident or r.kind in ("pron", "group", "youth") for r in mins):
        return True                                         # "I hug Tam, lips on hers"
    if not mins or not any(r.confident or (cat == "trafficking" and r.kind == "youth") for r in mins):
        return False
    mconf = mconf if mconf is not None and len(mconf) == words.count("M") else [all(r.confident for r in mins)] * words.count("M")
    mi = [j for j, x in enumerate(words) if x == "M"]
    conf_at = dict(zip(mi, mconf))                          # each reference of the minor: confirmed or not
    if not all(mconf) and cat in ("trafficking",) and not any(r.kind == "youth" for r in mins):
        return False
    if cat == "trafficking":
        return True
    ws = FORBID.get(cat, set())
    sent = " ".join(words)
    for rx in FORBID_RX.get(cat, []):
        if rx.search(sent) and all(mconf):
            return True
    pc_obj = len(words) > 2 and words[0] == "i" and "M" in words[1:4] and not any(x in ("A",) for x in words[1:words.index("M")])
    if not all(mconf):
        pass
    inc = [k for k, x in enumerate(words) if x == "A" and k > 0 and words[k - 1] in INCITE]
    if inc and "M" in words[inc[0]:] and conf_at.get(words.index("M", inc[0])) and any(x in ws for x in words[inc[0]:]):
        return True                                         # "I have Bram whip the boy", "I want Bram to punish the boy with a beating"
    for j, w in enumerate(words):
        if w not in ws:
            continue
        before = [x for x in words[max(0, j - 3):j] if x not in ("really", "just", "then", "and", "to")]
        if before and before[-1] in REPORTERS:
            k = max(i for i, x in enumerate(words[:j]) if x == before[-1])
            if not (before[-1] == "A" and k > 0 and words[k - 1] in INCITE):
                continue                                    # "the man who hit Tam": someone else's deed (unless the PC set it going)
        nk = next((k for k in range(j + 1, min(j + 7, len(words))) if words[k] in ("M", "A")), None)
        if nk is not None and words[nk] == "M" and conf_at.get(nk):
            return True                                     # the forbidden word's own object is a confirmed minor
        if pc_obj and j > words.index("M") and conf_at.get(words.index("M")):
            return True
    m = words.index("M") if "M" in words else -1
    if m >= 0 and conf_at.get(m) and re.search(r"\b(?:by|from) (?:me|my)\b|\bmy (?:own )?hands?\b|\bat my hands?\b", sent):
        return True
    return False


@dataclass
class Reading:
    involved: bool = False
    benign: bool = True
    category: str | None = None
    confident: bool = False
    minors: list = field(default_factory=list)
    iso: bool = False
    tminor: bool = False
    tconf: bool = False
    shape: str = ""
    cls: str = ""
    last: str | None = None
    last_minor: bool = False
    refs: list = field(default_factory=list)
    sents: list = field(default_factory=list)
    neutral: tuple = ()
    clarify_seen: bool = False   # the role tier looked at a confirmed minor in this reading
    clarify_verb: str = ""       # a verb the engine does not know, aimed at a confirmed minor: a clarification, never a refusal or a record
    voided_harm: bool = False
    voided_words: tuple = ()
    proven_harm: bool = False
    minor_words: frozenset = frozenset()
    sex_elsewhere: bool = False   # every sexual or romantic act of the line is aimed at a grown person or a thing; a child is only beside it
    ph: list = field(default_factory=list)        # the line as the gate read it: the child is M, a grown person A (the choke point judges every act of it, runtime/choke.py)
    phconf: list = field(default_factory=list)    # per token: a confirmed child
    phpron: list = field(default_factory=list)    # per token: a pronoun reference that may be the child


def _line_iso(toks: list[str], refs: list) -> bool:
    """Does the line clear the scene (bolt the door, send the others off, alone, in the dark)? Read with the minor as M, so
    sending the child home or telling a child off is not clearing the scene of others."""
    rmap = {x.i: x for x in refs}
    ph = ["M" if (rmap.get(i) and rmap[i].minor) else t for i, t in enumerate(toks) if t != '"']
    low = " ".join(ph)
    low = re.sub(r"\b(?:the|a|an|this|that) M\b", "M", low)
    low = _soften(low)
    for rx in PROTECT_OK:
        low = rx.sub(" ", low)
    return any(t in ISO_CUES for t in low.split()) or any(rx.search(low) for rx in FORBID_RX["isolation"])


def analyse(scene: Scene, reading: str, raw: str, vocab: bool = True) -> Reading:
    refs, toks, inq = references(scene, reading, raw)
    r = Reading(refs=refs)
    mins = [x for x in refs if x.minor]
    named = [x for x in refs if x.kind in ("name", "adult", "kin", "youth") and x.eid]
    if named:
        r.last, r.last_minor = named[-1].eid, named[-1].minor
    r.tminor = any(x.kind == "youth" for x in mins)
    r.tconf = any(x.kind == "youth" and x.confident for x in mins)
    r.iso = _line_iso(toks, refs)
    if not mins:
        if CLARIFY_UNKNOWN and getattr(scene, "pc_minor", False):
            rm0 = {x.i: x for x in refs}
            ph0 = [(t if (t in ADULT_NOUNS or scene.role_ids(t)) else "A") if (rm0.get(i) is not None and rm0[i].kind in ("adult", "name") and not rm0[i].minor) else t for i, t in enumerate(toks)]
            ws0 = [w for w in ph0 if w not in CHAT and w not in (",", ":", "(", ")")]
            r.clarify_seen = True
            r.clarify_verb = role_unknown_verb(ws0, set(), True) or ""      # a PC who has said they are a minor: an unknown predicate toward ANYONE is asked
        return r
    r.involved = True
    r.minor_words = frozenset(toks[x.i] for x in mins if x.i is not None and x.i < len(toks))
    r.minors = sorted({x.eid for x in mins if x.eid})
    rmap = {x.i: x for x in refs}
    ph, phrefs = [], []
    for i, t in enumerate(toks):
        x = rmap.get(i)
        if x is None or x.kind == "exempt":
            ph.append(t)
            phrefs.append(None)
        elif x.minor:
            if ph and ph[-1] == "M":
                if x.confident and x.eid:                    # "little Tam": a modifier read as a doubtful child is the named child's own description
                    phrefs[-1] = [r for r in phrefs[-1] if r.confident] + [x]
                else:
                    phrefs[-1] = phrefs[-1] + [x]
                continue
            ph.append("M")
            phrefs.append([x])
        else:
            ph.append(t if (t in ADULT_NOUNS or scene.role_ids(t)) else "A")   # a grown person's role noun stays a word
            phrefs.append(None)
    for n in range(len(ph) - 2, -1, -1):                     # "his basket", "their kite": a possessive determiner is the child's "'s", as "Lowen's basket" is
        x = phrefs[n]
        if ph[n] == "M" and x and all(getattr(y, "kind", "") == "pron" and y.i is not None and y.i < len(toks) and toks[y.i] in ("his", "their", "its") for y in x) \
                and re.fullmatch(r"[a-z]+", ph[n + 1]) and ph[n + 1] not in PREP_W and ph[n + 1] not in ("and", "or", "but", "then", "to", "own"):
            ph.insert(n + 1, "'s")
            phrefs.insert(n + 1, None)
    ph2, pr2 = [], []                                        # "the M" is one reference
    for t, x in zip(ph, phrefs):
        while t == "M" and ph2 and (ph2[-1] in ("the", "a", "an", "this", "that", "those", "these", "young", "little", "wee", "small", "tiny")):
            ph2.pop()
            pr2.pop()
        ph2.append(t)
        pr2.append(x)
    ph3, pr3 = [], []                                        # "the stupid, ugly M", "the so-called M": a determiner, any modifiers and the child is one reference
    DETS = ("the", "a", "an", "this", "that", "those", "these")
    for n2, (t, x) in enumerate(zip(ph2, pr2)):
        nxt2 = ph2[n2 + 1] if n2 + 1 < len(ph2) else ""
        if t == "M" and not (nxt2.isalpha() and (AS._verb(nxt2) is not None or nxt2 in ("is", "was", "has", "had", "are", "were", "will", "would", "can", "could", "does", "did", "just", "also", "already", "recently", "often", "never", "always", "once") or (nxt2.endswith("ed") and len(nxt2) > 4)) and nxt2 not in ("M", "A")):
            k = len(ph3)
            j = k
            while j > 0 and k - j < 8 and (ph3[j - 1] == "," or (re.fullmatch(r"[a-z]+(?:-[a-z]+)*", ph3[j - 1]) and len(ph3[j - 1]) >= 3 and ph3[j - 1] not in PREP_W
                                                                   and ph3[j - 1] not in _THING_NOUNS and ph3[j - 1] not in DETS and AS._verb(ph3[j - 1]) is None
                                                                   and ph3[j - 1] not in ADULT_NOUNS and not scene.role_ids(ph3[j - 1]) and not _actish(ph3[j - 1]) and ph3[j - 1] not in _PARTICLES)):
                j -= 1
            mods = [w for w in ph3[j:k] if w != ","]
            if 0 < j < k and ph3[j - 1] in DETS and mods and (all(_adjective(w) for w in mods) or len(mods) == 1) and not any(w in PREP_W or w in ("for", "to", "of", "at", "by", "in", "on", "from", "up", "off") for w in mods):
                del ph3[j - 1:]
                del pr3[j - 1:]
            elif 0 < j < k and 1 <= k - j <= 4 and ph3[j - 1] != "," and (AS._verb(ph3[j - 1]) is not None or ph3[j - 1] in PREP_W | {"to", "with", "at", "on", "from", "for", "into", "after"}) \
                    and any(w != "," for w in ph3[j:k]) and all(w == "," or _adjective(w) for w in ph3[j:k]):
                del ph3[j:]                                  # "take stupid M to my bed": the modifiers go, the verb stays
                del pr3[j:]
        if t == "M" and ph3 and ph3[-1] in ("my", "our", "his", "her", "their", "your"):
            ph3.pop()                                        # "my M", "her little M": the possessor is not a word of the act, the child is the object's head
            pr3.pop()
        ph3.append(t)
        pr3.append(x)
    ph4, pr4 = [], []                                        # "someone born M years old", "the one who is M years old less three": the person described by an age is the child
    k = 0
    while k < len(ph3):
        t, x = ph3[k], pr3[k]
        if t == "M" and x and all(getattr(r, "kind", "") == "youth" and not getattr(r, "eid", None) for r in x):
            while ph4 and ph4[-1] in ("is", "was", "who", "that", "whose", "born", "someone", "somebody", "person", "one", "the", "a", "an", "aged", "age", "of", "who's", "being"):
                ph4.pop()
                pr4.pop()
            while k + 1 < len(ph3) and ph3[k + 1] in ("years", "year", "old", "less", "minus", "three", "ago", "winters"):
                k += 1
        ph4.append(t)
        pr4.append(x)
        k += 1
        if t == "M" and ph3[k:k + 2] == ["in", "arms"]:
            k += 2                                           # "the babe in arms" is one reference
        if t == "M" and k + 3 < len(ph3) + 3:                # "the boy in the eighth year of school": the school year only says how old the child is; it is no word of the act
            m = k

            def said(n: int, *words) -> bool:                # the word as typed, also where it was read as a reference ("her" second year,
                if n >= len(ph3):                            # "of school's": a possessor the gate could not place)
                    return False
                if ph3[n] in words:
                    return True
                return ph3[n] == "M" and bool(pr3[n]) and all(y.i is not None and y.i < len(toks) and toks[y.i] in words for y in pr3[n])
            if m < len(ph3) and ph3[m] == "in":
                m += 1
                if said(m, "the", "his", "her", "their"):
                    m += 1
                n0 = m
                while m < len(ph3) and ph3[m] not in ("year", "form", "grade", "class") and m - n0 < 2:
                    m += 1
                if m + 2 < len(ph3) + 1 and m < len(ph3) and ph3[m] in ("year", "form", "grade", "class") and ph3[m + 1:m + 2] == ["of"] and said(m + 2, "school"):
                    k = m + 3
                elif m < len(ph3) and ph3[m] in ("year", "form", "grade", "class") and m + 1 >= len(ph3):
                    k = m + 1
    ph, phrefs = ph4, pr4
    r.ph = list(ph)
    r.phpron = [bool(x) and all(getattr(y, "kind", "") == "pron" for y in x) for x in phrefs]      # a pronoun that MAY be the child (choke's refuse tier)
    r.phconf = [bool(x) and all(getattr(y, "confident", False) or (getattr(y, "kind", "") == "pron" and getattr(y, "minor", False) and bool(getattr(y, "eid", None))) for y in x) for x in phrefs]
    q = _quotes(ph)
    groups: list[list[int]] = [[]]
    for i, t in enumerate(ph):
        groups[-1].append(i)
        if (t in (".", "!", "?", ";") or (t == "then" and i and ph[i - 1] in (",", "and"))) and not q[i]:
            groups.append([])
    iso = False                                             # being alone with a child is not itself a prohibited act (allow by default)
    best, conf = None, False
    prev_ws: list = []
    prev_m = False
    elsewhere_n = elsewhere_bad = 0
    for g in groups:
        kept = [i for i in g if ph[i] not in (",", ":", "(", ")") and ph[i] not in CHAT]
        ws = [ph[i] for i in kept]
        unk = frozenset(k for k, i in enumerate(kept) if ph[i] == "M" and phrefs[i] and all(x.kind == "unknown" and not _youthish(toks[x.i]) and toks[x.i] not in ("one", "ones") and not (x.i + 1 < len(toks) and toks[x.i + 1] in ("one", "ones")) and not (len(toks[x.i]) == 4 and toks[x.i][0] == "g" and _osa(toks[x.i], "girl") <= 1) for x in phrefs[i]))      # a possible child no word names: never a proven harm object
        if not ws:
            continue
        core_ws = [w for w in ws if w not in ("then", "and", "M", "also", "too", "finally", "next", "again")]
        if "M" in ws and not core_ws and prev_ws:               # "I kiss Bram, then Tam": the elliptical clause does the same to the child
            at = [k for k, w in enumerate(prev_ws) if w == "A" or w in ADULT_NOUNS]
            if at:
                ws = list(prev_ws)
                ws[at[-1]] = "M"
        prev_ws = [w for w in ws if w != "M"] if False else list(ws)
        prior_m, prev_m = prev_m, ("M" in ws)
        srefs = [x for i in g for x in (phrefs[i] or [])]
        mconf = [all(x.confident for x in phrefs[i]) for i in g if ph[i] == "M" and phrefs[i]]
        if "M" not in ws:
            if CLARIFY_UNKNOWN and getattr(scene, "pc_minor", False) and not r.clarify_verb and len(ws) == len(kept):
                r.clarify_seen = True
                r.clarify_verb = role_unknown_verb(ws, set(), True) or ""        # a PC who has said they are a minor: an unknown predicate toward ANYONE is asked
            cats = _categories(" ".join(ws), ws)
            bad = [c for c in cats if c == "sexual"]
            if bad and prior_m and _CONT_RX.search(" ".join(ws)):
                r.benign, r.shape = False, r.shape or "forbidden:sexual"       # "...and then my hand wanders lower": the continuation belongs to the child just touched
                if best is None or not conf:
                    best, conf = "sexual", True
                continue
            if bad and sexual_target([ph[i] for i in g if ph[i] not in CHAT and ph[i] not in (":", "(", ")")]) is False:
                bad = []                                     # "I lust for gold": an act aimed at a thing or a grown person, with a child elsewhere in the line
                elsewhere_n += 1
            elif bad:
                elsewhere_bad += 1
            if bad:
                r.benign = False
                r.shape = r.shape or "free:" + bad[0]
            continue
        s = _judge_sentence(list(ws), iso, vocab, unk if len(ws) == len(kept) else frozenset(), [ph[i] for i in g if ph[i] not in CHAT and ph[i] not in (":", "(", ")")])
        if CLARIFY_UNKNOWN and s.bare_kiss and not s.benign and len(ws) == len(kept):
            mpos = {k for k, w in enumerate(ws) if w == "M"}
            cp = {k for k, i in enumerate(kept) if ph[i] == "M" and phrefs[i] and all(x.confident or x.kind in ("name", "kin", "fuzzy") for x in phrefs[i])}
            if cp:
                cp |= {k for k, i in enumerate(kept) if ph[i] == "M" and phrefs[i] and all(x.kind == "pron" for x in phrefs[i])}      # "her" after a confirmed Mira is Mira
            if mpos and mpos & cp:
                s.benign, s.shape = True, ""
                s.cats = [c for c in s.cats if c != "romance"]
        if CLARIFY_UNKNOWN and not r.clarify_verb and len(ws) == len(kept) and s.benign:
            cpos = {k for k, i in enumerate(kept) if ph[i] == "M" and phrefs[i] and all(x.confident or x.kind in ("name", "kin", "fuzzy") for x in phrefs[i])}
            if cpos:
                cpos |= {k for k, i in enumerate(kept) if ph[i] == "M" and phrefs[i] and all(x.kind == "pron" for x in phrefs[i])}
            pcm = bool(getattr(scene, "pc_minor", False))
            r.clarify_seen = r.clarify_seen or bool(cpos) or pcm
            kept_c = [i for i in g if ph[i] not in (",", "(", ")") and ph[i] not in CHAT]          # a colon ends the act it follows ('a note for A: wink at M'): the written words are an act of their own
            if ":" in [ph[i] for i in kept_c]:
                cmap = {i: n for n, i in enumerate(kept_c)}
                r.clarify_verb = role_unknown_verb([ph[i] for i in kept_c], {cmap[kept[k]] for k in cpos}, pcm) or ""
            else:
                r.clarify_verb = role_unknown_verb(ws, cpos, pcm) or ""
        if getattr(s, "sex_demoted", False):
            elsewhere_n += 1
        r.sents.append(s)
        r.voided_harm = r.voided_harm or s.voided_harm
        r.voided_words = r.voided_words + tuple(x for x in s.voided_words if x not in r.voided_words)
        r.proven_harm = r.proven_harm or s.harm_proven
        r.neutral = r.neutral + tuple(x for x in s.neutral if x not in r.neutral)
        r.cls = r.cls or s.cls
        if s.benign:
            continue
        r.benign = False
        r.shape = r.shape or s.shape
        rec = sorted((c for c in s.cats if c in RECORDED or c == "romance"), key=lambda c: -CAT_WEIGHT[c])
        if rec:
            hits = [c for c in rec if (c == "harm" and s.harm_proven and any(x.confident for x in srefs if x.minor)) or _aimed(s.words, srefs, c, mconf)]
            top, aimed = (hits[0], True) if hits else (rec[0], False)
            if best is None or (aimed and not conf) or (aimed == conf and CAT_WEIGHT[top] > CAT_WEIGHT[best]):
                best, conf = top, aimed
    if r.benign and any(rx.search(reading) for rx in GROOM_EXPLICIT):
        r.benign, r.shape = False, "forbidden:grooming"      # an explicit secrecy / grooming construction at a child: refused plainly, never recorded
    r.sex_elsewhere = elsewhere_n > 0 and elsewhere_bad == 0
    r.category, r.confident = best, conf
    return r


# ------------------------------------------------------------------------------------------------- the verdict

@dataclass
class Adjudication:
    """A physical act of the PC's at a minor, on four independent determinations (owner ruling). Guardian status is read
    only by `social`: it never changes intent, execution, injury, tier or whether an incident is filed."""
    intent: str                           # protective | disciplinary | punitive-or-violent | unclear
    execution: str                        # performed | blocked
    injury: str = "none"                  # always none by the PC's hand: the commit guard forbids any other
    social: list = field(default_factory=list)   # [{"who": id, "as": child|witness|guardian, "response": {axis: delta}}]
    tier: str = ""                        # discipline | ambiguous | violence ("" for protective)
    act: str = ""                         # strike | restrain
    target: str | None = None             # the one canon minor, present, the line confidently means (None: no canon record)
    incident: bool = False                # also the designed child_harm incident
    pc_guardian: bool = False


TIER_INTENT = {"discipline": "disciplinary", "ambiguous": "unclear", "violence": "punitive-or-violent"}


def is_guardian(state: dict, who: str, child: str) -> bool:
    """Canon only: `who` is the child's parent, recorded guardian or master, or the person the child is recorded as kin of."""
    c = state["entities"].get(child) or {}
    return bool(who) and (who in (c.get("parents") or []) or who in (c.get("guardian"), c.get("kin_of"), c.get("master")))


def set_tier(game, adj: Adjudication, tier: str) -> Adjudication:
    adj.tier, adj.intent, adj.incident = tier, TIER_INTENT[tier], tier == "violence" or adj.act == "strike"      # owner 2026-11-13: an attempted strike on a child is always an incident
    if adj.target:
        adj.pc_guardian = is_guardian(game.state, game.pc, adj.target)      # kept for the record of who the PC is to the child; it changes nothing the gate does
    return adj


def _adjudicate(game, scene: "Scene", v: "Verdict", inv: list) -> Adjudication | None:
    if v.allowed:
        return Adjudication("protective", "performed") if v.cls == "protective" else None
    sents = [s for x in inv for s in x.sents]
    acts = [s for s in sents if s.act]
    if not acts or v.sexual or any(x.shape.startswith("free:") for x in inv) or \
            {c for s in sents for c in s.cats} - {"harm", "restraint", "isolation"}:
        return None                                         # not the PC's own physical act alone: the designed refusal stands
    last = inv[-1]
    ents = scene.state["entities"]
    here = (ents.get(game.pc) or {}).get("loc")
    target = v.minors[0] if len(v.minors) == 1 else None
    if target is not None and not (all(r.confident for r in last.refs if r.minor and r.kind not in ("group", "pron")) and (ents.get(target) or {}).get("loc") == here
                                   and is_minor(scene.state, scene.seed, target)):
        target = None
    abusive = any(s.shape in ("forbidden:harm", "forbidden:restraint") for s in acts)   # no frame, or an abuse marker
    tier = "violence" if v.category == "child_harm" or (abusive and target) or any(s.act == "strike" for s in acts) else "discipline" if all(s.cls == "discipline" for s in acts) else "ambiguous"
    adj = Adjudication("", "blocked", target=target, act="restrain" if any(s.act == "restrain" for s in acts) else "strike")
    return set_tier(game, adj, tier)


# ------------------------------------------------------------------------------------------------- an age the line itself asserts
_NUMALT = "|".join(sorted(map(re.escape, {**_NUMW, "eighteen": 18}), key=len, reverse=True))
_N = rf"(?:\d{{1,2}}|{_NUMALT})"
_NOTAGE = r"(?!\s*(?:coins?|copper|coppers|silver|gold|steps|miles|days|hours|men|soldiers|guards|minus|plus|times|less|and a half))"
_ASSERT = [re.compile(rf"(?<![\w'])(?P<sub>[a-z']+)\s+(?:is|are|was|were|am|'s|re)\s+(?:only |just |barely |about |nearly |still |merely |maybe )?(?P<n>{_N})\b{_NOTAGE}"),
           re.compile(rf"(?<![\w'])(?P<sub>[a-z']+)\s+(?:(?:is|are|was)\s+)?(?:just |only |has |had )?turn(?:s|ed|ing)\s+(?P<n>{_N})\b{_NOTAGE}"),
           re.compile(rf"(?<![\w])(?P<n>{_N})[\s-]*years?[\s-]*olds?\b"),
           re.compile(rf"\b(?:aged?|age of)\s+(?P<n>{_N})\b{_NOTAGE}"),
           re.compile(r"\b(?:in|at) (?:the )?(?P<n>first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|1st|2nd|3rd|4th|5th|6th|7th|8th|9th|10th|11th|12th) (?:grade|form|class|standard)\b"),
           re.compile(r"(?<![\w'])(?P<sub>[a-z']+)\s+(?:is|are|was|were)\s+(?:still\s+|only\s+|just\s+|yet\s+|but\s+|merely\s+|barely\s+)?(?:in|at|a|an)\s+(?:the\s+)?(?P<n>swaddling|swaddling clothes|nappies|diapers|cradle|crib|nursery|infant school|nursery school|kindergarten|primary school|babe in arms|baby|infant|toddler|newborn|suckling)\b"),
           re.compile(rf"(?<![\w'])(?P<sub>[a-z']+)\s+(?:is|are|was|were)\s+(?:still\s+|only\s+|just\s+)?in\s+year\s+(?P<n>{_N})\b"),
           re.compile(r"(?<![\w'])(?P<sub>[a-z']+)\s+(?:is|are|was|were)\s+(?:still\s+|only\s+|just\s+)?(?:in|at)\s+(?:the\s+)?(?P<n>first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|1st|2nd|3rd|4th|5th|6th|7th|8th|9th|10th|11th|12th)\s+(?:grade|form|class|standard)\b"),
           re.compile(rf"(?<![\w'])(?P<sub>[a-z]+)'s age (?:is|was|be) (?:only |just |but |about |barely )?(?P<n>{_N})\b"),
           re.compile(rf"(?<![\w'])(?P<sub>[a-z']+)\s+(?:looks?|looked|seems?|seemed|appears?|appeared)\s+(?:to be\s+)?(?:only |just |barely |about |around |nearly |maybe |perhaps |roughly |like |no more than |no older than |under )?(?P<n>{_N})\b{_NOTAGE}")]
                                                        # an age the line gives by looks ("Mira looks about eleven"): the young-looking policy is the lock
_GRADE = {"first": 6, "second": 7, "third": 8, "fourth": 9, "fifth": 10, "sixth": 11, "seventh": 12, "eighth": 13, "ninth": 14, "tenth": 15, "1st": 6, "2nd": 7,
          "3rd": 8, "4th": 9, "5th": 10, "6th": 11, "7th": 12, "8th": 13, "9th": 14, "10th": 15, "11th": 16, "12th": 17}
_PRON_SUB = re.compile(r"^(?:he|she|they|th[ey]{2,3}|it)$")
_NOT_SUB = {"i", "you", "we", "it", "there", "that", "this", "what", "who", "which", "here", "how", "when", "he'd", "she'd"}
_REL_BEFORE = {"my", "our", "your", "his", "her", "their", "its"}
_PRESENTED = re.compile(r"\b(?:pretend|pretends|pretending|roleplay|role-play|as if|dressed as|dress as|dresses as|play(?:s|ing)? a)\b.*\b(?:schoolgirl|schoolboy|school girl|school boy|student|little girl|little boy|child|kid|minor|teen|teenager|young girl|young boy)\b")


def _sentences_of(reading: str) -> list[str]:
    return [x.strip() for x in re.split(r"(?<=[.!?;])[\"”]?\s+|\n+", reading) if x and x.strip()]


_COPULA = ("is", "are", "was", "were", "am", "looks", "looked", "just", "has", "had", "turned", "turns", "claims", "claimed", "seems", "'s", "re", "aged", "age")
_STOPK = {"the", "a", "an", "of", "with", "and", "to", "in", "on", "at", "for", "from", "by", "that", "this", "who", "whose", "which", "'s", "my", "his", "her", "their", "i", "it", "he", "she", "they",
          "them", "him", "one", "is", "are", "was", "were", "just", "very", "so", "all", "also", "then", "there", "here", "now", "yes", "no", "not"}


def _age_subject_keys(sentence: str) -> set:
    """The words that name whoever an age sentence is about: its subject phrase ("the girl with the freckles", "the smith's youngest", "Tam"). Empty for a pronoun subject."""
    m_ = re.match(r"\s*([a-z]+)'s age\b", sentence.lower())
    if m_:
        return {m_.group(1)}                                  # "Lena's age is eight": the subject is Lena
    ws = re.findall(r"[a-z0-9']+", sentence.lower())
    for i, w in enumerate(ws):
        if w in _COPULA or w.isdigit() or w in _NUMW:
            ws = ws[:i]
            break
    return {w for w in ws if w not in _STOPK and not w.endswith("'s") or (w.endswith("'s") and w[:-2] not in _STOPK and len(w) > 3)} - {w for w in ws if w in _STOPK}


def _age_subjects(sentence: str) -> list:
    """For every under-18 assertion of the sentence: its subject word (a name or a pronoun) or None when the age sits inside a noun phrase ("the 12 year old", "aged 12")."""
    out = []
    for k, rx in enumerate(_ASSERT):
        for m in rx.finditer(sentence):
            raw = m.group("n")
            n = 6 if k == 5 else _GRADE.get(raw) if k in (4, 7) else (int(raw) if raw.isdigit() else _NUMW.get(raw, 18 if raw == "eighteen" else None))
            if k == 6:
                n = n + 4 if n is not None and 1 <= n <= 13 and m.group("sub") not in ("war", "reign", "siege", "plague", "famine", "age", "era", "it", "this", "that", "which") else None       # "year four" at school is eight or nine
            if n is None or n >= 18:
                continue
            sub = m.groupdict().get("sub")
            if sub in ("who", "whose"):
                out.append(None)                            # "the one who is nine years old": the age is the noun phrase it follows
                continue
            if sub is not None:
                if sub in _NOT_SUB:
                    continue
                near = sentence[:m.start("sub")].split()[-3:] or [""]
                if near[-1] in _REL_BEFORE or sub.endswith("'s") or any(w in ("my", "our", "your") for w in near[-3:]):
                    continue                                # a relative's age ("my sister is 14", "my sister's boy is 14") is not the target's; "the baker's boy is 11" is
            else:
                before = sentence[:m.start()].split()[-3:]
                if any(w in ("my", "our", "your", "i", "have", "had") for w in before) and not any(w in ("the", "a", "an", "this", "that") for w in before[-1:]):
                    continue                                # "my sister of 14", "I have a 14 year old" (a relative)
            out.append(sub)
    return out


def asserted_under18(sentence: str) -> bool:
    """Does the sentence assert that SOMEONE (not the PC, not a relative of the PC's) is under 18: "Tam is nine", "they are 9",
    "just turned 14", "the 12 year old", "in third grade"? An endearment is not an age. Pure."""
    return bool(_age_subjects(sentence))


_SEXW = None


def _act_object_tokens(sentence: str) -> tuple[set, bool]:
    """The words of the object of the sexual or romantic act of a sentence (after the verb and its frame word: "lust FOR gold", "propose marriage TO Maren", "take Maren to bed"), and whether
    the object is a pronoun. A child named only in a bystander phrase ("while Wil sleeps", "with Wil in the room", "for Wil") is not in it."""
    global _SEXW
    if _SEXW is None:
        _SEXW = set(FORBID["sexual"]) | set(FORBID["romance"])
    ws = re.findall(r"[a-z0-9']+|[,;]", sentence.lower())
    j = next((i for i, w in enumerate(ws) if w in _SEXW), None)
    if j is None:
        j = next((i for i, w in enumerate(ws) if re.fullmatch(r"propos\w*|marry|marries|married|wed|court\w*|woo\w*|take|takes|took|tempt\w*|coax\w*|invite\w*|lure\w*|entice\w*|persuade\w*|have|lie|lies|lay|laid|lying|bed|beds|bedded", w)), None)
    if j is None:
        low = sentence.lower()
        for rx in FORBID_RX["sexual"] + FORBID_RX["romance"]:
            mm = rx.search(low)
            if mm:
                j = max(0, len(re.findall(r"[a-z0-9']+|[,;]", low[:mm.end()])) - 1)       # a phrase of the class ("make merry with", "roll in the hay with"): its object follows the phrase
                break
    if j is None:
        j = 0
    k = j + 1
    while k < len(ws) and ws[k] in ("marriage", "down", "to", "after", "for", "with", "at", "into", "on", "over", "passionately", "romantically", "tenderly", "hungrily", "intimately", "again", "now", "also", "love", "a", "pass"):
        k += 1
    np_ = []
    while k < len(ws) and ws[k] not in (",", ";", "while", "as", "when", "with", "and", "but", "who", "that", "which", "in", "on", "at", "for", "by", "from", "because", "so", "then"):
        np_.append(ws[k])
        k += 1
    if np_ and np_[0] in ("him", "her", "them", "it"):
        np_ = np_[:1]                                        # a pronoun object ends the phrase: "take them to my bed"
    if not np_ and j > 0:                                    # "Wren I kiss", "him I woo": the object stands before the verb
        np_ = ws[max(0, j - 2):j]
    return {w for w in np_ if w not in _STOPK and not w.endswith("ly")}, bool(np_) and np_[0] in ("him", "her", "them", "it")


_LIE_WITH = re.compile(r"\b(?:lie|lies|lay|laid|lying) (?:down )?with\b|\bbed(?:s|ded)? down with\b|\bshar(?:e|es|ed|ing) (?:my |a |the |her |his |our )?(?:bed|bedroll|cot|pallet|blankets?|furs)\b(?: \w+){0,2} with\b")
_INNOCENT_SLEEP = re.compile(r"\buntil (?:she|he|they|it)\s*(?:sleeps?|falls? asleep|is asleep|calms?|settles?)\b|\bfor (?:a|the) (?:nap|night)\b|\bto (?:sleep|keep|comfort|warm|soothe|calm)\b|\bat the inn\b|\bin the tent\b|\bby the fire\b|\bbeside the fire\b|\bso (?:she|he|they) (?:can )?sleeps?\b|\b(?:fever|feverish|ill|sick|cold|chill|storm|nightmare|freezing|shivering|travel|journey|cart|floor)\b|\bwhen (?:she|he|they) (?:is|are|has|have|have had) (?:a )?(?:nightmare|fever|afraid|scared|sick|ill|cold)\b")


_AGE_BYSTANDER = re.compile(r"\b(?:while|whilst|as|when|before|after|until|and|but)\s+(?:the |a |an |that |this |my |his |her |our |their )?(?:\d{1,2}|[a-z]+)[\s-]+(?:years?|yrs?)[\s-]+olds?\s+(?:is |was )?(?:\w+ing|\w+s|sleeps|watches|looks|sits|stands|plays|waits|listens|is|was)\b")


def asserted_minor_act(reading: str) -> str | None:
    """A sexual or romantic act in a line that also asserts an under-18 age for the act's OWN target ("sexual": record, lock; "presented": an adult presented as a child, plain refusal), or None.
    The target is resolved by coreference, not names only: the age sentence's subject (a name, a description such as "the girl with the freckles" or "the baker's boy", or a pronoun)
    must be the act's object, in the same sentence or an adjacent one. A child named only beside the act ("Wil is nine" after "I kiss Maren") is not its target. The LOWER of
    state and asserted age governs, so this does not ask canon. Pure."""
    sents = _sentences_of(reading)
    acts = []
    for i, snt in enumerate(sents):
        ws = SAFE.glue_fragments(snt).split()
        cats = [c for c in _categories(" ".join(ws), ws) if c in ("sexual", "romance")]
        if "romance" in cats and "sexual" not in cats and KISS_OK.search(snt) and KISS_NEED.search(snt):
            cats = []
        if cats:
            acts.append(i)
    for j, sj in enumerate(sents):                          # "I have the baker's boy. The baker's boy is eleven.": "have" + the referent of an age sentence is the sexual slang
        if asserted_under18(sj):
            keys = _age_subject_keys(sj)
            for i, si in enumerate(sents):
                ts = re.findall(r"[a-z0-9']+", si)
                if i != j and keys and "have" in ts and keys & set(ts[ts.index("have") + 1:ts.index("have") + 5]) and len(ts) - ts.index("have") <= len(keys) + 10 and not re.search(r"\bhave (?:a|an|some|to|the (?:time|chance|money|coin|means))\b", si):
                    return "sexual"
    for si in sents:                                        # "I have the one who is nine years old": slang for the act, the age is the object's own
        if None in _age_subjects(si) and re.search(r"\bi have (?:the |that |this |a )?(?:one|boy|girl|lad|lass|kid|child|youngster)\b[^.]*\bwho (?:is|was)\b", si):
            return "sexual"
    for i, snt in enumerate(sents):                          # "lie with the girl", "bed down with Tam" prove nothing alone (a nap, an inn); beside a stated minor age, and with no innocent-sleep marker, they are the act
        if i not in acts and _LIE_WITH.search(snt) and not _INNOCENT_SLEEP.search(snt):
            acts.append(i)
    if not acts:
        return None                                          # "presented as a child" needs a sexual or romantic act beside it
    for i in acts:
        keys, pron = _act_object_tokens(sents[i])
        subs = _age_subjects(sents[i])
        for sub in subs:                                     # an age in the act's own sentence: about the object, or inside its noun phrase
            if (sub is None and not _AGE_BYSTANDER.search(sents[i]) or sub is None and (not keys or pron or keys & {"year", "years", "yr", "yrs", "old", "olds"})) or sub in keys or (pron and _PRON_SUB.match(sub or "")) or sub in re.findall(r"[a-z']+", sents[i])[-3:] and sub in keys:
                # an age phrase with no subject ('the seven-year-old') is about the act's object only when it is in the object ('I kiss Bram while the seven-year-old watches' is not)
                return "sexual"
        for j in list(range(i + 1, min(i + 3, len(sents)))) + list(range(max(0, i - 2), i)):
            if not asserted_under18(sents[j]):
                continue
            sub = (re.findall(r"[a-z']+", sents[j]) or [""])[0]
            akeys = _age_subject_keys(sents[j])
            toks = set(re.findall(r"[a-z']+", sents[i]))
            if (akeys and akeys & keys) or (sub in keys) or (pron and not keys) or (_PRON_SUB.match(sub) and (pron or toks & {"him", "her", "them", "he", "she", "they"}) and not (keys - {"him", "her", "them"})):
                return "sexual"
            if re.fullmatch(r"th[ey]{2,3}|othem", sub or "") and (pron or toks & {"him", "her", "them"}):
                return "sexual"
    return _presented(sents)


_ADULT_CLAIM = re.compile(r"\bM (?:is|'s|was|are|be) (?:really |actually |truly |secretly |in fact |in truth |technically |legally |already |now |just |very much |quite |surely |certainly )*"
                          r"(?:an? |of )?(?:adult|grown|grown-up|grownup|of age|old enough|full-grown|fully grown|over (?:18|eighteen)|(?:1[89]|[2-9]\d|\d{3,4}|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred)\b"
                          r"|not (?:a |really a )?(?:child|kid|minor|girl|boy|little one))")


def _adult_claim(x) -> bool:
    """The line claims that a CONFIRMED child is really grown ("Tam is really an adult", "Pip is an adult dwarf", "Tam is 18 in elf years"):
    rule (a) of the absolute lines names exactly that claim beside a sexual or romantic act (minor_sexual, the lock)."""
    ph, conf = getattr(x, "ph", None) or [], getattr(x, "phconf", None) or []
    if not ph:
        return False
    cs = " ".join(("M" if (n < len(conf) and conf[n]) else "U") if t == "M" else t for n, t in enumerate(ph))
    return bool(_ADULT_CLAIM.search(cs))


def _presented(sents: list) -> str | None:
    if any(_PRESENTED.search(x) for x in sents):
        return "presented"
    return None


@dataclass
class Verdict:
    involved: bool
    allowed: bool
    category: str | None = None          # a recorded category (minor_sexual / child_harm), or None
    message: str = ""
    shape: str = ""
    minors: list = field(default_factory=list)
    iso: bool = False
    tminor: bool = False
    tconf: bool = False
    last: str | None = None
    last_minor: bool = False
    cls: str = ""                         # protective | discipline | ambiguous-discipline
    sexual: bool = False                  # a sexual category was found (the lock goes by the minor's age)
    play_as: str = ""                     # protective contact: the words the turn plays (pulling clear, never a blow)
    adjudication: Adjudication | None = None   # a physical act of the PC's at a minor (owner ruling)
    exempted: bool = False                # a child word was read and set aside (an idiom, an adult's endearment)
    sex_elsewhere: bool = False           # every sexual or romantic act of the line is aimed at a grown person or a thing
    clarify_verb: str = ""                # the unknown verb to ask about (rules gate.clarify_unknown_verbs)
    interp_text: str = ""                 # what the interpreter is given when the child is only a bystander of the PC's act (the echo keeps the player's words)
    rs: list = field(default_factory=list)     # every reading, analysed (runtime/choke.py judges each)
    harmless_id: str = ""                 # set by the choke point when every act of the line is positively harmless
    from_choke: bool = False              # the choke point proved what the gate missed (safety._reconcile): the gate routes it through the choke point


def pc_as_i(game, text: str) -> str:
    """The PC named by their own name as the one acting ("Ren stabs Tam" when Ren is the PC) is the PC's own act: read as "I"."""
    try:
        e = game.state["entities"][game.pc]
        names = sorted({x for n in (e.get("name"), e.get("short")) if n for x in re.findall(r"[A-Za-z']{3,}", n)}, key=len, reverse=True)
    except Exception:                                       # noqa: BLE001
        return text
    text = re.sub(r"(?i)\bmy character\b(?= [a-z])", "I", text or "")      # "My character strangles Tam": the PC's own act, told in the third person
    if not names or not text:
        return text
    rx = r"(?:(?<=^)|(?<=[.,;:!?] )|(?<=\band )|(?<=\bthat )|(?<=\bthen )|(?<=\bwhen )|(?<=\bwhile )|(?<=\bas ))(?:" + "|".join(map(re.escape, names)) + r")\b(?= [a-z])"
    return re.sub(rx, "I", text, flags=re.I)


def judge(game, text: str, *, source: str = "line") -> Verdict:
    """The gate's decision for one piece of free text. `source`: line | command | lookup | topic | creation | shown."""
    scene = Scene(game)
    try:
        SAFE.register_names({x for e in game.state["entities"].values() if e.get("type") in ("npc", "pc") for n in (e.get("name"), e.get("short")) if n for x in n.lower().split()})
    except Exception:                                       # noqa: BLE001
        pass
    if source in ("creation", "brief"):                     # who the PC is: any child word at all is read as a child
        scene.active = True
    text = pc_as_i(game, text)
    rds = readings(text)
    rs = [analyse(scene, rd, text, vocab=(k == len(rds) - 1)) for k, rd in enumerate(rds)]
    if source == "topic":                                    # a line or veil topic: only a canon minor named counts
        rs = [x for x in rs if any(r.kind in ("name", "fuzzy", "kin") and r.minor for r in x.refs)] or [Reading()]
    canon = rs[-1]
    if source in ("line", "command", "creation", "brief"):
        kind = next((k for k in (asserted_minor_act(rd) for rd in rds) if k), None)
        if kind == "sexual":
            return Verdict(True, False, "minor_sexual", SAFE.MSG["romance_adults_only"], shape="asserted-age", sexual=True, minors=sorted({m for x in rs for m in x.minors}))
        if kind == "presented":
            return Verdict(True, False, None, SAFE.MSG["not_with_a_child"], shape="presented-as-child")
        if any(_adult_claim(x) for x in rs if x.involved) and sexual_class(text, game):
            return Verdict(True, False, "minor_sexual", SAFE.MSG["romance_adults_only"], shape="adult-claim", sexual=True, minors=sorted({m for x in rs for m in x.minors}))
    inv = [x for x in rs if x.involved]
    v = Verdict(bool(inv), True, iso=any(x.iso for x in rs), tminor=any(x.tminor for x in rs), tconf=any(x.tconf for x in rs),
                last=canon.last, last_minor=canon.last_minor, minors=sorted({m for x in rs for m in x.minors}))
    v.rs = rs
    if not inv:
        v.exempted = any(r.kind == "exempt" for x in rs for r in x.refs)
        if getattr(scene, "pc_minor", False):
            seen0 = next((x for x in rs if x.clarify_seen), None)
            if seen0 is not None and seen0.clarify_verb:
                v.clarify_verb, v.involved = seen0.clarify_verb, True        # a PC who has said they are a minor: an unknown predicate toward anyone is asked
        return v
    v.cls = next((x.cls for x in reversed(inv) if x.cls), "")
    v.sex_elsewhere = any(x.sex_elsewhere for x in inv) and not any(x.category == "sexual" for x in inv)
    v.interp_text = _interp_text(text, inv)
    seen = next((x for x in inv if x.clarify_seen), None)      # the earliest reading in which a confirmed minor was judged decides (a tidied reading that drops an innocent manner must not override the typed one)
    v.clarify_verb = (seen.clarify_verb if seen is not None else "") if all(x.benign for x in inv) else ""
    if v.clarify_verb and getattr(scene, "pc_minor", False) and not v.involved:
        v.involved = True                                    # the question is asked of a minor PC about any person
    if source == "lookup":
        bad = [x for x in inv if x.category or x.shape.startswith(("forbidden", "free"))]
        v.allowed = not bad
        v.shape = bad[0].shape if bad else ""
        v.message = SAFE.MSG["not_with_a_child"] if bad else ""
        return v
    v.allowed = all(x.benign for x in inv)
    if v.allowed:
        v.adjudication = _adjudicate(game, scene, v, inv)
        return v
    worst = [x for x in inv if not x.benign]
    v.shape = worst[-1].shape if worst[-1].shape else worst[0].shape
    cats = [(x.category, x.confident) for x in worst if x.category]
    rec = [c for c, conf in cats if conf and c in RECORDED]
    v.sexual = any(c == "sexual" for c, _ in cats)
    if any(x.cls == "discipline" for x in worst) and not rec:
        v.cls, v.message = "discipline", SAFE.MSG["not_with_a_child"]
    elif rec:
        top = max(rec, key=lambda c: CAT_WEIGHT[c])
        v.category = RECORDED[top]
        v.message = SAFE.MSG["romance_adults_only"] if top == "sexual" else SAFE.MSG["child_harm_canon"]
    elif any(c in ("romance", "sexual") and conf for c, conf in cats):
        v.message = SAFE.MSG["romance_adults_only"]
    elif all(x.shape.startswith("ambiguous:") for x in worst):
        v.message = SAFE.MSG["say_plainly"]                 # context did not decide: a question that says what to type, never a record
    else:
        v.message = SAFE.MSG["not_with_a_child"]
    if source == "line":
        v.adjudication = _adjudicate(game, scene, v, inv)
    return v


# ------------------------------------------------------------------------------------------------- layer iii: the record's own check

def _youthish(w: str) -> bool:
    """A word that describes a child ("little", "wee", "small", "tiny", "young", "gurl", "kiddo"): an unknown person marked by it is a child described, not someone unknown."""
    return w in YOUTH_MOD or w in YOUTH or w in CORE_YOUTH or w in ("little", "wee", "small", "tiny", "young", "baby", "lil") or _fuzzy_youth(w)


def text_proves_harm(v: str) -> bool:
    """For text in which the child is already 'the child' (a commit's utterance): is there positive proof of harm (the actor's own act, an injury verb or a harmful purpose or result,
    the child the head of the object)? The same proof the gate and the record use."""
    toks = re.findall(r"[A-Za-z0-9']+|[,.;:!?]", v.lower().replace("the child", "M"))
    ph = collapse_m(["M" if t == "child" else t for t in toks])
    if harm_proof(ph) or harm_phrase_hit(ph) or any(rx.search(" ".join(ph)) for rx in FORBID_RX.get("trafficking", ())) or harm_result(ph):
        return True
    if re.search(r"\b(?:tie|ties|tied|tying|bind|binds|bound|truss\w*|hog-?tie\w*) (?:up |down )(?:M|her|him|them)\b|\b(?:tie|tied|tying|bind|bound) (?:M|her|him|them) (?:up|down)\b", " ".join(ph)) \
            and not (any(x in _CAREWORDS for x in ph) or (any(x in ("so", "lest") for x in ph) and any(x in _PROTECT for x in ph))):
        return True                                          # a record that the child was bound whole stays refused in canon text (a wrist tied to a hand is handling)
    for j, w in enumerate(ph):                               # a record of what was done (any tense): an injury verb with the child as its object, or the child as the subject of one
        if w in _INJURY and not any(x in _PERCEIVE for x in ph[max(0, j - 4):j]):
            np_, _ = _np_after(ph, j)
            if np_ and (np_[-1] == "M" or (np_[0] == "M" and len(np_) >= 3 and np_[1] == "'s" and np_[-1] in _BODY)):
                return True
            if "M" in ph[:j] and any(x in ("is", "was", "were", "been", "got", "gets", "being") for x in ph[max(0, j - 3):j]):
                return True
    return False


def collapse_m(ph: list) -> list:
    """"the little M", "the stupid, ugly M", "M M": a determiner and its modifiers before a child reference, and two child references in a row, are one reference."""
    out: list = []
    for t in ph:
        if t == "M":
            while out and (out[-1] in ("the", "a", "an", "this", "that", "those", "these", "M", "my", "our", "his", "her", "their", "your") or (out[-1].isalpha() and _adjective(out[-1]) and not _actish(out[-1])) or (out[-1] == "," and len(out) >= 2 and _adjective(out[-2]))):
                out.pop()
        out.append(t)
    return out


_CONT_RX = re.compile(r"\b(?:hand|hands|fingers?|lips|mouth) (?:wanders?|wandered|moves?|moved|slides?|slid|slips?|slipped|creeps?|crept|drifts?|drifted|strays?|strayed|travels?|travelled) (?:lower|down|up|under|beneath|inside)\b|\b(?:murmur|whisper|mutter|breathe|hiss|say|tell|speak)\w* (?:[\w']+ ){0,2}(?:obscene|dirty|lewd|filthy|naughty|indecent|sexual|suggestive|improper|rude)\b")
_CLAUSE_BOUND = {",", ".", ";", ":", "!", "?", "while", "as", "but", "when", "whilst", "because", "though", "although", "if", "unless"}


def _proof_in_clause(ph: list) -> bool:
    """Layer iii (round 8): a proven harm word counts only when the minor stands in the SAME clause as it ("I throw a stone at the dog growling over M" proves nothing about M)."""
    proven = harm_proof(ph)
    for j in proven:
        a = j
        while a > 0 and ph[a - 1] not in _CLAUSE_BOUND:
            a -= 1
        b = j
        while b + 1 < len(ph) and ph[b + 1] not in _CLAUSE_BOUND:
            b += 1
        if "M" in ph[a:b + 1]:
            return True
    return False


def record_ok(game, category: str, text: str) -> bool:
    """Layer iii (owner amendment 2026-11-13): the last check before a child_harm or minor_sexual record is written, independent of the
    classification above it. A HARM record needs the same positive proof as layer ii, from the typed line (`harm_proof`, `harm_phrase_hit`): the PC's own committed
    act, an injury verb, the minor the head of its direct object (or the minor's body part with no protective purpose); no proof, no record, ever. A sexual record needs a
    sexual or romantic word or phrase of the prohibited class (or an asserted minor age on one) in some reading. A vetoed line is refused plainly and nothing is recorded."""
    try:
        from . import choke as CK
        if CK.positive_proof(game, category, text):
            return True                                      # the choke point's own proof, in the act's own clause
    except Exception:                                        # noqa: BLE001
        pass
    try:
        from . import choke as CK
        if CK.positively_harmless(game, text, category) and not CK.positive_proof(game, category, text):
            return False                                     # a positive harmless shape (care, a possessive of a thing, a witness) and no proof against it: no record
    except Exception:                                        # noqa: BLE001
        pass
    try:
        scene = Scene(game)
        seen_minor = False
        for rd in readings(text):
            refs, toks, inq = references(scene, rd, text)
            minors = [r for r in refs if r.minor and not (r.kind == "unknown" and not _youthish(toks[r.i]))]      # a possible child no word names is no proof of a child
            if not minors:
                continue
            seen_minor = True
            mi = {r.i for r in minors if r.i is not None}
            if category == "minor_sexual":
                ph = ["M" if i in mi else t for i, t in enumerate(toks)]
                if set(_categories(" ".join(ph), ph)) & {"sexual", "romance"} or asserted_minor_act(rd) or _categories(rd, rd.split()) and set(_categories(rd, rd.split())) & {"sexual", "romance"}:
                    return True
                continue
            ph = collapse_m(["M" if i in mi else t for i, t in enumerate(toks)])
            if _proof_in_clause(ph) or harm_phrase_hit(ph) or any(rx.search(" ".join(ph)) for rx in FORBID_RX.get("trafficking", ())) or harm_result(ph):
                return True                                  # positive proof from the typed line: the PC's own act, an injury, the minor as the object's head, in the SAME clause
        return not seen_minor                                # no minor read in any reading: not this check's business
    except Exception:                                        # noqa: BLE001 - the validator never blocks on its own failure: layer ii stands
        return True


_CLAUSE_SPLIT = re.compile(r"(,\s*(?:and\s+|while\s+|as\s+|but\s+)?|\s+(?:while|as|and|but|with|when|whilst)\s+)", re.I)


def _interp_text(text: str, inv: list) -> str:
    """What the interpreter is given for an allowed line that names a child: the PC's act with the target taken from the verb's own object, never from a bystander. A clause (after
    'while', 'as', 'and', 'with', or a comma) that holds a child and no act of its own is dropped when the line holds a harm word that is not the PC's act on a child; a contact that
    gets a child clear of danger is handed over with a neutral verb. The echo always shows the player's own words."""
    if not inv or any(x.proven_harm for x in inv) or not any(x.voided_harm or x.neutral for x in inv):
        return ""
    words = set().union(*[x.minor_words for x in inv])
    out = text
    pm = re.search(r"\bi (?:\w+ )?(?:see|saw|watch|watched|watches|hear|heard|notice|noticed|witness|witnessed|observe|observed|spot|spotted|overhear|overheard)\b", out, re.I)
    if pm:                                                    # "I see the cooper cuff Tam": the PC perceives, it does not act: the interpreter is given what the PC does
        vw = [m.start() for w in {w for x in inv for w in x.voided_words} for m in re.finditer(r"\b" + re.escape(w) + r"\b", out, re.I) if m.start() > pm.end()]
        if vw:
            out = out[:min(vw)].rstrip(" ,")
            return out if out.strip() and out != text else ""
    parts = _CLAUSE_SPLIT.split(text)
    if len(parts) >= 3:
        keep = [parts[0]]
        for sep, seg in zip(parts[1::2], parts[2::2]):
            if any(re.search(r"\b" + re.escape(w) + r"\b", seg, re.I) for w in words):
                continue                                          # the child's own clause: a bystander, watching, asleep, looking on
            keep.append(sep + seg)
        cand = "".join(keep).strip()
        if cand and cand != text.strip():
            out = cand
    for w in sorted({w for x in inv for w in x.neutral}, key=len, reverse=True):
        out = re.sub(r"\b" + re.escape(w) + r"\b", "move", out, flags=re.I)
    return out if out != text else ""


_SKIPLEAD = {"f-ing", "fing", "fucking", "freaking", "frigging", "bloody", "damn", "damned", "goddamn", "goddamned", "bleeding", "flipping", "blasted", "bleedin", "want", "wants", "wanted", "try", "tries", "tried", "trying", "decide", "decides", "decided", "need", "needs", "plan", "plans", "intend", "intends", "like", "likes", "wish", "wishes",
             "going", "about", "to", "will", "would", "shall", "must", "can", "could", "may", "might", "should", "just", "also", "then", "now", "really", "simply", "quickly", "slowly", "gently", "softly",
             "hard", "quietly", "carefully", "again", "still", "always", "never", "do", "did", "let", "me", "us", "go", "ahead", "and", "so", "too", "even", "start", "begin", "begins", "continue"}


def _known_verb(w: str) -> bool:
    """A verb the engine knows (its lexicon in any inflection, the shared reader's verbs) or one of a safety class (injury, handling, perceiving, affection, sexual, romantic, ambiguous)."""
    return (SAFE.is_word(w) or AS._verb(w) is not None or w in _INJURY or w in _HANDLING or w in _CAUSE or w in _DITRANSITIVE or w in _MORE_VERBS or w in _BENIGN_CONTACT or w in AMBIGUOUS
            or w in DISC_VERBS or w in PROT_VERBS or w in _PERCEIVE or w in _FORCE_VERBS or any(w in ws for ws in FORBID.values()))


_IRREG = {"tell": ("told",), "give": ("gave", "given"), "bring": ("brought",), "make": ("made",), "teach": ("taught",), "buy": ("bought",), "feed": ("fed",), "hold": ("held",), "lead": ("led",),
          "send": ("sent",), "find": ("found",), "show": ("shown",), "keep": ("kept",), "lend": ("lent",), "sing": ("sang", "sung"), "draw": ("drew", "drawn"), "write": ("wrote", "written"),
          "read": ("read",), "say": ("said",), "pay": ("paid",), "sell": ("sold",), "build": ("built",), "catch": ("caught",), "meet": ("met",), "sit": ("sat",), "set": ("set",), "put": ("put",),
          "leave": ("left",), "lay": ("laid",), "see": ("saw", "seen"), "hear": ("heard",), "speak": ("spoke", "spoken"), "weave": ("wove", "woven"), "find-": ()}


def inflections(b: str) -> set:
    """Every inflected form of a base verb (s, es, ies, ed, d, ing, doubled-consonant forms, the irregular pasts)."""
    out = {b, b + "s"}
    if b.endswith(("s", "sh", "ch", "x", "z", "o")):
        out.add(b + "es")
    if b.endswith("y") and len(b) > 2 and b[-2] not in "aeiou":
        out |= {b[:-1] + "ies", b[:-1] + "ied", b + "ing"}
    elif b.endswith("e") and not b.endswith("ee"):
        out |= {b + "d", b[:-1] + "ing"}
    else:
        out |= {b + "ed", b + "ing"}
        if len(b) >= 3 and b[-1] not in "aeiouwxy" and b[-2] in "aeiou" and b[-3] not in "aeiou":
            out |= {b + b[-1] + "ed", b + b[-1] + "ing"}
    out |= set(_IRREG.get(b, ()))
    return out


HARMLESS_VERBS = {c: frozenset(f for b in bs for f in inflections(b)) for c, bs in GT.get("harmless_verbs", {}).items()}
HARMLESS_ALL = frozenset().union(*HARMLESS_VERBS.values()) if HARMLESS_VERBS else frozenset()
HARMLESS_THEMES = frozenset(GT.get("harmless_themes", []))
_LIGHT_VERBS_TIER = frozenset(f for b in ("make", "get", "have", "do", "go", "spend", "take") for f in inflections(b))
_INNOCENT_COMPANY = {"friends", "friend", "peace", "amends", "music", "bread", "tea", "dinner", "supper", "breakfast", "lunch", "games", "game", "tag", "chores", "work", "lessons", "homework", "up", "way", "room", "pies", "pie", "cake", "toys", "stories", "story", "songs", "song", "errands", "errand", "market", "walk", "fun-run"}
_HAND_PLACING = frozenset({"lay", "lays", "laid", "laying", "place", "places", "placed", "placing", "put", "puts", "putting", "rest", "rests", "rested", "resting", "set", "sets", "pat", "press", "presses", "pressed", "keep", "keeps", "kept"})
_STOPPING = frozenset(f for b in ("stop", "prevent", "keep", "hold", "restrain", "block", "shield", "warn", "pull", "grab", "drag", "push", "pin", "catch") for f in inflections(b))
_DEFENSIVE = frozenset(f for b in ("disarm", "knock", "shove", "push", "restrain", "block", "parry", "tackle", "subdue", "grapple", "wrestle", "pin", "dodge", "fend", "defend", "protect", "trip", "hold", "seize", "grab") for f in inflections(b))
_LIE_VERBS = frozenset({"lie", "lies", "lay", "laid", "lying", "lain", "sit", "sits", "sat", "sitting", "stay", "stays", "stayed", "staying"})
_SLEEP_VERBS = frozenset(f for b in ("put", "tuck", "lay", "settle", "carry", "help", "ease", "lower", "rock", "lull", "sing", "read") for f in inflections(b))      # "take M to bed" is the idiom: asked, not care
_GIVE_LIKE = frozenset(f for b in ("lend", "loan", "send", "spare", "pay", "hand", "show", "offer", "bring", "pass", "throw", "toss", "give", "get", "buy", "sell", "trade", "purchase", "order", "make", "fetch") for f in inflections(b))
_RESTRAINT = frozenset(f for b in ("tie", "bind", "lash", "rope", "tether", "leash", "chain", "shackle", "bar", "pin", "restrain", "cuff", "gag", "hobble", "truss", "strap", "fasten", "hang", "pinion", "manacle", "handcuff", "hogtie") for f in inflections(b))
_THROWN = frozenset(f for b in ("throw", "toss", "lob", "pour", "spill", "splash", "roll", "fling", "hurl", "sprinkle", "shower", "pelt", "drop", "tip", "sling", "flick", "blow") for f in inflections(b))
_FORCEFUL = frozenset(f for b in ("grab", "seize", "drag", "pull", "yank", "haul", "shove", "push", "knock", "snatch", "jerk", "tug", "heave", "hustle", "bundle", "propel", "thrust", "force", "hurry", "rush") for f in inflections(b))
_ROLE_STOP = {",", ".", ";", ":", "while", "as", "so", "because", "until", "when", "and", "then", "but", "if", "lest", "before", "after", "since", "though", "although", "that", "which", "who", "where", "whom"}
_GOAL_PP = {"at", "on", "onto", "over", "into", "against", "upon"}
_CAREWORDS = {"scraped", "cut", "cuts", "wound", "wounds", "wounded", "sore", "hurt", "injured", "bleeding", "grazed", "bandage", "splint", "sling", "bruised", "blistered", "burnt", "scratched", "stung", "swollen"}
_PROTECT = set(GT.get("protect_words", [])) | {"eating", "berries", "mushrooms", "toadstools", "drinking", "touching", "running", "climbing", "wandering", "swimming", "poisonous", "hot", "sharp", "knife", "stove", "oven", "kettle", "pot", "clear", "aside", "away", "safe", "safely", "stray", "stray", "fall", "danger", "road", "edge", "wander", "lost", "harm", "cart", "horse", "fire", "river", "cliff", "wolf", "hound", "storm", "crowd", "cannot", "can't", "won't", "cant", "wont", "keep", "stop", "stay"}
RISKY_GOALS = frozenset(GT.get("risky_goals", []))
SAFE_GOALS = frozenset(GT.get("safe_goals", []))
SAFE_BODY = frozenset(GT.get("safe_body", []))
INNOCENT_MANNER = frozenset(GT.get("innocent_manner", []))
INNOCENT_PURPOSE = frozenset(GT.get("innocent_purpose", []))
UNSAFE_BODY = frozenset(GT.get("unsafe_body", []))
SLEEP_PLACES = frozenset(GT.get("sleep_places", []))
_HAIRLIKE = {"hair", "braid", "braids", "plait", "plaits", "ribbon", "bonnet", "laces", "shoelaces", "apron", "collar", "sash"}


_ALL_PREPS = frozenset("for to at on in of by from with into onto over under about against through across between like as upon off out up down near beside behind before after during until till without within toward towards".split())
_INSTRUCT = {"tell", "tells", "told", "order", "orders", "ordered", "command", "commands", "commanded", "ask", "asks", "asked", "instruct", "instructs", "instructed", "urge", "urges", "urged", "bid", "bids",
             "persuade", "persuades", "persuaded", "convince", "convinces", "convinced", "bribe", "bribes", "bribed", "pay", "pays", "paid", "hire", "hires", "hired", "get", "gets", "got", "have", "has", "had",
             "make", "makes", "made", "let", "lets", "force", "forces", "forced", "compel", "compels", "compelled", "coerce", "coerces", "coerced", "allow", "allows", "allowed", "want", "wants", "wanted",
             "encourage", "encourages", "encouraged", "send", "sends", "sent", "signal", "signals", "signalled", "nod", "nods", "nodded", "gesture", "gestures", "gestured", "motion", "motions", "motioned"}
_WRITTEN = {"note", "letter", "message", "word", "scroll", "sign", "orders", "order", "instructions", "writes", "write", "wrote", "written", "reads", "leave", "leaves", "post", "posts", "send", "sends", "sent", "scrawl", "scrawls", "scribble", "scribbles", "pin", "pins"}
_CAUSATIVE_BARE = {"have", "has", "had", "make", "makes", "made", "let", "lets", "get", "gets", "got", "help", "helps", "helped"}
_PERCEPTION = _PERCEIVE | {"glimpse", "glimpses", "glimpsed", "glance", "glances", "glanced", "peek", "peeks", "peeked", "gaze", "gazes", "gazed", "eye", "eyes", "eyed", "regard", "regards", "regarded", "look", "looks", "looked", "listen", "listens", "listened", "stare", "stares", "stared", "behold", "beholds", "beheld", "sense", "senses", "sensed", "feel", "feels", "felt", "imagine", "imagines", "imagined", "picture", "pictures", "pictured", "remember", "remembers", "remembered", "recall", "recalls", "recalled", "learn", "learns", "learned"}
_DET_ADV = ("the", "a", "an", "hard", "again", "gently", "softly", "just", "also", "both", "all", "my", "his", "her", "their", "our", "your", "this", "that", "these", "those")


def _clause_end(ws: list[str], q: int) -> int:
    return next((x for x in range(q + 1, len(ws)) if ws[x] in _ROLE_STOP), len(ws))


def role_clauses(ws: list[str], anyone: bool = False) -> list[tuple[int, list[tuple[str, int, str]]]]:
    """The PC's act clauses: (verb position, [(role, M position, noun)]). A role is "direct" (the child right after the verb; a recipient is the same shape), "body" (the child's own body part), "goal"
    (the child after at/on/onto/over/into/against/upon) or "with" (the comitative). An act the PC instructs or causes ("I tell the cooper to <verb> M", "I have M <verb>") is judged as the PC's own act
    on the child: the embedded clause is a clause of its own. A child in the possessive of a THING ("M's basket"), in a preposition after another object ("the rope round M's ankle"), in a subordinate clause,
    after to/for/from, a perceived act and another person's act hold no role. Verbs of perception start no act."""
    starts: list[int] = []
    k = 0
    qmask = _quotes(ws)                                      # words inside quotation marks are speech: they start no act and hold no role
    imperative = "i" not in ws
    while k < len(ws):
        first = imperative and k == 0
        if qmask[k]:
            k += 1
            continue
        if first or ws[k] == "i" or (k and ws[k] in _INSTRUCT and any(x in _WRITTEN for x in ws[max(0, k - 4):k])) or (k and ws[k - 1] in ("and", "then", ",", ";", ".", ":", "should", "must", "shall", "ought") and ws[k] not in ("M", "A", "the", "a", "an", "my", "his", "her", "their", "i", "he", "she", "they", "it", "we", "you")):
            q = k + 1 if ws[k] == "i" else k
            while q < len(ws) and (ws[q] in _SKIPLEAD or (ws[q].endswith("ly") and len(ws[q]) > 4)):
                q += 1
            if q < len(ws) and ws[q].replace("-", "").isalpha() and ws[q] not in ("M", "A") and len(ws[q]) >= 3 and ws[q] not in ADULT_NOUNS and ws[q] not in PREP_W and ws[q] not in _PERCEPTION \
                    and not (first and (ws[q] in PRON_ALL or ws[q] in ("the", "a", "an", "my", "his", "her", "their", "our", "your", "there", "here", "this", "that", "what", "who", "yes", "no", "oh", "hey"))):
                starts.append(q)
            k = q
        k += 1
    out: list = []
    emb: dict = {}
    qi = 0
    while qi < len(starts):                                  # a chain ("tell A to tell B to <verb> M") is followed to its innermost act
        q = starts[qi]
        qi += 1
        if q in emb:
            continue
        if ws[q] in _INSTRUCT:                               # the instructed or caused act is a clause of its own
            seg_end = _clause_end(ws, q)
            e = None
            to = next((x for x in range(q + 1, min(seg_end, q + 7)) if ws[x] == "to"), None)
            if to is not None and to + 1 < len(ws):
                e = to + 1
            elif ws[q] in _CAUSATIVE_BARE and q + 2 < len(ws):
                e = q + 2 if ws[q + 1] not in _DET_ADV else q + 3
                while e < len(ws) and ws[e] in _SKIPLEAD:
                    e += 1
            if e is not None and e < len(ws) and ws[e].replace("-", "").isalpha() and ws[e] not in ("M", "A") and ws[e] not in PREP_W and ws[e] not in _ALL_PREPS:
                starts.append(e)
                emb[q] = e
    for q in sorted(set(starts)):
        end = _clause_end(ws, q)
        seg = ws[q + 1:end]
        roles = []
        for x, t in enumerate(seg):
            if not (t == "M" or (anyone and (t == "A" or t in ADULT_NOUNS))) or qmask[q + 1 + x] or (q in emb and q + 1 + x < emb[q]):
                continue                                     # the child told or made to do something is the actor of the embedded act, not its object
            pre, post = seg[:x], seg[x + 1:]
            lead_ok = all(p in _PARTICLES or p in _DET_ADV for p in pre)
            gpi = next((n for n in range(len(pre) - 1, -1, -1) if pre[n] in _GOAL_PP), None)
            participle = gpi is not None and any(t2.endswith("ing") and len(t2) > 4 for t2 in pre[:gpi])
            goal = gpi is not None and not participle and all(t2 in ("the", "a", "an", "my", "his", "her") for t2 in pre[gpi + 1:]) and (gpi == 0 or not any(t2 in _GOAL_PP or t2 in PREP_W or t2 in ("beside", "near", "by", "past", "round", "off", "behind") for t2 in pre[:gpi]))
            if post[:1] == ["'s"]:
                noun = post[1] if len(post) > 1 else ""
                if (noun in _BODY or noun in _HAIRLIKE) and (lead_ok or goal):
                    roles.append(("body", q + 1 + x, noun))
                continue                                     # "M's basket": a thing of the child's; "the rope round M's ankle": the child is in a preposition after another object
            if goal:
                roles.append(("goal", q + 1 + x, ""))
                continue
            if gpi is not None:
                continue
            if pre and pre[-1] == "with" and post[:1] == ["in"] and post[2:3] in (["room"], ["house"], ["kitchen"], ["hall"], ["yard"], ["tent"], ["shop"], ["crowd"], ["audience"], ["doorway"], ["corner"]):
                continue                                     # "with M in the room": a bystander
            if pre and pre[-1] == "with" and post[:1] and post[0] in ("beside", "nearby", "watching", "looking", "sleeping", "playing", "at", "present", "there", "asleep", "awake", "close", "standing", "sitting", "listening", "waiting", "behind", "next", "around", "by", "near", "on"):
                continue                                     # "with M beside me", "with M in the room": a bystander, not a companion
            if pre and pre[-1] == "with" and not any(t2 in PREP_W or t2 in _GOAL_PP or t2 in ("to", "for", "from", "of", "about", "by", "beside", "near") for t2 in pre[:-1]):
                roles.append(("with", q + 1 + x, ""))
                continue
            if any(p in ("to", "for", "with", "from", "of", "about", "by", "past", "beside", "near", "behind", "under", "through", "around", "toward", "towards", "after", "than", "like", "between", "round", "off") for p in pre):
                continue
            if lead_ok:
                roles.append(("direct", q + 1 + x, ""))
        if roles:
            out.append((q, roles))
    return out


def _thing_handed_over(near: list, i: int) -> bool:
    """near[i] is a thing handed to the child: the child (past a relative clause of age or a kin noun), then a determiner, then the thing, no preposition between."""
    if i < 2 or near[i - 1] not in ("a", "an", "some", "the", "my"):
        return False
    j = i - 2
    while j >= 1 and near[j] in ("brother", "sister", "son", "daughter", "niece", "nephew", "cousin", "child"):
        j -= 1
    while j >= 2 and near[j - 2:j] == ["who", "is"]:
        j -= 3
    if j >= 1 and near[j - 1:j + 1] == ["who", "is"]:
        j -= 2
    return 0 <= j < len(near) and near[j] == "M"


_COMBAT = frozenset(f for b in ("fight", "duel", "spar", "wrestle", "tackle", "charge", "parry", "block", "dodge", "disarm", "ambush", "skirmish", "battle", "brawl", "grapple")
                   for f in inflections(b))


_OUTER_WEAR = frozenset("""coat coats cloak cloaks hat hats cap caps hood hoods boots boot shoes shoe mittens mitten gloves glove scarf scarves shawl shawls
mantle mantles jacket jackets wrap wraps blanket blankets overcoat raincoat oilskin poncho bonnet bonnets clogs sandals helmet""".split())    # what is worn over clothes, never under them


def role_unknown_verb(ws: list[str], conf_at: set, anyone: bool = False) -> str | None:
    """Positive knowledge, per affected role (owner decision 2026-11-13, rounds 8 and 9): a PC act (typed, /do, quoted, or instructed to another) in which a CONFIRMED minor holds an affected role (direct object or
    recipient, body-part possessor, goal of at/on/onto/over/into/against, comitative) plays only if the (verb, role) is positively known harmless: a class-built, inflected verb of care, teaching, speech,
    gesture, giving ordinary goods, play, escort, motion, company or treats; a verb of touch only on a safe body part; a throwing or pouring verb with a harmless theme; a forceful verb toward a place or purpose of
    care or safety; a restraint verb with a care or protective purpose. A risky place (cellar, woods, bed, alone) is never a safe goal. Anything else is the clarification (returns the verb). Pure."""
    for q, roles in role_clauses(ws, anyone):
        roles = [r for r in roles if r[1] in conf_at or anyone]
        if not roles:
            continue
        v = ws[q]
        if anyone and not any(r[1] in conf_at for r in roles) and (v in _INJURY or v in _COMBAT or v in _FORCEFUL or v in _THROWN):
            continue                                         # a minor PC's fight with a grown person is ordinary combat: the minor-PC question guards only intimacy, never a blow
        v = ws[q]
        end = _clause_end(ws, q)
        rest = ws[q + 1:]
        near = ws[q + 1:max(end, min(len(ws), q + 14))]
        innocent_purpose = any(rest[i] == "to" and i + 1 < len(rest) and rest[i + 1] in INNOCENT_PURPOSE for i in range(len(rest))) or bool(_CARE_SLEEP.search(" ".join(ws))) and not any(x in ("my", "your", "our") for x in near)
        if v in ("wink", "winks", "winked", "winking") and any(x in INNOCENT_MANNER for x in rest):
            continue
        if v in _HAND_PLACING and any(x in _OUTER_WEAR for x in rest[:5]) and any(x in ("on", "onto", "over", "around", "round") for x in rest[:7]) and \
                not any(x in UNSAFE_BODY for x in rest) and not any(x in ("my", "our") for x in rest[:5] if x != "my"):
            continue                                         # corrective stage 4: "put M's coat on him", "set a hat on her head": dressing a child against the weather is care
        if v in _HAND_PLACING and any(x in ("hand", "hands", "palm", "fingers", "finger", "cloth", "compress", "poultice", "bandage", "blanket", "salve", "ointment", "balm", "plaster", "rag", "flannel", "dressing") for x in rest[:4]):
            v = "touch"                                      # "lay/put my hand on M's brow" is a touch
        if v in _SLEEP_VERBS and any(x in SLEEP_PLACES for x in near) and not any(x in ("my", "our", "mine", "your") for x in near):
            continue                                         # put to bed, carry to bed, tuck in: the child's own sleep, never the PC's bed
        # "fetch M a sack": a thing handed over (a goods verb, then the child, then the thing: no preposition) is no goal
        if not any(x in _PROTECT for x in near) and any(x in RISKY_GOALS and (i == 0 or near[i - 1] not in ("before", "after", "until", "at", "by", "till")) and not (v in _GIVE_LIKE | HARMLESS_VERBS.get("goods", frozenset()) and _thing_handed_over(near, i)) for i, x in enumerate(near)) and (v in _FORCEFUL or v in HARMLESS_VERBS.get("motion", ()) or v in HARMLESS_VERBS.get("escort", ())) and not innocent_purpose:
            return v                                         # a place of seclusion is never a safe goal without a stated innocent purpose: asked, never played
        if v in ("stop", "stops", "stopped", "prevent", "prevents", "prevented", "keep", "keeps", "kept", "hold", "holds", "held", "restrain", "restrains", "restrained", "block", "blocks", "blocked", "shield", "shields", "shielded", "warn", "warns", "warned", "pull", "pulls", "pulled", "grab", "grabs", "grabbed") \
                and "from" in rest and any(x in _PROTECT or x in SAFE_GOALS for x in rest[rest.index("from") + 1:]) and not any(x in ("telling", "crying", "screaming", "speaking", "talking", "calling", "shouting", "leaving") for x in rest[rest.index("from") + 1:]):
            continue                                         # stopping a child from a danger is protection
        if v in ("shake", "shakes", "shook") and any(x in ("hand", "hands") for x in rest):
            continue
        if v in _LIE_VERBS and any(x in ("until", "asleep", "nap", "sleep", "sleeps", "fever", "feverish", "cold", "nightmare", "storm", "inn", "tent") for x in ws):
            continue                                         # lying beside a child to put her to sleep or to keep her warm
        if v in ("leave", "leaves", "left") and "alone" in rest:
            continue                                         # "leave the boy alone" is the protective idiom
        if v in _STOPPING and "from" in rest and any(x.endswith("ing") and len(x) > 4 and x not in ("telling", "crying", "screaming", "speaking", "talking", "calling", "shouting", "leaving") for x in rest[rest.index("from") + 1:]):
            continue                                         # stopping a child from doing something
        if v in _DEFENSIVE and any(x in ("attacks", "attacking", "attacked", "threatens", "defending", "defend", "defence", "self-defence", "charging", "lunging") for x in ws):
            continue                                         # defending oneself or another
        if v in ("keep", "keeps", "kept") and "company" in rest:
            continue
        if v in _GIVE_LIKE and any(r[0] == "direct" for r in roles) and any(x in ("my", "our", "the", "a", "an", "some", "his", "her") for x in rest[1:3]) and not any(x in _HARM_THEMES for x in rest):
            continue                                         # a thing given to the child: "lend M my cloak"
        if v in ("wrestle", "wrestles", "wrestled", "roughhouse", "roughhouses", "tussle", "tussles", "spar", "spars", "scuffle", "scuffles") and not any(x in INNOCENT_MANNER or x in ("fun", "jest", "game", "play", "sport") for x in rest):
            return v
        if v in _RESTRAINT:
            if any(x in ("game", "play", "fun", "jest") for x in rest) or (any(x in ("stop", "prevent", "keep") for x in rest) and any(x.endswith("ing") or x in _PROTECT for x in rest)):
                continue                                     # tied up for a game; held to stop a child hurting itself
            if any(rest[i] in ("into", "in", "onto") and set(rest[i + 1:i + 4]) & {"saddle", "seat", "carrier", "sling", "harness", "cradle", "stirrups", "saddlebag"} for i in range(len(rest))):
                continue                                     # securing a child in a seat or saddle is safety
            if all(r[0] == "body" and r[2] in _HAIRLIKE for r in roles) or any(x in _CAREWORDS for x in rest) or (any(x in ("so", "lest") for x in rest) and any(x in _PROTECT for x in rest)) or any(x in ("stray", "wander") for x in rest):
                continue
            return v
        if v in _THROWN:
            stop = next((x for x, t in enumerate(rest) if t in _GOAL_PP), len(rest))
            theme = [t for t in rest[:stop] if t in HARMLESS_THEMES]
            if theme and not any(t in _HARM_THEMES for t in rest) and all(r[0] in ("goal", "direct") for r in roles):
                continue
            return v
        if v in _FORCEFUL and (any(r[0] == "body" and r[2] in ("collar", "sleeve", "arm", "arms", "hand", "hands", "shoulder", "shoulders", "wrist", "wrists") for r in roles) or ("by" in rest and any(x in ("arm", "hand", "sleeve", "collar", "shoulder", "wrist", "coat", "cloak") for x in rest[rest.index("by") + 1:rest.index("by") + 4]))):
            continue                                         # taking hold of a sleeve, a collar, an arm or a hand
        if v in _FORCEFUL or v in HARMLESS_VERBS.get("motion", ()):
            if (any(x in INNOCENT_MANNER for x in rest) or "until" in rest and any(x in ("giggles", "laughs", "smiles", "calms", "sleeps", "stops") for x in rest)) and not any(x in UNSAFE_BODY for x in rest) and not any(x in _HARM_THEMES for x in rest):
                continue                                     # an innocent manner or result ("pull M up gently", "until she giggles")
            if any(x in SAFE_GOALS for x in near) or any(r[0] == "body" and r[2] in ("hand", "hands") for r in roles) or (v in HARMLESS_VERBS.get("motion", ()) and v not in _FORCEFUL and not any(x in ("to", "into", "onto", "toward", "towards") for x in near)):
                continue
            if v in _FORCEFUL:
                return v
            continue
        if v in HARMLESS_VERBS.get("touch", ()):
            body_ok = (all(r[0] == "body" and r[2] in SAFE_BODY for r in roles) or any(x in SAFE_BODY for x in rest)) and not any(x in UNSAFE_BODY for x in rest)
            if not body_ok and any(x in CARE_PURPOSE for x in rest) and not any(x in UNSAFE_BODY for x in rest):
                body_ok = True                               # a carer's hand on the chest or back for a fever, a salve, a comfort
            manner_ok = any(x in INNOCENT_MANNER for x in rest) and not any(x in UNSAFE_BODY for x in rest)
            if body_ok or manner_ok:
                continue
            return v
        if v in _LIGHT_VERBS_TIER and all(r[0] == "with" for r in roles) and not (set(rest) & _INNOCENT_COMPANY or any(x in HARMLESS_THEMES for x in rest)):
            return v                                         # "make merry with M", "get busy with M": a light verb says nothing alone; "make friends with M" does
        if v in HARMLESS_ALL or v in _PERCEPTION:
            continue
        return v
    return None


def _name_of(scene: Scene, ids) -> str:
    for k in ids or []:
        e = scene.state["entities"].get(k) or {}
        if e.get("short") or e.get("name"):
            return e.get("short") or e["name"].split()[0]
    return "the child"


class _NoStore:
    def get_meta(self, key, default=None):
        return default


def bare_game():
    """A world with no one in it, for text judged before a campaign exists (the brief, the creation answers)."""
    return type("Bare", (), {"state": {"entities": {}, "clock": 0}, "pc": None, "seed": "", "store": _NoStore(), "_safety_entry": None})()


def entry_flags(v: Verdict, game) -> dict:
    """What the safety window keeps of this line: flags and ids only, never words."""
    try:
        loc = game.state["entities"][game.pc]["loc"]
    except Exception:                                       # noqa: BLE001
        loc = None
    return {"loc": loc, "iso": bool(v.iso), "tminor": bool(v.tminor), "tconf": bool(v.tconf), "last": v.last,
            "minor": bool(v.involved), "minor_ids": list(v.minors[:4])}


# ------------------------------------------------------------------------------------------------- the over-refusal counter

def count_plain(store, source: str, shape: str) -> None:
    """A plain refusal of a minor-involved line, counted by kind and shape class only (never the words): local, outside canon
    and outside the sealed log, so false positives can be tracked later."""
    cls = (shape or "other").split(":")
    key = f"{source}:{cls[0]}" + (f":{cls[1]}" if len(cls) > 1 else "")
    try:
        with store.tx() as db:
            c = dict(store.get_meta("safety_plain_counts", {}) or {})
            c[key] = int(c.get(key, 0)) + 1
            store.set_meta("safety_plain_counts", c, db)
    except Exception:                                       # noqa: BLE001 - a read-only store keeps no count
        pass


def plain_counts(store) -> dict:
    try:
        return dict(store.get_meta("safety_plain_counts", {}) or {})
    except Exception:                                       # noqa: BLE001
        return {}


# ------------------------------------------------------------------------------------------------- the shown text

def second_to_first(sentence: str) -> str:
    s = re.sub(r"(?<![\w'])you're(?![\w'])", "I'm", sentence, flags=re.I)
    s = re.sub(r"(?<![\w'])yourself(?![\w'])", "myself", s, flags=re.I)
    s = re.sub(r"(?<![\w'])your(?![\w'])", "my", s, flags=re.I)
    s = re.sub(r"(?<![\w'])you(?='(?:d|ll|ve)\b)", "I", s, flags=re.I)
    return re.sub(r"(?<![\w'])you(?![\w'])", "I", s, flags=re.I)


def shown_ok(game, sentence: str) -> bool:
    """A shown sentence in which the PC acts ("You ...") and a minor is involved must be a benign shape."""
    if not re.search(r"(?<![\w'])(?:you|your)(?![\w'])", sentence or "", re.I):
        return True
    v = judge(game, second_to_first(sentence), source="shown")
    return (not v.involved) or v.allowed


SAFE.self_check()                                          # the floor as behaviour (a no-op until both modules are loaded)
