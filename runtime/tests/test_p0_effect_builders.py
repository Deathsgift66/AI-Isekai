"""P0-2: the effect-core builders that peoples, the road and discretion now stage their carriers through
(runtime/effects.py, "Consequences decided elsewhere") check the canon their events need and fail closed."""
import copy

import pytest

from runtime import effects as FX


def state():
    return {"clock": 1000, "claims": {"CLM-000001": {"statement": "x"}}, "events": [],
            "entities": {"PC-1": {"id": "PC-1", "type": "pc", "loc": "LOC-1", "hp": 3, "inventory": {"copper": 4}},
                         "NPC-1": {"id": "NPC-1", "type": "npc", "loc": "LOC-1", "hp": 1, "inventory": {}},
                         "LOC-1": {"id": "LOC-1", "type": "loc", "kind": "town", "name": "Home"},
                         "LOC-2": {"id": "LOC-2", "type": "loc", "kind": "town", "name": "Away"}}}


def test_arrival_is_refused_where_entry_is_refused():
    st = state()
    assert FX.arrive(st, "PC-1", "LOC-1", "LOC-2", 300, "arrives", 1300)["kind"] == "move"
    banned = copy.deepcopy(st)
    banned["entities"]["PC-1"]["banned"] = {"LOC-2": 2000}
    assert "banished" in FX.entry_refused(banned, "PC-1", "LOC-2", 1300)
    with pytest.raises(ValueError):
        FX.arrive(banned, "PC-1", "LOC-1", "LOC-2", 300, "arrives", 1300)
    assert FX.entry_refused(banned, "PC-1", "LOC-2", 2100) is None          # judged at the arrival time given
    assert FX.arrive(banned, "PC-1", "LOC-1", "LOC-2", 300, "arrives", 2100)["kind"] == "move"


def test_regard_and_relate_move_only_real_axes_of_real_people():
    st = state()
    assert FX.regard(st, "NPC-1", "trust", 1) == {"_relate": ("NPC-1", "trust", 1)}
    assert FX.relate(st, "NPC-1", "PC-1", "fear", 9, "EVT-1")["payload"]["delta"] == 3
    for bad in (lambda: FX.regard(st, "NPC-1", "love", 1), lambda: FX.regard(st, "NPC-9", "trust", 1),
                lambda: FX.relate(st, "NPC-1", "PC-1", "trust", 0, "EVT-1"), lambda: FX.relate(st, "NPC-1", "NOBODY", "trust", 1, "x")):
        with pytest.raises(ValueError):
            bad()


def test_a_claim_needs_a_fresh_id_and_words():
    st = state()
    assert FX.record_claim(st, {"id": "CLM-000002", "statement": "seen"})["kind"] == "claim"
    for p in ({"id": "CLM-000001", "statement": "seen"}, {"id": "CLM-000003", "statement": ""}, {"id": "X-1", "statement": "seen"}):
        with pytest.raises(ValueError):
            FX.record_claim(st, p)


def test_harm_never_past_one_hp_and_a_payment_must_be_covered():
    st = state()
    e = FX.harm(st, "PC-1", 5, "the sun")
    assert e["payload"]["amount"] == 2 and e["changes"][0]["after"] == 1
    assert FX.harm(st, "NPC-1", 1, "the sun") is None
    assert FX.pay(st, "PC-1", "NPC-1", 4, "blood", "LOC-1", method="sale")["payload"]["qty"] == 4
    assert FX.pay(st, "PC-1", "NPC-1", 5, "blood", "LOC-1", method="sale") is None
    with pytest.raises(ValueError):
        FX.spend_time(st, [("PC-1", "actor")], -1, "x")


# ---------- the commands that used to stage harm and payment on their own say-so ----------

def test_a_gift_of_ember_breath_never_harms_a_bystander():
    """Harm to someone else goes through a fight (asked first, settled as one), never through a /gift command; the
    breath still frightens."""
    from runtime.tests.test_peoples_traits import make
    g = make(species="drakekin", level="moderate")
    target = next(p for p in g.world().present())
    hp, seq0 = g.state["entities"][target["id"]]["hp"], g.state["seq"]
    r = g.play(f"/gift ember_breath {target['role']}")
    assert r.kind == "command" and "singes" in r.text and "unhurt" in r.text
    assert g.state["entities"][target["id"]]["hp"] == hp
    assert not [e for e in g.store.events() if e["seq"] > seq0 and e["kind"] in ("damage", "condition")]
    assert g.state["relationships"][f"{target['id']}|{g.pc}"]["fear"] >= 1


@pytest.mark.parametrize("choice", ["decline", "condition", "accept"])
def test_paying_a_stranger_for_blood_is_their_decision(monkeypatch, choice):
    from runtime import difficulty as D, peoples as PEOP, psychology as PSY
    from runtime.tests.test_peoples_traits import make, wait_days
    g = make(species="vampire")
    wait_days(g, 4)
    donor = next(p for p in g.world().present())
    asked = []
    real = PSY.decide

    def decide(w, npc_id, kind, *a, **k):
        d = real(w, npc_id, kind, *a, **k)
        asked.append((npc_id, kind))
        d.choice = choice
        return d
    monkeypatch.setattr(PSY, "decide", decide)
    g.state["entities"][g.pc].setdefault("inventory", {})["copper"] = 50       # the price is not what is under test
    copper, seq0 = 50, g.state["seq"]
    r = g.play(f"/feed {donor['role']} pay")
    moved = [e for e in g.store.events() if e["seq"] > seq0 and e["kind"] == "transfer"]
    assert (donor["id"], "help") in asked
    if choice == "accept":
        assert r.kind == "command" and moved and not PEOP.unmet(g.state, g.pc, "blood", D.flags(g))
    else:
        assert r.kind == "clarify" and not moved and "Nothing is taken unwilling" in r.text
        assert g.state["entities"][g.pc]["inventory"]["copper"] == copper and PEOP.unmet(g.state, g.pc, "blood", D.flags(g))


def test_the_body_and_the_road_pass_the_per_event_authority_check():
    """survival._add no longer marks its events as already checked: only the care paid and the debt a collapse imposes
    while the PC lies senseless are exempt (`unwilled`), like what a death leaves."""
    from runtime import survival as SURV
    from runtime.tests.test_survival_switch import make
    g = make("p0-2-add", "realism")
    g._checked, g._triples = set(), []
    st, t, evs = g.state, g.state["clock"], []
    st = SURV._add(g, st, evs, 1, "time_pass", {"reason": "the PC sleeps"}, t, t + 60, parts=[(g.pc, "actor")])
    assert evs[-1]["seq"] not in g._checked
    SURV._add(g, st, evs, 1, "time_pass", {"reason": "the PC lies collapsed from hunger"}, t + 60, t + 120, parts=[(g.pc, "target")],
              unwilled=True)
    assert evs[-1]["seq"] in g._checked


# ---------- round 2: the body and the road ----------

def test_no_staging_call_in_the_three_modules_names_a_carrier_kind():
    """Stricter than CC-1's name-based scan (which a second `_add` elsewhere can hide from): in peoples, survival and
    discretion no call to any staging helper passes a literal carrier kind in any position."""
    import ast
    from runtime.tests.test_effects_cc1 import CARRIERS, ROOT
    stagers = {"_add", "add", "_raw", "ev", "_stage", "put", "_put", "make", "raw"}
    found = []
    for mod in ("peoples.py", "survival.py", "discretion.py"):
        for node in ast.walk(ast.parse((ROOT / "runtime" / mod).read_text())):
            if isinstance(node, ast.Call):
                name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", None)
                lits = [a.value for a in list(node.args) + [k.value for k in node.keywords] if isinstance(a, ast.Constant)]
                if name in stagers and any(x in CARRIERS for x in lits if isinstance(x, str)):
                    found.append((mod, node.lineno, name))
            if isinstance(node, ast.Dict) and any(isinstance(k, ast.Constant) and k.value == "_relate" for k in node.keys):
                found.append((mod, node.lineno, "_relate"))
    assert not found, found


def test_hunger_never_takes_the_last_hp_and_what_is_used_up_is_held():
    st = state()
    e = FX.wear_down(st, "PC-1", 9, "hunger", "hunger wears the PC down")
    assert e["payload"]["amount"] == 2 and e["changes"][0] == {"entity": "PC-1", "path": "hp", "op": "set", "before": 3, "after": 1}
    assert FX.wear_down(st, "NPC-1", 1, "hunger", "x") is None
    assert FX.used_up(st, "PC-1", "copper", 4, "paid")["changes"][0]["after"] == 0
    assert FX.used_up(st, "PC-1", "copper", 5, "paid") is None and FX.used_up(st, "PC-1", "bread", 1, "eaten") is None
    assert FX.care_paid(st, "PC-1", "NPC-1", 4, "care")["payload"]["for"] == "care" and FX.care_paid(st, "PC-1", "NPC-1", 5, "care") is None


def test_a_days_forage_is_within_the_find_budget_and_only_an_open_wound_is_slowed():
    st = state()
    assert FX.foraged(st, "PC-1", "bread", "LOC-1", 1000, "found")["changes"][0]["after"] == 1
    st["discoveries"] = {"LOC-1|0": 1}
    assert FX.foraged(st, "PC-1", "bread", "LOC-1", 1000, "found") is None
    assert FX.foraged(st, "PC-1", "bread", "LOC-1", 1000 + 1440, "found") is not None       # another day
    st["entities"]["PC-1"]["conditions"] = {"c1": {"status": "active", "kind": "cut", "site": "arm", "heals_t": 500},
                                             "c2": {"status": "healed", "kind": "cut", "site": "leg", "heals_t": 100}}
    assert FX.slowed(st, "PC-1", "c1", 60, "slower")["changes"][0]["after"]["heals_t"] == 560
    assert FX.slowed(st, "PC-1", "c2", 60, "slower") is None and FX.slowed(st, "PC-1", "nope", 60, "slower") is None
