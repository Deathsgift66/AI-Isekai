"""Hash chain and `doctor` (Implementation Spec section 4; ticket 2.5).

`campaign/chain.jsonl` has one row per turn: `{turn, prev, hash}` with
`hash = sha256(prev || canonical_json(events_of_turn) || scene_text)`. `doctor` recomputes the chain
from a list of events and scenes, checks event sequencing and schema, replays the events, and
compares the replayed records hash with a checkpoint when one is given. A flipped byte anywhere in
an event changes its canonical JSON and therefore the turn hash.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from jsonschema import Draft202012Validator

from . import project
from . import supersede as SUP

GENESIS = "0" * 64
LEDGER_V = 1      # version of the ledger digest format (D7); the store records the first turn hashed with it (`ledger_chain_from`)
SCHEMA = json.loads((Path(__file__).parent / "schemas" / "event.schema.json").read_text())
VALIDATOR = Draft202012Validator(SCHEMA)
# The schema's allOf is one if/then per event kind. Checking all 40 branches for every event is the hot path, so the
# same rules run as a base check plus the one branch for the event's kind (same verdicts, about 40x less work).
_BASE = Draft202012Validator({k: v for k, v in SCHEMA.items() if k != "allOf"})
_BY_KIND = {b["if"]["properties"]["kind"]["const"]: Draft202012Validator({"$defs": SCHEMA["$defs"], **b["then"]}) for b in SCHEMA["allOf"]}


def event_errors(e: dict) -> list:
    """Schema errors for one event: the base shape, then the payload rules of its kind."""
    errs = list(_BASE.iter_errors(e))
    v = _BY_KIND.get(e.get("kind")) if isinstance(e, dict) else None
    return errs + (list(v.iter_errors(e)) if v else [])


def _norm(o):
    """Canonical form for the ledger digest: floats become fixed-format strings (so the digest never depends on a float
    printer), everything else is already plain JSON."""
    if isinstance(o, float):
        return f"f{o:.9g}"
    if isinstance(o, dict):
        return {str(k): _norm(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_norm(v) for v in o]
    return o


def ledger_digest(turn: int, rows: list | None) -> str:
    """D7: deterministic digest of one turn's authorisation rows (scene meta `authority`), in stored order. It binds the turn
    number (a ledger cannot be moved to another turn), the row count and every row, as `canonical_json` (sorted keys,
    compact separators, no ASCII escaping). Reordering, editing, adding or erasing a row changes it."""
    body = {"v": LEDGER_V, "turn": turn, "n": len(rows or []), "rows": _norm(list(rows or []))}
    return hashlib.sha256(project.canonical_json(body).encode()).hexdigest()


def turn_hash(prev: str, events: list[dict], scene_text: str = "", ledger: str | None = None) -> str:
    """Chain version 1 (`ledger` None): sha256(prev || canonical events || scene text). Version 2 (D7, `ledger` = the turn's
    `ledger_digest`) appends a separator and the digest, so turns written before the cutover verify unchanged."""
    h = hashlib.sha256()
    h.update(prev.encode())
    h.update(project.canonical_json(events).encode())
    h.update(scene_text.encode())
    if ledger is not None:
        h.update(b"\x1fledger:" + ledger.encode())
    return h.hexdigest()


def by_turn(events: list[dict]) -> list[tuple[int, list[dict]]]:
    turns: dict[int, list[dict]] = {}
    for e in events:
        turns.setdefault(e["turn"], []).append(e)
    return sorted(turns.items())


def build(events: list[dict], scenes: dict[int, str] | None = None, prev: str = GENESIS,
          ledgers: dict[int, list] | None = None, ledger_from: int | None = None) -> list[dict]:
    """Chain rows for every turn in `events`, continuing from `prev`. Turns from `ledger_from` on (chain version 2, D7) also
    hash the digest of their rows in `ledgers`; earlier turns, and all turns when `ledger_from` is None, use version 1."""
    rows, scenes = [], scenes or {}
    grouped = dict(by_turn(events))
    for turn in sorted(set(grouped) | set(scenes)):
        evs = grouped.get(turn, [])
        led = ledger_digest(turn, (ledgers or {}).get(turn)) if ledger_from is not None and turn >= ledger_from else None
        h = turn_hash(prev, evs, scenes.get(turn, ""), led)
        rows.append({"turn": turn, "prev": prev, "hash": h})
        prev = h
    return rows


def extend(rows: list[dict], turn: int, events: list[dict], scene_text: str = "", ledger: list | None = None,
           versioned: bool = False) -> dict:
    prev = rows[-1]["hash"] if rows else GENESIS
    row = {"turn": turn, "prev": prev, "hash": turn_hash(prev, events, scene_text, ledger_digest(turn, ledger) if versioned else None)}
    rows.append(row)
    return row


def verify(rows: list[dict], events: list[dict], scenes: dict[int, str] | None = None, prev: str = GENESIS,
           ledgers: dict[int, list] | None = None, ledger_from: int | None = None) -> bool:
    return rows == build(events, scenes, prev, ledgers, ledger_from)


def state_hash(state: dict) -> str:
    return hashlib.sha256(project.records(state)).hexdigest()


class DoctorReport(dict):
    @property
    def ok(self) -> bool:
        return not self["problems"]


def doctor(events: list[dict], rows: list[dict], scenes: dict[int, str] | None = None,
           checkpoint: dict | None = None) -> DoctorReport:
    """Check sequencing, schema, replay and chain. `checkpoint` is `{seq, state_hash, chain_head}` as
    written by `runtime.checkpoint`; when given, the replayed state at `seq` must hash to `state_hash`
    and the chain row for the checkpoint's last turn must equal `chain_head`."""
    problems: list[str] = []
    for i, e in enumerate(events):
        if e.get("seq") != i:
            problems.append(f"seq_gap at index {i}: {e.get('seq')}")
        for err in event_errors(e):
            problems.append(f"schema {e.get('id')}: {'/'.join(map(str, err.absolute_path))} {err.message[:80]}")
    state = None
    try:
        state = SUP.replay(events)
    except project.ProjectError as ex:
        problems.append(f"replay: {ex}")
    expected = build(events, scenes)
    if rows != expected:
        bad = next((i for i, (a, b) in enumerate(zip(rows, expected)) if a != b), min(len(rows), len(expected)))
        problems.append(f"chain mismatch at row {bad}")
    if checkpoint is not None and state is not None:
        upto = [e for e in events if e["seq"] <= checkpoint["seq"]]
        try:
            if state_hash(SUP.replay(upto)) != checkpoint["state_hash"]:
                problems.append("checkpoint state_hash differs from replay")
        except project.ProjectError as ex:
            problems.append(f"checkpoint replay: {ex}")
        head = next((r["hash"] for r in reversed(expected) if r["turn"] <= upto[-1]["turn"]), GENESIS) if upto else GENESIS
        if head != checkpoint["chain_head"]:
            problems.append("checkpoint chain_head differs from chain")
    return DoctorReport(problems=problems, events=len(events), turns=len(expected),
                        head=expected[-1]["hash"] if expected else GENESIS, state_hash=state_hash(state) if state else None)


def load_rows(path: Path) -> list[dict]:
    return [json.loads(l) for l in Path(path).read_text().splitlines() if l.strip()]


def save_rows(path: Path, rows: list[dict]) -> None:
    Path(path).write_text("".join(project.canonical_json(r) + "\n" for r in rows))
