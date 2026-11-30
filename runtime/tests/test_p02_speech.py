"""Phase 2 (Speech) acceptance tests: player acts, speech plans, knowledge limits, loops, line checks, canon."""
import copy
import re

import pytest

from runtime import llm, narration as N, project, prose as P, speech as SP, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


def game():
    g = turn.Game.create(":memory:", BRIEF, "p2", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    g.play("talk to the stallholder")
    return g


def stallholder(g):
    return next(e for e in g.state["entities"].values() if e.get("role") == "stallholder")


@pytest.mark.parametrize("text,act", [("Hello there.", "greet"), ("Goodbye.", "farewell"), ("What is your name?", "ask_name"),
                                      ("Where is the forge?", "ask_where"), ("How much is bread?", "ask_price"),
                                      ("Thanks.", "thanks"), ("Give me the key or else.", "threat"),
                                      ("Could you help me?", "request"), ("Is it raining?", "question"), ("Nice day.", "statement")])
def test_classify(text, act):
    assert SP.classify(text) == act


def test_introduction_teaches_the_name():
    g = game()
    npc = stallholder(g)
    assert npc["id"] not in g.met
    r = g.play('"Hello there."')
    assert npc["short"] in r.text and npc["id"] in g.met
    utt = g.store.utterances(npc["id"], g.pc)
    assert [u["speaker"] for u in utt][-2:] == [g.pc, npc["id"]]
    assert utt[-2]["text"] == "Hello there." and utt[-1].get("introduce")


def test_answers_only_from_knowledge():
    g = game()
    assert "2 copper" in g.play('"How much is bread?"').text
    r = g.play('"How much is a horseshoe?"')
    assert re.search(r"\b(?:don't|do not) sell\b", r.text)    # a stallholder does not sell horseshoes, and says so
    far = next(s for s in g.region["settlements"] if s["kind"] != "city")
    assert "hours away" in g.play(f'"Where is {far["name"]}?"').text


def test_loop_breaker_and_cooldown():
    g = game()
    far = next(s for s in g.region["settlements"] if s["kind"] != "city")
    acts = []
    for _ in range(4):
        g.play(f'"Where is {far["name"]}?"')
        acts.append(g.store.utterances(stallholder(g)["id"], g.pc)[-1]["act"])
    assert acts[:2] == ["answer", "answer"] and acts[2] in ("leave", "refuse") and acts[3] == acts[2]


def test_secret_needs_trust_then_becomes_a_belief():
    g = game()
    npc = stallholder(g)
    secret = next((c for c in g.claims if c.get("about") == npc["id"]), None)
    if secret is None:  # make the stallholder a secret-holder for this test
        major = next(c for c in g.claims)
        npc = g.state["entities"][major["about"]]
        g.state["entities"][g.pc]["loc"] = npc["loc"]
        secret = major
    words = [w for w in P.content_words(secret["statement"]) if len(w) >= 5][:3]
    w = g.world()
    plan = SP.plan(w, npc["id"], " ".join(words) + "?", " ".join(words) + "?", 9, [])
    assert plan.act in ("deflect", "refuse", "deny") and not plan.claims
    trusted = copy.deepcopy(g.state)
    # Round 6 HUM-04: the gate also needs a warm bond (affection >= 1), not trust alone
    trusted["relationships"][f"{npc['id']}|{g.pc}"] = {"affection": 1, "trust": 2, "respect": 0, "fear": 0, "resentment": 0,
                                                       "reasons": {}, "first_seq": 0, "last_seq": 0, "count": 1}
    for e in trusted["entities"].values():               # privacy: confidences are not shared in front of others
        if e.get("type") == "npc" and e["id"] != npc["id"] and e.get("loc") == trusted["entities"][npc["id"]]["loc"]:
            e["loc"] = "LOC-000001"
    from runtime import calendar as _cal, place as _PL         # R6 ENV-03: a packed room is not private; ask in a quiet hour
    while _PL.crowded(g.seed, g.region, trusted["entities"][g.pc]["loc"], trusted["clock"], _cal.weather(g.seed, _cal.day(trusted["clock"]))["state"]):
        trusted["clock"] += 60
    w2 = g.world(trusted)
    plan2 = SP.plan(w2, npc["id"], " ".join(words) + "?", " ".join(words) + "?", 9, [])
    assert plan2.act == "reveal" and plan2.claims == [secret["id"]]


def test_utterance_projector_rules():
    g = game()
    npc = stallholder(g)
    base = {"id": "EVT-999999", "seq": g.state["seq"] + 1, "turn": 99, "t_start": 0, "t_end": 0, "kind": "utterance",
            "participants": [], "changes": [], "visibility": "local", "rules_version": "0" * 12, "recorded_at": NOW(),
            "payload": {"speaker": npc["id"], "listener": g.pc, "act": "reveal", "text": "x", "claims": ["CLM-999999"]}}
    with pytest.raises(project.ProjectError, match="claim_not_held"):
        project.apply(g.state, base)
    dead = copy.deepcopy(g.state)
    dead["entities"][npc["id"]]["status"] = "dead"
    ok = copy.deepcopy(base)
    del ok["payload"]["claims"]
    with pytest.raises(project.ProjectError, match="dead_act"):
        project.apply(dead, ok)


def _seg(line, beat="b1", speaker="NPC-000002"):
    return P.Segment("speech", f'"{line}"', beat, speaker)


def test_line_checks():
    beats = [{"id": "b1", "speaker": "NPC-000002", "speech": {"act": "answer", "max_words": 8}}]
    hist = {"NPC-000002": ["Bread costs two copper today.", "Ren, the bread is fresh?", "Ren, is it warm?"]}
    kinds = lambda line, ps=None: {f.kind for f in SP.check_lines([_seg(line)], beats, hist, "Ren", ps, {"NPC-000002": 6})}  # noqa: E731
    assert "speech_too_long" in kinds("one two three four five six seven eight nine ten eleven twelve thirteen")
    assert "repeated_line" in kinds("Bread costs two copper today.")
    assert "name_address" in kinds("Ren, take it.")
    assert "closing_question_habit" in kinds("Want some?")
    assert "speech_echo" in kinds("The old mill road floods every spring", "Does the old mill road flood every spring")
    assert "voice_drift" in kinds("Well now, I would say that the bread here, being baked before dawn by my own two hands, is worth every coin")
    assert kinds("Two copper.") == set()


def test_repeat_question_may_repeat_answer():
    beats = [{"id": "b1", "speaker": "NPC-000002", "speech": {"act": "answer", "max_words": 20, "repeat": True}}]
    f = SP.check_lines([_seg("Bread costs two copper today.")], beats, {"NPC-000002": ["Bread costs two copper today."]}, "Ren", None, {})
    assert not f


def test_model_cannot_speak_for_absent_or_unplanned_people():
    g = game()
    npc = stallholder(g)
    bad = f'[speech b1 NPC-000099] "I am a ghost."\n[stop b1] The stallholder waits.\n{N.STOP}'
    g.provider = llm.ScriptedProvider(lambda r, it=iter([bad, bad, bad]): next(it, None) or N.scripted_narrator(r))
    r = g.play('"Hello?"')
    assert "ghost" not in r.text
    assert all(u["speaker"] in (g.pc, npc["id"]) for u in g.store.utterances(npc["id"], g.pc, 20))


def test_conversation_long_run_replays():
    g = game()
    lines = ['"Hello."', '"How much is bread?"', '"What is your name?"', '"Nice weather."', '"Where is the forge?"', '"Goodbye."',
             '"Can you help me?"', '"Thanks."']
    for i in range(60):
        g.play(lines[i % len(lines)], f"c{i}")
    assert g.store.verify()["ok"]
    assert project.records(project.replay(g.store.events())) == project.records(g.state)
    talk = g.state["talk"]
    assert all(len(v) <= project.TALK_KEEP for v in talk.values())
