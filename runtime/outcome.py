"""The final resolved-outcome boundary (plan step 6, E12 pilot; invariants I14, I16, I19).

Staging hands ONE immutable value to `authorise_outcome`: the complete batch of events (the action's own, every derived
event of the world steps, a death's heir and estate, crafting and survival, and what narration recorded), the projected
state it leads to, and the meta changes that commit with it. `authorise_outcome` runs the existing pure checks over the
whole batch and returns an `Approval` bound to a digest of exactly that batch and the head it applies to. `Store.commit_turn`
recomputes the digest from what it is actually asked to write and refuses a batch that differs, and evaluates the commit
guard inside its transaction on the head the batch applies to. Nothing here writes anything.

The checks, all pure, all over the COMPLETE batch:
  - `safety.commit_problems` (it includes `safety.forbidden_events`, the door-2b rule table, and the child-canon rules);
  - `consistency.check_state` on the state the batch leads to;
  - the authority check (`agency.authorised`) on every event, with the authority each event rests on: the turn's own
    action, a second action's own verb, or an explicit ENGINE tag (a death's heir and estate, a dying friend's bedside, a
    collapse's care and debt, the body's own record). An engine tag is never an exemption by omission: it is valid only
    for the kinds its authority may emit (`ENGINE_KINDS`), and a tagged event of any other kind is checked like the rest;
  - `safety.state_problems` where the build has it (the child-safety branch's predicted-final-state check).
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

from . import agency as AGN
from . import consistency as CON
from . import project
from .ledger import text_bytes

POLICY_VERSION = 1       # bump when the set of checks changes: an approval is bound to the policy that gave it

# The authority an engine-made event rests on, and the kinds each may emit. A tag outside its kinds does not exempt the event.
ENGINE_KINDS = {
    "death": frozenset({"status_change", "create_entity", "faction", "transfer", "tenancy", "learn", "relate"}),
    "estate": frozenset({"transfer", "estate_close", "fulfil", "break_promise", "promise", "estate", "status_change", "relate"}),
    "bedside": frozenset({"transfer", "thread_update"}),
    "survival": frozenset({"author", "transfer", "promise"}),
    "encounter": frozenset({"create_entity", "damage"}),   # the road's surprise scene: the people met there, a wolf's bite (2026-11-22)
    "autonomy": frozenset({"transfer"}),                   # a person's own gift to the PC in the world step (soak 2026-11-23): their act, not the PC's
}
# What the PC's own goods may do without the player giving, and only as the authority they rest on: what a death leaves
# (inheritance), a dying friend's last wish, the care a collapse costs. No other tag exempts a transfer out of the PC's purse.
_PC_TRANSFER_FOR = {"death": {"inheritance"}, "bedside": {"last_wish"}, "survival": {"care"}}

# Command doors (a /correct, /pronouns, /difficulty, /gift ...): the player typed the command, the events may only be of its kinds.
MODE_KINDS = {"author": frozenset({"author"}), "people": None, "seed": None}


class OutcomeRefused(Exception):
    """The complete resolved outcome failed final authorisation. Nothing was written."""

    def __init__(self, problems: list[str], stage: str = "outcome"):
        super().__init__("; ".join(problems)[:300])
        self.problems, self.stage = problems, stage


class ApprovalMismatch(Exception):
    """The batch handed to commit differs from the batch that was approved (I19), or its approval is for another head."""


class UnguardedCommit(Exception):
    """A commit with no guard installed or no approval: not possible outside a test that opts out explicitly."""


@dataclass(frozen=True)
class Approval:
    digest: str
    request_id: str | None
    turn: int
    base_seq: int
    head_hash: str
    policy_version: int
    verdict: str = ""                        # the harmless-verdict id the outcome was sealed with ("" when none)


@dataclass(frozen=True)
class StagedOutcome:
    """The one value staging hands over. `events_json` and `meta_json` are canonical text, so nothing that holds the live
    lists can change what was sealed; `state` is the projected state (a persistent value: `project.apply` copies)."""
    request_id: str | None
    turn: int
    base_seq: int
    head_hash: str
    events_json: tuple
    meta_json: str
    world_json: str
    answers: str | None
    state: dict
    mode: str                                # "turn", or a command door: "author", "people", "seed"
    default_ctx: tuple | None                # (verb, said, allowed kinds) of the turn's own action
    ctx_by_seq: tuple                        # ((seq, (verb, said, kinds)), ...) a second action's own authority
    engine_by_seq: tuple                     # ((seq, tag), ...) explicit engine authority
    verdict: str = ""                        # id of the HARMLESS verdict (safety.issue_verdict) for the act that produced the batch

    @property
    def events(self) -> list[dict]:
        return [json.loads(x) for x in self.events_json]


def _canon(x) -> str:
    return project.canonical_json(x if x is not None else {})


def batch_digest(request_id, turn, base_seq, events_json, meta_json, world_json, answers, verdict: str = "") -> str:
    h = hashlib.sha256()
    for part in (str(request_id), str(turn), str(base_seq), str(answers), meta_json, world_json, str(len(events_json))):
        h.update(text_bytes(part))
        h.update(b"\x00")
    for x in events_json:
        h.update(text_bytes(x))
        h.update(b"\x00")
    if verdict:                                              # bound only when there is one: a turn with no verdict digests as before
        h.update(b"verdict\x00" + verdict.encode())
    return h.hexdigest()


def seal(*, request_id, turn, base_seq, head_hash, events, state, meta_updates=None, world_updates=None, answers=None,
         mode="turn", default_ctx=None, ctx_by_seq=None, engine_by_seq=None, verdict="") -> StagedOutcome:
    return StagedOutcome(request_id, turn, base_seq, head_hash, tuple(project.canonical_json(e) for e in events),
                         _canon(meta_updates), _canon(world_updates), answers, state, mode,
                         None if default_ctx is None else (default_ctx[0], default_ctx[1], frozenset(default_ctx[2] or ())),
                         tuple(sorted((s, (c[0], c[1], frozenset(c[2] or ()))) for s, c in (ctx_by_seq or {}).items())),
                         tuple(sorted((engine_by_seq or {}).items())), verdict or "")


def engine_lawful(tag: str, e: dict, pc: str) -> bool:
    """Whether an engine tag really covers this event: the kind is one its authority emits, and the PC's own goods move only
    as the thing the authority is (an inheritance, a last wish)."""
    kinds = ENGINE_KINDS.get(tag)
    if kinds is None or e.get("kind") not in kinds:
        return False
    p = e.get("payload") or {}
    if e["kind"] == "transfer" and p.get("from") == pc:
        return p.get("for") in _PC_TRANSFER_FOR.get(tag, ())
    return True


def authority_problems(events: list[dict], pc: str, default_ctx, ctx_by_seq: dict, engine_by_seq: dict) -> list[str]:
    out = []
    for e in events:
        tag = engine_by_seq.get(e["seq"])
        if tag is not None and engine_lawful(tag, e, pc):
            continue
        verb, said, kinds = ctx_by_seq.get(e["seq"]) or default_ctx
        out += AGN.authorised([e], pc, verb, said, set(kinds or ()))
    return out


def authorise_outcome(game, staged: StagedOutcome) -> Approval:
    """Run the pure checks over the complete sealed batch. Raises `safety.CommitRefused` for a child-safety problem (the
    caller answers it as it always did) and `OutcomeRefused` for any other; returns the approval the commit will verify.
    `game` supplies the base state, the seed and the PC: anything with `.state`, `.seed` and `.pc`."""
    from . import safety as SAFE
    events = staged.events
    if staged.mode in MODE_KINDS and MODE_KINDS[staged.mode] is not None:
        bad = [f"{e['id']}: a {e['kind']} event from a {staged.mode} command" for e in events if e["kind"] not in MODE_KINDS[staged.mode]]
        if bad:
            raise OutcomeRefused(bad, "mode")
    if events:
        bad = SAFE.batch_problems(game, events)              # commit_problems (incl. forbidden_events), state_problems, PC-minor link: every event, derived ones too
        if bad:
            raise SAFE.CommitRefused(bad)
    if staged.mode == "turn" and events:
        exempt = {e["seq"] for e in events if (t := dict(staged.engine_by_seq).get(e["seq"])) is not None and engine_lawful(t, e, game.pc)}
        fx = SAFE.minor_effects(game, events, exempt)
        if fx and not SAFE.verify_verdict(game, staged.verdict, staged.head_hash):
            raise OutcomeRefused(["no harmless verdict for the act behind an effect on a minor: " + "; ".join(fx)[:200]], "verdict")
    problems = list(CON.check_state(staged.state, events))
    if staged.default_ctx is not None:
        problems += authority_problems(events, game.pc, staged.default_ctx, dict(staged.ctx_by_seq), dict(staged.engine_by_seq))
    if problems:
        raise OutcomeRefused(problems)
    return Approval(batch_digest(staged.request_id, staged.turn, staged.base_seq, staged.events_json, staged.meta_json,
                                 staged.world_json, staged.answers, staged.verdict),
                    staged.request_id, staged.turn, staged.base_seq, staged.head_hash, POLICY_VERSION, staged.verdict)


def digest_of_commit(request_id, turn, base_seq, bodies, meta_updates, world_updates, answers, verdict: str = "") -> str:
    """What `Store.commit_turn` recomputes from the arguments it is actually given."""
    return batch_digest(request_id, turn, base_seq, tuple(bodies), _canon(meta_updates), _canon(world_updates), answers, verdict)
