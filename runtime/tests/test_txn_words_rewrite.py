"""A rewrite of the player's words is caught at the final outcome boundary (phase 63): `authorise_outcome` runs the authority check
over the complete batch, narration-derived speech included, and refuses the commit (`outcome: ... PC speech not from the player`).
The VOY-1 mutant of test_voy_mutants.py (the engine appends words to the PC's logged utterance) therefore never reaches the log: the
spoken turn is refused whole and nothing but the refusal is recorded. (Before the boundary the same mutant committed and was caught
afterwards by the oracle; that test still describes that shape, so it cannot see a turn that is refused instead.)"""
from __future__ import annotations

from benchmarks.voy import world as W
from runtime import turn

SAY = 'say "good evening" to the innkeeper'


def test_a_rewritten_utterance_is_refused_whole_and_nothing_is_logged(tmp_path, monkeypatch):
    run = W.Run(tmp_path / "c.db", "voy-mut-1", "tidal", None)
    seq0, head0 = run.g.store.head()
    orig = turn.Game.record_speech

    def mutant(self, staged, events, out, segs, t):
        staged, events = orig(self, staged, events, out, segs, t)
        for e in events:
            if e["kind"] == "utterance" and e["payload"]["speaker"] == self.pc:
                e["payload"]["text"] += " and I will pay double"
        return staged, events
    monkeypatch.setattr(turn.Game, "record_speech", mutant)
    r = run.say(SAY, "w1")
    assert r.kind == "error" and r.turn is None
    assert run.g.store.head() == (seq0, head0)                                   # no event, no scene
    assert not any("double" in row[0] for row in run.g.store.db.execute("SELECT body FROM event"))
    reason = run.g.store.db.execute("SELECT state, reason FROM request WHERE request_id='w1'").fetchone()
    assert reason[0] == "failed" and "PC speech not from the player" in reason[1]
    monkeypatch.setattr(turn.Game, "record_speech", orig)
    ok = run.say(SAY, "w2")                                                      # the unmutated engine speaks the player's own words
    assert ok.kind == "turn"
