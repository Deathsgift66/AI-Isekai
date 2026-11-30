"""Phase 43 (Faction strategy and politics) acceptance tests: weekly plans from a typed library, signals before every
step, counters, standing that gates reprisals and invitations, offices by influence, laws enforced from their event."""
import copy

import pytest

from runtime import calendar as cal, consistency as CON, factions as FAC, offscreen as OFF, project, psychology as PSY
from runtime.tests.test_p40_offscreen import game, town


def factions(st):
    return sorted(k for k, e in st["entities"].items() if e.get("type") == "faction")


def fview(st, g, here):
    t = st["entities"][here]
    return ({f: {k: st["entities"][f].get(k) for k in FAC.FIELDS} for f in factions(st)}, t.get("offices"), t.get("laws"))


def run(g, st, d0, d1):
    """Advance the PC's town with the PC known to its factions (so standing can matter)."""
    props, news = OFF.advance(st, g.region, town(g), d0, d1, g.seed, pc=g.pc)
    g._triples = []
    st, _ = g.apply_offscreen(st, [], props, 99)
    return st, props, news


def plans_started(props):
    return [c["after"]["id"] for p in props if p.get("kind") == "faction" for c in p["changes"] if c["path"] == "plan" and isinstance(c["after"], dict)]


def test_same_seed_same_plans_and_one_span_equals_many():
    g = game("f1")
    here = town(g)
    d0 = cal.day(g.state["clock"])
    whole, props, _ = run(g, g.state, d0, d0 + 120)
    _, props2, _ = run(g, g.state, d0, d0 + 120)
    assert props == props2
    assert {p["payload"]["step"] for p in props if p.get("kind") == "faction"} >= {"plan_start", "plan_step", "plan_done"}
    st = g.state
    for a, b in ((d0, d0 + 10), (d0 + 10, d0 + 11), (d0 + 11, d0 + 64), (d0 + 64, d0 + 120)):
        st, _, _ = run(g, st, a, b)
    assert fview(whole, g, here) == fview(st, g, here)


def test_every_step_is_signalled_before_it_acts():
    g = game("f2")
    here = town(g)
    d0 = cal.day(g.state["clock"])
    st = copy.deepcopy(g.state)
    fid = factions(st)[0]
    st["entities"][fid]["pc_standing"] = -60                             # the faction has turned against the PC
    st2, props, _ = run(g, st, d0, d0 + 60)
    starts = [(p["at"], c["after"]) for p in props if p.get("kind") == "faction" and p["payload"]["step"] in ("plan_start", "plan_step")
              and p["payload"]["faction"] == fid for c in p["changes"] if c["path"] == "plan"]
    assert any(pl["id"] == "retaliate" for _, pl in starts if pl)
    signals = {p["payload"]["id"]: p for p in props if p.get("kind") == "claim" and p["payload"].get("kind") == "signal"}
    for at, pl in starts:                                                 # each step's signal is made when it starts...
        assert pl["signal"] in signals and signals[pl["signal"]]["at"] == at
    harms = [p for p in props if (p.get("kind") == "faction" and p["payload"]["step"] in ("bar", "warn")) or "_relate" in p]
    for h in [h for h in harms if h.get("kind") == "faction"]:           # ...and its effect lands at least a day later
        before = [a for a, pl in starts if pl and pl["id"] == "retaliate" and a < h["at"]]
        assert before and h["at"] - max(before) >= cal.MIN_PER_DAY
    barred = st2["entities"][g.pc].get("barred") or {}
    assert st2["entities"][fid]["home_loc"] in barred


def test_standing_gates_reprisals_and_invitations():
    g = game("f3")
    d0 = cal.day(g.state["clock"])
    _, props, _ = run(g, g.state, d0, d0 + 30)
    assert not {"retaliate", "recruit"} & set(plans_started(props))
    st = copy.deepcopy(g.state)
    fid = factions(st)[0]
    st["entities"][fid]["pc_standing"] = 50
    st2, props, _ = run(g, st, d0, d0 + 14)
    assert st2["entities"][fid]["invited_pc"] is True
    assert any(c.get("kind") == "faction_word" for c in st2["claims"].values())


def test_preconditions_hold():
    g = game("f4")
    st = g.state
    here = town(g)
    cx = OFF.Cx(st, g.region, here, g.seed, "standard", g.pc, "harrow")
    fid = cx.factions[0]
    f = dict(cx.fv[fid], treasury=0)
    assert not FAC._feasible(cx, fid, f, "corner_market") and not FAC._feasible(cx, fid, f, "win_office")
    assert not FAC._feasible(cx, fid, cx.fv[fid], "pass_law")                   # no office yet
    cx.fac_town["offices"] = {"council seat": fid}
    assert FAC._feasible(cx, fid, cx.fv[fid], "pass_law") and not FAC._feasible(cx, fid, cx.fv[fid], "win_office")


def test_a_sitting_holder_keeps_the_seat_on_a_tie():
    g = game("f5")
    here = town(g)
    cx = OFF.Cx(g.state, g.region, here, g.seed, "standard", g.pc, "harrow")
    a, b = cx.factions[:2] if len(cx.factions) > 1 else (cx.factions[0], factions(g.state)[1])
    cx.fac_town["offices"] = {"council seat": b}
    if b in cx.fv:
        cx.fv[b]["influence"] = {here: 40}
    cx.fv[a]["influence"] = {here: 40}
    FAC._effect(cx, a, cx.fv[a], {"effect": "vote", "office": "council seat"}, g.state["clock"])
    assert cx.fac_town["offices"]["council seat"] == b


def holds(g, cid):
    return any(b["holder_id"] == g.pc and b["claim_id"] == cid and b["valid_to"] is None for b in g.state["beliefs"])


def commit(g, build):
    st, t, n = g.state, g.state["clock"], g.store.last_turn() + 1
    g._triples = []
    st, evs = build(st, t, n)
    g.store.commit_turn(request_id=None, turn=n, base_seq=g.state["seq"], events=evs, scene_text="Time passes.",
                        segments=[], scene_meta={}, usage=[], response={})
    g.memory.after_commit(g._triples)
    g.state = st


def scheming(g):
    """Play until a faction is in the middle of a plan, then let the PC hear its signal."""
    for _ in range(30):
        busy = [f for f in factions(g.state) if g.state["entities"][f].get("plan")]
        if busy:
            break
        g.play("wait until morning")
    fid = busy[0]
    sig = g.state["entities"][fid]["plan"]["signal"]

    def build(st, t, n):
        st, e = g._raw(st, "learn", {"entity": g.pc, "claim_id": sig, "route": "rumor"}, t, t, n, parts=[(g.pc, "actor")])
        return st, [e]
    if not holds(g, sig):
        commit(g, build)
    return fid, sig


def test_exposing_a_scheme_ends_it_and_moves_standing():
    g = game("f6")
    fid, sig = scheming(g)
    f = g.state["entities"][fid]
    other = next(p for p in g.world().present() if p.get("faction") != fid) if g.world().present() else None
    assert other, "someone outside the faction is here to tell"
    g.play(f'I tell {other["name"]} "{f["name"]} is behind a scheme in this town."')
    assert g.state["entities"][fid].get("plan") is None
    assert FAC.defaults(g.state["entities"][fid], g.seed)["pc_standing"] == FAC.FR["standing"]["exposed"]
    assert any(b["holder_id"] == other["id"] and b["claim_id"] == sig for b in g.state["beliefs"])
    rivals = [o for o in factions(g.state) if o != fid]
    assert all(g.state["entities"][o]["pc_standing"] == FAC.FR["standing"]["rival_exposed"] for o in rivals)
    assert project.records(project.replay(g.store.events())) == project.records(g.state)


def test_joining_after_an_invitation():
    g = game("f7")
    fid = factions(g.state)[0]
    member = next((k for k, e in g.state["entities"].items() if e.get("faction") == fid), None)
    assert member, "the faction has a member in town"

    def build(st, t, n):
        st, e = g._raw(st, "faction", {"faction": fid, "step": "invite"}, t, t, n, changes=[(fid, "invited_pc", "set", None, True)])
        here, there = st["entities"][g.pc]["loc"], st["entities"][member]["loc"]
        evs = [e]
        if here != there:
            st, m = g._raw(st, "move", {"entity": g.pc, "from": here, "to": there, "mode": "walk"}, t, t + 5, n, parts=[(g.pc, "actor")],
                           changes=[(g.pc, "loc", "set", here, there)], loc=there)
            evs.append(m)
        return st, evs
    commit(g, build)
    g.play(f'I say to {g.state["entities"][member]["name"]} "I accept, I\'ll join you."')
    assert g.state["entities"][g.pc]["faction"] == fid and g.state["entities"][fid]["invited_pc"] is False
    assert "member" in g.play("/standing").text


def test_amends_calm_a_reprisal():
    g = game("f8")
    fid = factions(g.state)[0]
    member = next((k for k, e in g.state["entities"].items() if e.get("faction") == fid), None)
    assert member, "the faction has a member in town"
    plan = {"id": "retaliate", "i": 0, "since": 0, "signal": None}

    def build(st, t, n):
        st, e = g._raw(st, "faction", {"faction": fid, "step": "plan_start"}, t, t, n,
                       changes=[(fid, "plan", "set", None, plan), (fid, "pc_standing", "set", None, -35)])
        here, there = st["entities"][g.pc]["loc"], st["entities"][member]["loc"]
        evs = [e]
        if here != there:
            st, m = g._raw(st, "move", {"entity": g.pc, "from": here, "to": there, "mode": "walk"}, t, t + 5, n, parts=[(g.pc, "actor")],
                           changes=[(g.pc, "loc", "set", here, there)], loc=there)
            evs.append(m)
        return st, evs
    commit(g, build)
    g.play(f"give 10 copper to {g.state['entities'][member]['name']}")
    f = g.state["entities"][fid]
    assert f["pc_standing"] == -25 and f.get("plan") is None


def test_laws_bind_from_their_event_and_not_before():
    g = game("f9")
    here = town(g)
    st = g.state
    fid = factions(st)[0]
    night = (cal.day(st["clock"]) + 1) * cal.MIN_PER_DAY + 60                   # deep night tomorrow
    law = dict(FAC.FR["laws"]["faith"], by=fid, from_t=st["clock"])
    site = next(s for s in st["entities"].values() if s.get("type") == "loc" and s.get("parent") == here
                and s.get("kind") not in law["exempt_kinds"] and CON.entry(st, g.pc, s, night)[0])     # open at night, before the law

    def build(st, t, n):
        st, e = g._raw(st, "faction", {"faction": fid, "step": "law"}, t, t, n,
                       changes=[(here, "laws", "set", st["entities"][here].get("laws"), [law])])
        return st, [e]
    commit(g, build)
    ok, why = CON.entry(g.state, g.pc, site, night)
    assert not ok and "curfew" in why
    assert CON.entry(g.state, g.pc, site, g.state["clock"] - 1)[0] or cal.date(g.state["clock"] - 1)["part"] not in law["parts"]
    with pytest.raises(project.ProjectError):                              # a law cannot claim to bind from before its event
        g._raw(g.state, "faction", {"faction": fid, "step": "law"}, g.state["clock"], g.state["clock"], 99,
               changes=[(here, "laws", "set", [law], [law, dict(law, id="banned_goods", from_t=0)])])
    ban = dict(FAC.FR["laws"]["trade"], by=fid, from_t=g.state["clock"])
    st2, _ = g._raw(g.state, "faction", {"faction": fid, "step": "law"}, g.state["clock"], g.state["clock"], 99,
                    changes=[(here, "laws", "set", [law], [law, ban])])
    from runtime.world import _settlement
    seller = next(k for k, e in st2["entities"].items() if e.get("role") == "stallholder" and _settlement(g.region, e.get("loc") or "") == here)
    w = g.world(st2)
    w.state = st2
    assert PSY.decide(w, seller, "sell", "rope", 1).choice == "decline"


def test_the_projector_keeps_factions_in_their_lane():
    g = game()
    st = g.state
    fid = factions(st)[0]
    t = st["clock"]
    with pytest.raises(project.ProjectError):
        g._raw(st, "faction", {"faction": fid, "step": "standing"}, t, t, 99, changes=[(g.pc, "hp", "set", st["entities"][g.pc]["hp"], 1)])
    with pytest.raises(project.ProjectError):
        g._raw(st, "faction", {"faction": fid, "step": "standing"}, t, t, 99, changes=[(town(g), "offices", "set", None, {"council seat": fid})])
