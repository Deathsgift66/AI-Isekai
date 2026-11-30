"""Phase 1 (Narration) acceptance tests: turn core, segment protocol, validators, repair ladder, commit."""
import itertools
import random

import pytest

from runtime import intent as I, llm, narration as N, project, prose as P, seed as S, turn
from runtime.store import Conflict, Store

BRIEF = S.load_brief(__import__("pathlib").Path(__file__).parent / "fixtures" / "brief_example.yaml")
NOW = lambda: "2026-11-04T00:00:00Z"  # noqa: E731


def game(provider=None, path=":memory:"):
    return turn.Game.create(path, BRIEF, "p1", provider or llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


def scripted(*outputs):
    """Provider returning canned outputs in order, then compliant narration."""
    it = iter(outputs)
    return llm.ScriptedProvider(lambda req: next(it, None) or N.scripted_narrator(req))


# ---------- provider layer ----------

def test_price_table():
    u = llm.Usage(input_tokens=3000, cache_read_tokens=8000, cache_write_tokens=0, output_tokens=900)
    assert llm.price("claude-haiku-5-5", u) == pytest.approx((3000 * 0.10 + 8000 * 0.01 + 900 * 0.50) / 1e6)
    assert llm.price("claude-sonnet-5-5", u) == pytest.approx((3000 * 2 + 8000 * 0.20 + 900 * 10) / 1e6)
    big = llm.Usage(input_tokens=120_000, output_tokens=100)
    assert llm.price("claude-haiku-5-5", big) == pytest.approx((120_000 * 0.50 + 100 * 2.50) / 1e6)


def test_scripted_provider_stop_cache_and_truncation():
    p = llm.ScriptedProvider(lambda r: "hello <|end_scene|> ignored")
    req = llm.ModelRequest("t", "scripted", [llm.Block("x" * 4000, cache="1h")], [{"role": "user", "content": "q"}], 50, ["<|end_scene|>"])
    a, b = p.complete(req), p.complete(req)
    assert a.text == "hello " and a.stop_reason == "stop_sequence"
    assert a.usage.cache_write_tokens > 0 and b.usage.cache_read_tokens == a.usage.cache_write_tokens
    long = llm.ScriptedProvider(lambda r: "word " * 500).complete(req)
    assert long.stop_reason == "max_tokens"


# ---------- store ----------

def test_store_commit_cas_and_duplicates():
    g = game()
    st = g.store
    assert st.verify()["ok"] and st.last_turn() == 0
    r1 = g.play("look around", "req-1")
    calls = len(g.provider.calls)
    again = g.play("look around", "req-1")
    assert again.replayed and again.text == r1.text and len(g.provider.calls) == calls
    assert g.play("wait", "req-1").kind == "error"            # same id, different payload
    with pytest.raises(Conflict):
        st.commit_turn(request_id=None, turn=99, base_seq=0, events=[], scene_text="x", segments=[], scene_meta={}, usage=[], response={})


def test_two_writers_one_wins(tmp_path):
    path = tmp_path / "c.db"
    a = game(path=path)
    moved = []

    def narrator(req):                                          # a commits while b's turn is being narrated
        if not moved:
            moved.append(a.play("wait an hour").kind)
        return N.scripted_narrator(req)
    b = turn.Game.open(path, llm.ScriptedProvider(narrator), NOW)
    r = b.play("talk to the innkeeper")
    assert moved == ["turn"] and r.kind == "error" and b.store.request_state(next(iter(
        x for (x,) in b.store.db.execute("SELECT request_id FROM request WHERE state='failed'")))) == "failed"
    assert a.store.verify()["ok"]
    assert b.play("wait two hours").kind == "turn"              # b reloaded: its next turn builds on the real head


def test_reopen_replays_identically(tmp_path):
    path = tmp_path / "c.db"
    g = game(path=path)
    for t in ["go to the market", "talk to the stallholder", "give 2 copper to the stallholder", "wait until evening"]:
        g.play(t)
    h = g.open(path, llm.ScriptedProvider(N.scripted_narrator), NOW)
    assert project.records(h.state) == project.records(g.state) and h.met == g.met


# ---------- intent ----------

def test_intent_parsing():
    g = game()
    sc = g.scope(g.world())
    assert I.parse("wait until morning", sc).until_part == "morning"
    assert I.parse("I wait 2 hours", sc).minutes == 120
    assert I.parse("check my inventory", sc).verb == "inventory"
    m = I.parse("go to the market", sc)
    assert m.verb == "move" and m.targets
    t = I.parse('I say "Good evening." to the innkeeper', sc)
    assert t.verb == "talk" and t.speech == "Good evening."
    assert I.parse("I juggle three apples", sc).verb == "attempt"


def test_second_person_echo():
    from runtime.mechanics import second_person
    assert second_person("I ask her about my sister") == "You ask her about your sister."
    assert second_person('I say "hi" and wave') == "You say and wave."


# ---------- validators ----------

@pytest.mark.parametrize("text,kind", [
    ("You nod and decide to stay.", "pc_will"),
    ("You feel relieved.", "pc_emotion"),
    ("You pick up the knife.", "pc_action_unrequested"),
    ('"Fine," you say.', "pc_speech"),
    ("You find yourself smiling.", "pc_will"),
])
def test_agency_screen_flags(text, kind):
    kinds = {f.kind for f in P.check_agency([P.Segment("narrate", text)], [], set())}
    assert kind in kinds


@pytest.mark.parametrize("text", ["She waits for you to answer.", "You feel the cold.", "It hands the cup to you.",
                                  "The road lies before you in the rain.", "You hear the bell.", "You stumble on the step."])
def test_agency_screen_allows(text):
    assert P.check_agency([P.Segment("narrate", text)], [], set()) == []


def test_intent_family_allows_the_players_own_action():
    assert P.check_agency([P.Segment("narrate", "You cross the square.")], [], N.intent_words("move")) == []


def test_structure_checks():
    beats = [{"id": "b1", "fact": "x", "speaker": "NPC-000001"}, {"id": "b2", "fact": "y"}]
    ok = [P.Segment("narrate", "a", "b1"), P.Segment("speech", '"hi"', "b1", "NPC-000001"), P.Segment("stop", "b", "b2")]
    assert P.check_structure(ok, beats, "b2", {"NPC-000001"}) == []
    kinds = lambda segs: {f.kind for f in P.check_structure(segs, beats, "b2", {"NPC-000001"})}  # noqa: E731
    assert "stop_not_last" in kinds(ok[:2] + [P.Segment("narrate", "c", "b2")])
    assert "beat_missing" in kinds([P.Segment("stop", "b", "b2")])
    assert "speaker_not_present" in kinds([P.Segment("speech", '"x"', "b1", "NPC-000009"), P.Segment("stop", "b", "b2")])
    assert "speech_in_silent_beat" in kinds([P.Segment("narrate", "a", "b1"), P.Segment("speech", '"x"', "b2", "NPC-000001"), P.Segment("stop", "b", "b2")])
    assert "beat_order" in kinds([P.Segment("narrate", "a", "b2"), P.Segment("narrate", "a", "b1"), P.Segment("stop", "b", "b2")])


def test_leaks_echo_style_naming():
    segs = [P.Segment("narrate", "NPC-000003 waits. Elara Venn smiles. Elara Venn turns."), P.Segment("narrate", "As an AI I cannot.")]
    f = P.check_leaks(segs) + P.fix_naming(segs, [{"full": "Elara Venn", "short": "Elara"}])
    assert {"meta_leak", "id_stripped", "full_name_shortened"} <= {x.kind for x in f}
    assert "NPC-" not in segs[0].text and segs[0].text.count("Elara Venn") == 1
    echo = P.check_echo([P.Segment("narrate", "You ask the old smith about the broken guild seal she lost")],
                        "I ask the old smith about the broken guild seal she lost last week")
    assert echo and echo[0].kind == "echo"
    style = P.check_style([P.Segment("narrate", "The air thick with smoke? It was a testament to grit.")], 10)
    assert {"stock_phrase", "rhetorical_question"} <= {x.kind for x in style}


# ---------- repair ladder ----------

BAD_AGENCY = "[narrate b1] You nod and agree to everything.\n[stop b1] The innkeeper waits.\n<|end_scene|>"
GARBAGE = "Once upon a time the player character decided many things.\n<|end_scene|>"


def test_span_repair_path():
    fixed = "[stop b1] The innkeeper waits behind the bar.\n<|end_scene|>"
    g = game(scripted("[stop b1] You nod and agree to everything.\n<|end_scene|>", fixed))
    g.play("go to the market")  # anything not reflex
    sc = g.store.recent_scenes(1)[0]
    assert sc["meta"]["path"] in ("span_repaired", "regenerated", "model", "shipped_with_style_findings")   # round 5: no regen for repairs (ARC-09)
    assert not [f for f in P.check_agency([P.Segment.from_dict(s) for s in sc["segments"]], [], N.intent_words("move"))
                if f.severity == "block"]


def test_regenerate_then_template_fallback_never_ships_violations():
    g = game(llm.ScriptedProvider(lambda r: BAD_AGENCY))
    turn_no = g.store.last_turn()
    r = g.play("go to the market")
    # W1-NF (deterministic repair before failing): the violating sentence is dropped by code and the rest of the scene, which
    # shows the beat and its stop, commits once; the violation never ships and no regeneration is spent
    assert r.kind == "turn" and g.store.last_turn() == turn_no + 1 and r.path == "sentence_dropped"
    assert "agree" not in r.text and "The innkeeper waits." in r.text and g.store.verify()["ok"]
    assert len(g.provider.calls) == 2                          # first try, span repair (no regeneration)


def test_a_scene_with_nothing_valid_left_commits_the_scene_written_from_its_events():
    """When dropping the violation leaves no stop beat, the ladder regenerates; when that breaks the rules too the ladder is
    exhausted. W1-NA failed the turn here; P1-4 (owner-approved plan) commits it as staged with the engine's own scene
    (test_narration_fallback.py), and the violation still never ships."""
    g = game(llm.ScriptedProvider(lambda r: "[stop b1] You nod and agree to everything.\n<|end_scene|>"))
    turn_no = g.store.last_turn()
    r = g.play("go to the market")
    assert r.kind == "turn" and r.path == N.FALLBACK_PATH and g.store.last_turn() == turn_no + 1 and "agree" not in r.text
    assert g.store.verify()["ok"]
    assert len(g.provider.calls) == 3                          # first try, span repair, regeneration


def test_provider_outage_degrades_to_template():
    g = game(llm.FailingProvider())
    turn_no, head = g.store.last_turn(), g.store.head()
    r = g.play("go to the market")
    # W1-NA (owner ruling: a model error commits nothing): an outage no longer commits a template turn; it changes nothing
    assert r.kind == "error" and "nothing happened" in r.text and g.store.verify()["ok"]
    assert g.store.last_turn() == turn_no and g.store.head() == head


def test_cut_off_output_is_repaired():
    g = game(scripted("[narrate b1] The market is busy and loud and full of carts and people and noise " * 40))
    r = g.play("go to the market")
    assert r.kind == "turn" and r.path != "model"


def test_runner_renders_pc_words_verbatim():
    g = game()
    g.play("go to the market")
    r = g.play('I say "Two loaves, please." to the stallholder')
    assert '"Two loaves, please."' in r.text


def test_reflex_lane_makes_no_model_call():
    g = game()
    before = len(g.provider.calls)
    g.play("check my inventory")
    g.play("look around")
    assert len(g.provider.calls) == before


# ---------- long run ----------

def test_long_run_replay_and_chain():
    g = game()
    rng = random.Random(7)
    inputs = ["look around", "go to the market", "go to the inn", "talk to the innkeeper", '"Any rooms?"', "wait an hour",
              "check my inventory", "give 1 copper to the innkeeper", "go to the forge", "I juggle", "wait until morning"]
    kinds = []
    for i in range(200):
        kinds.append(g.play(rng.choice(inputs), f"r{i}").kind)
    assert kinds.count("turn") > 150
    v = g.store.verify()
    assert v["ok"], v["problems"]
    assert project.records(project.replay(g.store.events())) == project.records(g.state)
    for sc in g.store.recent_scenes(50):
        segs = [P.Segment.from_dict(s) for s in sc["segments"]]
        if segs:
            assert segs[-1].kind == "stop"
            assert not [f for f in P.check_agency(segs, [], N.intent_words(sc["meta"]["verb"])) if f.severity == "block"]
