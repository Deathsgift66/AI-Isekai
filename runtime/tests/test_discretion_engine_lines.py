"""Phase 48: an engine-written cut line is narration, never something a person said.

The engine's own lead-in, fade, resume, acceptance, gesture, courting and action lines (rules/discretion.json `lines`)
are shown to the player and never recorded as an `utterance` or `tell`, nor stored as a speech segment, for an NPC or
the PC. Every path that produces a cut is walked: a kiss and a hand accepted, a kiss and a night declined, the intimacy
cut, the model-declined bridge (on a kiss, and on a turn resolved under a topic whose stop beat is a planned NPC line),
someone's courting beats and proposal, and the PC's yes to it.
"""
from __future__ import annotations

import re

import pytest

from runtime import discretion as DISC, llm, narration as N
from runtime.tests.test_discretion_arc import befriend, game, play

LN = DISC.LN


def engine_lines() -> list[str]:
    out = []
    for key in ("lead_in", "fade", "resume", "accept", "court", "pc_action"):
        for v in LN[key].values():
            out += v if isinstance(v, list) else [v]
    return out + LN["court_no"] + [LN["court_note"]] + LN["decline"]["gesture"]


RX = [re.compile(r"\s+".join(re.sub(r"\\\{\w+\\\}", r".+?", re.escape(w)) for w in t.split()), re.I) for t in engine_lines()]


def said_engine_lines(g, seq0: int = 0) -> list:
    """Committed utterances and tells, and stored speech segments, whose words are an engine line."""
    rows = [(e["seq"], e["kind"], e["payload"].get("speaker"), e["payload"].get("text")) for e in g.store.events(seq0 + 1)
            if e["kind"] in ("utterance", "tell") and any(rx.search(str(e["payload"].get("text") or "")) for rx in RX)]
    for sc in g.store.recent_scenes(500):
        rows += [(sc["turn"], s.get("kind"), s.get("speaker"), s.get("text")) for s in sc.get("segments") or []
                 if s.get("kind") in ("speech", "pcsay") and any(rx.search(s.get("text") or "") for rx in RX)]
    return rows


class Refuser(llm.ScriptedProvider):
    def complete(self, req):
        r = super().complete(req)
        if req.purpose in ("narration", "repair", "regenerate"):
            r.stop_reason = "refusal"
            r.text = "[narrate b1] I won't write this part of the"
        return r


def test_the_scan_knows_every_fade_lead_in_and_resume_line():
    for table in ("fade", "lead_in", "resume"):
        for v in LN[table].values():
            for line in v:
                sample = re.sub(r"\{\w+\}", "someone", line)
                assert any(rx.search(sample) for rx in RX), line
    assert any(rx.search("The scene fades there.") or rx.search(LN["fade"]["model_declined"][0]) for rx in RX)


def test_accepted_and_declined_closeness_records_no_engine_line_as_said():
    g = game()
    befriend(g)
    for line, mark in (("I kiss the chapel keeper.", "discretion:kiss"), ("I hold the chapel keeper's hand.", "discretion:close")):
        r, evs = play(g, line)
        assert any(e["kind"] == "time_pass" and e["payload"].get("reason") == mark for e in evs), r.text
    cold = game()
    play(cold, "I go to the Chapel of the Ninth Bell.")
    for line in ("I kiss the chapel keeper.", "I ask the chapel keeper to spend the night with me."):
        r, evs = play(cold, line)
        assert any(e["kind"] == "time_pass" and str(e["payload"].get("reason")).startswith("discretion:ask:") for e in evs), r.text
    assert said_engine_lines(g) == [] and said_engine_lines(cold) == []


def test_the_intimacy_cut_records_no_engine_line_as_said():
    g = game()
    befriend(g)
    play(g, "I wait until evening.")
    r, evs = play(g, "I ask the chapel keeper to spend the night with me.")
    assert any(f in r.text for f in LN["fade"]["intimacy"])
    assert said_engine_lines(g) == []


def test_the_bridge_on_a_declined_kiss_records_no_engine_line_as_said():
    g = game()
    befriend(g)
    g.provider = Refuser(N.scripted_narrator)
    r, evs = play(g, "I kiss the chapel keeper.")
    assert g.store.recent_scenes(1)[0]["meta"]["discretion"] == "model_declined"
    assert said_engine_lines(g) == []


@pytest.mark.parametrize("line", ["I ask the innkeeper about the road north", '"Good morning."', "talk to the innkeeper"])
def test_the_bridge_over_a_planned_npc_line_records_no_engine_line_as_said(monkeypatch, line):
    """A turn resolved under a topic (forced here; a wound or a death among its events does the same) whose stop beat is
    a planned NPC line, and whose narration the model declines: the fade and the resume take that beat's place on the
    screen. They are narration: nobody said them, and the planned line that was never shown is not recorded either."""
    g = game()
    play(g, "talk to the innkeeper")
    g.provider = Refuser(N.scripted_narrator)
    monkeypatch.setattr(DISC, "resolved_topic", lambda game, out, events: "graphic_injury")
    r, evs = play(g, line)
    meta = g.store.recent_scenes(1)[0]["meta"]
    assert r.kind == "turn" and meta["discretion"] == "model_declined", r.text
    assert any(f in r.text for f in LN["fade"]["model_declined"])
    assert said_engine_lines(g) == []
    spoken = [e for e in evs if e["kind"] == "utterance" and e["payload"].get("speaker") != g.pc]
    assert spoken == [], "no NPC line was shown, so none is recorded"
    assert not [s for s in g.store.recent_scenes(1)[0]["segments"] if s["kind"] == "speech" and s.get("speaker") != g.pc]


def test_courting_beats_the_proposal_and_a_yes_record_no_engine_line_as_said():
    g = game()
    befriend(g)
    for _ in range(14):
        play(g, "I wait until evening.")
        p = g.store.get_meta("discretion_proposal")
        if p and p.get("turn") == g.store.last_turn():
            break
        play(g, "I wait until morning.")
    else:
        pytest.fail("nobody proposed")
    r, evs = play(g, "Yes.")
    assert any(e["kind"] == "claim" and e["payload"].get("kind") == "intimacy" for e in evs)
    assert said_engine_lines(g) == []
    no = game()
    befriend(no)
    for _ in range(14):
        play(no, "I wait until evening.")
        p = no.store.get_meta("discretion_proposal")
        if p and p.get("turn") == no.store.last_turn():
            break
        play(no, "I wait until morning.")
    play(no, "No, thank you.")
    assert said_engine_lines(no) == []
