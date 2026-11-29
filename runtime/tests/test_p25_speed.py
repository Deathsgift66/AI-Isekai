"""Phase 25 (Speed) acceptance tests: flat apply cost, shared history safety, timings, early echo, stats."""
import json
import time

from runtime import llm, narration as N, project, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


def game(seed="p25"):
    g = turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    return g


def test_apply_does_not_deep_copy_history():
    g = game()
    for i in range(30):
        g.play(["look around", "wait an hour", "talk to the stallholder"][i % 3])
    s = g.state
    ev = {"id": f"EVT-{s['seq'] + 1:06d}", "seq": s["seq"] + 1, "turn": 999, "t_start": s["clock"], "t_end": s["clock"] + 5,
          "kind": "time_pass", "participants": [], "changes": [], "visibility": "local", "rules_version": project.rules_version(),
          "recorded_at": NOW(), "payload": {"reason": "test"}, "summary": "t"}
    after = project.apply(s, ev)
    assert after["atoms"] is not s["atoms"] and after["atoms"][0] is s["atoms"][0]      # list copied, items shared
    assert len(after["events"]) == len(s["events"]) + 1 and after["events"][-2] is s["events"][-1]


def test_closing_an_atom_never_mutates_the_previous_state():
    g = game()
    before = g.state
    snapshot = project.canonical_json(before["atoms"])
    g.play("wait an hour")                          # moves the clock and entity attributes: atoms are closed
    g.play("go to the inn")
    assert project.canonical_json(before["atoms"]) == snapshot
    assert project.records(project.replay(g.store.events())) == project.records(g.state)


def test_apply_cost_stays_flat_as_history_grows():
    g = game()

    def cost():
        s = g.state
        ev = {"id": f"EVT-{s['seq'] + 1:06d}", "seq": s["seq"] + 1, "turn": 999, "t_start": s["clock"], "t_end": s["clock"] + 5,
              "kind": "time_pass", "participants": [], "changes": [], "visibility": "local", "rules_version": project.rules_version(),
              "recorded_at": NOW(), "payload": {"reason": "test"}, "summary": "t"}
        t = time.perf_counter()
        for _ in range(20):
            project.apply(s, ev)
        return (time.perf_counter() - t) / 20
    early = cost()
    for i in range(120):
        g.play(["look around", "wait an hour", "go to the inn", "go to the market"][i % 4])
    late = cost()
    assert late < early * 4 + 0.002                # history roughly quadrupled; apply must not grow with it


def test_timings_echo_and_stats():
    g = game()
    seen = []
    r = g.play("look around", on_echo=lambda a, s: seen.append(a))
    assert seen and seen[0] and r.text.startswith(seen[0])
    t = g.store.recent_scenes(1)[-1]["meta"]["timings"]
    assert {"resolve", "stage", "narrate", "model", "total", "engine"} <= set(t) and t["total"] >= t["engine"]
    assert "engine p50" in g.play("/stats").text


def test_a_failing_echo_never_breaks_the_turn():
    g = game()

    def boom(a, s):
        raise RuntimeError("client went away")
    assert g.play("look around", on_echo=boom).kind == "turn"
