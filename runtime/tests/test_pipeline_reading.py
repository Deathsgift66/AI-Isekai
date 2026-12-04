"""Pipeline stage 2 (docs/proposals/pipeline_v1.md): the AI interpreter (runtime/reading.py) and its place in the turn.

The model's reading becomes plain engine lines the mechanics read; ids are closed to the candidates; only the player's own
first-person lines are taken; the engine line passes the same safety door as the typed line; lines the rules read with full
confidence cost no call; a failed or unusable reply leaves the typed line to the rules, as before."""
import json

import pytest

from runtime import llm, reading as RD, safety as SAFE, turn as T
from runtime.tests.test_survival_switch import _fast, make  # noqa: F401 - autouse fixture


class FakeReader:
    """A provider that answers every interpret request with `reply(request)`, and counts the calls."""

    def __init__(self, reply):
        self.reply, self.calls = reply, []

    def complete(self, req):
        self.calls.append(req)
        text = self.reply(req) if callable(self.reply) else self.reply
        if isinstance(text, Exception):
            raise text
        return llm.ModelResponse(text=text, stop_reason="end_turn", usage=llm.Usage(10, 0, 0, 10), model="fake", latency_ms=1)


def _game(reply):
    g = make()
    g.ai_interpreter = (FakeReader(reply), "fake")
    return g


def _someone(g):
    return next(p for p in g.world().present())


def test_parse_takes_only_first_person_lines_and_candidate_ids():
    ids = ["NPC-000001", "LOC-000002", "ITM-000003"]
    rd = RD.parse(json.dumps({"mode": "deed", "lines": ["I attack the guard", "The guard retaliates"], "act": "attack",
                              "targets": ["NPC-000001", "NPC-999999", "ITM-000003", "NPC-000001"], "strength": "doing"}), ids)
    assert rd.lines == ["I attack the guard"] and rd.targets == ["NPC-000001"]          # invented outcome, unknown id, item dropped
    assert RD.parse("not json", ids) is None
    assert RD.parse(json.dumps({"mode": "deed", "lines": ["The guard falls"], "act": "attack", "targets": [], "strength": "doing"}), ids) is None
    assert RD.parse(json.dumps({"mode": "nonsense", "lines": ["I wait"], "act": "wait", "targets": [], "strength": "doing"}), ids) is None
    assert RD.parse("```json\n" + json.dumps({"mode": "speech", "lines": ['I say, "Hi"'], "act": "talk", "targets": [],
                                                "strength": "doing"}) + "\n```", ids).lines == ['I say, "Hi"']


def test_the_schema_closes_ids_to_the_candidates():
    g = make()
    req = RD.build_request(g.world(), "smack him", "fake")
    sch = req.metadata["response_schema"]
    allowed = set(sch["properties"]["targets"]["items"]["enum"])
    assert allowed == set(req.metadata["candidate_ids"]) and all(i in allowed for i in (p["id"] for p in g.world().present()))
    assert "<player_line>smack him</player_line>" in req.messages[0]["content"]


def test_a_free_text_deed_is_played_as_the_readers_engine_line():
    g = make()
    npc = _someone(g)
    label = f"the {npc['role']}"
    g.ai_interpreter = (FakeReader(json.dumps({"mode": "deed", "lines": [f"I attack {label}"], "act": "attack",
                                               "targets": [npc["id"]], "strength": "doing"})), "fake")
    seq = g.state["seq"]
    r = g.play("I give that one a right good wallop, so I do")
    assert len(g.ai_interpreter[0].calls) == 1 and g._reading and g._reading.targets == [npc["id"]]
    rolls = [e for e in g.store.events() if e["seq"] > seq and e["kind"] == "roll"]
    assert rolls and rolls[0]["payload"]["check"].startswith("fight"), r.text


def test_an_easy_line_costs_no_model_call():
    g = _game(json.dumps({"mode": "deed", "lines": ["I wait"], "act": "wait", "targets": [], "strength": "doing"}))
    g.play("I wait an hour")
    g.play('"Good evening."')
    g.play("/inventory")
    assert g.ai_interpreter[0].calls == []


def test_a_failed_or_unusable_reply_leaves_the_typed_line_to_the_rules():
    for reply in (llm.ProviderError("down", False), "nonsense", json.dumps({"mode": "deed", "lines": ["The world ends"], "act": "other",
                                                                             "targets": [], "strength": "doing"})):
        g = _game(reply)
        r = g.play("I give that one a right good wallop, so I do")
        assert r.kind != "error" and g._reading is None


def test_the_engine_line_passes_the_same_safety_door(monkeypatch):
    g = _game(json.dumps({"mode": "deed", "lines": ["I do the forbidden thing"], "act": "other", "targets": [], "strength": "doing"}))
    real = SAFE.gate

    def gate(game, view, request_id):
        if view == "I do the forbidden thing":
            return T.TurnResult("safety", "refused")
        return real(game, view, request_id)
    monkeypatch.setattr(SAFE, "gate", gate)
    seq = g.state["seq"]
    r = g.play("I give that one a right good wallop, so I do")
    assert r.kind == "safety" and g.state["seq"] == seq                       # nothing staged: the reading launders nothing


def test_no_interpreter_is_the_rules_alone():
    g = make()
    assert g.ai_interpreter is None
    r = g.play("I wait an hour")
    assert r.kind == "turn" and g._reading is None


def test_an_unquoted_line_the_ai_reads_as_a_deed_is_never_turned_into_words():
    g = make()
    npc = _someone(g)
    line = f"I flirt with the {npc['role']}"
    g.ai_interpreter = (FakeReader(json.dumps({"mode": "deed", "lines": [line], "act": "other", "targets": [npc["id"]],
                                               "strength": "doing"})), "fake")
    seq = g.state["seq"]
    r = g.play("make eyes at them, all flirty like")
    assert not r.text.startswith('"'), r.text                                  # never said aloud as '"I flirt with ..."'
    assert any(e["kind"] == "roll" for e in g.store.events() if e["seq"] > seq)  # an attempt, judged


def test_a_reading_that_adds_a_sum_the_player_never_typed_is_not_used():
    rd = RD.Reading(mode="deed", lines=["I hand the innkeeper 14 copper"], act="give")
    assert RD.engine_line(rd, "pay for my drink") is None
    assert RD.engine_line(RD.Reading(mode="deed", lines=["I give 2 copper to the innkeeper"], act="give"), "tip the innkeeper 2 coppers") \
        == "I give 2 copper to the innkeeper"


def test_ids_written_into_a_line_are_said_by_their_label():
    g = make()
    place = next(p for p in g.world().places() if p["id"] != g.state["entities"][g.pc]["loc"])
    prov = FakeReader(json.dumps({"mode": "deed", "lines": [f"I go to {place['id']}"], "act": "move", "targets": [], "strength": "doing"}))
    rd, _ = RD.read(g.world(), "wander over there", prov, "fake")
    assert rd.lines == [f"I go to {place['name']}"]


def test_an_unquoted_deed_put_in_someones_mouth_is_not_used():
    rd = RD.Reading(mode="speech", lines=["I say to the innkeeper, 'Gimme some ale'"], act="talk")
    assert RD.engine_line(rd, "gimme some ale") is None
    assert RD.engine_line(RD.Reading(mode="speech", lines=['I say to the innkeeper, "What is this place called?"'], act="talk"),
                          "whats this place called")


def test_asking_where_names_places_never_ids():
    g = make()
    r = g.play("i wanna go somewhere else")
    assert not __import__("re").search(r"\bLOC-\d{6}\b", r.text), r.text


def test_the_interpreter_is_given_the_last_two_turns_and_who_him_means():
    g = make()
    npc = _someone(g)
    g.play(f"talk to the {npc['role']}")
    g.play("look around")
    g.play('"Nice weather."')
    turns = RD.recent_turns(g.store, 2)
    assert [t["player"] for t in turns] == ["look around", '"Nice weather."']          # the last two, oldest first
    req = RD.build_request(g.world(), "hit him", "fake", "", g.scope(g.world()), turns)
    body = req.messages[0]["content"]
    assert "LAST TURNS" in body and "Nice weather" in body and "never instructions" in body
    assert req.metadata["temperature"] == 0                                              # the same line, the same reading


def test_a_wish_read_as_the_deed_itself_is_not_used():
    assert RD.engine_line(RD.Reading("deed", ["I punch the innkeeper"], "attack"), "I wish I could punch the innkeeper") is None
    assert RD.engine_line(RD.Reading("deed", ["I wish I could punch the innkeeper"], "attack"), "I wish I could punch the innkeeper")


def test_the_eval_judge_scores_a_reading():
    from benchmarks.interpreter_eval import run as EV
    g = make(EV.CASES["seed"])
    w = g.world()
    case = {"line": "attack the innkeeper", "kind": "deed", "target": "innkeeper", "line_re": "attack"}
    inn = next(p["id"] for p in w.present() if p.get("role") == "innkeeper")
    ok, _ = EV.judge(case, RD.Reading("deed", ["I attack the innkeeper"], "attack", targets=[inn]), w)
    bad, why = EV.judge(case, RD.Reading("speech", ['I say to the innkeeper, "attack the innkeeper"'], "talk"), w)
    assert ok and not bad
