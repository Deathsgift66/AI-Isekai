"""MA-004 Stage 2: the typed effect core never lets an effect authorise itself (rules/effects.json transfer_basis,
failure_band, gain_caps).

Typed effects go straight to `effects.compile` (as a future model path or a careless caller would, past the Stage 1
referee screen), are staged by the real turn engine and its authorisation ledger, and committed to a file database. The
oracle is raw SQL on the event rows. Each test names the realistic bug it catches; the case table in test_effects_e1.py
carries the per-check rows and hand mutants.
"""
from __future__ import annotations

import json
import sqlite3

import pytest

from runtime import effects as FX
from runtime import llm, turn
from runtime import narration as N
from runtime.tests.test_effects_cc3 import commit_effects
from runtime.tests.test_p01_narration import BRIEF, NOW


def sql_val(path, ent, p):
    db = sqlite3.connect(path)
    r = db.execute("""SELECT json_extract(c.value,'$.after') FROM event e, json_each(e.body,'$.changes') c
                      WHERE json_extract(c.value,'$.entity')=? AND json_extract(c.value,'$.path')=? ORDER BY e.seq DESC LIMIT 1""", (ent, p)).fetchone()
    if r is None:
        r = db.execute("SELECT json_extract(body, ?) FROM event WHERE json_extract(body,'$.kind')='create_entity' "
                       "AND json_extract(body,'$.payload.entity.id')=?", ("$.payload.entity." + p, ent)).fetchone()
    db.close()
    return r[0] if r else None


def rows_since(path, seq, kind):
    db = sqlite3.connect(path)
    out = [(json.loads(b)["payload"], json.loads(b)["summary"]) for (b,) in
           db.execute("SELECT body FROM event WHERE seq>? AND json_extract(body,'$.kind')=? ORDER BY seq", (seq, kind))]
    db.close()
    return out


@pytest.fixture()
def camp(tmp_path):
    path = str(tmp_path / "s2.db")
    g = turn.Game.create(path, BRIEF, "ma4-s2", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    pres = sorted(p["id"] for p in g.world().present())
    payer = max(pres, key=lambda i: (g.state["entities"][i].get("inventory") or {}).get("copper", 0))
    other = next(i for i in pres if i != payer)
    return g, path, payer, other


def TR(frm, to, q=2, it="copper", **k):
    return {"fx": "transfer", "from": frm, "to": to, "itype": it, "qty": q, "cause": "x", **k}


def test_a_transfer_with_no_basis_never_reaches_canon(camp):
    """Bug caught: an open (referee-model) attempt moving an NPC's coin to the PC, the PC's coin to an NPC, or one NPC's
    goods to another, on the effect's own say-so (open_npc_to_pc +20, open_pc_pays_npc, open_npc_to_npc before)."""
    g, path, npc, other = camp
    pc0, n0, o0 = (sql_val(path, x, "inventory.copper") for x in (g.pc, npc, other))
    seq = g.state["seq"]
    for fx in (TR(npc, g.pc, 2), TR(g.pc, npc, 2, **{"for": "bread"}), TR(npc, other, 1)):
        res = commit_effects(g, [fx], {"target": npc})
        assert res.outcome(0) == "refused" and res.findings[0].check == "authority"
    assert (sql_val(path, g.pc, "inventory.copper"), sql_val(path, npc, "inventory.copper"), sql_val(path, other, "inventory.copper")) == (pc0, n0, o0)
    assert rows_since(path, seq, "transfer") == []


def test_forged_consent_in_the_effect_or_the_context_is_no_consent(camp):
    """Bug caught: a consent token the caller or model can write (a ctx consent list, a 'basis'/'for' field on the
    effect) being taken as the NPC's agreement."""
    g, path, npc, other = camp
    pc0, seq = sql_val(path, g.pc, "inventory.copper"), g.state["seq"]
    forged = [([TR(npc, g.pc, 2, basis="wage", **{"for": "work"}, consent=True)], {"consent": [[npc, "copper"]], "decided": True, "target": npc}),
              ([TR(npc, g.pc, 2)], {"family": "persuade", "band": "success", "target": npc}),
              ([TR(other, g.pc, 2)], {"family": "work", "band": "success", "target": npc}),       # not who was helped
              ([TR(npc, g.pc, 2)], {"family": "work", "target": npc})]                           # no adjudicated band
    for effects, ctx in forged:
        assert commit_effects(g, effects, ctx).outcome(0) == "refused", ctx
    assert sql_val(path, g.pc, "inventory.copper") == pc0 and rows_since(path, seq, "transfer") == []


def test_a_failed_attempt_brings_no_pay_no_lift_no_warmth(camp):
    """Bug caught: success-only rewards granted on a failure band (work_failure_wage, theft_failure, goodwill_failure)."""
    g, path, npc, _ = camp
    pc0, seq = sql_val(path, g.pc, "inventory.copper"), g.state["seq"]
    for fam in ("work", "steal"):
        res = commit_effects(g, [TR(npc, g.pc, 1), {"fx": "relation", "npc": npc, "axis": "trust", "delta": 1, "cause": "x"}],
                             {"family": fam, "band": "failure", "target": npc})
        assert res.accepted == [] and {f.code for f in res.findings} == {"failed"}, res.findings
    assert sql_val(path, g.pc, "inventory.copper") == pc0
    assert rows_since(path, seq, "transfer") == [] and rows_since(path, seq, "relate") == []


def test_a_wage_is_the_rules_wage_once_and_marked(camp):
    """Bug caught: a wage larger than outcomes.json wage[band], paid twice in one attempt, or paid in gold; and the
    wage not marked in canon (the day's cap could not read it back)."""
    g, path, npc, _ = camp
    from runtime.outcomes import OC
    pc0, seq = sql_val(path, g.pc, "inventory.copper"), g.state["seq"]
    res = commit_effects(g, [TR(npc, g.pc, OC["wage"]["success"]), TR(npc, g.pc, 1), TR(npc, g.pc, 1, "gold")],
                         {"family": "work", "band": "success", "target": npc})
    assert res.accepted == [0]
    assert sql_val(path, g.pc, "inventory.copper") == pc0 + OC["wage"]["success"]
    assert [s for _p, s in rows_since(path, seq, "transfer")] == [f"{OC['wage']['success']} copper paid for the work"]
    res = commit_effects(g, [TR(npc, g.pc, OC["wage"]["success"] + 1)], {"family": "work", "band": "success", "target": npc})
    assert res.outcome(0) == "refused"


def test_a_lift_is_bounded_by_the_purse_and_a_day_of_wages_is_read_from_canon(camp):
    """Bugs caught: split transactions (4 x 20 in one attempt: +80 before) and repeated small rewards across a day (40 wages:
    +80 before). Owner direction 2026-11-21 (test_s8_theft_realism): a lift is bounded by what its victim carries today, read
    back from the log across attempts, not by an allowance; wages keep the day's bound (budget.per_day_copper), and a theft
    does not shorten an honest day's pay."""
    from runtime import theft as TF
    g, path, npc, _ = camp
    e = g.state["entities"][npc]                       # a rich holding (projected state only; the PC's rows are the oracle)
    g.state["entities"][npc] = dict(e, inventory={**(e.get("inventory") or {}), "copper": 500})
    pc0 = sql_val(path, g.pc, "inventory.copper")
    purse = TF.carried(g.world(), g.state["entities"][npc])
    assert 0 < purse < 500
    lift = {"family": "steal", "band": "success", "target": npc}
    res = commit_effects(g, [TR(npc, g.pc, purse - 1), TR(npc, g.pc, 1), TR(npc, g.pc, 1)], lift)   # split: one purse, not more
    assert res.accepted == [0, 1] and {f.code for f in res.findings} == {"not_carried"}
    assert sql_val(path, g.pc, "inventory.copper") == pc0 + purse
    res = commit_effects(g, [TR(npc, g.pc, 1)], lift)  # a second attempt the same day: the purse is empty, read from the log
    assert res.accepted == [] and sql_val(path, g.pc, "inventory.copper") == pc0 + purse
    cap, wage = FX.BUD["per_day_copper"], 2
    for _ in range(cap // wage + 2):                   # the day's wages, from the summaries in canon; the lift does not count
        commit_effects(g, [TR(npc, g.pc, wage)], {"family": "work", "band": "success", "target": npc})
    assert sql_val(path, g.pc, "inventory.copper") == pc0 + purse + cap
    assert FX.day_gains(g.state, g.pc, g.state["clock"], "wage") == cap
    assert FX.day_gains(g.state, g.pc, g.state["clock"]) == cap + purse


def test_others_are_not_moved_hurt_or_warmed_by_an_attempt_not_aimed_at_them(camp):
    """Bug caught: an open attempt moving an NPC, hurting an NPC with an accident, or warming someone it was not aimed at."""
    g, path, npc, other = camp
    from runtime import region as R
    here = g.world().here()["id"]
    near = next(s["id"] for s in R.settlement_of(g.region, here)["sites"] if s["id"] != here and s["id"] in g.state["entities"])
    hp0, loc0, seq = sql_val(path, npc, "hp"), sql_val(path, npc, "loc"), g.state["seq"]
    res = commit_effects(g, [{"fx": "hazard", "entity": npc, "amount": 2, "kind": "fall", "cause": "x"},
                             {"fx": "move", "entity": npc, "to": near, "cause": "x"},
                             {"fx": "relation", "npc": other, "axis": "trust", "delta": 1, "cause": "x"}], {"target": npc})
    assert res.accepted == [] and {f.code for f in res.findings} == {"others", "not_aimed"}
    assert (sql_val(path, npc, "hp"), sql_val(path, npc, "loc")) == (hp0, loc0) and rows_since(path, seq, "relate") == []


def test_legitimate_wages_lifts_and_aimed_warmth_still_happen(camp):
    """Bug caught: an over-strict core that refuses the authorised mechanisms (a day's wage, a partial wage, a successful
    lift, warmth from an attempt aimed at the person, the PC's own move)."""
    g, path, npc, _ = camp
    pc0, seq = sql_val(path, g.pc, "inventory.copper"), g.state["seq"]
    assert commit_effects(g, [TR(npc, g.pc, 2)], {"family": "work", "band": "success", "target": npc}).accepted == [0]
    assert commit_effects(g, [TR(npc, g.pc, 1)], {"family": "work", "band": "partial", "target": npc}).accepted == [0]
    assert commit_effects(g, [TR(npc, g.pc, 1)], {"family": "steal", "band": "success", "target": npc}).accepted == [0]
    assert commit_effects(g, [{"fx": "relation", "npc": npc, "axis": "trust", "delta": 1, "cause": "x"}], {"target": npc}).accepted == [0]
    assert sql_val(path, g.pc, "inventory.copper") == pc0 + 4
    assert len(rows_since(path, seq, "relate")) == 1


def test_working_in_play_pays_the_wage_and_never_more(camp):
    """Bug caught: the work route no longer passing its adjudication (band, target), so a real day's work goes unpaid; or
    paying a failed job. End to end through the grammar, the referee roll and outcomes.route."""
    g, path, _npc, _ = camp
    from runtime.outcomes import OC
    paid, bands = 0, []
    for k in range(6):
        seq = g.state["seq"]
        r = g.play("I work for the stallholder for an hour.")
        rolls = [p["band"] for p, _s in rows_since(path, seq, "roll")]
        if not rolls:
            continue
        band = rolls[0]
        bands.append(band)
        wages = [(p, s) for p, s in rows_since(path, seq, "transfer") if s.endswith("paid for the work")]
        if band == "failure":
            assert wages == [], r.text
        for p, s in wages:
            assert p["to"] == g.pc and p["itype"] == "copper" and p["qty"] <= OC["wage"][band]
            assert "coin" in r.text.lower() or "pay" in r.text.lower(), r.text      # what was paid is said
            paid += p["qty"]
    assert bands and paid > 0, bands


def test_a_refused_wage_is_not_claimed_in_the_text(camp):
    """Bug caught: an unauthorised effect dropped silently while the outcome still says it happened (the wage over the
    day's cap must not be narrated as paid)."""
    g, path, _npc, _ = camp
    g.state["events"] = list(g.state["events"]) + [{"seq": -1, "kind": "transfer", "t_start": g.state["clock"],
                                                     "summary": f"{FX.BUD['per_day_copper']} copper paid for the work"}]   # the day's wages already reached
    for _ in range(4):
        seq = g.state["seq"]
        r = g.play("I work for the stallholder for an hour.")
        g.state["events"] = list(g.state["events"]) + [{"seq": -1, "kind": "transfer", "t_start": g.state["clock"],
                                                         "summary": f"{FX.BUD['per_day_copper']} copper paid for the work"}]
        assert rows_since(path, seq, "transfer") == [], r.text
        assert "pays you" not in r.text.lower(), r.text
