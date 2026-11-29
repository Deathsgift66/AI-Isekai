"""Ticket 2.5: chain verifies; a flipped byte in any event fails doctor; replay hash equals checkpoint hash."""
import copy
import json
import random

from runtime import chain as C, checkpoint as CP, project


def test_chain_builds_and_verifies(stream500):
    res, events, final = stream500
    scenes = {t: f"scene text for turn {t}" for t, _ in C.by_turn(events)}
    rows = C.build(events, scenes)
    assert rows[0]["prev"] == C.GENESIS and len(rows) == len(C.by_turn(events))
    assert all(a["hash"] == b["prev"] for a, b in zip(rows, rows[1:]))
    assert C.verify(rows, events, scenes)
    assert not C.verify(rows, events, {})  # scene text is part of the hash
    assert not C.verify(rows, events[:-1], scenes)


def test_extend_matches_build(stream500):
    res, events, final = stream500
    rows = []
    for turn, evs in C.by_turn(events):
        C.extend(rows, turn, evs)
    assert rows == C.build(events)


def test_doctor_clean(stream500):
    res, events, final = stream500
    rep = C.doctor(events, C.build(events))
    assert rep.ok, rep["problems"]
    assert rep["state_hash"] == C.state_hash(final) and rep["events"] == len(events)


def test_flipped_byte_in_any_event_fails_doctor(stream500):
    res, events, final = stream500
    rows = C.build(events)
    rng = random.Random(5)
    for e in rng.sample(events, 10) + [events[0], events[-1]]:
        mutated = copy.deepcopy(events)
        raw = bytearray(project.canonical_json(e).encode())
        # flip one bit in a byte inside the summary string so the event stays valid JSON
        pos = raw.index(b'"summary":"') + len(b'"summary":"')
        if raw[pos] == ord('"'):  # empty summary: flip a digit in the seq instead
            mutated[e["seq"]]["t_end"] += 1
        else:
            raw[pos] ^= 0x01
            mutated[e["seq"]] = json.loads(raw.decode("utf-8", "replace"))
        rep = C.doctor(mutated, rows)
        assert not rep.ok, e["id"]
        assert any("chain mismatch" in p for p in rep["problems"])


def test_doctor_catches_seq_gap_and_schema(stream500):
    res, events, final = stream500
    bad = copy.deepcopy(events)
    bad[10]["seq"] = 11
    rep = C.doctor(bad, C.build(events))
    assert any(p.startswith("seq_gap") for p in rep["problems"])
    bad = copy.deepcopy(events)
    del bad[3]["visibility"]
    rep = C.doctor(bad, C.build(events))
    assert any(p.startswith("schema EVT-000003") for p in rep["problems"])


def test_replay_hash_equals_checkpoint_hash(stream500, tmp_path):
    res, events, final = stream500
    cut = 300
    rows = C.build(events)
    state = project.replay(events[:cut])
    head_rows = [r for r in rows if r["turn"] <= events[cut - 1]["turn"]]
    header = CP.write(tmp_path / "cp.zst", state, head_rows)
    rep = C.doctor(events, rows, checkpoint=header)
    assert rep.ok, rep["problems"]
    header["state_hash"] = "0" * 64
    assert "checkpoint state_hash differs from replay" in C.doctor(events, rows, checkpoint=header)["problems"]
