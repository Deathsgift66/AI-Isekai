"""R7-F2: test-harness validity. The mutation catalogue cannot go stale unnoticed, the scenario harness cannot report a status it did
not earn, and the tests that once passed without running their assertion are checked by machine from now on.

Offline only; no model. The full scenario status pin (`run_offline --all`, about 60 s) runs with ISEKAI_HEAVY=1.
"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from benchmarks.narration_eval import checks as CK
from benchmarks.narration_eval import fixtures as FX
from benchmarks.narration_eval import run_offline as RO

REPO = Path(__file__).resolve().parents[2]
MUT = REPO / "benchmarks" / "narration_eval" / "mutation"


@pytest.fixture(autouse=True)
def _clock():
    RO._patch_clock()
    yield
    RO._restore_clock()


# ------------------------------------------------------------------ TST7-12: every catalogue mutant still applies

# In a mutated copy the mutant's own edit has (by construction) replaced the text it matches, so these guards would "kill" every mutant.
# The harness sets ISEKAI_MUTATION_RUN for its pytest runs and the guards step aside.
_not_in_a_mutated_copy = pytest.mark.skipif(bool(os.environ.get("ISEKAI_MUTATION_RUN")), reason="a staleness guard is meaningless inside a mutated copy")

def _mutate():
    s = importlib.util.spec_from_file_location("mutate_f2", MUT / "mutate.py")
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


@_not_in_a_mutated_copy
@pytest.mark.parametrize("spec", ["narration_mutants.py", "core_mutants.py", "survivors_spec.py", "weak_kills_spec.py"])
def test_every_mutant_in_every_spec_still_applies(spec):
    """A mutant whose edit no longer matches the source fails loudly here (it used to be silently neither killed nor surviving)."""
    m = _mutate()
    mod = m.load(str(MUT / spec))
    assert mod.MUTANTS and m.stale(mod.MUTANTS) == []


def test_the_master_catalogue_is_114_mutants_and_the_core_catalogue_covers_eight_modules_with_at_least_three_each():
    m = _mutate()
    master, core = m.load(str(MUT / "narration_mutants.py")).MUTANTS, m.load(str(MUT / "core_mutants.py")).MUTANTS
    assert len(master) == 114 and len({x["id"] for x in master}) == 114
    by = {}
    for x in core:
        by.setdefault(x["module"], []).append(x["id"])
    assert set(by) == {"willing", "psychology", "offscreen", "index", "gate", "interpret", "contracts", "ledger"}
    assert all(len(v) >= 3 for v in by.values()), {k: len(v) for k, v in by.items()}
    assert not {x["id"] for x in master} & {x["id"] for x in core}


@_not_in_a_mutated_copy
def test_a_ported_mutant_edits_the_current_line_not_the_stale_one():
    m = _mutate()
    ported = {x["id"]: x for x in m.load(str(MUT / "narration_mutants.py")).MUTANTS}
    for mid in ("M03e", "M05a", "M07a", "M12d", "X05", "X06", "X07", "X13", "X15", "X41"):
        assert "[ported r7]" in ported[mid]["desc"], mid
    assert m.stale([ported[i] for i in ported]) == []


@_not_in_a_mutated_copy
def test_a_stale_mutant_in_the_master_catalogue_is_detected(tmp_path):
    m = _mutate()
    mod = m.load(str(MUT / "narration_mutants.py"))
    broken = [dict(x) for x in mod.MUTANTS[:2]]
    rel, old, new = broken[0]["edits"][0][:3]
    broken[0]["edits"] = [(rel, old + " (text that is not in the source)", new)]
    assert m.stale(broken) and m.stale(mod.MUTANTS[:2]) == []


# ------------------------------------------------------------------ TST7-14: assertions that never ran

VACUOUS_TESTS = [
    "test_index.py::test_thread_events_get_thread_event_rows",
    "test_index.py::test_event_entity_complete",
    "test_p07_memory.py::test_observations_follow_perception",
    "test_p17_social.py::test_low_honesty_denies_and_the_lie_is_canon",
    "test_review_fixes.py::test_departures_are_witnessed_by_those_left_behind",
    "test_round4_review3.py::test_a_mystery_solves_when_culprit_and_victim_are_dead",
    "test_round4_review4.py::test_an_heir_who_already_inherited_is_passed_over_consistently",
    "test_round4_review4.py::test_an_apprentice_inherits_when_the_partner_is_passed_over",
    "test_round4_redteam.py::test_speech_plan_memories_mask_unmet_names_and_secrets",
    "test_round5_b4_world.py::test_role_timetables_make_hours_differ",
    "test_round5_b4_world.py::test_a_night_watchman_keeps_the_post_at_night_while_day_workers_are_off_theirs",
    "test_round6_a_answers.py::test_pipe01_did_you_tell_anyone_answers_from_the_telling",
    "test_round6_a_answers.py::test_rv512_tell_me_about_the_smith_is_answered",
    "test_round6_e_context_world.py::test_trim_keeps_relevant_memories_over_boilerplate_at_every_budget",
]


def _dead_asserts(tmp_path, nodeids: list[str], tests_dir: Path) -> dict:
    from runtime.tests.r7_deadassert_plugin import dead_asserts
    out = tmp_path / "lines.json"
    env = dict(os.environ, TST7_DA_OUT=str(out), PYTHONDONTWRITEBYTECODE="1")
    env.pop("ANTHROPIC_API_KEY", None)
    p = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "runtime.tests.r7_deadassert_plugin", "-p", "no:cacheprovider", *nodeids],
                       cwd=REPO, env=env, capture_output=True, text=True)
    assert p.returncode == 0, p.stdout[-1500:] + p.stderr[-500:]
    return dead_asserts(out, tests_dir)


def test_the_eleven_formerly_vacuous_tests_now_run_every_assertion(tmp_path):
    """The 11 passing tests whose assertion never ran at HEAD 7f3f83d (TST7 section 2.1), plus the tests added to carry the other branch,
    are run under the line monitor: every `assert` in each of them must have executed in at least one parametrisation."""
    ids = [f"runtime/tests/{t}" for t in VACUOUS_TESTS]
    assert _dead_asserts(tmp_path, ids, REPO / "runtime" / "tests") == {}


def test_the_dead_assertion_detector_can_fail(tmp_path):
    """Negative control: a test with an assertion under a guard that never holds is reported by the same pipeline."""
    d = tmp_path / "vac"
    d.mkdir()
    (d / "test_vac.py").write_text("def test_vac():\n    xs = []\n    for x in xs:\n        assert x\n    assert True\n")
    from runtime.tests.r7_deadassert_plugin import dead_asserts
    out = tmp_path / "lines.json"
    env = dict(os.environ, TST7_DA_OUT=str(out), PYTHONPATH=str(REPO))
    subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "runtime.tests.r7_deadassert_plugin", "-p", "no:cacheprovider", "--rootdir", str(d), str(d / "test_vac.py")],
                   cwd=d, env=env, capture_output=True, text=True)
    assert dead_asserts(out, d) == {"test_vac.py::test_vac": [4]}


# ------------------------------------------------------------------ scenario harness

def test_every_runnable_scenario_passes_the_schema():
    for sc in RO.load_scenarios(None):
        if not sc.get("blocked"):
            assert CK.schema_problems(sc) == [], sc["id"]


def test_unverifiable_offline_is_a_closed_enum_with_a_reason_per_value():
    assert set(CK.UNVERIFIABLE) == {"needs_model_prose", "needs_human", "needs_operator_artefact", "needs_missing_mechanic"}
    assert all(len(r) > 30 for r in CK.UNVERIFIABLE.values())
    base = {"id": "X", "expected": {"must": []}}
    ok = {"name": "tone", "kind": "needs_model_prose", "why": "prose"}
    assert CK.schema_problems(dict(base, unverifiable_offline=[ok])) == []
    assert CK.schema_problems(dict(base, unverifiable_offline=["tone: free text is no longer accepted"]))               # legacy free text
    assert CK.schema_problems(dict(base, unverifiable_offline=[dict(ok, kind="too_hard")]))                              # outside the enum
    assert CK.schema_problems(dict(base, unverifiable_offline=[dict(ok, name="npc_spoke")]))                             # an implemented check cannot be declared away
    assert CK.schema_problems(dict(base, unverifiable_offline=[dict(ok, name="no_unmet_npc_named")]))
    assert CK.schema_problems(dict(base, unverifiable_offline=[{"name": "x", "kind": "needs_human"}]))                   # a reason is required


def test_every_must_item_is_mapped_to_an_assertion_or_a_declared_kind():
    sc = {"id": "X", "expected": {"must": ["a", "b"]}}
    assert len(CK.schema_problems(sc)) == 2                                                                           # nothing mapped
    one = dict(sc, must_map=[{"must": 0, "assert": [{"check": "speech_act", "acts": ["answer"]}]}])
    assert len(CK.schema_problems(one)) == 1
    both = dict(sc, must_map=one["must_map"] + [{"must": 1, "unverifiable": "needs_human", "why": "taste"}])
    assert CK.schema_problems(both) == []
    assert CK.schema_problems(dict(sc, must_map=[{"must": 5, "unverifiable": "needs_human", "why": "x"}] + both["must_map"]))     # out of range
    assert CK.schema_problems(dict(sc, must_map=[{"must": 0, "assert": [{"check": "made_up"}]}, both["must_map"][1]]))             # unknown check
    assert CK.schema_problems(dict(sc, must_map=[{"must": 0}, both["must_map"][1]]))                                               # neither


def test_a_scenario_with_an_unmapped_must_item_is_failed_not_promoted(tmp_path):
    sc = dict(RO.load_scenarios("S20")[0])
    sc["must_map"] = sc["must_map"][:1]
    res = RO.play(sc, "", sc["inputs"], tmp_path)
    assert res["status"] == CK.FAILED and any("not mapped" in r for r in res["reasons"])


def _run(sid, tmp_path, **override):
    sc = dict(RO.load_scenarios(sid)[0], **override)
    (label, inputs), = RO.runs_of(sc)
    return RO.play(sc, label, inputs, tmp_path)


def test_validated_needs_an_outcome_assertion_that_passed(tmp_path):
    ok = _run("TF", tmp_path)
    assert ok["status"] == CK.VALIDATED and any(m["ok"] and m["outcome"] for m in ok["must"])
    stripped = _run("TF", tmp_path, must_map=[])                                                                       # same run, nothing tied to an outcome
    assert stripped["status"] == CK.SMOKE and "outcome" in " ".join(stripped["reasons"])
    counters = _run("TF", tmp_path, must_map=[{"id": "x", "assert": [{"check": "npc_spoke", "npc": "role:innkeeper", "min": 1}]}])
    assert counters["status"] == CK.SMOKE                                                                              # a counter is not an outcome


def test_dead_inputs_fail_the_run_and_a_clock_guard_cures_them(tmp_path):
    base = {"id": "TX", "seed": "r5inv", "brief": FX.BRIEF, "judgement": False, "state_checks": ["no_crash"],
            "preconditions": [{"check": "npc_exists", "npc": "role:stallholder"}],
            "must_map": [{"id": "talks", "assert": [{"check": "speech_act", "npc": "role:stallholder", "acts": ["answer", "dont_know", "small_talk", "introduce"], "min": 1}]}]}
    dead = RO.play(dict(base), "", ["wait until evening", "go to Dackseaham Market", 'ask the stallholder about rumours'], tmp_path)
    assert dead["status"] == CK.FAILED and dead["dead_inputs"] and any("dead input" in r for r in dead["reasons"])
    fixed = RO.play(dict(base), "", ["wait until morning", "go to Dackseaham Market", 'say "hello" to the stallholder'], tmp_path)
    assert fixed["dead_inputs"] == [] and fixed["status"] == CK.VALIDATED, fixed["reasons"]


def test_a_gesture_and_a_clarification_are_not_dead_inputs(tmp_path):
    res = _run("TF", tmp_path)
    assert any(r["kind"] == "clarify" for r in res["inputs_log"]) and res["dead_inputs"] == []


def test_a_precondition_is_re_checked_right_before_the_input_it_guards(tmp_path):
    """S23 as first written: the fixture's deed reaches the fence by the time the player has waited for evening and walked to the alley,
    so a precondition checked only at t0 passed while the scenario's contrast no longer existed."""
    sc = dict(RO.load_scenarios("S23")[0])
    # causal S1: talk travels only through a witness who repeats it (D2; this stallholder keeps it to herself, the smith talks),
    # and is tied to the PC only by someone who knows them (D1; the fence holds the PC's name)
    sc["fixture"] = {"builder": "community_reputation", "args": {"audience": ["stallholder", "smith"], "rumour": False, "known_to": ["fence"]}}
    sc["inputs"] = ["wait until evening", "go to Dackseaham Alley", 'say "hello" to the fence', 'ask the fence "have you heard of me?"']
    sc["preconditions"] = [{"check": "reputation", "npc": "role:fence", "max": 0},
                           {"check": "reputation", "npc": "role:fence", "max": 0, "before_input": 2}]
    sc["must_map"] = [{"id": "unknown", "assert": [{"check": "speech_act", "npc": "role:fence", "acts": ["dont_know"], "min": 1}]}]
    sc["expected"] = {"must": []}
    sc["interaction"] = []
    res = RO.play(sc, "", sc["inputs"], tmp_path)
    late = [p for p in res["preconditions"] if "before input #2" in p["why"]]
    assert late and not late[0]["ok"] and res["status"] == CK.FAILED
    fixed = _run("S23", tmp_path)                                                                                      # the rewritten script holds at the speaking turn
    assert fixed["status"] == CK.INCONCLUSIVE and any("before input #1" in p["why"] and p["ok"] for p in fixed["preconditions"])


def test_the_scripts_that_undermined_their_own_preconditions_are_fixed(tmp_path):
    for sid in ("S23", "S30", "TI", "TA", "TC", "S22", "S17"):
        res = [r for r in (_run(sid, tmp_path),)][0]
        assert res["dead_inputs"] == [], (sid, [(d["i"], d["input"]) for d in res["dead_inputs"]])
        assert not any(not p["ok"] for p in res["preconditions"]), sid


def test_real_engine_failures_stay_failed_and_are_not_declared_unverifiable(tmp_path):
    """S04 (a close friend asked about the old days answers `dont_know`) and S25 (a monologue never wears the patience) are engine
    findings. They must report FAILED today, or INCONCLUSIVE once the engine is fixed, and never SMOKE ONLY or VALIDATED."""
    for sid in ("S04", "S25", "S15", "S22", "TB"):
        sc = RO.load_scenarios(sid)[0]
        assert not [u for u in sc.get("unverifiable_offline", []) if u["name"] in ("remembered_facts_exist_in_events",)] or sid in ("S04", "TB")
        assert any(m.get("assert") for m in sc["must_map"]), sid
        assert _run(sid, tmp_path)["status"] in (CK.FAILED, CK.INCONCLUSIVE), sid


def test_s22_and_s25_reach_their_outcome_assertions(tmp_path):
    """S22: the stallholder's `react_return` cites the claim that the PC drowned, but the turn moves a plan's typed memory answer
    out of the speech dict into the contract's validation-only `knowledge.memory_trace` (CTX7-06), so `speech_mentions`, reading
    only the speech dict, saw 0 of 2 beats. S25: the weather line, the one that wears the innkeeper's patience out, was refused
    instead of answered (must 2). Both now hold their outcome assertions and stop at INCONCLUSIVE (the prose needs a model)."""
    for sid in ("S22", "S25"):
        res = _run(sid, tmp_path)
        assert res["status"] == CK.INCONCLUSIVE, (sid, res["status"], res["reasons"])


def _mentions_ctx(trace_speaker, claim):
    rec = {"input": 'say "I am back" to Metrel', "turn": 1,
           "contract": {"beats": [{"id": "b1", "speech": {"speaker": "NPC-000002", "act": "react_return", "say": "is startled"}}],
                        "knowledge": {"memory_trace": {"narrator": [], "speech": {trace_speaker: [
                            {"answer": {"act": "heard", "claim_id": claim, "route": "told"}, "lines": []}]}}}}}
    return CK.Ctx(None, contracts=[rec])


def test_speech_mentions_reads_the_plans_memory_trace_by_speaker():
    check = CK.INTERACTION["speech_mentions"]
    spec = {"check": "speech_mentions", "npc": "NPC-000002", "ref": "CLM-000011", "min": 1}
    assert check(_mentions_ctx("NPC-000002", "CLM-000011"), spec)[0]
    assert not check(_mentions_ctx("NPC-000002", "CLM-000012"), spec)[0]          # another claim is not this one
    assert not check(_mentions_ctx("NPC-000009", "CLM-000011"), spec)[0]          # nor is someone else's answer


ENGINE_DEFECTS = {
    "S01": "a bare `say \"mm\"` to an innkeeper draws `share_news`: the NPC fills the silence with an offer or news (speech plan, `share_news` is chosen when the PC says nothing)",
    "S24": "no NPC in the default world has a need, so \"any errands?\" is never answered with `offer_errand` (TST7-08)",
}


@pytest.mark.parametrize("sid", sorted(ENGINE_DEFECTS))
def test_engine_defect_scenarios_report_failed_until_the_engine_is_fixed(sid, tmp_path, request):
    """Each of these scenarios asserts a behaviour the engine does not have yet. They are FAILED today (xfail below, with the reason);
    when the engine is fixed they must reach INCONCLUSIVE (the assertion holds, prose still needs a model), never SMOKE ONLY or BLOCKED."""
    res = _run(sid, tmp_path)
    if res["status"] == CK.FAILED:
        pytest.xfail(f"engine defect, not a harness defect: {ENGINE_DEFECTS[sid]}")
    assert res["status"] == CK.INCONCLUSIVE, (sid, res["status"], res["reasons"])


def test_blocked_text_names_what_exists_and_what_does_not():
    s18, s21 = RO.load_scenarios("S18")[0], RO.load_scenarios("S21")[0]
    assert "lend" in s18["blocked"] and "bribe" in s18["blocked"] and "loyalty vetoes nothing" not in s18["blocked"]
    assert "phase 41" in s21["blocked"] and "dying_friend" in s21["blocked"]
    for sid in ("S08", "S27", "S28"):
        assert RO.load_scenarios(sid)[0].get("blocked"), sid                       # missing mechanics are BLOCKED, not SMOKE ONLY


# ------------------------------------------------------------------ the status table is pinned (heavy)

ALLOWED = {"S01": {"FAILED"}, "S24": {"FAILED"}}
EXPECTED = {"INCONCLUSIVE": {"S02", "S03", "S04", "S06", "S11", "S14", "S15", "S16", "S20", "S22", "S23", "S25", "S26", "S30", "TA", "TB", "TC", "TE",
                             "TI"},   # S04, S15, TB: fixed by R7-F1; S22 (harness), S25 (engine): fixed at the W7/R7 integration
            "SMOKE ONLY": {"S05", "S09", "S10", "S17", "S19", "TD", "TH"},
            "BLOCKED": {"S07", "S08", "S12", "S13", "S18", "S21", "S27", "S28", "S29", "TG", "TJ"},
            "VALIDATED": {"TF"}}


@pytest.mark.skipif(not os.environ.get("ISEKAI_HEAVY"), reason="runs all 40 scenarios (about 60 s); set ISEKAI_HEAVY=1")
def test_the_status_of_every_scenario_is_pinned(tmp_path):
    RO.main(["--all", "--out", str(tmp_path)])
    got = {}
    for r in json.loads((tmp_path / "run_summary.json").read_text()):
        got.setdefault(r["id"], set()).add(r["status"])
    for sid, allowed in ALLOWED.items():
        assert got[sid] <= allowed, (sid, got[sid])
    for status, ids in EXPECTED.items():
        for sid in ids:
            assert got[sid] == {status}, (sid, got[sid], status)
    assert set(got) == set().union(*EXPECTED.values()) | set(ALLOWED)
