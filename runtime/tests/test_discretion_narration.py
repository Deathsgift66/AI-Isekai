"""Phase 48 discretion: what the narrator is told and what it may not write.

* A scene under a discretion topic carries it in the contract: the model view says what may not be described, and any
  model sentence that uses the topic's depiction stems is dropped (word boundaries, the presentation suffix whitelist),
  while the engine's own outcome sentence stays.
* A sensitive turn whose narration the model refuses is not lost: its resolved events commit, and the player reads a
  deliberate cut (the engine's action sentence, a fade, a resume), marked `discretion: model_declined`, with no partial
  model text. An ordinary turn the model refuses still commits nothing (W1-NA, pinned in test_turn_atomicity).
"""
from __future__ import annotations

from dataclasses import replace

from runtime import discretion as DISC, llm, narration as N, project, prose as P
from runtime.tests.test_discretion_arc import assert_clean, befriend, game, play

GORE = ("Blood spurts across the boards. Bone shows white through the gash. "
        "The room goes very quiet.")


def _contract(g, topic):
    last = g.store.get_meta("last_contract")["contract"]
    c = N.NarrationContract(**last)
    return replace(c, lane="express", discretion=topic, word_target=120)


def _gory(req):
    c = N.contract_from_request(req)
    b = c["beats"][-1]["id"]
    return f"[narrate {b}] {GORE}\n[stop {b}] The guard is down and does not get up.\n{N.STOP}"


def test_the_model_is_told_what_it_may_not_describe():
    g = game()
    play(g, "look around")
    c = _contract(g, "graphic_injury")
    assert c.model_view()["discretion"] == DISC.DR["notes"]["graphic_injury"]
    assert "discretion" not in _contract(g, "").model_view()        # ordinary scenes are unchanged
    req = N.build_request(c)
    assert DISC.DR["notes"]["graphic_injury"] in req.messages[-1]["content"]


def test_graphic_injury_gore_is_dropped_and_the_outcome_remains():
    g = game()
    play(g, "look around")
    c = _contract(g, "graphic_injury")
    r = N.narrate(c, llm.ScriptedProvider(_gory))
    assert "blood" not in r.text.lower() and "gash" not in r.text and "bone" not in r.text.lower(), r.text
    assert "The room goes very quiet." in r.text and "The guard is down" in r.text
    assert any(f.kind == "discretion_dropped" for f in r.findings)
    plain = N.narrate(_contract(g, ""), llm.ScriptedProvider(_gory))
    assert "Blood spurts" in plain.text                             # without the topic nothing is screened


def test_word_boundaries_hold_with_the_suffix_whitelist():
    assert DISC.depicts("Blood on the floor.", "graphic_injury") and DISC.depicts("He is bleeding.", "graphic_injury")
    assert not DISC.depicts("A bloodhound bays.", "graphic_injury")             # a stem stands for its inflections only
    assert not DISC.depicts("The sexton rings the bell.", "intimacy")
    assert not DISC.depicts("Gutters overflow in the rain.", "graphic_injury")
    assert DISC.depicts("They undressed.", "intimacy") and DISC.depicts("Undressing, slowly.", "courtship")
    assert not DISC.depicts("He strides to the window.", "courtship")


def test_a_wound_or_a_death_makes_the_scene_a_graphic_injury_cut_when_veiled():
    g = game()
    out = type("Out", (), {})()
    wound = [{"kind": "condition", "payload": {"entity": "NPC-000001", "cid": "c1", "status": "active", "kind": "grave wound",
                                               "site": "arm", "why": "damage"}}]
    death = [{"kind": "status_change", "payload": {"entity": "NPC-000001", "from": "alive", "to": "dead"}}]
    bruise = [{"kind": "condition", "payload": {"entity": "NPC-000001", "cid": "c1", "status": "active", "kind": "bruise",
                                                "site": "arm", "why": "damage"}}]
    assert DISC.topic_of(g, out, wound, "I strike him") == "graphic_injury"            # brief veils: graphic injury
    assert DISC.topic_of(g, out, death, "I strike him") == "graphic_injury"
    assert DISC.topic_of(g, out, bruise, "I shove him") == ""
    g.config["veils"] = ["sex"]
    assert DISC.topic_of(g, out, wound, "I strike him") == ""                          # unveiled: narrated as usual


def test_a_screened_scene_never_loses_its_stop():
    seg = [P.Segment("narrate", "Blood everywhere.", "b1", source="model"), P.Segment("stop", "Gore pools.", "b1", source="model")]
    c = N.NarrationContract(lane="express", beats=[{"id": "b1", "kind": "change", "fact": "x", "plain": "The fight is over."}], stop="b1",
                            word_target=40, max_tokens=200, location="x", refs=[], present=[], discretion="graphic_injury")
    out = DISC.screen(c, N.NarrationResult(seg, P.render(seg), [], "model", [], []))
    assert out.text.strip() == "The fight is over." and out.segments[-1].kind == "stop"


class Refuser(llm.ScriptedProvider):
    def complete(self, req):
        r = super().complete(req)
        if req.purpose in ("narration", "repair", "regenerate"):
            r.stop_reason = "refusal"
            r.text = "[narrate b1] I won't write this part of the"      # partial text: never shown
        return r


def test_a_refused_sensitive_turn_commits_as_a_cut_and_keeps_its_events():
    g = game()
    befriend(g)                                                     # the chapel keeper is fond of the PC: a kiss is welcome
    g.provider = Refuser(N.scripted_narrator)
    r, evs = play(g, "I kiss the chapel keeper.")
    assert r.kind == "turn", r.text
    assert any(e["kind"] == "time_pass" and e["payload"]["reason"] == "discretion:kiss" for e in evs)   # the events are kept
    assert "I won't write" not in r.text and "part of the" not in r.text
    assert any(f in r.text for f in DISC.LN["fade"]["model_declined"]), r.text
    assert r.text.startswith("You lean in to kiss the chapel keeper.") or r.text.startswith("You move to kiss the chapel keeper.")
    meta = g.store.recent_scenes(1)[0]["meta"]
    assert meta["discretion"] == "model_declined" and meta["path"] == "discretion"
    assert_clean(r.text)
    assert project.records(project.replay(g.store.events())) == project.records(g.state)


def test_an_ordinary_turn_the_model_refuses_still_commits_nothing():
    g = game()
    g.provider = Refuser(N.scripted_narrator)
    seq = g.state["seq"]
    r = g.play("talk to the innkeeper")
    assert r.kind == "error" and g.state["seq"] == seq
