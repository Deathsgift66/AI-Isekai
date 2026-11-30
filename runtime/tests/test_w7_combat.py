"""W7-R2 combat, injury and progression protections the W7 audit found unguarded (CBT-mutation table M8, M10, M11, M14),
plus the production-path versions of two tests that only passed in a world production never builds (CBT-02, CBT-03).

Projector backstops are exercised with crafted events through project.apply: the engine never builds such events, so only
a direct test can prove the guard exists."""
import copy
import re

import pytest

from runtime import conditions as CDN, emergence as EMG, llm, narration as N, progression as PROG, project, turn
from runtime.tests.test_p01_narration import BRIEF, NOW
from runtime.tests.test_p41_lifecourse import commit


def game(seed="w7cbt"):
    g = turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    return g


def raw_ev(state, kind, payload, changes=(), parts=(), t=None):
    seq = state["seq"] + 1
    t = state["clock"] if t is None else t
    return {"id": f"EVT-{seq:06d}", "seq": seq, "turn": 999, "t_start": t, "t_end": t, "kind": kind,
            "participants": [{"id": i, "role": r} for i, r in parts],
            "changes": [dict(zip(("entity", "path", "op", "before", "after"), c)) for c in changes],
            "visibility": "private", **project.stamp(), "recorded_at": "x", "summary": "crafted", "salience": 1, "payload": payload}


# ---------- M8: hit points never go below the floor at the projector ----------

def test_the_projector_refuses_hit_points_below_the_floor():
    """Kills CBT M8 (projector hp floor removed)."""
    g = game()
    pc = g.pc
    hp = g.state["entities"][pc]["hp"]
    with pytest.raises(project.ProjectError) as ei:
        project.apply(g.state, raw_ev(g.state, "damage", {"entity": pc, "amount": hp + 1, "source": "x"}, [(pc, "hp", "inc", hp, -1)], [(pc, "target")]))
    assert ei.value.reason == "invariant"
    s = project.apply(g.state, raw_ev(g.state, "damage", {"entity": pc, "amount": hp, "source": "x"}, [(pc, "hp", "inc", hp, 0)], [(pc, "target")]))
    assert s["entities"][pc]["hp"] == 0                                   # control: the floor itself (0) is reachable


# ---------- M14: a skill gain is bounded at the projector ----------

def test_the_projector_refuses_an_oversized_skill_gain():
    """Kills CBT M14 (progress delta bound removed)."""
    g = game()
    pc, t = g.pc, g.state["clock"]
    bound = max(PROG.PG["max_delta"], PROG.PG["teach"]["gain"])
    cur = (g.state["entities"][pc].get("skills") or {}).get("persuade")

    def gain(d):
        return raw_ev(g.state, "progress", {"entity": pc, "skill": "persuade", "delta": d, "why": "x"},
                      [(pc, "skills.persuade", "inc", cur, (cur or 0) + d), (pc, "practiced_at.persuade", "set", None, t)], [(pc, "actor")])
    with pytest.raises(project.ProjectError) as ei:
        project.apply(g.state, gain(bound + 1))
    assert ei.value.reason == "progress_too_large"
    ok = project.apply(g.state, gain(bound))                              # control: the largest allowed step passes
    assert ok["entities"][pc]["skills"]["persuade"] == (cur or 0) + bound


# ---------- M10: a wound is tended once ----------

def test_a_tended_wound_cannot_be_tended_again_and_an_untended_one_can():
    """Kills CBT M10 (conditions.treated guard). The healer decision also filters tended wounds, so this is the second
    line of defence; the unit test is the only thing that proves the guard exists."""
    now = 100_000
    wound = {"kind": "wound", "site": "left leg", "status": "active", "since": now - 1000, "heals_t": now + 4 * 1440, "amount": 2, "treated": False}
    once = CDN.treated(wound, now)
    assert once and once["treated"] and once["heals_t"] - now == int(4 * 1440 * CDN.CD["treated_factor"])
    assert CDN.treated(once, now) is None                                  # a second tending does not halve the rest again
    assert CDN.treated(dict(wound, status="healed"), now) is None and CDN.treated(dict(wound, status="scar"), now) is None


# ---------- M11: an already dead PC does not die twice ----------

def test_pc_fate_ignores_a_pc_who_is_already_dead():
    """Kills CBT M11 (pc_fate status guard). Staged directly: after a real death play passes to the heir, so the guard is
    reachable only by a second call on the same staged state."""
    g = game("lc12")
    st = copy.deepcopy(g.state)
    pc = g.pc
    st["entities"][pc]["hp"] = 0
    st["entities"][pc]["status"] = "dead"
    out, evs, heir, text = g.pc_fate(st, [], [], 1)
    assert heir is None and evs == [] and text == ""
    assert not [k for k, e in out["entities"].items() if e.get("heir_of") == pc]
    st2 = copy.deepcopy(g.state)                                          # control: the living PC at 0 hp does get an heir
    st2["entities"][pc]["hp"] = 0
    out2, evs2, heir2, _ = g.pc_fate(st2, [], [], 1)
    assert heir2 and out2["entities"][heir2]["heir_of"] == pc and out2["entities"][pc]["status"] == "dead"


# ---------- CBT-02: the remedy errand on a world as production builds it ----------

def test_a_wound_the_pc_really_inflicts_creates_a_remedy_need():
    g = game("x")
    inn = next(e for e in g.state["entities"].values() if e.get("role") == "innkeeper")
    g.play("go to the inn")
    seeded = g.state["entities"][inn["id"]]["hp"]
    assert g.state["entities"][inn["id"]].get("hp_max") is None            # the world exactly as seed.py builds it
    g.play("I punch the innkeeper")
    g.play("yes")
    assert g.state["entities"][inn["id"]]["hp"] < seeded, "the blow must have landed for this scenario"
    need = EMG.need_of(g.state, inn["id"])
    assert need and need["kind"] == "remedy"


# ---------- CBT-03: the confirmation says the PC may die ----------

def test_the_confirmation_for_a_deadly_attack_at_low_hp_warns_of_death(monkeypatch):
    g = game("lc12")
    stall = next(p for p in g.world().present())

    def frail(st, t, n):
        hp = st["entities"][g.pc]["hp"]
        st, e = g._raw(st, "damage", {"entity": g.pc, "amount": hp - 1, "source": "a fever"}, t, t, n, parts=[(g.pc, "target")],
                       changes=[(g.pc, "hp", "inc", hp, 1)])
        return st, [e]
    commit(g, frail)
    monkeypatch.setattr(turn, "CONFIRM_RISKY_DEFAULT", True)
    r = g.play(f"I punch {stall['name']}")
    assert r.kind == "confirm"
    assert re.search(r"\b(die|death|dead|heir|fatal|kill)", r.text, re.I), r.text
