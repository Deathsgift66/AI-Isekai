"""Checkpoint writer and loader (Implementation Spec sections 4 and 10; ticket 2.6).

A checkpoint is the projected state at `seq` plus the chain head, zstd-compressed canonical JSON
with a sha256 footer in a small header record. Loading a checkpoint and replaying the tail of
events after `seq` equals a full replay (`project.records` byte-identical).
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import zstandard

from . import chain, project
from . import supersede as SUP

MAGIC = "isekai-checkpoint-1"


def encode(state: dict, chain_rows: list[dict] | None, level: int = 19, head: tuple | None = None) -> tuple[dict, bytes]:
    """(header, compressed body) for a state; the header carries the body hash and the chain head it agrees with.
    `head` = (turns, last_turn, hash) may be given instead of the whole chain."""
    body = project.records(state)
    if head is None:
        head = (len(chain_rows), chain_rows[-1]["turn"], chain_rows[-1]["hash"]) if chain_rows else (0, None, chain.GENESIS)
    header = {"magic": MAGIC, "seq": state["seq"], "clock": state["clock"], "chapter": state["chapter"],
              "state_hash": hashlib.sha256(body).hexdigest(), "chain_head": head[2], "turns": head[0],
              "last_turn": head[1],
              "rules_version": project.rules_version(), "size": len(body)}
    return header, zstandard.ZstdCompressor(level=level).compress(body)


def decode(header: dict, comp: bytes) -> dict:
    """The state, or ValueError if the body does not hash to the header."""
    try:
        body = zstandard.ZstdDecompressor().decompress(comp, max_output_size=max(header["size"], 1) * 2 + 1024)
        want = header["state_hash"]
    except zstandard.ZstdError as e:
        raise ValueError(f"checkpoint body unreadable: {e}") from e
    except (KeyError, TypeError) as e:                  # a header without its size or hash is as unreadable as a bad body
        raise ValueError(f"checkpoint header unreadable: {e!r}") from e
    if hashlib.sha256(body).hexdigest() != want:
        raise ValueError("checkpoint body corrupt")
    return json.loads(body)


def write(path: Path, state: dict, chain_rows: list[dict]) -> dict:
    header, comp = encode(state, chain_rows)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(project.canonical_json(header).encode() + b"\n" + comp)
    return header


def read_header(path: Path) -> dict:
    with open(path, "rb") as f:
        header = json.loads(f.readline())
    if header.get("magic") != MAGIC:
        raise ValueError("not a checkpoint")
    return header


def load(path: Path) -> tuple[dict, dict]:
    """Returns (header, state). Raises ValueError if the body does not hash to the header."""
    raw = Path(path).read_bytes()
    nl = raw.index(b"\n")
    header = json.loads(raw[:nl])
    if header.get("magic") != MAGIC:
        raise ValueError("not a checkpoint")
    body = zstandard.ZstdDecompressor().decompress(raw[nl + 1:], max_output_size=max(header["size"], 1) * 2 + 1024)
    if hashlib.sha256(body).hexdigest() != header["state_hash"]:
        raise ValueError("checkpoint body corrupt")
    return header, json.loads(body)


def resume(path: Path, events: list[dict]) -> dict:
    """Load a checkpoint and replay the events after its seq; a full replay of `events` when a supersession reaches into it."""
    header, state = load(path)
    tail = [e for e in events if e["seq"] > header["seq"]]
    if tail and tail[0]["seq"] != header["seq"] + 1:
        raise project.ProjectError("seq_gap", f"checkpoint at {header['seq']}, tail starts {tail[0]['seq']}")
    try:
        return SUP.replay(tail, state)
    except project.ProjectError as e:
        # a later /review superseded a batch the checkpoint reaches into: the tail lacks the state before that batch, which
        # the marker needs. The full history was given, so replay it from the start (as Store.state_at tries an older one).
        if e.reason != "supersede_base" or not events or events[0]["seq"] != 0:
            raise
        return SUP.replay(events)
