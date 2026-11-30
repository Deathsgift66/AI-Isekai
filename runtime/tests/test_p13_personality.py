"""Phase 13 (Personality) acceptance tests: stable traits, distinct townsfolk, traits shape feeling, voice,
dialogue and difficulty, signature habits survive variety."""
import copy
import itertools

from runtime import llm, narration as N, personality as PER, referee as RF, speech as SP, turn, variety as V
from runtime.tests.test_p01_narration import BRIEF, NOW


def game():
    g = turn.Game.create(":memory:", BRIEF, "p13", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    return g


def npcs(g):
    return [e for e in g.state["entities"].values() if e.get("type") == "npc"]


def test_traits_stored_in_range_and_stable():
    g = game()
    for n in npcs(g):
        assert set(n["traits"]) == set(PER.NAMES) and all(PER.LO <= v <= PER.HI for v in n["traits"].values())
        assert n["signature"] in PER.PR["signature_gestures"]
    legacy = {"id": "NPC-000777", "role": "smith"}
    assert PER.traits(legacy, "s") == PER.traits(legacy, "s") == PER.derive("s", legacy)


def test_townsfolk_are_distinct():
    g = game()
    ts = [n["traits"] for n in npcs(g)]
    assert all(PER.distance(a, b) >= PER.PR["min_distance"] for a, b in itertools.combinations(ts, 2))


def test_temper_scales_anger():
    hot = {"id": "A", "traits": dict.fromkeys(PER.NAMES, 0) | {"temper": 2}}
    calm = {"id": "B", "traits": dict.fromkeys(PER.NAMES, 0) | {"temper": -2}}
    assert PER.appraisal_scale(hot, "anger") > 1 > PER.appraisal_scale(calm, "anger")


def test_voice_and_caps_follow_personality():
    g = game()
    s = next(e for e in g.world().present())
    talk = copy.deepcopy(g.state)
    talk["entities"][s["id"]]["traits"] = dict.fromkeys(PER.NAMES, 0) | {"sociability": 2}
    quiet = copy.deepcopy(g.state)
    quiet["entities"][s["id"]]["traits"] = dict.fromkeys(PER.NAMES, 0) | {"sociability": -2}
    a = SP.plan(g.world(talk), s["id"], "Nice day.", "Nice day.", 3, [])
    b = SP.plan(g.world(quiet), s["id"], "Nice day.", "Nice day.", 3, [])
    assert a.max_words > b.max_words and a.voice != b.voice and "register:" in a.voice  # round 5: structured voice profile replaces the adjective list
    assert SP.sentence_target(talk["entities"][s["id"]]) > SP.sentence_target(quiet["entities"][s["id"]])


def test_blunt_people_refuse_instead_of_deflecting():
    g = game()
    s = next(e for e in g.world().present())
    st = copy.deepcopy(g.state)
    st["entities"][s["id"]]["traits"] = dict.fromkeys(PER.NAMES, 0) | {"assertiveness": 2}
    st["entities"][s["id"]]["psychology"] = {"slant": "suspicious"}
    p = SP.plan(g.world(st), s["id"], "What is your name?", "What is your name?", 3, [])
    assert p.act in ("refuse", "introduce")


def test_referee_factors_from_traits():
    g = game()
    s = next(e for e in g.world().present())
    st = copy.deepcopy(g.state)
    st["entities"][s["id"]]["traits"] = dict.fromkeys(PER.NAMES, 0) | {"assertiveness": 2, "warmth": 2}
    f = RF.factors(g.world(st), st["entities"][s["id"]])
    assert f["stubborn_target"] == -1 and f["kindly_target"] == 1


def test_signature_habits_are_not_worn_phrases():
    sig = "rolls a coin across the knuckles"
    recent = [{"fp": {"ngrams": ["rolls a coin across", "coin across the knuckles"], "openers": [], "gestures": {}}}] * 4
    assert V.hints(recent, [], [sig]).avoid_phrases == []
    assert V.hints(recent, [], []).avoid_phrases
