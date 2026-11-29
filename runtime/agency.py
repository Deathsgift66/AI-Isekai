"""Player agency: the player's character acts only on the player's word (docs/systems/21_player_agency.md).

Phase 1 already removed the model's channel for the player character's speech and actions and screens prose.
This module closes the remaining doors at the level of canon: every staged event in which the PC speaks,
tells, promises, moves or gives must be traceable to the player's input this turn (or be an involuntary
consequence the rules allow); otherwise the turn fails closed. Risky actions (violence, theft)
ask for confirmation first, so a misparse never harms anyone in the player's name. The player chooses whether
narration may voice passing feelings (inner voice), and can flag and re-narrate a scene that overstepped.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

AG = json.loads((Path(__file__).resolve().parents[1] / "rules" / "agency.json").read_text())
_VIOLENCE = [(n, re.compile(rx, re.I)) for n, rx in AG.get("confirm_violence", {}).items()]
_IDIOMS = re.compile(AG["confirm_idioms"], re.I) if AG.get("confirm_idioms") else None   # "kill time", "hit the road": not violence
CONFIRM_RE = re.compile(AG["confirm_words"], re.I)


def authorised(events: list[dict], pc: str, verb: str, speech: str | None, allowed_kinds: set[str]) -> list[str]:
    """Violations: PC-willed events that the player's intent does not cover. `allowed_kinds` comes from the turn's
    Interpretation (an accepted offer, an assertion), never from the plan that staged the events (AGN7-03): talk alone
    authorises no payment and no promise in the PC's name (AGN7-01; the old `talk` and `Repay` carve-outs are gone)."""
    out = []
    for e in events:
        k, p = e["kind"], e.get("payload", {})
        if k == "utterance" and p.get("speaker") == pc:
            if not speech or p.get("text") != speech[:600]:
                out.append(f"{e['id']}: PC speech not from the player")
        elif k == "tell" and p.get("speaker") == pc and "tell" not in allowed_kinds:
            out.append(f"{e['id']}: PC tells without the player saying so")
        elif k == "promise" and p.get("holder") == pc and "promise" not in allowed_kinds:
            out.append(f"{e['id']}: a promise in the PC's name")
        elif k == "move" and p.get("entity") == pc and p.get("mode") != "carried" and verb not in ("move", "attempt") and "move" not in allowed_kinds:
            out.append(f"{e['id']}: PC moved without the player moving")
        elif k == "transfer" and p.get("from") == pc and verb not in ("give", "buy", "attempt", "store", "retrieve") \
                and "transfer" not in allowed_kinds:
            out.append(f"{e['id']}: PC gave something without the player giving")
    return out


# ---------- the authorisation ledger (AGN7 section 4) ----------

LG = AG["ledger"]
RE_FX = AG["referee_effects"]
ACCEPT_RE = re.compile(AG["accept_words"], re.I)
FILLER_RE = re.compile(AG["accept_fillers"], re.I)


class Unauthorised(ValueError):
    """A staged event touches the PC and nothing authorises it: the turn fails closed and the rows are logged."""

    def __init__(self, rows: list):
        self.rows = rows
        super().__init__("unauthorised: " + "; ".join(f"{r.event_id} {r.kind}: {r.why}" for r in rows)[:300])


def touches_pc(e: dict, pc: str) -> bool:
    """The event changes the PC's own state: coin, items, place, hp, conditions, home, faction, promises, skills,
    tongues, knowledge, time spent, how someone regards them, or words in their name. Someone else speaking to the PC
    changes nothing of theirs."""
    k, p = e["kind"], e.get("payload", {})
    if k in ("utterance", "tell"):
        return p.get("speaker") == pc
    if k == "claim":
        return p.get("by") == pc
    if any(c.get("entity") == pc for c in e.get("changes", [])):
        return True
    if any(p.get(f) == pc for f in ("entity", "holder", "from", "to", "b")):
        return True
    return k in ("time_pass", "roll") and any(x.get("id") == pc for x in e.get("participants", []))


def ledger(events: list[dict], pc: str, ctx: dict) -> list:
    """One Authorisation row per event that touches the PC, from a pure reading of the events and the turn's
    authorisation context: {verb, attempt (an authorised attempt), confirmed, offer {id, kind}, asserts, said, source}.
    `source` is "action" for what the player's action staged, or the name of the world step that produced the events."""
    from .contracts import Authorisation
    rows, roll = [], next((e["id"] for e in events if e["kind"] == "roll"), "")
    verb, offer = ctx.get("verb", ""), ctx.get("offer") or {}
    okinds = set(LG["offer"].get(offer.get("kind", ""), [])) if offer.get("id") else set()
    for e in events:
        if not touches_pc(e, pc):
            continue
        k, p = e["kind"], e.get("payload", {})
        cause = (e.get("causes") or [""])[0]
        if ctx.get("source", "action") != "action":
            rows.append(Authorisation(e["id"], k, "simulation", cause or ctx["source"]))
        elif k == "utterance":
            rows.append(Authorisation(e["id"], k, "intent", verb))      # the words themselves are checked by `authorised`
        elif okinds and k in okinds:
            rows.append(Authorisation(e["id"], k, "offer", offer["id"]))
        elif verb == "attempt" and ctx.get("attempt") and k in LG["referee"] and roll:
            rows.append(Authorisation(e["id"], k, "confirm" if ctx.get("confirmed") else "referee", roll))
        elif k in LG["intent"].get(verb, []):
            rows.append(Authorisation(e["id"], k, "intent", verb))
        elif verb == "talk" and k in LG["talk_assert"] and ctx.get("asserts"):
            rows.append(Authorisation(e["id"], k, "intent", "talk:assert"))
        elif k == "transfer" and p.get("to") == pc and p.get("from") != pc and p.get("item") in ctx.get("own_items", ()):
            rows.append(Authorisation(e["id"], k, "simulation", "restitution"))   # the PC's own thing given back (a solved theft)
        elif k in LG["world_acts"] or (k == "move" and p.get("mode") == "carried") \
                or (k == "time_pass" and any(x.get("role") == "target" and x.get("id") == pc for x in e.get("participants", []))):
            rows.append(Authorisation(e["id"], k, "simulation", cause or "law"))    # the world acting on the PC (the watch)
        else:
            rows.append(Authorisation(e["id"], k, None, "", f"verb {verb or '?'} authorises no {k} on the PC"))
    return rows


def violations(rows: list) -> list:
    return [r for r in rows if r.authoriser is None]


def referee_allowed(family: str | None, confirmed: bool, targeted: bool) -> set[str]:
    """The PC-touching referee effects an authorised attempt of this family may lead to (AGN7-04)."""
    if family in RE_FX["families"]:
        allowed = set(RE_FX["families"][family])
    else:
        allowed = set(RE_FX["open"]) | (set(RE_FX["open_targeted"]) if targeted else set())
    return allowed | (set(RE_FX["confirmed"]) if confirmed else set())


def risky_family(text: str) -> str | None:
    from .intent import QUOTE_RE, figure_words
    from .referee import family
    if figure_words(text):                               # P1-A3: an idiom or an interjection ("Shoot.") risks nothing
        parts = re.split(r"\s*(?:[,;]|\band then\b|\bthen\b)\s*", text, maxsplit=1)
        return risky_family(parts[1]) if len(parts) == 2 and parts[1].strip() else None      # ... but a real blow after the idiom ("kill time and then kill him") still asks
    said = QUOTE_RE.sub(" ", text)                       # words said aloud are not an attempt
    if _IDIOMS:
        said = _IDIOMS.sub(" ", said)
    for name, rx in _VIOLENCE:                           # escalation words ("curse and strike") do not switch the gate off
        if name in AG["confirm_families"] and rx.search(said):
            return name
    f = family(said)
    return f["name"] if f and f["name"] in AG["confirm_families"] else None


def is_confirmation(text: str) -> bool:
    """Only a bare yes confirms ("yes", "yes!", "do it."); "yes but no" or "do it later" is something else."""
    t, hit = text.strip().lower(), False
    while t:                                             # only confirm phrases, in any order: "yes, do it", "yes!"
        m = CONFIRM_RE.match(t)
        if not m and hit:
            m = re.match(r"(?:sir|madam|ma'am|my\s+lord|my\s+lady|my\s+friend|friend|mate|boss|thanks|thank\s+you|then|please|indeed)\b", t)      # a courtesy after a yes ("yes sir", "sure thing, friend")
        if not m:
            return False
        hit, t = True, re.sub(r"^[\s,.!;]+", "", t[m.end():])
    return hit


# ---------- MA-004: the referee model is an untrusted proposer ----------

ME = AG["model_effects"]


def _head_clause(span: str) -> str:
    """The attempt from its head verb on, outside quotes, without "/do", "I" or "try to"."""
    from .intent import _head
    s = re.sub(r"^\s*/do\s+", "", span or "", flags=re.I)
    return _head(s)[0]


def act_class(span: str) -> str:
    """The typed class of the player's own attempt words: violence, theft, magic, request, benign, motion or other.
    Read only from existing word classes (the violence and theft gates, the harm class of the speech-act reader, the magic
    words, the request kinds, the engine's verb classes and perception verbs, and the closed class of directional
    particles), never from what the referee proposed."""
    from .intent import PERCEIVE, VERBS, request_frame
    from .interpret import _in
    from .psychology import request_kind
    from .referee import ESCALATE
    s = _head_clause(span)
    if not s:
        return "other"
    words = re.findall(r"[a-z']+", s)
    verb = words[0] if words else ""
    risky = risky_family(s)
    if risky == "fight" or (verb and _in(verb, "harm")):
        return "violence"
    if risky == "steal":
        return "theft"
    if ESCALATE.search(s):
        return "magic"
    if request_kind(s) or request_frame(s):
        return "request"
    vs = dict(VERBS)
    vs["gesture"] = vs["gesture"].split(r")\b")[0] + r")\b"     # the gesture verb itself, whatever follows it
    if any(re.match(vs[k], s) for k in ("gesture", "talk", "look", "give", "buy", "wait", "inventory", "store", "retrieve")) \
            or verb in PERCEIVE or (verb and _in(verb, "saying")):
        return "benign"
    rest = [x for x in words[1:] if not x.endswith("ly")]
    if re.match(vs["move"], s) or (rest and rest[0] in ME["directional"]):
        return "motion"
    return "other"


def _names(npc: dict) -> list[str]:
    return [x.lower() for x in (npc.get("name"), (npc.get("name") or "").split(" ")[0], npc.get("short"), npc.get("role")) if x]


def object_of(span: str, npc: dict | None) -> bool:
    """The named person is the direct object of the head verb ("headbutt Irn", "shove the innkeeper into the table"),
    not a complement of another verb ("make Irn feel welcome")."""
    if not npc:
        return False
    s = _head_clause(span)
    m = re.match(r"[a-z']+\s+(?:the\s+)?(.*)$", s)
    if not m:
        return False
    tail = m.group(1)
    for n in sorted(_names(npc), key=len, reverse=True):
        if tail.startswith(n) and (len(tail) == len(n) or not tail[len(n)].isalnum()):
            after = re.findall(r"[a-z']+", tail[len(n):])
            return not after or after[0] in ME["object_links"]            # "Irn's eye" is not Irn
    return False


def _gain(e: dict) -> bool:
    t = e.get("type")
    return t in ME["gains"] or (t == "relate" and e.get("axis") in ME["positive_axes"] and isinstance(e.get("delta"), int) and e["delta"] > 0)


def screen_model(prop: dict, span: str, target: dict | None) -> tuple[dict, list[str], bool]:
    """A referee-model proposal reduced to what the player's own words can lead to (MA-004). Returns (the screened
    proposal, why each removed effect was removed, whether what is left needs the player's yes first). The proposal's
    own family and target are not trusted: the target is the person the words name."""
    cls = act_class(span)
    tier = ME["classes"][cls]
    allow, ask = set(tier["allow"]), set(tier["ask"])
    if target is not None and object_of(span, target):
        ask |= set(tier.get("ask_on_object", []))
    tid = target["id"] if target else None
    out = json.loads(json.dumps(prop))
    out.pop("family", None)                             # the model cannot claim a grammar family (or its trust)
    out["target"] = tid
    outs = out.get("outcomes") or {}
    poisoned = any(isinstance(e, dict) and _gain(e) for e in (outs.get("failure") or {}).get("effects", []))
    refused, asks = [], False
    for band in ("success", "partial", "failure"):
        b = outs.get(band)
        if not isinstance(b, dict):
            continue
        keep = []
        for e in b.get("effects", []):
            t = e.get("type") if isinstance(e, dict) else None
            why = None
            if t not in allow and t not in ask:
                why = f"{t}: not something a {cls} attempt can lead to"
            elif t in ME["on_person"] and (tid is None or e.get("npc") != tid):
                why = f"{t}: only the person the attempt is aimed at"
            elif poisoned and _gain(e):
                why = f"{t}: a gain offered even if the attempt fails"
            elif band == "failure" and (_gain(e) or t in ME["not_on_failure"]):
                why = f"{t}: not an outcome of failing"
            if why:
                refused.append(why)
                continue
            keep.append(e)
            asks = asks or t in ask
        b["effects"] = keep
    return out, refused, asks


def proposal_digest(prop: dict | None) -> str | None:
    """What a confirmation question showed: the proposal's effects by band and its target, hashed. A yes plays a
    proposal only while this still matches (MA-004: a yes is bound to the shown effect set)."""
    if not isinstance(prop, dict):
        return None
    import hashlib
    body = {"target": prop.get("target"), "outcomes": {b: (v or {}).get("effects", []) for b, v in sorted((prop.get("outcomes") or {}).items())}}
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:32]
