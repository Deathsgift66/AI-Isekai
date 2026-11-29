"""Phase 64: the speaker reading of a line. PRESENTATION ONLY.

`utterance_reading(raw, game)` answers two questions about a line, for the narrator and the turn's presentation record,
never for canon:

* grounding (P3): each simple world claim the reader can parse ("I have a million gold", "he's dead now", "the door is
  open now", "I am at the market") is marked supported / contradicted / unverifiable against the authoritative state.
  A claim is speech; the state decides. Nothing here writes state, and the verdict changes nothing the engine does.
* speaker-intent hypotheses (P4): multi-label, deterministic, allowed to abstain ("unknown"), each with its evidence:
  `sarcasm_marker` (the reader's own closed marker list), `rhetorical_question` (a question the same line answers with
  the player's own statement or deed), `hyperbole` (a claim the state contradicts, said with emphasis), and the delivery
  cues `enthusiasm` / `frustration` (emphasis with a positive or negative word). Typography alone never makes a
  sarcasm, question, hedge or retraction reading: those come from words.

The reading is versioned with the presentation version (this file is a presentation input), never written into an
event, never read by replay, never part of `rules_version`. `perceive(reading, npc)` is the hook a later phase fills.
"""
from __future__ import annotations

import copy
import re

from . import assertion as AS
from . import delivery as DLV

VERSION = "tone-1"

# closed classes of evaluative words (the delivery cues need a valence; these are not intent labels)
_POSITIVE = {"yes", "yay", "hooray", "hurrah", "great", "best", "good", "love", "lovely", "wonderful", "amazing", "finally", "glad",
             "happy", "thanks", "thank", "excellent", "brilliant", "perfect", "beautiful", "delicious", "awesome", "cool", "wow", "nice"}
_NEGATIVE = {"no", "not", "ugh", "damn", "dammit", "hate", "worst", "argh", "curse", "cursed", "stop", "terrible", "awful", "horrible",
             "why", "never", "bad", "sick", "tired", "enough", "hell", "stupid", "useless", "nooo"}
_COIN = {"gold": "gold", "golds": "gold", "silver": "silver", "silvers": "silver", "copper": "copper", "coppers": "copper"}
_SCALE = {"hundred": 100, "thousand": 1000, "million": 10 ** 6, "billion": 10 ** 9, "trillion": 10 ** 12}
_HAVE = r"(?:have|have got|got|own|carry|possess|hold)"
_DEAD = {"dead", "slain", "killed", "deceased", "gone"}
_ALIVE = {"alive", "living", "unhurt", "fine", "well"}
_OPEN = {"open", "opened", "unlocked", "unbarred", "ajar"}
_SHUT = {"closed", "shut", "locked", "barred", "held", "wedged"}
_HURT = {"hurt", "wounded", "injured", "bleeding", "dying"}
_WHOLE = {"unhurt", "healed", "uninjured", "unharmed", "fine", "whole"}


def _num(words: list[str]) -> int | None:
    """'a million' 1000000, '20' 20, 'three hundred' 300; None when no number is said."""
    from . import interpret as IP
    total, cur, seen = 0, 0, False
    for w in words:
        if w.isdigit():
            cur += int(w)
            seen = True
        elif w in ("a", "an", "one") and not seen:
            cur, seen = 1, True
        elif w in _SCALE:
            cur = max(cur, 1) * _SCALE[w]
            if _SCALE[w] >= 1000:
                total, cur = total + cur, 0
            seen = True
        else:
            v = getattr(IP, "_NUMBERS", {}).get(w) if isinstance(getattr(IP, "_NUMBERS", None), dict) else None
            if v is None:
                a = AS.amount(w)
                v = next((i.value for i in getattr(a, "items", ()) if i.value is not None), None)
            if v is None:
                break
            cur += int(v)
            seen = True
    return total + cur if seen else None


def _people(state: dict, pc: str, here: str) -> list[dict]:
    return [e for e in state["entities"].values() if e.get("type") == "npc" and e.get("loc") == here]


def _who(word: str, state: dict, pc: str, here: str) -> dict | None:
    """The person a subject word names: a pronoun is the one person here it fits; a name or a role is matched by word."""
    present = _people(state, pc, here)
    w = word.lower().strip()
    if w in ("he", "she", "they", "him", "her"):
        pr = {"him": "he", "her": "she"}.get(w, w)
        fit = [e for e in present if (e.get("pronoun") or "they") == pr]
        return fit[0] if len(fit) == 1 else None
    w = re.sub(r"^(?:the|a|an|my|our|your|that|this)\s+", "", w)
    if not w:
        return None
    cands = [e for e in state["entities"].values() if e.get("type") == "npc"
             and (w == (e.get("name") or "").lower() or w in (e.get("name") or "").lower().split() or w == (e.get("role") or "").lower()
                  or w == (e.get("short") or "").lower())]
    here_c = [e for e in cands if e.get("loc") == here]
    pick = here_c or cands
    return pick[0] if len(pick) == 1 else None


def _claims(text: str, state: dict, pc: str) -> list[dict]:
    """The simple world claims of the line's statements, each with its verdict against the state."""
    pcent = state["entities"].get(pc) or {}
    here = pcent.get("loc")
    inv = pcent.get("inventory") or {}
    out = []
    reading = AS.read(text)
    for c in reading.clauses:
        if c.mood not in ("statement", "command") or c.quoted or c.reported or c.polarity != "affirmed":
            continue
        s = re.sub(r"[^\w' ]", " ", c.text.lower())
        s = re.sub(r"\b(?:well|so|and|now|then|oh|look|see|anyway|already|just|finally|suddenly)\b", " ", s)
        s = re.sub(r"\s+", " ", s).strip()
        m = re.search(rf"\bi(?: am|'m)? (?:also |still |now )?{_HAVE} (?P<amt>[\w ]*?) ?(?P<unit>gold|golds|silver|silvers|copper|coppers)\b", s)
        if m:
            unit = _COIN[m.group("unit")]
            n = _num(m.group("amt").split())
            held = int(inv.get(unit, 0) or 0)
            verdict = "unverifiable" if n is None and held else ("supported" if n is not None and n == held else
                                                                  "contradicted" if (n is not None and n > held) or not held else "unverifiable")
            out.append({"kind": "coin", "subject": pc, "unit": unit, "said": n, "verdict": verdict})
            continue
        m = re.search(rf"\bi(?: am|'m)? (?:also |still |now )?{_HAVE} (?:a|an|the|my|some|two|three) (?P<thing>[a-z' ]+)$", s)
        if m:
            head = m.group("thing").split()[-1].rstrip("s")
            names = []
            for k in inv:
                e = state["entities"].get(k)
                names.append(((e or {}).get("name") or k).lower())
            got = any(re.search(rf"\b{re.escape(head)}", n) for n in names)
            out.append({"kind": "possession", "subject": pc, "verdict": "supported" if got else "contradicted"})
            continue
        m = re.search(r"\bi(?: am|'m) (?:now |still |already )?(?:in|at|inside) (?:the )?(?P<place>[a-z' ]+)$", s)
        if m:
            place = m.group("place").strip()
            loc = state["entities"].get(here) or {}
            here_names = {(loc.get("name") or "").lower()}
            par = state["entities"].get(loc.get("parent") or "") or {}
            here_names.add((par.get("name") or "").lower())
            hit_here = any(place and (place in n or n.endswith(place)) for n in here_names if n)
            other = any(place == (e.get("name") or "").lower() for e in state["entities"].values() if e.get("type") == "loc" and e.get("id") != here)
            out.append({"kind": "location", "subject": pc, "verdict": "supported" if hit_here else "contradicted" if other else "unverifiable"})
            continue
        m = re.search(r"\bi(?: am|'m) (?:now |still )?(?:at )?(?P<state>[a-z]+)(?: health)?$", s)
        if m and (m.group("state") in _HURT | _WHOLE or m.group("state") == "full"):
            hp, top = pcent.get("hp"), pcent.get("hp_max")
            whole = m.group("state") in _WHOLE or m.group("state") == "full"
            if hp is None or top is None:
                v = "unverifiable"
            else:
                v = "supported" if (hp >= top) == whole else "contradicted"
            out.append({"kind": "health", "subject": pc, "verdict": v})
            continue
        m = re.search(r"^(?P<who>he|she|they|[a-z][a-z' ]*?)(?: is|'s| are|'re| was)? (?:now |already |finally |quite |stone )?(?P<st>dead|slain|killed|deceased|alive|living)\b", s) \
            or re.search(r"^(?P<who>he|she|they|[a-z][a-z' ]*?) (?P<st>dies|died|drops dead|falls dead|is killed)\b", s)
        if m:
            who = _who(m.group("who"), state, pc, here)
            dead_said = m.group("st") not in ("alive", "living")
            if who is None:
                v = "unverifiable"
            else:
                dead = who.get("status") in ("dead", "deceased") or (who.get("hp") is not None and who.get("hp") <= 0)
                v = "supported" if dead == dead_said else "contradicted"
            out.append({"kind": "alive", "subject": who["id"] if who else None, "verdict": v})
            continue
        m = re.search(r"^(?:the |that |this )?(?P<thing>door|gate|window|shutter|chest|hatch|trapdoor)(?: is| 's|'s| are)? (?:now |already |wide )?(?P<st>open|opened|unlocked|closed|shut|locked|barred|opens|closes|swings open|bursts open)\b", s)
        if m:
            from . import things as TH
            cls = m.group("thing")
            said_open = m.group("st") in _OPEN | {"opens", "swings open", "bursts open"}
            ts = [t for t in TH.at(state, here) if t.get("class") == cls] if here else []
            if len(ts) == 1 and (ts[0].get("state") or {}).get("held"):
                v = "contradicted" if said_open else "supported"
            else:
                v = "unverifiable"
            out.append({"kind": "fixture", "subject": ts[0]["id"] if len(ts) == 1 else None, "verdict": v})
            continue
        m = re.search(r"^(?P<who>he|she|they|[a-z][a-z' ]*?) (?P<rel>loves|adores|trusts|likes|hates|fears|despises) me\b", s)
        if m:
            from . import relationships as REL
            who = _who(m.group("who"), state, pc, here)
            axis = {"loves": "affection", "adores": "affection", "likes": "affection", "trusts": "trust", "hates": "resentment",
                    "despises": "resentment", "fears": "fear"}[m.group("rel")]
            if who is None:
                v = "unverifiable"
            else:
                val = REL.axes(state, who["id"], pc).get(axis, 0)
                v = "supported" if val > 0 else "unverifiable" if val == 0 else "contradicted"
            out.append({"kind": "relation", "subject": who["id"] if who else None, "axis": axis, "verdict": v})
            continue
        m = re.search(r"^(?:the |that |this )?(?P<thing>ceiling|roof|wall|floor|bridge|tower|building|house|sky|world|city|town|tree|ground)"
                      r" (?:just )?(?P<st>collapses|falls|caves in|crumbles|explodes|burns|vanishes|breaks|opens|shatters)\b", s)
        if m:
            out.append({"kind": "world_event", "subject": None, "verdict": "unverifiable"})   # the state models no such change: it does not happen
    return out


def _emphasis(f: dict) -> list[str]:
    ev = []
    if f.get("caps_words"):
        ev.append(f"caps:{f['caps_words']}")
    if f.get("elongated"):
        ev.append(f"elongation:{f['elongation_max']}")
    if f.get("exclaim", 0) >= 2 or f.get("interrobang"):
        ev.append(f"exclaim:{f.get('exclaim', 0)}")
    if f.get("repeats"):
        ev.append("repeated_word")
    if f.get("emphasis"):
        ev.append("asterisk_emphasis")
    return ev


_WISH_FRAME = re.compile(r"\b(?:(?:it\s+)?would\s+be|it'd\s+be|wouldn't\s+it\s+be)\s+(?:nice|good|great|lovely|grand|kind)\s+if\b|\bi\s+wish\s+(?:someone|somebody|you)\b")


def _as_statement(q: str) -> str:
    """The claim a yes/no question carries: "Do I look like I have twenty gold?" -> "I have twenty gold"."""
    t = re.sub(r"[?!.]+\s*$", "", q.strip())
    m = re.search(r"\b(?:like|that)\s+(i\b.*)$", t, re.I)
    return m.group(1) if m else re.sub(r"^(?:do|did|am|have)\s+(i)\b", r"\1", t, flags=re.I)


def hypotheses(delivery: DLV.Delivery, claims: list[dict], text: str, state: dict | None = None, pc: str | None = None) -> list[dict]:
    """Multi-label speaker-intent hypotheses with evidence; [{"label": "unknown"}] when nothing is evidenced."""
    out = []
    reading = AS.read(text)
    cl = reading.clauses
    marked = [c for c in cl if c.sarcasm_marked]
    if marked:
        out.append({"label": "sarcasm_marker", "evidence": ["reader: listed sarcasm marker"]})
    for i, c in enumerate(cl):
        if c.mood == "question" and not c.quoted and any(d.subject == "pc" and d.mood in ("statement", "command") for d in cl[i + 1:]):
            out.append({"label": "rhetorical_question", "evidence": ["a question the same line answers with the player's own words"]})
            break
    for c in cl:                                         # an indirect request: a question or wish aimed at the listener, or "it would be
        low = c.text.lower()                             # nice if somebody ...": asked of another, never the PC's own deed
        if (c.subject == "listener" and c.mood in ("question", "hedged", "conditional")) or _WISH_FRAME.search(low) or _WISH_FRAME.search(text.lower()):
            out.append({"label": "request", "evidence": ["a question or wish aimed at someone else"]})
            break
    for c in cl:                                         # a question carrying a claim the state contradicts ("Do I look like I have twenty gold?")
        if c.mood == "question" and any(x["verdict"] == "contradicted" for x in _claims(_as_statement(c.text), state or {"entities": {}}, pc)):
            if not any(h["label"] == "rhetorical_question" for h in out):
                out.append({"label": "rhetorical_question", "evidence": ["a question whose own claim the state contradicts"]})
            break
    f = delivery.features
    emph = _emphasis(f)
    big = [c for c in claims if c["kind"] == "coin" and (c.get("said") or 0) >= 1000]
    contra = [c for c in claims if c["verdict"] == "contradicted"]
    if contra and (emph or big):
        out.append({"label": "hyperbole", "evidence": [f"claim contradicted: {c['kind']}" for c in contra] + (emph or ["scale word"])})
    words = set(re.findall(r"[a-z']+", text.lower()))
    pos, neg = sorted(words & _POSITIVE), sorted(words & _NEGATIVE)
    laugh = f.get("laughter", 0) + f.get("emoticons", 0) + f.get("emoji", 0)
    if (emph or laugh) and pos and not neg:
        out.append({"label": "enthusiasm", "evidence": emph + ([f"laughter_or_emoji:{laugh}"] if laugh else []) + [f"word:{w}" for w in pos[:3]]})
    if emph and neg and not pos:
        out.append({"label": "frustration", "evidence": emph + [f"word:{w}" for w in neg[:3]]})
    return out or [{"label": "unknown", "evidence": []}]


def language_spans(d: DLV.Delivery, names=()) -> list[dict]:
    """Spans the engine cannot read as English (code-switching): two or more running words no lexicon holds, or a word with
    letters outside ASCII. Kept as typed, never translated or corrected; marked uncertain for presentation only."""
    from . import slang as SL
    nm = {w.lower() for n in names for w in str(n).split()}
    out, run, gap = [], [], None
    words = [t for t in d.tokens if t.kind in ("word", "repeat")]

    def close():
        n = sum(1 for x in run if x is not None)
        if n >= 2 or (run and not run[0].raw.isascii()):
            out.append({"start": run[0].start, "end": run[-1].end, "words": n, "uncertain": True})
    for t in words + [None]:
        unknown = t is not None and (not t.raw.isascii() or (not DLV.known(t.raw.lower().replace("’", "'")) and not SL.is_term(t.raw)
                                                             and t.raw.lower() not in nm))
        if unknown:
            if gap is not None:
                run.append(gap)
            run.append(t)
            gap = None
            continue
        if run and t is not None and len(t.raw) <= 2 and gap is None:
            gap = t                                       # "voy a comprar": a short word between two unread words stays in the span
            continue
        if run:
            close()
        run, gap = [], None
    return out


def hint(hyps: list[dict], claims: list[dict]) -> str:
    """One short delivery note a narrator may use; never a fact about the world."""
    labels = [h["label"] for h in hyps if h["label"] != "unknown"]
    bits = []
    for lab, say in (("request", "an indirect request"), ("enthusiasm", "said with enthusiasm"), ("frustration", "said in frustration"), ("sarcasm_marker", "said with a sarcastic marker"),
                     ("rhetorical_question", "a rhetorical question"), ("hyperbole", "an exaggeration")):
        if lab in labels:
            bits.append(say)
    if any(c["verdict"] == "contradicted" for c in claims):
        bits.append("a claim the world does not bear out")
    return "; ".join(bits)


def utterance_reading(raw: str, game=None, delivery: DLV.Delivery | None = None, state: dict | None = None, pc: str | None = None) -> dict:
    """The presentation-only reading of a line: delivery features, grounded claims and hypotheses. Pure: reads the state,
    writes nothing. Never raises."""
    try:
        d = delivery or DLV.read_delivery(raw)
        st = state if state is not None else (getattr(game, "state", None) or {"entities": {}})
        who = pc if pc is not None else getattr(game, "pc", None)
        text = d.canonical_text
        claims = _claims(text, st, who) if who and st.get("entities") else []
        hyps = hypotheses(d, claims, text, st, who)
        feats = {k: v for k, v in d.features.items() if v and k != "tokens"}
        from . import slang as SL
        spans = language_spans(d, [e.get("name", "") for e in (st.get("entities") or {}).values() if e.get("type") in ("npc", "pc", "loc")])
        slang = SL.senses_of(d.raw)
        return {"version": VERSION, "delivery_version": d.version, "delivery": feats, "claims": claims, "hypotheses": hyps,
                "hint": "; ".join(x for x in (hint(hyps, claims), "words not read as English (kept as typed)" if spans else "") if x),
                **({"language_spans": spans} if spans else {}), **({"slang": slang, "slang_version": SL.VERSION} if slang else {})}
    except Exception as e:                              # noqa: BLE001 - presentation never fails a turn
        return {"version": VERSION, "error": type(e).__name__, "claims": [], "hypotheses": [{"label": "unknown", "evidence": []}], "hint": ""}


def perceive(utterance_reading: dict, npc: dict | None) -> dict:
    """How an NPC takes the speaker's reading (phase-64 hook, a later phase fills it). The engine's personality data
    today (traits: assertiveness, caution, curiosity, honesty, pride, sociability, temper, warmth; psychology; speech style)
    holds nothing that obviously decides whether someone hears sarcasm or exaggeration, so the speaker reading is
    returned unchanged (a copy). No canon field is read or written."""
    return copy.deepcopy(utterance_reading)
