"""Supersession in the event log (/review, docs/systems/65_review.md): the projection of `turn_superseded` and a fold that
applies it.

`turn_superseded` is a new kind, added as `attempt` was (no SEMANTICS bump: no stored campaign holds one and no earlier kind
projects differently). It lives here, beside `project.py`, and is fingerprinted with it (`project.REPLAY_CODE`): any edit changes `rules_version`
and invalidates checkpoints, as for any replay code.

Every reader of a full event stream that may hold a marker replays through `replay` (store, chain, checkpoint, compat,
memory and index rebuilds); `project.apply` and `project.replay` refuse a marker (no handler), so nothing ever applies one
without the state it needs.
"""
from __future__ import annotations

from . import project

SUPERSEDED_KIND = "turn_superseded"
VOID_KINDS = ("superseded", SUPERSEDED_KIND)          # history rows that hold a seq and say nothing (a superseded event, the marker)


def apply(state: dict, ev: dict, base: dict | None = None) -> dict:
    """`project.apply`, and for a `turn_superseded` event the projection from `base` (the state just before its batch)."""
    if ev.get("kind") == SUPERSEDED_KIND:
        if base is None:
            raise project.ProjectError("supersede_base", f"{ev.get('id')}: the state before turn {ev.get('payload', {}).get('turn')} is needed")
        return project._settle(_supersede(project._copy(base), state, ev))
    return project.apply(state, ev)


def replay(events, state: dict | None = None) -> dict:
    """`project.replay` for a stream that may hold supersessions: identical for one that holds none."""
    events = events if isinstance(events, list) else list(events)
    if not any(e.get("kind") == SUPERSEDED_KIND for e in events):
        return project.replay(events, state)
    s = project._copy(project.empty_state() if state is None else state)
    fold = Fold(events)
    for ev in events:
        try:
            s = fold.step(s, ev)
        except Exception as e:                       # name the event, for compatibility reports
            e.seq, e.event_kind = ev.get("seq"), ev.get("kind")
            raise
    return project._settle(s)


def _supersede(base: dict, cur: dict, ev: dict) -> dict:
    """The projection of `turn_superseded`. The superseded batch (seqs first_seq..last_seq, the head turn
    just before this event) has no effect: the state is `base` (the projection at first_seq - 1, a private copy, mutated
    here) exactly, entities, atoms, beliefs, relations, clocks, open items, schedule, claims and every derived table alike.
    The history list keeps one row per seq (index.py reads it by seq): the superseded seqs and the marker hold void rows
    that say nothing (no kind of the world, no summary, no place, no atom). `cur` (the state at the batch's end) is only
    checked: the marker must follow it directly."""
    p = ev.get("payload") or {}
    first, last = p.get("first_seq"), p.get("last_seq")
    if not isinstance(first, int) or not isinstance(last, int) or first < 1 or last != ev["seq"] - 1 or first > ev["seq"]:
        raise project.ProjectError("malformed_event", f"{ev.get('id')}: supersedes {first}..{last}, not the batch just before it")
    if ev["seq"] != cur["seq"] + 1:
        raise project.ProjectError("seq_gap", f"expected {cur['seq'] + 1}, got {ev['seq']}")
    if base["seq"] != first - 1:
        raise project.ProjectError("supersede_base", f"base at {base['seq']}, superseded batch starts at {first}")
    ids = p.get("event_ids") or []
    if len(ids) != last - first + 1:
        raise project.ProjectError("malformed_event", f"{ev.get('id')}: {len(ids)} event ids for seqs {first}..{last}")
    t = base["clock"]
    for i, seq in enumerate(range(first, last + 1)):
        base["events"].append({"seq": seq, "id": ids[i], "turn": p["turn"], "t_start": t, "t_end": t, "kind": "superseded",
                               "loc": None, "salience": 0, "summary": "", "rules_version": ev["rules_version"],
                               "chapter": base["chapter"], "code": None})
    base["events"].append({"seq": ev["seq"], "id": ev["id"], "turn": ev["turn"], "t_start": t, "t_end": t, "kind": SUPERSEDED_KIND,
                           "loc": None, "salience": 0, "summary": "", "rules_version": ev["rules_version"],
                           "chapter": base["chapter"], "code": None})
    base["seq"] = ev["seq"]
    return base


class Fold:
    """Steps a state through a known stream of events, `turn_superseded` included: the state just before each superseded
    batch is kept (one copy per supersession) and becomes the state at its marker. The ids of the superseded events are
    checked against the marker's list. `step` mutates and returns `s`, like `_apply_inplace`."""

    def __init__(self, events):
        self.starts = {}
        for ev in events:
            if ev.get("kind") == SUPERSEDED_KIND:
                self.starts[(ev.get("payload") or {}).get("first_seq")] = ev["seq"]
        self.snaps: dict[int, dict] = {}
        self.seen: dict[int, list] = {}

    def step(self, s: dict, ev: dict) -> dict:
        if ev["seq"] in self.starts:
            self.snaps[ev["seq"]] = project._fork(s)
            self.seen[ev["seq"]] = []
        if ev.get("kind") == SUPERSEDED_KIND:
            first = (ev.get("payload") or {}).get("first_seq")
            base, seen = self.snaps.pop(first, None), self.seen.pop(first, None)
            if base is None:
                raise project.ProjectError("supersede_base", f"{ev.get('id')}: the stream does not hold the state before seq {first}")
            if seen != list((ev.get("payload") or {}).get("event_ids") or []):
                raise project.ProjectError("malformed_event", f"{ev.get('id')}: superseded ids differ from the log")
            return _supersede(base, s, ev)
        for first in self.seen:
            self.seen[first].append(ev["id"])
        return project._apply_inplace(s, ev)


def void_seq(state: dict, seq: int) -> bool:
    """The history row at `seq` is a superseded event or a supersession marker (it holds the seq and says nothing)."""
    ev = state["events"]
    return 0 <= seq < len(ev) and ev[seq]["kind"] in VOID_KINDS
