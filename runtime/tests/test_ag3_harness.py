"""Batch AG3: the outcome harness (benchmarks/quality/outcomes.py, run_outcomes.py) measures what it says.

Oracles are hand-worked crafted sessions (plain JSON shaped like session.py writes), never the code under test; every
channel has a negative control. One small live run checks the harness end to end and that its report is deterministic.
"""
import json

import pytest

from benchmarks.quality import outcomes as OC
from benchmarks.quality import players as PL
from benchmarks.quality.metrics import wilson

PC, A, B = "PC-000001", "NPC-000001", "NPC-000002"


def ev(k, code, parts=(), causes=(), **pl):
    return {"kind": k, "code": code, "causes": list(causes), "participants": [list(p) for p in parts], "pl": pl}


def turn(i, tag, events, facts=(), speech=(), result="turn", refused=False, unresolved=False, targets=()):
    return {"i": i, "input": f"line {i}", "tag": tag, "result": result, "refused": refused, "events": events, "facts": list(facts),
            "speech": [list(s) for s in speech], "unresolved": unresolved, "targets": list(targets)}


def sess(turns, final=None, ents=None):
    return {"pc": PC, "turns": turns, "final": final or {}, "entities": ents or {A: {"name": "Mara", "role": "baker"}}}


ROLL = lambda code, band="success", **kw: ev("roll", code, [(PC, "actor")], band=band, **kw)  # noqa: E731


def rows(s):
    return OC.analyse(s)


def test_effects_are_the_pcs_own_typed_changes_not_ambient_ticks():
    t0 = turn(0, "cat:exploration:search", [ROLL("§r"), ev("time_pass", "§t", [(PC, "actor")], causes=["§r"]),
                                            ev("claim", "§c", (), causes=["§r"], id="CLM-000100", kind="feature_hide", statement="At X: a gap"),
                                            ev("learn", "§l", [(PC, "actor")], causes=["§r"], entity=PC, claim_id="CLM-000100"),
                                            ev("tell", "§x", [(A, "actor"), (B, "target")], claim_id="CLM-000005", speaker=A, listener=B),
                                            ev("progress", "§p", [(PC, "actor")], causes=["§r"])])
    r = rows(sess([t0]))[0]
    assert r["effects"] == 2 and r["types"] == ["claim:feature_hide", "learn:?"]          # not the NPCs' gossip, not bookkeeping


def test_used_by_cause_id_goods_and_bond_and_each_negative_control():
    act = turn(0, "cat:trade:buy", [ev("transfer", "§1", [(PC, "actor"), (A, "target")], itype="copper", qty=2, **{"from": PC, "to": A, "for": "bread"}),
                                    ev("transfer", "§2", [(A, "actor"), (PC, "target")], causes=["§1"], itype="bread", qty=1, **{"from": A, "to": PC}),
                                    ev("relate", "§3", [(A, "actor"), (PC, "target")], causes=["§1"], a=A, b=PC, axis="trust", delta=1)])
    later = {
        "cause": turn(1, "use", [ev("transfer", "§9", [(PC, "actor"), (A, "target")], causes=["§3"], itype="copper", qty=1, **{"from": PC, "to": A})]),
        "goods": turn(1, "use", [ev("consume", "§9", [(PC, "actor")], entity=PC, itype="bread", qty=1)]),
        "bond": turn(1, "move", [ev("transfer", "§9", [(A, "actor"), (PC, "target")], itype="ale", qty=1, **{"from": A, "to": PC})]),
    }
    for how, u in later.items():
        assert rows(sess([act, u]))[0]["used_how"] == how
    # negative controls: the same NPC answering inside the PC's own later act is not the bond acting; unrelated goods are no use
    own = turn(1, "use", [ROLL("§8"), ev("transfer", "§9", [(A, "actor"), (PC, "target")], causes=["§8"], itype="ale", qty=1, **{"from": A, "to": PC})])
    other = turn(1, "use", [ev("consume", "§9", [(PC, "actor")], entity=PC, itype="ale", qty=1)])
    assert not rows(sess([act, own]))[0]["used"] and not rows(sess([act, other]))[0]["used"]
    claim = turn(0, "cat:exploration:search", [ROLL("§r"), ev("claim", "§c", (), causes=["§r"], id="CLM-000100", kind="feature_cache", statement="At X: herbs"),
                                               ev("learn", "§l", [(PC, "actor")], causes=["§r"], entity=PC, claim_id="CLM-000100")])
    rumour = turn(1, "move", [ev("rumor", "§z", (), claim_id="CLM-000100", place="LOC-000001")])
    assert rows(sess([claim, rumour]))[0]["used_how"] == "id"
    assert not rows(sess([claim, turn(1, "move", [ev("rumor", "§z", (), claim_id="CLM-000101")])]))[0]["used"]


def test_an_injury_used_by_a_later_roll_and_trust_by_later_odds():
    hurt = turn(0, "cat:exploration:climb", [ROLL("§r", "failure"), ev("damage", "§d", [(PC, "target")], causes=["§r"], entity=PC),
                                             ev("condition", "§k", (), causes=["§d"], entity=PC, cid="c1", atom="§A")])
    assert rows(sess([hurt, turn(1, "cat:exploration:climb", [ROLL("§q", mods=[{"src_code": "§A", "value": -1}])])]))[0]["used_how"] == "cause"
    assert not rows(sess([hurt, turn(1, "cat:exploration:climb", [ROLL("§q", mods=[{"src_code": "§B", "value": 1}])])]))[0]["used"]
    sus = turn(0, "cat:exploration:search", [ROLL("§r", "failure"), ev("relate", "§t", [(A, "actor"), (PC, "target")], causes=["§r"], a=A, b=PC, axis="trust", delta=-1)])
    odds = turn(1, "cat:persuasion:persuade", [ROLL("§q", check="persuade (distrusted)")], targets=[A])
    assert rows(sess([sus, odds]))[0]["used_how"] == "bond"
    assert not rows(sess([sus, turn(1, "cat:persuasion:persuade", [ROLL("§q", check="persuade (distrusted)")], targets=[B])]))[0]["used"]


def test_referenced_by_the_engines_facts_label_or_bond_phrase_not_by_chance_words():
    made = turn(0, "cat:crafting:craft", [ROLL("§r"), ev("create_entity", "§e", [(PC, "actor")], causes=["§r"],
                                                          entity={"id": "ITM-000009", "name": "a small figure", "made_by": PC}),
                                          ev("make", "§m", [(PC, "actor")], causes=["§r"], entity=PC, item="ITM-000009")])
    pack = turn(1, "use", [], facts=["the PC's belongings: a small figure; and 18 copper"])
    assert rows(sess([made, pack]))[0]["referenced"]
    assert not rows(sess([made, turn(1, "use", [], facts=["a figure of speech, small talk"])]))[0]["referenced"]
    gift = turn(0, "cat:relationships:gift", [ev("transfer", "§1", [(PC, "actor"), (A, "target")], itype="copper", qty=1, **{"from": PC, "to": A}),
                                              ev("relate", "§2", [(A, "actor"), (PC, "target")], causes=["§1"], a=A, b=PC, axis="affection", delta=1)])
    shown = turn(1, "cat:relationships:work", [ROLL("§r")], facts=["the baker is glad of the help; the baker has grown fond by now"])
    assert rows(sess([gift, shown]))[0]["referenced"]
    assert not rows(sess([gift, turn(1, "use", [], facts=["the miller waves; the miller has grown fond by now"])]))[0]["referenced"]


def test_misread_and_unresolved_are_not_adjudications_of_the_category():
    talk = turn(0, "cat:exploration:sneak", [ev("utterance", "§u", [(PC, "actor")])])
    fallback = turn(1, "cat:exploration:open", [ROLL("§r")], unresolved=True)
    gift = turn(2, "cat:relationships:gift", [ev("transfer", "§1", [(PC, "actor"), (A, "target")], itype="copper", qty=1, **{"from": PC, "to": A})])
    r = rows(sess([talk, fallback, gift]))
    assert (r[0]["misread"], r[0]["adjudicated"]) == (True, False) and (r[1]["unresolved"], r[1]["adjudicated"]) == (True, False)
    assert r[2]["adjudicated"] and not r[2]["misread"]                                  # a gift is not a referee family


def test_reversal_is_an_effect_gone_with_no_event_that_moved_it():
    made = turn(0, "cat:crafting:craft", [ROLL("§r"), ev("make", "§m", [(PC, "actor")], causes=["§r"], entity=PC, item="ITM-000009")])
    gone = rows(sess([made], final={"inventory": {}, "beliefs": [], "open_items": {}}))[0]
    assert gone["reversed"] == ["ITM-000009"]
    given = turn(1, "use", [ev("transfer", "§t", [(PC, "actor"), (A, "target")], item="ITM-000009", qty=1, **{"from": PC, "to": A})])
    assert rows(sess([made, given], final={"inventory": {}, "beliefs": [], "open_items": {}}))[0]["reversed"] == []
    assert rows(sess([made], final={"inventory": {"ITM-000009": 1}, "beliefs": [], "open_items": {}}))[0]["reversed"] == []


def test_gates_need_point_and_lower_bound_and_a_sample():
    cfg = OC.config()
    mk = lambda k, n: {"rate": k / n if n else None, "k": k, "n": n, "wilson95": wilson(k, n) or [0, 0]}  # noqa: E731
    m = {"adjudicated": mk(70, 70), "effect_rate": mk(57, 70), "failure_marks": mk(20, 30), "used_or_referenced": mk(40, 57), "used": mk(20, 57),
         "distinct_types": 4, "reversal": mk(0, 57), "median_turns_to_first": 3}
    v = OC.verdicts(m, OC.gates_for(cfg, "exploration"))
    assert all(x["pass"] for x in v.values()), v
    low = dict(m, effect_rate=mk(9, 10), adjudicated=mk(10, 10))                     # 0.9 on ten acts: the bound and sample fail
    v = OC.verdicts(low, OC.gates_for(cfg, "exploration"))
    assert not v["sample"]["pass"] and not v["effect_rate"]["pass"]
    assert "failure_marks" not in OC.verdicts(m, OC.gates_for(cfg, "trade"))           # a refused sale is an answer, not gated
    assert OC.verdicts(m, OC.gates_for(cfg, "combat")) == {}                            # pending: defined, blocks its own stage
    assert OC.gates_for(cfg, "combat")["blocks"] and OC.gates_for(cfg, "magic")["blocks"]


def test_category_players_are_deterministic_and_emit_tagged_category_acts():
    v = PL.View(present=[{"id": A, "role": "baker", "name": "Mara"}], places=[{"id": "LOC-1", "name": "Mill", "kind": "market"}],
                sellers={"baker": ["bread"]}, copper=20, prices={"bread": 2})
    for cat in PL.CATEGORIES:
        p, q = PL.make_player(cat, "s1"), PL.make_player(cat, "s1")
        a = [p.next(v) for _ in range(12)]
        b = [q.next(v) for _ in range(12)]
        assert a == b and any(t.startswith(f"cat:{cat}:") for _x, t, _n in a)
    with pytest.raises(ValueError):
        PL.CategoryPlayer("juggling", "s1")


def test_live_run_is_deterministic_and_reports_every_category(tmp_path):
    from benchmarks.quality import run_outcomes as RO
    a = RO.run(["t1"], ["exploration", "crafting"], 16)
    b = RO.run(["t1"], ["exploration", "crafting"], 16)
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
    assert {"exploration", "crafting", "combat", "magic"} <= set(a["categories"])
    assert a["categories"]["crafting"]["effect_rate"]["k"] > 0 and a["categories"]["combat"]["status"] == "pending"
    md = RO.to_markdown(a)
    assert "PENDING" in md and "| typed persistent effect |" in md
