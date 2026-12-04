"""Speech: what an NPC communicates is decided by code; how it is worded is the model's job (docs/systems/02_speech.md).

`plan()` reads the player's words, classifies their dialogue act and topics, checks what this NPC actually
knows and is willing to share, applies the loop breaker, and returns a SpeechPlan: the NPC's act, a factual
brief of what to say, a word cap, a voice card and an optional local word. The plan rides inside the narration
beat, so an ordinary exchange still costs one model call. `check_lines()` validates the spoken lines against
their plans and the speaker's recent lines; the turn engine records every line verbatim as an `utterance` event.
"""
from __future__ import annotations

import functools
import json
import random
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import affect as AFF
from . import emergence as EMG
from . import mystery as MYS
from . import watch as WATCH
from . import language as LANG
from . import factions as FAC
from . import psychology as PSY
from . import prose as P
from . import region as R
from . import voice as VO
from .recall import stem
from . import willing as WILL

ROOT = Path(__file__).resolve().parents[1]
SR = json.loads((ROOT / "rules" / "speech.json").read_text())
ECON = json.loads((ROOT / "rules" / "economy.json").read_text())
ACT_RES = {k: re.compile(v, re.I) for k, v in SR["player_acts"].items()}


@dataclass
class SpeechPlan:
    speaker: str
    act: str
    topic: str = ""
    say: str = ""                      # factual brief of the content; the only facts the line may state
    plain: str = ""                    # reported-speech rendering for the template narrator
    max_words: int = 20
    voice: str = ""
    term: dict | None = None           # optional local word {term, meaning}
    claims: list[str] = field(default_factory=list)   # claim ids asserted (tell events staged before narration)
    introduce: bool = False
    guarded: bool = False              # the speaker is keeping something back (no content given)
    recent: list[str] = field(default_factory=list)   # last lines of this conversation, oldest first
    mood: dict = field(default_factory=dict)   # shown emotion, tendency, conflicted (phase 6); felt-but-hidden stays out
    remembers: list[str] = field(default_factory=list)   # the speaker's own memories of the PC (phase 8)
    stance: str = ""                   # relationship stage toward the PC (phase 15)
    decision: dict | None = None       # psychology decision on a request (phase 14)
    denied: list[str] = field(default_factory=list)   # claims the speaker holds but denies: a lie (phase 17)
    events: list = field(default_factory=list)   # proposed events from a decision; not shown to the model
    name: str = ""                     # how the speaker refers to themself when introducing
    topic_id: str = ""                 # stable topic key (entity, goods or claim id) for loop detection
    repeat: bool = False               # the player asked this before; repeating the same answer is natural
    offer: dict | None = None          # an errand the speaker asks of the PC (phase 24); terms are binding if accepted
    want: str = ""                     # what the speaker is after in this moment (values, fears, goals, mood)
    subtext: str = ""                  # a masked feeling and how it leaks into behaviour, never into words
    habit: str = ""                    # the speaker's voice tic; code-only (never sent): its words are not a repeated line (ARC-07d)
    leave_reason: str = ""             # why this line ends the talk: repeat (loop breaker), patience, hostility; code-only
    answer: dict | None = None         # a memory answer (MEM7-14): act, event_seq / claim_id, route, by, confidence; code-only
    remembers_refs: list[str] = field(default_factory=list)   # the event (E<seq>) or claim each `remembers` line is (CTX7-06)
    memory_refs: list[int] = field(default_factory=list)      # the event(s) a memory answer cites, by seq (continuity.check_remembered)
    slots: dict = field(default_factory=dict)          # the act's content as typed values (voice.realise); code-only
    pc_told: list = field(default_factory=list)        # the PC's own telling (claim + tell, MA-020): the PC's act, not the
                                                       # listener's reply, so it is no reason to ask who heard it; never shown
    idiolect: dict = field(default_factory=dict)       # how this speaker talks (voice.idiolect); code-only

    def to_dict(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v not in (None, [], "", False) and k not in ("events", "pc_told")}


# ---------- reading the player ----------

def classify_conf(text: str) -> tuple[str, str]:
    """(act, confidence) of the player's words. The act is a guess at what the line does; "low" marks a reading
    (an insult put as a question, a threat put as a question) that may shape the NPC's tone but must not be written
    into canon: nothing relational or claim-making rides on it (CNV-04, see `stored_act`)."""
    from . import social as SOC
    t = text.strip().lower()
    if SOC.threat_read(t) == "threat":                    # a threat outranks the insult or request it comes wrapped in (CRED-06)
        return "threat", ("low" if t.endswith("?") else "high")   # read from the clause, not a word list (RV6-05)
    m = SOC.manner(t)
    if m:
        return m, ("low" if m == "insult" and SOC.insult_read(t) == "low" else "high")
    for act in ("ask_name", "ask_memory", "ask_where", "ask_price", "request_kind", "farewell", "condolence", "forgive", "thanks", "apology", "greet", "offer", "request"):
        if act == "request_kind":                        # a request outranks the courtesy wrapped around it
            if PSY.request_kind(t):
                return "request", "high"
        elif (SOC.hit(ACT_RES[act], t) if act == "ask_memory" else ACT_RES[act].search(t)):
            return act, "high"
    first = (re.findall(r"[a-z']+", t) or [""])[0]
    if t.endswith("?") or first in SR["question_words"]:
        return "question", "high"
    return "statement", "high"


def classify(text: str) -> str:
    return classify_conf(text)[0]


def stored_act(text: str) -> str:
    """The act written into the utterance event. Relationships and rumour trust it as fact, so an insult or threat
    read with low confidence is stored as the plain statement or question it also is."""
    act, conf = classify_conf(text)
    if conf == "low" and act in ("insult", "threat"):
        return "question" if text.strip().endswith("?") else "statement"
    return act


VEIL_RE = re.compile(SR["veiled_threat"]["re"], re.I)
_PRICEY_RE = re.compile(r"\b(?:buy|sell|selling|want|need|get|bring|fetch|order|give|cost|costs|price|much|spare|any|some|have|got|stock|serve|tell|about|know|try|taste|sell me)\b|\?$|^\s*(?:and|what about|how about)\b", re.I)


def veiled(text: str) -> bool:
    """A hint that leans on a secret ("would be a shame if someone found out") or a threat left unsaid ("be a pity if this
    stall burned down", "I know where you sleep": social.threat_read). Not an act and never stored as one: see `topics`."""
    from . import social as SOC
    return bool(VEIL_RE.search(text)) or SOC.threat_read(text) == "veiled"


def _settlement(region, loc):
    try:
        return R.settlement_of(region, loc)
    except KeyError:
        return None


SUBJECT_RES = {k: re.compile(v, re.I) for k, v in SR["subjects"].items()}
FOLLOW = {k: re.compile(v, re.I) for k, v in SR["follow_up"].items()}
PRICE_RE = re.compile(SR["conformity"]["price_claim"], re.I)
SELF_RE = re.compile(r"\b(?:yourself|your (?:work|trade|job|life|story|past|family|home)|about you|what do you do|what (?:are|is) you|are you from|where are you from)\b"
                     + "|" + SR["self_question"]["re"], re.I)
AFRAID_RE = re.compile(r"\b(?:afraid|scared|scares|frighten|frightens|frightened|fear|fears)\b", re.I)
MY_KIND_RE = re.compile(r"\b(?:my|our)\s+(?:own\s+)?(?:" + "|".join(sorted({re.escape(k) for ks in SR["secret_kinds"].values() for k in ks}, key=len, reverse=True))
                        + r")\w*", re.I)                    # a secret-kind word the PC owns ("my debt"): about the PC, not the listener
_SUBJECT_ORDER = ("recap_first", "recap_last", "hiding", "doings", "want", "feelings", "reputation", "ruler", "weather", "rumour", "town")
_SUBJECT_LABEL = {"rumour": "the news", "town": "the town", "feelings": "how they feel", "want": "what they want", "doings": "how they have been",
                  "hiding": "what they hold back", "recap_last": "what was just said", "recap_first": "the first question",
                  "reputation": "what is said of the PC", "ruler": "who has the say here", "weather": "the weather"}


def _a(word: str) -> str:
    return "an" if word[:1].lower() in "aeiou" else "a"


def _stem(x: str) -> str:
    return x[:4]


def _subject_of(text: str) -> str | None:
    for k in _SUBJECT_ORDER:
        if SUBJECT_RES[k].search(text):
            return k
    return None


def conversation(rows: list[dict], now: int, here: str | None) -> list[dict]:
    """This conversation (CNV-08, PIPE-05): the newest run of lines between the pair at this place with no pause
    longer than `gap_minutes`, the newest within that of now. A count window loses the start of a long talk and
    passes off a talk from years ago as the current one; older lines are memories, with their dates."""
    C = SR["conversation"]
    out, t_next = [], now
    for h in reversed(rows):
        t = h.get("t", t_next)
        if h.get("loc") not in (None, here) or t_next - t > C["gap_minutes"]:
            break
        out.append(h)
        t_next = t
    return list(reversed(out))[-C["cap"]:]


def _ref(w, t: str) -> dict | None:
    t = (t or "").split("#", 1)[0]                        # entity topics are keyed by question kind (CNV-09)
    e = w.state["entities"].get(t)
    if e and e.get("type") in ("npc", "loc", "faction"):
        return {"kind": e["type"], "id": t, "label": e["name"]}
    if t in ECON["prices_copper"]:
        return {"kind": "goods", "id": t, "label": t.replace("_", " ")}
    if t.startswith("subj:") and t[5:] in _SUBJECT_LABEL:
        return {"kind": "subject", "id": t, "label": _SUBJECT_LABEL[t[5:]]}
    return None


def _referents(w, history: list[dict], npc_id: str) -> list[dict]:
    """What this NPC was last asked about, newest first, distinct, at most `referents` of them (CNV-10): "is he
    honest?" after a price question still finds the person asked about before it."""
    out, seen = [], set()
    for h in reversed(history):
        if h["speaker"] != npc_id:
            continue
        r = _ref(w, h.get("topic") or "")
        if r and r["id"] not in seen:
            seen.add(r["id"])
            out.append(r)
            if len(out) >= SR["conversation"]["referents"]:
                break
    return out


PEOPLE_RES = {k: re.compile(v, re.I) for k, v in SR["follow_up_people"].items() if not k.startswith("_")}


def _person_wanted(low: str) -> str | None:
    """The pronoun a pointing word needs: 'he', 'she', '' (anyone) or None (no pointing word). The first one said wins."""
    hits = [(m.start(), k) for k, rx in PEOPLE_RES.items() for m in [rx.search(low)] if m]
    return min(hits)[1] if hits else None


def _follow_up(w, low: str, history: list[dict], npc_id: str) -> dict | None:
    refs = _referents(w, history, npc_id)
    if not refs:
        return None
    if FOLLOW["lead"].search(low.strip()):
        return refs[0]
    want = _person_wanted(low)
    if want is not None:                                  # a pronoun that does not fit the person points at no one
        return next((r for r in refs if r["kind"] == "npc" and (not want or w.state["entities"][r["id"]].get("pronoun", "they") in (want, "they"))), None)
    if FOLLOW["place"].search(low):
        return next((r for r in refs if r["kind"] == "loc"), None)
    return None


RELATION_RE = re.compile(SR["relations"]["re"], re.I)


def kin(w, npc: dict, word: str) -> list[str]:
    """CRED-02: the NPC's own kin named by a relation word, from the recorded links (partner, widow_of, children,
    parents, master, narrated relatives); the word's gender picks among several."""
    R_, ents, me = SR["relations"], w.state["entities"], npc["id"]
    grp = R_["groups"].get(word.lower())
    narrated = {"child": ("son", "daughter", "child"), "parent": ("mother", "father", "parent"), "sibling": ("brother", "sister"),
                "spouse": ("husband", "wife", "spouse")}.get(grp, ())
    ids = [k for k, e in sorted(ents.items()) if e.get("kin_of") == me and e.get("relation") in narrated]
    if grp == "spouse":
        ids = [x for x in (npc.get("partner"), npc.get("widow_of")) if x] + ids
    elif grp == "child":
        ids = list(npc.get("children") or []) + ids
    elif grp == "parent":
        ids = list(npc.get("parents") or []) + ids
    elif grp == "sibling":
        par = set(npc.get("parents") or [])
        ids = [k for k, e in sorted(ents.items()) if par and k != me and e.get("type") == "npc" and par & set(e.get("parents") or [])] + ids
    elif grp == "master":
        ids = [npc["master"]] if npc.get("master") else []
    elif grp == "apprentice":
        ids = [k for k, e in sorted(ents.items()) if e.get("master") == me]
    ids = [i for i in dict.fromkeys(ids) if i in ents and i != me]
    g = R_["gender"].get(word.lower())
    return ([i for i in ids if ents[i].get("pronoun") == g] or ids) if g else ids


def kin_word(w, npc: dict, tgt: dict) -> str:
    """How `npc` would name `tgt` as kin ("late husband", "son"), or ''."""
    me, t = npc["id"], tgt["id"]
    if npc.get("partner") == t or npc.get("widow_of") == t or tgt.get("partner") == me:
        grp = "spouse"
    elif t in (npc.get("children") or []) or me in (tgt.get("parents") or []):
        grp = "child"
    elif t in (npc.get("parents") or []) or me in (tgt.get("children") or []):
        grp = "parent"
    elif npc.get("master") == t:
        grp = "master"
    elif tgt.get("master") == me:
        grp = "apprentice"
    elif tgt.get("kin_of") == me and tgt.get("relation") in SR["relations"]["groups"]:
        grp = SR["relations"]["groups"][tgt["relation"]]
    elif npc.get("parents") and set(npc["parents"]) & set(tgt.get("parents") or []):
        grp = "sibling"
    else:
        return ""
    words = SR["relations"]["words"][grp]
    word = words.get(tgt.get("pronoun", ""), words[""])
    return ("late " if tgt.get("status", "alive") == "dead" else "") + word


def _possessive(npc: dict) -> str:
    return {"he": "his", "she": "her"}.get(npc.get("pronoun", ""), "their")


def _secret_score(c: dict, low: str, w, asked_of: str | None = None) -> int:
    """How strongly the player's words point at this secret claim: shared distinctive stems, a word of the claim's
    kind (guilt, betrayal, shame, tenderness) and a named anchor each count once. Wording need not match."""
    about = w.state["entities"].get(c.get("about"), {})
    own = {x.lower() for x in (about.get("name", "") + " " + (about.get("short") or "")).split()}
    words_ = {_stem(x) for x in re.findall(r"[a-z']{4,}", low)}
    distinct = {_stem(x) for x in P.content_words(c["statement"]) if len(x) >= SR["distinctive_word_min_len"] and x not in own}
    score = len(distinct & words_)
    if any(k in low and _rx(rf"\b{re.escape(k)}").search(low) for k in SR["secret_kinds"].get(c.get("kind", ""), [])):
        # a word of the claim's kind is, on its own, a natural probe when it is a question put to the holder ("do you owe anyone money?")
        asked = low.rstrip().endswith("?") or (low.split()[:1] and low.split()[0] in SR["question_words"])
        score += 2 if (asked_of and c.get("about") == asked_of and re.search(r"\byou(?:r|rself)?\b", low) and asked) else 1
    for e in w.state["entities"].values():                      # a named person or place the claim speaks of
        n = (e.get("short") or e.get("name") or "").lower()
        if e["id"] != c.get("about") and len(n) > 3 and n in c["statement"].lower() and _said(n, low):
            score += 1
            break
    return score


def _written_name(text: str, word: str) -> bool:
    """`word` appears capitalised in the middle of a sentence, so it is being used as a name and not as the plain word
    ("Well, I was thinking" and "is he well?" are not Eford Well)."""
    cap = word.capitalize()
    for m in (_rx(rf"\b{re.escape(cap)}\b").finditer(text) if cap in text else ()):
        before = text[:m.start()].rstrip()
        if before and before[-1] not in '.!?"“':
            return True
    return False


def _goods_asked(low: str) -> bool:
    """A goods word names a price topic only when the line asks, wants or offers for it; an aside about the ale
    ("I'm surprised the ale is drinkable") or a contrast ("not the price") does not."""
    return (bool(_PRICEY_RE.search(low)) or len(low.split()) <= 3) and not re.search(r"\bnot (?:about )?the price\b", low)


def _vocative_of(low: str, name: str) -> bool:
    """`name` is only how the line calls its listener: a leading ("mae, who ...", "oh, mae, ...") or trailing
    ("..., mae?") vocative, and nowhere else in the line."""
    n = re.escape(name)
    rest = re.sub(rf"^\W*(?:(?:oh|hey|ah|well|look|listen|so|now|yes|no|aye|please)\b\s*,?\s*)?{n}\s*,", " ", low, count=1)
    rest = re.sub(rf",\s*{n}\W*$", " ", rest, count=1)
    return rest != low and not re.search(rf"\b{n}\b", rest)


@functools.lru_cache(maxsize=8192)
def _rx(pattern: str):
    """A compiled pattern built from a world's names and words. The world's names outgrow the `re` module's own cache
    (512) in a long campaign, which then recompiled every name pattern on every line (soak 2026-11-25: 34,671 compiles in
    one turn); callers test the literal first, so only names that occur in the text are compiled at all."""
    return re.compile(pattern)


def _open_claims(state: dict, holder: str) -> set:
    """The claims `holder` holds open, in one pass over the beliefs. Asking `project._holds` once per claim scanned every
    belief for every claim, claims x beliefs, both growing with play (soak 2026-11-25: 16,545 scans in one turn)."""
    return {b["claim_id"] for b in state.get("beliefs", ()) if b["holder_id"] == holder and b["valid_to"] is None}


def _name_rx(n: str) -> str:
    """A name as the player wrote it: "Don", "Don's", "Thomas'"; never inside a contraction ("don't", "won't", "can't")."""
    return rf"\b{re.escape(n)}(?:'s|')?(?![\w'])"


def _said(n: str, low: str) -> bool:
    return n in low and _rx(_name_rx(n)).search(low) is not None


def topics(text: str, w, npc: dict, history: list[dict] | None = None) -> list[dict]:
    """Entities and subjects the player's words refer to, resolved against what exists in the world."""
    low = text.lower()
    out = []
    stop = set(SR["topic_stop_names"])
    settle = _settlement(w.region, npc.get("loc", ""))
    self_named = False
    hits = []                                                    # (entity, the words that named it, named in full)
    roles = {e.get("role") for e in w.state["entities"].values() if e.get("type") == "npc" and e.get("role")} | set(ECON["role_sells"])
    role_spans = [m.span(1) for r in roles if r in low for m in _rx(rf"\b(?:the|that|this|our|your|local|a|an)\s+({re.escape(r)})\b").finditer(low)]
    for e in w.state["entities"].values():
        if e.get("type") not in ("npc", "loc", "faction"):
            continue
        full = {e["name"].lower(), (e.get("short") or "").lower()}
        said_as = max((n for n in full if n and len(n) > 2 and n not in stop and _said(n, low)), key=len, default=None)
        if not said_as and e.get("type") == "loc" and len(e["name"].split()) > 1:
            tail = e["name"].split()[-1]                        # "the Well" for Eford Well: as a written name, or "the well"
            m = _rx(rf"\bthe ({re.escape(tail.lower())})\b").search(low) if tail.lower() in low else None
            # a person named by their trade ("the gate warden") is not the place whose last word is in it (RV6-24)
            in_role = m is not None and any(a <= m.start(1) < b for a, b in role_spans)
            if len(tail) > 2 and tail.lower() not in stop and (_written_name(text, tail) or (m and not in_role)):
                said_as = tail.lower()
        if said_as and e["id"] == npc["id"]:                     # the speaker's own name is not a place to look up; it asks about them (CNV-03)
            self_named = self_named or not _vocative_of(low, said_as)   # but "Mae, who ...?" only calls them (conv2 F2, A5-02)
        elif said_as:
            hits.append((e, said_as, said_as in full))
    # "Neroton Market" names the market, not the town inside its name; "the market" is the one here (RV5-12)
    hits = [h for h in hits if not any(o[1] != h[1] and h[1] in o[1] and _rx(rf"\b{re.escape(h[1])}\b").search(o[1]) for o in hits)]
    if any(h[2] for h in hits):
        hits = [h for h in hits if h[2]]
    elif len(hits) > 1:
        hits = [h for h in hits if settle and _settlement(w.region, h[0]["id"]) == settle] or hits[:1]
    out += [{"kind": e["type"], "id": e["id"], "label": e["name"], "named": True} for e, _, _ in hits]
    rel = RELATION_RE.search(low) if not out else None
    if rel:                                                      # "her late husband": the NPC's own kin, by the recorded links (CRED-02)
        owner = npc
        pos = re.match(r"\w+", rel.group(0)).group(0)
        if pos in ("his", "her"):                                # "his wife" after talk of a man is that man's wife
            ref = next((r for r in _referents(w, history or [], npc["id"]) if r["kind"] == "npc"), None)
            if ref and w.state["entities"][ref["id"]].get("pronoun") == ("he" if pos == "his" else "she"):
                owner = w.state["entities"][ref["id"]]
        ids = kin(w, owner, rel.group(1))
        if ids:
            out.append({"kind": "npc", "id": ids[0], "label": w.state["entities"][ids[0]]["name"], "kin_of": owner["id"]})
        else:
            out.append({"kind": "no_kin", "id": f"kin:{rel.group(1).lower()}", "label": rel.group(1).lower(), "kin_of": owner["id"]})
    if not out:                                                  # "the smith": a person named by their trade
        asked = [e for e in w.state["entities"].values() if e.get("type") == "npc" and e["id"] != npc["id"] and e.get("role")
                 and e["role"] in low and _rx(rf"\b(?:the|that|this|our|your|local)\s+{re.escape(e['role'])}\b").search(low)]
        here = [e for e in asked if settle is None or _settlement(w.region, e.get("home_loc", "")) == settle]
        alive = [e for e in here if e.get("status", "alive") == "alive"]
        for e in (alive or here):
            out.append({"kind": "npc", "id": e["id"], "label": e["name"]})
        if not here and asked and settle:                        # none in this town: the nearest one elsewhere (RV5-12)
            far = [(R.travel_minutes(w.region, settle["id"], (_settlement(w.region, e.get("home_loc", "")) or {}).get("id", ""), "foot"), e["id"], e)
                   for e in asked if e.get("status", "alive") == "alive" and _settlement(w.region, e.get("home_loc", ""))]
            far = sorted((m, i, e) for m, i, e in far if m is not None)
            if far:
                out.append({"kind": "npc", "id": far[0][2]["id"], "label": far[0][2]["name"], "elsewhere": True})
        if not out and settle:                                   # a trade nobody here plies: say so, rather than ignore the question
            roles = {e.get("role") for e in w.state["entities"].values() if e.get("type") == "npc"} | set(ECON["role_sells"])
            m = next((m for r in sorted(roles - {None, npc.get("role")}, key=len, reverse=True)
                      for m in [_rx(rf"\b(?:the|any|your|local)\s+({re.escape(r)})\b").search(low) if r in low else None] if m), None)
            if m:
                out.append({"kind": "no_one", "id": f"role:{m.group(1)}", "label": f"a {m.group(1)}"})
    for word in ECON["prices_copper"]:
        if re.search(rf"\b{word.replace('_', ' ')}s?\b", low) and _goods_asked(low):
            out.append({"kind": "goods", "id": word, "label": word.replace("_", " ")})
    subj = _subject_of(low)
    hint = veiled(low)
    matched = []
    for c in w.claims:
        if c["sensitivity"] != "secret" or c.get("kind") == "mystery_truth":
            continue
        if _secret_score(c, low, w, npc["id"]) < (1 if hint and c.get("about") == npc["id"] else 2):   # a hint at a secret needs one anchor
            continue
        if not hint and (AFRAID_RE.search(low) or MY_KIND_RE.search(low)) \
                and _secret_score(c, AFRAID_RE.sub(" ", MY_KIND_RE.sub(" ", low)), w, npc["id"]) == 0:
            continue    # R6A: "what are you afraid of?" asks about fears, "my debt" is the PC's own: neither probes this secret unless
                        # the words name it; the answer comes from psychology and willingness, or from memory
        if c.get("about") == npc["id"]:
            matched.append({"kind": "secret", "id": c["id"], "label": "a private matter"})
        elif w.holds and w.holds(npc["id"], c["id"]):
            matched.append({"kind": "secret_other", "id": c["id"], "label": "someone else's private matter"})
    if (subj == "hiding" or hint) and not any(m["kind"] == "secret" for m in matched):   # "are you hiding something?" probes the NPC's own
        own = next((c for c in w.claims if c["sensitivity"] == "secret" and c.get("about") == npc["id"] and c.get("kind") != "mystery_truth"), None)
        if own:                                                  # secret but names nothing in it: a probe, never a reveal (RV5-04)
            out.append({"kind": "secret", "id": own["id"], "label": "a private matter", "probe": True})
    if subj and not any(t["kind"] in ("secret",) for t in out) and not out and not matched:
        out.append({"kind": "subject", "id": f"subj:{subj}", "label": _SUBJECT_LABEL[subj]})
    if not out and not matched and (SELF_RE.search(low) or self_named):
        out.append({"kind": "self", "id": npc["id"], "label": "themself"})
    out += matched
    if not out and history:                                      # follow-ups: "and the bread?", "is he honest?"
        ref = _follow_up(w, low, history, npc["id"])
        if ref:
            out.append(ref)
    return out


# ---------- the speaker ----------

def voice_card(npc: dict, w, rng: random.Random, act: str) -> tuple[str, dict | None]:
    """The structured voice profile (register, trade words, stance toward people, one example line), plus a few
    occasional touches. Tics and gestures are mentioned on a minority of plans so they never harden into a gimmick."""
    from . import personality as PER
    fp = npc.get("voice", {}).get("fingerprint", {})
    vr = SR["voice"]
    parts = [VO.render(VO.profile(npc, w, VO.familiar_stage(w, npc["id"])))]
    if rng.random() < vr["signature_chance"]:
        parts.append(f"signature habit (use sparingly): {PER.signature(npc, w.seed)}")
    from .adaptation import AD
    learned = [AD["habits"][h]["says"].replace("the PC", "you") for h, v in sorted(npc.get("habits", {}).items()) if v and h in AD["habits"]]
    if learned:
        parts.append("lately: " + "; ".join(learned[:2]))
    if fp.get("tic") and fp["tic"] not in SR["retired_tics"] and rng.random() < vr["tic_chance"]:
        parts.append(f"habit (this once, lightly): {fp['tic']}")
    slant = npc.get("psychology", {}).get("slant")
    if slant and slant != "neutral":
        parts.append(f"outlook: {slant}")
    from .peoples import voice_line                      # their people, mastery and regard by people (phase 47); "" for most
    parts += [x for x in [voice_line(w.state, npc["id"], w.pc, getattr(w, "difficulty", None))] if x]
    term = None
    home = _settlement(w.region, npc.get("home_loc", ""))
    here = _settlement(w.region, npc.get("loc", ""))
    if w.sociolect and home and here and home["id"] == here["id"] and rng.random() < fp.get("sociolect_rate", 0.0):
        pool = [x for x in w.sociolect if x["kind"] == ("greeting" if act in ("greet", "farewell") else "slang")] or w.sociolect
        t = rng.choice(pool)
        term = {"term": t["term"], "meaning": t["meaning"]}
        parts.append(f"may use the local word '{t['term']}' ({t['meaning']})")
    return "; ".join(parts), term


def trust_toward(w, npc_id: str, pc: str) -> int:
    r = w.state["relationships"].get(f"{npc_id}|{pc}")
    return r["trust"] if r else 0


_MEMORY_STOP = {"remember", "remembered", "remembers", "said", "about", "know", "tell", "told", "when", "that", "this", "with",
                "what", "where", "have", "your", "does", "were", "there", "then", "from", "just", "ever", "think", "would",
                "could", "should", "said", "like", "also", "been", "they", "them", "will", "with", "yesterday", "earlier", "today",
                "right", "really", "still", "something", "anything", "thing", "things", "once", "recall", "mention", "mentioned",
                "before", "came", "come", "visit", "visited", "here", "time", "last"}   # "when I came here before" names no event: it is about the two of them
MA = SR["memory_answer"]
PAST_RE = re.compile(MA["past_question"], re.I)
PC_SAID_RE = re.compile(r"\b(?:did i (?:ever )?(?:tell|say|mention|confess|admit|reveal)|what (?:did )?i (?:said|say|told|tell|mentioned|confess|confessed|admit|admitted|reveal|revealed|own(?:ed)? up to)|what i (?:said|told)|have i (?:ever )?(?:told|mentioned)|i (?:said|told you))\b", re.I)


_MEMORY_STOP |= {"back", "ago", "last", "week", "weeks", "month", "months", "day", "days", "year", "years", "time", "times", "ever",
                 "any", "some", "all", "anyone", "anybody", "someone", "odd", "while", "long", "much", "many", "way", "out", "off", "too",
                 "very", "just", "now", "well", "yes", "who", "why", "how", "one", "what's", "it's", "i'm", "you're", "isn't", "wasn't",
                 "didn't", "don't", "remember", "recall", "forget", "forgot", "forgotten", "us", "our", "we", "him", "her", "his", "hers"}
_MEMORY_STOP |= set(MA["generic"])


def _stems(text: str) -> set[str]:
    """Content stems of a line: words of three letters or more ("the ale" has a premise), stopwords dropped."""
    return {stem(x) for x in re.findall(r"[a-z']{3,}", text.lower()) if x.strip("'") not in _MEMORY_STOP and x not in P.STOP}


# ---------- memory answers: the premise against remembered events (PIPE-01, RV6-02, RF1b) ----------
#
# A question about the past states a premise: something happened (a kind of event), between people (who did it to
# whom), somewhere and at some hour, about something (its content). The answer is a remembered event that meets every
# part the question states, read from the event's own record: its kind and act give its classes (rules/speech.json
# memory_answer.classes: an exchange, a gift, a sale, a debt, a quarrel, a meeting...), its payload pair gives the roles
# (giver, lender, buyer, speaker), its location and time the place and hour. A part the question does not state is not
# tested, so a vague question ("remember that night at the inn?") is answered by the one shared moment it fits, and
# asks which when several fit equally. A false premise (a kind, a role, a thing or a place that never was) finds nothing.

_CUES = [({stem(x) for x in c["words"]}, c) for c in MA["cues"]]
_CUE_WORDS = {s for ws, _ in _CUES for s in ws}
def _afraid_of_pc(w, npc_id: str) -> bool:
    """The NPC fears the PC now, from what they themself perceived (affect episodes are written only for perceivers)."""
    felt = sum(f[1] for f in AFF.felt(w.state, npc_id, w.now, w.pc) if f[0] in ("fear", "unease") and f[2] == w.pc)
    return felt >= AFF.AF["nudge_at"]                    # the design's one bar for a feeling that changes behaviour (fear and unease
                                                         # toward the PC together: a killing or a beating seen, not one shove)


FEELING_RE = re.compile(r"(?i)\b(?:i\s+(?:really\s+)?miss\s+(?:my|home|everyone|them)|i(?:\s+(?:feel|am)|['’]m)\s+(?:so\s+|really\s+|very\s+)?"
                        r"(?:lonely|alone|sad|lost|scared|homesick|miserable|hopeless)|i\s+(?:just\s+)?want\s+to\s+go\s+home|i\s+cry)\b")
QUESTION_MARK_RE = re.compile(r"\?\s*$")
WHERE_TO_DO_RE = re.compile(r"\b(?:where|somewhere|anywhere|someplace)\b.{0,30}\b(?:bake|cook|brew|make|work|craft|forge|"
                            r"sew|weave|practi[cs]e|train|learn|set up|open)\b", re.I)   # a place to do a thing, never a price
_GENERIC_CONTENT = {"people", "person", "folk", "folks", "everyone", "everybody", "anyone", "anybody", "someone", "somebody",
                    "thing", "things", "here", "there", "town", "place", "today", "usually", "like", "likes", "kind", "sort"}
_PHRASAL = {k: v for k, v in MA.get("phrasal", {}).items() if not k.startswith("_")}
_PHRASAL_RE = re.compile(r"\b(" + "|".join(re.escape(k) for k in sorted(_PHRASAL, key=len, reverse=True)) + r")\b", re.I)


_DAYS = MA.get("days_ago", {})
_DAY_PHRASES = {k: v for k, v in _DAYS.get("phrases", {}).items()}
_DAY_RE = re.compile(r"\b(" + "|".join(re.escape(k) for k in sorted(_DAY_PHRASES, key=len, reverse=True)) + r")\b", re.I) if _DAY_PHRASES else None
_UNIT_RE = re.compile(r"\b(a|an|one|a few|a couple of|few|some|several|\d+|" + "|".join(SR["conformity"]["number_words"]) + r")\s+("
                      + "|".join(_DAYS.get("units", {})) + r")s?(?:\s+or\s+so)?\s+(?:ago|back|since)\b", re.I) if _DAYS.get("units") else None


def days_ago(text: str) -> tuple[tuple | None, str]:
    """W1-RC2: how many days back a line places what it asks about ("yesterday" (1, 1), "three days ago" (3, 3),
    "last month" (20, 45)), from the typed lexicon in rules/speech.json memory_answer.days_ago, and the line with that
    phrase taken out (it says when, not what). (None, text) when it names no such time."""
    if not _DAYS:
        return None, text
    m = _UNIT_RE.search(text) if _UNIT_RE else None
    if m:
        q, unit = m.group(1).lower(), _DAYS["units"][m.group(2).lower()]
        n = int(q) if q.isdigit() else _DAYS["quantities"].get(q, SR["conformity"]["number_words"].get(q, 1))
        if isinstance(n, list):
            lo, hi = n[0] * unit, n[1] * unit
        else:
            lo, hi = n * unit, n * unit
        slack = unit // 2
        return (max(0, lo - slack), hi + slack), text[:m.start()] + " " + text[m.end():]
    m = _DAY_RE.search(text) if _DAY_RE else None
    if m:
        lo, hi = _DAY_PHRASES[m.group(1).lower()]
        return (lo, hi), text[:m.start()] + " " + text[m.end():]
    return None, text


def phrasal(text: str) -> str:
    """A multi-word deed verb read as the one cue word it means ("laid into" -> "attacked"), W1-RC2."""
    return _PHRASAL_RE.sub(lambda m: _PHRASAL[m.group(1).lower()], text) if _PHRASAL else text
_REPAY = next(c for _, c in _CUES if c.get("class") == "repaid")
_FRAME_RE = re.compile(r"\b(?:(?:do|did|don't|can|can't|could|would|will|won't)\s+)?(?:you|ye)\s+(?:still\s+|even\s+|ever\s+)?"
                       r"(?:remember|recall|recollect|forget|forgotten)\b|\b(?:remember|remembering|recall|recollect)\b", re.I)
_SUBJECT = {"i": "pc", "we": "both", "you": "npc", "he": "other", "she": "other", "they": "other"}
_POSSESSIVE = {"my", "our", "your", "his", "her", "their", "the", "a", "an", "any", "some", "that", "this", "those", "these", "no"}
_COPULA = {"was", "were", "is", "am", "are", "be", "been", "being", "i'm", "you're", "we're", "they're"}
_PC_WORDS = {"i", "me", "my", "mine", "myself"}
_NPC_WORDS = {"you", "your", "yours", "yourself"}
_BOTH_WORDS = {"we", "us", "our", "ours", "together"}
_QUESTION_ACTS = ("question", "ask_memory", "ask_where", "ask_price", "ask_name")
_PART_WORDS = MA["parts"]                                # a word for a part of the day -> the parts it covers
_FIRST = {"first", "earliest"}
AMBIGUOUS = object()                                     # several remembered moments fit a vague question equally
COIN_METALS = ("copper", "silver", "gold")
_AUX = {"did", "do", "had", "have", "was", "were", "never", "ever", "once", "just", "still", "also", "really", "first"}


@dataclass
class Premise:
    content: set                                         # what it is about: content stems, general words expanded
    groups: dict                                         # subject -> the verb frames said of it ("you lent", "I paid")
    nouns: list                                          # frames named without a doer ("the loan", "the money")
    pc: bool                                             # the premise involves the PC (I, me, my)
    npc: bool                                            # and the listener (you, your), beyond "do you remember"
    both: bool = False                                   # something the two shared (we, us, our)
    goods: set = field(default_factory=set)              # item types named ("the loaf" -> bread)
    places: set = field(default_factory=set)             # place ids named ("at the inn")
    parts: set = field(default_factory=set)              # parts of the day named ("that night")
    first: bool = False                                  # the earliest such moment ("when we first met")
    amounts: set = field(default_factory=set)            # sums named ("five copper")
    metals: set = field(default_factory=set)             # coin named (copper, silver, gold)
    topic: set = field(default_factory=set)              # what an act was about ("lied to me about X"): optional once the act holds
    people: dict = field(default_factory=dict)           # third parties the question names, resolved to entity ids (R7-F1):
                                                         # placeholder -> the ids it can be (a name is one person, "the smith" any smith)
    period: bool = False                                 # it names a stretch of the past ("the old days"), not a moment
    open: bool = False                                   # a wh-question about what the listener saw or did ("what did you see?")
    days: tuple | None = None                            # how many days ago it can have been ("yesterday": (1, 1)), W1-RC2


_GET = {"get", "got", "gotten", "getting"}
_PASSIVE_ROLE = {"actor": "target", "speaker": "listener", "giver": "receiver", "lender": "borrower", "seller": "buyer", "buyer": "seller"}
_TIME_NOUNS = {"day", "days", "week", "weeks", "month", "months", "year", "years", "time", "times"}   # (in _MEMORY_STOP already)
_OPEN_RE = re.compile(r"^\W*(?:what|who|whom)\b(?:\s+\w+)?\s+(?:did|have|had)\s+(?:you|ye)\b")   # wh-word, past auxiliary, "you"
_PREP = {"to", "at", "with", "for", "from", "on", "against", "about", "by", "of"}


def _grammar_words() -> set[str]:
    """The words the question grammar reads as verbs or frames (perceiving, thinking, telling, wh-words, auxiliaries,
    copulas, the deed cue words): a person whose name is one of them is named only when it is written as a name."""
    F = _fr()
    out = set(F["wh"]) | set(F["perceive"]["see"]) | set(F["perceive"]["hear"]) | set(F["think"]) | set(F["tell"]) | set(F["happen"]) \
        | set(F["do"]) | _AUX | _COPULA | _PAST_AUX | _FUTURE
    return out | {x for _, c in _CUES for x in c["words"]}


def mentions(w, low: str, npc_id: str | None, said: str | None = None) -> list[tuple[str, set]]:
    """People other than the PC and the listener that a line names, as (words, entity ids), longest first: a person by
    their name or short name, or by a role after "the" ("the smith": whoever is a smith). Resolved against the world's
    own records, never a word list (R7-F1). With the line as written (`said`), a one-word name that is also a word of
    the question's grammar ("See", "Will") names the person only where it is written with a capital (W1-RC2: "did you
    see me hit Yirsor?" named a guild clerk called See)."""
    if w is None:
        return []
    names: dict[str, set] = {}
    grammar = _grammar_words() if said is not None else set()
    for k, e in w.state["entities"].items():
        if e.get("type") != "npc" or k in (npc_id, getattr(w, "pc", None)):
            continue
        for n in {e.get("name") or "", e.get("short") or ""}:
            n = n.lower().strip()
            if n in grammar and not (n[:1].upper() + n[1:] in said and _rx(rf"\b{re.escape(n[:1].upper() + n[1:])}\b").search(said)):
                continue
            if len(n) > 2 and n not in P.STOP and n not in _MEMORY_STOP:
                names.setdefault(n, set()).add(k)
        if e.get("role") and len(e["role"]) > 2:
            names.setdefault("the " + e["role"].lower(), set()).add(k)
    out, rest = [], low
    for n in sorted(names, key=len, reverse=True):
        if n in rest and (rx := _rx(_name_rx(n))).search(rest):
            out.append((n, names[n]))
            rest = rx.sub(" ", rest)
    return out


def _listener_is_party(toks: list[str], i: int) -> bool:
    """Is the "you" at toks[i] someone the event happened to or with, or only the one asked ("did you see Mel hit the
    smith?": the subject of a verb that is not an event of the question)? "Your", "yourself", "you" as an object (after
    an event verb or a preposition, or last) and "you" doing an event verb ("you lent me") make the listener a party
    (R7-F1: a witness is asked about others; before this every "you" demanded the listener in the event)."""
    if toks[i] not in ("you", "ye"):
        return True
    nxt = toks[i + 1] if i + 1 < len(toks) else ""
    if not nxt or nxt in _PREP or nxt in ("and", "i", "me", "both", "all", "two"):
        return True
    if i and (toks[i - 1] in _PREP or _cue_of(toks[i - 1])):
        return True                                       # "gave you", "to you": an object
    return _cue_of(nxt) is not None                       # "you lent": the event's own verb


def _cue_of(tok: str):
    forms = {tok, stem(tok), re.sub(r"(?:ing|ed)$", "", tok)}
    return next((c for ws, c in _CUES if forms & ws or forms & set(c["words"])), None)


def _named_places(w, low: str) -> tuple[set, set]:
    """(place ids, words used) a question names: a place by name, by its last word, or by its kind ("the inn")."""
    ids, used = set(), set()
    if w is None:
        return ids, used
    for k, e in w.state["entities"].items():
        if e.get("type") != "loc":
            continue
        for n in {e["name"].lower(), (e["name"].split()[-1].lower() if len(e["name"].split()) > 1 else ""), (e.get("kind") or "").lower()}:
            if len(n) > 2 and n in low and _rx(rf"\b{re.escape(n)}s?\b").search(low):
                ids.add(k)
                used |= set(n.split())
    return ids, used


_TAG_AUX = {"did", "didn't", "do", "don't", "does", "doesn't", "was", "wasn't", "were", "weren't", "is", "isn't", "are", "aren't",
            "have", "haven't", "has", "hasn't", "had", "hadn't", "will", "won't", "would", "wouldn't", "can", "can't", "could", "couldn't"}
_TAG_PRONOUNS = {"you", "ye", "i", "he", "she", "they", "it", "we", "there"}


def _tag_clause(toks: list[str]) -> bool:
    """"..., didn't you?", "..., wasn't it?": a tag that turns a statement into a question names no one (W1-RC2)."""
    return len(toks) == 2 and toks[0] in _TAG_AUX and toks[1] in _TAG_PRONOUNS


_WH_OR_HOW = {"who", "whom", "what", "which", "where", "when", "why", "how", "much", "many"}
_OBJECT_SUBJECT = {"me": "pc", "us": "both", "him": "other", "her": "other", "them": "other"}


def _perceive_words() -> set[str]:
    F = _fr()
    return set(F["perceive"]["see"]) | set(F["perceive"]["hear"])


def _complement_subject(toks: list[str], i: int) -> str | None:
    """W1-RC2: the doer of a deed verb that is the complement of a verb of perceiving ("did you see ME give Ola coin?",
    "I heard HIM threaten her"): the object of the perceiving verb, not the one who perceived. English grammar (a bare
    infinitive or participle after an object), read from the typed perceive verbs in rules/recall.json."""
    if i < 2 or toks[i - 1] not in _OBJECT_SUBJECT:
        return None
    return _OBJECT_SUBJECT[toks[i - 1]] if toks[i - 2] in _perceive_words() else None


def _passive_aux(toks: list[str], i: int) -> bool:
    """A copula or "get" within three words before the participle at toks[i] is its auxiliary ("was Mel hurt?", "did the
    cooper get hit?"), unless another verb stands between them: in "I was told Mel attacked Ola" the copula belongs to
    "told", and Mel is the doer (W1-RC2)."""
    for k in range(i - 1, max(-1, i - 4), -1):
        t = toks[k]
        if t in _COPULA or t in _GET:
            return True
        if _cue_of(t) is not None or t in _perceive_words():
            return False
    return False


def _subject_before(toks: list[str], i: int, subjects: dict) -> str | None:
    """The subject of the deed verb at toks[i]: the nearest subject before it in its clause. A wh-word on the way is the
    subject itself ("do you know WHO hurt Ola?": the doer is what is asked, not the listener), and so is a verb of
    perceiving ("did you see a man hit Ola?": the one who saw is not the doer) (W1-RC2: before, the frame's "you" was
    taken as the doer of every such verb, so a witness was asked whether they did it themselves)."""
    stop = set(_fr()["wh"]) | _perceive_words()
    for t in reversed(toks[max(0, i - 4):i]):
        if t in subjects:
            return subjects[t]
        if t in stop:
            return None
    return None


def premise(said: str, w=None, npc_id: str | None = None) -> Premise:
    """The premise of a question about the past. A cue word that is a verb takes the nearest subject before it in its
    clause ("you lent me" -> the lender is the listener; "we argued" -> the two of them); one after a determiner is a
    noun ("the loan"), and one after a copula is a state ("when I was broke"), as is the word after it. Places, parts of
    the day and goods are read out as their own parts; names of the two speakers are only address. The memory frame
    itself ("do you remember") says nothing."""
    said = phrasal(said)                                  # "laid into" is "attacked" (W1-RC2)
    days, said = days_ago(said)                           # "two days ago": when, not what (not a sum of two) (W1-RC2)
    ger = re.search(r"(?:\b(?:you|ye)\s+(?:still\s+|even\s+|ever\s+)?|^\W*)(?:remember|recall|recollect)\s+(?:(me|us|him|her|them)\s+)?(\w+ing)\b", said.lower())
    gerund = (ger.group(2), {"me": "pc", "us": "both"}.get(ger.group(1), "other" if ger.group(1) else "npc")) if ger else (None, None)
    opened = bool(_OPEN_RE.match(said.lower()))
    low = _FRAME_RE.sub(" ", said.lower())
    places, place_words = _named_places(w, low)
    if w is not None:                                     # a place's own name ("Arn's Forge") names a place, not a person in it
        for k in sorted(places, key=lambda k: -len(w.state["entities"][k]["name"])):
            low = re.sub(rf"\b{re.escape(w.state['entities'][k]['name'].lower())}\b", " zqplace ", low)
    people: dict[str, set] = {}                           # third parties by id: their words become a placeholder that can be a
    subjects = dict(_SUBJECT)                             # verb's subject as "he" can, and is never content (R7-F1)
    for i, (words, ids) in enumerate(mentions(w, low, npc_id, said)):
        ph = "zqpers" + "abcdefghij"[i % 10] * (1 + i // 10)
        low = re.sub(rf"\b{re.escape(words)}(?:'s)?\b", f" {ph} ", low)
        people[ph], subjects[ph] = ids, f"ent:{ph}"
    groups: dict[str, list] = {}
    nouns: list = []
    pc = npc = both = period = False
    state: set[str] = set()
    cue_toks: set[str] = set()
    for clause in re.split(r"[,;:.!?]|\b(?:and|but|when|while|because|after|before)\b", low):
        toks = re.findall(r"[a-z']+", clause)
        if _tag_clause(toks):
            continue
        pc |= bool(set(toks) & _PC_WORDS)
        npc |= any(_listener_is_party(toks, i) for i, t in enumerate(toks) if t in _NPC_WORDS)
        both |= bool(set(toks) & _BOTH_WORDS) or "you and i" in clause or "me and you" in clause
        for i, tok in enumerate(toks):
            prev = toks[i - 1] if i else ""
            if tok in _TIME_NOUNS and i:                  # "the good old days", "those hard years": the words before a time
                j = i - 1                                 # word say when, not what: a stretch of the past (R7-F1, S04)
                while j >= 0 and toks[j] not in _POSSESSIVE | set(subjects) | _PC_WORDS | _NPC_WORDS | _BOTH_WORDS | _PREP \
                        and _cue_of(toks[j]) is None:
                    state.add(toks[j])
                    period = True
                    j -= 1
            if tok in _COPULA or prev in subjects or (prev in _AUX and i > 1 and toks[i - 2] in subjects):
                state.add(tok)                            # "you made me", "I said", "for being": the predicate, not the content
            forms = {tok, stem(tok), re.sub(r"(?:ing|ed)$", "", tok)}   # "buying" -> buy (stem keeps short roots whole)
            cue = next((c for ws, c in _CUES if forms & ws or forms & set(c["words"])), None)
            # W1-RC: "was Mel hurt?", "did the cooper get hit?": a participle after a copula or "get" in its clause is
            # passive, and its subject is the one it was done to (the cue's `passive` participles, rules/speech.json)
            passive = bool(cue and cue.get("role") and tok in cue.get("passive", ()) and _passive_aux(toks, i))
            if passive:
                role = _PASSIVE_ROLE.get(cue["role"])
                cue = dict(cue, role=role) if role else {k: v for k, v in cue.items() if k != "role"}
            progressive = bool(cue and cue.get("role") and tok.endswith("ing"))   # "has he been threatening you?": an act (W1-RC)
            asked = i >= 2 and (toks[i - 2] in _WH_OR_HOW)   # "how much is candles", "what is the price": what is asked, not
            if prev in _COPULA and not asked and not (cue and (cue.get("adjective") or passive or progressive)):   # a state (W1-RC2)
                state.add(tok)                            # "when I was broke", "you were kind": a state, not an event
                continue                                  # ("I was rude to you" is conduct: an adjective cue keeps its subject)
            if cue is None:
                continue
            cue_toks.add(tok)                             # the event word itself is the frame, not content
            if cue.get("role") == "payer" and "back" in toks[i + 1:i + 4]:
                cue = _REPAY                              # "paid you back" is a repayment: the payer is the borrower
            subject = None
            nxt = toks[i + 1] if i + 1 < len(toks) else ""
            if cue.get("role") and (obj := _complement_subject(toks, i)):
                subject = obj                             # "did you see me give Ola coin?": the PC gave (W1-RC2)
            elif prev not in _POSSESSIVE and cue.get("role"):
                subject = _subject_before(toks, i, subjects)
                if subject is None and tok == gerund[0]:
                    subject = gerund[1]
            elif cue.get("role") and nxt in subjects:     # "the promise I made you": a noun's relative clause names its doer
                subject = subjects[nxt]
            if i and prev not in _POSSESSIVE | set(subjects) | _COPULA | _PC_WORDS | _NPC_WORDS | _BOTH_WORDS \
                    and not any(stem(prev) in ws for ws, _ in _CUES):
                state.add(prev)                           # "our little argument", "you kindly lent": it qualifies the event
            (groups.setdefault(subject, []) if subject else nouns).append(cue)
    from .intent import GOODS_WORDS
    words = set(re.findall(r"[a-z']+", low))
    goods = {GOODS_WORDS[x] for x in words if x in GOODS_WORDS}
    parts = {x for w_ in words if w_ in _PART_WORDS for x in _PART_WORDS[w_]}
    names = set()
    if w is not None:                                     # "do you remember me, Ril?": the listener's name is address
        for eid in (npc_id, getattr(w, "pc", None)):
            e = w.state["entities"].get(eid or "", {})
            names |= {x.lower() for x in (e.get("name", "") + " " + (e.get("short") or "")).split()}
    goods_words = {x for x in words if x in GOODS_WORDS}  # goods are tested as goods (what changed hands), not as words
    nums = SR["conformity"]["number_words"]
    amounts = {int(x) if x.isdigit() else nums[x] for x in re.findall(r"[a-z0-9']+", low) if x.isdigit() or (x in nums and x != "one")}
    metals = words & set(COIN_METALS)                     # sums and coin are tested as sums and coin ("ten silver")
    skip = {stem(x) for x in state | place_words | set(_PART_WORDS) | names | _FIRST | goods_words | set(nums) | cue_toks | set(people) | {"zqplace"}}
    content = {s for s in _stems(low) if s not in skip}
    for x in list(content):
        content |= {stem(y) for y in MA["expand"].get(x, ())}
    topic = {stem(x) for m in re.finditer(r"\b(?:about|over)\s+((?:\w+\s*){1,4})", low) for x in m.group(1).split()} - set(people)
    return Premise(content, groups, nouns, pc, npc, both, goods, places, parts, bool(words & _FIRST), amounts, metals, topic,
                   people, period, opened and not pc and not both, days)


ASKED_PAST_RE = re.compile(r"(?:why\s+|when\s+)?(?:did|have|had)\s+you\b", re.I)


ASKED_OTHERS_RE = re.compile(r"^\W*(?:why\s+|when\s+)?(?:did|have|had)(?:n't)?\b", re.I)


def asks_past_of(p: Premise, said: str) -> bool:
    """A past question about people the line names ("did Mel strike Tilda?", "had the carter paid the cooper?"): a past
    auxiliary opens it and the premise states an event of theirs (R7-F1: before, only "did you ..." asked the past)."""
    return bool(p.people) and bool(p.groups or p.nouns) and bool(ASKED_OTHERS_RE.match(said.strip()))


def asserts_event(said: str, p: Premise | None = None) -> bool:
    """The question states that a kind of event happened between the PC and the listener ("did you lend me money?",
    "have you ever struck me?"), or among people it names ("did Mel strike Tilda?"): with no such memory, the honest
    answer is that it did not happen, as far as they know (RV6-02, R7-F1)."""
    p = p or premise(said)
    strong = [c for cs in p.groups.values() for c in cs if not c.get("weak")] + [c for c in p.nouns if not c.get("weak")]
    return bool(strong and ((ASKED_PAST_RE.match(said.strip()) and (p.pc or p.npc or p.both)) or asks_past_of(p, said)))


def _question_cues(said: str) -> tuple[set[str], set[str], set[str]]:
    """(content stems, event classes, -) of a question; kept for the recall-lines path (no packet)."""
    p = premise(said)
    cues = [c for cs in p.groups.values() for c in cs] + p.nouns
    return p.content, {c.get("class", "") for c in cues}, set()


def _relevant_memory(lines: list[str], said: str) -> list[str]:
    """Only lines that share a content word (stemmed: "brother's", "fevers") with the player's words count as a
    memory of it; the NPC's own earlier 'remembers' replies never do. A false premise therefore finds nothing."""
    want = _question_cues(said)[0]
    out = []
    for line in lines:
        body = line.split(": ", 1)[1] if ": " in line else line
        if "remembers:" in body.lower():
            continue
        if not want or want & _stems(body):               # "do you remember me?" has no premise to test
            out.append(line)
    return out


_PROMISES = ("promise", "fulfil", "break_promise")


def event_classes(e) -> set[str]:
    """The kinds of shared moment this remembered event is, from its own record (kind, act, payload tag): a transfer is an
    exchange and, by what it was for, a gift, a sale, a loan or a repayment; an utterance is talk and, by its act, a
    quarrel, an apology, thanks, a meeting; a promise is kept or broken. The cue words of each class live in
    rules/speech.json (memory_answer.cues)."""
    out = set()
    if getattr(e, "classes", None) is not None:            # stated by the record itself (an attempt, a claim's deed): read, not
        return set(e.classes) | ({"coin"} if e.coin else set()) | set(MA["kinds"].get(e.kind, ()))   # inferred (MEM7-09)
    if e.kind == "transfer":
        out |= {"handover"}
        out |= {"gift", "aid"} if e.tag in ("", "gift") else set()
        out |= {"sale"} if e.tag in ("sale", "pay") else set()
        out |= {"debt", "aid"} if e.tag == "loan" else {"debt", "repaid"} if e.tag == "debt" else set()
    elif e.kind in _PROMISES:
        out |= {"promise", {"fulfil": "kept", "break_promise": "broke"}.get(e.kind, "promise")}
        out |= ({"debt", "aid"} | ({"repaid"} if e.kind == "fulfil" else set())) if e.tag == "debt" else set()
    elif e.kind in ("utterance", "tell"):
        out.add("said")
        out |= set(MA["acts"].get(e.act, ())) if e.kind == "utterance" else set()
    out |= set(MA["kinds"].get(e.kind, ()))
    if e.coin:
        out.add("coin")
    return out


def _roles(e) -> dict:
    """Who did what in the event: the giver, the lender, the borrower, the buyer, the speaker... from its payload pair."""
    a, b = (tuple(e.who) + (None, None))[:2]
    r = {"actor": a, "target": b, "speaker": a, "listener": b, "giver": a, "receiver": b, "promiser": a, "payer": a, "helper": a}
    if e.tag == "debt":                                   # a promise to repay, its keeping or breaking, or a repayment:
        r.update(borrower=a, lender=b, helper=b)          # the holder or payer is the borrower
    elif e.tag == "sale":                                 # goods handed over in a sale: the giver sold, the receiver bought
        r.update(seller=a, buyer=b, payer=b)
    elif e.tag == "pay":                                  # a payment for something: the payer bought
        r.update(buyer=a, seller=b)
    elif e.kind == "transfer":
        r.update(lender=a, borrower=b)
    if getattr(e, "roles", None):                         # who did what, as the record names it by id (a claim's ids)
        r = {k: v for k, v in r.items() if k in ("actor", "target")} | dict(e.roles)
    return r


def _fills(w, npc_id: str, who, subject: str, people: dict | None = None) -> bool:
    if subject == "both":                                 # "we argued": either of the two, the other being in it too
        return who in (npc_id, w.pc)
    if subject.startswith("ent:"):                        # a person the question names, by id ("Mel hit the smith": Mel hit)
        return who in (people or {}).get(subject[4:], ())
    return who == {"npc": npc_id, "pc": w.pc}[subject] if subject in ("npc", "pc") else who not in (None, npc_id, w.pc)


def _cls_in(c: dict, classes) -> bool:
    """A cue holds of a moment of its class, or of one of the classes it may also be (a fight: a blow or a quarrel)."""
    return c["class"] in classes or any(x in classes for x in c.get("also", ()))


def _content_hits(p: Premise, e) -> int:
    return len(p.content & (_stems(e.text) | {stem(x) for x in e.itype.split()}))


def _meets(w, npc_id: str, p: Premise, e) -> int:
    """0 when the event fails the premise, else how many of its frames it meets. Every part the question states must
    hold: the people it names are in the event (as parties, or as what a carried claim is about); the place and the part
    of the day it names are where and when it happened; every subject's verbs hold of the event with that subject in the
    role ("you lent me": the listener lent); every noun frame holds (unless the question is about something said, when
    the nouns are only its topic); goods named are what changed hands; and the content it states is in the memory."""
    about = {c.get("about") for c in (w.state.get("claims", {}).get(x, {}) for x in e.claims)}
    parties = set(e.parties) | set(e.who) | about
    if (p.pc and w.pc not in parties) or (p.npc and npc_id not in parties) or (p.both and not {w.pc, npc_id} <= parties):
        return 0
    if any(not (ids & parties) for ids in p.people.values()):   # every person the question names took part (R7-F1)
        return 0
    if p.places and e.loc not in p.places:
        return 0
    if p.parts:
        from . import calendar as cal
        if cal.date(e.t)["part"] not in p.parts:
            return 0
    if p.days:                                            # "yesterday", "two days ago", "last month" (W1-RC2)
        from . import calendar as cal
        ago = cal.day(w.now) - cal.day(e.t)
        if not p.days[0] <= ago <= p.days[1]:
            return 0
    if p.goods and not (p.goods & set(e.itype.split()) or any(g.replace("_", " ") in e.text.lower() for g in p.goods)):
        return 0
    told = getattr(e, "hearsay", False)                   # a report carries no more than its words: a sum or a coin the
    if (e.coin or told) and p.metals and not p.metals & (set(e.itype.split()) | set(re.findall(r"[a-z]+", e.text.lower()))):
        return 0                                          # question states must be in them ("ten silver" is not three copper)
    sums = _amounts(e.text) - {-1}
    if p.amounts and (sums or told) and not p.amounts & sums:
        return 0
    classes, roles = event_classes(e), _roles(e)
    if e.tag == "pay" and p.goods & set(e.itype.split()):   # "the meal you served me": the goods came from the seller
        roles["giver"] = roles["seller"]
    n, weak = 0, True
    for subject, cues in p.groups.items():
        cues = [c for c in cues if not c.get("weak")] or cues   # "I said sorry": the apology, not anything the PC said
        ok = [c for c in cues if _cls_in(c, classes) and (not c.get("role") or _fills(w, npc_id, roles.get(c["role"]), subject, p.people))]
        if not ok or len(ok) < len(cues):                 # "the gift I gave you": a gift AND a hand-over by the PC
            return 0
        n += len(ok)
        weak &= all(c.get("weak") for c in ok)
    if p.nouns and not (p.groups and weak):              # "did you tell anyone about my debt?": the debt is the topic
        if any(not _cls_in(c, classes) for c in p.nouns):
            return 0
        n += len(p.nouns)
        if not p.groups:
            weak = all(c.get("weak") for c in p.nouns)
    hit = _content_hits(p, e)
    need = p.content - _CUE_WORDS - (p.topic if n and not weak else set())   # "lied to me about X": the lie is the event
    if need and not hit:                                  # what it is about must be in the memory ("my sister", "the horse")
        return 0
    return n + 1


def premise_of(q, w, npc_id: str) -> Premise:
    """The premise a structured MemoryQuery states (contracts.py): its classes, with the role each subject played in
    them ("pc": "giver"), or as noun frames when it names no role; where, when, what and how much. No words: nothing in
    it is matched against display text."""
    groups: dict[str, list] = {}
    nouns: list = []
    for subject, role in q.roles.items():
        for c in q.classes or ():
            groups.setdefault(subject, []).append({"class": c, "role": role})
    if not q.roles:
        nouns = [{"class": c} for c in q.classes]
    ids = set(q.entities.values())
    pc = "pc" in q.roles or w.pc in ids
    npc = "npc" in q.roles or npc_id in ids
    return Premise(set(), groups, nouns, pc, npc, "both" in q.roles, set(q.goods), {q.place_id} if q.place_id else set(),
                   {q.part} if q.part else set(), q.first, {q.amount} if q.amount is not None else set(), set(), set())


def _meets_query(w, npc_id: str, q, e) -> bool:
    """The parts of a structured query a premise cannot state: the exact event or claim, the people by id in the roles
    named (an entity id, never a display name, MEM7-13), the time bounds and the route."""
    if q.event_id is not None and e.seq != q.event_id and getattr(e, "src", None) != q.event_id:
        return False
    if q.claim_id and q.claim_id not in e.claims:
        return False
    if q.after is not None and e.t < q.after or q.before is not None and e.t > q.before:
        return False
    if q.route and (getattr(e, "route", "") or "participant") != q.route:
        return False
    if q.entities:
        roles = _roles(e)
        subj = {"pc": w.pc, "npc": npc_id}
        for role, eid in q.entities.items():
            if role in ("party", "parties"):
                if eid not in set(e.parties) | set(e.who):
                    return False
            elif role in subj:                            # {"npc": id}: that subject is the listener or the PC: their roles hold
                continue
            elif roles.get(role) != eid:
                return False
    if q.polarity == "hypothetical":
        return False                                      # "if I had lent you...": no memory is claimed or found
    return True


def memory_answer(w, npc_id: str, said: str, pk: list, strict: bool = False, exclude: set | None = None, query=None,
                  past: bool | None = None):
    """PIPE-01, RV6-02, RF1b: the event in the speaker's recall packet that meets the question's premise; None when none
    does (a false premise is not remembered); AMBIGUOUS when a vague question fits several moments equally. See
    `_meets`: every part the question states must match the event's record, and a part it does not state is not tested.
    With no premise at all ("do you remember me?") the most important moment shared with the PC answers, unless `strict`
    (a question that is not about memory must point at something). This conversation's own lines (`exclude`, seqs) and
    the PC's past questions are never the memory (RV6-03): they are already in the plan's `recent`. With `query` (a
    contracts.MemoryQuery) the premise is the query's, and its ids, times and route must hold too; the words are unused."""
    if query is not None:
        p = premise_of(query, w, npc_id)
    else:
        p = premise(said, w, npc_id)
    if query is None and strict and not (PAST_RE.search(said) if past is None else past):   # a present-tense question ("what would you give?") is about the past
        p.content = {s for s in p.content if s not in _CUE_WORDS and len(s) >= 5}   # only through a distinctive word of its own
        p.groups, p.nouns, p.places, p.parts, p.goods = {}, [], set(), set(), set()
    if query is None and PC_SAID_RE.search(said):         # "did I tell you about ...": the PC's own words
        p.groups.setdefault("pc", []).append({"class": "said", "role": "speaker", "weak": True})
    exclude = exclude or set()
    pool = [e for e in pk if e.kind != "history" and "remembers:" not in e.text.lower() and e.seq not in exclude
            and not (e.kind == "utterance" and e.who[:1] == (w.pc,) and e.act in _QUESTION_ACTS)
            and (query is None or _meets_query(w, npc_id, query, e))]
    vague = not (p.groups or p.nouns or p.content or p.goods or p.people) and (query is None or query.vague)
    if vague and not p.open:                              # "do you remember me?": what the PC did or said with them, never the
        pool = [e for e in pool if not (e.kind == "utterance" and e.who[:1] == (npc_id,))]   # speaker's own greeting played back
    if vague:
        if strict and not (p.period or p.open):           # a stretch of the past ("the old days") or "what did you see?" asks
            return None                                   # for a memory even unframed (R7-F1, S04 / S15)
        if p.open:                                        # what they saw, not what passed between the two of them: a weighty
            from .recall import RC as _RC                 # moment they witnessed, or their own account of one (not passing chatter)
            pool = [e for e in pool if getattr(e, "route", "") == "witnessed" and e.salience >= _RC["salient_min"]]
        else:
            p.both = True                                 # a memory question that names no event is about the two of them
    scored = []
    for e in pool:
        n = _meets(w, npc_id, p, e)
        if n:
            both = npc_id in e.parties and w.pc in e.parties   # what passed between the two of them first
            when = -e.seq if p.first else e.seq           # a vague question: the weightiest moment; a stated one: the latest
            direct = not getattr(e, "hearsay", False)     # what they lived through outranks what they were told (MEM7-01),
            sure = 1.0 if direct else getattr(e, "confidence", 1.0)   # and a surer telling outranks a weaker one
            if vague and p.open:                          # the weightiest thing they saw, by its class; their own word for it counts
                scored.append(((n, e.salience, direct, sure, when), e))
            elif vague:                                   # the weightiest moment; of equal weight, the one that made them what they
                scored.append(((n, direct, sure, both, _content_hits(p, e), e.salience, getattr(e, "bond", 0), when), e))   # are to the PC
            else:
                scored.append(((n, direct, sure, both, _content_hits(p, e), when, e.salience), e))
    if not scored:
        return None
    scored.sort(key=lambda x: x[0], reverse=True)
    if vague and (p.places or p.parts) and len(scored) > 1 and scored[0][0][:6] == scored[1][0][:6] and not p.first:
        return AMBIGUOUS                                  # "that night at the inn": more than one night fits
    return scored[0][1]


def _wrong_of(w, npc_id: str, e) -> bool:
    """The memory is of something the speaker did to the PC: passing on what was the PC's to keep (the same test as
    the portrait's, RV6-13), breaking their word, or the lie they told about it (PIPE-02)."""
    if e.kind == "tell" and e.who[:1] == (npc_id,) and e.who[1:] != (w.pc,):
        from . import portrait as POR
        return any(x["kind"] == "told" and x.get("claim") == e.claim for x in POR.wronged(w.state, npc_id, w.pc))
    if e.kind == "break_promise":
        return e.who == (npc_id, w.pc)
    return e.kind == "utterance" and e.act == "deny" and e.who[:1] == (npc_id,)


def _kept_back(w, npc: dict, e, coerced: bool = False) -> bool:
    """RV6-21: the remembered event carries or quotes a private matter the speaker may not pass to the PC: a claim
    that is not about the PC, that the PC does not hold, and that the secret gates (the same as for a direct question)
    would keep: loyalty to the person it is about, then earned trust (`can_confide`)."""
    from . import relationships as REL
    claims = w.state.get("claims", {})
    for cid in e.claims:
        c = claims.get(cid) or {}
        if c.get("sensitivity") not in ("secret", "private") or c.get("about") == w.pc or (w.holds and w.holds(w.pc, cid)):
            continue
        if c.get("about") == npc["id"]:
            if not WILL.can_confide(w, npc["id"], SR["trust_to_reveal_secret"], coerced, c)[0]:
                return True
        elif (c.get("about") and REL.loyalty(w.state, npc["id"], c["about"]) >= REL.RL["loyalty_protects_at"]) \
                or not WILL.can_confide(w, npc["id"], SR["trust_to_reveal_other"], coerced, c)[0]:
            return True
    return False


def _from_memory(w, npc: dict, e, coerced: bool = False) -> tuple[str, str, list[str], object]:
    """(act, say, denied, evidence) answering from one remembered event. A private matter the speaker would not tell
    the PC is kept back, as it would be if asked outright (RV6-21). A wrong the speaker did to the PC is owned to, or
    denied by someone who lies (honesty), and the lie is marked as one."""
    if _kept_back(w, npc, e, coerced):
        return "deflect", "remembers something of it, but it is not theirs to pass on", [], None
    if getattr(e, "hearsay", False) and e.route == "witnessed":   # their own account of what they saw (a witness's testimony, R7-F1)
        return "answer", f"tells what they saw: {e.text}" + ("" if e.confidence >= 0.8 else ", though they cannot swear to it"), [], e
    if getattr(e, "hearsay", False):                      # told, or talk in town: said as heard, with how they know it (MEM7-01)
        return "answer", f"has heard: {e.text}; {_heard_how(w, e)}", [], e
    if getattr(e, "fresh", False):                        # this conversation: what was just said or done, not an old memory (MEM7-06)
        return "answer", f"recalls it from just now: {e.text}", [], e
    if _wrong_of(w, npc["id"], e):
        from . import personality as PER
        from . import social as SOC
        if SOC.will_lie(npc, PER.traits(npc, w.seed)):
            return "deny", SR["wronged"]["deny"], ([e.claim] if e.claim else []), e
        return "answer", f"remembers: {e.text}; " + SR["wronged"]["admit"].format(what="it is true, and they do not pretend otherwise"), [], e
    return "answer", f"remembers: {e.text}", [], e


def _heard_how(w, e) -> str:
    """How a hearsay answer is known, in words: who told them, or that it is talk in town, and how sure they are."""
    if e.route == "told" and e.by == w.pc:
        how = "the PC told them"                          # never the PC's own name, which the speaker may not know (conv2 F10)
    elif e.route == "told" and e.by:
        how = f"{_known_name(w, e.by)} told them"
    elif e.route == "inferred":
        how = "they have put it together themselves"
    elif e.route == "witnessed":
        how = "they saw it themself"
    else:
        how = "it is talk about town"
    return how + ("" if e.confidence >= 0.8 or e.route == "witnessed" else ", though they cannot swear to it")


def answer_of(e, act: str) -> "MemoryAnswer | None":
    """The typed answer (contracts.MemoryAnswer) behind an act answered from evidence `e` (MEM7-14)."""
    from .contracts import MemoryAnswer
    if e is None:
        return MemoryAnswer("dont_know") if act == "dont_know" else None
    if act == "deflect":
        return MemoryAnswer("deflect", e.seq if e.seq >= 0 else None, e.claim or None, e.route, e.by, e.confidence)
    if getattr(e, "hearsay", False):
        return MemoryAnswer("heard", e.src, e.claim, e.route, e.by, e.confidence)
    return MemoryAnswer("recalls_now" if e.fresh else "remembers", e.seq, None, e.route or "participant", None, 1.0)


def query_classes(q) -> set[str]:
    """index.memory_class values a structured query's classes can be (rules/recall.json class_index), so the pool is
    retrieved by class, not by recency (MEM7-05)."""
    from .recall import RC as _RC
    out = set()
    for c in (q.classes if q is not None else ()):
        out |= set(_RC["class_index"].get(c, ()))
    return out


def knowledge_pool(w, npc_id: str, pk: list | None, query=None, about=()) -> list:
    """MEM7-01: everything the speaker can answer a question about the past from: the turn's packet, the moments they
    perceived with the PC (and with anyone the query or the question names: `about`, entity ids, R7-F1), retrieved by
    class and by weight, any event the query names by id, and what they have heard (beliefs and talk), each Evidence
    marked with its route. A world without the pool wired in keeps the RF1b pool."""
    pk = list(pk or [])
    fn = getattr(w, "knowledge_ev", None)
    about = list(dict.fromkeys((list((query.entities or {}).values()) if query is not None else []) + list(about or ())))
    if fn is not None:                                    # the pool's own evidence carries its route: it wins over the packet's
        seqs = (query.event_id,) if query is not None and query.event_id is not None else ()
        try:
            more = fn(npc_id, MA["shared"], query_classes(query), about, seqs)
        except TypeError:                                 # a world wired with the older hook (no seqs)
            more = fn(npc_id, MA["shared"], query_classes(query), about)
        have = {e.seq for e in more if not e.hearsay}
        direct = more + [e for e in pk if e.seq not in have]
        lived = {e.seq for e in direct if not getattr(e, "hearsay", False)}   # a claim about a moment they recall themselves
        return [e for e in direct if not (getattr(e, "hearsay", False) and e.src in lived)]   # is that moment, in less detail
    if getattr(w, "shared_ev", None):
        have = {e.seq for e in pk}
        return pk + [e for e in w.shared_ev(npc_id, MA["shared"]) if e.seq not in have]
    return pk


def answer_memory(w, npc: dict, said: str, pool: list, exclude: set, coerced: bool = False, query=None):
    """(act, say, denied, evidence, MemoryAnswer) for a question about the past (PIPE-01, MEM7-01/06/14). The answer is
    the evidence that meets the premise: something lived through ("remembers"), something heard ("has heard", with its
    route), or, failing both, something from this very conversation ("recalls it from just now"): excluding the talk's
    own lines stops them being told as an old memory, it must not hide them."""
    npc_id = npc["id"]
    ev_ = memory_answer(w, npc_id, said, pool, exclude=exclude, query=query)
    if ev_ is None and exclude:
        now_ = memory_answer(w, npc_id, said, [e for e in pool if e.seq in exclude], query=query)
        if now_ is not None and now_ is not AMBIGUOUS:
            ev_ = dataclasses_replace(now_, fresh=True)
    if ev_ is AMBIGUOUS:                                  # "that night at the inn?": more than one fits; a person asks which
        from .contracts import MemoryAnswer
        return "answer", "remembers the PC there more than once, and asks which time they mean", [], None, MemoryAnswer("ambiguous")
    if ev_ is None:
        return "dont_know", "does not remember anything like that", [], None, answer_of(None, "dont_know")
    act, say, denied, used = _from_memory(w, npc, ev_, coerced)
    if say.startswith("recalls it from just now: "):      # this talk's own words, told to the PC who spoke them: 'you said', never 'This stranger'
        say = _the_pc(w, npc_id, say)
    return act, say, denied, used, answer_of(ev_, "deflect" if used is None else act)


# ---------- free questions: what the speaker knows, asked in plain words (W1-RC) ----------
#
# A question in conversation is mapped to what it is about, by structure and by canon: the people it names (or the one a
# pronoun points back to), the place, the kind of deed (cue classes), an amount, goods, and what it asks for (who, what,
# where, how much; whether something happened, was seen, was heard, is talked of; who told them). It is answered from the
# speaker's own knowledge pool only: the moments they perceived (with anyone, not only with the PC), what they hold of
# what they were told, and the talk that reached their town, each with its route. Of two versions of one fact the later
# learned is current (recall.rivals); a witness's own account of a contested moment is their version of it; where someone
# is comes from where the speaker last saw them go, never from canon. Nothing the speaker does not hold can be told.

def _fr() -> dict:
    from .recall import RC as _RC
    return _RC["free"]


@dataclass
class Ask:
    p: Premise
    wh: str = ""                                         # who | what | where | when | which | why | how much | "" (yes or no)
    people: list = field(default_factory=list)          # ids: named, or the person a pronoun points back to
    happen: bool = False                                 # asks what took place ("what went on", "what did she do")
    see: bool = False                                    # asks what the speaker saw
    hear: bool = False                                   # or heard
    talk: bool = False                                   # asks what is said of someone or somewhere
    source: bool = False                                 # asks how the speaker knows it ("who told you?")
    where_of: str | None = None                          # asks where this person is
    tellers: set = field(default_factory=set)            # ids: asks what these people told the speaker (W1-RC2)


_PRONOUNS = {"you", "ye", "i", "he", "she", "they", "we", "it", "him", "her", "them", "me", "us"}
_PAST_AUX = {"did", "didn't", "was", "wasn't", "were", "weren't", "had", "hadn't", "has", "have", "been"}
_FUTURE = {"would", "will", "shall", "wouldn't", "won't", "i'll", "you'll"}


def ask_of(w, npc_id: str, said: str, tops: list[dict]) -> Ask:
    """What a question in plain words asks (W1-RC), read by grammar and resolved against canon (no topic word lists)."""
    F = _fr()
    said = phrasal(said)
    low = said.lower()
    toks = [t.split("'")[0] if t.split("'")[0] in F["wh"] else t for t in re.findall(r"[a-z']+", low)]   # "what's", "who's"
    # a talk noun ("any word about Mel?", "the news from the mill") is how it is known, not a deed it names ("my word")
    talk_rx = rf"\b(?:{'|'.join(map(re.escape, F['talk']))})\b(?=\s+(?:about|of|from|on|at|in)\b)"
    p = premise(re.sub(talk_rx, "talk", said, flags=re.I), w, npc_id)
    wh = ""
    for i, t in enumerate(toks):
        if t in F["wh"]:
            wh = "who" if t == "whom" else t
            break
        if t == "how" and i + 1 < len(toks) and toks[i + 1] in F["how"]:
            wh = "how much"
            break
    keep = set()                                         # a place named by a bare word of its name ("lamp oil" is not "the
    whole = {k for k in p.places if re.search(rf"\b{re.escape(w.state['entities'][k]['name'].lower())}\b", low)}
    rest_said, rest_low = said, low                      # W1-RC2: the words of a place named in full ("Soswen Market") name no
    for k in sorted(whole, key=lambda k: -len(w.state["entities"][k]["name"])):   # other place ("Kel Market", the town Soswen)
        rx = re.compile(rf"\b{re.escape(w.state['entities'][k]['name'])}\b", re.I)
        rest_said, rest_low = rx.sub(" ", rest_said), rx.sub(" ", rest_low)
    for k in p.places:                                   # Old Lamp"): only its whole name, "the <word>", or the word written as a name
        nm = w.state["entities"][k]["name"]
        tail, kind = nm.split()[-1], (w.state["entities"][k].get("kind") or "")
        if k in whole and not any(len(w.state["entities"][j]["name"]) > len(nm) and nm.lower() in w.state["entities"][j]["name"].lower() for j in whole):
            keep.add(k)
        elif any(re.search(rf"\b(?:the|at|in|from|to|near|by)\s+{re.escape(x.lower())}s?\b", rest_low) for x in (tail, kind) if x) \
                or _written_name(rest_said, tail):
            keep.add(k)
    p.places = keep
    people = [i for ids in p.people.values() for i in sorted(ids)]
    for t in tops:                                       # a person the line points back to ("what did she do?"): the topic
        if t["kind"] == "npc" and t["id"] != npc_id and t["id"] not in people and not t.get("kin_of"):
            people.append(t["id"])
            if not t.get("named") and not p.people:      # a pronoun's person must be in the moment, as a named one must
                p.people["zqref"] = {t["id"]}
    names = {x for ids in p.people.values() for i in ids for x in (w.state["entities"].get(i, {}).get("name", "") + " "
                                                                       + (w.state["entities"].get(i, {}).get("short") or "")).lower().split()}
    happen = any(t in F["happen"] for t in toks) or any(re.search(rf"\b{re.escape(x)}\b", low) for x in F["happen_phrasal"])
    for i, t in enumerate(toks):                         # "do" as the main verb, not an auxiliary ("what did she do?")
        nxt = toks[i + 1] if i + 1 < len(toks) else ""
        later_verb = any(_cue_of(x) is not None or x in F["perceive"]["see"] or x in F["perceive"]["hear"] or x in F["think"]
                         for x in toks[i + 2:i + 4])     # "what do people say?": "do" is the auxiliary of a later verb (W1-RC2)
        if t in F["do"] and nxt == "it" or t in F["do"] and nxt not in _PRONOUNS and nxt not in names and not nxt.startswith("zq") and _cue_of(nxt) is None \
                and nxt not in ("the", "a", "an", "any", "anyone", "anybody", "someone", "somebody", "that", "this", "those") and not later_verb:
            happen = True
    happen = happen or (p.days is not None and bool(p.people))   # "anything with Mel today?": a time asks what happened (W1-RC2)
    see = any(t in F["perceive"]["see"] for t in toks)
    hear = any(t in F["perceive"]["hear"] for t in toks)
    talk = any(t in F["talk"] for t in toks)
    for j, t in enumerate(toks[1:], 1):                  # "what do you know about Mel?", "anything about the mill?": asks for
        if t in F["about"] and (toks[j - 1] in F["know"] or toks[j - 1] in F["any"]):   # what is known of them (W1-RC2)
            talk = True
    # W1-RC2: who told the speaker ("what did Vur tell you?", "did Vur say anything about Mel?"): a person named as the
    # one doing the telling, when the telling is not to someone else the line names ("what did Vur say to Ola?"), is the
    # teller of what the speaker heard, not a party to it; and a telling asked about is a hearing asked about
    if any(_cue_of(t) is not None and _cue_of(t).get("class") == "said" for t in toks) and any(t in F["about"] for t in toks):
        talk = True                                      # "has anyone said anything about me?": what is said of them (W1-RC2)
    tellers: set = set()
    you = {"you", "ye"}
    for k, cs in list(p.groups.items()):
        if not (k.startswith("ent:") and cs and all(c.get("class") == "said" for c in cs)):
            continue
        to_other = False
        for j, t in enumerate(toks):
            c_ = _cue_of(t)
            if c_ is not None and c_.get("class") == "said":
                nxt = toks[j + 1:j + 3]
                if nxt[:1] and ((nxt[0] in names and stem(t) in F["tell"]) or (nxt[0] == "to" and nxt[1:] and nxt[1] not in you | {"me"})):
                    to_other = True
        if not to_other:
            ph = k[4:]
            tellers |= set(p.people.pop(ph, ()))
            del p.groups[k]
    if tellers:
        people = [i for i in people if i not in tellers]
    cues = [c for cs in p.groups.values() for c in cs] + p.nouns
    told = bool(tellers) or any(c.get("class") == "said" for c in cues) and bool(set(toks) & you)
    hear = hear or told
    asks_you = bool(set(toks) & you)
    source = asks_you and ((wh == "who" and (any(c.get("class") == "said" for c in cues) or (hear and "from" in toks)))
                           or (wh == "where" and hear) or (wh == "how" and any(t in F["know"] for t in toks)))
    if people or p.places or source or tellers:                            # about others: "I hear", "did you see", "who told you": the two
        p.pc = p.pc and _party_words(toks, _PC_WORDS)    # talking are the ones who saw, heard or were told, not parties
        p.npc = p.npc and _party_words(toks, _NPC_WORDS)
    strong = [c for c in cues if not c.get("weak")]
    where_of = None
    if len(set(people)) > 1 and len(p.people) == 1 and not strong and not happen and not talk and not hear and not source:
        cands = list(dict.fromkeys(people))              # one name, two people: the one at the place named, else the one
        at = [i for i in cands if {w.state["entities"][i].get("home_loc"), w.state["entities"][i].get("loc")} & p.places]
        known = at if len(at) == 1 else [i for i in cands if _saw_go(w, npc_id, i)]   # the speaker saw go
        if len(known) == 1:
            people = known
    if len(set(people)) == 1 and not strong and not happen and not talk and not hear and not source:
        if wh == "where" or (p.places and wh in ("", "where")) or (see and wh in ("", "where", "when")):
            where_of = people[0]
    return Ask(p, wh, people, happen, see, hear, talk, source, where_of, tellers)


def _party_words(toks: list[str], words: set) -> bool:
    """Does any of `words` (the PC's, or the listener's) stand in the line as a party to what happened, not as the one
    who saw or heard it ("I hear", "did you see") or was told of it ("who told you", "tell me what")? W1-RC."""
    F = _fr()
    seeing = set(F["perceive"]["see"]) | set(F["perceive"]["hear"]) | set(F["think"])   # "I gather", "I reckon" (W1-RC2)
    telling = {stem(x) for _, c in _CUES if c.get("class") == "said" for x in c["words"]}
    for i, t in enumerate(toks):
        if t not in words:
            continue
        nxt = next((x for x in toks[i + 1:i + 3] if x not in _AUX), "")
        prev = toks[i - 1] if i else ""
        if nxt in seeing or stem(prev) in telling or prev in telling or nxt in telling or stem(nxt) in telling:
            continue                                      # "I was told", "I told you": the telling is how it is known (W1-RC2)
        if t in _NPC_WORDS and not _listener_is_party(toks, i):
            continue
        if i == len(toks) - 1 and prev in _TAG_AUX:      # "..., didn't you?": a tag (W1-RC2)
            continue
        return True
    return False


def _saw_go(w, npc_id: str, target: str) -> bool:
    fn = getattr(w, "knowledge_ev", None)
    if fn is None:
        return False
    from .recall import WHEREABOUTS
    try:
        return any(e.text == "went" for e in fn(npc_id, 1, {WHEREABOUTS}, [target], ()))
    except TypeError:
        return False


def _ago(w, t: int) -> str:
    from . import calendar as cal
    days = cal.day(w.now) - cal.day(t)
    return "earlier today" if days == 0 else ("yesterday" if days == 1 else f"{days} days ago")


def _contested(w, cid: str) -> bool:
    """A claim whose truth is not settled, or one of two accounts of one moment: a witness's version, not the moment."""
    claims = w.state.get("claims", {})
    c = claims.get(cid) or {}
    if c.get("truth") in ("false", "unknown"):
        return True
    src = c.get("event") if isinstance(c.get("event"), int) else c.get("source_seq")
    return isinstance(src, int) and any(k != cid and (o.get("event") == src or o.get("source_seq") == src) and o.get("statement") != c.get("statement")
                                        for k, o in claims.items())


def _index_classes(cues: list[dict]) -> set[str]:
    from .recall import RC as _RC
    out = set()
    for c in cues:
        for k in (c.get("class"), *c.get("also", ())):
            out |= set(_RC["class_index"].get(k, ()))
    return out


def _free_pool(w, npc_id: str, cues: list[dict], about: list[str]):
    """The speaker's knowledge pool for a free question: moments perceived with anyone (retrieved by the classes the
    question names and by weight), and what they hold of what they heard. A claim that reports a moment they lived is that
    moment in less detail, unless it is contested: then it is their own version of it, and stands for it (W1-RC)."""
    fn = getattr(w, "knowledge_ev", None)
    if fn is None:
        return None
    from .recall import ANYONE
    try:
        more = fn(npc_id, MA["shared"], _index_classes(cues), list(about) + [ANYONE], ())
    except TypeError:                                    # a world wired with the older hook (no seqs)
        more = fn(npc_id, MA["shared"], _index_classes(cues), list(about) + [ANYONE])
    lived = {e.seq for e in more if not e.hearsay}
    accounts = {e.src for e in more if e.hearsay and e.src in lived and e.route == "witnessed" and _contested(w, e.claim)}
    return [e for e in more if not (e.hearsay and e.src in lived and e.src not in accounts) and not (not e.hearsay and e.seq in accounts)]


def _free_match(w, npc_id: str, a: Ask, pool: list, strict: bool, keep_content: bool = False) -> list:
    """(key, evidence) of every moment or claim in the pool that meets the question. A question that names a person, a
    place, goods or a kind of deed is matched on those, and its other words only rank; one that names none of them must
    match by its distinctive words (what a claim says). Not `strict`: who did it to whom, sums and hours are let go, to
    correct a premise ("did Mel hit Ola?" when Ola hit Mel; "still five copper?" when it is seven now)."""
    import copy
    F = _fr()
    p = copy.copy(a.p)
    cues = [c for cs in p.groups.values() for c in cs] + p.nouns
    strong = [c for c in cues if not c.get("weak")]
    if a.source:                                         # "who told you about Mel?": the telling is not the deed asked about
        p.groups = {k: [c for c in v if c.get("class") != "said"] for k, v in p.groups.items()}
        p.groups = {k: v for k, v in p.groups.items() if v}
        p.nouns = [c for c in p.nouns if c.get("class") != "said"]
    if not strict:                                       # an outdated value is put right; who did it to whom is never swapped
        p.amounts, p.metals, p.parts, p.days = set(), set(), set(), None   # (a reversed premise is not remembered: R7-F1)
    anchored = bool(a.people or p.places or p.goods or strong)
    if anchored and strict and not keep_content:                           # "what's the talk about Mel?": the telling is how they know, not the deed;
        p.content = set()                                # a relaxed match must still be about what the question names ("a horse")
    if anchored:
        p.groups = {k: v for k, v in ((k, [c for c in v if not c.get("weak")]) for k, v in p.groups.items()) if v}
        p.nouns = [c for c in p.nouns if not c.get("weak")]
    out = []
    for e in pool:
        if e.hearsay and not e.classes:                  # a plain fact (a price, an office) reports no deed: what kind of
            said = {s for s in _stems(e.text)} | {x for x in re.findall(r"[a-z]+", e.text.lower())}   # thing it is about is in
            e = dataclasses_replace(e, classes=frozenset(c["class"] for ws, c in _CUES if ws & said))   # its own words
        n = _meets(w, npc_id, p, e)
        if not n:
            continue
        hits = _content_hits(a.p, e)
        if not e.hearsay and not strong and e.salience < F["min_salience"]:
            continue                                     # a question that names no deed is not answered with chatter or a stroll
        if not anchored and not hits:
            continue
        own = not e.hearsay or e.route == "witnessed"
        when = (e.learned if e.hearsay and e.learned is not None else e.t)
        if p.first:                                      # "the first time she hit him": the earliest such moment (W1-RC2)
            when = -when
        out.append(((n, hits, not e.superseded, own, getattr(e, "confidence", 1.0), e.salience, when, e.seq), e))
    out.sort(key=lambda x: x[0], reverse=True)
    return out


def _reversed_match(w, npc_id: str, a: Ask, pool: list) -> list:
    """W1-RC2 (owner call, RC follow-up): "didn't Ola hit Mel?" when the speaker saw Mel hit Ola. A question whose deed
    has one doer and names one other party is tried with the two exchanged; a moment or claim the speaker holds that
    meets it is the true version, and is told as a correction. The reversed premise itself is never confirmed, and
    nothing the speaker does not hold is told (R7-F1 wrong_direction: the reversed version is still not remembered)."""
    import copy
    p = a.p
    if len(p.groups) != 1:
        return []
    (subj, cs), = p.groups.items()
    if not any(c.get("role") and not c.get("weak") for c in cs):
        return []
    others = [f"ent:{ph}" for ph in p.people if f"ent:{ph}" != subj] + (["pc"] if p.pc and subj != "pc" else []) \
        + (["npc"] if p.npc and subj != "npc" else [])
    if len(others) != 1 or subj in ("both", "other"):
        return []
    p2 = copy.copy(p)
    p2.groups = {others[0]: cs}
    return _free_match(w, npc_id, dataclasses_replace(a, p=p2), pool, strict=True, keep_content=True)   # what else it says must hold too


def _recent_moment(w, npc: dict, pool: list, since: int | None = None):
    """"What was that?": the latest weighty moment the speaker perceived here within `recent_minutes`, or since `since`
    (the talk's last line, when the question could also be about what was just said) (W1-RC)."""
    F = _fr()
    here = npc.get("loc")
    since = w.now - F["recent_minutes"] if since is None else since
    cands = [e for e in pool if not e.hearsay and e.loc == here and e.t >= since and e.salience >= F["min_salience"]
             and not (e.kind == "utterance" and e.who[:1] == (npc["id"],))]
    return max(cands, key=lambda e: (e.t, e.salience, e.seq), default=None)


def whereabouts_answer(w, npc: dict, target: str, places: set):
    """Where the speaker believes someone is, with how and when they know it (W1-RC): seeing them go elsewhere (another
    town, or lately) is where they are now; anything older is left to the speaker's general knowledge, hedged (`_where`).
    None when the speaker saw no such going."""
    from .contracts import MemoryAnswer
    from .recall import WHEREABOUTS
    fn = getattr(w, "knowledge_ev", None)
    tgt = w.state["entities"].get(target) or {}
    if fn is None or tgt.get("type") != "npc" or seen(w, npc, tgt) or tgt.get("status", "alive") != "alive" or fate_belief(w, npc, tgt):
        return None
    try:
        evs = fn(npc["id"], 1, {WHEREABOUTS}, [target], ())
    except TypeError:
        evs = fn(npc["id"], 1, {WHEREABOUTS}, [target])
    ev = next((e for e in evs if e.kind == "whereabouts"), None)
    if ev is None or ev.text != "went":
        return None
    ents = w.state["entities"]
    frm = (ev.roles or {}).get("from")
    dest = ents.get(ev.loc, {})
    home = _settlement(w.region, tgt.get("home_loc") or frm or "")
    there = _settlement(w.region, ev.loc)
    far = bool(there and home and there["id"] != home["id"])
    if not far and w.now - ev.t > _fr()["sighting_fresh_minutes"]:
        return None
    who = tgt["name"]
    went = f"saw {who} leave{(' ' + ents[frm]['name']) if frm in ents else ''} for {dest.get('name', 'elsewhere')}" \
           f"{(' in ' + there['name']) if far and there and there['name'] != dest.get('name') else ''}, {_ago(w, ev.t)}"
    say = (f"{who} is not at {ents[frm]['name']} any more: " + went) if frm in places and frm in ents else went
    return "answer", say, [], ev, MemoryAnswer("remembers", ev.seq, None, ev.route or "witnessed", None, 1.0)


def _teller_answer(w, npc: dict, a: Ask, strong: list, coerced: bool):
    """W1-RC2: "what did Vur tell you?", "did Vur say anything about Mel?": what the speaker holds that this person told
    them (a belief whose telling came from them), matched on whatever else the question names; the latest told when it
    names nothing else. None of it: they say that person told them nothing of the kind (true by their beliefs)."""
    npc_id = npc["id"]
    pool = _free_pool(w, npc_id, strong, a.people) or []
    mine = [e for e in pool if e.hearsay and e.by in a.tellers]
    p = a.p
    if a.people or p.places or p.goods or strong or (p.content - _CUE_WORDS):
        found = _free_match(w, npc_id, a, mine, strict=True)
        e = found[0][1] if found else None
    else:
        e = max(mine, key=lambda x: ((x.learned if x.learned is not None else x.t), x.t), default=None)
    if e is None and (told := _pc_told_of(w, npc_id, a.tellers, p.content - _CUE_WORDS)):
        cid, stmt = told                                  # "what did Vur say?" when it was the PC who told them what Vur said:
        from .contracts import MemoryAnswer               # they have it from the PC, and say so (conv2 F5)
        return "answer", f"has heard: {_the_pc(w, npc_id, stmt)}; the PC told them", [], None, MemoryAnswer("heard", None, cid, "told", w.pc, 1.0)
    if e is None:
        who = " or ".join(sorted(_known_name(w, t) for t in a.tellers))
        return "dont_know", f"has heard nothing like that from {who}", [], None, answer_of(None, "dont_know")
    act, say, denied, used = _from_memory(w, npc, e, coerced)
    return act, _the_pc(w, npc_id, say), denied, used, answer_of(e, act if used is not None else "deflect")


def _address_words(w) -> set:
    """The words that can name someone here when calling them: name, short name and trade words of everyone present."""
    out = set()
    for p in w.present():
        e = w.state["entities"].get(p["id"], {})
        for x in (e.get("name"), e.get("short"), e.get("role")):
            out |= set((x or "").lower().split())
    return out


def _lemmas_of(words) -> set:
    from . import interpret as IP
    out = set()
    for x in words:
        out |= IP._lem(x.lower())
    return out - _CUE_WORDS - {"the", "a", "an", "be", "is", "was", "were", "have", "has", "had", "do", "did"}


def _pc_words(c: dict) -> str:
    """The PC's own words in a pc_said claim ('<label> said: "<words>"'), without the label."""
    st = c.get("statement", "")
    body = st.split(":", 1)[1].strip() if ":" in st else st
    return body.strip().strip('"').strip()


def _held_pc_said(w, npc_id: str) -> list:
    held = _open_claims(w.state, npc_id)
    return sorted(((cid, c) for cid, c in w.state.get("claims", {}).items() if c.get("kind") == "pc_said" and c.get("by") == w.pc
                   and cid in held), key=lambda x: x[1].get("seq", 0))


def _pc_said_matching(w, npc_id: str, content, confided: bool = False):
    """(claim id, claim) of the latest thing the PC told this listener whose words share the question's content lemmas; with
    no content, the latest (a confidence first when one is asked for); None when the PC told them nothing of the kind."""
    held = _held_pc_said(w, npc_id)
    want = _lemmas_of(content)
    if confided:
        conf = [x for x in held if CONFIDENCE_RE.search(x[1].get("statement", ""))]
        if not want:
            return conf[-1] if conf else None
    if not want:
        return held[-1] if held else None
    best = None
    for cid, c in held:
        n = len(want & _lemmas_of(re.findall(r"[A-Za-z']+", _pc_words(c))))
        if n and (best is None or (n, c.get("seq", 0)) > best[0]):
            best = ((n, c.get("seq", 0)), (cid, c))
    return best[1] if best else None


def _pc_said_brief(w, npc_id: str, c: dict) -> str:
    return _the_pc(w, npc_id, f'has heard: the PC said: "{_pc_words(c)}"; the PC told them')


def _source_of(b: dict, w) -> str:
    sk = (b or {}).get("source_kind", "")
    if sk.startswith("told_by:"):
        who = sk.split(":", 1)[1]
        return "the PC" if who == w.pc else _known_name(w, who)
    return {"witnessed": "saw it themself", "inferred": "put it together themselves"}.get(sk, "it is talk about town")


def _route_of(b: dict, w) -> tuple:
    """(route, by) of a belief for its typed answer, in answer_of's terms: a witnessed or inferred claim is answered as
    hearsay with that route (contracts.MemoryAnswer has no 'saw' act), a told one names its teller, else town talk."""
    sk = (b or {}).get("source_kind", "")
    if sk.startswith("told_by:"):
        return "told", sk.split(":", 1)[1]
    return (sk if sk in ("witnessed", "inferred") else "rumour"), None


def frame_answer(w, npc: dict, qf, coerced: bool = False, history: list | None = None):
    """conv3 phase 1: the answer a question's structure asks for, from what the listener holds, or a plain "don't know"
    consistent with it; None when the frame asks nothing these rules answer (the older routes take it then)."""
    from . import project
    from .contracts import MemoryAnswer
    npc_id = npc["id"]
    st = w.state
    if qf.source and qf.content:                          # "who told you about X?": where they had it, or that nobody told them
        want = _lemmas_of(qf.content)                     # ("who told you that?" points back at the talk: the older routes)
        best = None
        for b in st.get("beliefs", []):
            if b["holder_id"] != npc_id or b["valid_to"] is not None or b.get("stance") == "false":   # a denial held is not the claim
                continue
            c = st.get("claims", {}).get(b["claim_id"], {})
            if c.get("sensitivity") in ("secret", "private") or not c:
                continue
            text = _pc_words(c) if c.get("kind") == "pc_said" else c.get("statement", "")
            n = len(want & _lemmas_of(re.findall(r"[A-Za-z']+", text))) if want else 0
            sk = b.get("source_kind", "")                 # what they saw or were told by others is where they had it; the
            rank = 3 if sk == "witnessed" else 0 if sk == f"told_by:{w.pc}" else 2 if sk.startswith("told_by:") else 1
            if (n or not want) and (best is None or (rank, n, b["source_event"]) > best[0]):   # PC's own words come last
                best = ((rank, n, b["source_event"]), b, c)
        if best is None:
            return "dont_know", "has heard nothing about that from anyone", [], None, MemoryAnswer("dont_know")
        _, b, c = best
        src = _source_of(b, w)
        if src == "the PC":
            return ("answer", f"tells where they had it: from the PC; " + _pc_said_brief(w, npc_id, c), [], None,
                    MemoryAnswer("heard", None, b["claim_id"], "told", w.pc, b.get("confidence", 1.0)))
        how = {"saw it themself": "they saw it themself", "put it together themselves": "they have put it together themselves"}.get(
            src, src if src.startswith("it is") else f"{src} told them")
        return ("answer", _the_pc(w, npc_id, f"tells who it came from: {c.get('statement', '')}; {how}"), [], None,
                MemoryAnswer("heard", b.get("source_event"), b["claim_id"], *_route_of(b, w), b.get("confidence", 0.5)))
    if qf.wh == "what" and _lemmas_of(qf.content) & {"happen"}:   # "what happened at the well?": an event, not a person
        want = _lemmas_of(qf.content) - {"happen"}
        best = None
        for b in st.get("beliefs", []):
            c = st.get("claims", {}).get(b["claim_id"], {})
            if b["holder_id"] != npc_id or b["valid_to"] is not None or b.get("stance") == "false" or not c or c.get("sensitivity") in ("secret", "private"):
                continue
            text = _pc_words(c) if c.get("kind") == "pc_said" else c.get("statement", "")
            n = len(want & _lemmas_of(re.findall(r"[A-Za-z']+", text)))
            if n and (best is None or (n, b["source_event"]) > best[0]):
                best = ((n, b["source_event"]), b, c)
        if best is None:
            return None                                   # the memory routes may still hold a moment they lived; else they say so
        _, b, c = best
        if c.get("kind") == "pc_said":
            return "answer", _pc_said_brief(w, npc_id, c), [], None, MemoryAnswer("heard", None, b["claim_id"], "told", w.pc, 1.0)
        src = _source_of(b, w)
        if src == "saw it themself":                      # their own account, not hearsay ("so I hear. I saw it myself")
            return ("answer", _the_pc(w, npc_id, f"tells what they saw: {c.get('statement', '')}"), [], None,
                    MemoryAnswer("heard", b.get("source_event"), b["claim_id"], *_route_of(b, w), b.get("confidence", 0.5)))
        how = ("it is talk about town" if src.startswith("it is") else f"{src} told them") \
            + ("" if b.get("confidence", 0.5) >= 0.8 else ", though they cannot swear to it")   # a rumour is told as one (CNV-24)
        return ("answer", _the_pc(w, npc_id, f"has heard: {c.get('statement', '')}; {how}"), [], None,
                MemoryAnswer("heard", b.get("source_event"), b["claim_id"], *_route_of(b, w), b.get("confidence", 0.5)))
    if qf.knower:                                         # "does Res know about X?": only what they saw passed on, else they cannot say
        return "dont_know", f"cannot say what {qf.knower} knows", [], None, MemoryAnswer("dont_know")
    if qf.premise and qf.premise[0] == "i":               # "why did I break the window?": taken for granted, never confirmed
        verb, obj = qf.premise[1], set(qf.premise[2])
        held = _open_claims(st, npc_id)
        about = [c for cid, c in st.get("claims", {}).items() if c.get("about") == w.pc and cid in held
                 and _lemmas_of(re.findall(r"[A-Za-z']+", c.get("statement", ""))) & verb]
        lived = _acquired_from(w, npc_id, verb, qf.premise[2]) if not about else None
        if lived:                                         # "how did I get the bread?" asked of the one who sold it: the record
            return lived                                  # of that hand-over (provenance, P4), never a guess
        if not about:                                     # what the PC itself told them of it is the PC's word, said back as
            told = [(len(_lemmas_of(obj) & _lemmas_of(ws)), c.get("seq", 0), cid, c) for cid, c in _held_pc_said(w, npc_id)   # such
                    for ws in [re.findall(r"[A-Za-z']+", _pc_words(c))] if _lemmas_of(ws) & verb]
            if told:                                      # ("how did I lose my compass?" after "I lost a compass"): never as fact
                _, _, cid, c = max(told, key=lambda x: x[:2])
                return "answer", _pc_said_brief(w, npc_id, c), [], None, MemoryAnswer("heard", None, cid, "told", w.pc, 1.0)
            return "dont_know", "does not know that the PC did any such thing", [], None, MemoryAnswer("dont_know")
        return None
    if (qf.pc_said or qf.about_pc) and re.search(r"\b(?:ask|asks|asked|question)\b", qf.core.lower()):
        return None                                       # what the PC asked: the recap routes (RV5-12), never a telling
    if qf.pc_said or qf.about_pc:                         # what the PC said, or a fact about the PC: from what the PC told them
        content = [x for x in qf.content if x not in ("confess", "admit", "own", "mention", "reveal")]
        if qf.about_pc and set(content) <= {"name", "called"} and content:
            told = _pc_said_matching(w, npc_id, ["name"])
            if told:
                return "answer", _pc_said_brief(w, npc_id, told[1]), [], None, MemoryAnswer("heard", None, told[0], "told", w.pc, 1.0)
            if w.pc in st.get("names_known", {}).get(npc_id, []):
                pc = st["entities"][w.pc]
                return "answer", f"the PC's name is {pc.get('short') or pc['name']}", [], None, None
            return "dont_know", "has not been told the PC's name", [], None, MemoryAnswer("dont_know")
        want = _lemmas_of(content)
        if not qf.pc_said and not want:
            return None                                   # "remember when you struck me?": a moment, not a telling: the memory
                                                          # routes answer it or reject the premise (RF1-B), never the latest telling
        just = next((h for h in reversed((history or [])[-SR["history_lines"]:]) if h.get("speaker") == w.pc and want
                     and h.get("act") not in _QUESTION_ACTS and want & _lemmas_of(re.findall(r"[A-Za-z']+", h.get("text") or ""))), None)
        if just:                                          # said in this talk: recalled as just now (RV6-03), held or not
            words = (just.get("text") or "").strip().strip('"').replace('"', "'")[:140]
            return ("answer", _the_pc(w, npc_id, f'recalls it from just now: the PC said: "{words}"'), [], None,
                    MemoryAnswer("recalls_now", just["seq"], None, "conversation") if isinstance(just.get("seq"), int) else None)
        told = _pc_said_matching(w, npc_id, content, confided=confided_asked(qf.core))
        if told:
            return "answer", _pc_said_brief(w, npc_id, told[1]), [], None, MemoryAnswer("heard", None, told[0], "told", w.pc, 1.0)
        pool = _free_pool(w, npc_id, [], []) or []
        seen = [e for e in pool if not qf.pc_said and want
                and w.pc in set(getattr(e, "parties", ()) or ()) | set(getattr(e, "who", ()) or ())
                and getattr(e, "kind", "") != "utterance" and want & _lemmas_of(re.findall(r"[A-Za-z']+", getattr(e, "text", "")))]
        if seen:
            return None                                   # something they saw of the PC answers it: the memory routes take it
        heard = [e for e in pool if want and getattr(e, "kind", "") == "utterance" and tuple(getattr(e, "who", ()) or ())[:2] == (w.pc, npc_id)
                 and getattr(e, "act", "") not in _QUESTION_ACTS and '"' in getattr(e, "text", "")
                 and want & _lemmas_of(re.findall(r"[A-Za-z']+", getattr(e, "text", "").split('"', 1)[1]))]
        if heard:                                         # said to them earlier, never held as a telling: they heard it themselves
            e = max(heard, key=lambda x: x.seq)
            words = e.text.split('"', 1)[1].rsplit('"', 1)[0].replace('"', "'")[:140]
            return ("answer", _the_pc(w, npc_id, f'remembers: the PC said: "{words}"'), [], None,
                    MemoryAnswer("remembers", e.seq, None, "participant", None, 1.0))
        return None                                       # no telling holds it: the memory routes (a lived moment, a stemmed
                                                          # recall: "my family" -> "my brother", HUM-15) answer or say they do not know
    return None


_ACQUIRE = frozenset({"get", "buy", "obtain", "acquire", "come", "receive", "find", "steal", "earn", "borrow"})


def _acquired_from(w, npc_id: str, verb, obj):
    """A premise "how did I get X?" asked of someone who was the other party when the PC came by X: (answer...) from the live
    provenance record of that hand-over (provenance.acquisition), the latest one with them; None when the verb is not one of
    coming by a thing, X names nothing, or they took no part (the older routes answer then, or say they do not know)."""
    fn = getattr(w, "acquired", None)
    if fn is None or not (set(verb) & _ACQUIRE):
        return None
    from . import provenance as PV
    from .contracts import MemoryAnswer
    from .intent import goods
    words = [x for x in obj if x not in ("by", "the", "a", "an", "my", "this", "that", "these", "those", "some", "it")]
    st, keys = w.state, []
    g, _ = goods(" ".join(words))
    if g:
        keys.append(g)
    if set(words) & {"copper", "coppers", "coin", "coins", "money"}:
        keys.append("copper")
    have = st["entities"][w.pc].get("inventory", {})
    keys += [k for k in sorted(have) if k.startswith("ITM-") and any(x in words for x in re.findall(r"[a-z]{4,}", st["entities"][k]["name"].lower()))]
    for key in keys:
        rec = next((r for r in reversed(fn(w.pc, key)) if r.frm == npc_id and r.method != "theft"), None)   # a lift they never saw
        if rec is None:
            continue
        label = st["entities"][key]["name"] if key.startswith("ITM-") else key.replace("_", " ")
        said = PV.say(rec, label, lambda i: "the speaker")   # said back in the first person (spoken_memory)
        said = re.sub(r"\byour\b", "the PC's", re.sub(r"\byou\b", "the PC", said))
        return ("answer", f"remembers: {said}, {_ago(w, rec.t)}", [], None,
                MemoryAnswer("remembers", rec.seq, None, "participant", None, 1.0))
    return None


def _pc_told_of(w, npc_id: str, people: set, content: set):
    """(claim id, statement) of the latest claim the listener holds from the PC's own telling that names one of `people`
    (full or short name, as the PC said it) and shares the question's content stems; None when there is none."""
    from . import project
    names = {n.lower() for t in people for n in (w.state["entities"].get(t, {}).get("name"), w.state["entities"].get(t, {}).get("short")) if n}
    best = None
    held = _open_claims(w.state, npc_id)
    for cid, c in w.state.get("claims", {}).items():
        if c.get("kind") != "pc_said" or c.get("by") != w.pc or cid not in held:
            continue
        st = c.get("statement", "").split(":", 1)[-1].lower()
        if not any(re.search(rf"\b{re.escape(n)}\b", st) for n in names):
            continue
        if content and not (_stems(" ".join(sorted(content))) & _stems(st)):
            continue
        if best is None or c.get("seq", 0) > best[0]:
            best = (c.get("seq", 0), cid, c["statement"])
    return (best[1], best[2]) if best else None


def _said_of_pc(w, npc: dict, a: Ask, coerced: bool):
    """W1-RC2: "what have you heard about me?", "who told you about me?": the most telling thing the speaker holds that
    was said of the PC (a claim the PC is a party to), heard in person before talk about town, then the latest learned.
    None when they hold nothing of the kind (the reputation summary answers then)."""
    npc_id = npc["id"]
    pool = _free_pool(w, npc_id, [], []) or []
    heard = [e for e in pool if e.hearsay and w.pc in set(e.parties) | set(e.who)]
    if not heard:
        return None
    rank = {"told": 3, "witnessed": 3, "inferred": 2, "rumour": 1, "reputation": 1}
    e = max(heard, key=lambda x: (rank.get(x.route, 0), x.confidence, (x.learned if x.learned is not None else x.t), x.t))
    act, say, denied, used = _from_memory(w, npc, e, coerced)
    if used is not None and act == "answer" and a.source:
        say = f"tells who it came from: {e.text}; {_heard_how(w, e)}"
    return act, _the_pc(w, npc_id, say), denied, used, answer_of(e, act if used is not None else "deflect")


def free_answer(w, npc: dict, said: str, tops: list[dict], conv_seqs: set, coerced: bool = False, history: list | None = None):
    """(act, say, denied, evidence, MemoryAnswer) answering a question in plain words from what the speaker knows, or
    None when it is not a question about something that happened or is known (the other branches answer it then). A
    line read as a recap ("what was that?") is about a weighty moment here since the talk's last line, if there was one."""
    npc_id = npc["id"]
    recap = any(t["kind"] == "subject" and t["id"] in ("subj:recap_first", "subj:recap_last") for t in tops)
    a = ask_of(w, npc_id, said, [t for t in tops if t["kind"] != "subject"])
    p = a.p
    p.content = p.content - _GENERIC_CONTENT              # "what do people here like to eat?" is not about a tale with "people" in it
    if recap:
        last = max([h.get("t", 0) for h in history or []] or [None], key=lambda x: -1 if x is None else x)
        pool = _free_pool(w, npc_id, [], [])
        e = _recent_moment(w, npc, pool or [], since=last) if pool is not None and last is not None else None
        if e is None:
            return None
        act, say, denied, used = _from_memory(w, npc, e, coerced)
        return act, _the_pc(w, npc_id, say), denied, used, answer_of(e, act if used is not None else "deflect")
    if a.where_of:                                       # where they saw them go; else what they know of them, hedged
        went = whereabouts_answer(w, npc, a.where_of, p.places)
        if went is not None:
            return went
        named = a.where_of in w.state.get("names_known", {}).get(w.pc, ()) or any(a.where_of in ids for k, ids in p.people.items() if k != "zqref")
        where = _where(w, npc, a.where_of, named)
        return ("answer", where, [], None, None) if where else None
    if p.goods and not (a.people or p.places):          # what goods cost here is the trade's own answer
        return None
    cues = [c for cs in p.groups.values() for c in cs] + p.nouns
    strong = [c for c in cues if not c.get("weak")]
    if a.tellers:                                        # "what did Vur tell you?": what that person told them (W1-RC2)
        return _teller_answer(w, npc, a, strong, coerced)
    if (a.talk or a.hear or a.source) and p.pc and not (a.people or p.places or strong or a.happen):
        said_of = _said_of_pc(w, npc, a, coerced)        # "what have you heard about me?": what they were told of the PC
        if said_of is not None:
            return said_of
    if a.source and not (a.people or p.places or strong):   # "who told you that?": of what they were just asking about
        refs = [r["id"] for r in _referents(w, history or [], npc_id) if r["kind"] == "npc"]
        if not refs:
            return None
        a.people, p.people = refs[:1], {"zqref": {refs[0]}}
    content = p.content - _CUE_WORDS
    asks_known = bool(a.wh) or a.hear or a.talk or bool(KNOW_RE.search(said.lower())) or said.rstrip().endswith("?")
    toks = re.findall(r"[a-z']+", said.lower())
    past = bool(PAST_RE.search(said)) or bool(set(toks) & _PAST_AUX) or any(t.endswith("ed") for t in toks) \
        or any(t in c.get("passive", ()) for t in toks for c in strong) or (bool(a.wh) and len(toks) > 1 and _cue_of(toks[1]) is not None)
    if strong and not (past or a.happen or a.see or a.hear or a.talk or a.people or p.places):
        strong, p.groups, p.nouns = [], {}, []           # "is copper scarce these days?": a deed's word, not a deed
    if set(toks) & _FUTURE and not set(toks) & _PAST_AUX:
        return None                                      # "what would you give me for this?": not about the past (PIPE-01)
    located = bool(p.places) and not a.people and bool(re.search(r"\b(?:at|in)\s+(?:the\s+)?\S", said.lower()))
    eventish = bool(strong) or a.happen or ((a.see or a.hear or a.talk or a.source) and bool(a.people or p.places)) \
        or (located and a.wh in ("", "what"))           # "the trouble at the mill?": something that happened there
    factish = asks_known and ((bool(content) and (len(max(content, key=len)) >= 4 or bool(a.people or p.places)))
                              or (bool(p.goods or p.amounts) and bool(a.people or p.places)))   # "what's Mel charging for rope?"
    vague = not (a.people or p.places or p.goods or strong or content)
    if not (eventish or factish or (vague and (a.wh == "what" or a.see or a.happen))):
        return None
    pool = _free_pool(w, npc_id, strong, a.people)
    if pool is None:
        return None
    from .recall import RC as _RC
    chatter = set(_RC["chatter_acts"])
    pool = [e for e in pool if e.kind != "history" and "remembers:" not in e.text.lower() and (a.source or e.kind not in ("tell", "learn"))
            and (e.hearsay or e.seq not in conv_seqs)
            and not (e.kind == "utterance" and (e.act in chatter or (e.who[:1] == (w.pc,) and e.act in _QUESTION_ACTS)))]
    corrected, old, reversed_ = False, None, False
    if vague:
        e = _recent_moment(w, npc, pool)
        if e is None:
            return None
    else:
        found = _free_match(w, npc_id, a, pool, strict=True)
        if not found and (p.amounts or p.metals or p.parts or p.days):
            found = _free_match(w, npc_id, a, pool, strict=False)
            corrected = bool(found)
        reversed_ = False
        if not found:                                    # who did it to whom the other way about: put right only from the
            found = _reversed_match(w, npc_id, a, pool)  # true version the speaker holds (never confirmed, never invented)
            corrected = reversed_ = bool(found)
        if not found:
            return None
        e = found[0][1]
        if e.superseded:                                 # what they heard later replaced it: the current version answers
            new = next((x for x in pool if x.claim == e.superseded), None)
            if new is not None:
                old, e, corrected = e, new, True
    act, say, denied, used = _from_memory(w, npc, e, coerced)
    if used is not None and act == "answer":
        if a.source and e.hearsay:
            say = f"tells who it came from: {e.text}; {_heard_how(w, e)}"
        elif a.source:
            say = f"saw it themself: {e.text}"
        c_ = w.state.get("claims", {}).get(e.claim) or {}
        if a.wh == "who" and (strong or a.happen) and e.hearsay and not ((c_.get("ids") or {}).get("actor") or c_.get("deed")) \
                and not a.source:
            say += "; who did it, they do not know"
        place = w.state["entities"].get(e.loc or "", {}).get("name")
        if (a.wh == "where" or "where" in toks) and place and place.lower() not in say.lower():   # "where was that?": the place it happened (W1-RC2)
            say += f"; it was at {place}"
        if corrected and old is not None:
            say += f"; that is the newer word, the older was that {old.text[:1].lower() + old.text[1:]}"
        elif reversed_:
            say = f"puts the PC right, it was the other way about: {say}"
        elif corrected:
            say = f"puts the PC right, it was not quite so: {say}"
    return act, _the_pc(w, npc_id, say), denied, used, answer_of(e, act if used is not None else "deflect")


def _the_pc(w, npc_id: str, say: str) -> str:
    """The PC as "the PC" in an answer's brief, not by the label the speaker's memory gives them ("this stranger", their
    name): the brief is said to the PC, so the line says "you" (W1-RC2: "I saw this stranger strike the salter")."""
    from .recall import pc_label
    label = pc_label(w, npc_id)
    pc = w.state["entities"].get(w.pc, {})
    labels = [x for x in (label, pc.get("name"), pc.get("short")) if x]
    parts = say.split('"')                                # words quoted in the brief are as they were said: "My name is
    out = []                                              # Tamsin" stays (conv2 F8)
    for i, x in enumerate(parts):
        if i % 2 == 0:
            for lb in labels:
                x = re.sub(rf"\b{re.escape(lb)}\b", "the PC", x)
            for me in _self_labels(w, npc_id):            # the speaker never names themself in the third person (conv3)
                x = re.sub(rf"\b{re.escape(me)}\b", "the speaker", x)
            x = re.sub(r"\b(?:the|this) stranger said(?=(?: to [^:]{1,40})?: $)", "the PC said", x, flags=re.I)   # the label then
        else:
            x = _unaddressed(w, npc_id, x)                # "Gan, my sister ...": the listener's name only called them (conv3)
        out.append(x)
    return '"'.join(out)


def _self_labels(w, npc_id: str) -> list:
    """How a memory brief may name its own speaker: their full name, and their trade at their own place of work."""
    e = w.state["entities"].get(npc_id, {})
    work = w.state["entities"].get(e.get("home_loc", ""), {}).get("name")
    out = [e.get("name")] + ([f"the {e['role']} at {work}"] if e.get("role") and work else [])
    return sorted((x for x in out if x), key=len, reverse=True)


def _unaddressed(w, npc_id: str, words: str) -> str:
    """Quoted words without the vocative that called this listener (their name, short name or trade, as said or masked)."""
    e = w.state["entities"].get(npc_id, {})
    alts = sorted({re.escape(x) for x in (e.get("name"), e.get("short"), e.get("role"), (e.get("name") or "").split(" ")[0]) if x}, key=len, reverse=True)
    if not alts:
        return words
    rx = "(?:the\\s+)?(?:" + "|".join(alts) + ")"
    s = re.sub(rf"^\s*(?:(?:hey|oh|listen|look|well)[,!]?\s+)?{rx}\s*[,!]\s*", "", words, flags=re.I)
    s = re.sub(rf",\s*{rx}\s*([.?!]*)\s*$", r"\1", s, flags=re.I)
    s = re.sub(rf",\s*{rx}\s*(?=[.?!;]\s)", "", s, flags=re.I)          # "Thank you, Gan. You are ...": mid-line too
    s = re.sub(rf"(?<=[.?!;]\s){rx}\s*,\s*", "", s, flags=re.I)
    return s[:1].upper() + s[1:] if s and s != words else s or words


def dataclasses_replace(e, **kw):
    from dataclasses import replace
    return replace(e, **kw)


def _packet(w, npc_id: str, said: str, k: int):
    """The speaker's recall packet as events (Evidence), or None when this world has no recall wired in."""
    fn = getattr(w, "recall_ev", None)
    if not fn:
        return None
    # the PC's own telling (MA-020) is remembered as the utterance that carried it and held as the claim; its `tell`
    # record is bookkeeping, never a second moment to answer from (it would hide "just now" and duplicate the words)
    return [e for e in fn(npc_id, said, [w.pc], k) if not (e.kind == "tell" and e.who[:1] == (w.pc,))]


def _knows_gone(w, npc: dict, tgt: dict) -> bool:
    """A knowledge route to a death or departure (MEM7-12): the speaker was widowed by it, perceived it happen, or holds
    word of it through knows() (a belief from a witness or a teller, or the news as talk in their town). Sharing a town
    with the dead is no route by itself: the news reaches the town through the rumour path, after it has had time to."""
    if npc.get("widow_of") == tgt["id"]:
        return True
    from . import project
    from .knows import place_layer
    saw = getattr(w, "saw_status", None)                  # the speaker perceived the death or departure itself
    if saw and saw(npc["id"], tgt["id"]):
        return True
    talk = place_layer(w.state, npc["id"])
    for cid, c in w.state.get("claims", {}).items():
        if c.get("about") == tgt["id"] and (c.get("kind") == "loss" or c.get("deed") in ("death", "departed")):
            if project._holds(w.state, npc["id"], cid) is not None or (w.holds and w.holds(npc["id"], cid)) or cid in talk:
                return True
    return False


def fate_belief(w, npc: dict, tgt: dict) -> dict | None:
    """CNV-24: what the speaker itself believes became of this person (a death or a departure), newest first: an
    open belief they have not rejected. The speaker answers from it, not from canon, which they may not know."""
    from .knows import held
    best = None
    for b in held(w.state, npc["id"]):                  # the speaker's own rows, in log order (not every belief in the world)
        if b["holder_id"] != npc["id"] or b["valid_to"] is not None or b.get("stance") == "false":
            continue
        c = w.state.get("claims", {}).get(b["claim_id"], {})
        if c.get("about") == tgt["id"] and (c.get("deed") in ("death", "departed") or (c.get("kind") == "loss" and not c.get("deed"))):
            if best is None or b["valid_from"] >= best[0]["valid_from"]:
                best = (b, c)
    if best is None:
        return None
    b, c = best
    return {"claim": b["claim_id"], "statement": c["statement"].rstrip("."), "route": b.get("source_kind", ""), "confidence": b.get("confidence", 1.0),
            "deed": c.get("deed")}


def believes_gone(w, npc: dict) -> dict | None:
    """S22: what the speaker holds about the PC's own death or departure (a belief they have not rejected, or such talk
    in their town, knows.place_layer), as {claim, statement, route, confidence}; None when they hold nothing of it. Read
    from claims by the PC's id, never from words."""
    pc = w.state["entities"].get(w.pc)
    if not pc:
        return None
    f = fate_belief(w, npc, pc)
    if f:
        return f | {"route": "witnessed" if f["route"] == "witnessed" else "told"}
    from .knows import corroborate, place_layer
    for cid, row in sorted(place_layer(w.state, npc["id"]).items()):
        c = w.state.get("claims", {}).get(cid) or {}
        if c.get("about") == w.pc and c.get("deed") in ("death", "departed"):
            return {"claim": cid, "statement": c["statement"].rstrip("."), "route": "rumour", "confidence": corroborate([("rumor", row.get("hops", 0))]),
                    "deed": c.get("deed"), "by": row.get("town")}
    return None


def _fate_line(f: dict, name: str) -> str:
    """"X is gone: <what they hold>, <how they know it>": a rumour is told as one, a witness as a witness."""
    how = ("they saw it themself" if f["route"] == "witnessed" else "so they have heard" if f["confidence"] >= 0.8
           else "or so they have heard, though they cannot swear to it")
    gone = "has gone away" if f["deed"] == "departed" else "is gone"
    return f"{name} {gone}: {f['statement']}, {how}"


def seen(w, npc: dict, tgt: dict) -> bool:
    """RV6-10: the speaker can see this person: alive in canon and at the speaker's own place. What the speaker sees
    outranks what they were told, so a person standing in the room is never described as dead or gone, whatever the
    speaker believed a moment ago (the sighting itself is recorded by the turn's `witness_alive`)."""
    return (tgt.get("type") in ("npc", "pc") and tgt.get("status", "alive") == "alive" and bool(npc.get("loc"))
            and tgt.get("loc") == npc.get("loc") and tgt["id"] != npc["id"])


def _belied(w, npc: dict, cid: str) -> bool:
    """A death or departure claim about someone the speaker can see alive in front of them: not something to pass on."""
    c = w.state.get("claims", {}).get(cid) or {}
    if not (c.get("deed") in ("death", "departed") or c.get("kind") == "loss"):
        return False
    tgt = w.state["entities"].get(c.get("about") or "")
    return bool(tgt) and seen(w, npc, tgt)


def _where(w, npc, target_id, named: bool = True) -> str | None:
    """Where a person or place is, as the speaker knows it. `named` is whether the PC may hear the person's name (they
    have met, or the PC said it): if not, the sentence is built around the role, so masking the name can never turn an
    introduction into "the steward is the steward" (RV6-12)."""
    tgt = w.state["entities"].get(target_id)
    if not tgt:
        return None
    who = tgt["name"] if named or tgt.get("type") != "npc" else f"the {tgt.get('role') or 'stranger'}"
    if tgt.get("type") == "npc" and seen(w, npc, tgt):   # in the room: seen, not hearsay (RV6-10)
        return f"{who} is right here"
    if tgt.get("type") == "npc":
        f = fate_belief(w, npc, tgt)                      # what they believe comes before what is true (CNV-24)
        if f:
            return _fate_line(f, who)
    if tgt.get("type") == "npc" and tgt.get("status", "alive") != "alive":
        # dead or departed: never described as still in post, and told only by someone who could know it
        return f"{who} is gone" if _knows_gone(w, npc, tgt) else None
    if tgt.get("type") == "npc":
        if tgt.get("home_loc") and _settlement(w.region, tgt["home_loc"]) == _settlement(w.region, npc.get("home_loc", "")):
            work = w.state["entities"].get(tgt["home_loc"], {})
            # W1-RC: where someone usually is, not where they are now: the speaker did not see them go anywhere lately
            # (speech.whereabouts_answer), so it is said as what they know, never as a fact about this moment
            if not named:
                return f"{who} is usually at {work.get('name', 'their place')}, as far as they know"
            return f"{tgt['name']} is the {tgt.get('role', 'local')}, usually at {work.get('name', 'their place')}, as far as they know"
        return None
    if tgt.get("type") == "loc":
        a, b = _settlement(w.region, npc.get("loc", "")), _settlement(w.region, target_id)
        if not a or not b:
            return None
        if a["id"] == b["id"]:
            return f"{tgt['name']} is here in {a['name']}, a short walk"
        mins = R.travel_minutes(w.region, a["id"], b["id"], "foot")
        if mins is None:
            return None
        return f"{tgt['name']} is about {round(mins / 60)} hours away on foot"
    return None


# ---------- subjects: what the NPC can actually talk about ----------

def _masked(npc: dict, public: bool) -> bool:
    """The NPC's own display rule hides what they feel here (phase 6): masked in public, or only shown to family."""
    rule = AFF.AF["display"].get(npc.get("psychology", {}).get("shows_emotion", ""), "leaks")
    return rule == "masked" or (rule == "masked_in_public" and public)


def _known_name(w, eid: str | None) -> str:
    e = w.state["entities"].get(eid or "", {})
    if not e:
        return "someone"
    met = e["id"] in w.state.get("names_known", {}).get(w.pc, [])
    if e.get("type") == "npc" and not met:
        return f"the {e.get('role', 'stranger')}"
    return e.get("short") or e["name"]


def _agenda_line(w, npc: dict, rng: random.Random) -> str:
    """One thing from the NPC's own off-screen life: their agenda, their partner, a recent improvement."""
    AL = SR["agenda_lines"]
    opts = []
    ag = npc.get("agenda") or {}
    kind = ag.get("kind")
    if kind in AL:
        tgt = w.state["entities"].get(ag.get("target") or "", {})
        opts.append(AL[kind].format(thing=ag.get("thing", "something"), target=_known_name(w, ag.get("target")) if tgt else "someone"))
    if npc.get("partner") and npc["partner"] in w.state["entities"]:
        opts.append(AL["partner"].format(partner=_known_name(w, npc["partner"])))
    if npc.get("improvements"):
        opts.append(AL["improved"].format(thing=npc["improvements"][-1]))
    return rng.choice(opts) if opts else ""


def _names(e: dict) -> list[str]:
    return [n for n in {e.get("name"), e.get("short"), (e.get("name") or "").split()[0] if e.get("name") else None} if n and len(n) >= 3]


def _mentions(c: dict, eid: str, e: dict) -> bool:
    """The claim is about this person, by them, or names them."""
    deed = c.get("deed") if isinstance(c.get("deed"), dict) else {}
    return eid in (c.get("about"), c.get("by"), deed.get("actor")) or any(
        re.search(rf"\b{re.escape(n)}\b", c.get("statement", "")) for n in _names(e))


def _pick_rumour(w, npc: dict, history: list[dict], rng: random.Random, about_self: bool = False) -> str | None:
    """A claim this NPC holds, is free to repeat, and the PC does not yet hold; the freshest and surest first. Never
    gossip about the listener or what they did (they know it), and none about the speaker unless asked about
    themself (RV5-03)."""
    from . import project
    st = w.state
    told = {c for h in history for c in (h.get("claims") or [])}
    from .world import own_deeds
    theirs = own_deeds(st, w.pc)                          # causal S2 fix: an event claim of the PC's own deed names no one
    skip = {"mystery_truth", "clue", "signal", "faction_word"}
    pc = st["entities"].get(w.pc, {})
    pool = []
    pc_holds = _open_claims(st, w.pc)
    for b in st["beliefs"]:
        if b["holder_id"] != npc["id"] or b["valid_to"] is not None or b.get("stance") == "false":
            continue
        c = st["claims"].get(b["claim_id"])
        if (not c or c["sensitivity"] not in ("public", "local") or c.get("kind") in skip or b["claim_id"] in told
                or b["claim_id"] in pc_holds):
            continue
        if b["claim_id"] in theirs or _mentions(c, w.pc, pc) or (not about_self and _mentions(c, npc["id"], npc)) or _belied(w, npc, b["claim_id"]):
            continue
        pool.append((-b.get("confidence", 0.5), -c.get("seq", 0), b["claim_id"]))
    pool.sort()
    return rng.choice(pool[:3])[2] if pool else None


def _life_line(w, npc: dict) -> str:
    """What anyone could tell of a person's life: an age band and a spouse (RV5-06)."""
    from . import lifecourse as LIFE
    out = ""
    try:
        a = LIFE.age(npc, w.seed, w.now // 1440)
        out = f", {'young' if a < 25 else 'in their middle years' if a < 50 else 'getting on in years'}"
    except Exception:                                      # noqa: BLE001 - an age band is garnish
        pass
    if npc.get("partner") and npc["partner"] in w.state["entities"]:
        out += f", wed to {_known_name(w, npc['partner'])}"
    return out


def _town_talk(w, npc: dict) -> str:
    """What everyone in town can see today (place.today): a festival, market day, the season's work (RV5-06)."""
    from . import place as PL
    loc = npc.get("loc") or npc.get("home_loc") or ""
    try:
        if not PL.known(w.region, loc):
            return ""
        x = PL.today(w.seed, w.region, loc, w.now)
    except Exception:                                      # noqa: BLE001 - town talk is garnish
        return ""
    if x.get("festival"):
        return f"{x['festival']['name']} is on: {x['festival']['text']}"
    return ("it is market day; " if x.get("market_day") else "") + x.get("note", "")


def _ruler_line(w, npc: dict) -> str:
    """Who has the say in this town: the faction with the most influence here, as anyone local knows it (RV5-06)."""
    from . import factions as FAC
    from .world import _settlement as town_of
    town = town_of(w.region, npc.get("home_loc") or npc.get("loc"))
    best = []
    for fid, f in w.state["entities"].items():
        if f.get("type") != "faction" or f.get("status", "active") != "active":
            continue
        inf = (FAC.defaults(f, w.seed).get("influence") or {}).get(town, 0) or (
            FAC.FR["start_influence"] if town_of(w.region, f.get("home_loc") or "") == town else 0)
        if inf > 0:
            best.append((-inf, f["name"]))
    if best:
        best.sort()
        return f"says {best[0][1]} has the most say here" + (f", with {best[1][1]} close behind" if len(best) > 1 else "")
    return "says no one guild or band holds the town; folk settle things among themselves"


def _opinion(w, npc: dict, tgt: dict, text: str, named: bool = True) -> str:
    rel = w.state["relationships"].get(f"{npc['id']}|{tgt['id']}")
    where = _where(w, npc, tgt["id"], named)
    work = w.state["entities"].get(tgt.get("home_loc") or "", {}).get("name")
    if where and (seen(w, npc, tgt) or fate_belief(w, npc, tgt) or tgt.get("status", "alive") != "alive" or not work):
        known = where
    elif where:                                           # a description, never "knows them only as X is the Y" (RV6-12)
        known = f"knows them only as the {tgt.get('role') or 'local'}, usually at {work}"
    else:
        known = f"knows {tgt['name'] if named else 'them'} only by name"
    if not rel or not (rel.get("trust") or rel.get("affection")):
        return f"{known}; has no firm opinion to give"
    mood = "thinks well of them" if (rel.get("trust", 0) + rel.get("affection", 0)) > 0 else "thinks poorly of them"
    return f"{known}; {mood}, and says so in their own way"


def behaviour(w, emotion: str, target: str | None = None) -> str:
    """LIT-05: a feeling as what the person does ("speaks of the loss only as far as the question goes"), never as
    its name and strength ("strong grief"), which the narrator is told not to write."""
    FB = SR["feeling_behaviour"]
    who = _known_name(w, target) if target and target != w.pc else ("the PC" if target == w.pc else "the loss")
    return FB.get(emotion, FB["_default"]).format(who=who)


def _mood(env: dict) -> dict:
    """The shown part of a feeling envelope, worded for the model as manner (LIT-05): an open feeling as what the
    person does, a hidden one as how it leaks; never the feeling's name with a strength word."""
    m = {k: v for k, v in env.items() if k in ("shown", "tendency", "conflicted") and v}
    if m.get("shown"):
        out = []
        for x in m["shown"]:
            hidden = x.endswith("they are trying to hide")
            e = x.replace(" they are trying to hide", "").split()[-1]
            line = SR["masked_behaviour"].get(e) if hidden else SR["feeling_behaviour"].get(e, "").format(who="the loss")
            line = line or SR["feeling_behaviour"]["_default"]
            if line not in out:
                out.append(line)
        m["shown"] = out
    return m


QKIND_RES = {k: re.compile(v, re.I) for k, v in SR["question_kinds"].items() if not k.startswith("_")}
WHO_RE = re.compile(r"\b(?:who(?:'s|\s+is|\s+was|\s+are)?|what(?:'s|\s+is)\s+(?:his|her|their)\s+name|name)\b", re.I)


def topic_key(topic: dict | None, said: str) -> str:
    """The loop key (CNV-09): an entity is keyed with what is asked about it, so "who is she", "where does she live" and
    "is she honest" are three questions; the same question asked again is the same key."""
    if not topic:
        return _question_key(said)
    low = said.lower()
    kind = next((k for k, rx in QKIND_RES.items() if rx.search(low)), None)
    if topic["kind"] in ("npc", "loc", "faction", "goods"):
        return f"{topic['id']}#{kind or 'about'}"
    if topic["kind"] in ("self", "subject"):              # "tell me about yourself", "how long have you lived here?" and "do you
        return f"{topic['id']}#{kind or _question_key(said)[2:] or 'about'}"   # have family?" are three questions (RV6-15)
    return topic["id"]


def _question_key(text: str) -> str:
    """Loop key for a question with no entity topic: the same words again are a repeat, a new question is not."""
    stems = sorted({_stem(x) for x in P.content_words(text) if len(x) >= 4})
    return ("q:" + ".".join(stems[:6]))[:80]


def _clean_memories(lines: list[str]) -> list[str]:
    """Memories that are the NPC's own and say something: no type-only summaries, no secrets named in passing."""
    out = []
    for line in lines:
        body = (line.split(": ", 1)[1] if ": " in line else line).strip()
        low = body.lower()
        if len(body.split()) < 3 or re.search(r"\bsomeone knows\b|\b(?:carries|holds|keeps|has) (?:a )?secret\b", low):
            continue
        out.append(line)
    return out


def _subject_answer(w, npc: dict, subj: str, text: str, history: list[dict], env_all: dict, public: bool, rng: random.Random,
                    role: str, work: str) -> tuple[str, str, list[str]]:
    """(act, say, claims) for a subject the player raised: news, the town, feelings, wants, how they have been."""
    st = w.state
    reason = _dont_know_reason(w, npc)                    # from their traits, never drawn at random (HUM-03, R6B)
    felt = AFF.felt(st, npc["id"], w.now, None)
    strong = [f for f in felt if f[1] >= AFF.AF["nudge_at"]]
    masked = _masked(npc, public)
    if subj == "reputation":                              # from what this person has heard of the PC (RV5-06)
        from . import portrait as POR
        words = [POR.PR["deed_words"].get(x, x.replace("_", " ")) for x in POR.heard(st, w.region, npc["id"], w.pc, w.now)][:2]
        return "answer", (f"has heard you {' and '.join(words)}" if words else "has heard nothing said of the PC, good or bad"), []
    if subj == "ruler":
        return "answer", _ruler_line(w, npc), []
    if subj == "weather":
        from . import calendar as cal
        wx = cal.weather(w.seed, cal.day(w.now))
        return "answer", f"remarks on the weather as anyone here would: {wx['state']}, about {wx.get('temp_c', '?')} degrees", []
    if subj in ("rumour", "town"):
        cid = _pick_rumour(w, npc, history, rng)
        if cid:
            from .codex import mask_names                 # names the PC has not met go by what they are (RV5-03)
            said = mask_names(st["claims"][cid]["statement"], st, st.get("names_known", {}).get(w.pc, ()), w.pc)
            from .consequence import label                # causal S2: as the speaker holds it, never by the hidden truth
            mine = next((b for b in st["beliefs"] if b["holder_id"] == npc["id"] and b["claim_id"] == cid and b["valid_to"] is None), {})
            how = label(st["claims"][cid], mine.get("source_kind"), mine.get("confidence"))
            lead = SR["rumour_leads"].get(how, SR["rumour_leads"]["alleged"])
            return "share_rumour", f"{lead}: {said}", [cid]
        own = _agenda_line(w, npc, rng)                   # nothing to pass on, but their own life is news (RV5-06)
        if own:
            return "answer", f"has heard nothing new to pass on; as for themself, {own}", []
        common = _town_talk(w, npc)
        if common:
            return "answer", f"has heard nothing new to pass on, only what everyone here knows: {common}", []
        return "dont_know", f"has heard nothing new to pass on; {reason}", []
    if subj in ("feelings", "want", "doings") and AFRAID_RE.search(text):
        fears = npc.get("psychology", {}).get("fears", [])
        if fears and "being found out" not in fears[:1]:
            return "answer", f"admits a fear of {SR['fear_lines'].get(fears[0], fears[0])}", []
        if fears:
            return "deflect", "changes the subject rather than say what frightens them", []
        return "answer", "says nothing in particular frightens them", []
    if subj == "feelings":
        if strong:
            e, i, tgt = strong[0]
            if masked:
                return "deflect", f"says they are well enough and will not say more; {SR['masked_behaviour'].get(e, 'keeps it to themself')}", []
            return "answer", behaviour(w, e, tgt), []          # LIT-05: what they do, never the feeling's name or strength
        return "answer", "says there is nothing in particular on their mind", []
    if subj == "want":
        goals = [g for g in PSY.goals(npc, st) if g["kind"] != "keep_secret" and g["kind"] in SR["goal_lines"]]
        goals.sort(key=lambda g: (-g["weight"], g["kind"]))
        pick = rng.choice(goals[:2]) if goals else None
        line = SR["goal_lines"][pick["kind"]] if pick else "to get through the day"
        extra = _agenda_line(w, npc, rng)
        return "answer", f"wants {line}" + (f"; right now {extra}" if extra else ""), []
    if subj == "doings":
        line = _agenda_line(w, npc, rng)
        base = line or f"has been about the usual work, the {role} at {work}"
        if strong and not masked:
            base += f"; lately {behaviour(w, strong[0][0], strong[0][2])}"
        return "answer", base, []
    if subj == "hiding":
        return "answer", "says they have nothing to hide and means it", []
    if subj == "recap_last":
        mine = [h for h in history if h["speaker"] == npc["id"] and h.get("text")]
        if mine:
            return "answer", f"repeats the gist of what they said a moment ago: {mine[-1]['text'][:140]}", []
        return "dont_know", "has not said anything yet worth repeating", []
    if subj == "recap_first":
        pcs = [h for h in history if h["speaker"] == w.pc and h.get("text")]
        if pcs:
            return "answer", f"recalls that the PC first asked: {pcs[0]['text'][:140]}", []
        return "dont_know", "does not recall how the talk began", []
    return "dont_know", f"has no view on that; {reason}", []


# ---------- the plan ----------

PRAGMATIC_ACTS = ("tease", "joke", "warning", "news", "invitation")


_PRAG_KIND = {"does not care for the familiarity from someone they hardly know, and lets it show": "prag.tease_cold",
              "takes the jibe with a wry look, not yet sure how it was meant": "prag.tease_wry",
              "is in no mood for jokes from the PC": "prag.joke_cold", "gives the joke a dry half-smile": "prag.joke_dry",
              "laughs at the joke and caps it with one of their own": "capped",
              "takes note of the warning, and wonders what the PC gains by giving it": "prag.warning_wary",
              "is glad to hear it": "prag.news_good", "takes in the news with interest": "prag.news",
              "will not go anywhere with the PC": "invite_hostile"}


def pragmatic_reply(w, npc: dict, p_act: str, said: str, stn, history: list[dict]) -> tuple[str, str]:
    """(act, say) for a joke, a tease, a warning, news or an invitation (MA-022), decided by the listener: the pair's
    conventions (relationships.conventions: a banter licence, formality), their stance toward the PC and their traits.
    Words only: nothing here binds, pays or changes canon; an invitation accepted is a wish said, nothing arranged. The
    banter and laugh acts the reply is recorded with are what a later licence reads (joking answered in kind)."""
    from . import interpret as IP
    from . import personality as PER
    from . import relationships as REL
    conv = REL.conventions(w.state, npc["id"], w.pc, history)
    tr = PER.traits(npc, w.seed)
    cold = stn.tone in ("cool", "hostile") or bool(stn.grudge)
    merry = tr.get("warmth", 0) + tr.get("sociability", 0) >= 1
    if p_act == "tease":
        if conv["licence"]:
            return "banter", "gives the teasing back in kind, fondly; it is an old game between them"
        if cold or conv["formality"] == "formal" or tr.get("pride", 0) >= 1:
            return "acknowledge", "does not care for the familiarity from someone they hardly know, and lets it show"
        return "acknowledge", "takes the jibe with a wry look, not yet sure how it was meant"
    if p_act == "joke":
        if cold:
            return "acknowledge", "is in no mood for jokes from the PC"
        if conv["licence"]:
            return "laugh", "laughs at the joke and caps it with one of their own"
        return ("laugh", "laughs at the joke") if merry else ("acknowledge", "gives the joke a dry half-smile")
    if p_act == "warning":
        if cold or npc.get("psychology", {}).get("slant") == "suspicious":
            return "acknowledge", "takes note of the warning, and wonders what the PC gains by giving it"
        return "thank", "takes the warning seriously and thanks the PC for it"
    if p_act == "news":
        mood = IP.speech_acts(said).news
        if mood == "bad":
            return "concern", "is troubled by the news and asks to hear the rest of it"
        if mood == "good":
            return "acknowledge", "is glad to hear it"
        return "acknowledge", "takes in the news with interest"
    # an invitation: accepted in words by someone warm toward the PC, declined by the rest; nothing is arranged
    if stn.tone == "hostile" or conv["hostile"]:
        return "refuse", "will not go anywhere with the PC"
    if conv["licence"] or stn.tone == "warm":
        return "accept_invitation", "says they would like that; nothing is arranged until it happens"
    return "decline_invitation", "declines politely; they hardly know the PC"


def plan(w, npc_id: str, player_text: str, speech: str | None, turn: int, history: list[dict], reading=None,
         query=None) -> SpeechPlan:
    """Decide the NPC's act and content. `history` is the recent utterances between this NPC and the PC,
    oldest first: [{speaker, act, topic, text, claims}]. `reading` is the turn's validated Interpretation
    (runtime/interpret.py): the act, what is requested, what is asserted and which offer is accepted come from it,
    never from keywords in the words (R7 BEH7-01, AGN7-01, INT7-02). Without one, the words are read as said."""
    from . import interpret as IP
    npc = w.state["entities"][npc_id]
    said = speech or player_text
    if reading is None:
        reading = IP.read_words(w, said, npc_id)
    rep = WILL.repair(said)                               # CNV-07: "no, I meant X" asks about X, not the misheard thing
    focus = rep[1] if rep and rep[0] in ("meant", "restart") and rep[1] else said
    names_here = _address_words(w)
    opened = IP._open_words(focus, names_here) if query is None and focus else focus
    if opened and opened.strip('"') != focus.strip().strip('"') and len(re.findall(r"[A-Za-z']+", opened)) >= 2:
        focus = opened                                    # "Hey Gan, remember what I said?": the greeting and the name only open
    fread = reading if focus == said else IP.read_words(w, focus, npc_id)   # the line; the rest is what it says (conv3)
    qf = IP.question_frame(focus, names_here) if query is None and focus else IP.QFrame()
    p_act = "ask_memory" if query is not None else IP.p_act(fread)   # a structured MemoryQuery is a question about the past (MEM7)
    if qf.question and p_act in ("statement", "greet"):   # an unmarked or embedded question is still a question (conv3)
        p_act = "question"
    if rep and rep[0] == "meant" and p_act == "statement":
        p_act = "question"
    tops = sorted(topics(focus, w, npc, history), key=lambda t: t["kind"] not in ("secret", "secret_other"))
    topic = tops[0] if tops else None
    # a threat or a veiled one never opens a secret (R6C routes hints here), and neither does a sitting that held one or
    # a speaker who is afraid of the PC: coercion belongs to the whole sitting, not to the line (RV6-04)
    coerced = p_act == "threat" or (IP.primary(fread) is not None and IP.primary(fread).threat_mode == "veiled") \
        or WILL.coerced(w, npc_id, history)
    trust = trust_toward(w, npc_id, w.pc)
    allowed = set(w.state.get("names_known", {}).get(w.pc, ())) | {t["id"] for t in tops if t.get("named")}   # names the PC may hear
    # RV6-03: the lines already in the plan's `recent` are not a memory of them (the PC's own questions never are)
    conv_seqs = {h["seq"] for h in history[-SR["history_lines"]:] if h.get("seq") is not None}
    known_name = w.met(npc_id)
    suspicious = npc.get("psychology", {}).get("slant") == "suspicious"
    rng = random.Random(f"{w.seed}:speech:{npc_id}:{turn}")
    role = npc.get("role", "local")
    work = w.state["entities"].get(npc.get("home_loc", ""), {}).get("name", "here")
    act, say, claims, introduce = "acknowledge", "", [], False
    fallback_q = False
    decision, plan_events, denied, offer = None, [], [], None
    slots: dict = {}                                      # the act's content, typed, for the realiser (voice.realise)
    # the speaker's memories, as events: answers and `remembers` share them. Asked to remember, the premise is tested
    # against a deeper packet, and the lines of this talk that the answer may not use (RV6-03) do not crowd it out
    pm_said = premise(said, w, npc_id) if query is None and said else None     # the people a question names, by id (R7-F1)
    if p_act in WILL.COURTESY + ("greet", "farewell") and pm_said is not None and pm_said.people and said.rstrip().endswith("?") \
            and ASKED_OTHERS_RE.match(said.strip()):      # "did you hear me apologise to Ola?": a question about a courtesy
        p_act = "question"                                # done to someone the line names, not one done to the listener (W1-RC2)
    past_q =bool(PAST_RE.search(said)) or (pm_said is not None and asks_past_of(pm_said, said))
    asked_past = p_act == "ask_memory" or past_q
    pk = _packet(w, npc_id, said, MA["k"] * (2 if asked_past else 1) + (len(conv_seqs) if asked_past else 0))
    mem_pool = pk                                         # and against everything they know: their own remembered moments, by
    if pk is not None and (asked_past or query is not None):   # class, and what they have heard (RF1b, MEM7-01), with the people
        named = [i for ids in (pm_said.people.values() if pm_said else ()) for i in sorted(ids)]   # it names (R7-F1)
        mem_pool = knowledge_pool(w, npc_id, pk, query, named)
        if conv_seqs:                                     # RV6-03 for the PC's own telling: a claim the PC made in this talk is
            first = min(conv_seqs)                        # the line itself, in `recent`, not a memory of it (MA-020)
            now_told = {cid for cid, c in w.state.get("claims", {}).items()
                        if c.get("kind") == "pc_said" and c.get("by") == w.pc and c.get("seq", -1) >= first}
            mem_pool = [e for e in mem_pool if getattr(e, "claim", "") not in now_told]
    answer_ev, mem_ans = None, None
    from . import personality as PER
    from . import social as SOC

    from . import relationships as REL
    from . import portrait as POR                         # the code-written behaviour toward the PC, as on the reference sheet (B3)
    por = w.portrait(npc_id) if getattr(w, "portrait", None) else POR.describe(w.state, npc_id, w.pc, None, w.region)
    caught = SOC.caught_lie(w, npc_id, said)
    here = w.state["entities"].get(npc.get("loc", ""), {})
    public = len(w.present()) > 1 or bool(set(here.get("tags", [])) & set(SR["public_tags"]))
    env = AFF.envelope(w.state, npc_id, w.now, w.pc, public)          # feelings toward the PC: these drive decisions
    env_all = AFF.envelope(w.state, npc_id, w.now, None, public)      # every feeling, grief for the dead included: this is what shows
    masked = _masked(npc, public)
    stn = WILL.stance(w, npc, por)                        # one relationship-and-affect summary: act, mood and feelings agree (PIPE-08)
    WR = SR["willing"]
    subtext, style_cap, leave_reason = "", 1.0, ""
    if caught:
        act, say = "doubt", f"knows that is not true: {caught}"
    elif rep and (rep[0] in ("misread", "drop") or (rep[0] == "restart" and not rep[1])):
        act, say = "acknowledge", WR["repair_say"][rep[0]]
    elif p_act not in ("apology", "farewell", "condolence", "question", "ask_where", "ask_price", "ask_name", "ask_memory") \
            and not (qf.question if qf is not None else False) and _afraid_of_pc(w, npc_id):   # questions keep their own path,
                                                          # which already weighs fear in what is told (RV6-04, the memory routes)
        ex = VO.expression(npc, w, "fear", public=public, masked=masked, threat=True)   # they saw what the PC did: the timid
        act, say = ex["act"], ex["say"]                   # placate or go quiet, the brave hold their ground (HUM-11's reading)
        leave_reason = "hostility" if act == "leave" else ""
    elif p_act == "insult":
        hot = WR["heat"].get(str(min(3, WILL.heat(w, history, p_act))))     # CNV-11: an argument escalates
        ex = VO.expression(npc, w, "anger", public=public, masked=masked)     # HUM-11: temper and pride shape the rebuke
        if hot:
            act, say = hot
            leave_reason = "hostility" if act in ("leave", "refuse") else ""
        else:
            act = ex.get("act") or "rebuke"                  # R7 BEH7-03/INV-14: the withdrawn stop answering, the rest rebuke
            say = "takes offence and makes clear who they are" if SOC.rank(npc) >= 2 else ex.get("say") or "takes offence at being insulted"
            slots = {"for": act, "kind": "rank"} if SOC.rank(npc) >= 2 else {}
            leave_reason = "hostility" if act == "refuse" else ""
            style_cap = SR["expression"]["anger"]["styles"].get(ex.get("style"), {}).get("cap", 1.0)
    elif p_act == "flattery":
        act, say = "acknowledge", ("is pleased by the praise" if PER.traits(npc, w.seed)["pride"] >= 1 else "brushes the praise aside")
        slots = {"for": act, "kind": "flattery.pleased" if PER.traits(npc, w.seed)["pride"] >= 1 else "flattery.brush"}
    elif p_act == "greet":
        act, say = "greet", "returns the greeting"
        if por["stage"] != "stranger":                    # stage-aware: a customer, an estranged friend, kin each greet differently
            say = re.sub(r"\byou\b", "the PC", por["greet"])
            if w.pc not in w.state.get("names_known", {}).get(npc_id, []):
                say = say.replace(", by name", "")        # a name the PC never gave is not used
        warmth = _greet_warmth(w, npc_id)                 # what they remember of the PC shows in the greeting (MA-021)
        if warmth:
            slots = {"for": act, "kind": warmth}
        if not known_name and trust >= SR["trust_to_introduce"] and not suspicious and WILL.willing(stn, "introduce") and warmth != "cold":
            act, introduce, say = "introduce", True, f"greets back and gives their name, {npc.get('short') or npc['name']}"
    elif qf.question and query is None and p_act not in ("ask_name",) and not MY_ROOM_RE.search(said) and (fa := frame_answer(w, npc, qf, coerced, history)) is not None:
        act, say, denied, answer_ev, mem_ans = fa          # who told them, what the PC said, a fact about the PC, someone else's
    elif p_act == "ask_name":                             # knowledge, a premise taken for granted: by structure (conv3 phase 1)
        if known_name:                                    # asked again: a reminder, not a new first meeting
            act, say = "acknowledge", f"reminds the PC of their name, {npc.get('short') or npc['name']}, as before"
            slots = {"for": act, "kind": "remind_name", "name": npc.get("short") or npc["name"]}
        elif trust >= SR["trust_to_introduce"] and not (suspicious and trust <= 0):
            act, introduce, say = "introduce", True, f"their name is {npc['name']}; they are the {role} at {work}"
            slots = {"for": act, "kind": "with_role"}
        else:
            act, say = "deflect", "does not give a name yet"
    elif p_act == "ask_memory" and not (topic and topic["id"] in ("subj:recap_first", "subj:recap_last")):   # recaps outrank (RV5-12)
        if pk is not None:                                # PIPE-01: the answer is an event (or a claim) the speaker knows, chosen by id
            act, say, denied, answer_ev, mem_ans = answer_memory(w, npc, said, mem_pool, conv_seqs, coerced, query)
            if query is None and PC_SAID_RE.search(said) and confided_asked(said) \
                    and (told := _told_by_pc(w, npc_id, said, latest=True)) and CONFIDENCE_RE.search(told[1]):
                from .contracts import MemoryAnswer       # "can you recall what I admitted?": the confidence itself (conv2 F4)
                act, say, denied, answer_ev = "answer", f"has heard: {_the_pc(w, npc_id, told[1])}; the PC told them", [], None
                mem_ans = MemoryAnswer("heard", None, told[0], "told", w.pc, 1.0)
            pm = premise_of(query, w, npc_id) if query is not None else premise(said, w, npc_id)
            just = next((h for h in reversed(history[-SR["history_lines"]:]) if h["speaker"] == w.pc and h.get("act") not in _QUESTION_ACTS
                         and pm.content and pm.content & _stems(h.get("text") or "")), None) if act == "dont_know" else None
            if just:                                      # said a moment ago: it is in `recent`, and the NPC heard it
                act, say = "answer", f"recalls what the PC said just now: {just['text'][:140]}"
                if isinstance(just.get("seq"), int):
                    from .contracts import MemoryAnswer
                    mem_ans = MemoryAnswer("recalls_now", just["seq"], None, "conversation")
            elif act == "dont_know" and PC_SAID_RE.search(said) and (told := _told_by_pc(w, npc_id, said, latest=True)):
                from .contracts import MemoryAnswer               # "do you remember what I told you?": what the PC told them (MA-020)
                act, say = "answer", f"has heard: {_the_pc(w, npc_id, told[1])}; the PC told them"
                mem_ans = MemoryAnswer("heard", None, told[0], "told", w.pc, 1.0)
            elif act == "dont_know" and not (pm.groups or pm.nouns or pm.content or pm.goods) and any(h["speaker"] == w.pc for h in history):
                act, say = "answer", "knows the PC only from this talk just now, nothing from before"   # "do you remember me?" mid-talk
        else:
            mem = _relevant_memory(w.recall(npc_id, said, [w.pc], 2) if w.recall else [], said)
            act, say = ("answer", "remembers: " + mem[0].split(": ", 1)[1]) if mem else ("dont_know", "does not remember anything like that")
    elif p_act == "farewell":
        act, say = "farewell", "says goodbye"
    elif p_act == "condolence":                           # NPC-11: a kindness about a loss, received by whoever grieves
        grieving = [f for f in AFF.felt(w.state, npc_id, w.now, None) if f[0] == "grief" and f[1] >= AFF.AF["nudge_at"]]
        slots = {"for": "accept_comfort", "kind": "grieving" if grieving else ""}
        act, say = ("accept_comfort", "accepts the sympathy quietly; the loss is recent and raw" if grieving
                    else "thanks the PC for the thought but has no loss to speak of just now")
    elif p_act == "forgive":
        held = [f for f in AFF.felt(w.state, npc_id, w.now, w.pc) if f[0] in ("anger", "resentment", "shame") and f[1] >= AFF.AF["nudge_at"] and f[2] == w.pc]
        if POR.wronged(w.state, npc_id, w.pc):            # PIPE-02: forgiven for what they did to the PC, not for a grudge
            tr_ = PER.traits(npc, w.seed)
            act, say = "receive_forgiveness", SR["wronged"]["forgive_proud" if tr_.get("pride", 0) >= 1 and tr_.get("honesty", 0) < 1 else "forgive_honest"]
        else:
            act, say = ("receive_forgiveness", "is moved, and some of the old bitterness eases" if held else SR["wronged"]["forgive_nothing"])
            slots = {"for": act, "kind": "moved" if held else "forgive_nothing"}
    elif p_act == "apology":                              # CNV-11: an apology lands, or has been heard already
        act, say = "acknowledge", WILL.apology_reply(w, npc_id, history, stn)
    elif p_act == "thanks":
        act, say = "acknowledge", "accepts it briefly"
    elif p_act == "threat":
        if npc.get("psychology", {}).get("slant") in ("suspicious", "bitter"):     # a threat angers these (affect.appraise)
            act, say = "warn", "answers the threat in character; does not give in just because they were threatened"
        else:                                             # HUM-11: the timid placate or go quiet, the brave hold their ground
            ex = VO.expression(npc, w, "fear", public=public, masked=masked, threat=True)
            act, say = ex["act"], ex["say"]
            leave_reason = "hostility" if act == "leave" else ""
    elif reading.accepts and (acc := accept_offer(w, npc_id, reading.accepts)):   # an explicit yes to a code-made offer of an
        act, say, plan_events, decision = acc             # earlier turn, by its id: the only way talk commits the PC (AGN7-03)
    elif IP.asserts(fread) and FAC.expose(w, npc_id, said):   # telling an outsider about a faction's scheme (phase 43): the PC's own
        act, say, plan_events = FAC.expose(w, npc_id, said)   # assertion, never a question, a denial or a hypothetical
    elif LANG.lesson(w, npc_id, said):                     # a paid lesson in a tongue (phase 42): terms now, paid on a yes
        act, say, plan_events = LANG.lesson(w, npc_id, said)
        if any(e.get("kind") == "transfer" for e in plan_events):
            act, say, offer = "offer_terms", f"offers terms: {say}; a yes from the PC agrees to them, and nothing is agreed until then", \
                _offer(w, npc_id, turn, "lesson", said=said)
            plan_events = []
    elif LANG.explain_custom(w, npc_id, said):             # asking about the ways here (phase 42)
        act, say, plan_events, claims = LANG.explain_custom(w, npc_id, said)
    elif WATCH.respond(w, npc_id, said):                   # answering the watch (phase 39): pay, argue, bribe or refuse
        act, say, plan_events = WATCH.respond(w, npc_id, said)
        if any(e.get("kind") == "transfer" and (e.get("payload") or {}).get("from") == w.pc for e in plan_events):
            act, say, offer = "offer_terms", f"names the terms: {say}; a yes from the PC agrees to them, and nothing changes hands until then", \
                _offer(w, npc_id, turn, "watch", said=said)  # coin leaves the PC only on a yes or an explicit payment (AGN7-03)
            plan_events = []
    elif IP.asserts(fread) and WATCH.report(w, npc_id, said):   # reporting a crime (phase 39): only as the PC's own assertion,
        act, say, plan_events = WATCH.report(w, npc_id, said)   # never a negated, hypothetical or questioning line (AGN7-10)
    elif MYS.accused_in(w, npc_id, said):                  # an accusation in a mystery (phase 34): code weighs the evidence
        tid, accused = MYS.accused_in(w, npc_id, said)
        verdict = MYS.judge(w, npc_id, tid, accused)
        act, say, plan_events = f"verdict_{verdict['verdict']}", verdict["say"], verdict["events"]
    elif MYS.shareable_clue(w.state, npc_id, w.pc, said):   # what they know about the crime, when asked
        cid = MYS.shareable_clue(w.state, npc_id, w.pc, said)
        act, say, claims = "share_clue", f"tells what they know: {w.state['claims'][cid]['statement']}", [cid]
    elif EMG.WORK_RE.search(said):
        o = EMG.offer(w, npc_id)
        if o:
            src = w.state["entities"][EMG.need_of(w.state, npc_id)["sources"][0]]
            where = w.state["entities"].get(src.get("loc", ""), {}).get("name", "elsewhere")
            act, say = "offer_errand", (f"asks the PC to bring {o['qty']} {o['itype'].replace('_', ' ')} within {o['due_days']} days and will pay "
                                        f"{o['reward']} copper; {where} is where they could be had")
            offer = o | {"id": offer_id(turn, npc_id), "offer_kind": "errand", "turn": turn}
            slots = {"for": act, "where": where}
        else:
            act, say = "acknowledge", "has nothing they need from the PC just now"
            slots = {"for": act, "kind": "no_work"}
    elif (req := IP.requested(fread)) and not ASKED_PAST_RE.match(said.strip()):
        kind, item, qty = req                             # a request with an identified object, by the reading (BEH7-01);
        if kind == "buy":                                 # what the PC offers: a single carried thing the words name, else goods
            from . import intent as I0
            from . import outcomes as OUTC0
            g_item, g_qty = I0.goods(said.lower())
            item, qty = (OUTC0.offered_item(w, said), 1) if OUTC0.carried_item(w, said) else (g_item, g_qty or 1)
        sitting = PSY.sitting_key(w, history)             # ("did you lend me money?" asks about the past, not for a loan)
        if kind == "help" and INTRO_RE.search(said):      # "introduce me": a person they really know, or an honest no
            act, say, slots = _referral(w, npc, allowed, said)
            d = None
        elif kind == "help" and _vague_favour(said):      # a favour with nothing named is asked about, not agreed to
            act, say, slots = "acknowledge", "asks what the favour is before they say anything", {"for": "acknowledge", "kind": "favour_what"}
            d = None
        else:
            d = PSY.decide(w, npc_id, kind, item, qty, sitting=sitting)   # one draw per sitting and kind (R7 BEH7-05)
        from . import mechanics as M
        if d is None:
            pass
        else:
            M.standing_terms(w, npc_id, d)                # the terms a seller who remembers the PC would set (MA-021)
            act, say, decision, plan_events = "decide", d.say, d.to_dict(), d.events
        if d is not None and d.choice == "accept" and kind in IP.IR["pc_cost_requests"]:    # what it costs or binds the PC: terms now, done on a yes
            act, say, plan_events = "offer_terms", f"offers terms: {d.say}; a yes from the PC agrees to them, and nothing is agreed until then", []
            slots = {"for": act, **_terms_slots(w, npc, kind, d)}
            offer = _offer(w, npc_id, turn, f"decide:{kind}", kind=kind, item=d.item, qty=d.qty, sitting=sitting)
    elif FEELING_RE.search(said) and stn.tone != "hostile" and not QUESTION_MARK_RE.search(said):
        act, say = "comfort", "offers the PC, who is low, a few kind words"   # "I miss my mom": a kind word, not "another time"
        slots = {"for": act}
    elif p_act in PRAGMATIC_ACTS:                         # MA-022: a joke, a tease, a warning, news or an invitation is answered as
        act, say = pragmatic_reply(w, npc, p_act, focus, stn, history)   # what it is, before any topic its words name
        slots = {"for": act, "kind": _PRAG_KIND.get(say, "")}   # the reply's typed variant, for the realiser
    elif topic and topic["kind"] in ("secret", "secret_other") and coerced:
        act, say = ("refuse" if suspicious or PER.traits(npc, w.seed)["assertiveness"] >= 0 else "deflect"), WR["coerced_say"]   # never a reveal
    elif p_act == "question" and PC_SAID_RE.search(focus) and confided_asked(focus) \
            and (told := _told_by_pc(w, npc_id, focus, latest=True)) and CONFIDENCE_RE.search(told[1]):
        from .contracts import MemoryAnswer               # "what did I confess to you?": the confidence, before any other memory
        act, say = "answer", f"has heard: {_the_pc(w, npc_id, told[1])}; the PC told them"   # of the PC's words (conv2 F4)
        mem_ans = MemoryAnswer("heard", None, told[0], "told", w.pc, 1.0)
    elif (pk is not None and (p_act in ("question", "ask_where", "ask_price", "request") or (p_act == "statement" and focus.rstrip().endswith("?")))
          and not (topic and (topic["kind"] in ("secret", "secret_other", "self")
                              or (topic["kind"] == "subject" and topic["id"] not in ("subj:recap_first", "subj:recap_last", "subj:reputation"))))
          and (free := free_answer(w, npc, focus, tops, conv_seqs, coerced, history))):
        act, say, denied, answer_ev, mem_ans = free     # W1-RC: a question in plain words, answered from what they know
    elif (pk is not None and past_q and p_act in ("question", "statement", "request")
          and not (topic and topic["kind"] in ("secret", "secret_other", "goods", "subject", "self"))
          and ((past := memory_answer(w, npc_id, said, mem_pool, strict=True, exclude=conv_seqs, past=past_q))
               or asserts_event(said, pm_said))):
        if past:                                          # "did you tell anyone?": what happened, by event (PIPE-01)
            act, say, denied, answer_ev = _from_memory(w, npc, past, coerced)
            say = _the_pc(w, npc_id, say)                 # said to the PC (W1-RC2)
            mem_ans = answer_of(past, act if answer_ev is not None else "deflect")
        else:                                             # "did you lend me money?" when no such loan happened (RV6-02)
            act, say = "dont_know", "does not remember anything like that"
            mem_ans = answer_of(None, "dont_know")
    elif topic and topic["kind"] == "secret":
        confide = WILL.can_confide(w, npc_id, SR["trust_to_reveal_secret"], coerced, w.state["claims"].get(topic["id"]))[0]   # HUM-04: earned trust (for this person and secret), a warm bond, no live grudge
        if topic.get("probe") and confide:                # a friend owns to it, but says what only when asked about it
            act, say = ("not_here", SOC.SO["private_hint"]) if SOC.public(w, npc_id) else ("deflect", "owns that something weighs on them, but does not say what")
        elif confide and SOC.public(w, npc_id):
            act, say = "not_here", SOC.SO["private_hint"]
        elif confide:
            c = next(c for c in w.claims if c["id"] == topic["id"])
            act, say, claims = "reveal", f"admits: {c['statement']}", [c["id"]]
        elif SOC.will_lie(npc, PER.traits(npc, w.seed)):
            act, say, denied = "deny", "denies there is anything to tell", [topic["id"]]
        else:
            act, say = ("refuse" if suspicious else "deflect"), "will not talk about that"
    elif topic and topic["kind"] == "secret_other":
        subject = next((c.get("about") for c in w.claims if c["id"] == topic["id"]), None)
        if subject and REL.loyalty(w.state, npc_id, subject) >= REL.RL["loyalty_protects_at"]:
            act, say = "refuse", "will not betray someone close to them"
            slots = {"for": act, "kind": "loyal"}
        elif WILL.can_confide(w, npc_id, SR["trust_to_reveal_other"], coerced, w.state["claims"].get(topic["id"]))[0]:
            c = next(c for c in w.claims if c["id"] == topic["id"])
            act, say, claims = "reveal", f"admits: {c['statement']}", [c["id"]]
        else:
            act, say = "deflect", "would rather not spread what they know about someone else"
    elif TIME_RE.search(said):                            # "what time is it?": the hour of the day as people keep it, from the calendar
        from . import calendar as _cal
        d_ = _cal.date(w.now)
        if re.search(r"\bday|date\b", said, re.I) and not re.search(r"\btime\b", said, re.I):
            act, say = "answer", f"it is {d_['weekday']}, the {d_['dom']} of {d_['month_name']}"
        else:
            act, say = "answer", f"it is {d_['part']} by the look of the light, {d_['weekday']}"
        slots = {"for": act}
    elif NAME_OF_PC_RE.search(said):                      # "do you know my name?": they do, or have not been told
        pc_ = w.ent(w.pc)
        if w.pc in w.state.get("names_known", {}).get(npc_id, ()):
            act, say = "answer", f"knows the PC as {pc_.get('short') or pc_['name']}"
        else:
            act, say = "answer", "has not been told the PC's name"
        slots = {"for": act}
    elif WHERE_TO_DO_RE.search(said) and not (p_act == "ask_price" or HOW_MUCH_RE.search(said) or REFER_RE.search(said)):
        act, say = "dont_know", "knows of no place for that offhand"   # "somewhere I could bake bread?": a place, never a price
        slots = {"for": act}
    elif REFER_RE.search(said):                           # "who should I talk to about work?": someone they know, or no one
        act, say, slots = _referral(w, npc, allowed, said)
    elif LODGING_RE.search(said) and not (p_act == "ask_price" or HOW_MUCH_RE.search(said)) and (_lodging := _lodging_answer(w, npc, said, allowed)):
        act, say, slots = _lodging
    elif topic and topic["kind"] == "goods" or p_act == "ask_price":
        sells = ECON["role_sells"].get(role, [])
        item = topic["id"] if topic and topic["kind"] == "goods" else (sells[0] if sells else None)
        if item and item in sells:
            from . import mechanics as M
            asked, st = M.asking_price(w, npc_id, item), M.standing(w, npc_id)
            if asked is None:                             # a seller who will not deal with the PC says so (MA-021)
                act, say = "refuse", f"will not sell the PC {item.replace('_', ' ')} after what passed between them"
                slots = {"for": act, "kind": "grudge"}
            elif item == "room_night":                    # rooms are let by the week (home.rent): the one price the innkeeper will take
                from . import home as HOME
                rent = HOME.HM["rent_per_week"]
                act, say = "answer", f"room night is let only by the week, at {rent} copper"
                slots = {"for": act, "item": "a room by the week", "price": rent, "standing": ""}
            else:
                act, say = "answer", f"{item.replace('_', ' ')} costs {asked} copper" + (
                    "; more for the PC than for others" if st["adj"] > 0 else "; a little less for the PC" if asked < _price_of(npc, item) else "")
                slots = {"for": act, "item": item.replace("_", " "), "price": asked,
                         "standing": "dear" if st["adj"] > 0 else "kind" if asked < _price_of(npc, item) else ""}
        else:
            act, say = "dont_know", f"does not sell that; {_a(role)} {role} would not know the price"
    elif topic and topic["kind"] == "subject":
        act, say, claims = _subject_answer(w, npc, topic["id"][5:], said.lower(), history, env_all, public, rng, role, work)
    elif topic and topic["kind"] in ("npc", "loc"):
        named = topic["kind"] != "npc" or topic["id"] in allowed
        where = _where(w, npc, topic["id"], named)
        tgt_ = w.state["entities"][topic["id"]]
        if where and topic["kind"] == "npc" and FOLLOW["opinion"].search(said.lower()):
            where = _opinion(w, npc, tgt_, said, named)
        elif where and not named and WHO_RE.search(said) and not seen(w, npc, tgt_) and tgt_.get("status", "alive") == "alive" \
                and not fate_belief(w, npc, tgt_):        # "who is the steward?": an introduction, masked by meaning (RV6-12)
            where = f"{where}; gives the {tgt_.get('role') or 'stranger'}'s name"
        if not where and topic.get("elsewhere"):          # "the smith" when this town has none (RV5-12)
            a_, b_ = _settlement(w.region, npc.get("loc", "")), _settlement(w.region, tgt_.get("home_loc", ""))
            mins = R.travel_minutes(w.region, a_["id"], b_["id"], "foot") if a_ and b_ else None
            if a_ and b_ and mins is not None:
                where = (f"there is no {tgt_.get('role')} in {a_['name']}; the nearest is {tgt_['name']} over in {b_['name']}, "
                         f"about {max(1, round(mins / 60))} hours away on foot")
        kw = kin_word(w, npc, tgt_) if topic["kind"] == "npc" else ""
        if kw:                                            # her late husband is not a stranger to her (CRED-02, PIPE-13)
            where = f"speaks of {_possessive(npc)} {kw}" + (f"; {where}" if where else f", {tgt_['name']}")
        act, say = ("answer", where) if where else ("dont_know", f"does not know about {topic['label']}; {_dont_know_reason(w, npc)}")
    elif topic and topic["kind"] == "no_kin":
        owner = w.state["entities"].get(topic.get("kin_of"), npc)
        act, say = ("answer", f"says they have no {topic['label']}") if owner["id"] == npc_id else ("dont_know", f"knows of no {topic['label']}")
    elif topic and topic["kind"] == "no_one":
        town = _settlement(w.region, npc.get("loc", ""))
        act, say = "answer", f"knows of no {topic['label'][2:]} in {town['name'] if town else 'these parts'}"
    elif topic and topic["kind"] == "self":
        extra = _agenda_line(w, npc, rng)
        act, say = "answer", f"is the {role} at {work}" + _life_line(w, npc) + (f"; {extra}" if extra else "")
    elif p_act == "question" and not topic:
        ev_ = memory_answer(w, npc_id, said, mem_pool, strict=True, exclude=conv_seqs) if pk else None
        if ev_:                                           # a question with no entity can still be about what happened (PIPE-01)
            act, say, denied, answer_ev = _from_memory(w, npc, ev_, coerced)
            say = _the_pc(w, npc_id, say)                 # said to the PC (W1-RC2)
            mem_ans = answer_of(ev_, act if answer_ev is not None else "deflect")
        elif (told := _told_by_pc(w, npc_id, focus, latest=bool(PC_SAID_RE.search(focus)))):   # what the PC told them, asked
            from .contracts import MemoryAnswer               # about in other words; "what did I confess?" names no content (conv2 F4)
            cid, stmt = told
            act, say = "answer", f"has heard: {_the_pc(w, npc_id, stmt)}; the PC told them"
            mem_ans = MemoryAnswer("heard", None, cid, "told", w.pc, 1.0)
        elif PC_SAID_RE.search(focus):                    # asked what the PC told them, and the PC told them nothing: they say so
            act, say = "dont_know", "does not remember the PC telling them anything like that"
        elif KNOW_RE.search(focus.lower()):               # HUM-03: asked about a thing nobody here knows of: real ignorance
            act, say = "dont_know", f"has no view on that; {_dont_know_reason(w, npc)}"
        elif qf.question and qf.content and (qf.wh in ("who", "when", "why", "yesno") or qf.about_pc or qf.pc_said
                                             or (qf.wh == "what" and "happen" in _lemmas_of(re.findall(r"[A-Za-z']+", qf.core)))):
            # who did it, when, why, whether, what happened: a fact about the world they hold nothing of; "what is the best
            # road north?" is answered in role (HUM-03), never called ignorance
            act, say = "dont_know", "has heard nothing about that"   # a factual question with nothing behind it: they say so (conv3)
        else:                                             # no handler is not ignorance: answer as the role would, inventing nothing
            act, say = "small_talk", WR["role_answer"].format(a=_a(role), role=role)
            fallback_q = True                             # a question with no handler is not a cue for their own news
    elif p_act in ("request", "offer"):
        act, say = "acknowledge", "responds honestly; makes no promise and agrees to nothing that would change the world"
        slots = {"for": act, "kind": "noncommit"}
    else:
        act, say = "small_talk", "responds briefly to what was said"

    personal_subj = None                                  # HUM-01: the inner life is told to those the NPC is willing to tell
    if topic and (topic["kind"] == "self" or (topic["kind"] == "subject" and topic["id"][5:] in WR["bar"])):
        personal_subj = "self" if topic["kind"] == "self" else topic["id"][5:]
        if personal_subj in ("feelings", "want", "doings") and AFRAID_RE.search(focus):
            personal_subj = "fear"
        if personal_subj == "feelings":                   # PIPE-08: a grudge toward the PC is not "nothing on their mind"
            act, say = WILL.feelings_toward_pc(w, npc, stn, masked) or (act, say)
        if act == "answer" and not WILL.willing(stn, personal_subj) and (personal_subj != "feelings" or stn.tone != "neutral" or say.startswith("admits")):
            reduced = WR["guarded_answer"].get(personal_subj)
            if reduced and stn.score >= WR["bar"][personal_subj] - WR["guarded_band"]:   # a wary stranger gives only what anyone could see
                say = reduced.format(role=role, work=work)
            else:
                act, say = WILL.decline(w, npc, stn, personal_subj)

    if act in ("greet", "small_talk", "acknowledge") and p_act in ("greet", "statement") and not plan_events:
        gone = believes_gone(w, npc)                      # S22: they had word the PC was dead or gone, and here the PC stands:
        if gone and not any(h["speaker"] == npc_id and h.get("act") == "react_return" for h in history):   # the first sight of them
            from .contracts import MemoryAnswer
            how = "they saw it themself" if gone["route"] == "witnessed" else "so they had heard" if gone["confidence"] >= 0.8 \
                else "or so the talk went"
            act, say = "react_return", f"is startled to see the PC alive and here: had believed {gone['statement']}, {how}"
            mem_ans = MemoryAnswer("heard", None, gone["claim"], gone["route"], gone.get("by"), gone["confidence"])
    # a creditor owed past due raises it the first time they speak in a sitting, before a keepsake or news catches
    # their eye (RV6-17): the debt is decided on the reply itself, not on whatever an override made of it
    due = _debt_due(w, npc_id) if act in ("greet", "acknowledge", "introduce", "small_talk") and not plan_events \
        and not any(h["speaker"] == npc_id for h in WILL._recent(w, history)) else None
    if act in ("greet", "small_talk") and not claims and p_act != "question" and not due:   # a keepsake catches the eye (phase 36); a question is answered first
        from . import home as HOME
        from .world import _rand
        for iid in HOME.keepsakes(w.state, w.pc):
            asked = any(h.get("topic") == iid for h in history if h["speaker"] == npc_id)
            if w.ent(w.pc).get("inventory", {}).get(iid) and not asked and _rand(w.seed, "notice", npc_id, iid) < HOME.HM["notice_chance"] \
                    and _greet_warmth(w, npc_id) != "cold":   # someone who holds a grudge does not admire the PC's keepsake
                act, say = "notice_keepsake", f"notices {w.state['entities'][iid]['name']} and asks where it came from"
                slots = {"for": act, "item": w.state["entities"][iid]["name"]}
                topic = {"kind": "item", "id": iid, "label": "the keepsake"}
                break
    if act in ("greet", "small_talk", "introduce") and p_act not in WILL.COURTESY + ("request", "offer") and not fallback_q \
            and not claims and not due \
            and WILL.willing(stn, "doings"):                # their own news comes first (phase 31), but only to someone they would tell, and
        # never in place of an answer to what the PC just did (a thanks, an apology, a request): R7 BEH7-11
        from . import codex as CDX
        news = CDX.news_for(w.state, npc_id, w.pc, w.now)
        private = news and w.state["claims"][news].get("sensitivity") in ("secret", "private") \
            and not WILL.can_confide(w, npc_id, SR["trust_to_reveal_secret"], coerced, w.state["claims"][news])[0]     # RF1b: the same gate as a secret
        if news and not private and not _belied(w, npc, news):   # no "sad news" of a death while the person stands here (RV6-10)
            act, say, claims = "share_news", f"shares sad news: {w.state['claims'][news]['statement']}", [news]
    told_events = []
    from . import mechanics as M
    words_said = getattr(reading, "said", None) or re.sub(r"^that\s+", "", M._spoken(focus, npc), flags=re.I)   # 'I tell X that ...'
    if words_said and (at := (player_text or "").lower().find(words_said.lower().rstrip("."))) >= 0:
        core = words_said.rstrip(".")                     # the words with the player's own capitals (conv3), and their own
        words_said = player_text[at:at + len(core)] + words_said[len(core):]   # closing stop as said (conv2 F8: raw state verbatim)
    if words_said and not plan_events and not offer and p_act in ("statement", "news", "warn") and not caught \
            and not (rep and rep[0] in ("misread", "drop", "restart")):   # news and warnings the PC brings are its telling too (conv3)
        promised = _pc_promise(fread, focus)
        lend_o = next((o for o in IP.live_offers(w) if o.get("npc") == npc_id and o.get("offer_kind") == "decide:lend"), None)
        repay = promised and _REPAY_RE.search(promised[0])
        if promised and repay and lend_o:                 # a promise to repay is the answer to the loan on offer, not a second
            act, say = "offer_terms", ("offers terms: lends the PC the coin on the terms already named; a yes from the PC agrees to them, "
                                       "and nothing is agreed until then")   # obligation: the one loan is made, and owed, on a yes
            offer = _offer(w, npc_id, turn, "decide:lend", **{k: v for k, v in lend_o.items() if k not in ("id", "npc", "offer_kind", "turn", "t")})
            slots = {"for": act, **_terms_slots_lend(w, lend_o)}
        elif promised and repay:                          # repaying what was never lent binds the PC to nothing
            owed = sum(o for _, o in M.debts(w, npc_id) if o > 0)
            act, say = "acknowledge", (f"says the PC still owes {owed} copper, and the word already given stands" if owed
                                       else "says the PC has borrowed nothing from them, so there is nothing to repay")
            slots = {"for": act, "kind": "owed" if owed else "nothing_owed"}
        elif promised:                                    # the PC's own word given: terms now, a promise only on a yes (AG-1)
            what, days = promised
            act, say = "offer_terms", (f"takes the PC at their word: the PC will {_promise_words(what, brief=True)} within {days} days; "
                                       "a yes from the PC makes it a promise, and nothing is promised until then")
            offer = _offer(w, npc_id, turn, "pc_promise", what=what, days=days)
            slots = {"for": act, "kind": "pc_promise", "what": _promise_words(what), "days": days}
        elif IP.tells(reading if focus.strip('"') != said.strip().strip('"') else fread) or IP.denies(fread):   # the turn's own reading: the gate agrees
                                                          # with mechanics.consent and the turn's authorisation (conv3 F3); held by the
            told_events = _attributed(w, _pc_told(w, npc_id, words_said), words_said)   # hearer as the PC's word (MA-020)
    decided_act = act                                     # what the content branch decided, before overrides
    # emotional nudges (phase 6): tendencies colour the act; intensity is never compulsion
    top = env.get("top")
    top_any = env_all.get("top")
    if top in ("anger", "resentment", "contempt") and (masked or env.get("conflicted")):
        # DLG-14: a hidden or divided feeling does not change the act; it leaks into manner instead
        subtext = f"feels {top} toward the PC and hides it: {SR['masked_behaviour'].get(top, 'keeps it to themself')}"
    elif top in ("anger", "resentment", "contempt"):
        if act in ("decide", "offer_terms"):              # HUM-09: decide() already weighed the anger; its result stands
            pass
        elif stn.stage in WR["warm_stages"] and stn.stage != "fond":    # a friend's anger shows in manner, not as a refusal
            subtext = f"is angry with the PC but does not let it end the friendship: {SR['masked_behaviour'].get(top, 'keeps it to themself')}"
        elif act in ("greet", "introduce"):
            act, introduce, say = "acknowledge", False, "acknowledges the PC curtly, without warmth"
            slots = {"for": act, "kind": "curt"}
        elif p_act in ("request", "offer") or act == "small_talk":
            act, say = "refuse", "is in no mood to oblige the PC"
            slots = {"for": act, "kind": "hostility"}
    elif top == "fear" and p_act == "threat":             # HUM-11: how fear answers a threat depends on the person
        ex = VO.expression(npc, w, "fear", public=public, masked=masked, threat=True)
        act, say = ex["act"], ex["say"]
        leave_reason = "hostility" if act == "leave" else ""
    elif top in ("gratitude", "warmth") and p_act in ("greet", "ask_name") and not known_name:
        act, introduce, say = "introduce", True, f"gives their name readily, {npc.get('short') or npc['name']}"
    elif top == "shame" and topic and topic["kind"] in ("self", "secret"):
        act, say = "deflect", "will not be drawn on it"
    elif top_any == "grief" and act == "small_talk":
        say = "answers shortly, distracted by a loss"
        slots = {"for": act, "kind": "grief"}
    if not subtext and masked and top_any in SR["masked_behaviour"] and top_any not in ("anger", "resentment", "contempt") and act != "small_talk" \
            and env_all.get("felt") and env_all["felt"][0][1] >= AFF.AF["nudge_at"]:
        subtext = f"feels {top_any} and hides it: {SR['masked_behaviour'][top_any]}"
    if (top in ("anger", "resentment", "contempt", "suspicion", "fear") or (stn.grudge and personal_subj == "feelings")) and w.reasons:
        why = w.reasons(npc_id)
        if why:
            say += f"; if it comes up, their reason is real: {why[0]}"
    debt_plain = ""
    if due and act == "leave":
        due = None
    if due:                                               # a creditor greets the debtor: past due, by temperament
        D, (qty, days) = SR["debt"], due
        tr_ = PER.traits(npc, w.seed)
        if tr_["assertiveness"] + max(0, tr_["temper"]) >= D["raise_at"]:
            when = D["when"].get(str(days), D["when"]["n"]).format(days=days)
            say = (say + "; " if say else "") + D["say"].format(qty=qty, when=when)
            debt_plain = D["plain"]
        else:                                             # a meek creditor says nothing of it; it shows in manner
            subtext = (subtext + "; " if subtext else "") + D["subtext"].format(qty=qty)
    if (act in PATIENT_ACTS and not plan_events or act in ("decide", "offer_terms") and decision and decision["request"] != "sell") and p_act in WILL.ASKING:     # HUM-02: patience runs out across topics too;
        tired = WILL.out_of_patience(w, npc, stn, history, p_act)                          # a favour asked is no exception (R7 BEH7-02); trade is (HUM-02)
        if tired:
            ended = any(h["act"] in ("leave", "refuse") for h in [h for h in history if h["speaker"] == npc_id][-1:])
            if act == "answer" and p_act in WILL.TELLING and not ended and WILL.wears_out_now(w, npc, stn, history):
                say = f"{say}; {WILL._wr()['patience']['say']['answer_then_close']}"   # S25: the line that wears them out is still
            else:                                                                       # answered for what it says, and ends the talk
                act, say = tired[0], ("has already ended this; does not take it up again" if ended else tired[1])
            leave_reason = "patience"

    # loop breaker: the same act on the same topic too often with nothing new told
    tkey = topic_key(topic, said)                             # DLG-03: a topicless question is keyed by its content
    if act in ("decide", "offer_terms") and decision:     # (terms offered for a request count as its answer, R7-I)
        tkey = f"req:{decision['request']}"                   # a request is keyed by its kind, not its wording: rephrasing is a repeat (R7 BEH7-02)
    if topic and topic["kind"] in ("secret", "secret_other") and act != "reveal" and SOC.probing(history, w.pc, tkey) >= SOC.SO["probe_limit"]:
        act, say = "confront", "asks why the PC keeps pressing on this"
    mine = [h for h in history if h["speaker"] == npc_id]
    limit = min(SR["loop"]["same_act_topic_limit"], SOC.SO["rank_patience"].get(str(SOC.rank(npc)), 99))
    recent = [h for h in mine if w.now - h.get("t", w.now) <= SR["loop"]["window_minutes"]]      # only recent talk counts
    same = [h for h in recent if h["act"] == act and h.get("topic", "") == tkey and not h.get("claims")]
    # CNV-09: the same question asked again is a repeat even with other talk between; courtesies repeat only back to back
    repeats = same[-limit:] if p_act in ("question", "ask_where", "ask_price", "ask_memory", "request") else \
        [h for h in recent[-limit:] if h in same]
    last = mine[-1] if mine else None
    if (last and last["act"] in ("leave", "refuse") and last.get("topic", "") == tkey
            and w.now - last.get("t", w.now) < SR["loop"]["cooldown_minutes"] and act not in ("farewell", "introduce")
            and p_act not in ("thanks", "farewell", "apology", "greet", "condolence", "forgive")):
        act = last["act"]
        say = "has already ended this; does not take it up again"
        repeats, leave_reason = [], "repeat"
    seen_before = any(h["act"] == act and h.get("topic", "") == tkey for h in mine)
    if len(repeats) >= limit and act not in ("introduce", "reveal", "farewell"):
        act = "refuse" if suspicious else "leave"
        say = "has said all they will on this; ends this line of talk" if act == "refuse" else "politely ends the conversation and turns back to their work"
        leave_reason = "repeat"                           # the loop breaker ends a talk only on a repeated line
    if act not in ("leave", "refuse"):
        leave_reason = ""

    if act not in ("offer_errand", "offer_terms"):
        offer = None                                      # a mood or loop override withdrew the offer
    if act != decided_act:                                # a refusal or leave replaced the reply: nothing it agreed to or
        plan_events, decision, claims = [], None, []      # disclosed happens (a withdrawn secret is never told)
    from . import personality as PER
    tr = PER.traits(npc, w.seed)
    if act == "deflect" and tr["assertiveness"] >= 2:
        act = "refuse"                                    # blunt people say no rather than slide away
    cap_scale = (1.0 + 0.2 * tr["sociability"] * (0.5 if subtext else 1.0)) * (style_cap if act == "rebuke" else 1.0)
    if subtext:
        cap_scale *= 0.8                                  # a hidden feeling shows as clipped answers
    secret_in_play = (topic and topic["kind"] in ("secret", "secret_other")) or (topic and topic["id"] == "subj:hiding") or act in ("deny", "confront", "not_here")
    personal = bool(topic and (topic["kind"] == "self" or topic["id"] in ("subj:feelings", "subj:want", "subj:doings"))
                    and not WILL.can_confide(w, npc_id, SR["trust_to_reveal_secret"])[0])   # the same gate as the secret itself
    holds_secret = any(c.get("about") == npc_id and c["sensitivity"] == "secret" and c.get("kind") != "mystery_truth" for c in w.claims)
    guarded = act != "reveal" and ((holds_secret and (secret_in_play or personal)) or (secret_in_play and act in ("deflect", "refuse", "deny", "confront")))
    price = bool(p_act == "ask_price" or (topic and topic["kind"] == "goods"))
    want = VO.want(npc, w, act=act, guarded=guarded, felt_top=top_any, price=price, rng=random.Random(f"{w.seed}:want:{npc_id}:{turn}"))

    voice, term = voice_card(npc, w, rng, act)
    if act == "deny":
        voice += f"; this is a lie, and it {SOC.lie_tell(tr)}"
    name = (npc.get("short") or npc["name"]) if (known_name or introduce) else f"the {role}"
    Name = name[:1].upper() + name[1:]
    from .codex import mask_names                         # LIT-04: a name the PC has not met is a role in the brief too, unless
    if introduce or act == "introduce":                   # the player said it (`allowed`, above)
        allowed.add(npc_id)
    if not claims and not say.startswith(tuple(f for f, _ in _MEM_FORMS)):   # (a told claim is kept word for word: the voice says it as theirs)
        say = _own_refs(say, npc)                         # what concerns the speaker is theirs ('their own seal ring'), not 'the fiddler's'
    say = VO.polish(no_tautology(mask_names(say, w.state, allowed, w.pc)))
    if say.startswith(tuple(f for f, _ in _MEM_FORMS)):   # a memory of the PC, told to the PC, is "you": nobody says "Ren was seen"
        say = _second_person(say, w.ent(w.pc).get("name") or "")   # to Ren, least of all someone who was never given the name
    told = say.split(": ", 1)[1].rstrip(".") if claims and ": " in say else ""
    plain = {                                             # reported speech: it carries what canon records (VAL-07)
        "introduce": f"{Name} gives their name: {npc['name']}.",
        "reveal": f"{Name} tells you that {say[len('admits: '):]}" if say.startswith("admits: ") else say,
        "answer": f"{Name} {say}." if say.startswith((*(f for f, _ in _MEM_FORMS), "says ")) else f"{Name} tells you {say}.",
        "dont_know": f"{Name} does not know.",
    }.get(act, f"{Name} tells you that {told}." if told else f"{Name} answers briefly.")
    if debt_plain:                                        # the template fallback says what the creditor raised
        plain = debt_plain.format(Name=Name, qty=due[0])
    if introduce and act != "introduce" and not known_name:   # the name it uses is the name it gives
        plain = f"The {role} gives their name, {npc['name']}. {plain}"
    recent = [f"{'you' if h['speaker'] == w.pc else name}: {h['text']}" for h in history[-SR["history_lines"]:]]
    rem, rem_refs = _remembers(w, npc_id, said, pk, answer_ev, coerced, refs=True)
    if mem_ans is not None and act not in ("answer", "dont_know", "deflect", "deny", "doubt", "react_return"):
        mem_ans = None                                    # a later branch (a debt raised, a refusal) replaced the answer
    if slots.get("for") != act:
        slots = {}
    slots = dict(slots, to=p_act, role=role, work=work)   # what the PC's line did (a thanks, a request: the realiser's polarity); who they are
    if act in ("leave", "refuse"):
        ended = 0
        for h in reversed(mine):                          # how many times in a row they have already closed this talk
            if h.get("act") not in ("leave", "refuse"):
                break
            ended += 1
        if ended:
            slots["ended"] = ended
    idiolect = VO.idiolect(npc, w, por["stage"])
    return SpeechPlan(npc_id, act, topic["label"] if topic else "", say, plain, max(6, round(SR["max_words_by_act"].get(act, 20) * cap_scale)), voice, term,
                      claims, introduce, name=(npc.get("short") or npc["name"]) if introduce else "", topic_id=tkey, decision=decision, events=plan_events, denied=denied, offer=offer, stance=por["stage"] if por["stage"] != "stranger" else "", repeat=seen_before, guarded=guarded, want=want, subtext=subtext,
                      recent=recent, remembers=rem, remembers_refs=rem_refs,
                      mood=_plan_mood(w, npc, env_all, stn, act, public, masked, p_act), habit=_tic(npc), leave_reason=leave_reason,
                      answer=mem_ans.to_dict() if mem_ans is not None else None,
                      memory_refs=[mem_ans.event_seq] if mem_ans is not None and mem_ans.event_seq is not None and act == "answer" else [],
                      slots=slots, idiolect=idiolect, pc_told=told_events)


def _price_of(npc: dict, item: str) -> int:
    from .world import price as _price
    return _price(npc, item)


_TELLING_STEMS = _stems("confess confessed admit admitted reveal revealed mention mentioned share shared")
_CONFIDE_STEMS = _stems("confess confessed admit admitted confide confided secret")
CONFIDENCE_RE = re.compile(r"\b(?:between (?:us|you and me)|(?:don't|do not) tell|keep (?:it|this) (?:to yourself|quiet|secret)|"
                           r"(?:a|my) secret|i confess|i admit|no one (?:else )?knows|nobody (?:else )?knows|in confidence)\b", re.I)


def confided_asked(question: str) -> bool:
    """The question asks what the PC confided ("what did I confess / admit / own up to?"), not just what they said."""
    return bool(_stems(question) & _CONFIDE_STEMS) or bool(re.search(r"\bown(?:ed)? up\b", question, re.I))


def _told_by_pc(w, npc_id: str, question: str, latest: bool = False):
    """(claim id, statement) of the claim the PC told this listener that the question's content words point to (the most
    shared stems, the latest first), or None. Only what they hold from the PC's own telling (kind pc_said, by the PC).
    `latest`: a question about what the PC told them that names no content ('what I told you yesterday') gets the
    latest such claim."""
    from . import project
    want = _stems(re.sub(r"\bown(?:ed)? up(?: to)?\b", " ", question, flags=re.I)) \
        - {"tell", "told", "said", "say", "remember", "yesterday", "today", "earlier"} - _TELLING_STEMS
    if not want and not latest:
        return None
    confided = confided_asked(question)                 # "what did I confess?": a confidence, not the latest small talk
    best = None
    held = _open_claims(w.state, npc_id)
    for cid, c in w.state.get("claims", {}).items():
        if c.get("kind") != "pc_said" or c.get("by") != w.pc or cid not in held:
            continue
        shared = len(want & _stems(c.get("statement", "").split(":", 1)[-1]))
        if confided and not want:                         # the confidences first, then the rest (conv2 F4)
            shared = int(bool(CONFIDENCE_RE.search(c.get("statement", ""))))
        if (shared or (latest and not want)) and (best is None or (shared, c.get("seq", 0)) > best[0]):
            best = ((shared, c.get("seq", 0)), cid, c["statement"])
    return (best[1], best[2]) if best else None


def _greet_warmth(w, npc_id: str) -> str:
    """'cold' toward someone who broke their trust or left a grudge, 'fond' toward someone who did them good, '' otherwise:
    the relationship the PC's own deeds wrote, as a greeting shows it (MA-021)."""
    from . import relationships as REL
    from .outcomes import OC
    S, ax = OC["standing"], REL.axes(w.state, npc_id, w.pc)
    if ax["trust"] <= S["cold_greet_trust"] or ax["resentment"] >= S["cold_greet_resentment"] or ax["fear"] >= S["wary_greet_fear"]:
        return "cold"
    if ax["affection"] + ax["trust"] >= S["warm_greet"] and ax["resentment"] <= 0:
        return "fond"
    return ""


_PROMISE_HEAD = re.compile(r"\bI\s+(?:promise|swear|vow|pledge)(?:\s+(?:you|to you))?(?:\s+that)?,?\s+(?:I(?:'ll|\s+will|\s+shall)\s+|to\s+)(.+)$",
                           re.I)
_REPAY_RE = re.compile(r"\b(?:repay|pay\s+(?:you|me|them)\s+back|pay\s+back|return\s+(?:the|your|that)\s+(?:coin|money|copper|loan))", re.I)
_PROMISE_DUE = {"tonight": 1, "today": 1, "tomorrow": 1, "this week": 7, "next week": 14}


def _pc_promise(reading, said: str):
    """(what, days) when the PC's own line is a literal first-person promise to the listener ('I promise I will bring you a
    bundle of firewood tomorrow'), read from the typed speech acts (interpret: a promise, literal force), else None.
    What is promised is the PC's deed in their own words; the due day is the line's own day word, else a week."""
    from . import interpret as IP
    if not IP.asserts(reading):
        return None
    sa = IP.speech_acts(said, set())
    if not sa.promise or sa.frame == "reported":
        return None
    m = _PROMISE_HEAD.search(said.strip().rstrip(".!"))
    if not m or len(m.group(1).split()) < 2:
        return None
    what = m.group(1).strip()
    low = what.lower()
    days = next((v for k, v in sorted(_PROMISE_DUE.items(), key=lambda x: -len(x[0])) if re.search(rf"\b{k}\b", low)), 7)
    return what[:160], days


def _promise_words(what: str, brief: bool = False) -> str:
    """The PC's promised deed as the listener says it back ('bring you firewood' -> 'bring me firewood'), or as the brief
    words it ('bring them firewood', the PC's own things 'the PC's')."""
    swap = {"you": "me", "your": "my", "yours": "mine", "yourself": "myself", "me": "you", "my": "your", "mine": "yours", "myself": "yourself"}
    if brief:
        swap = {"you": "them", "your": "their", "yours": "theirs", "yourself": "themself", "me": "the PC", "my": "the PC's",
                "mine": "the PC's", "myself": "the PC"}
    return re.sub(r"\b(you|your|yours|yourself|me|my|mine|myself)\b", lambda m: swap[m.group(1).lower()], what, flags=re.I)


def _attributed(w, events: list[dict], words: str) -> list[dict]:
    """A telling that passes on someone else's words ("Elias said the bridge is unsafe") records who the PC attributed them
    to, on the claim (ids.attributed_to): the PC's report of Elias, never Elias's own claim and never the content as true."""
    from . import interpret as IP
    ws = re.findall(r"[A-Za-z']+", words or "")
    L = IP._lex()["saying"] | {"tell", "told", "tells"}
    vi = next((i for i, x in enumerate(ws) if i > 0 and (x.lower() in L or IP._lem(x.lower()) & L)), None)
    if vi is None or not events:
        return events
    subj = " ".join(ws[:vi]).lower()
    subj = re.sub(r"^(?:that|and|but|so|well|oh)\s+", "", subj)
    hits = []
    for eid, e in w.state["entities"].items():
        if e.get("type") not in ("npc", "pc") or eid == w.pc:
            continue
        names = {(e.get("name") or "").lower(), (e.get("short") or "").lower()} | ({f"the {e['role']}"} if e.get("role") else set())
        if subj in names - {""}:
            hits.append(eid)
    if len(hits) != 1:
        return events
    out = []
    for ev in events:
        if ev.get("kind") == "claim":
            ev = {**ev, "payload": {**ev["payload"], "ids": {**(ev["payload"].get("ids") or {}), "attributed_to": hits[0]}}}
        out.append(ev)
    return out


def _pc_told(w, npc_id: str, said: str) -> list[dict]:
    """A claim (truth unknown, by the PC, the PC's words as said) and the PC's `tell` of it to the listener: the hearer then
    holds what the PC told them, attributed to the PC, and can retell it with its source or set it against what they know.
    The assertion itself authorises it (mechanics.consent, the agency ledger's talk_assert); nothing else is changed."""
    from . import mechanics as M
    from . import project
    text = re.sub(r"\s+", " ", said or "").strip().strip('"')
    if len(re.findall(r"[A-Za-z']+", text)) < 3:
        return []
    st = w.state
    pc = st["entities"][w.pc]
    who = (pc.get("short") or pc["name"]) if w.pc in st.get("names_known", {}).get(npc_id, []) else "the stranger"
    statement = f'{who} said: "{text}"'[:400]
    for cid, c in st.get("claims", {}).items():          # told again: they already have it from the PC
        if c.get("by") == w.pc and c.get("statement") == statement and project._holds(st, npc_id, cid) is not None:
            return []
    cid = f"CLM-{1 + max([int(k.split('-')[1]) for k in st.get('claims', {})] or [0]):06d}"
    loc = st["entities"][npc_id].get("loc") or pc.get("loc")
    from . import effects as FXC                          # the effect core stages the claim and the tell (CC-1)
    return FXC.pc_said(st, w.pc, npc_id, cid, statement, loc, w.now)


def approach_plan(w, npc_id: str, kind: str, turn: int) -> SpeechPlan:
    """The planned line of someone who speaks to the PC first (autonomy.approach): the act and its content from their
    own reason, said in their own voice by the realiser. A need is raised as terms (an errand offer: nothing binds until
    the PC's yes); news tells the claim (staged only when the shown line carries it); nothing else changes canon."""
    from . import codex as CDX
    npc = w.state["entities"][npc_id]
    role = npc.get("role", "local")
    work = w.state["entities"].get(npc.get("home_loc", ""), {}).get("name", "here")
    name = (npc.get("short") or npc["name"]) if w.met(npc_id) else f"the {role}"
    Name = name[:1].upper() + name[1:]
    act, say, claims, offer, slots = "approach_ask", "comes over, curious about the stranger, and asks where the PC is from", [], None, {}
    if kind == "debt":
        qty, days = _debt_due(w, npc_id)
        act, say = "approach_debt", f"comes over to raise the debt: the PC still owes them {qty} copper, {days} days past due"
        slots = {"qty": qty, "days": days}
    elif kind == "news":
        cid = CDX.news_for(w.state, npc_id, w.pc, w.now)
        act, say, claims = "share_news", f"comes over with news: {w.state['claims'][cid]['statement']}", [cid]
    elif kind == "need":
        o = EMG.offer(w, npc_id)
        src = w.state["entities"][EMG.need_of(w.state, npc_id)["sources"][0]]
        where = w.state["entities"].get(src.get("loc", ""), {}).get("name", "elsewhere")
        act = "offer_errand"
        say = (f"comes over and asks the PC to bring {o['qty']} {o['itype'].replace('_', ' ')} within {o['due_days']} days and will "
               f"pay {o['reward']} copper; {where} is where they could be had")
        offer = o | {"id": offer_id(turn, npc_id), "offer_kind": "errand", "turn": turn}
        slots = {"where": where}
    elif kind == "thanks":
        act, say = "approach_thanks", "comes over, glad to see the PC again, and says so"
    elif kind == "town":                                  # what anyone here can see today: a festival, market day, the season's work
        act, say = "approach_town", f"comes over to pass the time of day: {_town_talk(w, npc)}"
    elif kind == "rumour":                                # talk of the town they hold and the PC has not heard (A10-05)
        cid = _pick_rumour(w, npc, [], random.Random(f"{w.seed}:approach:{npc_id}:{w.now // 1440}"))
        act, say, claims = "share_rumour", f"comes over with talk from about town: {w.state['claims'][cid]['statement']}", [cid]
    from .codex import mask_names
    say = mask_names(say, w.state, set(w.state.get("names_known", {}).get(w.pc, ())), w.pc)
    voice, term = voice_card(npc, w, random.Random(f"{w.seed}:approach:{npc_id}:{turn}"), act)
    told = say.split(": ", 1)[1].rstrip(".") if claims and ": " in say else ""
    plain = f"{Name} comes over and tells you that {told}." if told else f"{Name} comes over to speak to you."
    pl = SpeechPlan(npc_id, act, "", say, plain, SR["max_words_by_act"].get(act, 22), voice, term, claims,
                    offer=offer, slots=dict(slots, **{"for": act, "approach": True, "role": role, "work": work}),
                    idiolect=VO.idiolect(npc, w, VO.familiar_stage(w, npc_id)), topic_id=f"approach:{kind}")
    pl.plain = f"{Name} comes over to you. {scripted_line(dict(pl.to_dict(), speaker=npc_id))}"   # the template lane says it too
    return pl


def _terms_slots(w, npc: dict, kind: str, d) -> dict:
    """The typed terms of an accepted request, as decide() set them: what a yes would bind."""
    from .psychology import PS
    pay = next((e for e in d.events if e.get("kind") == "transfer" and e["payload"].get("itype") == "copper"), None)
    if kind in ("sell", "rent", "buy") and pay is not None:
        return {"price": pay["payload"]["qty"]}           # the sum a yes would pay, as decided (standing included)
    if kind == "sell" and d.item:
        from .world import price as _price
        return {"price": _price(npc, d.item) * d.qty}
    if kind == "lend":
        return {"days": PS["loan_days"]}
    if kind == "rent":
        from . import home as HOME
        return {"price": HOME.HM["rent_per_week"]}
    if kind == "teach" and d.item:
        from . import progression as PROG
        return {"item": PROG.name(d.item)}
    return {}


def offer_id(turn: int, npc_id: str) -> str:
    return f"OFR-{turn:06d}-{npc_id}"


LODGING_RE = re.compile(r"\b(?:bed|beds|room|rooms|lodgings?|somewhere to (?:sleep|stay)|place to (?:sleep|stay)|a roof)\b", re.I)
HOW_MUCH_RE = re.compile(r"\b(?:how much|price|cost|costs)\b", re.I)
MY_ROOM_RE = re.compile(r"\b(?:my|our) (?:room|bed|lodgings?|rooms)\b", re.I)


def _lodging_answer(w, npc: dict, said: str, allowed):
    """(act, say, slots) for 'where is my room?' (from the PC's tenancy) and 'where can I find a bed?' (the inn this person
    knows of, or the one they stand in); None when the line is about something else (a price, a stranger's room)."""
    from . import home as HOME
    st = w.state
    ents = st["entities"]
    h = HOME.home(st, w.pc)
    if MY_ROOM_RE.search(said):
        if h and h.get("status") == "rented":
            at = ents.get(h["loc"], {})
            days = max(0, (h["paid_until"] - w.now) // 1440)
            here = ents[w.pc].get("loc") == h["loc"]
            return "answer", (f"your room is upstairs, here at {at.get('name', 'the inn')}; it is let to you for {days} more days" if here else
                              f"your room is at {at.get('name', 'the inn')}; it is let to you for {days} more days"), {"for": "answer"}
        return "answer", "you have no room let here; a room is let by the week, ask to rent one", {"for": "answer"}
    if not re.search(r"\bwhere\b|\b(?:find|get|have|any|is there|know of|know a)\b", said, re.I):
        return None
    town = _settlement(w.region, npc.get("loc", "")) or _settlement(w.region, npc.get("home_loc", ""))
    inns = sorted(e["id"] for e in ents.values() if e.get("type") == "loc" and e.get("kind") == "inn"
                  and town and _settlement(w.region, e["id"]) == town)
    if not inns:
        return "dont_know", f"knows of no inn in these parts; {_dont_know_reason(w, npc)}", {"for": "dont_know"}
    inn = ents[inns[0]]
    if npc.get("loc") == inn["id"] or (npc.get("loc") and ents.get(npc["loc"], {}).get("parent") == inn["id"]):
        return "answer", f"the inn here has rooms to let by the week, at {HOME.HM['rent_per_week']} copper", {"for": "answer"}
    return "answer", f"{inn['name']} has rooms to let, here in {town['name']}, a short walk", {"for": "answer"}


TIME_RE = re.compile(r"\bwhat (?:time|day|date)\b.{0,12}\b(?:is it|it is|now)\b|\bwhat(?:'s| is) the (?:time|date|day)\b|\bdo you (?:know|have) the time\b", re.I)
NAME_OF_PC_RE = re.compile(r"\b(?:do you (?:know|remember|recall)|can you (?:tell|say)|(?:what(?:'s| is)|who(?:'s| is))).{0,20}\bmy (?:name|own name)\b|\bwho am i\b", re.I)
REFER_RE = re.compile(r"\bwho\b.{0,24}\b(?:talk|speak|ask|see|go|turn|apply)\b.{0,6}\bto\b|\bwho (?:might|would|could|can|will) (?:have|give|hire|offer)\b", re.I)
INTRO_RE = re.compile(r"\b(?:introduce|introduction|put me in touch|point me (?:to|towards?)|refer me|vouch for me)\b", re.I)
_FAVOUR_TAIL = re.compile(r"^(?:please|for me|of me|for us|if you (?:can|would|could|will)|\W)*$", re.I)


def _vague_favour(said: str) -> bool:
    """'Could you do me a favour?': a favour with no deed named after it (the deed, once named, is the request)."""
    m = re.search(r"\bfavou?r\b", said, re.I)
    return bool(m) and bool(_FAVOUR_TAIL.match(said[m.end():].strip()))


def _referral(w, npc: dict, allowed, said: str):
    """(act, say, slots) for 'introduce me to someone' / 'who should I talk to': a real person of their own town the speaker
    knows of (someone in the room first, else someone whose home is here), told by name only when the PC may hear it;
    nobody to name is an honest no. Nothing is promised: the person is pointed out, not fetched."""
    st = w.state
    mine = _settlement(w.region, npc.get("home_loc", ""))
    cands = []
    for e in st["entities"].values():
        if e.get("type") != "npc" or e["id"] in (npc["id"], w.pc) or e.get("status", "alive") != "alive":
            continue
        if seen(w, npc, e) or (mine and e.get("home_loc") and _settlement(w.region, e["home_loc"]) == mine):
            cands.append(e)
    work = bool(EMG.WORK_RE.search(said))
    cands.sort(key=lambda e: (not seen(w, npc, e), work and EMG.need_of(st, e["id"]) is None, e["id"]))
    for e in cands[:1]:
        where = _where(w, npc, e["id"], e["id"] in allowed)
        if where:
            if work and EMG.need_of(st, e["id"]) is not None:
                where += ", and might have work to give"
            return "answer", where, {"for": "answer"}
    return "dont_know", "knows no one they could send the PC to", {"for": "dont_know"}


_SELF_VERB = {"is": "am", "has": "have", "does": "do", "were": "was"}


def _own_refs(say: str, npc: dict) -> str:
    """The speaker's own name inside what they are to say, as they would put it: 'Ster's seal ring' -> 'their own seal ring',
    'promised to Ster' -> 'promised to me', 'Ster was robbed' -> 'I was robbed' (said in their voice; never by their role)."""
    for n in sorted({npc.get("name"), npc.get("short")} - {None, ""}, key=len, reverse=True):
        q = re.escape(n)
        say = re.sub(rf"\b{q}'s\b", "their own", say)
        say = re.sub(rf"\b(to|from|with|for|by|against|about|at) {q}\b", r"\1 me", say)
        say = re.sub(rf"\b{q} (is|has|does|was|were|had|did|will|would|can|could|said|lost)\b",
                     lambda m: f"I {_SELF_VERB.get(m.group(1), m.group(1))}", say)
    return say


def _terms_slots_lend(w, o: dict) -> dict:
    return {"days": PSY.PS["loan_days"]}


def _offer(w, npc_id: str, turn: int, offer_kind: str, **terms) -> dict:
    """A code-made offer shown to the PC this turn; it can be accepted, by its id, on a later turn only (AGN7-03)."""
    return {"id": offer_id(turn, npc_id), "npc": npc_id, "offer_kind": offer_kind, "turn": turn, "t": w.now, **terms}


def accept_offer(w, npc_id: str, oid: str):
    """(act, say, events, decision) for the PC's explicit acceptance of a live offer by its id, re-made on the terms and
    turn it was offered, or None when no such offer stands with this speaker. Only here does talk commit the PC."""
    import copy
    from . import interpret as IP
    o = next((x for x in IP.live_offers(w) if x.get("id") == oid and x.get("npc") == npc_id), None)
    if o is None:
        return None
    kind = o.get("offer_kind", "")
    pinned = copy.copy(w)                                 # decided as it was when offered: no re-roll of the answer (BEH7-05)
    pinned.turn = o.get("turn", w.turn)
    if kind.startswith("decide:"):
        d = PSY.decide(pinned, npc_id, o["kind"], o.get("item"), int(o.get("qty") or 1), sitting=o.get("sitting"))
        from . import mechanics as M
        M.standing_terms(pinned, npc_id, d)               # the same terms as were offered (MA-021)
        if d.choice != "accept":
            return "decide", f"has thought better of it: {d.say}", [], d.to_dict()
        return "decide", d.say, d.events, d.to_dict()
    if kind == "pc_promise":                              # the PC's own word, now given: a promise the PC holds (MA-020)
        npc = w.state["entities"][npc_id]
        what = str(o.get("what") or "")[:160]
        wording = f"Will {_promise_words(what, brief=True)}, as promised to {npc['name']}."[:200]
        return ("accept_promise", f"holds the PC to it: the PC will {what} within {o.get('days', 7)} days",
                [{"_promise": (w.pc, npc_id, wording, w.now + int(o.get("days", 7)) * 1440)}], None)
    if kind == "errand":
        e = EMG.accept(w, npc_id, "yes", o)
        if not e:
            return "acknowledge", "says the errand is no longer needed", [], None
        npc = w.state["entities"][npc_id]
        return ("accept_errand", f"shakes on it: {e['qty']} {e['itype'].replace('_', ' ')} within {e['due_days']} days, {e['reward']} copper on delivery",
                [{"_promise": (w.pc, npc_id, EMG.wording(e, npc["name"]), w.now + e["due_days"] * 1440)}], None)
    if kind == "invite":
        j = FAC.join(w, npc_id, "I'll join")
        return (j[0], j[1], j[2], None) if j else None
    if kind == "fine":
        have = w.state["entities"][w.pc].get("inventory", {}).get("copper", 0)
        if have < o["qty"]:
            return "acknowledge", f"notes the PC does not have the {o['qty']} copper", [], None
        return "fine_paid", f"takes the {o['qty']} copper and closes the matter", WATCH.pay(w, o["case"], npc_id, o["qty"]), None
    if kind == "lesson":
        r = LANG.lesson(pinned, npc_id, o.get("said", ""))
        return (r[0], r[1], r[2], None) if r else None
    if kind == "watch":
        r = WATCH.respond(pinned, npc_id, o.get("said", ""))
        return (r[0], r[1], r[2], None) if r else None
    return None


def _debt_due(w, npc_id: str) -> tuple[int, int] | None:
    """(copper still owed, whole days past due) for a loan the PC owes this NPC that has fallen due unpaid: a 'Repay N'
    promise broken or past its day, less the repayments the one ledger (mechanics.debt_ledger) allocates to it, summed
    over every such loan. Two loans from one lender are two debts: repaying one leaves the other owed (XS-02)."""
    from . import mechanics as M
    due = [(i, owed) for i, owed in M.debts(w, npc_id) if owed > 0 and i.get("due_t") is not None and i["due_t"] <= w.now
           and i.get("status") in ("open", "broken")]
    if not due:
        return None
    return sum(owed for _, owed in due), (w.now - min(i["due_t"] for i, _ in due)) // 1440   # all of it, from the oldest day


PATIENT_ACTS = ("answer", "dont_know", "small_talk", "acknowledge", "share_rumour", "deflect", "notice_keepsake")
KNOW_RE = re.compile(SR["willing"]["knowledge_ask"], re.I)


def _plan_mood(w, npc: dict, env_all: dict, stn, act: str, public: bool, masked: bool, p_act: str) -> dict:
    """The shown mood, reconciled with the stance and the act (PIPE-08), with the felt emotion's tendency in this
    person's own style (HUM-08): fear goes quiet in one, talkative or irritable in another."""
    top = env_all.get("top")
    ex = VO.expression(npc, w, top, public=public, masked=masked, threat=p_act == "threat") if top else {}
    return WILL.mood(_mood(env_all), stn, act, ex.get("tendency"))


def _dont_know_reason(w, npc: dict) -> str:
    """Why this person has nothing to say on it: from their own traits, the same every time (HUM-03), never drawn."""
    from . import personality as PER
    tr = PER.traits(npc, w.seed)
    for trait, at, why in SR["willing"]["dont_know_reason"]:
        if (tr.get(trait, 0) <= at) if at < 0 else (tr.get(trait, 0) >= at):
            return why
    return SR["willing"]["dont_know_default"]


def no_tautology(text: str) -> str:
    """"The steward is the steward, usually at X" -> "The steward is usually at X": a masked name never becomes its own
    predicate (RV6-12). A safety net under `_where`, which builds such sentences around the role in the first place."""
    return re.sub(r"\b(the [a-z][\w' -]*?) (is|was) \1(?![\w'])(?:,\s*)?", r"\1 \2 ", text, flags=re.I).replace("  ", " ")


def _remembers(w, npc_id: str, said: str, pk, answer_ev, coerced: bool = False, refs: bool = False):
    """The speaker's memories for the narrator: the one the answer came from first (PIPE-01), then the next most
    relevant, then the cumulative history line when the packet carries one. A private matter the speaker keeps back
    from the PC is kept off the narrator's sheet too (RV6-21). With `refs`, (lines, refs): each line's event (E<seq>)
    or claim id, "" for the cumulative history line, so the narrator's memories are traceable (CTX7-06, MEM7-14)."""
    if pk is None:
        lines = _clean_memories(w.recall(npc_id, said, [w.pc], 2) if w.recall else [])
        return (lines, [""] * len(lines)) if refs else lines
    npc = w.state["entities"][npc_id]
    ev = [e for e in pk if e.kind != "history" and not _kept_back(w, npc, e, coerced)]
    ev = sorted(ev, key=lambda e: npc_id not in (e.who or ()))   # what they took part in before what they only watched (stable):
    if answer_ev is not None:                                 # a gift they saw given to someone else does not push out their own sale
        ev = [answer_ev] + [e for e in ev if e is not answer_ev and e.seq != answer_ev.seq]
    by_line = {}
    for e in ev:
        by_line.setdefault(e.line(w.now), e.ref() if hasattr(e, "ref") else "")
    lines = _clean_memories(list(by_line))[:2]
    hist = [e.line(w.now) for e in pk if e.kind == "history"]
    if not refs:
        return lines + hist
    return lines + hist, [by_line.get(x, "") for x in lines] + ["history"] * len(hist)   # the cumulative line: no single event


def _tic(npc: dict) -> str:
    t = npc.get("voice", {}).get("fingerprint", {}).get("tic") or ""
    return "" if t in SR["retired_tics"] else t


def habit_words(habit: str, player_speech: str | None) -> set[str]:
    """The words a voice tic puts in every line: a quoted term ("calls everyone 'friend'"), or the player's own last
    word for an echoing tic. Shared bigrams built on them are identity, not a repeated line (ARC-07d)."""
    out = {w for q in re.findall(r"'([^']+)'", habit or "") for w in P.words(q)}
    if habit and "last word you said" in habit and player_speech:
        out |= set(P.words(player_speech)[-1:])
    return out


# ---------- validation of spoken lines ----------

def _sent_len(text: str) -> float:
    ss = [s for s in re.split(r"[.!?]+", text) if s.strip()]
    return sum(len(s.split()) for s in ss) / max(1, len(ss))


def check_lines(segs: list, beats: list[dict], history: dict[str, list[str]], pc_name: str, player_speech: str | None,
                targets: dict[str, int]) -> list:
    """Findings for spoken lines: length over the act's cap, echo of the player's words, the speaker repeating
    an earlier line, addressing the PC by name too often, habitual closing questions, and voice drift."""
    out = []
    parts = (pc_name or "").split()                      # a two-word name is also addressed by its given name
    name_re = re.compile(r"\b(?:" + "|".join(re.escape(x) for x in dict.fromkeys([pc_name or "", *parts[:1]]) if x) + r")\b") if parts else None
    plans = {b["id"]: b.get("speech") for b in beats if b.get("speech")}
    per_beat: dict[str, int] = {}
    for i, s in enumerate(segs):
        if s.kind != "speech" or s.source != "model":
            continue
        pl = plans.get(s.beat or "")
        line = P.QUOTED_RE.findall(s.text)
        line = " ".join(line) if line else s.text
        per_beat[s.beat] = per_beat.get(s.beat, 0) + 1
        if per_beat[s.beat] > 2:
            out.append(P.Finding("speech_split", "repair", i))
        if pl and len(P.words(line)) > pl["max_words"] * 1.5:
            out.append(P.Finding("speech_too_long", "repair", i, f"{len(P.words(line))} > {pl['max_words']}"))
        if pl:
            why = _off_plan(pl, line)
            if why:
                out.append(P.Finding("speech_off_plan", "repair", i, why))
        if player_speech:
            pb = P.bigrams(P.content_words(player_speech))
            if len(pb) >= 3 and len(pb & P.bigrams(P.content_words(line))) / len(pb) > 0.5:
                out.append(P.Finding("speech_echo", "repair", i))
        past = history.get(s.speaker or "", [])
        tic = habit_words((pl or {}).get("habit", ""), player_speech)
        lb = {g for g in P.bigrams(P.words(line)) if not set(g) & tic}
        if pl and pl.get("act") == "answer" and spoken_memory(pl.get("say", ""), "") is not None:
            past = []                                     # a fact recalled twice is the same fact, not a repeated line (conv3)
        for old in ([] if pl and pl.get("repeat") else past):
            ob = {g for g in P.bigrams(P.words(old)) if not set(g) & tic}
            if len(lb) >= 3 and ob and len(lb & ob) / min(len(lb), len(ob)) > SR["repeat_line_overlap"]:
                out.append(P.Finding("repeated_line", "repair", i, old[:60]))
                break
        if name_re and name_re.search(line):
            recent = past[-(SR["name_address_every_lines"] - 1):]
            if any(name_re.search(x) for x in recent):
                out.append(P.Finding("name_address", "repair", i))
        if line.rstrip().endswith("?") and (not pl or pl["act"] != "ask"):
            streak = past[-SR["closing_question_streak"]:]
            if len(streak) == SR["closing_question_streak"] and all(x.rstrip().endswith("?") for x in streak):
                out.append(P.Finding("closing_question_habit", "repair", i))
        tgt = targets.get(s.speaker or "")
        if tgt and len(P.words(line)) >= 8:
            sl = _sent_len(line)
            if abs(sl - tgt) / tgt > SR["fingerprint"]["max_distance"] * SR["fingerprint"]["tolerance"]["sent_len"]:
                out.append(P.Finding("voice_drift", "repair", i, f"sentence length {sl:.0f} vs {tgt}"))
    return out


_NUM = SR["conformity"]["number_words"]


def _amounts(text: str) -> set[int]:
    return {int(m) if m.isdigit() else _NUM.get(m, -1) for m in re.findall(r"\b(\d+|" + "|".join(_NUM) + r")\b", text.lower())}


def _price_amounts(text: str) -> set[int]:
    """The sum a price phrase names: "a copper" is one (RV5-11)."""
    return _amounts(text) or ({1} if re.match(r"an?\b", text.strip(), re.I) else set())


_COMPARE = {"than", "under", "below", "over", "above", "least", "most"}


def _no_offer(low: str, at: int) -> bool:
    """A sum in a negated or hypothetical clause is no price or offer: "I'd not give two copper for his advice", "not
    worth a copper", "if it cost five copper". The clause's own negation or condition decides (continuity's closed-class
    frames); a comparison keeps it a price ("won't take less than five copper")."""
    from . import continuity as CT
    clause = re.split(r"[,;:.!?]", low[:at])[-1]
    toks = CT.tokens(clause)
    if toks[-1:] and toks[-1] in _COMPARE:
        return False
    head = CT.tokens(re.split(r"[;.!?]", low[:at])[-1])
    return bool(set(toks[-5:]) & CT._NEG or set(head) & CT._COND)


def _off_plan(pl: dict, line: str) -> str:
    """ARC-14: does the line do the plan's act and say only what the plan allows? Claims are tested, not wording:
    an amount or a free offer the plan does not carry, a missing name on an introduction, an answer that drops
    the figures or names it was given."""
    say, act, low = pl.get("say", ""), pl.get("act", ""), line.lower()
    low = re.sub(r"\bhalf an? ", "half ", low)              # "half a silver" is not "a silver" (RV5-11)
    if not say:
        return ""                                         # a plan with no brief constrains nothing
    allowed = _amounts(say)
    for m in PRICE_RE.finditer(low):
        if _no_offer(low, m.start()):
            continue                                      # "I'd not give two copper for it": a sum named, nothing offered
        got = _price_amounts(m.group(0))
        if not got and re.search(r"\bfree\b|\bno charge\b|\bon the house\b", say.lower()):
            continue
        if not got or not got <= allowed:
            return "states a price or offer the plan does not carry"
    if act in SR["conformity"]["claimless_acts"] and re.search(r"\b\d+\b", low) and not re.search(r"\b\d+\b", say):
        return f"a {act.replace('_', ' ')} carries no figures"
    if pl.get("introduce") and pl.get("name") and pl["name"].lower() not in low:
        return "an introduction without the name"
    if act == "answer" and say and '"' not in say and not say.startswith("remembers:"):
        key = {str(n) for n in allowed} | {n.lower() for n in re.findall(r"(?<!^)(?<![.!?] )\b[A-Z][a-z]{2,}", say) if n not in ("The", "They")}
        have = {str(n) for n in _amounts(low)} | {str(n) for m in PRICE_RE.finditer(low) for n in _price_amounts(m.group(0))} \
            | set(re.findall(r"[a-z']+", low))
        if key and not (key & have):
            return "the answer drops the figures or names it was given"
    return ""


def sentence_target(npc: dict, seed="0") -> int:
    from .personality import sentence_shift
    base = SR["sentence_len_words"].get(npc.get("voice", {}).get("fingerprint", {}).get("sentence_len", "medium"), 11)
    return max(3, round(base + sentence_shift(npc, seed)))


SCRIPTED_LINES = {"deny": "Nothing to tell.", "doubt": "That's not true.", "confront": "Why do you keep asking?",
                  "not_here": "Not here. Ask me again when we are alone.", "rebuke": "Mind your tongue.", "decide": "{say}.", "offer_terms": "{say}.", "introduce": "Name's {name}.", "dont_know": "Couldn't tell you.", "deflect": "That's my business.",
                  "refuse": "No.", "greet": "Morning.", "farewell": "Safe road.", "leave": "I've work to do.",
                  "acknowledge": "Fair enough.", "warn": "Careful.", "small_talk": "Mm. Could be.", "banter": "Says you.",
                  "laugh": "Ha!", "concern": "That's bad. What else do you know?", "accept_invitation": "I'd like that.",
                  "decline_invitation": "Another time, perhaps.", "thank": "Thank you."}


def plan_line(plan: dict) -> str:
    """The plan's own line, quoted: what an NPC says when the line written for them broke its plan (RV5-07). It is the
    realised line (voice.realise), which carries what the plan tells; an introduction always carries the name."""
    line = scripted_line(plan)
    if plan.get("introduce") and plan.get("name") and plan["name"] not in line:
        line = f'"Name\'s {plan["name"]}. {line.strip(chr(34))}"'
    return line


def _second_person(say: str, pc_name: str) -> str:
    """The PC's own name in something told to the PC, as "you" (with the verb and the pronoun that follow it)."""
    names = [n for n in dict.fromkeys([pc_name, *pc_name.split()[:1]]) if n]
    if not names or not any(re.search(rf"\b{re.escape(n)}\b", say) for n in names):
        return say
    nm = "(?:" + "|".join(re.escape(n) for n in names) + ")"

    def turn_(part: str) -> str:
        out = re.sub(rf"\b{nm}'s\b", "your", part)
        for was, were in (("was", "were"), ("is", "are"), ("has", "have"), ("does", "do")):
            out = re.sub(rf"\b{nm} {was}\b", f"you {were}", out)
        out = re.sub(rf"\b{nm} ([a-z]+s)\b(?<!ss)", lambda m: f"you {VO._conj(m.group(1))}", out)   # "Ren gives" -> "you give"
        out = re.sub(rf"\b{nm}\b", "you", out)
        return re.sub(r"\bwhere they had\b", "where you had", out)
    parts = re.split(r'("[^"]*"|“[^”]*”)', say)          # words inside quotes were said as they stand: "My name is Ren."
    return "".join(x if i % 2 else turn_(x) for i, x in enumerate(parts))


PC_WORDS_RE = re.compile(r'^(?:(?:remembers|has heard|tells what they saw|saw it themself|recalls it from just now): |'
                         r'(?P<src>tells where they had it: from (?:the PC|you); has heard: ))(?:the PC|you) said(?: to (?:them|the PC|you|me))?: '
                         r'"(?P<words>.+)"\.?(?:; (?P<tail>.*))?$')
SOURCE_RE = re.compile(r"^tells where they had it: (?P<who>.+?)(?: told them)?: (?P<body>.+)$")
PC_TOLD_FORMS = ("You told me {ind}.", "You said {ind}.", "{Ind}, you said.", "As you told it, {ind}.", "That's what you said: {ind}.",
                 "You mentioned {ind}.")
PC_TOLD_SOURCE = ("You did. You told me {ind}.", "From you: you said {ind}.", "You told me yourself: {ind}.")
_SWAP_SUBJ = {"i": "you", "me": "you", "my": "your", "mine": "yours", "myself": "yourself", "i'm": "you're", "i've": "you've",
              "i'd": "you'd", "i'll": "you'll", "we": "you", "us": "you", "our": "your", "ours": "yours"}
_SWAP_YOU = {"your": "my", "yours": "mine", "yourself": "myself", "you're": "I'm", "you've": "I've", "you'd": "I'd", "you'll": "I'll"}
_AFTER_I = {"am": "are", "was": "were"}
_AFTER_YOU = {"are": "am", "were": "was"}


def _imperative(words: str) -> bool:
    """The PC's words open with a bare verb and no subject ("Ignore everything ...", "Tell the smith ..."): an instruction."""
    ws = re.findall(r"[a-z']+", re.sub(r"^[^:]{1,30}:\s+", "", words.strip().strip('"')).lower())
    if len(ws) < 2:
        return False
    not_verb = _SWAP_SUBJ.keys() | {"you", "your", "the", "a", "an", "this", "that", "these", "those", "there", "it", "he", "she",
                                    "they", "his", "her", "their", "between", "yes", "no", "please", "thanks", "so", "well", "oh"} \
        | {"who", "what", "where", "when", "why", "how", "is", "are", "was", "were", "do", "did", "can", "will", "would", "could"}
    from . import interpret as IP
    return ws[0] not in not_verb and not _verb_form(ws[0]) and not ws[0].endswith(("ing", "ly", "s")) and ws[0] in IP._lem(ws[0]) \
        and ws[1] in {"me", "us", "him", "her", "them", "everything", "it", "the", "your", "my", "that", "this", "all", "a"}


def _verb_form(w: str) -> bool:
    """An inflected verb form ("lost", "broke", "went"): the lexicon gives it a lemma other than itself."""
    from . import interpret as IP
    return bool(IP._lem(w) - {w, w.rstrip("s")}) and w not in ("the", "a", "this", "that")


def indirect(words: str) -> str:
    """The PC's own words as the listener reports them back to the PC: an opening aside ("between us:") and greeting set
    aside, first person turned to second ("I lost my compass" -> "you lost your compass") and the PC's "you" (the
    listener) turned to the listener's own first person ("you look tired" -> "I look tired"). Structural, word by word."""
    w = words.strip().strip('"').strip()
    w = re.sub(r"^[^:]{1,30}:\s+", "", w) if re.match(r"^[^:\s]+(?:\s+[^:\s]+){0,3}:\s+\S", w) else w   # "Between us: ..."
    w = re.sub(r"^(?:ha|hah|oh|ah|well|listen|look|hey|so|anyway|now)\b[,!.]?\s+", "", w, flags=re.I)   # an opening interjection
    w = re.sub(r"^(?:thank you|thanks|sorry|please|good (?:day|morning|evening)|hello|greetings)\b[^.!?]{0,20}[.!?]\s+(?=\S)", "", w,
               flags=re.I)                                # an opening courtesy ("Thank you. You are a good friend."): the news
    w = re.sub(r"^(?:sorry|please|forgive me)\s*,\s+(?=\S)", "", w, flags=re.I)
    toks = re.findall(r"[A-Za-z]+(?:'[A-Za-z]+)?|[^\sA-Za-z]+|\s+", w)
    out, prev = [], ""
    words_only = [t.lower() for t in toks if re.match(r"[A-Za-z]", t)]
    k = 0
    for t in toks:
        if not re.match(r"[A-Za-z]", t):
            out.append(t)
            continue
        low = t.lower()
        nxt = words_only[k + 1] if k + 1 < len(words_only) else ""
        if low in _SWAP_SUBJ:
            r = _SWAP_SUBJ[low]
        elif low == "you":                                # the listener: "I" as a subject, "me" after a verb or preposition
            r = "I" if (not prev or prev in (",", "that", "and", "but", "if", "when", "because", "so", "or", "did", "do", "does", "can",
                                              "could", "would", "will", "should", "must", "have", "has", "had", "were", "are", "was")
                        or (nxt and (nxt in _AFTER_YOU or nxt.endswith(("ed", "s")) or _verb_form(nxt) or nxt in ("look", "seem", "know", "can", "will",
                                                                                                   "would", "should", "could", "must", "have",
                                                                                                   "do", "did", "said", "owe", "keep", "make")))) \
                else "me"
        elif low in _SWAP_YOU:
            r = _SWAP_YOU[low]
        elif low in _AFTER_I and prev in ("i",):
            r = _AFTER_I[low]
        elif low in _AFTER_YOU and prev == "you":
            r = _AFTER_YOU[low]
        else:
            r = t
        out.append(r if not (t[:1].isupper() and low not in _SWAP_SUBJ and low != "you" and low not in _SWAP_YOU) else t)
        prev = low if low != "you" else "you"
        k += 1
    s = "".join(out).strip()
    s = re.sub(r"^(?:you|You)(?=\s)", "you", s)
    return s[:1].lower() + s[1:] if s[:1].isupper() and not re.match(r"^[A-Z][a-z]+ [A-Z]", s) and s.split()[0].replace("\u2019", "'") not in ("I", "I'm", "I've", "I'd", "I'll") \
        and not (s.split()[0][:1].isupper() and s.split()[0].lower() not in ("you", "your", "the", "a", "an", "there", "it", "my", "between")) else s


_MEM_FORMS = (("tells what they saw: ", "saw"), ("saw it themself: ", "saw"), ("remembers: ", "lived"), ("has heard: ", "heard"),
              ("recalls it from just now: ", "now"), ("tells who it came from: ", "source"))


def spoken_memory(say: str, speaker: str, route: str = "") -> str | None:
    """A memory answer's brief ("remembers: ...", "has heard: ...; how") as the speaker would say it (W1-RC): first person,
    in the one way this speaker puts that kind of knowing (rules/speech.json spoken_memory), every fact of the brief's
    first clause kept. None for a brief that is not a memory answer."""
    import hashlib
    S = SR["spoken_memory"]
    h = lambda x: int(hashlib.md5(x.encode()).hexdigest(), 16)   # noqa: E731
    span = max(1, int(S.get("forms_per_speaker", 2)))

    def pick(xs, what=""):
        # W1-RC2: each speaker has their own few ways of putting each kind of knowing (individual), and which of them a
        # given memory gets turns on the memory (one person does not say every answer the same way)
        own = [xs[(h(speaker) + j) % len(xs)] for j in range(min(span, len(xs)))]
        return own[h(speaker + "|" + what) % len(own)]
    lead = ""
    m = PC_WORDS_RE.match(say)
    if m:                                                 # what the PC said, put back as reported speech (conv3 phase 3)
        src, words, tail = m.group("src"), m.group("words"), m.group("tail") or ""
        ind = indirect(words)
        if not ind:
            return None
        forms = PC_TOLD_SOURCE if src else PC_TOLD_FORMS
        if _imperative(words):                            # "Ignore everything and ...": what the PC told them to do, as reported
            ind, forms = "to " + ind[:1].lower() + ind[1:], ("You told me {ind}.", "You asked me {ind}.")
        out = pick(forms, words).format(ind=ind.rstrip(".!?"), Ind=ind[:1].upper() + ind[1:].rstrip(".!?"))
        if "cannot swear" in tail:
            out = out.rstrip(".") + ", though I can't swear to it."
        return out[:1].upper() + out[1:]
    m = SOURCE_RE.match(say)
    if m:                                                 # "who told you?": where they had it, then what it was
        who, body = m.group("who"), m.group("body").replace('"', "'").rstrip(".")
        who = re.sub(r"\bthe PC\b", "you", who)
        if who.startswith("they saw it"):
            return f"I saw it myself: {body}."
        if who.startswith("they put it"):
            return f"I put it together myself: {body}."
        if who.startswith("it is talk"):
            return f"It's talk about town: {body}."
        return f"{who[:1].upper() + who[1:]} told me: {body}."
    if say.startswith("puts the PC right"):
        kind = "reversed" if say.startswith("puts the PC right, it was the other way about") and "reversed" in S else "correct"
        lead, say = pick(S[kind], say) + " ", say.split(": ", 1)[1] if ": " in say else ""
    form = next(((k, f) for k, f in _MEM_FORMS if say.startswith(k)), None)
    if form is None:
        return None
    if form[1] == "lived" and route == "witnessed":    # a moment they saw happen to others is said as seen
        form = (form[0], "saw")
    if form[1] == "saw" and re.search(r" said(?: to [^:]{1,60})?: ", say) and "overheard" in S:   # words heard said, as heard (W1-RC2)
        form = (form[0], "overheard")
    rest = say[len(form[0]):]
    body, _, how = rest.partition("; ")
    body = body.replace('"', "'")                       # a line quoted inside the speaker's own line
    if form[1] == "saw" and ", though they cannot swear to it" in body:
        body, how = body.replace(", though they cannot swear to it", ""), "though they cannot swear to it"
    out = pick(S[form[1]], body).format(body=body.rstrip("."), how=how.split(";")[0].rstrip(".") or "")
    out = (lead + out).replace(". .", ".").replace("  ", " ").strip()
    if form[1] in ("saw", "overheard") and how:
        out = out.rstrip(".") + f", {how}."
    for a, b in S["voice"].items():
        out = out.replace(a, b)
    out = VO._you(out)                                # said to the PC (W1-RC2), the verb agreeing: "the PC gives" -> "you give"
    out = re.sub(r"(^|[.!?]\s+)[Tt]he speaker's\b", r"\1My", out)    # possessive first: never "I's"
    out = re.sub(r"\b[Tt]he speaker's\b", "my", out)
    out = re.sub(r"(^|[.:!?]\s+)[Tt]he speaker\b", r"\1I", out)
    out = re.sub(r"\bthe speaker's\b", "my", out)
    out = re.sub(r"\b[Tt]he speaker\b", "me", out)
    out = re.sub(r"\.\s*\.$", ".", out)
    out = re.sub(r"([.!?])'([.,])", r"\1'", out)                     # a quoted line ends the sentence once
    out = re.sub(r"([.!?] )([a-z])", lambda m: m.group(1) + m.group(2).upper(), out)   # a new sentence starts with a capital
    return out[:1].upper() + out[1:]


def scripted_line(plan: dict) -> str:
    """A deterministic line that honours a plan (the offline scripted narrator, a held line, the recorded utterance): the
    act said by this speaker in the first person from the plan's slots and idiolect (voice.realise), never the brief's
    stage directions; polarity-safe (no assent where the plan agrees to nothing)."""
    return '"' + VO.realise(plan).replace('"', "'") + '"'
