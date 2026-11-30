"""W7-R2 quest, obligation, faction and watch protections that the W7 audit found unguarded (QST-21, SPECW 10).

Each test names the mutation it kills (QST_findings.md section 3: I1, I3, I5, I6, I8, I10, I12, I13, I15, I16).
Oracles are event-log and canon facts. Crafted events go through project.apply or Game._raw, the production
projector, so the backstop itself is under test."""
import copy

import pytest

from runtime import calendar as cal, consequence as CQ, consistency as CON, factions as FAC, lifecourse as LIFE, offscreen as OFF
from runtime import opportunity as OPP, project, watch as W
from runtime.tests import test_p39_watch as P39
from runtime.tests.test_p39_watch import npcs, town as town39
from runtime.tests.test_p40_offscreen import game, run as offrun, town
from runtime.tests.test_p43_factions import commit, factions, run as facrun


def raw_ev(state, kind, payload, changes=(), parts=(), t=None):
    seq = state["seq"] + 1
    t = state["clock"] if t is None else t
    return {"id": f"EVT-{seq:06d}", "seq": seq, "turn": 999, "t_start": t, "t_end": t, "kind": kind,
            "participants": [{"id": i, "role": r} for i, r in parts],
            "changes": [dict(zip(("entity", "path", "op", "before", "after"), c)) for c in changes],
            "visibility": "private", **project.stamp(), "recorded_at": "x", "summary": "crafted", "salience": 1, "payload": payload}


@pytest.fixture(autouse=True)
def _watch_sure(monkeypatch):
    monkeypatch.setitem(W.WT, "report_base", 5.0)
    monkeypatch.setitem(W.WT, "investigate_daily", 0.0)


# ---------- I1: an obligation closes once ----------

def test_an_obligation_cannot_be_closed_twice_or_both_ways():
    """Kills QST I1 (open_item_closed guard removed): a duplicate fulfil would double-pay a reward, and a promise that
    was kept could later be recorded as broken."""
    g = game("w7i1")
    pc, other = g.pc, next(k for k, e in g.state["entities"].items() if e.get("type") == "npc")
    st = project.apply(g.state, raw_ev(g.state, "promise", {"id": "PRM-990001", "holder": pc, "counterparty": other,
                                                          "wording": "Repay 5 copper.", "due_t": g.state["clock"] + 5000}))
    st = project.apply(st, raw_ev(st, "fulfil", {"item_id": "PRM-990001"}))
    assert st["open_items"]["PRM-990001"]["status"] == "fulfilled"
    with pytest.raises(project.ProjectError) as e1:
        project.apply(st, raw_ev(st, "fulfil", {"item_id": "PRM-990001"}))
    assert e1.value.reason == "open_item_closed"
    with pytest.raises(project.ProjectError) as e2:
        project.apply(st, raw_ev(st, "break_promise", {"item_id": "PRM-990001"}))
    assert e2.value.reason == "open_item_closed"
    assert st["open_items"]["PRM-990001"]["status"] == "fulfilled"        # untouched by the refused events


# ---------- I3 and I5: a death ends the last wish, and an ended thread stops echoing ----------

def _dying_with_a_wish(g, d, st):
    folk = OFF.townsfolk(st, g.region, town(g))
    k = folk[0]
    kin = folk[1]
    home = st["entities"][k].get("home_loc") or st["entities"][k].get("loc")
    st["entities"][k] |= {"partner": None, "routine": {"day": home, "night": home},
                          "illness": {"name": "a failing heart", "remedy": None, "onset": d - 40, "stage": "dying", "dying_since": d - 1,
                                      "treated_until": None, "routine_before": st["entities"][k].get("routine")}}
    st["entities"]["THR-990001"] = {"id": "THR-990001", "type": "thread", "kind": "last_wish", "name": "a last wish", "scope": "local",
                                    "stage": "open", "participants": [k], "visibility": "private", "heat": 2, "clock": 0, "item": None,
                                    "to": kin, "of": k}
    return k


def test_a_death_before_the_pc_comes_closes_the_open_last_wish_as_missed():
    """Kills QST I5 (death closes an open last wish); and the I3 chain: the ended thread stays silent afterwards."""
    g = game("lc6")
    d = cal.day(g.state["clock"])
    st = copy.deepcopy(g.state)
    k = _dying_with_a_wish(g, d, st)
    saved = LIFE.LC["bands"]
    LIFE.LC["bands"] = [dict(b, death_daily=1.0, recover_daily=0.0, onset_yearly=0.0) for b in saved]
    try:
        st2, props, _ = offrun(g, st, d, d + 1)
    finally:
        LIFE.LC["bands"] = saved
    assert st2["entities"][k]["status"] == "dead"
    assert st2["entities"]["THR-990001"]["stage"] == "missed"
    assert any(p["kind"] == "thread_update" and p["payload"]["thread"] == "THR-990001" for p in props)
    # control: a wish of a person who does not die stays open
    st3 = copy.deepcopy(g.state)
    _dying_with_a_wish(g, d, st3)
    st3["entities"][k]["illness"] = None
    st4, _, _ = offrun(g, st3, d, d + 1)
    assert st4["entities"]["THR-990001"]["stage"] == "open"


def test_an_ended_thread_makes_no_further_hooks_and_an_open_one_does():
    """Kills QST I3 (terminal stage 'missed' dropped from the rules): the existing round-5 test covers the
    state list; this one drives the real stage a death writes."""
    g = game("w7i3")
    g.play("go to the market")
    here = g.state["entities"][g.pc]["loc"]
    who = next(e for e in g.state["entities"].values() if e.get("type") == "npc" and e.get("loc") == here)
    outs = {}
    for stage in ("open", "missed"):
        st = copy.deepcopy(g.state)
        st["entities"]["THR-990002"] = {"id": "THR-990002", "type": "thread", "kind": "last_wish", "name": "a wish", "stage": stage,
                                        "heat": 4, "scope": "local", "participants": [who["id"]]}
        outs[stage] = [c for c in OPP.candidates(g.world(st)) if "THR-990002" in c.sources]
    assert outs["open"] and not outs["missed"]


# ---------- I6: the faction treasury cap ----------

def test_faction_dues_stop_at_the_treasury_cap(monkeypatch):
    """Kills QST I6 (treasury cap removed from dues)."""
    monkeypatch.setitem(FAC.FR, "act_every_days", 10 ** 6)             # no plans: only the dues move the treasury
    g = game("f1")
    st = copy.deepcopy(g.state)
    fid = next(f for f in FAC.homed(st, g.region, town(g)) if FAC.members(st, f))
    cap = FAC.FR["treasury_cap"]
    st["entities"][fid]["treasury"] = cap - 1
    d = cal.day(st["clock"])
    st2, props, _ = facrun(g, st, d, d + 100)
    assert [p for p in props if p.get("kind") == "faction" and p["payload"]["step"] == "dues"]
    assert st2["entities"][fid]["treasury"] == cap                       # filled to the cap and no further
    others = [f for f in factions(st2) if f != fid]
    assert all((st2["entities"][f].get("treasury") or 0) <= cap for f in others)


# ---------- I8: a law binds only from its own event ----------

def test_a_law_is_not_in_force_before_the_event_that_passed_it():
    """Kills QST I8. The existing phase-43 check ends in an `or` that is true for any quiet hour, so it never noticed
    a law applied backwards in time; this one probes a curfew hour that came before the law."""
    g = game("f9")
    here = town(g)
    st = g.state
    fid = factions(st)[0]
    law = dict(FAC.FR["laws"]["faith"], by=fid, from_t=st["clock"])
    day0 = cal.day(st["clock"])
    earlier_night = day0 * cal.MIN_PER_DAY + 60                           # deep night this very day, before the law
    assert earlier_night < st["clock"]
    assert cal.date(earlier_night)["part"] in law["parts"]
    site = next(s for s in st["entities"].values() if s.get("type") == "loc" and s.get("parent") == here
                and s.get("kind") not in law["exempt_kinds"] and CON.entry(st, g.pc, s, earlier_night)[0])

    def build(st, t, n):
        st, e = g._raw(st, "faction", {"faction": fid, "step": "law"}, t, t, n,
                       changes=[(here, "laws", "set", st["entities"][here].get("laws"), [law])])
        return st, [e]
    commit(g, build)
    assert FAC.laws(g.state, here, law["from_t"] - 1) == []
    assert [x["id"] for x in FAC.laws(g.state, here, law["from_t"])] == [law["id"]]
    assert CON.entry(g.state, g.pc, site, earlier_night)[0]               # the curfew did not exist yet that night
    later_night = (day0 + 1) * cal.MIN_PER_DAY + 60
    ok, why = CON.entry(g.state, g.pc, site, later_night)
    assert not ok and "curfew" in why                                      # and it binds from its event on


# ---------- I10: a covert taking from the dead never surfaces ----------

def test_a_theft_from_someone_now_dead_is_not_reported_as_a_theft():
    """Kills QST I10 (dead victim filter in consequence.unnoticed_thefts). In play the projector also deletes covert
    rows at death (project.py status_change), so this is defence in depth; the second half proves that backstop."""
    g = game("w7i10")
    pc = g.pc
    vic = next(k for k, e in g.state["entities"].items() if e.get("type") == "npc")
    st = copy.deepcopy(g.state)
    st["covert"] = {"7": {"from": vic, "to": pc, "t": st["clock"] - 10000, "itype": "copper", "qty": 3}}
    assert [x["victim"] for x in CQ.unnoticed_thefts(st, pc, st["clock"])] == [vic]       # control: a living victim's loss surfaces
    st["entities"][vic]["status"] = "dead"
    assert CQ.unnoticed_thefts(st, pc, st["clock"]) == []
    st2 = copy.deepcopy(g.state)
    st2["covert"] = {"7": {"from": vic, "to": pc, "t": st2["clock"] - 10000, "itype": "copper", "qty": 3}}
    st3 = project.apply(st2, raw_ev(st2, "status_change", {"entity": vic, "from": "alive", "to": "dead"},
                                    [(vic, "status", "set", "alive", "dead")], [(vic, "target")]))
    assert not st3.get("covert")                                          # the projector forgets the dead victim's covert rows


# ---------- I12, I13: the projector only closes a real case, and banishment must end in the future ----------

def _case(g):
    P39.crime(g, "damage", witnesses=npcs(g, 2))
    g.play("wait 10 minutes")
    (case,) = W.cases(g.state, g.pc)
    return case


def _sentence(g, case, step, entity, until=None, at=None):
    st = g.state
    t = st["clock"] if at is None else at
    ev = W.sentence_ev(st, case, step, entity, town39(g), t, until)
    return g._raw(st, ev["kind"], ev["payload"], t, t, 99, changes=[tuple(c.values()) if isinstance(c, dict) else c for c in ev["changes"]],
                  parts=[(entity, "target")])


def test_a_banishment_must_end_in_the_future():
    """Kills QST I12 (banish needs a future end)."""
    g = P39.game("w7i12")
    case = _case(g)
    t = g.state["clock"]
    for until in (t, t - 1000):
        with pytest.raises(project.ProjectError) as ei:
            _sentence(g, case, "banished", g.pc, until=until)
        assert ei.value.reason == "bad_sentence"
    st, _ = _sentence(g, case, "banished", g.pc, until=t + 1440)         # control: a banishment that ends later is accepted
    assert st["entities"][case]["stage"] == "banished"


def test_a_sentence_closes_only_a_case_about_that_person():
    """Kills QST I13 (case.suspect must equal the sentenced entity)."""
    g = P39.game("w7i13")
    case = _case(g)
    other = next(k for k in npcs(g, 5) if k != g.state["entities"][case]["suspect"])
    with pytest.raises(project.ProjectError) as ei:
        _sentence(g, case, "warned", other)
    assert ei.value.reason == "not_a_case"
    st, _ = _sentence(g, case, "warned", g.pc)                           # control: the right person's case closes
    assert st["entities"][case]["stage"] == "warned"


# ---------- I15: the heir carries a faction's regard at half weight ----------

def test_an_heir_inherits_faction_standing_at_half_weight():
    """Kills QST I15 (heir standing halved)."""
    g = game("w7i15")
    fid = factions(g.state)[0]
    st = copy.deepcopy(g.state)
    st["entities"][fid]["pc_standing"] = 40
    props, _ = LIFE.heir_events(st, g.pc, g.seed, st["clock"])
    mine = [p for p in props if p["kind"] == "faction" and p["payload"]["faction"] == fid and p["payload"]["step"] == "lineage"]
    assert len(mine) == 1
    (c,) = [c for c in mine[0]["changes"] if c["path"] == "pc_standing"]
    assert c["before"] == 40 and c["after"] == 20
    st["entities"][fid]["pc_standing"] = -30                              # ill will passes down at the same weight
    props, _ = LIFE.heir_events(st, g.pc, g.seed, st["clock"])
    (c,) = [c for p in props if p["kind"] == "faction" and p["payload"]["faction"] == fid for c in p["changes"] if c["path"] == "pc_standing"]
    assert c["after"] == -15


# ---------- I16: a faction cannot be joined twice ----------

def test_joining_a_faction_one_is_already_in_does_nothing_more():
    """Kills QST I16 (already a member)."""
    g = game("f7")
    fid = factions(g.state)[0]
    member = next(k for k, e in g.state["entities"].items() if e.get("faction") == fid)

    def invite(st, t, n):
        st, e = g._raw(st, "faction", {"faction": fid, "step": "invite"}, t, t, n,
                       changes=[(fid, "invited_pc", "set", st["entities"][fid].get("invited_pc"), True)])
        here, there = st["entities"][g.pc]["loc"], st["entities"][member]["loc"]
        evs = [e]
        if here != there:
            st, m = g._raw(st, "move", {"entity": g.pc, "from": here, "to": there, "mode": "walk"}, t, t + 5, n, parts=[(g.pc, "actor")],
                           changes=[(g.pc, "loc", "set", here, there)], loc=there)
            evs.append(m)
        return st, evs
    commit(g, invite)
    say = f'I say to {g.state["entities"][member]["name"]} "I accept, I\'ll join you."'
    g.play(say)
    assert g.state["entities"][g.pc]["faction"] == fid
    standing = g.state["entities"][fid]["pc_standing"]
    joins = lambda: [e for e in g.store.events() if e["kind"] == "faction" and e["payload"].get("step") == "join"]  # noqa: E731
    assert len(joins()) == 1
    commit(g, lambda st, t, n: (lambda r: (r[0], [r[1]]))(g._raw(st, "faction", {"faction": fid, "step": "invite"}, t, t, n,
                                changes=[(fid, "invited_pc", "set", False, True)])))   # a second invitation to someone already in
    assert FAC.join(g.world(), member, "I accept, I'll join you.") is None          # the rule itself: no second welcome
    r = g.play(say)
    assert r.kind == "turn" and "welcomes" not in r.text
    assert len(joins()) == 1 and g.state["entities"][fid]["pc_standing"] == standing
    assert g.state["entities"][fid]["invited_pc"] is True                           # the standing invitation is not consumed again
