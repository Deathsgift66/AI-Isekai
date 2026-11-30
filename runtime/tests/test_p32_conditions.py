"""Phase 32 (Lasting injuries) acceptance tests."""
import copy

import pytest

from runtime import conditions as CDN, llm, narration as N, project, psychology as PSY, referee as RF, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


def game(seed="p32"):
    g = turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    return g


def pc_conditions(g):
    return g.state["entities"][g.pc].get("conditions") or {}


def hurt_pc(g, monkeypatch, dice=(1, 1)):
    monkeypatch.setattr(RF, "roll", lambda seed, turn, index=0: list(dice))
    g.play("I climb onto the stall roof")                      # a failed climb: the PC falls and is hurt
    monkeypatch.undo()


def test_severity_scale():
    assert CDN.severity_for(1, 9, 10)["name"] == "bruise"
    assert CDN.severity_for(2, 8, 10)["name"] == "wound"
    assert CDN.severity_for(3, 7, 10)["name"] == "grave wound"
    assert CDN.severity_for(1, 3, 10)["name"] == "grave wound"          # a small blow when already near the end
    assert CDN.severity_for(0, 10, 10) is None


def test_damage_leaves_a_condition_that_heals_on_time_and_gives_hp_back(monkeypatch):
    g = game()
    hp0 = g.state["entities"][g.pc]["hp"]
    hurt_pc(g, monkeypatch)
    (cid, c), = pc_conditions(g).items()
    assert c["status"] == "active" and c["site"] in CDN.CD["sites"] and g.state["entities"][g.pc]["hp"] < hp0
    assert any("to heal" in x for x in CDN.describe(g.state["entities"][g.pc], g.state["clock"]))
    for _ in range(12):
        g.play("wait a day")
        if pc_conditions(g)[cid]["status"] != "active":
            break
    assert pc_conditions(g)[cid]["status"] in ("healed", "scar") and g.state["entities"][g.pc]["hp"] == hp0
    assert project.records(project.replay(g.store.events())) == project.records(g.state)


def test_a_wound_hampers_the_skills_its_site_serves_with_an_audited_modifier():
    g = game()
    st = copy.deepcopy(g.state)
    t = st["clock"]
    c = {"kind": "wound", "site": "left leg", "status": "active", "since": t, "heals_t": t + 4 * 1440, "amount": 2, "treated": False}
    st, _ = g._raw(st, "condition", {"entity": g.pc, "cid": "c1", "status": "active", "kind": "wound", "site": "left leg", "why": "damage"},
                   t, t, 99, changes=[(g.pc, "conditions.c1", "set", None, c)])
    assert CDN.skill_mod(st, g.pc, "athletics")[0] == -1 and CDN.skill_mod(st, g.pc, "persuade")[0] == 0
    hurt, _ = RF.resolve_attempt(g.world(st), "I climb the wall", None, None)
    fine, _ = RF.resolve_attempt(g.world(), "I climb the wall", None, None)
    assert hurt.total == fine.total - 1
    mods = hurt.events[0]["payload"]["mods"]
    assert any(project.find_atom(st, m["src_code"])["attr"] == "conditions.c1" for m in mods)


def test_grave_wounds_scar_and_a_leg_scar_is_a_limp():
    g = game()
    st = copy.deepcopy(g.state)
    t = st["clock"]
    scar = {"kind": "grave wound", "site": "right leg", "status": "scar", "since": t, "heals_t": t, "amount": 3, "treated": False}
    st, _ = g._raw(st, "condition", {"entity": g.pc, "cid": "c2", "status": "scar", "kind": "grave wound", "site": "right leg",
                                     "why": "scarred"}, t, t, 99, changes=[(g.pc, "conditions.c2", "set", None, scar)])
    assert "a limp" in " ".join(CDN.describe(st["entities"][g.pc], t))
    assert CDN.skill_mod(st, g.pc, "athletics")[0] == -1 and CDN.skill_mod(st, g.pc, "stealth")[0] == 0


def test_projector_rejects_invented_conditions():
    g = game()
    t = g.state["clock"]
    for payload, after, why in [
        ({"entity": g.pc, "cid": "c3", "status": "active", "kind": "curse", "site": "left arm"}, {"kind": "curse"}, "unknown_condition"),
        ({"entity": g.pc, "cid": "c3", "status": "active", "kind": "wound", "site": "tail"}, {}, "unknown_condition"),
        ({"entity": g.pc, "cid": "c3", "status": "active", "kind": "wound", "site": "left arm"},
         {"kind": "bruise", "site": "left arm", "status": "active", "heals_t": t}, "payload_change_mismatch")]:
        with pytest.raises(project.ProjectError, match=why):
            g._raw(copy.deepcopy(g.state), "condition", payload, t, t, 99, changes=[(g.pc, "conditions.c3", "set", None, after)])


def test_a_healer_tends_a_wound_and_halves_the_rest(monkeypatch):
    g = game()
    hurt_pc(g, monkeypatch, (1, 2))
    (cid, c), = pc_conditions(g).items()
    healer = next(e for e in g.state["entities"].values() if e.get("type") == "npc" and e["loc"] == g.state["entities"][g.pc]["loc"])
    st = copy.deepcopy(g.state)
    st["entities"][healer["id"]]["role"] = "herbalist"
    st["relationships"][f"{healer['id']}|{g.pc}"] = {"affection": 2, "trust": 2, "respect": 1, "fear": 0, "resentment": 0,
                                                     "reasons": {}, "first_seq": 0, "last_seq": 0, "count": 2}
    d = PSY.decide(g.world(st), healer["id"], "treat")
    assert d.choice == "accept" and d.item == cid
    ev = next(e for e in d.events if e["kind"] == "condition")
    new = ev["changes"][0]["after"]
    assert new["treated"] and new["heals_t"] - g.state["clock"] <= (c["heals_t"] - g.state["clock"]) // 2 + 1
    st["entities"][healer["id"]]["role"] = "porter"
    assert PSY.decide(g.world(st), healer["id"], "treat").choice == "decline"


def test_rest_trims_recovery_once_a_day(monkeypatch):
    g = game()
    hurt_pc(g, monkeypatch, (1, 2))
    (cid, c), = pc_conditions(g).items()
    monkeypatch.setattr(RF, "roll", lambda seed, turn, index=0: [6, 6])
    g.play("I stretch and rest my body")
    after = pc_conditions(g)[cid]
    assert after["heals_t"] < c["heals_t"] and after.get("rested_day") == g.state["clock"] // 1440
    g.play("I stretch again")
    assert pc_conditions(g)[cid]["heals_t"] == after["heals_t"]                 # once a day
