"""Phase 4 (Pacing) acceptance tests: modes, word targets, rhythm, hook budget by preference, breathing room
after peaks, attention debt, due-time interruption of waits, /pace."""
from runtime import llm, narration as N, pacing as PACE, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


def game():
    return turn.Game.create(":memory:", BRIEF, "p4", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


def plan(**kw):
    base = dict(lane="express", verb="look", family=None, far=False, minutes=0, novelty={}, tension=0.0, player_words=8,
                recent=[], open_due=0, preference=None)
    return PACE.plan(**(base | kw))


def test_modes():
    assert plan(verb="wait", minutes=480).mode == "compress"
    assert plan(tension=0.8).mode == "linger"
    assert plan(novelty={"first_visit": 1}, verb="move").mode == "linger"
    assert plan().mode == "normal"


def test_compressed_time_is_short_and_linger_is_longer():
    assert plan(verb="wait", minutes=480).word_target <= PACE.PC_["compress_words"]
    assert plan(novelty={"new_facts": 1}).word_target > plan().word_target


def test_terse_players_get_terse_scenes():
    assert plan(player_words=3).word_target < plan(player_words=40).word_target


def test_long_streak_shrinks():
    long = [{"word_target": 50, "words": 90}] * 3
    assert plan(recent=long).word_target < plan().word_target


def test_hook_budget_by_preference():
    recent = [{"hooks": [{"key": "k", "motif": "m", "engaged": True}]}] + [{}] * 3
    assert plan(recent=recent, preference="eventful").hook_allowed
    assert not plan(recent=recent, preference="balanced").hook_allowed
    assert not plan(recent=recent + [{}] * 4, preference="quiet").hook_allowed
    assert plan(recent=recent + [{}] * 8, preference="quiet").hook_allowed


def test_no_hooks_while_tense_or_breathing_or_indebted():
    calm = [{}] * 10
    assert not plan(recent=calm, tension=0.8).hook_allowed
    peak = calm + [{"tension": 0.9}]
    p = plan(recent=peak)
    assert p.breathing and not p.hook_allowed
    assert not plan(recent=calm, open_due=3).hook_allowed


def test_scene_types_and_rhythm():
    assert PACE.scene_type("move", None, True) == "travel"
    assert PACE.scene_type("attempt", "fight", False) == "action"
    r = PACE.rhythm([{"scene_type": "social"}] * 3 + [{"scene_type": "action", "tension": 0.8}], 0)
    assert r.last_type == "action" and r.type_run == 1 and r.since_peak == 0


def test_wait_stops_when_a_promise_falls_due():
    g = game()
    g.play("go to the market")
    w = g.world()
    npc = w.present()[0]["id"]
    due = g.state["clock"] + 90
    ev = {"id": f"EVT-{g.state['seq'] + 1:06d}", "seq": g.state["seq"] + 1, "turn": g.store.last_turn() + 1, "t_start": g.state["clock"],
          "t_end": g.state["clock"], "kind": "promise", "participants": [], "changes": [], "visibility": "local",
          "rules_version": "0" * 12, "recorded_at": NOW(),
          "payload": {"id": "OI-000777", "holder": g.pc, "counterparty": npc, "wording": "I'll be back by noon.", "due_t": due}}
    from runtime import project
    g.state = project.apply(g.state, ev)
    g.store.commit_turn(request_id=None, turn=g.store.last_turn() + 1, base_seq=ev["seq"] - 1, events=[ev], scene_text="",
                        segments=[], scene_meta={}, usage=[], response={})
    r = g.play("wait until evening")
    assert g.state["clock"] == due
    assert "promised" in r.text


def test_pace_command_is_free_and_persists():
    g = game()
    seq = g.state["seq"]
    assert "quiet" in g.play("/pace quiet").text
    assert g.store.get_meta("pace") == "quiet" and g.state["seq"] == seq
    assert "Options" in g.play("/pace sideways").text


def test_scene_meta_carries_pacing():
    g = game()
    g.play("go to the market")
    m = g.store.recent_scenes(1)[0]["meta"]
    assert m["scene_type"] == "exploration" and m["pace"]["mode"] in ("normal", "linger", "compress")
