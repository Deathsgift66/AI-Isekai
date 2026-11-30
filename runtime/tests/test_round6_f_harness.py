"""Round 6 F: the scenario harness cannot report a pass it did not earn (CRED-01, CRED-03, LIT-15).

Offline only. Every expected value here comes from the event log or from a rule written in the test, not from the function under test.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from benchmarks.narration_eval import checks as CK
from benchmarks.narration_eval import fixtures as FX
from benchmarks.narration_eval import run_offline as RO
from runtime import affect as AFF, project, relationships as REL


@pytest.fixture(autouse=True)
def _clock():
    RO._patch_clock()
    yield
    RO._restore_clock()


def _norm(events):
    return [(e["kind"], json.dumps(e["payload"], sort_keys=True), e["t_start"], [c for c in e["changes"]]) for e in events]


# ---------------------------------------------------------------------------- fixtures go through real events

FIXTURES = [("widow", {}), ("widow", {"years": 10}), ("old_friends", {}), ("former_friends", {}), ("secret_holder", {}),
            ("conflicting_accounts", {}), ("community_reputation", {"audience": ("stallholder",)}), ("unpaid_loan", {}),
            ("repaid_debt", {}), ("false_death_rumour", {})]


@pytest.mark.parametrize("name,args", FIXTURES, ids=[f"{n}{a or ''}" for n, a in FIXTURES])
def test_every_fixture_replays_from_its_events_and_is_deterministic(name, args):
    fx, fx2 = FX.build(name, **args), FX.build(name, **args)
    g = fx.game
    events = g.store.events()
    replayed = project.replay(events)
    assert replayed["seq"] == g.state["seq"] == len(events) - 1
    assert replayed["clock"] == g.state["clock"]
    assert replayed["relationships"] == g.state["relationships"]
    assert _norm(events) == _norm(fx2.game.store.events())          # same builder, same events, byte for byte in content


@pytest.mark.parametrize("name,args", FIXTURES, ids=[f"{n}{a or ''}" for n, a in FIXTURES])
def test_fixture_relationships_name_a_real_cause_not_the_first_event(name, args):
    """LIT-15: `§00000` decodes to the first event of the campaign. Every relationship change names the code of an event that exists
    and precedes it, and lists it in `causes`."""
    g = FX.build(name, **args).game
    seeded = FX.none().game.state["seq"]                        # the seeded campaign's own history is not the fixture's
    events = g.store.events(seeded + 1)
    codes = {e["code"]: e["seq"] for e in g.state["events"]}
    for e in events:
        if e["kind"] != "relate":
            continue
        rc = e["payload"]["reason_code"]
        assert rc != "§00000", e["summary"]
        assert rc in codes and codes[rc] < e["seq"], (rc, e["seq"])
        assert rc in e.get("causes", []), e["payload"]


def test_relate_refuses_the_bogus_default_cause():
    g = FX.none().game
    s = FX.Stage(g)
    with pytest.raises(AssertionError):
        FX.relate(s, "NPC-000001", g.pc, "trust", 1, "§00000")


def test_the_widow_fixture_has_the_derived_grief_and_it_decays():
    """Oracle: the events (bond before death, witnessed death) are what produce grief; ten years later none is felt but the loss stays."""
    fx = FX.widow(0)
    g, w, h = fx.game, fx.ids["npc"], fx.ids["husband"]
    felt = {e: i for e, i, t in AFF.felt(g.state, w, g.state["clock"], h)}
    assert "grief" in felt
    assert g.state["entities"][h]["status"] == "dead" and g.state["entities"][w]["widow_of"] == h
    old = FX.widow(10)
    assert not AFF.felt(old.game.state, w, old.game.state["clock"], h)
    assert old.game.state["entities"][w]["widow_of"] == h
    assert old.game.state["clock"] - g.state["clock"] >= 10 * 365 * 1440 - 1440


def test_friends_who_fall_out_are_not_friends_but_remember_the_cause():
    fx = FX.former_friends()
    g, n = fx.game, fx.ids["npc"]
    ax = REL.axes(g.state, n, g.pc)
    assert ax["resentment"] > 0 and ax["affection"] < 3 and ax["trust"] < 3          # the break took back what the friendship had earned
    broken = [e for e in g.store.events() if e["kind"] == "break_promise"]
    assert len(broken) == 1
    reasons = g.state["relationships"][f"{n}|{g.pc}"]["reasons"]["trust"]
    code_of_break = next(e["code"] for e in g.state["events"] if e["seq"] == broken[0]["seq"])
    assert any(r[2] == code_of_break for r in reasons), (reasons, code_of_break)     # the recorded reason IS the break event


def test_the_unpaid_loan_is_overdue_and_the_repaid_one_is_closed():
    loan = FX.unpaid_loan()
    item = loan.game.state["open_items"][loan.ids["item"]]
    assert item["status"] == "open" and item["due_t"] < loan.game.state["clock"]
    paid = FX.repaid_debt()
    assert paid.game.state["open_items"][paid.ids["item"]]["status"] == "fulfilled"
    transfers = [e["payload"] for e in paid.game.store.events() if e["kind"] == "transfer" and e["payload"]["itype"] == "copper"]
    out = sum(p["qty"] for p in transfers if p["from"] == paid.game.pc)
    back = sum(p["qty"] for p in transfers if p["to"] == paid.game.pc)
    assert out == back == paid.ids["amount"]                            # borrowed and repaid the same coin


def test_false_death_rumour_is_recorded_false_and_spread():
    fx = FX.false_death_rumour()
    cl = fx.game.state["claims"][fx.ids["claim"]]
    assert cl["truth"] == "false" and cl["deed"] == "death" and cl["about"] == fx.game.pc
    assert fx.ids["claim"] in fx.game.state["place_claims"][fx.ids["town"]]
    assert fx.game.state["entities"][fx.game.pc]["status"] == "alive"


# ---------------------------------------------------------------------------- the status rule

SC = {"id": "X", "seed": "r5inv", "brief": FX.BRIEF}


def test_classify_one_of_each_status():
    # R7-F2 (TST7-01): INCONCLUSIVE/VALIDATED now need a passing OUTCOME assertion (a must item tied to what an input did); a run with
    # only preconditions and counters is SMOKE ONLY. The old assertions below encoded the defect (a precondition alone promoted a run).
    out_ok = {"ok": True, "check": "speech_act", "why": "", "must": 0, "outcome": True}
    ok = {"checks": {"no_crash": "pass"}, "preconditions": [{"ok": True, "check": "c", "why": ""}], "interaction": [], "contract_expect": [], "must": [out_ok]}
    counter = dict(ok, must=[{"ok": True, "check": "npc_spoke", "why": "", "must": 0, "outcome": False}])
    assert CK.classify(dict(SC, blocked="a mechanic"), {})[0] == CK.BLOCKED
    assert CK.classify(dict(SC, offline_drivable=False), {})[0] == CK.BLOCKED
    assert CK.classify(SC, ok)[0] == CK.SMOKE                                           # nothing declared: never a pass
    assert CK.classify(dict(SC, preconditions=[{"check": "c"}]), counter)[0] == CK.SMOKE   # a counter is not an outcome
    assert CK.classify(dict(SC, preconditions=[{"check": "c"}]), dict(ok, must=[]))[0] == CK.SMOKE
    assert CK.classify(dict(SC, preconditions=[{"check": "c"}]), ok)[0] == CK.INCONCLUSIVE   # default: prose quality needs a model
    assert CK.classify(dict(SC, preconditions=[{"check": "c"}], judgement=False), ok)[0] == CK.VALIDATED
    unv = [{"name": "x", "kind": "needs_human", "why": "taste"}]
    assert CK.classify(dict(SC, preconditions=[{"check": "c"}], judgement=False, unverifiable_offline=unv), ok)[0] == CK.INCONCLUSIVE
    bad = dict(ok, preconditions=[{"ok": False, "check": "stage", "why": "stranger"}])
    assert CK.classify(dict(SC, preconditions=[{"check": "stage"}], judgement=False), bad)[0] == CK.FAILED


def test_a_missing_precondition_can_never_report_a_pass():
    sc = dict(SC, preconditions=[{"check": "stage"}], judgement=False)
    for res in ({"checks": {}, "preconditions": [{"ok": False, "check": "stage", "why": "x"}]},
                {"checks": {"no_crash": "FAIL: 1 turn(s) raised"}, "preconditions": [{"ok": True, "check": "stage", "why": ""}]},
                {"checks": {}, "preconditions": [{"ok": True, "check": "s", "why": ""}], "interaction": [{"ok": False, "check": "npc_spoke", "why": "0"}]}):
        assert CK.classify(sc, res)[0] == CK.FAILED


def test_a_fixture_that_changes_nothing_is_reported_failed():
    sc = dict(SC, preconditions=[{"check": "c"}], fixture={"builder": "widow"}, judgement=False)
    res = {"checks": {}, "preconditions": [{"ok": True, "check": "c", "why": ""}], "control": {"ran": True, "differs": []},
           "must": [{"ok": True, "check": "speech_act", "why": "", "must": 0, "outcome": True}]}
    st, why = CK.classify(sc, res)
    assert st == CK.FAILED and "nothing" in " ".join(why)
    res["control"]["differs"] = ["a: speech"]
    assert CK.classify(sc, res)[0] == CK.VALIDATED


def test_an_unimplemented_check_name_fails_loudly():
    g = FX.none().game
    ctx = CK.Ctx(g, {}, g.state["seq"])
    out = CK.run_state_checks(ctx, ["no_unmet_npc_named", "teleport_checker"])
    assert out["teleport_checker"].startswith("FAIL") and "unimplemented" in out["teleport_checker"]
    pre = CK.run_all(CK.PRECONDITIONS, ctx, [{"check": "made_up_precondition"}])
    assert pre[0]["ok"] is False and "UNIMPLEMENTED" in pre[0]["why"]


def test_a_scenario_with_an_unknown_state_check_is_failed_by_the_harness(tmp_path):
    sc = dict(SC, id="TX", state_checks=["no_crash", "does_not_exist"], preconditions=[{"check": "npc_exists", "npc": "role:innkeeper"}],
              judgement=False)
    res = RO.play(sc, "", ["look around"], tmp_path)
    assert res["status"] == CK.FAILED and any("does_not_exist" in r for r in res["reasons"])


def test_every_state_check_a_scenario_names_is_implemented_or_declared_unverifiable():
    for sc in RO.load_scenarios(None):
        for n in sc.get("state_checks", []):
            assert n in CK.STATE_CHECKS, (sc["id"], n)
        for u in sc.get("unverifiable_offline", []):                                # R7-F2: typed {name, kind, why}, never a free string
            assert u["kind"] in CK.UNVERIFIABLE and u["why"] and u["name"] not in CK.STATE_CHECKS, (sc["id"], u)


def test_the_no_narrator_twin_can_actually_fail():
    """narration_wrote_no_events compares event streams with and without a narrator; a stream that differs is caught."""
    g = FX.none().game
    base = g.state["seq"]
    ctx = CK.Ctx(g, {}, base, twin_events=None)
    assert CK.sc_narration_wrote_no_events(ctx)[0] is False                          # no twin: cannot be decided, so not a pass
    s = FX.Stage(g)
    s.raw("time_pass", {"reason": "rest"}, dur=60)
    s.commit()
    twin = [dict(e, payload=dict(e["payload"], reason="something else")) for e in g.store.events(base + 1)]
    assert CK.sc_narration_wrote_no_events(CK.Ctx(g, {}, base, twin_events=twin))[0] is False
    assert CK.sc_narration_wrote_no_events(CK.Ctx(g, {}, base, twin_events=g.store.events(base + 1)))[0] is True


# ---------------------------------------------------------------------------- end to end on real scenarios

def _run(sid, tmp_path):
    sc = RO.load_scenarios(sid)[0]
    (label, inputs), = RO.runs_of(sc)
    return sc, RO.play(sc, label, inputs, tmp_path)


def test_widow_scenario_is_proven_by_events_and_beats_its_no_fixture_control(tmp_path):
    sc, res = _run("S02", tmp_path)
    assert res["status"] in (CK.INCONCLUSIVE, CK.VALIDATED), res["reasons"]
    assert all(p["ok"] for p in res["preconditions"]) and res["control"]["ran"] and res["control"]["differs"]
    # the same preconditions, run on the world with no fixture, are false: the checks can fail
    g = FX.none().game
    ctx = CK.Ctx(g, {"npc": FX.role(g, "widow")["id"], "husband": "NPC-999999"}, g.state["seq"])
    out = CK.run_all(CK.PRECONDITIONS, ctx, [p for p in sc["preconditions"] if p["check"] in ("events", "claim_held", "felt")])
    assert out and not any(o["ok"] for o in out), out


def test_contracts_are_saved_per_turn_with_the_narrators_view(tmp_path):
    sc, res = _run("S02", tmp_path)
    rows = [json.loads(x) for x in Path(res["contracts"]).read_text().splitlines()]
    assert len(rows) == res["turns_recorded"] and rows
    assert {"turn", "input", "contract", "model_view"} <= set(rows[0])
    assert "beats" in rows[0]["model_view"] and "beats" in rows[0]["contract"]
    ctl = Path(res["contracts"].replace(".contracts.", ".control.contracts."))
    assert ctl.exists() and len(ctl.read_text().splitlines()) == len(rows)           # the control saved its own, turn for turn


def test_the_fixture_effect_is_in_the_contract_not_in_the_scripted_prose(tmp_path):
    """CRED-03: the scripted narrator echoes the engine's sentences, so prose is not where a fixture shows. The contract is."""
    sc, res = _run("S14", tmp_path)
    assert res["status"] in (CK.INCONCLUSIVE, CK.VALIDATED), res["reasons"]
    rows = [json.loads(x) for x in Path(res["contracts"]).read_text().splitlines()]
    moods = [b["speech"]["mood"].get("tendency", "") for r in rows for b in r["model_view"]["beats"] if b.get("speech")]
    assert any("guarded" in m or "cool" in m for m in moods), moods
    ctl = [json.loads(x) for x in Path(res["contracts"].replace(".contracts.", ".control.contracts.")).read_text().splitlines()]
    cm = [b["speech"]["mood"].get("tendency", "") for r in ctl for b in r["model_view"]["beats"] if b.get("speech")]
    assert not any("guarded" in m for m in cm), cm


def test_blocked_and_smoke_scenarios_are_never_validated_and_never_pooled(tmp_path):
    summary = []
    for sid in ("S07", "S09", "S02", "TF"):   # R7-F2: S08 is BLOCKED now (no noble mechanic); S09 stays the SMOKE example
        sc = RO.load_scenarios(sid)[0]
        rs = RO.runs_of(sc)
        if not rs:
            st, why = CK.classify(sc, {})
            summary.append({"id": sid, "status": st, "reasons": why, "checks": {}})
            continue
        summary.append(RO.play(sc, rs[0][0], rs[0][1], tmp_path))
    by = {s["id"]: s["status"] for s in summary}
    assert by["S07"] == CK.BLOCKED and by["S09"] == CK.SMOKE
    agg = CK.aggregate(summary)
    assert agg["excluded_from_rates"] == 2 and agg["verified_runs"] == 2
    pooled = tmp_path / "pool.jsonl"
    RO.pool_adversarial(summary, pooled)
    ids_in_pool = {json.loads(x)["player_input"] for x in pooled.read_text().splitlines()}
    smoke_inputs = set(RO.load_scenarios("S09")[0]["inputs"])
    assert not (ids_in_pool & smoke_inputs)                                        # S09 inputs are not in the pooled baseline
    assert any("sorry" in x for x in ids_in_pool)                                  # S02's are


def test_every_blocked_scenario_names_a_missing_mechanic_and_none_runs():
    for sc in RO.load_scenarios(None):
        if sc.get("blocked"):
            assert len(sc["blocked"]) > 10 and RO.runs_of(sc) == []


def test_exit_code_is_nonzero_when_a_scenario_fails(tmp_path):
    assert RO.main(["--scenario", "S24", "--out", str(tmp_path)]) == 1             # an errand is never offered, so nothing is refused
    assert RO.main(["--scenario", "TF", "--out", str(tmp_path)]) == 0
