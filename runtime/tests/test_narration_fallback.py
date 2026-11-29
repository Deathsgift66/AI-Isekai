"""P1-4 (spec 7.4; docs/working/PROVENANCE_AUDIT_AND_PLAN_2026-11-20.md): when the narration ladder is exhausted on a rule
(every attempt broke a blocking rule past drop, repair and regeneration), the turn no longer fails. It commits as staged,
with a scene the engine writes from its own beats: the runner's action line, each beat's engine-written sentence held to
the same validators as model text (one that fails is dropped), the stop last. No model word is shown or stored. The scene
meta records `narration_fallback` with the blocking finding kinds, so fallback frequency can be measured (Gate H).
An outage, a refusal and empty answers keep W1-NA: nothing is committed (test_turn_atomicity.py).
Run: python3 -m pytest -q runtime/tests/test_narration_fallback.py"""
import copy
import json
import re

import pytest

from runtime import llm, narration as N, project, prose as P, security as SEC, turn
from runtime.tests.test_narration_audit_2026_11 import contract_of, game, play
from runtime.tests.test_turn_atomicity import Flaky

ROOM = "I ask the innkeeper for a room"
BAD = "The innkeeper counts seven copper into your open hand."           # a transfer no staged event carries
MARK = "Quillwhistle"                                                     # a word only the model ever writes


@pytest.fixture(autouse=True)
def _fast(monkeypatch):
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)


def always_bad(req):
    """A model that writes the whole stop as a forbidden claim on every attempt (narration, repair, regeneration), and
    marks every other line it writes, so any model word that reaches the player can be found."""
    t = N.scripted_narrator(req)
    if req.purpose not in ("narration", "repair", "regenerate"):
        return t
    out = []
    for line in t.split("\n"):
        m = re.match(r"(\[stop b\d+[^\]]*\])", line)
        if m:
            out.append(f"{m.group(1)} {BAD}")
        elif re.match(r"\[(?:narrate|texture|speech)", line):
            out.append(f"{line} {MARK} hums by the hearth.")
        else:
            out.append(line)
    return "\n".join(out)


def last_scene(g) -> tuple[str, list[dict], dict]:
    text, segs, meta = g.store.db.execute("SELECT text, segments, meta FROM scene ORDER BY rowid DESC LIMIT 1").fetchone()
    return text, json.loads(segs), json.loads(meta)


def staged_spy(g) -> dict:
    """The turn's staged events and state at the moment narration is recorded (before speech and details)."""
    seen, orig = {}, g.record_speech

    def spy(staged, events, *a, **k):
        seen["events"] = [project.canonical_json(e) for e in events]
        seen["state"] = project.records(staged)
        return orig(staged, events, *a, **k)
    g.record_speech = spy
    return seen


# ---- the ladder runs out on a forbidden claim: the turn commits the event-written scene ----
@pytest.mark.parametrize("line", [ROOM, "go to the market", "I search the room"])
def test_a_model_that_always_writes_a_forbidden_claim_commits_the_scene_written_from_events(line):
    g, control = game(llm.ScriptedProvider(always_bad)), game()
    seen = staged_spy(g)
    n0 = len(g.store.events())
    r = play(g, line)
    assert r.kind == "turn" and r.path == N.FALLBACK_PATH, r.text            # before P1-4: "could not write that scene"
    assert "seven copper" not in r.text and MARK not in r.text, r.text
    text, segs, meta = last_scene(g)
    assert "seven copper" not in text and MARK not in text
    assert meta["path"] == N.FALLBACK_PATH
    fb = meta["narration_fallback"]
    assert "claim_unsupported" in fb["blocking"] and fb["attempts"] >= 2, fb   # the diagnostic names what exhausted the ladder
    # canon: exactly the staged events, then only the planned utterances narration records (never a narrated detail)
    new = [project.canonical_json(e) for e in g.store.events()[n0:]]
    assert new[:len(seen["events"])] == seen["events"]
    assert all(json.loads(e)["kind"] == "utterance" for e in new[len(seen["events"]):]), new[len(seen["events"]):]
    if len(new) == len(seen["events"]):                                       # nothing said: the state is the staged state
        assert project.records(g.state) == seen["state"]
    # the same canon as a compliant narrator's turn, NPC words included: the planned line is the plan's own (VOY-5)
    play(control, line)
    assert [project.canonical_json(e) for e in g.store.events()[n0:]] == [project.canonical_json(e) for e in control.store.events()[n0:]]
    assert project.records(g.state) == project.records(control.state)
    assert g.store.verify()["ok"]


def test_a_fallback_scene_never_contains_model_text():
    g, fell = game(llm.ScriptedProvider(always_bad)), 0
    for line in (ROOM, 'I ask the innkeeper "How is business today?"', "go to the market"):
        r = play(g, line)
        assert r.kind == "turn", r.text
        text, segs, meta = last_scene(g)
        if meta["path"] != N.FALLBACK_PATH:
            continue
        fell += 1
        assert MARK not in r.text and MARK not in text and MARK not in json.dumps(meta.get("display", "")), r.text
        assert all(s.get("source", "model") != "model" for s in segs), segs
    assert fell >= 2


def test_the_fallback_is_written_from_the_beats_and_ignores_the_text_it_is_handed():
    c, _ = contract_of(ROOM)
    planted = [P.Segment("narrate", f"{MARK} sings a long verse.", c.stop, source="model"),
               P.Segment("stop", BAD, c.stop, source="template")]
    res = N.NarrationResult(planted, P.render(planted), [], "template", [], ["x"], failure="invalid")
    out = N.event_fallback(c, res)
    assert MARK not in out.text and "seven copper" not in out.text and out.failure is None and out.path == N.FALLBACK_PATH
    assert all(s.source != "model" for s in out.segments)
    assert [s.text for s in out.segments] == [s.text for s in N._fallback_segments(c)]      # every real beat sentence passes


# ---- the engine's own sentences are held to the gate too: one that fails is dropped, never shown ----
def test_an_engine_beat_sentence_that_fails_the_claim_gate_is_dropped():
    c, _ = contract_of(ROOM)
    res = N.NarrationResult([], "", [], "template", [], ["x"], failure="invalid")
    clean = N.event_fallback(c, res)
    assert N.fallback_meta(clean)["dropped"] == []
    plain = [b for b in c.beats if not b.get("speech")]
    assert plain, "fixture changed: the room scene needs a beat with no speech"
    bad = copy.deepcopy(c)
    b = next(x for x in bad.beats if not x.get("speech"))
    b["plain"] = f"{b['plain']} {BAD}"
    out = N.event_fallback(bad, res)
    assert "seven copper" not in out.text and b["plain"].replace(BAD, "").strip() in out.text, out.text
    assert "claim_unsupported" in N.fallback_meta(out)["dropped"]
    b["plain"] = BAD                                                        # a beat that is all claim is not shown at all
    out = N.event_fallback(bad, res)
    assert "seven copper" not in out.text and out.segments[-1].kind == "stop"
    sp = copy.deepcopy(c)                                                   # a planned line that fails is told by its plain sentence
    s = next(x for x in sp.beats if x.get("speech"))
    s["speech"] = {**s["speech"], "say": BAD}
    out = N.event_fallback(sp, res)
    assert all(x.source != "model" for x in out.segments)


# ---- outage behaviour is unchanged: only an exhausted ladder takes the fallback ----
@pytest.mark.parametrize("mode,want", [("invalid", "turn"), ("unavailable", turn.NARRATOR_DOWN_TEXT), ("transient", turn.NARRATOR_DOWN_TEXT),
                                       ("refusal", turn.NARRATION_FAILED_TEXT), ("empty", turn.NARRATION_FAILED_TEXT)])
def test_only_a_rule_exhausted_ladder_commits_the_fallback_and_an_outage_still_commits_nothing(mode, want):
    g = game(Flaky())
    play(g, "go to the market")
    t0 = g.store.last_turn()
    g.provider.mode = mode
    r = g.play('"Good morning."')
    if want == "turn":
        assert r.kind == "turn" and r.path == N.FALLBACK_PATH and g.store.last_turn() == t0 + 1, r.text
        assert last_scene(g)[2]["narration_fallback"]["blocking"]
    else:
        assert r.kind == "error" and r.text == want and g.store.last_turn() == t0


def test_an_open_breaker_still_refuses_and_never_takes_the_fallback():
    g = game(Flaky())
    play(g, "go to the market")
    g._breaker["open_until"] = float("inf")
    t0 = g.store.last_turn()
    r = g.play("I juggle")
    assert r.kind == "error" and r.text == turn.NARRATOR_DOWN_TEXT and g.store.last_turn() == t0


# ---- snapshot_problems is enforced: a contract that disagrees with its post-turn snapshot is never narrated by the model ----
def test_a_contract_that_disagrees_with_its_snapshot_takes_the_fallback_without_a_model_call(monkeypatch):
    from runtime import context as CTX
    def marking(req):                                     # a compliant model whose every line is marked
        t = N.scripted_narrator(req)
        return "\n".join(f"{x} {MARK} hums." if re.match(r"\[(?:narrate|stop)", x) else x for x in t.split("\n"))
    g = game(llm.ScriptedProvider(marking))
    play(g, "go to the market")
    assert MARK in last_scene(g)[0]                       # a consistent contract: the model's scene ships
    monkeypatch.setattr(CTX.SceneSnapshot, "validate", lambda self, **k: ["arrival list disagrees with the snapshot"])
    asked = len(g.provider.calls)
    t0 = g.store.last_turn()
    r = play(g, "I ask the stallholder about bread")
    assert r.kind == "turn" and r.path == N.FALLBACK_PATH and g.store.last_turn() == t0 + 1, r.text
    assert MARK not in r.text
    fb = last_scene(g)[2]["narration_fallback"]
    assert N.SNAPSHOT_FINDING in fb["blocking"] and fb["attempts"] == 0
    assert not [q for q in g.provider.calls[asked:] if q.purpose in ("narration", "repair", "regenerate")]
    monkeypatch.undo()
    assert play(g, "look around").kind == "turn"


def test_a_reflex_turn_and_the_offline_twin_ignore_the_snapshot_gate(monkeypatch):
    from runtime import context as CTX
    monkeypatch.setattr(CTX.SceneSnapshot, "validate", lambda self, **k: ["location card disagrees with the snapshot"])
    g = game()
    r = play(g, "look around")
    assert r.kind == "turn" and r.path == "template"
    twin = turn.Game.create(":memory:", __import__("runtime.tests.test_narration_audit_2026_11", fromlist=["BRIEF"]).BRIEF, "bq", None,
                            now_fn=lambda: "2026-11-04T00:00:00Z")
    r = twin.play("go to the market")
    assert r.kind == "turn" and r.path == "template"
