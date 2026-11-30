"""Segment protocol and prose validators (docs/systems/01_narration.md sections 7-8).

The narrator writes tagged segments, one per line:

    [narrate b1] The forge is cold for the first time you can remember.
    [speech b1 NPC-000014] "You still owe me."
    [texture] Rain ticks on the slates.
    [stop b2] She waits, hammer still in her hand.

The runner, not the model, renders the player character's own action and words (`[action]`, `[pcsay]`),
so the model has no channel for PC speech or voluntary action. Validators return Findings; each carries a
severity: `block` must be fixed before the player sees the scene, `repair` should be fixed and is shipped
only if repair fails, `auto` was fixed in place.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

NR = json.loads((Path(__file__).resolve().parents[1] / "rules" / "narration.json").read_text())
SEG_RE = re.compile(r"^\s*\[(narrate|speech|texture|stop|action|pcsay|detail)(?:\s+([^\]]*))?\]\s*(.*)$")
ID_RE = re.compile(NR["id_pattern"])
QUOTED_RE = re.compile(r'["“]([^"”]*)["”]')


@dataclass
class Segment:
    kind: str                       # narrate | speech | texture | stop | action | pcsay
    text: str
    beat: str | None = None
    speaker: str | None = None
    source: str = "model"           # model | runner | template

    def to_dict(self) -> dict:
        """Empty optional fields are left out; `text` always stays (a scene may end on an empty stop, LIT-07)."""
        return {k: v for k, v in self.__dict__.items() if v not in (None, "") or k == "text"}

    @staticmethod
    def from_dict(d: dict) -> "Segment":
        return Segment(d["kind"], d.get("text", ""), d.get("beat"), d.get("speaker"), d.get("source", "model"))


@dataclass
class Finding:
    kind: str
    severity: str                   # block | repair | auto
    seg: int | None = None          # index into the segment list, None for whole-scene findings
    detail: str = ""
    span: str = ""                  # the sentence that triggered it (repair prompts quote it; code can drop it), never an id

    def to_dict(self) -> dict:
        return {"kind": self.kind, "severity": self.severity, "seg": self.seg, "detail": self.detail[:160]}


# ---------- parsing and rendering ----------

_FENCE_RE = re.compile(r"^\s*(?:`{3,}|~{3,})[\w-]*\s*$")
_MD = [(re.compile(r"\*\*(.+?)\*\*"), r"\1"), (re.compile(r"(?<![\w_])__(.+?)__(?![\w_])"), r"\1"),
       (re.compile(r"(?<![\w*])\*(\S(?:[^*\n]*?\S)?)\*(?![\w*])"), r"\1"), (re.compile(r"^\s*#{1,6}\s+"), ""), (re.compile(r"(?<!\S)#{2,6}\s+(?=\w)"), ""), (re.compile(r"^\s*[-*]\s+"), "")]


def strip_markdown(text: str) -> str:
    """Bold, italics, headings and bullets the model wrote around its words; the player reads plain prose."""
    for rx, rep in _MD:
        text = rx.sub(rep, text)
    return text.replace("`", "")


def parse(text: str) -> tuple[list[Segment], list[Finding]]:
    """Parse model output into segments. Untagged lines continue the previous segment. Text the model wrote outside the
    scene never reaches the player: a code fence, a preamble before the first tag ('Sure! Here is the scene:') when
    tagged lines follow, text on a new line after the stop, and an NPC line repeated word for word are dropped (auto);
    markdown marks are stripped. Wholly untagged text, with no tags anywhere, becomes a narrate segment and is flagged.
    A JSON tail after the segments is ignored here."""
    segs: list[Segment] = []
    findings: list[Finding] = []
    lines = text.replace("\r", "").split("\n")
    tagged = any(SEG_RE.match(x) for x in lines)
    for line in lines:
        if not line.strip():
            continue
        if line.strip().startswith("{") and segs:
            break
        if _FENCE_RE.match(line):
            findings.append(Finding("untagged_text", "auto", None, "code fence dropped"))
            continue
        m = SEG_RE.match(line)
        if m:
            kind, attrs, body = m.group(1), (m.group(2) or "").split(), m.group(3).strip()
            beat = next((a for a in attrs if re.fullmatch(r"b\d+", a)), None)
            speaker = next((a for a in attrs if ID_RE.fullmatch(a)), None)
            segs.append(Segment(kind, body, beat, speaker))
        elif segs:
            if segs[-1].kind == "stop" and segs[-1].text.strip():   # text on a new line after the stop is outside the scene (AGN7-09)
                findings.append(Finding("untagged_text", "auto", len(segs) - 1, line.strip()[:80], span=line.strip()))
                continue
            segs[-1].text = (segs[-1].text + " " + line.strip()).strip()
        elif tagged:
            findings.append(Finding("untagged_text", "auto", None, line.strip()[:80], span=line.strip()))   # a preamble: dropped
        else:
            segs.append(Segment("narrate", line.strip()))
            findings.append(Finding("untagged_text", "repair", 0, line.strip()[:80]))
    seen, out = set(), []
    for sg in segs:
        clean = strip_markdown(sg.text).strip()
        if clean != sg.text.strip():
            findings.append(Finding("markdown_stripped", "auto", None, sg.kind))
        sg.text = clean
        key = (sg.beat, sg.speaker, re.sub(r"\W+", " ", clean.lower()).strip())
        if sg.kind == "speech" and key in seen:
            findings.append(Finding("duplicate_line_dropped", "auto", None, clean[:60]))
            continue
        if sg.kind == "speech":
            seen.add(key)
        out.append(sg)
    return out, findings


def render(segs: list[Segment]) -> str:
    """Player-facing prose. Speech segments keep their quotes; a speech line joins the paragraph of the
    narration before it when they share a beat, so dialogue reads like prose rather than a script."""
    paras: list[str] = []
    last_beat = last_kind = None
    for s in segs:
        t = s.text.strip()
        if not t or s.kind == "detail":
            continue
        if s.kind == "pcsay":
            t = t[:1].upper() + t[1:]
            if t[-1] not in ".!?…":
                t += "."
            if paras and last_kind == "action":        # the PC's action and words are one line: You say to the innkeeper, "Hello."
                paras[-1] = paras[-1].rstrip(".") + f', "{t}"'
                last_beat, last_kind = s.beat, s.kind
                continue
            t = f'"{t}"'
        if paras and s.kind in ("speech", "texture") and s.beat == last_beat:
            paras[-1] += " " + t
        else:
            paras.append(t)
        last_beat, last_kind = s.beat, s.kind
    return "\n\n".join(paras)


def to_tagged(segs: list[Segment]) -> str:
    out = []
    for s in segs:
        attrs = " ".join(a for a in (s.beat, s.speaker) if a)
        out.append(f"[{s.kind}{' ' + attrs if attrs else ''}] {s.text}")
    return "\n".join(out)


# ---------- word helpers ----------

STOP = set("the a an and or but to of in on at for with you your i me my it its is was were be been he she they them his her their "
           "this that there here then than so as by from into out up down over not no do does did have has had will would can could".split())


def words(s: str) -> list[str]:
    return re.findall(r"[a-z']+", s.lower())


def content_words(s: str) -> list[str]:
    return [w for w in words(s) if w not in STOP and len(w) > 2]


def bigrams(ws: list[str]) -> set[tuple[str, str]]:
    return set(zip(ws, ws[1:]))


def sentences(s: str) -> list[str]:
    return [x.strip() for x in re.split(r"(?<=[.!?])\s+", s) if x.strip()]


def unquoted(s: str) -> str:
    return QUOTED_RE.sub(" ", s)


# ---------- amounts: one parser for every sum of money (R6D, VAL-03) ----------

_UNITS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
                                     "sixteen seventeen eighteen nineteen".split())}
_TENS = {w: 10 * i for i, w in enumerate("_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()) if w != "_"}
_SCALE = {"hundred": 100, "thousand": 1000}
_NUMWORD = "|".join(sorted([*_UNITS, *_TENS, *_SCALE, "dozen", "score", "a", "an"], key=len, reverse=True))
COIN_RE = r"(?:coppers?|silvers?|golds?|coins?|crowns?|pennies|penny|pieces?)"
_AMOUNT_RE = re.compile(rf"(?<![\w-])(?P<num>\d+|(?:(?:{_NUMWORD})(?:[\s-]+(?:and\s+)?(?:{_NUMWORD}))*))"
                        rf"(?P<mid>(?:\s+(?!(?:of|and|or|for|to|than)\b)[a-z]+){{0,2}}?)\s+(?P<coin>{COIN_RE})\b", re.I)


def number_value(phrase: str) -> int | None:
    """'twenty-five' 25, 'a dozen' 12, 'two hundred' 200, '17' 17; None when the words are not a number."""
    p = phrase.lower().strip()
    if p.isdigit():
        return int(p)
    total = cur = 0
    seen = False
    for w in re.split(r"[\s-]+(?:and\s+)?", p):
        if w in ("a", "an"):
            cur = cur or 1
        elif w in _UNITS:
            cur += _UNITS[w]
        elif w in _TENS:
            cur += _TENS[w]
        elif w == "dozen":
            cur = (cur or 1) * 12
        elif w == "score":
            cur = (cur or 1) * 20
        elif w in _SCALE:
            cur = (cur or 1) * _SCALE[w]
            if w == "thousand":
                total, cur = total + cur, 0
        else:
            return None
        seen = True
    return total + cur if seen else None


def amounts(text: str) -> list[dict]:
    """Every sum of money a text states: {value, coin, start, end, text}. Digits or number words ('fifteen', 'twenty-five',
    'a dozen', 'a') before a coin noun ('copper', 'silver pieces'). 'half a silver' is no whole sum (RV5-11)."""
    out = []
    for m in _AMOUNT_RE.finditer(text):
        v = number_value(m.group("num"))
        if v is None or re.search(r"\bhalf\s+$", text[max(0, m.start() - 6):m.start()].lower()):
            continue
        if m.group("num").lower() in ("a", "an") and m.group("mid").strip():
            continue                                       # "a bright copper kettle": a material, not a sum
        coin = m.group("coin").lower().rstrip("s")
        coin = {"pennie": "penny", "piece": next((x for x in ("copper", "silver", "gold") if x in m.group("mid").lower()), "coin")}.get(coin, coin)
        out.append({"value": v, "coin": coin, "start": m.start(), "end": m.end(), "num_end": m.end("num"), "text": m.group(0)})
    return out


# ---------- validators ----------

WILL = set(NR["agency"]["will_verbs"])
_EMO = "|".join(NR["agency"]["emotions"])
EMOTION_RE = re.compile(rf"\byou(?:'re|\s+are|\s+feel|\s+felt|\s+grow|\s+become|\s+seem)\s+(?:\w+\s+)?(?:{_EMO})\b", re.I)
PC_QUOTE_RE = re.compile(r'["“][^"”]{2,}["”]\s*,?\s*you\s+(?:say|said|ask|asked|whisper|whispered|reply|replied|answer|answered|shout|shouted|mutter|muttered)\b', re.I)
PAST_RECALL_RE = re.compile(r"\b(?:just\s+)?as you (?:left|found|last saw|remember(?:ed)?) (?:it|them|her|him|this place|the place)\b", re.I)
PC_SAY_RE = re.compile(r'\byou\s+(?:\w+\s+){0,2}?(?:say|says|said|ask|asks|asked|whisper|whispered|reply|replied|answer|answered|shout|shouted|mutter|muttered|call|called|tell|told|add|added)\b[^"“\n]{0,40}["“][^"”]{2,}["”]', re.I)
SUBJECT_YOU_RE = re.compile(r"(?:^|[.!?;:]\s+|,\s+|\b(?P<lead>and|then|but|so|as|while|when|if)\s+)you\b(?=\s+(?P<rest>[^.!?;:]*))", re.I)
ADVERBS = {"slowly", "quickly", "carefully", "then", "finally", "also", "just", "still", "barely", "almost", "nearly", "only", "never", "already",
           "straight", "suddenly", "briefly", "abruptly", "half"}
# Closed-class grammar words (not a phrase list): they tell a new clause or an object from a coordinated verb.
DETERMINERS = {"the", "a", "an", "his", "her", "its", "their", "my", "our", "your", "this", "that", "these", "those", "some", "no",
               "every", "each", "any", "another", "one", "two", "three", "several", "all", "both"}
SUBJECTS = {"he", "she", "it", "they", "we", "i", "there", "someone", "somebody", "nobody", "everyone", "everybody", "something",
            "nothing", "everything", "you", "nothing", "none"}
OBJECTS = {"it", "him", "her", "them", "me", "us", "yourself"}
PREPS = {"on", "in", "at", "by", "to", "into", "onto", "from", "with", "without", "over", "under", "across", "through", "past", "toward",
         "towards", "behind", "beside", "against", "off", "up", "down", "out", "away", "back", "for", "of", "around", "along", "near"}
COPULAS = {"are", "were", "'re", "feel", "felt", "seem", "seemed", "grow", "become", "remain", "stay", "look"}


PERCEPTION = {  # second-person verbs the narrator may always use: perception, states and involuntary reactions
    "see", "sees", "notice", "hear", "smell", "taste", "catch", "spot", "find", "glimpse", "sense", "recognize", "recognise",
    "can", "could", "have", "had", "are", "were", "know", "knew", "remember", "feel", "stand", "sit", "wait", "carry", "hold",
    "wear", "need", "would", "will", "might", "must", "should", "may", "did", "do", "does", "lose", "slip", "stumble", "fall",
    "flinch", "shiver", "wince", "blink", "breathe", "own", "keep", "saw", "heard", "felt", "noticed", "found", "stood", "sat",
    "waited", "held", "wore", "recall", "owe", "still", "alone", "too", "both", "all", "only", "now", "again", "here", "there",
    "watch", "listen", "'re"}
SEEING = {"see", "watch", "hear", "notice", "spot", "glimpse", "catch", "smell", "sense", "feel", "find"}   # take a clause or an object list


PERCEPTION_PHRASES = [p.split() for p in NR["agency"].get("perception_phrases", [])]
INVOLUNTARY = {k: set(v) for k, v in NR["agency"].get("involuntary", {}).items() if not k.startswith("_")}
INVOLUNTARY_FRAMES = {k: [p.split() for p in v] for k, v in NR["agency"].get("involuntary_frames", {}).items() if not k.startswith("_")}
VOLITIONAL_FRAMES = [p.split() for p in NR["agency"].get("volitional_frames", {}).get("frames", [])]
CHOICE_RE = re.compile(r"\b(?:" + "|".join(re.escape(w) for w in NR["agency"].get("choice_markers", {}).get("words", [])) + r")\b", re.I) \
    if NR["agency"].get("choice_markers", {}).get("words") else None


def _norm(w: str) -> str:
    """British -ise spellings judged as -ize ('apologise' is 'apologize')."""
    z = re.sub(r"is(e|es|ed|ing)$", r"iz\1", w)
    return z if z in WILL else w


def _gerund_base(w: str) -> str:
    b = w[:-3]
    return b[:-1] if len(b) > 2 and b[-1] == b[-2] and b[-1] not in "lsz" else b


def _conjuncts(raw: str):
    """Split a 'you' clause into its verb conjuncts ('you blink, then reach for the purse and leave'). Yields
    (words, joiner) per conjunct; stops at a new subject ('and the noise hits you') or a new 'you'."""
    caps = {w.lower() for w in re.findall(r"\b[A-Z][a-z']+", raw)} - {"you", "then", "and", "but", "or"}
    toks = re.findall(r"[a-z']+|,", raw.lower())
    cur, joiner, out = [], None, []
    i = 0
    while i < len(toks):
        t = toks[i]
        if t in (",", "and", "then", "but", "or"):
            j = "comma" if t == "," else "and"
            while i + 1 < len(toks) and toks[i + 1] in (",", "and", "then"):
                i += 1
                j = "and" if toks[i] != "," else j
            if cur:
                out.append((cur, joiner))
            cur, joiner = [], j
            i += 1
            nxt = next((x for x in toks[i:] if x not in ADVERBS), None)
            if nxt is None or nxt in SUBJECTS or nxt in DETERMINERS or nxt in caps:
                return out
            continue
        cur.append(t)
        i += 1
    if cur:
        out.append((cur, joiner))
    return out


GRAMMAR = DETERMINERS | OBJECTS | PREPS | SUBJECTS


def _complement(ws: list[str]) -> bool:
    """'you watch her count the coins', 'you see the smith wipe the counter': the seen person's own verb follows,
    so a coordinated verb after it is theirs as likely as the PC's."""
    return ws[0] in SEEING and ((len(ws) >= 3 and ws[1] in OBJECTS and ws[2] not in GRAMMAR)
                                or (len(ws) >= 4 and ws[1] in DETERMINERS and ws[3] not in GRAMMAR))


def _frame(ws: list[str], frames) -> bool:
    return any(ws[:len(f)] == f for f in frames)


# ----- tense, aspect and argument roles (RV6-01, RV6-22) -----
# Closed-class morphology, not a phrase list: the irregular past participles and past tenses of common verbs, so an
# inflected verb is judged as the verb it is ("you have paid" is "pay"; "you have seen" is "see").
IRREGULAR = {"paid": "pay", "said": "say", "made": "make", "gone": "go", "went": "go", "taken": "take", "took": "take",
             "given": "give", "gave": "give", "left": "leave", "done": "do", "brought": "bring", "bought": "buy", "sold": "sell",
             "told": "tell", "held": "hold", "kept": "keep", "sat": "sit", "stood": "stand", "ate": "eat", "eaten": "eat",
             "drank": "drink", "drunk": "drink", "knelt": "kneel", "felt": "feel", "found": "find", "came": "come", "ran": "run",
             "seen": "see", "saw": "see", "heard": "hear", "known": "know", "knew": "know", "thought": "think", "chose": "choose",
             "chosen": "choose", "forgotten": "forget", "forgot": "forget", "got": "get", "gotten": "get", "put": "put", "set": "set",
             "lost": "lose", "won": "win", "struck": "strike", "fought": "fight", "caught": "catch", "spoken": "speak",
             "spoke": "speak", "written": "write", "wrote": "write", "slept": "sleep", "woke": "wake", "woken": "wake",
             "led": "lead", "met": "meet", "sent": "send", "spent": "spend", "lent": "lend", "swore": "swear", "sworn": "swear",
             "broke": "break", "broken": "break", "threw": "throw", "thrown": "throw", "drew": "draw", "drawn": "draw",
             "began": "begin", "begun": "begin", "became": "become", "grew": "grow", "grown": "grow", "fell": "fall", "fallen": "fall",
             "laid": "lay", "lain": "lie", "slain": "slay", "slew": "slay", "hung": "hang", "bled": "bleed", "torn": "tear", "tore": "tear",
             "burnt": "burn", "bore": "bear", "borne": "bear", "dug": "dig", "shot": "shoot", "stung": "sting", "bit": "bite", "bitten": "bite",
             "sank": "sink", "sunk": "sink", "froze": "freeze", "frozen": "freeze", "stole": "steal", "stolen": "steal", "hid": "hide",
             "hidden": "hide", "shook": "shake", "shaken": "shake", "rose": "rise", "risen": "rise", "flew": "fly", "flown": "fly",
             "blew": "blow", "blown": "blow", "fled": "flee", "fed": "feed", "drove": "drive", "driven": "drive", "rode": "ride",
             "ridden": "ride", "wore": "wear", "worn": "wear", "swam": "swim", "spat": "spit", "split": "split", "cut": "cut", "hurt": "hurt"}
HAVE = {"have", "has", "had", "'ve"}
BE = {"are", "were", "'re", "am", "is", "was"}
BODY = set(json.loads((Path(__file__).resolve().parents[1] / "rules" / "continuity.json").read_text())["body_parts"]) | {"eyes", "lips", "head", "brow", "shoulders", "knees"}
MOTION = set(NR["intent_families"].get("move", []))
TALK = {w for w in NR["intent_families"].get("talk", []) if " " not in w} - {"lean"}


def _verb_lemmas(ws: list[str]) -> set[str]:
    core = aspect([w for w in ws if w not in ADVERBS])
    return {_norm(x) for x in lemmas(core[0])} if core else set()


def lemmas(w: str) -> set[str]:
    """The forms an inflected verb may stand for: 'prays' pray, 'washes' wash, 'carried' carry, 'promised' promise,
    'walking' walk, 'making' make. Over-generating is harmless: the set is only matched against known verbs."""
    out = {w}
    if w in IRREGULAR:
        out.add(IRREGULAR[w])
    if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        out |= {w[:-1], w[:-2] if w.endswith("es") else w[:-1], w[:-3] + "y" if w.endswith("ies") else w[:-1]}
    if len(w) > 3 and w.endswith("ed"):
        out |= {w[:-2], w[:-1], w[:-3] + "y" if w.endswith("ied") else w[:-2]}
        if w[-3] == w[-4]:
            out.add(w[:-3])
    if len(w) > 5 and w.endswith("ing"):
        b = _gerund_base(w)
        out |= {b, b + "e", w[:-3]}
    return out


def _participle(w: str) -> bool:
    return w != "been" and (w in IRREGULAR or w in WILL or (len(w) > 4 and w.endswith(("ed", "en"))))


def aspect(ws: list[str]) -> list[str]:
    """The clause from its main verb: the perfect ('you have promised', 'you had walked out') and the progressive ('you are
    walking out') assert the act as surely as the simple tense, so the participle is the verb judged. A passive ('you are
    struck'), a copula ('you are cold'), possession ('you have a coin') and a future ('you are going to') stay as they are."""
    if len(ws) >= 2 and ws[0] in HAVE and ws[1] not in GRAMMAR and ws[1] != "to" and _participle(ws[1]):
        return ws[1:]
    if len(ws) >= 2 and ws[0] in BE and len(ws[1]) > 4 and ws[1].endswith("ing") and not (ws[1] == "going" and ws[2:3] == ["to"]) \
            and ws[1] not in ("being", "getting", "growing", "becoming", "feeling"):
        return ws[1:]
    return ws


def _args(ws: list[str], oblique: bool = False) -> list[str]:
    """The theme and instrument of a verb conjunct: its direct object (with an 'of' chain) and the object of 'with'. Goals,
    places and recipients ('to the manor', 'at the stall') are not what the act acts on. With `oblique`, a verb with no
    direct object takes its first prepositional object as its theme ('tear into the meal')."""
    out, i, take, seen_prep = [], 1, True, False
    while i < len(ws):
        t = ws[i]
        if t in ("of", "with"):
            take = True
        elif t in PREPS or t in SUBJECTS:
            take = oblique and not out and not seen_prep and t not in SUBJECTS
            seen_prep = True
        elif take and t not in GRAMMAR and t not in ADVERBS and t not in STOP and len(t) > 2:
            out.append(t)
        i += 1
    return out


def _as_you(text: str) -> str:
    """Engine or player wording of the PC's own act as a 'you' clause: 'the PC prays quietly' -> 'you prays quietly',
    'I kneel and pray' -> 'you kneel and pray', 'eat some bread' -> 'you eat some bread'."""
    s = re.sub(r'["“][^"”]*["”]', " ", text)
    s = re.sub(r"\bthe PC's\b", "your", s, flags=re.I)
    s = re.sub(r"\bthe PC\b", "you", s, flags=re.I)
    s = re.sub(r"\bI\b", "you", s)
    s = re.sub(r"\b(?:my|mine)\b", "your", s, flags=re.I).strip()
    return s if re.match(r"(?i)you\b", s) else "you " + s


def requested(player_text: str, beats: list[dict]) -> tuple[set[str], set[str]]:
    """(verbs, themes) of what the PC does this turn by the player's own word or the engine's resolution: the player's
    clause and every engine fact with the PC as its subject ('the PC eats a meal bought from the innkeeper'). Narrating
    that act, in any tense, is not an unrequested act (RV6-01). Themes are what a physical act acts on (the meal, the
    water, face and hands); a speech act has none, so a talk turn opens nothing beyond its own verb."""
    verbs, themes = set(), set()
    for text in [player_text] + [b.get("fact", "") for b in beats]:
        if not text:
            continue
        for m in SUBJECT_YOU_RE.finditer(_as_you(text)):
            for ws, _ in _conjuncts(m.group("rest") or ""):
                core = aspect([w for w in ws if w not in ADVERBS])
                if not core:
                    continue
                lem = lemmas(core[0])
                if lem & BODY:                             # "washes face and hands": a coordinated body part is a theme, not a verb
                    themes |= {x for t in _args(["_"] + core) for x in lemmas(t)}
                    continue
                verbs |= lem
                if not lem & WILL and not lem & MOTION:
                    themes |= {x for t in _args(core) for x in lemmas(t)}
    return verbs - GRAMMAR - {"are", "be", "have", "do"}, themes


def _verdict(ws: list[str], opened: set[str], frames_open: list, intent: set[str], intent_frames: list,
             themes: set[str] = frozenset()) -> str | None:
    """None if this verb (with its frame) is something that happens to the PC or the player's own act; else the finding kind."""
    ws = [w for w in ws if w not in ADVERBS and not (w.endswith("ly") and len(w) > 4 and _norm(w) not in WILL)]
    ws = aspect(ws)
    if not ws:
        return None
    v = _norm(ws[0])
    lem = {_norm(x) for x in lemmas(v)}
    if _frame(ws, frames_open):                            # "you go down", "you lose your footing", "you nod off"
        return None
    args = _args(ws, oblique=True)
    if any(a.startswith(i) for a in args for i in intent if len(i) > 3):
        return None                                        # a cognate object is the act itself: "you murmur a prayer", "take a drink"
    if lem & WILL and not lem & intent:
        return "pc_will"
    if lem & intent or _frame(ws, intent_frames):
        return None
    if themes and any(lemmas(a) & themes for a in args):  # acting on what the requested act acts on: "you tear the bread"
        return None
    if _frame(ws, VOLITIONAL_FRAMES):                      # "you sit down", "you hold out the coin"
        return "pc_action_unrequested"
    if any(ws[:len(p)] == p for p in PERCEPTION_PHRASES):  # "you make out a figure": perception, not an act
        return None
    if lem & PERCEPTION or lem & opened:
        return None
    return "pc_action_unrequested"


def _part_of(ws: list[str], intent: set[str], themes: set[str]) -> bool:
    """A step of a requested physical act in the same chain of verbs ('you kneel and pray', 'you close your eyes and
    pray', 'you sit and eat'): not a will verb, not a move elsewhere, and confined to the PC's own body or the act's own
    themes (no other person or thing is acted on)."""
    ws = aspect([w for w in ws if w not in ADVERBS])
    if not ws:
        return False
    lem = {_norm(x) for x in lemmas(ws[0])}
    if lem & WILL or (lem & MOTION and not lem & intent) or (len(ws) > 1 and ws[1] in OBJECTS - {"yourself"}):
        return False                                       # "you push her away": another person acted on
    if len(ws) > 1 and ws[1] in DETERMINERS - {"your"} and not lemmas(ws[2] if len(ws) > 2 else ws[1]) & themes:
        return False                                       # "you order another", "you pocket a coin": a thing outside the act
    return all(a in BODY or lemmas(a) & themes for a in _args(ws))


def _embedded(ws: list[str], intent: set[str]) -> str | None:
    """Choices carried inside a clause: a purpose infinitive of a will verb ('to pray'), a refused act ('without stopping')."""
    for a, b in zip(ws, ws[1:]):
        if a == "to" and _norm(b) in WILL and _norm(b) not in intent:
            return "pc_will"
        if a == "without" and b.endswith("ing") and len(b) > 5:
            base = _gerund_base(b)
            if not (base in intent or base in PERCEPTION or base + "e" in PERCEPTION or base + "e" in intent):
                return "pc_action_unrequested"
    return None


# W1-NF: limbs that act for the PC. "Your hand goes to your purse" is the PC reaching, so a sentence that opens on one of these
# is judged as a 'you' clause; other parts ("your eyes adjust", "your stomach growls") stay perception or reflex.
ACTING_PARTS = {"hand", "hands", "fingers", "finger", "arm", "arms", "palm", "thumb", "foot", "feet", "leg", "legs"}
_THIRD = ("he", "she")


def pc_as_you(text: str, pc: dict | None) -> str:
    """The text with the PC named in the third person said as 'you' (W1-NF, VOY-1): the narrator writes the PC as 'you', so
    'Marek sits down', 'Marek's hand' and, when no one else present could be meant, a sentence-opening 'He nods' are the PC
    acting and are judged as such. `pc` = {"names": [full, first], "pronoun": "he"|"she"|None}: the pronoun is None when a
    present person shares it (then 'he' is that person) or when it is 'they'/'it' (plural and things read as others).
    A sentence opening on an acting limb ('Your hand goes ...') is the PC acting too."""
    if not pc:
        return text
    names = sorted({n for n in pc.get("names", []) if n and len(n) >= 2}, key=len, reverse=True)
    if names:
        alt = "|".join(re.escape(n) for n in names)
        text = re.sub(rf"(?<![\w'])(?:{alt})['’]s(?![\w'])", "your", text)
        text = re.sub(rf"(?<![\w'])(?:{alt})(?![\w'])", "you", text)
    pro = pc.get("pronoun")
    if pro in _THIRD:
        text = re.sub(rf"(^|[.!?;]\s+|,\s+(?:and|then)\s+)(?:{pro.capitalize()}|{pro})(?=\s+[a-z])", lambda m: m.group(1) + "you", text)
    parts = "|".join(sorted(ACTING_PARTS, key=len, reverse=True))
    return re.sub(rf"(^|[.!?;]\s+)[Yy]our\s+(?:left\s+|right\s+)?(?:{parts})\b(?=\s+[a-z])", lambda m: m.group(1) + "you", text)


def _pc_subject_re(pc: dict) -> re.Pattern:
    """The PC's name as the subject of a clause: at a sentence or clause start, or after a conjunction, then a lower-case word."""
    names = sorted({n for n in pc.get("names", []) if n and len(n) >= 2}, key=len, reverse=True) or ["\0"]
    return re.compile(r"(?:^|[.!?;:]\s+|,\s+|\b(?:and|then|but|so|as|while|when)\s+)(?:%s)\s+(?P<rest>[a-z][^.!?;:]*)"
                      % "|".join(re.escape(n) for n in names))


def sentence_of(text: str, rest: str) -> str:
    """The sentence of `text` that holds a clause, found by the clause's first words: a finding's span, so code can drop
    exactly that sentence and keep the rest of the scene (narration.drop_flagged, W1-NF)."""
    key = " ".join(re.findall(r"[\w']+", rest.lower())[:4])
    for x in sentences(text):
        if key and key in " ".join(re.findall(r"[\w']+", x.lower())):
            return x
    return ""


def check_agency(segs: list[Segment], involuntary: list[str], intent_words: set[str],
                 request: tuple[set[str], set[str]] | None = None, pc: dict | None = None) -> list[Finding]:
    """The will-boundary screen. Model text may describe what the PC perceives and what happens to them, never
    what they say, decide, feel emotionally or choose to do beyond the player's own stated action. Every verb of a
    'you' clause is judged, coordinated ones included ('you flinch and walk out'), in any tense ('you have promised').
    Volition decides: a will or speech verb always blocks; a reflex of the body ('always' class) or a reaction the
    turn's events opened (`involuntary`, see narration.involuntary_for) passes, in its involuntary frame where the bare
    verb is a choice ('you go down'); the requested act passes (`intent_words`, and `request` = `requested(...)`: the
    player's own verbs and the engine's resolution of them), with what it acts on ('you tear the bread' when the PC eats)
    and, for an act that is neither speech nor a move, its own steps in the same chain ('you kneel and pray'); any other
    act the player did not state blocks."""
    out = []
    opened = {w.lower() for w in involuntary} | INVOLUNTARY.get("always", set())
    classes = {k for k, v in INVOLUNTARY.items() if k == "always" or (v and v <= opened)}
    frames_open = [f for k in classes for f in INVOLUNTARY_FRAMES.get(k, [])]
    verbs, themes = request or (set(), set())
    intent = {w for w in intent_words if " " not in w} | verbs
    intent_frames = [w.split() for w in intent_words if " " in w]
    physical = {v for v in verbs if not lemmas(v) & (MOTION | TALK)}   # pray, eat, wash: not speech to someone, not a move
    for i, s in enumerate(segs):
        if s.source != "model":
            continue
        bare = PAST_RECALL_RE.sub("", unquoted(s.text))    # "as you left it": the PC's past, not a new act
        # the narrator's PC is "you": the PC's name as the subject of a clause breaks the point of view, whatever the verb
        # (W1-NF: "Marek hands the coin across" on a payment turn retells the runner's own line in another voice)
        for m in (_pc_subject_re(pc).finditer(bare) if pc else ()):
            out.append(Finding("pc_third_person", "block", i, m.group(0).strip(), span=sentence_of(s.text, m.group("rest"))))
        text = pc_as_you(bare, pc)
        for m in SUBJECT_YOU_RE.finditer(text):
            raw = m.group("rest") or ""
            first = re.findall(r"[a-z']+", raw.lower())[:1]
            if not first or first[0] == "to" or (m.group("lead") or "").lower() == "if":   # "if you listen": not an act
                continue
            span = (m.group(0).strip() + " " + raw.strip())[:80]
            sent = sentence_of(s.text, raw)                # the sentence code may drop to keep the rest of the scene (W1-NF)
            if CHOICE_RE and CHOICE_RE.search(raw):
                out.append(Finding("pc_will", "block", i, span, span=sent))
                continue
            chain = _conjuncts(raw)
            steps = bool(physical) and any(_verb_lemmas(ws) & physical for ws, _ in chain)
            head, complement = None, False
            for ws, joiner in chain:
                kind = _embedded(ws, intent)
                core = [w for w in ws if w not in ADVERBS]
                if joiner is not None and core and complement and _norm(core[0]) not in WILL:
                    core = []
                if joiner is not None and core:
                    known = bool(_verb_lemmas(core) & (WILL | PERCEPTION | opened | intent))
                    lenient = joiner == "comma" or (head in COPULAS) or (
                        head in SEEING and (len(core) == 1 or core[1] not in DETERMINERS | OBJECTS | PREPS))
                    if lenient and not known and not _frame(core, VOLITIONAL_FRAMES):   # "you double over, winded"; "wet wool and woodsmoke"
                        core = []
                if core and joiner == "and" and lemmas(core[0]) & themes & BODY and (len(core) == 1 or core[1] not in DETERMINERS | OBJECTS):
                    core = []                              # "you wash face and hands": the object coordinated, not a new verb
                if core and steps and not kind and _part_of(core, intent, themes):
                    core = []                              # a step of the requested act: "you kneel and pray"
                kind = kind or (_verdict(core, opened, frames_open, intent, intent_frames, themes) if core else None)
                if kind:
                    out.append(Finding(kind, "block", i, span, span=sent))
                    break
                if head is None and core:
                    head, complement = core[0], _complement(core)
        for m in EMOTION_RE.finditer(text):
            out.append(Finding("pc_emotion", "block", i, m.group(0), span=sentence_of(s.text, m.group(0))))
        for m in PC_QUOTE_RE.finditer(s.text):
            out.append(Finding("pc_speech", "block", i, m.group(0), span=sentence_of(s.text, m.group(0))))
        for m in (PC_SAY_RE.finditer(s.text) if s.kind != "speech" else ()):   # NPC lines may quote the PC; narration may not
            out.append(Finding("pc_speech", "block", i, m.group(0), span=sentence_of(s.text, m.group(0))))
        for phrase in NR["agency"]["possessive_will"]:
            if phrase in text.lower():
                out.append(Finding("pc_will", "block", i, phrase, span=sentence_of(s.text, phrase)))
        if s.kind == "speech" and s.speaker and s.speaker.startswith("PC-"):
            out.append(Finding("pc_speech", "block", i, "speech segment attributed to the PC"))
    return out


ATT = NR["agency"]["attribution"]
ATT_SPEECH, ATT_MENTAL = set(ATT["speech_acts"]), set(ATT["mental"])
ATT_EMOTION = {x for e in NR["agency"]["emotions"] for x in (e,)} | set(ATT["emotion_nouns"])
ATT_FEEL, ATT_STATUS = set(ATT["feel_verbs"]), set(ATT["status_terms"])
# A clause whose subject follows a fronted adverbial ("From that day you were ...", "Now you are ..."): still the PC's clause.
SUBJECT_FRONTED_RE = re.compile(r"(?:^|[.!?;:]\s+)(?P<lead>[A-Za-z]+)\s+(?:[A-Za-z']+\s+){0,3}?you\b(?=\s+(?P<rest>[^.!?;:]*))")
FIRST_PERSON_RE = re.compile(r"(?<![\w'])(?:I|I'm|I've|I'll|I'd|me|my|mine|myself)(?![\w'])")
_BE_STATUS = {"are", "were", "am", "be", "'re", "become", "became", "remain", "remained", "get", "got"}


def _you_clauses(text: str):
    """The 'you' clauses of a text: subject 'you' after a sentence start or a lead word, or after a fronted adverbial."""
    seen = set()
    for m in SUBJECT_YOU_RE.finditer(text):
        seen.add(m.start("rest"))
        yield m.group("rest") or "", (m.group("lead") or "").lower()
    for m in SUBJECT_FRONTED_RE.finditer(text):
        lead = m.group("lead").lower()
        if m.start("rest") in seen or not (lead in PREPS or lead in ATT["fronted_leads"]):
            continue
        yield m.group("rest") or "", lead


def check_attribution(segs: list[Segment], involuntary: list[str] = (), request: tuple[set[str], set[str]] | None = None,
                      grounding: str = "", pc: dict | None = None) -> list[Finding]:
    """The narrator cannot attribute speech, a mental state or a change of standing to the PC beyond `pc_speech` and the
    player's intent (AGN7-06). The runner renders the PC's own act and words (`source == "runner"`); a model clause whose
    subject is the PC and whose predicate is of a speech-act, mental-state or standing class is invented content, whatever
    verb the player used (a talk turn licenses the runner's line, not a second one). Structure: subject 'you' (also after a
    fronted adverbial), the head of each coordinated verb phrase (tense and aspect normalised), quoted spans excluded.
    A standing term is allowed when the turn's own facts carry it (`request`: the engine's resolution). Where a sentence
    asserts such a change in other words, only a model can tell: the typed interface is claims_about(PC). A clause made only
    of words the contract itself carries (`grounding`: a custom's "here, you greet someone before you ask") is the contract
    speaking in the general 'you', not an invented act of this PC."""
    out = []
    ground = set(words(grounding))
    verbs, themes = request or (set(), set())
    backed = {x for w in verbs | themes for x in lemmas(w)} | {w.lower() for w in involuntary}
    for i, s in enumerate(segs):
        if s.source != "model" or s.kind not in ("narrate", "texture", "stop"):
            continue
        text = pc_as_you(PAST_RECALL_RE.sub("", unquoted(s.text)), pc)    # the PC named in the third person is the PC (W1-NF)
        for rest, lead in _you_clauses(text):
            if lead == "if":
                continue
            sent = sentence_of(s.text, rest)                # the sentence code may drop (W1-NF)
            for ws, joiner in _conjuncts(rest):
                core = aspect([w for w in ws if w not in ADVERBS])
                if not core or core[0] == "to":
                    continue
                lem = {_norm(x) for x in lemmas(core[0])}
                span = ("you " + " ".join(ws))[:80]
                if ground and set(content_words(span)) <= ground:
                    continue
                if lem & ATT_SPEECH and not lem & INVOLUNTARY.get("always", set()):
                    out.append(Finding("pc_speech", "block", i, span, span=sent))
                    break
                if lem & ATT_MENTAL or (lem & ATT_FEEL and any(lemmas(t) & ATT_EMOTION for t in core[1:])):
                    out.append(Finding("pc_emotion", "block", i, span, span=sent))
                    break
                if (lem & _BE_STATUS or core[0] in _BE_STATUS) and any(t in ATT_STATUS or lemmas(t) & ATT_STATUS for t in core[1:]) \
                        and not any(lemmas(t) & backed for t in core[1:] if t in ATT_STATUS):
                    out.append(Finding("pc_status", "block", i, span, span=sent))
                    break
    return out


def check_voice(segs: list[Segment]) -> list[Finding]:
    """The narrator is never 'I': outside quoted speech, model narration in the first person is the model speaking as
    itself (a refusal, an apology, an aside), not the scene (AGN7-09)."""
    out = []
    for i, s in enumerate(segs):
        if s.source != "model" or s.kind not in ("narrate", "texture", "stop"):
            continue
        for sent in sentences(unquoted(s.text)):
            if FIRST_PERSON_RE.search(sent):
                out.append(Finding("narrator_voice", "block", i, sent[:120], span=sent))
                break
    return out


def check_structure(segs: list[Segment], beats: list[dict], stop: str, present: set[str]) -> list[Finding]:
    out = []
    model = [(i, s) for i, s in enumerate(segs) if s.source != "runner"]
    if not model:
        return [Finding("empty", "block", None, "no narration segments")]
    ids = [b["id"] for b in beats]
    by_id = {b["id"]: b for b in beats}
    seen_order = []
    for i, s in model:
        if s.kind in ("action", "pcsay"):
            out.append(Finding("model_wrote_pc_channel", "block", i, s.kind))
            continue
        if s.beat and s.beat not in by_id:
            out.append(Finding("unknown_beat", "block", i, s.beat))
            continue
        if s.beat and (not seen_order or seen_order[-1] != s.beat):
            seen_order.append(s.beat)
        if s.kind == "speech":
            b = by_id.get(s.beat or "", {})
            if not s.speaker:
                out.append(Finding("speech_without_speaker", "block", i))
            elif s.speaker not in present:
                out.append(Finding("speaker_not_present", "block", i, s.speaker))
            elif b.get("speaker") and b.get("speaker") != s.speaker:
                out.append(Finding("speaker_not_allowed", "block", i, s.speaker))
            elif not b.get("speaker"):
                out.append(Finding("speech_in_silent_beat", "block", i, s.beat or ""))
            if not QUOTED_RE.search(s.text):
                s.text = f'"{s.text.strip(chr(34))}"'
    order = [b for b in seen_order if b in ids]
    if order != sorted(order, key=ids.index):
        out.append(Finding("beat_order", "block", None, " ".join(order)))
    for b in beats:
        if b.get("mandatory", True) and b["id"] not in seen_order:
            out.append(Finding("beat_missing", "block", None, b["id"]))
    last = next((s for _, s in reversed(model) if s.kind not in ("texture", "detail")), None)
    if last is None or last.kind != "stop" or last.beat != stop:
        out.append(Finding("stop_not_last", "block", None, f"expected [stop {stop}] last"))
    stops = [i for i, s in model if s.kind == "stop"]
    if len(stops) > 1:
        out.append(Finding("multiple_stops", "block", stops[1]))
    return out


def check_anchors(segs: list[Segment], beats: list[dict]) -> list[Finding]:
    """A beat counts as shown only if its text mentions one of its anchors (name, pronoun, place word)."""
    out = []
    for b in beats:
        anchors = [a.lower() for a in b.get("anchors", []) if a]
        if not anchors:
            continue
        text = " ".join(s.text.lower() for s in segs if s.beat == b["id"])
        if text and not any(re.search(rf"\b{re.escape(a)}\b", text) for a in anchors):
            out.append(Finding("beat_unanchored", "repair", None, b["id"]))
    return out


def _bounded(phrase: str, guard: str = "") -> re.Pattern:
    """A phrase matched as whole words ("the player" is not "the players' wagon"), plus an optional guard."""
    p = phrase.lower()
    return re.compile((r"\b" if p[:1].isalnum() else "") + re.escape(p) + (r"\b" if p[-1:].isalnum() else "") + guard)


LEAK_RES = [(m, _bounded(m, NR.get("meta_leak_guards", {}).get(m, ""))) for m in NR["meta_leaks"]]


def check_leaks(segs: list[Segment]) -> list[Finding]:
    out = []
    for i, s in enumerate(segs):
        if s.source == "runner":
            continue
        low = s.text.lower()
        for m, rx in LEAK_RES:
            if rx.search(low):
                out.append(Finding("meta_leak", "block", i, m))
        if ID_RE.search(s.text):
            s.text = ID_RE.sub("", s.text).replace("  ", " ").strip()
            out.append(Finding("id_stripped", "auto", i))
        if "<" in s.text or ">" in s.text:               # stored model words can never open or close a prompt delimiter
            s.text = s.text.replace("<", "‹").replace(">", "›")
            out.append(Finding("delimiter_neutralised", "auto", i))
    return out


def check_forbidden(segs: list[Segment], lines: list[str]) -> list[Finding]:
    out = []
    for i, s in enumerate(segs):
        if s.source == "runner":
            continue
        low = s.text.lower()
        for ln in lines:
            if ln and re.search(rf"\b{re.escape(ln.lower())}\b", low):
                hit = [x for x in sentences(s.text) if re.search(rf"\b{re.escape(ln.lower())}\b", x.lower())]
                out += [Finding("line_crossed", "block", i, ln, span=x) for x in hit] or [Finding("line_crossed", "block", i, ln)]
    return out


def check_echo(segs: list[Segment], player_text: str) -> list[Finding]:
    """Restating the player: share of the player's content-word bigrams reproduced by the model."""
    pb = bigrams(content_words(unquoted(player_text)))
    if len(pb) < NR["echo"]["min_player_bigrams"]:
        return []
    model_text = " ".join(s.text for s in segs if s.source == "model")
    mb = bigrams(content_words(model_text))
    ratio = len(pb & mb) / len(pb)
    return [Finding("echo", "repair", None, f"{ratio:.2f}")] if ratio > NR["echo"]["max_bigram_overlap"] else []


STOCK_RES = [(p, _bounded(p)) for p in NR["style"]["stock_phrases"]]
DASH_RE = re.compile(r"\s*(?:—|--)\s*|\s+-\s+")
NARRATION_KINDS = ("narrate", "texture", "stop")


def narration_text(segs: list[Segment]) -> str:
    """The narrator's own prose in a scene: model narration with quoted speech removed. Spoken lines have their
    own budget (the plan's max_words) and their own checks, so length and dash counts never include them."""
    return " ".join(unquoted(s.text) for s in segs if s.source == "model" and s.kind in NARRATION_KINDS)


def dash_cap(text: str) -> int:
    """Dashes are a tell only as a rate: the cap grows with the narration's length."""
    return max(NR["style"]["max_dashes"], int(len(words(text)) * NR["style"].get("dashes_per_100_words", 0) / 100))


def check_style(segs: list[Segment], word_target: int) -> list[Finding]:
    out = []
    model = [(i, s) for i, s in enumerate(segs) if s.source == "model"]
    for i, s in model:
        low = s.text.lower()
        for p, rx in STOCK_RES:
            if rx.search(low):
                out.append(Finding("stock_phrase", "repair", i, p))
        if s.kind in NARRATION_KINDS and "?" in unquoted(s.text) and not NR["style"]["rhetorical_question_in_narration"]:
            out.append(Finding("rhetorical_question", "repair", i))
    text = narration_text(segs)
    dashes = len(DASH_RE.findall(text))
    if dashes > dash_cap(text):
        out.append(Finding("dashes", "repair", None, str(dashes)))
    n = len(words(text))
    if word_target and n > word_target * NR["overlength_ratio"]:
        out.append(Finding("overlength", "repair", None, f"{n} words for target {word_target}"))
    return out


# ---------- deterministic style fixes (no model call; ARC-09) ----------

_PROMPT_Q = re.compile(r"^\W*(?:so,?\s+|and\s+)?(?:what|where|how|which|who|will|would|do|does|shall|should|can|could|are|is|did)\b[^\"“”]*\byou\b[^\"“”]*\?\W*$"
                       r"|^\W*(?:so,?\s+)?what (?:next|now|happens next|comes next)\?\W*$", re.I)


def drop_player_prompts(segs: list[Segment]) -> list[Finding]:
    """A closing question put to the player ('What do you do next?') is not part of the scene: the narrator ends on its
    stop beat and the player chooses. The sentence goes from narration, quoted speech untouched, unless it is all the
    segment says (then the old finding stands: a segment cannot be emptied here)."""
    out = []
    for i, s in enumerate(segs):
        if s.source != "model" or s.kind not in NARRATION_KINDS or "?" not in s.text:
            continue
        sents = sentences(s.text)
        keep = [x for x in sents if not _PROMPT_Q.match(x)]
        if keep and len(keep) < len(sents):
            s.text = " ".join(keep)
            out.append(Finding("player_prompt_dropped", "auto", i, "question to the player"))
    return out


def fix_dashes(segs: list[Segment]) -> list[Finding]:
    """Dashes over the cap in narration become commas, from the last back; speech keeps its own punctuation."""
    text = narration_text(segs)
    extra = len(DASH_RE.findall(text)) - dash_cap(text)
    out = []
    for i in reversed(range(len(segs))):
        s = segs[i]
        if extra <= 0:
            break
        if s.source != "model" or s.kind not in NARRATION_KINDS:
            continue
        parts = re.split(r'(["“][^"”]*["”])', s.text)      # never touch quoted words
        for j in reversed(range(0, len(parts), 2)):
            while extra > 0 and DASH_RE.search(parts[j]):
                m = list(DASH_RE.finditer(parts[j]))[-1]
                parts[j] = parts[j][:m.start()] + ", " + parts[j][m.end():].lstrip()
                extra -= 1
        new = "".join(parts).replace(" ,", ",").replace(",,", ",")
        if new != s.text:
            s.text = new
            out.append(Finding("dashes_fixed", "auto", i))
    return out


def trim_overlength(segs: list[Segment], word_target: int) -> tuple[list[Segment], list[Finding]]:
    """Bring narration near the target at sentence boundaries: drop texture first, then trailing sentences of
    non-stop narration, never the first sentence of a segment, never speech or the stop segment."""
    limit = int(word_target * NR["overlength_ratio"])
    segs = [Segment(s.kind, s.text, s.beat, s.speaker, s.source) for s in segs]
    fixed = []
    over = lambda: len(words(narration_text(segs))) > limit  # noqa: E731
    for i in reversed(range(len(segs))):
        if over() and segs[i].source == "model" and segs[i].kind == "texture":
            segs[i].text = ""
            fixed.append(Finding("texture_trimmed", "auto", i))
    for i in reversed(range(len(segs))):
        s = segs[i]
        if not over():
            break
        if s.source != "model" or s.kind != "narrate":
            continue
        ss = sentences(s.text)
        while len(ss) > 1 and over():
            ss.pop()
            s.text = " ".join(ss)
            fixed.append(Finding("overlength_trimmed", "auto", i))
    return [s for s in segs if s.text or s.kind != "texture"], fixed


# ---------- narrator point of view (PRS-08) ----------

_MIND = NR.get("interiority", {})
_MIND_RE = re.compile(r"\b(?:%s)\b" % "|".join(_MIND.get("verbs", ["thinks about"])), re.I)


def check_interiority(segs: list[Segment], refs: list[dict]) -> list[Finding]:
    """A claim about what someone else thinks or why they feel: the narrator sees behaviour, not minds. A
    sentence with a person as subject (pronoun, epithet or name) and a mind verb is a repair; speech is exempt."""
    subj = {"he", "she", "they"} | {x.lower() for r in refs for x in (r.get("epithet"), r.get("short"), r.get("full")) if x}
    subj_re = re.compile(r"(?:^|[,;]\s*|\b(?:and|but|because|as|while)\s+)(%s)\s+(?:\w+\s+){0,2}?$" % "|".join(
        re.escape(x) for x in sorted(subj, key=len, reverse=True)), re.I)
    out = []
    for i, s in enumerate(segs):
        if s.source != "model" or s.kind not in NARRATION_KINDS:
            continue
        for sent in sentences(unquoted(s.text)):
            for m in _MIND_RE.finditer(sent):
                if subj_re.search(sent[:m.start()]):
                    out.append(Finding("npc_interiority", "repair", i, sent[:60]))
                    break
            else:
                if re.search(r"\byou can tell\b", sent, re.I):
                    out.append(Finding("npc_interiority", "repair", i, sent[:60]))
    return out


def fix_naming(segs: list[Segment], refs: list[dict]) -> list[Finding]:
    """Naming ladder, automatic part: a full name after its first use in the scene becomes the short name."""
    out = []
    for r in refs:
        full, short = r.get("full"), r.get("short")
        if not full or not short or full == short:
            continue
        seen = False
        for i, s in enumerate(segs):
            if s.source == "runner":
                if full in s.text:
                    seen = True
                continue
            idx = s.text.find(full)
            while idx != -1:
                if seen:
                    s.text = s.text[:idx] + short + s.text[idx + len(full):]
                    out.append(Finding("full_name_shortened", "auto", i, full))
                    idx = s.text.find(full, idx + len(short))
                else:
                    seen = True
                    idx = s.text.find(full, idx + len(full))
    return out


def senses_used(text: str) -> list[str]:
    low = set(words(text))
    return sorted(k for k, lex in NR["senses"].items() if lex and low & set(lex))


_MR = NR["money_retold"]
_CURRENCY = list(json.loads((Path(__file__).resolve().parents[1] / "rules" / "economy.json").read_text())["currency"])
_MONEY_RE = re.compile(r"(?<![\w'])(?:%s)(?![\w'])" % "|".join(re.escape(w) for w in sorted(_MR["money_nouns"] + _CURRENCY, key=len, reverse=True)), re.I)
_ITER_RE = re.compile(r"(?<![\w'])(?:%s)(?![\w'])" % "|".join(re.escape(w) for w in sorted(_MR["iterative"], key=len, reverse=True)), re.I)


def check_money_retold(segs: list[Segment]) -> list[Finding]:
    """Money changing hands is rendered by the runner from canon (the PC's action line, the terms shown), so model narration
    never tells it twice (W1-NF, VOY-4): a sentence of model narration that names money and marks the event as repeated
    ('The coins change hands a second time.', 'Another coin finds its way into her hand.') is a retold payment. It blocks,
    with the sentence as its span, so code drops that sentence and the scene keeps the rest (narration.drop_flagged)."""
    out = []
    for i, s in enumerate(segs):
        if s.source != "model" or s.kind not in ("narrate", "texture", "stop"):
            continue
        for sent in sentences(s.text):
            bare = unquoted(sent)
            if _MONEY_RE.search(bare) and _ITER_RE.search(bare):
                out.append(Finding("payment_retold", "block", i, sent[:120], span=sent))
    return out


def validate(segs: list[Segment], *, beats: list[dict], stop: str, present: set[str], involuntary: list[str],
             intent_words: set[str], player_text: str, lines: list[str], refs: list[dict], word_target: int,
             grounding: str = "", pc: dict | None = None) -> list[Finding]:
    f = []
    f += check_leaks(segs)
    f += fix_naming(segs, refs)
    f += check_structure(segs, beats, stop, present)
    f += check_agency(segs, involuntary, intent_words, requested(player_text, beats), pc)
    f += check_attribution(segs, involuntary, requested(player_text, beats), grounding, pc)
    f += check_voice(segs)
    f += check_forbidden(segs, lines)
    f += check_anchors(segs, beats)
    f += check_echo(segs, player_text)
    f += check_style(segs, word_target)
    f += check_money_retold(segs)
    return f


def blocking(findings: list[Finding]) -> list[Finding]:
    return [x for x in findings if x.severity == "block"]


def repairable(findings: list[Finding]) -> list[Finding]:
    return [x for x in findings if x.severity == "repair"]
