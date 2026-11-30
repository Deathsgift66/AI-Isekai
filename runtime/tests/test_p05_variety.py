"""Phase 5 (Variety) acceptance tests: fingerprints, worn phrases, gestures, closings, openers, template rotation,
and that variety never touches facts."""
from runtime import llm, narration as N, prose as P, turn, variety as V
from runtime.tests.test_p01_narration import BRIEF, NOW


def seg(text, kind="narrate", beat="b1", speaker=None):
    return P.Segment(kind, text, beat, speaker)


def test_features():
    segs = [seg("The smith nods slowly. Sparks fly from the anvil like rain.", beat="b1"), seg("She waits.", "stop")]
    fp = V.features(segs, "The smith nods slowly.\n\nShe waits.", {"b1": "NPC-000004"})
    assert fp["openers"] == ["article", "pronoun"] and fp["closing"] == "waits"
    assert fp["gestures"] == {"NPC-000004": ["nods"]}
    assert "sparks fly from the" in fp["ngrams"]


def test_worn_phrases_become_hints_and_findings():
    recent = [{"fp": {"ngrams": ["rain ticks on slate"], "openers": [], "gestures": {}}}] * 3
    h = V.hints(recent, [])
    assert h.avoid_phrases == ["rain ticks on slate"]
    f = V.check([seg("Rain ticks on slate again.")], h)
    assert [x.kind for x in f] == ["worn_phrase"]


def test_gesture_cap_per_speaker():
    recent = [{"fp": {"gestures": {"NPC-000001": ["shrugs"]}}}] * 2
    h = V.hints(recent, ["NPC-000001", "NPC-000002"])
    assert h.avoid_gestures == {"NPC-000001": ["shrugs"]}
    assert V.check([seg("She shrugs.", beat="b1")], h, {"b1": "NPC-000001"})
    assert not V.check([seg("He shrugs.", beat="b1")], h, {"b1": "NPC-000002"})


def test_closing_and_opener_streaks():
    recent = [{"fp": {"closing": "waits", "openers": ["you", "you"]}}] * 3
    h = V.hints(recent, [])
    assert h.avoid_closing == "waits" and h.avoid_opener == "you"
    assert [x.kind for x in V.check([seg("The baker waits.")], h)] == ["same_closing"]


def test_pick_rotates_away_from_recent():
    opts = ["{place} is as you left it.", "Back at {place}.", "You are at {place} again."]
    first = V.pick(opts, "k", [])
    stem = first.split("{")[0].strip() or first
    second = V.pick(opts, "k", [stem + " The Inn"])
    assert second != first


def test_reflex_templates_vary_over_a_session():
    g = turn.Game.create(":memory:", BRIEF, "p5", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    texts = [g.play("check my inventory").text.split("\n\n")[-1] for _ in range(4)]
    assert len(set(texts)) >= 2


def test_fingerprints_stored_and_facts_kept():
    g = turn.Game.create(":memory:", BRIEF, "p5", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    for t in ["go to the market", "go to the inn", "go to the market", "go to the inn"]:
        g.play(t)
    scenes = g.store.recent_scenes(4)
    assert all("fp" in s["meta"] for s in scenes)
    for s in scenes:                                    # variety never removes the mandatory arrival beat
        assert any(x.get("beat") == "b1" for x in s["segments"]) and s["segments"][-1]["kind"] == "stop"
