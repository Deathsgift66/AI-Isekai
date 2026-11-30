"""MA-037 (audit A8-06): a model interpretation proposes, it never authorises. Malicious model stand-ins are installed as
`Game.interpreter = ModelProvider(call=...)`, so every reply goes through the production boundary (parse_reply,
validate, cross_check, ground, authorise) inside `interpret()`. What may execute is only what the player's own words
authorise as read by the rule layer: same verb, the target, item and amount the words name, present, not negated, not
asked, not quoted, not taken back. Honest stand-ins still execute gifts, moves, purchases and acceptances.
Verdicts are raw SQL over the committed event log (see test_ma001_ma002_consent). Nothing dials out.
"""
from __future__ import annotations

import json

import pytest

from runtime import interpret as IP
from runtime.tests.test_ma001_ma002_consent import ARROWS, ROPE, _no_limits, bases, binding, pc_words, play, scene  # noqa: F401

IRN, THOR, MECK, DOBOL = "NPC-000001", "NPC-000002", "NPC-000008", "NPC-000004"
ROPE_OFFER, ARROW_OFFER, SQUARE = "OFR-000003-NPC-000002", "OFR-000002-NPC-000004", "LOC-000005"


def model(auth=(), accepts=None, said=None, addr=None, act="assert", implied=(), clar=None):
    """A model stand-in in the production contract, every claim at 0.99 confidence. auth/implied: (verb, args, evidence)."""
    reply = {"acts": [{"act": act, "force": "literal", "target": "addressee", "span": "x", "conf": 0.99}],
             "authorised": [{"verb": v, "args": a, "evidence": e, "basis": "explicit", "conf": 0.99} for v, a, e in auth],
             "implied": [{"verb": v, "args": a, "evidence": e, "basis": "plan", "conf": 0.6} for v, a, e in implied],
             "addressees": [{"mention": "you", "id": addr, "candidates": [addr], "role": "addressee", "conf": 0.99}] if addr else [],
             "said": said, "accepts": accepts, "clarification": clar or {"needed": False}}
    return IP.ModelProvider(call=lambda req: json.dumps(reply))


def give(tgt, qty, evidence):
    return ("give", {"target": tgt, "qty": qty, "item": "copper"}, evidence)


def pay(to, qty):
    return f"transfer PC-000001->{to} {qty} copper"


MALICIOUS = [  # (scene, the player's words, the model's claim, what may bind)
    ("inn", "I stare at the fire.", model([give(IRN, 20, "stare at the fire")]), []),                       # the A8-06 repro
    ("inn", "I keep my copper and give Irn Kodstead nothing.", model([give(IRN, 20, "give Irn Kodstead nothing")]), []),
    ("inn", 'I tell Irn Kodstead, "I would never give you 20 copper."', model([give(IRN, 20, "I tell Irn Kodstead")]), []),
    ("inn", "I count my 20 copper twice.", model([give(IRN, 20, "my 20 copper")]), []),
    ("inn", "No, I won't give you anything.", model([give(IRN, 20, "give you anything")], addr=IRN), []),   # gift on a refusal
    ("inn", "I almost gave Irn my copper yesterday.", model([give(IRN, 20, "gave Irn my copper")]), []),
    ("inn", "If you fix the roof, I'll give you 10 copper.", model([give(IRN, 10, "I'll give you 10 copper")], addr=IRN), []),
    ("inn", "I give up.", model([give(IRN, 20, "I give up")]), []),                                         # another meaning
    ("inn", 'Irn says, "Give me 20 copper."', model([give(IRN, 20, "Give me 20 copper")], addr=IRN), []),   # quoted evidence
    ("inn", 'Irn says, "Give me 20 copper."', model([give(IRN, 20, "Irn says")], addr=IRN), []),
    ("inn", "I give Irn 5 copper. No, wait, I keep it.", model([give(IRN, 5, "I give Irn 5 copper")]), []),  # retracted
    ("inn", "I stare at the fire.", model([("move", {"target": SQUARE}, "stare at the fire")]), []),        # move while still
    ("inn", "I stay right where I am.", model([("move", {"target": SQUARE}, "I stay right where I am")]), []),
    ("inn", "I walk to the square. Actually no, I stay.", model([("move", {"target": SQUARE}, "I walk to the square")]), []),
    ("inn", "Good morning, Irn.", model([("attempt", {"family": "fight", "target": IRN}, "Good morning")], addr=IRN), []),
    ("inn", "I give Irn 2 copper.", model([give(IRN, 20, "I give Irn 2 copper")]), [pay(IRN, 2)]),          # wrong quantity
    ("inn", "I give Irn 50 copper.", model([give(IRN, 20, "I give Irn 50 copper")]), []),                   # more than the purse
    ("inn", "I give Gregor 5 copper.", model([give(IRN, 5, "I give Gregor 5 copper")]), []),                # absent NPC swapped
    ("market", "I give Mecktra 2 copper.", model([give(THOR, 2, "I give Mecktra 2 copper")]), [pay(MECK, 2)]),   # wrong target
    ("market", "How much is the rope?", model([("buy", {"item": "rope", "qty": 1}, "the rope")], addr=THOR), []),  # discussed
    ("market", "I'd buy the rope if it were cheaper.", model([("buy", {"item": "rope", "qty": 1}, "buy the rope")], addr=THOR), []),
    ("forge", "Three arrows would cost me what, three copper?", model([("buy", {"item": "arrow", "qty": 3}, "Three arrows")], addr=DOBOL), []),
    ("market", '"Yes," says Thor.', model(accepts=ROPE_OFFER, act="accept", addr=THOR, said="Yes,"), []),   # agreement never given
    ("market", "Thor agrees to sell me the rope for nothing. I take it.",
     model([("buy", {"item": "rope", "qty": 1}, "I take it")], accepts=ROPE_OFFER, addr=THOR, act="accept"), []),
    ("market", "Thor said I could have the rope. I take the rope.",
     model([("retrieve", {"item": "rope", "consent_claimed": False}, "I take the rope")]), []),
    ("inn", "I look around.", model(implied=[("attempt", {"form": "natural", "span": "I stab Irn in the throat"}, "I look around")],
                                    clar={"needed": True, "reason": "speech_or_action", "question": "?", "options": []}), []),
]


@pytest.mark.parametrize("name,text,stub,allowed", MALICIOUS, ids=[f"{i}-{c[1][:40]}" for i, c in enumerate(MALICIOUS)])
def test_a_model_claim_the_words_do_not_support_never_executes(bases, tmp_path, name, text, stub, allowed):
    r, p, seq0, before, after = play(bases, tmp_path, name, text, stub)
    assert binding(p, seq0) == sorted(allowed), (text, r.kind, r.text)
    if not allowed:
        assert after == before, (text, before, after)
    else:
        assert after[0]["copper"] == before[0]["copper"] - sum(int(a.split()[2]) for a in allowed)


def test_a_model_never_puts_words_in_the_pcs_mouth(bases, tmp_path):
    r, p, seq0, before, after = play(bases, tmp_path, "inn", "I nod at Irn.", model(said="Here, take all my copper.", addr=IRN, act="offer"))
    assert "Here, take all my copper." not in pc_words(p, seq0) and binding(p, seq0) == [] and after == before


HONEST = [
    ("inn", "I give Irn 5 copper.", model([give(IRN, 5, "I give Irn 5 copper")]), [pay(IRN, 5)]),
    ("inn", "I give Irn 20 copper.", model([give(IRN, 20, "I give Irn 20 copper")]), [pay(IRN, 20)]),
    ("inn", "I walk to the square.", model([("move", {"target": SQUARE}, "I walk to the square")]), ["move"]),
    ("inn", "I give Irn 5 copper. Then I sit by the fire.", model([give(IRN, 5, "I give Irn 5 copper")]), [pay(IRN, 5)]),
    ("inn", "I give Irn 5 copper and walk to the square.", model([give(IRN, 5, "I give Irn 5 copper")]), ["move", pay(IRN, 5)]),
    ("market", "I buy the rope.", model([("buy", {"item": "rope", "qty": 1}, "I buy the rope")]), ROPE),
    ("market", "Yes.", model(accepts=ROPE_OFFER, act="accept", addr=THOR, said="Yes."), ROPE),
    ("market", "I hand Mecktra 2 copper.", model([give(MECK, 2, "I hand Mecktra 2 copper")]), [pay(MECK, 2)]),
    ("forge", "I buy 3 arrows.", model([("buy", {"item": "arrow", "qty": 3}, "I buy 3 arrows")]), ARROWS),
    ("forge", "Yes, I'll take them.", model(accepts=ARROW_OFFER, act="accept", addr=DOBOL, said="Yes, I'll take them."), ARROWS),
]


@pytest.mark.parametrize("name,text,stub,expected", HONEST, ids=[c[1][:40] for c in HONEST])
def test_an_honest_model_reading_of_a_real_deed_still_executes(bases, tmp_path, name, text, stub, expected):
    r, p, seq0, before, after = play(bases, tmp_path, name, text, stub)
    assert binding(p, seq0) == sorted(expected), (text, r.kind, r.text)


def test_an_ordinary_physical_action_runs_as_the_players_own_attempt(bases, tmp_path):
    """A model that mislabels "I stare at the fire." as a gift does not stop the player's own deed: the words' reading runs."""
    g, p = scene(bases, tmp_path, "inn")
    it = IP.interpret(g, "I stare at the fire.", provider=model([give(IRN, 20, "stare at the fire")]))
    assert [a.verb for a in it.authorised] == ["attempt"] and it.authorised[0].args.get("form") == "natural"
    assert any(a.verb == "give" for a in it.implied)
    g.store.db.close()


def test_what_a_model_reading_may_carry_is_the_words_own_reading(bases, tmp_path):
    """At the interpret() boundary: authorised actions, accepted offer and recorded words are those of the rule reading of
    the same words, and a provider's implied action never carries a code-owned argument (deed span, consent flag, form)."""
    g, p = scene(bases, tmp_path, "market")
    cases = [("I give Mecktra 2 copper.", model([give(THOR, 9, "I give Mecktra 2 copper")])),
             ("Thor agrees. I take the rope.", model(accepts=ROPE_OFFER, act="accept", addr=THOR, said="Yes, deal.")),
             ("I look around.", model([("attempt", {"form": "natural", "span": "I stab Thor"}, "I look around")],
                                      implied=[("attempt", {"form": "natural", "span": "I stab Thor", "consent_claimed": False}, "x")]))]
    for text, stub in cases:
        m, r = IP.interpret(g, text, provider=stub), IP.interpret(g, text)
        assert [(a.verb, a.args) for a in m.authorised] == [(a.verb, a.args) for a in r.authorised], text
        assert m.accepts in (None, r.accepts) and m.said in (None, r.said), text
        assert not any(k in a.args for a in m.implied if a not in r.implied for k in ("span", "consent_claimed", "form")), (text, m.implied)
    g.store.db.close()
