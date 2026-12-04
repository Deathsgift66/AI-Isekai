"""Who: one reading of every person a player's line involves (owner direction 2026-12-02, "piece by piece: 1. Who").

For a line and the scene it is typed in, `read` says:
- actor: "PC" when the line is the player's own deed or words; an NPC id when it tells what someone else does
  ("The widow slaps me."), which the PC cannot author;
- targets: whom the PC's deed is aimed at (the object of the verb, or the owner of what it touches: "pick the noble's
  pocket", "kiss the widow's hand"); "PC" for the PC themself ("hug myself");
- addressees: to whom the words are said ("say to", "tell", "ask", "whisper to", "shout at", a name opening a quote,
  the last person spoken with for an unaddressed question); "room" for everyone present;
- mentioned: who the line is about without being aimed at or spoken to ("ask the innkeeper about the widow");
- unknown: person phrases that match nobody here (a name or role from elsewhere, or no one at all): never swapped for
  someone who is here;
- chosen: for a phrase several present people fit ("the guard" with two guards), the one taken and why.

Pure and deterministic: names the PC knows, roles, plural roles ("guards", "both guards"), pronouns through the scene's
focus (who "him"/"her"/"them" last meant), the partner of an unaddressed line, and simple sentence structure. It never
asks the player; when it cannot tell, it leaves the slot empty and the rest of the turn reads the line as before.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

SPEECH_VERBS = r"(?:say|says|said|tell|tells|told|ask|asks|asked|whisper|whispers|whispered|shout|shouts|shouted|yell|yells|yelled|" \
               r"call|calls|called|talk|talks|talked|speak|speaks|spoke|chat|chats|reply|replies|answer|answers|thank|thanks|" \
               r"greet|greets|warn|warns|beg|begs|order|orders|command|commands|mutter|mutters|murmur|murmurs|holler|hollers|" \
               r"explain|explains|promise|promises|apologi[sz]e|apologi[sz]es|lie|lies|confess|confesses|insult|insults|threaten|threatens|" \
               r"dare|dares|urge|urges|invite|invites|challenge|challenges|bid|bids|tease|teases|compliment|compliments)"
ROOM_WORDS = r"(?:everyone|everybody|all of you|you all|y'all|the room|the crowd|the whole room|all here|folks|people)"
ABOUT = r"(?:about|regarding|concerning|of|that|whether|if|why|where|when|how)"
OWNED = r"(?:pocket|pockets|purse|pouch|hand|hands|face|nose|arm|arms|shoulder|shoulders|cheek|hair|neck|back|leg|legs|head|ear|ears|" \
        r"foot|feet|belt|coat|cloak|sleeve|apron|hat|hood|collar|boots|necklace|ring|lips|chin)"   # on the person: a touch is theirs
# Not here: a pet, a horse, an apprentice, a cat ("hit the widow's cat"): the head noun is struck, never its owner.


HUSHED = re.compile(r"(?i)\b(?:whisper\w*|murmur\w*|under (?:my|his|her|their) breath|quietly to|in (?:his|her|their) ear|"
                    r"lean(?:s|ing)? (?:in|close) (?:and|to)|so (?:only|nobody|no one) (?:he|she|they|else) (?:can )?hears?|"
                    r"privately|in private|aside to)\b")


def hushed(line: str) -> bool:
    """The PC's words are for the listener alone (a whisper, an aside, "in her ear"): only they hear them."""
    outside = re.sub(r"[\"\u201c][^\"\u201d]*[\"\u201d]", " ", line or "")
    return bool(HUSHED.search(outside))


def as_told(line: str) -> str:
    """An unquoted whisper or aside as the plain telling the rules read ("whisper to the innkeeper that the noble is a
    thief" -> "tell the innkeeper that the noble is a thief"). Who hears it is decided by `hushed` on the typed line."""
    if re.search(r"[\"\u201c]", line or ""):
        return line
    if re.search(r"(?i)^\s*(?:i\s+)?\w+\s+(?:quietly\s+)?(?:to\s+)?(?:myself|himself|herself|themselves|no one|nobody)\b", line or ""):
        return line                                      # "I mutter to myself ...": words to nobody, as before
    return re.sub(r"(?i)^\s*(i\s+)?(?:whisper(?:s|ed)?|murmur(?:s|ed)?|mutter(?:s|ed)?)\s+(?:quietly\s+)?(?:to\s+)?(?=\S)", r"\1tell ", line, count=1)


@dataclass
class Who:
    actor: str = "PC"
    targets: list[str] = field(default_factory=list)
    addressees: list[str] = field(default_factory=list)
    mentioned: list[str] = field(default_factory=list)
    unknown: list[str] = field(default_factory=list)
    chosen: dict = field(default_factory=dict)
    said_after: str = ""            # "tell the innkeeper I mean no harm": the words after the one told ("I mean no harm")

    def to_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items() if v not in ([], {}, None, "")}


@dataclass
class _Ref:
    start: int
    end: int
    text: str
    ids: list[str]
    plural: bool = False
    kind: str = "person"            # person | pronoun | self | room | owner (a possessive typed without its apostrophe)


def _norm(t: str) -> str:
    return re.sub(r"\s+", " ", (t or "").replace("’", "'")).strip()


_HINT = None


def fixed_pronoun(role: str | None, drawn: str) -> str:
    """At creation (owner direction 2026-12-02: hard coded): a role word with a sex in English ("widow", "fisherman") fixes
    the pronoun; any other role keeps the one drawn. The draw is still made, so the world's random stream never moves."""
    return pronoun_of({"role": role, "pronoun": drawn})


def pronoun_of(e: dict) -> str:
    """The pronoun a person is meant by: their role's own word when it fixes one ("widow" is she, "fisherman" he, whatever
    the world drew at creation), else the stored one. Read-time, so old saves and seeded worlds are unchanged."""
    global _HINT
    if _HINT is None:
        import json
        from pathlib import Path
        _HINT = json.loads((Path(__file__).resolve().parents[1] / "rules" / "interpret.json").read_text())["pronoun_hint"]
    words = (e.get("role") or "").lower().split()
    for pr in ("she", "he"):
        if any(x in _HINT.get(pr, []) for x in words):
            return pr
    return e.get("pronoun") or "they"


def _people(w):
    """(present npcs, every living npc): the people who can be meant."""
    present = list(w.present())
    allp = [e for e in w.state["entities"].values() if e.get("type") == "npc" and e.get("status", "alive") == "alive"]
    return present, allp


def _labels(e: dict, known: set) -> list[str]:
    """Ways the PC can name `e`: their role (always), and their names once known."""
    out = []
    role = (e.get("role") or "").lower()
    if role:
        out.append(role)
    if e["id"] in known:
        name = (e.get("name") or "").lower()
        if name:
            out += [name, name.split()[0]]
        if e.get("short"):
            out.append(e["short"].lower())
    return [x for x in dict.fromkeys(out) if x]


def _find_refs(text: str, w, scope, known: set) -> list[_Ref]:
    """Every person reference in `text` (lowercased), longest first, with the ids each can mean (present people first)."""
    low = text.lower()
    present, allp = _people(w)
    pres_ids = {p["id"] for p in present}
    refs: list[_Ref] = []
    taken = [False] * len(low)

    def add(m, ids, plural=False, kind="person"):
        if any(taken[m.start():m.end()]):
            return
        for i in range(m.start(), m.end()):
            taken[i] = True
        refs.append(_Ref(m.start(), m.end(), m.group(0), ids, plural, kind))

    for m in re.finditer(rf"\b{ROOM_WORDS}\b", low):
        add(m, ["room"], True, "room")
    for m in re.finditer(r"\b(?:myself|me)\b", low):
        add(m, ["PC"], False, "self")
    # names and roles, longest label first so "chapel keeper" wins over "keeper"
    labels = sorted({(lab, e["id"]) for e in allp for lab in _labels(e, known)}, key=lambda x: -len(x[0]))
    by_label: dict[str, list[str]] = {}
    for lab, eid in labels:
        by_label.setdefault(lab, []).append(eid)
    roles = {(e.get("role") or "").lower() for e in allp if e.get("role")}
    for lab in sorted(by_label, key=len, reverse=True):
        ids = by_label[lab]
        here = [i for i in ids if i in pres_ids]
        is_role = lab in roles
        # plural roles: "both guards", "the guards", "the two guards"
        if is_role:
            for m in re.finditer(rf"\b(?:both|all|the two|the three|the|those|these)?\s*{re.escape(lab)}s\b", low):
                add(m, here or ids, True)
        for m in re.finditer(rf"(?<![\w'])(?:the\s+|that\s+|this\s+)?{re.escape(lab)}(?:'s)?(?![\w])", low):
            add(m, here or ids)
    # a plural of a role's last word ("both guards", "the guards" for two house guards): all present who fit
    for m in re.finditer(r"\b(?:(?:both|all|all the|the two|the three|the|those|these)\s+)?([a-z]+)s\b", low):
        if any(taken[m.start():m.end()]):
            continue
        ids = [e["id"] for e in present if (e.get("role") or "").lower().split()[-1:] == [m.group(1)]]
        if len(ids) > 1 or (ids and m.group(0).split()[0] in ("both", "all", "those", "these")):
            add(m, ids, True)
    # a role typed with a slip ("the keepr", "the inn keeper"): one letter off, or its spaces moved, for a present person
    for m in re.finditer(r"\b(?:the|that|this)\s+([a-z]+(?:\s[a-z]+)?)\b", low):
        if any(taken[m.start():m.end()]):
            continue
        typed = m.group(1)
        ids = [e["id"] for e in present for role in [(e.get("role") or "").lower()]
               if role and (typed.replace(" ", "") == role.replace(" ", "")
                            or any(_one_off(t, r) for t in typed.split()[:1]
                                   for r in [role.split()[-1], role.replace(" ", "")] + [role.split()[-1][-n:] for n in range(5, 8)]))]
        if ids:
            add(m, ids)
    # a role by its last word ("the keeper" for the innkeeper) when no full label matched there
    for m in re.finditer(r"\bthe\s+([a-z]+)\b", low):
        if any(taken[m.start():m.end()]):
            continue
        word = m.group(1)
        ids = [e["id"] for e in present if (e.get("role") or "").lower().endswith(word) and len(word) > 3]
        if ids:
            add(m, ids)
    # a possessive typed without its apostrophe ("pull Sinveas nose", "the widows foot"): the owner of what is touched
    for lab in sorted(by_label, key=len, reverse=True):
        follow = rf"\s+{OWNED}\b" if lab in roles else r"\s+[a-z]"   # a name + s before any word: "grab Kusas hat"; a role
        for m in re.finditer(rf"(?<![\w'])(?:the\s+)?{re.escape(lab)}s(?={follow})", low):   # + s only before something owned
            add(m, [i for i in by_label[lab] if i in pres_ids] or by_label[lab], False, "owner")
    # pronouns through the scene's focus
    focus = dict(getattr(scope, "focus", None) or {})
    for m in re.finditer(r"\b(him|her|them|his|their)\b", low):
        key = {"his": "him", "their": "them"}.get(m.group(1), m.group(1))
        tid = focus.get(key) if focus.get(key) in pres_ids else None
        if tid is None and key == "them" and getattr(scope, "partner", None) in pres_ids:
            tid = scope.partner
        if tid is None:                                    # one present person of that pronoun
            want = {"him": "he", "her": "she"}.get(key)
            cands = [p["id"] for p in present if want and pronoun_of(p) == want]
            tid = cands[0] if len(cands) == 1 else None
        if tid:
            add(m, [tid], False, "pronoun")
    return sorted(refs, key=lambda r: r.start)


def _one_off(a: str, b: str) -> bool:
    """A one-letter slip (missing, extra or changed) in a word of five letters or more."""
    if a == b or min(len(a), len(b)) < 4 or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        diff = [i for i, (x, y) in enumerate(zip(a, b)) if x != y]
        return len(diff) == 1 or (len(diff) == 2 and diff[1] == diff[0] + 1 and a[diff[0]] == b[diff[1]] and a[diff[1]] == b[diff[0]])
    s, l = sorted((a, b), key=len)
    return any(l[:i] + l[i + 1:] == s for i in range(len(l)))


def _pick(ids: list[str], scope, pres_ids: set) -> tuple[list[str], str]:
    """One person from several who fit: the one last in focus, else the first present (stable by id)."""
    here = [i for i in ids if i in pres_ids]
    if len(here) <= 1:
        return here, ""
    focus = set((getattr(scope, "focus", None) or {}).values()) | {getattr(scope, "partner", None)}
    hit = [i for i in here if i in focus]
    if hit:
        return [hit[0]], "the one last in the scene"
    return [sorted(here)[0]], "the first of them here"


_SPEECH_BASE = ("tell", "shout", "whisper", "thank", "greet", "yell", "speak", "talk", "answer", "reply", "mutter", "murmur",
                "holler", "explain", "promise", "insult", "threaten", "warn", "order", "command", "apologise", "apologize", "ask", "say")


_WORDS: set | None = None


def _is_word(w: str) -> bool:
    """A real English word (rules/lexicon.json), so never "fixed" into another ("walks" is no slip for "talks")."""
    global _WORDS
    if _WORDS is None:
        import json
        from pathlib import Path
        _WORDS = set(json.loads((Path(__file__).resolve().parents[1] / "rules" / "lexicon.json").read_text())["words"])
    return any(x in _WORDS for x in (w, w[:-1] if w.endswith("s") else w, w[:-2] if w.endswith("ed") else w))


def _fix_verbs(text: str, keep: set = frozenset()) -> str:
    """A speech verb typed with a slip ("tlel the sexton", "sohut at the crier") read as the verb it is. A real word, or a
    person's name or role (`keep`: "Tarns belt" is Tarn's belt, never "warns"), is left as typed."""
    def fix(m):
        w = m.group(0)
        low = w.lower()
        if re.fullmatch(SPEECH_VERBS, low) or _is_word(low) or low in keep or low.rstrip("s") in keep:
            return w
        hit = next((v for v in _SPEECH_BASE if _one_off(low, v) or _one_off(low, v + "s")), None)
        return hit or w
    return re.sub(r"(?<![\w'])[A-Za-z]{4,8}(?![\w'])", fix, text)


def read(line: str, w, scope=None) -> Who:
    """Who the line involves. See the module docstring."""
    who = Who()
    keep = {t for e in w.state["entities"].values() if e.get("type") == "npc"
            for t in f"{e.get('name') or ''} {e.get('role') or ''}".lower().split()}
    raw = _fix_verbs(_norm(line), keep)
    if not raw or raw.startswith("/"):
        return who
    known = set(w.state.get("names_known", {}).get(w.pc, ()))
    present, _ = _people(w)
    pres_ids = {p["id"] for p in present}
    quotes = [(m.start(), m.end()) for m in re.finditer(r"[\"“][^\"”]*[\"”]", raw)]
    in_quote = lambda i: any(a <= i < b for a, b in quotes)
    outside = "".join(" " if in_quote(i) else ch for i, ch in enumerate(raw))
    refs = _find_refs(raw, w, scope, known)

    def ids_of(r: _Ref) -> list[str]:
        if r.kind in ("room", "self"):
            return r.ids
        here = [i for i in r.ids if i in pres_ids]
        if not here:
            who.unknown.append(r.text)
            return []
        if r.plural:
            return here
        one, why = _pick(here, scope, pres_ids)
        if why:
            who.chosen[r.text] = {"id": one[0], "why": why, "of": here}
        return one

    def _talked_of(r: _Ref) -> list[str]:
        """Who is talked about: anyone, here or not (one match only when they are elsewhere)."""
        here = [i for i in r.ids if i in pres_ids]
        if here:
            return ids_of(r)
        return list(r.ids)                              # "the house guard" elsewhere could be either: both are talked of

    low_out = outside.lower()
    # someone else's act: the line opens with a person who does something ("The widow slaps me.")
    first = next((r for r in refs if not in_quote(r.start)), None)
    lead = low_out[:first.start].strip() if first else ""
    if first and first.kind in ("person", "pronoun") and (not lead or re.fullmatch(r"(?:one|some|two|both|each|all|none|neither|either) of|the other", lead)) \
            and re.match(r"\s*(?:'s\s+)?\w+(?:s|ed)\b", low_out[first.end:]) and not re.match(r"\s*,", low_out[first.end:]):
        ids = ids_of(first)
        who.actor = ids[0] if ids else "other"
        for r in refs:
            if r is not first and r.kind == "self":
                who.targets.append("PC")
        return who
    # a name opening a quote is the one spoken to ('"Mathe, a word please."')
    for a, b in quotes:
        inner = raw[a + 1:b - 1]
        for r in refs:
            if a < r.start < b and not raw[a + 1:r.start].strip() and re.match(r"\s*[,!?]", raw[r.end:b]):
                who.addressees += ids_of(r)
    speech = bool(re.search(rf"\b{SPEECH_VERBS}\b", low_out)) or bool(quotes)
    about_at = [m.end() for m in re.finditer(rf"\b{ABOUT}\b", low_out)]
    for r in refs:
        if in_quote(r.start):
            if r.kind in ("person",) and r.ids and not any(x in who.addressees for x in r.ids):
                who.mentioned += [i for i in r.ids if i in pres_ids] or []
            continue
        before = low_out[:r.start]
        if r.kind == "room":
            if speech or not re.search(r"\b(?:attack|hit|punch|kill|fight|strike)\b", before):
                who.addressees.append("room")
            else:
                who.targets += [p["id"] for p in present]
            continue
        if any(pos <= r.start for pos in about_at) and re.search(rf"\b{SPEECH_VERBS}\b", before):
            who.mentioned += _talked_of(r)                # "ask the innkeeper ABOUT the widow", "tell X THAT the noble ..."
            continue
        if re.search(rf"\b{SPEECH_VERBS}\b(?:\s+(?:to|at|with|out to))?\s*(?:\w+\s+)?$", before) or \
                re.search(r"\b(?:to|at|with)\s*$", before) and re.search(rf"\b{SPEECH_VERBS}\b", before):
            got = ids_of(r)
            who.addressees += got                         # "say to X", "tell X", "whisper to X", "shout at X"
            rest = raw[r.end:].strip(" ,:")
            if got and re.search(r"\b(?:tell|tells|told)\s*$", before) and rest and not quotes \
                    and not re.match(r"(?i)(?:that|about|to|if|whether|what|why|how|where|when|who|of|the truth|a|an|my|your|his|her|their)\b", rest):
                who.said_after = rest                     # the words told, as said: "tell Bra I mean no harm"
            continue
        if speech and who.addressees and not (r.text.endswith("'s") and re.search(rf"\b{OWNED}\b", low_out[r.end:r.end + 20])):
            who.mentioned += _talked_of(r)                    # "tell the noble the widow is lying": the widow is talked about
            continue
        if r.kind == "self":
            who.targets.append("PC")
            continue
        if ((r.text.endswith("'s") and r.kind == "person") or r.kind == "owner") and not r.plural \
                and not re.match(rf"\s*(?:\w+\s+)?{OWNED}\b", low_out[r.end:]) and re.match(r"\s*[a-z]", low_out[r.end:]):
            who.mentioned += ids_of(r)                    # "hit the widow's cat": the cat is struck, never the widow
            who.unknown.append(low_out[r.end:].split()[0] if low_out[r.end:].split() else "")
            continue
        who.targets += ids_of(r)                          # the object of the deed, or the owner of what it touches
    stop = r"(?:about|if|whether|that|what|why|how|where|when|who|for|to|me|myself|him|her|them|it|everyone|everybody|all|you|" \
           r"out|again|so|and|then|loudly|quietly|softly)"
    common = ("room", "crowd", "way", "truth", "time", "price", "news")
    for m in re.finditer(rf"\b{SPEECH_VERBS}\b(?:\s+(?:to|at|with))?\s+(?:(?:the|that|this|my|a|an)\s+([a-z]+)|(?!{stop}\b)([a-z][a-z'-]+))", low_out):
        word, pos = (m.group(1), m.start(1)) if m.group(1) else (m.group(2), m.start(2))
        if any(r.start <= pos < r.end for r in refs) or word in common:
            continue
        if m.group(2) and _is_word(word):                # "tell stories", "ask nicely": an ordinary word, not a name
            continue
        who.unknown.append(word)                          # "ask the ferryman", "ask Doli": nobody here of that name is asked instead
    question = bool(re.match(r"(?i)\s*(?:what|what's|whats|who|who's|where|where's|when|why|how|is|are|do|does|did|can|could|will|would|any)\b", outside)) \
        or outside.strip().endswith("?")
    open_pronoun = any(any(r.start <= m.start() < r.end for r in refs if r.kind == "pronoun") is False
                       for m in re.finditer(r"\b(?:him|her|his)\b", raw.lower()))   # "ask her" with two women here: nobody is guessed
    if (speech or (question and not who.targets)) and not who.addressees and not who.unknown and not open_pronoun \
            and getattr(scope, "partner", None) in pres_ids:
        who.addressees.append(scope.partner)              # an unaddressed question goes to the one last spoken with
    for k in ("targets", "addressees", "mentioned"):
        setattr(who, k, list(dict.fromkeys(getattr(who, k))))
    who.mentioned = [m for m in who.mentioned if m not in who.addressees and m not in who.targets]
    who.unknown = list(dict.fromkeys(who.unknown))
    return who
