"""Phase 8 (Recall) acceptance tests: perspective filtering, age-stratified retrieval of planted events, full-text
cues, absence (no invention), packets reaching narration, speech and the referee."""
import pytest

from runtime import llm, narration as N, recall as RCL, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


def game():
    g = turn.Game.create(":memory:", BRIEF, "p8", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    return g


def stall(g):
    return next(e for e in g.state["entities"].values() if e.get("role") == "stallholder")


def noise(g, n, tag):
    for i in range(n):
        g.play(["wait 20 minutes", "look around", "check my inventory"][i % 3], f"{tag}{i}")


@pytest.mark.parametrize("age", [10, 100, 400])
def test_planted_gift_is_recalled_at_age(age):
    g = game()
    s = stall(g)
    g.play("give 3 copper to the stallholder")
    gift = max(e["seq"] for e in g.store.events() if e["kind"] == "transfer")
    noise(g, age, "n")
    w = g.world()
    pc_view = RCL.packet(g.memory, w, g.pc, RCL.cues(w, "", [s["id"]]), 4)
    npc_view = RCL.packet(g.memory, w, s["id"], RCL.cues(w, "", [g.pc]), 3)
    assert gift in [e.seq for e in pc_view]
    assert gift in [e.seq for e in npc_view]                  # target-mode memory at salience 1 lasts weeks


def test_perspective_excludes_unperceived():
    g = game()
    s = stall(g)
    g.play("I pickpocket the stallholder")
    covert = [e["seq"] for e in g.store.events() if e["kind"] == "transfer" and e["visibility"] == "private"]
    w = g.world()
    npc_view = RCL.packet(g.memory, w, s["id"], RCL.cues(w, "copper", [g.pc]), 5)
    assert not set(covert) & {e.seq for e in npc_view}
    truth = RCL.packet(g.memory, w, None, RCL.cues(w, "copper", [s["id"]]), 5)
    assert not covert or set(covert) & {e.seq for e in truth}


def test_words_in_the_input_find_old_lines():
    g = game()
    g.play("talk to the stallholder")
    g.play('"My sister Aya loves honey cakes."')
    noise(g, 60, "w")
    w = g.world()
    hits = RCL.packet(g.memory, w, g.pc, RCL.cues(w, "what about honey cakes", []), 4)
    assert any("honey cakes" in e.text for e in hits)
    assert any(e.text.startswith("you said") for e in hits)


def test_absence_returns_nothing_and_npc_does_not_invent():
    g = game()
    w = g.world()
    assert RCL.packet(g.memory, w, g.pc, RCL.cues(w, "dragon zeppelin", []), 4) == []
    g.play("talk to the stallholder")
    r = g.play('"Do you remember me?"')
    act = g.store.utterances(stall(g)["id"], g.pc)[-1]["act"]
    assert act in ("answer", "dont_know")


def test_packets_reach_narration_and_speech():
    g = game()
    g.play("give 2 copper to the stallholder")
    seen = []
    orig = g.provider.script
    g.provider.script = lambda req: (seen.append(req.messages[-1]["content"]), orig(req))[1]
    g.play("talk to the stallholder")
    assert any('"remembers": [' in m for m in seen)
    narr = [m for m in seen if '"remembers": [' in m][-1]
    import re
    lines = re.findall(r'"(\((?:earlier today|yesterday|\d+ days ago)\)[^"]*)"', narr)   # round 5: no opaque e1 labels (ARC-17)
    assert lines and all(narr.count(f'"{x}"') == 1 for x in lines)    # the memory reaches the narrator, once (audit)


def test_npc_answers_memory_questions_from_its_own_memory():
    g = game()
    g.play("give 2 copper to the stallholder")
    g.play("talk to the stallholder")
    g.play('"Do you remember me?"')
    u = g.store.utterances(stall(g)["id"], g.pc)[-1]
    assert u["act"] == "answer"
