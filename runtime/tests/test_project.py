import copy
import hashlib
import random
from pathlib import Path

import pytest

from runtime import project
from runtime.project import ProjectError, StaleWrite

FIX = Path(__file__).parent / "fixtures"
GOLDEN = Path(__file__).parent / "golden" / "seed_30.records.sha256"
EVENTS = project.load_jsonl(FIX / "seed_30.jsonl")


def state_at(n):
    return project.replay(EVENTS[:n])


def test_replay_byte_identical():
    a = project.records(project.replay(EVENTS))
    b = project.records(project.replay(copy.deepcopy(EVENTS)))
    assert a == b
    assert hashlib.sha256(a).hexdigest() == GOLDEN.read_text().strip()


def test_golden_replay_guard():
    """Replay semantics guard: the stored golden stream must project to the stored records hash. If this fails because
    you changed what replay derives on purpose, bump project.SEMANTICS (and gate the new behaviour on the event's
    `semantics` stamp so old events replay as played), then regenerate the fixtures and the golden hash."""
    got = hashlib.sha256(project.records(project.replay(EVENTS))).hexdigest()
    assert got == GOLDEN.read_text().strip(), (
        "Replay of runtime/tests/fixtures/seed_30.jsonl changed. Existing campaigns would be re-derived differently. "
        "If intentional: bump project.SEMANTICS, gate the change on ev.get('semantics', 0) >= the new value, and update "
        "runtime/tests/golden/seed_30.records.sha256 (python3 -m runtime.tests.fixtures.build_fixtures).")
    assert all("semantics" not in e for e in EVENTS)                   # the fixture is pre-split history


def test_golden_replay_guard_rich_stream():
    """The same guard over a richer stored stream (learn, tell, claim, relate, promise, damage, heal, correction): a
    change to any of those projector paths shows up here. If intentional, bump project.SEMANTICS (see above)."""
    events = project.load_jsonl(FIX / "stream_500.jsonl")
    got = hashlib.sha256(project.records(project.replay(events))).hexdigest()
    assert got == (Path(__file__).parent / "golden" / "stream_500.records.sha256").read_text().strip(), (
        "Replay of runtime/tests/fixtures/stream_500.jsonl changed. Existing campaigns would be re-derived differently. "
        "If intentional: bump project.SEMANTICS, gate the change on ev.get('semantics', 0) >= the new value, and update "
        "runtime/tests/golden/stream_500.records.sha256.")
    assert {"learn", "tell", "relate", "correction", "claim"} <= {e["kind"] for e in events}


def test_rules_version_hashes_only_what_replay_reads(monkeypatch):
    rv = project.rules_version()
    monkeypatch.setattr(project, "_RV", [])
    assert project.rules_version() == rv
    monkeypatch.setattr(project, "_RV", [])
    monkeypatch.setattr(project, "SEMANTICS", project.SEMANTICS + 1)
    assert project.rules_version() != rv                               # a SEMANTICS bump invalidates every checkpoint


def test_apply_is_pure():
    s = state_at(10)
    before = project.records(s)
    project.apply(s, EVENTS[10])
    assert project.records(s) == before


def test_all_kinds_covered():
    assert {e["kind"] for e in EVENTS} == set(project.HANDLERS) - project.POST_M1_KINDS


def test_before_mismatch_raises_stale_write():
    ev = copy.deepcopy(EVENTS[7])  # move PC inn -> forge
    ev["changes"][0]["before"] = "LOC-000002"
    with pytest.raises(StaleWrite):
        project.apply(state_at(7), ev)


def test_seq_gap_rejected():
    with pytest.raises(ProjectError, match="seq_gap"):
        project.apply(state_at(7), EVENTS[8])


def test_end_state():
    s = project.replay(EVENTS)
    pc, mara, tobin = (s["entities"][i] for i in ("PC-000001", "NPC-000001", "NPC-000002"))
    assert pc["loc"] == "LOC-000001" and pc["hp"] == 9 and pc["inventory"]["copper"] == 12
    assert mara["inventory"] == {"bread": 1, "copper": 8}
    assert tobin["hp"] == 7 and tobin["status"] == "departed"
    assert s["open_items"]["OI-000001"]["status"] == "fulfilled"
    assert s["schedule"]["SCH-000001"]["status"] == "cancelled"
    assert s["location_visit"]["LOC-000001"]["last_seq"] == 22
    assert s["entities"]["THR-000001"]["stage"] == "lead"
    assert s["clock"] == EVENTS[-1]["t_end"]
    assert [j["kind"] for j in s["jobs"]] == ["dependency_scan"]


def test_relationship_clamp_and_recovery_cap():
    s = project.replay(EVENTS)
    r = s["relationships"]["NPC-000001|PC-000001"]
    assert r["trust"] == 1
    assert r["respect"] == -1  # -2, then +3 capped to +1 by the recovery rule
    assert r["count"] == 3 and len(r["reasons"]["respect"]) == 2


def test_tell_creates_listener_belief_and_requires_holding():
    s = project.replay(EVENTS)
    b = [x for x in s["beliefs"] if x["holder_id"] == "PC-000001"]
    assert b and b[0]["source_kind"] == "told_by:NPC-000001"
    ev = copy.deepcopy(EVENTS[8])
    ev["payload"]["speaker"], ev["payload"]["listener"] = "NPC-000002", "PC-000001"
    with pytest.raises(ProjectError, match="claim_not_held"):
        project.apply(state_at(8), ev)


def test_transfer_conservation():
    ev = copy.deepcopy(EVENTS[10])
    ev["changes"][1]["after"] = 9
    with pytest.raises(ProjectError):
        project.apply(state_at(10), ev)


def test_negative_inventory_rejected():
    ev = copy.deepcopy(EVENTS[10])
    ev["payload"]["qty"] = 30
    ev["changes"][0]["after"] = -10
    ev["changes"][1]["after"] = 30
    with pytest.raises(ProjectError, match="invariant"):
        project.apply(state_at(10), ev)


def test_author_overwrite_needs_retcon():
    s = state_at(18)
    ev = copy.deepcopy(EVENTS[17])
    ev["seq"], ev["id"] = 18, "EVT-000018"
    with pytest.raises(ProjectError, match="overwrite_without_retcon"):
        project.apply(s, ev)
    ev["payload"]["retcon"] = True
    assert project.apply(s, ev)["prose"]["LOC-000002"]["description"] == ev["payload"]["text"]


def test_supersession_and_competitors():
    s = project.replay(EVENTS)
    loc_atoms = [a for a in s["atoms"] if a["subject"] == "PC-000001" and a["attr"] == "loc"]
    assert len(loc_atoms) == 3
    assert [a["valid_to"] is None for a in loc_atoms] == [False, False, True]
    assert loc_atoms[1]["supersedes"] == loc_atoms[0]["code"]
    pairs = {tuple(p) for p in s["competitors"]}
    assert (loc_atoms[1]["code"], loc_atoms[0]["code"]) in pairs and (loc_atoms[0]["code"], loc_atoms[1]["code"]) in pairs


def test_true_at_random_times():
    s = project.replay(EVENTS)
    moves = [(e["t_start"], e["payload"]["to"]) for e in EVENTS if e["kind"] == "move"]
    rnd = random.Random(3)
    for _ in range(50):
        t = rnd.randrange(EVENTS[0]["t_start"], s["clock"] + 100)
        expect = "LOC-000001"
        for ts, to in moves:
            if t >= ts:
                expect = to
        code = project.true_at(s, "PC-000001", "loc", t)
        atom = project.find_atom(s, code)
        assert atom is not None and atom["value"] == f'"{expect}"'


def test_correction_supersedes_and_updates_entity():
    s = project.replay(EVENTS)
    hp = [a for a in s["atoms"] if a["subject"] == "NPC-000002" and a["attr"] == "hp"]
    assert [a["kind"] for a in hp] == ["fact", "correction"]
    assert hp[0]["rec_to"] == 25 and hp[1]["supersedes"] == hp[0]["code"]
    assert project.true_at(s, "NPC-000002", "hp", EVENTS[0]["t_start"]) == hp[1]["code"]


def test_codes_are_valid_and_unique():
    from runtime import codes
    s = project.replay(EVENTS)
    cs = [a["code"] for a in s["atoms"]]
    assert len(cs) == len(set(cs)) == s["atom_counter"]
    assert all(codes.is_valid(c) for c in cs)


def test_rules_version_shape():
    rv = project.rules_version()
    assert len(rv) == 12 and int(rv, 16) >= 0


def test_correct_closed_historical_atom():
    s = project.replay(EVENTS)
    first_loc = [a for a in s["atoms"] if a["subject"] == "PC-000001" and a["attr"] == "loc"][0]
    ev = copy.deepcopy(EVENTS[25])
    ev.update(seq=30, id="EVT-000030")
    ev["payload"].update(target_code=first_loc["code"], **{"from": "LOC-000001", "to": "LOC-000002"})
    s2 = project.apply(s, ev)
    assert s2["entities"]["PC-000001"]["loc"] == "LOC-000001"  # current value untouched
    fixed = project.true_at(s2, "PC-000001", "loc", first_loc["valid_from"])
    assert project.find_atom(s2, fixed)["value"] == '"LOC-000002"'
    with pytest.raises(ProjectError, match="already_corrected"):
        ev2 = copy.deepcopy(ev); ev2.update(seq=31, id="EVT-000031")
        project.apply(s2, ev2)
