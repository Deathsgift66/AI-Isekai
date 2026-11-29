"""Phase 27 (Scalability) acceptance tests: checkpoints bound open time and stay correct; settlements are peopled."""
import json

from runtime import llm, narration as N, project, scale as SCALE, turn
from runtime.tests.test_p01_narration import BRIEF, NOW

LINES = ["go to the market", "talk to the stallholder", '"How much is bread?"', "look around", "wait an hour", "go to the inn"]


def play(g, n):
    for i in range(n):
        g.play(LINES[i % len(LINES)])


def test_checkpoints_are_written_and_reopen_matches_full_replay(tmp_path, monkeypatch):
    monkeypatch.setitem(SCALE.SC, "checkpoint_every_events", 40)
    path = str(tmp_path / "c.db")
    g = turn.Game.create(path, BRIEF, "p27", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    play(g, 60)
    assert g.store.checkpoint_seq() > 0
    assert g.store.db.execute("SELECT count(*) FROM checkpoint").fetchone()[0] <= SCALE.SC["checkpoints_kept"]
    g2 = turn.Game.open(path, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    assert project.records(g2.state) == project.records(project.replay(g.store.events())) == project.records(g.state)
    assert g2.play("look around").kind == "turn"


def test_a_corrupt_or_stale_checkpoint_falls_back_to_full_replay(tmp_path, monkeypatch):
    monkeypatch.setitem(SCALE.SC, "checkpoint_every_events", 30)
    path = str(tmp_path / "c.db")
    g = turn.Game.create(path, BRIEF, "p27b", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    play(g, 40)
    full = project.records(project.replay(g.store.events()))
    with g.store.tx() as db:
        seq, header = db.execute("SELECT seq, header FROM checkpoint ORDER BY seq DESC LIMIT 1").fetchone()
        db.execute("UPDATE checkpoint SET body=? WHERE seq=?", (b"garbage", seq))
    assert project.records(g.store.state_at()) == full
    with g.store.tx() as db:
        h = json.loads(header)
        h["rules_version"] = "000000000000"
        db.execute("UPDATE checkpoint SET header=? WHERE seq=?", (json.dumps(h), seq))
    assert project.records(g.store.state_at()) == full


def test_state_at_a_past_seq():
    g = turn.Game.create(":memory:", BRIEF, "p27c", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    play(g, 12)
    mid = g.state["seq"] // 2
    assert project.records(g.store.state_at(mid)) == project.records(project.replay(g.store.events()[: mid + 1]))


def test_first_visit_peoples_a_settlement_deterministically():
    g = turn.Game.create(":memory:", BRIEF, "p27d", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    far = next(s for s in g.region["settlements"] if s["kind"] != "city")
    assert not SCALE.peopled(g.state, far)
    g.play(f"go to {far['name']}")
    assert SCALE.peopled(g.state, far)
    ids = {e["id"] for e in g.state["entities"].values() if e.get("type") == "npc"}
    g.play("look around")
    g.play(f"go to {far['name']}")
    assert {e["id"] for e in g.state["entities"].values() if e.get("type") == "npc"} == ids     # only once
    roles = {e["role"] for e in g.state["entities"].values() if e.get("home_loc") in {s["id"] for s in far["sites"]}}
    assert len(roles) >= len(far["sites"]) - 1
    assert project.records(project.replay(g.store.events())) == project.records(g.state)
    g2 = turn.Game.create(":memory:", BRIEF, "p27d", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    assert [p["name"] for p in SCALE.populate(g2.state, far, g2.seed)] == \
        [g.state["entities"][i]["name"] for i in sorted(ids - {e["id"] for e in g2.state["entities"].values()})]
