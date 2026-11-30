"""Phase 6 (Emotional Depth) acceptance tests: appraisal from perceived events, decay families, mixed feelings,
display rules, traces, grief waves, speech nudges without compulsion, determinism."""
import copy

from runtime import affect as AFF, llm, narration as N, project, speech as SP, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


def game():
    g = turn.Game.create(":memory:", BRIEF, "p6", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    return g


def stall(g):
    return next(e for e in g.state["entities"].values() if e.get("role") == "stallholder")


def apply(g, kind, payload, parts, vis="local", changes=(), dt=0):
    s = g.state
    ev = {"id": f"EVT-{s['seq'] + 1:06d}", "seq": s["seq"] + 1, "turn": 900, "t_start": s["clock"] + dt, "t_end": s["clock"] + dt + (1 if kind == "time_pass" else 0),
          "kind": kind, "participants": [{"id": i, "role": r} for i, r in parts], "changes": list(changes), "visibility": vis,
          "rules_version": "0" * 12, "recorded_at": NOW(), "payload": payload, "location_id": s["entities"][g.pc]["loc"]}
    g.state = project.apply(s, ev)
    return ev


def test_decay_families():
    t0 = 0
    fade = {"emotion": "anger", "target": "X", "i0": 80, "t0": t0}
    keep = {"emotion": "resentment", "target": "X", "i0": 80, "t0": t0}
    hl = AFF.EM["anger"]["half_life_h"] * 60
    assert AFF.intensity(fade, hl) == 40.0
    assert AFF.intensity(keep, hl) > 75


def test_gift_brings_gratitude_toward_the_giver():
    g = game()
    s = stall(g)
    g.play(f"give 3 copper to the stallholder")
    felt = dict((e, i) for e, i, t in AFF.felt(g.state, s["id"], g.state["clock"], g.pc))
    assert felt["gratitude"] > 20 and "warmth" in felt


def test_unperceived_events_are_not_appraised():
    g = game()
    s = stall(g)
    pc_cop = g.state["entities"][g.pc]["inventory"]["copper"]
    their = g.state["entities"][s["id"]].get("inventory", {}).get("copper", 0)
    apply(g, "transfer", {"itype": "copper", "qty": 1, "from": s["id"], "to": g.pc}, [(g.pc, "actor"), (s["id"], "mentioned")],
          vis="private", changes=[{"entity": s["id"], "path": "inventory.copper", "op": "inc", "before": their, "after": their - 1},
                                  {"entity": g.pc, "path": "inventory.copper", "op": "inc", "before": pc_cop, "after": pc_cop + 1}])
    assert not AFF.felt(g.state, s["id"], g.state["clock"], g.pc)


def test_violence_fear_anger_and_witness_unease():
    g = game()
    s = stall(g)
    hp = g.state["entities"][s["id"]]["hp"]
    apply(g, "damage", {"entity": s["id"], "amount": 2, "source": "x"}, [(g.pc, "actor"), (s["id"], "target")],
          changes=[{"entity": s["id"], "path": "hp", "op": "inc", "before": hp, "after": hp - 2}])
    felt = dict((e, i) for e, i, t in AFF.felt(g.state, s["id"], g.state["clock"], g.pc))
    assert felt["fear"] >= 30 and felt["anger"] >= 24
    others = [p["id"] for p in g.world().present() if p["id"] != s["id"]]
    assert all(AFF.felt(g.state, o, g.state["clock"], g.pc)[0][0] == "unease" for o in others)


def test_apology_softens_and_mixed_feelings_flag():
    g = game()
    s = stall(g)
    apply(g, "relate", {"a": s["id"], "b": g.pc, "axis": "affection", "delta": 2, "reason_code": g.state["events"][-1]["code"]},
          [(s["id"], "actor")])
    apply(g, "utterance", {"speaker": g.pc, "listener": s["id"], "act": "threat", "text": "or else"}, [(g.pc, "actor"), (s["id"], "target")])
    mixed = {"entities": {"N": {}}, "affect": {"N": [{"emotion": "warmth", "target": "P", "i0": 60, "t0": 0},
                                                     {"emotion": "anger", "target": "P", "i0": 60, "t0": 0}]}}
    assert AFF.envelope(mixed, "N", 0, "P", False)["conflicted"] is True
    before = dict((e, i) for e, i, t in AFF.felt(g.state, s["id"], g.state["clock"], g.pc))
    apply(g, "utterance", {"speaker": g.pc, "listener": s["id"], "act": "apology", "text": "sorry"}, [(g.pc, "actor"), (s["id"], "target")])
    after = dict((e, i) for e, i, t in AFF.felt(g.state, s["id"], g.state["clock"], g.pc))
    for k in ("anger", "fear"):
        if k in before and k == "anger":
            assert after.get(k, 0) < before[k]


def test_display_rules():
    st = {"entities": {"N": {"psychology": {"shows_emotion": "never in public"}}},
          "affect": {"N": [{"emotion": "anger", "target": "P", "i0": 50, "t0": 0}]}}
    assert AFF.envelope(st, "N", 0, "P", public=True)["shown"] == []
    assert AFF.envelope(st, "N", 0, "P", public=False)["shown"] == ["strong anger"]
    st["affect"]["N"][0]["i0"] = 90
    assert "trying to hide" in AFF.envelope(st, "N", 0, "P", public=True)["shown"][0]


def test_traces_and_grief_waves():
    g = game()
    s = stall(g)
    other = next(p for p in g.world().present() if p["id"] != s["id"])
    apply(g, "relate", {"a": other["id"], "b": s["id"], "axis": "affection", "delta": 2, "reason_code": g.state["events"][-1]["code"]},
          [(other["id"], "actor")])
    apply(g, "status_change", {"entity": s["id"], "from": "alive", "to": "dead"}, [(s["id"], "target")],
          changes=[{"entity": s["id"], "path": "status", "op": "set", "before": "alive", "after": "dead"}])
    grief = [x for x in AFF.felt(g.state, other["id"], g.state["clock"]) if x[0] == "grief"]
    assert grief and grief[0][1] >= 60
    assert any(t["emotion"] == "grief" for t in g.state["traces"][other["id"]])
    later = g.state["clock"] + 20 * 1440
    faded = AFF.intensity(next(e for e in g.state["affect"][other["id"]] if e["emotion"] == "grief"), later)
    apply(g, "time_pass", {"reason": "x"}, [(other["id"], "actor")], dt=20 * 1440)
    back = AFF.intensity(next(e for e in g.state["affect"][other["id"]] if e["emotion"] == "grief"), later)
    assert back > faded                                   # a reminder at the place of the loss brings it back


def test_speech_nudges_are_not_compulsion():
    g = game()
    s = stall(g)
    hurt = copy.deepcopy(g.state)
    hurt["affect"] = {s["id"]: [{"emotion": "anger", "target": g.pc, "i0": 80, "t0": hurt["clock"], "cause": 1}]}
    # round 5 (DLG-14): a masked feeling leaks as manner, not as a refusal; this test covers the open display rule
    hurt["entities"][s["id"]]["psychology"] = {**hurt["entities"][s["id"]].get("psychology", {}), "shows_emotion": "to anyone, loudly"}
    w = g.world(hurt)
    assert SP.plan(w, s["id"], "Hello!", "Hello!", 5, []).act == "acknowledge"
    # Round 6 HUM-09: a request is weighed by decide() (whose anger term counts the feeling); the old blanket refusal overrode it
    help_ = SP.plan(w, s["id"], "Could you help me?", "Could you help me?", 5, [])
    assert help_.act == "decide" and help_.decision["choice"] == "decline"
    scared = copy.deepcopy(g.state)
    scared["affect"] = {s["id"]: [{"emotion": "fear", "target": g.pc, "i0": 80, "t0": scared["clock"], "cause": 1}]}
    p = SP.plan(g.world(scared), s["id"], "Give me your coin or else", "Give me your coin or else", 5, [])
    # Round 6 HUM-11: a bold or quick-tempered person may hold their ground (warn); fear is still not submission
    assert p.act in ("leave", "placate", "warn") and not p.events and not p.decision   # nothing is handed over


def test_affect_is_deterministic_and_bounded():
    g = game()
    for t in ["give 1 copper to the stallholder", "I punch the stallholder", '"Sorry."', "I haggle with the stallholder"] * 5:
        g.play(t)
    assert project.records(project.replay(g.store.events())) == project.records(g.state)
    assert all(len(v) <= AFF.AF["max_episodes"] for v in g.state.get("affect", {}).values())
