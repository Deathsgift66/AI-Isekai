"""Phase 24 (Emergent Gameplay) acceptance tests: needs from the simulation, consented errands, delivery, failure."""
import copy

import pytest

from runtime import agency as AGN, emergence as EMG, llm, narration as N, opportunity as OPP, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


def game(seed="p24"):
    g = turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    return g


def role(g, r, state=None):
    return next(e for e in (state or g.state)["entities"].values() if e.get("role") == r)


def hurt(g, npc_id, by=3):
    """A blow, as play records it: the damage event and the wound conditions.from_damage makes of it, committed through
    the projector. Seeded townsfolk carry no hp_max, and this helper no longer sets one by hand (W7 CBT-02: the old
    helper made the remedy errand pass on a world production never builds)."""
    from runtime import conditions as CDN
    st, t, n = g.state, g.state["clock"], g.store.last_turn() + 1
    g._triples = []
    hp = st["entities"][npc_id]["hp"]
    st, dmg = g._raw(st, "damage", {"entity": npc_id, "amount": by, "source": "a fall"}, t, t, n, parts=[(npc_id, "target")],
                     changes=[(npc_id, "hp", "inc", hp, hp - by)])
    made = CDN.from_damage(st, dmg, g.seed)
    c = made["condition"]
    st, cond = g._raw(st, "condition", {"entity": npc_id, "cid": made["cid"], "status": c["status"], "kind": c["kind"], "site": c["site"],
                                        "why": "damage"}, t, t, n, parts=[(npc_id, "target")], changes=[(npc_id, f"conditions.{made['cid']}", "set", None, c)])
    g.store.commit_turn(request_id=None, turn=n, base_seq=g.state["seq"], events=[dmg, cond], scene_text="Time passes.",
                        segments=[], scene_meta={}, usage=[], response={})
    g.memory.after_commit(g._triples)
    g.state = st


def hurt_with_hp_max(g, npc_id, by=3):
    """The same blow on someone whose hp_max canon records, as scale.populate and births give it."""
    st = copy.deepcopy(g.state)
    st["entities"][npc_id]["hp_max"] = st["entities"][npc_id].get("hp_max") or st["entities"][npc_id]["hp"]
    g.state = st
    hurt(g, npc_id, by)


def errands(g):
    return [i for i in g.state["open_items"].values() if i["wording"].startswith("Bring ")]


def test_needs_come_from_canon_and_need_a_source():
    g = game()
    inn, stall = role(g, "innkeeper"), role(g, "stallholder")
    assert EMG.need_of(g.state, inn["id"]) is None                              # healthy, nothing wanted
    hurt(g, inn["id"])
    n = EMG.need_of(g.state, inn["id"])
    assert n["kind"] == "remedy" and n["itype"] == "herb" and n["sources"] == [stall["id"]] and n["reward"] >= 2
    st = copy.deepcopy(g.state)
    st["entities"][stall["id"]]["inventory"]["herb"] = 0
    assert EMG.need_of(st, inn["id"]) is None                                   # nobody could supply it: hardship, not an errand
    st = copy.deepcopy(g.state)                                                  # a sold-out seller needs restocking if a rival has stock
    st["entities"][stall["id"]]["inventory"].update(bread=0, copper=1)
    assert EMG.need_of(st, stall["id"]) is None                                 # no rival seller, and too poor to pay anyway
    st["entities"][stall["id"]]["inventory"]["copper"] = 20
    assert EMG.need_of(st, stall["id"]) is None                                 # can pay, but nobody else has bread
    other = next(e for e in st["entities"].values() if e.get("type") == "npc" and e.get("role") not in ("stallholder", "innkeeper"))
    other["role"], other["inventory"] = "stallholder", {"bread": 5, "copper": 3}
    n = EMG.need_of(st, stall["id"])
    assert n["kind"] == "supply" and n["itype"] == "bread" and n["sources"] == [other["id"]]


@pytest.mark.parametrize("seeded", [True, False])
def test_errand_offer_accept_deliver_pay_heal(seeded):
    """The remedy errand end to end. `seeded`: the innkeeper as seed.py builds them, with hp and no hp_max (CBT-02b: the heal
    on delivery reads conditions.hp_cap, as the need does); otherwise someone whose hp_max canon records (populate, births)."""
    g = game()
    inn = role(g, "innkeeper")
    g.play("buy 1 herb")
    (hurt if seeded else hurt_with_hp_max)(g, inn["id"])
    assert (g.state["entities"][inn["id"]].get("hp_max") is None) is seeded
    hp0 = g.state["entities"][inn["id"]]["hp"]
    g.play("go to the inn")
    g.play("talk to the innkeeper")
    g.play('"Do you need anything?"')
    offer = g.world().last_offer
    assert offer and offer["itype"] == "herb" and offer["npc"] == inn["id"]
    assert not errands(g)                                                        # an offer binds nobody
    g.play('"Yes, I\'ll do it."')
    (e,) = errands(g)
    assert e["holder"] == g.pc and e["due_t"] - g.state["clock"] > 2 * 1440 and f"for {offer['reward']} copper" in e["wording"]
    c0 = g.state["entities"][g.pc]["inventory"]["copper"]
    g.play("give 1 herb to the innkeeper")
    assert g.state["open_items"][e["id"]]["status"] == "fulfilled"
    assert g.state["entities"][g.pc]["inventory"]["copper"] == c0 + offer["reward"]
    assert g.state["entities"][inn["id"]]["hp"] > hp0 and g.state["entities"][inn["id"]]["inventory"].get("herb", 0) == 0
    assert any(c.get("deed") == "kept" for c in g.state["claims"].values())


def test_agreement_without_a_live_offer_binds_nothing():
    g = game()
    inn = role(g, "innkeeper")
    hurt(g, inn["id"])
    g.play("go to the inn")
    g.play("talk to the innkeeper")
    g.play('"Yes, I\'ll do it."')                                                # nothing was asked
    assert not errands(g)
    g.play('"Do you need anything?"')
    g.play("wait 3 hours")                                                       # the offer lapses
    g.play("talk to the innkeeper")
    g.play('"Yes, I\'ll do it."')
    assert not errands(g)


def test_errand_promise_needs_the_players_consent():
    pc = "PC-000001"
    ev = [{"id": "EVT-000001", "kind": "promise", "payload": {"holder": pc, "counterparty": "NPC-000001", "wording": "Bring 1 herb to X for 3 copper."}}]
    assert AGN.authorised(ev, pc, "talk", "Hello.", set())
    assert AGN.authorised(ev, pc, "talk", "Yes, I'll do it.", {"promise"}) == []


def test_unwilling_people_do_not_ask():
    g = game()
    inn = role(g, "innkeeper")
    hurt(g, inn["id"])
    st = copy.deepcopy(g.state)
    st["relationships"][f"{inn['id']}|{g.pc}"] = {"affection": -3, "trust": -3, "respect": -2, "fear": 0, "resentment": 3,
                                                  "reasons": {}, "first_seq": 0, "last_seq": 0, "count": 4}
    w = g.world(st)
    w.state["entities"][g.pc]["loc"] = inn["loc"]
    assert EMG.offer(w, inn["id"]) is None
    assert EMG.offer(g.world(), inn["id"]) is not None


def test_broken_errand_becomes_talk():
    g = game()
    inn = role(g, "innkeeper")
    hurt(g, inn["id"])
    g.play("go to the inn")
    g.play("talk to the innkeeper")
    g.play('"Do you need anything?"')
    g.play('"Yes, I\'ll do it."')
    (e,) = errands(g)
    for _ in range(5):
        g.play("wait a day")
    assert g.state["open_items"][e["id"]]["status"] == "broken"
    assert any(c.get("deed") == "let_down" and c["about"] == g.pc for c in g.state["claims"].values())


def test_needs_surface_as_optional_hooks():
    g = game()
    inn = role(g, "innkeeper")
    hurt(g, inn["id"])
    g.play("go to the inn")
    c = [x for x in OPP.candidates(g.world()) if x.motif == "in_need"]
    assert c and c[0].via == inn["id"] and "hurt" in c[0].fact
