"""Regression tests for the round-4 NPC audit (NPC-01..NPC-08)."""
import pytest

from runtime import turn, llm, narration as N, security as SEC, cost as COST, personality as PER, relationships as REL
from runtime import psychology as PSY, speech as SP, prose as P
from runtime.tests.test_p01_narration import BRIEF, NOW


def mk(seed="a1", brief=BRIEF):
    return turn.Game.create(":memory:", brief, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


def npcs(g):
    return {k: e for k, e in g.state["entities"].items() if e.get("type") == "npc"}


def last_plans(g, n=1):
    return [b["speech"] for sc in g.store.recent_scenes(n) for b in sc["meta"].get("contract", {}).get("beats", []) if b.get("speech")]


@pytest.fixture(autouse=True)
def _no_limits(monkeypatch):
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)
    monkeypatch.setattr(COST, "admit", lambda *a, **k: None)


def _npc(g, role):
    return next(k for k, e in npcs(g).items() if e["role"] == role)


def test_D1_apology_spam_cannot_bank_goodwill():
    g = mk("dc3"); k = _npc(g, "porter"); nm = g.state["entities"][k]["name"]
    for _ in range(4):
        g.play(f'I say "sorry, forgive me" to {nm}')
    assert REL.axes(g.state, k, g.pc)["resentment"] >= 0            # nothing to forgive: no negative resentment


def test_D2_daily_greeting_is_not_a_loop():
    g = mk("dc3"); k = _npc(g, "innkeeper")
    g.play("talk to the innkeeper")
    acts = []
    for _ in range(8):
        g.play('I say "good morning"'); acts.append(last_plans(g)[-1]["act"])
        g.play("wait a day")
    assert "leave" not in acts and "refuse" not in acts, acts


def test_D3_courtesy_prefix_does_not_swallow_the_request():
    g = mk("dc3"); w = g.world(); k = _npc(g, "stallholder")
    for t in ("can you lend me 5 copper, thanks", "sorry to bother you, could you lend me 3 copper", "thanks, I want to buy bread"):
        assert SP.plan(w, k, t, None, w.turn, []).act in ("decide", "offer_terms"), t   # R7: an agreed request states terms first


def test_D4_repaying_a_debt_is_trust_not_also_a_gift():
    g = mk("dc3"); k = _npc(g, "porter"); nm = g.state["entities"][k]["name"]
    g.state["relationships"][f"{k}|{g.pc}"] = {"affection": 1, "trust": 1, "respect": 1, "fear": 0, "resentment": 0, "count": 5,
                                               "first_seq": 0, "last_seq": 0, "reasons": {}}
    g.play(f'I say "could you lend me 5 copper" to {nm}')
    g.play("yes")  # R7 AGN7-01/03: a request in talk only states terms; the PC's explicit yes on the next turn commits
    assert any(i["status"] == "open" for i in g.state["open_items"].values()), "precondition: a loan was made"
    a0 = REL.axes(g.state, k, g.pc)
    g.play(f"repay 5 copper to {nm}")
    a1 = REL.axes(g.state, k, g.pc)
    assert a1["trust"] == a0["trust"] + 1 and a1["affection"] == a0["affection"]


def test_D5_name_address_catches_given_name_of_a_two_word_pc():
    seg = P.Segment(kind="speech", text='"Ren, I told you already."', beat="b1", speaker="NPC-1", source="model")
    hist = {"NPC-1": ['"Well, Ren, the road is long."']}
    f = SP.check_lines([seg], [{"id": "b1", "speech": {"max_words": 30, "act": "answer"}}], hist, "Ren Marsh", None, {})
    assert any(x.kind == "name_address" for x in f)


def test_D6_decline_reasons_match_the_sign_of_the_cause():
    g = mk("dc3"); st = g.state
    cold = next(k for k, e in npcs(g).items() if PER.traits(e, g.seed)["warmth"] <= -1)
    d = PSY.decide(g.world(), cold, "lend", None, 5)
    assert d.choice == "decline" and "kindly" not in d.say and " they is " not in d.say and " they has " not in d.say, d.say


def test_D7_lend_never_exceeds_the_lenders_coin():
    g = mk("cv1"); k = _npc(g, "innkeeper"); nm = g.state["entities"][k]["name"]
    assert g.state["entities"][k]["inventory"].get("copper", 0) < 5
    st = g.state
    st["relationships"][f"{k}|{g.pc}"] = {"affection": 3, "trust": 3, "respect": 3, "fear": 0, "resentment": -3, "count": 9,
                                          "first_seq": 0, "last_seq": 0, "reasons": {}}
    d = PSY.decide(g.world(), k, "lend", None, 5)
    assert d.choice != "accept", d
    r = g.play(f'I say "could you lend me 5 copper" to {nm}')
    assert r.kind != "error"


def test_D8_self_deprecation_is_not_an_insult():
    for t in ("I'm sorry, I was a fool to doubt you", "Don't call me a liar, friend, I am no thief"):
        assert SP.classify(t) not in ("insult",), t


def test_D9_negation_and_self_reference_do_not_misfire():
    assert SP.classify("I would never threaten you") != "threat"
    assert SP.classify("please remember to lock the door") != "ask_memory"
    assert SP.classify("you are a liar") == "insult"


def test_D10_thanks_is_not_a_question_about_the_npc():
    g = mk("dc3"); w = g.world(); k = _npc(g, "stallholder")
    assert not any(t["kind"] == "self" for t in SP.topics("thank you", w, w.state["entities"][k]))
