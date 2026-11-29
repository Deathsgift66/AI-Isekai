"""The in-turn timeline (runtime/timeline.py, step A of docs/working/TURN_TIMELINE_PLAN_2026-11-20.md).

a. Differential: on real games the timeline's answers equal the consumers' (step A: the existing helpers; since step B1/B2
   peoples reads the timeline itself, so the check is that the timeline the peoples clock built during `g.play`, and the
   sun `_sunlit_minutes` charges over it, give the same answers as one built from the captured inputs; since step B4 the
   conditions step reads the starving ticks and wound deadlines from the turn's timeline too (survival.starving_ticks and
   postponed are gone), and the ticks it read equal the hunger harm survival.step then charges), read from the very inputs
   those consumers get during `g.play`.
b. Equivalence: the same interval waited as one turn or split into several gives the same concatenated answers, except
   where the split itself adds events (owner condition 4; excluded explicitly below).
c. Ordering: same-minute entries follow timeline.RANK whatever the input order, and build is deterministic.
"""
from __future__ import annotations

import random
from types import SimpleNamespace

import pytest

from runtime import calendar as cal, peoples as PEOP, survival as SURV, timeline as TL
from runtime.tests.test_survival_road import (FAR_SEED, _hunger_run, _staged_from_the_inn, _starving_and_wounded,
                                              _starving_at_the_floor_with_bread, journey, stock_up)
from runtime.tests.test_survival_switch import _fast, make  # noqa: F401 - autouse fixture


# ---------- capture: the inputs peoples, conditions and survival read during play ----------

class Capture:
    def __init__(self, monkeypatch):
        self.recs = []
        real_step, real_tail, real_for_turn, real_surv = PEOP.step, PEOP.tail, TL.for_turn, SURV.step

        self.cur = None                                              # the peoples call running now

        def inside(rec, call):
            self.recs.append(rec)
            self.cur = rec
            try:
                return call()
            finally:
                self.cur = None

        def step(game, staged, events, out, turn):
            return inside(dict(at="peoples", game=game, st0=game.state, staged=staged, events=list(events),
                               plan=getattr(out, "survival_plan", None)), lambda: real_step(game, staged, events, out, turn))

        def tail(game, staged, events, out, turn, since):
            return inside(dict(at="tail", game=game, st0=game.state, staged=staged, events=list(events),
                               plan=getattr(out, "survival_plan", None), since=since),
                          lambda: real_tail(game, staged, events, out, turn, since))

        def for_turn(game, staged, events, out=None):              # the conditions step's read of the ticks (and a second action's, B5)
            tl = real_for_turn(game, staged, events, out)
            self.recs.append(dict(at="ticks", game=game, st0=game.state, staged=staged, events=list(events),
                                  plan=getattr(out, "survival_plan", None), result=tl.ticks(), used=[tl]))
            return tl

        def surv_step(game, staged, events, out, turn):              # what survival then charges: the harm clock's ticks
            n0 = len(events)
            res = real_surv(game, staged, events, out, turn)
            mine = res[1][n0:]
            last = next((r for r in reversed(self.recs) if r["at"] == "ticks" and r["game"] is game), None)
            if last is not None and last["staged"]["clock"] == staged["clock"] and "charged" not in last:
                last["charged"] = sum(e["payload"]["amount"] for e in mine
                                      if e["kind"] == "damage" and e["payload"].get("source") == "hunger")
                last["forced"] = any(e["kind"] == "time_pass" and "against your will" in e["payload"].get("reason", "")
                                     for e in mine)
            return res

        real_timeline = PEOP._timeline

        def timeline(game, st0, w, out=None):
            tl = real_timeline(game, st0, w, out)
            if self.cur is not None:
                self.cur.setdefault("used", []).append(tl)           # the timeline the peoples clock itself read
            return tl

        monkeypatch.setattr(PEOP, "step", step)
        monkeypatch.setattr(PEOP, "tail", tail)
        monkeypatch.setattr(PEOP, "_timeline", timeline)
        monkeypatch.setattr(TL, "for_turn", for_turn)
        monkeypatch.setattr(SURV, "step", surv_step)

    def since(self, n):
        return self.recs[n:]


def _tl(r):
    g = r["game"]
    return TL.build(r["st0"], r["staged"], r["events"], g.pc, r["plan"], region=g.region, survival=SURV.active(g))


def _samples(r, lo=None):
    t0, t1 = (r["st0"]["clock"] if lo is None else lo), r["staged"]["clock"]
    pts = set(range(t0, t1 + 1, 5)) | {t0, t1}
    for e in r["events"]:
        for x in (e["t_start"], e["t_end"]):
            pts |= {x - 1, x, x + 1}
    return sorted(p for p in pts if t0 <= p <= t1)


def _all_sky(monkeypatch):
    """Every day part counts as day and no weather covers the sky: _sunlit_minutes over [t, t+1) then says 1 exactly when
    the PC was under the open sky at `t`, so the per-minute answers can be compared."""
    parts = sorted({name for _s, name in cal.CAL["day_parts"]})
    monkeypatch.setitem(PEOP.PE["day_parts"], "day", parts)
    monkeypatch.setitem(PEOP.PE["weather"], "covered", [])


def disagreements(r) -> list[str]:
    """Every point where the timeline and an existing helper give different answers for capture `r`."""
    g, pc, st0, staged, events = r["game"], r["game"].pc, r["st0"], r["staged"], r["events"]
    tl, out = _tl(r), []
    if r["at"] == "ticks":
        u = r["used"][0]
        if tl.ticks() != r["result"] or u.entries != tl.entries:
            out.append(f"ticks {tl.ticks()} != the conditions step's {r['result']}")
        # the one tick list: the harm survival.step charges after it is the same count (a forced sleep it adds first
        # moves its clock on: condition 4)
        if "charged" in r and not r["forced"] and r["charged"] != len(r["result"]):
            out.append(f"survival charged {r['charged']} hunger harm, the timeline's ticks {r['result']}")
        for cid, c in sorted((staged["entities"][pc].get("conditions") or {}).items()):
            if c.get("status") == "active" and tl.wound_deadline(cid) != u.wound_deadline(cid):
                out.append(f"wound {cid}: {tl.wound_deadline(cid)} != {u.wound_deadline(cid)}")
        return out
    w = SimpleNamespace(state=staged, events=events)
    used = r.get("used") or [PEOP._timeline(g, st0, w, SimpleNamespace(survival_plan=r["plan"]))]
    lo = r.get("since")
    for u in used:
        if (u.t0, u.t1, u.open_at_start, u.open_at_end) != (tl.t0, tl.t1, tl.open_at_start, tl.open_at_end):
            out.append(f"the peoples clock read another turn: {(u.t0, u.t1, u.open_at_start, u.open_at_end)}")
    u = used[-1]
    for t in _samples(r, lo):
        if tl.on_road_at(t) != u.on_road_at(t):
            out.append(f"on_road_at({t}): timeline {tl.on_road_at(t)}, peoples {u.on_road_at(t)}")
        if tl.loc_at(t) != u.loc_at(t):
            out.append(f"loc_at({t}): {tl.loc_at(t)} != {u.loc_at(t)}")
        if t < staged["clock"]:
            old = PEOP._sunlit_minutes(g, u, t, t + 1) == 1
            if tl.open_sky_at(t) != old:
                out.append(f"open_sky_at({t}): timeline {tl.open_sky_at(t)}, _sunlit_minutes {old}")
    if lo is None:
        t0, t1 = st0["clock"], staged["clock"]
        dawns = [d * cal.MIN_PER_DAY + 300 for d in range(t0 // cal.MIN_PER_DAY, t1 // cal.MIN_PER_DAY + 1)
                 if t0 < d * cal.MIN_PER_DAY + 300 <= t1]
        rises = [d * cal.MIN_PER_DAY + cal.moon(d)["rise"] for d in range(t0 // cal.MIN_PER_DAY, t1 // cal.MIN_PER_DAY + 1)
                 if cal.moon(d)["full"] and t0 < d * cal.MIN_PER_DAY + cal.moon(d)["rise"] <= t1]
        if tl.instants("dawn") != dawns or tl.instants("moonrise") != rises:
            out.append(f"instants: {tl.instants('dawn')}/{tl.instants('moonrise')} != {dawns}/{rises}")
        for e in tl.of("moonrise"):
            if e[4]["loc"] != u.loc_at(e[0]) or e[4]["road"] != u.on_road_at(e[0]):
                out.append(f"moonrise at {e[0]}: {e[4]}")
    return out


def _check(cap, n0=0, monkeypatch=None):
    _all_sky(monkeypatch)
    bad = {}
    recs = cap.since(n0)
    assert recs, "nothing captured"
    for i, r in enumerate(recs):
        d = disagreements(r)
        if d:
            bad[f"#{i} {r['at']} t={r['st0']['clock']}..{r['staged']['clock']}"] = d[:6] + ([f"... {len(d) - 6} more"] if len(d) > 6 else [])
    assert not bad, bad
    return recs


# ---------- a. differential: real games ----------

# Two classes where the step-A helpers (peoples._on_road_at, _loc_at, _sunlit_minutes over survival.open_sky_spans) were
# wrong, strict xfails in step A, regression tests since step B1/B2 (peoples reads the timeline):
# class 2, FIRST STAGE UNDER A ROOF: the first stage of a journey that ends its day under a roof on the way (a barn, an inn
#   at a town on the road). The journey is saved only after the peoples step, so the night in the barn read as NOT on the
#   road: the PC back at the inn they set out from, whose people witnessed a moonrise or rescued a collapse there.
# class 1, WALK HOME: walking home closes the journey with a day 'on the road' and no move, so the time AFTER the walk
#   home (a sleep at the inn, a wait) read as the open road (a moonrise there touched no town; a wait was sunlit).
# The timeline: on the road from the first step until the journey closes; a walk home ends with its last day walked.


def test_differential_journey_by_stages_with_a_barn_the_first_night(monkeypatch):
    g = make(FAR_SEED, "realism")
    stock_up(g, 3)
    cap = Capture(monkeypatch)
    journey(g, "stages")
    _check(cap, monkeypatch=monkeypatch)


def _stages_to_arrival(monkeypatch, seed, dest):
    g = make(seed, "realism")
    stock_up(g, 3)
    cap = Capture(monkeypatch)
    g.play(f"I travel to {dest}")
    g.play("stages")
    for _ in range(6):
        if not SURV.on_road(g.state, g.pc):
            break
        g.play("go on")
    assert not SURV.on_road(g.state, g.pc)
    return g, cap


def test_differential_journey_by_stages_camping_to_arrival(monkeypatch):
    g, cap = _stages_to_arrival(monkeypatch, "inn5", "Anuford")
    recs = _check(cap, monkeypatch=monkeypatch)
    assert {r["at"] for r in recs} >= {"peoples", "ticks"} and len([r for r in recs if r["at"] == "peoples"]) >= 2
    assert not [r for r in recs if any(SURV._roofed(str((e.get("payload") or {}).get("reason", ""))) for e in r["events"])]


def test_differential_straight_through_with_a_barn_on_the_way(monkeypatch):
    """Straight through, arriving in the same turn: a barn on the way is the road, under a roof; the arrival ends it."""
    g = make(FAR_SEED, "realism")
    stock_up(g, 3)
    cap = Capture(monkeypatch)
    g.play("I travel to Relford")
    g.play("yes")
    evs = [e for r in cap.recs for e in r["events"]]
    assert any(SURV._roofed(str((e.get("payload") or {}).get("reason", ""))) for e in evs), "no roof on the way"
    _check(cap, monkeypatch=monkeypatch)


def test_differential_wait_and_sleep_on_the_open_road(monkeypatch):
    g = make("inn5", "realism")
    stock_up(g, 3)
    g.play("I travel to Anuford")
    g.play("stages")
    cap = Capture(monkeypatch)
    g.play("wait 3 hours")
    g.play("I sleep")
    _check(cap, monkeypatch=monkeypatch)


def _walk_home_then(monkeypatch, then):
    g = make(FAR_SEED, "realism")
    inn = _staged_from_the_inn(g)
    cap = Capture(monkeypatch)
    g.play(f"I travel to {inn['name']} and then I {then}.")
    assert not SURV.on_road(g.state, g.pc) and g.state["entities"][g.pc]["loc"] == inn["id"]
    return g, cap


@pytest.mark.parametrize("then", ["sleep 8 hours", "wait 2 hours"])
def test_differential_walk_home_then(monkeypatch, then):
    g, cap = _walk_home_then(monkeypatch, then)
    _check(cap, monkeypatch=monkeypatch)


@pytest.mark.parametrize("then", ["sleep 8 hours", "wait 2 hours"])
def test_walk_home_then_the_timeline_is_at_the_inn_after_the_last_day_walked(monkeypatch, then):
    """The timeline's own answer for the disagreement above: on the road until the walk home ends, at the inn after."""
    g, cap = _walk_home_then(monkeypatch, then)
    r = next(r for r in cap.recs if r["at"] == "peoples")
    tl = _tl(r)
    start, end = tl.journey_window()
    assert start == tl.t0 and tl.t0 < end < tl.t1 and not tl.of("move")
    assert tl.on_road_at(end - 1) and not tl.on_road_at(end) and not tl.on_road_at(tl.t1)
    assert not tl.open_sky_at(end) and tl.loc_at(end) == g.state["entities"][g.pc]["loc"]
    assert tl.segments()[-1][2] == ("sleep_roofed" if then.startswith("sleep") else "awake")


def test_differential_forced_sleep_on_the_road(monkeypatch):
    from runtime.tests.test_survival_needs import _force_sleep
    g = make("clear0", "realism", species="vampire")
    stock_up(g, 3)
    journey(g, "stages")
    g.play("wait 2 hours")
    cap = Capture(monkeypatch)
    _force_sleep(monkeypatch)
    g.play("wait 10 minutes")
    assert any(r["at"] == "tail" for r in cap.recs), "no forced sleep"
    _check(cap, monkeypatch=monkeypatch)


def test_differential_moonrise_wait_then_walk_and_walk_then_wait(monkeypatch):
    from runtime.tests.test_peoples_traits import loc_of_kind, wait_days
    cap = Capture(monkeypatch)
    for order in ("I wait 3 hours and then I go to the market.", "I go to the market and then I wait 3 hours."):
        g = make("moon47", species="werewolf")
        full = cal.next_full(0)
        wait_days(g, full)
        g.play("wait until evening")
        n0 = len(cap.recs)
        g.play(order)
        assert g.state["entities"][g.pc]["loc"] == loc_of_kind(g, "market")
        recs = _check(cap, n0, monkeypatch=monkeypatch)
        assert _tl(next(r for r in recs if r["at"] == "peoples")).of("moonrise")   # (a second action reads for_turn first, B5)


def test_differential_moonrise_in_the_first_stage_of_a_journey(monkeypatch):
    from runtime.tests.test_peoples_traits import wait_days
    g = make("moon47", "realism", species="werewolf")
    full = cal.next_full(0)
    wait_days(g, full)
    g.play("wait until evening")
    cap = Capture(monkeypatch)
    journey(g, "stages")
    recs = _check(cap, monkeypatch=monkeypatch)
    rises = [e for r in recs if r["at"] == "peoples" for e in _tl(r).of("moonrise")]
    assert rises and all(e[4]["road"] for e in rises)


def test_differential_vampire_compound_turns_in_town(monkeypatch):
    from runtime.tests.test_peoples_traits import clear_seed
    g = make(clear_seed(), species="vampire")
    sett = g.region["settlements"][0]
    market = next(s for s in sett["sites"] if s["kind"] == "market")["id"]
    inn = next(s for s in sett["sites"] if s["kind"] == "inn")["id"]
    cap = Capture(monkeypatch)
    g.play(f"I go to {g.state['entities'][market]['name']}")
    g.play(f"I wait 2 hours and then go to {g.state['entities'][inn]['name']}")
    g.play(f"I wait 2 hours and then go to {g.state['entities'][market]['name']}")
    _check(cap, monkeypatch=monkeypatch)


def test_differential_travel_without_survival_is_one_long_move(monkeypatch):
    """No Realism: a journey is one long move (the road while it lasts, the destination after), then a wait there."""
    from runtime.tests.test_survival_switch import nearest_town
    g = make("clear0", species="vampire")
    cap = Capture(monkeypatch)
    g.play(f"I travel to {nearest_town(g)[1]} and then I wait 1 hour")
    g.play("I go to the market and then I wait 1 hour")
    recs = _check(cap, monkeypatch=monkeypatch)
    tl = _tl(recs[0])
    assert [e for e in tl.of("move") if e[4]["t_end"] - e[4]["t_start"] > TL.ROAD_MOVE_MINUTES]
    assert not any(r["at"] == "ticks" and r["result"] for r in recs)


def test_differential_night_mending_over_three_days(monkeypatch):
    g = make("p47", "realism", species="vampire")
    cap = Capture(monkeypatch)
    g.play("wait 3 days")
    recs = _check(cap, monkeypatch=monkeypatch)
    assert len(_tl(recs[0]).instants("dawn")) == 3


def test_differential_long_hunger_waits(monkeypatch):
    cap = Capture(monkeypatch)
    _hunger_run(["I wait 2 days", "I wait 12 hours", "I wait 3 days", "I wait 47 hours"])
    recs = _check(cap, monkeypatch=monkeypatch)
    assert any(r["at"] == "ticks" and r["result"] for r in recs)
    assert any(r["at"] == "ticks" and r.get("charged") and not r["forced"] for r in recs)   # the harm survival charged was compared


@pytest.mark.parametrize("days,waits", [(1.5, ["I wait 48 hours"]), (1.5, ["I wait 24 hours"] * 2), (0.5, ["I wait 12 hours", "I wait 36 hours"])])
def test_differential_starving_and_wounded(monkeypatch, days, waits):
    g, cid = _starving_and_wounded(monkeypatch, days=days)
    cap = Capture(monkeypatch)
    for w in waits:
        g.play(w)
    recs = _check(cap, monkeypatch=monkeypatch)
    assert any(r["at"] == "ticks" and r["result"] for r in recs)


def _floor_journey(monkeypatch):
    g = _starving_at_the_floor_with_bread()
    cap = Capture(monkeypatch)
    journey(g, "stages")
    return g, cap


def test_differential_starving_at_the_floor_then_a_journey_with_booked_bread(monkeypatch):
    """The journey's bread is booked in the plan and staged only by survival's step: the ticks read at the conditions
    step count it, and so does the timeline."""
    g, cap = _floor_journey(monkeypatch)
    _all_sky(monkeypatch)
    recs = [r for r in cap.recs if r["at"] == "ticks"]
    assert recs and not [d for r in recs for d in disagreements(r)]
    assert [e for e in _tl(recs[0]).of("meal") if e[4]["booked"]], "the plan's bread was not counted"


def test_differential_starving_at_the_floor_then_a_journey_where_and_sky(monkeypatch):
    g, cap = _floor_journey(monkeypatch)
    assert any(r["at"] == "tail" for r in cap.recs)
    _check(cap, monkeypatch=monkeypatch)


# ---------- b. equivalence: one wait or the same interval split ----------

def _turn_answers(cap, n0, pc):
    """Per turn's peoples capture: (sampled loc/road/sky, dawns, rises); per ticks capture: ticks. Concatenated."""
    loc, dawns, rises, ticks, sky = [], [], [], [], 0
    for r in cap.since(n0):
        tl = _tl(r)
        if r["at"] == "ticks":
            ticks += tl.ticks()
        elif r["at"] == "peoples":
            t0, t1 = tl.t0, tl.t1
            loc += [(t, tl.loc_at(t), tl.on_road_at(t), tl.asleep_at(t)) for t in range(t0 + (-t0) % 15, t1, 15)]
            dawns += tl.instants("dawn")
            rises += tl.instants("moonrise")
            sky += sum(b - a for a, b in tl.open_sky(t0, t1))
    return dict(loc=loc, dawns=dawns, rises=rises, ticks=ticks, sky=sky)


def _adds_events(g, seq0) -> bool:
    """Condition 4: a split that adds decisions or events of its own (a forced sleep or a collapse keyed by the turn's
    hour, a hunger tick's harm staged mid-interval and its slowed wound) is not the same interval."""
    return any(e["kind"] == "time_pass" and ("against your will" in e["payload"].get("reason", "")
                                            or e["payload"].get("reason") == "the PC lies collapsed from hunger")
               for e in g.store.events(seq0 + 1))


def _splits(total, rng, lo=12 * 60, hi=72 * 60):
    """Random split points with every piece between `lo` and `hi` minutes (a piece of 12 hours or more dozes, as the
    one long wait does, so the rest clock cannot differ by the split)."""
    out, left = [], total
    while left > hi or (left > 2 * lo and rng.random() < 0.6):
        k = rng.randint(lo, min(hi, left - lo))
        out.append(k)
        left -= k
    return out + [left]


@pytest.mark.parametrize("case", range(4))
def test_equivalence_starving_waits_split_at_random(monkeypatch, case):
    rng = random.Random(f"timeline-split:{case}")
    total = rng.randint(3 * 24 * 60, 5 * 24 * 60)
    pieces = _splits(total, rng)
    lead = ["I wait 2 days", "I wait 12 hours"]
    one = _hunger_run(lead)
    split = _hunger_run(lead)
    s1, s2 = one.state["seq"], split.state["seq"]
    cap = Capture(monkeypatch)
    while total > 0:                                          # one interval: as few waits as the 3-day cap allows
        k = min(total, 72 * 60)
        one.play(f"I wait {k} minutes")
        total -= k
    a = _turn_answers(cap, 0, one.pc)
    n2 = len(cap.recs)
    for k in pieces:
        split.play(f"I wait {k} minutes")
    b = _turn_answers(cap, n2, split.pc)
    assert one.state["clock"] == split.state["clock"]
    if _adds_events(one, s1) or _adds_events(split, s2):
        pytest.skip("condition 4: the split added events of its own (forced sleep or collapse)")
    assert a["ticks"] == b["ticks"] and a["ticks"], (pieces, a["ticks"], b["ticks"])
    assert a["dawns"] == b["dawns"] and a["rises"] == b["rises"]
    assert a["sky"] == b["sky"]
    assert a["loc"] == b["loc"]


@pytest.mark.parametrize("case", range(3))
def test_equivalence_waiting_on_the_open_road_split_at_random(monkeypatch, case):
    """On an open journey, waiting by the road: road, sky, dawns, moonrises and loc are the same however split."""
    rng = random.Random(f"timeline-road:{case}")
    total = rng.randint(24 * 60, 60 * 60)
    pieces = _splits(total, rng)

    def start():
        g = make(FAR_SEED, "realism")
        stock_up(g, 3)
        journey(g, "stages")
        return g

    one, split = start(), start()
    s1, s2 = one.state["seq"], split.state["seq"]
    cap = Capture(monkeypatch)
    one.play(f"I wait {total} minutes")
    a = _turn_answers(cap, 0, one.pc)
    n2 = len(cap.recs)
    for k in pieces:
        split.play(f"I wait {k} minutes")
    b = _turn_answers(cap, n2, split.pc)
    assert one.state["clock"] == split.state["clock"]
    if _adds_events(one, s1) or _adds_events(split, s2):
        pytest.skip("condition 4: the split added events of its own (forced sleep or collapse)")
    assert a["dawns"] == b["dawns"] and a["rises"] == b["rises"] and a["sky"] == b["sky"] == total
    assert a["loc"] == b["loc"]
    assert all(x[2] for x in a["loc"] + b["loc"])                     # on the road throughout


def _synthetic(pc="PC-1", loc="LOC-1", j0=False):
    st = {"clock": 0, "entities": {pc: {"loc": loc, "hp": 10, "conditions": {}}}, "prose": {}}
    if j0:
        st["prose"] = {pc: {"survival": SURV.record_text(dict(SURV.fresh(0), journey="LOC-9|LOC-1|3000|600|stages|0|0"))}}
    return st


def _pass(pc, a, b, reason, seq):
    return {"kind": "time_pass", "seq": seq, "t_start": a, "t_end": b, "payload": {"reason": reason},
            "participants": [{"id": pc, "role": "actor"}]}


@pytest.mark.parametrize("seed", range(6))
def test_equivalence_synthetic_one_span_or_split_spans(seed):
    """Synthetic: one road walk + camp, or the same reasons cut at random minutes into consecutive turns: every query's
    answer over the interval is the same (no event is added, only cut)."""
    rng = random.Random(f"timeline-synth:{seed}")
    pc = "PC-1"
    a, m, b = 0, rng.randint(300, 900), rng.randint(1200, 3000)
    whole = [_pass(pc, a, m, f"{SURV.ROAD_WALK} to X, day 1", 1), _pass(pc, m, b, "the PC sleeps: poor, camped by the road", 2)]
    tl = TL.build(_synthetic(), dict(_synthetic(), clock=b), whole, pc, {"journey_after": "LOC-9|LOC-1|3000|600|stages|0|0", "book": []})
    cuts = sorted(rng.sample(range(a + 1, b), 3))
    bounds = [a, *cuts, b]
    answers = []
    for i, (x, y) in enumerate(zip(bounds, bounds[1:])):
        evs = [dict(e, t_start=max(e["t_start"], x), t_end=min(e["t_end"], y)) for e in whole if e["t_start"] < y and e["t_end"] > x]
        st0 = dict(_synthetic(j0=i > 0), clock=x)
        plan = {"journey_after": "LOC-9|LOC-1|3000|600|stages|0|0", "book": []} if i == 0 else None
        part = TL.build(st0, dict(st0, clock=y), evs, pc, plan)
        answers += [(t, part.on_road_at(t), part.asleep_at(t), part.loc_at(t)) for t in range(x, y)]
        assert part.instants("dawn") == [d for d in tl.instants("dawn") if x < d <= y]
    assert answers == [(t, tl.on_road_at(t), tl.asleep_at(t), tl.loc_at(t)) for t in range(a, b)]


# ---------- c. ordering and determinism ----------

def test_same_minute_entries_follow_the_rank_table_whatever_the_input_order():
    """A move ending, a meal, a dawn, a full-moon rise, a wound due and a starving tick at one minute come out in RANK
    order; shuffling the events changes nothing."""
    pc = "PC-1"
    full = cal.next_full(0)
    rise = full * cal.MIN_PER_DAY + cal.moon(full)["rise"]
    t0 = rise - 60
    rec = dict(SURV.fresh(0), fed=200.0, at=t0 - 1, fed_stage="starving", harm_t=rise - 24 * 60)
    st0 = {"clock": t0, "entities": {pc: {"loc": "A", "hp": 10, "conditions": {}}},
           "prose": {pc: {"survival": SURV.record_text(rec)}}}
    staged = {"clock": rise + 60, "entities": {pc: {"loc": "B", "hp": 10, "inventory": {},
                                                    "conditions": {"C1": {"status": "active", "heals_t": rise, "kind": "bruise"}}}},
              "prose": st0["prose"]}
    events = [{"kind": "move", "seq": 5, "t_start": rise - 10, "t_end": rise, "payload": {"entity": pc, "from": "A", "to": "B"}},
              {"kind": "consume", "seq": 6, "t_start": rise, "t_end": rise, "payload": {"entity": pc, "itype": "bread", "qty": 1},
               "summary": "the PC eats bread"},
              _pass(pc, t0, rise - 10, "a wait", 4)]
    tl = TL.build(st0, staged, events, pc, survival=True)
    at = [e[3] for e in tl.entries if e[0] == rise]
    assert at == sorted(at, key=TL.RANK.get)
    assert {"move", "meal", "moonrise", "wound_due", "starve_tick"} <= set(at), at
    assert at.index("move") < at.index("moonrise") and at.index("meal") < at.index("starve_tick")
    assert at.index("wound_due") < at.index("starve_tick")
    for k in range(5):
        shuffled = list(events)
        random.Random(k).shuffle(shuffled)
        assert TL.build(st0, staged, shuffled, pc, survival=True).entries == tl.entries
    assert TL.build(st0, staged, events, pc, survival=True) == tl                # twice: identical


def test_dawn_comes_before_a_wound_due_at_the_same_minute():
    pc = "PC-1"
    dawn = cal.MIN_PER_DAY + TL.DAWN_MINUTE
    st0 = {"clock": dawn - 30, "entities": {pc: {"loc": "A", "hp": 10}}, "prose": {}}
    staged = {"clock": dawn + 30, "entities": {pc: {"loc": "A", "hp": 10, "conditions": {
        "C2": {"status": "active", "heals_t": dawn}, "C1": {"status": "active", "heals_t": dawn}}}}, "prose": {}}
    tl = TL.build(st0, staged, [], pc)
    assert [(e[3], e[4].get("cid")) for e in tl.entries if e[0] == dawn] == [("dawn", None), ("wound_due", "C1"), ("wound_due", "C2")]


def test_build_on_a_real_turn_is_deterministic_and_pure(monkeypatch):
    import copy
    g = make(FAR_SEED, "realism")
    stock_up(g, 3)
    cap = Capture(monkeypatch)
    journey(g, "stages")
    for r in cap.recs:
        before = copy.deepcopy((r["st0"], r["staged"], r["events"], r["plan"]))
        x, y = _tl(r), _tl(r)
        assert x == y and x.entries == y.entries
        assert before == (r["st0"], r["staged"], r["events"], r["plan"])     # nothing it read was changed
        keys = [TL._key(e) for e in x.entries]
        assert keys == sorted(keys)


def test_one_tick_list_the_duplicate_survival_helpers_are_gone():
    """Step B4: conditions read the starving ticks and wound deadlines from the turn's timeline (`TL.for_turn`); the
    survival copies they used (starving_ticks, postponed) are gone, so there is one tick list. That it agrees with the harm
    survival.step charges is checked in every differential above (`charged`)."""
    assert not hasattr(SURV, "starving_ticks") and not hasattr(SURV, "postponed")
