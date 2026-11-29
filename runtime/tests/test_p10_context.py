"""Phase 10 (Context Awareness) acceptance tests: scene context, conversation tracking, references, go back,
going to a person, compound actions, context in the narration contract."""
from runtime import context as CTX, intent as I, llm, narration as N, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


def game():
    return turn.Game.create(":memory:", BRIEF, "p10", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


def stall(g):
    return next(e for e in g.state["entities"].values() if e.get("role") == "stallholder")


def test_conversation_and_condition_in_context():
    g = game()
    g.play("go to the market")
    g.play("talk to the stallholder")
    g.play('"Hello."')
    ctx = g.scene_context(g.world())
    assert ctx.conversation and ctx.conversation["partner"] == stall(g)["id"] and ctx.conversation["exchanges"] >= 1
    assert ctx.pc_condition == "unhurt"
    assert any(p["doing"] == "talking with the PC" for p in ctx.present)


def test_pronouns_and_gender_nouns_resolve_from_focus():
    g = game()
    g.play("go to the market")
    g.play("talk to the stallholder")
    s = stall(g)
    sc = g.scope(g.world())
    obj = {"she": "her", "he": "him"}.get(s.get("pronoun"), "them")
    it = I.parse(f"give 1 copper to {obj}", sc)
    assert isinstance(it, I.Intent) and it.targets == [s["id"]]


def test_go_back():
    g = game()
    start = g.state["entities"][g.pc]["loc"]
    g.play("go to the market")
    g.play("go back")
    assert g.state["entities"][g.pc]["loc"] == start


def test_go_to_a_known_person():
    g = game()
    g.play("go to the market")
    g.play("talk to the stallholder")
    g.play('"Hello there."')
    s = stall(g)
    assert s["id"] in g.met
    g.play("go to the inn")
    g.play(f"go to {s['short']}")
    assert g.state["entities"][g.pc]["loc"] == g.state["entities"][s["id"]]["loc"]


def test_compound_simple_actions_run_in_one_scene():
    g = game()
    t0 = g.state["clock"]
    r = g.play("go to the market and then wait an hour")
    assert r.kind == "turn" and "Not yet done" not in r.text
    assert g.state["clock"] - t0 >= 60 + 10
    sc = g.store.recent_scenes(1)[0]
    assert sc["segments"][-1]["kind"] == "stop"


def test_compound_with_speech_or_attempt_is_not_done_for_the_player():
    g = game()
    r = g.play("go to the market and then I punch the stallholder")
    assert "Not yet done" in r.text
    assert not [e for e in g.store.events() if e["kind"] == "damage"]


def test_context_reaches_the_narrator():
    g = game()
    seen = []
    orig = g.provider.script
    g.provider.script = lambda req: (seen.append(req.messages[-1]["content"]), orig(req))[1]
    g.play("go to the market")
    assert not any('PC condition' in m or 'Your condition' in m for m in seen)   # round 5 (ARC-02): "unhurt" is not news
    import copy
    st = copy.deepcopy(g.state)
    st["entities"][g.pc]["hp"] = max(1, (st["entities"][g.pc].get("hp_max") or 10) // 2)
    g.state = st
    g.play("talk to the stallholder")
    assert any('"context": ["Your condition: hurt' in m for m in seen)


def test_resolve_reference_is_conservative():
    stack = [{"id": "N1", "pronoun": "she", "kind": "npc"}, {"id": "N2", "pronoun": "she", "kind": "npc"}]
    present = [{"id": "N1", "pronoun": "she"}, {"id": "N2", "pronoun": "she"}]
    assert CTX.resolve_reference("her", stack, ["N1", "N2"], present) == "N1"     # most recent wins
    assert CTX.resolve_reference("the woman", stack, ["N1", "N2"], present) is None  # two women: ask instead
