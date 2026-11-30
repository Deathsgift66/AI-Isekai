"""Recall losses and prompt waste a measurement probe found on 2026-11-11, each as a played campaign. Oracle: the memory
lines the speaker's plan carried (Game._memory_refs) and the contract sent, against the event log.

Not changed: the cumulative history line counts events as the log has them (test_round6_f_oracles.py requires it); the
voice card and ambient lines stay in the uncached part (moving them into the cached scene block would rewrite that block
whenever they change, which costs more than it saves at the engine's own cache prices).
"""
import itertools
import time

import pytest

from runtime import llm, narration as N, recall as RCL, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


@pytest.fixture
def g(monkeypatch):
    monkeypatch.setattr(time, "time", lambda c=itertools.count(), real=time.time: real() + 30 * next(c))
    return turn.Game.create(":memory:", BRIEF, "seed", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


def lines_of(g, npc):
    return [x["line"] for it in g._memory_refs["speech"].get(npc, []) for x in it["lines"]]


def keeper(g):
    return next(p["id"] for p in g.world().present() if p["role"] == "innkeeper")


def idle(g, n=30):
    for i in range(n):
        g.play(["I wait 20 minutes.", "I look around."][i % 2])


def test_what_was_bought_is_part_of_the_memory(g):
    k = keeper(g)
    g.play("I buy an ale.")
    g.play("I buy a meal.")
    idle(g)
    g.play('I ask the innkeeper "Do you remember what I bought from you?"')
    lines = " | ".join(lines_of(g, k))
    assert "for ale" in lines and "for meal" in lines, lines


def test_a_gift_to_someone_else_does_not_push_out_their_own_sale(g):
    k = keeper(g)
    if not any(p["role"] == "beggar" for p in g.world().present()):
        pytest.skip("no beggar at the inn on this seed")
    g.play("I buy an ale.")
    g.play("I buy a meal.")
    g.play("I give 3 copper to the beggar.")
    idle(g)
    g.play('I ask the innkeeper "Do you remember what I bought from you?"')
    lines = lines_of(g, k)
    assert sum("pay the innkeeper" in x for x in lines) == 2, lines     # both of their own sales; the beggar's gift is not theirs


def test_a_denial_is_remembered_as_what_was_said(g):
    k = keeper(g)
    seq0 = g.state["seq"]
    g.play('I tell the innkeeper "I never stole the baker\'s loaf."')
    claims = [e for e in g.store.events(seq0 + 1) if e["kind"] == "claim"]
    assert len(claims) == 1 and "I never stole the baker's loaf" in claims[0]["payload"]["statement"]   # the words, not their opposite
    idle(g)
    r = g.play('I ask the innkeeper "What did I tell you about the baker\'s loaf?"')
    assert "never stole the baker's loaf" in r.text, r.text


def test_a_denial_is_not_a_report_or_an_accusation(g):
    from runtime import interpret as IP
    it = IP.interpret(g, 'I tell the innkeeper "I never stole the baker\'s loaf."')
    assert IP.denies(it) and not IP.asserts(it)


def test_a_remembered_line_is_cut_at_a_word_and_marked(g):
    w = g.world()
    long = "word " * 40
    text = RCL.render_text(w, "utterance", "", {"speaker": w.pc, "text": long.strip()}, w.pc)
    said = text.split('"')[1]
    assert said.endswith("…") and len(said) <= 141 and not said[:-1].endswith(" ") and said[:-1].split()[-1] == "word"


def test_a_stage_direction_is_not_remembered_as_speech(g):
    w = g.world()
    k = keeper(g)
    text = RCL.render_text(w, "utterance", "", {"speaker": k, "listener": w.pc, "text": 'The innkeeper comes over to you. "Oi! Busy day."'}, w.pc)
    assert "comes over" not in text and "Oi! Busy day." in text


def test_where_talk_started_is_not_what_it_is_about(g):
    """The PC says something at the gate; it becomes talk in town. Asked later what she told the PC about the gate, the
    widow does not answer with that talk merely because it started there."""
    ents = g.state["entities"]
    widow = next((k for k, e in ents.items() if e.get("role") == "widow"), None)
    if widow is None:
        pytest.skip("no widow on this seed")
    g.play("I go to the market.")
    g.play("I go to West Gate.")
    g.play('I say "The miller owes me three copper." to the gate warden.')
    g.play("I go to the market.")
    if g.state["entities"][widow]["loc"] != g.state["entities"][g.pc]["loc"]:
        pytest.skip("the widow is not at the market")
    g.play("I ask the widow what she knows about the west gate.")
    idle(g, 40)
    g.play('I ask the widow "What did you tell me about the west gate?"')
    assert not any("miller owes" in x for x in lines_of(g, widow)), lines_of(g, widow)
    answers = [it.get("answer") for it in g._memory_refs["speech"].get(widow, [])]
    assert not any(a and a.get("route") == "reputation" for a in answers), answers


def test_conversation_count_is_singular_for_one(g):
    from runtime import context as CTX
    src = open(CTX.__file__).read()
    assert "exchange{'' if" in src and "exchanges so far" not in src


# ---------- prompt waste ----------

def contracts(g, lines):
    prov = g.provider
    n0 = len(prov.calls)
    for line in lines:
        g.play(line)
    return [N.contract_from_request(r) for r in prov.calls[n0:] if r.purpose == "narration"]


def test_avoid_lists_carry_only_those_who_speak(g):
    k = keeper(g)
    for _ in range(6):                                                   # the innkeeper's stock closings become worn
        g.play("I greet the innkeeper.")
    other = next((p for p in g.world().present() if p["id"] != k), None)
    if other is None:
        pytest.skip("only one person here on this seed")
    cs = contracts(g, [f"I greet the {other['role']}."])
    spoke = {b.get("speaker") for c in cs for b in c.get("beats", []) if b.get("speaker")}
    for c in cs:
        per = (c.get("avoid") or {}).get("speakers") or {}
        assert set(per) <= spoke | {"narration"}, (set(per), spoke)


@pytest.mark.parametrize("q", ["Do you remember when I came here before?", "Have I been here before?",
                               "Do you remember the last time I was here?", "Do you remember my visit?"])
def test_a_returning_customer_is_remembered(g, q):
    k = keeper(g)
    inn = g.state["entities"][g.state["entities"][g.pc]["loc"]]["name"]
    g.play("I buy an ale.")
    g.play("I go outside.")
    for _ in range(12):
        g.play("I wait 2 hours.")
    g.play(f"I go to {inn}.")
    r = g.play(f'I ask the innkeeper "{q}"')
    assert "for ale" in " | ".join(lines_of(g, k)), lines_of(g, k)
    assert "don't remember" not in r.text and "someone other than" not in r.text, r.text


def test_a_stranger_who_never_came_is_not_remembered(g):
    r = g.play('I ask the innkeeper "Do you remember when I came here before?"')
    assert "pay" not in r.text and "ale" not in r.text, r.text


def test_what_was_seen_of_the_pc_is_told_to_the_pc_as_you():
    from runtime import speech as SP
    say = "tells what they saw: Ren Vale was seen poking about at the forge, where they had no business"
    out = SP._second_person(say, "Ren Vale")
    assert out == "tells what they saw: you were seen poking about at the forge, where you had no business"
    assert SP._second_person("has heard: Ren's purse is empty; Ren has debts", "Ren Vale") == "has heard: your purse is empty; you have debts"
    assert SP._second_person("remembers: Renna sold bread", "Ren Vale") == "remembers: Renna sold bread"


def test_the_pcs_own_quoted_words_keep_their_name():
    from runtime import speech as SP
    say = 'remembers: Ren said: "My name is Ren." and Ren was glad'
    assert SP._second_person(say, "Ren") == 'remembers: you said: "My name is Ren." and you were glad'
