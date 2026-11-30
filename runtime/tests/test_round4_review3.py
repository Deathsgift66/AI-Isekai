"""Round 4 review-3 fixes: dead mystery participants, promoted kin in courtship, explicit unknown attempt targets."""
import copy

from runtime import consistency as CON, mechanics as M, mystery as MYS, offscreen as OFF
from runtime.tests.test_p34_mystery import _give_pc, case, game


def _kill(g, *ids):
    st = copy.deepcopy(g.state)
    for i in ids:
        st["entities"][i]["status"] = "dead"
    g.state = st


def _stage(g, verdict):
    out = type("O", (), {"events": verdict["events"]})()
    return g.stage(out, g.store.last_turn() + 1)


def test_a_mystery_solves_when_culprit_and_victim_are_dead():
    g = game()
    tid, cl, culprit = case(g)
    victim = g.state["entities"][tid]["participants"][0]
    listener = next(i for i, e in g.state["entities"].items() if e.get("type") == "npc" and i not in (culprit, victim))
    _give_pc(g, cl["witness"], cl["connector"])
    # R7-F2: a seeded mystery is not a theft from the PC's room, so it has no stolen item and the "thief still holds the PC's thing"
    # branch (and its final assertion) never ran. The thread is given a real stolen item, held by the culprit, so the branch always runs.
    iid = "ITM-000777"
    st = copy.deepcopy(g.state)
    st["entities"][iid] = {"id": iid, "type": "item", "name": "a brass bell", "loc": None}
    st["entities"][tid]["item_id"] = iid
    st["entities"][culprit].setdefault("inventory", {})[iid] = 1
    g.state = st
    _kill(g, culprit, victim)
    v = MYS.judge(g.world(), listener, tid, culprit)
    assert v["verdict"] == "solved"
    assert not any("_relate" in e and e["_relate"][0] in (culprit, victim) for e in v["events"])
    assert any(e.get("kind") == "transfer" and e["payload"]["to"] == g.pc and e["payload"]["from"] == culprit for e in v["events"]), \
        "the recovery of the thing is part of the verdict"
    staged, events = _stage(g, v)                      # used to fail: a dead NPC acting
    assert staged["entities"][tid]["stage"] == "solved"
    assert CON.check_state(staged, events) == []
    assert staged["entities"][g.pc]["inventory"].get(iid)
    assert not staged["entities"][culprit]["inventory"].get(iid)       # negative control: it left the dead thief's hands


def test_a_false_accusation_of_a_dead_npc_commits():
    g = game()
    tid, cl, culprit = case(g)
    victim = g.state["entities"][tid]["participants"][0]
    innocent = g.state["claims"][cl["alibi"]]["about"]
    listener = next(i for i, e in g.state["entities"].items() if e.get("type") == "npc" and i not in (innocent, victim))
    _kill(g, innocent)
    v = MYS.judge(g.world(), listener, tid, innocent)
    staged, events = _stage(g, v)
    assert CON.check_state(staged, events) == []


def _kin_state():
    g = game()
    a, b, c = [i for i, e in g.state["entities"].items() if e.get("type") == "npc"][:3]
    st = copy.deepcopy(g.state)
    st["entities"][b].update(kin_of=a, relation="brother")
    st["entities"][c].update(kin_of=a, relation="sister")
    return st, a, b, c


def test_promoted_relatives_are_kin_in_both_directions():
    st, a, b, c = _kin_state()
    v = OFF._view(st, [a, b, c])
    assert OFF._kin(st, v, a, b) and OFF._kin(st, v, b, a)
    assert OFF._kin(st, v, b, c)                       # the owner's brother and sister are siblings


def test_a_spouse_is_not_blood_kin():
    st, a, b, c = _kin_state()
    st["entities"][b].update(relation="wife")
    assert not OFF._kin(st, OFF._view(st, [a, b, c]), a, b)


def test_an_explicit_unknown_attempt_target_is_not_replaced_by_the_one_present():
    g = game()
    st = copy.deepcopy(g.state)
    here = st["entities"][g.pc]["loc"]
    npcs = [i for i, e in st["entities"].items() if e.get("type") == "npc" and e.get("loc") == here]
    assert npcs
    for i in npcs[1:]:
        st["entities"][i]["loc"] = st["entities"][npcs[0]]["home_loc"] if st["entities"][npcs[0]].get("home_loc") != here else "x"
    g.state = st
    w = g.world()
    assert len(w.present()) == 1
    it = type("I", (), {"text": "I steal 1 loaf of bread from the nonexistent king", "speech": None})()
    out = M._attempt(w, it)
    assert out.events == [] and not out.success
    assert "king" not in " ".join(b.plain for b in out.beats)      # nothing the player invented is echoed back as fact
    assert M._explicit_target(w, "I steal a loaf from the stall") == []
    assert M._explicit_target(w, "I persuade him with a smile") == []
