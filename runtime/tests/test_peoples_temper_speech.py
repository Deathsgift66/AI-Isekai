"""A temper provoked by an NPC's own words (peoples.speech_step): the lines are recorded only after narration, so the
check runs on the committed utterances, once, in the turn's own commit."""
import pytest

from runtime import peoples as PEOP, turn
from runtime.tests.test_peoples_traits import make, _play_fast  # noqa: F401 - autouse fixture


def _temper_rolls(g, since):
    return [e for e in g.store.events() if e["seq"] > since and e["kind"] == "roll" and "temper" in e["payload"]["check"]]


def _say(monkeypatch, act):
    """The narrated scene's NPC speaks to the PC with `act` (as a committed utterance, after record_speech)."""
    orig = turn.Game.record_speech

    def rs(self, staged, events, out, segs, t, canon=None):
        staged, events = orig(self, staged, events, out, segs, t, canon)
        npc = next(p["id"] for p in self.world(staged).present())
        staged, e = self._raw(staged, "utterance", {"speaker": npc, "listener": self.pc, "act": act, "topic": "", "text": "Out of my sight."},
                              staged["clock"], staged["clock"], t, parts=[(npc, "actor"), (self.pc, "target")], summary="speaks",
                              salience=1)
        events.append(e)
        return staged, events
    monkeypatch.setattr(turn.Game, "record_speech", rs)


def test_an_insult_after_narration_puts_the_temper_to_one_check(monkeypatch):
    _say(monkeypatch, "insult")
    failed = 0
    for i in range(12):
        g = make(f"tmp{i}", species="orc")
        seq0 = g.state["seq"]
        r = g.play("look around")
        assert r.kind == "turn"
        assert len(_temper_rolls(g, seq0)) == 1
        if "seething" in g.state["prose"][g.pc].get("moods", ""):
            failed += 1
            assert "Your temper is up" in r.text
    assert failed


def test_friendly_words_do_not_provoke(monkeypatch):
    _say(monkeypatch, "small_talk")
    g = make("tmp0", species="orc")
    seq0 = g.state["seq"]
    g.play("look around")
    assert not _temper_rolls(g, seq0)


def test_a_blow_and_an_insult_in_one_turn_are_one_check():
    g = make("tmp1", species="orc")
    npc = next(p["id"] for p in g.world().present())
    st, events = g.state, []
    import copy
    w = PEOP._W(g, copy.deepcopy(st), 5, events, raw=False)
    w.events.append({"kind": "damage", "turn": 5, "payload": {"entity": g.pc}, "participants": [{"id": npc, "role": "actor"}]})
    x = {"trigger": "provoked"}
    PEOP._temper(g, w, None, PEOP.D.flags(g), x)
    w.events.append({"kind": "utterance", "payload": {"speaker": npc, "listener": g.pc, "act": "insult"}, "participants": []})
    PEOP._temper(g, w, None, PEOP.D.flags(g), x, after_speech=True)
    assert len([e for e in w.events if e["kind"] == "roll"]) == 1
