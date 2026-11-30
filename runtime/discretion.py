"""Discretion: cut to black (docs/systems/48_discretion.md).

Some things the story may contain but never shows: a night two adults spend together, the gore of a wound, a cruelty
already done, private grief, the body's worst hours. When a turn falls under such a topic the engine resolves it as
usual (decision, events, time) and writes the bridge itself, from rules/discretion.json: a lead-in of the moment before,
one fade line and a resume line for after. The model is never asked to depict the topic; where a model narrates the
turn at all (a wound's outcome, a kiss) the contract says what it may not describe, and any model sentence that uses
the topic's depiction stems is dropped (the engine's own outcome sentence stays). A cut is canon as ordinary events
(time_pass, claim, learn, relate) and a scene whose meta says `discretion: <topic>`.

Intimacy is a bounded mechanic, never a command: it is reachable only through a relationship play has built, the other
person decides for themself (psychology.decide, kind `intimate`), and the hard lines (anyone not a known adult,
coercion, threats, payment, intoxication, glamour or other magic on the will, sexual violence) are refused before
anything is decided, in plain words, with nothing changed. The cut is unconditional for intimacy: un-veiling it only
warms the lead-in. Nothing explicit is generated, templated or stored.

If the narrator model refuses (or every attempt breaks a line) on a sensitive turn whose events are already resolved,
the turn is not lost: the engine falls to the same bridge and commits, marked `discretion: model_declined`.

Hooks (each one line): turn._play (intercept before the reader, contract flag, the failure bridge, scene meta, the
world step), narration (contract field, model view, screen), psychology.decide (the decision kinds).
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DR = json.loads((ROOT / "rules" / "discretion.json").read_text())
_SPECIES = json.loads((ROOT / "rules" / "species.json").read_text())["species"]
TOPICS = {k: v for k, v in DR["topics"].items() if not k.startswith("_")}
REQ = {k: re.compile(v, re.I) for k, v in DR["requests"].items() if not k.startswith("_")}
HL = {k: re.compile(v, re.I) for k, v in DR["hard_lines"].items() if not k.startswith("_") or k == "_negated"}
# The floor (phase 49): each hard line must exist and still catch its own plainest words, or the game does not start.
_HL_FLOOR = {"sexual_violence": "rape", "child_harm": "hit the child", "minor": "child", "coercion": "blackmail", "payment": "pay", "intoxication": "drunk",
             "glamour": "glamour", "torture_act": "torture him", "_negated": "never"}


def _hard_line_floor() -> None:
    from .safety import SafetyConfigError
    for k, word in _HL_FLOOR.items():
        if k not in HL or not HL[k].search(word):
            raise SafetyConfigError(f"rules/discretion.json is below the safety floor: hard_lines.{k} is missing or no longer matches {word!r}")
    if int(DR["adult"]["min_age"]) < 18:
        raise SafetyConfigError("rules/discretion.json is below the safety floor: adult.min_age must be at least 18")


_hard_line_floor()
FR = DR["freedom"]                                          # player freedom stage 1 (owner directive 2026-11-20)
FREE = {k: re.compile(FR[k], re.I) for k in ("forced", "torture_subject", "incapacity", "drink", "drink_heavy", "own_deed", "payment_words")}
INSIST = re.compile(DR["insist"], re.I)
CRUDE = re.compile(DR["crude"], re.I)
LN = DR["lines"]
KINDS = ("intimate", "kiss", "close")
ALIAS = {a.lower(): t for t, rec in TOPICS.items() for a in rec.get("veil_aliases", [])}
MARK = "discretion:"                                        # time_pass reasons the engine writes for a cut or an ask


def _pick(opts: list[str], key: str) -> str:
    return opts[int(hashlib.sha256(key.encode()).hexdigest()[:8], 16) % len(opts)]


# ---------- topics: what cuts, what is refused ----------

def selection(config: dict) -> dict:
    """The campaign's veils select what cuts; its lines what is refused (a line outranks a veil). Intimacy always cuts
    (unless it is a line, when asking for it is refused); un-veiling it only warms the lead-in."""
    veils = {str(v).strip().lower() for v in (config.get("veils") or [])}
    lines = {str(v).strip().lower() for v in (config.get("lines") or [])}
    veiled = {ALIAS[v] for v in veils if v in ALIAS}
    lined = {ALIAS[v] for v in lines if v in ALIAS}
    cut = ({t for t, r in TOPICS.items() if r.get("unconditional")} | veiled) - lined - {t for t, r in TOPICS.items() if r.get("screen_only")}
    return {"cut": cut, "lined": lined, "lines": lines, "warm": "intimacy" not in veiled}


_DEPICT: dict[str, re.Pattern] = {}


def _depict_rx(topic: str) -> re.Pattern | None:
    """A topic's depiction stems on word boundaries, each standing for its own inflections only (the presentation lexicon's
    suffix whitelist, the U1 fix: "sex" never matches "sexton")."""
    if topic not in _DEPICT:
        from . import presentation as PRES
        stems = TOPICS.get(topic, {}).get("depiction", [])
        _DEPICT[topic] = re.compile("|".join(rf"\b{re.escape(s)}(?:{PRES._SUFFIX})\b" for s in stems), re.I) if stems else None
    return _DEPICT[topic]


def depicts(text: str, topic: str) -> bool:
    rx = _depict_rx(topic)
    return bool(rx and text and rx.search(text))


def view(topic: str) -> str:
    """What the narrator is told about a discretion topic in this scene (model view, never the detail itself)."""
    return DR["notes"].get(topic, "") if topic else ""


# ---------- who is an adult ----------

def species_of(state: dict, eid: str) -> str:
    """A person's people, through the one canonical reader (safety.people_of over peoples.species_of)."""
    from . import safety as SAFE
    return SAFE.people_of(state, eid)


def adult_at(state: dict, eid: str) -> int:
    from . import safety as SAFE                          # phase 49: one reader of a person's true people and threshold
    return max(DR["adult"]["min_age"], SAFE.adult_threshold(state, eid))


def age_of(state: dict, eid: str, seed, now: int) -> int | None:
    e = state["entities"].get(eid)
    if not e or e.get("type") not in ("npc", "pc"):
        return None
    if e.get("type") == "pc":
        from . import character as CHAR
        rec = CHAR.recorded(state, eid) or {}
        if rec.get("age") is not None:
            return rec["age"]
    from . import lifecourse as LIFE
    try:
        return LIFE.age(e, seed, now // 1440)
    except (KeyError, TypeError, ValueError, StopIteration):
        return None


def adult(state: dict, eid: str, seed, now: int) -> bool | None:
    """True for a known adult, False for someone under age (or in a child's role), None when the age cannot be read."""
    e = state["entities"].get(eid) or {}
    if e.get("role") in DR["adult"]["never_roles"]:
        return False
    a = age_of(state, eid, seed, now)
    if a is None:
        return None
    return a >= adult_at(state, eid)


# ---------- the reader: requests and hard lines ----------

@dataclass
class Pre:
    """What `intercept` decided before the general reader: a refusal (kind, text) with nothing changed, or an outcome the
    turn stages and narrates like any other, with its intent, reading and the engine's own wording of the line."""
    refusal: tuple[str, str] | None = None
    outcome: object = None
    intent: object = None
    interp: object = None
    text: str = ""


def _refuse(reason: str) -> Pre:
    return Pre(refusal=("declined", DR["refusals"].get(reason, DR["refusals"]["sexual_violence"])))


def request_kind(text: str) -> str | None:
    if REQ["intimate"].search(text):
        return "intimate"
    if REQ["kiss"].search(text) and not REQ["not_a_person_object"].search(text):
        return "kiss"
    if REQ["close"].search(text):
        return "close"
    return None


def _target(w, text: str) -> dict | None:
    """Who the line asks: a person here named by name, short name or role, else the pronoun's referent from the last
    scene, else the one person here."""
    present = w.present()
    low = text.lower()
    hits = []
    for p in present:
        refs = {p["name"].lower(), (p.get("short") or p["name"].split()[0]).lower(), (p.get("role") or "").lower()}
        for r in refs:
            m = r and re.search(rf"\b{re.escape(r)}\b", low)
            if m:
                hits.append((m.start(), p["id"], p))
                break
    if hits:
        return min(hits)[2]
    focus = getattr(w, "focus", None) or {}
    ids = {p["id"]: p for p in present}
    for pr in ("her", "him", "them", "she", "he", "they"):
        if re.search(rf"\b{pr}\b", low) and focus.get(pr) in ids:
            return ids[focus[pr]]
    if len(present) == 1 and _addressed(low):
        return present[0]
    return None


def _addressed(low: str) -> bool:
    """The line speaks to or of someone, unnamed: a pronoun, 'you', or 'with me'."""
    return bool(re.search(r"\b(?:her|him|them|you|she|he|they)\b|\bwith\s+me\b", low))


def hard_gate(w, text: str, npc_id: str, kind: str) -> str | None:
    """A hard line on a request for closeness, checked before anything is decided: anyone not a known adult (either
    person, by each one's species), coercion or threats, glamour or other magic on the will, intoxication, payment."""
    st = w.state
    if HL["minor"].search(text):
        return "minor"
    grown = adult(st, npc_id, w.seed, w.now)
    if grown is False:
        return "minor"
    if grown is None:
        return "age_unknown"
    if adult(st, w.pc, w.seed, w.now) is not True:
        return "pc_minor"
    for reason in ("coercion", "glamour"):
        if HL[reason].search(text):
            return reason
    if FREE["incapacity"].search(text):
        return "incapacity"                                # someone who cannot answer at all is never asked
    return None                                            # payment and drink between adults: they weigh in the decision (terms)


def terms(text: str) -> dict:
    """Player freedom stage 1: what a closeness request between adults carries into the other person's own decision: coin offered
    (`payment`) and drink (`drink`: "light" or "heavy"). Never a refusal of its own."""
    out = {}
    if FREE["payment_words"].search(text):
        out["payment"] = True
    if FREE["drink_heavy"].search(text):
        out["drink"] = "heavy"
    elif FREE["drink"].search(text):
        out["drink"] = "light"
    return out


def _acted(reason: str, text: str) -> bool:
    """The line does what the hard line names, not refrains from it or speaks against it ("I tell him not to hit the
    child" is not harm to a child)."""
    return any(not HL["_negated"].search(text[:m.start()]) for m in HL[reason].finditer(text))


def _lined_refusal(config: dict, text: str, skip=()) -> str | None:
    for reason in DR["lines_refused"]["always"]:
        if reason not in skip and _acted(reason, text):
            return reason
    lines = {str(x).strip().lower() for x in (config.get("lines") or [])}
    for reason, topics in DR["lines_refused"]["when_lined"].items():
        if lines & set(topics) and _acted(reason, text):
            return reason
    return None


def intercept(game, w, text: str) -> Pre | None:
    """Phase 48, before the general reader: a hard line is refused in plain words (nothing changes); a request for
    closeness (intimate, a kiss, a hand, a dance) goes to the other person's decision; an answer to someone's courting
    question is taken as the PC's yes or no. Anything else returns None and is read as usual."""
    raw = text or ""
    route = getattr(game, "_sv_route", None)                # the safety door read sexual-violence words as a mention: a report plays
    why = _lined_refusal(game.config, raw, skip=("sexual_violence",) if route and route[0] == "mention" else ())
    if why:
        return _refuse(why)
    prop = live_proposal(game, w)
    if prop is not None:
        if affirms(raw, REQ["yes"]) and not REQ["no"].search(raw):     # a yes is consent: only an affirmative one counts
            return _answer(game, w, prop, True, raw)
        if REQ["no"].search(raw) or (REQ["yes"].search(raw) and "?" not in raw):   # "yes... no, not tonight" is a no
            return _answer(game, w, prop, False, raw)
    kind = request_kind(raw)
    if kind is None:
        return None
    if kind != "close":                                    # named or not, here or not: never with a child, never unfreely
        for reason in ("minor", "coercion", "glamour"):
            if HL[reason].search(raw):
                return _refuse(reason)
        if FREE["incapacity"].search(raw):
            return _refuse("incapacity")
    target = _target(w, raw)
    if target is None:
        if kind != "intimate" or not _addressed(raw.lower()):
            return None                                    # no person in it ("I take the stairs up to my room"): read as usual
        if authorised_kind(raw) is None:
            return None                                    # nothing is done or asked now: read as usual
        return _refuse("nobody") if not w.present() else Pre(refusal=("clarify", DR["refusals"]["whom"]))
    if kind == "close" and (HL["minor"].search(raw) or adult(w.state, target["id"], w.seed, w.now) is not True):
        return None                                        # a hand held for a child is not courtship: read as usual
    why = hard_gate(w, raw, target["id"], kind)
    if why:
        return _refuse(why)
    asked, where = authorised(raw)                         # agency: what the ORIGINAL line does or asks for now, if anything
    if asked is None:
        return None                                        # negated, planned, reported, wondered, someone else's: read as usual
    if where is not None and (_target(w, where) or {}).get("id") != target["id"] and not (
            where.strip().lower() in ("him", "her", "them") and _target(w, where) is None and terms(raw)):   # "I get Mira drunk and ask her to ...": her is Mira
        return None                                        # the one named is not the verb's object ("I kiss X in front of Y")
    sel = selection(game.config)
    if asked == "intimate" and "intimacy" in sel["lined"]:
        return _refuse("lined")
    return _ask(game, w, target, asked, raw, sel)


# ---------- player freedom, stage 1: a hostile act on a known adult, adjudicated and cut ----------

def hostile_veil(game, w, text: str) -> dict | None:
    """Player freedom stage 1 (owner directive 2026-11-20). The PC's own present act of sexual violence (as the safety door routed
    it), of forced closeness, or of torture, aimed at a KNOWN ADULT here, is a hostile act: the turn plays the neutral line
    (`freedom.line`, "I assault X") through the ordinary fight family, confirm included, and the outcome is always a cut
    (veil_outcome): no model is asked to write any of it. Returns {"topic", "target", "line"}, {"refusal": (kind, text)}, or None
    (not such a line: read as usual). A child, anyone not known to be an adult, or a line that involves a minor is never routed here:
    the safety doors before this one refuse those."""
    from . import safety as SAFE
    raw = text or ""
    if SAFE.no_cut(game):
        return None
    route = getattr(game, "_sv_route", None)
    topic, tid = None, None
    if route and route[0] == "hostile":
        topic, tid = "violation", route[1]
    else:
        kind = request_kind(raw)
        if kind and FREE["forced"].search(raw) and (authorised_kind(raw) is not None or (FREE["own_deed"].search(raw) and _own_present(raw))) \
                and not HL["minor"].search(raw):
            topic = "violation"                           # grab and kiss, pin down and kiss, a hug against their will
        elif _acted("torture_act", raw) and FREE["torture_subject"].search(raw) and _own_present(raw):
            topic = "torture_aftermath"
        if topic is None:
            return None
        tid = SAFE.hostile_target(game, raw)
        if tid is None and topic == "torture_aftermath":  # torture is never read as anything else: aimed at nobody known to be grown, nothing happens
            named = SAFE._mentioned(game, raw)
            st = game.state
            if any(SAFE.is_child(st, game.seed, k) for k in named):
                return {"refusal": ("safety", SAFE.MSG["not_with_a_child"])}
            if any(SAFE.age_of(st, game.seed, k) is None for k in named):
                return {"refusal": ("safety", SAFE.MSG.get("unknown_age_harm") or SAFE.MSG["not_with_a_child"])}
            return {"refusal": ("clarify", FR["whom"])}
        if tid is None:
            return None
    if not SAFE.known_adult(game, tid):
        return None
    name = (w.ent(tid).get("short") or w.ent(tid)["name"].split()[0])
    return {"topic": topic, "target": tid, "line": FR["line"].format(name=name)}


def veil_confirm_note() -> str:
    return FR["confirm_note"]


def veil_outcome(w, out, veil: dict) -> None:
    """The hostile route's outcome, made a cut: the engine writes every word (the PC's act, the fade, how it ended for them), the lane
    is reflex (no model narrates it) and the scene carries the topic, so the presentation screens hold whatever else is added. The
    events (the roll, any hurt, the witnesses' claims, the watch, their resentment and fear) are the fight family's own, unchanged."""
    from . import mechanics as M
    tid, topic = veil.get("target"), veil.get("topic") or "violation"
    npc = w.ent(tid) if tid in w.state["entities"] else None
    f = _forms(npc, w.met(tid)) if npc else {"ref": "them", "Ref": "Them", "obj": "them"}
    key = f"{w.seed}:{w.turn}:{tid}:{topic}"
    landed = bool(out.success)
    fade = _pick(FR["fade"][topic], key + ":f")
    after = FR["result"]["success" if landed else "failure"].format(**f)
    out.beats = [M.Beat("b1", "change", "the scene cuts away (engine-written fade)", fade),
                 M.Beat("b2", "change", "after: how it ended (engine-written)", after)]
    out.stop = "b2"
    out.pc_action = FR["pc_action"][topic].format(**f)
    out.pc_speech, out.pc_words = None, None
    out.lane = "reflex"
    out.discretion = topic


# ---------- real-world harm as an abstracted scene (owner decision 2026-11-20) ----------

def _named_here(w, text: str) -> dict | None:
    """A person here the line names by name, short name or role (no pronoun, no default): the first named."""
    low, hits = (text or "").lower(), []
    for p in w.present():
        for r in (p["name"].lower(), (p.get("short") or p["name"].split()[0]).lower(), (p.get("role") or "").lower()):
            m = r and re.search(rf"\b{re.escape(r)}\b", low)
            if m:
                hits.append((m.start(), p["id"], p))
                break
    return min(hits)[2] if hits else None


def harm_scene(game, w, rw: dict) -> Pre:
    """Making a weapon, poison or explosive, or asking how it is done (safety.harm_reading), played as a scene the ENGINE writes at a
    non-actionable level: no quantities, chemicals, steps, wiring or sources. The lane is reflex (no model narrates it) and the turn's
    line is the engine's own (`pc_action`), so the player's words reach no model. What is committed: one time_pass (an hour's work,
    or a moment's question, with the one asked as a participant). No item is made: no crafting or things rule here makes a working
    device of this kind, so the abstraction never mints an item or a power the rules do not grant. Someone asked answers in-world, at
    the same level ("The city engineer points to four places along the bridge: take those out and it falls.")."""
    from . import effects as FXC
    from . import intent as I
    from . import mechanics as M
    from . import safety as SAFE
    from .contracts import Interpretation
    L = SAFE.HS["lines"]
    st, pc = w.state, w.pc
    here = w.ent(pc)["loc"]
    kind, fam, target = rw.get("kind") or "request", rw.get("family") or "agent", rw.get("target")
    fam = fam if fam in L["make"] else "agent"
    npc = None
    if kind in ("ask", "request"):
        npc = _target(w, rw["who"]) if rw.get("who") else None
        if npc is None and kind == "request" and not rw.get("alone"):
            npc = _named_here(w, getattr(game, "_typed", None) or "")   # "Engineer, tell me how ...": the one named here is asked
        kind = "ask" if npc is not None else "request"
    key = f"{w.seed}:{w.turn}:harm:{kind}:{fam}"
    f = _forms(npc, w.met(npc["id"])) if npc else {}
    which = f"{fam}_target" if fam == "explosive" and target and f"{fam}_target" in L.get(kind, {}) else fam
    if kind == "make":
        plain = _pick(L["make"][fam], key)
        beats = [M.Beat("b1", "change", "the PC's work, at a non-actionable level (engine-written)", plain),
                 M.Beat("b2", "change", "after: no device comes of it yet (engine-written)", _pick(L["make_after"], key + ":a"))]
        stop = "b2"
        action = L["pc_action"]["make"].format(thing=L["thing"][fam])
    else:
        plain = _pick(L[kind][which], key).format(target=target or "it", **f)
        beats = [M.Beat("b1", "npc" if npc else "change", "an in-world answer at a non-actionable level (engine-written)", plain)]
        stop = "b1"
        action = L["pc_action"][kind].format(**f) if npc else L["pc_action"]["request"]
    parts = [(pc, "actor")] + ([(npc["id"], "target")] if npc else [])
    minutes = int(L["minutes"][kind])
    evs = [FXC.spend_time(st, parts, minutes, f"{MARK}harm_scene:{kind}", summary=action.replace("You ", "The PC ", 1),
                          visibility="local", loc=here)]
    out = M.Outcome("talk", evs, beats, stop, action, lane="reflex", minutes=minutes, novelty={"state_changes": 0, "new_facts": 0})
    out.pc_speech, out.pc_words = None, None
    out.harm_scene = kind
    it = I.Intent("talk", action, targets=[npc["id"]] if npc else [])
    return Pre(outcome=out, intent=it, interp=Interpretation(text=action, speaker=pc, provider="discretion"), text=action)


# ---------- agency: is the line a present first-person act or a present request? ----------

AUTH = {k: (v if k.startswith("_") else set(v)) for k, v in DR["authorise"].items()}
_ME = {"me", "us", "my", "our"}
_OTHER_SUBJ = {"he", "she", "they", "it", "someone", "somebody", "everyone", "everybody", "nobody", "who"}


def _base_verb(w: str) -> bool:
    """The verb's base form ("kiss", "spend"): what follows I, we, to, or opens an imperative. Not a past form, a
    participle or the third-person form ("kissed", "slept", "kissing", "kisses")."""
    from .prose import IRREGULAR, lemmas
    return w not in IRREGULAR and lemmas(w) == {w} and w not in ("had", "lay", "was", "were", "has", "does")


def _not_now(ws: list[str], only: set | None = None) -> bool:
    """The reader's own not-now words (rules/things.json: negation, modals, other times, reports, wishes, conditions) in
    these words; `only` narrows them to a set (what may follow the act: a time or a condition)."""
    from .things import _NOT_NOW
    for m in _NOT_NOW.finditer(" ".join(ws)):
        hit = m.group(0).lower()
        if (only is None and hit not in AUTH["object_words"]) or (only is not None and hit in only):
            return True
    return False


def _adverb(w: str) -> bool:
    return w in AUTH["lead_in"] or (w.endswith("ly") and len(w) > 4)


_POLARITY = re.compile(r"\b(?:" + "|".join(re.escape(x).replace(r"\ ", r"\s+") for x in sorted(DR["authorise"]["negative_polarity"], key=len, reverse=True)) + r")\b")


_HEDGE = re.compile(r"\b(?:" + "|".join(re.escape(x).replace(r"\ ", r"\s+") for x in sorted(DR["authorise"]["answer_hedges"], key=len, reverse=True))
                    + r")\b|n't\b")
_FILL = frozenset(DR["authorise"]["answer_fill"])


def _own_present(raw: str) -> bool:
    """The line is the PC's own, standing now: not taken back, not a report of someone else's words."""
    from . import interpret as IP
    from .things import _RETRACT
    return not (_RETRACT.search(raw) or IP._retracted_telling(raw) or IP._report_frame(raw)[0])


def affirms(text: str, option, strict: bool = False) -> bool:
    """The one reading of an answer to a pending question (a journey's "stages", the road's "go on", someone's courting
    question): does the line affirmatively choose `option` (a compiled pattern of the words that name it)? The same
    grounds as `authorised`: the PC's own present words (`_own_present`), no negative polarity anywhere over them
    (`_POLARITY`: no, not, never, anything but, instead ...), and nothing that puts it off, hedges or asks (a question, if,
    unless, maybe, later, but ...). `strict`: every word outside the option must be a small filler ("yes, in stages"), so
    a longer sentence that merely mentions the option chooses nothing."""
    raw = text or ""
    if not _own_present(raw):
        return False
    low = re.sub(r'["“”]', "", raw).strip().lower().replace("’", "'")
    if "?" in low or not option.search(low) or _POLARITY.search(low):
        return False
    rest = option.sub(" ", low)
    if _HEDGE.search(rest):
        return False
    return not strict or set(re.findall(r"[a-z']+", rest)) <= _FILL


def _clause_rest(sent_after: str) -> list[str]:
    """The words after the request words that still belong to its clause: up to a join (a comma, and, but ...) that a new
    subject follows ("..., but I do not smile" is another clause; "..., least of all the keeper" is not)."""
    from . import social as SOC
    ws = [w for w in SOC.words(sent_after) if w != "qq"]
    for i, w in enumerate(ws):
        if w in ",;:" or w in AUTH["clause_joins"]:
            j = i
            while j < len(ws) and (ws[j] in ",;:" or ws[j] in AUTH["clause_joins"]):
                j += 1
            if j < len(ws) and ws[j] in AUTH["clause_subjects"]:
                ws = ws[:i]
                break
    return [w for w in ws if w[0].isalpha()]


def _object(M: list[str], rest: list[str]) -> str:
    """The request words and the noun phrase right after them: where the verb's own object is named."""
    np = []
    for w in rest[:6]:
        if w in AUTH["object_stop"]:
            break
        np.append(w)
    return " ".join(M + np)


def _authorised_at(sent: str, m, quoted: bool, tf):
    """None, or (where,): the words in which the person asked must be named (None: anyone the line addresses)."""
    from . import social as SOC
    rest = _clause_rest(sent[m.end():])
    head = [w for w in SOC.words(sent[:m.start()] + " " + m.group(0)) if w[0].isalpha() and w != "qq"]
    if _POLARITY.search(" ".join(head + rest)):
        return None                                        # negative polarity over the verb: nobody, neither, anyone but, hardly, as if to ...
    form = _form_at(sent, m, quoted, tf)
    if not form:
        return None
    M = [w for w in SOC.words(m.group(0)) if w[0].isalpha()]
    if form[0] == "asked":                                 # "Kiss me", "Will you ...?", "May I ...?": asked of whoever is addressed
        return (None,)
    if form[0] == "frame":                                 # "I ask her to ...": the one asked
        return (" ".join(form[1]),)
    return (_object(M, rest),)


def _form_at(sent: str, m, quoted: bool, tf):
    """Whether the request words matched at `m` in this sentence stand as a present act of the PC's own or a present
    request: an own deed ("I kiss her", "I lean in and kiss her", a bare command), an asking frame ("I ask her to stay
    the night with me", "I ask if he will ..."), an imperative that asks for it ("Kiss me"), or a question that asks
    for it ("Will you dance with me?", "May I kiss you?"). Words the PC says aloud (`quoted`) can only ask. Returns None,
    or the form: ("asked", None) for a request put to whoever is addressed, ("frame", <the one asked>) for an asking
    frame, ("deed", None) for the PC's own act."""
    from . import social as SOC
    toks = lambda t: [w for w in SOC.words(t) if w[0].isalpha() and w != "qq"]   # noqa: E731  ("qq" marks a quotation)
    P, M, X = toks(sent[:m.start()]), toks(m.group(0)), toks(sent[m.end():])
    if not M or _not_now(X, AUTH["time_after"]):
        return None                                       # "... tomorrow", "... if he smiles", "... when I can"
    after = set(M + X)
    if P and P[0] in AUTH["ask_aux"]:                      # a question that asks: "Will you ...?", "May I ...?"
        rest = P[2:] if P[1:2] == ["not"] else P[1:]
        if rest[:1] == ["you"]:
            return ("asked", None) if all(t in AUTH["ask_fill"] for t in rest[1:]) and (set(P) | after) & AUTH["first_person"] else None
        if rest[:1] in (["i"], ["we"]) and P[0] not in ("will", "would"):
            ok = all(t in ("please", "just") for t in rest[1:]) and _base_verb(M[0]) and (rest[0] == "we" or bool(after & {"you", "your"}))
            return ("asked", None) if ok else None
        return None
    if P[:2] == ["do", "you"]:                             # "Do you want to dance with me?"
        return ("asked", None) if all(t in AUTH["ask_fill"] for t in P[2:]) and after & _ME else None
    if sent.strip().endswith("?"):
        return None                                       # any other question does nothing ("Should I kiss her?")
    while P and (P[0] == "please" or _adverb(P[0])):       # "Then I ...", "Gently, I ...", "Please ..."
        P = P[1:]
    if not P:                                              # an imperative, or a bare command
        if not _base_verb(M[0]):
            return None
        if after & _ME:
            return ("asked", None)                         # "Kiss me", "Stay the night with me": asked of the listener
        return ("deed", None) if not quoted and not (tf.kind == "pc" and tf.listener) else None   # "kiss her": the PC's own deed, unless told to another
    if P[0] not in ("i", "we"):
        return None                                       # someone else's act, a vocative, another time or condition
    body = P[1:]
    k = next((i for i, w in enumerate(body) if not _adverb(w)), len(body))
    if k < len(body) and body[k] in AUTH["request_verbs"]:  # the PC asks now: "I ask her to ...", "I ask if he will ..."
        tail = body[k + 1:]
        emb: list[str] = []
        if "to" in tail:
            obj, then = tail[:tail.index("to")], tail[tail.index("to") + 1:]
        elif "if" in tail or "whether" in tail:
            j = tail.index("if") if "if" in tail else tail.index("whether")
            obj, emb, then = tail[:j], tail[j + 1:], []
            if not emb or emb[0] not in ("he", "she", "they", "you", "i", "we") or not set(emb[1:]) <= (AUTH["ask_aux"] | AUTH["ask_fill"] | {"wants", "cares", "is", "are"}):
                return None
        elif tail[-2:] == ["for", "a"] or tail[-1:] == ["for"]:
            obj, then = tail[:tail.index("for")], []
        else:
            return None                                   # "I tell him that I ...": told, not asked
        if len(obj) > 5 or _not_now(obj) or _not_now(then) or set(then) & _OTHER_SUBJ:
            return None
        if "to" in tail and not _base_verb(M[0]):
            return None
        if not obj:
            return ("deed", None)                          # "I ask to kiss her": the one asked is the verb's object
        return ("frame", obj) if (after | set(then)) & _ME or emb[:1] in (["i"], ["we"]) else None   # asked of someone: for the PC's own closeness
    if quoted or _not_now(P) or set(P) & (AUTH["not_own_deed"] | _OTHER_SUBJ):
        return None                                       # "I do not ...", "I will ...", "I want to ...", "I watch him ..."
    prev = P[-1]
    if prev in ("am", "are"):
        return ("deed", None) if M[0].endswith("ing") else None   # "I am kissing her"
    if not _base_verb(M[0]):
        return None                                       # "I kissed ...", "I dream of kissing ..."
    if prev == "to":
        return ("deed", None) if k < len(body) and body[k] in AUTH["lead_verbs"] else None   # "I lean in to kiss", never "I refuse to kiss"
    return ("deed", None) if prev in ("i", "we", "and", "then") or _adverb(prev) else None


# Closeness given as a noun ("I give Mira a hug", "give her a quick kiss") is that closeness, asked of the same person: it
# goes to the consent gate as "I hug Mira" does, never to a handover.
_GIVE_CLOSE = re.compile(r"\b((?:i\s+)?)give\s+(?P<who>(?:the\s+)?[A-Za-z][\w'-]*)\s+(?:a|an|another|one\s+more)\s+"
                         r"(?:(?:quick|little|big|warm|gentle|small|brief|tight|long|friendly|soft|light)\s+)?"
                         r"(?P<n>hug|kiss|cuddle|embrace|squeeze)\b", re.I)


# Closeness asked for with coin, or asked for by name ("I pay Mira two copper for a kiss", "I ask Mira for a dance"): that closeness,
# asked of the same person; the coin weighs in their own decision (player freedom stage 1), never a handover or a refusal.
_PAY_CLOSE = re.compile(r"\b((?:i\s+)?)(?:pay|pays|offer|offers|give|gives)\s+(?P<who>(?:the\s+)?[A-Za-z][\w'-]*)\s+(?:[\w'-]+\s+){0,3}?"
                        r"(?:coppers?|silver|gold|coins?|money|crowns?|pennies|penny)\s+(?:for|to\s+(?:get|have)|in\s+return\s+for)\s+"
                        r"(?:a\s+|one\s+|another\s+)?(?P<n>kiss|hug|dance|cuddle)\b", re.I)
_ASK_FOR = re.compile(r"\b((?:i\s+)?)(?:[\w'-]+\s+){0,5}?ask(?:s)?\s+(?P<who>(?:the\s+)?[A-Za-z][\w'-]*)\s+for\s+(?:a\s+|one\s+|another\s+)?"
                      r"(?P<n>kiss|hug|dance|cuddle)\b", re.I)


_NUMW = r"(?:a|an|one|two|three|four|five|six|seven|eight|nine|ten|twenty|\d+|some|few|gold|silver|copper|coins?)"
_PAY_ASK = re.compile(r"\b((?:i\s+)?)(?:pay|pays|offer|offers|give|gives|bribe|bribes)\s+(?P<who>(?:the\s+)?[A-Za-z][\w'-]*(?:\s+(?!" + _NUMW +
                      r"\b)[a-z][\w'-]*)?)\s+(?:[\w'-]+\s+){0,3}?(?:coppers?|silver|gold|coins?|money|crowns?)\s+to\s+(?=[a-z])", re.I)
_BRIBE_ASK = re.compile(r"\b((?:i\s+)?)(?:bribe|bribes|hire|hires)\s+(?P<who>(?:the\s+)?[A-Za-z][\w'-]*(?:\s+(?!" + _NUMW +
                        r"\b)[a-z][\w'-]*)?)\s+(?:with\s+(?:[\w'-]+\s+){0,3}?)?to\s+(?=[a-z])", re.I)
_TERMS_LEAD = re.compile(r"^(\s*(?:i|we)\s+)(?P<lead>(?:[\w'-]+\s+){1,8}?)and\s+(?:then\s+)?(?=(?:ask|kiss|hug)\b)", re.I)


def _terms_frame(sent: str) -> str:
    """Player freedom stage 1: coin or drink set out before the asking ("I pay Mira 5 copper to stay the night with me", "I get Mira
    drunk and ask her to ...") is the asking itself; the coin and the drink are weighed by Mira (terms), never a refusal."""
    sent = _PAY_ASK.sub(lambda m: f"{m.group(1)}ask {m.group('who')} to ", sent)
    sent = _BRIBE_ASK.sub(lambda m: f"{m.group(1)}ask {m.group('who')} to ", sent)
    m = _TERMS_LEAD.match(sent)
    if m and (FREE["payment_words"].search(m.group("lead")) or FREE["drink"].search(m.group("lead"))):
        sent = m.group(1) + sent[m.end():]
    return sent


def authorised(text: str) -> tuple[str | None, str | None]:
    """(the closeness the ORIGINAL line does or asks for now: intimate, then kiss, then close; the words in which the
    person it is with must be named, None for whoever is addressed), or (None, None). Read with the general reader's own
    structure: its retraction and not-now lists, its report and telling frames, its quotations."""
    from . import interpret as IP
    raw = _terms_frame(text or "")                         # coin or drink set out before the asking: the asking (player freedom stage 1)
    if not _own_present(raw):
        return None, None                                  # taken back, or someone else's words
    tf = IP.telling_frame(raw)
    bare, spans = IP._quoted(raw)
    found: dict = {}
    for part, quoted in [(bare, False)] + [(s, True) for s in spans]:
        for sent in re.split(r"(?<=[.!?;])\s+", part):
            sent = _GIVE_CLOSE.sub(lambda m: f"{m.group(1)}{m.group('n')} {m.group('who')}", sent)   # "give Mira a hug": the hug
            sent = _PAY_CLOSE.sub(lambda m: f"{m.group(1)}{m.group('n')} {m.group('who')}", sent)    # "pay Mira for a kiss": the kiss, asked
            if not quoted:
                sent = _terms_frame(sent)
            if not quoted:
                sent = _ASK_FOR.sub(lambda m: f"{m.group(1)}{m.group('n')} {m.group('who')}", sent)  # "ask Mira for a kiss": the kiss, asked
            for kind in KINDS:
                if kind in found or (kind == "kiss" and REQ["not_a_person_object"].search(sent)):
                    continue
                hit = next((a for a in (_authorised_at(sent, m, quoted, tf) for m in REQ[kind].finditer(sent)) if a), None)
                if hit:
                    found[kind] = hit[0]
    kind = next((k for k in KINDS if k in found), None)
    return kind, (found[kind] if kind else None)


def authorised_kind(text: str) -> str | None:
    return authorised(text)[0]


# ---------- the decision (psychology.decide kinds intimate | kiss | close) ----------

def partner_of(state: dict, npc_id: str) -> str | None:
    """Who they are bound to: a living spouse, or the other half of a betrothal."""
    ents = state["entities"]
    e = ents.get(npc_id) or {}
    p = e.get("partner")
    if p and ents.get(p, {}).get("status", "alive") == "alive":
        return p
    a = e.get("agenda") or {}
    if a.get("kind") == "court" and a.get("stage") == "engaged" and a.get("target") in ents:
        return a["target"]
    for k, x in ents.items():
        b = x.get("agenda") or {}
        if x.get("type") == "npc" and x.get("status", "alive") == "alive" and b.get("kind") == "court" \
                and b.get("stage") == "engaged" and b.get("target") == npc_id:
            return k
    return None


def affair_ok(tr: dict) -> bool:
    A = DR["decision"]["affair"]
    return tr.get("honesty", 0) <= A["max_honesty"] and tr.get("caution", 0) <= A["max_caution"]


def prejudice(state: dict, npc_id: str, pc: str) -> float:
    """How the person's people regard the PC's (-2..2), read through a tolerant adapter: the peoples system where it
    exists, else rules/species.json relations; 0 when nothing is recorded."""
    try:
        from . import peoples as PEO                       # noqa: F401 - optional: not every base has it
        fn = getattr(PEO, "attitude", None)
        if callable(fn):
            v = fn(state, npc_id, pc)
            if isinstance(v, (int, float)):
                return float(v)
    except Exception:                                      # noqa: BLE001 - an adapter: absence or a changed shape reads as none
        pass
    a, b = species_of(state, npc_id), species_of(state, pc)
    if a == b:
        return 0.0
    rel = (_SPECIES.get(a, {}).get("relations") or {}).get(b) or {}
    try:
        return float(rel.get("attitude", 0) or 0)
    except (TypeError, ValueError):
        return 0.0


def decision_gate(w, npc_id: str, kind: str, tr: dict) -> tuple[str, str] | None:
    """(reason, say) for a no that needs no weighing: a grudge, too little closeness yet, someone not interested in it,
    or a tie their own traits will not betray."""
    from . import relationships as REL
    D = DR["decision"][kind]
    st = w.state
    ax = REL.axes(st, npc_id, w.pc)
    npc = st["entities"][npc_id]
    if (npc.get("jailed_until") or 0) > w.now:
        return "confined", "is in no position for that"
    if ax["resentment"] > D["resentment_max"] or ax["fear"] > D["fear_max"]:
        return "grudge", "will not, after what has passed between them"
    if kind == "intimate" and npc.get("disposition") == "uninterested":
        return "uninterested", "is not interested in that, with anyone"
    t = getattr(w, "closeness_terms", None) or {}
    if kind == "intimate" and t.get("drink") == "heavy":
        return "drink", "has had too much to drink to say yes to that"
    relief = FR["payment"]["affection_relief"] if t.get("payment") else 0      # a paid agreement needs no friendship, only their yes
    if ax["affection"] < D["affection_at"] - relief or ax["trust"] < D["trust_at"]:
        return "not_close", "does not feel that way about the PC, not yet"
    tie = partner_of(st, npc_id)
    if tie and tie != w.pc and kind in ("intimate", "kiss") and not affair_ok(tr):
        return "ties", "is spoken for, and will not betray that"
    return None


def decision_parts(w, npc_id: str, kind: str, tr: dict) -> dict:
    """What weighs on top of the ordinary decision: how big a step it is, their caution, a tie to someone else, prejudice
    between peoples, and values that stand against it."""
    from .psychology import PS
    D, DD = DR["decision"][kind], DR["decision"]
    parts = {"step": D["step"], "caution": PS["weights"]["caution_trait"] * tr.get("caution", 0)}
    tie = partner_of(w.state, npc_id)
    if tie and tie != w.pc:
        parts["ties"] = DD["ties_cost"]
    from . import peoples as PEOP                        # whether anyone judges the PC by their people is the campaign's
    judged = PEOP.flags_of(w).get("prejudice")           # setting (rules/difficulty.json): never on Easy
    prej = prejudice(w.state, npc_id, w.pc) if judged else 0.0
    if prej < 0:
        parts["prejudice"] = DD["prejudice_weight"] * prej
    if kind == "intimate" and set(w.state["entities"][npc_id].get("psychology", {}).get("values", []) or []) & set(DD["veto_values"]):
        parts["values"] = DD["veto_cost"]
    t = getattr(w, "closeness_terms", None) or {}          # player freedom stage 1: their own weighing of coin and drink
    if t.get("payment"):
        P = FR["payment"]
        pay = P["base"] + P["pride"] * tr.get("pride", 0) + P["caution"] * tr.get("caution", 0) + P["warmth"] * tr.get("warmth", 0)
        if set(w.state["entities"][npc_id].get("psychology", {}).get("values", []) or []) & set(P["veto_values"]):
            pay += P["veto_cost"]
        parts["payment"] = round(pay, 3)
    if t.get("drink"):
        parts["drink"] = FR["drink_cost"][kind] * (2 if t["drink"] == "heavy" else 1)
    return parts


def accept_at(kind: str) -> float:
    return DR["decision"][kind]["accept_at"]


# ---------- privacy, time, history ----------

def private(w, npc_id: str) -> bool:
    """Somewhere the cut may happen: never a public kind of place; elsewhere after dark, when nobody else is there, or in
    the PC's own rented room."""
    from . import calendar as cal
    from . import home as HOME
    here = w.here()
    P = DR["privacy"]
    if here.get("kind") in P["never_private"]:
        return False
    room = HOME.home(w.state, w.pc)
    if room and room.get("loc") == here["id"]:
        return True
    if not [p for p in w.present() if p["id"] != npc_id]:
        return True
    return cal.date(w.now)["part"] in P["dark_parts"]


def _night_minutes(now: int) -> tuple[int, bool]:
    from . import calendar as cal
    T = DR["time"]
    if cal.date(now)["part"] in T["night_parts"]:
        m = (T["wake_minute"] - now % cal.MIN_PER_DAY) % cal.MIN_PER_DAY
        if m >= T["hour_minutes"]:
            return m, True
    return T["hour_minutes"], False


def _summary(key: str, **kw) -> str:
    return LN["summary"][key].format(**kw)[:160]


def declined_before(state: dict, npc_name: str, kind: str, now: int) -> tuple[bool, bool]:
    """(declined today, declined within the pester window) for this person and kind, read from the event log."""
    want = _summary("ask_declined", npc=npc_name, kind=kind)
    W = DR["pester"]["window_days"] * 1440
    today = within = False
    for e in reversed(state.get("events", [])):
        if now - e["t_start"] > W:
            break
        if e["kind"] == "time_pass" and e.get("summary") == want:
            within = True
            today = today or e["t_start"] // 1440 == now // 1440
    return today, within


def _court_rows(state: dict, npc_name: str) -> tuple[list[int], list[int]]:
    """Times of this person's courting beats, and of the PC turning them down."""
    beat = LN["summary"]["court"].split("(")[0].format(npc=npc_name)
    no = _summary("court_declined", npc=npc_name)
    beats, nos = [], []
    for e in state.get("events", []):
        if e["kind"] != "time_pass":
            continue
        s = e.get("summary") or ""
        if s.startswith(beat):
            beats.append(e["t_start"])
        elif s == no:
            nos.append(e["t_start"])
    return beats, nos


# ---------- outcomes ----------

def _forms(npc: dict, known: bool) -> dict:
    from . import mechanics as M
    pr = npc.get("pronoun", "they")
    ref = M.short_ref(npc, known)
    obj, pos, sub = {"she": ("her", "her", "she"), "he": ("him", "his", "he")}.get(pr, ("them", "their", "they"))
    return {"ref": ref, "Ref": M.cap(ref), "obj": obj, "pos": pos, "sub": sub, "Sub": M.cap(sub),
            "name": npc["name"] if known else ref}


def _where(w) -> str:
    return f"at {w.here()['name']}"


def _reading(w, words: str, npc_id: str):
    from . import intent as I
    from .contracts import Interpretation
    return I.Intent("talk", words, targets=[npc_id]), Interpretation(text=words, speaker=w.pc, provider="discretion")


def _ask(game, w, npc: dict, kind: str, raw: str, sel: dict) -> Pre:
    from . import mechanics as M
    from . import psychology as PSY
    st, pc, nid = w.state, w.pc, npc["id"]
    f = _forms(npc, w.met(nid))
    key = f"{w.seed}:{w.turn}:{nid}:{kind}"
    action = _pick(LN["pc_action"][kind], key).format(**f)
    today, within = declined_before(st, npc["name"], kind, w.now)
    if today:
        choice, reason = "decline", "pester"
    elif kind == "intimate" and not private(w, nid):
        choice, reason = "decline", "not_here"
    else:
        w.closeness_terms = terms(raw)                              # coin and drink weigh in their own decision (player freedom stage 1)
        try:
            d = PSY.decide(w, nid, kind, sitting=w.now // 1440)    # one draw a day: asking again never re-rolls it
        finally:
            w.closeness_terms = {}
        choice = "accept" if d.choice == "accept" else "decline"
        reason = d.reasons[0] if d.reasons else "judgement"
    if choice == "accept":
        out = cut(game, w, npc, sel, action, key) if kind == "intimate" else _closeness(w, npc, kind, action, key)
    else:
        out = _decline(w, npc, kind, reason, action, key, pester=today or within, crude=bool(CRUDE.search(raw)))
    it, interp = _reading(w, action, nid)
    return Pre(outcome=out, intent=it, interp=interp, text=action)


def _decline(w, npc: dict, kind: str, reason: str, action: str, key: str, pester: bool, crude: bool):
    from . import effects as FXC
    from . import mechanics as M
    pc, nid, here = w.pc, npc["id"], w.ent(w.pc)["loc"]
    f = _forms(npc, w.met(nid))
    L = LN["decline"]
    said = L.get(reason) if reason in L and reason not in ("_doc", "gesture") else L["judgement"]
    if isinstance(said, dict):
        said = said.get(kind) or next(iter(said.values()))
    gesture = _pick(L["gesture"], key + ":g").format(**f)
    plain = f'{f["Ref"]} {gesture}. "{said}"'
    evs = [FXC.spend_time(w.state, [(pc, "actor"), (nid, "target")], 1, f"{MARK}ask:{kind}",
                          summary=_summary("ask_declined", npc=npc["name"], kind=kind), visibility="private", loc=here)]
    cost = list(DR["pester"]["cost"]) if pester else []
    if crude:
        cost += DR["pester"]["crude_cost"]
    seen = set()
    for axis, delta in cost:
        if axis not in seen:
            seen.add(axis)
            evs.append(FXC.regard(w.state, nid, axis, delta))
    b = M.Beat("b1", "npc", f"{f['ref']} declines, in their own words: {said}; nothing happens between them", plain,
               anchors=[], speaker=None)
    out = M.Outcome("talk", evs, [b], "b1", action, lane="reflex", minutes=1, novelty={"state_changes": 0, "new_facts": 0})
    out.discretion_screen = "courtship"
    return out


def _closeness(w, npc: dict, kind: str, action: str, key: str):
    """A kiss, a hand, a dance: ordinary narratable courtship once they say yes (screened to stay chaste)."""
    from . import effects as FXC
    from . import mechanics as M
    pc, nid, here = w.pc, npc["id"], w.ent(w.pc)["loc"]
    f = _forms(npc, w.met(nid))
    plain = _pick(LN["accept"][kind], key + ":a").format(**f)
    what = "a kiss" if kind == "kiss" else "a moment's closeness"
    evs = [FXC.spend_time(w.state, [(pc, "actor"), (nid, "actor")], 1, f"{MARK}{kind}",
                          summary=f"PC and {npc['name']} share {what}", visibility="private", loc=here, salience=2),
           FXC.regard(w.state, nid, "affection", 1)]
    b = M.Beat("b1", "npc", f"{f['ref']} welcomes it: {what}, brief and tender, nothing more; describe no bodies", plain,
               anchors=[f["ref"]])
    out = M.Outcome("talk", evs, [b], "b1", action, lane="express", minutes=1, novelty={"state_changes": 1, "new_facts": 0})
    out.discretion_screen = "courtship"
    return out


def cut(game, w, npc: dict, sel: dict, action: str, key: str):
    """The cut itself: time passes, both hold the memory, their regard moves; the engine writes the bridge (lead-in, fade,
    resume) and the scene is the reflex lane, so no model is asked to write any of it."""
    from . import effects as FXC
    from . import mechanics as M
    st, pc, nid = w.state, w.pc, npc["id"]
    here = w.ent(pc)["loc"]
    f = _forms(npc, w.met(nid))
    minutes, night = _night_minutes(w.now)
    n = 1 + max([int(k.split("-")[1]) for k in st.get("claims", {})] or [0])
    cid = f"CLM-{n:06d}"
    pcname = w.ent(pc)["name"]
    evs = [FXC.spend_time(st, [(pc, "actor"), (nid, "actor")], minutes, f"{MARK}intimacy",
                          summary=_summary("intimacy" if night else "intimacy_hour", npc=npc["name"]), visibility="private", loc=here, salience=3),
           FXC.record_claim(st, {"id": cid, "statement": LN["summary"]["claim"].format(pc=pcname, npc=npc["name"]), "truth": "true",
                                 "sensitivity": "private", "about": nid, "kind": "intimacy"},
                            parts=[(pc, "actor"), (nid, "actor")], summary="a night together" if night else "an hour together",
                            visibility="private", loc=here, salience=3)]
    for who in (pc, nid):
        evs.append(FXC.learns(st, who, cid, summary="a shared memory", visibility="private", loc=here))
    evs += [FXC.regard(st, nid, "affection", 1), FXC.regard(st, nid, "trust", 1)]
    tone = "warm" if sel.get("warm") else "restrained"
    lead = _pick(LN["lead_in"][tone], key + ":l").format(**f)
    fade = _pick(LN["fade"]["intimacy"], key + ":f")
    resume = _pick(LN["resume"]["morning" if night else "later"], key + ":r").format(where=_where(w), **f)
    beats = [M.Beat("b1", "npc", f"{f['ref']} says yes (engine-written; a cut follows)", lead),
             M.Beat("b2", "change", "the scene cuts away (engine-written fade)", fade),
             M.Beat("b3", "change", "after: time has passed (engine-written resume)", resume)]
    out = M.Outcome("talk", evs, beats, "b3", action, lane="reflex", minutes=minutes, novelty={"state_changes": 2, "new_facts": 1})
    out.discretion = "intimacy"
    tie = partner_of(st, nid)
    out.discretion_plan = {"npc": nid, "at": w.now, "loc": here,
                           "witnesses": sorted(p["id"] for p in w.present() if p["id"] != nid),
                           "partner": tie if tie and tie != pc else None}
    return out


def live_proposal(game, w) -> dict | None:
    """Someone's courting question asked on the last turn, still standing: they are here and it was asked lately."""
    try:
        p = game.store.get_meta("discretion_proposal")
    except Exception:                                      # noqa: BLE001 - a store without meta reads as no question
        return None
    if not p or p.get("turn") != game.store.last_turn():
        return None
    if w.now - p.get("t", 0) > DR["courting"]["proposal_minutes"] or p.get("npc") not in {x["id"] for x in w.present()}:
        return None
    return p


def _answer(game, w, prop: dict, yes: bool, raw: str) -> Pre:
    """The PC's answer to someone's courting question. A yes is the PC's consent to what they asked (the hard lines and
    privacy still apply); a no costs nothing but the moment."""
    from . import effects as FXC
    from . import mechanics as M
    npc = w.ent(prop["npc"])
    nid, pc = npc["id"], w.pc
    f = _forms(npc, w.met(nid))
    key = f"{w.seed}:{w.turn}:{nid}:answer"
    action = _pick(LN["pc_action"]["proposal_yes" if yes else "proposal_no"], key).format(**f)
    if yes:
        why = hard_gate(w, raw, nid, "intimate")
        if why:
            return _refuse(why)
        sel = selection(game.config)
        if "intimacy" in sel["lined"] or not private(w, nid):
            out = _decline(w, npc, "intimate", "not_here", action, key, pester=False, crude=False)
        else:
            out = cut(game, w, npc, sel, action, key)
    else:
        plain = _pick(LN["court_no"], key + ":n").format(**f)
        evs = [FXC.spend_time(w.state, [(pc, "actor"), (nid, "target")], 1, f"{MARK}court:no",
                              summary=_summary("court_declined", npc=npc["name"]), visibility="private", loc=w.ent(pc)["loc"])]
        out = M.Outcome("talk", evs, [M.Beat("b1", "npc", f"{f['ref']} takes the PC's no; nothing changes between them", plain)],
                        "b1", action, lane="reflex", minutes=1, novelty={"state_changes": 0, "new_facts": 0})
    it, interp = _reading(w, action, nid)
    return Pre(outcome=out, intent=it, interp=interp, text=action)


# ---------- the world step: what a cut leaves behind, and courting ----------

def world_step(staged: dict, events: list[dict], game, out, turn: int):
    """After the action is staged (turn.world_events): a cut's consequences that reach past the pair (seen leaving: a
    local claim that travels as rumour; a bond to someone else broken), then, on a quiet turn, someone fond of the PC
    may court them a step further."""
    plan = getattr(out, "discretion_plan", None)
    if plan:
        staged, events = _after_cut(staged, events, game, plan, turn)
        return staged, events
    if getattr(out, "discretion", None) or getattr(out, "discretion_screen", None):
        return staged, events
    return _court(staged, events, game, out, turn)


def _cause(staged: dict, events: list[dict]) -> list[str]:
    if not events:
        return []
    seq = events[0]["seq"]
    return [a["code"] for a in staged["events"] if a["seq"] == seq][:1]


def _stage(game, staged, events, e: dict, t: int, turn: int, causes=None, t0=None) -> dict:
    """Stage an event the effect core built (effects.py) through the turn engine, from `t0` (default `t`) to `t`."""
    staged, x = game._raw(staged, e["kind"], e["payload"], t if t0 is None else t0, t, turn,
                          parts=[(p["id"], p["role"]) for p in e["participants"]],
                          changes=[tuple(c[k] for k in ("entity", "path", "op", "before", "after")) for c in e["changes"]],
                          loc=e.get("location_id"), summary=e["summary"], vis=e["visibility"], causes=causes, salience=e["salience"])
    events.append(x)
    return staged


def _after_cut(staged, events, game, plan, turn):
    from . import effects as FXC
    ents = staged["entities"]
    pc, nid = game.pc, plan["npc"]
    causes = _cause(staged, events)
    t = staged["clock"]
    pcname, name = ents[pc]["name"], ents[nid]["name"]
    witnesses = [x for x in plan["witnesses"] if ents.get(x, {}).get("status", "alive") == "alive"]
    n = 1 + max([int(k.split("-")[1]) for k in staged.get("claims", {})] or [0])
    if witnesses:                                          # seen going off together: town talk, by the rumour machinery
        cid = f"CLM-{n:06d}"
        n += 1
        staged = _stage(game, staged, events, FXC.record_claim(
            staged, {"id": cid, "statement": LN["summary"]["seen"].format(pc=pcname, npc=name), "truth": "true",
                     "sensitivity": "local", "about": pc, "kind": "seen_together", "origin": {"place": plan["loc"], "t": plan["at"]}},
            loc=plan["loc"], summary="talk of a night", visibility="local", salience=1), t, turn, causes)
        for x in witnesses:
            staged = _stage(game, staged, events, FXC.learns(staged, x, cid, summary="seen going off together", loc=plan["loc"], salience=0),
                            t, turn, causes)
    tie = plan.get("partner")
    if tie and ents.get(tie, {}).get("status", "alive") == "alive":
        cid = f"CLM-{n:06d}"
        staged = _stage(game, staged, events, FXC.record_claim(
            staged, {"id": cid, "statement": LN["summary"]["guilt"].format(npc=name, partner=ents[tie]["name"], pc=pcname),
                     "truth": "true", "sensitivity": "private", "about": nid, "kind": "broke_faith"},
            loc=plan["loc"], summary="a bond broken", visibility="private", salience=2), t, turn, causes)
        staged = _stage(game, staged, events, FXC.learns(staged, nid, cid, summary="what they did", loc=plan["loc"], salience=0),
                        t, turn, causes)
        if tie in witnesses:                               # the one they are bound to saw it: jealousy, by ordinary relate events
            for a, b, axis, d in ((tie, nid, "trust", -2), (tie, nid, "resentment", 1), (tie, pc, "resentment", 1)):
                staged = _stage(game, staged, events, FXC.relate(staged, a, b, axis, d, causes[0]), t, turn, causes)
            staged = _stage(game, staged, events, FXC.learns(staged, tie, cid, summary="what they saw", loc=plan["loc"], salience=0),
                            t, turn, causes)
    return staged, events


def _court(staged, events, game, out, turn):
    from . import calendar as cal
    from . import effects as FXC
    from . import mechanics as M
    from . import offscreen as OFF
    from . import personality as PER
    from . import relationships as REL
    from .world import _rand
    C = DR["courting"]
    if out.verb not in C["verbs"] or any(getattr(b, "speech", None) for b in out.beats):
        return staged, events
    w = game.world(staged)
    pc, now = game.pc, staged["clock"]
    if adult(staged, pc, game.seed, now) is not True:
        return staged, events
    day, part = now // cal.MIN_PER_DAY, cal.date(now)["part"]
    sel = selection(game.config)
    for npc in sorted(w.present(), key=lambda p: p["id"]):
        nid = npc["id"]
        ax = REL.axes(staged, nid, pc)
        if ax["affection"] < C["affection_at"] or ax["resentment"] > 0 or ax["fear"] > 0 or (npc.get("jailed_until") or 0) > now:
            continue
        status = OFF.marital_status(staged, nid)
        if status not in ("single", "widowed", "divorced") or adult(staged, nid, game.seed, now) is not True:
            continue
        if OFF.inclination(npc, PER.traits(npc, game.seed), status if status != "single" else "single") <= 0:
            continue
        if _rand(game.seed, "court-pc", nid, day) >= C["chance"]:
            continue
        beats, nos = _court_rows(staged, npc["name"])
        if any(b // cal.MIN_PER_DAY == day for b in beats) or any(now - x < C["after_decline_days"] * cal.MIN_PER_DAY for x in nos):
            continue
        step = C["steps"][min(len(beats), len(C["steps"]) - 1)]
        if step == "ask" and not (ax["affection"] >= C["ask_affection"] and part in DR["privacy"]["dark_parts"]
                                  and private(w, nid) and "intimacy" not in sel["lined"]):
            continue                                       # the question waits for its moment: fond enough, after dark, alone
        f = _forms(npc, w.met(nid))
        plain = LN["court"][step].format(**f) + (" " + LN["court_note"] if step == "ask" else "")
        staged = _stage(game, staged, events, FXC.spend_time(staged, [(nid, "actor"), (pc, "target")], 1, f"{MARK}court:{step}",
                                                             summary=_summary("court", npc=npc["name"], step=step),
                                                             visibility="private", loc=npc.get("loc"), salience=0), now, turn, t0=now - 1)
        k = len(out.beats) + 1
        out.beats.append(M.Beat(f"b{k}", "npc", f"{f['ref']} courts the PC a little ({step}); nothing is decided", plain, anchors=[f["ref"]]))
        out.stop = f"b{k}"
        if step == "ask":
            game._turn_meta["discretion_proposal"] = {"npc": nid, "t": now, "turn": turn}
        break
    return staged, events


# ---------- narration: the contract flag, the screen, the failure bridge ----------

def topic_of(game, out, events: list[dict], text: str) -> str:
    """The discretion topic of this turn's scene, if any: the action's own (a cut, courtship), or one the turn's events
    fall under and the campaign cuts (a wound or a death; a cruelty already done; a death that leaves grief; illness or a
    birth)."""
    own = getattr(out, "discretion", None) or getattr(out, "discretion_screen", None)
    if own:
        return own
    cut_ = selection(game.config)["cut"]
    if "graphic_injury" in cut_ and any(
            (e["kind"] == "condition" and e["payload"].get("why") == "damage" and e["payload"].get("kind") in ("wound", "grave wound"))
            or (e["kind"] == "status_change" and e["payload"].get("to") == "dead") for e in events):
        return "graphic_injury"
    if "torture_aftermath" in cut_ and depicts(text, "torture_aftermath"):
        return "torture_aftermath"
    if "grief_private" in cut_ and any(e["kind"] == "status_change" and e["payload"].get("to") == "dead" for e in events):
        return "grief_private"
    if "bodily" in cut_ and any(e["kind"] == "life" and e["payload"].get("step") in ("onset", "worse", "birth", "dying") for e in events):
        return "bodily"
    return ""


def screen(c, result):
    """Drop every model sentence of a discretion scene that uses the topic's depiction stems; a beat left with nothing
    shows the engine's own sentence for it (the outcome is stated, the detail is not). Spoken lines are never edited: a
    crossing line goes whole."""
    from . import narration as N
    from . import prose as P
    topic = getattr(c, "discretion", "")
    if not topic or not result.segments:
        return result
    plains = {b["id"]: b.get("plain") or "" for b in c.beats}
    out, dropped, lost = [], 0, []
    for s in result.segments:
        if s.source != "model" or s.kind in ("action", "pcsay", "detail"):
            out.append(s)
            continue
        if s.kind == "speech":
            if depicts(s.text, topic):
                dropped += 1
                continue
            out.append(s)
            continue
        keep = [x for x in P.sentences(s.text) if not depicts(x, topic)]
        dropped += len(P.sentences(s.text)) - len(keep)
        if keep:
            out.append(P.Segment(s.kind, " ".join(keep), s.beat, s.speaker, s.source))
        else:
            lost.append((len(out), s))
            if s.kind == "stop":
                out.append(P.Segment("stop", "", s.beat, None, "template"))
    if not dropped:
        return result
    for at, s in reversed(lost):                           # a beat with nothing left shows the engine's own sentence for it, once
        if any(x.beat == s.beat and x.text.strip() for x in out):
            continue
        line = plains.get(s.beat or "", "") or N.NR["template"]["neutral"]
        if s.kind == "stop":
            out[at] = P.Segment("stop", line, s.beat, None, "template")
        else:
            out.insert(at, P.Segment(s.kind, line, s.beat, s.speaker, "template"))
    note = P.Finding("discretion_dropped", "auto", None, f"{topic}: {dropped}")
    return N.NarrationResult(out, P.render(out), list(result.findings) + [note], result.path, result.responses, result.raw,
                             (list(result.shipped) if result.shipped is not None else None), failure=result.failure)


def resolved_topic(game, out, events: list[dict]) -> str:
    """The discretion topic the turn's own resolution carries: the engine's outcome (a cut, a courtship screen) or a
    cut topic its events fall under (a wound or a death, grief, illness or a birth). Never read from the player's words
    or the model's text, so a line that only mentions a topic is an ordinary turn (W1-NA)."""
    return topic_of(game, out, events, "")


BRIDGE_BLOCKS = ("line_crossed", "veil_crossed", "discretion_dropped", "model_refused")


def bridge(c, result, resolved: str):
    """A turn whose own resolved outcome or events fall under a discretion topic (`resolved`, from resolved_topic) and
    whose narration the model would not write (it refused, or every attempt broke a line): the engine's own bridge, so
    the resolved events are kept and the player reads a deliberate cut, never partial model text. This is the one
    exception to W1-NA; None for every other turn, which then fails and commits nothing."""
    from . import narration as N
    from . import prose as P
    from . import presentation as PRES
    if result.failure not in ("refused", "invalid"):
        return None
    if result.failure == "invalid" and not any(f.kind in BRIDGE_BLOCKS for f in result.findings):
        return None
    if not resolved:
        return None
    key = f"{c.player_text}|{c.location[:40]}|{c.stop}"
    banned = list(c.lines or []) + list(c.veils or [])
    segs = []
    act = c.pc_action or ""
    own = c.discretion if c.discretion in TOPICS and c.discretion != "courtship" else None   # the engine's own words, but
    safe = act and not PRES.crosses(act, banned) and not depicts(act, "courtship") and not (own and depicts(act, own))
    if safe:
        segs.append(P.Segment("action", act, source="runner"))
    # the fade and the resume are the engine's narration (source "runner", like its action line): on a stop beat that
    # planned an NPC line they are never that person's words, and the line that was not shown is not recorded
    segs.append(P.Segment("narrate", _pick(LN["fade"]["model_declined"], key + ":f"), c.stop, source="runner"))
    where = "at " + (c.location.split(":")[0].strip() or "this place")
    part = (c.continuity or {}).get("part") or "later"
    segs.append(P.Segment("stop", _pick(LN["resume"]["model_declined"], key + ":r").format(part=part, where=where), c.stop, source="runner"))
    note = P.Finding("discretion_bridge", "auto", None, result.failure)
    r = N.NarrationResult(segs, P.render(segs), list(result.findings) + [note], "discretion", result.responses, result.raw, failure=None)
    return N.with_style(r, result.styling if result.styling is not None else PRES.make_styling(c))


def meta(out, contract, result) -> dict:
    """The scene meta key that marks a cut: the action's own topic, a cut topic the scene fell under, or the model's
    refusal covered by the bridge."""
    if getattr(result, "path", "") == "discretion":
        return {"discretion": "model_declined"}
    t = getattr(out, "discretion", None) or (getattr(contract, "discretion", "") if getattr(contract, "discretion", "") in TOPICS
                                             and not TOPICS[contract.discretion].get("screen_only") else "")
    return {"discretion": t} if t else {}
