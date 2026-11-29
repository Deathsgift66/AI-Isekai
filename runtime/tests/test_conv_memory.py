"""Conversation realism, step 2 (MA-020, MA-021): memory that matters.

The PC's own assertions become claims (truth unknown, by the PC) the hearer holds as the PC's word; a first-person
promise is terms first and a promise only on the PC's yes (AG-1); a seller's own memory of the PC moves prices, service
and greetings through the existing trade machinery, conserved and deterministic."""
import copy

import pytest

from runtime import llm, mechanics as M, narration as N, project, security as SEC, speech as SP, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


@pytest.fixture(autouse=True)
def _no_rate_limit(monkeypatch):
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)


def at_stall(seed="cm1"):
    g = turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    g.play("talk to the stallholder")
    npc = next(e for e in g.state["entities"].values() if e.get("role") == "stallholder")
    return g, npc["id"]


def pc_claims(g):
    return {k: c for k, c in g.state["claims"].items() if c.get("by") == g.pc}


def test_an_assertion_becomes_the_hearers_belief_attributed_to_the_pc():
    g, npc = at_stall()
    g.play('"My sister Juno blows glass in the capital."')
    cs = pc_claims(g)
    assert len(cs) == 1
    cid, c = next(iter(cs.items()))
    assert c["truth"] == "unknown" and c["kind"] == "pc_said" and "Juno blows glass" in c["statement"]
    b = project._holds(g.state, npc, cid)
    assert b is not None
    tells = [e for e in g.store.events(1) if e["kind"] == "tell" and e["payload"]["claim_id"] == cid]
    assert len(tells) == 1 and tells[0]["payload"]["speaker"] == g.pc and tells[0]["payload"]["listener"] == npc
    g.play('"My sister Juno blows glass in the capital."')      # said again: held already, nothing new staged
    assert len(pc_claims(g)) == 1


@pytest.mark.parametrize("line", ['"Is your sister a glassblower?"', '"If the bridge falls, we are all trapped."',
                                  "talk to the stallholder"])
def test_questions_hypotheticals_and_bare_talk_stage_no_telling(line):
    g, _ = at_stall("cm2")
    g.play(line)
    assert not pc_claims(g)


def test_what_the_pc_told_comes_back_in_the_hearers_answer():
    g, npc = at_stall("cm3")
    g.play('"I keep bees on the hill above the mill."')
    g.play("I wait for three hours.")
    r = g.play('"What did I tell you about my bees?"')
    assert "bees" in r.text.split("\n\n", 1)[-1].lower()


def test_a_question_in_other_words_finds_what_the_pc_told_and_says_who_said_it():
    g, npc = at_stall("cm9")
    g.play('"I am leaving for Rewiston at first light."')
    g.play("I wait for three hours.")
    w = g.world()
    p = SP.plan(w, npc, "So when am I leaving, again?", None, 30, [])
    assert p.act == "answer" and p.answer and p.answer.get("claim_id") in pc_claims(g)
    line = SP.scripted_line(dict(p.to_dict(), speaker=npc))
    assert "Rewiston" in line and "the PC" not in line


def test_a_pc_promise_is_terms_until_the_pc_says_yes():
    g, npc = at_stall("cm4")
    r = g.play('"I promise I will bring you a bundle of firewood tomorrow."')
    open_pc = lambda: [i for i in g.state.get("open_items", {}).values() if i.get("holder") == g.pc and i["kind"] == "promise"]  # noqa: E731
    assert not open_pc()                                   # words alone bind nothing (AG-1)
    line = r.text.split("\n\n", 1)[-1]
    assert "firewood" in line and "yes" in line.lower()
    g.play("yes")
    items = open_pc()
    assert len(items) == 1 and items[0]["counterparty"] == npc and "firewood" in items[0]["wording"]
    assert items[0]["due_t"] - g.state["clock"] <= 2 * 1440


def test_a_stated_intention_without_a_promise_offers_nothing():
    g, _ = at_stall("cm5")
    g.play('"I will bring firewood some day, maybe."')
    g.play("yes")
    assert not [i for i in g.state.get("open_items", {}).values() if i.get("holder") == g.pc and i["kind"] == "promise"]


def _with(g, npc, **axes):
    st = copy.deepcopy(g.state)
    rel = st["relationships"].setdefault(f"{npc}|{g.pc}", {"affection": 0, "trust": 0, "respect": 0, "fear": 0, "resentment": 0,
                                                              "reasons": {}, "first_seq": None, "last_seq": None, "count": 1})
    rel.update(axes)
    return g.world(st)


def test_memory_moves_prices_and_service_deterministically():
    """A seller who caught the PC stealing (trust -2) asks more, one with a grudge past the line will not deal, one
    the PC did good asks a copper less for a service; the same memory always gives the same terms."""
    g, npc = at_stall("cm6")
    item = SP.ECON["role_sells"]["stallholder"][0]
    base = M.asking_price(g.world(), npc, item)
    dear = M.asking_price(_with(g, npc, trust=-2), npc, item)
    assert dear > base and dear == M.asking_price(_with(g, npc, trust=-2), npc, item)
    assert M.asking_price(_with(g, npc, resentment=5), npc, item) is None
    svc = next(i for i in SP.ECON["prices_copper"] if i not in SP.ECON["stock_goods"] and SP.ECON["prices_copper"][i] >= 2)
    assert M.asking_price(_with(g, npc, affection=3), npc, svc) == M.asking_price(g.world(), npc, svc) - 1


def test_standing_terms_keep_the_payment_conserved_and_cite_the_deed():
    g, npc = at_stall("cm7")
    item = SP.ECON["role_sells"]["stallholder"][0]
    w = _with(g, npc, trust=-2)
    d = SP.PSY.decide(w, npc, "sell", item, 1)
    assert d.choice == "accept"
    M.standing_terms(w, npc, d)
    pay = next(e for e in d.events if e["kind"] == "transfer" and e["payload"]["from"] == g.pc)
    deltas = {c["entity"]: c["after"] - (c["before"] or 0) for c in pay["changes"]}
    assert deltas[npc] == pay["payload"]["qty"] == -deltas[g.pc] == M.asking_price(w, npc, item)
    refused = SP.PSY.decide(_with(g, npc, resentment=5), npc, "sell", item, 1)
    M.standing_terms(_with(g, npc, resentment=5), npc, refused)
    assert refused.choice == "decline" and not refused.events and refused.reasons == ["grudge"]


def test_the_price_said_is_the_price_paid_and_greetings_remember():
    g, npc = at_stall("cm8")
    item = SP.ECON["role_sells"]["stallholder"][0]
    w = _with(g, npc, trust=-2)
    p = SP.plan(w, npc, f"How much is {item.replace('_', ' ')}?", None, 9, [])
    assert p.act == "answer" and str(M.asking_price(w, npc, item)) in SP.scripted_line(dict(p.to_dict(), speaker=npc))
    cold = SP.plan(w, npc, "Good day to you.", None, 9, [])
    warm = SP.plan(_with(g, npc, affection=2), npc, "Good day to you.", None, 9, [])
    assert cold.slots.get("kind") == "cold" and cold.act != "introduce" and (warm.slots.get("kind") == "fond" or warm.act == "introduce")
    assert SP.scripted_line(dict(cold.to_dict(), speaker=npc)) != SP.scripted_line(dict(warm.to_dict(), speaker=npc))
