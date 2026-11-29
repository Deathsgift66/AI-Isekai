"""Phase 36 (Home and keepsakes) acceptance tests."""
import copy

import pytest

from runtime import home as HOME, llm, mystery as MYS, narration as N, project, psychology as PSY, speech as SP, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


def game(seed="p36"):
    return turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


def innkeeper(g):
    return next(e for e in g.state["entities"].values() if e.get("role") == "innkeeper")


def rent(g):
    inn = innkeeper(g)
    g.play(f"go to {g.state['entities'][inn['home_loc']]['name']}")
    g.play("talk to the innkeeper")
    g.play('"I would like to rent a room for the week."')
    g.play("yes")  # R7 AGN7-01/03: a request in talk only states terms; the PC's explicit yes on the next turn commits
    return inn


def test_every_pc_starts_with_a_keepsake_from_home():
    g = game()
    (iid,) = HOME.keepsakes(g.state, g.pc)
    assert g.state["entities"][g.pc]["inventory"][iid] == 1 and g.state["entities"][iid]["keepsake"]
    other = game("p36b")
    assert HOME.keepsakes(other.state, other.pc)                         # deterministic per seed, present in every campaign
    t = g.state["clock"]
    with pytest.raises(project.ProjectError, match="not_a_keepsake"):     # nothing else can enter the pack this way
        g._raw(copy.deepcopy(g.state), "keepsake", {"entity": g.pc, "item": "LOC-000001"}, t, t, 99,
               changes=[(g.pc, "inventory.LOC-000001", "inc", None, 1)])


def test_renting_a_room_pays_rent_and_makes_a_stash():
    g = game()
    c0 = g.state["entities"][g.pc]["inventory"]["copper"]
    inn = rent(g)
    h = HOME.home(g.state, g.pc)
    assert h["status"] == "rented" and h["landlord"] == inn["id"] and h["loc"] == inn["home_loc"]
    assert g.state["entities"][g.pc]["inventory"]["copper"] == c0 - HOME.HM["rent_per_week"] and HOME.stash_id(g.state, g.pc)
    pay = [e for e in g.store.events() if e["kind"] == "transfer" and e["payload"].get("for") == "rent"]
    assert pay                                                          # rent is a payment, never a gift
    stall = next(e for e in g.state["entities"].values() if e.get("role") == "stallholder")
    assert PSY.decide(g.world(), stall["id"], "rent").choice == "decline"


def test_store_and_retrieve_only_at_home():
    g = game()
    (iid,) = HOME.keepsakes(g.state, g.pc)
    assert g.play("I put my keepsake away in my room").kind == "turn"
    assert g.state["entities"][g.pc]["inventory"][iid] == 1             # no room yet: nothing moved
    rent(g)
    g.play("I put my keepsake away in my room")
    sid = HOME.stash_id(g.state, g.pc)
    assert g.state["entities"][sid]["inventory"][iid] == 1 and not g.state["entities"][g.pc]["inventory"].get(iid)
    g.play("I take my keepsake out of my stash")
    assert g.state["entities"][g.pc]["inventory"][iid] == 1
    assert project.records(project.replay(g.store.events())) == project.records(g.state)


def test_unpaid_rent_lapses_and_the_landlord_talks():
    g = game()
    inn = rent(g)
    for _ in range(10):
        g.play("wait a day")
    assert HOME.home(g.state, g.pc)["status"] == "lapsed"
    talk = [k for k, c in g.state["claims"].items() if c.get("deed") == "default" and c["about"] == g.pc]
    assert talk and any(b["holder_id"] == inn["id"] and b["claim_id"] in talk for b in g.state["beliefs"])


def test_a_burgled_keepsake_can_be_recovered_by_solving_the_theft(monkeypatch):
    g = game()
    inn = rent(g)
    (iid,) = HOME.keepsakes(g.state, g.pc)
    g.play("I put my keepsake away in my room")
    monkeypatch.setitem(HOME.HM, "burglary_daily", 1.0)
    g.play("go to the market")
    g.play("wait a day")
    monkeypatch.setitem(HOME.HM, "burglary_daily", 0.0)
    tid = next(k for k, e in g.state["entities"].items() if e.get("kind") == "mystery" and e.get("participants") == [g.pc])
    cl = MYS.clues(g.state, tid)
    thief = g.state["claims"][cl["truth"]]["about"]
    assert g.state["entities"][thief]["inventory"].get(iid) == 1
    g.play(f"go to {g.state['entities'][inn['home_loc']]['name']}")
    assert MYS._holds(g.state, g.pc, cl["announce"])                      # back home, the PC sees it is gone
    st = g.state
    t = st["clock"]
    for role in ("witness", "motive"):
        st, _ = g._raw(st, "learn", {"entity": g.pc, "claim_id": cl[role], "route": "rumor"}, t, t, 99, parts=[(g.pc, "actor")])
    v = MYS.judge(g.world(st), inn["id"], tid, thief)
    assert v["verdict"] == "solved"
    back = [e for e in v["events"] if e.get("kind") == "transfer"]
    assert back and back[0]["payload"]["item"] == iid and back[0]["payload"]["to"] == g.pc


def test_people_notice_a_keepsake_and_ask_once(monkeypatch):
    monkeypatch.setitem(HOME.HM, "notice_chance", 1.0)
    g = game()
    g.play("go to the market")
    stall = next(e for e in g.state["entities"].values() if e.get("role") == "stallholder")
    (iid,) = HOME.keepsakes(g.state, g.pc)
    plan = SP.plan(g.world(), stall["id"], '"Nice day."', "Nice day.", 50, [])
    assert plan.act == "notice_keepsake" and plan.topic_id == iid
    again = SP.plan(g.world(), stall["id"], '"Nice day."', "Nice day.", 51, [{"speaker": stall["id"], "act": "notice_keepsake", "topic": iid, "text": "x"}])
    assert again.act != "notice_keepsake"
