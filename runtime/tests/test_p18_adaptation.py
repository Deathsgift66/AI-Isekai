"""Phase 18 (Adaptability) acceptance tests: experience counters, habits adopted with causes, habits changing
behavior, habits fading, bounded trait shifts, replay."""
import copy

from runtime import adaptation as ADA, llm, narration as N, project, psychology as PSY, referee as RF, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


def game():
    g = turn.Game.create(":memory:", BRIEF, "p18", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    return g


def stall(g):
    return next(e for e in g.state["entities"].values() if e.get("role") == "stallholder")


def test_violence_teaches_avoidance_with_a_cause():
    g = game()
    s = stall(g)
    for _ in range(4):
        g.play("I punch the stallholder")
        if g.state["entities"][s["id"]].get("habits", {}).get("avoids_pc"):
            break
    exp = g.state["experience"][s["id"]]
    assert exp["hurt_by_pc"]["n"] >= 1
    if exp["hurt_by_pc"]["n"] >= 2:
        assert ADA.has(g.state["entities"][s["id"]], "avoids_pc")
        adapt = [e for e in g.store.events() if e["kind"] == "adapt" and e["payload"].get("habit") == "avoids_pc"]
        assert adapt and adapt[0].get("causes")


def test_habits_change_behavior():
    g = game()
    s = stall(g)
    st = copy.deepcopy(g.state)
    st["entities"][s["id"]]["habits"] = {"guards_purse": {"since": 0}}
    assert RF.factors(g.world(st), st["entities"][s["id"]])["guarded_purse"] == -2
    st["entities"][s["id"]]["inventory"]["copper"] = 50
    base = PSY.decide(g.world(st), s["id"], "lend", None, 5).score
    st["entities"][s["id"]]["habits"] = {"wants_coin_first": {"since": 0}}
    assert PSY.decide(g.world(st), s["id"], "lend", None, 5).score < base


def test_habits_fade_without_reinforcement():
    st = {"experience": {"N": {"robbed": {"n": 1, "last_seq": 3, "last_t": 0}}},
          "entities": {"N": {"id": "N", "name": "N", "habits": {"guards_purse": {"since": 0}}}}}
    late = ADA.AD["habits"]["guards_purse"]["fade_days"] * 1440 + 1
    props = ADA.proposals(st, late)
    assert props and props[0]["payload"] == {"entity": "N", "habit": "guards_purse", "on": False}


def test_trait_shifts_are_one_step_and_cooled_down():
    st = {"experience": {"N": {"gifts_from_pc": {"n": 4, "last_seq": 9, "last_t": 0}}},
          "entities": {"N": {"id": "N", "name": "N", "traits": {"warmth": 0, "caution": 0}}}}
    p = [x for x in ADA.proposals(st, 100) if x["payload"].get("trait") == "warmth"]
    assert p and p[0]["changes"][0]["after"] == 1
    st["entities"]["N"]["traits"]["warmth"] = 1
    st["entities"]["N"]["trait_shifts"] = {"warmth": 100}
    st["entities"]["N"]["trait_basis"] = {"warmth": 4}
    assert not [x for x in ADA.proposals(st, 200) if x["payload"].get("trait") == "warmth"]


def test_projector_rejects_unknown_habits_and_big_trait_jumps():
    g = game()
    s = stall(g)
    base = {"id": f"EVT-{g.state['seq'] + 1:06d}", "seq": g.state["seq"] + 1, "turn": 99, "t_start": g.state["clock"],
            "t_end": g.state["clock"], "kind": "adapt", "participants": [], "visibility": "private", "rules_version": "0" * 12,
            "recorded_at": NOW()}
    bad = base | {"payload": {"entity": s["id"], "habit": "flies", "on": True},
                  "changes": [{"entity": s["id"], "path": "habits.flies", "op": "set", "before": None, "after": True}]}
    try:
        project.apply(g.state, bad)
        raise AssertionError("accepted unknown habit")
    except project.ProjectError as e:
        assert e.reason == "unknown_habit"
    w0 = s["traits"]["warmth"]
    jump = base | {"payload": {"entity": s["id"], "trait": "warmth", "on": True},
                   "changes": [{"entity": s["id"], "path": "traits.warmth", "op": "set", "before": w0, "after": w0 + 2 if w0 <= 0 else w0 - 2}]}
    try:
        project.apply(g.state, jump)
        raise AssertionError("accepted a two-step trait jump")
    except project.ProjectError as e:
        assert e.reason == "trait_step"


def test_adaptation_replays():
    g = game()
    for t in ["I punch the stallholder", "I punch the stallholder", "give 1 copper to the stallholder", "wait until morning"]:
        g.play(t)
    assert project.records(project.replay(g.store.events())) == project.records(g.state)
