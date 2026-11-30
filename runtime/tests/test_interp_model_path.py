"""W1-IN: the model-interpretation path, offline. A `ModelProvider` returns the same typed contract as the rule provider;
code checks its shape (`parse_reply`), its ids and enums (`validate`), and owns execution (`authorise`, `cross_check`).
Nothing here dials out: the "model" is a deterministic stand-in (`call=`) or a `FixtureProvider`, labelled as such.

Owner decision D8: explicit intent classification with uncertainty handling and strict execution authorisation. A reading
the structure disagrees with is uncertainty, and uncertainty is asked about, never executed.
"""
from __future__ import annotations

import json
import socket

import pytest

from runtime import interpret as IP, llm, narration as N, turn
from runtime.contracts import Action, ActReading, Interpretation, Ref
from runtime.tests.test_p01_narration import BRIEF, NOW
from runtime.tests.test_round6_a_answers import _no_limits  # noqa: F401  (autouse fixture)


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    def no_net(*a, **k):
        raise AssertionError("network used")
    monkeypatch.setattr(socket, "socket", no_net)
    monkeypatch.setattr(socket, "create_connection", no_net)


def game(seed="w1in-model"):
    g = turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play('say "good morning" to the innkeeper')
    return g


def inn(g):
    return next(p for p in g.world().present() if p.get("role") == "innkeeper")["id"]


def stand_in(reply):
    """A deterministic stand-in for a model client: whatever it is given, it returns `reply` (a string or a dict)."""
    calls = []

    def call(req):
        calls.append(req)
        return reply(req) if callable(reply) else reply
    call.calls = calls
    return call


def test_the_request_carries_the_contract_and_only_code_supplied_candidates():
    g = game()
    mp = IP.ModelProvider(call=stand_in({"acts": [{"act": "greet"}]}))
    cands = IP.candidates(g.world(), g.scope(g.world()))
    req = mp.request("hello", cands)
    assert req["player_input"] == "hello" and req["contract"] == IP.MODEL_SCHEMA
    assert set(req["enums"]["threat_mode"]) == {"direct", "conditional", "veiled"} and "report" in req["enums"]["acts"]
    assert "reported" in req["instructions"] and "implied" in req["instructions"]
    assert set(req["candidates"]["present"]) == {p["id"] for p in g.world().present()}
    json.dumps(req)                                                   # plain data: nothing but words, ids and enums


def test_a_model_reading_is_the_same_typed_contract_as_a_fixture_reading():
    """The same JSON through a ModelProvider stand-in and through from_dict + FixtureProvider gives the same validated
    Interpretation: one contract, one validation path."""
    g = game("w1in-same")
    i = inn(g)
    line = "Lovely orchard. Be a shame if the frost took it."
    d = {"addressees": [{"mention": "you", "id": i, "candidates": [i], "role": "addressee", "conf": 0.9}],
         "acts": [{"act": "threaten", "force": "literal", "target": "addressee", "threat_mode": "veiled", "span": line, "conf": 0.9}],
         "claims": [{"content": line, "mode": "assert", "conf": 0.8}], "said": line}
    via_model = IP.interpret(g, line, provider=IP.ModelProvider(call=stand_in(json.dumps(d))))
    via_fixture = IP.interpret(g, line, provider=IP.FixtureProvider({line: IP.from_dict(d, line, "", "fixture")}))
    a, b = via_model.to_dict(), via_fixture.to_dict()
    for x in (a, b):
        x.pop("provider")
        x["notes"] = [n.replace("model", "P").replace("fixture", "P") for n in x["notes"]]
    assert a == b
    assert IP.primary(via_model).threat_mode == "veiled" and IP.canon_act(via_model) == "threat"


@pytest.mark.parametrize("reply", ["not json at all", "[1, 2]", json.dumps({"acts": "threaten"}), json.dumps({"acts": [{"force": "literal"}]}),
                                   json.dumps({"authorised": [{"verb": "fight", "conf": "high"}]}), json.dumps({"acts": [{"act": "insult", "conf": True}]}),
                                   "```json\n{\"acts\": [7]}\n```", json.dumps({"clarification": "yes"}), json.dumps({"said": 7})])
def test_a_malformed_reply_falls_back_to_the_rule_reading_and_never_raises(reply):
    g = game("w1in-bad")
    it = IP.interpret(g, "I will break your legs.", provider=IP.ModelProvider(call=stand_in(reply)))
    assert any("unavailable" in n and "malformed" in n for n in it.notes), it.notes
    assert it.provider == "rule" and IP.primary(it).act == "threaten"   # the rule reading stands


def test_a_failing_call_is_an_unavailable_provider():
    def boom(req):
        raise TimeoutError("slow")
    g = game("w1in-boom")
    it = IP.interpret(g, "hello", provider=IP.ModelProvider(call=boom))
    assert it.provider == "rule" and any("call failed" in n for n in it.notes)


def test_a_fenced_json_reply_is_accepted():
    d = IP.parse_reply("```json\n{\"acts\": [{\"act\": \"greet\"}]}\n```")
    assert d == {"acts": [{"act": "greet"}]}


def test_invented_ids_and_enums_from_the_model_are_demoted():
    g = game("w1in-ids")
    d = {"addressees": [{"mention": "x", "id": "NPC-424242"}], "acts": [{"act": "threaten", "force": "sideways"}, {"act": "insult"}],
         "accepts": "OFR-nope"}
    it = IP.interpret(g, "You lout.", provider=IP.ModelProvider(call=stand_in(d)))
    assert it.addressees[0].id is None and [a.act for a in it.acts] == ["insult"] and it.accepts is None


@pytest.mark.parametrize("line", ["I'll pick the lock tonight.", "I would never steal from you.", "Should I climb the wall?",
                                  "The guard said he'd stab me.", "Fetch me the ledger.", "I swear I'll break your neck."])
def test_a_model_action_the_structure_reads_as_words_is_asked_never_executed(line):
    """Strict execution authorisation: a model that authorises a deed on a future, negated, asked, reported, imperative or
    threatening line is overruled by structure; the deed becomes implied and the player is asked. Oracle: no roll and no
    PC-state change in the committed log."""
    g = game("w1in-veto")
    d = {"authorised": [{"verb": "attempt", "args": {}, "evidence": line.rstrip(".?"), "basis": "explicit", "conf": 0.97}],
         "acts": [{"act": "assert"}]}
    it = IP.interpret(g, line, provider=IP.ModelProvider(call=stand_in(d)))
    assert not it.authorised and it.implied and it.implied[0].basis == "plan", (line, it.notes)
    assert it.clarification.needed and it.clarification.reason == "speech_or_action"
    assert any("not executed" in n for n in it.notes)
    g.interpreter = IP.ModelProvider(call=stand_in(d))
    seq0 = g.state["seq"]
    r = g.play(line)
    assert r.kind in ("clarify", "confirm") and g.state["seq"] == seq0   # asked; nothing staged


def test_a_model_action_on_a_real_deed_still_runs():
    """Control: the veto is structural, not a blanket refusal. A first-person present deed the model authorises runs."""
    g = game("w1in-deed")
    line = "I pick the lock."
    d = {"authorised": [{"verb": "attempt", "args": {"form": "natural"}, "evidence": "I pick the lock", "basis": "explicit", "conf": 0.9}]}
    g.interpreter = IP.ModelProvider(call=stand_in(d))
    seq0 = g.state["seq"]
    r = g.play(line)
    assert r.kind == "turn" and [e["kind"] for e in g.store.events() if e["seq"] > seq0].count("roll") == 1


def test_a_model_threat_on_reported_words_is_only_a_report_in_canon():
    g = game("w1in-rep")
    i = inn(g)
    line = "The miller said he'd burn your inn down."
    d = {"addressees": [{"mention": "you", "id": i, "candidates": [i]}],
         "acts": [{"act": "threaten", "force": "literal", "target": "addressee", "threat_mode": "direct", "conf": 0.95}], "said": line}
    it = IP.interpret(g, line, provider=IP.ModelProvider(call=stand_in(d)))
    assert IP.primary(it).force == "reported" and IP.canon_act(it) == "statement" and IP.effective_act(IP.primary(it)) == "report"


def test_an_unsure_model_reading_shapes_tone_only():
    g = game("w1in-unsure")
    i = inn(g)
    line = "Funny how barns catch fire in a dry summer."
    d = {"addressees": [{"mention": "you", "id": i, "candidates": [i]}],
         "acts": [{"act": "threaten", "force": "literal", "target": "addressee", "threat_mode": "veiled", "conf": 0.55}]}
    it = IP.interpret(g, line, provider=IP.ModelProvider(call=stand_in(d)))
    assert IP.p_act(it) == "threat" and IP.canon_act(it) == "statement"


def test_the_unconfigured_model_never_dials_and_the_rule_reading_is_used():
    g = game("w1in-off")
    it = IP.interpret(g, "You are a disgrace.", provider=IP.ModelProvider())
    assert it.provider == "rule" and any("not configured" in n for n in it.notes)
    assert IP.canon_act(it) == "insult"


def test_fixture_provider_readings_pass_the_same_execution_check():
    """A FixtureProvider reading (a test's gold) goes through cross_check like a model's: a quoted-only deed is demoted by
    validate, a future deed is asked about."""
    g = game("w1in-fx")
    line = "I'll burn the place down."
    fx = Interpretation(line, "", acts=[ActReading("threaten", conf=0.9, threat_mode="direct")], addressees=[Ref("you", inn(g), [inn(g)])],
                        authorised=[Action("attempt", {}, "I'll burn the place down", conf=0.95)])
    it = IP.interpret(g, line, provider=IP.FixtureProvider({line: fx}))
    assert not it.authorised and it.clarification.reason == "speech_or_action"
