"""Voice profiles and per-moment wants (Round 5, DLG-09/10/11, NPC-14).

A voice is a small structured profile (register, lexicon, stance, one example line) derived at read time from what
an NPC already has: traits, role and rank, sentence-length fingerprint, slant. Nothing is stored and no seed draw
order changes: ties are broken by the NPC's own stream `random.Random(f"{seed}:voice:{npc_id}")`.

`want()` picks one phrase for what this NPC is after in this moment, from goals, values, fears and mood.
"""
from __future__ import annotations

import random

from . import personality as PER
from . import relationships as REL
from . import social as SOC


def _vr():
    from .speech import SR
    return SR["voice"], SR


_LEN = {"short": -1.0, "medium": 0.0, "long": 1.0}


def profile(npc: dict, w, stage: str | None = None) -> dict:
    """{register, lexicon, stance, example, sentences}: stable for a given NPC and seed."""
    vr, SR = _vr()
    tr = PER.traits(npc, w.seed)
    fp = npc.get("voice", {}).get("fingerprint", {})
    feat = dict(tr)
    feat["rank"] = float(SOC.rank(npc))
    feat["len"] = _LEN.get(fp.get("sentence_len", "medium"), 0.0)
    rng = random.Random(f"{w.seed}:voice:{npc['id']}")
    scores = {}
    for name, weights in vr["registers"].items():
        scores[name] = vr["register_base"] + sum(wt * feat.get(k, 0.0) for k, wt in weights.items()) + rng.random() * vr["register_jitter"]
    register = max(sorted(scores), key=lambda k: scores[k])
    pool = vr["lexicon"].get(npc.get("role", ""), vr["lexicon_default"])
    lexicon = rng.sample(pool, min(3, len(pool)))
    slant = npc.get("psychology", {}).get("slant", "neutral")
    if tr["caution"] >= 1 or slant == "suspicious":
        key = "wary"
    elif tr["warmth"] >= 1 and tr["sociability"] >= 0:
        key = "open"
    elif tr["pride"] >= 1:
        key = "proud"
    elif tr["curiosity"] >= 1:
        key = "curious"
    elif tr["assertiveness"] >= 1:
        key = "blunt"
    else:
        key = "civil"
    if register == "warm" and key == "wary":              # MA-052: one card never says warm and wary at once
        key = "civil"
    stance = dict(vr["stances"])[key]
    if stage and stage in vr["familiar"]:
        stance = f"{stance}; {vr['familiar'][stage]}"
    ex = rng.choice(vr["examples"][register])
    word = lexicon[0]
    example = ex.format(w=word, W=word[:1].upper() + word[1:])
    sentences = {"clipped": "short", "plain": "medium", "flowing": "long"}[construction(npc, w, register)]   # never curt and long
    return {"register": register, "lexicon": lexicon, "stance": stance, "example": example, "sentences": sentences}


def render(pr: dict) -> str:
    return (f"register: {pr['register']}; {pr['sentences']} sentences; trade words: {', '.join(pr['lexicon'])}; "
            f"with people: {pr['stance']}; sounds like: \"{pr['example']}\"")


def want(npc: dict, w, *, act: str, guarded: bool, felt_top: str | None, price: bool, rng: random.Random) -> str:
    """One phrase: what this NPC is after in this exchange. Chosen by weight from goals, values, fears and mood."""
    from . import psychology as PSY
    from .speech import SR
    vr = SR["voice"]
    boost = vr["wants"]["boost"]
    cands: dict[str, float] = {}
    for g in PSY.goals(npc, w.state):
        line = SR["goal_lines"].get(g["kind"])
        if not line:
            continue
        wt = g["weight"]
        if g["kind"] == "keep_secret":
            wt = wt * boost if guarded else 0.0           # a secret only shapes what they want when it is in play
        elif g["kind"] == "livelihood" and price:
            wt *= boost
        cands[line] = max(cands.get(line, 0.0), wt)
    for f in npc.get("psychology", {}).get("fears", []):
        if f in SR["fear_lines"]:
            cands[f"to steer clear of {SR['fear_lines'][f]}"] = 0.5 * (boost if (guarded and f == "being found out") else 1.0)
    if act in vr["wants"]:
        cands[vr["wants"][act]] = cands.get(vr["wants"][act], 0.0) + 1.8
    if felt_top in vr["wants"]:
        cands[vr["wants"][felt_top]] = cands.get(vr["wants"][felt_top], 0.0) + 1.5
    if guarded:
        cands[vr["wants"]["secret"]] = cands.get(vr["wants"]["secret"], 0.0) + 1.5
    items = sorted((k, v) for k, v in cands.items() if v > 0)
    if not items:
        return ""
    total = sum(v for _, v in items)
    r = rng.random() * total
    for k, v in items:
        r -= v
        if r <= 0:
            return k
    return items[-1][0]


def familiar_stage(w, npc_id: str) -> str:
    return REL.stage(w.state, npc_id, w.pc)


def expression(npc: dict, w, emotion: str | None, *, public: bool = False, masked: bool = False, threat: bool = False) -> dict:
    """How this person shows a strong feeling (HUM-08, HUM-11): one style per emotion, chosen from their traits and the
    situation (masked, in public, under threat), never at random. A style is {style, tendency, act, say}: the
    tendency replaces the stock one in the plan's mood, and `act`/`say` are what the style leans to when pressed
    (a threat for fear, an insult for anger). Empty when the emotion has no styles."""
    from .speech import SR
    spec = SR["expression"].get(emotion or "")
    if not spec:
        return {}
    feat = dict(PER.traits(npc, w.seed))
    feat.update(masked=1.0 if masked else 0.0, public=1.0 if public else 0.0, threat=1.0 if threat else 0.0)
    best, top = None, None
    for name in spec["order"]:                         # a fixed order breaks ties: the same person shows it the same way
        st = spec["styles"][name]
        score = st.get("base", 0.0) + sum(wt * feat.get(k, 0.0) for k, wt in st["weights"].items())
        if top is None or score > top:
            best, top = name, score
    st = spec["styles"][best]
    return {"style": best, "tendency": st["tendency"], "act": st.get("act", ""), "say": st.get("say", "")}


# ---------- idiolect and the line realiser (conversation realism, MA-013/014/023) ----------

import hashlib as _hashlib  # noqa: E402
import json as _json  # noqa: E402
import re as _re  # noqa: E402
from pathlib import Path as _Path  # noqa: E402

RZ = _json.loads((_Path(__file__).resolve().parents[1] / "rules" / "realiser.json").read_text())
_TIC_HABIT = {"calls everyone 'friend'": "friend", "trails off": "trail", "counts things": "count",
              "quotes scripture slightly wrong": "saying", "speaks of themself in the plural": "we"}
_WARM = {"friend", "close friend", "partner", "family", "fond", "kin", "lover", "spouse"}
_COLD = {"enemy", "rival", "wary", "estranged", "betrayed"}


def _h(*parts) -> int:
    return int(_hashlib.md5("|".join(str(p) for p in parts).encode()).hexdigest(), 16)


def idiolect(npc: dict, w, stage: str | None = None) -> dict:
    """How this person talks, along separate dimensions (vocabulary, sentence construction, directness, formality,
    humour, disclosure, initiative, conflict behaviour, verbal habit), derived at read time from traits, role, rank,
    sentence-length fingerprint, tic and slant. Stable for an NPC and seed; the register is the voice profile's, and
    construction never contradicts it (a curt speaker keeps short sentences: MA-052)."""
    tr = PER.traits(npc, w.seed)
    fp = npc.get("voice", {}).get("fingerprint", {})
    rank = SOC.rank(npc)
    register = profile(npc, w, None)["register"]
    slant = npc.get("psychology", {}).get("slant", "neutral")
    vr, _ = _vr()
    lex = vr["lexicon"].get(npc.get("role", ""), vr["lexicon_default"])
    tic = fp.get("tic") or ""
    return {
        "register": register,
        "vocabulary": "rough" if register == "rough" else "learned" if (rank >= 2 or register == "formal") else
                      "trade" if npc.get("role", "") in vr["lexicon"] and tr["curiosity"] <= 0 else "plain",
        "construction": construction(npc, w, register),
        "directness": "blunt" if (tr["assertiveness"] >= 1 or register == "curt") else
                      "hedged" if (tr["caution"] >= 1 and tr["assertiveness"] <= 0) else "plain",
        "formality": "formal" if (register == "formal" or rank >= 2) else
                     "familiar" if (register in ("warm", "rough") or (stage or "") in _WARM) else "neutral",
        "humour": "dry" if (register == "wry" or (tr["curiosity"] >= 1 and tr["honesty"] <= 0)) else
                  "warm" if (tr["warmth"] >= 1 and tr["sociability"] >= 1) else "none",
        "disclosure": "guarded" if (tr["caution"] >= 1 or slant == "suspicious") else
                      "open" if (tr["warmth"] + tr["sociability"] >= 1) else "measured",
        "initiative": "asks" if (tr["curiosity"] >= 1 or tr["sociability"] >= 2) else "waits",
        "conflict": "confronts" if tr["temper"] + tr["assertiveness"] >= 2 else
                    "cold" if (tr["pride"] >= 1 or tr["warmth"] <= -1) else
                    "placates" if (tr["warmth"] >= 1 and tr["assertiveness"] <= 0) else "withdraws",
        "habit": _TIC_HABIT.get(tic, ""),
        "word": lex[_h(w.seed, npc["id"], "word") % len(lex)],
        "key": f"{w.seed}:{npc['id']}",
    }


def construction(npc: dict, w, register: str) -> str:
    """clipped | plain | flowing: the sentence-length fingerprint, reconciled with the register (a curt speaker never
    speaks in long sentences; a warm or formal sociable one never clips)."""
    tr = PER.traits(npc, w.seed)
    length = npc.get("voice", {}).get("fingerprint", {}).get("sentence_len", "medium")
    if register == "curt" or (tr["sociability"] <= -1 and length == "long"):
        length = "short"
    elif register in ("warm", "formal") and length == "short" and tr["sociability"] >= 1:
        length = "medium"
    return {"short": "clipped", "medium": "plain", "long": "flowing"}.get(length, "plain")


def _idiolect_of(plan: dict) -> dict:
    """The plan's idiolect, or a neutral one keyed by the speaker (a plan built before idiolects, or a foreign line)."""
    idi = plan.get("idiolect") or {}
    if idi:
        return idi
    regs = list(RZ["openers"])
    spk = plan.get("speaker", "")
    return {"register": regs[_h(spk, "reg") % len(regs)], "construction": "plain", "directness": "plain", "formality": "neutral",
            "humour": "none", "disclosure": "measured", "initiative": "waits", "conflict": "withdraws", "habit": "",
            "word": "the work", "key": spk}


def _own(pool: list, idi: dict, what: str, moment: str):
    """One entry of a pool: each speaker owns a few entries (their way of saying it); the moment picks among them."""
    if not pool:
        return None
    n = max(1, min(RZ["own_per_pool"], len(pool)))
    own = [pool[(_h(idi["key"], what) + j) % len(pool)] for j in range(n)]
    return own[_h(idi["key"], what, moment) % len(own)]


def _pool(table, register: str) -> list:
    if not isinstance(table, dict):
        return list(table or [])
    return list(table.get(register) or table.get("_") or [])


def _roll(idi: dict, what: str, moment: str) -> float:
    return (_h(idi["key"], "roll", what, moment) % 1000) / 1000


# ---- the plan's typed cause: its brief is one of the engine's own table entries ----

_CAUSES: list | None = None


def _causes() -> list:
    """(pattern, cause) for every brief the engine writes from its rules tables (speech.json willing / wronged /
    expression): the realiser reads a brief only to learn which typed entry it is, never to speak it."""
    global _CAUSES
    if _CAUSES is None:
        from .speech import SR
        W = SR["willing"]
        out = [(v, f"patience.{k}") for k, v in W["patience"]["say"].items() if not k.startswith("_")]
        out += [(v, f"apology.{k}") for k, v in W["apology"].items()]
        out += [(v, f"repair.{k}") for k, v in W["repair_say"].items()]
        out += [(v, f"feelings.{k}") for k, v in W["feelings"].items()]
        out += [(W["heat"]["2"][1], "heat.2"), (W["heat"]["3"][1], "hostility"), (W["coerced_say"], "coerced"),
                (W["role_answer"], "role_answer")]
        out += [(SR["wronged"][k], k) for k in ("forgive_honest", "forgive_proud", "forgive_nothing")]
        for emo, spec in ((k, v) for k, v in SR["expression"].items() if isinstance(v, dict)):
            for name, st in (spec.get("styles") or {}).items():
                if st.get("say"):
                    out.append((st["say"], f"{emo}.{name}"))
        _CAUSES = [(_re.compile("^" + _re.sub(r"\\\{\w+\\\}", ".+?", _re.escape(p)) + "$"), c) for p, c in out]
    return _CAUSES


def cause(say: str) -> str:
    """The typed entry a brief came from, or ''."""
    s = (say or "").split("; if it comes up")[0].strip()
    for rx, c in _causes():
        if rx.match(s):
            return c
    return ""


# ---- person shift: a brief's content clause, said by the speaker ----

_VP_HEAD = {"is": "am", "has": "have", "does": "do", "was": "was", "goes": "go"}
_REPORT = {"says", "remarks", "tells", "answers", "replies", "admits", "owns", "explains", "shares", "speaks", "notes", "adds"}
_FUNC_NEXT = {"it", "so", "there", "the", "them", "their", "to", "back", "up", "out", "down", "on", "off", "a", "an", "his", "her",
              "that", "what", "who", "how", "where", "nothing", "no", "little", "in", "into", "for", "with", "about", "only", "plainly"}
_NOT_VERB = {"a", "an", "the", "it", "there", "no", "one", "only", "nothing", "someone", "everyone", "nobody", "you", "your", "my",
             "his", "her", "this", "that", "these", "those", "some", "any", "all", "not", "then", "as", "if", "when", "but", "and"}
_PRON = [(r"\bthemselves\b", "myself"), (r"\bthemself\b", "myself"), (r"\btheirs\b", "mine"), (r"\btheir\b", "my"),
         (r"\bthey're\b", "I'm"), (r"\bthey've\b", "I've"), (r"\bthey'd\b", "I'd"), (r"\bthey'll\b", "I'll"),
         (r"\bthey are\b", "I am"), (r"\bthey were\b", "I was"), (r"\bthey\b", "I")]
_AGREE = {"is": "are", "has": "have", "was": "were", "does": "do"}


def _you(s: str) -> str:
    """The listener as 'you', the verb agreeing ('what the PC says' -> 'what you say')."""
    s = _re.sub(r"\b[Tt]he PC's\b", "your", s or "")
    s = _re.sub(r"\b([Tt]he PC|PC(?!-)) ([a-z]+)\b(?=( \w+|[.,;:]|$))", lambda m: (
        f"{'Y' if m.group(1)[0] == 'T' else 'y'}ou {_AGREE.get(m.group(2)) or (_conj(m.group(2)) if m.group(2).endswith('s') and not m.group(2).endswith('ss') and ((m.group(3) or '').strip().lower() in _FUNC_NEXT or not (m.group(3) or '').strip().isalpha()) else m.group(2))}"), s)
    return _re.sub(r"\b[Tt]he PC\b|\bPC\b(?!-)", "you", s)


def _conj(v: str) -> str:
    lv = v.lower()
    if lv in _VP_HEAD:
        return _VP_HEAD[lv]
    if lv.endswith("ies") and len(lv) > 4:
        return lv[:-3] + "y"
    if _re.search(r"(?:sses|shes|ches|xes|zes|oes)$", lv):
        return lv[:-2]
    if lv.endswith("s") and not lv.endswith("ss"):
        return lv[:-1]
    return lv


def _shift_pron(s: str) -> str:
    for a, b in _PRON:
        s = _re.sub(a, b, s)
    return _re.sub(r"\bI am\b", "I'm", s)


def _shift_vp(clause: str) -> str:
    """'is the smith at X' -> 'I'm the smith at X'; 'does not sell that' -> 'I do not sell that'; 'says they have no
    brother' -> 'I have no brother'; a reporting head before a colon gives the content after it."""
    c = clause.strip()
    toks = c.split()
    if not toks:
        return ""
    head = toks[0].lower().strip(",")
    if head in _REPORT:
        rest = c[len(toks[0]):].strip()
        if ": " in rest:
            return _you(rest.split(": ", 1)[1])
        if head == "speaks" and rest.startswith("of "):
            return _you(_shift_pron(_re.sub(r"^of (?:his|her|their) ", "my ", rest)))
        rest = _re.sub(r"^(?:that|so)\s+", "", rest)
        if rest.split()[:1] and rest.split()[0].lower() in ("they", "they're", "they've", "they'd", "they'll"):
            return _you(_shift_pron(_coord(rest)))
        return _you(rest)
    return _you(_shift_pron(f"I {_conj(toks[0])} {_coord(' '.join(toks[1:]))}".strip()))


def _coord(body: str) -> str:
    """A coordinated verb of the same subject ('... and means it') takes the speaker as subject too."""
    coord = lambda m: f"{m.group(1)} I {_conj(m.group(2))}" if not m.group(2).endswith("ss") else m.group(0)   # noqa: E731
    body = _re.sub(r"(, and| and) ([a-z]+s)\b(?= (\w+))", lambda m: coord(m) if m.group(3).lower() in _FUNC_NEXT else m.group(0), body)
    return _re.sub(r"(, and| and) ([a-z]+s)$", coord, body)


def _vp_initial(clause: str) -> bool:
    """A brief clause with no subject: it starts with a lower-case verb (the speaker is its subject)."""
    t = clause.strip().split()[:1]
    return bool(t) and t[0][:1].islower() and t[0].lower() not in _NOT_VERB


def first_person(say: str) -> str:
    """The content of a brief as the speaker says it: subject-less clauses take the speaker as 'I', the listener is
    'you', and statements are kept as they are."""
    parts = []
    for clause in (say or "").split("; "):
        clause = clause.strip().rstrip(".")
        if not clause or clause.startswith("if it comes up"):
            continue
        lead = _re.match(r"as for (?:themself|themselves|them), ", clause)
        if lead:                                          # 'as for themself, is courting X': the speaker, as 'me'
            parts.append("as for me, " + _shift_vp(clause[lead.end():]))
            continue
        parts.append(_shift_vp(clause) if _vp_initial(clause) else _you(clause))
    out = "; ".join(p for p in parts if p)
    for a, b in _SELF_SAYS:
        out = _re.sub(a, b, out)
    return out[:1].upper() + out[1:] if out else ""


# ---- style: the same content, as this person puts it ----

_CONTRACT = [(r"\bI am not\b", "I'm not"), (r"\bdo not\b", "don't"), (r"\bdoes not\b", "doesn't"), (r"\bwould not\b", "wouldn't"),
             (r"\bcannot\b", "can't"), (r"\bwill not\b", "won't"), (r"\bis not\b", "isn't"), (r"\bhave not\b", "haven't"),
             (r"\bI have\b(?= (?:no|heard|seen|been|had|never|got|done|told|said|nothing)\b)", "I've"), (r"\bI would\b", "I'd")]
_EXPAND = [(r"\bdon't\b", "do not"), (r"\bcan't\b", "cannot"), (r"\bwon't\b", "will not"), (r"\bI'm\b", "I am"), (r"\bI've\b", "I have"),
           (r"\bisn't\b(?! it\b)", "is not"), (r"\bwouldn't\b", "would not"), (r"\bdoesn't\b", "does not"), (r"\bI'd\b", "I would")]


def _register_words(text: str, idi: dict) -> str:
    if idi["register"] == "formal" or idi.get("vocabulary") == "learned":
        for a, b in _EXPAND:
            text = _re.sub(a, b, text)
        return text
    for a, b in _CONTRACT:
        text = _re.sub(a, b, text)
    if idi.get("vocabulary") == "rough":
        text = _re.sub(r"\bnothing\b", "nowt", text)
    return text


def _construct(text: str, idi: dict) -> str:
    if idi["construction"] == "clipped":
        text = _re.sub(r",\s+and\s+(?=I\b)", ". ", _re.sub(r";\s+", ". ", text))
    elif idi["construction"] == "flowing":
        text = _re.sub(r";\s+", ", and ", text)
    else:
        text = _re.sub(r";\s+", ". ", text)
    return _re.sub(r"([.!?] )([a-z])", lambda m: m.group(1) + m.group(2).upper(), text)


def _sentence(s: str) -> str:
    s = (s or "").strip()
    if not s:
        return ""
    s = s[:1].upper() + s[1:]
    return s if s[-1] in ".!?" else s + "."


_AN_RE = _re.compile(r"\b([Aa]) (?=(?:[aeiAEI]|[oO](?!ne\b|nce\b)|[uU](?!n[ia]|s[eu]|ti|ro)|[hH](?:our|onest|onou?r|eir)\b)\w*)")
_UNIT_RE = _re.compile(r"\b(1|one) (day|week|hour|minute)s\b", _re.I)


def polish(text: str) -> str:
    """Small grammar a template cannot know: 'a innkeeper' -> 'an innkeeper', '1 days' -> '1 day'."""
    text = _AN_RE.sub(lambda m: m.group(1) + "n ", text or "")
    return _UNIT_RE.sub(lambda m: f"{m.group(1)} {m.group(2)}", text)


# what a speaker says of themself in a brief's third person, as they say it (never 'their mind', 'as far as they know')
_SELF_SAYS = [(r"\bon their (?:own )?mind\b", "on my mind"), (r"\bas far as they (?:know|can tell|have heard)\b", lambda m: m.group(0).replace("they", "I")),
              (r"\bto their knowledge\b", "to my knowledge"), (r"\bfrightens them\b", "frightens me")]


def _fill(t: str, slots: dict, idi: dict) -> str:
    w = idi.get("word") or "the work"
    vals = {"w": w, "W": w[:1].upper() + w[1:]}
    for k, v in slots.items():
        v = str(v)
        vals[k] = v
        vals[k[:1].upper() + k[1:]] = v[:1].upper() + v[1:]
    try:
        return polish((t or "").format(**vals))
    except (KeyError, IndexError):
        return ""


ASSENT_OK = ("offer_terms", "offer_errand", "accept_errand", "accept_invitation", "accept_promise", "introduce", "fine_paid", "bribe_taken", "welcome", "teach_language")
NO_ACTS = ("refuse", "deflect", "deny", "leave", "rebuke", "warn", "confront", "not_here", "dont_know", "doubt", "bribe_refused",
           "charge_stands", "not_understood", "placate", "decline_invitation")


def polarity(plan: dict) -> str:
    """yes | offer | condition | no | open: what the plan commits the speaker to. Only 'yes' and 'offer' may sound like
    agreement; a decline, a deferral, an evasion or a non-commitment never does (MA-014)."""
    d = plan.get("decision") or (plan.get("slots") or {}).get("decision") or {}
    act = plan.get("act", "")
    if act in ("offer_terms", "offer_errand"):
        return "offer"
    if d.get("choice") == "accept":
        return "yes"
    if d.get("choice") == "condition":
        return "condition"
    if d.get("choice") == "decline" or act in NO_ACTS:
        return "no"
    if act in ASSENT_OK:
        return "yes"
    return "open"


_ASSENT_RE = None


def assent_free(text: str) -> bool:
    """No assent wording: no sentence opens by agreeing and no agreement stands anywhere (the narration plan checks'
    assent classes), nor 'could be', 'of course', 'gladly', 'fair enough', 'sure', 'all right', 'yes' or 'deal' anywhere."""
    global _ASSENT_RE
    if _ASSENT_RE is None:
        from .narration import PC_
        alt = lambda ws: "|".join(_re.escape(x) for x in sorted(ws, key=len, reverse=True))   # noqa: E731
        anywhere = set(PC_["assent_anywhere"]) | {"could be", "of course", "gladly", "fair enough", "sure", "all right", "alright",
                                                  "yes", "deal", "agreed", "very well"}
        _ASSENT_RE = (_re.compile(r"(?:^|[.!?]\s+|^\W*)(?:" + alt(PC_["assent_openers"]) + r")(?![\w'])", _re.I),
                      _re.compile(r"(?<![\w'])(?:" + alt(anywhere) + r")(?![\w'])", _re.I))
    t = (text or "").strip(" \"'")
    return not (_ASSENT_RE[0].search(t) or _ASSENT_RE[1].search(t))


def _core(plan: dict, idi: dict, moment: str) -> tuple[str, str]:
    """(line, kind) for the plan's act in this speaker's register; kind is 'content' when the line carries the plan's
    content (an answer), 'memory' for a memory answer, 'manner' when it is said from the act and cause alone."""
    act, say, reg = plan.get("act", "small_talk"), plan.get("say", ""), idi["register"]
    slots = dict(plan.get("slots") or {})
    if slots.get("for") not in (None, act):
        slots = {k: v for k, v in slots.items() if k in ("to", "ended", "role", "work")}
    A = RZ["acts"]
    cz = cause(say)
    if act in ("leave", "refuse") and plan.get("leave_reason") in ("repeat", "hostility") and not cz.startswith("patience."):
        cz = plan["leave_reason"]
    if act in ("leave", "refuse") and slots.get("ended"):
        cz = "ended"

    def pick(table, what):
        return _own(_pool(table, reg), idi, what, moment) or ""
    if act.startswith("foreign_"):
        return "Mm.", "manner"
    if act == "answer":
        from .speech import spoken_memory
        spoken = spoken_memory(say, plan.get("speaker", ""), (plan.get("answer") or {}).get("route", ""))
        if spoken:
            return spoken, "memory"
        if slots.get("item") and slots.get("price") is not None:
            item, p = slots["item"], slots["price"]
            if slots.get("standing") in RZ["price_standing"]:   # what they remember of the PC is in the price, and in how it is said
                t = _own(RZ["price_standing"][slots["standing"]], idi, "price:" + slots["standing"], moment)
                return f"{item[:1].upper() + item[1:]}? " + t.format(price=p if "{price} copper" in t else f"{p} copper"), "content"
            forms = [f"{item[:1].upper() + item[1:]} is {p} copper.", f"{p} copper for {item}.", f"{item[:1].upper() + item[1:]}? {p} copper."]
            return _own(forms, idi, "price", moment), "content"
        return _sentence(first_person(say)), "content"
    gift = _re.match(r"acknowledges the (\d+) (.+)$", say) if act == "acknowledge" else None
    if gift and A.get("acknowledge_gift"):               # something handed over: thanks, never a bare "I see."
        thing = gift.group(2).replace("_", " ")
        return _fill(pick(A["acknowledge_gift"]["_"], "acknowledge_gift"), {"thing": thing}, idi), "content"
    if act == "dont_know":
        body = first_person(say)
        if body.lower().startswith(("i do not remember", "i have heard nothing", "i do not know", "i have no view")):
            return _sentence(body), "content"
        lead = pick(A["dont_know"]["_"], "dont_know")
        return f"{lead} {_sentence(body)}".strip(), "content"
    if act in ("share_news", "share_clue", "share_rumour", "approach_town", "reveal", "explain_custom", "react_return", "doubt") \
            or act.startswith("verdict_"):
        content = slots.get("content") or (say.split(": ", 1)[1] if ": " in say else first_person(say))
        content = _you(content).rstrip(".")
        table = (A.get(act) or {}).get("_")
        if act == "share_rumour":                         # causal S2: seen with their own eyes, or only a suspicion
            for lead, key in (("tells what they saw", "share_rumour_seen"), ("passes on a suspicion", "share_rumour_suspect")):
                if say.startswith(lead) and A.get(key):
                    table = A[key].get("_")
        t = pick(table, act) if table else ""
        return (_fill(t, {"content": content}, idi) if t else _sentence(content)), "content"
    if act == "introduce" and not (plan.get("name") or slots.get("name")):
        return pick(A["greet"]["stranger"], "greet:stranger"), "manner"      # a name the listener cannot take in (a tongue not theirs)
    if act == "introduce":
        line = _fill(pick(A["introduce"]["_"], "introduce"), {"name": plan.get("name") or slots.get("name") or ""}, idi)
        if slots.get("kind") == "with_role" and slots.get("role") and slots.get("work"):
            line += " " + _fill(pick(A["introduce"]["role"], "intro_role"), slots, idi)
        return line, "manner"
    if act == "greet":
        st = plan.get("stance") or ""
        key = "warm" if st in _WARM else "cold" if st in _COLD else "known" if st else "stranger"
        if slots.get("kind") == "cold" and key != "cold":
            key = "cold_memory"                            # a grudge or broken trust the greeting remembers (MA-021)
        elif slots.get("kind") == "fond" and key in ("stranger", "known"):
            key = "fond"
        return pick(A["greet"][key], "greet:" + key), "manner"
    if act == "acknowledge":
        to, T = slots.get("to", ""), A["acknowledge"]
        if cz.startswith(("apology.", "repair.")) and cz in T:
            key = "thanks" if (cz == "apology.nothing" and to == "thanks") else cz
        elif slots.get("kind") in T:
            key = slots["kind"]
        elif to == "thanks":
            key = "thanks"
        elif to in ("request", "offer"):
            key = "noncommit"
        else:
            key = "_"
        return (_fill(pick(T[key], "ack:" + key), {**slots, "name": slots.get("name", "")}, idi) or pick(T["_"], "ack")), "manner"
    if act == "small_talk":
        T = A["small_talk"]
        key = "role_answer" if cz == "role_answer" else "grief" if slots.get("kind") == "grief" else "_"
        return _fill(pick(T[key], "st:" + key), slots, idi), "manner"
    if act == "decide":
        d = plan.get("decision") or slots.get("decision") or {}
        ch, kind = d.get("choice", "decline"), d.get("request", "")
        if ch == "decline":
            return _decline(d, idi, moment), "manner"
        sub = A["decide"][ch]
        return _fill(pick(sub.get(kind) or sub["_"], f"dec:{ch}:{kind}"), {"days": 7, **slots}, idi), "manner"
    if act == "offer_terms":
        d, T = plan.get("decision") or {}, A["offer_terms"]
        kind = d.get("request", "")
        sl = {"qty": d.get("qty", ""), "item": (d.get("item") or "").replace("_", " "), **slots}
        kind = "pc_promise" if slots.get("kind") == "pc_promise" else kind
        line = _fill(pick(T[kind], "terms:" + kind), sl, idi) if kind in T and kind != "consent" else ""
        if not line or "{" in line:
            inner = say.split(": ", 1)[1] if ": " in say else say
            line = _sentence(first_person(inner.split("; a yes from")[0]))
        return f"{line} {pick(T['consent'], 'consent')}", "terms"
    if act == "offer_errand":
        T, o = A["offer_errand"], plan.get("offer") or {}
        sl = {"qty": o.get("qty", ""), "item": str(o.get("itype", "")).replace("_", " "), "days": o.get("due_days", ""),
              "reward": o.get("reward", ""), "where": slots.get("where") or "the market"}
        return f"{_fill(pick(T['_'], 'errand'), sl, idi)} {pick(T['consent'], 'errand_consent')}", "terms"
    if act == "notice_keepsake":
        return _fill(pick(A["notice_keepsake"]["_"], "keepsake"), {"item": slots.get("item") or "that"}, idi), "manner"
    if act == "accept_comfort":
        return pick(A["accept_comfort"]["grieving" if slots.get("kind") == "grieving" else "_"], "comfort"), "manner"
    if act == "receive_forgiveness":
        T = A["receive_forgiveness"]
        key = cz if cz in T else slots.get("kind") if slots.get("kind") in T else "_"
        return pick(T[key], "forgive:" + key), "manner"
    if act in ("deflect", "refuse") and say.startswith("will not talk about ") and ": " in say:
        what = first_person(say[len("will not talk about "):].split(": ", 1)[0])
        what = what[:1].lower() + what[1:]
        return _fill(pick(A[act]["decline"], act + ":decline"), {"what": what}, idi), "manner"
    if act in A:
        T = A[act]
        key = cz if cz in T else slots.get("kind") if slots.get("kind") in T else "_"
        if act == "warn" and key == "_" and slots.get("to") == "threat":
            key = "threat"
        if act == "leave" and key == "_" and cz.startswith("patience."):
            key = "patience.busy"
        return _fill(pick(T[key], f"{act}:{key}:{slots.get('ended', 0)}"), slots, idi), "manner"
    return _sentence(first_person(say)) or "Hm.", "content"


def _decline(d: dict, idi: dict, moment: str) -> str:
    """No, in this person's way, with a reason when it is a fact the listener needs (they do not sell it) or the speaker
    is open enough to give one (disclosure); a cold refusal gives none."""
    reasons = [r for r in (d.get("reasons") or []) if r in RZ["decline_reasons"]]
    hard = [r for r in reasons if r in RZ["hard_reasons"]]
    item = (d.get("item") or "that").replace("_", " ")
    core = _own(_pool(RZ["acts"]["decide"]["decline"], idi["register"]), idi, "decline", moment)
    if hard:
        why = _sentence(RZ["decline_reasons"][hard[0]].format(item=item))
        return why if idi["directness"] == "blunt" else f"{core} {why}"
    rate = {"open": RZ["rates"]["reason_open"], "measured": RZ["rates"]["reason_measured"]}.get(idi.get("disclosure", ""), 0.0)
    why = RZ["decline_reasons"][reasons[0]] if reasons and _roll(idi, "why", moment) < rate else ""
    return f"{core} {_sentence(why)}" if why else core


def _dress(line: str, kind: str, plan: dict, idi: dict, moment: str) -> str:
    """The idiolect's touches on a line: an opener, a term of address, a verbal habit, an aside, a question back. None of
    them changes what the line commits to, and none is added to terms (a yes binds exactly what they say)."""
    act, pol, reg, R = plan.get("act", ""), polarity(plan), idi["register"], RZ["rates"]
    line = _register_words(line, idi)
    if kind == "content":
        line = _construct(line, idi)
    if kind == "terms":
        return line
    hostile = act in ("rebuke", "warn", "refuse", "leave", "confront") or plan.get("stance") in _COLD
    quiet = act in ("accept_comfort", "react_return", "share_news", "leave", "not_here") or line.startswith("...")
    opener = ""
    bare = len(line.split()) <= 1 or _re.match(r"(?:Oh|Ah|Hm|Well|Mm|Eh|Huh|Hah|Ach)\b", line)
    if not quiet and not bare and act != "introduce" and _roll(idi, "opener", moment) < R["opener"]:
        opener = _own(RZ["openers"][reg], idi, "opener", moment) or ""
    addr = ""
    if idi.get("habit") == "friend" and not hostile:
        addr = "friend"
    elif not quiet and _roll(idi, "addr", moment) < R["address"]:
        key = "cold" if hostile else idi["formality"]
        addr = _own(RZ["address"].get(key, [""]), idi, "address:" + key, "") or ""
    if addr:
        m = _re.search(r"[.!?]", line)
        if m and m.start() > 0 and len(line[:m.start()].split()) <= 6:
            line = f"{line[:m.start()]}, {addr}{line[m.start():]}"
    tail, habit = "", idi.get("habit", "")
    if habit and _roll(idi, "habit", moment) < R["habit"]:
        if habit == "trail" and line.endswith("."):
            line = line[:-1] + "..."
        elif habit == "count" and kind == "content":
            line = "One thing: " + lower_start(line)
        elif habit == "saying" and act in ("small_talk", "acknowledge") and not hostile:
            tail = _own(RZ["asides"]["saying"], idi, "saying", moment)
        elif habit == "we":
            line = _re.sub(r"\bI'm\b", "we're", _re.sub(r"\bI've\b", "we've", _re.sub(r"\bI\b", "we", _re.sub(r"\bI am\b", "we are", _re.sub(r"\bI was\b", "we were", _re.sub(r"\bam I\b", "are we", _re.sub(r"\bmy\b", "our", _re.sub(r"\bme\b", "us", _re.sub(r"\bmyself\b", "ourselves", line)))))))))
            line = _re.sub(r"([.!?] )([a-z])", lambda m: m.group(1) + m.group(2).upper(), line[:1].upper() + line[1:])
    if not tail and idi.get("humour") in ("dry", "warm") and act in ("small_talk", "acknowledge", "answer") and not hostile \
            and _roll(idi, "aside", moment) < R["aside"]:
        tail = _own(RZ["asides"][idi["humour"]], idi, "aside", moment)
    if not tail and not addr and (len(line.split()) >= 2 or act in ("leave", "refuse", "decide")) \
            and _roll(idi, "filler", moment) < R["filler"]:
        fl = RZ["fillers"][reg]                            # a personal verbal habit: this speaker's own filler
        tail = fl[_h(idi["key"], "filler") % len(fl)]
    if tail:
        m = _re.search(r"[.!?]+(?:\s|$)", line)          # a run of stops is one end: "know..." ends at its first dot, not its last
        if m and line[m.start()] in ".!" and m.group(0).strip() in (".", "!") and not line[:m.start()].endswith(","):
            line = f"{line[:m.start()]}, {tail}{line[m.start():]}"   # a line that trails off ("know...") takes no filler, as meant:
                                                                     # never "would know.., as it were."
    if idi.get("initiative") == "asks" and act in ("small_talk", "greet", "answer") and pol == "open" \
            and not line.endswith("?") and _roll(idi, "ask", moment) < R["question_back"]:
        line = f"{line} {_own(RZ['questions_back'][reg], idi, 'askback', moment)}"
    if opener:
        lower = not opener.endswith(".") and (line.split()[:1] and line.split()[0].lower().strip(",") in _STARTERS
                                              or not _re.match(r"(?:I\b|I'|[A-Z][a-z]+ [A-Z])", line))
        line = f"{opener} {lower_start(line) if lower else line}"
    return line.strip()


_I_FORM = _re.compile(r"I(?:\b|['\u2019](?:m|ve|d|ll|s)\b)")


def lower_start(line: str) -> str:
    """The line with its first letter lowered to follow an opener ("One thing: there's ..."), never the pronoun I in any
    form ("I", "I've", "I'd", "I'll", "I'm": found cycling games as "One thing: i've no view on that")."""
    return line if _I_FORM.match(line) else line[:1].lower() + line[1:]


_STARTERS = {"that", "this", "the", "there", "it", "what", "who", "where", "when", "why", "how", "if", "but", "and", "so", "not", "no",
             "nothing", "nobody", "we", "you", "they", "he", "she", "those", "these", "some", "any", "all", "here", "now", "then", "just",
             "only", "do", "does", "did", "can", "could", "would", "will", "is", "are", "was", "were", "have", "has", "had", "a", "an"}
_FOLD_DROP = {"you", "your", "pc", "pc's", "the", "is", "are", "has", "have", "was", "were", "do", "does"}


def _fold(v) -> str:
    """A plan field as the same key whether it reads 'the PC is' (the plan) or 'you is' (the narrator's view of it)."""
    return " ".join(x.rstrip("s") for x in _re.findall(r"[a-z0-9']+", str(v or "").lower()) if x not in _FOLD_DROP)


def _fit(line: str, plan: dict) -> str:
    """Within the plan's word cap: trailing sentences that are style (a question back, an aside) go first."""
    cap = int(plan.get("max_words") or 20)
    sents = _re.split(r"(?<=[.!?])\s+", line)
    while len(sents) > 1 and len(" ".join(sents).split()) > cap * 1.4:
        sents.pop()
    return " ".join(sents)


def realise(plan: dict) -> str:
    """The planned act said by this speaker, first person, from the plan's slots and the speaker's idiolect (MA-013,
    MA-023): never the brief's stage directions or reasons; no assent wording where the plan agrees to nothing
    (MA-014). Deterministic for a plan: the scripted narrator, a held line and the recorded utterance are one text."""
    idi = _idiolect_of(plan)
    moment = "|".join(_fold(plan.get(k, "")) for k in ("act", "topic", "want", "say")) + "|" + str((plan.get("slots") or {}).get("ended", ""))
    line, kind = _core(plan, idi, moment)
    if kind == "memory":
        op = _own(RZ["openers"][idi["register"]], idi, "opener", moment) or "" if _roll(idi, "opener", moment) < RZ["rates"]["opener"] else ""
        line = f"{op} {line}".strip()
    else:
        line = _dress(line, kind, plan, idi, moment)
    if polarity(plan) in ("no", "open", "condition") and not assent_free(line):
        core = _core(plan, idi, moment)[0]               # the touches may not add agreement: drop them, then the wording
        line = core if assent_free(core) or kind != "manner" else \
            _core(dict(plan, act="refuse" if polarity(plan) == "no" else "small_talk", say="", slots={}), idi, moment)[0]
    if (plan.get("slots") or {}).get("approach") and not line.startswith(tuple(RZ["approach_openers"][idi["register"]])):
        line = f"{_own(RZ['approach_openers'][idi['register']], idi, 'approach', moment)} {line}"   # they speak first: a call-out
        line = _re.sub(r"([.!?] )([a-z])", lambda m: m.group(1) + m.group(2).upper(), line)
    role = (plan.get("slots") or {}).get("role")
    if role:                                              # they do not call themself by their trade: 'the fiddler's ring' is 'my ring'
        q = _re.escape(role)
        line = _re.sub(rf"\b[Tt]he {q}'s\b", "my", line)
        line = _re.sub(rf"\b(to|from|with|for|by|against|about|at) the {q}\b", r"\1 me", line)
    line = polish(_fit(_you(line), plan))
    return line[:1].upper() + line[1:] if line else "Hm."
