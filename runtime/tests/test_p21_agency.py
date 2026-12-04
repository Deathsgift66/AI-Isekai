"""Phase 21 (Player Agency) acceptance tests: authority over PC events, risk confirmation, inner voice, flag, renarrate."""
import dataclasses

from runtime import agency as AGN, llm, narration as N, prose as P, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


def game():
    g = turn.Game.create(":memory:", BRIEF, "p21", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    return g


def _ev(kind, payload, i=1):
    return {"id": f"EVT-{i:06d}", "kind": kind, "payload": payload}


def test_authority_rejects_pc_events_the_player_did_not_will():
    pc = "PC-000001"
    assert AGN.authorised([_ev("utterance", {"speaker": pc, "text": "Hello."})], pc, "talk", "Hello.", set()) == []
    bad = [_ev("utterance", {"speaker": pc, "text": "I agree."}, 1),
           _ev("promise", {"holder": pc, "wording": "Fetch the ox"}, 2),
           _ev("move", {"entity": pc}, 3),
           _ev("transfer", {"from": pc}, 4),
           _ev("tell", {"speaker": pc}, 5)]
    v = AGN.authorised(bad, pc, "look", "Hello.", set())
    assert len(v) == 5 and all(x.startswith("EVT-") for x in v)
    # the rules may still produce what the player willed; a debt's repay promise only on an accepted offer (R7 AGN7-01: the
    # old talk carve-out let any remark take a loan in the PC's name)
    ok = [_ev("promise", {"holder": pc, "wording": "Repay 3 copper"}), _ev("move", {"entity": pc}), _ev("transfer", {"from": pc})]
    assert AGN.authorised(ok[:1], pc, "talk", None, set()) and AGN.authorised(ok[:1], pc, "talk", None, {"promise"}) == []
    assert AGN.authorised(ok[1:2], pc, "move", None, set()) == [] and AGN.authorised(ok[2:], pc, "buy", None, set()) == []


def test_risky_action_asks_first_and_yes_executes():
    g = game()
    g.play("/confirm on")   # owner direction 2026-12-01: questions are opt-in now; this tests the question itself
    g.play("talk to the stallholder")
    seq = g.state["seq"]
    r = g.play("I punch the stallholder")
    assert r.kind == "confirm" and g.state["seq"] == seq          # nothing happened in the player's name
    r2 = g.play("yes")
    assert r2.kind == "turn" and g.state["seq"] > seq
    assert g.store.get_meta("pending_confirm") is None


def test_anything_else_cancels_and_is_played_instead():
    g = game()
    g.play("/confirm on")   # owner direction 2026-12-01: questions are opt-in now; this tests the question itself
    assert g.play("I steal a loaf").kind == "confirm"
    r = g.play("look around")
    assert r.kind == "turn" and g.store.get_meta("pending_confirm") is None
    seq = g.state["seq"]
    assert g.play("yes").kind != "confirm" and not any(e["kind"] == "transfer" for e in g.store.events()[seq:])


def test_confirmation_can_be_switched_off():
    g = game()
    assert "will not" in g.play("/confirm off").text
    assert g.play("I punch the stallholder").kind != "confirm"
    assert AGN.is_confirmation("Yes, do it") and not AGN.is_confirmation("no")


def test_inner_voice_light_downgrades_emotion_findings():
    g = game()
    assert "off" in g.play("/voice").text
    assert "light" in g.play("/voice light").text and g.config["inner_voice"] == "light"
    seg = [P.Segment("narrate", "The bell rings and you feel uneasy.", "b1")]
    c = N.NarrationContract(**g.store.get_meta("last_contract")["contract"])
    sev = lambda iv: {x.severity for x in N._validate(dataclasses.replace(c, inner_voice=iv), seg)  # noqa: E731
                      if x.kind == "pc_emotion"}
    assert sev("off") == {"block"} and sev("light") == {"repair"}


def test_flag_and_renarrate_keep_history():
    g = game()
    head = g.store.verify()
    turn_no = g.store.last_turn()
    assert "Flagged" in g.play("/flag it made me agree to something").text
    assert g.store.get_meta("agency_reports")[-1]["turn"] == turn_no
    r = g.play("/renarrate")
    assert r.kind == "command" and r.text
    rows = g.store.db.execute("SELECT turn, rev FROM scene_revision").fetchall()
    assert rows == [(turn_no, 1)]
    assert g.store.verify() == head and g.store.last_turn() == turn_no   # canon and chain untouched
    g.play("look around")
    assert "Only the most recent" not in g.play("/renarrate").text
