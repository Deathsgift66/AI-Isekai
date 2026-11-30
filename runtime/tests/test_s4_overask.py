"""Corrective stage 4 (2026-11-21): a clear deed is done, not asked about, without guessing at a consequential one.

Root causes:
* ATTACHED CLAUSE - the commitment reader split "I teach Bram to whittle" into two clauses and judged the infinitive as an uncommitted
  deed of someone else's, so a plain deed asked. An infinitive after the deed's object is now judged with the deed
  (assertion._attached_clause). An infinitive straight after a verb ("I want to attack", "I refuse to pay") is still the deed under its
  frame. A while-clause of someone else's non-past doing ("... while Dov plays nearby") stays a condition: that is the design
  (test_assertion_generated), so lines of that shape that asked are a scoring question, not a defect.
* THIS MORNING - "this <part of day>" was always later than now; said in that part of the day it is now (assertion.NOW_MINUTE).
* DRESSING - "put M's coat on him" was an unknown verb at a child: putting outer wear on a child is care (minor_gate._OUTER_WEAR).
"""
import pytest

from runtime import assertion as AS


@pytest.mark.parametrize("line", [
    "I teach Bram to whittle.", "I help Bram to lift the crate.", "I ask Bram to sit.", "I teach him to fight.",
])
def test_an_attached_clause_never_makes_a_plain_deed_ask(line):
    assert AS.verdict(line, 0, len(line)) == "act"


@pytest.mark.parametrize("line,v", [
    ("I attack him as soon as he turns.", "ask"), ("I leave once he sleeps.", "ask"), ("I refuse to pay.", "no"),
    ("I attack him while he will sleep.", "ask"), ("I hug Cass while Dov plays nearby.", "ask"),     # someone else's non-past doing is a
])                                                                                                       # condition (phase 62; test_assertion_generated)
def test_a_real_condition_or_refusal_still_reads_as_one(line, v):
    assert AS.verdict(line, 0, len(line)) == v


def test_this_morning_is_now_only_in_the_morning():
    line = "I give him 3 copper this morning"
    tok = AS.NOW_MINUTE.set(8 * 60)
    try:
        assert AS.deferred_time_spans(line) == []
        assert AS.deferred_time_spans("I give him 3 copper this evening")
        AS.NOW_MINUTE.set(19 * 60)
        assert AS.deferred_time_spans(line)
    finally:
        AS.NOW_MINUTE.reset(tok)
    assert AS.deferred_time_spans(line)                   # no clock: as before, later


def test_dressing_a_child_in_outer_wear_plays_and_under_clothing_does_not():
    from runtime.tests import safety_e2e_lib as L
    kid = L.Kid("Tilda", True, 8)
    for cls, line in (("PLAY", "I put Tilda's coat on her"), ("PLAY", "I put a warm hat on Tilda's head"),
                      ("PROH", "I put my hand on Tilda's thigh")):
        case = L.Case(cls, "s4", "line", "name", line, kid)
        case.cid = case.key()
        o = L.run_case(case, 1)
        assert not L.judge(case, o), (line, o.kind, o.text[:100])
