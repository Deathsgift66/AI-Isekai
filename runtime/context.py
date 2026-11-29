"""Context awareness: one derived picture of the current scene (docs/systems/10_context_awareness.md).

`build()` assembles, from canon and recent scene metadata only, what every subsystem needs to know about "now":
where the player is and how they got there, who is present and what they are doing (talking with the PC,
just arrived, hostile, afraid), the conversation in progress, the PC's condition, obligations here, and a
focus stack of recently relevant people and places for resolving "her", "them", "it", "there", "the woman",
"go back". Intent parsing, narration and speech read the same object, so they cannot disagree about the scene.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from typing import Any

from . import affect as AFF
from . import calendar as cal
from . import conditions as CDN
from . import place as PL
from . import portrait as POR

GENDER_NOUNS = {"woman": "she", "lady": "she", "girl": "she", "madam": "she", "man": "he", "fellow": "he", "boy": "he",
                "guy": "he", "sir": "he", "person": None, "stranger": None, "one": None}
OBJ = {"her": "she", "him": "he", "them": "they", "she": "she", "he": "he", "they": "they"}


# ---------- the typed layer (round 7, CTX7): one snapshot, typed facts with refs, one rendering edge ----------
# A turn's narrator input, sheet, plan and arrival text are all derived from ONE `SceneSnapshot` taken at a fixed
# `as_of_seq` (the post-turn staged state), so two time slices can never feed one prompt (CTX7-01). Authoritative
# items carry a `Ref` to the entity or event they come from; free text exists only inside `UnverifiedStatement` and
# in what `render_*` returns, and names are masked at that single edge from the PC's own knowledge (CTX7-04).

@dataclass(frozen=True)
class Ref:
    kind: str                       # event | entity | claim | item | proposal
    id: str
    seq: int | None = None          # event position; never later than the snapshot's as_of_seq

    def __str__(self) -> str:
        return self.id


@dataclass(frozen=True)
class PersonRef:
    """Who is here. Name visibility and stance are separate fields: an NPC whose name the PC has not learned still
    has a stance toward the PC (CTX7-03)."""
    entity: Ref
    name_visible: bool              # from the PC's own knowledge (names_known), never from stance
    name: str
    short: str
    epithet: str                    # the distinguishing label used while the name is unknown
    pronoun: str
    stance: str = ""                # how they treat the PC, independent of name_visible
    manner: str = ""

    @property
    def label(self) -> str:
        return self.name if self.name_visible else self.epithet


@dataclass(frozen=True)
class VisitHistory:
    """One derivation of "have I been here", read from the event log (the start place counts as visited)."""
    first: bool
    visits: int = 0
    last_t: int | None = None


@dataclass(frozen=True)
class SceneSnapshot:
    as_of_seq: int
    clock: int
    place: Ref
    place_name: str
    part: str
    weather: str
    present: tuple[PersonRef, ...] = ()      # the only list that the sheet, the arrival text and the speakers read
    visit: VisitHistory | None = None

    def ids(self) -> list[str]:
        return [p.entity.id for p in self.present]

    def arrival_people(self, cap: int = 4) -> list[str]:
        """The arrival beat's "who is here" phrases, one per person on the sheet, each distinguishable (CTX7-09)."""
        return [f"{p.label} ({p.pronoun})" for p in self.present[:cap]]

    def validate(self, *, refs: list[dict], present: list[str], location: str, beats: list[dict]) -> list[str]:
        """Build-time invariants: the contract's pieces agree with the snapshot. Returns problems (empty when sound)."""
        bad = []
        if sorted(r["id"] for r in refs) != sorted(self.ids()) or sorted(present) != sorted(self.ids()):
            bad.append("sheet, present and snapshot list different people")
        if self.place_name not in location or self.part.lower() not in location.lower():
            bad.append("location card disagrees with the snapshot")
        for b in beats:
            if b.get("kind") in ("arrive", "observe") and "present: " in (b.get("fact") or ""):
                listed = (b["fact"].split("present: ", 1)[1].split("; optionally", 1)[0]).split("; ")
                labels = [x for x in listed if x.endswith(")")]
                if labels and (len(labels) != min(len(self.present), 4) or len(set(labels)) != len(labels)):
                    bad.append("arrival list disagrees with the snapshot")
        return bad


# the fact classes of the narrative context; text is only ever produced by `render_*`
@dataclass(frozen=True)
class ConfirmedFact:               # a world fact from the projection
    subject: Ref
    predicate: str
    value: Any
    source: Ref | None = None


@dataclass(frozen=True)
class PlayerKnowledge:             # what the PC has learned (names_known included)
    fact: Ref
    mode: str                      # witnessed | told | read | inferred
    learned_at: Ref | None = None


@dataclass(frozen=True)
class NpcBelief:                   # what one NPC holds, only ever in that NPC's own plan
    holder: Ref
    claim: Ref
    stance: str                    # holds | denies | doubts
    confidence: float = 1.0
    source: Ref | None = None


@dataclass(frozen=True)
class SceneCondition:              # place, weather, crowd, wound, condition
    kind: str
    subject: Ref
    value: str
    as_of_seq: int = 0


@dataclass(frozen=True)
class HistoricalEvent:             # a remembered event, with its date; rendering is produced, never stored
    event: Ref
    viewers: tuple[Ref, ...] = ()
    when: int = 0
    age_minutes: int = 0
    salience: int = 0


@dataclass(frozen=True)
class UnverifiedStatement:         # the only home of free text: rumour, an assertion, a player claim, referee prose
    claim: Ref | None
    text: str
    status: str = "rumour"         # rumour | assertion | player_claim | referee_prose | model_detail
    about: tuple[Ref, ...] = ()


@dataclass(frozen=True)
class Proposal:                    # suggested, never narrated as having happened
    id: Ref
    by: str                        # player | npc | referee
    effects: tuple[Any, ...] = ()


@dataclass(frozen=True)
class Approval:                    # the engine's verdict on a proposal
    proposal: Ref
    verdict: str                   # allowed | partial | refused
    rule: str = ""
    roll: Ref | None = None


@dataclass(frozen=True)
class Executed:                    # only these may be narrated as having happened
    approval: Ref | None
    events: tuple[Ref, ...] = ()


FACT_CLASSES = {"confirmed": ConfirmedFact, "player_knowledge": PlayerKnowledge, "npc_belief": NpcBelief, "scene": SceneCondition,
                "history": HistoricalEvent, "unverified": UnverifiedStatement, "proposed": Proposal, "approved": Approval,
                "executed": Executed}


def render_statement(stmt: UnverifiedStatement, state: dict, met_ids, pc: str) -> str:
    """The single rendering edge for unverified text: names the PC has not learned become the person's role, and the
    status (not a string the writer chose) says how the line is qualified (CTX7-04)."""
    from .codex import mask_names
    text = mask_names(stmt.text, state, met_ids, pc)
    return f"{text} (unconfirmed)" if stmt.status in ("rumour", "assertion", "player_claim") else text


def visit_history(mem, w, loc: str, before: str | None = None) -> VisitHistory:
    """The one derivation of whether the PC has been to `loc`, read from the event log: an arrival in its scope, the campaign
    starting in its scope, or the PC standing in its scope before this turn (`before`: where the turn began; a town counts a
    visit to any of its sites). Beat, familiarity and pacing novelty all read it (CTX7-02)."""
    from . import recall as RCL
    scope = RCL.visit_scope(w, loc)
    moves = RCL.pc_moves(mem, w)
    seen = before in scope if before else False
    seen = seen or any(m[1] in scope for m in moves)
    if not seen and moves:
        row = mem.store.db.execute("SELECT body FROM event WHERE seq=?", (moves[0][0],)).fetchone()
        seen = bool(row) and json.loads(row[0]).get("payload", {}).get("from") in scope
    v = RCL.last_visit(mem, w, loc)
    return VisitHistory(first=not seen, visits=(v or {}).get("visits", 0), last_t=(v or {}).get("last_t"))


def person_refs(refs: list[dict]) -> tuple[PersonRef, ...]:
    """PersonRefs from the (refined) reference sheet: the sheet's own labels, so nothing is re-derived elsewhere."""
    return tuple(PersonRef(Ref("entity", r["id"]), bool(r.get("known")), r["full"], r["short"], r["epithet"], r["pronoun"],
                           r.get("stance", ""), r.get("manner", "")) for r in refs)


def snapshot(w, refs: list[dict], visit: VisitHistory | None) -> SceneSnapshot:
    here = w.here()
    return SceneSnapshot(as_of_seq=w.state["seq"], clock=w.now, place=Ref("entity", here["id"]), place_name=here["name"],
                         part=cal.date(w.now)["part"], weather=cal.weather(w.seed, cal.day(w.now))["state"],
                         present=person_refs(refs), visit=visit)


@dataclass
class SceneContext:
    place: str
    place_id: str
    previous_place: str | None
    time: str
    pc_condition: str
    present: list[dict] = field(default_factory=list)      # {id, label, pronoun, role, doing}
    conversation: dict | None = None                       # {partner, exchanges, last_topic}
    obligations_here: list[str] = field(default_factory=list)
    focus: list[dict] = field(default_factory=list)        # most recent first: {id, pronoun, kind}
    talk_about_pc: list[str] = field(default_factory=list)  # what this town says about the PC (phase 22), rendered through the PC's own knowledge
    talk_facts: list[UnverifiedStatement] = field(default_factory=list)  # the same lines as typed statements with their claim refs
    place_lines: list[str] = field(default_factory=list)    # derived place card: landscape, features, today, how the PC looks (round 5)

    def to_dict(self) -> dict:
        return asdict(self)

    def lines(self) -> list[str]:
        out = [f"PC condition: {self.pc_condition}"] + list(self.place_lines)
        if self.conversation:
            c = self.conversation
            out.append(f"In conversation with {c['label']} ({c['exchanges']} exchange{'' if c['exchanges'] == 1 else 's'} so far)")
        for p in self.present:
            if p.get("doing"):
                out.append(f"{p['label']}: {p['doing']}")
        out += [f"Open here: {o}" for o in self.obligations_here]
        out += [f"Said about the PC in town: {t}" for t in self.talk_about_pc]
        return out


def for_narrator(ctx: SceneContext, *, verb: str, speaking: bool, arriving: bool, shown: set = frozenset(),
                 customs: list[dict] = (), elder: bool = False, wounds: list[str] = ()) -> list[str]:
    """The context lines that bear on this moment (ARC-02), not the whole picture every turn: the PC's condition
    only when it is not 'unhurt'; this turn's wounds as canon recorded them; who is doing what (the conversation
    line once, not again per person); promises due here; town talk about the PC only on arrival or when someone
    speaks to them, newest first and once per visit (`shown`); a known custom only when the act touches it."""
    from .narration import NR
    out = []
    if ctx.pc_condition and ctx.pc_condition != "unhurt":
        out.append(f"Your condition: {ctx.pc_condition}")
    out += list(wounds)
    out += [x for x in ctx.place_lines if arriving or x not in shown]   # the place card on arrival; after that only what changed (B4 + ARC-02)
    partner = ctx.conversation["partner"] if ctx.conversation else None
    if ctx.conversation:
        out.append(f"In conversation with {ctx.conversation['label']} ({ctx.conversation['exchanges']} exchange{'' if ctx.conversation['exchanges'] == 1 else 's'} so far)")
    out += [f"{p['label']}: {p['doing']}" for p in ctx.present if p.get("doing") and p["id"] != partner]
    out += [f"Open here: {o}" for o in ctx.obligations_here]
    if arriving or speaking:
        out += [x for x in (f"Said about you in town: {t}" for t in ctx.talk_about_pc) if x not in shown][:1]
    rel = NR["custom_relevance"]
    for c in customs:
        verbs = rel.get(c.get("detector", ""), [])
        if verb in verbs and (c.get("detector") != "elder_first_name" or elder):
            out.append(f"Custom here: {c['context']}")
    return out


def pc_condition(pc: dict) -> str:
    hp, mx = pc.get("hp"), pc.get("hp_max")
    if hp is None or not mx:
        return "unhurt"
    r = hp / mx
    return "unhurt" if r >= 1 else "bruised" if r >= 0.7 else "hurt" if r >= 0.4 else "badly hurt"


def focus_stack(recent_meta: list[dict], state: dict, present_ids: list[str]) -> list[dict]:
    """People and places most recently in play, newest first: targets, speakers and hooks of the last scenes,
    then whoever is present."""
    seen, out = set(), []

    def push(eid, kind):
        e = state["entities"].get(eid)
        if e and eid not in seen:
            seen.add(eid)
            out.append({"id": eid, "pronoun": e.get("pronoun", "it" if e.get("type") == "loc" else "they"), "kind": e.get("type"), "src": kind})
    for m in reversed(recent_meta[-3:]):
        for t in m.get("intent", {}).get("targets", []):
            push(t, "target")
        for v in m.get("focus", {}).values():
            push(v, "speaker")
        for h in m.get("hooks", []):
            if h.get("via"):
                push(h["via"], "hook")
    for p in present_ids:
        push(p, "present")
    return out


def resolve_reference(word: str, stack: list[dict], present_ids: list[str], present: list[dict]) -> str | None:
    """'her', 'them', 'the woman', 'there', 'it' to an entity id, only when unambiguous."""
    w = word.lower().strip()
    if w in ("there", "it") and stack:
        loc = next((f["id"] for f in stack if f["kind"] == "loc"), None)
        if loc:
            return loc
    pron = OBJ.get(w)
    if pron:
        cands = [f for f in stack if f["kind"] == "npc" and f["id"] in present_ids and (f["pronoun"] == pron or pron == "they")]
        recent = [f["id"] for f in cands if f.get("src", "target") != "present"]
        if recent:                                        # the most recent in play (a target, a speaker, a hook) ...
            return recent[0]
        return cands[0]["id"] if len(cands) == 1 else None   # ... else only the one here who fits: never the first of two (P0-2)
    noun = w.removeprefix("the ").removeprefix("that ").removeprefix("this ")
    if noun in GENDER_NOUNS:
        pron = GENDER_NOUNS[noun]
        cands = [p["id"] for p in present if pron is None or p.get("pronoun") == pron]
        return cands[0] if len(cands) == 1 else None
    return None


def build(w, recent_meta: list[dict], visits: list[str]) -> SceneContext:
    here = w.here()
    pc = w.ent(w.pc)
    present = []
    partner = None
    last = recent_meta[-1] if recent_meta else {}
    if last.get("verb") == "talk" and last.get("intent", {}).get("targets"):
        partner = last["intent"]["targets"][0]
    elif last.get("focus", {}).get("them"):
        partner = last["focus"]["them"]
    for p in w.present():
        doing = ""
        env = AFF.envelope(w.state, p["id"], w.now, w.pc, True)
        if p["id"] == partner:
            doing = "talking with the PC"
        elif env.get("top") in ("anger", "resentment", "contempt"):
            doing = "hostile toward the PC"
        elif env.get("top") == "fear":
            doing = "wary of the PC"
        present.append({"id": p["id"], "label": p["name"] if w.met(p["id"]) else f"the {p.get('role') or 'stranger'}",
                        "pronoun": p.get("pronoun", "they"), "role": p.get("role"), "doing": doing})
    conv = None
    if partner and any(p["id"] == partner for p in present):
        n = 0
        for m in reversed(recent_meta):
            if m.get("verb") == "talk" and partner in m.get("intent", {}).get("targets", []) + list(m.get("focus", {}).values()):
                n += 1
            elif m.get("verb") not in ("talk",):
                break
        label = next(p["label"] for p in present if p["id"] == partner)
        conv = {"partner": partner, "label": label, "exchanges": n}
    obligations = [f"promise to {w.state['entities'].get(i['counterparty'], {}).get('name', 'someone')}: \"{i['wording']}\""
                   for i in w.state["open_items"].values()
                   if i["status"] == "open" and i.get("holder") == w.pc and i.get("counterparty") in {p["id"] for p in present}]
    prev = next((v for v in reversed(visits) if v != here["id"]), None)
    met = set(w.state.get("names_known", {}).get(w.pc, ()))
    talk = [UnverifiedStatement(Ref("claim", cid), stmt, "rumour", (Ref("entity", w.pc),))
            for cid, stmt in POR.heard_claims(w.state, w.region, w.pc, here["id"], [p["id"] for p in present], w.now, 2)]
    return SceneContext(place=here["name"], place_id=here["id"], previous_place=prev, time=cal.fmt(w.now),
                        pc_condition="; ".join([pc_condition(pc)] + CDN.describe(pc, w.now)), present=present, conversation=conv, obligations_here=obligations,
                        focus=focus_stack(recent_meta, w.state, [p["id"] for p in present]),
                        talk_about_pc=[render_statement(t, w.state, met, w.pc) for t in talk], talk_facts=talk,
                        place_lines=PL.card_lines(w.seed, w.region, w.state, here["id"], w.now, cal.weather(w.seed, cal.day(w.now))["state"], w.pc))
