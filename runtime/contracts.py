"""Typed contracts between subsystems (Round 7).

`Interpretation` is one structured reading of one player line (r7 INT7 contract). A provider fills it (rules today,
fixtures in tests, a model later), code validates it, and the deterministic engine consumes it: routing, request
decisions, social effects and canon acts read the Interpretation, never the raw words. A provider interprets; it never
decides. It may only choose entity ids, event ids, offer ids and enum values that code supplied, and quote substrings
of the player's own input as evidence.

`Authorisation` is one row of the authorisation ledger: every event that touches the PC's own state names exactly one
authoriser (an intent verb, a confirmation, a referee outcome of an authorised attempt, an accepted offer id, or a
simulation cause). Ledger rows live in scene meta, outside the chain hash, and are never read by replay.

Neither type is canon. Nothing here is read by `project.apply`.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

IR = json.loads((Path(__file__).resolve().parents[1] / "rules" / "interpret.json").read_text())

ACTS: tuple = tuple(IR["acts"])                     # what a stretch of the line does, as the speaker means it
FORCE: tuple = tuple(IR["force"])                   # literal | ironic | figurative | hypothetical | reported | rhetorical
THREAT_MODE: tuple = tuple(IR["threat_mode"])       # direct | conditional | veiled
TARGET: tuple = tuple(IR["target"])                 # addressee | third_party | speaker | group | none
CLAIM_MODE: tuple = tuple(IR["claim_mode"])         # assert | question | hypothetical | deny | promise
CLARIFY_REASON: tuple = tuple(IR["clarify_reason"])
ACTION_VERBS: tuple = tuple(IR["action_verbs"])     # what the engine can execute; a provider can only pick
BASIS: tuple = tuple(IR["basis"])                   # why an action is in the reading: explicit, or only desired/reported/...
AUTHORISERS: tuple = ("intent", "confirm", "referee", "offer", "simulation")


@dataclass
class Ref:
    """An entity: resolved to one candidate id, or an unresolved mention with its candidates."""
    mention: str
    id: str | None = None
    candidates: list[str] = field(default_factory=list)
    role: str = "third_party"   # addressee | subject | object | possessor | third_party
    conf: float = 1.0


@dataclass
class EventRef:
    """A past event: by id, or an unresolved description (kind, participants, time hint) for code to resolve."""
    description: str
    id: str | None = None       # an EVT-... id from the candidate set
    kind: str | None = None     # an event kind from the event schema
    participants: list[Ref] = field(default_factory=list)
    when: str | None = None     # a hint ('last winter'), resolved by code against the calendar
    candidates: list[str] = field(default_factory=list)
    conf: float = 1.0


@dataclass
class Action:
    """An action the player's words commit the PC to (authorised) or only suggest (implied)."""
    verb: str                   # ACTION_VERBS
    args: dict = field(default_factory=dict)   # target, place: entity id; item: itype; qty: int; minutes; family; ...
    evidence: str = ""          # substring of the input; must lie outside quotes to authorise
    basis: str = "explicit"     # BASIS
    conf: float = 1.0


@dataclass
class ActReading:
    act: str                    # ACTS
    force: str = "literal"      # FORCE: sarcasm is a surface act with force ironic and an intended act
    intended: str | None = None
    target: str = "addressee"   # TARGET
    threat_mode: str | None = None
    span: str = ""              # substring of the input this reading covers
    conf: float = 1.0
    requested: Action | None = None   # for request/command/question acts: what is asked for (the identified object)


@dataclass
class Claim:
    """A proposition the player puts forward, with its assertion type."""
    content: str
    mode: str = "assert"        # CLAIM_MODE
    about: list[Ref] = field(default_factory=list)
    conf: float = 1.0


@dataclass
class Quote:
    """Speech the player quotes or reports; never the player's own commitment."""
    span: str
    speaker: Ref | None = None
    act: str | None = None
    conf: float = 1.0


@dataclass
class Clarification:
    needed: bool = False
    reason: str | None = None   # CLARIFY_REASON
    question: str = ""
    options: list[str] = field(default_factory=list)


@dataclass
class Offer:
    """A code-made offer shown to the player on an earlier turn; accepted only by its id."""
    id: str
    npc: str
    kind: str                   # decide | errand | invite | fine | lesson
    terms: dict = field(default_factory=dict)
    turn: int = 0
    t: int = 0


@dataclass
class Candidates:
    """Everything a provider may refer to, supplied by code for this turn."""
    speaker: str
    present: list[str]          # entity ids here (addressee candidates)
    partner: str | None         # who the PC was last talking with, if still here
    known: list[str]            # entity ids the PC can name (present or not)
    events: list[str] = field(default_factory=list)   # event ids relevant to this exchange
    offers: list[Offer] = field(default_factory=list)  # live code-made offers from an earlier turn
    labels: dict = field(default_factory=dict)        # id -> label the PC may see (masked names)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Interpretation:
    text: str
    speaker: str
    addressees: list[Ref] = field(default_factory=list)
    acts: list[ActReading] = field(default_factory=list)
    entities: list[Ref] = field(default_factory=list)
    # Past events referred to: an EventRef, an event id (str), or a memory query (the memory batch's `MemoryQuery`,
    # defined in this module by that batch). Consumers branch on the type; nothing here imports it.
    referenced_events: list = field(default_factory=list)
    authorised: list[Action] = field(default_factory=list)
    implied: list[Action] = field(default_factory=list)
    claims: list[Claim] = field(default_factory=list)
    quotes: list[Quote] = field(default_factory=list)
    said: str | None = None              # the PC's own words, verbatim, when they speak them (quoted, or a bare spoken line)
    accepts: str | None = None           # the id of a live code-made offer this line explicitly accepts
    needs_adjudication: bool = False     # proposed by the provider, recomputed by code (interpret.authorise)
    purely_conversational: bool = True   # proposed by the provider, recomputed by code
    clarification: Clarification = field(default_factory=Clarification)
    provider: str = ""
    notes: list[str] = field(default_factory=list)   # validation demotions and overrides (code-written)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["referenced_events"] = [x if isinstance(x, (str, dict)) else (asdict(x) if hasattr(x, "__dataclass_fields__") else repr(x))
                                  for x in self.referenced_events]
        return d


@dataclass
class Authorisation:
    """One ledger row: the authoriser of one event that touches the PC's own state (None = a violation)."""
    event_id: str
    kind: str
    authoriser: str | None      # AUTHORISERS, or None when nothing authorises it
    ref: str = ""               # the verb, offer id, confirmation, roll event id or cause code it rests on
    why: str = ""

    def to_dict(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v not in (None, "")} | {"authoriser": self.authoriser}


# ---------- memory contracts (Round 7 memory batch) ----------
# `MemoryQuery` is what a question about the past asks, in ids and types, never in words; `MemoryAnswer` is the answer
# with its route and provenance. Whoever fills a query only states the question; code answers it and verifies it.

ROUTES = ("participant", "witnessed", "told", "rumour", "reputation", "inferred", "conversation")
MEMORY_ACTS = ("remembers", "heard", "recalls_now", "dont_know", "deflect", "ambiguous")
SUBJECTS = ("pc", "npc", "other", "both")
POLARITY = ("asked", "asserted", "hypothetical")


@dataclass(frozen=True)
class MemoryQuery:
    """A structured question about the past, as asked of one speaker (the listener, `npc`).

    event_id / claim_id: the exact event (seq) or claim asked about; every other part still has to hold.
    classes: memory classes the moment must be (rules/speech.json memory_answer: gift, debt, insult, violence, ...).
    roles: subject -> role it played ({"pc": "giver"}: the PC gave; {"npc": "lender"}: the listener lent).
    entities: role or subject -> entity id ({"receiver": "NPC-000004"}): the people it involved, by id.
    place_id, part, after, before: where and when (a place id, a part of the day, game-minute bounds).
    first: the earliest such moment. goods, amount: what changed hands.
    route: restrict the answer to a route ("participant", "witnessed", "told", "rumour", "reputation") or None for any.
    polarity: asked (a question), asserted (the PC states it happened), hypothetical (no memory is claimed).
    """
    event_id: int | None = None
    claim_id: str | None = None
    classes: tuple = ()
    roles: dict = field(default_factory=dict)
    entities: dict = field(default_factory=dict)
    place_id: str | None = None
    part: str | None = None
    after: int | None = None
    before: int | None = None
    first: bool = False
    goods: tuple = ()
    amount: int | None = None
    route: str | None = None
    polarity: str = "asked"

    def __post_init__(self):
        if self.route is not None and self.route not in ROUTES:
            raise ValueError(f"route {self.route!r} not in {ROUTES}")
        if self.polarity not in POLARITY:
            raise ValueError(f"polarity {self.polarity!r} not in {POLARITY}")
        for s in self.roles:
            if s not in SUBJECTS:
                raise ValueError(f"subject {s!r} not in {SUBJECTS}")

    @property
    def vague(self) -> bool:
        """Names no moment at all ("do you remember me?")."""
        return not (self.event_id is not None or self.claim_id or self.classes or self.entities or self.goods or self.amount)


@dataclass(frozen=True)
class MemoryAnswer:
    """What the speaker answers from. `event_seq` is the remembered (or reported) event, `claim_id` the claim a hearsay
    answer rests on; `route` how the speaker knows it; `by` who told them (told) or the town the talk is in (rumour,
    reputation); `confidence` how sure they are (1.0 for what they lived through)."""
    act: str
    event_seq: int | None = None
    claim_id: str | None = None
    route: str = ""
    by: str | None = None
    confidence: float = 0.0

    def __post_init__(self):
        if self.act not in MEMORY_ACTS:
            raise ValueError(f"act {self.act!r} not in {MEMORY_ACTS}")
        if self.act in ("remembers", "recalls_now") and self.event_seq is None:
            raise ValueError("a remembered answer cites its event")
        if self.act == "heard" and not self.claim_id:
            raise ValueError("a hearsay answer cites its claim")

    def ref(self) -> str:
        """The reference a memory line carries: E<seq> for an event, the claim id for hearsay."""
        return f"E{self.event_seq}" if self.event_seq is not None and self.act != "heard" else (self.claim_id or "")

    def to_dict(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v not in (None, "")}
