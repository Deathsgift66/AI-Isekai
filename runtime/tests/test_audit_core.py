"""Audit fixes in the projector, store and consistency pass."""
import pytest

from runtime import consistency as CON, llm, narration as N, project, seed as S, turn
from runtime.store import Conflict

BRIEF = S.load_brief(__import__("pathlib").Path(__file__).parent / "fixtures" / "brief_example.yaml")
NOW = lambda: "2026-11-04T00:00:00Z"  # noqa: E731


@pytest.fixture
def g():
    game = turn.Game.create(":memory:", BRIEF, "audit", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    game._triples = []
    return game


def npcs(st, n=3):
    return [k for k, e in st["entities"].items() if e.get("type") == "npc"][:n]


def raw(g, st, kind, payload, parts=(), changes=(), turn_no=99):
    t = st["clock"]
    return g._raw(st, kind, payload, t, t, turn_no, parts=parts, changes=changes)


def claim(g, st, cid, **kw):
    return raw(g, st, "claim", {"id": cid, "statement": "x", "truth": "true", "sensitivity": "local"} | kw)[0]


def test_handler_exception_is_rejection(g):
    st = g.state
    with pytest.raises(project.ProjectError):
        raw(g, st, "learn", {"entity": g.pc})                            # missing claim_id -> KeyError
    fac = next((k for k, e in st["entities"].items() if e.get("type") == "faction"), None)
    if fac:
        with pytest.raises(project.ProjectError):
            raw(g, st, "faction", {"faction": fac, "step": "law"}, parts=[(fac, "actor")])


def test_no_return_from_dead(g):
    st = g.state
    a = npcs(st)[0]
    st, _ = raw(g, st, "status_change", {"entity": a, "from": "alive", "to": "dead"}, changes=[(a, "status", "set", st["entities"][a].get("status"), "dead")])
    with pytest.raises(project.ProjectError):
        raw(g, st, "status_change", {"entity": a, "from": "dead", "to": "alive"}, changes=[(a, "status", "set", "dead", "alive")])


def test_learn_tell_need_real_entities_and_claims(g):
    st = claim(g, g.state, "CLM-880001")
    a, b = npcs(st, 2)
    with pytest.raises(project.ProjectError):
        raw(g, st, "learn", {"entity": "NPC-NOPE", "claim_id": "CLM-880001", "route": "saw"})
    with pytest.raises(project.ProjectError):
        raw(g, st, "learn", {"entity": a, "claim_id": "CLM-NOPE", "route": "saw"})
    st, _ = raw(g, st, "learn", {"entity": a, "claim_id": "CLM-880001", "route": "saw"}, parts=[(a, "actor")])
    with pytest.raises(project.ProjectError):
        raw(g, st, "tell", {"speaker": a, "listener": "NPC-NOPE", "claim_id": "CLM-880001", "stance_asserted": "true"})
    with pytest.raises(project.ProjectError):
        raw(g, st, "tell", {"speaker": a, "listener": b, "claim_id": "CLM-NOPE", "stance_asserted": "true"})


def test_life_birth_targets_must_be_npcs(g):
    st = g.state
    a = npcs(st)[0]
    ch = [("LOC-NOPE", "partner", "set", None, a)]
    with pytest.raises(project.ProjectError):
        raw(g, st, "life", {"entity": a, "step": "birth"}, changes=ch)
    pc = g.pc
    ch = [(pc, "partner", "set", st["entities"][pc].get("partner"), a)]
    with pytest.raises(project.ProjectError):
        raw(g, st, "life", {"entity": a, "step": "birth"}, parts=[(a, "actor")], changes=ch)
    ch = [(a, "children", "set", st["entities"][a].get("children"), ["NPC-GHOST"])]
    with pytest.raises(project.ProjectError):
        raw(g, st, "life", {"entity": a, "step": "birth"}, parts=[(a, "actor")], changes=ch)


def test_succession_single_heir(g):
    st = g.state
    a, b, c = npcs(st)
    ents = st["entities"]
    st, _ = raw(g, st, "status_change", {"entity": a, "from": "alive", "to": "dead"}, changes=[(a, "status", "set", ents[a].get("status"), "dead")])
    # give the dead person two children by direct state (the projector only checks shape here)
    st = project._copy(st)
    st["entities"][a]["children"] = [b, c]
    st["entities"][b]["heir_of"] = "NPC-SOMEONE"
    with pytest.raises(project.ProjectError):                            # b is already heir of someone else
        raw(g, st, "succession", {"dead": a, "heir": b, "basis": "child"}, parts=[(b, "actor")], changes=[(b, "heir_of", "set", "NPC-SOMEONE", a)])
    st["entities"][b].pop("heir_of")
    st["entities"][c]["heir_of"] = a
    with pytest.raises(project.ProjectError):                            # a already has an heir
        raw(g, st, "succession", {"dead": a, "heir": b, "basis": "child"}, parts=[(b, "actor")], changes=[(b, "heir_of", "set", None, a)])


def test_jailed_needs_until(g):
    st = g.state
    a = npcs(st)[0]
    pc = g.pc
    st = project._copy(st)
    st["entities"]["THR-CASE"] = {"id": "THR-CASE", "type": "thread", "kind": "case", "suspect": a, "stage": "open"}
    with pytest.raises(project.ProjectError):
        raw(g, st, "sentence", {"entity": a, "case": "THR-CASE", "step": "jailed", "town": "x"}, parts=[(pc, "actor")],
            changes=[("THR-CASE", "stage", "set", "open", "jailed")])


def test_change_scope_old_kinds(g):
    st = g.state
    pc = g.pc
    here = st["entities"][pc]["loc"]
    dest = next(k for k, e in st["entities"].items() if e.get("type") == "loc" and k != here)
    with pytest.raises(project.ProjectError):
        raw(g, st, "move", {"entity": pc, "from": here, "to": dest}, parts=[(pc, "actor")],
            changes=[(pc, "loc", "set", here, dest), (pc, "hp", "set", st["entities"][pc]["hp"], st["entities"][pc]["hp"] - 1)])
    with pytest.raises(project.ProjectError):
        raw(g, st, "time_pass", {"reason": "x"}, changes=[(pc, "loc", "set", here, dest)])
    raw(g, st, "move", {"entity": pc, "from": here, "to": dest}, parts=[(pc, "actor")], changes=[(pc, "loc", "set", here, dest)])


def test_derived_claim_superseded_by_original(g):
    st = claim(g, g.state, "CLM-770001")
    st = claim(g, st, "CLM-770002", derived_from="CLM-770001", truth="false")
    pc = g.pc
    st, _ = raw(g, st, "learn", {"entity": pc, "claim_id": "CLM-770002", "route": "heard"}, parts=[(pc, "actor")])
    st, _ = raw(g, st, "learn", {"entity": pc, "claim_id": "CLM-770001", "route": "saw"}, parts=[(pc, "actor")])
    open_ = {b["claim_id"] for b in st["beliefs"] if b["holder_id"] == pc and b["valid_to"] is None}
    assert "CLM-770001" in open_ and "CLM-770002" not in open_


def test_develop_cap_is_per_chapter(g):
    st = g.state
    a = npcs(st)[0]
    cap = project.MECH["develop_cap_per_chapter"]
    t = st["clock"]
    for i in range(cap):
        st, _ = g._raw(st, "develop", {"entity": a, "section": f"ability{i}", "text": "t"}, t, t, 1)
    with pytest.raises(project.ProjectError):
        g._raw(st, "develop", {"entity": a, "section": "ability_x", "text": "t"}, t, t, 2)
    g._raw(st, "develop", {"entity": a, "section": "ability_y", "text": "t"}, t, t, project.CHAPTER_TURNS + 1)


def test_consistency_only_touched(g):
    st = project._copy(g.state)
    a, b = npcs(st, 2)
    st["entities"][a]["partner"] = "NPC-GHOST"
    assert CON.check_state(st, []) == []                                 # untouched: not reported
    ev = {"id": "E", "seq": 1, "kind": "x", "participants": [{"id": a, "role": "actor"}], "changes": []}
    assert any("NPC-GHOST" in m for m in CON.check_state(st, [ev]))
    st["entities"][b]["hp"] = -5                                         # old violation on an untouched entity
    assert not any(b in m for m in CON.check_state(st, [ev]))


def test_store_commit_checks(g):
    st = g.store
    head = st.get_meta("head_seq", -1)
    bad = {"seq": head + 2, "id": "E1", "turn": 1}
    with pytest.raises(Conflict):
        st.commit_turn(request_id=None, turn=st.last_turn() + 1, base_seq=head, events=[bad], scene_text="x", segments=[], scene_meta={}, usage=[], response={})
    wrong_turn = {"seq": head + 1, "id": "E1", "turn": 77}
    with pytest.raises(Conflict):
        st.commit_turn(request_id=None, turn=st.last_turn() + 1, base_seq=head, events=[wrong_turn], scene_text="x", segments=[], scene_meta={}, usage=[], response={})
    with pytest.raises(Conflict):
        st.put_checkpoint(dict(g.state, seq=head + 5))


def test_recent_scenes_skip_corrections(g):
    g.play("look around", "r1")
    st = g.store
    head = st.get_meta("head_seq", -1)
    t = st.last_turn() + 1
    st.commit_turn(request_id=None, turn=t, base_seq=head, events=[], scene_text="", segments=[], scene_meta={"kind": "correction"}, usage=[], response={})
    turns = [s["turn"] for s in st.recent_scenes(5)]
    assert t not in turns and turns


def test_tx_commit_failure_rolls_back(g):
    st = g.store
    class Wrap:
        def __init__(self, db): self.db = db
        def execute(self, sql, *a):
            if sql == "COMMIT":
                raise RuntimeError("boom")
            return self.db.execute(sql, *a)
    real = st.db
    st.db = Wrap(real)
    with pytest.raises(RuntimeError):
        with st.tx() as db:
            db.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('zz', '1')")
    st.db = real
    assert not real.in_transaction


def test_verify_signed_head_without_key(g, monkeypatch):
    st = g.store
    st.set_meta("head_mac", "abc")
    monkeypatch.delenv(__import__("runtime.security", fromlist=["SR"]).SR["chain_key_env"], raising=False)
    assert any("cannot be verified" in p for p in st.verify()["problems"])
