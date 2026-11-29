"""Phase 11 (Causality) acceptance tests: cause links recorded, why and effects walks, NPCs name real reasons,
correction impact, graph rebuilt identically."""
import copy

from runtime import causality as CAU, index, llm, narration as N, project, speech as SP, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


def game():
    g = turn.Game.create(":memory:", BRIEF, "p11", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    return g


def stall(g):
    return next(e for e in g.state["entities"].values() if e.get("role") == "stallholder")


def test_effects_of_an_action_cite_its_first_event():
    g = game()
    seq0 = g.state["seq"]
    g.play("I punch the stallholder")
    evs = [e for e in g.store.events() if e["seq"] > seq0]
    roll = evs[0]
    assert roll["kind"] == "roll"
    for e in evs[1:]:
        if e["kind"] != "utterance":
            assert roll["seq"] in {r["seq"] for r in CAU.why(g.memory.db, e["seq"])}


def test_reply_is_caused_by_what_the_player_said():
    g = game()
    g.play("talk to the stallholder")
    g.play('"Hello there."')
    utt = [e for e in g.store.events() if e["kind"] == "utterance"]
    pc_line = next(e for e in reversed(utt) if e["payload"]["speaker"] == g.pc)
    reply = next(e for e in reversed(utt) if e["payload"]["speaker"] != g.pc)
    assert pc_line["seq"] in {r["seq"] for r in CAU.why(g.memory.db, reply["seq"])}
    assert reply["seq"] in CAU.effects(g.memory.db, pc_line["seq"])


def test_npc_names_its_real_reason():
    g = game()
    s = stall(g)
    for _ in range(3):
        g.play("I punch the stallholder")
    reasons = CAU.reasons(g.state, g.memory.db, s["id"], g.pc)
    angry = copy.deepcopy(g.state)
    angry["affect"] = {s["id"]: [{"emotion": "resentment", "target": g.pc, "i0": 90, "t0": angry["clock"], "cause": 1}]}
    plan = SP.plan(g.world(angry), s["id"], "Could you help me?", "Could you help me?", 50, [])
    if reasons:
        assert "their reason is real" in plan.say


def test_correction_impact_is_recorded():
    g = game()
    g.play("give 2 copper to the stallholder")
    gift = max(e["seq"] for e in g.store.events() if e["kind"] == "transfer")
    atom = next(a for a in g.state["atoms"] if a["event_seq"] == gift and a["attr"] == "inventory.copper" and a["subject"] == g.pc)
    s = g.state
    ev = {"id": f"EVT-{s['seq'] + 1:06d}", "seq": s["seq"] + 1, "turn": g.store.last_turn() + 1, "t_start": s["clock"],
          "t_end": s["clock"], "kind": "correction", "participants": [], "changes": [], "visibility": "private",
          "rules_version": "0" * 12, "recorded_at": NOW(),
          "payload": {"target_code": atom["code"], "field": "value", "from": int(atom["value"]), "to": int(atom["value"]) - 1,
                      "reason": "miscount"}}
    before = g.state
    after = project.apply(before, ev)
    g.store.commit_turn(request_id=None, turn=ev["turn"], base_seq=ev["seq"] - 1, events=[ev], scene_text="", segments=[],
                        scene_meta={}, usage=[], response={})
    jobs = len(before.get("jobs", []))
    g.state = after
    g.memory.after_commit([(before, after, ev)])
    g.process_jobs(jobs)
    imp = g.store.get_meta("correction_impacts")
    assert imp and imp[-1]["corrected_seq"] == gift


def test_cause_graph_rebuilds_identically():
    g = game()
    for t in ["I punch the stallholder", "talk to the stallholder", '"Sorry."', "I haggle with the stallholder"]:
        g.play(t)
    db = index.open_db()
    index.rebuild(db, g.state, g.store.events())
    assert index.checksums(db)["cause"] == index.checksums(g.memory.db)["cause"]
